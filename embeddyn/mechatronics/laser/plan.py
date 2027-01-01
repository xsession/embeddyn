"""What the laser does: the drawing's layers turned into runs, in an order that wastes little time and cuts inner parts first.

A layer has a colour and steps, done one after another. A step::

    {mode: line|fill|offset|picture, speed: mm/s, power: %, least: % (greys, tabs), passes, interval: mm, angle: deg, cross, turn: deg more each pass,
     overscan: mm, one_way, kerf: mm, tabs: {size, every|count, power}, lead: mm, lead_round, overcut: mm, dash: [on, off], air, z: mm, z_step: mm,
     picture: {way, brightness, ...}, each: fill shape by shape, dwell: s, constant: power does not follow the speed}

A run is {points: (n, 2), power: (n - 1) percent for each piece, speed, layer, step, air, z, kind, constant}: the head goes to its first point without light,
then along it."""
from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np

from . import picture, shapes

STEP: dict[str, Any] = {"mode": "line", "speed": 20.0, "power": 50.0, "least": 0.0, "passes": 1, "interval": 0.1, "angle": 0.0, "overscan": 2.5, "kerf": 0.0}
MODES = ("line", "fill", "offset", "picture")
MOST_ROWS = 60_000
Run = dict[str, Any]


def _geos() -> Any:
    import shapely
    return shapely


def area_of(rings: list[np.ndarray]) -> Any:
    """What closed lines enclose, holes left out: a point counts when an odd number of them goes around it."""
    g = _geos()
    made = []
    for ring in rings:
        if len(ring) >= 4:
            body = g.Polygon(ring)
            if not body.is_valid:
                body = _even_odd(ring)
            if body.area > 1e-9:
                made.append(body)
    if not made:
        return g.Polygon()
    made.sort(key=lambda q: -q.area)
    # where no outlines cross, holes are found by who lies in whom, which is fast; else one after another
    tree = g.STRtree(made)
    a, b = tree.query(made, predicate="intersects")
    boundary = [q.boundary for q in made]
    crossing = any(x < y and boundary[x].intersects(boundary[y]) for x, y in zip(a, b))
    if crossing:
        whole = made[0]
        for body in made[1:]:
            whole = whole.symmetric_difference(body)
        return whole
    inside, holder = tree.query(made, predicate="within")
    depth = np.bincount(inside[inside != holder], minlength=len(made))
    parts = []
    for n, body in enumerate(made):
        if depth[n] % 2 == 0:
            holes = [made[k] for k, h in zip(inside, holder) if h == n and depth[k] == depth[n] + 1]
            parts.append(body.difference(g.union_all(holes)) if holes else body)
    return g.union_all(parts)


def _even_odd(ring: np.ndarray) -> Any:
    g = _geos()
    faces = g.get_parts(g.polygonize([g.union_all(g.LineString(ring))]))
    kept = [f for f in faces if _winds(ring, f.representative_point()) % 2]
    return g.union_all(kept) if kept else g.Polygon()


