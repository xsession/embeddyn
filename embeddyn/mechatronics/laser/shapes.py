"""Shapes of a laser drawing.

A drawing is a dict ``{schema, name, sheet, machine, layers, shapes}``. Lengths are mm, y grows upwards. A shape::

    {id, layer, m: [a, b, c, d, e, f], paths: [{closed, nodes: [[x, y, inx, iny, outx, outy]]}], from: {type, ...}, name, group, locked, hidden}

Its paths are always there, as cubic curves: a node has its point and both handles. ``from`` says what the paths were made of (a
rectangle, a text, a generator), so that it can be changed later. ``m`` brings the paths onto the sheet, as SVG's matrix does.
A picture has ``picture: {data, w, h}`` instead of paths: its lower left corner is at 0, 0 and it is w by h mm."""
from __future__ import annotations

import math
from typing import Any, Iterable

import numpy as np

SCHEMA = "embeddyn.laser/1"
ROUND = 0.5522847498307936                                  # the handle of a quarter circle
Path = dict[str, Any]


def node(x: float, y: float, inx: float | None = None, iny: float | None = None, outx: float | None = None, outy: float | None = None) -> list[float]:
    return [float(x), float(y), float(x if inx is None else inx), float(y if iny is None else iny), float(x if outx is None else outx), float(y if outy is None else outy)]


def line(points: Iterable[Any], closed: bool = False) -> Path:
    return {"closed": closed, "nodes": [node(p[0], p[1]) for p in points]}


