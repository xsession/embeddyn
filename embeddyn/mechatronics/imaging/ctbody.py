"""What lies in the CT, as shapes, and how long a ray runs in each material: exact, so that no grid of the data can match one of the image.

The frame is that of phantoms.py (x to the head, z up, mm; a later shape replaces the earlier ones), the materials are those of xray.py.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np

from .xray import ENERGIES, MATERIALS, attenuation

BIG = 1e6
CAPSULES = ((-20.0, 60.0, 10.0), (0.0, -50.0, 45.0), (20.0, -10.0, -55.0))
INSERTS = {m: (60 * math.cos(math.radians(72 * n)), 60 * math.sin(math.radians(72 * n))) for n, m in enumerate(("fat", "lung", "tissue", "marrow", "bone"))}


@dataclass(frozen=True)
class Solid:
    kind: str                                                    # ellipsoid | cylinder (along x) | box | shell
    center: tuple[float, float, float]
    size: tuple[float, float, float]                             # half axes
    material: str
    inner: float = 0.0                                           # shell: its hollow, as a part of the size
    turn: float = 0.0                                            # degrees about x

    def spans(self, source: np.ndarray, ray: np.ndarray, size: tuple[float, ...] | None = None) -> tuple[np.ndarray, np.ndarray]:
        """Where rays (unit vectors [n, 3] from one point) enter and leave; twice the same number: they miss."""
        size = self.size if size is None else size
        px, py, pz = (source - np.asarray(self.center)).tolist()
        dx, dy, dz = ray[:, 0], ray[:, 1], ray[:, 2]
        if self.turn:
            c, s = math.cos(math.radians(self.turn)), math.sin(math.radians(self.turn))
            py, pz, dy, dz = c * py + s * pz, -s * py + c * pz, c * dy + s * dz, c * dz - s * dy
        if self.kind == "box":
            low, high = np.full(len(ray), -BIG, ray.dtype), np.full(len(ray), BIG, ray.dtype)
            for p, d, a in ((px, dx, size[0]), (py, dy, size[1]), (pz, dz, size[2])):
                self._slab(p, d, a, low, high)
            return low, np.maximum(low, high)
        qy, qz, ey, ez = py / size[1], pz / size[2], dy / size[1], dz / size[2]
        a, b, c0 = ey * ey + ez * ez, ey * qy + ez * qz, qy * qy + qz * qz - 1
        if self.kind != "cylinder":
            qx, ex = px / size[0], dx / size[0]
            a, b, c0 = a + ex * ex, b + ex * qx, c0 + qx * qx
        inside = b * b - a * c0
        half = np.sqrt(np.maximum(inside, 0)) / a
        low, high = -b / a - half, -b / a + half
        if self.kind == "cylinder":
            self._slab(px, dx, size[0], low, high)
        return low, np.where(inside > 0, np.maximum(low, high), low)

    @staticmethod
    def _slab(p: float, d: np.ndarray, a: float, low: np.ndarray, high: np.ndarray) -> None:
        d = np.where(np.abs(d) < 1e-9, 1e-9, d)
        one, two = (-a - p) / d, (a - p) / d
        np.maximum(low, np.minimum(one, two), out=low)
        np.minimum(high, np.maximum(one, two), out=high)

    def inside(self, x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        dx, dy, dz = x - self.center[0], y - self.center[1], z - self.center[2]
        if self.turn:
            c, s = math.cos(math.radians(self.turn)), math.sin(math.radians(self.turn))
            dy, dz = c * dy + s * dz, c * dz - s * dy
        a, b, c0 = self.size
        if self.kind == "box":
            return (np.abs(dx) <= a) & (np.abs(dy) <= b) & (np.abs(dz) <= c0)
        if self.kind == "cylinder":
            return (np.abs(dx) <= a) & ((dy / b) ** 2 + (dz / c0) ** 2 <= 1)
        r = (dx / a) ** 2 + (dy / b) ** 2 + (dz / c0) ** 2
        return (r <= 1) & (r > self.inner ** 2) if self.kind == "shell" else r <= 1


@dataclass(frozen=True)
class Body:
    name: str
    solids: tuple[Solid, ...]
    about: str = ""

    @cached_property
    def materials(self) -> tuple[str, ...]:
        found = tuple(dict.fromkeys(s.material for s in self.solids))
        unknown = [m for m in found if m not in MATERIALS]
        if unknown:
            raise ValueError(f"no material {unknown[0]!r}: {', '.join(MATERIALS)}")
        return found

    @cached_property
    def attenuation(self) -> np.ndarray:
        """1/mm, [material, energy]"""
        return np.stack([attenuation(m) for m in self.materials]).astype(np.float32)

    def paths(self, source: np.ndarray, ray: np.ndarray) -> np.ndarray:
        """mm in each material, [n, material], for rays (unit vectors [n, 3]) from one point."""
        source, ray = np.asarray(source, np.float64), np.asarray(ray, np.float32)
        out = np.zeros((len(ray), len(self.materials)), np.float32)
        lows, highs, number, sign = [], [], [], []
        for n, solid in enumerate(self.solids):
            parts = ((1, None),) if solid.kind != "shell" else ((1, None), (-1, tuple(solid.inner * s for s in solid.size)))
            for way, size in parts:
                low, high = solid.spans(source, ray, size)
                lows.append(low)
                highs.append(high)
                number.append(n)
                sign.append(way)
        low, high = np.stack(lows).astype(np.float32), np.stack(highs).astype(np.float32)          # [span, ray]
        for rays, spans in _alike(high > low):
            self._add(out, rays, low[np.ix_(spans, rays)], high[np.ix_(spans, rays)], [number[k] for k in spans], [sign[k] for k in spans])
        return out

    def _add(self, out: np.ndarray, rays: np.ndarray, low: np.ndarray, high: np.ndarray, number: list[int], sign: list[int]) -> None:
        cuts = np.sort(np.concatenate([low, high]), axis=0)
        long, middle = np.diff(cuts, axis=0), (cuts[1:] + cuts[:-1]) / 2
        what = np.full(middle.shape, -1, np.int8)
        k = 0
        while k < len(number):
            here = (middle > low[k]) & (middle < high[k])
            if k + 1 < len(number) and sign[k + 1] < 0:            # a shell: not in its hollow
                here &= ~((middle > low[k + 1]) & (middle < high[k + 1]))
                k += 1
            elif sign[k] < 0:                                    # the ray meets only the hollow: it cannot without meeting the shell
                k += 1
                continue
            what[here] = self.materials.index(self.solids[number[k]].material)
            k += 1
        for m in range(len(self.materials)):
            out[rays, m] = np.where(what == m, long, 0).sum(0)

    def hounsfield(self, x: np.ndarray, y: np.ndarray, z: np.ndarray, kev: float = 70.0) -> np.ndarray:
        """What a perfect CT with rays of one energy would show, for comparison only."""
        out = np.full(np.broadcast(x, y, z).shape, -1000.0, np.float32)
        water = float(attenuation("water", kev))
        for solid in self.solids:
            out[solid.inside(x, y, z)] = 1000 * (float(attenuation(solid.material, kev)) / water - 1)
        return out


def _alike(hit: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """Rays that meet the same spans, together: (rays, spans)."""
    if len(hit) > 62:
        raise ValueError("a body has at most 62 shapes")
    key = (hit.astype(np.int64) << np.arange(len(hit))[:, None]).sum(0)
    order = np.argsort(key, kind="stable")
    ends = np.flatnonzero(np.diff(key[order])) + 1
    return [(rays, np.flatnonzero(hit[:, rays[0]])) for rays in np.split(order, ends) if key[rays[0]]]


def water(radius: float = 100.0) -> Body:
    """The water test of every CT: a thin plastic tub, 20 cm of water."""
    return Body("water", (Solid("cylinder", (0, 0, 0), (150, radius + 5, radius + 5), "plastic"), Solid("cylinder", (0, 0, 0), (145, radius, radius), "water")), "a tub with 20 cm of water")


def wire(y: float = 20.0, z: float = 10.0, radius: float = 0.1) -> Body:
    return Body("wire", (Solid("cylinder", (0, y, z), (150, radius, radius), "titanium"),), "a thin wire along the scanner's axis, in air")


def rods(radius: float = 100.0) -> Body:
    """The class of the usual quality phantom: known materials in water, a row of ever thinner rods, a ball for the slice thickness."""
    things = [("polyethylene", 0), ("plastic", 60), ("ptfe", 120), ("lung", 180), ("marrow", 240), ("bone", 300)]
    solids = [Solid("cylinder", (0, 0, 0), (150, radius + 5, radius + 5), "plastic"), Solid("cylinder", (0, 0, 0), (145, radius, radius), "water")]
    solids += [Solid("cylinder", (0, 60 * math.cos(math.radians(a)), 60 * math.sin(math.radians(a))), (140, 12, 12), m) for m, a in things]
    solids += [Solid("cylinder", (0, -24 + 6 * n, 0), (140, r, r), "aluminium") for n, r in enumerate((2.0, 1.5, 1.0, 0.75, 0.5, 0.35, 0.25))]
    solids.append(Solid("ellipsoid", (0, 0, -30), (3, 3, 3), "aluminium"))
    return Body("rods", tuple(solids), "a tub of water with rods of six materials, thin aluminium rods and a ball")


def inserts(radius: float = 100.0) -> Body:
    """The class of the electron density phantoms: water with rods like tissues, to learn what a CT number means for photons of another energy."""
    solids = [Solid("cylinder", (0, 0, 0), (150, radius + 5, radius + 5), "plastic"), Solid("cylinder", (0, 0, 0), (145, radius, radius), "water")]
    solids += [Solid("cylinder", (0, *at), (140, 14, 14), m) for m, at in INSERTS.items()]
    return Body("inserts", tuple(solids), "a tub of water with rods like fat, lung, muscle, marrow and bone")


def capsules() -> Body:
    """Three small titanium balls in air, for the alignment of two scanners; each holds some Tc-99m (hybrid.py)."""
    return Body("capsules", tuple(Solid("ellipsoid", (x, y, z), (2, 2, 2), "titanium") for x, y, z in CAPSULES), "three titanium capsules of 4 mm in air")


def barrel() -> Body:
    """The even phantom of a gamma camera: 21 cm of water in plastic, on the tabletop."""
    return Body("barrel", (Solid("box", (0, 0, -132), (900, 215, 18), "carbon"), Solid("box", (0, 0, -132), (900, 213, 16), "foam"),
                           Solid("cylinder", (0, 0, 0), (96, 108, 108), "plastic"), Solid("cylinder", (0, 0, 0), (93, 105, 105), "water")), "a 21 cm cylinder of water on the tabletop")


def chest() -> Body:
    """The drawn patient of phantoms.torso as a CT sees it: the same lungs, heart, liver and spleen, and more: fat, ribs, spine, aorta,
    windpipe, a nodule of 8 mm in the left lung, and the tabletop with its carbon skin. The arms are up, out of the
    field, as in every CT of the chest. A drawing, not a person."""
    s = [
        Solid("box", (0, 0, -132), (900, 215, 18), "carbon"), Solid("box", (0, 0, -132), (900, 213, 16), "foam"),
        Solid("ellipsoid", (0, 0, 0), (450, 170, 110), "fat"), Solid("ellipsoid", (0, 0, 0), (440, 158, 98), "tissue"),
        Solid("ellipsoid", (90, 78, 8), (115, 58, 72), "lung"), Solid("ellipsoid", (90, -78, 8), (115, 58, 72), "lung"),
        Solid("ellipsoid", (-75, 62, 14), (62, 82, 62), "tissue"),                                     # liver
        Solid("ellipsoid", (-88, -88, -30), (42, 26, 30), "tissue"),                                   # spleen
        Solid("ellipsoid", (55, -42, 26), (46, 38, 38), "tissue"), Solid("ellipsoid", (55, -42, 26), (33, 27, 27), "blood"),
        Solid("cylinder", (40, -26, -44), (300, 12, 12), "blood"),                                     # aorta
        Solid("cylinder", (160, 0, -8), (60, 9, 9), "air"),                                            # windpipe
        Solid("ellipsoid", (62, -112, 6), (4, 4, 4), "tissue"),                                        # the nodule
        Solid("cylinder", (0, 0, -72), (300, 17, 17), "bone"), Solid("cylinder", (0, 0, -72), (300, 13, 13), "marrow"),
        Solid("cylinder", (0, 0, -92), (300, 3, 9), "bone"),                                           # behind the spine
        Solid("box", (40, 0, 90), (100, 17, 5), "bone"),                                               # breastbone
    ]
    for side in (1, -1):                                         # ribs, cut across
        for a in (20, 65, 118, 160, 205, 335):
            y, z = 148 * math.cos(math.radians(a)), 88 * math.sin(math.radians(a))
            if y > 24:
                s.append(Solid("cylinder", (0, side * y, z), (300, 4, 8), "bone", turn=side * a * 0.9))
    for x, y, z, r in ((70, 70, 20, 3.0), (60, 85, -10, 2.0), (75, 60, -25, 2.5), (50, 95, 25, 1.5), (80, -90, -25, 2.5), (65, -95, 30, 1.5)):
        s.append(Solid("ellipsoid", (x, y, z), (40, r, r), "blood"))                                  # vessels in the lungs
    return Body("chest", tuple(s), "a drawn chest on the tabletop, with a nodule of 8 mm in the left lung")


KINDS = {"water": water, "wire": wire, "rods": rods, "chest": chest, "inserts": inserts, "capsules": capsules, "barrel": barrel}


def make(name: str, **settings: Any) -> Body:
    if name not in KINDS:
        raise ValueError(f"no body {name!r}: {', '.join(KINDS)}")
    return KINDS[name](**settings)


__all__ = ["Body", "Solid", "KINDS", "make", "ENERGIES"]
