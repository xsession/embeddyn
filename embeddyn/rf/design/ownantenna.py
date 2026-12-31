"""An antenna of one's own: a shape with sizes, or wires drawn freely, or a patch or a horn. What it does, and sizes that do it better.

A design is {"shape", "frequency" (MHz), "z0" (Ω), "metal", "sizes" {name: mm or a count}}, for wires of one's own with "wires"
[{"name", "a", "b" (mm), "d" (mm)}], "feed" {"wire" (its name), "at" (0 … 1)} and "ground" instead of the sizes. x is to the right,
y ahead, z up. Wires are solved (wires.py); a patch and a horn are formulas (Balanis, Antenna Theory, chapters 13 and 14)."""
from __future__ import annotations

import math
from typing import Any, Callable, Mapping

import numpy as np
from scipy.optimize import minimize

from . import wires
from .circuit import DesignError
from .lines import C0, ETA0, MU0
from .wires import Port, Wire

METALS = {"copper": 5.8e7, "aluminium": 3.5e7, "brass": 1.5e7, "steel": 1.4e6, "ideal": 0.0}
MOST_WIRES = 120
STEP = 5                                                 # degrees between the values of a kept pattern
FLOOR = -40.0

V = tuple[float, float, float]
Made = tuple[list[Wire], list[Port]]
S = dict[str, float]


def _bars(*rows: tuple[str, V, V], d: float) -> list[Wire]:
    return [Wire(a, b, d / 2, name) for name, a, b in rows]


def _across(name: str, long: float, y: float = 0.0, z: float = 0.0) -> tuple[str, V, V]:
    return name, (-long / 2, y, z), (long / 2, y, z)


def _ring(name: str, points: list[V], d: float) -> list[Wire]:
    return [Wire(p, points[(i + 1) % len(points)], d / 2, f"{name} {i + 1}") for i, p in enumerate(points)]


def _dipole(s: S) -> Made:
    return _bars(_across("dipole", s["length"]), d=s["d"]), [Port(0)]


def _folded(s: S) -> Made:
    x, z = s["length"] / 2, s["gap"] / 2
    return _ring("side", [(-x, 0, -z), (x, 0, -z), (x, 0, z), (-x, 0, z)], s["d"]), [Port(0)]


def _yagi(s: S) -> Made:
    n = _count(s, "directors", 0, 20)
    rows = [_across("driven", s["driven"]), _across("reflector", s["reflector"], -s["behind"])]
    rows += [_across(f"director {k + 1}", s["director"] * (1 - s["taper"] / 100 * k), s["first"] + k * s["step"]) for k in range(n)]
    return _bars(*rows, d=s["d"]), [Port(0)]


def _loop(s: S) -> Made:
    a = s["side"] / 2
    return _ring("side", [(-a, 0, -a), (a, 0, -a), (a, 0, a), (-a, 0, a)], s["d"]), [Port(0)]


def _quad(s: S) -> Made:
    a, b, y = s["side"] / 2, s["reflector"] / 2, -s["behind"]
    return _ring("driven", [(-a, 0, -a), (a, 0, -a), (a, 0, a), (-a, 0, a)], s["d"]) + _ring("reflector", [(-b, y, -b), (b, y, -b), (b, y, b), (-b, y, b)], s["d"]), [Port(0)]


def _moxon(s: S) -> Made:
    x, y0, y1, y2 = s["width"] / 2, 0.0, -s["driven_tail"], -s["driven_tail"] - s["gap"]
    y3 = y2 - s["reflector_tail"]
    return _bars(("driven", (-x, y0, 0), (x, y0, 0)), ("tail left", (-x, y0, 0), (-x, y1, 0)), ("tail right", (x, y0, 0), (x, y1, 0)), ("reflector", (-x, y3, 0), (x, y3, 0)),
                 ("reflector tail left", (-x, y3, 0), (-x, y2, 0)), ("reflector tail right", (x, y3, 0), (x, y2, 0)), d=s["d"]), [Port(0)]


def _ground_plane(s: S) -> Made:
    n, drop = _count(s, "radials", 2, 12), math.radians(s["droop"])
    reach, down = s["radial"] * math.cos(drop), s["radial"] * math.sin(drop)
    rows = [("whip", (0, 0, 0), (0, 0, s["whip"]))]
    rows += [(f"radial {k + 1}", (0, 0, 0), (reach * math.sin(math.tau * k / n), reach * math.cos(math.tau * k / n), -down)) for k in range(n)]
    return _bars(*rows, d=s["d"]), [Port(0, 0.0)]


def _whip(s: S) -> Made:
    return _bars(("whip", (0, 0, 0), (0, 0, s["whip"])), d=s["d"]), [Port(0, 0.0)]


def _inverted_f(s: S) -> Made:
    x, h, t = s["length"], s["height"], s["tap"]
    return _bars(("feed", (t, 0, 0), (t, 0, h)), ("short", (0, 0, 0), (0, 0, h)), ("inner arm", (0, 0, h), (t, 0, h)), ("arm", (t, 0, h), (x, 0, h)), d=s["d"]), [Port(0, 0.0)]


def _helix(s: S) -> Made:
    r, turns, each = s["diameter"] / 2, s["turns"], 10
    if not 1 <= turns <= 12:
        raise DesignError("1 to 12 turns")
    foot, n = s["d"] * 2, max(3, round(turns * each))
    points = [(r * math.cos(math.tau * k / each), r * math.sin(math.tau * k / each), foot + s["pitch"] * k / each) for k in range(n + 1)]
    return [Wire((r, 0, 0), points[0], s["d"] / 2, "foot")] + [Wire(p, q, s["d"] / 2, f"turn {k // each + 1}") for k, (p, q) in enumerate(zip(points, points[1:]))], [Port(0, 0.0)]


