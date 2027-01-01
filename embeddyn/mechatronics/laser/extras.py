"""Ready things to cut: each a function of a few numbers that gives parts. A part is a list of paths by what is done with them::

    [{"cut": [paths], "score": [paths], "engrave": [paths]}, ...]

``KINDS`` has their names, groups and questions, from which the Lab makes its form."""
from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np

from . import shapes
from . import text as writing

Part = dict[str, list[shapes.Path]]
KINDS: dict[str, dict[str, Any]] = {}
_MAKE: dict[str, Callable[..., list[Part]]] = {}


def _q(name: str, label: str, value: Any, low: float | None = None, high: float | None = None, unit: str = "mm", choices: list[str] | None = None) -> dict[str, Any]:
    return {k: v for k, v in {"name": name, "label": label, "value": value, "low": low, "high": high, "unit": unit if isinstance(value, float) else "", "choices": choices}.items() if v is not None}


def _kind(name: str, title: str, group: str, *asks: dict[str, Any]) -> Callable[[Callable[..., list[Part]]], Callable[..., list[Part]]]:
    def keep(make: Callable[..., list[Part]]) -> Callable[..., list[Part]]:
        KINDS[name] = {"title": title, "group": group, "about": (make.__doc__ or "").strip(), "asks": list(asks)}
        _MAKE[name] = make
        return make
    return keep


def make(kind: str, answers: dict[str, Any] | None = None) -> list[Part]:
    """The parts, side by side. Missing answers get their usual value; wrong ones are said."""
    if kind not in KINDS:
        raise LookupError(f"there is no extra {kind!r}")
    given, asked = answers or {}, {}
    for ask in KINDS[kind]["asks"]:
        value, usual = given.get(ask["name"], ask["value"]), ask["value"]
        if isinstance(usual, bool):
            value = bool(value)
        elif isinstance(usual, (int, float)):
            try:
                value = type(usual)(float(value))
            except (TypeError, ValueError):
                raise ValueError(f"{ask['label']}: {value!r} is no number") from None
            if not math.isfinite(value) or value < ask.get("low", -1e9) or value > ask.get("high", 1e9):
                raise ValueError(f"{ask['label']}: from {ask.get('low', '-')} to {ask.get('high', '-')} {ask['unit']}".strip())
        elif "choices" in ask and value not in ask["choices"]:
            raise ValueError(f"{ask['label']}: one of {', '.join(ask['choices'])}")
        else:
            value = str(value)
        asked[ask["name"]] = value
    return _beside(_MAKE[kind](**asked))


def box_of(part: Part) -> tuple[float, float, float, float]:
    points = np.concatenate([shapes.flat(p, 0.05) for rows in part.values() for p in rows if p["nodes"]])
    return (*points.min(0), *points.max(0))


def _moved(part: Part, m: Any) -> Part:
    return {k: [shapes.moved(p, m) for p in rows] for k, rows in part.items()}


def _beside(parts: list[Part], gap: float = 5.0) -> list[Part]:
    """In rows, about as wide as high, the first at 0, 0."""
    boxes = [box_of(p) for p in parts]
    wide = max(max(b[2] - b[0] for b in boxes), 1.3 * math.sqrt(sum((b[2] - b[0] + gap) * (b[3] - b[1] + gap) for b in boxes)))
    x = y = tall = 0.0
    made = []
    for part, b in zip(parts, boxes):
        w, h = b[2] - b[0], b[3] - b[1]
        if x and x + w > wide + 1e-6:
            x, y, tall = 0.0, y + tall + gap, 0.0
        made.append(_moved(part, (1, 0, 0, 1, x - b[0], y - b[1])))
        x, tall = x + w + gap, max(tall, h)
    return made


def _text(words: str, size: float, x: float, y: float, font: str = writing.LINE, align: str = "center", most: float = 0.0) -> list[shapes.Path]:
    """Writing whose middle is at x, y; smaller if it is wider than ``most``."""
    if not words.strip():
        return []
    made = writing.write(words, font, size, align)["paths"]
    if not made:
        return []
    b = box_of({"a": made})
    k = min(1.0, most / max(b[2] - b[0], 1e-9)) if most else 1.0
    middle = ((b[0] + b[2]) / 2 if align == "center" else b[0] if align == "left" else b[2], (b[1] + b[3]) / 2)
    return [shapes.moved(p, (k, 0, 0, k, x - k * middle[0], y - k * middle[1])) for p in made]


def _by(font: str) -> str:
    """Outlines of letters are filled, single lines are drawn."""
    return "score" if font == writing.LINE else "engrave"


def _part(cut: list[shapes.Path], score: list[shapes.Path] | None = None, engrave: list[shapes.Path] | None = None) -> Part:
    return {k: v for k, v in {"cut": cut, "score": score or [], "engrave": engrave or []}.items() if v}


# -- boxes ------------------------------------------------------------------------------------------------------------------
def _edge(length: float, out: bool | None, finger: float, thick: float, kerf: float) -> list[tuple[float, float]]:
    """One side from (0, 0) to (length, 0), its teeth towards +y. ``out``: teeth at both ends, or the gaps for them; None: plain. Material burnt by the cut is added to the teeth."""
    if out is None:
        return [(0.0, 0.0), (length, 0.0)]
    count = max(3, int(length / finger) | 1)
    while count > 3 and length / count < 1.5 * thick and length / count < finger * 0.7:
        count -= 2
    step, half = length / count, kerf / 2
    points = [(0.0, thick if out else 0.0)]
    for n in range(1, count):
        up = (n % 2 == 0) == out                                       # of the tooth that begins here
        x = n * step + (-half if up else half)
        points += [(x, 0.0 if up else thick), (x, thick if up else 0.0)]
    points.append((length, thick if out else 0.0))
    return points


