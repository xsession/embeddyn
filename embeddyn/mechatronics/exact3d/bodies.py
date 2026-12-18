"""Generated part bodies, for parts without a KiCad model: chip resistors, capacitors and inductors with their
terminations, SOD and SOT parts, SOIC/TSSOP and QFP with gull-wing leads, QFN/DFN/LGA with their pads and exposed
pad, DIP on legs, crystals, electrolytic capacitors, pin headers and sockets, LEDs with a lens, push buttons and
displays, and a plain box for anything else.

A body is a ``vrml.Model`` in the footprint's frame (millimetres, x along the footprint's zero orientation, y up the
footprint, z up from the board's surface), the frame KiCad's models use. The body sizes come from the SMD package
table (``embeddyn.mechatronics.smd.packages``); heights are the usual ones of each package.

Each material's name says what it is: ``body``, ``metal`` (leads, terminations), ``lens`` (an LED's lit part),
``cap`` (what a finger presses), ``screen`` (a display's glass), ``label``.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

from ..smd.packages import BY_NAME, Package, package as _package


def find_package(name: str) -> Package | None:
    """A package of the SMD table by its name; "QFN-32" is the table's "QFN-32 5x5"."""
    found = _package(name)
    if found is None and name.strip():
        key = name.strip().lower() + " "
        found = next((p for n, p in BY_NAME.items() if n.startswith(key)), None)
    return found
from .vrml import Mesh, Model

BLACK = (0.09, 0.09, 0.1)
TIN = (0.82, 0.82, 0.8)
GOLD = (0.85, 0.68, 0.32)
CERAMIC = (0.72, 0.6, 0.42)
WHITE = (0.9, 0.9, 0.86)
GREY = (0.3, 0.31, 0.33)
ALU = (0.78, 0.8, 0.82)

LED_COLOURS = {"red": (0.95, 0.15, 0.1), "green": (0.15, 0.85, 0.25), "blue": (0.15, 0.35, 0.95),
               "yellow": (0.98, 0.85, 0.15), "orange": (1.0, 0.5, 0.1), "white": (0.95, 0.95, 0.92),
               "amber": (1.0, 0.65, 0.1)}

# heights of the usual packages (mm above the board)
CHIP_HEIGHT = {"01005": 0.13, "0201": 0.26, "0402": 0.35, "0603": 0.45, "0805": 0.5, "1206": 0.55, "1210": 0.55,
               "1812": 0.6, "2010": 0.55, "2512": 0.55}


