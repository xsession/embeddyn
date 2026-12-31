"""Antennas of thin wire, solved by the method of moments: currents, impedance, pattern, losses.

The mixed-potential integral equation with a current that is linear along each segment, tested with the same functions (Galerkin). The
static part of the kernel is integrated in closed form, the rest by Gauss points. Wires that share an end are joined there. A perfectly
conducting ground at z = 0 is an image. x is to the right, y ahead, z up; metres.

Harrington, Field Computation by Moment Methods; Balanis, Antenna Theory, chapter 8. Thin means: a radius well below the length of a
segment and below a hundredth of the wavelength. There is no insulation and no circuit board in it."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np

from .circuit import DesignError
from .lines import C0, ETA0, MU0

EPS0 = 1 / (ETA0 * C0)
MOST = 420                                               # segments: a frequency takes about a tenth of a second then
_FINE, _FINE_W = (q / 2 for q in np.polynomial.legendre.leggauss(6))
_FINE = _FINE + 0.5
_FEW, _FEW_W = (q / 2 for q in np.polynomial.legendre.leggauss(3))
_FEW = _FEW + 0.5
_FEW_BLOCK = 64


@dataclass
class Wire:
    """A straight wire from ``a`` to ``b`` of the given radius."""
    a: Sequence[float]
    b: Sequence[float]
    radius: float
    name: str = ""


@dataclass
class Port:
    """A gap in wire number ``wire``, ``at`` 0 … 1 along it: a feed, or with ``load`` (Ω, H, F in series) something between its ends."""
    wire: int
    at: float = 0.5
    volts: complex = 1.0
    load: tuple[float, float, float] | None = None


@dataclass
class Solved:
    f: float
    currents: np.ndarray                                 # at both ends of every segment
    z: list[complex]                                     # what each feed sees
    power: float                                         # into the feeds, W
    lost: float                                          # in wires and loads, W
    mesh: "Mesh" = field(repr=False)

    @property
    def efficiency(self) -> float:
        return 1 - self.lost / self.power if self.power > 0 else 0.0


class Mesh:
    """The wires cut into segments. ``finest`` is the highest frequency it is good for."""

    def __init__(self, wires: Sequence[Wire], ports: Sequence[Port], finest: float, ground: bool = False, per_wave: float = 20.0, sigma: float = 5.8e7) -> None:
        if not wires:
            raise DesignError("an antenna needs at least one wire")
        if not any(p.load is None for p in ports):
            raise DesignError("the antenna has no feed")
        lam = C0 / finest
        starts, ends, radii, owner, gaps = [], [], [], [], {}
        for k, w in enumerate(wires):
            a, b = np.asarray(w.a, float), np.asarray(w.b, float)
            long, what = float(np.linalg.norm(b - a)), w.name or f"wire {k + 1}"
            if not (np.isfinite(a).all() and np.isfinite(b).all()) or long <= 0:
                raise DesignError(f"{what} has no length")
            if not 0 < w.radius:
                raise DesignError(f"{what} needs a thickness")
            if w.radius > lam / 30:
                raise DesignError(f"{what} is too thick for this frequency: a thin-wire model holds to a diameter of {2000 * lam / 30:.3g} mm")
            if w.radius * 2 > long:
                raise DesignError(f"{what} is shorter than it is thick")
            if ground and min(a[2], b[2]) < -1e-9:
                raise DesignError(f"{what} goes below the ground")
            if ground and max(a[2], b[2]) < w.radius:
                raise DesignError(f"{what} lies in the ground")
            cuts = {0.0, 1.0}
            for n, p in enumerate(ports):
                if p.wire == k:
                    if not 0 <= p.at <= 1:
                        raise DesignError("a feed or load is at 0 to 1 of its wire")
                    cuts.add(float(p.at))
            marks = sorted(cuts)
            for lo, hi in zip(marks, marks[1:]):
                n = max(1, math.ceil((hi - lo) * long / (lam / per_wave) - 1e-9))
                if len(marks) == 2:
                    n = max(n, 2)
                at = lo + (hi - lo) * np.arange(n + 1) / n
                for p, q in zip(at, at[1:]):
                    for number, port in enumerate(ports):
                        if port.wire == k and ((abs(p - port.at) < 1e-12) or (abs(q - 1) < 1e-12 and port.at > 1 - 1e-12)):
                            gaps[number] = (len(starts), 0 if abs(p - port.at) < 1e-12 else 1)
                    starts.append(a + (b - a) * p)
                    ends.append(a + (b - a) * q)
                    radii.append(w.radius)
                    owner.append(k)
        self.a, self.b, self.radius, self.owner = np.array(starts), np.array(ends), np.array(radii), np.array(owner)
        self.ports, self.ground, self.sigma, self.finest = list(ports), ground, sigma, finest
        self.length = np.linalg.norm(self.b - self.a, axis=1)
        self.along = (self.b - self.a) / self.length[:, None]
        count = len(self.length)
        if count > MOST:
            raise DesignError(f"{count} pieces are too many ({MOST} at most): a lower top frequency or fewer wires")
        # -- which half functions make a current that flows on: at a node k ends give k - 1 of them, one more where the ground takes it
        points = np.concatenate([self.a, self.b])        # half 0 (falls from the start) then half 1 (rises to the end)
        near = 1e-6 * lam + 1e-9
        order, nodes = {}, []
        for i, p in enumerate(points):
            key = tuple(np.round(p / near / 4).astype(np.int64))
            found = next((order[q] for q in _around(key) if q in order and np.linalg.norm(points[nodes[order[q]][0]] - p) < near), None)
            if found is None:
                order[key] = len(nodes)
                nodes.append([i])
            else:
                nodes[found].append(i)
        rows, cols, signs, n = [], [], [], 0
        for node in nodes:
            out = lambda i: 1.0 if i < count else -1.0      # noqa: E731 - +1: a current along the wire leaves the node
            if ground and abs(points[node[0]][2]) < near:
                for i in node:
                    rows.append(i), cols.append(n), signs.append(out(i))
                    n += 1
            else:
                for i in node[1:]:
                    rows += [i, node[0]]
                    cols += [n, n]
                    signs += [out(i), -out(node[0])]
                    n += 1
        if not n:
            raise DesignError("no current can flow in these wires")
        self.t = np.zeros((2 * count, n))
        self.t[rows, cols] = signs
        self.e = np.zeros((len(ports), n))
        for number in range(len(ports)):
            segment, end = gaps[number]
            self.e[number] = self.t[segment + end * count]
            if not self.e[number].any():
                raise DesignError("a feed or load is at an open end: no current flows there")
        self.table: tuple[Any, ...] | None = None
        self._static()

    # -- integrals over pairs of segments. axis 0: a segment that is tested, axis 1: one that radiates
    def _pairs(self) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, float]]:
        """(start, direction, how much of the current's direction counts, sign of the charge) of the wires and of their images."""
        out = [(self.a, self.along, self.along @ self.along.T, 1.0)]
        if self.ground:
            flip = np.array([1, 1, -1.0])
            out.append((self.a * flip, self.along * flip, self.along @ (self.along * -flip).T, -1.0))
        return out

    def _static(self) -> None:
        self.fixed = []
        square = (self.radius[:, None] ** 2 + self.radius[None, :] ** 2) / 2
        for start, along, _, _ in self._pairs():
            total = np.zeros((2, 2, len(self.a), len(self.a)))
            for s, weight in zip(_FINE, _FINE_W):
                gap = (self.a + s * (self.b - self.a))[:, None, :] - start[None]
                p = np.einsum("mnk,nk->mn", gap, along)
                rho = np.sqrt(np.maximum(np.einsum("mnk,mnk->mn", gap, gap) - p * p, 0) + square)
                far = self.length - p
                whole = np.arcsinh(far / rho) + np.arcsinh(p / rho)
                rising = (p * whole + np.hypot(far, rho) - np.hypot(p, rho)) / self.length
                for i, test in ((0, 1 - s), (1, s)):
                    total[i, 0] += weight * test * (whole - rising)
                    total[i, 1] += weight * test * rising
            self.fixed.append(total * self.length[:, None])

    def prepare(self, low: float, high: float) -> None:
        """For many frequencies from ``low`` to ``high``: the integrals at a few, and a polynomial through them. They are smooth; the
        currents, with their resonances, are solved at each."""
        reach = float(np.linalg.norm(np.ptp(np.concatenate([self.a, self.b]), axis=0))) * (2 if self.ground else 1)
        k0, k1 = 2 * math.pi * low / C0, 2 * math.pi * high / C0
        count = 4 + math.ceil((k1 - k0) * reach / 2)
        at = (k0 + k1) / 2 + (k1 - k0) / 2 * np.cos(math.pi * (np.arange(count) + 0.5) / count)
        self.table = (at, np.array([self.t.T @ (self._matrix(k) * k) @ self.t for k in at]), k0, k1)

    def _reduced(self, k: float) -> np.ndarray:
        if self.table is None or not self.table[2] * (1 - 1e-9) <= k <= self.table[3] * (1 + 1e-9):
            return self.t.T @ self._matrix(k) @ self.t
        at, found, _, _ = self.table
        weights = np.array([np.prod((k - np.delete(at, i)) / (at[i] - np.delete(at, i))) for i in range(len(at))])
        return np.tensordot(weights, found, 1) / k

    def _matrix(self, k: float) -> np.ndarray:
        n = len(self.a)
        square = (self.radius[:, None] ** 2 + self.radius[None, :] ** 2) / 2
        out = np.zeros((2 * n, 2 * n), complex)
        omega = k * C0
        tests = self.a[:, None] + _FEW[None, :, None] * (self.b - self.a)[:, None]
        shapes = np.array([1 - _FEW, _FEW]) * _FEW_W
        for (start, along, turned, sign), fixed in zip(self._pairs(), self.fixed):
            sources = start[:, None] + _FEW[None, :, None] * (along * self.length[:, None])[:, None]
            smooth = np.empty((2, 2, n, n), complex)
            for lo in range(0, n, _FEW_BLOCK):               # in blocks: memory
                part = slice(lo, lo + _FEW_BLOCK)
                r = np.sqrt(((tests[part, None, :, None] - sources[None, :, None, :]) ** 2).sum(-1) + square[part][:, :, None, None])
                g = (np.exp(-1j * k * r) - 1) / r
                smooth[:, :, part] = np.einsum("ip,jq,mnpq->ijmn", shapes, shapes, g)
            whole = fixed + smooth * (self.length[:, None] * self.length)
            charge = sign * whole.sum((0, 1)) / (self.length[:, None] * self.length) / (4j * math.pi * omega * EPS0)
            for i in (0, 1):
                for j in (0, 1):
                    out[i * n:(i + 1) * n, j * n:(j + 1) * n] += 1j * omega * MU0 / (4 * math.pi) * turned * whole[i, j] + charge * (1 if i == j else -1)
        return out

    def solve(self, f: float) -> Solved:
        k, n = 2 * math.pi * f / C0, len(self.a)
        skin = math.sqrt(math.pi * f * MU0 / self.sigma) / (2 * math.pi * self.radius) if self.sigma else np.zeros(n)      # Ω/m of a round wire
        losses = skin * self.length
        first, last = self.t[:n], self.t[n:]
        z = self._reduced(k) + (1 + 1j) * ((first.T * losses) @ first / 3 + (last.T * losses) @ last / 3 + (first.T * losses) @ last / 6 + (last.T * losses) @ first / 6)
        rhs, loads = np.zeros(z.shape[0], complex), []
        for p, e in zip(self.ports, self.e):
            if p.load is None:
                rhs += p.volts * e
            else:
                r, l, c = p.load
                loads.append((e, r + 2j * math.pi * f * l + (1 / (2j * math.pi * f * c) if c else 0)))
                z = z + np.outer(e, e) * loads[-1][1]
        x = np.linalg.solve(z, rhs)
        flows, seen, power = self.t @ x, [], 0.0
        for p, e in zip(self.ports, self.e):
            if p.load is None:
                i = complex(e @ x)
                seen.append(p.volts / i if i else complex(1e12))
                power += (p.volts * np.conj(i)).real / 2
        i0, i1 = flows[:n], flows[n:]
        lost = float((losses / 2 * (abs(i0) ** 2 + abs(i1) ** 2 + (i0 * np.conj(i1)).real) / 3).sum()) + sum(abs(e @ x) ** 2 * q.real / 2 for e, q in loads)
        return Solved(f, np.stack([i0, i1]), seen, power, lost, self)


def _around(key: tuple[int, ...]):
    for dx in (0, -1, 1):
        for dy in (0, -1, 1):
            for dz in (0, -1, 1):
                yield (key[0] + dx, key[1] + dy, key[2] + dz)


def towards(az: Any, el: Any) -> np.ndarray:
    """The unit vector of a direction: ``az`` degrees to the right of straight ahead (y), ``el`` up."""
    a, e = np.radians(az), np.radians(el)
    return np.stack(np.broadcast_arrays(np.sin(a) * np.cos(e), np.cos(a) * np.cos(e), np.sin(e)), -1)


def field_of(s: Solved, az: Any, el: Any) -> tuple[np.ndarray, np.ndarray]:
    """The far field times its distance, V: (level, upright) parts."""
    az, el = np.broadcast_arrays(np.asarray(az, float), np.asarray(el, float))
    m, k = s.mesh, 2 * math.pi * s.f / C0
    look = towards(az, el).reshape(-1, 3)
    a, e = np.radians(az).ravel(), np.radians(el).ravel()
    flat = np.stack([np.cos(a), -np.sin(a), 0 * a], -1)
    up = np.stack([-np.sin(a) * np.sin(e), -np.cos(a) * np.sin(e), np.cos(e)], -1)
    total = np.zeros((len(look), 3), complex)
    for start, along, sign in [(m.a, m.along, 1.0)] + ([(m.a * [1, 1, -1], m.along * [1, 1, -1], -1.0)] if m.ground else []):
        for p, w in zip(_FEW, _FEW_W):
            flow = (s.currents[0] * (1 - p) + s.currents[1] * p) * m.length * w
            total += np.exp(1j * k * look @ (start + along * (m.length * p)[:, None]).T) @ (flow[:, None] * along * sign)
    if m.ground:
        total[e < -1e-9] = 0
    scale = -1j * k * ETA0 / (4 * math.pi)
    return (scale * (total * flat).sum(-1)).reshape(az.shape), (scale * (total * up).sum(-1)).reshape(az.shape)


def gain(s: Solved, az: Any, el: Any) -> np.ndarray:
    """Power gain (a number, not dB) over an even radiator, losses in the antenna counted, mismatch not."""
    level, upright = field_of(s, az, el)
    return (abs(level) ** 2 + abs(upright) ** 2) / (2 * ETA0) * 4 * math.pi / max(s.power, 1e-300)


def radiated(s: Solved, step: float = 5.0) -> float:
    """The power that crosses a sphere, W: it must be what went in less what was lost."""
    el, w = np.polynomial.legendre.leggauss(max(8, int(180 / step)))
    if s.mesh.ground:
        el, w = (el + 1) / 2, w / 2
    az = np.arange(0, 360, step)
    a, b = field_of(s, *np.meshgrid(az, np.degrees(np.arcsin(el))))
    return float((((abs(a) ** 2 + abs(b) ** 2) / (2 * ETA0)).mean(1) * w).sum() * 2 * math.pi)
