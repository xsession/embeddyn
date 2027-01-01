"""One run of OrcaSlicer over a plate, in the background: progress, what it says, the G-code and its figures."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from . import engine, meshes, profiles, project, toolpaths

LONGEST_S = 1800


class Called(Exception):
    """Called off."""


class Job:
    def __init__(self, folder: Path, store: meshes.Store) -> None:
        self.folder, self.store = folder, store
        self.lock = threading.Lock()
        self.number = 0
        self.now: dict[str, Any] = {"state": "idle"}
        self.process: Any = None
        self.thread: threading.Thread | None = None

    def status(self) -> dict[str, Any]:
        with self.lock:
            return {k: v for k, v in self.now.items() if not k.startswith("_")}

    def start(self, plate: dict[str, Any]) -> dict[str, Any]:
        self.stop()
        with self.lock:
            self.number += 1
            self.now = {"state": "running", "number": self.number, "doing": "preparing", "share": 0.0, "since": time.time()}
            self.thread = threading.Thread(target=self._run, args=(self.number, json.loads(json.dumps(plate))), name="slicing", daemon=True)
            self.thread.start()
        return self.status()

    def stop(self) -> None:
        with self.lock:
            if self.now.get("state") != "running":
                return
            self.number += 1
            self.now = {"state": "idle"}
            process, thread = self.process, self.thread
        if process is not None:
            process.terminate()
        if thread is not None and thread is not threading.current_thread():
            thread.join(10)

    def _say(self, number: int, **values: Any) -> None:
        with self.lock:
            if number != self.number:
                raise Called
            self.now.update(values)

    def _run(self, number: int, plate: dict[str, Any]) -> None:
        work = None
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            work = Path(tempfile.mkdtemp(prefix="slice-", dir=self.folder))
            made = self._slice(number, plate, work)
            last = self.folder / "last"
            if last.exists():
                shutil.rmtree(last)
            last.mkdir()
            for name in ("plate.gcode", "paths.bin"):
                (work / name).replace(last / name)
            self._say(number, state="done", share=1.0, doing="", seconds=time.time() - self.now["since"], **made)
        except Called:
            pass
        except Exception as error:                               # noqa: BLE001: whatever it is, the page must hear of it
            with self.lock:
                if number == self.number:
                    self.now = {"state": "failed", "number": number, "why": str(error) or type(error).__name__}
        finally:
            if work is not None:
                shutil.rmtree(work, ignore_errors=True)

    def _slice(self, number: int, plate: dict[str, Any], work: Path) -> dict[str, Any]:
        machine, out = written(plate, self.store, work), work / "out"
        out.mkdir()
        self._say(number, doing="slicing", share=0.05)
        self.process = engine.start([*settings(plate), "--arrange", "0", "--orient", "0", "--slice", "1", "--export-statistics", "--allow-newer-file",
                                     "--debug", "2", "--outputdir", str(out), str(work / "plate.3mf")], work)
        watchdog = threading.Timer(LONGEST_S, self.process.kill)
        watchdog.daemon = True
        watchdog.start()
        said: list[str] = []
        try:
            for line in self.process.stdout:
                line = line.strip()
                if line:
                    said.append(line)
                    del said[:-60]
                if at := re.search(r"(?:percent|progress)\D{0,4}(\d{1,3})", line, re.I):
                    self._say(number, share=0.05 + 0.6 * min(100, int(at[1])) / 100)
            code = self.process.wait()
        finally:
            watchdog.cancel()
            self.process = None
        self._say(number, doing="reading the layers", share=0.7)
        result = _json(out / "result.json")
        gcode = out / "plate_1.gcode"
        if code != 0 or not gcode.is_file():
            raise ValueError(why(result, said, code))
        figures = _json(out / "plate_1.statistics.json")
        text = gcode.read_text(encoding="utf-8", errors="replace")
        found = toolpaths.read(text, profiles._number(config_of(work, "filament_0").get("filament_diameter"), 1.75),
                               lambda part: self._say(number, share=0.7 + 0.28 * part))
        times = [{"z": row.get("z"), "time": row.get("time")} for row in figures.get("layers", [])]
        (work / "paths.bin").write_bytes(toolpaths.packed(found, {"times": times, "number": number}))
        self._learn(text, work)
        gcode.replace(work / "plate.gcode")
        warnings = [w.get("message") or w.get("text") or str(w) if isinstance(w, dict) else str(w) for w in result.get("warnings") or []]
        for row in result.get("sliced_plates") or []:
            if row.get("warning_message") and row["warning_message"] not in warnings:
                warnings.append(row["warning_message"])
        warnings += out_of_reach(plate.get("events") or [], [z for _, z in found["layers"]])
        return {"summary": figures.get("summary") or {}, "warnings": warnings, "bytes": (work / "plate.gcode").stat().st_size, "flavor": machine.get("gcode_flavor", "marlin")}

    def own(self) -> dict[str, str]:
        """What OrcaSlicer takes for the settings that no profile of the plates sliced so far names."""
        return {k: str(v) for k, v in _json(self.folder / f"own-{engine.VERSION}.json").items()}

    def _learn(self, gcode: str, work: Path) -> None:
        said = dict(re.findall(r"^; (\w+) = (.*)$", gcode.partition("; CONFIG_BLOCK_START")[2], re.M))
        named = {k for f in work.glob("*.json") for k in _json(f)}
        before = self.own()
        after = {k: v for k, v in {**{k: v for k, v in said.items() if k not in named}, **before}.items()}
        if after != before:
            (self.folder / f"own-{engine.VERSION}.json").write_text(json.dumps(after), encoding="utf-8")


def out_of_reach(events: list[dict[str, Any]], heights: list[float]) -> list[str]:
    """What should happen at a height where nothing is printed. OrcaSlicer moves or drops it without a word."""
    called, said = {"pause": "pause", "color": "change of colour", "filament": "change of filament", "code": "G-code"}, []
    for z, kind in sorted((float(e["z"]), str(e.get("kind"))) for e in events):
        if heights and z < min(heights) - 0.01:
            said.append(f"The {called.get(kind, kind)} at {z:g} mm is left out: the first layer is at {min(heights):g} mm")
        elif heights and z > max(heights) + 0.01:
            said.append(f"The {called.get(kind, kind)} at {z:g} mm comes at the last layer already, {max(heights):g} mm: nothing is printed above it")
    return said


def written(plate: dict[str, Any], store: meshes.Store, work: Path) -> dict[str, Any]:
    """Writes the project and its settings into the folder; gives the printer's profile."""
    maker = str(plate["printer"]["maker"])
    machine = project.config("machine", maker, plate["printer"])
    process = project.config("process", maker, plate["process"])
    filaments = [project.config("filament", maker, f) for f in plate.get("filaments") or []]
    if not filaments:
        raise ValueError("no filament is chosen")
    if len(filaments) > 1 and "wipe_tower_x" not in (plate["process"].get("changes") or {}):
        x, y = project.tower(plate, machine)
        process["wipe_tower_x"], process["wipe_tower_y"] = [f"{x:g}"], [f"{y:g}"]
    for row, chosen in zip(filaments, plate["filaments"]):
        if chosen.get("color"):
            row["filament_colour"] = [chosen["color"]]
    most = max([1, *(int(x.get("filament") or 1) for o in plate.get("objects") or [] for x in (o, *(o.get("parts") or [])))])
    if most > len(filaments):
        raise ValueError(f"an object is printed with filament {most}, but only {len(filaments)} are there")
    # the profiles belong together by their names, which the changes do not touch
    for row in (process, *filaments):
        row["compatible_printers"] = [machine["name"]]
    for name, row in (("machine", machine), ("process", process), *((f"filament_{n}", f) for n, f in enumerate(filaments))):
        (work / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    whole = project.whole_settings(plate, machine, process, filaments)
    (work / "plate.3mf").write_bytes(project.pack(plate, store, {"Metadata/project_settings.config": json.dumps(whole).encode()}))
    return machine


def settings(plate: dict[str, Any]) -> list[str]:
    return ["--load-settings", "machine.json;process.json", "--load-filaments", ";".join(f"filament_{n}.json" for n in range(len(plate["filaments"])))]


def config_of(work: Path, name: str) -> dict[str, Any]:
    return _json(work / f"{name}.json")


def _json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}


def why(result: dict[str, Any], said: list[str], code: int) -> str:
    """Why there is no G-code, in OrcaSlicer's words."""
    lines = [re.sub(r"^\[[^\]]*\]\s*(\[[^\]]*\]\s*)*", "", s) for s in said if not s.startswith("run found error")]
    text = result.get("error_string") or ""
    if text in ("", "Success."):
        text = ""
    plates = " ".join(str(p.get("warning_message") or "") for p in result.get("sliced_plates") or []).strip()
    own = next((s for s in reversed(lines) if len(s) > 20 and not s.startswith(("{", "Usage"))), "")
    return "OrcaSlicer did not slice this: " + " ".join(dict.fromkeys(t for t in (text, plates, own) if t)) if (text or plates or own) else f"OrcaSlicer ended with {code}"


def once(args: list[str], work: Path, seconds: float = 120) -> tuple[int, str]:
    """A short run (reading a STEP file, writing a project)."""
    process = engine.start(args, work)
    try:
        said, _ = process.communicate(timeout=seconds)
    except Exception:
        process.kill()
        process.communicate()
        raise
    return process.returncode, said
