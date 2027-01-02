"""Closed bodies of triangles, made from sections: an outline that may change from height to height, minus openings that stay upright, minus convex cuts from any side.

Nothing else than NumPy and shapely is needed. ``closed`` tells whether every edge has exactly two sides, which a slicer and STEP want."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import shapely
from shapely.geometry import Polygon

from .teeth import circle

GRID = 1e-5                                                  # mm: points closer than this are one


def _clean(points: np.ndarray) -> np.ndarray:
    points = np.round(np.asarray(points, dtype=float) / GRID) * GRID
    return points[np.hypot(*(points - np.roll(points, 1, axis=0)).T) > GRID / 2]


def turned(points: np.ndarray, angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return points @ np.array([[c, s], [-s, c]])


def flat(shape: Any) -> np.ndarray:
    """A flat shape as triangles (n, 3, 2), to the left."""
    made = []
    for part in shapely.get_parts(shape):
        if part.geom_type != "Polygon" or part.area < 1e-7:
            continue
        for t in shapely.get_parts(shapely.constrained_delaunay_triangles(part)):
            r = np.array(t.exterior.coords)[:3]
            made.append(r if (r[1, 0] - r[0, 0]) * (r[2, 1] - r[0, 1]) > (r[1, 1] - r[0, 1]) * (r[2, 0] - r[0, 0]) else r[::-1])
    return np.array(made).reshape(-1, 3, 2)


def level(shape: Any, z: float, up: bool) -> np.ndarray:
    rows = flat(shape)
    rows = rows if up else rows[:, ::-1]
    return np.dstack([rows, np.full(rows.shape[:2], z)])


def wall(a: np.ndarray, za: Any, b: np.ndarray, zb: Any) -> np.ndarray:
    """Between two rings with as many points, seen from outside when the rings go to the left."""
    p, q = (np.c_[r, np.broadcast_to(z, len(r))] for r, z in ((a, za), (b, zb)))
    p2, q2 = np.roll(p, -1, axis=0), np.roll(q, -1, axis=0)
    return np.concatenate([np.stack([p, p2, q2], 1), np.stack([p, q2, q], 1)])


def rings(shape: Any) -> list[np.ndarray]:
    """The edges of a flat shape, each with the material of the shape on its left."""
    made = []
    for part in shapely.get_parts(shape):
        if part.geom_type == "Polygon" and part.area > 1e-7:
            part = shapely.geometry.polygon.orient(part)
            made += [np.array(r.coords)[:-1] for r in (part.exterior, *part.interiors)]
    return made


def grown(ring: np.ndarray, by: float) -> np.ndarray:
    """A ring (to the left) moved outwards by a distance, corner for corner."""
    after = np.roll(ring, -1, axis=0) - ring
    after /= np.linalg.norm(after, axis=1)[:, None]
    before = np.roll(after, 1, axis=0)
    out = np.c_[after[:, 1] + before[:, 1], -after[:, 0] - before[:, 0]]
    out /= np.maximum((np.c_[after[:, 1], -after[:, 0]] * out).sum(1), 0.2)[:, None]
    return ring + by * out


class Body:
    """Slabs of an outline between two heights (the outline may turn or change its size on the way) and openings through them."""

    def __init__(self) -> None:
        self.slabs: list[tuple[float, float, np.ndarray, np.ndarray, bool]] = []
        self.holes: list[tuple[float, float, Any]] = []
        self.keeps: list[tuple[float, float, Any]] = []
        self.chamfers: list[tuple[float, float, bool, np.ndarray, Any]] = []
        self.cuts: list[np.ndarray] = []
        self.more: list[np.ndarray] = []
        self.notes: list[str] = []

    def slab(self, z0: float, z1: float, low: np.ndarray, high: np.ndarray | None = None, walls: bool = True) -> None:
        """``high``: the outline at the top, point for point that of the bottom. Slabs follow each other upwards."""
        if z1 - z0 > GRID:
            low = np.round(np.asarray(low, float) / GRID) * GRID
            self.slabs.append((z0, z1, low, low if high is None else np.round(np.asarray(high, float) / GRID) * GRID, walls))

    def turned(self, z0: float, z1: float, outline: np.ndarray, angle0: float, angle1: float) -> None:
        """An outline that turns evenly on its way up."""
        far = float(np.hypot(*outline.T).max())
        n = max(1, math.ceil(abs(angle1 - angle0) / (2 * math.acos(1 - min(0.5, 0.02 / far)))))
        for k in range(n):
            self.slab(*(z0 + (z1 - z0) * q / n for q in (k, k + 1)), *(turned(outline, angle0 + (angle1 - angle0) * q / n) for q in (k, k + 1)))

    def hole(self, z0: float, z1: float, shape: Any) -> None:
        self.holes.append((z0, z1, shape))

    def keep(self, z0: float, z1: float, shape: Any) -> None:
        """What openings made before leave standing."""
        self.keeps.append((z0, z1, shape))

    def chamfer(self, z: float, size: float, down: bool, bore: Any) -> None:
        """A bevelled edge of the opening ``bore`` where it comes out at the height z; ``down``: it widens towards below."""
        for ring in rings(bore)[:1]:
            steps = (z, z + size) if down else (z - size, z)
            wide = Polygon(grown(ring, size))
            if wide.is_valid and wide.buffer(GRID).contains(bore):
                self.chamfers.append((*steps, down, ring, bore))

    def _open(self, z: float) -> Any:
        shapes = [s for a, b, s in self.holes if a < z < b]
        opened = shapely.union_all(shapes, grid_size=GRID) if shapes else Polygon()
        kept = [s for a, b, s in self.keeps if a < z < b]
        return shapely.difference(opened, shapely.union_all(kept), grid_size=GRID) if kept else opened

    def triangles(self) -> np.ndarray:
        if not self.slabs:
            raise ValueError("this body has no height")
        marks = {round(v, 6) for s in self.slabs for v in s[:2]} | {round(v, 6) for h in (*self.holes, *self.keeps, *self.chamfers) for v in h[:2]}
        low, high = self.slabs[0][0], self.slabs[-1][1]
        marks = sorted(v for v in marks if low - GRID <= v <= high + GRID)
        marks = [marks[0], *(b for a, b in zip(marks, marks[1:]) if b - a > 2 * GRID)]
        made, sections = list(self.more), []
        held: dict[int, Any] = {}
        for z0, z1 in zip(marks, marks[1:]):
            mid = (z0 + z1) / 2
            s0, s1, a, b, walls = next(s for s in self.slabs if s[0] - GRID <= mid <= s[1] + GRID)
            ring0, ring1 = (a if abs(t) < 1e-9 else b if abs(t - 1) < 1e-9 else a + (b - a) * t for t in ((z0 - s0) / (s1 - s0), (z1 - s0) / (s1 - s0)))
            key = hash(tuple(k for k, h in enumerate((*self.holes, *self.keeps)) if h[0] < mid < h[1]))
            opened = held.setdefault(key, self._open(mid))
            bottom = top = opened
            cones = [c for c in self.chamfers if c[0] - GRID <= mid <= c[1] + GRID]
            if cones:                                       # these openings get wider: they are taken out of the upright ones
                rest = shapely.difference(opened, shapely.union_all([c[4].buffer(1e-3, join_style="mitre") for c in cones]), grid_size=GRID)
                wide = [tuple(np.round(grown(c[3], v) / GRID) * GRID for v in ((c[1] - z0, c[1] - z1) if c[2] else (z0 - c[0], z1 - c[0]))) for c in cones]
                pairs = [*((r, r) for r in rings(rest)), *wide]
                bottom, top = (shapely.union_all([rest, *(Polygon(w[k]) for w in wide)], grid_size=GRID) for k in (0, 1))
            else:
                pairs = [(r, r) for r in rings(opened)]
            if walls:
                made.append(wall(ring0, z0, ring1, z1))
            made += [wall(p, z0, q, z1)[:, ::-1] for p, q in pairs]
            sections.append((z0, z1, ring0, bottom, ring1, top))
        nothing = np.zeros((0, 2))
        for below, above in zip([None, *sections], [*sections, None]):
            z = below[1] if below else above[0]
            (ra, ua), (rb, ub) = (below[4:6] if below else (nothing, Polygon())), (above[2:4] if above else (nothing, Polygon()))
            if len(ra) == len(rb) and np.array_equal(ra, rb):
                if ua is ub or shapely.equals_identical(ua, ub):
                    continue
                outer = Polygon(ra)
                up, down = shapely.intersection(shapely.difference(ub, ua, grid_size=GRID), outer, grid_size=GRID), shapely.intersection(shapely.difference(ua, ub, grid_size=GRID), outer, grid_size=GRID)
            else:
                one, two = (shapely.difference(Polygon(r), u, grid_size=GRID) if len(r) else Polygon() for r, u in ((ra, ua), (rb, ub)))
                up, down = shapely.difference(one, two, grid_size=GRID), shapely.difference(two, one, grid_size=GRID)
            made += [level(up, z, True), level(down, z, False)]
        body = np.concatenate([m for m in made if len(m)])
        body = sealed(body)
        for cutter in self.cuts:
            body = sealed(without(body, cutter))
        return body


def prism(points: np.ndarray, frame: np.ndarray, at: Any, length: float, wider: float = 1.0) -> np.ndarray:
    """A convex cutter as planes (n, 4), n · p < d inside: the ring ``points`` in the first two axes of ``frame`` (rows), along the third for ``length``.
    ``wider``: the size of its far end, for a cone."""
    at, far = np.asarray(at, float), [np.c_[points * k, np.full(len(points), z)] @ frame for k, z in ((1.0, 0.0), (wider, length))]
    a, b = (q + at for q in far)
    planes = [np.r_[-frame[2], -frame[2] @ at], np.r_[frame[2], frame[2] @ at + length]]
    for p, q, r in zip(a, np.roll(a, -1, axis=0), b):
        n = np.cross(q - p, r - p)
        n /= np.linalg.norm(n)
        planes.append(np.r_[n, n @ p])
    return np.array(planes)


def frame_along(way: Any) -> np.ndarray:
    """Three axes at right angles (rows), the third along ``way``, the second as much upwards as it can."""
    w = np.asarray(way, float) / np.linalg.norm(way)
    u = np.cross([0, 0, 1.0] if abs(w[2]) < 0.9 else [0, 1.0, 0], w)
    u /= np.linalg.norm(u)
    return np.array([u, np.cross(w, u), w])


def hull(points: np.ndarray, planes: np.ndarray) -> list[np.ndarray]:
    """The faces of a convex cutter as polygons, one for each plane."""
    made = []
    for k, (n, d) in enumerate(zip(planes[:, :3], planes[:, 3])):
        frame = frame_along(n)
        size = 1e4
        face = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * size @ frame[:2] + n * d
        for j, (m, e) in enumerate(zip(planes[:, :3], planes[:, 3])):
            if j != k and len(face):
                face = _half(face, m, e)
        made.append(face)
    return made


def _half(face: np.ndarray, n: np.ndarray, d: float) -> np.ndarray:
    """A polygon in space, what of it lies at n · p < d."""
    far = face @ n - d
    out = []
    for p, q, a, b in zip(face, np.roll(face, -1, axis=0), far, np.roll(far, -1)):
        if a <= 0:
            out.append(p)
        if (a < 0) != (b < 0) and abs(a - b) > 1e-15 and a != 0 and b != 0:
            out.append(p + (q - p) * a / (a - b))
    return np.array(out).reshape(-1, 3)


def without(body: np.ndarray, planes: np.ndarray) -> np.ndarray:
    """A closed body less a convex cutter."""
    faces = hull(body, planes)
    corners = np.concatenate([f for f in faces if len(f)])
    low, high = corners.min(0) - 1e-3, corners.max(0) + 1e-3
    near = ((body.max(1) >= low) & (body.min(1) <= high)).all(1)
    beyond = (np.einsum("tcx,px->tcp", body[near], planes[:, :3]) - planes[:, 3] >= -1e-9).all(1).any(1)          # all three corners behind one plane
    kept, work = [body[~near], body[near][beyond]], body[near][~beyond]
    if not len(work):
        return body
    pieces, inner = [], []
    for t in work:
        rest, outside = t, []
        for n, d in zip(planes[:, :3], planes[:, 3]):
            out = _half(rest, -n, -d)
            if len(out) >= 3:
                outside.append(out)
            rest = _half(rest, n, d)
            if len(rest) < 3:
                break
        if len(rest) < 3:                                       # only touched: as it was
            pieces.append(t[None])
        else:
            inner.append(rest)
            pieces += [np.stack([np.broadcast_to(o[0], (len(o) - 2, 3)), o[1:-1], o[2:]], 1) for o in outside]
    # the cutter's faces, as far as they lie in the body: what its planes cut of it, by the even-odd rule
    for (n, d), face in zip(((p[:3], p[3]) for p in planes), faces):
        if len(face) < 3:
            continue
        frame = frame_along(n)
        here = section(body, n, d, frame)
        if here is None:
            continue
        cap = shapely.intersection(here, Polygon(face @ frame[:2].T).buffer(0))
        rows = flat(cap)
        if len(rows):
            pieces.append((rows @ frame[:2] + n * d)[:, ::-1])
    return np.concatenate([*kept, *pieces])


def section(body: np.ndarray, n: np.ndarray, d: float, frame: np.ndarray) -> Any:
    """What the plane n · p = d cuts of a closed body, in the first two axes of ``frame``; None: nothing."""
    far = body @ n - d
    far = np.where(np.abs(far) < 1e-7, 1e-7, far)                   # no corner lies in the plane itself
    up = far > 0
    some = up.any(1) & ~up.all(1)
    if not some.any():
        return None
    rows, far, up = body[some], far[some], up[some]
    lone = np.argmax(up == (up.sum(1) == 1)[:, None], axis=1)
    k = np.arange(len(rows))
    a, fa = rows[k, lone], far[k, lone]
    ends = []
    for q in (1, 2):
        b, fb = rows[k, (lone + q) % 3], far[k, (lone + q) % 3]
        ends.append((a + (b - a) * (fa / (fa - fb))[:, None]) @ frame[:2].T)
    edges = np.round(np.stack(ends, 1) / GRID) * GRID
    edges = edges[np.abs(edges[:, 0] - edges[:, 1]).max(1) > 0]
    if not len(edges):
        return None
    lines = shapely.union_all(shapely.linestrings(edges), grid_size=GRID)
    found = []
    for face in shapely.get_parts(shapely.polygonize(shapely.get_parts(lines))):
        p = np.array(face.representative_point().coords[0]) + [0, 1.37e-7]
        hit = edges[(edges[:, 0, 1] > p[1]) != (edges[:, 1, 1] > p[1])]
        x = hit[:, 0, 0] + (p[1] - hit[:, 0, 1]) * (hit[:, 1, 0] - hit[:, 0, 0]) / (hit[:, 1, 1] - hit[:, 0, 1])
        if (x > p[0]).sum() % 2:
            found.append(face)
    return shapely.union_all(found) if found else None


def welded(body: np.ndarray, near: float = 4 * GRID) -> tuple[np.ndarray, np.ndarray]:
    """(points, faces): corners within ``near`` of each other are one; triangles without a surface are gone."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    points, back = np.unique(np.round(body.reshape(-1, 3), 7), axis=0, return_inverse=True)
    pairs = cKDTree(points).query_pairs(near, output_type="ndarray")
    if len(pairs):
        _, group = connected_components(coo_matrix((np.ones(len(pairs)), pairs.T), shape=(len(points),) * 2), directed=False)
        _, first = np.unique(group, return_index=True)
        points, back = points[first], group[back.ravel()]
    faces = back.reshape(-1, 3)
    return points, faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]


