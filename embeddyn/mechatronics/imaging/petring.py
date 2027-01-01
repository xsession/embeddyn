"""A PET ring and the photons that reach it: what is counted as a pair, for a body with a tracer in it.

The ring is around x; a point of it is at (x, R cos a, R sin a). 24 modules of 27 x 38 crystals, as in the brochure of the Mediso AnyScan. A crystal's number is
``ring * 648 + place``; ``place // 27`` is its module.

Every pair is drawn by itself (Monte Carlo): where the tracer decays, how far the positron goes, two photons that are not quite opposite, what
the body lets through, how deep in the crystal they stop, when they are noticed. Three kinds of pairs come out:

* **true**: both photons came straight,
* **scattered**: one of them was turned once in the body by an electron (Klein-Nishina) and still has enough energy for the window. Pairs with
  more than one such turn are left out, so there are somewhat too few of these,
* **random**: two photons of different decays within the time window. They follow from how often each crystal counts anything.

To save time only decays with a chance to be counted are drawn, each with its true probability; the number of counts is right.

Chosen, not published for the scanner: energy and time resolution, dead time, spread of the crystals. `Ring.sees` is fitted so that the sensitivity of the product
(5.0 counts/s per kBq, NEMA) comes out.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from typing import Any, Sequence

import numpy as np

from .phantoms import Phantom
from .xray import MATERIALS

KEV = 510.999
BRANCH = 0.967                                                   # of the decays of F-18 give a positron
HALF_LIFE = 109.77 * 60                                          # s
LIGHT = 299.792458                                               # mm/ns
ELECTRON = 2.8179403                                             # fm, classical radius
_Z = {1: 1.008, 6: 12.011, 7: 14.007, 8: 15.999, 9: 18.998, 11: 22.99, 12: 24.305, 13: 26.982, 15: 30.974, 16: 32.06, 17: 35.45, 18: 39.948, 19: 39.098, 20: 40.078, 22: 47.867, 26: 55.845}
PAIR = np.dtype([("a", "<u2"), ("b", "<u2"), ("dt", "<i2"), ("kind", "u1"), ("spare", "u1")])      # dt: a's time less b's, in 10 ps; kind: 0 prompt, 1 delayed


def klein_nishina(kev: float | np.ndarray) -> np.ndarray:
    """Cross section of an electron, barn."""
    k = np.asarray(kev, float) / KEV
    one = np.log1p(2 * k)
    return 2 * math.pi * ELECTRON ** 2 / 100 * ((1 + k) / k ** 2 * (2 * (1 + k) / (1 + 2 * k) - one / k) + one / (2 * k) - (1 + 3 * k) / (1 + 2 * k) ** 2)


@lru_cache(maxsize=64)
def attenuation(material: str) -> float:
    """1/mm at 511 keV. Nearly all of it is the scattering by single electrons; the rest, below 1 % in tissue, is left out."""
    density, parts = MATERIALS[material]
    return float(density * 0.0602214 * sum(share * z / _Z[z] for z, share in parts.items()) * klein_nishina(KEV))


@dataclass(frozen=True)
class Ring:
    radius: float = 424.0                                        # mm to the crystals' faces
    modules: int = 24
    wide: int = 27                                               # crystals of a module round the ring
    rings: int = 38                                              # and along the axis
    pitch: float = 4.0                                           # mm along the axis
    deep: float = 20.0                                           # mm of LYSO
    stops: float = 0.087                                         # 1/mm in LYSO
    apart: int = 6                                               # modules between the two of a pair, at least
    window: float = 5.0                                          # ns, the whole width
    low: float = 435.0                                           # keV
    high: float = 650.0
    energy: float = 0.13                                         # FWHM of the energy, as a part of it
    timing: float = 0.6                                          # ns FWHM of a pair
    place: float = 2.0                                           # mm FWHM: which crystal of the module it was
    sees: float = 0.524                                          # of the 511 keV photons that meet a crystal's face are counted, in the window
    dead: float = 250e-9                                         # s, a module after each photon
    own: float = 45.0                                            # counts/s of a crystal in the window from its own Lu-176

    @cached_property
    def around(self) -> int:
        return self.modules * self.wide

    @cached_property
    def count(self) -> int:
        return self.around * self.rings

    @property
    def half(self) -> float:
        return self.rings * self.pitch / 2

    @property
    def depth(self) -> float:
        """mm behind the face where a photon stops on the average"""
        return 1 / self.stops - self.deep / math.expm1(self.stops * self.deep)

    @cached_property
    def places(self) -> np.ndarray:
        """Where the reconstruction puts a crystal, [crystal, 3] mm."""
        ring, place = np.divmod(np.arange(self.count), self.around)
        a = (place + 0.5) * 2 * math.pi / self.around
        r = self.radius + self.depth
        return np.stack([(ring + 0.5) * self.pitch - self.half, r * np.cos(a), r * np.sin(a)], 1).astype(np.float32)

    def module(self, crystal: np.ndarray) -> np.ndarray:
        return crystal.astype(np.int32) % self.around // self.wide

    def pairs(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        """Whether two crystals may make a pair."""
        away = np.abs(self.module(a) - self.module(b))
        return np.minimum(away, self.modules - away) >= self.apart

    @cached_property
    def partners(self) -> int:
        return self.modules - 2 * self.apart + 1

    @cached_property
    def lines(self) -> float:
        """How many lines there are, each once."""
        return self.count * self.partners * self.wide * self.rings / 2


@dataclass
class Detector:
    """What is different in each crystal and module. The reconstruction does not see this: it has the tables of the service scan."""
    ring: Ring
    gain: np.ndarray                                             # of each crystal: what it counts, about 1
    offset: np.ndarray                                           # ns, each module's clock

    @classmethod
    def make(cls, ring: Ring, seed: int = 1, spread: float = 0.08, clocks: float = 0.8) -> "Detector":
        rng = np.random.default_rng([seed, 511])
        place, ringed = np.arange(ring.wide), np.arange(ring.rings)
        edge = (1 - 0.12 * (np.abs(place - (ring.wide - 1) / 2) > ring.wide / 2 - 1.1)) [None] * (1 - 0.12 * (np.abs(ringed - (ring.rings - 1) / 2) > ring.rings / 2 - 1.1))[:, None]
        gain = np.tile(edge, (1, ring.modules)).ravel() * np.clip(rng.normal(1, spread, ring.count), 0.7, 1.2) * np.repeat(np.tile(rng.normal(1, 0.04, ring.modules), ring.rings), ring.wide)
        return cls(ring, (gain / gain.mean()).astype(np.float32), rng.normal(0, clocks, ring.modules).astype(np.float32))


@dataclass
class Volume:
    """Tracer and electrons on a grid, in the frame of the body."""
    corner: np.ndarray                                           # mm, the middle of the first cell
    cell: float
    activity: np.ndarray                                         # Bq in each cell
    mu: np.ndarray                                               # 1/mm at 511 keV
    points: tuple[tuple[tuple[float, float, float], float], ...] = ()

    @classmethod
    def of(cls, phantom: Phantom, cell: float = 4.0, long: float = 0.0) -> "Volume":
        """A phantom whose shapes have the attenuation at 511 keV. ``long``: only this far from x 0."""
        half, far = phantom.box
        half = min(half, long) if long else half
        n, m = max(1, math.ceil(half / cell)), max(1, math.ceil(min(far, 300.0) / cell))
        x, y = ((np.arange(2 * k) - k + 0.5) * cell for k in (n, m))
        activity, mu = np.empty((2 * n, 2 * m, 2 * m), np.float32), np.empty((2 * n, 2 * m, 2 * m), np.float32)
        gy, gz = np.meshgrid(y, y, indexing="ij")
        for k, at in enumerate(x):
            activity[k], mu[k] = phantom.maps(np.full_like(gy, at), gy, gz, cell)
        return cls(np.array([x[0], y[0], y[0]]), cell, activity * (cell ** 3 / 1000), mu, phantom.points)

    @cached_property
    def _full(self) -> tuple[np.ndarray, np.ndarray]:
        where = np.flatnonzero(self.activity.ravel() > 0)
        return where, self.activity.ravel()[where].astype(np.float64)

    def near(self, low: float, high: float) -> "Source":
        where, much = self._full
        x = self.corner[0] + where // (self.mu.shape[1] * self.mu.shape[2]) * self.cell
        keep = (x > low) & (x < high)
        points = [(at, a) for at, a in self.points if low < at[0] < high]
        return Source(self, where[keep], much[keep], points)

    def through(self, start: np.ndarray, way: np.ndarray, long: np.ndarray, count: int = 0) -> np.ndarray:
        """The attenuation along each way, from its start: the running sum [n, steps] when ``count`` is given, else the whole."""
        shape = np.array(self.mu.shape)
        steps = count or 48
        # only the part inside the grid
        low, high = self.corner - self.cell / 2, self.corner + (shape - 0.5) * self.cell
        safe = np.where(np.abs(way) < 1e-6, 1e-6, way)
        one, two = (low - start) / safe, (high - start) / safe
        begin, end = np.maximum(np.minimum(one, two).max(1), 0), np.minimum(np.maximum(one, two).min(1), long)
        step = np.maximum(end - begin, 0) / steps
        t = (begin[:, None] + (np.arange(steps, dtype=np.float32)[None] + 0.5) * step[:, None]).astype(np.float32)
        at = 0
        for axis in range(3):
            k = ((start[:, axis, None] - low[axis]) / self.cell + way[:, axis, None] / self.cell * t).astype(np.int32)
            at = at * int(shape[axis]) + np.clip(k, 0, int(shape[axis]) - 1)
        got = self.mu.ravel()[at]
        if count:
            return np.cumsum(got, 1) * step[:, None], begin, step
        return got.sum(1) * step


@dataclass
class Source:
    volume: Volume
    where: np.ndarray
    much: np.ndarray
    points: list[tuple[tuple[float, float, float], float]]

    @cached_property
    def total(self) -> float:
        """Bq"""
        return float(self.much.sum()) + sum(a for _, a in self.points)

    def likely(self, table: "Chances") -> tuple["Source", np.ndarray]:
        """The same places, weighed with the highest chance that a decay there is counted; and that chance for each."""
        _, m, k = self.volume.mu.shape
        c, cell = self.volume.corner, self.volume.cell
        x, y, z = c[0] + self.where // (m * k) * cell, c[1] + self.where // k % m * cell, c[2] + self.where % k * cell
        at = np.array([p for p, _ in self.points], float).reshape(-1, 3)
        chance = table.of(np.concatenate([x, at[:, 0]]), np.concatenate([np.hypot(y, z), np.hypot(at[:, 1], at[:, 2])]))
        n = len(self.where)
        return Source(self.volume, self.where, self.much * chance[:n], [(p, a * float(v)) for (p, a), v in zip(self.points, chance[n:])]), chance

    @cached_property
    def _sums(self) -> np.ndarray:
        return np.cumsum(np.concatenate([self.much, [a for _, a in self.points]]))

    def draw(self, rng: np.random.Generator, count: int) -> tuple[np.ndarray, np.ndarray]:
        """Places of decays, [count, 3] mm, and which of the source's places each is."""
        pick = np.searchsorted(self._sums, rng.random(count) * self._sums[-1])
        pick = np.minimum(pick, len(self._sums) - 1)
        out = np.empty((count, 3), np.float32)
        spread = pick < len(self.where)
        cell = self.where[pick[spread]]
        _, m, k = self.volume.mu.shape
        out[spread] = np.stack([cell // (m * k), cell // k % m, cell % k], 1) * self.volume.cell + self.volume.corner + (rng.random((len(cell), 3), np.float32) - 0.5) * self.volume.cell
        if self.points:
            out[~spread] = np.array([at for at, _ in self.points], np.float32)[pick[~spread] - len(self.where)]
        return out, pick


class Chances:
    """The highest chance of a decay at (x, distance from the axis) that both photons meet the ring, or that the first one does, over all directions round the axis."""

    def __init__(self, ring: Ring, both: bool) -> None:
        self.x, self.far = np.arange(-300, 301, 5.0), np.arange(0, 381, 10.0)
        x, far, turn = np.meshgrid(self.x, self.far, np.linspace(0, np.pi, 19), indexing="ij")
        start = np.stack([x.ravel(), far.ravel(), np.zeros(x.size)], 1).astype(np.float32)
        best = np.zeros(len(start))
        for part in np.linspace(0, 1, 9):
            _, _, chance = _aim(ring, start, turn.ravel().astype(np.float32), np.full(len(start), part, np.float32), both)
            best = np.maximum(best, chance)
        self.best = np.minimum(best.reshape(x.shape).max(2) * 1.12 + 1e-3, 1.0)

    def of(self, x: np.ndarray, far: np.ndarray) -> np.ndarray:
        i = np.clip(np.rint((x + 300) / 5).astype(int), 0, len(self.x) - 1)
        return self.best[i, np.clip(np.rint(far / 10).astype(int), 0, len(self.far) - 1)]


def _aim(r: Ring, start: np.ndarray, angle: np.ndarray, part: np.ndarray, both: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The first photon goes to a place of the ring, `angle` round it and `part` along it (0 to 1; with ``both`` along the piece from which the second photon meets the
    ring too): its way, its length, and how likely that is for a decay, for all such places together."""
    ey, ez = r.radius * np.cos(angle), r.radius * np.sin(angle)
    dy, dz, low, high = ey - start[:, 1], ez - start[:, 2], np.full(len(start), -r.half, np.float32), np.full(len(start), r.half, np.float32)
    flat = np.hypot(dy, dz)
    if both:
        behind = _to_ring(start, np.stack([np.zeros_like(dy), -dy / flat, -dz / flat], 1), r.radius) / flat
        low, high = np.maximum(low, start[:, 0] - (r.half - start[:, 0]) / behind), np.minimum(high, start[:, 0] + (r.half + start[:, 0]) / behind)
    room = np.maximum(high - low, 0)
    way = np.stack([low + part * room - start[:, 0], dy, dz], 1)
    long = np.linalg.norm(way, axis=1)
    way /= long[:, None]
    face = way[:, 1] * np.cos(angle) + way[:, 2] * np.sin(angle)
    return way.astype(np.float32), long, face * (2 * np.pi * r.radius * room) / (4 * np.pi * long ** 2)


@lru_cache(maxsize=8)
def _chances(ring: Ring, both: bool) -> Chances:
    return Chances(ring, both)


def _spin(way: np.ndarray, cosine: np.ndarray, turn: np.ndarray) -> np.ndarray:
    """Unit vectors at an angle to `way`."""
    helper = np.where(np.abs(way[:, :1]) < 0.8, np.array([[1, 0, 0]], np.float32), np.array([[0, 1, 0]], np.float32))
    side = np.cross(way, helper)
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    up = np.cross(way, side)
    sine = np.sqrt(np.maximum(1 - cosine ** 2, 0))
    return (way * cosine[:, None] + (side * np.cos(turn)[:, None] + up * np.sin(turn)[:, None]) * sine[:, None]).astype(np.float32)


def _to_ring(start: np.ndarray, way: np.ndarray, radius: float) -> np.ndarray:
    """mm to a cylinder around x, from inside"""
    a = way[:, 1] ** 2 + way[:, 2] ** 2
    b = start[:, 1] * way[:, 1] + start[:, 2] * way[:, 2]
    c = start[:, 1] ** 2 + start[:, 2] ** 2 - radius ** 2
    a = np.maximum(a, 1e-9)
    return (-b + np.sqrt(np.maximum(b * b - a * c, 0))) / a


@lru_cache(maxsize=4)
def _angles(ring: Ring) -> tuple[np.ndarray, np.ndarray, float]:
    """The turn of a scattered photon: cosines, their running share weighed with the window, and how likely one that scatters is counted, against one that did not."""
    from math import erf
    sigma = ring.energy / 2.3548
    seen = lambda e: 0.5 * (erf((ring.high - e) / (sigma * math.sqrt(KEV * e) * math.sqrt(2))) - erf((ring.low - e) / (sigma * math.sqrt(KEV * e) * math.sqrt(2))))      # noqa: E731
    cosine = np.linspace(0.3, 1, 1401)
    left = 1 / (2 - cosine)
    share = left ** 2 * (left + 1 / left - (1 - cosine ** 2)) / 2 * 2 * math.pi * ELECTRON ** 2 / 100                     # barn for each unit of the cosine
    weight = share * np.array([seen(KEV * v) for v in left]) / seen(KEV) / float(klein_nishina(KEV))
    parts = (weight[1:] + weight[:-1]) / 2 * np.diff(cosine)
    run = np.concatenate([[0], np.cumsum(parts)])
    return cosine, run / run[-1], float(run[-1])


class Counter:
    """Draws the pairs of a piece of time."""

    def __init__(self, detector: Detector, volume: Volume) -> None:
        self.ring, self.detector, self.volume = detector.ring, detector, volume
        self.top = float(detector.gain.max())

    # -- what stops where -------------------------------------------------------------------------------------------------------------
    def _stop(self, rng: np.random.Generator, start: np.ndarray, way: np.ndarray, long: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(crystal or -1, mm of the whole way) of photons that meet the ring's face after `long` mm."""
        r = self.ring
        steep = np.sqrt(way[:, 1] ** 2 + way[:, 2] ** 2)
        room = r.deep / np.maximum(steep, 0.2)
        into = -np.log1p(rng.random(len(long), np.float32) * np.expm1(-r.stops * room)) / r.stops
        at = start + way * (long + into)[:, None]
        blur = rng.normal(0, r.place / 2.3548, (2, len(long))).astype(np.float32)
        angle = np.arctan2(at[:, 2], at[:, 1]) + blur[0] / r.radius
        place = (np.floor(angle * (r.around / (2 * math.pi))).astype(np.int64)) % r.around
        row = np.floor((at[:, 0] + blur[1] + r.half) / r.pitch).astype(np.int64)
        fine = (row >= 0) & (row < r.rings) & (np.abs(start[:, 0] + way[:, 0] * long) < r.half)
        return np.where(fine, row * r.around + place, -1), long + into

    def _begin(self, rng: np.random.Generator, source: Source, chance: np.ndarray, count: int, both: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Decays from the places of `source` whose first photon (or both) meet the ring: where, the way, its length."""
        start, pick = source.draw(rng, count)
        start += (rng.exponential(0.35, (count, 1)) * _even(rng, count)).astype(np.float32)                     # how far the positron goes
        way, long, real = _aim(self.ring, start, rng.random(count, np.float32) * np.float32(2 * np.pi), rng.random(count, np.float32), both)
        keep = rng.random(count) * chance[pick] < real
        return start[keep], way[keep], long[keep]

    def _pair(self, a: np.ndarray, b: np.ndarray, dt: np.ndarray, rng: np.random.Generator, clock: np.ndarray) -> np.ndarray:
        """As the electronics write it: with the module's clocks and their corrections; pairs outside the window are lost."""
        r = self.ring
        wrong = self.detector.offset - clock
        dt = dt + wrong[r.module(a)] - wrong[r.module(b)] + rng.normal(0, r.timing / 2.3548, len(a))
        keep = (np.abs(dt) < r.window / 2) & r.pairs(a, b)
        swap = rng.random(len(a)) < 0.5                          # which one is called a says nothing
        out = np.zeros(int(keep.sum()), PAIR)
        first, second, when = np.where(swap, b, a)[keep], np.where(swap, a, b)[keep], np.where(swap, -dt, dt)[keep]
        out["a"], out["b"], out["dt"] = first, second, np.rint(when * 100)
        return out

    def straight(self, rng: np.random.Generator, source: Source, seconds: float, alive: np.ndarray, clock: np.ndarray, sees: np.ndarray) -> np.ndarray:
        r, out, top = self.ring, [], float(sees.max())
        source, chance = source.likely(_chances(r, True))
        left = rng.poisson(source.total * BRANCH * seconds * (r.sees * top) ** 2)
        while left > 0:
            n = min(left, 200_000)
            left -= n
            start, way, long = self._begin(rng, source, chance, n, True)
            back = -way + rng.normal(0, 0.5 / 57.2958 / 2.3548, way.shape).astype(np.float32)                  # 0.5 degrees FWHM from opposite
            back /= np.linalg.norm(back, axis=1, keepdims=True)
            other = _to_ring(start, back, r.radius)
            keep = np.abs(start[:, 0] + back[:, 0] * other) < r.half
            start, way, long, back, other = (v[keep] for v in (start, way, long, back, other))
            a, far_a = self._stop(rng, start, way, long)
            b, far_b = self._stop(rng, start, back, other)
            keep = (a >= 0) & (b >= 0)
            keep[keep] = r.pairs(a[keep], b[keep])
            keep[keep] = rng.random(int(keep.sum())) < sees[a[keep]] * sees[b[keep]] * alive[r.module(a[keep])] * alive[r.module(b[keep])] / top ** 2
            start, way, long, back, other, a, b, far_a, far_b = (v[keep] for v in (start, way, long, back, other, a, b, far_a, far_b))
            keep = rng.random(len(a)) < np.exp(-self.volume.through(start, way, long) - self.volume.through(start, back, other))
            out.append(self._pair(a[keep], b[keep], (far_a - far_b)[keep] / LIGHT, rng, clock))
        return np.concatenate(out) if out else np.zeros(0, PAIR)

    def scattered(self, rng: np.random.Generator, source: Source, seconds: float, alive: np.ndarray, clock: np.ndarray, sees: np.ndarray) -> np.ndarray:
        """One photon straight, the other one turned once. Either may be the turned one: twice."""
        r, out = self.ring, []
        cosines, run, counted = _angles(r)
        top = float(sees.max())
        most = 0.9                                               # a photon that crosses the body is turned at most this often
        source, chance = source.likely(_chances(r, False))
        left = rng.poisson(2 * source.total * BRANCH * seconds * (r.sees * top) ** 2 * most * counted)
        while left > 0:
            n = min(left, 200_000)
            left -= n
            start, way, long = self._begin(rng, source, chance, n, False)
            a, far_a = self._stop(rng, start, way, long)
            keep = a >= 0
            keep[keep] = rng.random(int(keep.sum())) < sees[a[keep]] * alive[r.module(a[keep])] / top
            start, way, long, a, far_a = (v[keep] for v in (start, way, long, a, far_a))
            run2, begin, step = self.volume.through(start, -way, np.full(len(way), 1e4), 48)
            whole = run2[:, -1]
            turned = -np.expm1(-whole)
            keep = rng.random(len(turned)) * most < turned
            start, way, long, a, far_a, run2, begin, step, turned = (v[keep] for v in (start, way, long, a, far_a, run2, begin, step, turned))
            depth = -np.log1p(-rng.random(len(turned)) * turned)
            k = (run2 < depth[:, None]).sum(1)
            went = begin + (np.minimum(k, 47) + rng.random(len(k))) * step
            at = start - way * went[:, None].astype(np.float32)
            keep = at[:, 1] ** 2 + at[:, 2] ** 2 < (r.radius - 5) ** 2
            start, way, long, a, far_a, at, went = (v[keep] for v in (start, way, long, a, far_a, at, went))
            cosine = np.interp(rng.random(len(at)), run, cosines)
            on = _spin(-way, cosine, rng.random(len(at)) * 2 * np.pi)
            other = _to_ring(at, on, r.radius)
            b, far_b = self._stop(rng, at, on, other)
            keep = b >= 0
            keep[keep] = r.pairs(a[keep], b[keep])
            keep[keep] = rng.random(int(keep.sum())) < sees[b[keep]] * alive[r.module(b[keep])] / top
            start, way, long, at, on, other, cosine, went, a, b, far_a, far_b = (v[keep] for v in (start, way, long, at, on, other, cosine, went, a, b, far_a, far_b))
            harder = klein_nishina(KEV / (2 - cosine)) / float(klein_nishina(KEV))                                   # a weaker photon is stopped a little more
            keep = rng.random(len(a)) < np.exp(-self.volume.through(start, way, long) - self.volume.through(at, on, other) * harder)
            out.append(self._pair(a[keep], b[keep], (far_a - far_b - went)[keep] / LIGHT, rng, clock))
        return np.concatenate(out) if out else np.zeros(0, PAIR)

    def singles(self, rng: np.random.Generator, source: Source, sees: np.ndarray, count: int = 250_000) -> np.ndarray:
        """Counts/s of each crystal without dead time: from the tracer, straight or turned once, and from the crystals themselves. The pattern is drawn, then evened out over neighbours."""
        r = self.ring
        got = np.zeros((r.rings, r.around))
        cosines, run, counted = _angles(r)
        if source.total:
            start, _ = source.draw(rng, count)
            way, long, chance = _aim(r, start, rng.random(count, np.float32) * np.float32(2 * np.pi), rng.random(count, np.float32), False)
            a, _ = self._stop(rng, start, way, long)
            weight = np.where(a >= 0, chance, 0) * np.exp(-self.volume.through(start, way, long))
            got += np.bincount(np.maximum(a, 0), weight, r.count).reshape(got.shape)
            # turned once: it goes off anywhere, and the turn is forced
            way = _even(rng, count).astype(np.float32)
            run2, begin, step = self.volume.through(start, way, np.full(count, 1e4), 48)
            turned = -np.expm1(-run2[:, -1])
            depth = -np.log1p(-rng.random(count) * turned)
            went = begin + (np.minimum((run2 < depth[:, None]).sum(1), 47) + 0.5) * step
            at = start + way * went[:, None].astype(np.float32)
            on = _spin(way, np.interp(rng.random(count), run, cosines), rng.random(count) * 2 * np.pi)
            b, _ = self._stop(rng, at, on, _to_ring(at, on, r.radius))
            weight = np.where((b >= 0) & (np.hypot(at[:, 1], at[:, 2]) < r.radius), turned * counted, 0) * np.exp(-self.volume.through(at, on, np.full(count, 1e4)))
            got += np.bincount(np.maximum(b, 0), weight, r.count).reshape(got.shape)
            got *= source.total * BRANCH * 2 / count * r.sees
        from scipy.ndimage import gaussian_filter1d
        got = gaussian_filter1d(gaussian_filter1d(got, 4, axis=0, mode="nearest"), 12, axis=1, mode="wrap")
        return got.ravel() * sees + r.own

    def randoms(self, rng: np.random.Generator, singles: np.ndarray, seconds: float) -> np.ndarray:
        """Two photons that have nothing to do with each other, within the window."""
        r, run = self.ring, np.cumsum(singles)
        n = rng.poisson(run[-1] ** 2 / 2 * 2 * (r.window / 2) * 1e-9 * seconds * 1.0)
        out = np.zeros(n, PAIR)
        out["a"], out["b"] = (np.minimum(np.searchsorted(run, rng.random(n) * run[-1]), r.count - 1) for _ in range(2))
        out["dt"] = np.rint((rng.random(n) - 0.5) * r.window * 100)
        return out[r.pairs(out["a"], out["b"])]

    def alive(self, singles: np.ndarray) -> np.ndarray:
        """Part of the time in which each module can count."""
        r = self.ring
        rate = np.bincount(r.module(np.arange(r.count)), singles, r.modules)
        return np.exp(-rate * r.dead)

    def count(self, rng: np.random.Generator, source: Source, seconds: float, clock: Sequence[float] | np.ndarray, silent: Sequence[int] = (), quiet: np.ndarray | None = None,
              singles: np.ndarray | None = None) -> tuple[np.ndarray, dict[str, Any]]:
        """All pairs of `seconds`, prompt and delayed, mixed; and what the counters say. ``clock``: the electronics' table of the modules' clocks, ns; ``silent``: modules without
        data; ``quiet``: of each module, how much it counts against its usual."""
        r, clock = self.ring, np.asarray(clock, np.float32)
        sees = self.detector.gain.copy()
        each = np.ones(r.modules, np.float32) if quiet is None else np.asarray(quiet, np.float32).copy()
        each[list(silent)] = 0
        sees *= each[r.module(np.arange(r.count))]
        singles = (self.singles(rng, source, sees) if singles is None else singles) * (each > 0)[r.module(np.arange(r.count))]
        alive = self.alive(singles)
        counted = singles * alive[r.module(np.arange(r.count))]
        both = [self.straight(rng, source, seconds, alive, clock, sees), self.scattered(rng, source, seconds, alive, clock, sees), self.randoms(rng, counted, seconds), self.randoms(rng, counted, seconds)] \
            if source.total else [np.zeros(0, PAIR), np.zeros(0, PAIR), self.randoms(rng, counted, seconds), self.randoms(rng, counted, seconds)]
        both[3]["kind"] = 1
        events = np.concatenate(both)
        rng.shuffle(events)
        return events, {"trues": len(both[0]), "scattered": len(both[1]), "randoms": len(both[2]), "delayed": len(both[3]),
                        "singles": np.bincount(r.module(np.arange(r.count)), counted, r.modules), "alive": alive}


def _even(rng: np.random.Generator, count: int) -> np.ndarray:
    """Unit vectors in all directions alike."""
    x, a = rng.random(count) * 2 - 1, rng.random(count) * 2 * np.pi
    s = np.sqrt(1 - x * x)
    return np.stack([x, s * np.cos(a), s * np.sin(a)], 1)


def without_blur(ring: Ring) -> Ring:
    return replace(ring, place=0.01, timing=0.01)
