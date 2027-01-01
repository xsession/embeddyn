"""From the list of pairs of a PET scan to an image in Bq/ml.

Ordered-subsets expectation maximisation on the list itself (Shepp and Vardi 1982, Hudson and Larkin 1994, in its list-mode form): each pair is a line; Joseph's
method (1982) says how much of each cell lies on it. What the reconstruction knows comes from the scanner's reports and tables: which crystals, how long, where the
table was said to be, how much each crystal usually counts, how long each module was busy, the delayed pairs, and a map of attenuation from a CT.

* randoms: from the delayed pairs, which can only be random,
* scatter: from a simulation of the first image with the map (petring.py). The scan was made with the same kind of simulation, so here the correction works better than in reality; pairs that
  are turned twice are missing in both,
* the image is in the frame of the CT: what the controllers say about table and sag is taken off each line.
"""
from __future__ import annotations

import math
import pickle
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d

from . import workers as processes
from .petring import BRANCH, HALF_LIFE, LIGHT, Counter, Detector, Ring, Volume

CHUNK = 16_000


@dataclass
class Table:
    """What the service scan found: how much each crystal counts (1: the average), and each module's clock, ns."""
    gain: np.ndarray
    clock: np.ndarray


@dataclass
class Bed:
    """One place of the table, as the controllers report it."""
    seconds: float
    start: float                                                 # s since the beginning of the scan
    alive: np.ndarray                                            # of each module
    shift: tuple[float, float, float]                            # mm: what to add to a place in the CT's image to get it in the ring
    pairs: np.ndarray                                            # PAIR, prompt and delayed

    @property
    def weight(self) -> float:
        """Seconds, of the activity at the beginning"""
        k = math.log(2) / HALF_LIFE
        return self.seconds * math.exp(-k * self.start) * (-math.expm1(-k * self.seconds) / (k * self.seconds))