def _log_periodic(s: S) -> Made:
    if not 0.7 <= s["ratio"] <= 0.97:
        raise DesignError("the ratio of one element to the next: 0.7 to 0.97")
    longs = [s["longest"]]
    while longs[-1] > s["shortest"] and len(longs) < 24:
        longs.append(longs[-1] * s["ratio"])
    y, places = 0.0, []
    for long in longs:
        places.append(y)
        y += 2 * s["spacing"] * long
    z, front, d = s["boom_gap"] / 2, places[-1], s["d"]
    out = [Wire((0, front, -z), (0, front, z), d / 2, "feed")]
    for k, (long, at) in enumerate(zip(longs, places)):
        side = 1 if k % 2 else -1
        for up in (1, -1):
            out.append(Wire((0, at, up * z), (up * side * long / 2, at, up * z), d / 2, f"element {k + 1}"))
            if k:
                out.append(Wire((0, places[k - 1], up * z), (0, at, up * z), d / 2, "boom"))
    return out, [Port(0)]


def _discone(s: S) -> Made:
    n, open_ = _count(s, "rods", 4, 16), math.radians(s["angle"] / 2)
    reach, down, gap = s["cone"] * math.sin(open_), s["cone"] * math.cos(open_), s["gap"]
    way = [(math.sin(math.tau * k / n), math.cos(math.tau * k / n)) for k in range(n)]
    return _bars(("feed", (0, 0, 0), (0, 0, gap)), *((f"cone {k + 1}", (0, 0, 0), (reach * x, reach * y, -down)) for k, (x, y) in enumerate(way)),
                 *((f"disc {k + 1}", (0, 0, gap), (s["disc"] / 2 * x, s["disc"] / 2 * y, gap)) for k, (x, y) in enumerate(way)), d=s["d"]), [Port(0)]


def _crossed(s: S) -> Made:
    a, h, y = s["length"] / 2, s["above"], 0.01 * s["length"] + 2 * s["d"]          # the second one just above the first
    return [Wire((-a, 0, h), (a, 0, h), s["d"] / 2, "first"), Wire((0, -a, h + y), (0, a, h + y), s["d"] / 2, "second")], [Port(0), Port(1, volts=-1j)]


def _count(s: S, key: str, low: int, high: int) -> int:
    n = round(s[key])
    if n != s[key] or not low <= n <= high:
        raise DesignError(f"{key}: {low} to {high}")
    return n


# size: (name, what it says, start: parts of a wavelength, or (value,) as it is, unit, may be tuned)
_D = ("d", "Wire thickness", 0.004, "mm", False)
SHAPES: dict[str, dict[str, Any]] = {
    "dipole": {"name": "Dipole", "text": "A straight wire of half a wavelength, fed in the middle. The plainest antenna.", "make": _dipole, "sizes": [("length", "Length", 0.475, "mm", True), _D]},
    "folded": {"name": "Folded dipole", "text": "A flat loop of half a wavelength: four times the impedance of a dipole, and a wider band.", "make": _folded, "z0": 300,
               "sizes": [("length", "Length", 0.46, "mm", True), ("gap", "Between the wires", 0.03, "mm", False), _D]},
    "yagi": {"name": "Yagi", "text": "A dipole with a longer rod behind and shorter ones ahead: a beam from simple rods.", "make": _yagi, "sizes": [
        ("directors", "Directors", (3,), "", False), ("driven", "Driven", 0.48, "mm", True), ("reflector", "Reflector", 0.507, "mm", True), ("director", "First director", 0.43, "mm", True),
        ("taper", "Each next is shorter by", (0.5,), "%", False), ("behind", "Reflector behind", 0.202, "mm", True), ("first", "First director ahead", 0.12, "mm", True), ("step", "Between directors", 0.225, "mm", True), _D]},
    "moxon": {"name": "Moxon", "text": "Two elements with their ends bent towards each other: small, and quiet to the back.", "make": _moxon, "sizes": [
        ("width", "Width", 0.356, "mm", True), ("driven_tail", "Driven element's tails", 0.0476, "mm", True), ("gap", "Gap of the tails", 0.0161, "mm", True), ("reflector_tail", "Reflector's tails", 0.07, "mm", True), _D]},
    "loop": {"name": "Square loop", "text": "One wavelength of wire in a square: a little more gain than a dipole, to the front and back.", "make": _loop, "z0": 100, "sizes": [("side", "Side", 0.272, "mm", True), _D]},
    "quad": {"name": "Quad", "text": "A square loop with a second one behind it as reflector.", "make": _quad, "sizes": [("side", "Driven side", 0.2523, "mm", True), ("reflector", "Reflector side", 0.2757, "mm", True), ("behind", "Reflector behind", 0.113, "mm", True), _D]},
    "ground_plane": {"name": "Ground plane", "text": "A whip on radials that slope down: even all around, upright waves, for a mast.", "make": _ground_plane, "sizes": [
        ("whip", "Whip", 0.2302, "mm", True), ("radials", "Radials", (4,), "", False), ("radial", "Radial length", 0.243, "mm", True), ("droop", "They slope down", (40,), "°", True), _D]},
    "whip": {"name": "Whip on metal", "text": "A quarter-wave rod on a large metal surface: a car's roof, a metal case.", "make": _whip, "ground": True, "z0": 50, "sizes": [("whip", "Whip", 0.237, "mm", True), _D]},
    "inverted_f": {"name": "Inverted F", "text": "A low bent wire over a ground, matched by where it is fed. The one in small devices.", "make": _inverted_f, "ground": True, "sizes": [
        ("length", "Arm", 0.205, "mm", True), ("height", "Height", 0.06, "mm", True), ("tap", "Feed from the short", 0.011, "mm", True), _D]},
    "helix": {"name": "Helix", "text": "A coil before a metal disc: round polarisation, for satellites and drones.", "make": _helix, "ground": True, "turned": True, "z0": 140, "sizes": [
        ("diameter", "Diameter", 0.37, "mm", True), ("pitch", "Between turns", 0.185, "mm", True), ("turns", "Turns", (6,), "", False), _D]},
    "crossed": {"name": "Crossed dipoles", "text": "Two dipoles a quarter turn apart over a ground: round polarisation from the sky, for weather satellites.", "make": _crossed, "ground": True, "sizes": [
        ("length", "Length", 0.47, "mm", True), ("above", "Above the ground", 0.3, "mm", False), _D]},
    "log_periodic": {"name": "Log-periodic", "text": "Many dipoles on two booms: the same beam over a wide band.", "make": _log_periodic, "z0": 100, "wide": (0.95, 2.1), "sizes": [
        ("longest", "Longest element", 0.52, "mm", True), ("shortest", "Shortest element", 0.17, "mm", True), ("ratio", "Each next, of the last", (0.88,), "", False), ("spacing", "Spacing, of twice the length", (0.08,), "", False), ("boom_gap", "Between the booms", 0.012, "mm", False), ("d", "Rod thickness", 0.004, "mm", False)]},
    "discone": {"name": "Discone", "text": "A disc over a cone of rods: even all around over a very wide band.", "make": _discone, "wide": (0.8, 3.5), "sizes": [
        ("cone", "Cone rods", 0.376, "mm", True), ("disc", "Disc across", 0.223, "mm", True), ("angle", "Cone opens", (60,), "°", False), ("gap", "Gap", 0.008, "mm", False), ("rods", "Rods", (8,), "", False), ("d", "Rod thickness", 0.003, "mm", False)]},
    "patch": {"name": "Patch", "text": "A rectangle of copper on a board over a ground: flat, and looks to one side. By formulas.", "z0": 50, "sizes": [
        ("length", "Length", None, "mm", True), ("width", "Width", None, "mm", True), ("inset", "Feed from the edge", None, "mm", True), ("height", "Board thickness", (1.6,), "mm", False), ("er", "εr of the board", (4.3,), "", False), ("tand", "tan δ", (0.02,), "", False)]},
    "horn": {"name": "Horn", "text": "A waveguide that opens to a funnel: clean and wide-band gain for microwaves. By formulas.", "sizes": [
        ("wide", "Mouth wide", 2.75, "mm", True), ("high", "Mouth high", 2.1, "mm", True), ("length", "Funnel length", 2.4, "mm", True), ("a", "Waveguide wide", 0.72, "mm", False), ("b", "Waveguide high", 0.33, "mm", False)]},
}
FREE = {"name": "Your own wires", "text": "Any wires you like, each from a point to a point."}


