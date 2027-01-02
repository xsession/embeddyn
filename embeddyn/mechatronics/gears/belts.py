"""Pulleys for toothed belts and for round, square, V and flat belts: the shape of their grooves, the run of the belt.

Where the grooves come from stands with each profile. "standard": the table of the standard itself. "compared": two independent open sources agree on depth and pitch line.
"close": depth and pitch line agree with another generator, the shape of the flanks is filled in from the belt family, so print a test piece first."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import shapely
from shapely.geometry import Polygon

from . import solids
from .teeth import circle

BASIS = {"standard": "ISO 5294", "compared": "two open sources that agree; the makers keep their drawings", "close": "depth and pitch line checked, flanks by the belt family: print a test piece first"}


def _round(title: str, pitch: float, u: float, deep: float, r0: float, lip: float, back: float, pull: float | None, basis: str, r1: float = 0, off: float = 0) -> dict[str, Any]:
    return {"title": title, "pitch": pitch, "u": u, "deep": deep, "way": "round", "r0": r0, "r1": r1, "off": off, "lip": lip, "back": back, "pull": pull, "basis": basis}


def _sts(title: str, pitch: float, u: float, deep: float, back: float) -> dict[str, Any]:
    return {"title": title, "pitch": pitch, "u": u, "deep": deep, "way": "sts", "top": 0.65 * pitch, "r1": 0.66 * pitch, "r0": 0.1 * pitch, "lip": 0.1 * pitch, "back": back, "pull": None, "basis": "close"}


def _flat(title: str, pitch: float, u: float, deep: float, bottom: float, half: float, rb: float, lip: float, back: float, pull: float | None, basis: str) -> dict[str, Any]:
    return {"title": title, "pitch": pitch, "u": u, "deep": deep, "way": "trapezoid", "bottom": bottom, "half": half, "r0": rb, "lip": lip, "back": back, "pull": pull, "basis": basis}


# u: from the outer diameter up to the pitch line. back: thickness of the belt over the outer diameter. pull: what 1 mm of width may carry in N, a cautious rule of thumb
PROFILES = {
    "GT2": _round("GT2, 2 mm", 2, 0.254, 0.75, 0.555, 0.15, 0.63, 4.4, "compared", 1.0, 0.40), "GT3": _round("GT3, 3 mm", 3, 0.381, 1.14, 0.85, 0.25, 1.26, 20, "compared", 1.52, 0.61),
    "GT5": _round("GT5, 5 mm", 5, 0.5715, 1.93, 1.44, 0.416, 1.88, 28, "compared", 2.57, 1.03), "GT8": _round("GT8, 8 mm", 8, 0.686, 3.4, 2.54, 0.73, 2.2, None, "close", 4.53, 1.80), "GT14": _round("GT14, 14 mm", 14, 1.397, 5.82, 4.35, 1.25, 4.2, None, "close", 7.75, 3.10),
    "HTD3M": _round("HTD 3M", 3, 0.381, 1.21, 0.89, 0.26, 1.19, 11, "compared"), "HTD5M": _round("HTD 5M", 5, 0.5715, 2.16, 1.56, 0.48, 1.65, 18, "compared"), "HTD8M": _round("HTD 8M", 8, 0.686, 3.45, 2.46, 0.70, 2.5, None, "compared"), "HTD14M": _round("HTD 14M", 14, 1.397, 6.13, 4.65, 1.2, 3.9, None, "close"),
    "S2M": _sts("S2M", 2, 0.254, 0.76, 0.6), "S3M": _sts("S3M", 3, 0.381, 1.14, 0.8), "S5M": _sts("S5M", 5, 0.48, 1.77, 1.6), "S8M": _sts("S8M", 8, 0.686, 2.83, 2.5), "S14M": _sts("S14M", 14, 1.397, 4.95, 4.5),
    "T2.5": _flat("T2.5", 2.5, 0.26, 1.0, 1.0, 25, 0.2, 0.2, 0.6, 5, "close"), "T5": _flat("T5", 5, 0.42, 1.95, 1.83, 25, 0.4, 0.4, 1.0, 14, "close"), "T10": _flat("T10", 10, 0.93, 3.4, 3.4, 25, 0.6, 0.6, 2.0, None, "close"),
    "MXL": _flat("MXL, 0.080 in", 2.032, 0.254, 0.69, 0.84, 20, 0.25, 0.13, 0.63, 5.6, "standard"), "XL": _flat("XL, 1/5 in", 5.08, 0.254, 1.65, 1.32, 25, 0.41, 0.64, 1.03, 7.2, "standard"),
    "L": _flat("L, 3/8 in", 9.525, 0.381, 2.67, 3.05, 20, 1.19, 1.17, 1.7, None, "standard"), "H": _flat("H, 1/2 in", 12.7, 0.686, 3.05, 4.19, 20, 1.6, 1.6, 2.0, None, "standard"),
}
TYPES = {"round": "Round belt, O-ring", "square": "Square belt", "vee": "V belt", "flat": "Flat belt"}
# neutral: how far below the outer diameter the line lies on which the belt keeps its length
VEES = {"2L": {"title": "2L (6.4 wide, 4.8 deep)", "top": 6.4, "deep": 4.8, "angle": 38.0, "neutral": 1.0, "basis": "by the section of the belt"}, "3L": {"title": "3L / M (9.7 wide, 7 deep)", "top": 9.7, "deep": 7.0, "angle": 38.0, "neutral": 1.7, "basis": "by the section of the belt"},
        "Z34": {"title": "Z / O up to 80 mm (34°)", "top": 9.72, "deep": 9.0, "angle": 34.0, "neutral": 2.0, "basis": "ISO 4183"}, "Z38": {"title": "Z / O over 80 mm (38°)", "top": 9.88, "deep": 9.0, "angle": 38.0, "neutral": 2.0, "basis": "ISO 4183"}}


def sizes(profile: str, teeth: int) -> dict[str, Any]:
    q = PROFILES[profile]
    pd = q["pitch"] * teeth / math.pi
    od = pd - 2 * q["u"]
    foot = od - 2 * q["deep"]
    if foot < 1:
        raise ValueError(f"a {q['title']} pulley needs more teeth than {teeth}")
    return {"pd": pd, "od": od, "foot": foot, "pitch": q["pitch"], "u": q["u"], "depth": q["deep"], "back": q["back"], "note": f"Groove: {BASIS[q['basis']]}"}


def groove(profile: str, room: float = 0.0) -> np.ndarray:
    """A groove, its middle at x = 0, the outer diameter at y = 0, the bottom below."""
    q = PROFILES[profile]
    deep, over = q["deep"], q["pitch"] * 0.3
    if q["way"] == "round" and q["r1"]:                         # flank arcs with their middle on the outer diameter, and a bottom arc tangent to both
        r0, r1, off = q["r0"], q["r1"], q["off"]
        low = deep - r0                                        # the middle of the bottom arc
        meet = math.atan2(low, off)
        flank = [(-off + r1 * math.cos(t), -r1 * math.sin(t)) for t in np.linspace(0, meet, 9)]
        bottom = [(r0 * math.cos(t), -low - r0 * math.sin(t)) for t in np.linspace(meet, math.pi / 2, 9)]
        right = [(flank[0][0], over), *flank, *bottom[1:]]
    elif q["way"] == "round":
        r0 = q["r0"]
        right = [(r0, over), *((r0 * math.cos(t), -(deep - r0) - r0 * math.sin(t)) for t in np.linspace(0, math.pi / 2, 13))]
    elif q["way"] == "sts":
        r1, half = q["r1"], q["top"] / 2
        right = [(half, over), *((math.sqrt(r1 ** 2 - y ** 2) - r1 + half, -y) for y in np.linspace(0, deep, 12))]
    else:
        tan = math.tan(math.radians(q["half"]))
        half = q["bottom"] / 2
        right = [(half + (deep + over) * tan, over), (half, -deep)]
    shape = Polygon([*right, *((-x, y) for x, y in reversed(right))]).buffer(0)
    if q["way"] in ("sts", "trapezoid"):
        r = min(q["r0"], 0.45 * (q["bottom"] if q["way"] == "trapezoid" else q["top"] * 0.6))
        shape = shape.buffer(-r, join_style="mitre").buffer(r, quad_segs=6)
    return np.array((shape.buffer(room / 2) if room else shape).exterior.coords)[:-1]


def outline(profile: str, teeth: int, room: float = 0.0) -> np.ndarray:
    """A pulley from the front, a tooth at the angle 0."""
    q, r = PROFILES[profile], sizes(profile, teeth)["od"] / 2
    one = groove(profile, room) @ np.array([[0, -1], [1, 0]]) + [r, 0]                            # the groove at the angle 0, its opening outwards
    cuts = [Polygon(solids.turned(one, (k + 0.5) * 2 * math.pi / teeth)) for k in range(teeth)]
    wide = room + (2 * (q["r1"] - q["off"]) if q["way"] == "round" and q["r1"] else 2 * q["r0"] if q["way"] == "round" else q["top"] if q["way"] == "sts" else q["bottom"] + 2 * q["deep"] * math.tan(math.radians(q["half"])))
    land = 2 * math.pi * r / teeth - wide
    disc = shapely.difference(Polygon(circle(r)), shapely.union_all(cuts))
    if disc.geom_type != "Polygon" or land < 0.05:
        raise ValueError("the grooves run into each other: more teeth, or less room in the grooves")
    lip = min(q["lip"], 0.45 * land)
    smooth = disc.buffer(-lip, quad_segs=6).buffer(lip, quad_segs=6).simplify(0.002)
    if smooth.geom_type != "Polygon":
        raise ValueError("the teeth between the grooves are too thin")
    return np.array(shapely.geometry.polygon.orient(smooth).exterior.coords)[:-1]


def section(p: dict[str, Any], od: float) -> tuple[list[tuple[float, float]], float, float]:
    """One groove of a pulley without teeth, from one edge to the other: [(along the axis, radius)], its bottom radius, the pitch diameter."""
    r, room, kind = od / 2, p["belt_room"], p["belt_type"]
    if kind == "round":
        q = (p["cord"] + room) / 2
        deep = q if p["groove"] == "half" else q + 0.5 * p["cord"]
        arc = [(q - q * math.cos(t), r - (deep - q) - q * math.sin(t)) for t in np.linspace(0, math.pi, 33)]
        rows = [*([(0, r)] if deep > q else []), *arc, *([(2 * q, r)] if deep > q else [])]
        return rows, r - deep, 2 * (r - deep) + p["cord"]
    if kind == "square":
        w, deep = p["cord"] + room, 0.9 * p["cord"]
        return [(0, r), (0, r - deep), (w, r - deep), (w, r)], r - deep, 2 * (r - deep) + p["cord"]
    if kind == "vee":
        v = VEES.get(p["vee"]) or {"top": p["vee_top"], "deep": p["vee_deep"], "angle": p["vee_angle"], "neutral": 0.25 * p["vee_deep"]}
        top, deep = v["top"] + room, v["deep"]
        side = deep * math.tan(math.radians(v["angle"] / 2))
        if 2 * side > top - 0.2:
            raise ValueError("the V is deeper than its width and angle allow")
        return [(0, r), (side, r - deep), (top - side, r - deep), (top, r)], r - deep, od - 2 * v["neutral"]
    w, t = p["flat_width"] + 2 * room, p["flat_thick"]
    if p["flat_face"] == "crown":
        return [(x, r - p["crown"] * (2 * x / w - 1) ** 2) for x in np.linspace(0, w, 17)], r - p["crown"], od + t
    deep = t + 0.5
    return [(0, r), (deep, r - deep), (deep + w, r - deep), (2 * deep + w, r)], r - deep, od - 2 * deep + t


def pulley(p: dict[str, Any]) -> tuple[list[tuple[float, float]], dict[str, Any]]:
    """A pulley as a profile [(height, radius)] to turn around the axis, and its sizes."""
    rows: list[tuple[float, float]] = []
    z, feet, middles = 0.0, [], []
    crowned = p["belt_type"] == "flat" and p["flat_face"] == "crown"
    for od in (p["od"], *((p["od2"],) if p["step2"] else ())):
        edge = 0.0 if crowned else p["edge"]
        one, foot, pd = section(p, od)
        if foot < 1:
            raise ValueError("the groove is deeper than this pulley allows")
        feet.append((foot, pd))
        rows.append((z, od / 2 if not crowned else one[0][1]))
        z += edge
        for k in range(p["grooves"]):
            rows += [(z + x, r) for x, r in one]
            middles.append(z + one[-1][0] / 2)
            z += one[-1][0] + (p["between"] if k < p["grooves"] - 1 else 0)
        z += edge
        rows.append((z, od / 2 if not crowned else one[-1][1]))
    thick = p["flat_thick"] if p["belt_type"] == "flat" else p["cord"] if p["belt_type"] in ("round", "square") else 0.6 * (VEES.get(p["vee"]) or {"deep": p["vee_deep"]})["deep"]
    notes = {"round": "the belt touches the bottom of the groove", "square": "the belt touches the bottom of the groove", "vee": f"groove: {(VEES.get(p['vee']) or {'basis': 'your own sizes'})['basis']}; the pitch line is an estimate unless the standard gives it" if p["vee"] not in ("Z34", "Z38") else "groove: ISO 4183", "flat": "the pitch line is the middle of the belt"}
    return rows, {"od": p["od"], "pd": feet[0][1], "pd2": feet[-1][1], "foot": 2 * min(f for f, _ in feet), "tip": max(r for _, r in rows), "mid": middles[0] if p["grooves"] == 1 else (middles[0] + middles[p["grooves"] - 1]) / 2, "back": thick / 2, "pitch": 0.0, "u": 0.0, "depth": 0.0,
                  "width": {"round": p["cord"], "square": p["cord"], "flat": p["flat_width"]}.get(p["belt_type"], 0.8 * (VEES.get(p["vee"]) or {"top": p["vee_top"]})["top"]), "profile": [[float(a), float(b)] for a, b in rows], "note": notes[p["belt_type"]]}


# -- the belt ---------------------------------------------------------------------------------------------------------------------------

def length(r1: float, r2: float, far: float) -> float:
    lean = math.asin((r1 - r2) / far)
    return 2 * math.sqrt(far ** 2 - (r1 - r2) ** 2) + math.pi * (r1 + r2) + 2 * lean * (r1 - r2)


def distance(r1: float, r2: float, long: float) -> float | None:
    """The distance at which a belt of this length is tight, or None if it is too short."""
    low, high = abs(r1 - r2) + 1e-6, long
    if length(r1, r2, low) > long:
        return None
    for _ in range(80):
        mid = (low + high) / 2
        low, high = (mid, high) if length(r1, r2, mid) < long else (low, mid)
    return low


def near_distance(a: dict[str, Any], b: dict[str, Any], p: dict[str, Any]) -> float:
    """A distance to begin with: 1.5 times the larger pulley between them, with a whole number of teeth on a toothed belt."""
    far = 1.5 * max(a["od"], b["od"]) + (a["od"] + b["od"]) / 2 * 0.5 + 5
    if a["pitch"]:
        r1, r2 = a["pd"] / 2, b["pd"] / 2
        return distance(r1, r2, math.ceil(length(r1, r2, far) / a["pitch"]) * a["pitch"]) or far
    return round(far)


def loop(r1: float, r2: float, far: float, p: dict[str, Any]) -> dict[str, Any]:
    """Length of the belt, and how far it goes around each pulley."""
    long, lean = length(r1, r2, far), math.degrees(2 * math.asin((r1 - r2) / far))
    made = {"length": long, "wrap": [180 + lean, 180 - lean]}
    if p["kind"] == "timing":
        pitch = PROFILES[p["profile"]]["pitch"]
        made.update(belt_teeth=long / pitch, whole=distance(r1, r2, round(long / pitch) * pitch), meshing=min(z * w / 360 for z, w in zip((2 * math.pi * r1 / pitch, 2 * math.pi * r2 / pitch), made["wrap"])))
    return made


def band(r1: float, r2: float, far: float, angle: float, inner: float, outer: float) -> np.ndarray | None:
    """The belt from the front, for the picture: the outer and the inner edge as a flat shape."""
    way = np.array([math.cos(angle), math.sin(angle)]) * far
    loops = [shapely.union(Polygon(circle(r1 + d)), Polygon(circle(r2 + d) + way)).convex_hull for d in (outer, -inner)]
    return shapely.difference(*loops)
