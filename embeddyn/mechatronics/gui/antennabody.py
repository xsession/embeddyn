"""The 3-D body of an antenna of one's own: its wires, patch or horn as they are, on a mast that ``angle`` turns and ``elevation`` tilts.

An antenna has x to the right, y ahead and z up; a body has y up and looks to -z, which is north."""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from ...rf.design import ownantenna, wires
from .partlooks import BLACK, DARK, GOLD, STEEL, Body

_METAL = {"copper": "#c98a4b", "aluminium": "#c9d0d6", "brass": "#d3b04c", "steel": "#aab2ba", "ideal": "#c9d0d6"}
MOST = 260                                               # rods


def _turned(way: np.ndarray) -> list[float]:
    """The turns about x, y and z that lay a rod, which stands up, along ``way``."""
    x, y, z = way / np.linalg.norm(way)
    return [round(math.degrees(math.atan2(z, y)) if math.hypot(y, z) > 1e-9 else 0.0, 4), 0, round(-math.degrees(math.asin(max(-1.0, min(1.0, x)))), 4)]


def body(doc: Mapping[str, Any]) -> dict[str, Any]:
    """The model (gui/bodymodel.py) with its joints, and where its beam begins."""
    shape = doc["shape"]
    made: list[wires.Wire] = []
    ground = turned = False
    if shape in ("patch", "horn"):
        s = {k: float(v) for k, v in doc["sizes"].items()}
        size = np.array([s["width"] * 1.7, s["height"] + 2, s["length"] * 1.7] if shape == "patch" else [s["wide"], s["length"], s["high"]])
        low = -size / 2
    else:
        made, ports, ground, turned = ownantenna.lay(doc)
        points = np.array([ownantenna._turn(np.array(p) * 1000, turned) for w in made for p in (w.a, w.b)])
        low, size = points.min(0), np.ptp(points, axis=0)
    plate = 0.0
    if ground:                                           # a disc for the ground, which has no end in the calculation
        plate = max(0.8 * ownantenna.C0 / (float(doc["frequency"]) * 1e3) * (0.6 if turned else 0.5), 1.25 * max(size[0], size[2] if turned else size[1]))
    across = max(float(max(size)), plate, 1.0)
    k = max(0.02, min(1.0, across / 1200))               # the mast is as large as the antenna asks for
    under = max(-float(low[2]), plate / 2 if turned else 0.0)
    high = round(max(1000 * k, under + 220 * k), 2)
    b = Body()
    b.joint("angle", "turn", "y", [0, 0, 0], reverse=True).joint("elevation", "turn", "x", [0, high, 0], low=-90, high=90, rides="angle")
    q = lambda *v: [round(float(e) * k, 3) for e in v]      # noqa: E731
    top = high - 130 * k
    b.rod("foot", *q(420, 16), [0, *q(8, 0)], DARK, "metal").rod("post", 60 * k, top - 16 * k, [0, 8 * k + top / 2, 0], "#e4e8eb", "gloss").rod("collar", *q(130, 24), [0, *q(27, 0)], "#c3c9cf", "metal")
    b.box("drive_box", q(120, 90, 120), [0, top - 45 * k, 0], "#e4e8eb", "gloss").rod("turntable", *q(110, 16), [0, top + 8 * k, 0], STEEL, "metal", "angle")
    for side in (-1, 1):
        b.box("fork", q(10, 130, 40), [side * 34 * k, high - 50 * k, 0], "#e4e8eb", "gloss", "angle")
    b.rod("pivot", *q(22, 92), [0, high, 0], STEEL, "metal", "elevation", "x")
    at = lambda p: np.array([p[0], high + p[2], -p[1]])      # noqa: E731 - as the body has it
    color = _METAL.get(str(doc.get("metal")), "#c98a4b")
    if shape == "patch":
        b.box("board", [round(size[0], 3), round(size[2], 3), s["height"]], [0, high, -40 * k], "#1f5d45", "gloss", "elevation").box("ground", [round(size[0], 3), round(size[2], 3), 0.1 + 0.3 * k], [0, high, -40 * k + s["height"] / 2 + 0.2 * k], color, "metal", "elevation")
        front = -40 * k - s["height"] / 2
        b.box("patch", [s["width"], s["length"], 0.1 + 0.3 * k], [0, high, front - 0.2 * k], color, "metal", "elevation").rod("feed", max(0.8, 6 * k), 2 + 4 * k, [0, high - s["length"] / 2 + s["inset"], front], GOLD, "metal", "elevation", "z")
        start = [0, high, round(front, 2)]
    elif shape == "horn":
        b.part("horn", f"funnel:{s['a'] / s['wide']:.4f}x{s['b'] / s['high']:.4f}", [s["wide"], s["high"], s["length"]], [0, high, round(-40 * k - s["length"] / 2, 3)], color, "metal", "elevation")
        b.box("waveguide", [s["a"] * 1.12, s["b"] * 1.2, s["a"] * 1.4], [0, high, round(-40 * k + s["a"] * 0.7, 3)], color, "metal", "elevation")
        start = [0, high, round(-40 * k - s["length"], 2)]
    else:
        kept = made[:MOST]
        thin = across / 260                              # what is thinner is drawn so thick that one sees it
        for w in kept:
            p, r = (at(ownantenna._turn(np.array(e) * 1000, turned)) for e in (w.a, w.b))
            wide = max(w.radius * 2000, thin)
            b.add("wire", "cylinder", [round(wide, 3), round(float(np.linalg.norm(r - p)) + wide * 0.4, 3), ""], [round(float(v), 3) for v in (p + r) / 2], color, "metal", "elevation", _turned(r - p))
        for port in ports:
            p = at(ownantenna._turn(np.array(ownantenna._gap(port, made)) * 1000, turned))
            b.box("feed", [round(max(w.radius * 5000, thin * 4), 3)] * 3, [round(float(v), 3) for v in p], BLACK, "gloss", "elevation")
        if ground and turned:
            b.rod("disc", round(plate, 2), 6 * k, [0, high, 3 * k], "#aab2ba", "metal", "elevation", "z")
        elif ground:
            b.rod("disc", round(plate, 2), 6 * k, [0, high - 3 * k, 0], "#aab2ba", "metal", "elevation")
        elif float(size[1]) > 0.02 * across and shape != "ground_plane" and shape != "discone":      # what holds the elements behind each other
            y0, y1 = float(low[1]), float(low[1] + size[1])
            drop = 0 if shape in ("quad", "free") else -2.2 * thin
            b.box("boom", [round(3 * thin, 3), round(3 * thin, 3), round(y1 - y0, 3)], [0, round(high + drop, 3), round(-(y0 + y1) / 2, 3)], DARK, "gloss", "elevation")
        middle = at(low + size / 2)
        start = [round(float(v), 2) for v in (middle if not turned else at([0, 0, 0]))]
    b.model["beam"] = {"rides": "elevation", "at": start, "reach": round(max(across * 1.6, 60), 1)}
    b.model["shown"] = {"angle": 150, "elevation": 8}
    return b.model