def _winds(ring: np.ndarray, p: Any) -> int:
    a, b = ring[:-1], ring[1:]
    up = (a[:, 1] > p.y) != (b[:, 1] > p.y)
    with np.errstate(divide="ignore", invalid="ignore"):
        x = a[:, 0] + (p.y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return int((up & (x > p.x)).sum())


def rings_of(body: Any) -> list[np.ndarray]:
    g = _geos()
    made = []
    for part in g.get_parts(body):
        if part.geom_type == "Polygon" and not part.is_empty:
            made += [np.array(r.coords) for r in (part.exterior, *part.interiors)]
    return made


def joined(shape_list: list[dict[str, Any]], how: str) -> list[shapes.Path]:
    """Shapes put together: union, difference (the first less the others), intersection, exclude."""
    bodies = [area_of([p for p, closed in shapes.lines_of(s) if closed]) for s in shape_list]
    bodies = [b for b in bodies if not b.is_empty]
    if len(bodies) < 2 and how != "union":
        raise ValueError("this needs two closed shapes")
    if not bodies:
        raise ValueError("there is no closed shape here")
    g = _geos()
    body = g.union_all(bodies) if how == "union" else bodies[0]
    if how == "difference":
        body = body.difference(g.union_all(bodies[1:]))
    elif how in ("intersection", "exclude"):
        for other in bodies[1:]:
            body = body.intersection(other) if how == "intersection" else body.symmetric_difference(other)
    elif how != "union":
        raise ValueError(f"unknown way to join: {how!r}")
    found = [shapes.smooth(r, True, 0.01, 12) for r in rings_of(body)]
    if not found:
        raise ValueError("nothing is left")
    return found


def union(paths: list[shapes.Path]) -> list[shapes.Path]:
    """Letters that overlap as one outline. Each letter keeps its own holes."""
    g = _geos()
    body = area_of([shapes.flat(p, 0.005) for p in paths])
    solid = [g.Polygon(shapes.flat(p, 0.005)).buffer(0) for p in paths]
    whole = g.union_all([body, *[a.intersection(b) for n, a in enumerate(solid) for b in solid[n + 1:] if a.intersects(b) and not a.contains(b) and not b.contains(a)]])
    return [shapes.smooth(r, True, 0.005, 12) for r in rings_of(whole)]


def offset(shape_list: list[dict[str, Any]], far: float, corners: str = "round", both: bool = False) -> list[shapes.Path]:
    """Outlines at a distance: outwards (> 0) or inwards (< 0). Open lines get an outline around them."""
    g = _geos()
    rows = [q for s in shape_list for q in shapes.lines_of(s, 0.005)]
    join = {"round": "round", "sharp": "mitre", "bevel": "bevel"}[corners]
    body = area_of([p for p, closed in rows if closed])
    made = []
    for d in ((far, -far) if both else (far,)):
        out = body.buffer(d, join_style=join, quad_segs=32) if not body.is_empty else g.Polygon()
        loose = [g.LineString(p) for p, closed in rows if not closed]
        if loose:
            out = g.union_all([out, g.union_all(loose).buffer(abs(d), join_style=join, quad_segs=32)])
        made += [shapes.smooth(r, True, 0.01, 12) for r in rings_of(out)]
    if not made:
        raise ValueError("nothing is left at this distance")
    return made


def undoubled(rows: list[tuple[np.ndarray, bool]]) -> list[tuple[np.ndarray, bool]]:
    """Lines that lie on each other are kept once (parts that share an edge)."""
    g = _geos()
    lines = [g.LineString(p) for p, _ in rows if len(p) > 1]
    if len(lines) < 2:
        return rows
    lines = [g.set_precision(q, 0.001) for q in lines]
    tree = g.STRtree(lines)
    a, b = tree.query(lines, predicate="intersects")
    touched = set()
    for x, y in zip(a, b):
        if x < y and lines[x].intersection(lines[y]).length > 0.01:
            touched |= {int(x), int(y)}
    if not touched:
        return rows
    kept = [r for n, r in enumerate(rows) if n not in touched]
    merged = g.line_merge(g.union_all([lines[n] for n in sorted(touched)]))
    for part in g.get_parts(merged):
        points = np.array(part.coords)
        if len(points) > 1:
            kept.append((points, bool(np.allclose(points[0], points[-1]))))
    return kept


# -- lines ------------------------------------------------------------------------------------------------------------------
def _along(points: np.ndarray) -> np.ndarray:
    return np.r_[0, np.cumsum(np.hypot(*(points[1:] - points[:-1]).T))]


def _started(points: np.ndarray, near: np.ndarray) -> np.ndarray:
    """A closed line beginning at its corner (or point) nearest to ``near``."""
    body = points[:-1]
    first = int(np.argmin(((body - near) ** 2).sum(1)))
    return np.r_[body[first:], body[:first + 1]]


def _divided(points: np.ndarray, at: np.ndarray) -> np.ndarray:
    """The line with points added at these lengths."""
    far = _along(points)
    at = at[(at > 1e-6) & (at < far[-1] - 1e-6)]
    every = np.unique(np.r_[far, at].round(9))
    return np.c_[np.interp(every, far, points[:, 0]), np.interp(every, far, points[:, 1])]


def _cut(points: np.ndarray, closed: bool, step: dict[str, Any], hole: bool, held: list[list[float]]) -> tuple[np.ndarray, np.ndarray]:
    """One line with its tabs, dashes, lead-in and overcut: (points, power)."""
    power, far = float(step["power"]), _along(points)
    whole = far[-1]
    gaps: list[tuple[float, float, float]] = []                       # from, to, power there
    tabs = step.get("tabs") or {}
    size = float(tabs.get("size") or 0)
    if size > 0 and closed and whole > 4 * size:
        if held:                                                 # those that were put by hand
            middle = []
            for x, y in held:
                a, b = points[:-1], points[1:]
                d = b - a
                t = np.clip((([x, y] - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
                near = np.hypot(*(a + t[:, None] * d - [x, y]).T)
                k = int(np.argmin(near))
                if near[k] < 1.0:
                    middle.append(far[k] + t[k] * (far[k + 1] - far[k]))
        else:
            count = int(tabs.get("count") or 0) or max(1, round(whole / max(1.0, float(tabs.get("every") or 50))))
            middle = [(n + 0.5) * whole / count for n in range(count)]
        gaps += [(m - size / 2, m + size / 2, float(tabs.get("power") or 0)) for m in middle]
    dash = step.get("dash") or []
    if len(dash) == 2 and dash[0] > 0 and dash[1] > 0:
        every = dash[0] + dash[1]
        count = max(1, round(whole / every))
        every = whole / count if closed else every
        on = every * dash[0] / (dash[0] + dash[1])
        gaps += [(n * every + on, (n + 1) * every, 0.0) for n in range(math.ceil(whole / every))]
    if gaps:
        points = _divided(points, np.array([v for a, b, _ in gaps for v in (a, b)]))
        far = _along(points)
    middle = (far[1:] + far[:-1]) / 2
    powers = np.full(len(points) - 1, power)
    for a, b, p in gaps:
        powers[(middle > a) & (middle < b)] = p
    if closed and (over := float(step.get("overcut") or 0)) > 0:
        more = _divided(points, np.array([min(over, whole)]))
        keep = _along(more) <= over + 1e-6
        points, powers = np.r_[points, more[keep][1:]], np.r_[powers, np.full(int(keep.sum()) - 1, power)]
    if closed and (lead := float(step.get("lead") or 0)) > 0:
        d = points[1] - points[0]
        d = d / (np.hypot(*d) or 1)
        turn = (points[:-1, 0] * points[1:, 1] - points[:-1, 1] * points[1:, 0]).sum()
        left = np.array([-d[1], d[0]]) * (1 if turn > 0 else -1)         # into the shape
        side = left if hole else -left                                  # where the waste is
        if step.get("lead_round"):
            way = points[0] + np.array([side * lead * (1 - math.cos(q)) - d * lead * math.sin(q) for q in np.linspace(math.pi / 2, 0, 9)[:-1]])
        else:
            way = np.array([points[0] + (side - d) * lead * math.sqrt(0.5)])
        points, powers = np.r_[way, points], np.r_[np.full(len(way), power), powers]
    return points, powers


def _ordered(rows: list[dict[str, Any]], at: np.ndarray, inner_first: bool = True) -> tuple[list[dict[str, Any]], np.ndarray]:
    """The nearest next, but nothing before what lies in it is done. Open lines may be run from either end."""
    if not rows:
        return [], at
    g = _geos()
    count = len(rows)
    waits = np.zeros(count, dtype=int)
    holders: list[list[int]] = [[] for _ in rows]
    closed = [n for n, r in enumerate(rows) if r["closed"] and len(r["points"]) > 3]
    if inner_first and closed:
        bodies = [g.Polygon(rows[n]["points"]) for n in closed]
        probes = [g.Point(r["points"][0]) for r in rows]
        sizes = [b.area for b in bodies]
        own = {n: k for k, n in enumerate(closed)}
        g.prepare(bodies)
        a, b = g.STRtree(probes).query(bodies, predicate="intersects")
        for holder, inner in zip(a, b):
            n = closed[holder]
            if n != inner and (inner not in own or sizes[own[int(inner)]] < sizes[holder]):
                holders[int(inner)].append(n)
                waits[n] += 1
    starts, ends = np.array([r["points"][0] for r in rows]), np.array([r["points"][-1] for r in rows])
    low, high = np.array([r["points"].min(0) for r in rows]), np.array([r["points"].max(0) for r in rows])
    round_ = np.array([r["closed"] for r in rows])
    left = np.ones(count, dtype=bool)
    made = []
    for _ in range(count):
        free = np.flatnonzero(left & (waits == 0))
        if not len(free):
            free = np.flatnonzero(left)
        to_start, to_end = ((starts[free] - at) ** 2).sum(1), ((ends[free] - at) ** 2).sum(1)
        gap = np.maximum(np.maximum(low[free] - at, at - high[free]), 0)
        near = np.where(round_[free], (gap ** 2).sum(1), np.minimum(to_start, to_end))
        k = int(np.argmin(near))
        if round_[free].any():                                          # the box of a closed one may be near while its line is far
            best = math.inf
            for q in np.argsort(near)[:6]:
                n = free[q]
                real = ((rows[n]["points"] - at) ** 2).sum(1).min() if round_[n] else near[q]
                if real < best:
                    best, k = real, int(q)
        n = int(free[k])
        row = rows[n]
        points = row["points"]
        if row["closed"]:
            points = _started(points, at)
        elif to_end[k] < to_start[k]:
            points = points[::-1]
        left[n] = False
        for holder in holders[n]:
            waits[holder] -= 1
        made.append({**row, "points": points})
        at = points[-1]
    return made, at


# -- fills ------------------------------------------------------------------------------------------------------------------
def _scan(rings: list[np.ndarray], step: dict[str, Any], angle: float, shift: float) -> list[Run]:
    """Rows through closed lines; what an odd number of lines encloses is filled."""
    gap = float(step["interval"])
    if gap < 0.005:
        raise ValueError("the rows of a fill must be 0.005 mm apart or more")
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    turned = [r @ np.array([[c, -s], [s, c]]) for r in rings]                # the rows lie along x now
    a = np.concatenate([r[:-1] for r in turned])
    b = np.concatenate([r[1:] for r in turned])
    low, high = min(a[:, 1].min(), b[:, 1].min()), max(a[:, 1].max(), b[:, 1].max())
    first, last = math.ceil(low / gap - 0.5), math.floor(high / gap - 0.5)
    if last - first > MOST_ROWS:
        raise ValueError(f"this fill has {last - first} rows; {MOST_ROWS} are the most. Put them further apart")
    bottom, top = np.where(a[:, 1:] < b[:, 1:], a, b), np.where(a[:, 1:] < b[:, 1:], b, a)
    k0 = np.ceil(bottom[:, 1] / gap - 0.5).astype(int)
    k1 = np.ceil(top[:, 1] / gap - 0.5).astype(int)                          # the upper end does not count: no point counts twice
    count = np.maximum(k1 - k0, 0)
    which = np.repeat(np.arange(len(a)), count)
    row = k0[which] + (np.arange(len(which)) - np.repeat(np.cumsum(count) - count, count))
    y = (row + 0.5) * gap
    x = bottom[which, 0] + (y - bottom[which, 1]) * (top[which, 0] - bottom[which, 0]) / (top[which, 1] - bottom[which, 1])
    order = np.lexsort((x, row))
    row, x = row[order], x[order]
    back = np.array([[c, s], [-s, c]])
    edges = np.flatnonzero(np.r_[True, row[1:] != row[:-1], True])
    made, flip = [], False
    for i, j in zip(edges[:-1], edges[1:]):
        xs = x[i:j]
        xs = xs[:len(xs) // 2 * 2].reshape(-1, 2)
        xs = xs[xs[:, 1] - xs[:, 0] > 1e-4]
        if len(xs):
            made += _row(xs, np.ones(len(xs)) * float(step["power"]), (row[i] + 0.5) * gap, step, flip, back, shift)
            flip = not flip and not step.get("one_way")
    return made


def _row(pairs: np.ndarray, powers: np.ndarray, y: float, step: dict[str, Any], flip: bool, back: np.ndarray, shift: float) -> list[Run]:
    """One row: lit pieces [(from, to)] from left to right. Long dark parts are jumped over."""
    over = max(0.0, float(step.get("overscan") or 0))
    far = max(10.0, 4 * over)
    cuts = np.flatnonzero(pairs[1:, 0] - pairs[:-1, 1] > far) + 1
    made = []
    for rows, power in zip(np.split(pairs, cuts), np.split(powers, cuts)):
        xs = np.r_[rows[0, 0] - over, rows.ravel(), rows[-1, 1] + over]
        p = np.zeros(len(xs) - 1)
        p[1:-1:2] = power
        if flip:
            xs, p = xs[::-1] + shift, p[::-1]
        keep = np.r_[True, np.abs(np.diff(xs)) > 1e-6]
        p, xs = p[keep[1:]], xs[keep]
        made.append({"points": np.c_[xs, np.full(len(xs), y)] @ back, "power": p})
    return made[::-1] if flip else made


def _shrunk(rings: list[np.ndarray], step: dict[str, Any]) -> list[dict[str, Any]]:
    """Outlines, each the row distance further in."""
    gap, body, made = float(step["interval"]), area_of(rings), []
    if gap < 0.02:
        raise ValueError("an offset fill needs rows 0.02 mm apart or more")
    body = body.buffer(-gap / 2)
    for _ in range(5000):
        if body.is_empty:
            break
        made += [{"points": r, "closed": True} for r in rings_of(body)]
        body = body.buffer(-gap, join_style="mitre")
    return made


def _picture(shape: dict[str, Any], step: dict[str, Any], shift: float, seen: dict[Any, Any]) -> list[Run]:
    """A picture row by row, along the rows of the picture's own frame when it is turned."""
    held, how = shape["picture"], {**(step.get("picture") or {}), **(shape["picture"].get("how") or {})}
    gap = float(step["interval"])
    if gap < 0.01:
        raise ValueError("the rows of a picture must be 0.01 mm apart or more")
    a, b, c, d, e, f = shape.get("m") or [1, 0, 0, 1, 0, 0]
    wide, high = float(held["w"]) * math.hypot(a, b), float(held["h"]) * abs(a * d - b * c) / max(1e-9, math.hypot(a, b))
    columns, rows = max(1, round(wide / gap)), max(1, round(high / gap))
    key = (held["data"][:64], len(held["data"]), columns, rows, repr(sorted(how.items())))
    if key not in seen:
        dark = picture.opened(held["data"])
        seen[key] = picture.dots(picture.sized(dark, columns, rows), how, 1 / gap)
    dots = seen[key]
    power, least = float(step["power"]), float(step.get("least") or 0)
    level = np.where(dots > 0.004, least + (power - least) * dots, 0.0)
    level = np.round(level * 2) / 2 if (how.get("way") == "grey") else level
    along, up = np.array([a, b]), np.array([c, d])
    length = math.hypot(a, b)
    along = along / length
    normal = np.array([-along[1], along[0]]) * (1 if a * d - b * c > 0 else -1)
    slant = float(up @ along) * float(held["h"]) / rows                        # of a sheared one
    back = np.array([along, normal])
    made, flip = [], False
    for k in range(rows):
        line = level[rows - 1 - k]
        if not line.any():
            continue
        edge = np.flatnonzero(np.r_[True, line[1:] != line[:-1], True])
        value = line[edge[:-1]]
        pairs = np.c_[edge[:-1], edge[1:]][value > 0] * (wide / columns) + slant * (k + 0.5)
        for run in _row(pairs, value[value > 0], (k + 0.5) * high / rows, step, flip, back, shift):
            run["points"] = run["points"] + [e, f]
            made.append(run)
        flip = not flip and not step.get("one_way")
    return made


# -- all of it --------------------------------------------------------------------------------------------------------------
def steps_of(layer: dict[str, Any]) -> list[dict[str, Any]]:
    made = []
    for given in layer.get("steps") or [{}]:
        step = {**STEP, **{k: v for k, v in given.items() if v is not None}}
        if step["mode"] not in MODES:
            raise ValueError(f"{layer.get('name') or 'a layer'}: unknown mode {step['mode']!r}")
        if not 0 <= float(step["power"]) <= 100 or not 0 < float(step["speed"]) <= 5000:
            raise ValueError(f"{layer.get('name') or 'a layer'}: power is 0 to 100 %, speed is over 0 and up to 5000 mm/s")
        if not 1 <= int(step["passes"]) <= 200:
            raise ValueError(f"{layer.get('name') or 'a layer'}: 1 to 200 passes")
        made.append(step)
    return made


def _late(machine: dict[str, Any], speed: float) -> float:
    """How far rows that run backwards are moved, because light and movement are not at the same moment: [[speed, mm]] of the machine."""
    table = sorted((float(a), float(b)) for a, b in machine.get("late") or [])
    return float(np.interp(speed, [0.0, *(a for a, _ in table)], [0.0, *(b for _, b in table)])) if table else 0.0


def plan(doc: dict[str, Any], only: set[str] | None = None, said: Callable[[float], None] | None = None) -> list[Run]:
    """All runs. ``only``: ids of the shapes that count."""
    machine, runs = doc.get("machine") or {}, []
    at, seen = np.zeros(2), {}
    chosen = [s for s in doc.get("shapes") or [] if not s.get("hidden") and (only is None or s.get("id") in only)]
    layers = [q for q in doc.get("layers") or [] if q.get("output", True)]
    for number, layer in enumerate(layers):
        if said:
            said(number / len(layers))
        mine = [s for s in chosen if s.get("layer") == layer["id"]]
        if not mine:
            continue
        rows = [(p, closed, s) for s in mine for p, closed in shapes.lines_of(s, 0.01)]
        for index, step in enumerate(steps_of(layer)):
            made: list[Run] = []
            shift = _late(machine, float(step["speed"]))
            rings = [p for p, closed, _ in rows if closed]
            for turn in range(int(step["passes"])):
                angle = float(step.get("angle") or 0) + turn * float(step.get("turn") or 0)
                part: list[Run] = []
                if step["mode"] == "picture":
                    for shape in mine:
                        if shape.get("picture"):
                            part += _picture(shape, step, shift, seen)
                elif step["mode"] == "fill" and rings:
                    groups = [[p for p, closed, s in rows if closed and s is shape] for shape in mine] if step.get("each") else [rings]
                    for group in groups:
                        if group:
                            part += _scan(group, step, angle, shift)
                            if step.get("cross"):
                                part += _scan(group, step, angle + 90, shift)
                elif step["mode"] == "offset" and rings:
                    lines, at = _ordered(_shrunk(rings, step), at)
                    part = [{"points": q["points"], "power": np.full(len(q["points"]) - 1, float(step["power"]))} for q in lines]
                elif step["mode"] == "line":
                    part, at = _lines(rows, step, at, bool(machine.get("doubles", True)))
                for run in part:
                    made.append({**run, "turn": turn})
            for run in made:
                runs.append({"points": run["points"], "power": run["power"], "speed": float(step["speed"]), "layer": layer["id"], "step": index, "air": bool(step.get("air", layer.get("air"))),
                             "z": float(step.get("z") or 0) + run["turn"] * float(step.get("z_step") or 0), "kind": step["mode"], "constant": bool(step.get("constant"))})
            if made:
                at = made[-1]["points"][-1]
    return runs


def _lines(rows: list[tuple[np.ndarray, bool, dict[str, Any]]], step: dict[str, Any], at: np.ndarray, single: bool) -> tuple[list[Run], np.ndarray]:
    plain = [(p, closed) for p, closed, _ in rows]
    held = [[a * x + c * y + e, b * x + d * y + f] for _, _, s in {id(r[2]): r for r in rows}.values() for a, b, c, d, e, f in [s.get("m") or [1, 0, 0, 1, 0, 0]] for x, y in s.get("tabs") or []]
    if kerf := float(step.get("kerf") or 0):
        body = area_of([p for p, closed in plain if closed]).buffer(kerf / 2, join_style="mitre", mitre_limit=3)
        plain = [(r, True) for r in rings_of(body)] + [q for q in plain if not q[1]]
    if single:
        plain = undoubled(plain)
    found, at = _ordered([{"points": p, "closed": closed} for p, closed in plain], at)
    holes = _holes([q["points"] if q["closed"] else None for q in found]) if step.get("lead") else [False] * len(found)
    made = []
    for row, hole in zip(found, holes):
        points, power = _cut(row["points"], row["closed"], step, hole, held)
        made.append({"points": points, "power": power})
    return made, at


def _holes(rings: list[np.ndarray | None]) -> list[bool]:
    """Which closed lines are the edge of a hole: an odd number of others goes around them."""
    g = _geos()
    bodies = [g.Polygon(r) if r is not None and len(r) > 3 else None for r in rings]
    return [b is not None and sum(o is not None and o is not b and o.area > b.area and o.contains(g.Point(r[0])) for o in bodies) % 2 == 1 for r, b in zip(rings, bodies)]


# -- how long it takes --------------------------------------------------------------------------------------------------------
def _travel(far: np.ndarray | float, speed: float, pull: float) -> Any:
    far = np.asarray(far, dtype=float)
    ramp = speed * speed / pull
    return np.where(far >= ramp, far / speed + speed / pull, 2 * np.sqrt(far / pull))


def _way(points: np.ndarray, speed: float, pull: float, corner: float) -> float:
    """A line with its corners: GRBL's rule for how fast a corner may be taken (junction deviation)."""
    d = points[1:] - points[:-1]
    far = np.hypot(*d.T)
    keep = far > 1e-9
    d, far = d[keep] / far[keep][:, None], far[keep]
    if not len(far):
        return 0.0
    if len(far) == 1:
        return float(_travel(far[0], speed, pull))
    half = np.sqrt(np.clip((1 + (d[:-1] * d[1:]).sum(1)) / 2, 0, 1))                # of the corner's angle
    free = np.where(half > 0.999999, speed, np.minimum(speed, np.sqrt(pull * corner * half / np.maximum(1 - half, 1e-9))))
    v = [0.0, *free.tolist(), 0.0]
    far = far.tolist()
    for n in range(len(far) - 1, -1, -1):
        v[n] = min(v[n], math.sqrt(v[n + 1] ** 2 + 2 * pull * far[n]))
    total = 0.0
    for n, length in enumerate(far):
        v[n + 1] = min(v[n + 1], math.sqrt(v[n] ** 2 + 2 * pull * length))
        a, b = v[n], v[n + 1]
        top = min(speed, math.sqrt((a * a + b * b) / 2 + pull * length))
        total += (2 * top - a - b) / pull + max(0.0, length - (2 * top * top - a * a - b * b) / (2 * pull)) / top
    return total


def timed(runs: list[Run], machine: dict[str, Any], start: tuple[float, float] = (0.0, 0.0)) -> dict[str, Any]:
    """Adds ``jump`` and ``time`` (s) to each run; gives the sums, also by layer."""
    fast, pull, corner = float(machine.get("fast") or 200), float(machine.get("pull") or 1000), float(machine.get("corner") or 0.01)
    top = float(machine.get("top") or 1000)
    at = np.array(start, dtype=float)
    layers: dict[Any, dict[str, float]] = {}
    sums = {"time": 0.0, "lit": 0.0, "jumps": 0.0, "length": 0.0, "burnt": 0.0}
    for run in runs:
        points = run["points"]
        jump = float(np.hypot(*(points[0] - at)))
        run["jump"] = float(_travel(jump, fast, pull)) if jump > 1e-6 else 0.0
        speed = min(run["speed"], top)
        run["time"] = _way(points, speed, pull, corner)
        length = np.hypot(*(points[1:] - points[:-1]).T)
        burnt = float(length[run["power"] > 0].sum())
        row = layers.setdefault(run["layer"], {"time": 0.0, "length": 0.0, "burnt": 0.0})
        row["time"] += run["time"] + run["jump"]
        row["length"] += float(length.sum())
        row["burnt"] += burnt
        sums["time"] += run["time"] + run["jump"]
        sums["lit"] += run["time"]
        sums["jumps"] += jump
        sums["length"] += float(length.sum())
        sums["burnt"] += burnt
        at = points[-1]
    return {**sums, "layers": layers, "runs": len(runs)}


def frame(runs: list[Run], lit: bool = True) -> tuple[float, float, float, float] | None:
    """The box of all that is burnt (``lit``), or of all movements."""
    rows = []
    for run in runs:
        p = run["points"]
        if lit:
            on = run["power"] > 0
            p = np.r_[p[:-1][on], p[1:][on]]
        if len(p):
            rows.append((*p.min(0), *p.max(0)))
    if not rows:
        return None
    a = np.array(rows)
    return float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 2].max()), float(a[:, 3].max())
