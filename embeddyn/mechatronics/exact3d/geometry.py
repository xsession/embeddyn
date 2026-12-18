"""Plane geometry of a bare board: closed loops from outline strokes, which loop lies in which, holes as polygons,
and the triangulation of an outline with holes (an ear-clipping triangulator after the earcut algorithm, with holes
bridged into the outline, a z-order index for big polygons, and the board cut into strips between holes so that a
board with hundreds of vias stays fast).

Points are millimetres, x right and y up. Loops are lists of (x, y) without the first point repeated.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

Point = tuple[float, float]
Loop = list[Point]

TOLERANCE = 0.01          # mm: the largest gap between a circle and its polygon (the sagitta)
JOIN = 0.02               # mm: stroke ends closer than this are one point
STRIP_HOLES = 40          # holes in one strip of the triangulation


# --- loops ------------------------------------------------------------------------------------------------------

def area(loop: Loop) -> float:
    """Signed area, positive counter-clockwise."""
    s = 0.0
    n = len(loop)
    for k in range(n):
        x0, y0 = loop[k]
        x1, y1 = loop[(k + 1) % n]
        s += x0 * y1 - x1 * y0
    return s / 2


def ccw(loop: Loop) -> Loop:
    return list(loop) if area(loop) >= 0 else list(reversed(loop))


def cw(loop: Loop) -> Loop:
    return list(loop) if area(loop) <= 0 else list(reversed(loop))


def segments_for(radius: float, sweep: float = 2 * math.pi, tolerance: float = TOLERANCE) -> int:
    """Segments for an arc so that no chord is farther than ``tolerance`` from it."""
    if radius <= tolerance:
        return max(3, int(math.ceil(sweep / (2 * math.pi) * 6)))
    step = 2 * math.acos(max(-1.0, 1 - tolerance / radius))
    return max(int(math.ceil(sweep / step)), 8 if sweep > 6 else 2)


def circle(cx: float, cy: float, r: float, tolerance: float = TOLERANCE) -> Loop:
    """A counter-clockwise polygon whose edges stay within ``tolerance`` inside the circle; its corners are on it."""
    n = segments_for(r, tolerance=tolerance)
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def stadium(x0: float, y0: float, x1: float, y1: float, d: float, tolerance: float = TOLERANCE) -> Loop:
    """A slot: the path of a drill of diameter ``d`` from (x0, y0) to (x1, y1), counter-clockwise."""
    r = d / 2
    length = math.hypot(x1 - x0, y1 - y0)
    if length < 1e-6:
        return circle(x0, y0, r, tolerance)
    a = math.atan2(y1 - y0, x1 - x0)
    n = max(4, segments_for(r, math.pi, tolerance))
    out: Loop = []
    for k in range(n + 1):                                 # the end cap around (x1, y1)
        t = a - math.pi / 2 + math.pi * k / n
        out.append((x1 + r * math.cos(t), y1 + r * math.sin(t)))
    for k in range(n + 1):                                 # and around (x0, y0)
        t = a + math.pi / 2 + math.pi * k / n
        out.append((x0 + r * math.cos(t), y0 + r * math.sin(t)))
    return out


def chain(lines: list[list[Point]], join: float = JOIN) -> tuple[list[Loop], list[list[Point]]]:
    """Strokes joined end to end into closed loops; also what stays open."""
    cell = max(join, 1e-6) * 2
    rest = [list(line) for line in lines if len(line) >= 2]
    ends: dict[tuple[int, int], set[int]] = {}

    def key(p: Point) -> tuple[int, int]:
        return int(math.floor(p[0] / cell)), int(math.floor(p[1] / cell))

    def put(k: int) -> None:
        for p in (rest[k][0], rest[k][-1]):
            ends.setdefault(key(p), set()).add(k)

    def take(k: int) -> None:
        for p in (rest[k][0], rest[k][-1]):
            ends.get(key(p), set()).discard(k)

    def near(p: Point) -> list[int]:
        cx, cy = key(p)
        found = []
        for i in (cx - 1, cx, cx + 1):
            for j in (cy - 1, cy, cy + 1):
                found += ends.get((i, j), ())
        return found
    alive = set(range(len(rest)))
    for k in alive:
        put(k)
    loops: list[Loop] = []
    open_: list[list[Point]] = []
    while alive:
        k = min(alive)
        alive.discard(k)
        take(k)
        path = rest[k]
        for _ in range(2):                                 # grow at the end, then (reversed) at the other end
            while math.dist(path[0], path[-1]) > join:
                best = None
                for j in near(path[-1]):
                    if j not in alive:
                        continue
                    line = rest[j]
                    for flip, p in ((False, line[0]), (True, line[-1])):
                        d = math.dist(path[-1], p)
                        if d <= join and (best is None or d < best[0]):
                            best = (d, j, flip)
                if best is None:
                    break
                _, j, flip = best
                alive.discard(j)
                take(j)
                line = rest[j][::-1] if flip else rest[j]
                path = path + line[1:]
            if math.dist(path[0], path[-1]) <= join:
                break
            path = path[::-1]
        if math.dist(path[0], path[-1]) <= join and len(path) >= 4:
            loop = path[:-1]
            if abs(area(loop)) > 1e-6:
                loops.append(_clean(loop))
        else:
            open_.append(path)
    return loops, open_


def _clean(loop: Loop, eps: float = 1e-6) -> Loop:
    out: Loop = []
    for p in loop:
        if not out or math.dist(out[-1], p) > eps:
            out.append(p)
    while len(out) > 1 and math.dist(out[0], out[-1]) <= eps:
        out.pop()
    return out


def inside(loop: Loop, p: Point) -> bool:
    """Even-odd: is ``p`` inside the polygon?"""
    x, y = p
    hit = False
    n = len(loop)
    j = n - 1
    for i in range(n):
        xi, yi = loop[i]
        xj, yj = loop[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


def distance_to(loop: Loop, p: Point) -> float:
    """Shortest distance from ``p`` to the polygon's edges."""
    best = math.inf
    n = len(loop)
    for k in range(n):
        ax, ay = loop[k]
        bx, by = loop[(k + 1) % n]
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        t = 0.0 if length == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / length))
        best = min(best, math.hypot(ax + t * dx - p[0], ay + t * dy - p[1]))
    return best


