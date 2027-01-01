"""The Lab's Slicer workspace (static/slicer.js): plates of models, sliced by OrcaSlicer without its window (mechatronics/slicing/).

Saved plates are 3MF projects in ``$EMBEDDYN_PRINT_DIR``, else ``~/.local/share/embeddyn/print``; OrcaSlicer opens them too. Models that were read and
the last G-code are kept beside the Lab's tools, as they can be large."""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

from ..slicing import engine, job, meshes, printers, profiles, project, toolpaths
from . import provision

MOST_BYTES = 1 << 30
_lock = threading.Lock()
_setup: dict[str, Any] = {"state": "", "log": []}
_job: job.Job | None = None


def folder() -> Path:
    given = os.environ.get("EMBEDDYN_PRINT_DIR")
    return Path(given) if given else Path.home() / ".local" / "share" / "embeddyn" / "print"


def work() -> Path:
    given = os.environ.get("EMBEDDYN_PRINT_DIR")
    return Path(given) / "work" if given else provision.built("slicer-work")


def store() -> meshes.Store:
    return meshes.Store(work() / "models")


def runner() -> job.Job:
    global _job
    with _lock:
        if _job is None:
            _job = job.Job(work() / "jobs", store())
            store().tidy()
        return _job


def stop() -> None:
    if _job is not None:
        _job.stop()


def set_up() -> None:
    """Fetches OrcaSlicer and its profiles in the background."""
    with _lock:
        if _setup["state"] == "working":
            return
        _setup.update(state="working", log=[], error="")

    def run() -> None:
        try:
            engine.set_up(_setup["log"])
            _setup["state"] = "done"
        except Exception as error:                               # noqa: BLE001: the page shows it
            _setup.update(state="failed", error=str(error) or type(error).__name__)
    threading.Thread(target=run, name="slicer-setup", daemon=True).start()


def path_of(name: Any) -> Path:
    text = str(name or "").strip()
    if not re.fullmatch(r"[^\W_][\w .,()+-]{0,79}", text):
        raise ValueError("a plate needs a name of letters, digits, spaces and . , ( ) + - _")
    return folder() / f"{text}.3mf"


def names() -> list[str]:
    return sorted((p.stem for p in folder().glob("*.3mf")), key=str.casefold) if folder().is_dir() else []


def added(name: str, data: bytes) -> dict[str, Any]:
    """A file's models, each in the store: {bodies: [{name, mesh, at, facts}]}, or the plate of a project that the Lab saved."""
    held = store()
    if name.lower().endswith(".3mf") and (plate := project.opened(data, held)):
        return {"plate": plate}
    rows = []
    found = meshes.read(name, data)
    together = len(found) > 1
    for called, body in found:
        rows.append(_kept(called, body, together))
    return {"bodies": rows}


def _kept(name: str, body: Any, with_place: bool = False) -> dict[str, Any]:
    body, at = meshes.centred(body)
    return {"name": name, "mesh": store().put(body), "facts": meshes.facts(body), **({"at": at} if with_place else {})}


