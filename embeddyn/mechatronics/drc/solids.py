"""Convex solids for the collision rules: how deep two overlap, or how far apart they are. Millimetres.

A solid is a convex polytope (corners, faces, edges). Boxes are exact; a cylinder is a prism of 24 sides with its
corners on the circle, at most 0.9 % of the radius small. Depth is the shortest push that parts them (separating
axes), distance the true one (edge to edge, corner to face)."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np

SIDES = 24


@dataclass
class Solid:
    name: str
    points: np.ndarray                    # (n, 3)
    faces: list[list[int]]                # corner loops

    @cached_property
    def low(self) -> np.ndarray:
        return self.points.min(axis=0)

    @cached_property
    def high(self) -> np.ndarray:
        return self.points.max(axis=0)

    @cached_property
    def edges(self) -> np.ndarray:
        pairs = {tuple(sorted((a, b))) for face in self.faces for a, b in zip(face, face[1:] + face[:1])}
        return np.array(sorted(pairs))

    @cached_property
    def directions(self) -> np.ndarray:
        return _unique(self.points[self.edges[:, 1]] - self.points[self.edges[:, 0]])

    @cached_property
    def normals(self) -> np.ndarray:
        return _unique(np.array([np.cross(self.points[f[1]] - self.points[f[0]], self.points[f[2]] - self.points[f[1]]) for f in self.faces]))

    def moved(self, turn: np.ndarray, shift: np.ndarray, name: str | None = None) -> "Solid":
        return Solid(name or self.name, self.points @ turn.T + shift, self.faces)


def _unique(vectors: np.ndarray) -> np.ndarray:
    """Unit vectors, one of each parallel family."""
    length = np.linalg.norm(vectors, axis=1)
    units = vectors[length > 1e-9] / length[length > 1e-9][:, None]
    first = np.argmax(np.abs(units) > 1e-6, axis=1)
    units = units * np.sign(units[np.arange(len(units)), first])[:, None]
    return np.unique(units.round(6), axis=0)


def prism(name: str, loop: list[tuple[float, float]], low: float, high: float) -> Solid:
    """A convex outline in x, y between two heights."""
    n = len(loop)
    points = np.array([(x, y, low) for x, y in loop] + [(x, y, high) for x, y in loop], dtype=float)
    return Solid(name, points, [list(range(n))[::-1], list(range(n, 2 * n)), *([k, (k + 1) % n, n + (k + 1) % n, n + k] for k in range(n))])


def box(name: str, size: tuple[float, float, float], at: tuple[float, float, float] = (0, 0, 0)) -> Solid:
    """A box ``size`` with the middle of its underside at ``at``."""
    w, d, h = size
    x, y, z = at
    return prism(name, [(x - w / 2, y - d / 2), (x + w / 2, y - d / 2), (x + w / 2, y + d / 2), (x - w / 2, y + d / 2)], z, z + h)


def cylinder(name: str, size: tuple[float, float, float], at: tuple[float, float, float] = (0, 0, 0)) -> Solid:
    w, d, h = size
    turn = 2 * np.pi * np.arange(SIDES) / SIDES
    return prism(name, [(at[0] + w / 2 * c, at[1] + d / 2 * s) for c, s in zip(np.cos(turn), np.sin(turn))], at[2], at[2] + h)


def rotation(degrees: tuple[float, float, float] | list[float]) -> np.ndarray:
    """About x, then y, then z."""
    (cx, cy, cz), (sx, sy, sz) = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    return np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) \
        @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])


def boxes_apart(a: Solid, b: Solid) -> float:
    """The distance of the bounding boxes: never more than the solids' own."""
    return float(np.linalg.norm(np.maximum(0, np.maximum(a.low - b.high, b.low - a.high))))


def depth(a: Solid, b: Solid) -> float:
    """How deep the solids are in each other; 0 when they touch or are apart."""
    crossed = np.cross(a.directions[:, None, :], b.directions[None, :, :]).reshape(-1, 3)
    axes = np.vstack([a.normals, b.normals, *([_unique(crossed)] if (np.linalg.norm(crossed, axis=1) > 1e-6).any() else [])])
    pa, pb = a.points @ axes.T, b.points @ axes.T
    over = np.minimum(pa.max(axis=0) - pb.min(axis=0), pb.max(axis=0) - pa.min(axis=0))
    return max(0.0, float(over.min()))


def distance(a: Solid, b: Solid) -> float:
    """The clear distance of two solids, 0 when they overlap."""
    if boxes_apart(a, b) == 0 and depth(a, b) > 1e-9:
        return 0.0
    return min(_segments(a, b), _corners(a, b), _corners(b, a))


def _segments(a: Solid, b: Solid) -> float:
    p, q = a.points[a.edges[:, 0]][:, None, :], b.points[b.edges[:, 0]][None, :, :]
    u, v = a.points[a.edges[:, 1]][:, None, :] - p, b.points[b.edges[:, 1]][None, :, :] - q
    r = p - q
    uu, vv, uv = (u * u).sum(-1), (v * v).sum(-1), (u * v).sum(-1)
    ur, vr = (u * r).sum(-1), (v * r).sum(-1)
    below = uu * vv - uv * uv
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.where(below > 1e-12, np.clip((uv * vr - vv * ur) / np.where(below > 1e-12, below, 1), 0, 1), 0.0)
    t = np.clip((uv * s + vr) / vv, 0, 1)
    s = np.clip((uv * t - ur) / uu, 0, 1)                 # the best partner of the clamped t
    return float(np.sqrt((((p + s[..., None] * u) - (q + t[..., None] * v)) ** 2).sum(-1).min()))


def _corners(a: Solid, b: Solid) -> float:
    """The corners of a over the inside of b's faces."""
    best = np.inf
    for face in b.faces:
        loop = b.points[face]
        normal = np.cross(loop[1] - loop[0], loop[2] - loop[1])
        normal = normal / np.linalg.norm(normal)
        ahead = np.roll(loop, -1, axis=0) - loop
        side = np.einsum("ijk,k->ij", np.cross(ahead[None], a.points[:, None, :] - loop[None]), normal)
        over = (side >= -1e-9).all(axis=1) | (side <= 1e-9).all(axis=1)
        if over.any():
            best = min(best, float(np.abs((a.points[over] - loop[0]) @ normal).min()))
    return best