def bbox(loop: Loop) -> tuple[float, float, float, float]:
    xs = [p[0] for p in loop]
    ys = [p[1] for p in loop]
    return min(xs), min(ys), max(xs), max(ys)


@dataclass
class Region:
    """One piece of board: its outline (counter-clockwise) and its holes (clockwise), each with a kind
    (cutout, plated, npth, via) that colours its wall."""
    outer: Loop
    holes: list[Loop] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)

    @property
    def area(self) -> float:
        return area(self.outer) + sum(area(h) for h in self.holes)


def nest(loops: list[Loop]) -> list[Region]:
    """Loops by how deep they lie: even depth is board, odd depth a cut-out in it (a board inside a cut-out is an
    island of its own)."""
    order = sorted(range(len(loops)), key=lambda k: -abs(area(loops[k])))
    depth: dict[int, int] = {}
    parent: dict[int, int | None] = {}
    for n, k in enumerate(order):
        p = loops[k][0]
        owner = None
        for j in reversed(order[:n]):                       # the smallest bigger loop that holds it
            if inside(loops[j], p):
                owner = j
                break
        parent[k] = owner
        depth[k] = 0 if owner is None else depth[owner] + 1
    regions: dict[int, Region] = {}
    for k in order:
        if depth[k] % 2 == 0:
            regions[k] = Region(ccw(loops[k]))
    for k in order:
        if depth[k] % 2 == 1:
            regions[parent[k]].holes.append(cw(loops[k]))
            regions[parent[k]].kinds.append("cutout")
    return list(regions.values())


def add_holes(regions: list[Region], holes: list[tuple[Loop, str, Point, float]], notes: list[str] | None = None) -> None:
    """Drill holes (loop, kind, centre, radius) into the regions they lie in. A hole that cuts the edge (a
    castellated half hole) or another hole stays out of the solid (the pictures still show it)."""
    notes = notes if notes is not None else []
    cut_edge = overlap = 0
    placed: list[tuple[Point, float, tuple[float, float, float, float]]] = []
    for loop, kind, centre, radius in holes:
        box = bbox(loop)
        region = next((r for r in regions if inside(r.outer, centre)), None)
        if region is None:
            continue
        if distance_to(region.outer, centre) <= radius + 0.01 or any(
                distance_to(h, centre) <= radius + 0.01 or inside(h, centre) for h in region.holes
                if _boxes_touch(bbox(h), box)):
            if any(inside(h, centre) for h in region.holes):
                continue                                     # in a cut-out: nothing to drill
            cut_edge += 1
            continue
        if any(_boxes_touch(b, box) and math.dist(c, centre) < r + radius + 0.01 for c, r, b in placed):
            overlap += 1
            continue
        region.holes.append(cw(loop))
        region.kinds.append(kind)
        placed.append((centre, radius, box))
    if cut_edge:
        notes.append(f"{cut_edge} hole(s) cut the board's edge or a cut-out (castellated or edge-plated): drawn on "
                     "the faces, not cut into the solid")
    if overlap:
        notes.append(f"{overlap} hole(s) overlap another hole: the first one is cut")


