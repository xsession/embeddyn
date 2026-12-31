"""Beams: phased arrays that form them, reflector dishes, and the radar that turns one around. Numpy only: the parts of the Lab's library
(:mod:`embeddyn.mechatronics.radar`) are built on the same functions as the design pages (:mod:`.beamdesign`).

Directions. An array lies in the plane x (to the right) and y (up) and looks along its normal. A direction is ``u = cos(el)·sin(az)``,
``v = sin(el)``: ``az`` to the right and ``el`` up from the normal, as one turns an antenna. Lengths are in metres, angles in degrees at the
outside and gains in dBi.

What is left out: the elements do not couple with each other, the edge of a panel is like its middle, and nothing radiates to the back."""
from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any, Sequence

import numpy as np

C0 = 299792458.0
BOLTZMANN = 1.380649e-23
EARTH = 6371e3 * 4 / 3                                   # its radius for radio waves, which the air bends
LAYOUTS = ("grid", "staggered", "disc", "ring")
TAPERS = ("uniform", "cosine", "taylor", "chebyshev")


def db(x: Any) -> Any:
    return 10 * np.log10(np.maximum(x, 1e-30))


def lin(x: Any) -> Any:
    return 10 ** (np.asarray(x, dtype=float) / 10)


def direction(az: Any, el: Any) -> tuple[Any, Any]:
    a, e = np.radians(az), np.radians(el)
    return np.cos(e) * np.sin(a), np.sin(e)


def angles(u: Any, v: Any) -> tuple[Any, Any]:
    el = np.arcsin(np.clip(v, -1, 1))
    return np.degrees(np.arcsin(np.clip(u / np.maximum(np.cos(el), 1e-12), -1, 1))), np.degrees(el)


# -- tapers ------------------------------------------------------------------------------------------------------------------------------
def taper(n: int, kind: str = "uniform", side: float = 25.0) -> np.ndarray:
    """The amplitudes of ``n`` elements in a row, the largest 1; ``side``: how far the side lobes shall be below the beam, dB."""
    if kind not in TAPERS:
        raise ValueError(f"a taper is {', '.join(TAPERS)}")
    side = abs(float(side))
    if kind == "uniform" or n < 3:
        return np.ones(n)
    at = np.arange(n) - (n - 1) / 2
    if kind == "cosine":
        w = np.cos(math.pi * at / (n + 1))
    elif not 13.5 <= side <= 80:
        raise ValueError("side lobes of 13.5 to 80 dB below the beam")
    elif kind == "chebyshev":                            # every side lobe the same: the narrowest beam for that level
        r = 10 ** (side / 20)
        x0 = math.cosh(math.acosh(r) / (n - 1))
        x = x0 * np.cos(math.pi * np.arange(n) / n)
        inside = np.abs(x) <= 1
        p = np.where(inside, np.cos((n - 1) * np.arccos(np.clip(x, -1, 1))), np.cosh((n - 1) * np.arccosh(np.maximum(np.abs(x), 1))) * np.where(x < 0, (-1.0) ** (n - 1), 1))
        k = np.arange(n)
        w = np.array([float(np.sum(p * np.cos(2 * math.pi * a * k / n))) for a in at])
    else:                                                # Taylor: the first few side lobes the same, the others fall
        nbar = 4 if side < 35 else 6
        a = math.acosh(10 ** (side / 20)) / math.pi
        s2 = nbar ** 2 / (a * a + (nbar - 0.5) ** 2)
        w = np.ones(n)
        for m in range(1, nbar):
            top = np.prod([1 - m * m / s2 / (a * a + (i - 0.5) ** 2) for i in range(1, nbar)])
            low = 2 * np.prod([1 - m * m / (i * i) for i in range(1, nbar) if i != m])
            w = w + 2 * (-1) ** (m + 1) * top / low * np.cos(2 * math.pi * m * at / n)
    return w / w.max()


