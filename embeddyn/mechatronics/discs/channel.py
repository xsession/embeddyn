"""From the laser to the bits: how marks come into the layer, and what a spot of light makes of them again.

Writing: a focused laser that moves along the track heats a thin layer. Where it was hotter than the layer bears, there is a mark; so
the edges of a mark depend on the power, on the speed, and on the heat that the marks before it left behind. The drive's *write
strategy* moves the laser's edges so that at the right power each mark gets its length. Reading: the light sees the marks through its
lens (diffraction, and what defocus, tilt and a wrong cover thickness do to it), a part of it is lost in dirt and scratches, noise comes
on top. Then the drive's part: level control, equalizer, slicer or Viterbi detector. The bits that come out go to the real decoders."""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from . import bd, cd, dvd
from .media import BD, CD, Family, Medium, medium

CODES = {"cd": cd, "dvd": dvd, "bd": bd}
FINE = 8                                           # steps in a channel bit
SPREAD, COOLING = {"cd": 2.2e-7, "dvd": 2.2e-7, "bd": 0.6e-7}, {"cd": 28e-9, "dvd": 28e-9, "bd": 8e-9}      # m2/s along the layer, seconds until the heat has left it
PEAK = {"cd": 1.55, "dvd": 1.55, "bd": 1.30}       # how far over its limit a mark gets hot at the right power
SHORT, LONG = 2, 12                                # the marks and spaces of the strategy's table
N16 = 1.55                                         # index of the cover


# -- writing ----------------------------------------------------------------------------------------------------------------------------
@lru_cache(maxsize=64)
def _heat(key: str, speed: float) -> np.ndarray:
    """How warm a place gets by a short pulse of light: [offset of the time looked at][laser's place minus this place]."""
    m, f = medium(key), medium(key).family
    sigma, cell, tick = 0.217 * f.wavelength / f.aperture * 1e-9, m.cell * 1e-9, 1 / (f.clock * speed)
    reach = 30 * FINE
    ahead = np.arange(-reach, reach + 1) / FINE                       # laser at place - ahead
    out = []
    for offset in np.arange(-1.0, 5.01, 1 / FINE):
        age = (offset + ahead) * tick                                 # since that pulse
        wide = sigma ** 2 + 2 * SPREAD[f.key] * np.maximum(age, 0)
        out.append(np.where(age >= 0, np.exp(-(ahead * cell) ** 2 / (2 * wide) - np.maximum(age, 0) / COOLING[f.key]) / wide * sigma ** 2, 0) * tick / FINE)
    return np.array(out)


@lru_cache(maxsize=4)
def _kernels(key: str, speed: float) -> np.ndarray:
    """The same as one matrix: [laser's place][offset, place]."""
    heat, size, reach = _heat(key, speed), 38 * FINE, 30 * FINE
    index = np.arange(size)[:, None] - np.arange(size)[None]              # place minus laser
    rows = np.where(np.abs(index) <= reach, heat[:, np.clip(index + reach, 0, 2 * reach)], 0)
    return np.ascontiguousarray(rows.transpose(2, 0, 1).reshape(size, -1), dtype=np.float32)


def _patterns(lead: np.ndarray, end: np.ndarray, more: np.ndarray, middle: float) -> np.ndarray:
    """The laser's power over a mark of each length after each space, with the mark before it: [length, space, time]."""
    sizes = np.arange(SHORT, LONG + 1)
    at = (np.arange(-22 * FINE, 16 * FINE) + 0.5) / FINE
    on = lambda a, b: np.clip((at - a[..., None]) * FINE + 0.5, 0, 1) * np.clip((b[..., None] - at) * FINE + 0.5, 0, 1)      # noqa: E731
    n, s = np.meshgrid(sizes, sizes, indexing="ij")
    whole = on(lead, n - end)
    boost = np.maximum(on(lead, lead + 1.5), on(n - end - 1.0, n - end))        # more at both ends, less between
    before = on(-s - 6 + float(lead[4, -1]), -s - float(end[4, -1]) * np.ones_like(lead))
    return whole * (middle + (1 - middle) * boost) * more[:, None, None] + before * middle


