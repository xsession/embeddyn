"""The copper of a KiCad board by nets, from its file (KiCad 6 to 10) or from the plugin. Millimetres, y up.

A board is: ``stack`` from top to bottom (copper: ``copper``, ``t``; plastic: ``h``, ``er``, ``tand``), ``tracks`` (net, layer, w,
points), ``vias`` (net, x, y, d, drill, top, bottom), ``pads`` (net, ref, number, value, footprint, layers, x, y, points, drill),
``areas`` (net, layer, points, holes) and ``classes`` (name to track width, pair width and gap, clearance).
"""
from __future__ import annotations

import fnmatch
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ...mechatronics.exact3d.kicad_pcb import _arc3, _turn
from ...mechatronics.importer.kicad_netlist import _child, _children, _value, parse_sexpr

Point = tuple[float, float]
GROUND = re.compile(r"(^|[/_\-.])(A|D|P|S|RF|CH|C)?(GND|VSS)([AD\d_\-]|$)|^EARTH$", re.I)
SUPPLY = re.compile(r"(^|/)([+\-]\d+([.,V]\d*)?V?\w*|\d+V\d*\w*|(\w+[_\-])?V(CC|DD|BUS|BAT|SYS|IN|OUT|REF|CORE|IO|TT|PP|DDA|DDIO|CCIO)\w*|PWR\w*|P\d+V\d+\w*)$", re.I)


class BoardError(ValueError):
    """What is wrong with the board or the question, for the person who asked."""