# -- arrays ------------------------------------------------------------------------------------------------------------------------------
class Array:
    """Elements on a flat panel, their weights and what they radiate."""

    def __init__(self, columns: int = 8, rows: int = 8, spacing: float = 0.015, spacing_up: float | None = None, frequency: float = 10e9, layout: str = "grid", element: float = 1.3) -> None:
        """``element``: q of an element's power pattern cos^q (0: the same everywhere in front, 1 to 1.5: a patch)."""
        nx, ny, dx = int(columns), int(rows), float(spacing)
        dy = float(spacing_up or dx)
        if layout not in LAYOUTS:
            raise ValueError(f"a layout is {', '.join(LAYOUTS)}")
        if not (1 <= nx <= 64 and 1 <= ny <= 64):
            raise ValueError("an array has 1 to 64 elements a side")
        if not frequency > 0:
            raise ValueError("a frequency above 0")
        self.frequency, self.wavelength = float(frequency), C0 / float(frequency)
        if not (0 < dx <= 5 * self.wavelength and 0 < dy <= 5 * self.wavelength):
            raise ValueError("elements stand up to 5 wavelengths apart")
        if not 0 <= element <= 20:
            raise ValueError("an element's exponent of 0 to 20")
        self.layout, self.nx, self.ny, self.dx, self.dy, self.q = layout, nx, ny, dx, dy, float(element)
        col, row = np.meshgrid(np.arange(nx), np.arange(ny))
        x, y = (col - (nx - 1) / 2) * dx, (row - (ny - 1) / 2) * dy
        if layout == "staggered":                        # every second row half a step to the side
            x = x + (row % 2 - 0.5) * dx / 2
        keep = np.ones(x.shape, bool)
        if layout == "disc":
            keep = (x / (nx * dx / 2)) ** 2 + (y / (ny * dy / 2)) ** 2 <= 1.0001
        if layout == "ring":                             # `columns` elements around a circle, `spacing` from one to the next
            radius = dx / (2 * math.sin(math.pi / nx)) if nx > 1 else 0.0
            a = 2 * math.pi * np.arange(nx) / max(nx, 1)
            col, row, x, y, keep = np.arange(nx), np.zeros(nx, int), radius * np.sin(a), radius * np.cos(a), np.ones(nx, bool)
        self.column, self.row, self.x, self.y = (q[keep].ravel() for q in (col, row, x, y))
        self.count = len(self.x)
        self.amplitude, self.phase = np.ones(self.count), np.zeros(self.count)
        self.broken = np.zeros(self.count, bool)

    # -- weights
    def shade(self, kind: str = "uniform", side: float = 25.0) -> Array:
        """Less power at the edge: lower side lobes, a wider beam."""
        if self.layout == "ring":
            self.amplitude = np.ones(self.count)
            return self
        self.amplitude = taper(self.nx, kind, side)[self.column] * taper(self.ny, kind, side)[self.row]
        return self

    def steering(self, az: Any, el: Any, frequency: float | None = None) -> np.ndarray:
        """What a wave from there does to the elements: (directions, elements)."""
        u, v = (np.atleast_1d(q) for q in direction(az, el))
        k = 2 * math.pi * (frequency or self.frequency) / C0
        return np.exp(1j * k * (u[:, None] * self.x + v[:, None] * self.y))

    def steer(self, az: float, el: float = 0.0, nulls: Sequence[tuple[float, float]] = (), bits: int = 0, step_db: float = 0.0, failed: float = 0.0, seed: int = 1) -> Array:
        """Phases for a beam to (az, el) with nothing towards ``nulls``; then what the hardware makes of it: phase shifters of ``bits``,
        attenuators in steps of ``step_db``, ``failed`` percent of the elements dead."""
        if not (abs(az) < 90 and abs(el) < 90):
            raise ValueError("the beam can be steered to less than 90 degrees")
        if not (0 <= bits <= 10 and 0 <= failed < 100 and step_db >= 0):
            raise ValueError("phase shifters of 0 to 10 bits, below 100 % failed")
        w = self.amplitude * np.conj(self.steering(az, el)[0])
        if nulls:
            if len(nulls) >= self.count:
                raise ValueError("fewer nulls than elements")
            c = np.stack([np.conj(self.steering(a, e)[0]) for a, e in nulls], axis=1)          # w must be at right angles to these
            w = w - c @ np.linalg.lstsq(c, w, rcond=None)[0]
            if np.abs(w).max() < 1e-6:
                raise ValueError("a null in the middle of the beam leaves nothing")
        amplitude, phase = np.abs(w), np.angle(w)
        amplitude = amplitude / amplitude.max()
        if bits:
            step = 2 * math.pi / 2 ** int(bits)
            phase = np.round(phase / step) * step
        if step_db:
            amplitude = 10 ** (-np.round(-20 * np.log10(np.maximum(amplitude, 1e-6)) / step_db) * step_db / 20)
        self.broken = np.zeros(self.count, bool)
        if failed:
            self.broken[np.random.default_rng(int(seed)).choice(self.count, int(round(failed / 100 * self.count)), replace=False)] = True
        self.amplitude_set, self.phase = np.where(self.broken, 0, amplitude), phase
        return self

    @property
    def weights(self) -> np.ndarray:
        return getattr(self, "amplitude_set", self.amplitude) * np.exp(1j * self.phase)

    # -- what it radiates
    def field(self, u: Any, v: Any, frequency: float | None = None, true_delay: bool = False) -> np.ndarray:
        """Amplitude towards (u, v), of any shape. At another frequency phase shifters keep their phase, and the beam moves; delay lines do not."""
        u, v = np.broadcast_arrays(np.asarray(u, float), np.asarray(v, float))
        f = frequency or self.frequency
        w = self.weights
        if true_delay and f != self.frequency:
            w = np.abs(w) * np.exp(1j * np.unwrap(self.phase) * f / self.frequency)
        k, flat, out = 2 * math.pi * f / C0, np.stack([u.ravel(), v.ravel()]), np.empty(u.size)
        for i in range(0, u.size, 4096):
            a, b = flat[0, i:i + 4096], flat[1, i:i + 4096]
            out[i:i + 4096] = np.abs(np.exp(1j * k * (np.outer(a, self.x) + np.outer(b, self.y))) @ w)
        front = np.maximum(1 - u * u - v * v, 0) ** (self.q / 4)                               # cos^(q/2) of the angle off the normal
        return out.reshape(u.shape) * front * (u * u + v * v <= 1)

    def radiated(self) -> float:
        """The pattern over the front half space, summed up."""
        across = max(np.ptp(self.x), np.ptp(self.y), 0.0) / self.wavelength
        nodes, weights = np.polynomial.legendre.leggauss(int(min(24 + 9 * across, 160)))
        phis = 2 * math.pi * np.arange(int(min(48 + 16 * across, 320))) / int(min(48 + 16 * across, 320))
        s = np.sqrt(1 - ((nodes + 1) / 2) ** 2)
        power = self.field(np.outer(s, np.cos(phis)), np.outer(s, np.sin(phis))) ** 2
        return float((power * weights[:, None] / 2).sum() * 2 * math.pi / len(phis))

    def cut(self, az: float, el: float, along: str = "az", points: int = 1801, **more: Any) -> tuple[np.ndarray, np.ndarray]:
        """Amplitudes through a direction, over the azimuth or over the elevation."""
        a = np.linspace(-90, 90, points)
        return a, self.field(*(direction(a, el) if along == "az" else direction(az, a)), **more)

    def grating(self, az: float, el: float) -> list[dict[str, float]]:
        """Where a second beam as strong as the wanted one appears."""
        if self.layout == "ring":
            return []
        u0, v0 = (float(q) for q in direction(az, el))
        lx, ly, out = self.wavelength / self.dx, self.wavelength / self.dy, []
        for m in range(-10, 11):
            for n in range(-20, 21):
                if self.layout == "staggered":           # the lattice of the directions is staggered, too
                    if (m + n) % 2:
                        continue
                    du, dv = m * lx, n * ly / 2
                else:
                    du, dv = m * lx, n * ly
                if (abs(du) > 1e-12 and self.nx == 1) or (abs(dv) > 1e-12 and self.ny == 1) or abs(du) + abs(dv) < 1e-12:
                    continue
                u, v = u0 + du, v0 + dv
                if u * u + v * v < 1:
                    a, e = angles(u, v)
                    out.append({"az": float(a), "el": float(e)})
        return out