@dataclass
class _Builder:
    parts: dict[str, list] = field(default_factory=dict)
    looks: dict[str, tuple] = field(default_factory=dict)

    def _add(self, role: str, color: tuple, points: np.ndarray, normals: np.ndarray, tris: np.ndarray,
             alpha: float = 1.0, metal: bool = False) -> None:
        name = f"{role}"
        key = (name, tuple(round(c, 3) for c in color), alpha)
        self.looks[key] = (metal,)
        self.parts.setdefault(key, []).append((points, normals, tris))

    def box(self, role: str, color: tuple, centre, size, alpha: float = 1.0, metal: bool = False) -> None:
        cx, cy, cz = centre
        sx, sy, sz = (max(1e-4, abs(v)) for v in size)
        pts, nors, tris = [], [], []
        for axis in range(3):
            for sign in (-1.0, 1.0):
                u, v = (axis + 1) % 3, (axis + 2) % 3
                base = len(pts)
                for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    p = [0.0, 0.0, 0.0]
                    p[axis], p[u], p[v] = sign / 2, a / 2, b / 2
                    pts.append((cx + p[0] * sx, cy + p[1] * sy, cz + p[2] * sz))
                    n = [0.0, 0.0, 0.0]
                    n[axis] = sign
                    nors.append(n)
                tris += [(base, base + 1, base + 2), (base, base + 2, base + 3)] if sign > 0 else \
                    [(base, base + 2, base + 1), (base, base + 3, base + 2)]
        self._add(role, color, np.array(pts), np.array(nors), np.array(tris), alpha, metal)

    def cylinder(self, role: str, color: tuple, centre, radius: float, height: float, n: int = 24,
                 alpha: float = 1.0, metal: bool = False, axis: str = "z") -> None:
        """Upright (z) or lying along x."""
        cx, cy, cz = centre
        a = np.linspace(0, 2 * math.pi, n, endpoint=False)
        c, s = np.cos(a) * radius, np.sin(a) * radius
        pts, nors, tris = [], [], []

        def at(u, v, w):                                    # u, v round the axis, w along it
            return (cx + w, cy + u, cz + v) if axis == "x" else (cx + u, cy + v, cz + w)

        def side(u, v):
            return (0.0, u, v) if axis == "x" else (u, v, 0.0)
        for k in range(n):
            pts += [at(c[k], s[k], -height / 2), at(c[k], s[k], height / 2)]
            nors += [side(math.cos(a[k]), math.sin(a[k]))] * 2
        for k in range(n):
            j = (k + 1) % n
            tris += [(2 * k, 2 * j, 2 * j + 1), (2 * k, 2 * j + 1, 2 * k + 1)]
        for w, sign in ((-height / 2, -1.0), (height / 2, 1.0)):
            centre_index = len(pts)
            pts.append(at(0, 0, w))
            up = (sign, 0.0, 0.0) if axis == "x" else (0.0, 0.0, sign)
            nors.append(up)
            ring = []
            for k in range(n):
                ring.append(len(pts))
                pts.append(at(c[k], s[k], w))
                nors.append(up)
            for k in range(n):
                j = (k + 1) % n
                tris.append((centre_index, ring[k], ring[j]) if sign > 0 else (centre_index, ring[j], ring[k]))
        self._add(role, color, np.array(pts), np.array(nors), np.array(tris), alpha, metal)

    def model(self) -> Model:
        meshes = []
        for (name, color, alpha), group in self.parts.items():
            ps, ns, ts, base = [], [], [], 0
            for p, n, t in group:
                ps.append(p)
                ns.append(n)
                ts.append(t + base)
                base += len(p)
            meshes.append(Mesh(name, color, alpha, self.looks[(name, color, alpha)][0], 0.5,
                               np.concatenate(ps).astype(np.float32), np.concatenate(ns).astype(np.float32),
                               np.concatenate(ts).astype(np.uint32)))
        return Model(meshes)


# --- bodies -------------------------------------------------------------------------------------------------------

def chip(length: float, width: float, height: float, kind: str = "resistor", colour: tuple | None = None) -> Model:
    """A two-terminal chip along x: body and tin terminations over its ends (an LED: a lens on top)."""
    b = _Builder()
    end = max(0.1, length * 0.2)
    body = {"resistor": BLACK, "capacitor": CERAMIC, "inductor": GREY, "led": WHITE, "diode": BLACK,
            "fuse": (0.15, 0.3, 0.2)}.get(kind, BLACK)
    if kind == "led":
        b.box("body", WHITE, (0, 0, height * 0.3), (length - 2 * end * 0.5, width, height * 0.6))
        b.box("lens", colour or LED_COLOURS["red"], (0, 0, height * 0.8), (length * 0.6, width * 0.85, height * 0.4),
              alpha=0.85)
    else:
        b.box("body", body, (0, 0, height / 2), (length - 2 * end * 0.98, width * 0.98, height * 0.98))
        if kind == "resistor":
            b.box("label", (0.12, 0.12, 0.13), (0, 0, height + 0.001), (length - 2 * end, width * 0.9, 0.002))
    for sign in (-1, 1):
        b.box("metal", TIN, (sign * (length - end) / 2, 0, height / 2), (end, width, height), metal=True)
    if kind == "diode":
        b.box("label", (0.75, 0.75, 0.75), (-length * 0.25, 0, height + 0.002), (length * 0.08, width * 0.9, 0.004))
    return b.model()


