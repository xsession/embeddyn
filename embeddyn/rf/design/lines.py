"""Transmission lines from their cross-section: impedance, effective permittivity, loss; and the width for an impedance.

Microstrip: Hammerstad and Jensen (1980) with the dispersion of Kirschning and Jansen (1982) and conductor loss by
Wheeler's incremental inductance rule. Coupled microstrip: Kirschning and Jansen (1984), quasi-static. Stripline: Wheeler
(1978). Coplanar lines: conformal mapping. Lengths are metres, frequencies hertz.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

C0 = 299_792_458.0
MU0 = 4e-7 * math.pi
ETA0 = MU0 * C0
NEPER = 20 / math.log(10)                                    # dB per neper


@dataclass(frozen=True)
class Substrate:
    """A board: relative permittivity, thickness between line and ground (stripline: between the grounds), copper
    thickness, loss tangent, conductivity and roughness."""
    er: float = 4.3
    h: float = 1.6e-3
    t: float = 35e-6
    tand: float = 0.02
    sigma: float = 5.8e7
    rough: float = 0.0

    def __post_init__(self) -> None:
        if not (self.er >= 1 and self.h > 0 and self.t >= 0 and self.tand >= 0 and self.sigma > 0 and self.rough >= 0):
            raise ValueError("substrate: er at least 1, h and sigma above 0, t, tand and roughness not negative")


@dataclass(frozen=True)
class Line:
    """What a line does at the frequencies asked for."""
    z0: np.ndarray
    eeff: np.ndarray
    alpha: np.ndarray                                        # nepers per metre

    def gamma(self, f: np.ndarray) -> np.ndarray:
        return self.alpha + 2j * math.pi * np.asarray(f) * np.sqrt(self.eeff) / C0


def _surface(sub: Substrate, f: np.ndarray) -> np.ndarray:
    """Surface resistance, with Hammerstad's factor for roughness."""
    rs = np.sqrt(math.pi * f * MU0 / sub.sigma)
    if sub.rough:
        depth = np.sqrt(1 / (math.pi * np.maximum(f, 1.0) * MU0 * sub.sigma))
        rs = rs * (1 + 2 / math.pi * np.arctan(1.4 * (sub.rough / depth) ** 2))
    return rs


def _conductor(z0: np.ndarray, zair: Callable[[float], float], rs: np.ndarray, size: float) -> np.ndarray:
    """Wheeler's rule: the resistance is that of the inductance gained when every surface recedes a little."""
    step = size * 1e-4
    dl = (zair(step) - zair(0.0)) / C0 / step
    return rs / MU0 * max(dl, 0.0) / (2 * z0)


# -- microstrip --------------------------------------------------------------------------------------------------------------
def _z01(u: float) -> float:
    f = 6 + (2 * math.pi - 6) * math.exp(-((30.666 / u) ** 0.7528))
    return ETA0 / (2 * math.pi) * math.log(f / u + math.sqrt(1 + 4 / u ** 2))


def _ee(u: float, er: float) -> float:
    a = 1 + math.log((u ** 4 + (u / 52) ** 2) / (u ** 4 + 0.432)) / 49 + math.log(1 + (u / 18.1) ** 3) / 18.7
    b = 0.564 * ((er - 0.9) / (er + 3)) ** 0.053
    return (er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u) ** (-a * b)


def _microstrip0(w: float, h: float, t: float, er: float) -> tuple[float, float]:
    """Quasi-static impedance and effective permittivity."""
    u = w / h
    u1 = ur = u
    if t > 0:
        th = t / h
        du = th / math.pi * math.log(1 + 4 * math.e / (th / math.tanh(math.sqrt(6.517 * u)) ** 2))
        u1 = u + du
        ur = u + du * (1 + 1 / math.cosh(math.sqrt(er - 1))) / 2
    ee = _ee(ur, er)
    return _z01(ur) / math.sqrt(ee), ee * (_z01(u1) / _z01(ur)) ** 2


