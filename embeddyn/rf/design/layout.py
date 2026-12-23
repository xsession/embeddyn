"""The copper of a microstrip design: from the schematic's lines to shapes, and to KiCad, DXF, Gerber and an openEMS model.

The parts are laid end to end from port 1. A line's branches alternate sides; a line that closes a loop is bent so that both its ends meet
and its length stays. What the layout editor changes is kept in the design, in millimetres and degrees::

    layout:
      parts:
        TL2: {bend: 90}                                   # turned against the way it would go; what hangs on it follows
        TL3: {at: [12.0, 3.5, 90]}                        # put down: a line's first end and direction, a part's middle and turn
        TL4: {corners: [{at: 5, turn: 90}]}               # bent 5 mm from its first end, counted along the middle, corners mitred
        C1: {footprint: "0603"}
        Q1: {pads: [{pin: 1, x: 0, y: 0, w: 1, h: 0.6}]}  # pin: which of the part's nodes, from 1
      copper: [{id: patch1, points: [[0, 0], [2, 0], [2, 1]]}]
      vias: [{id: v1, x: 1, y: 2, d: 0.3}]
      clearance: 0.1
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

from .circuit import GROUND, Circuit, DesignError
from .units import engineering

LINES = {"MLIN", "MLOC", "MLSC", "MCLIN"}
#: Parts that are soldered down: they get pads. Ideal lines, cables and supplies have no copper here.
SOLDERED = {"R", "L", "C", "XFMR", "ATT", "AMP", "SNP", "D", "NPN", "FET"}
VIA = 0.3e-3
GROUND_NET = "gnd"
NEAR = 1e-6
MAX_COPPER = 400
#: Chip sizes: pad length, pad width and the gap between the pads, in mm.
CHIPS = {"0201": (0.46, 0.4, 0.18), "0402": (0.5, 0.6, 0.4), "0603": (0.8, 0.95, 0.85), "0805": (1.025, 1.4, 0.8), "1206": (1.125, 1.75, 1.8)}
_SOT23 = [(-0.94, 0.95, 1.475, 0.6), (-0.94, -0.95, 1.475, 0.6), (0.94, 0.0, 1.475, 0.6)]
_SOT343 = [(-0.95, 0.65, 0.9, 0.5), (-0.95, -0.65, 0.9, 0.5), (0.95, -0.65, 0.9, 0.5), (0.95, 0.65, 0.9, 0.5)]
Point = tuple[float, float]


def footprint(name: str, kind: str, count: int) -> list[dict[str, float]]:
    """The pads of a named footprint, in mm: ``pin`` counts the part's nodes from 1."""
    if name in CHIPS and count == 2:
        long, wide, gap = CHIPS[name]
        return [{"pin": i + 1, "x": side * (gap + long) / 2, "y": 0.0, "w": long, "h": wide} for i, side in enumerate((-1, 1))]
    order = [2, 3, 1] if kind in ("NPN", "FET") else [1, 2, 3]                                    # base or gate, emitter or source, collector or drain
    if name == "SOT-23" and count == 3:
        pads = _SOT23
    elif name == "SOT-343" and count in (3, 4):
        pads, order = _SOT343, [2, 3, 1, 3] if kind in ("NPN", "FET") else [1, 2, 3, 4 if count == 4 else 2]
    elif name == "row":
        half = (count + 1) // 2
        pads = [(-1.5 if i < half else 1.5, (half - 1) / 2 - i if i < half else i - half - (count - half - 1) / 2, 0.9, 0.5) for i in range(count)]
        order = list(range(1, count + 1))
    else:
        raise DesignError(f"there is no footprint {name!r} for a part with {count} pins")
    return [{"pin": n, "x": x, "y": y, "w": w, "h": h} for n, (x, y, w, h) in zip(order, pads)]


def footprints(count: int) -> list[str]:
    return [*(CHIPS if count == 2 else ()), *(["SOT-23", "SOT-343"] if count == 3 else ["SOT-343"] if count == 4 else []), "row"]


# -- geometry ------------------------------------------------------------------------------------------------------------------------
def _area(p: list[Point]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, [*p[1:], p[0]])) / 2


def triangles(points: list[Point]) -> list[list[Point]]:
    """A simple polygon as triangles that turn left (ears are cut off one by one)."""
    p = [q for i, q in enumerate(points) if math.dist(q, points[i - 1]) > 1e-9]
    if len(p) < 3:
        return []
    if _area(p) < 0:
        p.reverse()
    if len(p) == 4 and all(_area([p[i - 2], p[i - 1], p[i]]) > 0 for i in range(4)):
        return [p]                                                                                 # a convex four-sided one stays whole
    out = []
    while len(p) > 3:
        for i in range(len(p)):
            ear = [p[i - 1], p[i], p[(i + 1) % len(p)]]
            size = _area(ear)
            if size > 0 and not any(q not in ear and all(_area([ear[k - 1], ear[k], q]) >= -1e-18 for k in range(3)) for q in p):
                out.append(ear)
                break
            if abs(size) <= 1e-18:
                break                                                                              # three in a row: the middle one goes
        else:
            return out                                                                             # it crosses itself
        p.pop(i)
    return [*out, p] if _area(p) > 0 else out


def _common(a: list[Point], b: list[Point]) -> float:
    """The area two convex shapes share."""
    out = a
    for p, q in zip(b, [*b[1:], b[0]]):
        side = [(q[0] - p[0]) * (v[1] - p[1]) - (q[1] - p[1]) * (v[0] - p[0]) for v in out]
        cut: list[Point] = []
        for i, v in enumerate(out):
            u, su, sv = out[i - 1], side[i - 1], side[i]
            if (su < 0) != (sv < 0):
                cut.append((u[0] + (v[0] - u[0]) * su / (su - sv), u[1] + (v[1] - u[1]) * su / (su - sv)))
            if sv >= 0:
                cut.append(v)
        out = cut
        if len(out) < 3:
            return 0.0
    return abs(_area(out))


def _apart(a: list[Point], b: list[Point]) -> float:
    """The distance between two convex shapes; 0 when they touch."""
    def split(p: list[Point], q: list[Point]) -> bool:
        return any(all((v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0]) < -1e-15 for w in q) for u, v in zip(p, [*p[1:], p[0]]))
    if not split(a, b) and not split(b, a):
        return 0.0

    def reach(p: Point, u: Point, v: Point) -> float:
        dx, dy = v[0] - u[0], v[1] - u[1]
        k = min(1.0, max(0.0, ((p[0] - u[0]) * dx + (p[1] - u[1]) * dy) / max(dx * dx + dy * dy, 1e-30)))
        return math.hypot(u[0] + k * dx - p[0], u[1] + k * dy - p[1])
    return min(reach(w, u, v) for p, q in ((a, b), (b, a)) for w in p for u, v in zip(q, [*q[1:], q[0]]))