def rectangle(w: float, h: float, r: float = 0.0, x: float = 0.0, y: float = 0.0, inward: bool = False) -> Path:
    """Its lower left corner at x, y. ``inward``: the corners are cut out round instead of rounded."""
    r = max(0.0, min(r, w / 2, h / 2))
    if r <= 0:
        return line([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)
    nodes = []
    k = ROUND * r
    for cx, cy, ux, uy in ((x + w, y, 1, 0), (x + w, y + h, 0, 1), (x, y + h, -1, 0), (x, y, 0, -1)):
        vx, vy = -uy, ux                                     # come to along u, left along v
        ax, ay, bx, by = cx - ux * r, cy - uy * r, cx + vx * r, cy + vy * r
        (px, py), (qx, qy) = ((vx, vy), (ux, uy)) if inward else ((ux, uy), (vx, vy))
        nodes += [node(ax, ay, None, None, ax + px * k, ay + py * k), node(bx, by, bx - qx * k, by - qy * k)]
    return {"closed": True, "nodes": nodes}


def ellipse(rx: float, ry: float, cx: float = 0.0, cy: float = 0.0) -> Path:
    a, b = rx * ROUND, ry * ROUND
    return {"closed": True, "nodes": [node(cx + rx, cy, cx + rx, cy - b, cx + rx, cy + b), node(cx, cy + ry, cx + a, cy + ry, cx - a, cy + ry),
                                      node(cx - rx, cy, cx - rx, cy + b, cx - rx, cy - b), node(cx, cy - ry, cx - a, cy - ry, cx + a, cy - ry)]}


def arc(cx: float, cy: float, r: float, start: float, sweep: float) -> Path:
    """From the angle ``start`` over ``sweep`` (radians, to the left)."""
    if abs(sweep) >= 2 * math.pi - 1e-9:
        return ellipse(r, r, cx, cy)
    count = max(1, math.ceil(abs(sweep) / (math.pi / 2) - 1e-9))
    step = sweep / count
    k = 4 / 3 * math.tan(step / 4) * r
    nodes = []
    for n in range(count + 1):
        a = start + n * step
        x, y, tx, ty = cx + r * math.cos(a), cy + r * math.sin(a), -math.sin(a), math.cos(a)
        nodes.append(node(x, y, *((x - tx * k, y - ty * k) if n else (None, None)), *((x + tx * k, y + ty * k) if n < count else (None, None))))
    return {"closed": False, "nodes": nodes}


def polygon(sides: int, r: float, inner: float = 0.0, cx: float = 0.0, cy: float = 0.0) -> Path:
    """Regular, a corner at the top; with ``inner`` (a share of r) a star."""
    sides = max(3, min(400, int(sides)))
    count = sides * 2 if inner else sides
    return line([(cx + (r * inner if inner and n % 2 else r) * math.cos(math.pi / 2 + 2 * math.pi * n / count),
                  cy + (r * inner if inner and n % 2 else r) * math.sin(math.pi / 2 + 2 * math.pi * n / count)) for n in range(count)], True)


def slot(length: float, width: float) -> Path:
    """Two half circles and the lines between them; ``length`` from middle to middle, which is at 0, 0."""
    return rectangle(length + width, width, width / 2, -(length + width) / 2, -width / 2)


def moved(path: Path, m: Iterable[float]) -> Path:
    a, b, c, d, e, f = m
    return {**path, "nodes": [[v for k in (0, 2, 4) for v in (a * n[k] + c * n[k + 1] + e, b * n[k] + d * n[k + 1] + f)] for n in path["nodes"]]}


def shifted(path: Path, dx: float, dy: float) -> Path:
    return moved(path, (1, 0, 0, 1, dx, dy))


def times(p: Iterable[float], q: Iterable[float]) -> list[float]:
    """First q, then p."""
    a, b, c, d, e, f = p
    g, h, i, j, k, m = q
    return [a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j, a * k + c * m + e, b * k + d * m + f]


def flat(path: Path, off: float = 0.02) -> np.ndarray:
    """The path as straight pieces that leave it by no more than ``off`` mm: (n, 2). A closed one ends where it began."""
    nodes = path.get("nodes") or []
    if not nodes:
        return np.zeros((0, 2))
    out = [[nodes[0][0], nodes[0][1]]]
    pairs = list(zip(nodes, nodes[1:])) + ([(nodes[-1], nodes[0])] if path.get("closed") and len(nodes) > 1 else [])
    for p, q in pairs:
        a, b, c, d = (p[0], p[1]), (p[4], p[5]), (q[2], q[3]), (q[0], q[1])
        # the largest second difference bounds how far a cubic is from its chords
        bend = max(math.hypot(a[0] - 2 * b[0] + c[0], a[1] - 2 * b[1] + c[1]), math.hypot(b[0] - 2 * c[0] + d[0], b[1] - 2 * c[1] + d[1]))
        straight = (b == a and c == d) or bend < 1e-9
        count = 1 if straight else max(1, min(2000, math.ceil(math.sqrt(0.75 * bend / off))))
        for n in range(1, count + 1):
            t = n / count
            u = 1 - t
            w = (u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t)
            out.append([w[0] * a[0] + w[1] * b[0] + w[2] * c[0] + w[3] * d[0], w[0] * a[1] + w[1] * b[1] + w[2] * c[1] + w[3] * d[1]])
    return np.array(out, dtype=np.float64)


def lines_of(shape: dict[str, Any], off: float = 0.02) -> list[tuple[np.ndarray, bool]]:
    """[(points on the sheet, closed)] of a shape."""
    m = shape.get("m") or [1, 0, 0, 1, 0, 0]
    made = []
    for path in shape.get("paths") or []:
        points = flat(moved(path, m), off)
        if len(points) > 1:
            keep = np.r_[True, np.hypot(*(points[1:] - points[:-1]).T) > 1e-7]
            points = points[keep]
            if len(points) > 1:
                made.append((points, bool(path.get("closed"))))
    return made


def box_of(shape: dict[str, Any]) -> tuple[float, float, float, float] | None:
    if shape.get("picture"):
        w, h = shape["picture"]["w"], shape["picture"]["h"]
        a, b, c, d, e, f = shape.get("m") or [1, 0, 0, 1, 0, 0]
        points = np.array([[a * x + c * y + e, b * x + d * y + f] for x, y in ((0, 0), (w, 0), (w, h), (0, h))])
    else:
        rows = [p for p, _ in lines_of(shape)]
        if not rows:
            return None
        points = np.concatenate(rows)
    return float(points[:, 0].min()), float(points[:, 1].min()), float(points[:, 0].max()), float(points[:, 1].max())


def smooth(points: np.ndarray, closed: bool, off: float, corner: float = 40.0) -> Path:
    """Curves through many points (a trace, a drawn line), leaving them by about ``off`` mm. Turns sharper than ``corner`` degrees stay corners."""
    points = np.asarray(points, dtype=np.float64)
    if closed and len(points) > 1 and np.allclose(points[0], points[-1]):
        points = points[:-1]
    if len(points) < 3:
        return line(points, closed)
    ahead = (np.roll(points, -1, 0) - points) if closed else np.r_[points[1:] - points[:-1], [points[-1] - points[-2]]]
    behind = np.roll(ahead, 1, 0) if closed else np.r_[[ahead[0]], ahead[:-1]]
    turn = np.degrees(np.abs(np.arctan2(behind[:, 0] * ahead[:, 1] - behind[:, 1] * ahead[:, 0], (behind * ahead).sum(1))))
    sharp = [n for n in range(len(points)) if turn[n] > corner]
    if closed:
        first = sharp[0] if sharp else 0
        points = np.r_[points[first:], points[:first + 1]]
        cuts = [n - first for n in sharp] if sharp else [0]
        cuts = sorted({*cuts, len(points) - 1})
    else:
        cuts = sorted({0, *sharp, len(points) - 1})
    nodes: list[list[float]] = []
    for a, b in zip(cuts, cuts[1:]):
        piece = points[a:b + 1]
        joined = closed and not sharp
        wide = min(4, (len(piece) - 1) // 2)
        start = _unit(piece[wide] - piece[-1 - wide]) if joined else None
        for curve in _fit(piece, off, start, None if start is None else -start):
            if nodes:
                nodes[-1][4:] = [float(v) for v in curve[1]]
            else:
                nodes.append(node(*curve[0], None, None, *curve[1]))
            nodes.append(node(*curve[3], *curve[2]))
    if closed and len(nodes) > 1:
        last = nodes.pop()
        nodes[0][2:4] = last[2:4]
    return {"closed": closed, "nodes": nodes}


def _unit(v: np.ndarray) -> np.ndarray:
    length = float(np.hypot(*v))
    return v / length if length > 1e-12 else np.array([1.0, 0.0])


def _heading(points: np.ndarray) -> np.ndarray:
    """The direction at the first point: that of a parabola through it and two more, not that of a chord."""
    k = min(4, (len(points) - 1) // 2)
    if k < 1:
        return _unit(points[1] - points[0])
    p, q = points[k] - points[0], points[2 * k] - points[0]
    far = np.hypot(*(points[1:2 * k + 1] - points[:2 * k]).T)
    s, t = float(far[:k].sum()), float(far.sum())
    return _unit(p / s * t - q / t * s) if s > 0 and t > s else _unit(points[1] - points[0])


def _fit(points: np.ndarray, off: float, start: np.ndarray | None, end: np.ndarray | None, depth: int = 0) -> list[list[np.ndarray]]:
    """Schneider's way of fitting cubic curves: least squares, and two curves where one is not near enough."""
    a, b = points[0], points[-1]
    reach = float(np.hypot(*(b - a)))
    if len(points) == 2:
        return [[a, a, b, b]] if start is None and end is None else [[a, a + (start if start is not None else _unit(b - a)) * reach / 3, b + (end if end is not None else _unit(a - b)) * reach / 3, b]]
    t1 = start if start is not None else _heading(points)
    t2 = end if end is not None else _heading(points[::-1])
    far = np.r_[0, np.cumsum(np.hypot(*(points[1:] - points[:-1]).T))]
    t = far / far[-1]
    for again in range(4):
        u = 1 - t
        b0, b1, b2, b3 = u ** 3, 3 * u * u * t, 3 * u * t * t, t ** 3
        a1, a2 = t1 * b1[:, None], t2 * b2[:, None]
        rest = points - a * (b0 + b1)[:, None] - b * (b2 + b3)[:, None]
        c = np.array([[(a1 * a1).sum(), (a1 * a2).sum()], [(a1 * a2).sum(), (a2 * a2).sum()]])
        det = float(np.linalg.det(c))
        k1, k2 = np.linalg.solve(c, [(a1 * rest).sum(), (a2 * rest).sum()]) if abs(det) > 1e-12 else (0.0, 0.0)
        whole = far[-1]
        most = whole if len(points) > 6 else 0.6 * whole                 # few points would let the curve swing between them
        if not (1e-6 * whole < k1 < most and 1e-6 * whole < k2 < most):
            k1 = k2 = whole / 3
        q = [a, a + t1 * k1, b + t2 * k2, b]
        at = sum(w[:, None] * p for w, p in zip((b0, b1, b2, b3), q))
        gaps = np.hypot(*(at - points).T)
        worst = int(np.argmax(gaps))
        if gaps[worst] <= off:
            return [q]
        if gaps[worst] > off * 6:
            break
        d1 = 3 * (u * u)[:, None] * (q[1] - q[0]) + 6 * (u * t)[:, None] * (q[2] - q[1]) + 3 * (t * t)[:, None] * (q[3] - q[2])
        d2 = 6 * u[:, None] * (q[2] - 2 * q[1] + q[0]) + 6 * t[:, None] * (q[3] - 2 * q[2] + q[1])
        below = (d1 * d1).sum(1) + ((at - points) * d2).sum(1)
        t = np.clip(np.where(np.abs(below) > 1e-12, t - ((at - points) * d1).sum(1) / np.where(np.abs(below) > 1e-12, below, 1), t), 0, 1)
        t = np.maximum.accumulate(t)
    worst = min(max(worst, 1), len(points) - 2)
    if depth > 40:
        return [[points[k], points[k], points[k + 1], points[k + 1]] for k in range(len(points) - 1)]
    wide = min(4, worst, len(points) - 1 - worst)                       # the direction over some points: one pair of a trace says little
    middle = _unit(points[worst - wide] - points[worst + wide])
    return _fit(points[:worst + 1], off, t1, middle, depth + 1) + _fit(points[worst:], off, -middle, t2, depth + 1)