def _edges(key: str, speed: float, power: float, lead: np.ndarray, end: np.ndarray, more: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """How far the edges of the marks stand from where they belong (T; positive: the mark is longer there), and its peak heat."""
    light = _patterns(lead, end, more, 0.72) * power
    size = light.shape[-1]
    hot = (light.reshape(-1, size).astype(np.float32) @ _kernels(key, speed)).reshape(*light.shape[:2], -1, size).max(axis=2).astype(float)
    zero, count = 22 * FINE, LONG - SHORT + 1
    first, last, peak = np.full((count, count), -2.0), np.full((count, count), -2.0), np.zeros((count, count))
    for i in range(count):
        n = i + SHORT
        for j in range(count):
            row = hot[i, j]
            a, b = zero - int(min(1.5, (j + SHORT) / 2) * FINE), zero + (n + 2) * FINE
            over = row > 1
            peak[i, j] = row[zero:zero + n * FINE].max()
            if not over[a:b].any():
                continue
            k = a + int(np.argmax(over[a:b]))
            if k > a:
                first[i, j] = (zero - (k - (row[k] - 1) / (row[k] - row[k - 1]) + 0.5)) / FINE
            else:
                first[i, j] = (zero - k) / FINE
            k = b - 1 - int(np.argmax(over[a:b][::-1]))
            step = row[k] - row[k + 1]
            last[i, j] = (k + (row[k] - 1) / step + 0.5 - zero) / FINE - n if step > 0 else 2.0
    return first, last, peak


@lru_cache(maxsize=64)
def strategy(key: str, speed: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """What a drive knows of a disc at a speed: where the laser goes on and off for each mark, how much more light the short
    ones get, and the power, against that at 1x."""
    count, goal = LONG - SHORT + 1, PEAK[medium(key).family.key]
    lead, end = np.full((count, count), 0.3), np.full((count, count), 0.6)
    power, more = 1.0, np.ones(count)
    pace, before = [np.full((count, count), 0.8) for _ in range(2)], [np.zeros((count, count)) for _ in range(2)]
    for turn in range(18):
        *_x, peak = _edges(key, speed, power, lead, end, more)
        power *= goal / peak[-4, -1]
        first, last, peak = _edges(key, speed, power, lead, end, more)
        if turn < 6:
            more = np.clip(more * ((0.4 + 0.6 * goal) / np.maximum(peak[:, -1], 0.2)) ** 0.6, 0.8, 2.2)
        for side, miss in enumerate((first, last)):                    # smaller steps where the last one went too far
            pace[side] = np.where(miss * before[side] < 0, np.maximum(pace[side] * 0.5, 0.05), np.minimum(pace[side] * 1.15, 0.8))
            before[side] = miss
        lead, end = np.clip(lead + pace[0] * first, -1.5, 2.5), np.clip(end + pace[1] * last, -1.0, 2.5)
        long = np.arange(SHORT, LONG + 1)[:, None] - 0.4                 # the laser is on for a moment at least
        over = np.maximum(0, lead + end - long)
        lead, end = lead - over / 2, end - over / 2
    return lead, end, more, power


@lru_cache(maxsize=64)
def _right(key: str, speed: float) -> float:
    return strategy(key, speed)[3]


def near(speed: float) -> float:
    """The speed in the tables, which go in steps of 8 %."""
    return round(1.08 ** round(math.log(max(speed, 0.5)) / math.log(1.08)), 4)


def best_power(m: Medium, speed: float) -> float:
    """mW at the disc that suit this layer at this speed."""
    step = math.log(max(speed, 0.5)) / math.log(1.08)
    low, high = (_right(m.key, near(1.08 ** k)) for k in (math.floor(step + 1e-6), math.ceil(step - 1e-6)))
    return m.power * (low + (high - low) * (step - math.floor(step + 1e-6))) / _right(m.key, 1.0)


@lru_cache(maxsize=512)
def marks(key: str, speed: float, power: float, known: float) -> tuple[np.ndarray, np.ndarray, float]:
    """Edge shifts at a power (1: the right one) with the strategy made for the speed ``known``; and how deep a long mark is."""
    lead, end, more, _ = strategy(key, known)
    first, last, peak = _edges(key, speed, power * _right(key, speed), lead, end, more)
    top = float(peak[-4, -1])
    depth = math.sqrt(max(0.0, math.log(max(top, 1e-9))) / math.log(PEAK[medium(key).family.key]))        # a mark is as wide as the heat was
    return first, last, min(1.25, depth)


# -- the lens -------------------------------------------------------------------------------------------------------------------------------------
@lru_cache(maxsize=512)
def lens(key: str, defocus: float, tilt: float, cover: float) -> np.ndarray:
    """What the lens leaves of a pattern of 0 to 1 times its finest one, at 33 points. um, degrees across the track, um of cover."""
    f = {"cd": CD, "dvd": DVD_, "bd": BD}[key]
    na, wave, n = f.aperture, f.wavelength * 1e-3, N16                      # um
    focus = defocus * na ** 2 / 2 / wave
    coma = (n * n - 1) / (2 * n ** 3) * f.cover * 1000 * na ** 3 * math.radians(tilt) / wave
    sphere = (n * n - 1) / (8 * n ** 3) * na ** 4 * cover / wave
    grid = (np.arange(48) + 0.5) / 24 - 1
    x, y = np.meshgrid(grid, grid)

    def pupil(x_: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        r2 = x_ ** 2 + y ** 2
        return r2 <= 1, focus * r2 + coma * (r2 - 2 / 3) * (0.8 * y + 0.6 * x_) + sphere * (r2 * r2 - r2)       # with the best the focus servo can do
    out = []
    for v in np.linspace(0, 1, 33):
        (a, p), (b, q) = pupil(x - v), pupil(x + v)
        out.append(float((np.cos(2 * math.pi * (p - q)) * (a & b)).sum()))
    return np.array(out) / out[0]


DVD_ = medium("dvd-r").family


def response(m: Medium, defocus: float = 0.0, tilt: float = 0.0, cover: float = 0.0) -> np.ndarray:
    """The light's answer to a single marked cell, in steps of a cell."""
    f, half = m.family, 12
    limit = 2 * f.aperture / (f.wavelength * 1e-3) * m.cell * 1e-3          # finest pattern, in 1/cell
    v = np.linspace(0, 0.5, 257)
    through = np.interp(v / limit, np.linspace(0, 1, 33), lens(f.key, round(abs(defocus), 2), round(abs(tilt), 2), round(abs(cover), 0)), right=0.0) * np.sinc(v)
    k = np.arange(-half, half + 1)
    weights = np.full(257, 1 / 256)
    weights[[0, -1]] /= 2
    return (np.cos(2 * np.pi * np.outer(k, v)) * (through * weights)).sum(axis=1)


# -- conditions ----------------------------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Written:
    """How a part of a disc was written."""
    speed: float = 1.0
    power: float = 1.0              # against the right one
    known: float = 0.0              # the speed of the write strategy that was used (0: the same)
    noise: float = 1.0              # of the layer
    wobble: float = 0.0             # extra scatter of the edges, T: a laser that shook, an old rewritable layer


@dataclass(frozen=True)
class Seen:
    """How it is read."""
    speed: float = 1.0
    defocus: float = 0.0            # um
    detrack: float = 0.0            # um
    tilt: float = 0.0               # degrees
    cover: float = 0.0              # um
    light: float = 1.0


# noise of the layer, noise of the electronics at 1x, both against the height of the signal; scatter of the edges in T.
# Set by this program so that a good disc shows the jitter that is usual for its kind.
NOISE = {"cd": (0.018, 0.007, 0.045), "dvd": (0.011, 0.004, 0.030), "bd": (0.012, 0.0045, 0.038)}
SLICED = {"cd": (0.25, 0.5, 0.25), "dvd": (0.08, 0.25, 0.34, 0.25, 0.08), "bd": (0.25, 0.5, 0.25)}      # the shape the equalizer aims at
PRML = (1 / 6, 1 / 3, 1 / 3, 1 / 6)


def edges(m: Medium, bits: np.ndarray, how: Written, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, float]:
    """Where the edges belong, how much later each one is, in channel bits, and how deep the marks are. The first edge begins a mark."""
    line = bits.reshape(-1)
    at = np.flatnonzero(line)
    first, last, depth = marks(m.key, near(how.speed), round(how.power, 2), near(how.known or how.speed))
    if len(at) < 4:
        return at, np.zeros(len(at)), depth
    size = np.clip(np.diff(at, append=len(line)), SHORT, LONG) - SHORT        # of the run that begins at each edge
    before = np.concatenate([[LONG - SHORT], size[:-1]])
    begins = np.arange(len(at)) % 2 == 0                                      # odd count of ones: a mark begins here
    two = np.concatenate([[LONG - SHORT], before[:-1]])
    shift = np.where(begins, -first[size, before], last[before, two])         # positive: the edge is late
    scatter = math.hypot(NOISE[m.family.key][2] * how.noise, how.wobble)
    return at, np.clip(shift + rng.normal(0, scatter, len(at)), -0.98, 0.98), depth


def write(m: Medium, bits: np.ndarray, how: Written, rng: np.random.Generator) -> np.ndarray:
    """Channel bits (1: an edge) -> how much of each cell is marked, 0 to 1, in the order of the track."""
    at, shift, depth = edges(m, bits, how, rng)
    cover = (np.cumsum(bits.reshape(-1)) % 2).astype(np.float32)
    late, sign = shift > 0, np.where(np.arange(len(at)) % 2 == 0, 1.0, -1.0)
    np.add.at(cover, at[late], (-sign * shift)[late])
    np.add.at(cover, np.maximum(at - 1, 0)[~late], (-sign * shift)[~late])
    return np.clip(cover, 0, 1) * np.float32(depth)


def light(m: Medium, cover: np.ndarray, seen: Seen, noise: float, rng: np.random.Generator, dirt: np.ndarray | None = None) -> np.ndarray:
    """The signal of the photodiode: 1 on bare track, less over marks."""
    layer, amp, _ = NOISE[m.family.key]
    grain = rng.standard_normal(len(cover), np.float32) * np.float32(layer * noise * 1.6)
    answer = response(m, seen.defocus, seen.tilt, seen.cover).astype(np.float32)
    off = seen.detrack / m.pitch
    f = m.family
    coma = 0.19 * f.cover * 1000 * f.aperture ** 3 * math.radians(seen.tilt) / (f.wavelength * 1e-3)
    beside = 0.012 + 1.6 * off * off + 0.2 * min(1.0, coma * coma)             # of the neighbour's marks: more off the middle of the track, and with a tilted disc
    neighbour = np.repeat(rng.random(len(cover) // 5 + 1) < 0.5, 5)[:len(cover)].astype(np.float32)
    y = 1 - np.convolve((cover * (0.62 * math.exp(-(off * 2.2) ** 2)) + grain + neighbour * np.float32(beside)), answer, "same")
    if dirt is not None:
        y = y * dirt.astype(np.float32)
    return y * np.float32(seen.light) + rng.standard_normal(len(cover), np.float32) * np.float32(amp * math.sqrt(max(seen.speed, 0.2)) ** 0.7)


@dataclass
class Read:
    bits: np.ndarray                # channel bits as frames
    jitter: float                   # % of a channel bit
    asymmetry: float                # %; the short marks' middle against the long ones'
    modulation: float               # height of the signal
    signal: np.ndarray              # what the slicer sees, one value a channel bit


def _slow(y: np.ndarray, wide: int) -> np.ndarray:
    total = np.cumsum(np.concatenate([[0.0], y.astype(np.float64)]))
    n = np.arange(len(y))
    a, b = np.maximum(0, n - wide // 2), np.minimum(len(y), n + wide // 2)
    return ((total[b] - total[a]) / (b - a)).astype(np.float32)


def _equalizer(y: np.ndarray, truth: np.ndarray, target: tuple[float, ...] | None, taps: int, skip: np.ndarray | None) -> np.ndarray:
    """A short filter that brings the signal closest to the target: what the drive's own one learns while it reads."""
    size = min(len(y) - 64, 40000)
    want = truth if target is None else np.convolve(truth[:size + 64] * 2.0 - 1, target)[(len(target) - 1) // 2:]      # a target of even length lags half a cell
    half = taps // 2
    rows = np.stack([y[32 + k:32 + k + size - 64] for k in range(-half, half + 1)], axis=1).astype(np.float64)
    aim = want[32:32 + size - 64]
    if skip is not None:
        fine = ~skip[32:32 + size - 64]
        if fine.sum() > 2000:
            rows, aim = rows[fine], aim[fine]
    left = rows.T @ rows + np.eye(taps) * 1e-4 * len(aim)
    return np.linalg.solve(left, rows.T @ aim)


_STATES = [(a, b, c) for a in (0, 1) for b in (0, 1) for c in (0, 1) if (a, b, c) not in ((0, 1, 0), (1, 0, 1))]


def _viterbi(y: np.ndarray, target: tuple[float, ...]) -> np.ndarray:
    """The most likely marks behind rows of samples: each sees four cells, and no run is shorter than two."""
    many, steps = y.shape
    into = []
    for state in _STATES:
        froms = [k for k, p in enumerate(_STATES) if p[1:] == state[:2]]
        into.append([(k, sum(w * (2 * b - 1) for w, b in zip(target, (*_STATES[k], state[2])[::-1]))) for k in froms])
    a = [r[0] for r in into]
    b = [r[-1] for r in into]
    from_a, from_b = np.array([p[0] for p in a]), np.array([p[0] for p in b])
    level_a, level_b = np.array([p[1] for p in a], np.float32), np.array([p[1] for p in b], np.float32)
    cost, back = np.zeros((many, len(_STATES)), np.float32), np.zeros((steps, many, len(_STATES)), np.int8)
    for t in range(steps):
        s = y[:, t, None]
        one, two = cost[:, from_a] + (s - level_a) ** 2, cost[:, from_b] + (s - level_b) ** 2
        pick = two < one
        cost = np.where(pick, two, one)
        cost -= cost.min(axis=1, keepdims=True)
        back[t] = np.where(pick, from_b, from_a)
    state, out, rows = np.argmin(cost, axis=1), np.zeros((many, steps), np.uint8), np.arange(many)
    last = np.array([s[2] for s in _STATES], np.uint8)
    for t in range(steps - 1, -1, -1):
        out[:, t] = last[state]
        state = back[t, rows, state]
    return out


def detect(m: Medium, y: np.ndarray, truth: np.ndarray, rng: np.random.Generator, dirt: np.ndarray | None = None) -> Read:
    """The drive's way from the light to the bits. ``truth`` (the bits as they were meant) teaches the equalizer and measures the jitter;
    the detector does not see it."""
    f, frame = m.family, truth.shape[1]
    ideal = (np.cumsum(truth.reshape(-1)) % 2).astype(np.uint8)
    wide = 2000 if f is not BD else 3000
    x = y - _slow(y, wide)
    high = np.sqrt(np.maximum(_slow(x * x, wide), 1e-9))
    x = -x / np.maximum(high, 0.03)                                               # marks up; the level control gives up on nearly nothing
    skip = None if dirt is None else dirt < 0.8
    long = np.convolve(ideal, np.ones(5), "same")
    plain = -(y if skip is None else np.where(skip, np.nan, y))
    top, low = float(np.nanmean(plain[long == 5])) if (long == 5).any() else 0.0, float(np.nanmean(plain[long == 0])) if (long == 0).any() else 0.0
    short_up = (np.convolve(ideal.astype(float), [-1, 1, 1, 1, -1], "same") == 3)
    short_low = (np.convolve(1 - ideal.astype(float), [-1, 1, 1, 1, -1], "same") == 3)
    middle = (float(np.nanmean(plain[short_up])) + float(np.nanmean(plain[short_low]))) / 2 if short_up.any() and short_low.any() else (top + low) / 2
    asymmetry = 100 * ((top + low) / 2 - middle) / max(top - low, 1e-3)
    z = np.convolve(x, _equalizer(x, ideal, SLICED[f.key], 11, skip)[::-1], "same")
    if f is BD:                                                                    # as after a limit equalizer: what the neighbours add in a straight line is taken off
        aim = np.convolve(ideal * 2.0 - 1, SLICED["bd"], "same")
        z = z - np.convolve(ideal * 2.0 - 1, _equalizer(ideal * 2.0 - 1, z - aim, None, 21, skip)[::-1], "same")
    turn = np.flatnonzero(ideal[1:] != ideal[:-1])
    turn = turn if skip is None else turn[~skip[turn]]
    a, b = z[turn], z[turn + 1]
    fine = a * b < 0
    away = np.where(fine, a / np.where(fine, a - b, 1) - 0.5, np.sign((a + b) * (ideal[turn] * 2.0 - 1)) * 0.5)
    jitter = float(np.std(away)) * 100 if len(away) > 100 else 50.0
    if f is BD:
        seen = np.convolve(x, _equalizer(x, ideal, PRML, 13, skip)[::-1], "same")
        lap, rows = 24, len(truth)
        padded = np.concatenate([np.zeros(lap, np.float32), seen.astype(np.float32), np.zeros(lap, np.float32)])
        where = np.arange(rows)[:, None] * frame + np.arange(frame + 2 * lap)[None]
        best = _viterbi(padded[where], PRML)
        got = best[:, lap - 1:lap - 1 + frame].reshape(-1)                          # the newest of the four cells is one ahead of its sample
    else:
        got = (z > 0).astype(np.uint8)
    edges = np.concatenate([[got[0]], got[1:] ^ got[:-1]]).reshape(truth.shape)
    if dirt is not None:                                                           # without light the clock runs away until the next sync
        dark = (dirt < 0.12).reshape(truth.shape)
        for k in np.flatnonzero(dark.sum(axis=1) > 40):
            start = int(np.argmax(dark[k])) + 30
            edges[k, start:] = np.roll(edges[k, start:], int(rng.integers(1, 3)))
    return Read(edges, jitter, asymmetry, max(0.0, top - low), z)


# -- a whole block ----------------------------------------------------------------------------------------------------------------------------------------
@lru_cache(maxsize=3)
def sample(family: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bytes, recorded rows and channel bits of one ordinary block, to measure with."""
    many = {"cd": 6, "dvd": 16, "bd": 32}[family]
    user = np.random.default_rng(7).integers(0, 256, (many, 2048), dtype=np.uint8)
    rows = CODES[family].pack(user)
    return user, rows, CODES[family].modulate(rows)


def specks(m: Medium, cells: int, rate: float, rng: np.random.Generator) -> np.ndarray:
    """Dust and pinholes of an ordinary disc, ``rate`` in a metre of track: how much light passes at each cell."""
    out = np.ones(cells, np.float32)
    for _ in range(rng.poisson(rate * cells * m.cell * 1e-9)):
        at, long = int(rng.integers(cells)), 4000 * math.exp(0.8 * rng.standard_normal()) / m.cell
        out[at:at + int(long) + 1] *= 1 - rng.uniform(0.3, 1.0)
    return out


def try_out(m: Medium, how: Written, seen: Seen, seed: int = 0, dirt: np.ndarray | None = None) -> tuple[Read, np.ndarray, np.ndarray]:
    """Write one ordinary block and read it: the reading, which bytes came out wrong (what to add to right ones), which looked wrong."""
    key, rng = m.family.key, np.random.default_rng(seed)
    _, rows, bits = sample(key)
    if dirt is not None and len(dirt) != bits.size:
        dirt = np.interp(np.linspace(0, 1, bits.size), np.linspace(0, 1, len(dirt)), dirt)
    y = light(m, write(m, bits, how, rng), seen, how.noise, rng, dirt)
    read = detect(m, y, bits, rng, dirt)
    got, bad = CODES[key].demodulate(read.bits)
    wrong = got ^ rows
    if key == "cd":                                                                # the subcode's sync words are no bytes
        wrong[np.arange(len(wrong)) % cd.FRAMES < 2, 0] = 0
    for edge in (0, -1):                                                           # the block's ends have no neighbours here
        wrong[edge, edge], bad[edge, edge] = 0, False
    return read, wrong, bad


def correct(family: Family, user: np.ndarray, wrong: np.ndarray, bad: np.ndarray, lba: int) -> tuple[np.ndarray, np.ndarray, dict[str, int]]:
    """What a drive hands out when these bytes of a block that carries ``user`` were read wrongly."""
    code = CODES[family.key]
    rows = code.pack(user, lba) ^ wrong
    return code.unpack(rows, bad) if family is CD else code.unpack(rows, bad, lba)