def microstrip(w: float, sub: Substrate, f: Any) -> Line:
    if w <= 0:
        raise ValueError("a microstrip line needs a width above 0")
    f = np.atleast_1d(np.asarray(f, dtype=float))
    z, ee = _microstrip0(w, sub.h, sub.t, sub.er)
    u, er, fn = w / sub.h, sub.er, f * 1e-9 * sub.h * 1e3      # GHz mm
    p1 = 0.27488 + u * (0.6315 + 0.525 / (1 + 0.0157 * fn) ** 20) - 0.065683 * math.exp(-8.7513 * u)
    p2 = 0.33622 * (1 - math.exp(-0.03442 * er))
    p3 = 0.0363 * math.exp(-4.6 * u) * (1 - np.exp(-((fn / 38.7) ** 4.97)))
    p4 = 1 + 2.751 * (1 - math.exp(-((er / 15.916) ** 8)))
    eef = er - (er - ee) / (1 + p1 * p2 * ((0.1844 + p3 * p4) * fn) ** 1.5763)
    zf = z * np.sqrt(ee / eef) * ((eef - 1) / (ee - 1) if ee > 1 + 1e-9 else 1)
    dielectric = math.pi * f / C0 * er * (eef - 1) / (np.sqrt(eef) * (er - 1)) * sub.tand if er > 1 else 0 * f
    copper = _conductor(zf, lambda n: _microstrip0(w - 2 * n, sub.h + 2 * n, max(sub.t - 2 * n, 0), 1.0)[0], _surface(sub, f),
                        min(w, sub.h, sub.t or sub.h))
    return Line(zf, eef, dielectric + copper)


def open_end(w: float, sub: Substrate) -> float:
    """How much longer an open microstrip end looks (Hammerstad)."""
    u, ee = w / sub.h, _microstrip0(w, sub.h, sub.t, sub.er)[1]
    return 0.412 * sub.h * (ee + 0.3) / (ee - 0.258) * (u + 0.264) / (u + 0.8)


def via_inductance(diameter: float, h: float) -> float:
    """A plated hole to ground (Goldfarb and Pucel)."""
    r = diameter / 2
    d = math.sqrt(r * r + h * h)
    return MU0 / (2 * math.pi) * (h * math.log((h + d) / r) + 1.5 * (r - d))


# -- coupled microstrip ------------------------------------------------------------------------------------------------------
def coupled_microstrip(w: float, s: float, sub: Substrate, f: Any) -> tuple[Line, Line]:
    """The even and the odd mode of two equal lines with the gap ``s``."""
    if w <= 0 or s <= 0:
        raise ValueError("coupled lines need a width and a gap above 0")
    f = np.atleast_1d(np.asarray(f, dtype=float))
    u, g, er = w / sub.h, s / sub.h, sub.er
    z, ee = _microstrip0(w, sub.h, 0.0, er)
    v = u * (20 + g * g) / (10 + g * g) + g * math.exp(-g)
    eve = _ee(v, er)
    ao = 0.7287 * (ee - (er + 1) / 2) * (1 - math.exp(-0.179 * u))
    bo = 0.747 * er / (0.15 + er)
    co = bo - (bo - 0.207) * math.exp(-0.414 * u)
    do = 0.593 + 0.694 * math.exp(-0.562 * u)
    odd = ((er + 1) / 2 + ao - ee) * math.exp(-co * g ** do) + ee
    g10 = lambda a: math.log(g ** 10 / (1 + (g / a) ** 10))      # noqa: E731
    q1 = 0.8695 * u ** 0.194
    q2 = 1 + 0.7519 * g + 0.189 * g ** 2.31
    q3 = 0.1975 + (16.6 + (8.4 / g) ** 6) ** -0.387 + g10(3.4) / 241
    q4 = 2 * q1 / q2 / (math.exp(-g) * u ** q3 + (2 - math.exp(-g)) * u ** -q3)
    q5 = 1.794 + 1.14 * math.log(1 + 0.638 / (g + 0.517 * g ** 2.43))
    q6 = 0.2305 + g10(5.8) / 281.3 + math.log(1 + 0.598 * g ** 1.154) / 5.1
    q7 = (10 + 190 * g * g) / (1 + 82.3 * g ** 3)
    q8 = math.exp(-6.5 - 0.95 * math.log(g) - (g / 0.15) ** 5)
    q9 = math.log(q7) * (q8 + 1 / 16.5)
    q10 = (q2 * q4 - q5 * math.exp(math.log(u) * q6 * u ** -q9)) / q2
    k = z / ETA0 * math.sqrt(ee)
    single = microstrip(w, sub, f)
    out = []
    for e, q in ((eve, q4), (odd, q10)):
        zm = z * math.sqrt(ee / e) / (1 - k * q)
        # dispersion and loss follow the single line: good for the weak to moderate coupling of filters
        ef = e * single.eeff / _microstrip0(w, sub.h, sub.t, er)[1]
        out.append(Line(np.full(f.shape, zm), np.minimum(ef, er), single.alpha * float(single.z0[0]) / zm if zm else single.alpha))
    return out[0], out[1]


