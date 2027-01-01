"""The G-code of a slicer as lines in space, for the preview: each with its feature, layer, width, height, speed, flow and fan."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Callable

import numpy as np

FEATURES = ("Travel", "Inner wall", "Outer wall", "Overhang wall", "Sparse infill", "Internal solid infill", "Top surface", "Bottom surface", "Ironing", "Bridge", "Internal Bridge",
            "Gap infill", "Skirt", "Brim", "Support", "Support interface", "Support transition", "Prime tower", "Custom", "Other")
_WORD = re.compile(r"([A-Z])\s*(-?\d*\.?\d+)")
_OTHER = {"WALL-INNER": "Inner wall", "WALL-OUTER": "Outer wall", "FILL": "Sparse infill", "SKIN": "Top surface", "SUPPORT": "Support", "SUPPORT-INTERFACE": "Support interface", "SKIRT": "Skirt",
          "External perimeter": "Outer wall", "Perimeter": "Inner wall", "Overhang perimeter": "Overhang wall", "Internal infill": "Sparse infill", "Solid infill": "Internal solid infill",
          "Top solid infill": "Top surface", "Bridge infill": "Bridge", "Support material": "Support", "Support material interface": "Support interface", "Skirt/Brim": "Skirt", "Gap fill": "Gap infill"}


def read(text: str, diameter: float = 1.75, said: Callable[[float], None] | None = None) -> dict[str, Any]:
    """{rows: (n, 11) x y z feature width height speed flow fan tool line, layers: [[first row, z]]}. Row k is the way from point k-1 to point k."""
    at = [0.0, 0.0, 0.0, 0.0]
    absolute, e_absolute, scale, speed, fan, tool = True, True, 1.0, 25.0, 0.0, 0
    feature, width, height, z_last = FEATURES.index("Custom"), 0.4, 0.2, 0.0
    offset = [0.0] * 4
    rows: list[tuple[float, ...]] = [(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)]
    layers: list[list[float]] = []
    marked = ";LAYER_CHANGE" in text or ";LAYER:" in text or "; CHANGE_LAYER" in text
    section = math.pi * diameter ** 2 / 4
    lines = text.splitlines()
    every = max(1, len(lines) // 50)
    for n, line in enumerate(lines):
        if said and n % every == 0:
            said(n / len(lines))
        if line.startswith(";"):
            if line.startswith((";TYPE:", "; FEATURE:")):
                name = line.split(":", 1)[1].strip()
                name = _OTHER.get(name, name)
                feature = FEATURES.index(name) if name in FEATURES else len(FEATURES) - 1
            elif line.startswith((";WIDTH:", "; LINE_WIDTH:")):
                width = float(line.split(":", 1)[1])
            elif line.startswith((";HEIGHT:", "; LAYER_HEIGHT:")):
                height = float(line.split(":", 1)[1])
            elif line.startswith((";LAYER_CHANGE", "; CHANGE_LAYER", ";LAYER:")):
                layers.append([len(rows), at[2]])
            elif line.startswith((";Z:", "; Z_HEIGHT:")) and layers:
                layers[-1][1] = float(line.split(":", 1)[1])
            continue
        code = line.split(";", 1)[0].strip().upper()
        if not code:
            continue
        head = code.split(None, 1)[0]
        if head in ("G0", "G1", "G2", "G3", "G00", "G01"):
            words = {k: float(v) for k, v in _WORD.findall(code[len(head):])}
            if "F" in words:
                speed = words["F"] * scale / 60
            to = list(at)
            for k, axis in enumerate("XYZE"):
                if axis in words:
                    value = words[axis] * (scale if axis != "E" else 1.0)
                    to[k] = value + offset[k] if (e_absolute if axis == "E" else absolute) else at[k] + value
            pushed = to[3] - at[3]
            points = [to[:3]]
            if head in ("G2", "G3") and ("I" in words or "J" in words or "R" in words):
                points = _arc(at, to, words, head == "G2", scale)
            length = sum(math.dist(a, b) for a, b in zip([at[:3], *points], points))
            if length > 1e-9:
                prints = pushed > 1e-9 and (to[0] != at[0] or to[1] != at[1] or head in ("G2", "G3"))
                if prints and not marked and to[2] > z_last + 1e-4:
                    layers.append([len(rows), to[2]])
                    height, z_last = to[2] - z_last if z_last else to[2], to[2]
                flow = pushed * section / length * speed if prints else 0.0
                rows += [(*p, feature if prints else 0, width, height, speed, flow, fan, tool, n) for p in points]
            at = to
        elif head == "G92":
            for k, v in _WORD.findall(code[3:]):
                if k in "XYZE":
                    offset["XYZE".index(k)] = at["XYZE".index(k)] - float(v)
        elif head in ("G90", "G91"):
            absolute = e_absolute = head == "G90"
        elif head in ("M82", "M83"):
            e_absolute = head == "M82"
        elif head in ("G20", "G21"):
            scale = 25.4 if head == "G20" else 1.0
        elif head == "G28":
            for k, axis in enumerate("XYZ"):
                if axis in code[3:] or not re.search("[XYZ]", code[3:]):
                    at[k] = offset[k] = 0.0
        elif head == "M106":
            words = dict(_WORD.findall(code[4:]))
            if float(words.get("P", 0)) in (0.0, 1.0):
                fan = float(words.get("S", 255)) / 2.55
        elif head == "M107":
            fan = 0.0
        elif re.fullmatch(r"T\d+", head) and int(head[1:]) < 64:
            tool = int(head[1:])
    return {"rows": np.array(rows, dtype=np.float32), "layers": layers or [[1, 0.0]]}


def _arc(at: list[float], to: list[float], words: dict[str, float], clockwise: bool, scale: float) -> list[list[float]]:
    if "R" in words:
        dx, dy, r = to[0] - at[0], to[1] - at[1], words["R"] * scale
        d = math.hypot(dx, dy) or 1e-9
        h = math.sqrt(max(0.0, r * r - d * d / 4)) * (1 if (r > 0) != clockwise else -1)
        centre = ((at[0] + to[0]) / 2 - h * dy / d, (at[1] + to[1]) / 2 + h * dx / d)
    else:
        centre = (at[0] + words.get("I", 0.0) * scale, at[1] + words.get("J", 0.0) * scale)
    r = math.hypot(at[0] - centre[0], at[1] - centre[1])
    a, b = (math.atan2(p[1] - centre[1], p[0] - centre[0]) for p in (at, to))
    turn = (a - b if clockwise else b - a) % (2 * math.pi) or 2 * math.pi
    count = max(1, min(200, math.ceil(turn / max(0.05, 2 * math.acos(max(0.0, 1 - 0.01 / max(r, 0.011)))))))
    sign = -1 if clockwise else 1
    return [[centre[0] + r * math.cos(a + sign * turn * k / count), centre[1] + r * math.sin(a + sign * turn * k / count), at[2] + (to[2] - at[2]) * k / count] for k in range(1, count)] + [to[:3]]


def packed(found: dict[str, Any], more: dict[str, Any] | None = None) -> bytes:
    """For the page: the length of a JSON head (4 bytes), the head, then the rows as 32-bit floats."""
    rows = np.ascontiguousarray(found["rows"], dtype="<f4")
    head = json.dumps({"count": len(rows), "width": rows.shape[1], "features": FEATURES, "layers": found["layers"], **(more or {})}).encode()
    head += b" " * (-len(head) % 4)
    return len(head).to_bytes(4, "little") + head + rows.tobytes()


def of_file(path: Path, diameter: float = 1.75) -> dict[str, Any]:
    return read(path.read_text(encoding="utf-8", errors="replace"), diameter)
