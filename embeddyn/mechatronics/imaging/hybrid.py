"""One body for two scanners, and the gamma camera of a SPECT/CT, before which the patient table moves.

A subject is described once: the solids of ctbody.py weaken the X-rays of the tube and, with their attenuation at 140.5 keV, the photons
of Tc-99m; on them lie the places with activity. So the CT cannot show another patient than the one that the gamma camera counts.

Where the body is before the heads comes from the mechanics: the place of the tabletop, its height, how far it hangs, and how far
the SPECT gantry is mounted off the CT's axis (``off_x``, ``off_y``, ``off_z``), which no sensor knows. The log for the reconstruction has only what
the controllers say. In the frame of this gantry a point (x, y, z) of the body is at::

    x + top - zero + off_x,   y + off_y,   z + height - level - sag + off_z
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Mapping

import numpy as np

from . import ctbody, phantoms
from .gammacamera import GammaCamera, _View
from .machinelog import POSE, MachineLog
from .phantoms import Phantom, Shape
from .xray import attenuation

KEV = 140.5                                                      # Tc-99m
CAPSULE = 20e6                                                   # Bq in each capsule
BARREL = 60e3                                                    # Bq/ml


@dataclass(frozen=True)
class Subject:
    name: str
    body: ctbody.Body                                            # for the CT
    phantom: Phantom                                             # for the gamma camera


def _weakening(body: ctbody.Body) -> tuple[Shape, ...]:
    return tuple(Shape(s.kind, s.center, s.size, s.material, None, s.inner, s.turn, weakens=float(attenuation(s.material, KEV))) for s in body.solids)


def _glow(kind: str, center: tuple[float, float, float], size: tuple[float, float, float], activity: float, inner: float = 0.0) -> Shape:
    return Shape(kind, center, size, "", activity, inner)


def capsules() -> Subject:
    """The titanium of the capsules takes about 5 % of their photons; that is left out."""
    body = ctbody.capsules()
    return Subject("capsules", body, Phantom("capsules", points=tuple((at, CAPSULE) for at in ctbody.CAPSULES), about=body.about))


def barrel(activity: float = BARREL) -> Subject:
    body = ctbody.barrel()
    return Subject("barrel", body, Phantom("barrel", (*_weakening(body), _glow("cylinder", (0, 0, 0), (93, 105, 105), activity)), about=body.about))


def chest(activity: float = 1.0) -> Subject:
    """The drawn patient with the uptake pattern of phantoms.torso; the arms are up."""
    body, k = ctbody.chest(), 1e3 * activity
    glow = (
        _glow("ellipsoid", (0, 0, 0), (440, 158, 98), 3 * k), _glow("ellipsoid", (90, 78, 8), (115, 58, 72), 2 * k), _glow("ellipsoid", (90, -78, 8), (115, 58, 72), 2 * k),
        _glow("cylinder", (0, 0, -72), (300, 17, 17), 5 * k), _glow("ellipsoid", (-75, 62, 14), (62, 82, 62), 26 * k), _glow("ellipsoid", (-88, -88, -30), (42, 26, 30), 22 * k),
        _glow("ellipsoid", (55, -42, 26), (46, 38, 38), 4 * k), _glow("shell", (55, -42, 26), (46, 38, 38), 95 * k, 0.72), _glow("ellipsoid", (55, -60, 53), (15, 11, 11), 12 * k))
    return Subject("chest", body, Phantom("chest", (*_weakening(body), *glow), about="a drawn chest with the uptake of a Tc-99m heart scan", spheres=phantoms.torso().spheres))


KINDS = {"capsules": capsules, "barrel": barrel, "chest": chest}


def make(name: str, **settings: Any) -> Subject:
    if name not in KINDS:
        raise ValueError(f"no subject {name!r}: {', '.join(KINDS)}")
    return KINDS[name](**settings)


@lru_cache(maxsize=8)
def moved(phantom: Phantom, dx: float, dy: float, dz: float) -> Phantom:
    to = lambda at: (at[0] + dx, at[1] + dy, at[2] + dz)         # noqa: E731
    return replace(phantom, shapes=tuple(replace(s, center=to(s.center)) for s in phantom.shapes), points=tuple((to(at), a) for at, a in phantom.points),
                   spheres=tuple((n, to(at), r) for n, at, r in phantom.spheres))


class TableLog(MachineLog):
    """``travel``: how far the body's x 0 is beyond the middle of the heads, mm. ``true_lift``: height of the body over its place on the CT's axis;
    ``side``: to the right hand;
    ``said_lift``: how much higher it lies than it did in the CT, by the account of the scan coordinator. Their comparison needs the CT's log too: fusion.truth()."""
    pose = (*POSE, "travel", "side", "lift")