# -- stripline, coplanar, coax, waveguide --------------------------------------------------------------------------------------
def _stripline0(w: float, b: float, t: float) -> float:
    """In air, between two grounds ``b`` apart (Wheeler)."""
    x = t / b
    dw = 0.0
    if x > 0:
        n = 2 / (1 + 2 / 3 * x / (1 - x))
        dw = x / (math.pi * (1 - x)) * (1 - 0.5 * math.log((x / (2 - x)) ** 2 + (0.0796 * x / (w / b + 1.1 * x)) ** n))
    m = w / (b - t) + dw
    a = 8 / (math.pi * m)
    return 30 * math.log(1 + 4 / (math.pi * m) * (a + math.sqrt(a * a + 6.27)))


def stripline(w: float, sub: Substrate, f: Any) -> Line:
    f = np.atleast_1d(np.asarray(f, dtype=float))
    if w <= 0 or sub.t >= sub.h:
        raise ValueError("a stripline needs a width above 0 and copper thinner than the space between the grounds")
    z = np.full(f.shape, _stripline0(w, sub.h, sub.t) / math.sqrt(sub.er))
    copper = _conductor(z, lambda n: _stripline0(w - 2 * n, sub.h + 2 * n, max(sub.t - 2 * n, 0)), _surface(sub, f), min(w, sub.h, sub.t or sub.h))
    return Line(z, np.full(f.shape, sub.er), math.pi * f / C0 * math.sqrt(sub.er) * sub.tand + copper)


def _k(k: float) -> float:
    """Complete elliptic integral of the first kind, by the arithmetic-geometric mean."""
    a, b = 1.0, math.sqrt(max(1 - k * k, 1e-300))
    while abs(a - b) > 1e-15 * a:
        a, b = (a + b) / 2, math.sqrt(a * b)
    return math.pi / (2 * a)


def _ratio(k: float) -> float:
    return _k(k) / _k(math.sqrt(max(1 - k * k, 0.0)))


def coplanar(w: float, gap: float, sub: Substrate, f: Any, ground: bool = True) -> Line:
    """Coplanar waveguide, with or without a ground plane below. Thin copper."""
    f = np.atleast_1d(np.asarray(f, dtype=float))
    if w <= 0 or gap <= 0:
        raise ValueError("a coplanar line needs a width and a gap above 0")

    def solve(w: float, gap: float, h: float, er: float) -> tuple[float, float]:
        a, b = w / 2, w / 2 + gap
        top = _ratio(a / b)
        if ground:
            low = _ratio(math.tanh(math.pi * a / (2 * h)) / math.tanh(math.pi * b / (2 * h)))
            ee = (top + er * low) / (top + low)
            return 60 * math.pi / math.sqrt(ee) / (top + low), ee
        low = _ratio(math.exp(min(0, math.pi * (a - b) / (2 * h))) * (1 - math.exp(-math.pi * a / h)) / (1 - math.exp(-math.pi * b / h)))
        ee = 1 + (er - 1) / 2 * low / top
        return 30 * math.pi / math.sqrt(ee) / top, ee

    z, ee = solve(w, gap, sub.h, sub.er)
    zf = np.full(f.shape, z)
    copper = _conductor(zf, lambda n: solve(w - 2 * n, gap + 2 * n, sub.h + 2 * n, 1.0)[0], _surface(sub, f), min(w, gap, sub.h))
    loss = math.pi * f / C0 * sub.er * (ee - 1) / (math.sqrt(ee) * (sub.er - 1)) * sub.tand if sub.er > 1 else 0 * f
    return Line(zf, np.full(f.shape, ee), loss + copper)


