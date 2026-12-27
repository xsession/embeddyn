"""The Lab's window "Optimize the job" (gcodeui.js): it finds the block of a machine and the program of its controller, lets gcodeopt.py work on it
in the background, and keeps the new program beside the project, or with the Lab's own files."""
from __future__ import annotations

import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .. import cutheat, gcodeopt

_jobs: dict[str, dict[str, Any]] = {}


def job_of(options: dict[str, Any], root: Path) -> Path | None:
    """The program that a controller sends: its variable ``job``, else what its script says ($job?=…)."""
    given = (options.get("variables") or {}).get("job")
    if given:
        path = Path(str(given).lstrip("@"))
        return path if path.is_absolute() else root / path
    script = options.get("script")
    if options.get("emulation") and not (script and (root / str(script)).is_file()):
        from ..boardkit import emulations
        found = emulations.path_of(str(options["emulation"]))
        script = str(emulations.script_path(emulations.read(found))) if found is not None else script
    if not script:
        return None
    seen, todo = set(), [root / str(script)]
    while todo:                                                    # an emulation's script includes the one of the board
        path = todo.pop().resolve()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        text = path.read_text(encoding="utf-8", errors="replace")
        here = lambda name: Path(name.strip().strip("@\"'").replace("$ORIGIN", str(path.parent)))                         # noqa: E731,B023
        if said := re.search(r"^\s*\$job\s*\??=\s*(\S+)", text, re.M):
            return here(said[1]).resolve()
        todo += [p if p.is_absolute() else path.parent / p for p in (here(m[1]) for m in re.finditer(r"^\s*(?:include|i)\s+(\S+\.resc\S*)", text, re.M))]
    return None