# -- the design as wires -----------------------------------------------------------------------------------------------------------------
def start(shape: str, frequency: float) -> dict[str, Any]:
    """A design to begin with, its sizes for this frequency (MHz)."""
    if shape not in SHAPES:
        raise DesignError(f"there is no antenna shape {shape!r}")
    row, lam = SHAPES[shape], C0 / (_frequency({"frequency": frequency}) * 1e3)      # mm
    if shape == "patch":
        sizes = _patch_start(frequency * 1e6)
    else:
        sizes = {key: first[0] if isinstance(first, tuple) else _neat(min(first * lam, 6.0) if key == "d" else first * lam) for key, _, first, _, _ in row["sizes"]}
    return {"shape": shape, "frequency": frequency, "z0": row.get("z0", 50), "metal": "copper", "sizes": sizes}


def _neat(v: float) -> float:
    return float(f"{v:.4g}")


def _frequency(doc: Mapping[str, Any]) -> float:
    try:
        f = float(doc.get("frequency") or 0)
    except (TypeError, ValueError):
        f = 0.0
    if not 0.1 <= f <= 300e3:
        raise DesignError("the frequency: 0.1 MHz to 300 GHz")
    return f


def _sizes(doc: Mapping[str, Any]) -> S:
    given, out = doc.get("sizes") or {}, {}
    for key, label, _, unit, _ in SHAPES[doc["shape"]]["sizes"]:
        try:
            v = float(given[key])
        except (KeyError, TypeError, ValueError):
            raise DesignError(f"{label.lower()}: a number is missing") from None
        if not math.isfinite(v) or v < 0 or (v == 0 and key not in ("taper", "droop", "directors", "tand", "inset")):
            raise DesignError(f"{label.lower()} must be above 0")
        out[key] = v / 1000 if unit == "mm" else v
    return out


def lay(doc: Mapping[str, Any]) -> tuple[list[Wire], list[Port], bool, bool]:
    """(wires in m, feeds, over a ground, is its own up the way ahead)."""
    shape = doc.get("shape")
    if shape in SHAPES and "make" in SHAPES[shape]:
        row = SHAPES[shape]
        return *row["make"](_sizes(doc)), bool(row.get("ground")), bool(row.get("turned"))
    if shape != "free":
        raise DesignError(f"there is no antenna shape {shape!r}")
    rows, made, names = doc.get("wires") or [], [], []
    if len(rows) > MOST_WIRES:
        raise DesignError(f"{len(rows)} wires; {MOST_WIRES} are the most")
    for k, row in enumerate(rows):
        name = str(row.get("name") or f"wire {k + 1}")
        try:
            a, b, d = (tuple(float(v) / 1000 for v in row[key]) for key in ("a", "b")), None, float(row["d"]) / 2000
            a, b = a
            if len(a) != 3 or len(b) != 3:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise DesignError(f"{name}: three numbers for each end, and its thickness") from None
        names.append(name)
        made.append(Wire(a, b, d, name))
    feed = doc.get("feed") or {}
    if feed.get("wire") not in names:
        raise DesignError("say which wire is fed")
    return made, [Port(names.index(feed["wire"]), float(feed.get("at", 0.5)))], bool(doc.get("ground")), False


def as_wires(doc: Mapping[str, Any]) -> dict[str, Any]:
    """The same antenna as wires of one's own, to change by hand. One that stands on its disc looks up then."""
    made, ports, ground, _ = lay(doc)
    if len(ports) > 1:
        raise DesignError("this one has two feeds: it stays a ready shape")
    names: dict[str, int] = {}
    rows = []
    for w in made:
        names[w.name] = count = names.get(w.name, 0) + 1
        ends = [[round(float(v) * 1000, 4) + 0.0 for v in p] for p in (w.a, w.b)]
        rows.append({"name": w.name if count == 1 else f"{w.name} ({count})", "a": ends[0], "b": ends[1], "d": round(w.radius * 2000, 4)})
    return {**{k: v for k, v in doc.items() if k != "sizes"}, "shape": "free", "wires": rows, "feed": {"wire": rows[ports[0].wire]["name"], "at": ports[0].at}, "ground": ground}


def _turn(p: Any, turned: bool) -> list[float]:
    """A point as it is mounted: what stands on its disc looks ahead."""
    x, y, z = (float(v) for v in p)
    return [x, z, -y] if turned else [x, y, z]


