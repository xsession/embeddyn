"""The Lab's Watch workspace (static/watchmaker.js): mechanical watches (mechatronics/watch/).

A watch is ``<name>.watch.json`` in ``$EMBEDDYN_WATCH_DIR``, else ``~/.local/share/embeddyn/watches``."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

import numpy as np
import shapely

from ..watch import bodies, design, files, physics, timing, wizard
from ..watch.escapement import RAD

MOST_BYTES = timing.MOST
_lock = threading.Lock()
_meshes: "OrderedDict[str, bytes]" = OrderedDict()


def folder() -> Path:
    given = os.environ.get("EMBEDDYN_WATCH_DIR")
    return Path(given) if given else Path.home() / ".local" / "share" / "embeddyn" / "watches"


def path_of(name: Any) -> Path:
    text = str(name or "").strip()
    if not re.fullmatch(r"[^\W_][\w .,()+-]{0,79}", text):
        raise ValueError("a watch needs a name of letters, digits, spaces and . , ( ) + - _")
    return folder() / f"{text}.watch.json"


def names() -> list[str]:
    return sorted((p.name.removesuffix(".watch.json") for p in folder().glob("*.watch.json")), key=str.casefold) if folder().is_dir() else []


def read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise LookupError(f"there is no watch {path.name.removesuffix('.watch.json')!r}")
    doc = json.loads(path.read_text("utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != design.SCHEMA:
        raise ValueError(f"{path.name} is no watch")
    return doc


def mesh(name: str) -> bytes:
    with _lock:
        if name not in _meshes:
            raise LookupError("this body is not held any more")
        return _meshes[name]


def _keep(part: dict[str, Any]) -> str:
    """The name of a part's triangles, which the page fetches once. It follows from the shape, so a part that stays as it is keeps its name."""
    shape = part["shape"]()
    key = b"".join(np.array(q[:2]).tobytes() + shapely.to_wkb(q[2]) for q in shape) if isinstance(shape, list) else shape.tobytes()
    name = hashlib.sha256(key).hexdigest()[:20]
    with _lock:
        if name in _meshes:
            _meshes.move_to_end(name)
            return name
    data = bodies.mesh(part).astype("<f4").tobytes()
    with _lock:
        _meshes[name] = data
        while len(_meshes) > 600:
            _meshes.popitem(last=False)
    return name


STATE = ("wound", "position", "warm", "beat_error", "unbalance", "unbalance_at", "stuck", "dry", "index")


def _plain(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _plain(q) for k, q in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(q) for q in v]
    if isinstance(v, np.ndarray):
        return _plain(v.tolist())
    return float(v) if isinstance(v, (np.floating, np.integer)) else v


def scene(doc: dict[str, Any]) -> dict[str, Any]:
    """What the page draws and says. Or what is wrong, and with which setting."""
    try:
        watch = design.Watch(doc)
        now = watch.at()
        made = bodies.made(watch)
        course = watch.reserve(40)
        day = watch.day()
    except design.Wrong as error:
        return {"wrong": str(error), "field": error.field}
    lever, rows = watch.lever, []
    for q in made["parts"]:
        rows.append({**{k: q.get(k) for k in ("name", "title", "layer", "metal", "places", "turns", "hand", "clear", "bought")}, "mesh": _keep(q)})
    b = now["balance"]
    hang = [{"position": k, "title": v[0], "amplitude": (f := watch.at(position=k))["amplitude"] and f["amplitude"] / RAD, "rate": f["rate"]} for k, v in physics.POSITIONS.items()]
    warm = [[t, watch.at(warm=t)["rate"]] for t in range(0, 46, 5)]
    return _plain({"parts": rows, "spring": made["spring"], "radius": made["radius"], "low": made["low"], "high": made["high"], "noon": made["noon"], "gamma": made["gamma"], "at": made["at"],
                   "beat": {"hz": watch.train["hz"], "amplitude": now["amplitude"], "rate": now["rate"], "off": b.off, "pin": lever.pin, "to_balance": lever.made["to_balance"], "swing": lever.made["swing"], "lift": b.lift,
                            "start": lever.table()[0]["start"], "table": [{"lever": q["lever"], "wheel": q["wheel"]} for q in lever.table()], "sounds": b.beats},
                   "turns": {"escape": watch.train["escape"]}, "facts": design.facts(watch, now, course), "notes": design.notes(watch, now), "positions": hang, "warm": warm, "course": course, "day": day, "heard": watch.heard(), "strip": timing.strip(watch, 30)})


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "list":
        return {"watches": names(), "folder": str(folder()), "fields": design.FIELDS, "groups": design.GROUPS, "layers": bodies.LAYERS, "examples": list(design.EXAMPLES), "new": design.new(), "writes": files.WRITES, "beats": wizard.BEATS, "heard": timing.BEATS, "state": STATE}
    if what == "open":
        return {"design": read(path_of(body.get("name")))}
    if what == "example":
        if body.get("name") not in design.EXAMPLES:
            raise LookupError("there is no such example")
        return {"design": design.example(body["name"])}
    if what == "forget":
        path_of(body.get("name")).unlink(missing_ok=True)
        return {"watches": names()}
    doc = body.get("design")
    if not isinstance(doc, dict):
        raise ValueError(f"unknown: {what!r}")
    if what == "scene":
        return scene(doc)
    if what == "plans":
        return {"plans": wizard.plans(body.get("ask") or {}, doc.get("settings"))}
    if what == "arrange":
        return {"settings": design.arranged(design.Watch(doc))}
    if what == "fit":
        return {"settings": design.fitted(doc.get("settings") or {}, float(body.get("degrees") or 300))}
    if what == "regulate":
        return {"settings": {"index": design.Watch(doc).regulated()}}
    if what == "save":
        path = path_of(body.get("name"))
        if path.exists() and not body.get("over"):
            return {"exists": True}
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_text(json.dumps({**doc, "schema": design.SCHEMA, "name": path.name.removesuffix(".watch.json")}, ensure_ascii=False, indent=1), encoding="utf-8")
        part.replace(path)
        return {"saved": str(path), "watches": names()}
    raise ValueError(f"unknown: {what!r}")


def answer(body: dict[str, Any]) -> tuple[bytes, str]:
    """A file of the watch: (bytes, its name)."""
    return files.write(body.get("design") or {}, str(body.get("ending")), body.get("only"), body.get("scale") or 1)


def listen(data: bytes, query: dict[str, str]) -> dict[str, Any]:
    """What a recording of a real watch tells."""
    beats = query.get("beats") or ""
    return _plain(timing.listen(data, float(query.get("lift") or 52), int(beats) if beats.isdigit() and 3600 <= int(beats) <= 72000 else None))


__all__ = ["answer", "do", "folder", "listen", "mesh", "names", "path_of", "read", "scene"]