def blocks(machine: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    """The blocks that a mechanism mills from all sides, with its parameters worked out."""
    from .. import mechanism
    from ..adapters.python_model import load_plant_class
    reference = str(machine.get("model") or "")
    if not reference:
        return []
    doc = getattr(load_plant_class(reference, root), "doc", None)
    if not isinstance(doc, dict) or not doc.get("links") or not doc.get("works"):
        return []
    given = {k: float(v) for k, v in ((machine.get("options") or {}).get("parameters") or {}).items() if isinstance(v, (int, float))}
    return [w for w in mechanism.written_out(doc, given).get("works") or [] if w["kind"] == "solid"]


def _look(body: dict[str, Any]) -> tuple[Path, dict[str, Any], Path | None]:
    root = Path(str(body.get("root") or "."))
    found = blocks(body.get("machine") or {}, root)
    if not found:
        raise ValueError("this part mills no block from all sides")
    row = next((w for w in found if w["name"] == body.get("work")), found[0])
    return root, row, job_of((body.get("controller") or {}).get("options") or {}, root)


def of_project(graph: dict[str, Any]) -> dict[str, Any]:
    """The first machine of a project that mills a block from all sides, with its controller, as the window would send them."""
    root = Path(str(graph.get("root") or "."))
    specs = [n.get("spec") or {} for n in graph["nodes"]]
    machine = next((s for s in specs if (s.get("options") or {}).get("backend") == "python" and str(s.get("model") or "").count(":") and blocks(s, root)), None)
    if machine is None:
        raise ValueError("no part of this project mills a block from all sides")
    boards = [s for s in specs if (s.get("options") or {}).get("backend") == "renode"]
    board = next((s for s in boards if job_of(s["options"], root)), None)
    return {"root": str(root), "machine": machine, "controller": board}


def text_of(name: str) -> str:
    return _jobs[name]["text"]


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "status":
        job = _jobs.get(str(body.get("id")))
        if job is None:
            raise ValueError("there is no such job any more")
        return {k: v for k, v in job.items() if k not in ("stop", "text")}
    if what == "stop":
        if (job := _jobs.get(str(body.get("id")))) is not None:
            job["stop"] = True
        return {}
    if what == "keep":
        return _keep(body)
    root, row, path = _look(body)
    if what == "look":
        return {"material": row.get("material"), "coolant": (row.get("coolant") or {}).get("kind"), "power": row.get("power"), "job": str(path) if path else "", "there": bool(path and path.is_file()),
                "materials": [{"name": k, "title": m["title"], "number": n + 1} for n, (k, m) in enumerate(cutheat.MATERIALS.items())], "coolants": list(cutheat.FLUIDS), "limits": gcodeopt.LIMITS, "tools": row["tools"]}
    if body.get("job"):
        path = Path(str(body["job"]))
        path = path if path.is_absolute() else root / path
    if path is None or not path.is_file():
        raise ValueError(f"no such program: {path}" if path else "say which program: the controller does not name one")
    if path.stat().st_size > 20e6:
        raise ValueError("the program is larger than 20 MB")
    if any(j["state"] == "working" for j in _jobs.values()):
        raise ValueError("another program is being worked on: wait for it, or stop it")
    kind = str(body.get("coolant") or (row.get("coolant") or {}).get("kind") or "none")
    if kind not in cutheat.FLUIDS:
        raise ValueError(f"no coolant {kind!r}")
    flow, nozzle = cutheat.USUAL[kind]
    old = row.get("coolant") or {"at": [40, 20, 30], "tank": 10}
    row = {**row, "material": cutheat.material_of(body.get("material") or row.get("material") or "pom"), "room": row.get("room", 22.0), "power": float(body.get("power") or row.get("power") or 500),
           "coolant": old if old.get("kind") == kind else {**old, "kind": kind, "flow": flow, "nozzle": nozzle}}
    limits = {k: float(v) for k, v in (body.get("limits") or {}).items() if k in gcodeopt.LIMITS and v not in (None, "")}
    if any(not 0 < v <= 100 for v in limits.values()):
        raise ValueError("the limits must be above 0")
    name = uuid.uuid4().hex[:12]
    for old_name in [k for k, j in _jobs.items() if j["state"] != "working"][:-4]:
        _jobs.pop(old_name)
    job = _jobs[name] = {"id": name, "state": "working", "what": "reading the program", "share": 0.0, "began": time.time(), "from": str(path), "stop": False}
    text = path.read_text(encoding="utf-8", errors="replace")

    def said(what_: str, share: float) -> None:
        if job["stop"]:
            raise InterruptedError
        job.update(what=what_, share=round(float(share), 3))

    def work() -> None:
        try:
            made = gcodeopt.optimize(text, row, row.get("machine"), limits, said, verify=body.get("verify") is not False)
            for k in ("before", "after"):
                made[k].pop("solid", None)
            job.update(text=made.pop("text"), result={**made, "material": row["material"], "coolant": kind, "tools": [t["name"] for t in row["tools"]]}, state="done")
        except InterruptedError:
            job["state"] = "stopped"
        except Exception as error:                                   # noqa: BLE001  (the window shows it)
            job.update(state="failed", error=str(error) or type(error).__name__)
        job["took"] = round(time.time() - job["began"], 1)
    threading.Thread(target=work, name=f"milling-{name}", daemon=True).start()
    return {"id": name}


def _keep(body: dict[str, Any]) -> dict[str, Any]:
    """Writes the new program under a name that is free, never over another file."""
    job = _jobs.get(str(body.get("id")))
    if job is None or "text" not in job:
        raise ValueError("there is no finished program to keep")
    saved = str(body.get("project") or "")
    folder = Path(saved).parent / "jobs" if saved else Path(os.environ.get("EMBEDDYN_MACHINES_DIR") or Path.home() / ".local" / "share" / "embeddyn" / "machines").parent / "jobs"
    folder.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w.-]+", "-", f"{re.sub(r'-(' + '|'.join(cutheat.MATERIALS) + r')(-[0-9]+)?$', '', Path(job['from']).stem)}-{job['result']['material']}")
    path, n = folder / f"{stem}.gcode", 1
    while path.exists() and path.read_text(encoding="utf-8", errors="replace") != job["text"]:
        n += 1
        path = folder / f"{stem}-{n}.gcode"
    if any(c.isspace() or c in ';"' for c in str(path)):
        raise ValueError(f"the emulator cannot open a path with spaces: {path}")
    path.write_text(job["text"], encoding="utf-8")
    return {"path": str(path)}
