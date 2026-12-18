"""Gerber RS-274X reader: the image of one layer as a list of flashes, draws and regions in millimetres (y up).

Covers what PCB tools write: ``%FS%`` (leading/trailing zero omission, any format), ``%MO%`` (and legacy G70/G71),
standard apertures C/R/O/P, aperture macros (primitives 1, 4, 5, 6, 7, 20, 21, 22 with variables and arithmetic),
D01/D02/D03, G01/G02/G03 with G74/G75, regions G36/G37, polarity ``%LP%``, ``%LM/LR/LS%`` on flashes, step and
repeat ``%SR%`` and the X2 attributes (``%TF%``, ``%TA%``, ``%TO%``, ``%TD%``), also when written as legacy
``G04 #@! ...`` comments (KiCad 5). Unknown commands are skipped and counted in ``Layer.notes``.

Shapes are kept as primitives: ``("circle", cx, cy, r, dark)`` and ``("poly", [(x, y), ...], dark)``; a flash's
shapes are its aperture's, placed. ``raster`` draws them; ``bbox`` gives their extent.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

INCH = 25.4

Shape = tuple


@dataclass
class Aperture:
    code: int
    template: str                         # C R O P or a macro name
    params: list[float]
    shapes: list[Shape]                   # in mm around (0, 0)
    attrs: dict[str, list[str]] = field(default_factory=dict)

    @property
    def function(self) -> str:
        return (self.attrs.get(".AperFunction") or [""])[0]

    @property
    def clear_inside(self) -> bool:
        return any(not s[-1] for s in self.shapes)


@dataclass
class Flash:
    x: float
    y: float
    aperture: Aperture
    shapes: list[Shape]                   # placed, in mm
    dark: bool = True
    attrs: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Draw:
    points: list[tuple[float, float]]     # a polyline (arcs sampled)
    aperture: Aperture
    dark: bool = True
    attrs: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Region:
    contours: list[list[tuple[float, float]]]
    dark: bool = True
    attrs: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Layer:
    path: Path
    objects: list = field(default_factory=list)            # Flash | Draw | Region, in file order
    file_attrs: dict[str, list[str]] = field(default_factory=dict)
    units: str = "mm"
    notes: list[str] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)

    @property
    def function(self) -> list[str]:
        return self.file_attrs.get(".FileFunction") or []

    def bbox(self) -> tuple[float, float, float, float] | None:
        boxes = [object_bbox(o) for o in self.objects if getattr(o, "dark", True)]
        boxes = [b for b in boxes if b]
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


# --- shapes ---------------------------------------------------------------------------------------------------

def _rot(x: float, y: float, deg: float) -> tuple[float, float]:
    if not deg:
        return x, y
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def _rect(cx: float, cy: float, w: float, h: float) -> list[tuple[float, float]]:
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def _obround(w: float, h: float, n: int = 10) -> list[tuple[float, float]]:
    if abs(w - h) < 1e-9:
        return _circle_poly(0, 0, w / 2, 4 * n)
    pts = []
    if w > h:
        r, d = h / 2, (w - h) / 2
        for k in range(n + 1):
            a = -math.pi / 2 + math.pi * k / n
            pts.append((d + r * math.cos(a), r * math.sin(a)))
        for k in range(n + 1):
            a = math.pi / 2 + math.pi * k / n
            pts.append((-d + r * math.cos(a), r * math.sin(a)))
    else:
        r, d = w / 2, (h - w) / 2
        for k in range(n + 1):
            a = math.pi * k / n
            pts.append((r * math.cos(a), d + r * math.sin(a)))
        for k in range(n + 1):
            a = math.pi + math.pi * k / n
            pts.append((r * math.cos(a), -d + r * math.sin(a)))
    return pts


def _circle_poly(cx: float, cy: float, r: float, n: int = 32) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def standard_shapes(template: str, p: list[float]) -> list[Shape]:
    if template == "C":
        return [("circle", 0.0, 0.0, (p[0] if p else 0.0) / 2, True)]
    if template == "R":
        return [("poly", _rect(0, 0, p[0], p[1] if len(p) > 1 else p[0]), True)]
    if template == "O":
        return [("poly", _obround(p[0], p[1] if len(p) > 1 else p[0]), True)]
    if template == "P":
        od, n = p[0], max(3, int(round(p[1] if len(p) > 1 else 3)))
        rot = p[2] if len(p) > 2 else 0.0
        return [("poly", [_rot(od / 2 * math.cos(2 * math.pi * k / n), od / 2 * math.sin(2 * math.pi * k / n), rot)
                          for k in range(n)], True)]
    return []


def place(shapes: list[Shape], x: float, y: float, rotate: float = 0.0, mirror: str = "N",
          scale: float = 1.0) -> list[Shape]:
    """Shapes moved to (x, y) after the %LM/LR/LS% transformations (mirror, then rotate, then scale)."""
    def tr(px: float, py: float) -> tuple[float, float]:
        if mirror in ("X", "XY"):
            px = -px
        if mirror in ("Y", "XY"):
            py = -py
        px, py = _rot(px, py, rotate)
        return x + px * scale, y + py * scale
    out = []
    for s in shapes:
        if s[0] == "circle":
            cx, cy = tr(s[1], s[2])
            out.append(("circle", cx, cy, s[3] * scale, s[4]))
        else:
            out.append(("poly", [tr(px, py) for px, py in s[1]], s[2]))
    return out


def shapes_bbox(shapes: list[Shape]) -> tuple[float, float, float, float] | None:
    xs, ys = [], []
    for s in shapes:
        if not s[-1]:
            continue
        if s[0] == "circle":
            xs += [s[1] - s[3], s[1] + s[3]]
            ys += [s[2] - s[3], s[2] + s[3]]
        else:
            xs += [p[0] for p in s[1]]
            ys += [p[1] for p in s[1]]
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def aperture_width(ap: Aperture) -> float:
    box = shapes_bbox(ap.shapes)
    return min(box[2] - box[0], box[3] - box[1]) if box else 0.0


def object_bbox(obj) -> tuple[float, float, float, float] | None:
    if isinstance(obj, Flash):
        return shapes_bbox(obj.shapes)
    if isinstance(obj, Draw):
        box = shapes_bbox(obj.aperture.shapes)
        if not box or not obj.points:
            return None
        xs = [p[0] for p in obj.points]
        ys = [p[1] for p in obj.points]
        return min(xs) + box[0], min(ys) + box[1], max(xs) + box[2], max(ys) + box[3]
    if isinstance(obj, Region):
        pts = [p for c in obj.contours for p in c]
        if not pts:
            return None
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
    return None


# --- aperture macros --------------------------------------------------------------------------------------------

_EXPR = re.compile(r"\s*(?:(\d+\.?\d*|\.\d+)|(\$\d+)|([-+xX/()]))")


def evaluate(text: str, variables: dict[int, float]) -> float:
    """An aperture macro expression: numbers, $n, + - x / and parentheses (x is multiplication)."""
    tokens = []
    pos = 0
    text = text.strip()
    while pos < len(text):
        m = _EXPR.match(text, pos)
        if not m or m.end() == pos:
            raise ValueError(f"bad macro expression {text!r}")
        pos = m.end()
        if m.group(1):
            tokens.append(("n", float(m.group(1))))
        elif m.group(2):
            tokens.append(("n", float(variables.get(int(m.group(2)[1:]), 0.0))))
        else:
            tokens.append(("o", m.group(3).lower()))
    k = 0

    def peek():
        return tokens[k] if k < len(tokens) else ("e", "")

    def expr() -> float:
        nonlocal k
        v = term()
        while peek() in (("o", "+"), ("o", "-")):
            op = tokens[k][1]
            k += 1
            v = v + term() if op == "+" else v - term()
        return v

    def term() -> float:
        nonlocal k
        v = unary()
        while peek() in (("o", "x"), ("o", "/")):
            op = tokens[k][1]
            k += 1
            r = unary()
            v = v * r if op == "x" else (v / r if r else 0.0)
        return v

    def unary() -> float:
        nonlocal k
        t = peek()
        if t == ("o", "-"):
            k += 1
            return -unary()
        if t == ("o", "+"):
            k += 1
            return unary()
        if t == ("o", "("):
            k += 1
            v = expr()
            if peek() == ("o", ")"):
                k += 1
            return v
        if t[0] == "n":
            k += 1
            return t[1]
        raise ValueError(f"bad macro expression {text!r}")
    return expr() if tokens else 0.0


def macro_shapes(blocks: list[str], params: list[float], scale: float) -> list[Shape]:
    """The shapes of a macro aperture. ``scale`` converts file units to mm (macro numbers are in file units)."""
    variables = {i + 1: v for i, v in enumerate(params)}
    out: list[Shape] = []
    for block in blocks:
        block = block.strip()
        if not block or re.match(r"0(\s|$)", block):        # empty, or a comment
            continue
        m =re.match(r"\$(\d+)\s*=\s*(.+)$", block)
        if m:
            variables[int(m.group(1))] = evaluate(m.group(2), variables)
            continue
        fields = [f for f in block.split(",")]
        try:
            code = int(fields[0])
            a = [evaluate(f, variables) for f in fields[1:]]
        except ValueError:
            continue
        if code == 0:
            continue
        mm = scale

        def rot(points, deg):
            return [_rot(px, py, deg) for px, py in points]
        if code == 1 and len(a) >= 4:
            dark = a[0] != 0
            cx, cy = _rot(a[2] * mm, a[3] * mm, a[4] if len(a) > 4 else 0.0)
            out.append(("circle", cx, cy, a[1] * mm / 2, dark))
        elif code in (20, 2) and len(a) >= 6:
            dark, w = a[0] != 0, a[1] * mm
            sx, sy, ex, ey = (v * mm for v in a[2:6])
            deg = a[6] if len(a) > 6 else 0.0
            dx, dy = ex - sx, ey - sy
            n = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / n * w / 2, dx / n * w / 2
            out.append(("poly", rot([(sx + nx, sy + ny), (ex + nx, ey + ny), (ex - nx, ey - ny), (sx - nx, sy - ny)],
                                    deg), dark))
        elif code == 21 and len(a) >= 5:
            deg = a[5] if len(a) > 5 else 0.0
            out.append(("poly", rot(_rect(a[3] * mm, a[4] * mm, a[1] * mm, a[2] * mm), deg), a[0] != 0))
        elif code == 22 and len(a) >= 5:
            deg = a[5] if len(a) > 5 else 0.0
            w, h = a[1] * mm, a[2] * mm
            out.append(("poly", rot(_rect(a[3] * mm + w / 2, a[4] * mm + h / 2, w, h), deg), a[0] != 0))
        elif code == 4 and len(a) >= 2:
            n = int(round(a[1]))
            coords = a[2:2 + 2 * (n + 1)]
            pts = [(coords[i] * mm, coords[i + 1] * mm) for i in range(0, len(coords) - 1, 2)]
            deg = a[2 + 2 * (n + 1)] if len(a) > 2 + 2 * (n + 1) else 0.0
            if len(pts) >= 3:
                out.append(("poly", rot(pts, deg), a[0] != 0))
        elif code == 5 and len(a) >= 5:
            n = max(3, int(round(a[1])))
            cx, cy, r = a[2] * mm, a[3] * mm, a[4] * mm / 2
            deg = a[5] if len(a) > 5 else 0.0
            pts = [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
            out.append(("poly", rot(pts, deg), a[0] != 0))
        elif code == 6 and len(a) >= 3:            # moire: its outer circle
            cx, cy = _rot(a[0] * mm, a[1] * mm, a[8] if len(a) > 8 else 0.0)
            out.append(("circle", cx, cy, a[2] * mm / 2, True))
        elif code == 7 and len(a) >= 5:            # thermal: ring with four gaps
            cx, cy, od, idia, gap = a[0] * mm, a[1] * mm, a[2] * mm, a[3] * mm, a[4] * mm
            deg = a[5] if len(a) > 5 else 0.0
            ccx, ccy = _rot(cx, cy, deg)
            out.append(("circle", ccx, ccy, od / 2, True))
            out.append(("circle", ccx, ccy, idia / 2, False))
            out.append(("poly", rot(_rect(cx, cy, od * 1.01, gap), deg), False))
            out.append(("poly", rot(_rect(cx, cy, gap, od * 1.01), deg), False))
    return out


# --- the reader ---------------------------------------------------------------------------------------------------

_WORD = re.compile(r"([XYIJD])([+-]?[\d.]+)")


def _attr(text: str) -> tuple[str, str, list[str]]:
    """'TO.C,R1' -> ('TO', '.C', ['R1'])."""
    kind = text[:2]
    body = text[2:]
    parts = body.split(",")
    values = [re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), v) for v in parts[1:]]
    return kind, parts[0], values


def _arc_points(sx, sy, ex, ey, cx, cy, clockwise: bool, full: bool) -> list[tuple[float, float]]:
    r = math.hypot(sx - cx, sy - cy)
    a0 = math.atan2(sy - cy, sx - cx)
    a1 = math.atan2(ey - cy, ex - cx)
    if clockwise:
        sweep = a0 - a1
        if sweep <= 1e-9:
            sweep += 2 * math.pi
        if full:
            sweep = 2 * math.pi
        sweep = -sweep
    else:
        sweep = a1 - a0
        if sweep <= 1e-9:
            sweep += 2 * math.pi
        if full:
            sweep = 2 * math.pi
    n = max(2, min(180, int(abs(sweep) * max(r, 0.01) / 0.05) + 1, int(abs(sweep) / math.radians(3)) + 2))
    pts = [(cx + r * math.cos(a0 + sweep * k / n), cy + r * math.sin(a0 + sweep * k / n)) for k in range(1, n)]
    return pts + [(ex, ey)]


class _Reader:
    def __init__(self, path: Path):
        self.layer = Layer(path)
        self.scale = 1.0                   # file units -> mm
        self.units_set = False
        self.int_digits, self.dec_digits, self.omit = 3, 6, "L"
        self.fs_set = False
        self.x = self.y = 0.0
        self.aperture: Aperture | None = None
        self.apertures: dict[int, Aperture] = {}
        self.macros: dict[str, list[str]] = {}
        self.interp = 1
        self.multi = True                  # G75 (KiCad writes it; the default before was single quadrant)
        self.region: list[list[tuple[float, float]]] | None = None
        self.contour: list[tuple[float, float]] = []
        self.dark = True
        self.mirror, self.rotate, self.lscale = "N", 0.0, 1.0
        self.ap_attrs: dict[str, list[str]] = {}
        self.obj_attrs: dict[str, list[str]] = {}
        self.sr: tuple[int, int, float, float] | None = None
        self.sr_start = 0
        self.last_d = 2
        self.unknown: dict[str, int] = {}

    # numbers
    def coord(self, text: str) -> float:
        if "." in text:
            return float(text) * self.scale
        sign = -1.0 if text.startswith("-") else 1.0
        digits = text.lstrip("+-")
        if self.omit == "T":
            digits = digits.ljust(self.int_digits + self.dec_digits, "0")
        return sign * int(digits or "0") / 10 ** self.dec_digits * self.scale

    def add(self, obj) -> None:
        obj.attrs = dict(self.obj_attrs)
        self.layer.objects.append(obj)

    # extended commands
    def extended(self, blocks: list[str]) -> None:
        if not blocks:
            return
        head = blocks[0]
        if head.startswith("AM"):
            self.macros[head[2:].strip()] = blocks[1:]
            return
        for block in blocks:
            block = block.strip()
            if block:
                self.command(block)

    def command(self, block: str) -> None:
        if block.startswith("FS"):
            m = re.match(r"FS([LTD]?)([AI]?)(?:N\d+)?(?:G\d+)?X(\d)(\d)Y(\d)(\d)", block)
            if m:
                self.omit = m.group(1) or "L"
                if m.group(2) == "I":
                    self.layer.notes.append("incremental coordinates are not supported")
                self.int_digits, self.dec_digits = int(m.group(3)), int(m.group(4))
                self.fs_set = True
        elif block.startswith("MO"):
            self.scale = INCH if block[2:4] == "IN" else 1.0
            self.layer.units = "inch" if self.scale == INCH else "mm"
            self.units_set = True
        elif block.startswith("AD"):
            self.define(block[2:])
        elif block.startswith("LP"):
            self.dark = block[2:3] != "C"
        elif block.startswith("LM"):
            self.mirror = block[2:] or "N"
        elif block.startswith("LR"):
            self.rotate = float(block[2:] or 0)
        elif block.startswith("LS"):
            self.lscale = float(block[2:] or 1)
        elif block.startswith("SR"):
            self.close_sr()
            m = re.match(r"SRX(\d+)Y(\d+)I([\d.+-]+)J([\d.+-]+)", block)
            if m and (int(m.group(1)) > 1 or int(m.group(2)) > 1):
                self.sr = (int(m.group(1)), int(m.group(2)), float(m.group(3)) * self.scale,
                           float(m.group(4)) * self.scale)
                self.sr_start = len(self.layer.objects)
        elif block[:2] in ("TF", "TA", "TO", "TD"):
            self.attribute(block)
        elif block.startswith(("IP", "IN", "LN", "OF", "SF", "MI", "IR", "AS")):
            if block.startswith("IPNEG"):
                self.layer.notes.append("negative image polarity (IPNEG) ignored")
        elif block.startswith("AB"):
            self.unknown["AB"] = self.unknown.get("AB", 0) + 1
        else:
            self.unknown[block[:2]] = self.unknown.get(block[:2], 0) + 1

    def attribute(self, block: str) -> None:
        kind, name, values = _attr(block)
        if kind == "TF":
            self.layer.file_attrs[name] = values
        elif kind == "TA":
            self.ap_attrs[name] = values
        elif kind == "TO":
            self.obj_attrs[name] = values
        elif kind == "TD":
            if not name:
                self.ap_attrs.clear()
                self.obj_attrs.clear()
            else:
                self.ap_attrs.pop(name, None)
                self.obj_attrs.pop(name, None)

    def define(self, text: str) -> None:
        m = re.match(r"D(\d+)([A-Za-z_.$][^,]*)(?:,(.*))?$", text)
        if not m:
            return
        code, template = int(m.group(1)), m.group(2)
        params = []
        for v in (m.group(3) or "").split("X"):
            v = v.strip()
            if v:
                try:
                    params.append(float(v))
                except ValueError:
                    pass
        if template in ("C", "R", "O", "P"):
            mm = [v * self.scale for v in params]
            if template == "P" and len(params) > 1:          # vertices and rotation are not lengths
                mm = [params[0] * self.scale, params[1]] + ([params[2]] if len(params) > 2 else []) + \
                     [v * self.scale for v in params[3:]]
            shapes = standard_shapes(template, mm)
        elif template in self.macros:
            shapes = macro_shapes(self.macros[template], params, self.scale)
        else:
            self.layer.notes.append(f"aperture D{code}: unknown template {template}")
            shapes = [("circle", 0.0, 0.0, 0.05, True)]
        self.apertures[code] = Aperture(code, template, params, shapes, dict(self.ap_attrs))

    def close_sr(self) -> None:
        if self.sr is None:
            return
        nx, ny, dx, dy = self.sr
        block = self.layer.objects[self.sr_start:]
        for i in range(nx):
            for j in range(ny):
                if i == 0 and j == 0:
                    continue
                for obj in block:
                    self.layer.objects.append(_shift(obj, i * dx, j * dy))
        self.sr = None

    # word commands
    def word(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        while True:
            m = re.match(r"G0*(\d+)", text)
            if not m:
                break
            g = int(m.group(1))
            rest = text[m.end():]
            if g == 4:
                self.comment(rest.strip())
                return
            if g in (1, 2, 3):
                self.interp = g
            elif g == 74:
                self.multi = False
            elif g == 75:
                self.multi = True
            elif g == 36:
                self.region = []
                self.contour = []
            elif g == 37:
                self.end_contour()
                if self.region:
                    self.add(Region(self.region, self.dark))
                self.region = None
            elif g == 70:
                self.scale, self.layer.units, self.units_set = INCH, "inch", True
            elif g == 71:
                self.scale, self.layer.units, self.units_set = 1.0, "mm", True
            text = rest
        if text.startswith("M0"):
            self.close_sr()
            return
        if text.startswith("D") and re.fullmatch(r"D0*(\d+)", text) and int(text[1:]) >= 10:
            self.aperture = self.apertures.get(int(text[1:]))
            return
        words = dict()
        for k, v in _WORD.findall(text):
            words[k] = v
        if not words:
            return
        d = int(words["D"]) if "D" in words else None
        if d is not None and d >= 10:
            self.aperture = self.apertures.get(d)
            return
        if d is None:
            if not any(k in words for k in "XY"):
                return
            d = self.last_d                          # deprecated: the previous D code is modal
        self.last_d = d
        nx = self.coord(words["X"]) if "X" in words else self.x
        ny = self.coord(words["Y"]) if "Y" in words else self.y
        i = self.coord(words["I"]) if "I" in words else 0.0
        j = self.coord(words["J"]) if "J" in words else 0.0
        if d == 1:
            pts = self.path(nx, ny, i, j)
            if self.region is not None:
                if not self.contour:
                    self.contour = [(self.x, self.y)]
                self.contour += pts
            elif self.aperture is not None:
                self.add(Draw([(self.x, self.y)] + pts, self.aperture, self.dark))
        elif d == 2:
            if self.region is not None:
                self.end_contour()
        elif d == 3:
            if self.aperture is not None and self.region is None:
                ap = self.aperture
                shapes = place(ap.shapes, nx, ny, self.rotate, self.mirror, self.lscale)
                flash = Flash(nx, ny, ap, shapes, self.dark)
                self.add(flash)
        self.x, self.y = nx, ny

    def path(self, nx: float, ny: float, i: float, j: float) -> list[tuple[float, float]]:
        if self.interp == 1:
            return [(nx, ny)]
        cw = self.interp == 2
        if self.multi:
            cx, cy = self.x + i, self.y + j
            full = abs(nx - self.x) < 1e-9 and abs(ny - self.y) < 1e-9
            return _arc_points(self.x, self.y, nx, ny, cx, cy, cw, full)
        best = None
        for sx in (1, -1):
            for sy in (1, -1):
                cx, cy = self.x + sx * abs(i), self.y + sy * abs(j)
                r0, r1 = math.hypot(self.x - cx, self.y - cy), math.hypot(nx - cx, ny - cy)
                a0, a1 = math.atan2(self.y - cy, self.x - cx), math.atan2(ny - cy, nx - cx)
                sweep = (a0 - a1) if cw else (a1 - a0)
                sweep %= 2 * math.pi
                if sweep > math.pi / 2 + 1e-3:
                    continue
                err = abs(r0 - r1)
                if best is None or err < best[0]:
                    best = (err, cx, cy)
        if best is None:
            return [(nx, ny)]
        return _arc_points(self.x, self.y, nx, ny, best[1], best[2], cw, False)

    def end_contour(self) -> None:
        if self.region is not None and len(self.contour) >= 3:
            self.region.append(self.contour)
        self.contour = []

    def comment(self, text: str) -> None:
        if text.startswith("#@!"):
            body = text[3:].strip()
            if body[:2] in ("TF", "TA", "TO", "TD"):
                self.attribute(body)
                return
        self.layer.comments.append(text)


def _shift(obj, dx: float, dy: float):
    if isinstance(obj, Flash):
        return Flash(obj.x + dx, obj.y + dy, obj.aperture, place(obj.shapes, dx, dy), obj.dark, dict(obj.attrs))
    if isinstance(obj, Draw):
        return Draw([(x + dx, y + dy) for x, y in obj.points], obj.aperture, obj.dark, dict(obj.attrs))
    return Region([[(x + dx, y + dy) for x, y in c] for c in obj.contours], obj.dark, dict(obj.attrs))


def parse(path: Path, text: str | None = None) -> Layer:
    """Read one Gerber file."""
    path = Path(path)
    if text is None:
        text = path.read_text(encoding="latin-1", errors="replace")
    r = _Reader(path)
    pos, n = 0, len(text)
    while pos < n:
        ch = text[pos]
        if ch == "%":
            end = text.find("%", pos + 1)
            if end < 0:
                break
            body = text[pos + 1:end].replace("\r", "").replace("\n", "")
            r.extended([b for b in body.split("*")])
            pos = end + 1
        elif ch in " \r\n\t":
            pos += 1
        else:
            end = text.find("*", pos)
            if end < 0:
                break
            r.word(text[pos:end].replace("\r", "").replace("\n", ""))
            pos = end + 1
    r.close_sr()
    if not r.units_set:
        r.layer.notes.append(f"{path.name}: no unit command (MO): millimetres assumed")
    if r.unknown:
        r.layer.notes.append(f"{path.name}: skipped commands " +
                             ", ".join(f"{k} x{v}" for k, v in sorted(r.unknown.items())))
    return r.layer


def is_gerber(text: str) -> bool:
    head = text[:4000]
    return ("%FS" in head or "%MO" in head) or (bool(re.search(r"^G04", head, re.M)) and "*" in head
                                                 and bool(re.search(r"[XY][+-]?\d+.*D0?[123]\*", text[:20000])))