@dataclass
class Board:
    name: str
    stack: list[dict[str, Any]]
    tracks: list[dict[str, Any]] = field(default_factory=list)
    vias: list[dict[str, Any]] = field(default_factory=list)
    pads: list[dict[str, Any]] = field(default_factory=list)
    areas: list[dict[str, Any]] = field(default_factory=list)
    classes: dict[str, dict[str, Any]] = field(default_factory=dict)
    net_class: dict[str, str] = field(default_factory=dict)
    edges: list[list[Point]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    path: str = ""

    def __post_init__(self) -> None:
        self.copper = [r["copper"] for r in self.stack if "copper" in r]
        self.depth, z = {}, 0.0                                            # the middle of each copper layer below the top, mm
        for r in self.stack:
            t = r["t"] if "copper" in r else r["h"]
            if "copper" in r:
                self.depth[r["copper"]] = z + t / 2
            z += t
        self.thickness = z

    def nets(self) -> list[str]:
        return sorted({x["net"] for x in (*self.tracks, *self.vias, *self.pads, *self.areas) if x["net"]})

    def of(self, net: str) -> dict[str, list[dict[str, Any]]]:
        if not hasattr(self, "_by"):
            self._by: dict[str, dict[str, list[dict[str, Any]]]] = {}
            for kind in ("tracks", "vias", "pads", "areas"):
                for x in getattr(self, kind):
                    self._by.setdefault(x["net"], {"tracks": [], "vias": [], "pads": [], "areas": []})[kind].append(x)
        return self._by.get(net) or {"tracks": [], "vias": [], "pads": [], "areas": []}

    def box(self) -> tuple[float, float, float, float]:
        points = [p for x in (*self.tracks, *self.areas, *self.pads) for p in x["points"]] + [p for e in self.edges for p in e]
        if not points:
            raise BoardError("the board has no copper")
        q = np.array(points)
        return (*map(float, q.min(0)), *map(float, q.max(0)))


def is_ground(net: str) -> bool:
    return bool(GROUND.search(net))


def is_supply(net: str) -> bool:
    return not is_ground(net) and bool(SUPPLY.search(net))


# -- the file ----------------------------------------------------------------------------------------------------------------------
def _nums(node: Any) -> list[float]:
    out = []
    for v in (node or [])[1:]:
        try:
            out.append(float(v))
        except (TypeError, ValueError):
            pass
    return out


def _at(node: Any) -> tuple[float, float, float]:
    v = [*_nums(node), 0.0, 0.0, 0.0]
    return v[0], -v[1], v[2]


def _points(node: Any) -> list[Point]:
    """A ``pts`` list, with arcs as short straight pieces."""
    out: list[Point] = []
    for item in (node or [])[1:]:
        if item[0] == "xy":
            out.append(_at(item)[:2])
        elif item[0] == "arc":
            out += _arc3(*(_at(_child(item, k))[:2] for k in ("start", "mid", "end")))
    return out


def _stack(tree: Any, copper: list[str], notes: list[str]) -> list[dict[str, Any]]:
    setup = _child(tree, "setup")
    rows: list[dict[str, Any]] = []
    for layer in _children(_child(setup, "stackup") or [""], "layer") if setup else []:
        name, kind = str(layer[1]), _value(layer, "type")
        if name in copper:
            rows.append({"copper": name, "t": (_nums(_child(layer, "thickness")) or [0.035])[0] or 0.035})
            continue
        if name.startswith("dielectric") or kind in ("core", "prepreg"):
            part: dict[str, Any] = {"h": 0.0, "er": 4.5, "tand": 0.02}      # KiCad writes sublayers one after the other in the same list
            for item in [*layer[2:], "addsublayer"]:
                if item == "addsublayer":
                    if part["h"] > 0:
                        rows.append(part)
                    part = {"h": 0.0, "er": 4.5, "tand": 0.02}
                elif isinstance(item, list) and item and item[0] in ("thickness", "epsilon_r", "loss_tangent"):
                    part[{"thickness": "h", "epsilon_r": "er", "loss_tangent": "tand"}[item[0]]] = (_nums(item) or [0.0])[0]
        elif name in ("F.Mask", "B.Mask") and _nums(_child(layer, "thickness")):
            rows.append({"mask": name, "h": _nums(_child(layer, "thickness"))[0], "er": (_nums(_child(layer, "epsilon_r")) or [3.3])[0], "tand": (_nums(_child(layer, "loss_tangent")) or [0.02])[0]})
    if [r["copper"] for r in rows if "copper" in r] == copper and any("h" in r and "mask" not in r for r in rows):
        return rows
    thick = (_nums(_child(_child(tree, "general") or [""], "thickness")) or [1.6])[0]
    notes.append(f"The board has no stackup: {thick:g} mm of FR-4 (εr 4.5) in {max(len(copper) - 1, 1)} equal parts is taken. Impedances are only as good as "
                 "this guess. Fill it in in KiCad: Board Setup > Physical Stackup.")
    return even_stack(copper, thick)


def even_stack(copper: list[str], thick: float) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i, name in enumerate(copper):
        if i:
            out.append({"h": max(thick - 0.035 * len(copper), 0.1) / (len(copper) - 1), "er": 4.5, "tand": 0.02})
        out.append({"copper": name, "t": 0.035})
    return out


def _pad_outline(pad: Any, centre: Point, angle: float) -> list[Point]:
    kind = str(pad[3]) if len(pad) > 3 else "rect"
    w, h = ([*_nums(_child(pad, "size")), 0.5, 0.5])[:2]
    if kind == "custom":
        around = [p for poly in _children(_child(pad, "primitives") or [""], "gr_poly") for p in _points(_child(poly, "pts"))]
        if around:                                                          # the pad's reach is what counts here
            q = np.array([*around, (-w / 2, -h / 2), (w / 2, h / 2)])
            (a, b), (c, d) = q.min(0), q.max(0)
            return _turn([(a, b), (c, b), (c, d), (a, d)], centre, angle)
    if kind in ("circle", "oval"):
        r, n = min(w, h) / 2, 8
        dx, dy = w / 2 - r, h / 2 - r
        ring = [((dx if math.cos(a) > 0 else -dx) + r * math.cos(a), (dy if math.sin(a) > 0 else -dy) + r * math.sin(a)) for a in (math.pi * (2 * k + 1) / (2 * n) for k in range(2 * n))]
        return _turn(ring, centre, angle)
    return _turn([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], centre, angle)


def _pad_layers(pad: Any, copper: list[str]) -> list[str]:
    out: list[str] = []
    for name in (_child(pad, "layers") or [])[1:]:
        if name == "*.Cu":
            return list(copper)
        if name == "F&B.Cu":
            out += [copper[0], copper[-1]]
        elif name in copper:
            out.append(name)
    return list(dict.fromkeys(out))


def read(path: str | Path) -> Board:
    path = Path(path).expanduser()
    if path.suffix != ".kicad_pcb":
        raise BoardError(f"{path.name or 'This'} is not a KiCad board: choose a .kicad_pcb file")
    try:
        tree = parse_sexpr(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise BoardError(f"cannot read {path}: {getattr(error, 'strerror', None) or error}") from error
    if not tree or tree[0] != "kicad_pcb":
        raise BoardError(f"{path.name} is not a KiCad board")
    names = {str(n[1]): str(n[2]) for n in _children(tree, "net") if len(n) > 2}

    def net(item: Any) -> str:
        node = _child(item, "net")
        if not node or len(node) < 2:
            return _value(item, "net_name")
        return str(node[2]) if len(node) > 2 else names.get(str(node[1]), "" if str(node[1]).isdigit() else str(node[1]))       # KiCad 10 writes the name itself

    notes: list[str] = []
    copper = [str(r[1]) for r in (_child(tree, "layers") or [])[1:] if isinstance(r, list) and len(r) > 1 and str(r[1]).endswith(".Cu")]
    inner = sorted((c for c in copper if c.startswith("In")), key=lambda c: int(re.sub(r"\D", "", c) or 0))
    copper = [c for c in ("F.Cu", *inner, "B.Cu") if c in copper]
    if not copper:
        raise BoardError(f"{path.name} names no copper layers")
    b = Board(path.stem, _stack(tree, copper, notes), notes=notes, path=str(path))
    for s in _children(tree, "segment"):
        b.tracks.append({"net": net(s), "layer": _value(s, "layer"), "w": (_nums(_child(s, "width")) or [0.0])[0], "points": [_at(_child(s, "start"))[:2], _at(_child(s, "end"))[:2]]})
    for s in _children(tree, "arc"):
        b.tracks.append({"net": net(s), "layer": _value(s, "layer"), "w": (_nums(_child(s, "width")) or [0.0])[0], "points": _arc3(*(_at(_child(s, k))[:2] for k in ("start", "mid", "end")))})
    for v in _children(tree, "via"):
        x, y, _ = _at(_child(v, "at"))
        ends = [c for c in (_child(v, "layers") or [])[1:] if c in copper] or [copper[0], copper[-1]]
        at = sorted(copper.index(c) for c in ends)
        d = (_nums(_child(v, "size")) or [0.6])[0]
        b.vias.append({"net": net(v), "x": x, "y": y, "d": d, "drill": (_nums(_child(v, "drill")) or [d / 2])[0], "top": copper[at[0]], "bottom": copper[at[-1]]})
    for z in _children(tree, "zone"):
        if _child(z, "keepout") or not net(z):
            continue
        polygons = _children(z, "filled_polygon")
        if not polygons:
            notes.append(f"A zone of {net(z)} is not filled: press B in KiCad's PCB editor and save, so that its copper counts.")
        for p in polygons:
            layer = _value(p, "layer") or _value(z, "layer")
            around = _points(_child(p, "pts"))
            if layer in copper and len(around) > 2:
                b.areas.append({"net": net(z), "layer": layer, "points": around, "holes": []})
    for f in _children(tree, "footprint") + _children(tree, "module"):
        x, y, angle = _at(_child(f, "at"))
        texts = {str(t[1]).capitalize(): str(t[2]) for t in (*_children(f, "fp_text"), *_children(f, "property")) if len(t) > 2 and isinstance(t[2], str)}
        for pad in _children(f, "pad"):
            layers = _pad_layers(pad, copper)
            if not layers:
                continue
            px, py, turn = _at(_child(pad, "at"))
            centre = _turn([(px, py)], (x, y), angle)[0]
            b.pads.append({"net": net(pad), "ref": texts.get("Reference", ""), "value": texts.get("Value", ""), "footprint": str(f[1]) if isinstance(f[1], str) else "", "number": str(pad[1]),
                           "layers": layers, "x": centre[0], "y": centre[1], "drill": max(_nums(_child(pad, "drill")) or [0.0]), "points": _pad_outline(pad, centre, turn)})
    for kind in ("gr_line", "gr_arc", "gr_rect", "gr_poly", "gr_circle"):
        for g in _children(tree, kind):
            if _value(g, "layer") != "Edge.Cuts":
                continue
            if kind == "gr_poly":
                line = _points(_child(g, "pts"))
                b.edges.append([*line, *line[:1]])
            elif kind == "gr_circle":
                (cx, cy, _), (ex, ey, _) = _at(_child(g, "center")), _at(_child(g, "end"))
                r = math.hypot(ex - cx, ey - cy)
                b.edges.append([(cx + r * math.cos(k * math.pi / 24), cy + r * math.sin(k * math.pi / 24)) for k in range(49)])
            elif kind == "gr_arc" and _child(g, "mid"):
                b.edges.append(_arc3(*(_at(_child(g, k))[:2] for k in ("start", "mid", "end"))))
            else:
                (ax, ay, _), (cx, cy, _) = _at(_child(g, "start")), _at(_child(g, "end"))
                b.edges.append([(ax, ay), (cx, ay), (cx, cy), (ax, cy), (ax, ay)] if kind == "gr_rect" else [(ax, ay), (cx, cy)])
    _classes(b, path.with_suffix(".kicad_pro"))
    return b


def _classes(b: Board, project: Path) -> None:
    """The net classes, which KiCad keeps in the project file beside the board."""
    try:
        settings = json.loads(project.read_text(encoding="utf-8")).get("net_settings") or {}
    except (OSError, ValueError, AttributeError):
        return
    for c in settings.get("classes") or []:
        b.classes[str(c.get("name"))] = {k: c.get(k) for k in ("track_width", "diff_pair_width", "diff_pair_gap", "clearance")}
    given = settings.get("netclass_assignments") or {}
    patterns = [(str(p.get("pattern")), str(p.get("netclass"))) for p in settings.get("netclass_patterns") or []]
    for n in b.nets():
        said = given.get(n)
        name = said[0] if isinstance(said, list) and said else said if isinstance(said, str) else next((c for p, c in patterns if fnmatch.fnmatchcase(n, p) or p == n), "")
        if name:
            b.net_class[n] = name


# -- from the plugin -----------------------------------------------------------------------------------------------------------------
def from_plugin(body: dict[str, Any]) -> Board:
    """What ``kicad_plugin/copper.py`` read out of the running KiCad."""
    stack = [dict(r) for r in body.get("stackup") or []]
    copper, notes = [r["copper"] for r in stack if "copper" in r], []
    if not copper or not any(r.get("h") for r in stack):
        copper = copper or ["F.Cu", "B.Cu"]
        stack = even_stack(copper, 1.6)
        notes.append("The board has no stackup: 1.6 mm of FR-4 (εr 4.5) is taken. Fill it in in KiCad: Board Setup > Physical Stackup.")
    for r in stack:
        if "copper" in r:
            r["t"] = r.get("t") or 0.035
        else:
            r["er"], r["tand"] = r.get("er") or 4.5, r.get("tand") or 0.0
    stack = [r for r in stack if "copper" in r or r.get("h")]
    pairs = lambda points: [(float(x), float(y)) for x, y in points]                                      # noqa: E731
    b = Board(Path(str(body.get("name") or "board")).stem, stack, notes=notes, path=str(body.get("path") or ""))
    b.tracks = [{**t, "net": t.get("net") or "", "points": pairs(t["points"])} for t in body.get("tracks") or [] if t.get("layer") in copper and len(t["points"]) > 1]
    b.vias = [{**v, "net": v.get("net") or "", "top": v.get("top") if v.get("top") in copper else copper[0], "bottom": v.get("bottom") if v.get("bottom") in copper else copper[-1]} for v in body.get("vias") or []]
    b.areas = [{**a, "net": a.get("net") or "", "points": pairs(a["points"]), "holes": [pairs(o) for o in a.get("holes") or []]} for a in body.get("areas") or [] if a.get("layer") in copper]
    seen: dict[tuple[Any, ...], dict[str, Any]] = {}
    for p in body.get("pads") or []:
        around = pairs(p["points"])
        if p.get("layer") not in copper or len(around) < 3:
            continue
        q = np.array(around)
        x, y = map(float, (q.min(0) + q.max(0)) / 2)
        key = (p.get("ref"), p.get("number"), round(x, 2), round(y, 2))
        if key in seen:                                                     # on both sides: a plated hole through all layers
            seen[key]["layers"] = list(copper)
            seen[key]["drill"] = seen[key]["drill"] or float(min(np.ptp(q, 0))) / 2
            continue
        seen[key] = {"net": p.get("net") or "", "ref": p.get("ref") or "", "value": p.get("value") or "", "footprint": p.get("footprint") or "", "number": str(p.get("number") or ""), "layers": [p["layer"]], "x": x, "y": y, "drill": 0.0, "points": around}
    b.pads = list(seen.values())
    b.edges = [pairs(e) for e in body.get("edges") or []]
    b.net_class = {str(k): str(v) for k, v in (body.get("net_class") or {}).items()}
    b.classes = dict(body.get("classes") or {})
    if not (b.tracks or b.areas):
        raise BoardError("the board has no tracks and no filled zones yet")
    return b


# -- copper as pixels ----------------------------------------------------------------------------------------------------------------
class Raster:
    """Polygons on a grid: which cell centres lie in them. Even-odd, so KiCad's zones with slits to their holes come out right."""

    def __init__(self, box: tuple[float, float, float, float], cell: float) -> None:
        self.cell, self.x0, self.y0 = cell, box[0] - cell, box[1] - cell
        self.nx, self.ny = int((box[2] - self.x0) / cell) + 3, int((box[3] - self.y0) / cell) + 3

    def fill(self, rings: list[list[Point]]) -> np.ndarray:
        flips = np.zeros((self.ny, self.nx + 1), np.int32)
        for ring in rings:
            q = (np.array(ring) - (self.x0, self.y0)) / self.cell - 0.5            # in cells; centres on whole numbers
            for (ax, ay), (bx, by) in zip(q, np.roll(q, -1, 0)):
                if ay == by:
                    continue
                if ay > by:
                    ax, ay, bx, by = bx, by, ax, ay
                rows = np.arange(max(math.ceil(ay), 0), min(math.ceil(by), self.ny))
                cols = np.clip(np.ceil(ax + (rows - ay) * (bx - ax) / (by - ay)), 0, self.nx).astype(int)
                flips[rows, cols] += 1
        return (np.cumsum(flips[:, :-1], 1) % 2).astype(bool)

    def index(self, x: Any, y: Any) -> tuple[np.ndarray, np.ndarray]:
        i = np.clip(((np.asarray(x) - self.x0) / self.cell).astype(int), 0, self.nx - 1)
        j = np.clip(((np.asarray(y) - self.y0) / self.cell).astype(int), 0, self.ny - 1)
        return j, i


def inside(point: Point, ring: list[Point]) -> bool:
    x, y = point
    odd = False
    for (ax, ay), (bx, by) in zip(ring, [*ring[1:], ring[0]]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            odd = not odd
    return odd