def sod(pkg: Package, height: float = 1.1) -> Model:
    """A molded diode (SOD, SMA ...): body along x, flat leads out of its ends, a band at the cathode (pin 1)."""
    b = _Builder()
    length, width = pkg.length, pkg.width
    b.box("body", BLACK, (0, 0, height / 2 + 0.05), (length * 0.72, width, height))
    for sign in (-1, 1):
        b.box("metal", TIN, (sign * length * 0.42, 0, 0.08), (length * 0.2, width * 0.55, 0.16), metal=True)
    b.box("label", (0.75, 0.75, 0.75), (-length * 0.25, 0, height + 0.06), (length * 0.08, width, 0.01))
    return b.model()


def gull(across: float, lead_span: float, n_left: int, n_right: int, pitch: float, height: float,
         lead_w: float, b: _Builder, base: float = 0.1, along: str = "y") -> None:
    """Gull-wing leads on two sides of a body ``across`` wide; tips ``lead_span`` apart."""
    out = (lead_span - across) / 2
    for side, count in ((-1, n_left), (1, n_right)):
        for k in range(count):
            pos = (k - (count - 1) / 2) * pitch * (-side)           # pin 1 at the top of the left side
            foot = out * 0.55
            shoulder = out - foot
            x_foot = side * (lead_span / 2 - foot / 2)
            x_arm = side * (across / 2 + shoulder / 2)
            parts = [((x_foot, pos, 0.06), (foot, lead_w, 0.12)),
                     ((x_arm, pos, base + height * 0.45), (shoulder + 0.02, lead_w, 0.15)),
                     ((side * (across / 2 + shoulder * 0.85), pos, (base + height * 0.45) / 2 + 0.06),
                      (0.15, lead_w, base + height * 0.45))]
            for centre, size in parts:
                if along == "x":                                     # leads on the bottom and top instead
                    centre = (centre[1], centre[0], centre[2])
                    size = (size[1], size[0], size[2])
                b.box("metal", TIN, centre, size, metal=True)


def dual(pkg: Package, height: float | None = None) -> Model:
    """SOIC, TSSOP, MSOP, SSOP: body long along y, leads on the left and right sides, pin 1 upper left."""
    b = _Builder()
    length, width = pkg.length, pkg.width
    h = height or (1.45 if pkg.pitch >= 1.2 else 1.0)
    span = width + (2.1 if pkg.pitch >= 1.2 else 2.0)
    half = pkg.leads // 2
    b.box("body", BLACK, (0, 0, 0.1 + h / 2), (width, length, h))
    gull(width, span, half, half, pkg.pitch, h, min(0.45, pkg.pitch * 0.5), b)
    b.cylinder("label", (0.25, 0.25, 0.27), (-width / 2 + 0.6, length / 2 - 0.6, 0.1 + h + 0.005), 0.25, 0.01, 12)
    return b.model()