def loose(faces: np.ndarray, count: int) -> np.ndarray:
    """The edges (from, to, triangle) that have no partner the other way."""
    edges = np.concatenate([np.c_[faces[:, k], faces[:, (k + 1) % 3], np.arange(len(faces))] for k in range(3)])
    there, back = edges[:, 0] * count + edges[:, 1], edges[:, 1] * count + edges[:, 0]
    keys, number = np.unique(there, return_counts=True)
    _, others = np.unique(back, return_counts=True)
    values = dict(zip(keys.tolist(), number.tolist()))
    lone = np.array([values.get(b, 0) != values[t] for t, b in zip(there.tolist(), back.tolist())], dtype=bool)
    return edges[lone]


def sealed(body: np.ndarray) -> np.ndarray:
    """Splits triangles whose edge has a corner of a neighbour on it, so that edge meets edge."""
    from scipy.spatial import cKDTree
    points, faces = welded(body)
    for _ in range(12):
        open_ = loose(faces, len(points))
        if not len(open_):
            break
        ends = np.unique(open_[:, :2])
        tree = cKDTree(points[ends])
        splits: dict[int, list[tuple[int, int, int]]] = {}
        for a, b, t in open_.tolist():
            if t in splits:
                continue
            p, q = points[a], points[b]
            long = float(np.linalg.norm(q - p))
            near = ends[tree.query_ball_point((p + q) / 2, long / 2 + GRID)]
            along = (points[near] - p) @ (q - p) / long
            off = np.linalg.norm(points[near] - p - np.outer(along / long, q - p), axis=1)
            on = (off < 6 * GRID) & (along > 2 * GRID) & (along < long - 2 * GRID) & (near != a) & (near != b)
            if not on.any():
                continue
            c = next(v for v in faces[t].tolist() if v not in (a, b))
            chain = [a, *near[on][np.argsort(along[on])].tolist(), b]
            splits[t] = [(u, v, c) for u, v in zip(chain, chain[1:]) if c not in (u, v)]
        if not splits:
            break
        gone = np.ones(len(faces), dtype=bool)
        gone[list(splits)] = False
        faces = np.concatenate([faces[gone], np.array([r for rows in splits.values() for r in rows]).reshape(-1, 3)])
        faces = _unfolded(faces)
    return points[faces]


def _unfolded(faces: np.ndarray) -> np.ndarray:
    """Without pairs of triangles that lie back to back."""
    key = np.sort(faces, axis=1)
    _, back, count = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    if count.max() == 1:
        return faces
    odd = (np.roll(faces, -1, axis=1) == key).all(1) | (faces == key).all(1) | (np.roll(faces, -2, axis=1) == key).all(1)
    drop = np.zeros(len(faces), dtype=bool)
    for g in np.flatnonzero(count > 1):
        rows = np.flatnonzero(back.ravel() == g)
        one, two = rows[odd[rows]], rows[~odd[rows]]
        k = min(len(one), len(two))
        drop[one[:k]] = drop[two[:k]] = True
    return faces[~drop]


def closed(body: np.ndarray) -> bool:
    points, faces = welded(body)
    return len(loose(faces, len(points))) == 0


def volume(body: np.ndarray) -> float:
    return float(np.einsum("ij,ij->i", body[:, 0], np.cross(body[:, 1], body[:, 2])).sum() / 6)


__all__ = ["Body", "circle", "closed", "flat", "frame_along", "grown", "prism", "rings", "sealed", "section", "turned", "volume", "wall", "welded", "without"]
