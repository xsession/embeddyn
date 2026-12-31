"""The image, calculated from the raw data and from what the scanner REPORTS about itself.

Ordered-subset expectation maximisation (OSEM). The image is turned to each reported angle by interpolation, blurred plane by plane
with the camera's data sheet at the reported distance, and added; the way back is the exact transpose. This is on purpose another
calculation than the one that makes the raw data (projector.py), so that an image does not look better than it can be.

The scanner's own service scans go in as tables: ``uniformity`` (a flood picture per head) and the centre of rotation, which
the firmware measures and reports in the log.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.sparse import csr_matrix

from .machinelog import MachineLog, Reported
from .projector import FWHM, Camera


@dataclass
class Image:
    values: np.ndarray                                           # Bq/ml, [x, y, z]
    pixel: float                                                 # mm
    about: dict[str, Any] = field(default_factory=dict)

    @property
    def places(self) -> tuple[np.ndarray, ...]:
        return tuple((np.arange(n) - (n - 1) / 2) * self.pixel for n in self.values.shape)


def _turn(n: int, pixel: float, angle: float, side: float, shift: float) -> csr_matrix:
    """The matrix that takes a slice [y, z] to [depth, across] of a head: depth 0 is the farthest plane."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    middle = (n - 1) / 2
    d, t = np.meshgrid((np.arange(n) - middle) * side, np.arange(n) - middle - shift / pixel, indexing="ij")
    y, z = (t * c - d * s + middle).ravel(), (t * s + d * c + middle).ravel()
    y0, z0 = np.floor(y).astype(int), np.floor(z).astype(int)
    rows, cols, vals = [], [], []
    for i in (0, 1):
        for j in (0, 1):
            weight = np.abs(1 - i - (y - y0)) * np.abs(1 - j - (z - z0))
            ok = (y0 + i >= 0) & (y0 + i < n) & (z0 + j >= 0) & (z0 + j < n) & (weight > 0)
            rows.append(np.flatnonzero(ok))
            cols.append((y0 + i)[ok] * n + (z0 + j)[ok])
            vals.append(weight[ok])
    return csr_matrix((np.concatenate(vals).astype(np.float32), (np.concatenate(rows), np.concatenate(cols))), shape=(n * n, n * n))