def lobes(angle: np.ndarray, amplitude: np.ndarray, near: float | None = None) -> dict[str, Any]:
    """Of a cut: where the beam is, how wide at -3 dB, and the highest side lobe outside its first minima."""
    top = int(np.argmax(amplitude)) if near is None else int(np.argmax(np.where(np.abs(angle - near) < 20, amplitude, 0)))
    rel = 20 * np.log10(np.maximum(amplitude / max(amplitude[top], 1e-300), 1e-6))

    def edge(step: int) -> float:
        i = top
        while 0 < i < len(rel) - 1 and rel[i] > -3.0103:
            i += step
        a, b = rel[i - step], rel[i]
        return float(angle[i]) if a == b or rel[i] > -3.0103 else float(angle[i - step] + (angle[i] - angle[i - step]) * (a + 3.0103) / (a - b))
    lo = hi = top
    while lo > 0 and rel[lo - 1] <= rel[lo]:
        lo -= 1
    while hi < len(rel) - 1 and rel[hi + 1] <= rel[hi]:
        hi += 1
    outside = np.concatenate([rel[:lo], rel[hi + 1:]])
    return {"at": float(angle[top]), "width": edge(1) - edge(-1), "sidelobe": float(outside.max()) if len(outside) and outside.max() > -110 else None, "db": rel}


