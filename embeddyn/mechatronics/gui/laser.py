"""The Lab's Laser workspace (static/laser.js): drawings that a laser cuts and engraves (mechatronics/laser/).

A drawing is ``<name>.laser.json`` in ``$EMBEDDYN_LASER_DIR``, else ``~/.local/share/embeddyn/laser``; the material library lies beside them."""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

import numpy as np

from ..laser import cards, check, extras, files, gcode, machine, nest, picture, plan, shapes
from ..laser import text as writing

MOST_BYTES = 200 << 20
_lock = threading.Lock()
_machine: machine.Machine | None = None
_last: dict[str, Any] = {}


def folder() -> Path:
    given = os.environ.get("EMBEDDYN_LASER_DIR")
    return Path(given) if given else Path.home() / ".local" / "share" / "embeddyn" / "laser"


def path_of(name: Any) -> Path:
    text = str(name or "").strip()
    if not re.fullmatch(r"[^\W_][\w .,()+-]{0,79}", text):
        raise ValueError("a drawing needs a name of letters, digits, spaces and . , ( ) + - _")
    return folder() / f"{text}.laser.json"


def names() -> list[str]:
    return sorted((p.name.removesuffix(".laser.json") for p in folder().glob("*.laser.json")), key=str.casefold) if folder().is_dir() else []


def stop() -> None:
    """The Lab ends: a job must not run on with nobody to stop it."""
    global _machine
    with _lock:
        held, _machine = _machine, None
    if held is not None:
        held.close()


def planned(doc: dict[str, Any], only: list[str] | None = None) -> tuple[list[plan.Run], dict[str, Any]]:
    """The runs, kept for as long as the drawing stays the same: the preview, the file and the machine ask for them one after another."""
    key = json.dumps([doc.get("shapes"), doc.get("layers"), doc.get("machine"), only], sort_keys=True)
    with _lock:
        if _last.get("key") == key:
            return _last["runs"], _last["sums"]
    runs = plan.plan(doc, set(only) if only is not None else None)
    sums = plan.timed(runs, gcode.machine_of(doc))
    with _lock:
        _last.update(key=key, runs=runs, sums=sums)
    return runs, sums


def paths(doc: dict[str, Any], only: list[str] | None = None) -> bytes:
    """For the preview: a JSON head, then a row (x, y, power, time) for each point. A jump is a row of power -1."""
    runs, sums = planned(doc, only)
    layers = [q["id"] for q in doc.get("layers") or []]
    rows, spans, clock, count = [], [], 0.0, 0
    for run in runs:
        points, far = run["points"], np.hypot(*(run["points"][1:] - run["points"][:-1]).T)
        clock += run["jump"]
        whole = max(float(far.sum()), 1e-12)
        when = clock + run["time"] * np.r_[0, np.cumsum(far)] / whole
        rows.append(np.c_[points, np.r_[-1, run["power"]], when])
        spans.append([count, len(points), layers.index(run["layer"]), run["step"]])
        count += len(points)
        clock += run["time"]
    data = np.concatenate(rows).astype("<f4") if rows else np.zeros((0, 4), "<f4")
    head = json.dumps({"count": len(data), "spans": spans, "sums": sums, "box": plan.frame(runs), "layers": layers}).encode()
    head += b" " * (-len(head) % 4)
    return len(head).to_bytes(4, "little") + head + data.tobytes()


def _shapes(body: dict[str, Any]) -> list[dict[str, Any]]:
    rows = body.get("shapes")
    if not isinstance(rows, list) or not rows:
        raise ValueError("choose something first")
    return rows


def _held() -> machine.Machine:
    if _machine is None:
        raise LookupError("no machine is connected")
    return _machine


