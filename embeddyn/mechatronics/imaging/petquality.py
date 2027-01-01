"""The figures of merit of a PET, close to NEMA NU 2: resolution, sensitivity, scatter fraction, and the contrast of the hot and cold spheres.

Two differences, both because the simulation knows what a scanner does not: the scatter fraction counts the scattered pairs themselves instead of finding them by the tails of a sinogram, and a photon that was
turned twice is not simulated at all, which makes it lower than on a real scanner.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from .petbody import SPHERES, sphere
from .petimage import PetImage
from .petring import Counter, Detector, Ring, Volume, attenuation
from .phantoms import Phantom, Shape


def width(profile: np.ndarray, step: float) -> float:
    """FWHM, as NEMA wants it: the top by a parabola through the three highest points, the sides by straight lines."""
    k = int(np.argmax(profile[1:-1])) + 1
    a, b, c = profile[k - 1:k + 2].astype(float)
    top = b - (a - c) ** 2 / (8 * (a - 2 * b + c)) if a - 2 * b + c else b
    half, left, right = top / 2, k, k
    while left > 0 and profile[left] > half:
        left -= 1
    while right < len(profile) - 1 and profile[right] > half:
        right += 1
    low = left + (half - profile[left]) / (profile[left + 1] - profile[left])
    high = right - (half - profile[right]) / (profile[right - 1] - profile[right])
    return float(high - low) * step


def resolution(ring: Ring, pairs: np.ndarray, y: float, z: float, step: float = 0.5, field: float = 60.0, tilt: int = 3) -> dict[str, float]:
    """FWHM in mm of a small source at (y, z), in air, by filtered back projection of the pairs within `tilt` rings, without any smoothing. The sinogram has the scanner's own lines: for each angle one at every
    half crystal; then they are brought to even distances, because they are nearer to each other away from the axis."""
    pairs = pairs[pairs["kind"] == 0]
    (row_a, a), (row_b, b) = (np.divmod(pairs[k].astype(int), ring.around) for k in "ab")
    keep = np.abs(row_a - row_b) <= tilt
    row_a, row_b, a, b = (v[keep] for v in (row_a, row_b, a, b))
    radius, n = ring.radius + ring.depth, ring.around
    apart, total = a - b, a + b + 1                                                                      # the line's nearest place to the axis: radius cos(pi apart / n), at the angle pi total / n
    half = n // 2
    away = (half - np.abs(apart)) * np.where(total >= n, -1, 1)                                          # in half crystals from the axis
    view = total % n // 2
    lines = np.arange(-half // 2, half // 2 + 1)
    counts = np.zeros((half, len(lines)))
    fine = np.abs(away) <= half // 2
    np.add.at(counts, (view[fine], away[fine] + half // 2), 1)
    at = radius * np.sin(math.pi * lines / n)
    density = counts / np.gradient(at)
    apart_mm = math.pi * radius / n
    even = np.arange(-field, field + 1e-6, apart_mm)
    size = 8 * len(even)
    ramp = np.abs(np.fft.rfftfreq(size, apart_mm))
    grid = np.arange(-15, 15 + step / 2, step)
    gy, gz = np.meshgrid(y + grid, z + grid, indexing="ij")
    image = np.zeros_like(gy)
    for k in range(half):
        angle = (2 * k + 1) * math.pi / n
        middle = y * math.cos(angle) + z * math.sin(angle)
        row = np.interp(even + middle, at, density[k])
        row = np.fft.irfft(np.fft.rfft(row, size) * ramp, size)[:len(even)]
        image += np.interp(gy * math.cos(angle) + gz * math.sin(angle) - middle, even, row)
    reach = int(5 / step)
    j, k = (int(v) for v in np.unravel_index(int(np.argmax(image)), image.shape))
    combinations = np.array([sum((t - tilt) % 2 == 0 for t in range(-tilt, tilt + 1)), sum((t - tilt) % 2 == 1 for t in range(-tilt, tilt + 1))])
    planes = np.bincount(row_a + row_b, minlength=2 * ring.rings) / combinations[(np.arange(2 * ring.rings) + tilt) % 2]
    return {"y": width(image[:, k - reach:k + reach + 1].sum(1), step), "z": width(image[j - reach:j + reach + 1].sum(0), step), "x": width(planes, ring.pitch / 2)}


def _line(length: float, z: float, activity: float, inside: tuple[Shape, ...] = ()) -> Volume:
    """A line source along x as points 5 mm apart."""
    count = round(length / 5)
    points = tuple((((n - (count - 1) / 2) * 5, 0.0, z), activity / count) for n in range(count))
    if inside:
        body = Volume.of(Phantom("line", inside))
        return Volume(body.corner, body.cell, body.activity, body.mu, points)
    return Volume(np.full(3, -4, np.float32), 4.0, np.zeros((2, 2, 2), np.float32), np.zeros((2, 2, 2), np.float32), points)


def sensitivity(ring: Ring, seconds: float = 20.0, activity: float = 5e6, seed: int = 1) -> float:
    """Counts/s for each kBq of a line of 700 mm in the axis, without anything round it."""
    detector, volume = Detector.make(ring, seed), _line(700, 0.0, activity)
    _, facts = Counter(detector, volume).count(np.random.default_rng(seed), volume.near(-350, 350), seconds, detector.offset)
    return facts["trues"] / seconds / (activity / 1000) / float(np.mean(facts["alive"])) ** 2                 # without the dead time


def scatter_fraction(ring: Ring, seconds: float = 2.0, activity: float = 40e6, seed: int = 1) -> dict[str, float]:
    """A line 45 mm below the axis in a cylinder of plastic of 203 mm, 700 mm long."""
    solid = (Shape("cylinder", (0, 0, 0), (350, 101.5, 101.5), "plastic", None, weakens=attenuation("plastic")),)
    detector, volume = Detector.make(ring, seed), _line(700, -45.0, activity, solid)
    _, facts = Counter(detector, volume).count(np.random.default_rng(seed), volume.near(-350, 350), seconds, detector.offset)
    straight, turned = facts["trues"], facts["scattered"]
    return {"scatter_fraction": turned / (straight + turned), "trues": straight / seconds, "randoms": facts["randoms"] / seconds, "delayed": facts["delayed"] / seconds}


def _disc(image: PetImage, x: float, y: float, z: float, radius: float) -> float:
    """The mean in a disc, by many places in it."""
    from scipy.ndimage import map_coordinates
    r, t = np.meshgrid(np.sqrt((np.arange(12) + 0.5) / 12) * radius, np.arange(24) * math.pi / 12)
    places = image.places
    at = [np.full(r.size, x), y + (r * np.cos(t)).ravel(), z + (r * np.sin(t)).ravel()]
    return float(map_coordinates(image.values, [(a - p[0]) / image.grid.cell for a, p in zip(at, places)], order=1).mean())


BACKGROUND = tuple((112.0 * math.cos(math.radians(a)), 80.0 * math.sin(math.radians(a))) for a in range(15, 375, 30))


def spheres(image: PetImage, contrast: float = 4.0, cold: int = 2) -> dict[str, Any]:
    """% contrast of each sphere (100: as it truly is), the background's spread between places, and what is left in the lung, %."""
    out: dict[str, Any] = {"contrast": {}, "spread": {}}
    for n, (size, angle) in enumerate(SPHERES):
        _, y, z = sphere(angle)
        inside = _disc(image, 0.0, y, z, size / 2)
        around = [_disc(image, x, a, b, size / 2) for a, b in BACKGROUND for x in (-20.0, -10.0, 0.0, 10.0, 20.0)]
        usual = float(np.mean(around))
        ratio = inside / usual
        out["contrast"][f"{size:g}"] = 100 * (ratio - 1) / (contrast - 1) if n < len(SPHERES) - cold else 100 * (1 - ratio)
        out["spread"][f"{size:g}"] = 100 * float(np.std(around)) / usual
    out["background"] = usual
    out["lung"] = 100 * _disc(image, 0.0, 0.0, 0.0, 15.0) / usual
    return out