def _boxes_touch(a, b, pad: float = 0.02) -> bool:
    return a[0] - pad <= b[2] and b[0] - pad <= a[2] and a[1] - pad <= b[3] and b[1] - pad <= a[3]


# --- triangulation (after mapbox/earcut, ISC licence; written anew in Python) ------------------------------------

class _Node:
    __slots__ = ("i", "x", "y", "prev", "next", "z", "prev_z", "next_z", "steiner")

    def __init__(self, i: int, x: float, y: float) -> None:
        self.i, self.x, self.y = i, x, y
        self.prev = self.next = self.prev_z = self.next_z = None
        self.z = 0
        self.steiner = False


def _insert(i: int, x: float, y: float, last: _Node | None) -> _Node:
    p = _Node(i, x, y)
    if last is None:
        p.prev = p.next = p
    else:
        p.next = last.next
        p.prev = last
        last.next.prev = p
        last.next = p
    return p


def _remove(p: _Node) -> None:
    p.next.prev = p.prev
    p.prev.next = p.next
    if p.prev_z is not None:
        p.prev_z.next_z = p.next_z
    if p.next_z is not None:
        p.next_z.prev_z = p.prev_z


def _area(p: _Node, q: _Node, r: _Node) -> float:
    return (q.y - p.y) * (r.x - q.x) - (q.x - p.x) * (r.y - q.y)


def _equals(a: _Node, b: _Node) -> bool:
    return a.x == b.x and a.y == b.y


def _linked(xy: list[Point], start: int, end: int, clockwise: bool) -> _Node | None:
    s = 0.0
    j = end - 1
    for i in range(start, end):
        s += (xy[j][0] - xy[i][0]) * (xy[i][1] + xy[j][1])
        j = i
    last = None
    if clockwise == (s > 0):
        for i in range(start, end):
            last = _insert(i, xy[i][0], xy[i][1], last)
    else:
        for i in range(end - 1, start - 1, -1):
            last = _insert(i, xy[i][0], xy[i][1], last)
    if last is not None and _equals(last, last.next):
        _remove(last)
        last = last.next
    return last


def _filter(start: _Node | None, end: _Node | None = None) -> _Node | None:
    if start is None:
        return start
    end = end or start
    p = start
    while True:
        again = False
        if not p.steiner and (_equals(p, p.next) or _area(p.prev, p, p.next) == 0):
            _remove(p)
            p = end = p.prev
            if p is p.next:
                break
            again = True
        else:
            p = p.next
        if not again and p is end:
            break
    return end


def _point_in_triangle(ax, ay, bx, by, cx, cy, px, py) -> bool:
    return ((cx - px) * (ay - py) >= (ax - px) * (cy - py) and (ax - px) * (by - py) >= (bx - px) * (ay - py)
            and (bx - px) * (cy - py) >= (cx - px) * (by - py))


def _is_ear(ear: _Node) -> bool:
    a, b, c = ear.prev, ear, ear.next
    if _area(a, b, c) >= 0:
        return False
    ax, ay, bx, by, cx, cy = a.x, a.y, b.x, b.y, c.x, c.y
    x0, y0, x1, y1 = min(ax, bx, cx), min(ay, by, cy), max(ax, bx, cx), max(ay, by, cy)
    p = c.next
    while p is not a:
        if (x0 <= p.x <= x1 and y0 <= p.y <= y1 and _point_in_triangle(ax, ay, bx, by, cx, cy, p.x, p.y)
                and _area(p.prev, p, p.next) >= 0):
            return False
        p = p.next
    return True


