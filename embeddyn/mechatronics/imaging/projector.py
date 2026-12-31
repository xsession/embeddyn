"""What a gamma camera head counts: the raw data of a view, made with the TRUE geometry.

The patient is cut into planes along the detector, 4 mm apart, straight from the formulas of the phantom. Each plane is weakened
by what lies in front of it, blurred by the collimator at its true distance, and added. A point is calculated exactly.

* collimator: parallel holes. Its blur is ``hole (L + distance + gap) / L`` with ``L`` the hole's length less twice the free path in
  lead; ``gap`` is fitted to the published 7.4 mm at 100 mm. Its sensitivity, 170 cpm/uCi, is taken over from the same table.
* scatter in the photopeak: per plane, 0.035 for each cm of tissue in front of it, spread by 28 mm. An ESTIMATE that gives the usual
  third of the primary counts for a source 10 cm deep; the reference for it is a Monte Carlo program, which is not part of this.
* detector: its own blur, a sensitivity that varies over the crystal, a phototube that lost its gain, dead time, chance.

The reconstruction (reconstruct.py) does not use anything of this file but the camera's data sheet (:class:`Camera`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.special import erf

from .phantoms import Phantom

FWHM = 2 * math.sqrt(2 * math.log(2))


@dataclass(frozen=True)
class Camera:
    """The data sheet: Mediso AnyScan class, LEHR collimator, Tc-99m."""
    pixel: float = 4.25                                          # mm
    across: int = 128                                            # pixels round the patient, 544 mm
    along: int = 96                                              # pixels along the patient, 408 mm
    hole: float = 1.5
    length: float = 35 - 2 / 2.7                                 # 2 / attenuation of lead at 140 keV (1/mm)
    gap: float = 14.7
    intrinsic: float = 3.5                                       # FWHM, mm
    sensitivity: float = 170 / 60 / 37000                        # counts in the photopeak for each decay
    dead_time: float = 0.4e-6                                    # s
    half_life: float = 6.0067 * 3600
    windows: tuple[float, float] = (28.0, 4.0)                   # keV: photopeak 20 %, scatter window below it

    def fwhm(self, distance: np.ndarray | float) -> np.ndarray | float:
        """The blur of collimator and crystal together at a distance from the collimator's face, mm."""
        return np.sqrt((self.hole * (self.length + np.maximum(distance, 0) + self.gap) / self.length) ** 2 + self.intrinsic ** 2)

    @property
    def places(self) -> tuple[np.ndarray, np.ndarray]:
        """The middles of the pixels: (along, across), mm."""
        return tuple((np.arange(n) - (n - 1) / 2) * self.pixel for n in (self.along, self.across))


@dataclass(frozen=True)
class Pose:
    """Where a head is. ``head`` 1 is opposite of head 0; ``centre`` as in the machine log."""
    head: int
    angle: float                                                 # degrees
    radius: float                                                # mm, collimator face to axis
    centre: float = 0.0


SCATTER = 0.0035                                                 # of the primary, for each mm of tissue in front
SPREAD = 28.0                                                    # mm, sigma


def _on_pixels(places: np.ndarray, pixel: float, at: float, sigma: float) -> np.ndarray:
    k = 1 / (math.sqrt(2) * sigma)
    return 0.5 * (erf((places + pixel / 2 - at) * k) - erf((places - pixel / 2 - at) * k))