def _distance(a: Mapping[str, Any], b: Mapping[str, Any], enough: float) -> float:
    """The gap between two pieces of copper, or something over ``enough`` when it is larger than that."""
    p, q = a["box"], b["box"]
    if max(q[0] - p[2], p[0] - q[2], q[1] - p[3], p[1] - q[3]) > enough:
        return math.inf
    return min((_apart(x, y) for x in a["cells"] for y in b["cells"]), default=math.inf)


def strip(line: list[Point], width: float, h: float, part: float | None = None) -> list[Point]:
    """The outline of a strip along ``line``; its corners are cut as Douville and James measured for the least reflection."""
    sides: tuple[list[Point], list[Point]] = ([], [])
    if part is None:
        part = 0.52 + 0.65 * math.exp(-1.35 * width / h)                                           # of the corner's diagonal
    head = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in zip(line, line[1:])]
    long = [math.dist(a, b) for a, b in zip(line, line[1:])]
    at = lambda p, turn, u, v: (p[0] + u * math.cos(turn) - v * math.sin(turn), p[1] + u * math.sin(turn) + v * math.cos(turn))     # noqa: E731
    for k, out in ((1, sides[0]), (-1, sides[1])):
        out.append(at(line[0], head[0], 0, k * width / 2))
        for i in range(1, len(line) - 1):
            turn = math.remainder(head[i] - head[i - 1], 2 * math.pi)
            if abs(turn) < 1e-6:
                continue
            back = k * width / 2 * math.tan(turn / 2)                                              # how far the two edges meet before the corner
            if back < 0:                                                                           # the outer side
                cut = min(2 * part * width * math.tan(abs(turn) / 2) if abs(turn) <= math.pi / 2 + 1e-9 else width, long[i - 1] * 0.9 - back, long[i] * 0.9 - back)
                out += [at(line[i], head[i - 1], -back - cut, k * width / 2), at(line[i], head[i], back + cut, k * width / 2)]
            else:
                out.append(at(line[i], head[i - 1], -back, k * width / 2))
        out.append(at(line[-1], head[-1], 0, k * width / 2))
    return [*sides[1], *reversed(sides[0])]


def _walk(at: Point, turn: float, length: float, corners: list[tuple[float, float]]) -> tuple[list[Point], float]:
    """The middle of a line that starts at ``at``: ``corners`` are (way along it, turn there)."""
    line, gone = [at], 0.0
    for where, angle in [*corners, (length, 0.0)]:
        step = where - gone
        line.append((line[-1][0] + step * math.cos(turn), line[-1][1] + step * math.sin(turn)))
        gone, turn = where, turn + angle
    return line, turn


# -- what the editor keeps -------------------------------------------------------------------------------------------------------------
def _number(v: Any, what: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError) as error:
        raise DesignError(f"layout: {what} is not a number") from error
    if not math.isfinite(x) or abs(x) > 1e4:
        raise DesignError(f"layout: {what} is out of range")
    return x


def _kept(design: Mapping[str, Any]) -> dict[str, Any]:
    raw = design.get("layout") or {}
    if not isinstance(raw, Mapping):
        raise DesignError("layout: parts, copper and vias")
    parts = {}
    for name, o in (raw.get("parts") or {}).items():
        o = o or {}
        kept: dict[str, Any] = {"bend": math.radians(_number(o.get("bend") or 0, f"{name}, bend"))}
        if o.get("at") is not None:
            if len(o["at"]) != 3:
                raise DesignError(f"layout: {name}, at: x, y and turn")
            x, y, turn = (_number(v, f"{name}, at") for v in o["at"])
            kept["at"] = (x / 1e3, y / 1e3, math.radians(turn))
        if o.get("corners"):
            kept["corners"] = sorted((_number(q.get("at"), f"{name}, corner") / 1e3, math.radians(_number(q.get("turn"), f"{name}, corner"))) for q in o["corners"][:40])
        if o.get("footprint"):
            kept["footprint"] = str(o["footprint"])
        if o.get("pads"):
            kept["pads"] = [{"pin": int(_number(q.get("pin", 1), f"{name}, pin")), **{k: _number(q.get(k, 0), f"{name}, pad {k}") for k in ("x", "y", "w", "h")}} for q in o["pads"][:64]]
            if any(q["w"] <= 0 or q["h"] <= 0 for q in kept["pads"]):
                raise DesignError(f"layout: {name}: a pad needs a width and a height")
        parts[str(name)] = kept
    copper, vias = list(raw.get("copper") or []), list(raw.get("vias") or [])
    if len(copper) > MAX_COPPER or len(vias) > MAX_COPPER:
        raise DesignError(f"layout: at most {MAX_COPPER} pieces of copper and as many vias")
    return {"parts": parts, "clearance": max(0.0, _number(raw.get("clearance", 0.1), "clearance")) / 1e3,
            "copper": [{"id": str(c.get("id") or f"copper{i + 1}"), "points": [(_number(x, "copper") / 1e3, _number(y, "copper") / 1e3) for x, y in (c.get("points") or [])[:400]]}
                       for i, c in enumerate(copper)],
            "vias": [{"id": str(v.get("id") or f"via{i + 1}"), "x": _number(v.get("x"), "via") / 1e3, "y": _number(v.get("y"), "via") / 1e3, "d": max(0.05, _number(v.get("d", 0.3), "via")) / 1e3}
                     for i, v in enumerate(vias)]}


class _Pen:
    def __init__(self) -> None:
        self.shapes: list[dict[str, Any]] = []
        self.vias: list[dict[str, Any]] = []
        self.pins: list[dict[str, Any]] = []
        self.parts: list[dict[str, Any]] = []

    def copper(self, points: Iterable[Point], name: str, net: str) -> dict[str, Any]:
        points = [(float(x), float(y)) for x, y in points]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        self.shapes.append({"part": name, "net": net, "points": points, "cells": triangles(points), "box": (min(xs), min(ys), max(xs), max(ys))})
        return self.shapes[-1]

    def pin(self, part: str, node: str, at: Point, turn: float, width: float, shape: dict[str, Any]) -> None:
        self.pins.append({"part": part, "node": node, "x": at[0], "y": at[1], "turn": turn, "w": width, "shape": shape})

    def via(self, at: Point, d: float, part: str = "", name: str = "") -> None:
        self.vias.append({"x": at[0], "y": at[1], "d": d, "part": part, **({"id": name} if name else {})})


def _offset(at: Point, turn: float, u: float, v: float = 0.0) -> Point:
    return at[0] + u * math.cos(turn) - v * math.sin(turn), at[1] + u * math.sin(turn) + v * math.cos(turn)


def _piece(points: list[Point], net: str) -> dict[str, Any]:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return {"net": net, "points": points, "cells": triangles(points), "box": (min(xs), min(ys), max(xs), max(ys))}