# -- by formulas ---------------------------------------------------------------------------------------------------------------------------
def _patch_start(f: float, h: float = 1.6e-3, er: float = 4.3, tand: float = 0.02) -> S:
    h = min(h, _neat(0.02 * C0 / f))
    w = C0 / (2 * f) * math.sqrt(2 / (er + 1))
    eff, more = _fringe(w, h, er)
    s = {"length": C0 / (2 * f * math.sqrt(eff)) - 2 * more, "width": w, "inset": 0.0, "height": h, "er": er, "tand": tand}
    edge = _patch(s, 5.8e7)["edge"]
    s["inset"] = s["length"] / math.pi * math.acos(math.sqrt(min(1.0, 50 / edge)))
    return {k: _neat(v * 1000) if k in ("length", "width", "inset", "height") else v for k, v in s.items()}


def _fringe(w: float, h: float, er: float) -> tuple[float, float]:
    eff = (er + 1) / 2 + (er - 1) / 2 / math.sqrt(1 + 12 * h / w)
    return eff, 0.412 * h * (eff + 0.3) * (w / h + 0.264) / ((eff - 0.258) * (w / h + 0.8))


def _patch(s: S, sigma: float) -> dict[str, float]:
    if not (s["er"] >= 1 and s["tand"] < 1 and s["inset"] <= s["length"] / 2):
        raise DesignError("a patch: εr from 1, tan δ below 1, and the feed between edge and middle")
    eff, more = _fringe(s["width"], s["height"], s["er"])
    f0 = C0 / (2 * (s["length"] + 2 * more) * math.sqrt(eff))
    k, w, long = 2 * math.pi * f0 / C0, s["width"], s["length"]
    if s["height"] > 0.06 * C0 / f0:
        raise DesignError("the board is too thick for these formulas: below 6 % of a wavelength")
    th = np.linspace(1e-6, math.pi - 1e-6, 2001)
    slot = (np.sin(k * w / 2 * np.cos(th)) / np.cos(th)) ** 2 * np.sin(th) ** 3
    from scipy.special import j0
    own, both = (float(((q[1:] + q[:-1]) / 2 * np.diff(th)).sum()) / (120 * math.pi ** 2) for q in (slot, slot * j0(k * long * np.sin(th))))
    space = 1 / (2 * (own + both))
    c = s["er"] / (ETA0 * C0) * w * long / (2 * s["height"])
    q_space = 2 * math.pi * f0 * c * space
    q_metal = s["height"] * math.sqrt(math.pi * f0 * MU0 * sigma) if sigma else 1e9
    q = 1 / (1 / q_space + 1 / q_metal + s["tand"])
    return {"f0": f0, "q": q, "edge": space * q / q_space, "efficiency": q / q_space}


def _patch_field(s: S, f: float, az: np.ndarray, el: np.ndarray) -> np.ndarray:
    """Power pattern of the patch, upright currents, looking ahead: two slots along x, above each other."""
    k, look = 2 * math.pi * f / C0, wires.towards(az, el)
    x, y, z = look[..., 0], look[..., 1], look[..., 2]
    side = np.sinc(k * s["width"] / 2 * x / math.pi)
    pair = np.cos(k * s["length"] / 2 * z)
    return np.where(y > 0, (side * pair) ** 2 * (1 - x * x), 1e-3 * (side * pair) ** 2)      # behind: the ground's edge, a guess


def _horn_check(s: S, f: float) -> None:
    if s["a"] <= C0 / f / 2:
        raise DesignError(f"the waveguide does not carry this frequency: it needs to be wider than {C0 / f * 500:.3g} mm")
    if s["wide"] < s["a"] or s["high"] < s["b"]:
        raise DesignError("the mouth is smaller than the waveguide")


def _horn_field(s: S, f: float, az: np.ndarray, el: np.ndarray) -> np.ndarray:
    k, look = 2 * math.pi * f / C0, wires.towards(az, el)

    def over(size: float, throat: float, shape: Callable[[np.ndarray], np.ndarray], to: np.ndarray) -> np.ndarray:
        n = max(41, int(size * f / C0 * 24) | 1)
        q = (np.arange(n) + 0.5) / n * size - size / 2
        slant = s["length"] * size / (size - throat) if size > throat * 1.0001 else 1e9
        lit = shape(q / size) * np.exp(-1j * k * q * q / (2 * slant)) * size / n
        flat, where = np.unique(np.round(to, 6), return_inverse=True)
        return (np.exp(1j * k * np.outer(flat, q)) @ lit)[where].reshape(to.shape)
    e = over(s["wide"], s["a"], lambda q: np.cos(math.pi * q), look[..., 0]) * over(s["high"], s["b"], np.ones_like, look[..., 2])
    y = look[..., 1]
    return np.where(y > 0, abs(e) ** 2 * ((1 + np.maximum(y, 0)) / 2) ** 2, 1e-4 * abs(e) ** 2)


