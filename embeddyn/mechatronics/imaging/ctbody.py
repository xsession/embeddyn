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

    def spans(self, source: np.ndarray, ray: np.ndarray, size: tuple[float, ...] | None = None, more: Any = 0.0) -> tuple[np.ndarray, np.ndarray]:
        """Where rays (unit vectors [n, 3] from one point) enter and leave; twice the same number: they miss.
        ``more``: [n], so much farther along x does each of them begin."""
        size = self.size if size is None else size
        px, py, pz = (source - np.asarray(self.center)).tolist()
        px = px + more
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
    def _slab(p: Any, d: np.ndarray, a: float, low: np.ndarray, high: np.ndarray) -> None:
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

    def paths(self, source: np.ndarray, ray: np.ndarray, more: Any = 0.0) -> np.ndarray:
        """mm in each material, [n, material], for rays (unit vectors [n, 3]) from one point; ``more``: [n], mm along x that each begins farther on."""
        first, last = (float(np.min(more)), float(np.max(more))) if len(ray) else (0.0, 0.0)
        source, ray = np.asarray(source, np.float64), np.asarray(ray, np.float32)
        out = np.zeros((len(ray), len(self.materials)), np.float32)
        lows, highs, number, sign = [], [], [], []
        slopes = ray[:, 0] / np.maximum(np.hypot(ray[:, 1], ray[:, 2]), 1e-6) if len(ray) else np.zeros(1)
        down, up = min(float(slopes.min()), 0.0), max(float(slopes.max()), 0.0)
        for n, solid in enumerate(self.solids):
            far = math.hypot(solid.center[1] - source[1], solid.center[2] - source[2]) + math.hypot(*solid.size[1:])
            if solid.center[0] - solid.size[0] > source[0] + last + far * up + 1 or solid.center[0] + solid.size[0] < source[0] + first + far * down - 1:
                continue                                         # no ray comes there: a long body has many such parts
            parts = ((1, None),) if solid.kind != "shell" else ((1, None), (-1, tuple(solid.inner * s for s in solid.size)))
            for way, size in parts:
                low, high = solid.spans(source, ray, size, more)
                lows.append(low)
                highs.append(high)
                number.append(n)
                sign.append(way)
        if not lows:
            return out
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
    keys = [(part.astype(np.int64) << np.arange(len(part))[:, None]).sum(0) for part in np.array_split(hit, math.ceil(len(hit) / 62))]
    order = np.argsort(keys[0], kind="stable") if len(keys) == 1 else np.lexsort(keys)
    ends = np.flatnonzero(np.any([np.diff(key[order]) != 0 for key in keys], 0)) + 1
    return [(rays, np.flatnonzero(hit[:, rays[0]])) for rays in np.split(order, ends) if any(key[rays[0]] for key in keys)]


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


def accreditation(table: bool = True) -> Body:
    """The CT accreditation phantom (acr.py), drawn after the college's overview; where rods and patterns lie was measured in the image of a
    real one (realct.py). From the feet to the head: materials, low contrast, nothing, bar patterns. Its wires and beads are left out.
    ``table``: the narrow holder at the end of the table, as for a head: a wide table would be cut off by a small detector, and then no number is right."""
    at = lambda far, angle: (far * math.cos(math.radians(angle)), far * math.sin(math.radians(angle)))         # noqa: E731
    solids = [Solid("box", (0, 0, -109), (900, 70, 7), "carbon"), Solid("box", (0, 0, -109), (900, 68.5, 5.5), "foam")] if table else []
    solids.append(Solid("cylinder", (0, 0, 0), (80, 100, 100), "water"))
    solids += [Solid("cylinder", (-60, *at(62.5, a)), (20, 12.5, 12.5), m) for m, a in (("polyethylene", 45), ("bone rod", 135), ("air", 225), ("plastic", 315))]
    solids += [Solid("cylinder", (-20, 0, 0), (20, 91, 91), "water 90"), Solid("cylinder", (-20, *at(62.5, 90)), (20, 12.5, 12.5), "water 96")]
    for middle, wide in ((29, 6), (-44, 5), (-108, 4), (-166, 3), (-219, 2)):                   # four rods of each width, as far apart as they are wide
        for k in range(4):
            solids.append(Solid("cylinder", (-20, *at(62.5, middle + math.degrees(2 * wide / 62.5) * (k - 1.5))), (20, wide / 2, wide / 2), "water 96"))
    for n, pairs in enumerate((4, 5, 6, 7, 8, 9, 10, 12)):       # the first bar of each pattern begins at its edge
        y, z = at(70.7, 45 - 45 * n)
        count, bar = math.ceil(15 * pairs / 10 - 0.25), 5 / pairs
        for k in range(count):
            along = (k - (count - 1) / 2) * 2 * bar
            solids.append(Solid("box", (59, y + along * math.cos(math.radians(135)), z + along * math.sin(math.radians(135))), (19, bar / 2, 7.5), "aluminium", turn=135))
    return Body("accreditation", tuple(solids), "the CT accreditation phantom of the American College of Radiology, 20 cm across and 16 cm long")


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