def coax(d: float, big: float, er: float, f: Any, tand: float = 0.0, sigma: float = 5.8e7) -> Line:
    f = np.atleast_1d(np.asarray(f, dtype=float))
    if not 0 < d < big:
        raise ValueError("coax: the inner conductor must be thinner than the shield")
    z = ETA0 / (2 * math.pi) / math.sqrt(er) * math.log(big / d)
    rs = np.sqrt(math.pi * f * MU0 / sigma)
    return Line(np.full(f.shape, z), np.full(f.shape, er), rs / (2 * math.pi * z) * (1 / d + 1 / big) + math.pi * f / C0 * math.sqrt(er) * tand)


def waveguide(a: float, b: float, f: float, er: float = 1.0) -> dict[str, float | None]:
    """Rectangular waveguide, TE10."""
    if not 0 < b <= a:
        raise ValueError("waveguide: a is the wide side")
    cut = C0 / (2 * a * math.sqrt(er))
    following = min(2 * cut, C0 / (2 * b * math.sqrt(er)))
    out: dict[str, float | None] = {"cutoff_hz": cut, "next_mode_hz": following, "guide_wavelength": None, "z_te": None}
    if f > cut:
        root = math.sqrt(1 - (cut / f) ** 2)
        out |= {"guide_wavelength": C0 / (f * math.sqrt(er)) / root, "z_te": ETA0 / math.sqrt(er) / root}
    return out


# -- synthesis ---------------------------------------------------------------------------------------------------------------
def _bisect(fn: Callable[[float], float], low: float, high: float, what: str) -> float:
    """The width where ``fn`` (falling with it) is 0, on a logarithmic scale."""
    if fn(low) < 0 or fn(high) > 0:
        raise ValueError(f"no {what} on this board: it needs a line narrower than {low * 1e6:.3g} µm or wider than {high * 1e3:.3g} mm")
    for _ in range(80):
        mid = math.sqrt(low * high)
        low, high = (mid, high) if fn(mid) > 0 else (low, mid)
    return math.sqrt(low * high)


def width_for(z0: float, kind: str, sub: Substrate, f: float, gap: float = 0.0) -> float:
    fns = {"microstrip": lambda w: microstrip(w, sub, f), "stripline": lambda w: stripline(w, sub, f),
           "cpwg": lambda w: coplanar(w, gap, sub, f), "cpw": lambda w: coplanar(w, gap, sub, f, ground=False)}
    if kind not in fns:
        raise ValueError(f"no width can be found for {kind!r}")
    return _bisect(lambda w: float(fns[kind](w).z0[0]) - z0, sub.h * 1e-3, sub.h * 60, f"{z0:g} Ω {kind}")


def coupled_for(ze: float, zo: float, sub: Substrate, f: float) -> tuple[float, float]:
    """Width and gap of coupled microstrip lines with these mode impedances."""
    if not ze > zo > 0:
        raise ValueError("the even mode's impedance is the higher one")

    def off(w: float, s: float) -> tuple[float, float]:
        e, o = coupled_microstrip(w, s, sub, f)
        return math.log(float(e.z0[0]) / ze), math.log(float(o.z0[0]) / zo)

    x = [math.log(width_for(math.sqrt(ze * zo), "microstrip", sub, f)), math.log(sub.h * 0.3)]
    for _ in range(60):
        r = off(math.exp(x[0]), math.exp(x[1]))
        if max(map(abs, r)) < 1e-9:
            break
        d = 1e-5
        a = off(math.exp(x[0] + d), math.exp(x[1]))
        b = off(math.exp(x[0]), math.exp(x[1] + d))
        j = np.array([[(a[0] - r[0]) / d, (b[0] - r[0]) / d], [(a[1] - r[1]) / d, (b[1] - r[1]) / d]])
        try:
            step = np.linalg.solve(j, -np.array(r))
        except np.linalg.LinAlgError:
            break
        step *= min(1, 0.7 / max(abs(step).max(), 1e-12))
        x = [min(max(x[0] + step[0], math.log(sub.h * 0.01)), math.log(sub.h * 30)),
             min(max(x[1] + step[1], math.log(sub.h * 1e-3)), math.log(sub.h * 20))]
    w, s = math.exp(x[0]), math.exp(x[1])
    if max(map(abs, off(w, s))) > 1e-3:
        raise ValueError(f"no coupled lines with {ze:.4g} Ω and {zo:.4g} Ω on this board")
    return w, s