@dataclass
class Grid:
    corner: np.ndarray                                           # mm, the middle of the first cell, in the frame of the CT
    cell: float
    shape: tuple[int, int, int]

    @property
    def places(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return tuple(float(self.corner[k]) + np.arange(self.shape[k]) * self.cell for k in range(3))      # type: ignore[return-value]


@dataclass
class PetImage:
    values: np.ndarray                                           # Bq/ml at the beginning of the scan, [x, y, z]
    grid: Grid
    about: dict[str, Any] = field(default_factory=dict)

    @property
    def places(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return self.grid.places


def service(detector: Detector, seed: int = 1, counts: float = 2e8) -> Table:
    """A ring of tracer without a body turns in the scanner: every crystal should count alike. Here the counts of each crystal are drawn, not
    each pair; the clocks are found to 20 ps."""
    r, rng = detector.ring, np.random.default_rng([seed, 68])
    module, gain = r.module(np.arange(r.count)), detector.gain.astype(float)
    away = np.abs(np.arange(r.modules)[:, None] - np.arange(r.modules)[None])
    partner = np.minimum(away, r.modules - away) >= r.apart
    seen = lambda g: g * (partner @ np.bincount(module, g, r.modules))[module]      # noqa: E731
    expected = seen(gain)
    got = rng.poisson(expected / expected.sum() * counts * 2).astype(float)
    found = np.ones(r.count)
    for _ in range(20):
        now = seen(found)
        found *= np.sqrt(got / got.sum() / (now / now.sum()))
        found /= found.mean()
    clock = detector.offset + rng.normal(0, 0.02, r.modules)
    return Table(found.astype(np.float32), clock.astype(np.float32))


# -- a line through the cells ------------------------------------------------------------------------------------------------------------------------
def _lines(one: np.ndarray, two: np.ndarray, grid: Grid) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """For each group of lines (which, cells [4, n, planes], weights [4, n, planes] in mm, place along the line in mm from its middle)."""
    way = two - one
    long = np.linalg.norm(way, axis=1)
    flat, out = np.abs(way[:, 1]) > np.abs(way[:, 2]), []
    stride = (grid.shape[1] * grid.shape[2], grid.shape[2], 1)
    for main, other, which in ((1, 2, np.flatnonzero(flat)), (2, 1, np.flatnonzero(~flat))):
        if not len(which):
            continue
        p, w = one[which], way[which]
        planes = (float(grid.corner[main]) + np.arange(grid.shape[main]) * grid.cell).astype(np.float32)
        t = (planes[None] - p[:, main, None]) / w[:, main, None]
        u = (p[:, other, None] - float(grid.corner[other]) + t * w[:, other, None]) / grid.cell
        v = (p[:, 0, None] - float(grid.corner[0]) + t * w[:, 0, None]) / grid.cell
        i, j = np.floor(u).astype(np.int32), np.floor(v).astype(np.int32)
        fine = (i >= 0) & (i < grid.shape[other] - 1) & (j >= 0) & (j < grid.shape[0] - 1)
        u -= i
        v -= j
        step = (grid.cell * long[which] / np.abs(w[:, main])).astype(np.float32)[:, None] * fine
        np.multiply(i, fine, out=i)
        np.multiply(j, fine, out=j)
        first = i * stride[other] + j * stride[0] + np.arange(grid.shape[main], dtype=np.int32)[None] * stride[main]
        cells = [first, first + stride[other], first + stride[0], first + stride[other] + stride[0]]
        a, b = step * (1 - v), step * v
        out.append((which, cells, [a * (1 - u), a * u, b * (1 - u), b * u], (t - 0.5) * long[which][:, None]))
    return out


def _along(lines: list, image: np.ndarray, count: int) -> np.ndarray:
    out, flat = np.zeros(count, np.float32), image.ravel()
    for which, cells, weights, _ in lines:
        out[which] = sum((flat[c] * w).sum(1) for c, w in zip(cells, weights))
    return out


def _back(lines: list, value: np.ndarray, size: int) -> np.ndarray:
    out = np.zeros(size)
    for which, cells, weights, _ in lines:
        for c, w in zip(cells, weights):
            out += np.bincount(c.ravel(), (w * value[which, None]).ravel(), size)
    return out


def _timed(lines: list, when: np.ndarray, sigma: float) -> list:
    """The weights with the time of flight: `when` is how far the decay was from the middle of the line towards the second crystal, mm. The bell has the height 1 / (its width) so that its sum over the
    line is 1 mm per mm, as without it."""
    out = []
    for which, cells, weights, at in lines:
        bell = np.exp(-0.5 * ((at - when[which, None]) / sigma) ** 2).astype(np.float32)
        out.append((which, cells, [w * bell for w in weights], at))
    return out


# -- what the workers do ---------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Plan:
    """Everything that stays the same; it lies in a file, and each process reads it once."""
    ring: Ring
    grid: Grid
    table: Table
    shifts: np.ndarray                                           # [bed, 3]
    alive: np.ndarray                                            # [bed, module]
    weight: np.ndarray                                           # s, [bed]
    mu: np.ndarray                                               # 1/mm at 511 keV on the grid
    timed: float = 0.0                                           # mm, sigma of the time of flight; 0: not used

    def ends(self, a: np.ndarray, b: np.ndarray, bed: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        places = self.ring.places
        return places[a] - self.shifts[bed], places[b] - self.shifts[bed]

    def chance(self, a: np.ndarray, b: np.ndarray, bed: np.ndarray) -> np.ndarray:
        """Expected counts of a line for 1 Bq/mm3 along 1 mm of it, without attenuation: two faces that see each other."""
        r = self.ring
        p, q = r.places[a], r.places[b]
        scale = r.radius / (r.radius + r.depth)
        way = (q - p) * np.array([1, scale, scale], np.float32)
        far = (way ** 2).sum(1)
        out = -(way[:, 1] * q[:, 1] + way[:, 2] * q[:, 2]) * (way[:, 1] * p[:, 1] + way[:, 2] * p[:, 2]) / (far * (r.radius + r.depth) ** 2)       # both cosines
        size = r.pitch * 2 * math.pi * r.radius / r.around
        module = r.module
        return (2 * size ** 2 / (4 * math.pi) * out / far * BRANCH * r.sees ** 2 * self.table.gain[a] * self.table.gain[b] * self.weight[bed] * self.alive[bed, module(a)] * self.alive[bed, module(b)]).astype(np.float32)


@lru_cache(maxsize=1)
def _plan(folder: str) -> Plan:
    return pickle.loads((Path(folder) / "plan.pickle").read_bytes())


@lru_cache(maxsize=1)
def _events(folder: str) -> tuple[np.ndarray, ...]:
    return tuple(np.load(Path(folder) / f"{name}.npy", mmap_mode="r") for name in ("a", "b", "bed", "when", "background"))


def _sensitivity(folder: str, seed: int, bed: int, count: int) -> np.ndarray:
    """Expected counts for 1 Bq/mm3 in each cell: from lines drawn evenly from all that there are."""
    plan, size = _plan(folder), math.prod(_plan(folder).grid.shape)
    r, rng, out = plan.ring, np.random.default_rng([seed, bed, 7]), np.zeros(size)
    for start in range(0, count, CHUNK):
        n = min(CHUNK, count - start)
        a = rng.integers(0, r.count, n)
        module = (r.module(a) + r.apart + rng.integers(0, r.partners, n)) % r.modules
        b = rng.integers(0, r.rings, n) * r.around + module * r.wide + rng.integers(0, r.wide, n)
        beds = np.full(n, bed)
        lines = _lines(*plan.ends(a, b, beds), plan.grid)
        out += _back(lines, plan.chance(a, b, beds) * np.exp(-_along(lines, plan.mu, n)), size)
    return (out * (r.lines / count)).astype(np.float32)


def _weaken(folder: str, begin: int, end: int) -> np.ndarray:
    """Of each pair's line: expected counts for 1 Bq/mm3 along 1 mm."""
    plan, (a, b, bed, _, _) = _plan(folder), _events(folder)
    out = np.empty(end - begin, np.float32)
    for k in range(begin, end, CHUNK):
        part = slice(k, min(k + CHUNK, end))
        ends = plan.ends(a[part], b[part], bed[part])
        out[k - begin:part.stop - begin] = plan.chance(a[part], b[part], bed[part]) * np.exp(-_along(_lines(*ends, plan.grid), plan.mu, part.stop - k))
    return out


def _improve(folder: str, begin: int, end: int, subset: int, subsets: int, image: np.ndarray) -> np.ndarray:
    plan, (a, b, bed, when, background) = _plan(folder), _events(folder)
    size, out = image.size, np.zeros(image.size)
    first = begin + (subset - begin) % subsets
    for k in range(first, end, CHUNK * subsets):
        part = slice(k, min(k + CHUNK * subsets, end), subsets)
        lines = _lines(*plan.ends(a[part], b[part], bed[part]), plan.grid)
        n = len(a[part])
        if plan.timed:
            lines = _timed(lines, when[part], plan.timed)
        there = _along(lines, image, n) + background[part]
        out += _back(lines, np.where(there > 1e-12, 1 / np.maximum(there, 1e-12), 0).astype(np.float32), size)
    return out.astype(np.float32)


AWAY, LATE = 8, 40                                               # classes of a line by its distance from the body's middle, 25 mm each; and bins of 20 mm along it for the time of flight


def _late(plan: Plan, a: np.ndarray, b: np.ndarray, bed: np.ndarray, when: np.ndarray, middle: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(class of the line, where the pair seems to come from along it, in bins; `middle` (y, z) of the tracer is in the middle bin)."""
    p, q = (v[:, 1:] for v in plan.ends(a, b, bed))
    way, mid = q - p, (p + q) / 2 - middle
    flat = np.linalg.norm(way, axis=1)
    long = np.linalg.norm(np.subtract(*plan.ends(b, a, bed)), axis=1)
    nearest = -(mid * way).sum(1) / flat ** 2 * long
    aside = np.abs(mid[:, 0] * way[:, 1] - mid[:, 1] * way[:, 0]) / flat
    return np.minimum(aside // 25, AWAY - 1).astype(int), np.clip((when - nearest) / 20 + LATE / 2, 0, LATE - 1).astype(int)


def _middle(plan: Plan, image: np.ndarray) -> np.ndarray:
    flat, (_, y, z) = image.sum(0), plan.grid.places
    return np.array([flat.sum(1) @ y, flat.sum(0) @ z]) / max(float(flat.sum()), 1e-30)


def _scatter(folder: str, image: np.ndarray, bed: int, seconds: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Pairs with one turned photon that this image would give, with the scanner's own tables: counts in coarse bins of lines, and [class, bin] of the time of flight."""
    plan = _plan(folder)
    g = plan.grid
    image = image.copy()
    image[:5], image[-5:] = image[2:8].mean(0), image[-8:-2].mean(0)
    more = round(100 / g.cell)                                   # the body goes on beyond the image, and photons from there are turned into the ring: as if the end slices were repeated
    longer = lambda v: np.pad(v, ((more, more), (0, 0), (0, 0)), mode="edge")      # noqa: E731
    volume = Volume((g.corner + plan.shifts[bed] - np.array([more * g.cell, 0, 0])).astype(np.float32), g.cell, longer(image) * g.cell ** 3, longer(plan.mu))
    detector = Detector(plan.ring, plan.table.gain, np.zeros(plan.ring.modules, np.float32))
    pairs = Counter(detector, volume).scattered(np.random.default_rng([seed, bed, 9]), volume.near(-300, 300), seconds, plan.alive[bed], detector.offset, detector.gain)
    kind, late = _late(plan, pairs["a"], pairs["b"], np.full(len(pairs), bed), pairs["dt"] * (0.01 * LIGHT / 2), _middle(plan, image))
    return np.bincount(_coarse(plan.ring, pairs["a"], pairs["b"]), minlength=BINS), np.bincount(kind * LATE + late, minlength=AWAY * LATE)


ROUND, ALONG = 72, 10                                            # coarse bins of a crystal: round the ring and along it
BINS = (ROUND * ALONG) ** 2


def _coarse(ring: Ring, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    def bin_(c: np.ndarray) -> np.ndarray:
        row, place = np.divmod(c.astype(np.int64), ring.around)
        return place * ROUND // ring.around * ALONG + row * ALONG // ring.rings
    return bin_(a) * ROUND * ALONG + bin_(b)


def _smooth(bins: np.ndarray) -> np.ndarray:
    out = bins.reshape(ROUND, ALONG, ROUND, ALONG).astype(np.float32)
    out = (out + out.transpose(2, 3, 0, 1)) / 2                  # which one is called a says nothing
    for axis in range(4):
        out = gaussian_filter1d(out, 1.3 if axis % 2 else 1.6, axis=axis, mode="constant" if axis % 2 else "wrap")
    return out.ravel()


def randoms(ring: Ring, table: Table, bed: Bed) -> np.ndarray:
    """u of each crystal: the expected randoms of a line are u[a] u[b]. From the delayed pairs, for each module and ring of crystals together."""
    delayed = bed.pairs[bed.pairs["kind"] == 1]
    crystal = np.arange(ring.count)
    group = ring.module(crystal) * ring.rings + crystal // ring.around
    alive = np.bincount(group, table.gain, ring.modules * ring.rings)
    got = (np.bincount(group[delayed["a"]], minlength=len(alive)) + np.bincount(group[delayed["b"]], minlength=len(alive))).astype(float)
    away = np.abs(np.arange(ring.modules)[:, None] - np.arange(ring.modules)[None])
    partner = np.minimum(away, ring.modules - away) >= ring.apart
    u = np.full(len(alive), math.sqrt(max(got.sum(), 1e-9) / ring.lines / 2) * 1.0) * alive
    for _ in range(30):
        others = np.repeat(partner @ u.reshape(ring.modules, -1).sum(1), ring.rings)
        u = np.sqrt(u * got / np.maximum(others, 1e-12))
    return (u / np.maximum(alive, 1e-9))[group].astype(np.float32) * table.gain


def _turned(pool: Any, folder: str, plan: Plan, beds: Sequence[Bed], image: np.ndarray, trues: float, wanted: float, a: np.ndarray, b: np.ndarray, bed: np.ndarray, when: np.ndarray, seed: int) -> tuple[np.ndarray, float]:
    """(expected scattered counts of each pair's line, their part of all that are not random). `image` gives `trues` straight pairs; with its scattered ones it has to give `wanted`."""
    part = min(1.0, 300_000 / max(0.3 * trues, 1))
    jobs = [(k, n) for k in range(len(beds)) for n in range(PIECES)]
    got = list(pool.map(_scatter, [folder] * len(jobs), [image] * len(jobs), [k for k, _ in jobs], [beds[k].weight * part / PIECES for k, _ in jobs], [seed * 100 + n for _, n in jobs]))
    crystal, out, total = np.arange(plan.ring.count), np.zeros(len(a), np.float32), 0.0
    row, place = np.divmod(crystal, plan.ring.around)
    group = place * ROUND // plan.ring.around * ALONG + row * ALONG // plan.ring.rings
    module = np.arange(ROUND) * plan.ring.modules // ROUND
    away = np.abs(module[:, None] - module[None])
    fine = np.repeat(np.repeat(np.minimum(away, plan.ring.modules - away) >= plan.ring.apart, ALONG, 0), ALONG, 1)
    for k in range(len(beds)):
        counts = sum(g for (n, _), (g, _) in zip(jobs, got) if n == k) / part
        total += float(counts.sum())
        gain = np.bincount(group, plan.table.gain * plan.alive[k][plan.ring.module(crystal)], ROUND * ALONG)
        lines = _smooth((np.outer(gain, gain) * fine).ravel())
        each = 2 * _smooth(counts) / np.maximum(lines, 1e-6 * lines.max())
        here = bed == k
        out[here] = each[_coarse(plan.ring, a[here], b[here])] * (plan.table.gain[a[here]] * plan.table.gain[b[here]] * plan.alive[k][plan.ring.module(a[here])] * plan.alive[k][plan.ring.module(b[here])])
    if plan.timed:                                               # they do not come evenly over the time window, but from about where the body is
        times = gaussian_filter1d(sum(t for _, t in got).reshape(AWAY, LATE).astype(float), 1.0, axis=1) + 1e-3
        times /= times.sum(1, keepdims=True) * 20
        out *= (math.sqrt(2 * math.pi) * plan.timed * times[_late(plan, a, b, bed, when, _middle(plan, image))]).astype(np.float32)
    scale = wanted / max(trues + total, 1)
    return out * scale, total / max(trues + total, 1)


PIECES = 6                                                       # of the work, whatever the number of processes: the image is the same on every computer


# -- the whole ------------------------------------------------------------------------------------------------------------------------------------------------
def reconstruct(ring: Ring, table: Table, beds: Sequence[Bed], mu: np.ndarray, grid: Grid, iterations: int = 4, subsets: int = 24, smooth: float = 5.0, scatter: bool = True, random: bool = True, timing: float = 0.0,
                corrected: bool = True, seed: int = 1, workers: int = 0, lines: int = 2_400_000, work: Path | None = None, progress: Callable[[float], None] | None = None) -> PetImage:
    """``mu``: 1/mm at 511 keV on the grid; ``timing``: ns FWHM of the time of flight, 0: it is not used; ``corrected``: False leaves the map out, ``random`` and ``scatter`` these corrections;
    ``work``: where the files between the processes go."""
    count, tell = workers or processes.spare(0.7), progress or (lambda _: None)
    prompt = [b.pairs[b.pairs["kind"] == 0] for b in beds]
    pairs, bed = np.concatenate(prompt), np.repeat(np.arange(len(beds), dtype=np.uint8), [len(p) for p in prompt])
    if not len(pairs):
        raise ValueError("no pairs were counted")
    order = np.random.default_rng([seed, 3]).permutation(len(pairs))                                    # each subset holds pairs of all beds
    pairs, bed = pairs[order], bed[order]
    a, b = pairs["a"].astype(np.int32), pairs["b"].astype(np.int32)
    sigma = timing / 2.3548 * LIGHT / 2
    plan = Plan(ring, grid, table, np.array([one.shift for one in beds], np.float32), np.stack([one.alive for one in beds]).astype(np.float32), np.array([one.weight for one in beds], np.float32),
                (mu if corrected else np.zeros_like(mu)).astype(np.float32), sigma)
    by_chance = np.zeros(len(pairs), np.float32)
    if random:
        each = np.stack([randoms(ring, table, one) for one in beds])
        by_chance = each[bed, a] * each[bed, b]
    delayed = sum(int((one.pairs["kind"] == 1).sum()) for one in beds) if random else 0
    flat = math.sqrt(2 * math.pi) * sigma / (ring.window * LIGHT / 2) if timing else 1.0                  # with the time of flight chance pairs are spread over the whole window
    with tempfile.TemporaryDirectory(prefix="pet-", dir=work) as folder, processes.pool(count) as pool:
        for name, values in (("a", a), ("b", b), ("bed", bed), ("when", (pairs["dt"] * (0.01 * LIGHT / 2)).astype(np.float32)), ("background", by_chance)):
            np.save(Path(folder) / f"{name}.npy", values)
        (Path(folder) / "plan.pickle").write_bytes(pickle.dumps(plan))
        jobs = [(k, n) for k in range(len(beds)) for n in range(PIECES)]
        sees = sum(pool.map(_sensitivity, [folder] * len(jobs), [seed * 100 + n for _, n in jobs], [k for k, _ in jobs], [lines // PIECES] * len(jobs))) / PIECES
        sees = gaussian_filter(sees.reshape(grid.shape), 1.5, mode="nearest")
        tell(0.15)
        cuts = np.linspace(0, len(pairs), PIECES * 2 + 1).astype(int).tolist()
        parts = list(zip(cuts[:-1], cuts[1:]))
        chance = np.maximum(np.concatenate(list(pool.map(_weaken, [folder] * len(parts), *zip(*parts)))), 1e-30)
        background = np.load(Path(folder) / "background.npy", mmap_mode="r+")                             # the workers see the same memory
        background[:] = by_chance / chance * flat
        background.flush()
        usable, share = sees > 1e-3 * sees.max(), 0.0
        image = np.where(usable, max(len(pairs) - delayed, 1) / float(sees[usable].sum()), 0).astype(np.float32)
        for n in range(iterations):
            for subset in range(subsets):
                better = sum(pool.map(_improve, [folder] * len(parts), *zip(*parts), [subset] * len(parts), [subsets] * len(parts), [image] * len(parts)))
                image = np.where(usable, image * better.reshape(grid.shape) * subsets / np.maximum(sees, 1e-30), 0).astype(np.float32)
            if n == 0 and scatter and corrected:
                turned, share = _turned(pool, folder, plan, beds, gaussian_filter(image, 1.5), float((image * sees).sum()), len(pairs) - delayed, a, b, bed, pairs["dt"] * (0.01 * LIGHT / 2), seed)
                background[:] = (by_chance * flat + turned) / chance
                background.flush()
                image *= 1 - share
            tell(0.2 + 0.8 * (n + 1) / iterations)
        del background
        middle = np.quantile(sees, 0.9, axis=(1, 2), keepdims=True)                                     # the outermost slices have too few lines for a number. They are left out only now:
        image = np.where(middle > 0.15 * middle.max(), image, 0).astype(np.float32)                    # what was counted there would be put into their neighbours otherwise
    values = gaussian_filter(image * 1000, smooth / 2.3548 / grid.cell) if smooth else image * 1000
    return PetImage(values.astype(np.float32), grid, {"iterations": iterations, "subsets": subsets, "smooth_mm": smooth, "prompts": len(pairs), "delayed": delayed, "scatter_share": round(share, 4),
                                                      "attenuation": corrected, "time_of_flight_ns": timing})