def widest_spacing(scan: float) -> float:
    """In wavelengths: elements that stand closer than this have no second beam for any beam up to ``scan`` degrees."""
    return 1 / (1 + math.sin(math.radians(abs(scan))))


# -- finding directions with an array -------------------------------------------------------------------------------------------------------
def find(array: Array, sources: Sequence[dict[str, float]], method: str = "music", snapshots: int = 200, seed: int = 1, el: float = 0.0) -> dict[str, Any]:
    """Every element has its own receiver: where do the waves come from? ``sources``: {az, snr} per element, dB, unrelated to each other."""
    if not 1 <= len(sources) < array.count:
        raise ValueError(f"1 to {array.count - 1} sources for {array.count} elements")
    if not 2 <= snapshots <= 20000:
        raise ValueError("2 to 20000 snapshots")
    rng = np.random.default_rng(int(seed))

    def noise(*shape: int) -> np.ndarray:
        return (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) / math.sqrt(2)
    a = array.steering([s["az"] for s in sources], [s.get("el", el) for s in sources]).T
    x = a @ (noise(len(sources), snapshots) * np.sqrt(lin([s["snr"] for s in sources]))[:, None]) + noise(array.count, snapshots)
    r = x @ x.conj().T / snapshots
    grid = np.linspace(-90, 90, 1441)
    look = array.steering(grid, np.full(grid.shape, el)).T
    if method == "sum":                                  # the plain beam, turned over all directions
        power = np.real(np.einsum("ij,ik,kj->j", look.conj(), r, look)) / array.count ** 2
    elif method == "capon":
        inverse = np.linalg.inv(r + 1e-6 * np.real(np.trace(r)) / array.count * np.eye(array.count))
        power = 1 / np.real(np.einsum("ij,ik,kj->j", look.conj(), inverse, look))
    elif method == "music":
        low = np.linalg.eigh(r)[1][:, :array.count - len(sources)]
        power = 1 / np.maximum(np.sum(np.abs(low.conj().T @ look) ** 2, axis=0), 1e-12)
    else:
        raise ValueError("a method is sum, capon or music")
    rel = db(power / power.max())
    peaks = [i for i in range(1, len(rel) - 1) if rel[i] >= rel[i - 1] and rel[i] > rel[i + 1]]
    best = sorted(sorted(peaks, key=lambda i: -rel[i])[:len(sources)])
    return {"az": grid, "db": rel, "found": [float(grid[i]) for i in best]}