def _panel(w: float, h: float, edges: tuple[bool | None, ...], finger: float, thick: float, kerf: float) -> shapes.Path:
    """A wall of outer size w x h. ``edges``: below, right, above, left. True: its teeth reach the outside; False: its gaps take the other's."""
    points: list[tuple[float, float]] = []
    corners = ((0, 0, 1, 0, w), (w, 0, 0, 1, h), (w, h, -1, 0, w), (0, h, 0, -1, h))
    sides = []
    for (x, y, dx, dy, length), out in zip(corners, edges):
        # inwards is to the left of the way; the teeth are measured from `thick` inside
        row = _edge(length, out, finger, thick, kerf)
        level = (lambda v: 0.0) if out is None else (lambda v: thick - v)
        sides.append([(x + dx * u - dy * level(v), y + dy * u + dx * level(v), out) for u, v in row])
    # where two sides meet, the corner is where both lines cross
    for n, row in enumerate(sides):
        ahead = sides[(n + 1) % 4]
        x, y, dx, dy, length = corners[n]
        last, first = row[-1], ahead[0]
        meet = (first[0], last[1]) if dx else (last[0], first[1])
        row[-1] = (*meet, None)
        ahead[0] = (*meet, None)
    for row in sides:
        points += [(p[0], p[1]) for p in row[:-1]]
    clean = [p for n, p in enumerate(points) if math.dist(p, points[n - 1]) > 1e-9]
    return shapes.line(clean, True)


@_kind("box", "Box with finger joints", "Boxes", _q("width", "Width", 100.0, 20, 2000), _q("depth", "Depth", 80.0, 20, 2000), _q("height", "Height", 50.0, 10, 2000), _q("thick", "Thickness of the material", 3.0, 0.5, 30),
       _q("finger", "Width of a finger", 10.0, 2, 200), _q("kerf", "Cut width to make up for", 0.15, 0, 1), _q("sizes", "Sizes are", "outside", choices=["outside", "inside"]),
       _q("lid", "Top", "closed", choices=["closed", "open", "lid that lies on it"]), _q("across", "Walls across the width", 0, 0, 20), _q("label", "Text on the front", ""))
def box(width: float, depth: float, height: float, thick: float, finger: float, kerf: float, sizes: str, lid: str, across: int, label: str) -> list[Part]:
    """Walls that plug into each other. The teeth are wider by the cut width, so it holds without glue."""
    open_ = lid != "closed"
    if sizes == "inside":
        width, depth, height = width + 2 * thick, depth + 2 * thick, height + (1 if open_ else 2) * thick
    if min(width, depth, height) < 6 * thick:
        raise ValueError("the box is too small for this material")
    top = None if open_ else True
    front = _panel(width, height, (True, True, top, True), finger, thick, kerf)
    side = _panel(depth, height, (True, False, top, False), finger, thick, kerf)
    floor = _panel(width, depth, (False, False, False, False), finger, thick, kerf)
    parts = [_part([front], _text(label, min(12, height / 3), width / 2, height / 2, most=width * 0.8)), _part([front]), _part([side]), _part([side]), _part([floor])]
    if lid == "closed":
        parts.append(_part([floor]))
    elif lid != "open":
        gap = 0.3
        parts += [_part([shapes.rectangle(width, depth, 2)]), _part([shapes.rectangle(width - 2 * thick - gap, depth - 2 * thick - gap, 2)])]
    if across:
        # plain walls in slots of the sides
        tab, k = (height - thick) / 3, kerf / 2
        inner = depth - 2 * thick
        wall = shapes.line([(0, 0), (inner, 0), (inner, tab - k), (inner + thick, tab - k), (inner + thick, 2 * tab + k), (inner, 2 * tab + k), (inner, 3 * tab), (0, 3 * tab), (0, 2 * tab + k), (-thick, 2 * tab + k), (-thick, tab - k), (0, tab - k)], True)
        holes = [shapes.rectangle(thick - kerf, tab - kerf, 0, (n + 1) * width / (across + 1) - thick / 2 + k, thick + tab + k) for n in range(across)]
        for n in (0, 1):
            parts[n] = {**parts[n], "cut": [*parts[n]["cut"], *holes]}
        parts += [_part([wall]) for _ in range(across)]
    return parts


@_kind("tray", "Grid for a drawer", "Boxes", _q("width", "Width", 200.0, 20, 2000), _q("depth", "Depth", 150.0, 20, 2000), _q("height", "Height", 40.0, 5, 500), _q("thick", "Thickness of the material", 3.0, 0.5, 30),
       _q("columns", "Columns", 4, 2, 40), _q("rows", "Rows", 3, 2, 40), _q("kerf", "Cut width to make up for", 0.15, 0, 1))
def tray(width: float, depth: float, height: float, thick: float, columns: int, rows: int, kerf: float) -> list[Part]:
    """Strips that are slotted halfway into each other."""
    def strip(length: float, count: int, above: bool) -> shapes.Path:
        slot, points = thick - kerf, [(0.0, 0.0)]
        for n in range(1, count):
            x = n * length / count
            points += [(x - slot / 2, 0), (x - slot / 2, height / 2), (x + slot / 2, height / 2), (x + slot / 2, 0)]
        points += [(length, 0), (length, height), (0, height)]
        return shapes.line([(x, height - y) for x, y in points] if above else points, True)
    return [_part([strip(width, columns, False)]) for _ in range(rows - 1)] + [_part([strip(depth, rows, True)]) for _ in range(columns - 1)]