def _z_order(x: float, y: float, min_x: float, min_y: float, inv: float) -> int:
    x = int((x - min_x) * inv)
    y = int((y - min_y) * inv)
    x = (x | (x << 8)) & 0x00FF00FF
    x = (x | (x << 4)) & 0x0F0F0F0F
    x = (x | (x << 2)) & 0x33333333
    x = (x | (x << 1)) & 0x55555555
    y = (y | (y << 8)) & 0x00FF00FF
    y = (y | (y << 4)) & 0x0F0F0F0F
    y = (y | (y << 2)) & 0x33333333
    y = (y | (y << 1)) & 0x55555555
    return x | (y << 1)


def _is_ear_hashed(ear: _Node, min_x: float, min_y: float, inv: float) -> bool:
    a, b, c = ear.prev, ear, ear.next
    if _area(a, b, c) >= 0:
        return False
    ax, ay, bx, by, cx, cy = a.x, a.y, b.x, b.y, c.x, c.y
    x0, y0, x1, y1 = min(ax, bx, cx), min(ay, by, cy), max(ax, bx, cx), max(ay, by, cy)
    min_z = _z_order(x0, y0, min_x, min_y, inv)
    max_z = _z_order(x1, y1, min_x, min_y, inv)
    p, n = ear.prev_z, ear.next_z

    def blocks(q: _Node) -> bool:
        return (x0 <= q.x <= x1 and y0 <= q.y <= y1 and q is not a and q is not c
                and _point_in_triangle(ax, ay, bx, by, cx, cy, q.x, q.y) and _area(q.prev, q, q.next) >= 0)
    while p is not None and p.z >= min_z and n is not None and n.z <= max_z:
        if blocks(p):
            return False
        p = p.prev_z
        if blocks(n):
            return False
        n = n.next_z
    while p is not None and p.z >= min_z:
        if blocks(p):
            return False
        p = p.prev_z
    while n is not None and n.z <= max_z:
        if blocks(n):
            return False
        n = n.next_z
    return True


def _index_curve(start: _Node, min_x: float, min_y: float, inv: float) -> None:
    nodes = []
    p = start
    while True:
        if p.z == 0:
            p.z = _z_order(p.x, p.y, min_x, min_y, inv)
        nodes.append(p)
        p = p.next
        if p is start:
            break
    nodes.sort(key=lambda q: q.z)
    for k, q in enumerate(nodes):
        q.prev_z = nodes[k - 1] if k else None
        q.next_z = nodes[k + 1] if k + 1 < len(nodes) else None


def _sign(v: float) -> int:
    return (v > 0) - (v < 0)


def _on_segment(p: _Node, q: _Node, r: _Node) -> bool:
    return min(p.x, r.x) <= q.x <= max(p.x, r.x) and min(p.y, r.y) <= q.y <= max(p.y, r.y)


def _intersects(p1: _Node, q1: _Node, p2: _Node, q2: _Node) -> bool:
    o1, o2 = _sign(_area(p1, q1, p2)), _sign(_area(p1, q1, q2))
    o3, o4 = _sign(_area(p2, q2, p1)), _sign(_area(p2, q2, q1))
    if o1 != o2 and o3 != o4:
        return True
    return ((o1 == 0 and _on_segment(p1, p2, q1)) or (o2 == 0 and _on_segment(p1, q2, q1))
            or (o3 == 0 and _on_segment(p2, p1, q2)) or (o4 == 0 and _on_segment(p2, q1, q2)))


def _intersects_polygon(a: _Node, b: _Node) -> bool:
    p = a
    while True:
        if p.i != a.i and p.next.i != a.i and p.i != b.i and p.next.i != b.i and _intersects(p, p.next, a, b):
            return True
        p = p.next
        if p is a:
            return False


def _locally_inside(a: _Node, b: _Node) -> bool:
    if _area(a.prev, a, a.next) < 0:
        return _area(a, b, a.next) >= 0 and _area(a, a.prev, b) >= 0
    return _area(a, b, a.prev) < 0 or _area(a, a.next, b) < 0


def _middle_inside(a: _Node, b: _Node) -> bool:
    p, hit = a, False
    px, py = (a.x + b.x) / 2, (a.y + b.y) / 2
    while True:
        if (p.y > py) != (p.next.y > py) and p.next.y != p.y and px < (p.next.x - p.x) * (py - p.y) / (p.next.y - p.y) + p.x:
            hit = not hit
        p = p.next
        if p is a:
            return hit