def _rect(at: Point, w: float, h: float, turn: float = 0.0) -> list[Point]:
    return [_offset(at, turn, a * w / 2, b * h / 2) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _share(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    """How much of the smaller one of two pieces lies under the other."""
    size = lambda s: sum(_area(q) for q in s["cells"])                                             # noqa: E731
    return sum(_common(x, y) for x in a["cells"] for y in b["cells"]) / max(min(size(a), size(b)), 1e-18)


def build(c: Circuit) -> dict[str, Any]:
    """The copper: shapes, vias and ports in metres, where each part lies, and what does not fit together."""
    kept = _kept(c.design)
    inner = {p["nodes"][1]: p["nodes"][0] for p in c.parts if p["id"].endswith(".rb")}             # a base resistance is inside its transistor
    parts = [{**p, "nodes": [inner.get(n, n) for n in p["nodes"]]} for p in c.parts if not p["id"].endswith(".rb")]
    if not any(p["type"] in LINES or p["type"] in SOLDERED for p in parts) and not kept["copper"]:
        raise DesignError("the layout is made from microstrip and soldered parts; turn the ideal lines into microstrip first")
    if not c.ports:
        raise DesignError("the layout starts at port 1, and there is none")
    pen, notes, sub, checks = _Pen(), [], c.substrate, []
    start = c.nodes[c.ports[0][0]]
    place: dict[str, tuple[Point, float]] = {start: ((0.0, 0.0), 0.0)}
    ways: dict[str, int] = {}
    open_, done, bare = [start], set(), {start}
    width_at: dict[str, float] = {}
    for p in parts:
        if p["type"] in LINES:
            for n in p["nodes"]:
                width_at[n] = max(width_at.get(n, 0.0), p["w"])
    grounded = lambda n: n in GROUND                                                               # noqa: E731

    def direction(node: str, branch: bool) -> float:
        """Straight on for the main line, then the two sides in turn."""
        base, count = place[node][1], ways.get(node, 0)
        ways[node] = count + 1
        if not branch and count == 0:
            return base
        ways[node] = max(ways[node], 1)
        k = ways.setdefault(node + "/side", 0)
        ways[node + "/side"] = k + 1
        return base + (math.pi / 2 if k % 2 == 0 else -math.pi / 2)

    def reach(node: str, at: Point, turn: float) -> None:
        if node not in place:
            place[node] = (at, turn)
            open_.append(node)

    def moved(node: str, at: Point, turn: float) -> None:
        """The first copper at the start: a part that was put down takes the port along."""
        if node in bare:
            bare.discard(node)
            place[node] = (at, turn)

    def line(p: dict[str, Any], node: str, o: dict[str, Any]) -> None:
        """A line or a stub. It is described from its first node on, whichever end was reached first."""
        ends, length, width = p["nodes"], p["l"], p["w"]
        corners = [q for q in o.get("corners", ()) if 0 < q[0] < length]
        back = len(ends) == 2 and node == ends[1] and node != ends[0]
        if o.get("at"):
            begin, turn = o["at"][:2], o["at"][2]
            middle, far = _walk(begin, turn, length, corners)
        else:
            turn = direction(node, len(ends) == 1) + o.get("bend", 0.0)
            begin = place[node][0]
            other = ends[0] if back else ends[1] if len(ends) == 2 else None
            if other in place and other != node and not corners and not o.get("bend") and not grounded(other):
                closed = _close(begin, place[other][0], length, width, [q for s in pen.shapes for q in s["points"]])
                if closed is None:
                    gap = math.dist(begin, place[other][0]) - length
                    checks.append({"kind": "open", "part": p["id"], "x": place[other][0][0], "y": place[other][0][1],
                                   "text": f"{p['id']} closes a loop but is {gap * 1e3:.2f} mm too short to reach node {other}: move or bend the lines around it"})
                else:
                    middle = closed
                    if back:
                        middle.reverse()
                    finish(p, middle, node)
                    return
            if back:
                middle, far = _walk(begin, turn, length, [(length - a, -b) for a, b in reversed(corners)])
                middle.reverse()
            else:
                middle, far = _walk(begin, turn, length, corners)
        finish(p, middle, node)

    def finish(p: dict[str, Any], middle: list[Point], node: str) -> None:
        ends, width = p["nodes"], p["w"]
        shape = pen.copper(strip(middle, width, sub.h), p["id"], node)
        first = math.atan2(middle[1][1] - middle[0][1], middle[1][0] - middle[0][0])
        last = math.atan2(middle[-1][1] - middle[-2][1], middle[-1][0] - middle[-2][0])
        if node == ends[0]:
            moved(node, middle[0], first)
        else:
            moved(node, middle[-1], last + math.pi)
        pen.parts.append({"id": p["id"], "type": p["type"], "at": [middle[0][0], middle[0][1], first], "length": p["l"], "width": width, "middle": middle})
        for n, at, turn in ((ends[0], middle[0], first + math.pi), (ends[1] if len(ends) == 2 else None, middle[-1], last)):
            if n is None:
                if p["type"] == "MLSC":
                    pen.via(at, p["via"], p["id"])
            elif grounded(n):
                pen.via(at, VIA, p["id"])
            else:
                pen.pin(p["id"], n, at, turn, width, shape)
                reach(n, at, turn)

    def coupled(p: dict[str, Any], node: str, o: dict[str, Any]) -> None:
        """Two strips side by side: a1 and a2 at one end, b1 and b2 at the other."""
        gap, k = p["w"] + p["s"], p["nodes"].index(node)
        if o.get("at"):
            begin, turn = o["at"][:2], o["at"][2]
        else:
            turn = place[node][1] + o.get("bend", 0.0)
            ways[node] = ways.get(node, 0) + 1
            at = place[node][0]
            if k >= 2:                                                                             # entered at its far end
                at, turn = _offset(at, turn, p["l"]), turn + math.pi
            begin = at if k in (0, 2) else _offset(at, turn, 0, gap)
        pen.parts.append({"id": p["id"], "type": "MCLIN", "at": [*begin, turn], "length": p["l"], "width": p["w"], "middle": [begin, _offset(begin, turn, p["l"])]})
        spots = [begin, _offset(begin, turn, 0, -gap), _offset(begin, turn, p["l"]), _offset(begin, turn, p["l"], -gap)]
        moved(node, spots[k], turn if k < 2 else turn + math.pi)
        for a, b, n in ((0, 2, p["nodes"][0]), (1, 3, p["nodes"][1])):
            shape = pen.copper(strip([spots[a], spots[b]], p["w"], sub.h), p["id"], n)
            for j, way in ((a, turn + math.pi), (b, turn)):
                name = p["nodes"][j]
                if grounded(name):
                    pen.via(spots[j], VIA, p["id"])
                    continue
                pen.pin(p["id"], name, spots[j], way, p["w"], shape)
                if any(name in q["nodes"] for q in parts if q["id"] != p["id"]) or c.index.get(name) in [i for i, _ in c.ports]:
                    reach(name, spots[j], way)

    nets_of = {p["id"]: {GROUND_NET if grounded(n) else n for n in p["nodes"]} for p in parts}
    bodies: list[dict[str, Any]] = []                                                            # what soldered parts cover

    def obstacles() -> list[tuple[tuple[float, ...], set[str], bool, dict[str, Any]]]:
        """The copper so far: its box, its nets, and whether it is a strip that may lie under others of its net."""
        out = [(s["box"], {s["net"]} if "pin" in s or "lead" in s else nets_of.get(s["part"], {s["net"]}), "lead" in s, s) for s in pen.shapes]
        for v in pen.vias:
            s = _piece(_rect((v["x"], v["y"]), v["d"] + 0.3e-3, v["d"] + 0.3e-3), GROUND_NET)
            out.append((s["box"], {GROUND_NET}, True, s))
        return out

    def fits(nodes: list[str], pads: list[dict[str, Any]], centre: Point, turn: float, there: list[Any]) -> tuple[list[tuple[str, int, Point, Point, float]], int] | None:
        """The strips from a part's pads to its nodes and how many have no way there, if the pads have room here; None if they have not."""
        apart = min(max(kept["clearance"], 0.1e-3), 1e-3) + NEAR

        def free(points: list[Point], net: str, loose: bool) -> bool:
            xs, ys = [q[0] for q in points], [q[1] for q in points]
            x0, y0, x1, y1 = min(xs) - apart, min(ys) - apart, max(xs) + apart, max(ys) + apart
            piece = None
            for box, nets, soft, s in there:
                if box[0] > x1 or box[2] < x0 or box[1] > y1 or box[3] < y0 or (net in nets and (loose or soft)):
                    continue
                piece = piece or _piece(points, net)
                if net in nets:
                    if _share(piece, s) > 0.4:
                        return False
                elif _distance(piece, s, apart) <= apart:
                    return False
            return True
        body = _piece(_rect(centre, 2 * max(abs(q["x"]) + q["w"] / 2 for q in pads), 2 * max(abs(q["y"]) + q["h"] / 2 for q in pads), turn), "")
        if any(_distance(body, b, NEAR) <= NEAR and _share(body, b) > 0.02 for b in bodies):
            return None
        for q in pads:
            n = nodes[q["pin"] - 1]
            net = GROUND_NET if grounded(n) else n
            if not free(_rect(_offset(centre, turn, q["x"], q["y"]), q["w"], q["h"], turn), net, False) \
                    or (grounded(n) and not free(_rect(_offset(centre, turn, *q["edge"]), VIA + 0.3e-3, VIA + 0.3e-3), net, True)):
                return None
        leads: list[tuple[str, int, Point, Point, float]] = []
        missing = 0
        for k, q in enumerate(pads):
            n, edge = nodes[q["pin"] - 1], _offset(centre, turn, *q["edge"])
            if grounded(n) or n not in place or math.dist(edge, place[n][0]) <= NEAR or any(m == n for m, *_ in leads):
                continue
            wide = min(q["w"], q["h"], width_at.get(n) or 1.0)
            a = _offset(edge, turn + q["out"], -min(wide, q["w"], q["h"]) / 2)                          # it starts inside the pad
            if not free(strip([a, place[n][0]], wide, sub.h), n, True):
                missing += 1
                continue
            leads.append((n, k, a, place[n][0], wide))
        return leads, missing

    def room(nodes: list[str], pads: list[dict[str, Any]], node: str, first: tuple[Point, float]) -> tuple[Point, float, list[Any]]:
        """Where a part goes: its usual place, or the nearest one around its node where it touches nothing else."""
        there = obstacles()
        found = fits(nodes, pads, *first, there)
        if found and not found[1]:
            return (*first, found[0])
        here, best = place[node][0], None
        base = first[1] if abs(math.remainder(first[1], math.pi / 2)) < 1e-6 else 0.0                    # along X or Y, as the field study wants it
        others = [(q, place[n][0]) for q in pads if (n := nodes[q["pin"] - 1]) != node and n in place and not grounded(n)]
        for q in [q for q in pads if nodes[q["pin"] - 1] == node]:
            for ring in range(0, 22):
                far = ring * 0.33e-3
                if best and far >= best[0]:
                    break
                for k in range(8 if ring else 1):
                    edge = _offset(here, k * math.pi / 4, far)
                    for quarter in range(4):
                        turn = base + quarter * math.pi / 2
                        centre = _offset(edge, turn, -q["edge"][0], -q["edge"][1])
                        cost = far + 0.1e-3 * abs(math.remainder(turn - first[1], 2 * math.pi)) + sum(math.dist(_offset(centre, turn, *r["edge"]), to) for r, to in others)
                        if best and cost >= best[0]:
                            continue
                        found = fits(nodes, pads, centre, turn, there)
                        if found and (best is None or cost + found[1] < best[0]):                  # an open end can be joined by hand; it costs a metre
                            best = (cost + found[1], centre, turn, found[0])
        return best[1:] if best else (*first, [])

    def soldered(p: dict[str, Any], node: str, o: dict[str, Any]) -> None:
        nodes, leads = p["nodes"], []
        name = o.get("footprint") or ("0402" if len(nodes) == 2 else "SOT-23" if len(nodes) == 3 else "row")
        pads = [{"pin": q["pin"], **{k: q[k] / 1e3 for k in ("x", "y", "w", "h")}} for q in o.get("pads") or footprint(name, p["type"], len(nodes))]
        if any(not 1 <= q["pin"] <= len(nodes) for q in pads):
            raise DesignError(f"layout: {p['id']} has {len(nodes)} pins; a pad names another")
        mid = (sum(q["x"] for q in pads) / len(pads), sum(q["y"] for q in pads) / len(pads))
        for q in pads:                                                                             # where a line meets the pad: its outer edge
            dx, dy = q["x"] - mid[0], q["y"] - mid[1]
            flat = abs(dx) >= abs(dy) * 0.999 if len(pads) < 3 or abs(dx) < NEAR or abs(dy) < NEAR else q["w"] >= q["h"]
            q["out"] = (0.0 if dx > 0 else math.pi) if flat else math.copysign(math.pi / 2, dy)
            q["edge"] = _offset((q["x"], q["y"]), q["out"], (q["w"] if q["out"] in (0.0, math.pi) else q["h"]) / 2)
        mine = next((q for q in pads if nodes[q["pin"] - 1] == node), None)
        if o.get("at"):
            centre, turn = o["at"][:2], o["at"][2]
        elif mine is None:
            raise DesignError(f"layout: {p['id']} has no pad for node {node}")
        elif len(nodes) == 2 and not o.get("bend") and all(n in place for n in nodes) and math.dist(place[nodes[0]][0], place[nodes[1]][0]) > NEAR:
            # beside what joins these two nodes already
            (ax, ay), (bx, by) = place[nodes[0]][0], place[nodes[1]][0]
            turn = math.atan2(by - ay, bx - ax)
            centre = _offset(((ax + bx) / 2, (ay + by) / 2), turn, 0, -2.5 * max(q["h"] for q in pads))
        else:
            on_line, base = node in width_at, place[node][1]
            ground = any(grounded(n) for n in nodes) and len(nodes) == 2
            way = direction(node, ground and on_line)
            begin = _offset(place[node][0], way, width_at[node] / 2 if ground and on_line else 0)
            if not on_line and abs(math.remainder(way - base, 2 * math.pi)) > 0.1:                 # to the side of the pad that goes straight on
                wide = mine["h"] if mine["out"] in (0.0, math.pi) else mine["w"]
                begin = _offset(_offset(place[node][0], base, wide / 2), way, wide / 2)
            way += o.get("bend", 0.0)
            turn = way + math.pi - mine["out"]
            centre = _offset(begin, turn, -mine["edge"][0], -mine["edge"][1])
        if not o.get("at") and not o.get("bend"):
            centre, turn, leads = room(nodes, pads, node, (centre, turn))
        spots = {k: (to, strip([a, to], wide, sub.h)) for _, k, a, to, wide in leads}
        bodies.append(_piece(_rect(centre, 2 * max(abs(q["x"]) + q["w"] / 2 for q in pads), 2 * max(abs(q["y"]) + q["h"] / 2 for q in pads), turn), ""))
        pen.parts.append({"id": p["id"], "type": p["type"], "at": [*centre, turn], "footprint": "" if o.get("pads") else name,
                          "pads": [{"pin": q["pin"], **{k: q[k] * 1e3 for k in ("x", "y", "w", "h")}} for q in pads], "footprints": footprints(len(nodes))})
        first = mine or pads[0]
        moved(node, _offset(centre, turn, *first["edge"]), turn + first["out"] + math.pi)
        for k, q in enumerate(pads):
            n = nodes[q["pin"] - 1]
            corner = _rect(_offset(centre, turn, q["x"], q["y"]), q["w"], q["h"], turn)
            shape = pen.copper(corner, p["id"], n)
            shape["pin"] = q["pin"]
            at, out = _offset(centre, turn, *q["edge"]), turn + q["out"]
            if grounded(n):
                pen.via(at, VIA, p["id"])
                continue
            pen.pin(p["id"], n, at, out, q["h"] if q["out"] in (0.0, math.pi) else q["w"], shape)
            if k in spots:                                                                         # the strip that joins it to its node
                lead = pen.copper(spots[k][1], p["id"], n)
                lead["lead"] = True
                pen.pins[-1]["also"] = (*spots[k][0], lead)
            reach(n, at, out)

    def spread() -> None:
        while open_:
            node = open_.pop(0)
            here = [p for p in parts if node in p["nodes"] and p["id"] not in done]
            here.sort(key=lambda p: (p["type"] in ("MLOC", "MLSC", "VIA", "VDC") or any(grounded(n) for n in p["nodes"]), p["type"] not in LINES))
            for p in here:
                draw(p, node)

    def draw(p: dict[str, Any], node: str) -> None:
        done.add(p["id"])
        o = kept["parts"].get(p["id"], {})
        if p["type"] in ("MLIN", "MLOC", "MLSC"):
            line(p, node, o)
        elif p["type"] == "MCLIN":
            coupled(p, node, o)
        elif p["type"] in SOLDERED:
            soldered(p, node, o)
        elif p["type"] == "VIA":
            at = o["at"][:2] if o.get("at") else place[node][0]
            pen.via(at, p["d"], p["id"])
            pen.parts.append({"id": p["id"], "type": "VIA", "at": [*at, 0.0]})
        elif p["type"] != "VDC":
            notes.append(f"{p['id']} ({p['type']}) has no copper here; what follows it starts 3 mm further on")
            for n in p["nodes"]:
                if not grounded(n) and n not in place:
                    reach(n, _offset(place[node][0], place[node][1], 3e-3), place[node][1])

    spread()
    for p in parts:                                                                              # what was put down by hand and hangs on nothing yet
        if p["id"] not in done and kept["parts"].get(p["id"], {}).get("at"):
            node = next((n for n in p["nodes"] if not grounded(n)), p["nodes"][0])
            place.setdefault(node, (kept["parts"][p["id"]]["at"][:2], 0.0))
            draw(p, node)
            open_.append(node)
            spread()
    left = [p["id"] for p in parts if p["id"] not in done]
    if left:
        notes.append("Not reached from port 1: " + ", ".join(left[:12]))
    for extra in kept["copper"]:
        if len(extra["points"]) < 3:
            continue
        pen.copper(extra["points"], extra["id"], "")["extra"] = True
    for v in kept["vias"]:
        pen.via((v["x"], v["y"]), v["d"], "", v["id"])
    if not pen.shapes:
        raise DesignError("nothing of this design has copper")
    names = {c.nodes[n] for n, _ in c.ports}
    pads_at = {q["node"]: q["w"] for q in pen.pins if q["node"] in names}
    ports = [{"n": i + 1, "node": c.nodes[n], "x": place[c.nodes[n]][0][0], "y": place[c.nodes[n]][0][1], "turn": place[c.nodes[n]][1],
              "w": width_at.get(c.nodes[n]) or pads_at.get(c.nodes[n], 0), "z": z} for i, (n, z) in enumerate(c.ports) if c.nodes[n] in place]
    checks += _checks(pen, kept["clearance"], nets_of)
    xs = [x for s in pen.shapes for x in (s["box"][0], s["box"][2])]
    ys = [y for s in pen.shapes for y in (s["box"][1], s["box"][3])]
    pins = [{k: q[k] for k in ("part", "node", "x", "y", "turn", "w")} for q in pen.pins]
    by = {q["id"]: q for q in pen.parts}
    for q in by.values():
        q["pins"] = [r for r in pins if r["part"] == q["id"]]
        q["put"] = "at" in kept["parts"].get(q["id"], {})
    shapes = [{k: s[k] for k in ("part", "net", "points", "extra", "pin", "lead") if k in s} for s in pen.shapes]
    return {"shapes": shapes, "vias": pen.vias, "ports": ports, "parts": list(by.values()), "checks": checks, "notes": [*notes, *(q["text"] for q in checks)],
            "box": [min(xs), min(ys), max(xs), max(ys)], "substrate": {"er": sub.er, "h": sub.h, "t": sub.t, "tand": sub.tand, "sigma": sub.sigma}}


def _close(a: Point, b: Point, length: float, width: float, copper: list[Point]) -> list[Point] | None:
    """The middle of a line of this length from ``a`` to ``b``: straight, or out and back on the side with less copper. None: too short."""
    d = math.dist(a, b)
    if length < d - NEAR:
        return None
    if length < d + NEAR:
        return [a, b]
    turn = math.atan2(b[1] - a[1], b[0] - a[0]) if d > NEAR else 0.0
    side = sum((x - a[0]) * -math.sin(turn) + (y - a[1]) * math.cos(turn) for x, y in copper)
    way = -1.0 if side > 0 else 1.0
    out = (length - d) / 2
    if d > 2 * width and out > 1.5 * width:
        return [a, _offset(a, turn, 0, way * out), _offset(b, turn, 0, way * out), b]
    return [a, _offset(a, turn, d / 2, way * math.sqrt(max((length / 2) ** 2 - (d / 2) ** 2, 0))), b]


def _checks(pen: _Pen, clearance: float, nets_of: Mapping[str, set[str]]) -> list[dict[str, Any]]:
    """The copper against the schematic: ends that do not meet, copper that joins what must stay apart, gaps that are too small."""
    found: list[dict[str, Any]] = []
    for s in pen.shapes:
        if not s["cells"] or abs(sum(_area(q) for q in s["cells"]) / max(abs(_area(s["points"])), 1e-18) - 1) > 1e-3:
            found.append({"kind": "shape", "part": s["part"], "x": s["points"][0][0], "y": s["points"][0][1], "text": f"the outline of {s['part']} crosses itself"})
    pins, group = pen.pins, list(range(len(pen.pins)))

    def root(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i
    for i, a in enumerate(pins):
        for j in range(i):
            b = pins[j]
            if a["node"] == b["node"] and root(i) != root(j) and any(math.dist(p[:2], q[:2]) <= max(a["w"], b["w"]) + NEAR and _distance(p[2], q[2], NEAR) <= NEAR
                                                                      for p in _spots(a) for q in _spots(b)):
                group[root(i)] = root(j)
    extra = [s for s in pen.shapes if s.get("extra")]
    islands = list(range(len(extra)))                                                              # pieces that touch act as one
    for i, a in enumerate(extra):
        for j in range(i):
            if _distance(a, extra[j], NEAR) <= NEAR:
                old, new = islands[i], islands[j]
                islands = [new if k == old else k for k in islands]
    for island in set(islands):
        touched: dict[str, int] = {}
        shapes = [s for s, k in zip(extra, islands) if k == island]
        for i, a in enumerate(pins):
            hit = next((s for s in shapes if _distance(a["shape"], s, NEAR) <= NEAR), None)
            if hit is None or not _at_pin(a, hit):
                continue
            if a["node"] in touched:
                group[root(i)] = root(touched[a["node"]])
            touched.setdefault(a["node"], i)
        if len(touched) > 1:
            at = pins[next(iter(touched.values()))]
            found.append({"kind": "short", "part": shapes[0]["part"], "x": at["x"], "y": at["y"], "text": f"{shapes[0]['part']} joins the nodes {', '.join(sorted(touched))}"})
    nodes: dict[str, list[int]] = {}
    for i, a in enumerate(pins):
        nodes.setdefault(a["node"], []).append(i)
    for node, members in nodes.items():
        base = root(members[0])
        told = set()
        for i in members[1:]:
            if root(i) == base or root(i) in told:
                continue
            told.add(root(i))
            a, near = pins[i], min((pins[j] for j in members if root(j) != root(i)), key=lambda q: math.dist((q["x"], q["y"]), (pins[i]["x"], pins[i]["y"])))
            gap = math.dist((a["x"], a["y"]), (near["x"], near["y"]))
            found.append({"kind": "open", "part": a["part"], "x": a["x"], "y": a["y"], "to": [near["x"], near["y"]], "w": min(a["w"], near["w"]), "text": f"{a['part']} does not meet {near['part']} at node {node}: {gap * 1e3:.2f} mm apart"})
    # a pad and its strip carry one node; a line joins all of its own
    nets = lambda s: {GROUND_NET if s["net"] in GROUND else s["net"]} if "pin" in s or "lead" in s else nets_of.get(s["part"], {s["net"]})      # noqa: E731
    worst: dict[tuple[str, str], dict[str, Any]] = {}                                               # of each two parts: a short goes before an overlap
    solid = [s for s in pen.shapes if not s.get("extra")]
    for i, a in enumerate(solid):
        for b in solid[:i]:
            pair = tuple(sorted((a["part"], b["part"])))
            if a["part"] == b["part"] or worst.get(pair, {}).get("kind") == "short":
                continue
            together = nets(a) & nets(b)
            gap = _distance(a, b, max(clearance, NEAR))
            if gap > max(clearance, NEAR):
                continue
            where = {"part": a["part"], "x": sum(a["box"][::2]) / 2, "y": sum(a["box"][1::2]) / 2}
            if gap <= NEAR:
                if not together or ("lead" not in a and "lead" not in b and _share(a, b) > 0.45):                                           # a junction covers less than that
                    worst[pair] = ({"kind": "overlap" if together else "short", **where, "text": f"{b['part']} and {a['part']} {'overlap' if together else 'touch, but share no node'}"})
            elif not together and (pair not in worst or worst[pair]["kind"] == "gap" and gap < worst[pair]["gap"]):
                worst[pair] = ({"kind": "gap", "gap": gap, **where, "text": f"{b['part']} and {a['part']} are {gap * 1e3:.3f} mm apart"})
    found += worst.values()
    seen = set()
    for v in pen.vias:                                                                            # its barrel goes to ground through all it meets
        name, hole = v.get("id") or v["part"], _piece(_rect((v["x"], v["y"]), v["d"], v["d"]), GROUND_NET)
        for s in solid:
            if s["part"] != v["part"] and GROUND_NET not in nets(s) and not nets(s) & nets_of.get(v["part"], set()) and (name, s["part"]) not in seen and _distance(hole, s, NEAR) <= NEAR:
                seen.add((name, s["part"]))
                found.append({"kind": "short", "part": s["part"], "x": v["x"], "y": v["y"], "text": f"the via {f'of {name}' if v['part'] else name} connects {s['part']} to ground"})
    return found[:40]


def _spots(pin: Mapping[str, Any]) -> list[tuple[float, float, Any]]:
    """Where a pin can be met: at its pad, and at the end of the strip that leads to it."""
    return [(pin["x"], pin["y"], pin["shape"]), *([pin["also"]] if "also" in pin else [])]


def _at_pin(pin: Mapping[str, Any], shape: Mapping[str, Any]) -> bool:
    """Whether extra copper lies at this end of the part and not at its other one."""
    spot = (pin["x"], pin["y"])
    return min((_apart([spot] * 3, q) for q in shape["cells"]), default=math.inf) <= pin["w"] + NEAR


# -- files ---------------------------------------------------------------------------------------------------------------------------
def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name) or "rf_design"


def kicad_footprint(shape: dict[str, Any], name: str) -> str:
    mm = lambda v: f"{v * 1e3:.5f}".rstrip("0").rstrip(".") if abs(v) > 5e-9 else "0"                      # noqa: E731
    out = [f'(footprint "{_safe(name)}"', '  (version 20221018)', '  (generator embeddyn)', '  (layer "F.Cu")', '  (attr board_only exclude_from_pos_files exclude_from_bom)',
           '  (fp_text reference "REF**" (at 0 -3) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))',
           f'  (fp_text value "{_safe(name)}" (at 0 3) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))']
    for s in shape["shapes"]:
        points = " ".join(f"(xy {mm(x)} {mm(-y)})" for x, y in s["points"])                                 # KiCad's y points down
        out.append(f'  (fp_poly (pts {points}) (stroke (width 0) (type solid)) (fill solid) (layer "F.Cu"))')
        out.append(f'  (fp_poly (pts {points}) (stroke (width 0) (type solid)) (fill solid) (layer "F.Mask"))')
    for p in shape["ports"]:
        side = max(p["w"], 0.2e-3)
        out.append(f'  (pad "{p["n"]}" smd rect (at {mm(p["x"])} {mm(-p["y"])}) (size {mm(min(side, 0.5e-3))} {mm(side)}) (layers "F.Cu" "F.Mask"))')
    for v in shape["vias"]:
        out.append(f'  (pad "GND" thru_hole circle (at {mm(v["x"])} {mm(-v["y"])}) (size {mm(v["d"] + 0.3e-3)} {mm(v["d"] + 0.3e-3)}) (drill {mm(v["d"])}) (layers "*.Cu" "*.Mask"))')
    return "\n".join([*out, ")"]) + "\n"


def dxf(shape: dict[str, Any]) -> str:
    out = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "4", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for s in shape["shapes"]:
        out += ["0", "POLYLINE", "8", "COPPER", "66", "1", "70", "1", "10", "0", "20", "0", "30", "0"]
        for x, y in s["points"]:
            out += ["0", "VERTEX", "8", "COPPER", "10", f"{x * 1e3:.6f}", "20", f"{y * 1e3:.6f}", "30", "0"]
        out += ["0", "SEQEND", "8", "COPPER"]
    for v in shape["vias"]:
        out += ["0", "CIRCLE", "8", "VIAS", "10", f"{v['x'] * 1e3:.6f}", "20", f"{v['y'] * 1e3:.6f}", "30", "0", "40", f"{v['d'] * 500:.6f}"]
    return "\n".join([*out, "0", "ENDSEC", "0", "EOF"]) + "\n"


def gerber(shape: dict[str, Any]) -> str:
    at = lambda x, y: f"X{round(x * 1e9):d}Y{round(y * 1e9):d}"                                              # noqa: E731
    out = ["G04 embeddyn RF design*", "%FSLAX46Y46*%", "%MOMM*%", "%TF.FileFunction,Copper,L1,Top*%", "%LPD*%"]
    for d in sorted({v["d"] for v in shape["vias"]}):
        out.append(f"%ADD{10 + sorted({v['d'] for v in shape['vias']}).index(d)}C,{(d + 0.3e-3) * 1e3:.4f}*%")
    out.append("G01*")
    for s in shape["shapes"]:
        p = s["points"]
        out += ["G36*", at(*p[0]) + "D02*", *(at(*q) + "D01*" for q in [*p[1:], p[0]]), "G37*"]
    sizes = sorted({v["d"] for v in shape["vias"]})
    for v in shape["vias"]:
        out += [f"D{10 + sizes.index(v['d'])}*", at(v["x"], v["y"]) + "D03*"]
    return "\n".join([*out, "M02*"]) + "\n"


def drill(shape: dict[str, Any]) -> str:
    sizes = sorted({v["d"] for v in shape["vias"]})
    out = ["M48", "METRIC,TZ", *(f"T{i + 1}C{d * 1e3:.3f}" for i, d in enumerate(sizes)), "%", "G90", "G05"]
    for i, d in enumerate(sizes):
        out += [f"T{i + 1}", *(f"X{v['x'] * 1e3:.4f}Y{v['y'] * 1e3:.4f}" for v in shape["vias"] if v["d"] == d)]
    return "\n".join([*out, "M30"]) + "\n"


def openems(c: Circuit, shape: dict[str, Any], name: str) -> str:
    """A Python script for openEMS that solves Maxwell's equations for the copper and writes a Touchstone file."""
    f = c.sweep()
    sub, box = shape["substrate"], shape["box"]
    if any(p["type"] in SOLDERED for p in c.parts):
        raise DesignError("the field simulation takes copper only: take the lumped parts and transistors out, or simulate each line structure by itself")
    if len(shape["ports"]) != len(c.ports):
        raise DesignError("a port was not reached by the layout")
    data = {"name": _safe(name), "substrate": sub, "box": box, "shapes": [[[round(x * 1e3, 6), round(y * 1e3, 6)] for x, y in s["points"]] for s in shape["shapes"]],
            "vias": [[v["x"] * 1e3, v["y"] * 1e3, v["d"] * 1e3] for v in shape["vias"]], "ports": [[p["x"] * 1e3, p["y"] * 1e3, p["turn"], max(p["w"] * 1e3, 0.1), p["z"], p["n"]] for p in shape["ports"]],
            "f": [float(f[0]), float(f[-1])]}
    return f'''"""Field simulation of the RF design {data["name"]}, written by embeddyn. Needs the Python interface of openEMS.

Lumped ports between copper and ground; one run for each port. Refine CELLS until the result stops moving.
"""
import math, os, tempfile
import numpy as np
from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import C0, EPS0

D = {data!r}
CELLS = 20                                                       # cells per wavelength at the highest frequency
F0, F1 = D["f"]
S = D["substrate"]
H = S["h"] * 1e3
unit = 1e-3
freq = np.linspace(F0, F1, 201)


def run(excited):
    fdtd = openEMS(NrTS=400000, EndCriteria=1e-4)
    fdtd.SetGaussExcite((F0 + F1) / 2, (F1 - F0) / 2 * 1.1)
    fdtd.SetBoundaryCond(["PML_8", "PML_8", "PML_8", "PML_8", "PEC", "PML_8"])
    csx = ContinuousStructure()
    fdtd.SetCSX(csx)
    mesh = csx.GetGrid()
    mesh.SetDeltaUnit(unit)
    lam = C0 / F1 / unit
    air = lam / 4
    x0, y0, x1, y1 = (v * 1e3 for v in D["box"])
    board = csx.AddMaterial("board", epsilon=S["er"], kappa=2 * math.pi * (F0 + F1) / 2 * EPS0 * S["er"] * S["tand"])
    board.AddBox([x0 - air, y0 - air, 0], [x1 + air, y1 + air, H], priority=1)
    copper = csx.AddMetal("copper")
    xs, ys = [x0 - air, x1 + air], [y0 - air, y1 + air]
    small = min([H, *(p[3] for p in D["ports"])]) / 3
    for shape in D["shapes"]:
        copper.AddPolygon(np.array(shape).T.tolist(), "z", H, priority=10)
        for k, lines in ((0, xs), (1, ys)):
            low, high = min(p[k] for p in shape), max(p[k] for p in shape)
            step = min(small, (high - low) / 4)
            lines += [low - step * 2 / 3, low + step / 3, high - step / 3, high + step * 2 / 3]      # a third outside, two inside
    for x, y, d in D["vias"]:
        copper.AddCylinder([x, y, 0], [x, y, H], d / 2, priority=10)
        xs += [x - d / 2, x, x + d / 2]
        ys += [y - d / 2, y, y + d / 2]
    merged = lambda v, gap: [q for i, q in enumerate(sorted(v)) if i == 0 or q - sorted(v)[i - 1] > gap]
    mesh.AddLine("x", merged(xs, small / 8))
    mesh.AddLine("y", merged(ys, small / 8))
    mesh.AddLine("z", list(np.linspace(0, H, 5)) + [H + air])
    ports = []
    for x, y, turn, w, z, n in D["ports"]:
        c, s = abs(math.cos(turn)) > 0.5, abs(math.sin(turn)) > 0.5
        half = (0 if c else w / 2, 0 if s else w / 2)
        ports.append(fdtd.AddLumpedPort(n, z, [x - half[0], y - half[1], 0], [x + half[0], y + half[1], H], "z", 1.0 if n == excited else 0, priority=20))
    mesh.SmoothMeshLines("all", lam / math.sqrt(S["er"]) / CELLS, 1.4)
    path = tempfile.mkdtemp(prefix=D["name"] + "_")
    fdtd.Run(path, cleanup=True)
    for p in ports:
        p.CalcPort(path, freq)
    drive = next(p for p in ports if p.number == excited)
    root = lambda p: math.sqrt(p.Z_ref if np.isscalar(p.Z_ref) else 50.0)
    return [p.uf_ref / drive.uf_inc * root(drive) / root(p) for p in ports]


if __name__ == "__main__":
    n = len(D["ports"])
    columns = [run(p[5]) for p in D["ports"]]
    out = f"{{D['name']}}.s{{n}}p"
    with open(out, "w") as file:
        file.write(f"! openEMS, {{D['name']}}\\n# Hz S RI R {{D['ports'][0][4]}}\\n")
        for k, f in enumerate(freq):
            order = [(i, j) for j in range(n) for i in range(n)] if n == 2 else [(i, j) for i in range(n) for j in range(n)]
            file.write(f"{{f:.8g}} " + " ".join(f"{{columns[j][i][k].real:.8g}} {{columns[j][i][k].imag:.8g}}" for i, j in order) + "\\n")
    print("written", os.path.abspath(out))
'''


def spice(c: Circuit, name: str) -> str:
    """A SPICE netlist of the parts SPICE knows; lines become lossless T elements at their impedance and delay in the middle of the sweep."""
    from . import lines
    f0 = float(c.sweep()[len(c.sweep()) // 2])
    out, models, skipped = [f"* {_safe(name)}: written by embeddyn's RF design"], [], []
    node = lambda n: "0" if n in GROUND else _safe(n)                                                    # noqa: E731
    for p in c.parts:
        n, tag = [node(x) for x in p["nodes"]], _safe(p["id"])
        if p["type"] in ("R", "L", "C"):
            out.append(f"{p['type']}{tag} {n[0]} {n[1]} {engineering(max(p[p['type'].lower()], 1e-6 if p['type'] == 'R' else 0), 6)}")
            if p.get("q") and p["type"] != "R":
                skipped.append(f"Q of {tag}")
        elif p["type"] == "VDC":
            out += [f"V{tag} {tag}_s 0 DC {p['v']:g} ", f"R{tag} {tag}_s {n[0]} {p['r']:g}"]
        elif p["type"] in ("TLIN", "TLOC", "TLSC", "MLIN", "MLOC", "MLSC"):
            if p["type"].startswith("T"):
                z, delay = p["z"], p["deg"] / 360 / p["f0"]
            else:
                line = lines.microstrip(p["w"], c.substrate, f0)
                z, delay = float(line.z0[0]), (p["l"] + (lines.open_end(p["w"], c.substrate) if p["type"] == "MLOC" else 0)) * math.sqrt(float(line.eeff[0])) / lines.C0
            end = n[1] if len(n) == 2 else "0" if p["type"].endswith("SC") else f"{tag}_e"
            out.append(f"T{tag} {n[0]} 0 {end} 0 Z0={z:.6g} TD={delay:.6g}")
            if end == f"{tag}_e":
                out.append(f"R{tag}e {end} 0 1G")
        elif p["type"] == "D":
            out.append(f"D{tag} {n[0]} {n[1]} M{tag}")
            models.append(f".model M{tag} D(IS={p['is']:g} N={p['n']:g} CJO={p['cj']:g} VJ={p['vj']:g} M={p['m']:g} TT={p['tt']:g})")
        elif p["type"] == "NPN":
            out.append(f"Q{tag} {n[0]} {n[1]} {n[2]} M{tag}")
            models.append(f".model M{tag} {'PNP' if p['pnp'] else 'NPN'}(IS={p['is']:g} BF={p['bf']:g} BR={p['br']:g} VAF={p['vaf']:g} CJE={p['cje']:g} CJC={p['cjc']:g} TF={p['tf']:g})")
        else:
            skipped.append(tag)
            out.append(f"* {tag}: {p['type']} has no SPICE element here")
    for i, (n, z) in enumerate(c.ports):
        name_ = node(c.nodes[n])
        out += ([f"VP1 p1_s 0 DC 0 AC 2", f"RP1 p1_s {name_} {z:g}"] if i == 0 else [f"RP{i + 1} {name_} 0 {z:g}"])
    f = c.sweep()
    out += [*models, f".ac lin {len(f)} {f[0]:g} {f[-1]:g}", ".end"]
    if skipped:
        out.insert(1, "* left out: " + ", ".join(skipped))
    if len(c.ports) > 1:
        out.insert(1, f"* with AC 2 V behind port 1, V({node(c.nodes[c.ports[1][0]])}) is S21 for equal port impedances")
    return "\n".join(out) + "\n"