@_kind("carton", "Folding box of card", "Boxes", _q("width", "Width", 60.0, 10, 1000), _q("depth", "Depth", 30.0, 5, 1000), _q("height", "Height", 90.0, 10, 1000), _q("thick", "Thickness of the card", 0.4, 0.1, 5), _q("flap", "Width of the glue flap", 12.0, 4, 60))
def carton(width: float, depth: float, height: float, thick: float, flap: float) -> list[Part]:
    """A tuck box cut from one sheet: cut the outline, score the folds, glue one flap."""
    xs = [0.0, width, width + depth, 2 * width + depth, 2 * width + 2 * depth - thick]
    tuck, dust, r = min(15.0, depth * 0.6), min(depth * 0.7, width / 2 - 1), 1.0
    out = [(0, 0)]
    out += [(r, -depth), (r + 3, -depth - tuck), (width - r - 3, -depth - tuck), (width - r, -depth), (width, 0)]               # bottom lid on the front
    out += [(xs[1] + 1, 0), (xs[1] + 2, -dust), (xs[2] - dust / 4 - 1, -dust), (xs[2] - 1, 0), (xs[2], 0), (xs[3], 0)]
    out += [(xs[3] + 1, 0), (xs[3] + dust / 4 + 1, -dust), (xs[4] - 2, -dust), (xs[4] - 1, 0), (xs[4], 0), (xs[4], height), (xs[4] - 1, height), (xs[4] - 2, height + dust), (xs[3] + dust / 4 + 1, height + dust), (xs[3] + 1, height), (xs[3], height)]
    out += [(xs[3] - r, height + depth), (xs[3] - r - 3, height + depth + tuck), (xs[2] + r + 3, height + depth + tuck), (xs[2] + r, height + depth), (xs[2], height)]   # top lid on the back
    out += [(xs[2] - 1, height), (xs[2] - dust / 4 - 1, height + dust), (xs[1] + 2, height + dust), (xs[1] + 1, height), (xs[1], height), (0, height), (-flap, height - flap / 2), (-flap, flap / 2)]
    folds = [[(x, 0), (x, height)] for x in xs[:4]] + [[(0, 0), (width, 0)], [(r, -depth), (width - r, -depth)], [(xs[2], height), (xs[3], height)], [(xs[2] + r, height + depth), (xs[3] - r, height + depth)]]
    folds += [[(a + 1, y), (b - 1, y)] for a, b in ((xs[1], xs[2]), (xs[3], xs[4])) for y in (0, height)]
    return [_part([shapes.line(out, True)], [shapes.line(f) for f in folds])]


@_kind("envelope", "Envelope", "Boxes", _q("width", "Width of the letter", 148.0, 20, 1000), _q("height", "Height of the letter", 105.0, 20, 1000), _q("room", "Room around it", 3.0, 0, 30))
def envelope(width: float, height: float, room: float) -> list[Part]:
    """Folds from one sheet of paper; the lower flap is glued on the side ones."""
    w, h, side = width + 2 * room, height + 2 * room, min(20.0, width / 5)
    top, low = h * 0.45, h * 0.62
    out = [(0, 0), (4, -low), (w - 4, -low), (w, 0), (w + side, 6), (w + side, h - 6), (w, h), (w - w * 0.12, h + top), (w * 0.12, h + top), (0, h), (-side, h - 6), (-side, 6)]
    return [_part([shapes.line(out, True)], [shapes.line([(0, 0), (w, 0), (w, h), (0, h)], True)])]


@_kind("hinge", "Living hinge", "Boxes", _q("width", "Width of the sheet", 200.0, 20, 2000), _q("height", "Height", 100.0, 10, 2000), _q("bend", "Width of the part that bends", 60.0, 5, 1500), _q("gap", "Distance of the cuts", 1.5, 0.3, 20),
       _q("length", "Length of a cut", 30.0, 3, 500), _q("bridge", "Bridge between cuts", 3.0, 0.5, 50))
def hinge(width: float, height: float, bend: float, gap: float, length: float, bridge: float) -> list[Part]:
    """Rows of cuts that let plywood or acrylic bend. Closer and longer cuts bend more easily."""
    if bend > width:
        raise ValueError("the part that bends is wider than the sheet")
    cuts, start = [], (width - bend) / 2
    for n in range(int(bend / gap + 1e-6) + 1):
        x = start + n * gap
        y = bridge if n % 2 == 0 else -length / 2 + bridge / 2
        count = max(1, round((height - bridge) / (length + bridge)))
        step = (height - bridge) / count
        rows = [(bridge + k * step, k * step + step) for k in range(count)] if n % 2 == 0 else [(-1 if k == 0 else k * step - step / 2 + bridge, min(height, k * step + step / 2)) for k in range(count + 1)]
        for a, b in rows:
            a, b = max(0.0, a), min(height, b)
            if b - a > 0.5:
                cuts.append(shapes.line([(x, a), (x, b)]))
    return [_part([*cuts, shapes.rectangle(width, height)])]