# -- what it does --------------------------------------------------------------------------------------------------------------------------
class Antenna:
    """A design that can be asked: impedance and gain at a frequency, and the pattern."""

    def __init__(self, doc: Mapping[str, Any], low: float = 1.0, high: float = 1.0) -> None:
        """``low`` … ``high``: the frequencies it will be asked for, of the design's own."""
        self.doc, self.f0 = doc, _frequency(doc) * 1e6
        self.kind = str(doc.get("shape"))
        self.sigma = METALS.get(str(doc.get("metal") or "copper"), 5.8e7)
        self.z0 = float(doc.get("z0") or 50)
        if not 1 <= self.z0 <= 5000:
            raise DesignError("the line's impedance: 1 to 5000 Ω")
        self.mesh, self.sizes, self.cache = None, {}, {}
        if self.kind in ("patch", "horn"):
            self.sizes, self.ground, self.turned = _sizes(doc), False, False
            if self.kind == "patch":
                self.found = _patch(self.sizes, self.sigma)
            else:
                _horn_check(self.sizes, self.f0)
        else:
            made, ports, self.ground, self.turned = lay(doc)
            self.mesh = wires.Mesh(made, ports, self.f0 * high, self.ground, 20.0 if high < 1.5 else 14.0, self.sigma)
            if high > low:
                self.mesh.prepare(self.f0 * low, self.f0 * high)

    def solved(self, f: float) -> wires.Solved:
        if f not in self.cache:
            self.cache[f] = self.mesh.solve(f)
        return self.cache[f]

    def impedance(self, f: float) -> complex | None:
        if self.mesh:
            seen = self.solved(f).z
            return sum(seen) / len(seen)
        if self.kind == "horn":
            return None
        p = self.found
        return p["edge"] * math.cos(math.pi * self.sizes["inset"] / self.sizes["length"]) ** 2 / (1 + 1j * p["q"] * (f / p["f0"] - p["f0"] / f))

    def mismatch(self, f: float) -> float:
        """The part of the power that goes back into the line."""
        z = self.impedance(f)
        return 0.0 if z is None else min(1.0, abs((z - self.z0) / (z + self.z0)) ** 2)

    def _own(self, az: Any, el: Any) -> tuple[Any, Any]:
        """The direction as the wires see it, for one that is mounted with its up ahead."""
        if not self.turned:
            return az, el
        x, y, z = np.moveaxis(wires.towards(az, el), -1, 0)
        return np.degrees(np.arctan2(x, -z)), np.degrees(np.arcsin(np.clip(y, -1, 1)))

    def gain(self, f: float, az: Any, el: Any) -> np.ndarray:
        """Over an even radiator, a number; its losses counted, the mismatch not."""
        az, el = np.broadcast_arrays(np.asarray(az, float), np.asarray(el, float))
        if self.mesh:
            return wires.gain(self.solved(f), *self._own(az, el))
        shape = (lambda a, e: _patch_field(self.sizes, f, a, e)) if self.kind == "patch" else (lambda a, e: _horn_field(self.sizes, f, a, e))
        if ("whole", f) not in self.cache:
            up, w = np.polynomial.legendre.leggauss(90)
            a, e = np.meshgrid(np.arange(0, 360, 2.0), np.degrees(np.arcsin(up)))
            self.cache["whole", f] = float((shape(a, e).mean(1) * w).sum() / 2)
        return shape(az, el) / self.cache["whole", f] * (self.found["efficiency"] if self.kind == "patch" else 1.0)

    def waves(self, f: float, az: float, el: float) -> tuple[complex, complex]:
        """(level, upright) field towards a direction, their squares add up to the gain."""
        g = math.sqrt(max(0.0, float(self.gain(f, az, el))))
        if not self.mesh:
            return 0j, complex(g)
        if self.turned:                                  # the axes of the wires, seen in the axes of the mount
            a, e = (float(v) for v in self._own(az, el))
            level, up = (complex(v) for v in wires.field_of(self.solved(f), a, e))
            ra, re = math.radians(a), math.radians(e)
            wave = level * np.array([math.cos(ra), -math.sin(ra), 0]) + up * np.array([-math.sin(ra) * math.sin(re), -math.cos(ra) * math.sin(re), math.cos(re)])
            wave = np.array([wave[0], wave[2], -wave[1]])
            ra, re = math.radians(az), math.radians(el)
            level, up = complex(wave @ [math.cos(ra), -math.sin(ra), 0]), complex(wave @ [-math.sin(ra) * math.sin(re), -math.cos(ra) * math.sin(re), math.cos(re)])
        else:
            level, up = (complex(v) for v in wires.field_of(self.solved(f), az, el))
        size = math.hypot(abs(level), abs(up))
        return (level / size * g, up / size * g) if size else (0j, 0j)

    @property
    def efficiency(self) -> float:
        return self.solved(self.f0).efficiency if self.mesh else self.found["efficiency"] if self.kind == "patch" else 1.0


def _span(doc: Mapping[str, Any]) -> tuple[float, float]:
    given = doc.get("sweep")
    if given:
        try:
            low, high = (float(v) / _frequency(doc) for v in given)
        except (TypeError, ValueError):
            raise DesignError("the sweep: two frequencies in MHz") from None
        if not 0.1 <= low < high <= 6 or not low <= 1 <= high:
            raise DesignError("the sweep must hold the frequency, and end below six times of it")
        return low, high
    return SHAPES.get(doc.get("shape"), {}).get("wide") or ((0.94, 1.06) if doc.get("shape") == "patch" else (0.85, 1.15))


def _polar(level: complex, up: complex) -> dict[str, Any]:
    """How the wave swings: its axial ratio in dB and what one calls it."""
    a, b, c = abs(level) ** 2, abs(up) ** 2, 2 * (level * np.conj(up)).real
    root = math.sqrt(max(0.0, (a - b) ** 2 + c * c))
    large, small = (a + b + root) / 2, max((a + b - root) / 2, 1e-12)
    ratio, tilt = 10 * math.log10(max(large, 1e-12) / small), math.degrees(math.atan2(c, a - b)) / 2
    # exp(+jωt), seen from behind the wave: up a quarter of a turn before right is clockwise, right-hand
    hand = "right-hand" if (up * np.conj(level)).imag > 0 else "left-hand"
    name = f"round, {hand}" if ratio < 3 else f"oval, {hand}" if ratio < 15 else "level" if abs(tilt) < 20 else "upright" if abs(tilt) > 70 else f"slanted {tilt:.0f}°"
    return {"ratio": ratio, "tilt": tilt, "name": name}