def expected(phantom: Phantom, camera: Camera, pose: Pose, plane: float = 4.0) -> tuple[np.ndarray, np.ndarray]:
    """(primary, scattered) photopeak counts per second in every pixel, before the detector's own faults."""
    along, across = camera.places
    c, s = math.cos(math.radians(pose.angle)), math.sin(math.radians(pose.angle))
    side = -1.0 if pose.head else 1.0                            # head 1 looks from the other side
    primary, scattered = np.zeros((camera.along, camera.across)), np.zeros((camera.along, camera.across))
    for (px, py, pz), activity in phantom.points:
        distance = pose.radius - side * (-py * s + pz * c)
        sigma = camera.fwhm(distance) / FWHM
        primary += activity * camera.sensitivity * np.outer(_on_pixels(along, camera.pixel, px, sigma), _on_pixels(across, camera.pixel, py * c + pz * s + pose.centre, sigma))
    if phantom.shapes:
        fine = camera.pixel / 2
        half, reach = phantom.box
        xs = (np.arange(2 * camera.along) - camera.along + 0.5) * fine
        t = (np.arange(2 * camera.across) - camera.across + 0.5) * fine - pose.centre                  # where the detector's cells are, seen from the axis
        depth = np.arange(min(reach, pose.radius) - plane / 2, -reach, -plane)                           # nearest to the head first
        seen = np.abs(xs) <= half + fine
        front, before = np.zeros((seen.sum(), len(t)), np.float32), 0.0                                  # attenuation up to the middle of the plane
        glow, spread = np.zeros((len(xs), len(t)), np.float32), np.zeros((len(xs), len(t)), np.float32)
        volume = fine * fine * plane / 1000                      # ml
        for group in np.array_split(depth, max(1, len(depth) // 3)):                                     # 12 mm share one blur: it changes by 0.5 mm in them
            counts = np.zeros_like(glow)
            for d in group:
                n = side * d
                activity, attenuation = phantom.plane(xs[seen], t * c - n * s, t * s + n * c, plane)
                front += (before + attenuation) * (plane / 2)
                before = attenuation
                if activity.any():
                    light = activity * np.exp(-front) * volume
                    counts[seen] += light
                    spread[seen] += light * front * (SCATTER / 0.0154)
            if counts.any():
                glow += gaussian_filter(counts, camera.fwhm(pose.radius - group.mean()) / FWHM / fine, mode="constant", truncate=3.5)
        spread = gaussian_filter(spread, SPREAD / fine, mode="constant", truncate=3)
        shape = (camera.along, 2, camera.across, 2)
        primary += glow.reshape(shape).sum((1, 3)) * camera.sensitivity
        scattered += spread.reshape(shape).sum((1, 3)) * camera.sensitivity
    return primary, scattered


def crystal(camera: Camera, seed: int, spread: float = 0.025) -> np.ndarray:
    """The sensitivity over a head's crystal, about 1: phototubes 76 mm apart and slow differences."""
    rng = np.random.default_rng([seed, 77])
    along, across = np.meshgrid(*camera.places, indexing="ij")
    wave = sum(np.cos(2 * math.pi / 76 * (along * math.cos(a) + across * math.sin(a)) + p) for a, p in zip((0, math.pi / 3, 2 * math.pi / 3), rng.uniform(0, 6.28, 3)))
    slow = gaussian_filter(rng.normal(size=along.shape), 14)
    return np.clip(1 + spread * (0.4 * wave + slow / np.abs(slow).max()), 0.5, 1.5)


def weak_tube(camera: Camera, across: float, along: float, left: float) -> np.ndarray:
    """What is left of the counts when the phototube at a place has lost its gain."""
    x, y = np.meshgrid(*camera.places, indexing="ij")
    return 1 - (1 - left) * np.exp(-((x - along) ** 2 + (y - across) ** 2) / (2 * 25.0 ** 2))


def measure(primary: np.ndarray, scattered: np.ndarray, camera: Camera, sensitivity: np.ndarray, exposure: float, rng: np.random.Generator) -> tuple[np.ndarray, float]:
    """(counts [photopeak | scatter window, along, across], the part of the time that the detector was live)."""
    rate = np.stack([(primary + scattered) * sensitivity, gaussian_filter(scattered, 2) * sensitivity * 2.2 * camera.windows[1] / camera.windows[0]])
    live = 1 / (1 + rate.sum() * camera.dead_time)
    counts = rng.poisson(rate * exposure * live)
    return np.minimum(counts, 65535).astype("<u2"), live
