"""What a KiCad layout (.kicad_pcb, KiCad 5 to 9) says about the board's body: the edge (Edge.Cuts, also inside
footprints), the holes (pads, vias), the thickness and colours of the stackup, the outer copper, solder mask, paste
and silkscreen as Gerber-like layers (so the board files' rasteriser draws them), and the footprints with their 3-D
models.

Coordinates are turned to millimetres with y up (KiCad counts y down).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..importer.kicad_netlist import _child, _children, _value, parse_sexpr
from ..importer.pcb_files import gerber

SIDES = {"F": "top", "B": "bottom"}
KINDS = {"Cu": "copper", "Mask": "mask", "Paste": "paste", "SilkS": "silk", "Silkscreen": "silk"}


@dataclass
class ModelRef:
    path: str
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    rotate: tuple[float, float, float] = (0.0, 0.0, 0.0)
    hide: bool = False
    opacity: float = 1.0


@dataclass
class Footprint:
    ref: str
    value: str
    name: str                                   # Library:Footprint
    x: float                                    # mm, y up
    y: float
    angle: float                                # degrees, counter-clockwise
    back: bool
    through: bool
    models: list[ModelRef] = field(default_factory=list)
    extent: tuple[float, float, float, float] | None = None    # pads, in its own frame (y up)
    fields: dict[str, str] = field(default_factory=dict)
    skip: bool = False                          # board only / not mounted


@dataclass
class Text:
    x: float
    y: float
    size: float
    angle: float
    text: str
    mirror: bool = False


@dataclass
class Hole:
    x: float
    y: float
    diameter: float
    plated: bool
    via: bool = False
    end: tuple[float, float] | None = None      # a slot


@dataclass
class PcbBoard:
    path: Path
    thickness: float = 1.6
    mask_colour: str = ""
    silk_colour: str = ""
    finish: str = ""
    edges: list[list[tuple[float, float]]] = field(default_factory=list)
    holes: list[Hole] = field(default_factory=list)
    layers: dict[tuple[str, str], gerber.Layer] = field(default_factory=dict)
    texts: dict[tuple[str, str], list[Text]] = field(default_factory=dict)
    footprints: list[Footprint] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _num(node, default: float = 0.0) -> list[float]:
    out = []
    for item in (node or [])[1:]:
        try:
            out.append(float(item))
        except (TypeError, ValueError):
            continue
    return out or [default]


def _xy(node) -> tuple[float, float]:
    v = _num(node) + [0.0, 0.0]
    return v[0], -v[1]


def _width(item) -> float:
    stroke = _child(item, "stroke")
    w = _child(stroke, "width") if stroke else _child(item, "width")
    return _num(w, 0.0)[0] if w else 0.0


def _filled(item) -> bool:
    fill = _child(item, "fill")
    return bool(fill) and len(fill) > 1 and str(fill[1]) in ("solid", "yes", "true")


def _layer_key(name: str) -> tuple[str, str] | None:
    m = re.match(r"^([FB])\.(Cu|Mask|Paste|SilkS|Silkscreen)$", name)
    return (KINDS[m.group(2)], SIDES[m.group(1)]) if m else None


def _layers_of(item) -> list[str]:
    names = []
    one = _child(item, "layer")
    if one and len(one) > 1:
        names.append(str(one[1]))
    many = _child(item, "layers")
    if many:
        names += [str(v) for v in many[1:]]
    out = []
    for name in names:
        if name.startswith("*."):
            out += [f"F.{name[2:]}", f"B.{name[2:]}"]
        elif name == "F&B.Cu":
            out += ["F.Cu", "B.Cu"]
        else:
            out.append(name)
    return out


_APERTURES: dict[tuple, gerber.Aperture] = {}


def _round(width: float) -> gerber.Aperture:
    key = ("C", round(width, 4))
    if key not in _APERTURES:
        _APERTURES[key] = gerber.Aperture(0, "C", [width], gerber.standard_shapes("C", [width]))
    return _APERTURES[key]


def _arc3(a, m, b, tolerance: float = 0.01) -> list[tuple[float, float]]:
    (ax, ay), (bx, by), (cx, cy) = a, m, b
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return [a, b]
    ux = ((ax ** 2 + ay ** 2) * (by - cy) + (bx ** 2 + by ** 2) * (cy - ay) + (cx ** 2 + cy ** 2) * (ay - by)) / d
    uy = ((ax ** 2 + ay ** 2) * (cx - bx) + (bx ** 2 + by ** 2) * (ax - cx) + (cx ** 2 + cy ** 2) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    a0 = math.atan2(ay - uy, ax - ux)
    a1 = math.atan2(by - uy, bx - ux)
    a2 = math.atan2(cy - uy, cx - ux)
    sweep = (a2 - a0) % (2 * math.pi)
    if (a1 - a0) % (2 * math.pi) > sweep:
        sweep -= 2 * math.pi
    from .geometry import segments_for
    n = segments_for(r, abs(sweep), tolerance)
    return [(ux + r * math.cos(a0 + sweep * k / n), uy + r * math.sin(a0 + sweep * k / n)) for k in range(n + 1)]


def _circle_points(c, r, tolerance: float = 0.01) -> list[tuple[float, float]]:
    from .geometry import circle
    loop = circle(c[0], c[1], r, tolerance)
    return loop + loop[:1]


def _bezier(points, n: int = 24) -> list[tuple[float, float]]:
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points[:4]
    out = []
    for k in range(n + 1):
        t = k / n
        u = 1 - t
        out.append((u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
                    u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3))
    return out


class _Frame:
    """A footprint's frame: local KiCad coordinates (y down) to the board's (y up)."""

    def __init__(self, x: float = 0.0, y: float = 0.0, angle: float = 0.0) -> None:
        self.x, self.y, self.angle = x, y, angle
        self.c, self.s = math.cos(math.radians(angle)), math.sin(math.radians(angle))

    def point(self, local: tuple[float, float]) -> tuple[float, float]:
        """``local``: (x, y) as _xy gives it (y up) in the footprint's frame."""
        lx, ly = local
        return self.x + lx * self.c - ly * self.s, self.y + lx * self.s + ly * self.c


