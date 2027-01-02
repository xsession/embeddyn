"""The CT's geometry, and the raw data that its detector gives for one view.

Geometry: a public one of a 16-slice scanner, as a substitute (the AnyScan's is not published): focus to axis 570 mm, focus to
detector 1040 mm, a field of 500 mm. 16 rows of 896 channels on a cylinder about the focus, shifted by a quarter of a channel, so that
the opposite view falls between the first one's rays. At 0 degrees the tube is above (+z); it turns so that at 90 degrees it is at -y.

A cell adds up energy, not photons: signal = sum of N E, variance = sum of N E2, and the electronics' noise. Before the converter come
the scintillator's afterglow and the light that goes to the neighbours. The converter gives 24 bits (the size of a TI DDC3256's
channel); the link sends 16 of them as a floating number, see :func:`pack`. Scattered radiation is not modelled.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np

from .ctbody import Body
from .xray import ENERGIES, absorbed, attenuation, spectrum

ELECTRONS = 17.0                                                 # of the photodiode for 1 keV in the scintillator
STEP = 120.0                                                     # electrons for one step of the converter: 320 pC in 24 bits
OFFSET = 4000.0                                                  # steps with no radiation


@dataclass(frozen=True)
class Ct:
    focus: float = 570.0                                         # mm to the axis
    detector: float = 1040.0                                     # mm, focus to detector
    channels: int = 896
    rows: int = 16
    row: float = 0.75                                            # mm at the axis
    field: float = 500.0                                         # mm
    views: int = 984                                             # in a turn
    shift: float = 0.25                                          # channels
    spot: float = 0.6                                            # mm, width of the focal spot
    fill: float = 0.9                                            # of a channel that counts
    noise: float = 3500.0                                        # electrons rms
    crosstalk: float = 0.012                                     # to each neighbour
    glow: tuple[tuple[float, float], ...] = ((0.02, 0.0009), (0.001, 0.03))      # afterglow: part of the signal, seconds. Chosen, not measured
    step: float = STEP                                           # electrons for one step of the converter
    thick: float = 1.4                                           # mm of the scintillator
    tube: float = 1.0                                            # photons against xray.OUTPUT, which was chosen. 0.65: as many as a real scanner had (realct.py)

    @cached_property
    def pitch(self) -> float:
        """radians between channels"""
        return 2 * float(np.arcsin(self.field / 2 / self.focus)) / self.channels

    @cached_property
    def fan(self) -> np.ndarray:
        return (np.arange(self.channels) - (self.channels - 1) / 2 + self.shift) * self.pitch

    @cached_property
    def heights(self) -> np.ndarray:
        """mm at the axis, of each row's middle, along x"""
        return (np.arange(self.rows) - (self.rows - 1) / 2) * self.row

    @cached_property
    def bowtie(self) -> np.ndarray:
        """mm of PTFE before each channel: thin in the middle, so that the edge of a body gets less"""
        reach = np.minimum(np.abs(self.focus * np.sin(self.fan)), 160.0)
        return 0.16 * (320 - 2 * np.sqrt(160 ** 2 - reach ** 2))

    @cached_property
    def seen(self) -> np.ndarray:
        """What bowtie and scintillator let count, [channel, energy]"""
        return (np.exp(-self.bowtie[:, None] * attenuation("ptfe")[None]) * absorbed(self.thick)[None]).astype(np.float32)

    @cached_property
    def cell(self) -> float:
        """mm2 of a cell that count, seen at 1 m"""
        return self.pitch * 1000 * self.fill * self.row / self.focus * 1000 * 0.9

    def ring(self, channel: int) -> float:
        """Radius in mm of the ring that a wrong channel draws."""
        return abs(self.focus * float(np.sin(self.fan[channel])))

    def channel_at(self, radius: float) -> int:
        return int(np.argmin(np.abs(self.focus * np.sin(self.fan) - radius)))


@dataclass
class Pose:
    """Where everything truly was during one view."""
    angle: float                                                 # degrees, middle of the view
    travel: float                                                # mm: this place of the body (x) is in the plane of the focus
    kv: float
    mas: float                                                   # of this view
    seconds: float = 508e-6
    sweep: float = 0.366                                         # degrees it turned while the view was open
    side: float = 0.0                                            # mm: focus off its place, across
    along: float = 0.0                                           # mm: focus off its place, along x
    lift: float = 0.0                                            # mm: the body is so much too high