@_kind("stand", "Stand for a phone", "Boxes", _q("width", "Width", 70.0, 30, 300), _q("height", "Height", 110.0, 50, 400), _q("thick", "Thickness of the material", 4.0, 1, 20), _q("device", "Thickness of the phone", 11.0, 4, 40), _q("lean", "Lean", 20.0, 5, 45, "°"), _q("kerf", "Cut width to make up for", 0.15, 0, 1))
def stand(width: float, height: float, thick: float, device: float, lean: float, kerf: float) -> list[Part]:
    """Two sides and two cross pieces that plug in."""
    c, t, lip, by = math.cos(math.radians(lean)), math.sin(math.radians(lean)), 14.0, 18.0
    topx, topy = -height * t, by + height * c                       # the phone leans on the line from here to (0, by), and stands on one across it
    ex, ey = device * c, by + device * t
    side = [(topx, topy), (0, by), (ex, ey), (ex - lip * t, ey + lip * c), (ex - lip * t + 7 * c, ey + lip * c + 7 * t), (ex + 12, 0), (topx - 25, 0), (topx - 9, topy)]
    w, h, k = thick - kerf, 20.0, kerf / 2
    middle = (topx * 0.55 - 9 - thick, by + 0.55 * height * c - 10)
    holes = [shapes.rectangle(w, h / 2 - kerf, 0, x + k, y + k) for x, y in (middle, (topx + 2, 6.0))]
    cross = shapes.line([(0, 0), (width, 0), (width, h / 4 - k), (width + thick, h / 4 - k), (width + thick, 3 * h / 4 + k), (width, 3 * h / 4 + k), (width, h), (0, h), (0, 3 * h / 4 + k), (-thick, 3 * h / 4 + k), (-thick, h / 4 - k), (0, h / 4 - k)], True)
    return [_part([shapes.line(side, True), *holes]), _part([shapes.line(side, True), *holes]), _part([cross]), _part([cross])]


# -- signs and small things ---------------------------------------------------------------------------------------------------
FORMS = ["rectangle", "round", "oval", "hexagon", "octagon", "heart", "shield", "ticket", "scalloped", "star", "drop", "bone", "house", "arrow", "cloud"]


def form(name: str, w: float, h: float, r: float = 4.0) -> shapes.Path:
    """An outline around 0, 0."""
    x, y = w / 2, h / 2
    n = shapes.node
    if name == "rectangle":
        return shapes.rectangle(w, h, r, -x, -y)
    if name == "ticket":
        return shapes.rectangle(w, h, max(r, min(w, h) * 0.12), -x, -y, True)
    if name in ("round", "oval"):
        return shapes.ellipse(min(x, y) if name == "round" else x, min(x, y) if name == "round" else y)
    if name in ("hexagon", "octagon"):
        cut = min(x, y) * (math.tan(math.pi / 6) if name == "hexagon" else 2 - math.sqrt(2))
        points = [(x, 0), (x - cut, y), (-x + cut, y), (-x, 0), (-x + cut, -y), (x - cut, -y)] if name == "hexagon" else [(x, -y + cut), (x, y - cut), (x - cut, y), (-x + cut, y), (-x, y - cut), (-x, -y + cut), (-x + cut, -y), (x - cut, -y)]
        return shapes.line(points, True)
    if name == "heart":
        return {"closed": True, "nodes": [n(0, -y, -x * 0.35, -y * 0.55, x * 0.35, -y * 0.55), n(x, y * 0.35, x, -y * 0.2, x, y * 0.78), n(x * 0.5, y, x * 0.82, y, x * 0.25, y),
                                            n(0, y * 0.6, x * 0.06, y * 0.85, -x * 0.06, y * 0.85), n(-x * 0.5, y, -x * 0.25, y, -x * 0.82, y), n(-x, y * 0.35, -x, y * 0.78, -x, -y * 0.2)]}
    if name == "shield":
        return {"closed": True, "nodes": [n(0, -y, -x * 0.45, -y * 0.75, x * 0.45, -y * 0.75), n(x, 0, x, -y * 0.45), n(x, y * 0.8), n(0, y, x * 0.4, y * 0.8, -x * 0.4, y * 0.8), n(-x, y * 0.8), n(-x, 0, None, None, -x, -y * 0.45)]}
    if name == "star":
        star = shapes.polygon(5, 1, 0.45)
        b = np.array([q[:2] for q in star["nodes"]])
        low, high = b.min(0), b.max(0)
        return shapes.line([((p[0] - (low[0] + high[0]) / 2) * w / (high[0] - low[0]), (p[1] - (low[1] + high[1]) / 2) * h / (high[1] - low[1])) for p in b], True)
    if name == "scalloped":
        return _round_wave(x, y, max(8, round(math.pi * (x + y) / max(6.0, min(w, h) * 0.14))))
    if name == "drop":
        r = min(x, y * 0.72)
        q, low = r * shapes.ROUND, r - y
        return {"closed": True, "nodes": [n(0, y, -r * 0.2, y * 0.55, r * 0.2, y * 0.55), n(r, low, r, low + r * 0.6, r, low - q), n(0, -y, q, -y, -q, -y), n(-r, low, -r, low - q, -r, low + r * 0.6)]}
    if name == "house":
        return shapes.line([(-x, -y), (x, -y), (x, y * 0.25), (0, y), (-x, y * 0.25)], True)
    if name == "arrow":
        return shapes.line([(-x, -y * 0.6), (x - y, -y * 0.6), (x - y, -y), (x, 0), (x - y, y), (x - y, y * 0.6), (-x, y * 0.6)], True)
    circles = {"bone": [(sx * (x - y * 0.55), sy * y * 0.45, y * 0.55) for sx in (-1, 1) for sy in (-1, 1)], "cloud": [(-x * 0.6, -y * 0.3, y * 0.7), (-x * 0.15, y * 0.25, y * 0.75), (x * 0.35, 0.0, y * 0.72), (x * 0.68, -y * 0.45, y * 0.55)]}[name]
    import shapely as g
    body = g.union_all([*[g.Point(a, b).buffer(q, quad_segs=48) for a, b, q in circles], g.box(-x * 0.7, -y * 0.5 if name == "bone" else -y, x * 0.7, y * 0.5 if name == "bone" else 0)])
    return shapes.smooth(np.array(max(g.get_parts(body), key=lambda q: q.area).exterior.coords), True, 0.02, 15)