def _graphic(item, frame: _Frame | None) -> tuple[list[list[tuple[float, float]]], float, bool]:
    """A drawing (gr_* / fp_*) as polylines, its stroke width and whether it is filled."""
    kind = str(item[0]).split("_", 1)[1]
    place = frame.point if frame else (lambda p: p)
    width = _width(item)
    lines: list[list[tuple[float, float]]] = []
    if kind == "line":
        lines.append([place(_xy(_child(item, "start"))), place(_xy(_child(item, "end")))])
    elif kind == "rect":
        (x0, y0), (x1, y1) = _xy(_child(item, "start")), _xy(_child(item, "end"))
        lines.append([place(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))])
    elif kind == "circle":
        c, e = _xy(_child(item, "center")), _xy(_child(item, "end"))
        lines.append([place(p) for p in _circle_points(c, math.dist(c, e))])
    elif kind == "arc":
        mid = _child(item, "mid")
        if mid:
            lines.append([place(p) for p in _arc3(_xy(_child(item, "start")), _xy(mid), _xy(_child(item, "end")))])
        else:                                               # KiCad 5: start is the centre, end the first point
            c, e = _xy(_child(item, "start")), _xy(_child(item, "end"))
            sweep = -math.radians(_num(_child(item, "angle"))[0])
            r, a = math.dist(c, e), math.atan2(e[1] - c[1], e[0] - c[0])
            from .geometry import segments_for
            n = segments_for(r, abs(sweep))
            lines.append([place((c[0] + r * math.cos(a + sweep * k / n), c[1] + r * math.sin(a + sweep * k / n)))
                          for k in range(n + 1)])
    elif kind == "poly":
        pts = [place(_xy(p)) for p in _children(_child(item, "pts"), "xy")]
        arcs = _children(_child(item, "pts"), "arc")
        for arc in arcs:
            pts += [place(p) for p in _arc3(_xy(_child(arc, "start")), _xy(_child(arc, "mid")), _xy(_child(arc, "end")))]
        if pts:
            lines.append(pts + pts[:1])
    elif kind == "curve":
        pts = [_xy(p) for p in _children(_child(item, "pts"), "xy")]
        if len(pts) >= 4:
            lines.append([place(p) for p in _bezier(pts)])
    filled = _filled(item) or (kind == "poly" and not _child(item, "fill") and width == 0)
    return lines, width, filled


