"""Numbers for an image, so that "it looks good" is not needed: width and place of a point, contrast, evenness, activity."""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np
from scipy.optimize import curve_fit

from .projector import FWHM
from .reconstruct import Image


def _bell(x: np.ndarray, high: float, middle: float, sigma: float, low: float) -> np.ndarray:
    return high * np.exp(-(x - middle) ** 2 / (2 * sigma ** 2)) + low


def bell_width(places: np.ndarray, values: np.ndarray, pixel: float = 0.0) -> tuple[float, float]:
    """(middle, FWHM) of a Gaussian fitted to a profile, mm. ``pixel``: takes out the widening by counting in pixels."""
    start = (float(np.ptp(values)), float(places[int(np.argmax(values))]), max(3.0, 1.5 * float(places[1] - places[0])), float(values.min()))
    (_, middle, sigma, _), _ = curve_fit(_bell, places, values, start, maxfev=20000)
    return float(middle), math.sqrt(max(sigma ** 2 - pixel ** 2 / 12, 0)) * FWHM


def planar_point(picture: np.ndarray, places: Sequence[np.ndarray], pixel: float, around: int = 9) -> dict[str, float]:
    """A point in a raw picture [along, across]: its place and width both ways, mm."""
    i, j = np.unravel_index(int(np.argmax(picture)), picture.shape)
    a, b = (slice(max(0, k - around), k + around + 1) for k in (i, j))
    part = picture[a, b].astype(float)
    x, wide_x = bell_width(places[0][a], part.sum(1), pixel)
    t, wide_t = bell_width(places[1][b], part.sum(0), pixel)
    return {"along": x, "across": t, "fwhm_along": wide_x, "fwhm_across": wide_t}


def point(image: Image, around: int = 6) -> dict[str, list[float]]:
    """A point in an image: ``at`` its centre of mass, ``fwhm`` its widths along x, y, z (mm), ``area`` the area above half of
    its height in the slice through it (mm2): a ring or a double image has a large one, whatever a fitted curve says."""
    values = image.values
    top = np.unravel_index(int(np.argmax(values)), values.shape)
    box = tuple(slice(max(0, k - around), k + around + 1) for k in top)
    part, at, wide = values[box].astype(float), [], []
    for axis in range(3):
        profile, places = part.sum(tuple(k for k in range(3) if k != axis)), image.places[axis][box[axis]]
        at.append(float((profile * places).sum() / profile.sum()))
        wide.append(bell_width(places, profile)[1])
    slab = values.sum(0)
    return {"at": at, "fwhm": wide, "area": [float((slab > slab.max() / 2).sum() * image.pixel ** 2)]}


def ball(image: Image, center: Sequence[float], radius: float) -> np.ndarray:
    x, y, z = np.meshgrid(*image.places, indexing="ij")
    return image.values[(x - center[0]) ** 2 + (y - center[1]) ** 2 + (z - center[2]) ** 2 <= radius ** 2]


def evenness(image: Image, x: tuple[float, float], radius: float) -> tuple[float, float]:
    """(mean, coefficient of variation) in a round slab about the axis."""
    places = np.meshgrid(*image.places, indexing="ij")
    part = image.values[(places[0] >= x[0]) & (places[0] <= x[1]) & (np.hypot(places[1], places[2]) <= radius)]
    return float(part.mean()), float(part.std() / part.mean())


def ring(image: Image, x: tuple[float, float], radius: float) -> list[tuple[float, float]]:
    """(distance from the axis, mean) in rings one pixel wide: a weak place of the detector gives a dark ring."""
    places = np.meshgrid(*image.places, indexing="ij")
    far, seen = np.hypot(places[1], places[2]), (places[0] >= x[0]) & (places[0] <= x[1])
    return [(r, float(image.values[seen & (np.abs(far - r) <= image.pixel / 2)].mean())) for r in np.arange(image.pixel, radius, image.pixel)]
