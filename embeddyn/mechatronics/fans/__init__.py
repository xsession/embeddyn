"""Quieter blowers: the surfaces of the blades and the walls of the chamber, changed, simulated and held against each other.

A study is a folder: ``fan.json`` (the fans, what is to be run, what the search may change), ``cases/`` and ``runs/`` (the flow
solver's own), ``worker.json`` (what the process that works through it is doing). The shapes come from SolidCraft's blower model
(``blower-tool``), the flow and the sound from its solver (``cfd-solve``, a turning rotor on the graphics card). No number here is
estimated in place of a run: a fan without a finished run has no result.

A fan that has a case is not changed any more: a change of it is a new fan.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterator, Mapping

SCHEMA = "embeddyn.fan/1"
EXE = ".exe" if os.name == "nt" else ""
RUN = {"rpm": 4000.0, "fin_loss": 2.0, "cell_mm": 0.25, "settle_turns": 4.0, "measure_turns": 6.0}
LEAST_CELLS = 2.0                            # a detail that is smaller than this is not seen by the flow

DOCUMENTED, MAKER, ASSUMED = "measured on other fans", "a maker's claim, for axial fans", "an assumption"
# field: (group, label, unit, step, hint, what the hint rests on)
FIELDS: dict[str, tuple[str, str, str, float, str, str]] = {
    "impeller_diameter": ("wheel", "Wheel", "mm", 1, "Outer diameter of the blades", ""),
    "hub_diameter": ("wheel", "Hub", "mm", 1, "Where the blades begin", ""),
    "blades": ("wheel", "Blades", "", 1, "The blade tone is speed × blades", ""),
    "blade_thickness": ("wheel", "Blade thickness", "mm", 0.05, "", ""),
    "inlet_angle": ("wheel", "Angle at the hub", "°", 1, "Between the blade and the wheel's rim, at the hub", ""),
    "outlet_angle": ("wheel", "Angle at the tip", "°", 1, "Under 90° the blades lean back", ""),
    "spacing_change": ("wheel", "Uneven spacing", "of pitch", 0.01, "Blades closer and further apart in waves: the blade tone is spread over its neighbours, the overall level stays nearly the same", DOCUMENTED),
    "spacing_waves": ("wheel", "in waves", "", 1, "Two or more keep the wheel in balance", ""),
    "blade_skew": ("surface", "Skew", "°", 0.5, "The upper edge runs ahead of the lower one, so each wake meets the tongue bit by bit", ASSUMED),
    "channel_depth": ("surface", "Ribs", "mm", 0.05, "Ribs on the suction side with channels between them, after Noctua's flow acceleration channels. They are to keep the air on the blade", MAKER),
    "channels": ("surface", "Channels", "", 1, "How many on a blade", ""),
    "channel_start": ("surface", "Channels from", "of length", 0.05, "Where on the blade they begin", ""),
    "notch_depth": ("surface", "Notches", "mm", 0.1, "Cut into the outer edge, after Noctua's vortex-control notches. Serrated edges gave 1 to 3 dB(A) on much larger fans", DOCUMENTED),
    "notches": ("surface", "Notches on an edge", "", 1, "", ""),
    "dent_depth": ("walls", "Texture depth", "mm", 0.05, "Cut into the scroll's wall. Dents are after Noctua's inner surface microstructures; grooves gave up to 1.5 dB on an air conditioner's fan", MAKER),
    "wall_texture": ("walls", "Texture", "", 0, "Staggered dents, or grooves along the wall", ""),
    "dent_pitch": ("walls", "Texture spacing", "mm", 0.1, "", ""),
    "wall_thickness": ("walls", "Wall", "mm", 0.1, "0.2 mm of it must stay behind the texture", ""),
    "cover_gap": ("walls", "Gap to the covers", "mm", 0.05, "Air that slips past the blades' edges. A smaller gap is quieter on axial fans", DOCUMENTED),
    "scroll_start_gap": ("walls", "Scroll gap, start", "mm", 0.1, "Between wheel and wall just after the tongue", ""),
    "scroll_gap": ("walls", "Scroll gap, end", "mm", 0.1, "Between wheel and wall before the outlet", ""),
    "tongue_gap": ("tongue", "Tongue gap", "mm", 0.1, "Between wheel and tongue. A wider gap is quieter, and lets some air go round again", DOCUMENTED),
    "tongue_radius": ("tongue", "Tongue radius", "mm", 0.05, "A rounder tongue is less sensitive to the wakes", DOCUMENTED),
    "tongue_slant": ("tongue", "Tongue slant", "°", 0.5, "The tongue stands further back at the upper cover than at the lower one", DOCUMENTED),
    "tongue_angle": ("tongue", "Tongue at", "°", 1, "Its place round the wheel", ""),
    "inlet_diameter": ("openings", "Inlet", "mm", 0.5, "", ""),
    "inlet_step": ("openings", "Inlet step", "mm", 0.1, "A step round the inlet, after Noctua's stepped inlet", MAKER),
    "lower_inlet_diameter": ("openings", "Lower inlet", "mm", 0.5, "0 for none", ""),
    "outlet_y": ("openings", "Outlet from the axis", "mm", 0.5, "", ""),
    "fin_length": ("openings", "Fins", "mm", 0.5, "Length of the heat sink's fins in the outlet", ""),
    "corner_post": ("openings", "Post to a side outlet", "mm", 0.5, "0 for one outlet", ""),
    "housing_height": ("openings", "Height", "mm", 0.1, "Over all", ""),
    "cover_thickness": ("openings", "Covers", "mm", 0.05, "", ""),
    "motor_plate_diameter": ("openings", "Motor plate", "mm", 0.5, "", ""),
    "struts": ("openings", "Struts", "", 1, "", ""),
}
GROUPS = {"surface": "Blade surface", "walls": "Chamber walls", "tongue": "Tongue", "wheel": "Wheel", "openings": "Openings and size"}

LEGION = {"impeller_diameter": 72.0, "hub_diameter": 36.0, "blades": 66, "blade_thickness": 0.5, "inlet_angle": 45.0, "outlet_angle": 40.0, "housing_height": 11.0,
          "cover_thickness": 0.5, "cover_gap": 0.9, "wall_thickness": 1.0, "tongue_gap": 2.0, "tongue_radius": 0.75, "tongue_angle": 172.0, "scroll_start_gap": 3.5,
          "scroll_gap": 8.0, "outlet_y": 50.4, "fin_length": 6.0, "corner_post": 3.0, "inlet_diameter": 52.3, "lower_inlet_diameter": 0.0}
STARTS = {"laptop": ("Small laptop blower, 62 × 67 × 5.6 mm", {}), "legion": ("Laptop blower with two outlets, 89 × 93 × 11 mm (Legion Y530, measured from photographs)", LEGION)}


class FanError(ValueError):
    pass


# -- the programs ------------------------------------------------------------------------------------------------------------------------
def _solidcraft() -> Path | None:
    from ..gui import mechanical
    return mechanical.home()


def tool() -> str | None:
    """SolidCraft's blower model as a program."""
    given = os.environ.get("SOLIDCRAFT_BLOWER_TOOL")
    if given:
        return given if Path(given).is_file() else None
    home = _solidcraft()
    built = home / "target-gpu" / "release" / f"blower-tool{EXE}" if home else None
    return str(built) if built and built.is_file() else shutil.which("blower-tool")


