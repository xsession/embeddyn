"""What lies on the table: shapes with a tissue and an activity, given as formulas, so that no patient data is needed.

Lengths in mm; x along the patient (to the head), y to the right hand, z up (the patient lies on the back); the scanner's axis is the origin. Activity in Bq/ml.
A later shape replaces the earlier ones where they overlap. A point is a source without a size and has its activity in Bq.

Attenuation is for 140 keV (Tc-99m): mass attenuation of the NIST tables times a usual density. The patient ("torso") is a
drawing with the uptake pattern of a heart scan, not a person; its uptakes are chosen, not measured.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

ATTENUATION = {"air": 0.0, "lung": 0.0046, "water": 0.0154, "tissue": 0.0160, "fat": 0.0142, "bone": 0.0215, "plastic": 0.0174}     # 1/mm


@dataclass(frozen=True)
class Shape:
    kind: str                                                    # ellipsoid | cylinder (along x) | shell | box
    center: tuple[float, float, float]
    size: tuple[float, float, float]                             # half axes; a cylinder: half length, radius, radius
    tissue: str                                                  # "": it changes only the activity
    activity: float | None = 0.0                                 # None: it changes only the attenuation
    inner: float = 0.0                                           # shell: its hollow, as a part of the size
    turn: float = 0.0                                            # degrees about x
    weakens: float | None = None                                 # 1/mm, instead of the tissue's

    def inside(self, x: np.ndarray, y: np.ndarray, z: np.ndarray, soft: float) -> np.ndarray:
        """How much of a small cell at each point is in the shape: 1, 0, and between over about `soft` mm at the edge."""
        dx, dy, dz = x - self.center[0], y - self.center[1], z - self.center[2]
        if self.turn:
            c, s = math.cos(math.radians(self.turn)), math.sin(math.radians(self.turn))
            dy, dz = c * dy + s * dz, -s * dy + c * dz
        a, b, c3 = self.size
        if self.kind == "box":
            return np.clip(0.5 + (a - np.abs(dx)) / soft, 0, 1) * np.clip(0.5 + (b - np.abs(dy)) / soft, 0, 1) * np.clip(0.5 + (c3 - np.abs(dz)) / soft, 0, 1)
        edge = lambda r, size: np.clip(0.5 + (1 - r) * size / soft, 0, 1)      # noqa: E731
        if self.kind == "cylinder":
            return edge(np.sqrt((dy / b) ** 2 + (dz / c3) ** 2), min(b, c3)) * np.clip(0.5 + (a - np.abs(dx)) / soft, 0, 1)
        r, small = np.sqrt((dx / a) ** 2 + (dy / b) ** 2 + (dz / c3) ** 2), min(self.size)
        full = edge(r, small)
        return full if self.kind != "shell" else full - edge(r / self.inner, small * self.inner)

    @property
    def reach(self) -> float:
        return math.hypot(*self.size[1:]) if self.kind == "box" else max(self.size[1:])

    @property
    def mu(self) -> float:
        return ATTENUATION[self.tissue] if self.weakens is None else self.weakens

    def paint(self, part: np.ndarray, activity: np.ndarray, attenuation: np.ndarray, where: Any = ...) -> None:
        if self.activity is not None:
            activity[where] += part * (self.activity - activity[where])
        if self.tissue:
            attenuation[where] += part * (self.mu - attenuation[where])


@dataclass(frozen=True)
class Phantom:
    name: str
    shapes: tuple[Shape, ...] = ()
    points: tuple[tuple[tuple[float, float, float], float], ...] = ()      # ((x, y, z), Bq)
    about: str = ""
    spheres: tuple[tuple[str, tuple[float, float, float], float], ...] = field(default=())     # for the tests: (name, center, radius)

    def maps(self, x: np.ndarray, y: np.ndarray, z: np.ndarray, soft: float) -> tuple[np.ndarray, np.ndarray]:
        """(activity in Bq/ml, attenuation in 1/mm) at the points."""
        activity, attenuation = (np.zeros(np.broadcast(x, y, z).shape, np.float32) for _ in range(2))
        for shape in self.shapes:
            shape.paint(shape.inside(x, y, z, soft).astype(np.float32), activity, attenuation)
        return activity, attenuation

    def plane(self, x: np.ndarray, y: np.ndarray, z: np.ndarray, soft: float) -> tuple[np.ndarray, np.ndarray]:
        """The same as :meth:`maps` for a plane that holds the x axis: rows at `x`, columns at the points (y, z). It looks only at
        the part of the plane where a shape is, which makes it many times faster."""
        activity, attenuation = np.zeros((len(x), len(y)), np.float32), np.zeros((len(x), len(y)), np.float32)
        for shape in self.shapes:
            a = shape.size[0]
            away = np.hypot(y - shape.center[1], z - shape.center[2])
            cols, rows = np.flatnonzero(away <= shape.reach + soft), np.flatnonzero(np.abs(x - shape.center[0]) <= a + soft * max(1, a / min(shape.size)))
            if not len(cols) or not len(rows):
                continue
            part = shape.inside(x[rows][:, None], y[cols][None], z[cols][None], soft).astype(np.float32)
            shape.paint(part, activity, attenuation, np.ix_(rows, cols))
        return activity, attenuation

    @property
    def box(self) -> tuple[float, float]:
        """(half length along x, radius about the scanner's axis) that hold everything."""
        if not self.shapes:
            return 0.0, 0.0
        return (max(abs(s.center[0]) + s.size[0] for s in self.shapes), max(math.hypot(*s.center[1:]) + s.reach for s in self.shapes))


def point_source(activity: float = 37e6, y: float = 20.0, z: float = 10.0) -> Phantom:
    return Phantom("point", points=(((0.0, y, z), activity),), about="a small Tc-99m source in air, off the axis")


def cylinder(activity: float = 60e3) -> Phantom:
    """The class of the Jaszczak phantom: warm water, cold spheres in it, a uniform part beside them."""
    spheres = tuple((f"{2 * r:g} mm", (45.0, 60 * math.cos(math.radians(60 * n)), 60 * math.sin(math.radians(60 * n))), r) for n, r in enumerate((15.9, 12.7, 9.5, 7.9, 6.4, 4.8)))
    return Phantom("cylinder", (Shape("cylinder", (0, 0, 0), (96, 108, 108), "plastic"), Shape("cylinder", (0, 0, 0), (93, 105, 105), "water", activity),
                                *(Shape("ellipsoid", center, (r, r, r), "plastic") for _, center, r in spheres)),
                   about="a 21 cm cylinder of warm water with six cold spheres", spheres=spheres)


def torso(activity: float = 1.0) -> Phantom:
    """The patient of the example: the body is the one that the light curtains see (mujoco/spect-body-contour.xml)."""
    k = 1e3 * activity
    return Phantom("torso", (
        Shape("ellipsoid", (0, 0, 0), (450, 170, 110), "tissue", 3 * k),
        Shape("cylinder", (0, 235, 0), (300, 45, 45), "tissue", 3 * k), Shape("cylinder", (0, -235, 0), (300, 45, 45), "tissue", 3 * k),
        Shape("ellipsoid", (90, 78, 8), (115, 58, 72), "lung", 2 * k), Shape("ellipsoid", (90, -78, 8), (115, 58, 72), "lung", 2 * k),
        Shape("cylinder", (0, 0, -72), (300, 17, 17), "bone", 5 * k),
        Shape("ellipsoid", (-75, 62, 14), (62, 82, 62), "tissue", 26 * k),                                  # liver
        Shape("ellipsoid", (-88, -88, -30), (42, 26, 30), "tissue", 22 * k),                                  # spleen
        Shape("ellipsoid", (-150, 62, -48), (50, 24, 24), "tissue", 34 * k), Shape("ellipsoid", (-150, -62, -48), (50, 24, 24), "tissue", 34 * k),
        Shape("ellipsoid", (55, -42, 26), (46, 38, 38), "tissue", 4 * k),                                     # blood in the heart
        Shape("shell", (55, -42, 26), (46, 38, 38), "tissue", 95 * k, inner=0.72),                            # its muscle
        Shape("ellipsoid", (55, -60, 53), (15, 11, 11), "tissue", 12 * k),                                    # a defect in it
    ), about="a drawn torso with the uptake of a Tc-99m heart scan", spheres=(("defect", (55.0, -60.0, 53.0), 9.0), ("muscle", (55.0, -7.0, 26.0), 5.0)))


KINDS = {"point": point_source, "cylinder": cylinder, "torso": torso}


def make(name: str, **settings: Any) -> Phantom:
    if name not in KINDS:
        raise ValueError(f"no phantom {name!r}: {', '.join(KINDS)}")
    return KINDS[name](**settings)