def _split(a: _Node, b: _Node) -> _Node:
    a2, b2 = _Node(a.i, a.x, a.y), _Node(b.i, b.x, b.y)
    an, bp = a.next, b.prev
    a.next = b
    b.prev = a
    a2.next = an
    an.prev = a2
    b2.next = a2
    a2.prev = b2
    bp.next = b2
    b2.prev = bp
    return b2


def _valid_diagonal(a: _Node, b: _Node) -> bool:
    return (a.next.i != b.i and a.prev.i != b.i and not _intersects_polygon(a, b)
            and ((_locally_inside(a, b) and _locally_inside(b, a) and _middle_inside(a, b)
                  and (_area(a.prev, a, b.prev) or _area(a, b.prev, b)))
                 or (_equals(a, b) and _area(a.prev, a, a.next) > 0 and _area(b.prev, b, b.next) > 0)))


def _cure(start: _Node, out: list[int]) -> _Node | None:
    p = start
    while True:
        a, b = p.prev, p.next.next
        if not _equals(a, b) and _intersects(a, p, p.next, b) and _locally_inside(a, b) and _locally_inside(b, a):
            out += (a.i, p.i, b.i)
            _remove(p)
            _remove(p.next)
            p = start = b
        p = p.next
        if p is start:
            break
    return _filter(p)


def _split_earcut(start: _Node, out: list[int], min_x, min_y, inv) -> None:
    a = start
    while True:
        b = a.next.next
        while b is not a.prev:
            if a.i != b.i and _valid_diagonal(a, b):
                c = _split(a, b)
                a = _filter(a, a.next)
                c = _filter(c, c.next)
                _earcut_linked(a, out, min_x, min_y, inv, 0)
                _earcut_linked(c, out, min_x, min_y, inv, 0)
                return
            b = b.next
        a = a.next
        if a is start:
            return


def _earcut_linked(ear: _Node | None, out: list[int], min_x, min_y, inv, rounds: int) -> None:
    if ear is None:
        return
    if not rounds and inv:
        _index_curve(ear, min_x, min_y, inv)
    stop = ear
    while ear.prev is not ear.next:
        prev, nxt = ear.prev, ear.next
        if _is_ear_hashed(ear, min_x, min_y, inv) if inv else _is_ear(ear):
            out += (prev.i, ear.i, nxt.i)
            _remove(ear)
            ear = nxt.next
            stop = nxt.next
            continue
        ear = nxt
        if ear is stop:
            if not rounds:
                _earcut_linked(_filter(ear), out, min_x, min_y, inv, 1)
            elif rounds == 1:
                ear = _cure(_filter(ear), out)
                _earcut_linked(ear, out, min_x, min_y, inv, 2)
            elif rounds == 2:
                _split_earcut(ear, out, min_x, min_y, inv)
            break


def _leftmost(start: _Node) -> _Node:
    p = left = start
    while True:
        if p.x < left.x or (p.x == left.x and p.y < left.y):
            left = p
        p = p.next
        if p is start:
            return left


def _sector_contains(m: _Node, p: _Node) -> bool:
    return _area(m.prev, m, p.prev) < 0 and _area(p.next, m, m.next) < 0


def _hole_bridge(hole: _Node, outer: _Node) -> _Node | None:
    p, hx, hy, qx, m = outer, hole.x, hole.y, -math.inf, None
    while True:
        if hy <= p.y and hy >= p.next.y and p.next.y != p.y:
            x = p.x + (hy - p.y) * (p.next.x - p.x) / (p.next.y - p.y)
            if hx >= x > qx:
                qx = x
                m = p if p.x < p.next.x else p.next
                if x == hx:
                    return m
        p = p.next
        if p is outer:
            break
    if m is None:
        return None
    stop, mx, my, tan_min = m, m.x, m.y, math.inf
    p = m
    while True:
        if hx >= p.x >= mx and hx != p.x and _point_in_triangle(hx if hy < my else qx, hy, mx, my,
                                                                 qx if hy < my else hx, hy, p.x, p.y):
            tan = abs(hy - p.y) / (hx - p.x)
            if _locally_inside(p, hole) and (tan < tan_min or (tan == tan_min and (
                    p.x > m.x or (p.x == m.x and _sector_contains(m, p))))):
                m, tan_min = p, tan
        p = p.next
        if p is stop:
            return m


