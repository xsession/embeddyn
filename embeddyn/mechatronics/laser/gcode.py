"""Runs as G-code: for GRBL and grblHAL, Marlin, and Smoothieware. And the pieces to frame a job.

The machine of a drawing: {dialect, width, height, zero: front-left|front-right|rear-left|rear-right, full: S for 100 %, start: absolute|here|zero, anchor: 0..8,
fast, pull, corner, top, constant, head, foot, rotary: {on, kind, per_turn, diameter}, late, air: M8|M7}"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from . import plan

DIALECTS = {"grbl": "GRBL and grblHAL", "marlin": "Marlin", "smoothie": "Smoothieware"}
MACHINE: dict[str, Any] = {"dialect": "grbl", "width": 400.0, "height": 400.0, "zero": "front-left", "full": 1000.0, "start": "absolute", "anchor": 0, "fast": 200.0, "pull": 1000.0,
                           "corner": 0.01, "top": 500.0, "air": "M8", "doubles": True}
ZEROS = {"front-left": (1, 1), "front-right": (-1, 1), "rear-left": (1, -1), "rear-right": (-1, -1)}


def machine_of(doc: dict[str, Any]) -> dict[str, Any]:
    made = {**MACHINE, **{k: v for k, v in (doc.get("machine") or {}).items() if v is not None}}
    if made["dialect"] not in DIALECTS:
        raise ValueError(f"unknown kind of controller {made['dialect']!r}")
    if made["zero"] not in ZEROS:
        raise ValueError(f"unknown place of the zero {made['zero']!r}")
    return made


def placing(machine: dict[str, Any], box: tuple[float, float, float, float] | None) -> tuple[np.ndarray, np.ndarray]:
    """(factor, shift): a point of the sheet (zero at its lower left, y up) times the factor plus the shift is one of the machine.
    When the job begins ``here`` or at the user's ``zero``, the anchor (0 lower left … 4 middle … 8 upper right) of its box is at 0, 0."""
    sign = np.array(ZEROS[machine["zero"]], dtype=float)
    shift = np.array([machine["width"] if sign[0] < 0 else 0.0, machine["height"] if sign[1] < 0 else 0.0], dtype=float)
    if machine["start"] != "absolute" and box is not None:
        k = int(machine["anchor"])
        anchor = np.array([box[0] + (box[2] - box[0]) * (k % 3) / 2, box[1] + (box[3] - box[1]) * (k // 3) / 2])
        shift = -sign * anchor
    factor = sign.copy()
    turned = machine.get("rotary") or {}
    if turned.get("on"):                                                   # y becomes the turning of the piece
        per_turn, diameter = float(turned.get("per_turn") or 0), float(turned.get("diameter") or 0)
        if per_turn <= 0 or diameter <= 0:
            raise ValueError("the rotary needs its mm per turn and the diameter of the piece")
        ratio = per_turn / (math.pi * diameter)                              # a chuck turns the piece; a roller turns itself, its rim runs as far as the piece's
        factor[1] *= ratio
        shift[1] *= ratio
    return factor, shift


def _n(value: float, digits: int = 3) -> str:
    text = f"{value:.{digits}f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text == "-0" else text


def write(doc: dict[str, Any], runs: list[plan.Run], title: str = "") -> str:
    machine = machine_of(doc)
    dialect, full = machine["dialect"], float(machine["full"])
    factor, shift = placing(machine, plan.frame(runs))
    names = {q["id"]: q.get("name") or q["id"] for q in doc.get("layers") or []}
    out = [f"; {str(title or doc.get('name') or 'laser job').splitlines()[0]}", "; made by embeddyn. Lengths in mm"]
    smoothie = dialect == "smoothie"

    def power(percent: float) -> str:
        if dialect == "marlin" and full == 255:
            return str(round(percent / 100 * full))
        return _n(percent / 100 * full, 4 if full <= 1 else 1 if full < 1000 else 0)
    # with M4 the light follows the speed, so corners are not burnt; it is dark while the head stands
    light = {"grbl": ("M4 S0", "M3 S0"), "marlin": ("M3 I S0", "M3 S0"), "smoothie": ("", "")}[dialect]
    out += ["G21", "G90"] if dialect != "grbl" else ["G21 G90 G94", "G17"]
    relative = machine["start"] == "here"
    if relative:
        out.append("G92 X0 Y0")
    out += [line for line in str(machine.get("head") or "").splitlines() if line.strip()]
    if not smoothie:
        out.append("M5")
    now: dict[str, Any] = {"air": False, "light": None, "z": 0.0, "feed": None, "s": None, "layer": None}
    fast = _n(float(machine["fast"]) * 60, 0)
    for run in runs:
        if (run["layer"], run["step"]) != now["layer"]:
            now["layer"] = (run["layer"], run["step"])
            out.append(f"; {str(names.get(run['layer'], run['layer'])).splitlines()[0]}: {run['kind']}, {_n(run['speed'])} mm/s, {_n(float(run['power'].max(initial=0)), 1)} %")
        if run["air"] != now["air"]:
            out.append(machine["air"] if run["air"] else "M9")
            now["air"] = run["air"]
        mode = light[1 if run["constant"] or machine.get("constant") else 0]
        if mode != now["light"]:
            if mode:
                out += ["M5", mode] if now["light"] else [mode]
            now["light"], now["s"] = mode, "0"
        if abs(run["z"] - now["z"]) > 1e-6:
            out.append(f"G0 Z{_n(run['z'])}")
            now["z"] = run["z"]
        points = run["points"] * factor + shift
        out.append(f"G0 X{_n(points[0][0])} Y{_n(points[0][1])}" + (f" F{fast}" if dialect != "grbl" else ""))
        feed = _n(min(run["speed"], float(machine["top"])) * 60, 0)
        now["feed"] = now["feed"] if dialect == "grbl" else None
        # pieces of the same power on one line become one
        before = (_n(points[0][0]), _n(points[0][1]))
        for p, percent in zip(points[1:], run["power"]):
            x, y = _n(p[0]), _n(p[1])
            if (x, y) == before:
                continue
            words = ["G1"] + ([f"X{x}"] if x != before[0] else []) + ([f"Y{y}"] if y != before[1] else [])
            if feed != now["feed"]:
                words.append(f"F{feed}")
                now["feed"] = feed
            s = power(percent)
            if s != now["s"]:
                words.append(f"S{s}")
                now["s"] = s
            out.append(" ".join(words))
            before = (x, y)
        if not smoothie and now["s"] not in ("0", None) and dialect == "marlin":
            out.append("M5" if mode == light[1] else "M3 I S0")
            now["s"] = "0"
    out += [] if smoothie else ["M5"]
    if now["air"]:
        out.append("M9")
    if now["z"]:
        out.append("G0 Z0")
    out += [line for line in str(machine.get("foot") or "").splitlines() if line.strip()]
    if machine.get("home_after", True):
        out.append("G0 X0 Y0" + (f" F{fast}" if dialect != "grbl" else ""))
    if relative:
        out.append("G92.1" if dialect == "grbl" else "G92 X0 Y0")
    if dialect == "grbl":
        out.append("M2")
    return "\n".join(out) + "\n"


def framing(doc: dict[str, Any], runs: list[plan.Run], light: float = 0.0, speed: float = 100.0, hull: bool = False) -> list[str]:
    """Lines that run around the job, so one sees where it will be. ``light``: percent, for a laser whose dot is seen only when it is lit."""
    machine = machine_of(doc)
    box = plan.frame(runs)
    if box is None:
        raise ValueError("there is nothing to frame")
    if light > 5:
        raise ValueError("for framing the light can be 5 % at most")
    factor, shift = placing(machine, box)
    corners = np.array([[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]], [box[0], box[1]]])
    if hull:
        import shapely
        lit = [np.r_[r["points"][:-1][r["power"] > 0], r["points"][1:][r["power"] > 0]] for r in runs]
        around = shapely.convex_hull(shapely.MultiPoint(np.concatenate(lit)))
        if around.geom_type == "Polygon":
            corners = np.array(around.exterior.coords)
    points = corners * factor + shift
    feed, s = _n(speed * 60, 0), _n(light / 100 * float(machine["full"]), 1)
    here = ["G92 X0 Y0"] if machine["start"] == "here" else []
    on = [f"M3 S{s}"] if light else []
    return ["G21 G90", *here, "M5", f"G0 X{_n(points[0][0])} Y{_n(points[0][1])}", *on, *(f"G1 X{_n(x)} Y{_n(y)} F{feed}" for x, y in points[1:]), "M5", *(["G0 X0 Y0", "G92.1"] if here else [])]