def _round_wave(rx: float, ry: float, count: int, deep: float = 0.05) -> shapes.Path:
    t = np.linspace(0, 2 * math.pi, count * 24, endpoint=False)
    k = 1 - deep * (1 - np.abs(np.cos(count * t / 2)))
    return shapes.smooth(np.c_[rx * k * np.cos(t), ry * k * np.sin(t)], True, 0.02, 12)


FONT = _q("font", "Font", writing.LINE)
FONT["fonts"] = True


@_kind("tag", "Tag or key ring", "Signs", _q("form", "Form", "rectangle", choices=FORMS), _q("width", "Width", 50.0, 5, 1000), _q("height", "Height", 25.0, 5, 1000), _q("text", "Text", "KEYS"), FONT, _q("size", "Height of the letters", 7.0, 0.5, 500),
       _q("hole", "Hole", 4.0, 0, 50), _q("place", "Hole is", "left", choices=["left", "right", "above", "both sides"]), _q("border", "Line inside the edge", False), _q("count", "How many", 1, 1, 200))
def tag(form: str, width: float, height: float, text: str, font: str, size: float, hole: float, place: str, border: bool, count: int) -> list[Part]:
    """An outline with a hole and a text. Where the number should go up by one, write # (or ### for three digits)."""
    import re
    edge = globals()["form"](form, width, height)
    gap = hole / 2 + 2.5
    at = {"left": [(-width / 2 + gap, 0)], "right": [(width / 2 - gap, 0)], "above": [(0, height / 2 - gap)], "both sides": [(-width / 2 + gap, 0), (width / 2 - gap, 0)]}[place] if hole else []
    left = (hole + 5) if hole and place in ("left", "both sides") else 2.5
    right = (hole + 5) if hole and place in ("right", "both sides") else 2.5
    parts = []
    for n in range(count):
        words = re.sub(r"#+", lambda q: str(n + 1).zfill(len(q[0])), text.replace("\\n", "\n"))
        letters = _text(words, size, (left - right) / 2, -gap / 2 if hole and place == "above" else 0, font, most=width - left - right)
        line = [shapes.moved(edge, ((width - 3) / width, 0, 0, (height - 3) / height, 0, 0))] if border else []
        marks = {"score": line, "engrave": []}
        marks[_by(font)] = marks[_by(font)] + letters
        parts.append(_part([*[shapes.ellipse(hole / 2, hole / 2, x, y) for x, y in at], edge], marks["score"], marks["engrave"]))
    return parts


@_kind("sign", "Sign with lines of text", "Signs", _q("form", "Form", "rectangle", choices=FORMS), _q("width", "Width", 200.0, 10, 3000), _q("height", "Height", 80.0, 10, 3000), _q("corner", "Radius of the corners", 8.0, 0, 500), _q("text", "First line", "WORKSHOP"), _q("second", "Second line", ""), FONT,
       _q("size", "Height of the letters", 22.0, 1, 1000), _q("holes", "Screw holes", 4.0, 0, 50), _q("border", "Line inside the edge", True))
def sign(form: str, width: float, height: float, corner: float, text: str, second: str, font: str, size: float, holes: float, border: bool) -> list[Part]:
    """A plate to screw on."""
    edge, gap = globals()["form"](form, width, height, corner), max(6.0, holes * 1.5)
    at = [(sx * (width / 2 - gap), 0) for sx in (-1, 1)] if holes else []
    letters = _text(text, size, 0, size * 0.45 if second.strip() else 0, font, most=width - 4 * gap) + _text(second, size * 0.55, 0, -size * 0.75, font, most=width - 4 * gap)
    marks = {"score": [shapes.moved(edge, (1 - 8 / width, 0, 0, 1 - 8 / height, 0, 0))] if border and not holes or border and gap > 8 else [], "engrave": []}
    marks[_by(font)] = marks[_by(font)] + letters
    return [_part([*[shapes.ellipse(holes / 2, holes / 2, x, y) for x, y in at], edge], marks["score"], marks["engrave"])]


@_kind("coaster", "Coaster", "Signs", _q("form", "Form", "round", choices=FORMS), _q("size", "Size", 95.0, 20, 500), _q("pattern", "Pattern", "flower", choices=["none", "flower", "rings", "star", "mandala", "waves"]), _q("petals", "Repeats around", 12, 3, 60), _q("text", "Text around the rim", ""), _q("count", "How many", 1, 1, 50))
def coaster(form: str, size: float, pattern: str, petals: int, text: str, count: int) -> list[Part]:
    """With a pattern that is scored."""
    r = size / 2 * (0.68 if text.strip() else 0.85)
    lines = ornament(pattern, r, petals)
    if text.strip():
        lines += writing.write(text, writing.LINE, size * 0.07, "center", bend=size * 0.385)["paths"]
    return [_part([globals()["form"](form, size, size, size * 0.08)], lines) for _ in range(count)]