def _put(board: PcbBoard, key: tuple[str, str], lines, width: float, filled: bool) -> None:
    layer = board.layers.setdefault(key, gerber.Layer(board.path))
    for line in lines:
        if filled and len(line) >= 3:
            layer.objects.append(gerber.Region([line]))
        if width > 0 or not filled:
            layer.objects.append(gerber.Draw(line, _round(max(width, 0.05))))


def _rounded_rect(w: float, h: float, r: float, n: int = 6) -> list[tuple[float, float]]:
    r = max(0.0, min(r, w / 2, h / 2))
    if r <= 1e-6:
        return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    pts = []
    for cx, cy, start in ((w / 2 - r, -h / 2 + r, -90), (w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                          (-w / 2 + r, -h / 2 + r, 180)):
        for k in range(n + 1):
            a = math.radians(start + 90 * k / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _pad_shapes(pad, centre: tuple[float, float], angle: float) -> list[gerber.Shape]:
    shape = str(pad[3]) if len(pad) > 3 else "rect"
    w, h = (_num(_child(pad, "size"), 1.0) + [1.0])[:2]
    if shape == "circle":
        return [("circle", centre[0], centre[1], w / 2, True)]
    if shape == "oval":
        local = gerber._obround(w, h)
    elif shape == "roundrect":
        ratio = _num(_child(pad, "roundrect_rratio"), 0.25)[0]
        local = _rounded_rect(w, h, ratio * min(w, h))
    elif shape == "custom":
        anchor = _child(_child(pad, "options"), "anchor") if _child(pad, "options") else None
        out = []
        if anchor and len(anchor) > 1 and str(anchor[1]) == "circle":
            out.append(("circle", centre[0], centre[1], w / 2, True))
        else:
            out.append(("poly", _turn(_rounded_rect(w, h, 0), centre, angle), True))
        for prim in _children(_child(pad, "primitives"), "gr_poly"):
            pts = [_xy(p) for p in _children(_child(prim, "pts"), "xy")]
            if len(pts) >= 3:
                out.append(("poly", _turn(pts, centre, angle), True))
        for prim in _children(_child(pad, "primitives"), "gr_circle"):
            c, e = _xy(_child(prim, "center")), _xy(_child(prim, "end"))
            cc = _turn([c], centre, angle)[0]
            out.append(("circle", cc[0], cc[1], math.dist(c, e) + _width(prim) / 2, True))
        return out
    else:
        local = _rounded_rect(w, h, 0)
    return [("poly", _turn([(x, -y) for x, y in local], centre, angle), True)]


def _turn(points, centre, angle: float) -> list[tuple[float, float]]:
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return [(centre[0] + x * c - y * s, centre[1] + x * s + y * c) for x, y in points]


def _stackup(board: PcbBoard, tree) -> None:
    general = _child(tree, "general")
    if general and _child(general, "thickness"):
        board.thickness = _num(_child(general, "thickness"), 1.6)[0]
    setup = _child(tree, "setup")
    stack = _child(setup, "stackup") if setup else None
    if not stack:
        return
    for layer in _children(stack, "layer"):
        name = str(layer[1]) if len(layer) > 1 else ""
        colour = _value(layer, "color")
        if name == "F.Mask" and colour:
            board.mask_colour = colour
        elif name == "B.Mask" and colour and not board.mask_colour:
            board.mask_colour = colour
        elif name == "F.SilkS" and colour:
            board.silk_colour = colour
    board.finish = _value(stack, "copper_finish")


def read(path: Path) -> PcbBoard:
    path = Path(path)
    tree = parse_sexpr(path.read_text(encoding="utf-8", errors="replace"))
    if not tree or tree[0] != "kicad_pcb":
        raise ValueError(f"{path.name}: not a KiCad board")
    board = PcbBoard(path)
    _stackup(board, tree)
    for item in tree[1:]:
        if not isinstance(item, list) or not item:
            continue
        head = str(item[0])
        if head.startswith("gr_") and head != "gr_text":
            layers = _layers_of(item)
            lines, width, filled = _graphic(item, None)
            if "Edge.Cuts" in layers:
                board.edges += lines
            for name in layers:
                key = _layer_key(name)
                if key:
                    _put(board, key, lines, width, filled)
        elif head == "gr_text":
            _text(board, item, None, _layers_of(item))
        elif head == "segment":
            key = _layer_key(_value(item, "layer"))
            if key:
                board.layers.setdefault(key, gerber.Layer(path)).objects.append(
                    gerber.Draw([_xy(_child(item, "start")), _xy(_child(item, "end"))], _round(_width(item))))
        elif head == "arc":
            key = _layer_key(_value(item, "layer"))
            if key:
                pts = _arc3(_xy(_child(item, "start")), _xy(_child(item, "mid")), _xy(_child(item, "end")))
                board.layers.setdefault(key, gerber.Layer(path)).objects.append(gerber.Draw(pts, _round(_width(item))))
        elif head == "via":
            x, y = _xy(_child(item, "at"))
            size = _num(_child(item, "size"), 0.6)[0]
            drill = _num(_child(item, "drill"), 0.3)[0]
            names = _layers_of(item)
            for name in ("F.Cu", "B.Cu"):
                if name in names or len(names) >= 2:
                    key = _layer_key(name)
                    board.layers.setdefault(key, gerber.Layer(path)).objects.append(
                        gerber.Flash(x, y, _round(size), [("circle", x, y, size / 2, True)]))
            board.holes.append(Hole(x, y, drill, True, True))
        elif head == "zone":
            for poly in _children(item, "filled_polygon"):
                key = _layer_key(_value(poly, "layer")) or next((k for k in map(_layer_key, _layers_of(item)) if k), None)
                pts = [_xy(p) for p in _children(_child(poly, "pts"), "xy")]
                if key and len(pts) >= 3:
                    board.layers.setdefault(key, gerber.Layer(path)).objects.append(gerber.Region([pts]))
        elif head in ("footprint", "module"):
            _footprint(board, item)
    if not board.edges:
        board.notes.append("the layout has no Edge.Cuts outline: the extent of its copper is used")
    return board


def _text(board: PcbBoard, item, frame: _Frame | None, layers: list[str], text: str | None = None) -> None:
    if _child(item, "hide") is not None and (len(_child(item, "hide")) < 2 or str(_child(item, "hide")[1]) != "no"):
        return
    effects = _child(item, "effects")
    if effects and any(isinstance(e, str) and e == "hide" for e in effects[1:]):
        return
    if effects and _child(effects, "hide") and str(_child(effects, "hide")[1:2] or ["yes"])[0] != "no":
        return
    content = text if text is not None else (str(item[1]) if len(item) > 1 else "")
    if not content or "${" in content:
        return
    at = _num(_child(item, "at")) + [0.0, 0.0, 0.0]
    local = (at[0], -at[1])
    x, y = frame.point(local) if frame else local
    font = _child(effects, "font") if effects else None
    size = (_num(_child(font, "size"), 1.0) if font and _child(font, "size") else [1.0])[0]
    justify = _child(effects, "justify") if effects else None
    mirror = bool(justify and "mirror" in [str(v) for v in justify[1:]])
    for name in layers:
        key = _layer_key(name)
        if key and key[0] == "silk":
            board.texts.setdefault(key, []).append(Text(x, y, size, at[2], content.replace("\\n", "\n"), mirror))


def _footprint(board: PcbBoard, item) -> None:
    at = _num(_child(item, "at")) + [0.0, 0.0, 0.0]
    x, y, angle = at[0], -at[1], at[2]
    frame = _Frame(x, y, angle)
    layer = _value(item, "layer")
    ref = value = ""
    fields: dict[str, str] = {}
    for text in _children(item, "fp_text"):
        if len(text) > 2:
            ref = str(text[2]) if text[1] == "reference" else ref
            value = str(text[2]) if text[1] == "value" else value
            if text[1] in ("reference", "value", "user"):
                content = str(text[2]).replace("${REFERENCE}", ref)
                _text(board, text, frame, _layers_of(text), content)
    for prop in _children(item, "property"):
        if len(prop) > 2 and isinstance(prop[2], str):
            fields[str(prop[1])] = str(prop[2])
            ref = str(prop[2]) if prop[1] == "Reference" else ref
            value = str(prop[2]) if prop[1] == "Value" else value
            if prop[1] == "Reference" and _child(prop, "layer"):
                _text(board, prop, frame, _layers_of(prop), str(prop[2]))
    attr = _child(item, "attr")
    words = [str(v) for v in attr[1:]] if attr else []
    for kind in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly", "fp_curve"):
        for g in _children(item, kind):
            layers = _layers_of(g)
            lines, width, filled = _graphic(g, frame)
            if "Edge.Cuts" in layers:
                board.edges += lines
            for name in layers:
                key = _layer_key(name)
                if key:
                    _put(board, key, lines, width, filled)
    xs: list[float] = []
    ys: list[float] = []
    through = False
    for pad in _children(item, "pad"):
        kind = str(pad[2]) if len(pad) > 2 else "smd"
        pat = _num(_child(pad, "at")) + [0.0, 0.0, 0.0]
        local = (pat[0], -pat[1])
        centre = frame.point(local)
        pad_angle = pat[2]
        shapes = _pad_shapes(pad, centre, pad_angle)
        w, h = (_num(_child(pad, "size"), 1.0) + [1.0])[:2]
        reach = math.hypot(w, h) / 2
        xs += [local[0] - reach * 0.8, local[0] + reach * 0.8]
        ys += [local[1] - reach * 0.8, local[1] + reach * 0.8]
        for name in _layers_of(pad):
            key = _layer_key(name)
            if key and key[0] in ("copper", "mask", "paste") and not (kind == "np_thru_hole" and key[0] != "mask"):
                board.layers.setdefault(key, gerber.Layer(board.path)).objects.append(
                    gerber.Flash(centre[0], centre[1], _round(w), shapes))
        drill = _child(pad, "drill")
        if drill and kind in ("thru_hole", "np_thru_hole"):
            through = through or kind == "thru_hole"
            values = [str(v) for v in drill[1:] if not isinstance(v, list)]
            oval = "oval" in values
            numbers = [float(v) for v in values if re.fullmatch(r"[-+]?\d*\.?\d+", v)]
            dx = numbers[0] if numbers else 0.0
            dy = numbers[1] if oval and len(numbers) > 1 else dx
            off = _num(_child(drill, "offset")) + [0.0, 0.0] if _child(drill, "offset") else [0.0, 0.0]
            hc = _turn([(off[0], -off[1])], centre, pad_angle)[0]
            if dx <= 0:
                continue
            if oval and abs(dx - dy) > 1e-6:
                long, short = max(dx, dy), min(dx, dy)
                half = (long - short) / 2
                along = (half, 0.0) if dx > dy else (0.0, half)
                a = _turn([along], (0, 0), pad_angle)[0]
                board.holes.append(Hole(hc[0] - a[0], hc[1] - a[1], short, kind == "thru_hole",
                                        end=(hc[0] + a[0], hc[1] + a[1])))
            else:
                board.holes.append(Hole(hc[0], hc[1], dx, kind == "thru_hole"))
    models = []
    for model in _children(item, "model"):
        if len(model) < 2:
            continue
        offset = _child(model, "offset")
        old = _child(model, "at")
        xyz = lambda node, d: tuple((_num(_child(node, "xyz"), d) + [d, d, d])[:3]) if node else (d, d, d)  # noqa: E731
        off = xyz(offset, 0.0) if offset else tuple(v * 25.4 for v in xyz(old, 0.0))
        hide = _child(model, "hide")
        models.append(ModelRef(str(model[1]), off, xyz(_child(model, "scale"), 1.0), xyz(_child(model, "rotate"), 0.0),
                               bool(hide) and (len(hide) < 2 or str(hide[1]) != "no") or "hide" in [str(v) for v in model[2:] if isinstance(v, str)],
                               _num(_child(model, "opacity"), 1.0)[0] if _child(model, "opacity") else 1.0))
    extent = (min(xs), min(ys), max(xs), max(ys)) if xs else None
    board.footprints.append(Footprint(ref, value, str(item[1]) if len(item) > 1 else "", x, y, angle,
                                      layer.startswith("B."), through, models, extent, fields,
                                      skip="board_only" in words or "dnp" in words or _child(item, "dnp") is not None))