# -- dishes ------------------------------------------------------------------------------------------------------------------------------
def bessel0(x: Any) -> np.ndarray:
    x = np.asarray(x, float)
    n = int(min(max(32, 1.2 * np.max(np.abs(x), initial=0) + 24), 4000))
    t = (np.arange(n) + 0.5) * math.pi / n
    out = np.zeros(x.shape)
    for q in t:
        out += np.cos(x * math.sin(q))
    return out / n


class Dish:
    """A parabolic reflector with its feed in the focus: round, or lower than it is wide, whose beam is higher than wide."""

    def __init__(self, diameter: float = 1.2, frequency: float = 9.4e9, focus: float = 0.4, edge: float = 11.0, blockage: float = 0.0, roughness: float = 0.0, loss: float = 0.3, tall: float = 0.0) -> None:
        """``tall``: its height in m, 0: round. A feed that suits the shape is taken for granted. ``focus``: f/D; ``edge``: how much less the feed gives to the rim than to the middle, dB, the longer way there included;
        ``blockage``: the feed's diameter in m; ``roughness``: rms error of the surface in m; ``loss`` of feed and cable, dB."""
        if not (diameter > 0 and frequency > 0 and 0.2 <= focus <= 2):
            raise ValueError("a dish has a diameter, a frequency and f/D of 0.2 to 2")
        if not 0 <= blockage < 0.7 * diameter:
            raise ValueError("the feed hides less than 0.7 of the diameter")
        if not 0 <= tall <= diameter:
            raise ValueError("a dish is at most as tall as it is wide")
        self.squeeze = (tall or diameter) / diameter     # an opening squeezed in one direction has the same pattern, stretched there
        if roughness < 0 or loss < 0:
            raise ValueError("roughness and losses of 0 or more")
        self.diameter, self.frequency, self.wavelength = float(diameter), float(frequency), C0 / float(frequency)
        self.focus, self.blockage, self.roughness, self.loss = float(focus), float(blockage), float(roughness), float(loss)
        self.rim = 2 * math.atan(1 / (4 * focus))        # half the angle in which the feed sees the dish
        way = 20 * math.log10(2 / (1 + math.cos(self.rim)))
        if not way < edge <= 60:
            raise ValueError(f"with f/D {focus:g} the way to the rim alone takes {way:.1f} dB: the edge has to be lower than that, down to 60 dB")
        self.edge = float(edge)
        self.n = max(0.0, (edge - way) / (-10 * math.log10(math.cos(self.rim)))) if self.rim < math.pi / 2 - 1e-6 else 0.0      # a feed of cos^n
        t = (np.arange(600) + 0.5) * self.rim / 600
        self.rho = 2 * focus * diameter * np.tan(t / 2)
        self.lit = np.cos(t) ** (self.n / 2) * (1 + np.cos(t)) / 2                             # field over the opening
        self.ring = self.rho * np.gradient(self.rho)
        gain = 2 * (self.n + 1)
        step = self.rim / 600
        area, area2 = float(np.sum(self.lit * self.ring)), float(np.sum(self.lit ** 2 * self.ring))
        clear = self.rho > blockage / 2
        self.parts = {
            "spillover": float(np.sum(gain * np.cos(t) ** self.n * np.sin(t)) * step / 2),                             # what the feed gives onto the dish
            "taper": 2 * area ** 2 / (area2 * float(np.sum(self.ring)) * 2),
            "blockage": (float(np.sum((self.lit * self.ring)[clear])) / area) ** 2 if blockage else 1.0,
            "surface": math.exp(-(4 * math.pi * roughness / self.wavelength) ** 2),                                    # Ruze
            "loss": 10 ** (-loss / 10)}
        self.lit = np.where(clear, self.lit, 0)
        self.efficiency = math.prod(self.parts.values())
        self.gain = float(db(self.efficiency * self.squeeze * (math.pi * self.diameter / self.wavelength) ** 2))

    def pattern(self, off: Any) -> np.ndarray:
        """dB below the beam, ``off`` degrees beside it. What passes the rim and what a rough surface scatters is a floor under it."""
        s = np.sin(np.radians(np.minimum(np.abs(np.asarray(off, float)), 90)))
        k = 2 * math.pi / self.wavelength
        field = np.array([float(np.sum(self.lit * self.ring * bessel0(k * self.rho * q))) for q in s.ravel()]).reshape(s.shape) / float(np.sum(self.lit * self.ring))
        spilt = (1 - self.parts["spillover"]) / 2 + (1 - self.parts["surface"]) / 2 + 1e-6
        return db(field ** 2 + spilt / 10 ** (self.gain / 10))

    def width(self) -> float:
        low, high = 0.0, min(80.0, 200 * self.wavelength / self.diameter)
        for _ in range(34):
            mid = (low + high) / 2
            low, high = (mid, high) if self.pattern([mid])[0] > -3.0103 else (low, mid)
        return 2 * low

    def height(self) -> float:
        """How wide the beam is upwards."""
        return 2 * math.degrees(math.asin(min(1.0, math.sin(math.radians(self.width() / 2)) / self.squeeze)))

    def far(self) -> float:
        return 2 * self.diameter ** 2 / self.wavelength