class TableCamera(GammaCamera):
    """The gamma camera of the SPECT/CT. ``hangs``, ``moved``, ``slip`` are faults: the tabletop hangs that much lower before this gantry, the
    patient lies that much farther to the right than in the CT, the first capsule has slid towards the head; mm. No controller sees them."""
    inputs = (*GammaCamera.inputs, "top", "height", "sag", "said_travel", "said_lift", "hangs", "moved", "slip")
    units = {**GammaCamera.units, **dict.fromkeys(("top", "height", "sag", "said_travel", "said_lift", "hangs", "moved", "slip"), "mm")}
    log_class = TableLog

    def __init__(self, subject: str = "chest", activity: float = 0.0, zero: float = 2560.0, level: float = 800.0, off_x: float = 0.0, off_y: float = 0.0, off_z: float = 0.0,
                 time_factor: float = 100.0, seed: int = 1, name: str = "spect", weak_tube_head: int = 0, weak_tube_across: float = 60.0, weak_tube_along: float = 0.0, weak_tube_left: float = 0.5) -> None:
        """``zero``: travel of the table at which the body's x 0 should be in the middle of the heads, by the drawings; ``level``: height of the table at which it lies on the CT's axis."""
        super().__init__(phantom="point", time_factor=time_factor, seed=seed, name=name, weak_tube_head=weak_tube_head, weak_tube_across=weak_tube_across, weak_tube_along=weak_tube_along, weak_tube_left=weak_tube_left, image=0)
        self.subject_settings = {"activity": float(activity)} if activity else {}
        self.phantom = make(subject, **self.subject_settings).phantom
        self.zero, self.level, self.off = float(zero), float(level), (float(off_x), float(off_y), float(off_z))

    def _sample(self, values: Mapping[str, float]) -> tuple[float, ...]:
        return tuple(values[k] for k in ("top", "height", "sag", "said_travel", "said_lift", "hangs", "moved", "slip"))

    def _body(self, view: _View) -> Phantom:
        top, height, sag, _, _, hangs, aside, slip = np.array(view.more).mean(0)
        body = self.phantom
        if slip and body.points:
            (at, activity), *others = body.points
            body = replace(body, points=(((at[0] + float(slip), *at[1:]), activity), *others))
        return moved(body, round(float(top - self.zero + self.off[0]), 3), round(float(self.off[1] + aside), 3), round(float(height - self.level - sag - hangs + self.off[2]), 3))

    def _columns(self, view: _View) -> dict[str, float]:
        top, height, sag, said_travel, said_lift, hangs, aside, _ = np.array(view.more).mean(0)
        return {"true_travel": top - self.zero + self.off[0], "said_travel": said_travel - self.zero, "true_side": self.off[1] + aside, "said_side": 0.0,
                "true_lift": height - self.level - sag - hangs + self.off[2], "said_lift": said_lift}

    def _described(self) -> dict[str, Any]:
        return {"name": self.phantom.name, "about": self.phantom.about, "settings": self.subject_settings, "mounted_off_mm": list(self.off)}