def ornament(pattern: str, r: float, count: int) -> list[shapes.Path]:
    n, made = shapes.node, []
    turn = [2 * math.pi * k / count for k in range(count)]

    def around(path: shapes.Path) -> list[shapes.Path]:
        return [shapes.moved(path, (math.cos(a), math.sin(a), -math.sin(a), math.cos(a), 0, 0)) for a in turn]

    def leaf(a: float, b: float, wide: float) -> shapes.Path:
        return {"closed": True, "nodes": [n(a, 0, a + (b - a) * 0.3, -wide, a + (b - a) * 0.3, wide), n(b, 0, b - (b - a) * 0.3, wide, b - (b - a) * 0.3, -wide)]}
    if pattern == "flower":
        made = around(leaf(r * 0.12, r, r * 1.5 / count)) + [shapes.ellipse(r * 0.1, r * 0.1)]
    elif pattern == "rings":
        made = [shapes.ellipse(r * k / 5, r * k / 5) for k in range(1, 6)]
    elif pattern == "star":
        made = [shapes.polygon(count, r, 0.5), shapes.polygon(count, r * 0.7, 0.5), shapes.ellipse(r, r)]
    elif pattern == "mandala":
        half = math.pi / count
        made = [shapes.ellipse(r, r), shapes.ellipse(r * 0.14, r * 0.14), *around(leaf(r * 0.16, r * 0.55, r * 1.1 / count)), *around(shapes.ellipse(r * 0.035, r * 0.035, r * 0.62))]
        made += [shapes.moved(p, (math.cos(half), math.sin(half), -math.sin(half), math.cos(half), 0, 0)) for p in around(leaf(r * 0.4, r * 0.95, r * 1.6 / count))]
    elif pattern == "waves":
        made = [_round_wave(r * k / 6, r * k / 6, count, 0.12) for k in range(2, 7)]
    return made


@_kind("rosette", "Ornament", "Signs", _q("pattern", "Pattern", "mandala", choices=["flower", "rings", "star", "mandala", "waves"]), _q("size", "Size", 80.0, 5, 2000), _q("petals", "Repeats around", 16, 3, 90))
def rosette(pattern: str, size: float, petals: int) -> list[Part]:
    """Only the pattern, to be scored."""
    return [{"score": ornament(pattern, size / 2, petals)}]


@_kind("qr", "QR code", "Signs", _q("text", "Text or address", "https://example.org"), _q("size", "Size", 30.0, 5, 1000), _q("level", "Repairs itself", "medium", choices=["low", "medium", "quarter", "high"]), _q("plate", "With a plate to cut out", True))
def qr(text: str, size: float, level: str, plate: bool) -> list[Part]:
    """To be engraved; dark squares in rows are one outline, so edges are not burnt twice."""
    import cv2
    import shapely as g
    if not text:
        raise ValueError("the code needs a text")
    how = cv2.QRCodeEncoder_Params()
    how.correction_level = {"low": cv2.QRCodeEncoder_CORRECT_LEVEL_L, "medium": cv2.QRCodeEncoder_CORRECT_LEVEL_M, "quarter": cv2.QRCodeEncoder_CORRECT_LEVEL_Q, "high": cv2.QRCodeEncoder_CORRECT_LEVEL_H}[level]
    how.mode = cv2.QRCodeEncoder_MODE_BYTE
    try:
        image = cv2.QRCodeEncoder_create(how).encode(text)
    except cv2.error:
        raise ValueError("this text is too long for a QR code") from None
    dark = image < 128
    rows, columns = np.flatnonzero(dark.any(1)), np.flatnonzero(dark.any(0))
    dark = dark[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1]
    count = len(dark)
    cell = size / count
    body = g.union_all([g.box(x, count - y - 1, x + 1, count - y) for y, x in np.argwhere(dark)])
    made = [shapes.line(np.array(r.coords)[:-1] * cell, True) for part in g.get_parts(body) for r in (part.exterior, *part.interiors)]
    quiet = 4 * cell
    return [_part([shapes.rectangle(size + 2 * quiet, size + 2 * quiet, quiet / 2, -quiet, -quiet)] if plate else [], None, made)]


