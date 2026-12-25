"""The Performance workspace: what the firmware of a run, of an emulation session or of a real chip does while it runs.

A run of the Design workspace is measured from its start (``measure`` of the run); an emulation session of the Emulation
workspace can be measured at any moment. A real chip is recorded through OpenOCD: one that the Lab starts for an ST-LINK, or
one that runs already. The counts and the code are embeddyn/local/codeheat.py's, what they say about time and calls is
coderuntime.py's, the chip's trace unit is chiptrace.py's."""
from __future__ import annotations

import socket
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

QUESTIONS = ("map", "heat", "source", "tree", "timeline", "timing", "memory", "history", "export")


class Performance:
    def __init__(self, state: Any) -> None:
        self.state = state
        self._meters: dict[str, Any] = {}                        # emulation session -> Meter, or ChipTrace of an OpenOCD session
        self._kept: dict[str, tuple[str, Any]] = {}              # copies to compare with: name, Meter
        self._chips: dict[str, dict[str, Any]] = {}              # name, trace, process and folder of the OpenOCD of this workspace
        self._lock = threading.Lock()

    # -- what there is ----------------------------------------------------------------------------------------------
    def sources(self) -> dict[str, Any]:
        """What can be looked at, the newest first."""
        found = []
        for key, chip in reversed(list(self._chips.items())):
            running = chip["trace"].running
            found.append({"id": f"chip:{key}", "kind": "chip", "label": chip["name"], "status": "running" if running else "ended", "measured": True, "note": chip["trace"].error or chip["trace"].note})
        with self.state.lock:
            runs = list(self.state.sessions.values())
        for run in reversed(runs):
            for name in getattr(run, "meters", {}):
                found.append({"id": f"run:{run.id}:{name}", "kind": "run", "label": f"Run {run.id[:6]}: {name}", "status": run.status, "measured": True})
        studio = self.state._studio                              # not started for this: then it has no sessions
        for session in studio.store.list_sessions(50) if studio is not None else []:
            meter, target = self._meters.get(session["id"]), session["target"].lower()
            if target in ("renode", "openocd") and (session["status"] == "running" or meter is not None):
                chip = target == "openocd"
                found.append({"id": f"session:{session['id']}", "kind": "chip" if chip else "session", "label": f"{'OpenOCD' if chip else 'Emulation'} {session['id'][:8]}",
                              "status": session["status"], "measured": meter is not None, "note": (meter.error or meter.note) if chip and meter is not None else ""})
        for key, (name, _) in reversed(list(self._kept.items())):
            found.append({"id": f"kept:{key}", "kind": "kept", "label": name, "status": "kept", "measured": True})
        return {"sources": found}

    def _meter(self, source: str) -> Any:
        kind, _, rest = source.partition(":")
        if kind == "run":
            run, _, name = rest.partition(":")
            meter = getattr(self.state.session(run), "meters", {}).get(name)
        elif kind == "kept":
            meter = self._kept[rest][1] if rest in self._kept else None
        elif kind == "chip":
            meter = self._chips[rest]["trace"] if rest in self._chips else None
        else:
            meter = self._meters.get(rest)
        if meter is None:
            raise LookupError("this has not been measured")
        return meter

    def _live(self, source: str) -> bool:
        return any(s["id"] == source and s["status"] in ("starting", "running", "paused") for s in self.sources()["sources"])

    def _failed(self, source: str) -> str:
        """Why this tells nothing: what its Renode said, or what went wrong with the chip."""
        kind, _, session = source.partition(":")
        error = getattr(self._meter(source), "error", "")
        if error or kind != "session":
            return error
        rows = self.state._studio.store.query_logs(session_id=session, limit=300)
        return next((row["message"] for row in rows if "CodeHeat" in row["message"] and ("error" in row["message"].lower() or "Could not" in row["message"])), "")

    # -- the page's questions ---------------------------------------------------------------------------------------
    def get(self, what: str, query: dict[str, str]) -> dict[str, Any]:
        from embeddyn.local import codeheat, coderuntime
        if what == "sources":
            return self.sources()
        if what == "probes":
            from ..stm32debug import probes
            return {"probes": probes()}
        if what not in QUESTIONS:
            raise LookupError(f"no such question: {what}")
        source = query.get("source", "")
        meter = self._meter(source)
        if what in ("timeline", "export") and self._live(source):
            meter.ask("flush")                                   # the moments are written more rarely than the counts
        data = meter.read()
        if data is None:
            return {"waiting": True, "error_text": self._failed(source)}
        cores = [{"name": core["name"].removeprefix("sysbus."), "machine": core["machine"], "model": core["model"]} for core in data["cores"]]
        if not cores:
            return {"waiting": True, "error_text": f"Renode cannot count the code of this core: {', '.join(data['skipped'])}"}
        at = int(query.get("core") or 0)
        if not 0 <= at < len(cores):
            raise LookupError("no such core")
        core = data["cores"][at]
        code = codeheat.code_map(core["files"], core["architecture"])
        if what == "source":
            return codeheat.source_heat(core, code, query.get("file", ""))
        if what == "map":
            frames = coderuntime.code_frames(code)
            return {"key": code.key, "functions": [{**f, "stack": frames.get(f["address"])} for f in code.functions], "files": [str(p) for p in code.elfs], "loaded": core["files"]}
        if what == "heat":
            made = codeheat.picture(core, code)
            return {"key": code.key, "cores": cores, "skipped": data["skipped"], **made, "cycles": coderuntime.cycles(core, code, made["extra"])}
        if what == "tree":
            return coderuntime.call_tree(core, code)
        if what == "timing":
            return {"rows": coderuntime.timing(core, code), "deepest": coderuntime.call_tree(core, code)["deepest"], "unit": core.get("unit", "instructions"), "way": core.get("way", "")}
        if what == "memory":
            return coderuntime.memory(core, code)
        if what == "history":
            return {"files": coderuntime.changes(code)}
        times = meter.read(".time")
        if what == "timeline":
            if times is None:
                return {"waiting": True, "error_text": ""}
            return coderuntime.timeline(core, times["cores"][at], code)
        kind = query.get("as", "")
        text = coderuntime.export(kind, core, times["cores"][at] if times else None, code)
        return {"name": f"{core['machine']}-{cores[at]['name']}.{coderuntime.EXPORTS[kind]}", "text": text}

    # -- what it does -----------------------------------------------------------------------------------------------
    def do(self, source: str, what: str, more: dict[str, Any] | None = None) -> dict[str, Any]:
        """``measure`` begins to count in a running session, ``memory`` also counts accesses to memory, ``clear`` begins
        anew, ``keep`` makes a copy to compare with, ``connect`` records a real chip, ``stop`` ends that."""
        if what == "connect":
            return {"ok": True, "source": self._connect(more or {})}
        if what in ("clear", "memory"):
            if not self._meter(source) or not self._live(source) or not self._meter(source).ask(what):
                raise ValueError("this has ended: its counts stay as they are")
            return {"ok": True}
        if what == "keep":
            meter = self._meter(source)
            if meter.read() is None:
                raise ValueError("there is nothing to keep yet")
            label = next((s["label"] for s in self.sources()["sources"] if s["id"] == source), "copy")
            key = uuid.uuid4().hex[:8]
            if self._live(source):
                meter.ask("flush")
            with self._lock:
                while len(self._kept) >= 10:
                    self._kept.pop(next(iter(self._kept)))
                self._kept[key] = (f"Kept {time.strftime('%H:%M:%S')} ({label})", meter.keep())
            return {"ok": True, "source": f"kept:{key}"}
        kind, _, name = source.partition(":")
        if what == "stop":
            meter = self._meter(source)
            if not hasattr(meter, "stop"):
                raise ValueError("only the recording of a real chip is stopped here")
            meter.stop()
            if kind == "chip":
                self._end(self._chips[name])
            return {"ok": True}
        if what != "measure" or kind != "session":
            raise ValueError(f"cannot {what or 'do nothing'} here")
        from embeddyn.local.codeheat import Meter
        with self._lock:
            if name not in self._meters:
                studio = self.state.studio()
                session = studio.store.get_session(name)
                if session and session["target"].lower() == "openocd":
                    self._meters[name] = self._session_trace(studio, session)
                    return {"ok": True}
                meter = Meter()
                for command in meter.commands().split("; "):
                    studio._run(studio.emulation.send(name, command))
                self._meters[name] = meter
        return {"ok": True}

    # -- real chips -------------------------------------------------------------------------------------------------
    @staticmethod
    def _trace(port: int, firmware: str, name: str) -> Any:
        from embeddyn.local.chiptrace import ChipTrace
        from embeddyn.local.watch import LinkError
        try:
            return ChipTrace(port, firmware, name)
        except LinkError as error:
            raise ValueError(str(error)) from error

    def _session_trace(self, studio: Any, session: dict[str, Any]) -> Any:
        from embeddyn.local.watch import tcl_port
        lines = [row["message"] for row in reversed(studio.store.query_logs(session_id=session["id"], limit=20000))]
        port = session["metadata"].get("tcl_port") or tcl_port(lines)
        if not port:
            raise ValueError("this OpenOCD has not opened its Tcl port")
        firmware = session["firmware_asset_id"]
        return self._trace(port, str(studio._asset_path(firmware)) if firmware else "", f"OpenOCD {session['id'][:8]}")

    def _connect(self, wanted: dict[str, Any]) -> str:
        """A chip behind an ST-LINK (``serial``), behind an OpenOCD configuration (``config``) or a running OpenOCD (``port``)."""
        from ..stm32debug import config_text, family, identify
        firmware = str(wanted.get("firmware") or "").strip()
        if firmware:
            from embeddyn.local.crash import symbolizer
            if not Path(firmware).is_file():
                raise ValueError(f"there is no file {firmware}")
            if not symbolizer(firmware):
                raise ValueError("the firmware file must be an ELF file: its names and lines are needed")
        port = wanted.get("port")
        chip: dict[str, Any] = {"process": None, "folder": None}
        if port:
            if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
                raise ValueError("port is a number between 1 and 65535")
            chip["name"] = f"Chip on port {port}"
        else:
            serial, config = str(wanted.get("serial") or ""), str(wanted.get("config") or "").strip()
            if config:
                if not Path(config).is_file():
                    raise ValueError(f"there is no file {config}")
                text, chip["name"] = f"source {{{Path(config).resolve().as_posix()}}}\n", f"Chip of {Path(config).name}"
            else:
                if not serial.isalnum():
                    raise ValueError("choose a probe")
                found = identify(serial)
                if not found["ok"]:
                    raise ValueError(f"the probe finds no STM32: {found['error']}")
                part = found["chip"].split("/")[0].split()[0].rstrip("x")
                if family(part) is None:
                    raise ValueError(f"no OpenOCD configuration is known for {found['chip']}: choose a file")
                text, chip["name"] = config_text(part, serial), found["chip"].split(" ")[0]
            port = self._start(chip, text)
        try:
            chip["trace"] = self._trace(port, firmware, chip["name"])
        except BaseException:
            self._end(chip)
            raise
        key = uuid.uuid4().hex[:8]
        self._chips[key] = chip
        return f"chip:{key}"

    @staticmethod
    def _start(chip: dict[str, Any], text: str) -> int:
        """An OpenOCD that only this workspace talks to."""
        from ..stm32debug import openocd, scripts
        program = openocd()
        if not program:
            raise ValueError("OpenOCD was not found: set OPENOCD_BIN or put openocd on the path")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        chip["folder"] = tempfile.TemporaryDirectory(prefix="embeddyn-chip-")
        folder = Path(chip["folder"].name)
        (folder / "chip.cfg").write_text(text, encoding="utf-8")
        tcl = scripts()
        command = [program, *(["-s", str(tcl)] if tcl else []), "-c", f"gdb port disabled; telnet port disabled; tcl port {port}", "-f", str(folder / "chip.cfg"), "-c", "init"]
        with open(folder / "log", "wb") as log:
            chip["process"] = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            told = (folder / "log").read_text(encoding="utf-8", errors="replace")
            if "for tcl connections" in told:
                return port
            if chip["process"].poll() is not None:
                break
            time.sleep(0.05)
        told = (folder / "log").read_text(encoding="utf-8", errors="replace")
        Performance._end(chip)
        raise ValueError(next((line[6:].strip() for line in told.splitlines() if line.startswith("Error:")), "OpenOCD does not start"))

    @staticmethod
    def _end(chip: dict[str, Any]) -> None:
        process = chip["process"]
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(5)
        if chip["folder"] is not None:
            chip["folder"].cleanup()
        chip["process"] = chip["folder"] = None

    def close(self) -> None:
        """The chips get their registers back."""
        for meter in [chip["trace"] for chip in self._chips.values()] + list(self._meters.values()):
            if hasattr(meter, "stop"):
                meter.stop()
        for chip in self._chips.values():
            self._end(chip)