def solver() -> str | None:
    from ..gui import mechanical
    return mechanical.solver()


def ask(**request: Any) -> dict[str, Any]:
    program = tool()
    if program is None:
        raise FanError("the fan model is not built yet")
    done = subprocess.run([program], input=json.dumps(request), capture_output=True, text=True, timeout=120, check=False)
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise FanError(f"the fan model gave no answer: {done.stderr.strip()[-300:]}") from None
    if "error" in answer:
        raise FanError(answer["error"])
    return answer


# -- the folder --------------------------------------------------------------------------------------------------------------------------
def folder() -> Path:
    given = os.environ.get("EMBEDDYN_FANS_DIR")
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return Path(given).expanduser() if given else base / "embeddyn" / "fans"


def path_of(name: Any) -> Path:
    text = str(name or "").strip()
    if not re.fullmatch(r"[^\W_][\w .+-]{0,59}", text) or text.endswith("."):
        raise FanError("a study needs a name of letters, digits, spaces and . + - _")
    return folder() / text


def names() -> list[str]:
    here = folder()
    return sorted((p.parent.name for p in here.glob("*/fan.json")), key=str.casefold) if here.is_dir() else []


class Lock:
    """A file that one process holds. The system lets go of it when that process ends, however it ends."""

    def __init__(self, path: Path) -> None:
        self.path, self.file = path, None

    def take(self, wait: float = 0.0) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, until = open(self.path, "a+b"), time.monotonic() + wait       # noqa: SIM115  (held until release)
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.file = handle
                return True
            except OSError:
                if time.monotonic() >= until:
                    handle.close()
                    return False
                time.sleep(0.05)

    def release(self) -> None:
        if self.file:
            self.file.close()
            self.file = None