# -- tools --------------------------------------------------------------------------------------------------------------------
@_kind("ruler", "Ruler", "Tools", _q("length", "Length", 150.0, 10, 3000), _q("width", "Width", 30.0, 8, 200), _q("unit", "Divided in", "mm", choices=["mm", "inch"]), _q("hole", "Hole at the end", 5.0, 0, 30))
def ruler(length: float, width: float, unit: str, hole: float) -> list[Part]:
    """Marks and figures are scored."""
    marks, figures, end = [], [], 6.0
    step, per = (1.0, 10) if unit == "mm" else (25.4 / 16, 16)
    for n in range(int(length / step + 1e-6) + 1):
        tall = 8 if n % per == 0 else 6 if n % (per // 2) == 0 else 4 if unit == "mm" else (4.8 if n % 4 == 0 else 3.6 if n % 2 == 0 else 2.4)
        if unit == "mm" and n % 5:
            tall = 4
        marks.append(shapes.line([(end + n * step, width), (end + n * step, width - tall)]))
        if n % per == 0:
            figures += _text(str(n // per), 3, end + n * step, width - 11)
    cut = [shapes.rectangle(length + 2 * end + (hole + 4 if hole else 0), width, 2)]
    if hole:
        cut.insert(0, shapes.ellipse(hole / 2, hole / 2, length + 2 * end + hole / 2, width / 2))
    return [_part(cut, marks + figures)]


@_kind("protractor", "Protractor", "Tools", _q("radius", "Radius", 60.0, 20, 500))
def protractor(radius: float) -> list[Part]:
    """Half a circle with degrees."""
    marks = []
    for n in range(181):
        a, tall = math.radians(n), 8 if n % 10 == 0 else 5.5 if n % 5 == 0 else 3.5
        marks.append(shapes.line([(radius * math.cos(a), radius * math.sin(a)), ((radius - tall) * math.cos(a), (radius - tall) * math.sin(a))]))
        if n % 10 == 0:
            marks += [shapes.moved(p, (math.sin(a), -math.cos(a), math.cos(a), math.sin(a), (radius - 12) * math.cos(a), (radius - 12) * math.sin(a))) for p in _text(str(n), 2.5, 0, 0)]
    marks += [shapes.line([(-radius, 0), (radius, 0)]), shapes.line([(0, -3), (0, 5)])]
    edge = shapes.arc(0, 0, radius, 0, math.pi)
    nodes = [*edge["nodes"], shapes.node(-radius, -8), shapes.node(radius, -8)]
    return [_part([{"closed": True, "nodes": nodes}], marks)]


@_kind("gear", "Gear", "Tools", _q("module", "Module", 2.0, 0.3, 20), _q("teeth", "Teeth", 24, 6, 300), _q("other", "Teeth of a second one", 0, 0, 300), _q("bore", "Hole in the middle", 5.0, 0, 200), _q("pressure", "Pressure angle", 20.0, 14, 30, "°"), _q("kerf", "Cut width to make up for", 0.15, 0, 1), _q("spokes", "Spokes", 0, 0, 12))
def gear(module: float, teeth: int, other: int, bore: float, pressure: float, kerf: float, spokes: int) -> list[Part]:
    """Involute teeth. Two gears of the same module run together at half the sum of their pitch diameters."""
    if other and other < 6:
        raise ValueError("a gear has 6 teeth or more")
    return [_gear(module, z, bore, math.radians(pressure), kerf, spokes) for z in (teeth, other) if z]


def _gear(module: float, z: int, bore: float, pressure: float, kerf: float, spokes: int) -> Part:
    import shapely as g
    pitch, tip, root = module * z / 2, module * (z / 2 + 1), module * (z / 2 - 1.25)
    base = pitch * math.cos(pressure)
    if bore / 2 > root - module:
        raise ValueError("the hole is too large for this gear")
    inv = math.tan(pressure) - pressure
    half = math.pi / (2 * z) + inv                                               # of a tooth at the base circle
    side = []
    for r in np.linspace(max(base, root), tip, 14):
        a = math.acos(min(1.0, base / r))
        side.append((r, half - (math.tan(a) - a)))
    side = [(r, max(w, 0.02 * math.pi / z)) for r, w in side]
    if root < base:
        side.insert(0, (root, side[0][1]))
    points = []
    for n in range(z):
        middle = 2 * math.pi * n / z
        points += [(r * math.cos(middle - w), r * math.sin(middle - w)) for r, w in side] + [(r * math.cos(middle + w), r * math.sin(middle + w)) for r, w in reversed(side)]
    body = g.Polygon(points).buffer(kerf / 2)
    cut = [shapes.ellipse((bore - kerf) / 2, (bore - kerf) / 2)] if bore > kerf else []
    if spokes >= 3 and root - bore / 2 > 8 * module:
        rim, hub, arm = root - 2 * module, bore / 2 + 2.5 * module, 2.5 * module
        ring = g.Point(0, 0).buffer(rim, quad_segs=64).difference(g.Point(0, 0).buffer(hub, quad_segs=64))
        for n in range(spokes):
            a = 2 * math.pi * n / spokes
            ring = ring.difference(g.LineString([(0, 0), (2 * rim * math.cos(a), 2 * rim * math.sin(a))]).buffer(arm / 2))
        cut += [shapes.smooth(np.array(q.exterior.coords), True, 0.02, 20) for q in g.get_parts(ring.buffer(-module * 0.5).buffer(module * 0.5)) if q.area > 1]
    return _part([*cut, shapes.smooth(np.array(body.exterior.coords), True, 0.01, 20)])


@_kind("disc", "Washer or ring", "Tools", _q("outer", "Outer diameter", 30.0, 1, 2000), _q("inner", "Inner diameter", 10.0, 0, 1990), _q("holes", "Holes around", 0, 0, 120), _q("hole", "Diameter of these", 4.0, 0.5, 200), _q("circle", "On a circle of", 20.0, 1, 1990), _q("count", "How many", 1, 1, 200))
def disc(outer: float, inner: float, holes: int, hole: float, circle: float, count: int) -> list[Part]:
    """Also flanges: with holes on a circle."""
    if inner >= outer:
        raise ValueError("the inner diameter is as large as the outer one")
    cut = [shapes.ellipse(inner / 2, inner / 2)] if inner else []
    cut += [shapes.ellipse(hole / 2, hole / 2, circle / 2 * math.cos(2 * math.pi * n / holes), circle / 2 * math.sin(2 * math.pi * n / holes)) for n in range(holes)]
    return [_part([*cut, shapes.ellipse(outer / 2, outer / 2)]) for _ in range(count)]


@_kind("panel", "Front panel with holes", "Tools", _q("width", "Width", 120.0, 10, 2000), _q("height", "Height", 60.0, 10, 2000), _q("corner", "Radius of the corners", 3.0, 0, 200), _q("screw", "Screw holes", 3.2, 0, 30), _q("inset", "Their distance from the edge", 5.0, 1, 200), _q("columns", "Holes in a row", 0, 0, 60), _q("rows", "Rows of holes", 1, 1, 60), _q("hole", "Diameter of these", 7.0, 0.3, 200), _q("pitch", "Their distance", 15.0, 1, 500))
def panel(width: float, height: float, corner: float, screw: float, inset: float, columns: int, rows: int, hole: float, pitch: float) -> list[Part]:
    """For switches and lamps, or a grille: a field of round holes in the middle."""
    cut = [shapes.ellipse(screw / 2, screw / 2, x, y) for x in (inset, width - inset) for y in (inset, height - inset)] if screw else []
    cut += [shapes.ellipse(hole / 2, hole / 2, width / 2 + (i - (columns - 1) / 2) * pitch, height / 2 + (j - (rows - 1) / 2) * pitch) for j in range(rows) for i in range(columns)]
    return [_part([*cut, shapes.rectangle(width, height, corner)])]


@_kind("jigsaw", "Jigsaw puzzle", "Games", _q("width", "Width", 200.0, 20, 2000), _q("height", "Height", 150.0, 20, 2000), _q("columns", "Columns", 6, 2, 60), _q("rows", "Rows", 4, 2, 60), _q("seed", "Another cut", 1, 0, 9999), _q("corner", "Radius of the corners", 5.0, 0, 100))
def jigsaw(width: float, height: float, columns: int, rows: int, seed: int, corner: float) -> list[Part]:
    """Each line between two pieces is there once. Put a picture under it."""
    chance = np.random.default_rng(seed)
    n = shapes.node

    def knob(length: float, tall: float, side: float) -> list[list[float]]:
        """Along x from 0 to length, the knob to +y times side."""
        at, k = length * (0.5 + chance.uniform(-0.06, 0.06)), side * min(length, tall) * chance.uniform(0.2, 0.24)
        b = abs(k)
        return [n(0, 0, None, None, at * 0.5, chance.uniform(-0.3, 0.3) * k), n(at - b * 0.42, k * 0.3, at - b * 0.3, -k * 0.1, at - b * 0.5, k * 0.5), n(at, k * 1.15, at - b * 0.85, k * 1.15, at + b * 0.85, k * 1.15),
                n(at + b * 0.42, k * 0.3, at + b * 0.5, k * 0.5, at + b * 0.3, -k * 0.1), n(length, 0, length - (length - at) * 0.5, chance.uniform(-0.3, 0.3) * k)]
    w, h, cut = width / columns, height / rows, []
    for j in range(1, rows):
        cut.append(_chain([shapes.moved({"nodes": knob(w, h, chance.choice([-1, 1]))}, (1, 0, 0, 1, i * w, j * h))["nodes"] for i in range(columns)]))
    for i in range(1, columns):
        cut.append(_chain([shapes.moved({"nodes": knob(h, w, chance.choice([-1, 1]))}, (0, 1, -1, 0, i * w, j * h))["nodes"] for j in range(rows)]))
    return [_part([*cut, shapes.rectangle(width, height, corner)])]


def _chain(rows: list[list[list[float]]]) -> shapes.Path:
    nodes = [list(q) for q in rows[0]]
    for row in rows[1:]:
        nodes[-1][4:] = row[0][4:]
        nodes += [list(q) for q in row[1:]]
    return {"closed": False, "nodes": nodes}


@_kind("maze", "Maze", "Games", _q("columns", "Columns", 12, 3, 100), _q("rows", "Rows", 12, 3, 100), _q("cell", "Width of a way", 8.0, 2, 100), _q("seed", "Another maze", 1, 0, 99999))
def maze(columns: int, rows: int, cell: float, seed: int) -> list[Part]:
    """One way from the lower left to the upper right."""
    chance, seen, way = np.random.default_rng(seed), {(0, 0)}, [(0, 0)]
    open_ = set()
    while way:
        x, y = way[-1]
        near = [(x + a, y + b) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)) if 0 <= x + a < columns and 0 <= y + b < rows and (x + a, y + b) not in seen]
        if not near:
            way.pop()
            continue
        to = near[int(chance.integers(len(near)))]
        open_.add(frozenset(((x, y), to)))
        seen.add(to)
        way.append(to)
    lines = []
    for y in range(rows + 1):                                                     # walls joined to long lines
        run = None
        for x in range(columns + 1):
            wall = x < columns and not (y == 0 and x == 0) and not (y == rows and x == columns - 1) and (y in (0, rows) or frozenset(((x, y - 1), (x, y))) not in open_)
            if wall and run is None:
                run = x
            elif not wall and run is not None:
                lines.append(shapes.line([(run * cell, y * cell), (x * cell, y * cell)]))
                run = None
    for x in range(columns + 1):
        run = None
        for y in range(rows + 1):
            wall = y < rows and (x in (0, columns) or frozenset(((x - 1, y), (x, y))) not in open_)
            if wall and run is None:
                run = y
            elif not wall and run is not None:
                lines.append(shapes.line([(x * cell, run * cell), (x * cell, y * cell)]))
                run = None
    return [_part([shapes.rectangle((columns + 2) * cell, (rows + 2) * cell, cell / 2, -cell, -cell)], lines)]


@_kind("dice", "Dice and dominoes", "Games", _q("kind", "Kind", "dominoes", choices=["dominoes", "dice faces"]), _q("size", "Short side", 24.0, 8, 100))
def dice(kind: str, size: float) -> list[Part]:
    """28 dominoes, or the six faces of a die."""
    spots = {0: [], 1: [(0, 0)], 2: [(-1, 1), (1, -1)], 3: [(-1, 1), (0, 0), (1, -1)], 4: [(-1, 1), (1, 1), (-1, -1), (1, -1)], 5: [(-1, 1), (1, 1), (-1, -1), (1, -1), (0, 0)], 6: [(-1, 1), (1, 1), (-1, -1), (1, -1), (-1, 0), (1, 0)]}

    def face(k: int, x: float, y: float) -> list[shapes.Path]:
        return [shapes.ellipse(size * 0.08, size * 0.08, x + a * size * 0.27, y + b * size * 0.27) for a, b in spots[k]]
    if kind == "dice faces":
        return [_part([shapes.rectangle(size, size, size * 0.08, -size / 2, -size / 2)], None, face(k, 0, 0)) for k in range(1, 7)]
    return [_part([shapes.rectangle(size, 2 * size, size * 0.1, -size / 2, -size)], [shapes.line([(-size * 0.4, 0), (size * 0.4, 0)])], face(a, 0, size / 2) + face(b, 0, -size / 2)) for a in range(7) for b in range(a + 1)]
