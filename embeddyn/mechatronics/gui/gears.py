"""The Lab's Gears workspace (static/gears.js): drives of gears, racks, planetary sets and pulleys (mechatronics/gears/).

A drive is ``<name>.gears.json`` in ``$EMBEDDYN_GEARS_DIR``, else ``~/.local/share/embeddyn/gears``."""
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

from ..gears import belts, drive, files, parts, solids, wizard

MOST_BYTES = 4 << 20
_lock = threading.Lock()
_meshes: "OrderedDict[str, bytes]" = OrderedDict()


def folder() -> Path:
    given = os.environ.get("EMBEDDYN_GEARS_DIR")
    return Path(given) if given else Path.home() / ".local" / "share" / "embeddyn" / "gears"


def path_of(name: Any) -> Path:
    text = str(name or "").strip()
    if not re.fullmatch(r"[^\W_][\w .,()+-]{0,79}", text):
        raise ValueError("a drive needs a name of letters, digits, spaces and . , ( ) + - _")
    return folder() / f"{text}.gears.json"


def names() -> list[str]:
    return sorted((p.name.removesuffix(".gears.json") for p in folder().glob("*.gears.json")), key=str.casefold) if folder().is_dir() else []


def read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise LookupError(f"there is no drive {path.name.removesuffix('.gears.json')!r}")
    doc = json.loads(path.read_text("utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != drive.SCHEMA:
        raise ValueError(f"{path.name} is no drive of gears")
    return doc


def mesh(name: str) -> bytes:
    with _lock:
        if name not in _meshes:
            raise LookupError("this body is not held any more")
        return _meshes[name]


def _keep(key: Any, make: Any) -> str:
    """The name of a body's triangles, which the page fetches once."""
    name = hashlib.sha256(repr(key).encode()).hexdigest()[:20]
    with _lock:
        if name in _meshes:
            _meshes.move_to_end(name)
            return name
    data = make().astype("<f4").tobytes()
    with _lock:
        _meshes[name] = data
        while len(_meshes) > 2 * drive.MOST or sum(map(len, _meshes.values())) > 400 << 20 and len(_meshes) > 20:
            _meshes.popitem(last=False)
    return name


def _rings(shape: Any) -> list[list[float]]:
    return [[round(float(v), 4) for v in np.array(r.coords)[:-1].ravel()] for g in shapely.get_parts(shape) if g.geom_type == "Polygon" for r in (g.exterior, *g.interiors)]


def scene(doc: dict[str, Any], have: list[str]) -> dict[str, Any]:
    """What the page draws and says: bodies with their places and speeds, tables, notes. Or what is wrong, and with which part."""
    try:
        found = drive.solved(doc)
        rows, outlines = [], {}
        for one in found["rows"]:
            for q in drive.bodies(one):
                name = _keep(q["key"], lambda q=q: drive.triangles(q["body"]))
                if name not in have and name not in outlines:
                    flat = drive.flat(q["body"], one["made"]["mid"]) if one["kind"] != "bevel" else shapely.difference(shapely.Polygon(one["made"]["outline"]), q["body"]._open(0.05))
                    outlines[name] = _rings(flat)
                rows.append({"part": one["id"], "name": q["name"], "mesh": name, "m": [float(v) for v in one["frame"].ravel()], "at": [float(v) for v in one["at"]], "turn": float(q["turn"]), "spin": float(q["spin"]), "slide": float(q["slide"]), "pitch": float(one.get("rack_pitch", 0)), "orbit": q.get("orbit"), "r": files._pitch(one, q["name"])})
            if one["parent"] and one["mount"] == "coax" and one["join"]["one"]:
                over = next(o for o in found["rows"] if o["id"] == one["parent"])
                rows += _shoulder(one, over)
        loops = [_band(q, found) for q in found["belts"]]
        for group in drive.groups(found["rows"]):
            if len(group) > 1:
                drive.joined(group)                         # says now what an export would say later
    except drive.Wrong as error:
        return {"wrong": str(error), "part": error.part}
    return {"bodies": rows, "belts": loops, "outlines": outlines, "notes": found["notes"],
            "parts": {o["id"]: {"p": o["p"], "kind": o["kind"], "mount": o["mount"], "rpm": o["rpm"], "v": o["v"], "driver": o["driver"], "facts": drive.facts(o, found), "low": o["made"]["low"], "high": o["made"]["high"], "tip": o["made"]["tip"], "profile": o["made"]["size"].get("profile") if isinstance(o["made"].get("size"), dict) else None, "output": o.get("output"), "members": o.get("members"),
                                 "distance": next((q["distance"] for q in (*found["pairs"], *found["belts"]) if q["b"] == o["id"]), None)} for o in found["rows"]}}


def _shoulder(one: dict[str, Any], over: dict[str, Any]) -> list[dict[str, Any]]:
    """What joins two parts that are made in one piece, for the picture."""
    lower, upper = (over, one) if one["side"] == "above" else (one, over)
    gap = one["gap"]
    if gap <= 1e-6:
        return []
    small = min((over, one), key=lambda o: o["made"]["tip"])
    if one["join"]["fill"] == "teeth":
        slab = small["made"]["bodies"][0].slabs[-1 if small is lower else 0]
        ring = solids.turned(slab[3] if small is lower else slab[2], small["turn"])
    else:
        ring = solids.circle((one["join"]["d"] or 1.9 * min(over["made"]["foot"], one["made"]["foot"])) / 2)
    bore, _ = parts.bore_shape(over["p"])

    def make() -> np.ndarray:
        body = solids.Body()
        body.slab(0, gap, ring)
        if bore is not None:
            body.hole(-1, gap + 1, drive._spun(bore, over["turn"]))
        return body.triangles()
    name = _keep(("shoulder", gap, ring.tolist(), over["turn"], sorted(over["p"].items())), make)
    at = lower["at"] + lower["frame"] @ [0, 0, lower["made"]["high"]]
    return [{"part": one["id"], "name": "shoulder", "mesh": name, "m": [float(v) for v in one["frame"].ravel()], "at": [float(v) for v in at], "turn": 0.0, "spin": one["rpm"], "slide": 0.0, "pitch": 0.0, "orbit": None, "r": 0.0}]


def _band(q: dict[str, Any], found: dict[str, Any]) -> dict[str, Any]:
    one = next(o for o in found["rows"] if o["id"] == q["a"])
    s = one["made"]["size"]
    toothed = one["kind"] == "timing"
    wide = one["p"]["belt_width"] if toothed else s["width"]
    # a toothed belt lies on the teeth, its pitch line u above them; the others lie around theirs
    shape = belts.band(*q["r"], q["distance"], q["angle"], s["u"] if toothed else s["back"], max(0.1, s["back"] - s["u"]) if toothed else s["back"])

    def make() -> np.ndarray:
        rings = [np.array(r.coords)[:-1] for r in (shape.exterior, *shape.interiors)]
        body = parts._Ring(rings[0][::-1] if not shape.exterior.is_ccw else rings[0])
        body.slab(-wide / 2, wide / 2, rings[1] if shape.interiors[0].is_ccw else rings[1][::-1])
        return body.triangles()
    return {"a": q["a"], "b": q["b"], "r": q["r"], "length": q["length"], "whole": q.get("whole"), "mesh": _keep(("band", q["r"], q["distance"], q["angle"], wide, s["u"], s["back"]), make), "m": [float(v) for v in one["frame"].ravel()], "at": [float(v) for v in one["at"] + one["frame"] @ [0, 0, one["made"]["mid"]]], "rings": _rings(shape)}


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "list":
        return {"drives": names(), "folder": str(folder()), "kinds": parts.KINDS, "starts": parts.STARTS, "fields": parts.FIELDS, "new": drive.new(), "mates": drive.MATES, "same": drive.SAME, "keys": parts.KEYS, "nuts": parts.NUTS, "writes": files.WRITES, "belts": {k: {"title": v["title"], "load": bool(v["pull"])} for k, v in belts.PROFILES.items()}, "types": belts.TYPES, "vees": {k: v["title"] for k, v in belts.VEES.items()}, "modules": wizard.MODULES}
    if what == "open":
        return {"design": read(path_of(body.get("name")))}
    if what == "forget":
        path_of(body.get("name")).unlink(missing_ok=True)
        return {"drives": names()}
    if what == "plans":
        return {"plans": wizard.plans(str(body.get("kind")), body.get("ask") or {})}
    doc = body.get("design")
    if not isinstance(doc, dict):
        raise ValueError(f"unknown: {what!r}")
    if what == "scene":
        return scene(doc, body.get("have") or [])
    if what == "save":
        path = path_of(body.get("name"))
        if path.exists() and not body.get("over"):
            return {"exists": True}
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_text(json.dumps({**doc, "schema": drive.SCHEMA, "name": path.name.removesuffix(".gears.json")}, ensure_ascii=False, indent=1), encoding="utf-8")
        part.replace(path)
        return {"saved": str(path), "drives": names()}
    if what == "print":                                         # the bodies, for the plate of the Slicer
        from . import slicer
        made = []
        for q in files.solids_of(drive.solved(doc), body.get("only")):
            made += [slicer._kept(q["name"], q["mesh"])] * len(q["places"])
        return {"bodies": made}
    raise ValueError(f"unknown: {what!r}")


def answer(body: dict[str, Any]) -> tuple[bytes, str]:
    """A file of the drive: (bytes, its name)."""
    return files.write(body.get("design") or {}, str(body.get("ending")), body.get("only"), bool(body.get("plain")))


__all__ = ["answer", "do", "folder", "mesh", "names", "path_of", "read", "scene"]