def write(path: Path, value: Any) -> None:
    part = path.with_name(f".{path.name}.{os.getpid()}")
    part.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")
    part.replace(path)


def load(path: Path) -> dict[str, Any]:
    try:
        doc = json.loads((path / "fan.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LookupError(f"there is no fan study {path.name!r}") from None
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise FanError(f"{path.name} is no fan study of this version")
    return doc


@contextlib.contextmanager
def changing(path: Path) -> Iterator[dict[str, Any]]:
    """The study, to be changed by one at a time: the Lab and the process that runs it both write."""
    lock = Lock(path / ".lock")
    if not lock.take(20.0):
        raise FanError("the study is being written by another program")
    try:
        doc = load(path)
        yield doc
        write(path / "fan.json", doc)
    finally:
        lock.release()


def create(name: str, design: Mapping[str, Any] | None = None, run: Mapping[str, Any] | None = None) -> Path:
    path = path_of(name)
    if (path / "fan.json").exists():
        raise FanError(f"there is a study {path.name!r} already")
    start = ask(do="start", design=dict(design or {}))
    path.mkdir(parents=True, exist_ok=True)
    first = start["variants"][0]
    settings = {**RUN, **{k: float(v) for k, v in (run or {}).items() if k in RUN}}
    write(path / "fan.json", {"schema": SCHEMA, "name": path.name, "run": settings, "card": "", "fans": [{**first, "by": "start"}], "queue": [],
                              "search": {"on": False, "runs": 20, "goal": "user", "least_flow": 0.95, "most_power": 1.1, "vary": default_vary(start["design"])}})
    return path


def fan(doc: Mapping[str, Any], key: str) -> dict[str, Any]:
    found = next((f for f in doc["fans"] if f["id"] == key), None)
    if found is None:
        raise LookupError(f"there is no fan {key!r} in the study")
    return found


def new_id(doc: Mapping[str, Any], wanted: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "_", wanted.lower()).strip("_")[:30] or "fan"
    taken, number, key = {f["id"] for f in doc["fans"]}, 2, stem
    while key in taken:
        key, number = f"{stem}_{number}", number + 1
    return key


# -- what is run -------------------------------------------------------------------------------------------------------------------------
def default_vary(base: Mapping[str, Any]) -> dict[str, list[float]]:
    """What the search may change of a fan, and how far. `wall_cut` is the depth of dents (above 0) or grooves (below)."""
    cut = round(max(0.0, base["wall_thickness"] - 0.25), 3)
    return {"tongue_gap": [base["tongue_gap"], round(min(2.5 * base["tongue_gap"], 0.8 * base["scroll_gap"]), 3)], "tongue_radius": [base["tongue_radius"], round(min(3.0 * base["tongue_radius"], 5.0), 3)],
            "tongue_slant": [0.0, 12.0], "blade_skew": [0.0, round(min(20.0, 540.0 / base["blades"]), 2)], "channel_depth": [0.0, base["blade_thickness"]], "notch_depth": [0.0, 2.0],
            "wall_cut": [-cut, cut], "spacing_change": [0.0, 0.2], "cover_gap": [round(0.6 * base["cover_gap"], 3), base["cover_gap"]],
            "outlet_angle": [max(15.0, base["outlet_angle"] - 20.0), min(165.0, base["outlet_angle"] + 20.0)]}


def settings(doc: Mapping[str, Any], job: Mapping[str, Any]) -> dict[str, Any]:
    return {**doc["run"], **{k: job[k] for k in ("rpm", "fin_loss") if k in job}, "noise": job["kind"] == "noise", "fields": False}


def sync(path: Path, doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Write the solver's cases for all that is to be run; those not wanted any more go, unless they are done."""
    jobs = [{"variant": q["fan"], "blockage": q.get("blockage") or {}, "run": settings(doc, q)} for q in doc["queue"]]
    runs = ask(do="plan", folder=str(path), name=doc["name"], variants=[{k: f[k] for k in ("id", "name", "basis", "design")} for f in doc["fans"]], runs=jobs)["runs"]
    wanted = {r["name"] for r in runs}
    for case in (path / "cases").glob("*.json"):
        if case.stem not in wanted:
            case.unlink()
    return runs


def queue(doc: dict[str, Any], key: str, kind: str = "noise", **conditions: Any) -> None:
    fan(doc, key)
    if kind not in ("noise", "flow"):
        raise FanError("a run is for noise or for flow")
    job = {"fan": key, "kind": kind, **{k: v for k, v in conditions.items() if v is not None and v != {} and v != doc["run"].get(k)}}
    if job not in doc["queue"]:
        doc["queue"].append(job)


def cased(path: Path, key: str) -> bool:
    """Has the fan a run, or one that has begun?"""
    return any((path / "runs").glob(f"{key}_i*"))


def finished(path: Path, name: str) -> bool:
    try:
        return json.loads((path / "runs" / name / "manifest.json").read_text(encoding="utf-8")).get("execution_completed") is True
    except (OSError, ValueError):
        return False


def rows(path: Path) -> list[dict[str, Any]]:
    """The finished runs."""
    return ask(do="rows", folder=str(path))["rows"] if (path / "plan.json").is_file() else []


# -- what the runs say -------------------------------------------------------------------------------------------------------------------
def level(row: Mapping[str, Any], goal: str) -> float | None:
    """dB(A) at the user's place, or the mean of all microphones as energies."""
    heard = [v for name, v, _ in row["noise_dba"] if goal == "mean" or name == goal]
    return 10.0 * math.log10(sum(10.0 ** (v / 10.0) for v in heard) / len(heard)) if heard else None


def _alike(row: Mapping[str, Any], doc: Mapping[str, Any]) -> bool:
    run, blocked = doc["run"], row["blockage"]
    return not blocked["inlet"] and not blocked["outlet"] and all(math.isclose(row[a], run[b]) for a, b in (("rpm", "rpm"), ("fin_loss", "fin_loss"), ("cell_mm", "cell_mm")))


def compare(doc: Mapping[str, Any], found: list[dict[str, Any]], exponent: float = 50.0) -> dict[str, Any]:
    """Each fan against the first one, at the study's own speed with nothing before its openings.

    ``quieter`` is at equal flow, which is equal cooling: the fan laws carry a fan to the speed where it gives the first one's flow,
    its noise by `exponent` · log10 of the speeds, its power by their cube. ``spread`` is how far a level may be off by chance, from how
    much the two halves of all records differ."""
    goal, base = doc["search"]["goal"], doc["fans"][0]["id"]
    alike = {r["row"]["variant"]: r for r in found if r["noise"] and _alike(r["row"], doc)}
    apart = [d for r in alike.values() for name, _, d in r["row"]["noise_dba"] if goal in ("mean", name)]
    spread = math.sqrt(sum(d * d for d in apart) / len(apart)) / 2.0 if apart else None
    out: dict[str, dict[str, Any]] = {}
    first = alike.get(base, {}).get("row")
    for key, r in alike.items():
        row = r["row"]
        dba, flow, power = level(row, goal), row["flow_m3_per_h"], row["shaft_power_w"]
        one = {"run": r["name"], "dba": dba, "flow": flow, "power": power, "pressure": row["static_pressure_pa"], "tones": row["blade_tones_db"], "imbalance": row["imbalance_percent"], "drift": row["drift_percent"]}
        if first and None not in (dba, flow, power) and flow > 0 and first["flow_m3_per_h"] > 0:
            speed = first["flow_m3_per_h"] / flow
            one.update(speed=speed, louder=dba + exponent * math.log10(speed) - level(first, goal), more_power=power * speed ** 3 / first["shaft_power_w"], flow_share=1.0 / speed)
        out[key] = one
    return {"base": base, "spread": spread, "fans": out}


def lines(path: Path) -> list[str]:
    """A study in words: what is run, and which fan is quieter."""
    from . import search
    doc, now, out = load(path), progress(path), []
    told = compare(doc, rows(path))
    count = {k: sum(1 for r in now["runs"] if r["state"] == k) for k in ("done", "running", "waits", "failed")}
    out.append(f"{doc['name']}: {len(doc['fans'])} fans; runs: " + ", ".join(f"{n} {k}" for k, n in count.items() if n or k == "done") + (f" ({now['what']})" if now["what"] else "") + (f"; it ended: {now['error']}" if now["error"] and not now["working"] else ""))
    first = told["fans"].get(told["base"])
    if first is None:
        return [*out, f"no answer yet: {doc['fans'][0]['name']} has no finished noise run, and the others are held against it"]
    out.append(f"{doc['fans'][0]['name']}: {first['dba']:.1f} dB(A), {first['flow']:.2f} m³/h, {first['power']:.2f} W on the shaft at {doc['run']['rpm']:.0f} rpm. At equal flow against it, ± {told['spread'] * math.sqrt(2.0):.1f} dB by chance:")
    ranked = sorted((f for f in doc["fans"][1:] if "louder" in told["fans"].get(f["id"], {})), key=lambda f: search.cost(told["fans"][f["id"]], doc["search"]) or 0.0)
    for f in ranked:
        one = told["fans"][f["id"]]
        out.append(f"  {one['louder']:+5.1f} dB  {100 * one['flow_share']:3.0f} % flow at equal speed  {100 * one['more_power']:3.0f} % power  {f['name']}")
    return out


def laptop_fan(path: Path, key: str) -> dict[str, Any]:
    """The fan as an entry of a cooling system's file (:mod:`embeddyn.mechatronics.cooling`)."""
    from ..cooling import fan_from_runs
    doc = load(path)
    chosen = fan(doc, key)
    entry = fan_from_runs(path, key, int(doc["run"]["rpm"]))
    if not entry["points"]:
        raise FanError("the fan has no finished run for its flow")
    return {**entry, "blades": chosen["design"]["blades"], "name": f"{doc['name']}: {chosen['name']}"}


# -- the process that works through a study ------------------------------------------------------------------------------------------------
def working(path: Path) -> bool:
    lock = Lock(path / ".worker.lock")
    if not (path / ".worker.lock").exists():
        return False
    free = lock.take()
    lock.release()
    return not free


def start(path: Path) -> None:
    """Begin, or go on, in a process of its own: it lives on when the Lab is closed."""
    if solver() is None:
        raise FanError("the flow solver is not built yet")
    if working(path):
        return
    (path / "halt").unlink(missing_ok=True)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(Path(__file__).resolve().parents[3]), os.environ.get("PYTHONPATH", "")]))}
    with open(path / "worker.log", "ab") as log:
        apart: dict[str, Any] = {"creationflags": 0x00000208} if os.name == "nt" else {"start_new_session": True}     # detached, a group of its own
        subprocess.Popen([sys.executable, "-m", "embeddyn.mechatronics.fans.worker", str(path)], stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, cwd=path, **apart)
    until = time.monotonic() + 10.0
    while not working(path) and time.monotonic() < until:
        time.sleep(0.05)


