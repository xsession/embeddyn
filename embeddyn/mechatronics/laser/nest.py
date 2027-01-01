"""Parts close together on a sheet: each in several turns, tried on a raster where the sheet is free, the lowest and leftmost place taken."""
from __future__ import annotations

import math
import time
from typing import Any

import numpy as np

from . import plan, shapes


def nest(parts: list[list[dict[str, Any]]], sheet: dict[str, float], gap: float = 2.0, margin: float = 3.0, turns: int = 4, seconds: float = 20.0, fill_holes: bool = True) -> dict[str, Any]:
    """``parts``: each a list of shapes that stay together. Gives {places: [{part, m}], left: [parts without room], used: share of the sheet}; ``m`` goes before a shape's own."""
    import shapely as g
    from scipy.signal import fftconvolve
    began = time.monotonic()
    x0, y0, wide, high = float(sheet.get("x") or 0), float(sheet.get("y") or 0), float(sheet["w"]), float(sheet["h"])
    cell = max(0.5, min(2.0, math.sqrt(wide * high / 250_000)))
    nx, ny = int((wide - 2 * margin + gap) / cell), int((high - 2 * margin + gap) / cell)
    if nx < 1 or ny < 1:
        raise ValueError("the sheet is smaller than its margin")
    taken = np.zeros((ny, nx), dtype=np.float32)
    bodies = []
    for part in parts:
        rows = [(p, c) for s in part for p, c in shapes.lines_of(s, 0.1)]
        closed = [p for p, c in rows if c]
        body = plan.area_of(closed) if closed else g.Polygon()
        loose = [g.LineString(p) for p, c in rows if not c]
        boxes = [g.box(*b) for s in part if s.get("picture") and (b := shapes.box_of(s))]
        # marks within a part do not make holes in it
        outer = g.union_all([g.Polygon(q.exterior) for q in g.get_parts(body) if q.geom_type == "Polygon"]) if not fill_holes else g.union_all([body, *[g.Polygon(r) for r in _marks(part)]])
        bodies.append(g.union_all([outer, *boxes, *[q.buffer(0.1) for q in loose]]))
    places, left, area = [], [], 0.0
    for n in sorted(range(len(parts)), key=lambda k: -bodies[k].area):
        body, best = bodies[n], None
        if body.is_empty:
            continue
        for k in range(max(1, turns)):
            angle = 360 * k / max(1, turns)
            turned = g.affinity.rotate(body, angle, origin=(0, 0)) if angle else body
            low = turned.bounds[:2]
            grown = turned.buffer(gap / 2)
            mask = _raster(g, grown, cell)
            h, w = mask.shape
            if h > ny or w > nx:
                continue
            clash = fftconvolve(taken, mask[::-1, ::-1], mode="valid") if taken.any() else np.zeros((ny - h + 1, nx - w + 1), dtype=np.float32)
            free = clash < 0.5
            if free.any():
                j, i = np.unravel_index(np.argmin(np.where(free, np.arange(free.shape[0])[:, None] * 1.0 + np.arange(free.shape[1])[None] * 0.3 + h * 0.5, np.inf)), free.shape)
                score = j + 0.3 * i + h * 0.5
                if best is None or score < best[0] - 1e-6:
                    best = (score, int(j), int(i), mask, angle, low, grown.bounds)
            if time.monotonic() - began > seconds and best is not None:
                break
        if best is None:
            left.append(n)
            continue
        _, j, i, mask, angle, low, outer = best
        taken[j:j + mask.shape[0], i:i + mask.shape[1]] = np.maximum(taken[j:j + mask.shape[0], i:i + mask.shape[1]], mask)
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        places.append({"part": n, "m": [c, s, -s, c, x0 + margin - gap / 2 + i * cell - outer[0], y0 + margin - gap / 2 + j * cell - outer[1]]})
        area += body.area
    return {"places": places, "left": left, "used": area / (wide * high)}


def _marks(part: list[dict[str, Any]]) -> list[np.ndarray]:
    """Closed lines on other layers than the part's largest: they are engraved into it, not cut out of it."""
    rows = [(abs(float(0.5 * (p[:-1, 0] * p[1:, 1] - p[1:, 0] * p[:-1, 1]).sum())), s.get("layer"), p) for s in part for p, c in shapes.lines_of(s, 0.1) if c and len(p) > 3]
    if not rows:
        return []
    layer = max(rows, key=lambda q: q[0])[1]
    return [p for _, q, p in rows if q != layer]


def _raster(g: Any, body: Any, cell: float) -> np.ndarray:
    """Cells that the body touches."""
    x0, y0, x1, y1 = body.bounds
    w, h = max(1, math.ceil((x1 - x0) / cell)), max(1, math.ceil((y1 - y0) / cell))
    x, y = np.meshgrid(x0 + np.arange(w) * cell, y0 + np.arange(h) * cell)
    g.prepare(body)
    return g.intersects(body, g.box(x, y, x + cell, y + cell)).astype(np.float32)