class Detector:
    """One detector, with its own gains and offsets; it remembers its afterglow from view to view."""

    def __init__(self, ct: Ct, seed: int = 1) -> None:
        rng = np.random.default_rng([seed, 16])
        self.ct = ct
        self.gain = (1 + 0.02 * rng.standard_normal((ct.rows, ct.channels))).astype(np.float32)
        self.offset = (OFFSET + 150 * rng.standard_normal((ct.rows, ct.channels))).astype(np.float32)
        self.glowing: list[np.ndarray] | None = None
        self.watching: list[float] = []                          # the glow of the cell that watches the tube

    def signal(self, body: Body | None, pose: Pose, fine: tuple[int, int, int] = (1, 1, 1)) -> tuple[np.ndarray, np.ndarray]:
        """(mean, variance) of the energy in each cell in keV, [row, channel]. ``fine``: rays over the focal spot, a cell and the sweep."""
        ct = self.ct
        photons = (spectrum(pose.kv) * pose.mas * ct.cell * ct.tube).astype(np.float32)
        weight = ENERGIES.astype(np.float32) * photons
        if body is None or pose.mas <= 0:
            mean = np.broadcast_to(ct.seen @ weight, (ct.rows, ct.channels)).copy()
            return mean, np.broadcast_to(ct.seen @ (weight * ENERGIES.astype(np.float32)), mean.shape).copy()
        both = np.zeros((2, ct.rows, ct.channels), np.float32)
        place = lambda n: (np.arange(n) - (n - 1) / 2) / n       # noqa: E731
        for turn in place(fine[2]):
            a = np.radians(pose.angle + turn * pose.sweep)
            out, side = np.array([0, -np.sin(a), np.cos(a)]), np.array([0, np.cos(a), np.sin(a)])
            for spot in place(fine[0]):
                source = ct.focus * out + (pose.side + spot * ct.spot) * side + np.array([pose.along, 0, 0])      # from the axis, in the plane of the focus
                for across in place(fine[1]):
                    # the cells do not move with the focal spot: they stay where the fan of the spot's middle puts them
                    to = ct.fan + across * ct.fill * ct.pitch
                    ray = np.broadcast_to(ct.focus * out + ct.detector * (np.sin(to)[:, None] * side - np.cos(to)[:, None] * out) - source, (ct.rows, ct.channels, 3)).copy()
                    ray[..., 0] += ct.heights[:, None] * ct.detector / ct.focus
                    ray = ray.reshape(-1, 3)
                    ray /= np.linalg.norm(ray, axis=1, keepdims=True)
                    left = np.exp(-(body.paths(source + [pose.travel, 0, -pose.lift], ray) @ body.attenuation)).reshape(ct.rows, ct.channels, -1) * ct.seen
                    both[0] += left @ weight
                    both[1] += left @ (weight * ENERGIES.astype(np.float32))
        return tuple(both / np.prod(fine))

    def count(self, mean: np.ndarray, variance: np.ndarray, seconds: float, rng: np.random.Generator | None, dead: dict[int, float] | None = None) -> np.ndarray:
        """The converters' numbers. ``rng`` None: no noise. ``dead``: channels whose gain has changed since the calibration."""
        ct = self.ct
        energy = mean if rng is None else mean + np.sqrt(variance) * rng.standard_normal(mean.shape, np.float32)
        if self.glowing is None:
            self.glowing = [energy * 0 for _ in ct.glow]
        out = energy * (1 - sum(part for part, _ in ct.glow))
        for n, (part, tau) in enumerate(ct.glow):                 # what glows on: filled by this view, let go over the next ones
            keep = np.exp(-seconds / tau)
            full = self.glowing[n] + part * energy
            out += full * (1 - keep)
            self.glowing[n] = full * keep
        edge = np.pad(out, ((0, 0), (1, 1)), "edge")
        out = out * (1 - 2 * ct.crosstalk) + ct.crosstalk * (edge[:, :-2] + edge[:, 2:])
        gain = self.gain
        if dead:
            gain = gain.copy()
            for channel, left in dead.items():
                gain[:, channel] *= left
        electrons = out * gain * ELECTRONS
        if rng is not None:
            electrons = electrons + ct.noise * rng.standard_normal(mean.shape, np.float32)
        return np.clip(np.rint(electrons / ct.step + self.offset), 0, 2 ** 24 - 1).astype(np.uint32)

    def reference(self, pose: Pose, rng: np.random.Generator | None) -> float:
        """The cell beside the body that watches the tube: the energy that comes out of it. It is made like the others: it glows on, and
        its electronics are never quite silent. Without ``rng`` it is what a steady beam would give."""
        clean = float((spectrum(pose.kv) * pose.mas * ENERGIES * absorbed(self.ct.thick)).sum())
        if rng is None:
            return clean
        glowing, out = self.watching or [part * clean * math.exp(-pose.seconds / tau) / (1 - math.exp(-pose.seconds / tau)) for part, tau in self.ct.glow], clean * (1 - sum(part for part, _ in self.ct.glow))
        self.watching = []
        for (part, tau), full in zip(self.ct.glow, glowing):
            keep = math.exp(-pose.seconds / tau)
            full += part * clean
            out += full * (1 - keep)
            self.watching.append(full * keep)
        return max(out * (1 + 3e-4 * float(rng.standard_normal())) + 200 / self.ct.cell * float(rng.standard_normal()), 1.0)


def pack(counts: np.ndarray) -> np.ndarray:
    """24 bits in 16: 4 bits of exponent, 12 of mantissa with a hidden one. Exact below 8192, then within 1 part in 8192."""
    counts = np.asarray(counts, np.uint32)
    size = np.maximum(np.floor(np.log2(np.maximum(counts, 1).astype(np.float64))).astype(np.int32) - 11, 0)
    down = np.maximum(size - 1, 0)
    return np.where(size == 0, counts, (size.astype(np.uint32) << 12) | ((counts >> down.astype(np.uint32)) & 0xFFF)).astype("<u2")


def unpack(words: np.ndarray) -> np.ndarray:
    words = np.asarray(words, np.uint32)
    size, rest = words >> 12, words & 0xFFF
    down = np.maximum(size.astype(np.int32) - 1, 0).astype(np.uint32)
    whole = np.where(size == 0, rest, (rest | 0x1000) << down).astype(np.float32)
    return whole + np.where(size > 1, ((1 << down) - 1) / 2, 0).astype(np.float32)


def settings(ct: Ct) -> dict[str, Any]:
    from dataclasses import asdict
    return asdict(ct)