def stop(path: Path) -> None:
    """End at once. The run that is on begins anew next time; the finished ones stay."""
    if working(path):
        (path / "halt").touch()


def progress(path: Path, doc: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """What is done, what is on, and how long the rest takes at the pace so far."""
    def read(file: Path) -> dict[str, Any]:
        try:
            return json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    plan, state, on = read(path / "plan.json"), read(path / "worker.json"), working(path)
    runs, spent, steps_done = [], 0.0, 0.0
    for r in plan.get("runs", []):
        here, name = path / "runs", r["name"]
        done, wrong, at = finished(path, name), here / f"{name}.failed", {}
        if not done:
            at = read(here / name / "progress.json") if on else {}
        one = {"name": name, "fan": r["variant"], "noise": r["settings"]["noise"], "rpm": r["settings"]["rpm"], "fin_loss": r["settings"]["fin_loss"], "blockage": r["blockage"],
               "state": "done" if done else "failed" if wrong.exists() else "running" if at else "waits"}
        if one["state"] == "failed":
            one["error"] = wrong.read_text(encoding="utf-8", errors="replace").strip()[-400:]
        if at.get("steps"):
            one.update(share=at["step"] / at["steps"], left_s=at["wall_s"] * (at["steps"] - at["step"]) / max(at["step"], 1))
            spent, steps_done = spent + at["wall_s"], steps_done + at["step"]
        runs.append(one)
    return {"working": on, "stopping": on and (path / "halt").exists(), "what": state.get("what", "") if on else "", "error": state.get("error", ""), "card": state.get("card", ""),
            "pace": state.get("pace") or {}, "runs": runs}