def suitcase() -> Body:
    """Baggage on a belt: a case with a bottle, a laptop, shoes, a knife of steel and a bar of aluminium."""
    return Body("suitcase", (
        Solid("box", (0, 0, 0), (260, 180, 95), "plastic"), Solid("box", (0, 0, 0), (257, 177, 92), "foam"),
        Solid("cylinder", (-150, -90, -30), (95, 34, 34), "plastic"), Solid("cylinder", (-150, -90, -30), (93, 32.5, 32.5), "water"),
        Solid("box", (70, 60, 40), (120, 85, 9), "aluminium"), Solid("box", (70, 60, 40), (118, 83, 7.5), "plastic"), Solid("box", (70, 110, 40), (100, 24, 5), "copper"), Solid("box", (70, 110, 40), (99, 23, 4.6), "plastic"),
        Solid("ellipsoid", (-110, 80, -40), (115, 42, 26), "polyethylene"), Solid("ellipsoid", (-110, 80, -34), (105, 34, 20), "foam"),
        Solid("box", (60, -110, 0), (75, 13, 1.2), "steel"), Solid("box", (170, -110, 0), (40, 11, 9), "plastic"),
        Solid("box", (110, -40, -50), (60, 15, 15), "aluminium"), Solid("cylinder", (190, 20, -40), (30, 26, 26), "glass"), Solid("cylinder", (190, 20, -40), (28, 23, 23), "water")),
        "a case with a bottle, a laptop, shoes, a knife, a bar of aluminium and a jar")


def food() -> Body:
    """Packs of minced meat on a belt. In the second one are what should not be there: a steel pin, glass, a splinter of bone, a stone of plastic."""
    packs = [Solid(kind, (x, 0, 0), size, stuff) for x in (-130.0, 130.0) for kind, size, stuff in (("box", (95, 65, 22), "plastic"), ("box", (94, 64, 21), "tissue"))]
    return Body("food", (*packs, Solid("cylinder", (100, -30, 0), (6, 0.5, 0.5), "steel"), Solid("ellipsoid", (160, -25, 0), (3, 3, 2.5), "glass"), Solid("ellipsoid", (105, 30, 0), (8, 2, 1.5), "bone"), Solid("ellipsoid", (165, 30, 0), (5, 5, 4), "ptfe")),
                "two packs of meat; in the second a steel pin of 1 mm, glass of 6 mm, bone and a piece of plastic")


KINDS = {"suitcase": suitcase, "food": food, "water": water, "wire": wire, "rods": rods, "chest": chest, "inserts": inserts, "capsules": capsules, "barrel": barrel, "accreditation": accreditation}


def make(name: str, **settings: Any) -> Body:
    if name not in KINDS:
        raise ValueError(f"no body {name!r}: {', '.join(KINDS)}")
    return KINDS[name](**settings)


__all__ = ["Body", "Solid", "KINDS", "make", "ENERGIES"]