# -- radar ------------------------------------------------------------------------------------------------------------------------------
def albersheim(snr_db: Any, pulses: float, false_alarm: float) -> np.ndarray:
    """Chance to see a steady target: ``snr_db`` of one pulse, ``pulses`` added after the detector (Albersheim's formula, turned round)."""
    a = math.log(0.62 / false_alarm)
    n = max(1.0, float(pulses))
    z = (np.asarray(snr_db, float) + 5 * math.log10(n)) / (6.2 + 4.54 / math.sqrt(n + 0.44))
    b = np.clip((10 ** z - a) / (1.7 + 0.12 * a), -60, 60)
    return 1 / (1 + np.exp(-b))


def seen(snr_db: Any, pulses: float, false_alarm: float, steady: bool = False) -> np.ndarray:
    """The same; a target that is not ``steady`` glitters from one turn to the next (Swerling 1), as aircraft do."""
    snr = np.asarray(snr_db, float)
    if steady:
        return albersheim(snr, pulses, false_alarm)
    share = (np.arange(200) + 0.5) / 200                                                       # equal parts of the exponential distribution
    return np.mean([albersheim(snr + 10 * math.log10(-math.log(1 - q)), pulses, false_alarm) for q in share], axis=0)


def needed(chance: float, pulses: float, false_alarm: float, steady: bool = False) -> float:
    low, high = -40.0, 60.0
    for _ in range(50):
        mid = (low + high) / 2
        low, high = (mid, high) if float(seen(mid, pulses, false_alarm, steady)) < chance else (low, mid)
    return high


def echo_snr(power: float, gain: float, frequency: float, rcs: float, distance: Any, width: float, figure: float, losses: float) -> np.ndarray:
    """dB for one pulse of ``width`` s, its receiver matched to it; ``power`` in W, ``gain`` in dBi, ``rcs`` in m²."""
    lam = C0 / frequency
    top = power * lin(2 * gain) * lam ** 2 * rcs * width
    return db(top / ((4 * math.pi) ** 3 * np.asarray(distance, float) ** 4 * BOLTZMANN * 290 * lin(figure + losses)))


def horizon(antenna: float, target: float) -> float:
    """How far one sees over the ground, m."""
    return math.sqrt(2 * EARTH * max(antenna, 0)) + math.sqrt(2 * EARTH * max(target, 0))


def threshold(pulses: int, false_alarm: float) -> float:
    """The mean of ``pulses`` samples of noise of power 1 is above it with that chance (Wilson and Hilferty; exact for one)."""
    if pulses <= 1:
        return -math.log(false_alarm)
    c = 1 / (9 * pulses)
    return (1 - c + NormalDist().inv_cdf(1 - false_alarm) * math.sqrt(c)) ** 3