def _wide(angle: np.ndarray, db: np.ndarray, at: int) -> float | None:
    """The width of the lobe at index ``at`` of a closed cut, 3 dB below it."""
    n, total = len(db), 0.0
    for way in (1, -1):
        for k in range(1, n // 2 + 1):
            here, last = db[(at + way * k) % n], db[(at + way * (k - 1)) % n]
            if here < db[at] - 3:
                total += (k - 1 + (last - db[at] + 3) / max(last - here, 1e-9)) * (angle[1] - angle[0])
                break
        else:
            return None
    return total


def _db(x: Any) -> Any:
    return 10 * np.log10(np.maximum(x, 1e-12))


def evaluate(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Everything the designer shows."""
    low, high = _span(doc)
    ant = Antenna(doc, low, high)
    f0 = ant.f0
    fs = np.unique(np.append(np.linspace(low * f0, high * f0, 121 if ant.kind != "horn" else 41), f0))
    z = [ant.impedance(f) for f in fs]
    back = np.array([ant.mismatch(f) for f in fs])
    swr = (1 + np.sqrt(back)) / np.maximum(1 - np.sqrt(back), 1e-3)
    az, el = np.meshgrid(np.arange(-180, 180, 3.0), np.arange(-90, 91, 3.0))
    all_ = ant.gain(f0, az, el)
    i = int(all_.argmax())
    top_az, top_el = float(az.flat[i]), float(el.flat[i])
    for a, e in ((0.0, 0.0), (0.0, 90.0), (0.0, top_el)):    # as strong as anywhere: ahead, up, or around at that height
        if float(ant.gain(f0, a, e)) > 0.97 * all_.max():
            top_az, top_el = a, e
            break
    fine = np.arange(-180, 180, 1.0)
    flat = _db(ant.gain(f0, fine, top_el if abs(top_el) < 60 else 0.0))
    # upwards through the beam: from straight ahead over the top to behind
    lift = np.where(abs(fine) <= 90, fine, np.sign(fine) * 180 - fine)
    high_ = _db(ant.gain(f0, np.where(abs(fine) <= 90, top_az, top_az + 180), lift))
    top = float(_db(ant.gain(f0, top_az, top_el)))
    behind = float(_db(ant.gain(f0, top_az + 180, -top_el if not ant.ground or ant.turned else top_el)))
    at = int(np.argmin(abs(fs - f0)))
    good = np.sqrt(back) <= 1 / 3                        # VSWR 2
    band = None
    if good[at] and ant.kind != "horn":
        a = b = at
        while a > 0 and good[a - 1]:
            a -= 1
        while b < len(fs) - 1 and good[b + 1]:
            b += 1
        band = {"low": fs[a] / 1e6, "high": fs[b] / 1e6, "part": (fs[b] - fs[a]) / f0, "open": a == 0 or b == len(fs) - 1}
    x = np.array([q.imag for q in z]) if z[0] is not None else np.zeros(0)
    crossings = [float(fs[k] + (fs[k + 1] - fs[k]) * x[k] / (x[k] - x[k + 1])) / 1e6 for k in range(len(x) - 1) if x[k] * x[k + 1] < 0]
    some = np.linspace(0, len(fs) - 1, 13 if ant.mesh and len(ant.mesh.a) > 100 else 25).round().astype(int)
    spot = [float(_db(ant.gain(fs[k], top_az, top_el))) for k in some]
    waves = ant.waves(f0, top_az, top_el)
    directivity = top - float(_db(max(ant.efficiency, 1e-9)))
    notes = _notes(ant, doc, z[at], back[at])
    span = high - low
    step = 3 if ant.kind == "horn" else STEP
    out: dict[str, Any] = {
        "shape": ant.kind, "frequency": f0 / 1e6, "z0": ant.z0, "z": None if z[at] is None else [z[at].real, z[at].imag], "swr": float(swr[at]) if z[at] is not None else None,
        "back": float(back[at]), "gain": top, "realised": top + float(_db(1 - back[at])), "directivity": directivity, "efficiency": ant.efficiency, "at": [top_az, top_el],
        "front_to_back": top - behind if behind > -100 else None, "width": _wide(fine, flat, int(flat.argmax())), "height": _wide(fine, high_, int(high_.argmax())), "band": band, "resonances": crossings[:6],
        "polar": _polar(*waves), "element": max(0.0, 10 ** (directivity / 10) / 2 - 1), "wavelength": C0 / f0 * 1000, "size": None, "span": span,
        "sweep": {"f": fs / 1e6, "swr": np.minimum(swr, 50) if z[0] is not None else None, "s11": _db(back) if z[0] is not None else None,
                  "r": [q.real for q in z] if z[0] is not None else None, "x": list(x) if z[0] is not None else None, "gain_f": fs[some] / 1e6, "gain": spot},
        "cuts": {"angle": fine, "across": flat, "up": high_, "across_at": top_el if abs(top_el) < 60 else 0.0, "up_at": top_az}, "notes": notes, "grid": {"step": step, **_grid(ant, f0, step)},
    }
    if ant.mesh:
        m, s = ant.mesh, ant.solved(f0)
        flow = abs(s.currents).max(0) if len(m.a) else np.zeros(0)
        ends = [[[round(v * 1000, 3) for v in _turn(p, ant.turned)] for p in pair] for pair in zip(m.a, m.b)]
        out["wires"] = [{"a": a, "b": b, "i": float(q), "wire": int(o), "d": float(r) * 2000} for (a, b), q, o, r in zip(ends, flow / max(flow.max(), 1e-30), m.owner, m.radius)]
        out["feeds"] = [[round(v * 1000, 3) for v in _turn(_gap(p, lay(doc)[0]), ant.turned)] for p in m.ports if p.load is None]
        points = np.array([p for row in ends for p in row])
        out["size"] = np.ptp(points, axis=0)
        out["pieces"], out["check"] = len(m.a), wires.radiated(s) / max(s.power - s.lost, 1e-30)
        out["wire_length"] = float(m.length.sum() * 1000)
    else:
        s = ant.sizes
        out["size"] = [s["width"] * 1e3, s["height"] * 1e3, s["length"] * 1e3] if ant.kind == "patch" else [s["wide"] * 1e3, s["length"] * 1e3, s["high"] * 1e3]
        if ant.kind == "patch":
            out["resonances"] = [ant.found["f0"] / 1e6]
    out["ground"] = ant.ground
    return out


def _gap(p: Port, made: list[Wire]) -> list[float]:
    w = made[p.wire]
    return [a + (b - a) * p.at for a, b in zip(w.a, w.b)]


def _grid(ant: Antenna, f: float, step: int = STEP) -> dict[str, Any]:
    """The whole pattern in dB below its highest value: rows from straight down to straight up, each from behind over left, ahead and right."""
    az, el = np.meshgrid(np.arange(-180, 180, step, dtype=float), np.arange(-90, 91, step, dtype=float))
    g = ant.gain(f, az, el)
    return {"top": float(_db(g.max())), "db": np.round(np.maximum(_db(g / max(g.max(), 1e-30)), FLOOR), 1).ravel()}


def _notes(ant: Antenna, doc: Mapping[str, Any], z: complex | None, back: float) -> list[str]:
    out = []
    if z is not None and back > 1 / 9:
        ohm = f"{z.real:.0f} {'+' if z.imag >= 0 else '−'} j{abs(z.imag):.0f} Ω"
        out.append(f"{100 * back:.0f} % of the power comes back: it has {ohm}, the line {ant.z0:.0f} Ω. Tune it, or put a matching network before it (Design, Synthesis).")
    if ant.mesh:
        m = ant.mesh
        if (m.length < 3 * m.radius).any():
            out.append("Some pieces of wire are nearly as thick as long: the impedance is less certain there.")
        if ant.efficiency < 0.8:
            out.append(f"{100 * (1 - ant.efficiency):.0f} % of the power warms the wires: thicker ones, or a better metal.")
    elif ant.kind == "horn":
        out.append("How much the throat reflects is not calculated.")
    return out


def _standing(wires: list[Mapping[str, Any]], fed: str, ground: bool) -> list[int]:
    """The wires that touch no other and no ground: each can be cut by itself. Of very many only the fed one."""
    ends = [[np.array(w[k], dtype=float) for k in "ab"] for w in wires]
    size = max(float(np.abs(np.array(ends)).max()), 1e-9)
    near = lambda p, q: float(np.linalg.norm(p - q)) < 1e-4 * size      # noqa: E731
    out = [k for k, own in enumerate(ends) if not any(near(p, q) for p in own for j, other in enumerate(ends) if j != k for q in other) and not (ground and any(abs(p[2]) < 1e-4 * size for p in own))]
    return out if len(out) <= 9 else [k for k in out if wires[k].get("name") == fed]


def tune(doc: Mapping[str, Any], goal: str = "match", keep: Any = ()) -> dict[str, Any]:
    """The sizes changed until the goal is met as well as it goes: ``match``, ``gain`` (with the match), ``front`` (gain, match and quiet to
    the back). A better match may not cost the beam. Of wires of one's own the length of each that stands free, and the scale of those that
    are joined. {doc, before, after, tried}"""
    if goal not in ("match", "gain", "front"):
        raise DesignError("tune for match, gain or front")
    doc = {**doc, "sizes": dict(doc.get("sizes") or {})}
    shape, f = doc.get("shape"), _frequency(doc) * 1e6
    names = [] if shape == "free" else [key for key, _, _, _, may in SHAPES[shape]["sizes"] if may and key not in set(keep) and float(doc["sizes"].get(key) or 0) > 0]
    rods = _standing(doc["wires"], (doc.get("feed") or {}).get("wire", ""), bool(doc.get("ground"))) if shape == "free" else []
    whole = shape == "free" and len(rods) < len(doc["wires"])
    if shape in ("horn",) and goal == "match":
        raise DesignError("the match of a horn is not calculated: tune it for gain")
    if shape != "free" and not names:
        raise DesignError("every size is held")

    def changed(x: np.ndarray) -> dict[str, Any]:
        if shape == "free":
            k, wires = math.exp(x[-1]) if whole else 1.0, [dict(w) for w in doc["wires"]]
            for n, w in enumerate(wires):
                a, b = (np.array(w[e], dtype=float) * k for e in "ab")
                if n in rods:
                    middle, half = (a + b) / 2, (b - a) / 2 * math.exp(x[rods.index(n)])
                    a, b = middle - half, middle + half
                w["a"], w["b"] = a.tolist(), b.tolist()
            return {**doc, "wires": wires}
        return {**doc, "sizes": {**doc["sizes"], **{n: float(doc["sizes"][n]) * math.exp(q) for n, q in zip(names, x)}}}
    az, el = np.meshgrid(np.arange(-180, 180, 10.0), np.arange(-90, 91, 10.0))
    tried, first_at = [0], [None]

    def state(d: Mapping[str, Any]) -> dict[str, float]:
        ant = Antenna(d)
        back = ant.mismatch(f)
        out = {"back": back, "swr": (1 + math.sqrt(back)) / max(1 - math.sqrt(back), 1e-3)}
        if first_at[0] is None:                          # the beam stays where it is
            g = ant.gain(f, az, el)
            i = int(g.argmax())
            ahead = float(ant.gain(f, 0, 0))
            first_at[0] = (0.0, 0.0) if ahead > 0.7 * g.max() else (float(az.flat[i]), float(el.flat[i]))
        a, e = first_at[0]
        out["gain"] = float(_db(ant.gain(f, a, e)))
        if goal != "match":
            rear = ant.gain(f, a + np.array([150.0, 180.0, 210.0]), -e if not ant.ground else e)
            out["front_to_back"] = out["gain"] - float(_db(rear.max()))
        return out

    def cost(x: np.ndarray) -> float:
        tried[0] += 1
        far = 40 * float(np.maximum(abs(x) - 0.35, 0).sum())      # not another antenna
        try:
            s = state(changed(x))
        except DesignError:
            return 1e3 + far
        match = float(_db(s["back"] + 1e-4))             # -40 dB is as good as any
        if goal == "match":
            return match + far + 6 * max(0.0, before["gain"] - s["gain"] - 0.4)
        value = -s["gain"] - float(_db(1 - s["back"])) + 0.15 * max(0.0, match + 14)
        return value - (0.12 * min(s["front_to_back"], 25) if goal == "front" else 0.0) + far

    x = np.zeros(len(names) or len(rods) + whole)
    before = state(doc)
    limit = 140 if goal == "match" else 260
    for wide in (0.04, 0.015):
        simplex = np.vstack([x, x + wide * np.eye(len(x))])
        found = minimize(cost, x, method="Nelder-Mead", options={"initial_simplex": simplex, "maxfev": limit, "xatol": 1e-4, "fatol": 0.01, "adaptive": len(x) > 4})
        x = found.x
    done = changed(x)
    if shape == "free":
        done["wires"] = [{**w, "a": [_neat(v) for v in w["a"]], "b": [_neat(v) for v in w["b"]]} for w in done["wires"]]
    else:
        done["sizes"] = {k: _neat(v) for k, v in done["sizes"].items()}
    return {"doc": done, "before": before, "after": state(done), "tried": tried[0], "goal": goal}


def keep(doc: Mapping[str, Any]) -> dict[str, Any]:
    """What a part on the schematic needs to know, solved once: match and gain over the frequency, the pattern, and the waves for a radio link."""
    low, high = _span(doc)
    ant = Antenna(doc, low, high)
    fs = np.unique(np.append(np.linspace(low, high, 41), 1.0)) * ant.f0
    step = 3 if ant.kind == "horn" else STEP
    az, el = np.arange(-180, 180, step, dtype=float), np.arange(-90, 91, step, dtype=float)
    pattern = _grid(ant, ant.f0, step)
    level = np.zeros((len(el), len(az)), complex)
    upright = np.zeros_like(level)
    for j, e in enumerate(el):
        for i, a in enumerate(az):
            level[j, i], upright[j, i] = ant.waves(ant.f0, a, e) if not ant.mesh else (0, 0)
    if ant.mesh:
        a, e = np.meshgrid(az, el)
        level, upright = _all_waves(ant, a, e)
    some = fs[::4]
    peak = np.unravel_index(int(np.argmax(pattern["db"])), (len(el), len(az)))
    shown = evaluate(doc)
    return {"frequency": ant.f0 / 1e6, "gain": round(shown["gain"], 3), "width": round(shown["width"] or 360.0, 2), "at": shown["at"], "efficiency": round(ant.efficiency, 5), "step": step,
            "db": pattern["db"].tolist(), "f": (fs / 1e6).round(6).tolist(), "back": [round(ant.mismatch(f), 5) for f in fs],
            "gain_f": (some / 1e6).round(6).tolist(), "gain_db": [round(float(_db(ant.gain(f, az[peak[1]], el[peak[0]]))), 3) for f in some],
            "level": [np.round(level.real, 3).ravel().tolist(), np.round(level.imag, 3).ravel().tolist()], "upright": [np.round(upright.real, 3).ravel().tolist(), np.round(upright.imag, 3).ravel().tolist()]}


def _all_waves(ant: Antenna, az: np.ndarray, el: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """As Antenna.waves, for all directions at once."""
    a, e = ant._own(az, el)
    level, up = wires.field_of(ant.solved(ant.f0), a, e)
    if ant.turned:
        ra, re = np.radians(a), np.radians(e)
        flat = np.stack([np.cos(ra), -np.sin(ra), 0 * ra], -1)
        high = np.stack([-np.sin(ra) * np.sin(re), -np.cos(ra) * np.sin(re), np.cos(re)], -1)
        wave = level[..., None] * flat + up[..., None] * high
        wave = np.stack([wave[..., 0], wave[..., 2], -wave[..., 1]], -1)
        ra, re = np.radians(az), np.radians(el)
        level = (wave * np.stack([np.cos(ra), -np.sin(ra), 0 * ra], -1)).sum(-1)
        up = (wave * np.stack([-np.sin(ra) * np.sin(re), -np.cos(ra) * np.sin(re), np.cos(re)], -1)).sum(-1)
    k = np.sqrt(ant.gain(ant.f0, az, el)) / np.maximum(np.hypot(abs(level), abs(up)), 1e-30)
    return level * k, up * k


def shapes() -> list[dict[str, Any]]:
    """For the editor: every shape, what one can set, and a design to begin with."""
    out = [{"id": key, "name": row["name"], "text": row["text"], "solved": "make" in row, "sizes": [{"key": k, "label": label, "unit": unit, "tuned": may} for k, label, _, unit, may in row["sizes"]]} for key, row in SHAPES.items()]
    return [*out, {"id": "free", **FREE, "solved": True, "sizes": []}]


def touchstone(doc: Mapping[str, Any]) -> str:
    """The match as a .s1p file."""
    r = evaluate(doc)
    if r["sweep"]["r"] is None:
        raise DesignError("the match of a horn is not calculated")
    rows = [f"! {doc.get('name') or 'antenna'}, solved by embeddyn", f"# MHz S RI R {r['z0']:g}"]
    for f, a, b in zip(r["sweep"]["f"], r["sweep"]["r"], r["sweep"]["x"]):
        s = (complex(a, b) - r["z0"]) / (complex(a, b) + r["z0"])
        rows.append(f"{f:.6f} {s.real:.6f} {s.imag:.6f}")
    return "\n".join(rows) + "\n"


def nec(doc: Mapping[str, Any]) -> str:
    """The wires for NEC2 and the programs that read its cards, metres, x ahead as they have it."""
    if doc.get("shape") in ("patch", "horn"):
        raise DesignError("only antennas of wire go to NEC")
    made, ports, ground, turned = lay(doc)
    f = _frequency(doc)
    piece = C0 / (f * 1e6) / 20
    rows, tags = ["CM from embeddyn: x ahead, y to the left, z up", "CE"], []
    for k, w in enumerate(made, 1):
        long = float(np.linalg.norm(np.subtract(w.b, w.a)))
        n = max(1, math.ceil(long / piece))
        n += 1 - n % 2                                   # odd: a feed sits in the middle of a piece
        tags.append(n)
        ends = " ".join(f"{q:.6f}" for x, y, z in (w.a, w.b) for q in (y, -x, z))
        rows.append(f"GW {k} {n} {ends} {w.radius:.6f}")
    rows.append(f"GE {1 if ground else 0}")
    if ground:
        rows.append("GN 1")
    sigma = METALS.get(str(doc.get("metal") or "copper"), 0.0)
    if sigma:
        rows.append(f"LD 5 0 0 0 {sigma:.4g}")
    for p in ports:
        v = complex(p.volts)
        rows.append(f"EX 0 {p.wire + 1} {min(tags[p.wire], int(p.at * tags[p.wire]) + 1)} 0 {v.real:g} {v.imag:g}")
    low, high = _span(doc)
    return "\n".join([*rows, f"FR 0 41 0 0 {low * f:.6f} {(high - low) * f / 40:.6f}", "RP 0 37 73 1000 0 0 5 5", "EN"]) + "\n"


TOOLS: dict[str, Callable[..., Any]] = {
    "antenna_shapes": lambda a: {"shapes": shapes(), "metals": list(METALS)},
    "antenna_start": lambda a: start(str(a.get("shape")), float(a.get("frequency") or 0)),
    "antenna_solve": lambda a: evaluate(a["doc"]),
    "antenna_tune": lambda a: tune(a["doc"], str(a.get("goal") or "match"), a.get("keep") or ()),
    "antenna_files": lambda a: {"text": {"s1p": touchstone, "nec": nec}[str(a.get("kind"))](a["doc"])},
    "antenna_wires": lambda a: as_wires(a["doc"]),
}