def _run(body: dict[str, Any]) -> dict[str, Any]:
    """What is done with the machine."""
    global _machine
    what = body.get("what")
    if what == "ports":
        return {"ports": machine.ports()}
    if what == "connect":
        stop()
        made = machine.Machine(str(body.get("where") or ""), int(body.get("baud") or 115200), float(body.get("haste") or 1), **({"width": float(body.get("width") or 400), "height": float(body.get("height") or 400), "full": float(body.get("full") or 1000)} if body.get("where") == "pretended" else {}))
        with _lock:
            _machine = made
        return made.status()
    if what == "status":
        return _machine.status(int(body.get("after") or 0)) if _machine is not None else {"connected": False}
    if what == "disconnect":
        stop()
        return {"connected": False}
    held = _held()
    if what == "start":
        doc = body.get("design") or {}
        runs, _ = planned(doc, body.get("only"))
        if not runs:
            raise ValueError("there is nothing to do: no shape lies on a layer that is put out")
        setup = gcode.machine_of(doc)
        if setup["dialect"] != "grbl":
            raise ValueError("the Lab drives machines with GRBL, grblHAL and FluidNC. For others, save the G-code")
        if (said := held.problems(float(setup["full"]))) and not body.get("anyway"):
            return {"problems": said}
        held.start(gcode.write(doc, runs), float(setup["full"]), True)
    elif what == "frame":
        doc = body.get("design") or {}
        held.start("\n".join(gcode.framing(doc, planned(doc, body.get("only"))[0], float(body.get("light") or 0), float(body.get("speed") or 100), bool(body.get("hull")))), float(gcode.machine_of(doc)["full"]), not body.get("light"))
    elif what == "jog":
        held.jog(float(body.get("x") or 0), float(body.get("y") or 0), float(body.get("z") or 0), float(body.get("speed") or 50), bool(body.get("to")))
    elif what == "send":
        held.send(str(body.get("line") or ""))
    elif what == "override":
        held.override(str(body.get("of")), int(body.get("change") or 0))
    elif what in ("home", "unlock", "zero", "jog_stop", "pause", "go_on", "stop"):
        getattr(held, what)()
    else:
        raise ValueError(f"unknown: {what!r}")
    return held.status(int(body.get("after") or 0))


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "list":
        return {"designs": names(), "folder": str(folder()), "extras": extras.KINDS, "dialects": gcode.DIALECTS, "machine": gcode.MACHINE, "step": plan.STEP, "ways": picture.WAYS, "reads": files.READS, "writes": files.WRITES, "asks": cards.ASKS, "library": cards.library(folder() / "materials.json"), "line": writing.LINE}
    if what == "fonts":
        return {"fonts": [writing.LINE, *writing.fonts()]}
    if what == "open":
        path = path_of(body.get("name"))
        if not path.is_file():
            raise LookupError(f"there is no drawing {path.name.removesuffix('.laser.json')!r}")
        doc = json.loads(path.read_text("utf-8"))
        if not isinstance(doc, dict) or doc.get("schema") != shapes.SCHEMA:
            raise ValueError(f"{path.name} is no laser drawing")
        return {"design": doc}
    if what == "forget":
        path_of(body.get("name")).unlink(missing_ok=True)
        return {"designs": names()}
    if what == "text":
        font = str(body.get("font") or writing.filled())
        return {"font": font, **writing.write(str(body.get("text") or ""), font, float(body.get("size") or 10), str(body.get("align") or "left"), float(body.get("spacing") or 0), float(body.get("leading") or 1.6), float(body.get("bend") or 0), bool(body.get("weld")))}
    if what == "extra":
        return {"parts": extras.make(str(body.get("kind")), body.get("answers"))}
    if what == "join":
        return {"paths": plan.joined(_shapes(body), str(body.get("how")))}
    if what == "offset":
        return {"paths": plan.offset(_shapes(body), float(body.get("far") or 0), str(body.get("corners") or "round"), bool(body.get("both")))}
    if what == "trace":
        held = body.get("picture") or {}
        dark = picture.tuned(picture.opened(held.get("data")), held.get("how") or {})
        return {"paths": picture.traced(dark, float(held["w"]), float(held["h"]), *(float(body.get(k, u)) for k, u in (("threshold", 50), ("smooth", 1), ("least", 2), ("lower", 0))), bool(body.get("line")))}
    if what == "nest":
        return nest.nest(body.get("parts") or [], body.get("sheet") or {}, float(body.get("gap") or 0), float(body.get("margin") or 0), int(body.get("turns") or 1))
    if what == "card":
        return {"design": cards.kerf(**(body.get("answers") or {})) if body.get("kind") == "kerf" else cards.card(**(body.get("answers") or {}))}
    if what == "library":
        return {"library": cards.keep(folder() / "materials.json", body.get("entry"), str(body.get("gone") or ""))}
    if what == "machine":
        return _run(body)
    doc = body.get("design")
    if not isinstance(doc, dict):
        raise ValueError(f"unknown: {what!r}")
    if what == "save":
        path = path_of(body.get("name"))
        if path.exists() and not body.get("over"):
            return {"exists": True}
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_text(json.dumps({**doc, "schema": shapes.SCHEMA}, ensure_ascii=False), encoding="utf-8")
        part.replace(path)
        return {"saved": str(path), "designs": names()}
    if what == "checks":
        return {"checks": check.checks(doc)}
    if what == "gcode":
        runs, _ = planned(doc, body.get("only"))
        if not runs:
            raise ValueError("there is nothing to do: no shape lies on a layer that is put out")
        return {"text": gcode.write(doc, runs, str(body.get("title") or ""))}
    raise ValueError(f"unknown: {what!r}")


def answer(what: str, body: dict[str, Any]) -> tuple[bytes, str]:
    """What is not JSON: (bytes, kind)."""
    if what == "paths":
        return paths(body.get("design") or {}, body.get("only")), "application/octet-stream"
    if what == "write":
        ending = str(body.get("ending"))
        return files.write(body.get("design") or {}, ending), {".svg": "image/svg+xml", ".pdf": "application/pdf"}.get(ending, "application/octet-stream")
    if what == "picture":                                        # how a picture will be engraved: a PNG, dark where it burns
        import io

        from PIL import Image
        held, step = body.get("picture") or {}, {**plan.STEP, **(body.get("step") or {})}
        gap = max(float(step["interval"]), float(held["w"]) / 1600, float(held["h"]) / 1600)
        dark = picture.sized(picture.opened(held.get("data")), round(float(held["w"]) / gap), round(float(held["h"]) / gap))
        made = picture.dots(dark, {**(step.get("picture") or {}), **(held.get("how") or {})}, 1 / gap)
        out = io.BytesIO()
        Image.fromarray((255 - np.clip(made, 0, 1) * 255).astype(np.uint8), "L").save(out, "PNG")
        return out.getvalue(), "image/png"
    raise ValueError(f"unknown: {what!r}")