def _presets(change: dict[str, Any] | None = None, gone: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The user's own settings: [{kind, title, maker, name, changes}], changes upon a profile of the makers."""
    file = folder() / "presets.json"
    with _lock:
        try:
            rows = json.loads(file.read_text("utf-8"))["presets"]
        except FileNotFoundError:
            rows = []
        if change is None and gone is None:
            return rows
        one = change or gone or {}
        rows = [q for q in rows if (q["kind"], q["title"], q["maker"]) != (one.get("kind"), one.get("title"), one.get("maker"))]
        if change is not None:
            if change.get("kind") not in profiles.KINDS or not str(change.get("title") or "").strip():
                raise ValueError("own settings need a name")
            rows.append({k: change.get(k) for k in ("kind", "title", "maker", "name", "changes")})
        file.parent.mkdir(parents=True, exist_ok=True)
        draft = file.with_suffix(".new")
        draft.write_text(json.dumps({"schema": "embeddyn.print-presets/1", "presets": rows}, indent=1), "utf-8")
        os.replace(draft, file)
        return rows


def result(name: str) -> Path:
    """plate.gcode or paths.bin of the last run."""
    path = runner().folder / "last" / name
    if name not in ("plate.gcode", "paths.bin") or not path.is_file():
        raise LookupError("nothing has been sliced yet")
    return path


def looked_at(name: str, data: bytes) -> bytes:
    """Somebody's G-code file, for the preview."""
    return toolpaths.packed(toolpaths.read(data.decode("utf-8", "replace")), {"name": name})


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "status":
        return {**engine.status(), "setup": {**_setup, "log": _setup["log"][-4:]}, "folder": str(folder()), "plates": names(), "job": runner().status(), "network": printers.shown(folder() / "printers.json"), "kinds": printers.KINDS}
    if what == "setup":
        set_up()
        return {}
    if what == "own":
        return {"own": runner().own()}
    if what == "job":
        return runner().status()
    if what == "stop":
        runner().stop()
        return {}
    if what == "printers":
        return {"printers": profiles.printers(), "options": profiles.options(), "presets": _presets(), "own": runner().own()}
    if what == "choices":
        maker, name = str(body.get("maker")), str(body.get("printer"))
        machine = profiles.resolve(maker, "machine", name)
        return {**profiles.choices(maker, name), "bed": profiles.bed(machine), "high": profiles._number(machine.get("printable_height"), 200), "machine": machine}
    if what == "profile":
        return {"profile": profiles.resolve(str(body.get("maker")), str(body.get("kind")), str(body.get("name")))}
    if what == "preset":
        return {"presets": _presets(body.get("preset"), body.get("gone"))}
    if what == "simple":
        kind = str(body.get("kind"))
        return {"bodies": [_kept(kind, meshes.simple(kind, body.get("size") or [20, 20, 20]))]}
    if what == "finer":                                          # for painting: small triangles instead of a few large ones
        body_ = store().get(str(body.get("mesh")))
        made = meshes.finer(body_, max(0.3, float(body.get("most") or 2)))
        return {"mesh": store().put(made), "triangles": len(made)}
    if what == "pieces":
        found = meshes.pieces(store().get(str(body.get("mesh"))))
        return {"bodies": [_kept(f"{body.get('name') or 'piece'} {n}", q, True) for n, q in enumerate(found, 1)]}
    if what == "cut":
        found = meshes.cut(store().get(str(body.get("mesh"))), body.get("normal") or [0, 0, 1], float(body.get("far") or 0))
        return {"bodies": [_kept(f"{body.get('name') or 'part'} {t}", q, True) for t, q in zip(("above", "below"), found)]}
    if what == "upright":
        import numpy as np
        m = np.array(body.get("m") or np.eye(3), dtype=float).reshape(3, 3)
        return {"m": [float(v) for v in (meshes.upright((store().get(str(body.get("mesh"))) @ m.T).astype("f4")) @ m).ravel()]}
    if what == "list":
        return {"plates": names(), "folder": str(folder())}
    if what == "forget":
        path_of(body.get("name")).unlink(missing_ok=True)
        return {"plates": names()}
    if what == "open":
        path = path_of(body.get("name"))
        if not path.is_file():
            raise LookupError(f"there is no plate {path.stem!r}")
        return added(path.name, path.read_bytes())
    if what == "printer":                                        # one in the network: kept, or taken out of the list
        printers.keep(folder() / "printers.json", body.get("printer"), str(body.get("gone") or ""))
        return {"network": printers.shown(folder() / "printers.json")}
    if what in ("machine_state", "send", "command"):
        machine = printers.one(folder() / "printers.json", str(body.get("name")))
        if what == "machine_state":
            return printers.state(machine)
        if what == "command":
            printers.command(machine, str(body.get("command")))
            return {}
        return printers.send(machine, result("plate.gcode"), str(body.get("file") or "plate"), bool(body.get("start")))
    plate = body.get("plate")
    if not isinstance(plate, dict):
        raise ValueError(f"unknown: {what!r}")
    if what == "checks":
        return {"checks": project.checks(plate, store())}
    if what == "arrange":
        return {"places": project.arranged(plate, store(), float(body.get("gap") or 5))}
    if what == "slice":
        return runner().start(plate)
    if what == "save":
        path = path_of(body.get("name"))
        if path.exists() and not body.get("over"):
            return {"exists": True}
        data = project.saved(plate, store())
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_bytes(data)
        part.replace(path)
        return {"saved": str(path), "plates": names()}
    raise ValueError(f"unknown: {what!r}")