def sot(pkg: Package) -> Model:
    """SOT parts: body long along y, leads (and a tab) on the left and right."""
    b = _Builder()
    length, width = pkg.length, pkg.width
    h = 1.6 if pkg.length > 4 else 1.0
    left, _, right, _ = pkg.leads_per_side or (pkg.leads - pkg.leads // 2, 0, pkg.leads // 2, 0)
    pitch = pkg.pitch or 0.95
    span = width + (2.2 if pkg.length > 4 else 1.1)
    b.box("body", BLACK, (0, 0, 0.1 + h / 2), (width, length, h))
    tab_side = right == 1 and pkg.length > 4
    gull(width, span, left, 0 if tab_side else right, pitch, h, min(0.45, pitch * 0.45), b)
    if tab_side:
        b.box("metal", TIN, (width / 2 + (span - width) / 4, 0, 0.06), ((span - width) / 2, length * 0.5, 0.12),
              metal=True)
    return b.model()


def quad(pkg: Package, height: float | None = None) -> Model:
    """QFP with gull-wing leads, or QFN/LGA with pads round the bottom and an exposed pad."""
    b = _Builder()
    side = pkg.length
    q = pkg.leads // 4
    no_leads = pkg.layout == "bottom" or re.search(r"QFN|DFN|LGA|SON", pkg.name, re.I)
    if no_leads:
        h = height or (0.9 if side >= 3 else 0.8)
        b.box("body", BLACK, (0, 0, h / 2), (side, side, h))
        for k in range(q):
            pos = (k - (q - 1) / 2) * pkg.pitch
            for cx, cy, sx, sy in ((-side / 2 + 0.2, pos, 0.4, pkg.pitch * 0.5), (side / 2 - 0.2, pos, 0.4, pkg.pitch * 0.5),
                                   (pos, -side / 2 + 0.2, pkg.pitch * 0.5, 0.4), (pos, side / 2 - 0.2, pkg.pitch * 0.5, 0.4)):
                b.box("metal", TIN, (cx, cy, 0.1), (sx + 0.01, sy, 0.2), metal=True)
        b.box("metal", TIN, (0, 0, 0.01), (side * 0.6, side * 0.6, 0.02), metal=True)
    else:
        h = height or 1.4
        span = side + 2.0
        b.box("body", BLACK, (0, 0, 0.1 + h / 2), (side, side, h))
        lead_w = min(0.3, pkg.pitch * 0.5)
        gull(side, span, q, q, pkg.pitch, h, lead_w, b)
        gull(side, span, q, q, pkg.pitch, h, lead_w, b, along="x")
        h += 0.1
    b.cylinder("label", (0.25, 0.25, 0.27), (-side / 2 + 0.7, side / 2 - 0.7, h + 0.005), min(0.35, side * 0.06), 0.01, 12)
    return b.model()


def dip(pins: int, wide: bool = False) -> Model:
    b = _Builder()
    half = pins // 2
    length = half * 2.54 + 0.3
    width = 13.7 if wide else 6.35
    rows = 15.24 if wide else 7.62
    b.box("body", BLACK, (0, 0, 0.5 + 1.65), (width, length, 3.3))
    for k in range(half):
        y = (k - (half - 1) / 2) * 2.54
        for x in (-rows / 2, rows / 2):
            b.box("metal", TIN, (x, y, -1.5 + 1.4), (0.5, 0.5, 3.0 + 2.8), metal=True)
            b.box("metal", TIN, ((x + math.copysign(width / 2, x)) / 2, y, 1.9), (abs(x) - width / 2 + 0.1, 0.5, 0.25), metal=True)
    return b.model()


def header(columns: int, rows: int, pitch: float = 2.54, socket: bool = False) -> Model:
    """Pin header (or socket): columns along y from pin 1, rows along x."""
    b = _Builder()
    for i in range(rows):
        for k in range(columns):
            x, y = i * pitch, -k * pitch
            if socket:
                b.box("body", BLACK, (x, y, 4.25), (pitch, pitch, 8.5))
                b.box("label", (0.02, 0.02, 0.02), (x, y, 8.505), (0.9, 0.9, 0.01))
            else:
                b.box("body", BLACK, (x, y, 1.25), (pitch, pitch, 2.5))
                b.box("metal", GOLD, (x, y, (8.5 - 3.0) / 2), (0.64, 0.64, 11.5), metal=True)
    return b.model()


def crystal(length: float, width: float, through: bool = False) -> Model:
    b = _Builder()
    if through:                                                 # HC-49 can
        b.box("metal", ALU, (0, 0, 1.75), (length, width, 3.5), metal=True)
        b.box("metal", ALU, (0, 0, 0.15), (length + 0.4, width + 0.4, 0.3), metal=True)
    else:
        b.box("body", CERAMIC, (0, 0, 0.2), (length, width, 0.4))
        b.box("metal", ALU, (0, 0, 0.55), (length * 0.9, width * 0.88, 0.3), metal=True)
    return b.model()


def electrolytic(diameter: float, height: float, smd: bool = True) -> Model:
    b = _Builder()
    if smd:
        b.box("body", BLACK, (0, 0, 0.6), (diameter + 0.3, diameter + 0.3, 1.2))
        b.cylinder("metal", ALU, (0, 0, 1.2 + (height - 1.2) / 2), diameter / 2, height - 1.2, 32, metal=True)
        b.box("label", (0.12, 0.12, 0.13), (-diameter * 0.22, 0, height + 0.005), (diameter * 0.3, diameter * 0.5, 0.01))
    else:
        b.cylinder("body", (0.1, 0.12, 0.35), (0, 0, height / 2 + 0.3), diameter / 2, height, 32)
        b.cylinder("metal", ALU, (0, 0, height + 0.31), diameter / 2 * 0.9, 0.02, 32, metal=True)
    return b.model()


def button(width: float = 6.0, depth: float = 6.0, height: float = 3.5, smd: bool = True) -> Model:
    b = _Builder()
    base = height * 0.55
    b.box("body", BLACK, (0, 0, base / 2), (width, depth, base))
    b.box("metal", ALU, (0, 0, base + 0.1), (width * 0.98, depth * 0.98, 0.2), metal=True)
    b.cylinder("cap", (0.12, 0.12, 0.13), (0, 0, base + 0.2 + (height - base - 0.2) / 2), min(width, depth) * 0.29,
               height - base - 0.2, 24)
    for sx in (-1, 1):
        for sy in (-1, 1):
            b.box("metal", TIN, (sx * (width / 2 + 0.5), sy * depth * 0.32, 0.1), (1.0, 0.7, 0.2), metal=True)
    return b.model()


def display(width: float, depth: float, height: float = 2.5) -> Model:
    """A display module: its board, the glass on it and the dark screen on top."""
    b = _Builder()
    b.box("body", (0.1, 0.22, 0.45), (0, 0, 0.8), (width, depth, 1.6))
    b.box("body", (0.12, 0.12, 0.13), (0, 0, 1.6 + (height - 1.6) / 2), (width * 0.94, depth * 0.8, height - 1.6))
    b.box("screen", (0.02, 0.03, 0.05), (0, 0, height + 0.005), (width * 0.86, depth * 0.66, 0.01))
    return b.model()


def plain(width: float, depth: float, height: float, colour: tuple = BLACK) -> Model:
    b = _Builder()
    b.box("body", colour, (0, 0, height / 2), (max(0.2, width), max(0.2, depth), max(0.05, height)))
    return b.model()


def round_led(diameter: float, colour: tuple) -> Model:
    b = _Builder()
    h = diameter * 1.7
    b.cylinder("lens", colour, (0, 0, 1.0 + h / 2), diameter / 2, h, 28, alpha=0.8)
    b.cylinder("lens", colour, (0, 0, 1.0 + 0.5), diameter / 2 + 0.4, 1.0, 28, alpha=0.8)
    for x in (-1.27, 1.27):
        b.box("metal", TIN, (x, 0, 0.5 - 1.5), (0.5, 0.5, 4.0), metal=True)
    return b.model()


# --- choosing a body -------------------------------------------------------------------------------------------

def led_colour(text: str) -> tuple:
    low = text.lower()
    return next((c for name, c in LED_COLOURS.items() if name in low), LED_COLOURS["red"])


def for_part(kind: str, package: str = "", footprint: str = "", value: str = "",
             extent: tuple[float, float] | None = None, through: bool = False) -> tuple[Model, str]:
    """A generated body for a part: (model, what it was made as). ``extent``: the footprint's size along its x and
    y (from its pads) when the package is not known."""
    text = f"{package} {footprint}"
    upper = text.upper()
    pkg = find_package(package) if package else None
    if pkg is None:
        from ..importer.pcb_files.board import normalise_package
        name = normalise_package(footprint) if footprint else ""
        pkg = find_package(name) if name else None
    m = re.search(r"(\d)X0?(\d+)", upper)
    if kind == "connector" and m and re.search(r"HEADER|HDR|PIN|SOCKET|CONN", upper):
        rows, cols = sorted((int(m.group(1)), int(m.group(2))))
        return header(cols, rows, socket="SOCKET" in upper or "FEMALE" in upper), f"header {rows}x{cols}"
    if kind == "display" or re.search(r"OLED|LCD|DISPLAY|TFT|SSD13|ST77", upper + value.upper()):
        w, d = extent or (27.0, 27.0)
        return display(max(w, 5.0), max(d, 5.0)), "display"
    if kind == "button" or re.search(r"SW_PUSH|TACT|PUSH|BUTTON|KEY", upper):
        w, d = extent or (6.0, 6.0)
        side = max(3.0, min(12.0, min(w, d) * 0.7 if extent else 6.0))
        return button(side, side, 3.5 if side >= 5 else 2.0), "push button"
    if kind == "led":
        colour = led_colour(f"{value} {footprint} {package}")
        m = re.search(r"(?:D|LED[_\-]?)(3|5)(?:\.0)?MM", upper)
        if through or m:
            return round_led(float(m.group(1)) if m else 5.0, colour), "round LED"
        if pkg is not None:
            return chip(pkg.length, pkg.width, max(0.5, min(1.0, pkg.width * 0.8)), "led", colour), f"LED {pkg.name}"
        w, d = extent or (2.0, 1.25)
        return chip(max(w, d) * 0.8, min(w, d) * 0.8, 0.7, "led", colour), "LED"
    if pkg is not None:
        if pkg.layout == "two-terminal":
            if "electrolytic" in pkg.name.lower():
                return electrolytic(pkg.length - 0.3, 5.4), pkg.name
            if pkg.name.startswith(("SOD", "SMA", "SMB", "SMC", "PowerDI", "MELF", "MiniMELF")) or \
                    pkg.name.startswith("Tantalum"):
                return sod(pkg, 1.1 if not pkg.name.startswith("Tantalum") else 1.6), pkg.name
            if "crystal" in pkg.kinds or pkg.name.startswith("HC-49"):
                return crystal(pkg.length, pkg.width, through), pkg.name
            if "inductor" in pkg.name.lower():
                return plain(pkg.length, pkg.width, pkg.length * 0.5, GREY), pkg.name
            what = kind if kind in ("resistor", "capacitor", "inductor", "diode", "fuse") else "resistor"
            height = CHIP_HEIGHT.get(pkg.name, 0.5) * (1.6 if what == "capacitor" else 1.0)
            return chip(pkg.length, pkg.width, height, what), pkg.name
        if pkg.layout == "sot":
            return sot(pkg), pkg.name
        if pkg.layout == "dual":
            if re.search(r"DFN|SON", pkg.name):
                return quad(pkg), pkg.name
            return dual(pkg), pkg.name
        if pkg.layout in ("quad", "bottom"):
            if "crystal" in pkg.kinds:
                return crystal(pkg.length, pkg.width), pkg.name
            return quad(pkg), pkg.name
    m = re.search(r"(?:^|[_\-\s])P?DIP-?(\d+)", upper)
    if m:
        return dip(int(m.group(1)), "15.24" in upper or int(m.group(1)) >= 32), f"DIP-{m.group(1)}"
    if re.search(r"HC-?49", upper):
        return crystal(11.0, 4.7, through=True), "HC-49"
    m = re.search(r"CP_ELEC_(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)", upper) or re.search(r"D(\d+(?:\.\d+)?)MM[_\-]H(\d+(?:\.\d+)?)MM", upper)
    if m or kind == "capacitor" and through:
        d, h = (float(m.group(1)), float(m.group(2))) if m else (5.0, 11.0)
        return electrolytic(d, h, smd="SMD" in upper or "ELEC" in upper), "electrolytic"
    w, d = extent or (2.0, 2.0)
    area = w * d
    height = 0.6 if area < 8 else 1.2 if area < 60 else 2.5 if area < 400 else 4.0
    colour = {"connector": (0.9, 0.89, 0.84), "crystal": ALU, "relay": (0.2, 0.4, 0.75)}.get(kind, BLACK)
    if kind == "connector":
        height = max(height, 3.0)
    return plain(w * 0.9, d * 0.9, height, colour), "box"