def _eliminate_holes(xy: list[Point], starts: list[int], outer: _Node) -> _Node:
    queue = []
    for k, start in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(xy)
        ring = _linked(xy, start, end, False)
        if ring is None:
            continue
        if ring is ring.next:
            ring.steiner = True
        queue.append(_leftmost(ring))
    queue.sort(key=lambda q: q.x)
    for hole in queue:
        bridge = _hole_bridge(hole, outer)
        if bridge is None:
            continue
        back = _split(bridge, hole)
        _filter(back, back.next)
        outer = _filter(bridge, bridge.next)
    return outer


def earcut(xy: list[Point], hole_starts: list[int] | None = None) -> list[int]:
    """Triangles (index triples into ``xy``) of a polygon: ``xy`` holds the outline, then each hole; ``hole_starts``
    is where each hole begins."""
    hole_starts = hole_starts or []
    outer_len = hole_starts[0] if hole_starts else len(xy)
    outer = _linked(xy, 0, outer_len, True)
    out: list[int] = []
    if outer is None or outer.next is outer.prev:
        return out
    if hole_starts:
        outer = _eliminate_holes(xy, hole_starts, outer)
    min_x = min_y = inv = 0.0
    if len(xy) > 80:
        xs = [p[0] for p in xy[:outer_len]]
        ys = [p[1] for p in xy[:outer_len]]
        min_x, min_y = min(xs), min(ys)
        size = max(max(xs) - min_x, max(ys) - min_y)
        inv = 32767 / size if size else 0.0
    _earcut_linked(outer, out, min_x, min_y, inv, 0)
    return out


# --- a board region in strips -------------------------------------------------------------------------------------

def _clip(loop: Loop, x: float, keep_left: bool) -> Loop:
    """Sutherland-Hodgman against the line x = const."""
    out: Loop = []
    n = len(loop)
    if not n:
        return out

    def ok(p: Point) -> bool:
        return p[0] <= x if keep_left else p[0] >= x
    for k in range(n):
        a, b = loop[k - 1], loop[k]
        if ok(b):
            if not ok(a):
                out.append((x, a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])))
            out.append(b)
        elif ok(a):
            out.append((x, a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])))
    return _clean(out)


def _strips(region: Region, per_strip: int = STRIP_HOLES) -> list[float]:
    """x positions between holes where the region may be cut: none when it has few holes."""
    if len(region.holes) <= per_strip:
        return []
    spans = sorted((min(p[0] for p in h) - 0.05, max(p[0] for p in h) + 0.05) for h in region.holes)
    cuts, count, reach = [], 0, -math.inf
    for k, (a, b) in enumerate(spans):
        if count >= per_strip and a > reach:
            cuts.append((a + reach) / 2)
            count = 0
        count += 1
        reach = max(reach, b)
    return cuts


def triangulate(region: Region) -> tuple[list[Point], list[tuple[int, int, int]]]:
    """Points and counter-clockwise triangles that fill the region exactly (holes left open)."""
    cuts = _strips(region)
    bounds = [-math.inf, *cuts, math.inf]
    points: list[Point] = []
    triangles: list[tuple[int, int, int]] = []
    for left, right in zip(bounds, bounds[1:]):
        outer = region.outer
        if left > -math.inf:
            outer = _clip(outer, left, False)
        if right < math.inf:
            outer = _clip(outer, right, True)
        if len(outer) < 3 or abs(area(outer)) < 1e-9:
            continue
        holes = [h for h in region.holes if left < h[0][0] < right]
        xy = list(outer)
        starts = []
        for h in holes:
            starts.append(len(xy))
            xy += h
        first = len(points)
        index = earcut(xy, starts)
        points += xy
        for k in range(0, len(index) - 2, 3):
            a, b, c = index[k] + first, index[k + 1] + first, index[k + 2] + first
            (ax, ay), (bx, by), (cx, cy) = points[a], points[b], points[c]
            turn = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            if turn == 0:
                continue
            triangles.append((a, b, c) if turn > 0 else (a, c, b))
    return points, triangles


def triangles_area(points: list[Point], triangles: list[tuple[int, int, int]]) -> float:
    s = 0.0
    for a, b, c in triangles:
        (ax, ay), (bx, by), (cx, cy) = points[a], points[b], points[c]
        s += ((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) / 2
    return s
