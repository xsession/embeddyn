"""Numbers for a CT image, as an acceptance test takes them: water, noise, resolution, rings, slice thickness, sharpness of edges."""
from __future__ import annotations

import numpy as np

from .ctimage import CtImage


def disc(image: CtImage, y: float, z: float, radius: float, slices: slice = slice(None)) -> np.ndarray:
    gy, gz = np.meshgrid(image.y - y, image.z - z, indexing="ij")
    return image.values[slices][:, gy ** 2 + gz ** 2 <= radius ** 2]


def water(image: CtImage, radius: float = 100.0) -> dict[str, float]:
    """HU in the middle and at four places near the edge, the largest difference between them, and the noise in the middle."""
    middle = disc(image, 0, 0, radius * 0.2)
    edge = [float(disc(image, 0.75 * radius * np.cos(a), 0.75 * radius * np.sin(a), radius * 0.15).mean()) for a in np.arange(4) * np.pi / 2]
    return {"middle": float(middle.mean()), "edge": float(np.mean(edge)), "worst": max((float(middle.mean()), *edge), key=abs), "uneven": max(abs(e - float(middle.mean())) for e in edge), "noise": float(middle.std(1).mean())}


def mtf(image: CtImage, y: float, z: float, radius: float = 0.1, reach: float = 6.0) -> tuple[np.ndarray, np.ndarray]:
    """(line pairs per cm, modulation) from the picture of a thin wire along the axis; the wire's own width is taken out."""
    from scipy.special import j1
    gy, gz = np.meshgrid(image.y - y, image.z - z, indexing="ij")
    far, picture = np.hypot(gy, gz), image.values.mean(0).astype(float)
    picture = np.where(far <= reach, picture - picture[(far > reach * 0.8) & (far < reach)].mean(), 0) * np.cos(np.pi / 2 * np.clip(far / reach * 2 - 1, 0, 1)) ** 2
    size = 4 * len(image.y)
    amount = np.abs(np.fft.fft2(picture, (size, size)))
    f = np.abs(np.fft.fftfreq(size, image.pixel))                # 1/mm
    away = np.hypot(*np.meshgrid(f, f, indexing="ij"))
    bins = np.arange(0, 2.6, 0.03)
    index = np.digitize(away.ravel(), bins)
    line = np.bincount(index, amount.ravel(), len(bins) + 1)[1:len(bins)] / np.maximum(np.bincount(index, minlength=len(bins) + 1)[1:len(bins)], 1)
    middles = (bins[1:] + bins[:-1]) / 2
    own = 2 * j1(2 * np.pi * middles * radius) / (2 * np.pi * middles * radius)
    line = line / own
    return middles * 10, line / line[:2].mean()


def resolution(curve: tuple[np.ndarray, np.ndarray], level: float) -> float:
    """lp/cm where the modulation falls to `level`"""
    f, m = curve
    n = int(np.argmax(m < level))
    if n == 0:
        return float("nan")
    return float(f[n - 1] + (m[n - 1] - level) / (m[n - 1] - m[n]) * (f[n] - f[n - 1]))


def rings(image: CtImage, radius: float) -> list[tuple[float, float]]:
    """(distance from the axis, mean HU) in rings of a pixel's width"""
    gy, gz = np.meshgrid(image.y, image.z, indexing="ij")
    far, flat = np.rint(np.hypot(gy, gz) / image.pixel).astype(int), image.values.mean(0)
    count = int(radius / image.pixel)
    total = np.bincount(far.ravel(), flat.ravel())[:count] / np.maximum(np.bincount(far.ravel())[:count], 1)
    return [(n * image.pixel, float(v)) for n, v in enumerate(total)]


def ring(image: CtImage, radius: float, least: float = 8.0) -> tuple[float, float]:
    """(radius in mm, HU against its surroundings) of the strongest ring"""
    places, values = np.array(rings(image, radius)).T
    from scipy.ndimage import median_filter
    away = np.where(places > least, np.abs(values - median_filter(values, 15, mode="nearest")), 0)
    n = int(np.argmax(away))
    return float(places[n]), float(values[n] - np.median(values[max(0, n - 7):n + 8]))