class _Blur:
    """Gaussian blur by a table of matrices, one pair for each distance in steps of half a pixel."""

    def __init__(self, camera: Camera, slices: int, most: float) -> None:
        self.step = camera.pixel / 2
        sigma = camera.fwhm(np.arange(0, most + self.step, self.step)) / FWHM / camera.pixel
        self.across, self.along = (self._table(n, sigma) for n in (camera.across, slices))

    @staticmethod
    def _table(n: int, sigma: np.ndarray) -> np.ndarray:
        away = np.arange(n)[:, None] - np.arange(n)[None, :]
        table = np.exp(-away[None] ** 2 / (2 * sigma[:, None, None] ** 2))
        middle = np.exp(-np.arange(-60, 61)[None] ** 2 / (2 * sigma[:, None] ** 2)).sum(1)
        return (table / middle[:, None, None]).astype(np.float32)

    def of(self, distance: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        index = np.clip(np.round(distance / self.step).astype(int), 0, len(self.across) - 1)
        return self.across[index], self.along[index]


class Model:
    """The camera as the reconstruction sees it: `forward` image -> counts per second, `back` its transpose."""

    def __init__(self, camera: Camera, log: Reported, slices: slice, attenuation: np.ndarray | None) -> None:
        self.camera, self.log, self.slices = camera, log, slices
        self.n = camera.across
        self.nx = slices.stop - slices.start
        self.depth = (np.arange(self.n) - (self.n - 1) / 2) * camera.pixel
        self.blur = _Blur(camera, self.nx, float(np.max(log.radius)) + self.n * camera.pixel / 2)
        self.scale = camera.sensitivity * camera.pixel ** 3 / 1000
        self.attenuation = None if attenuation is None else attenuation.reshape(self.nx, -1).T.astype(np.float32)
        self._turns: dict[int, csr_matrix] = {}

    def view(self, k: int) -> tuple[csr_matrix, np.ndarray, np.ndarray, np.ndarray | None]:
        if k not in self._turns:
            self._turns[k] = _turn(self.n, self.camera.pixel, float(self.log.angle[k]), -1.0 if self.log.head[k] else 1.0, float(self.log.centre[k]))
        turn = self._turns[k]
        across, along = self.blur.of(self.log.radius[k] - self.depth)
        weaker = None
        if self.attenuation is not None:
            mu = (turn @ self.attenuation).reshape(self.n, self.n, self.nx)
            weaker = np.exp(-(np.cumsum(mu[::-1], 0)[::-1] - mu / 2) * self.camera.pixel)
        return turn, across, along, weaker

    def forward(self, image: np.ndarray, view: Any) -> np.ndarray:
        turn, across, along, weaker = view
        planes = (turn @ image).reshape(self.n, self.n, self.nx)            # [depth, across, x]
        if weaker is not None:
            planes = planes * weaker
        return np.einsum("dtx->xt", across @ planes @ along) * self.scale

    def back(self, picture: np.ndarray, view: Any) -> np.ndarray:
        turn, across, along, weaker = view
        planes = across @ (picture.T[None] @ along)
        if weaker is not None:
            planes = planes * weaker
        return turn.T @ planes.reshape(self.n * self.n, self.nx) * self.scale


def reconstruct(raw: np.ndarray, log: MachineLog | Reported, camera: Camera | None = None, uniformity: np.ndarray | None = None, attenuation: np.ndarray | None = None,
                iterations: int = 4, subsets: int = 6, slices: slice | None = None, scatter: bool = True, smooth: float = 0.0, threads: int = 4,
                progress: Callable[[float], None] | None = None) -> Image:
    """``raw``: [row of the log, window, along, across]; ``uniformity``: [head, along, across]; ``attenuation``: 1/mm, [x, y, z]
    in the pixels of the image; ``slices``: which rows of the detector (all). ``smooth``: FWHM in mm of a filter at the end."""
    camera = camera or Camera()
    said = log.reported() if isinstance(log, MachineLog) else log
    if len(said) != len(raw):
        raise ValueError(f"{len(raw)} pictures for {len(said)} rows of the machine log")
    slices = slices or slice(0, camera.along)
    model = Model(camera, said, slices, None if attenuation is None else attenuation[slices])
    decay = np.exp(-math.log(2) * said.start / camera.half_life)
    seconds = said.exposure * said.live * decay
    gain = np.ones((int(said.head.max()) + 1, camera.along, camera.across)) if uniformity is None else uniformity
    if uniformity is not None:
        gain = gain / gain.mean((1, 2), keepdims=True)
    counts = raw[:, 0, slices].astype(np.float32)
    other = np.zeros_like(counts)
    if scatter:
        for k in range(len(raw)):
            other[k] = gaussian_filter(raw[k, 1].astype(np.float32), 2.5)[slices] * camera.windows[0] / camera.windows[1] / 2
    gains = [gain[int(h), slices].astype(np.float32) for h in said.head]
    good = np.flatnonzero(seconds > 0)
    subsets = max(1, min(subsets, len(good) // 4))
    parts = [good[k::subsets] for k in np.argsort([int(f"{k:08b}"[::-1], 2) for k in range(subsets)])]
    middle = np.hypot(*np.meshgrid(model.depth, model.depth, indexing="ij")).ravel()
    image = np.where(middle <= model.n * camera.pixel / 2, 1.0, 0.0)[:, None].repeat(model.nx, 1).astype(np.float32)
    image *= max(float((counts - other).sum() / max(seconds.sum(), 1e-12) / camera.sensitivity / (camera.pixel ** 3 / 1000) / max(image.sum(), 1)), 1e-6)

    def one(k: int) -> tuple[np.ndarray, np.ndarray]:
        view = model.view(k)
        weight = gains[k] * float(seconds[k])
        guess = model.forward(image, view) * weight + other[k]
        ratio = np.where(guess > 1e-9, counts[k] / np.maximum(guess, 1e-9), 0) * weight
        return model.back(ratio.astype(np.float32), view), model.back(weight.astype(np.float32), view)

    with ThreadPoolExecutor(max(1, threads)) as pool:
        for step in range(iterations * subsets):
            up, down = 0.0, 0.0
            for a, b in pool.map(one, parts[step % subsets]):                # in order: the sum is the same every time
                up, down = up + a, down + b
            floor = down.max() * 1e-3
            image = np.where(down > floor, image * up / np.maximum(down, floor), 0).astype(np.float32)
            if progress:
                progress((step + 1) / (iterations * subsets))
    values = image.T.reshape(model.nx, model.n, model.n)
    if smooth:
        values = gaussian_filter(values, smooth / FWHM / camera.pixel)
    return Image(values, camera.pixel, {"iterations": iterations, "subsets": subsets, "views": int(len(good)), "scatter": "two windows" if scatter else "none",
                                        "attenuation": "map" if attenuation is not None else "none", "smooth_mm": smooth, "slices": [slices.start, slices.stop]})
