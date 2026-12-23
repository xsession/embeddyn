"""Synthesis: filters, matching networks, dividers, couplers and pads. Everything returns parts of a design (:mod:`.circuit`)."""
from __future__ import annotations

import cmath
import math
from typing import Any

import numpy as np

from .circuit import DesignError
from .lines import NEPER, Substrate, coupled_for, open_end, microstrip, width_for
from .units import engineering

E_SERIES = {
    "E12": [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2],
    "E24": [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1],
    "E96": [round(10 ** (i / 96), 2) for i in range(96)],
}
SHAPES = ("butterworth", "chebyshev", "bessel", "elliptic")
BANDS = ("lowpass", "highpass", "bandpass", "bandstop")


def nearest(v: float, series: str) -> float:
    if series not in E_SERIES:
        raise DesignError(f"there is no series {series!r}")
    decade = 10.0 ** math.floor(math.log10(v))
    return min((m * decade * k for m in E_SERIES[series] for k in (0.1, 1, 10)), key=lambda x: abs(math.log(x / v)))


def to_series(parts: list[dict[str, Any]], series: str) -> list[dict[str, Any]]:
    """The same parts with values that can be bought."""
    out = []
    for p in parts:
        key = {"R": "r", "L": "l", "C": "c"}.get(p["type"])
        out.append(p | {key: engineering(nearest(_number(p[key]), series))} if key else p)
    return out


def _number(v: Any) -> float:
    from .units import value
    return value(v)


def _part(name: str, kind: str, nodes: list[str], **values: float | str) -> dict[str, Any]:
    return {"id": name, "type": kind, "nodes": nodes, **{k: engineering(v, 5) if isinstance(v, float) else v for k, v in values.items()}}


def _mm(v: float) -> str:
    return f"{v * 1e3:.4g}mm"


def _need(ok: bool, text: str) -> None:
    if not ok:
        raise DesignError(text)


# -- prototypes: a ladder from its reflection -------------------------------------------------------------------------------------------
def _polynomials(shape: str, n: int, ripple: float, stop: float) -> tuple[np.ndarray, np.ndarray, list[float]]:
    """E and F of S11 = F/E, and the finite transmission zeros, for a cut-off at 1 rad/s."""
    from scipy import signal
    if shape == "elliptic":
        z, p, k = signal.ellipap(n, ripple, stop)
    elif shape == "bessel":
        z, p, k = signal.besselap(n, norm="mag")
    elif shape == "chebyshev":
        z, p, k = signal.cheb1ap(n, ripple)
    else:
        z, p, k = signal.buttap(n)
    e = np.real(np.poly(p))
    num = np.real(k * np.poly(z)) if len(z) else np.array([k])
    # F(s)F(-s) = E(s)E(-s) - P(s)P(-s)
    def para(a: np.ndarray) -> np.ndarray:
        b = a.copy()
        b[-2::-2] *= -1
        return np.polymul(a, b)
    ff = np.polysub(para(e), para(num))
    if shape == "elliptic":
        # reflection zeros of an elliptic filter are double on the axis: take them from the characteristic function
        w = 1 / np.sort(np.unique(np.round(np.abs(z.imag), 12))) * _edge(z, p, k, ripple)
        zeros = np.concatenate([1j * w, -1j * w, [0]])
        f = np.real(np.poly(zeros)) * e[0]
    elif shape == "chebyshev":
        zeros = [1j * math.cos((2 * i + 1) * math.pi / (2 * n)) for i in range(n)]
        f = np.real(np.poly(zeros)) * e[0]
    elif shape == "butterworth":
        f = np.concatenate([[1.0], np.zeros(n)]) * e[0]
    else:
        roots = np.roots(np.trim_zeros(np.where(np.abs(ff) < 1e-10 * np.abs(ff).max(), 0, ff), "f"))
        low = sorted(roots, key=lambda r: r.real)[:n]
        f = np.real(np.poly(low)) * e[0]
    return e, f, sorted(set(np.round(np.abs(np.imag(z)), 12))) if len(z) else []


def _edge(z: np.ndarray, p: np.ndarray, k: float, ripple: float) -> float:
    """Where an elliptic low-pass is as far down as in its passband: reflection zero times transmission zero = this squared (its stopband edge)."""
    from scipy.optimize import brentq
    h = lambda w: abs(k * np.prod(1j * w - z) / np.prod(1j * w - p))                 # noqa: E731
    first = np.min(np.abs(z.imag))
    # the response falls from the cut-off to its first zero; the stopband floor repeats beyond: the edge has the floor's level
    grid = np.linspace(first, first * 3 if len(set(np.abs(z.imag))) == 1 else np.sort(np.unique(np.round(np.abs(z.imag), 12)))[1], 4001)
    floor = max(h(w) for w in grid) if len(set(np.round(np.abs(z.imag), 12))) > 1 else max(h(w) for w in np.linspace(first, 60 * first, 200001))
    return float(brentq(lambda w: h(w) - floor, 1.0, first))


def prototype(shape: str, n: int, ripple: float = 0.1, stop: float = 40.0) -> tuple[list[dict[str, float]], float]:
    """Normalised low-pass ladder that starts with a shunt branch: ``{"c": g}``, ``{"l": g}`` or a trap ``{"l": .., "c": ..}`` in series,
    and its load resistance. Cut-off 1 rad/s: the 3 dB point, or the ripple's edge of Chebyshev and elliptic filters."""
    _need(shape in SHAPES, f"a filter shape is one of {', '.join(SHAPES)}")
    _need(1 <= n <= (9 if shape in ("elliptic", "bessel") else 15), "order: 1 to 15, elliptic and Bessel up to 9")
    if shape in ("chebyshev", "elliptic"):
        _need(0.001 <= ripple <= 3, "ripple: 0.001 to 3 dB")
    if shape == "elliptic":
        _need(n % 2 == 1 and n >= 3, "elliptic filters are made with an odd order of 3 or more")
        _need(ripple < stop <= 120, "the stopband attenuation must be above the ripple, 120 dB at most")
    if shape in ("butterworth", "chebyshev"):                                          # the closed formulas, starting with the shunt part
        g = []
        if shape == "butterworth":
            g = [2 * math.sin((2 * k - 1) * math.pi / (2 * n)) for k in range(1, n + 1)]
            load = 1.0
        else:
            beta = math.log(1 / math.tanh(ripple * math.log(10) / 40))
            gam = math.sinh(beta / (2 * n))
            a = [math.sin((2 * k - 1) * math.pi / (2 * n)) for k in range(1, n + 1)]
            b = [gam ** 2 + math.sin(k * math.pi / n) ** 2 for k in range(1, n + 1)]
            g = [2 * a[0] / gam]
            for k in range(1, n):
                g.append(4 * a[k - 1] * a[k] / (b[k - 1] * g[-1]))
            load = 1.0 if n % 2 else math.tanh(beta / 4) ** 2                            # after a series part: a resistance below 1
        return [({"c": x} if i % 2 == 0 else {"l": x}) for i, x in enumerate(g)], load
    e, f, zeros = _polynomials(shape, n, ripple, stop)
    # Y = (E - F)/(E + F) or its inverse: the one whose pole at infinity gives a shunt C first
    top, bottom = np.polyadd(e, f), np.polysub(e, f)
    bottom = np.where(np.abs(bottom) < 1e-11 * np.abs(bottom).max(), 0, bottom)
    num, den = top, np.trim_zeros(bottom, "f")                                          # admittance num/den, degree one higher
    if not zeros:
        return _ladder(num, den)
    best: tuple[list[dict[str, float]], float, float] | None = None
    from itertools import permutations
    for perm in list(permutations(zeros))[:24]:                                         # not every order of the zeros gives positive parts
        try:
            got = _traps(num, den, list(perm))
        except (ZeroDivisionError, ValueError, FloatingPointError):
            continue
        values = [v for b in got[0] for v in b.values()]
        if min(values) > 0 and abs(got[1] - 1) < 1e-3:
            spread = max(values) / min(values)
            if best is None or spread < best[2]:
                best = (*got, spread)
    if best is None:
        raise DesignError("this elliptic filter has no ladder with positive parts: another ripple or attenuation")
    return best[0], best[1]


def _clean(p: np.ndarray, tol: float = 1e-8) -> np.ndarray:
    return np.trim_zeros(np.where(np.abs(p) < tol * np.abs(p).max(), 0, p), "f")


def _ladder(num: np.ndarray, den: np.ndarray) -> tuple[list[dict[str, float]], float]:
    """Continued fraction at infinity: num is one degree above den, and each remainder two degrees below num."""
    out: list[dict[str, float]] = []
    while True:
        g = num[0] / den[0]
        shunt = len(out) % 2 == 0
        out.append({"c": float(g)} if shunt else {"l": float(g)})
        if len(den) == 1:
            end = float(num[1] / den[0])                                                      # a conductance after a shunt part
            return out, 1 / end if shunt else end
        num, den = den, np.polysub(num, np.polymul([g, 0], den))[2:]


def _traps(num: np.ndarray, den: np.ndarray, zeros: list[float]) -> tuple[list[dict[str, float]], float]:
    """Shunt C, series trap (parallel L and C) for each transmission zero, last shunt C."""
    out: list[dict[str, float]] = []
    for w in zeros:
        s = 1j * w
        y = np.polyval(num, s) / np.polyval(den, s)
        c = float((y / s).real)                                                             # what is left has a zero of admittance at w
        out.append({"c": c})
        num = np.polysub(num, np.polymul([c, 0], den))
        num, rest = np.polydiv(num, [1, 0, w * w])                                           # that zero, taken out
        if np.abs(rest).max() > 1e-4 * np.abs(num).max():
            raise ValueError("lost precision")
        k = float((np.polyval(den, s) / (np.polyval(num, s) * s)).real)                       # Z = k s / (s² + w²) + rest
        out.append({"c": 1 / k, "l": k / (w * w)})
        den, rest = np.polydiv(np.polysub(den, np.polymul([k, 0], num)), [1, 0, w * w])
        if np.abs(rest).max() > 1e-4 * np.abs(den).max():
            raise ValueError("lost precision")
        num, den = _clean(num, 1e-7), _clean(den, 1e-7)
    if len(num) != 2 or len(den) != 1:
        raise ValueError("lost precision")
    out.append({"c": float(num[0] / den[0])})
    return out, float(den[0] / num[1])


def order_for(shape: str, ripple: float, attenuation: float, ratio: float) -> int:
    """The lowest order with ``attenuation`` dB at ``ratio`` times the cut-off (low-pass)."""
    _need(ratio > 1 and attenuation > 0, "the stop frequency lies outside the passband and has an attenuation above 0 dB")
    from scipy import signal
    if shape == "elliptic":
        n = signal.ellipord(1, ratio, ripple, attenuation, analog=True)[0]
        return max(3, n + 1 - n % 2)
    for n in range(1, 16 if shape != "bessel" else 10):
        b, a = {"butterworth": lambda: signal.butter(n, 1, analog=True), "chebyshev": lambda: signal.cheby1(n, ripple, 1, analog=True),
                "bessel": lambda: signal.bessel(n, 1, analog=True, norm="mag")}[shape]()
        if -20 * math.log10(abs(signal.freqs(b, a, [ratio])[1][0])) >= attenuation:
            return n
    raise DesignError("no order up to 15 is steep enough: an elliptic filter, or a stop frequency further out")


# -- lumped filters ---------------------------------------------------------------------------------------------------------------------
def lumped_filter(band: str, shape: str, n: int, f1: float, f2: float = 0.0, z0: float = 50.0, ripple: float = 0.1, stop: float = 40.0,
                  first: str = "shunt", q_l: float = 0.0, q_c: float = 0.0) -> dict[str, Any]:
    _need(band in BANDS, f"a filter is one of {', '.join(BANDS)}")
    _need(f1 > 0 and z0 > 0, "frequency and impedance above 0")
    wide = band in ("bandpass", "bandstop")
    _need(not wide or f2 > f1, "the upper edge must be above the lower one")
    _need(first in ("shunt", "series"), "the first branch is shunt or series")
    _need(not (wide and shape == "elliptic"), "elliptic filters are made as low-pass and high-pass")
    ladder, load = prototype(shape, n, ripple, stop)
    if first == "series":                                                                   # the dual network
        _need(shape != "elliptic", "the elliptic ladder starts with a shunt part")
        ladder, load = [({"l": b["c"]} if "c" in b else {"c": b["l"]}) for b in ladder], 1 / load
    w1 = 2 * math.pi * f1
    w0 = 2 * math.pi * math.sqrt(f1 * f2) if wide else w1
    d = (f2 - f1) / math.sqrt(f1 * f2) if wide else 1.0
    parts: list[dict[str, Any]] = []
    node, count, at = "in", {"L": 0, "C": 0}, 0

    def add(kind: str, v: float, a: str, b: str) -> None:
        count[kind] += 1
        extra = {"q": q_l if kind == "L" else q_c} if (q_l if kind == "L" else q_c) else {}
        parts.append(_part(f"{kind}{count[kind]}", kind, [a, b], **{kind.lower(): float(v)}) | extra)

    def element(kind: str, g: float, a: str, b: str, series: bool) -> None:
        """One prototype part between a and b after the band's transformation."""
        l0, c0 = g * z0, g / z0
        if band == "lowpass":
            add(kind, (l0 if kind == "L" else c0) / w1, a, b)
        elif band == "highpass":
            add("C" if kind == "L" else "L", 1 / (w1 * l0) if kind == "L" else 1 / (w1 * c0), a, b)
        else:
            in_series = (kind == "L") == (band == "bandpass")                                 # the pair: in series or parallel
            if band == "bandpass":
                lv, cv = (l0 / (d * w0), d / (w0 * l0)) if kind == "L" else (d / (w0 * c0), c0 / (d * w0))
            else:
                lv, cv = (l0 * d / w0, 1 / (w0 * d * l0)) if kind == "L" else (1 / (w0 * d * c0), c0 * d / w0)
            if in_series:
                mid = f"m{len(parts) + 1}"
                add("L", lv, a, mid)
                add("C", cv, mid, b)
            else:
                add("L", lv, a, b)
                add("C", cv, a, b)

    shunt = first == "shunt"
    total = sum(1 for i, _ in enumerate(ladder) if (i % 2 == 0) != shunt)
    for i, branch in enumerate(ladder):
        if (i % 2 == 0) == shunt:
            element("C", branch["c"], node, "0", False)
        else:
            at += 1
            following = "out" if at == total else f"n{at}"
            element("L", branch["l"], node, following, True)
            if "c" in branch:
                element("C", branch["c"], node, following, True)
            node = following
    notes = []
    if abs(load - 1) > 1e-6:
        notes.append(f"An even order with ripple needs {z0 * load:.4g} Ω at the output; an odd one keeps {z0:g} Ω.")
    if total == 0:
        parts.append(_part("R1", "R", ["in", "out"], r=1e-6))
    return {"parts": parts, "ports": [{"node": "in", "z": z0}, {"node": "out", "z": round(z0 * load, 6)}], "notes": notes,
            "sweep": _span(f1, f2 if wide else f1, wide)}


def _span(f1: float, f2: float, wide: bool) -> dict[str, Any]:
    if wide:
        f0, width = math.sqrt(f1 * f2), f2 - f1
        return {"start": max(f0 - 3 * width, f0 / 20), "stop": f0 + 3 * width, "points": 401}
    return {"start": f1 / 20, "stop": f1 * 4, "points": 401}


# -- line filters -----------------------------------------------------------------------------------------------------------------------------
def _inverters(shape: str, n: int, ripple: float) -> list[float]:
    ladder, load = prototype(shape, n, ripple)
    g = [1.0, *[v for b in ladder for v in b.values()]]
    # after a series part the load counts as a conductance
    return [*g, load if n % 2 else 1 / load]


def stepped_lowpass(shape: str, n: int, f1: float, sub: Substrate, z0: float = 50.0, ripple: float = 0.1, low: float = 20.0, high: float = 110.0) -> dict[str, Any]:
    """Stepped-impedance low-pass: wide lines for the capacitors, narrow ones for the inductors."""
    _need(shape != "elliptic", "a stepped-impedance filter has no transmission zeros")
    _need(low < z0 < high and f1 > 0, "the low impedance lies below z0, the high one above")
    ladder, load = prototype(shape, n, ripple)
    parts, node, notes = [], "in", []
    wl, wh = width_for(low, "microstrip", sub, f1), width_for(high, "microstrip", sub, f1)
    for i, branch in enumerate(ladder):
        cap = "c" in branch
        z, w = (low, wl) if cap else (high, wh)
        x = branch["c"] * low / z0 if cap else branch["l"] * z0 / high
        _need(x < math.pi / 2, "a section would be longer than a quarter wave: impedances further apart, or a lower order")
        beta = 2 * math.pi * f1 * math.sqrt(float(microstrip(w, sub, f1).eeff[0])) / 299_792_458.0
        following = "out" if i == n - 1 else f"n{i + 1}"
        parts.append(_part(f"TL{i + 1}", "MLIN", [node, following], w=_mm(w), l=_mm(x / beta)))
        node = following
    if x > math.pi / 4:
        notes.append("Sections beyond an eighth of a wavelength shift the cut-off: optimise the lengths.")
    notes.append("The steps in width are not modelled; check with an EM simulation.")
    return {"parts": parts, "ports": [{"node": "in", "z": z0}, {"node": "out", "z": round(z0 * load, 6)}], "notes": notes, "sweep": _span(f1, f1, False)}


def coupled_bandpass(shape: str, n: int, f1: float, f2: float, sub: Substrate | None, z0: float = 50.0, ripple: float = 0.1) -> dict[str, Any]:
    """Edge-coupled half-wave resonators; without a substrate as ideal coupled lines."""
    _need(shape != "elliptic", "an edge-coupled filter has no transmission zeros of its own")
    _need(0 < f1 < f2, "the upper edge must be above the lower one")
    f0 = (f1 + f2) / 2
    d = (f2 - f1) / f0
    _need(d < 0.35, "edge-coupled lines make filters up to about 20 % wide")
    g = _inverters(shape, n, ripple)
    parts, notes = [], []
    for i in range(n + 1):
        j = (math.sqrt(math.pi * d / (2 * g[0] * g[1])) if i == 0 else math.sqrt(math.pi * d / (2 * g[n] * g[n + 1])) if i == n
             else math.pi * d / (2 * math.sqrt(g[i] * g[i + 1])))
        ze, zo = z0 * (1 + j + j * j), z0 * (1 - j + j * j)
        a, b = "in" if i == 0 else f"n{i}", "out" if i == n else f"n{i + 1}"
        nodes = [a, f"o{2 * i + 1}", f"o{2 * i + 2}", b]                                     # in at one end, out at the other end of the other line
        if sub is None:
            parts.append(_part(f"CL{i + 1}", "CLIN", nodes, ze=float(ze), zo=float(zo), deg=90, f0=float(f0)))
        else:
            w, s = coupled_for(ze, zo, sub, f0)
            e = float(np.mean([m.eeff[0] for m in _modes(w, s, sub, f0)]) if w else 1)
            length = 299_792_458.0 / (4 * f0 * math.sqrt(e)) - open_end(w, sub) / 2
            parts.append(_part(f"CL{i + 1}", "MCLIN", nodes, w=_mm(w), s=_mm(s), l=_mm(length)))
            if s < 0.1e-3:
                notes.append(f"CL{i + 1} needs a gap of {s * 1e3:.3f} mm: finer than most boards; a thicker board or a narrower band widens it.")
    if sub is not None:
        notes.append("The even and odd waves travel at different speeds in microstrip, which shifts the band a little: tune the lengths.")
    return {"parts": parts, "ports": [{"node": "in", "z": z0}, {"node": "out", "z": z0}], "notes": notes, "sweep": _span(f1, f2, True)}


def _modes(w: float, s: float, sub: Substrate, f: float) -> tuple[Any, Any]:
    from .lines import coupled_microstrip
    return coupled_microstrip(w, s, sub, f)


def stub_bandpass(shape: str, n: int, f1: float, f2: float, z0: float = 50.0, ripple: float = 0.1) -> dict[str, Any]:
    """Shorted quarter-wave stubs between quarter-wave lines, ideal: for wide bands (narrow ones need very low impedances)."""
    _need(shape != "elliptic" and 0 < f1 < f2, "a Butterworth, Chebyshev or Bessel shape, and the upper edge above the lower one")
    f0 = (f1 + f2) / 2
    d = (f2 - f1) / f0
    g = _inverters(shape, n, ripple)
    parts, node = [], "in"
    lowest = 1e9
    for i in range(1, n + 1):
        z = math.pi * z0 * d / (4 * g[i])
        lowest = min(lowest, z)
        parts.append(_part(f"ST{i}", "TLSC", [node], z=float(z), deg=90, f0=float(f0)))
        if i < n:
            following = "out" if i == n - 1 else f"n{i}"
            parts.append(_part(f"TL{i}", "TLIN", [node, following], z=float(z0), deg=90, f0=float(f0)))
            node = following
    if n == 1:
        parts.append(_part("R1", "R", ["in", "out"], r=1e-6))
    notes = [f"The lowest stub impedance is {lowest:.3g} Ω" + ("; below about 15 Ω it cannot be built as one line." if lowest < 15 else "."),
             "The formula is for narrow bands: the edges come out somewhat inside; tune or optimise the stubs."]
    return {"parts": parts, "ports": [{"node": "in", "z": z0}, {"node": "out", "z": z0}], "notes": notes, "sweep": _span(f1, f2, True)}


def to_microstrip(parts: list[dict[str, Any]], sub: Substrate) -> list[dict[str, Any]]:
    """Ideal lines and stubs as microstrip on a board."""
    out = []
    for p in parts:
        if p["type"] in ("TLIN", "TLOC", "TLSC"):
            f0, z, deg = _number(p["f0"]), _number(p["z"]), _number(p["deg"])
            w = width_for(z, "microstrip", sub, f0)
            length = deg / 360 * 299_792_458.0 / (f0 * math.sqrt(float(microstrip(w, sub, f0).eeff[0])))
            if p["type"] == "TLOC":
                length -= open_end(w, sub)
            _need(length > 0, f"{p['id']} is too short to build")
            kind = {"TLIN": "MLIN", "TLOC": "MLOC", "TLSC": "MLSC"}[p["type"]]
            out.append(_part(p["id"], kind, p["nodes"], w=_mm(w), l=_mm(length)))
        elif p["type"] == "CLIN":
            f0 = _number(p["f0"])
            w, s = coupled_for(_number(p["ze"]), _number(p["zo"]), sub, f0)
            e = float(np.mean([m.eeff[0] for m in _modes(w, s, sub, f0)]))
            out.append(_part(p["id"], "MCLIN", p["nodes"], w=_mm(w), s=_mm(s), l=_mm(_number(p["deg"]) / 360 * 299_792_458.0 / (f0 * math.sqrt(e)))))
        else:
            out.append(dict(p))
    return out


# -- matching ------------------------------------------------------------------------------------------------------------------------------------
def _reactance(name: str, x: float, w: float, nodes: list[str]) -> dict[str, Any]:
    """A series or shunt part with this reactance."""
    return _part("L" + name, "L", nodes, l=float(x / w)) if x > 0 else _part("C" + name, "C", nodes, c=float(-1 / (w * x)))


def match(zs: complex, zl: complex, f: float, z0: float = 50.0, q: float = 0.0) -> list[dict[str, Any]]:
    """Networks between a source ``zs`` and a load ``zl`` that give the load conj(zs) at the source: every L, a Pi and a T with a loaded
    ``q``, a line with a stub, and a quarter-wave line. Each has parts from ``in`` (source) to ``out`` (load)."""
    _need(zs.real > 0 and zl.real > 0 and f > 0 and z0 > 0, "source and load need a resistance above 0")
    w, out = 2 * math.pi * f, []
    target = zs.conjugate()
    if abs((zl - target) / (zl + zs)) < 1e-6:
        return [{"name": "Nothing needed: they match already", "parts": [_part("R0", "R", ["in", "out"], r=1e-6)], "return_loss_db": 180.0, "bandwidth": None}]

    def add(name: str, parts: list[dict[str, Any]]) -> None:
        got = _input(parts, zl, f)
        g = abs((got - target) / (got + zs))
        out.append({"name": name, "parts": parts, "return_loss_db": -20 * math.log10(max(g, 1e-9)), "bandwidth": _bandwidth(parts, zl, zs, f)})

    def ell(rs: complex, rl: complex, tag: str = "", a: str = "in", b: str = "out") -> list[tuple[str, list[dict[str, Any]]]]:
        """L networks giving conj(rs) looking into ``a`` with ``rl`` at ``b``."""
        want, found = rs.conjugate(), []
        # shunt at the load side: jB + 1/rl has the real part of its inverse = Re want
        y = 1 / rl
        rest = y.real / want.real - y.real ** 2
        if rest >= -1e-15:
            for sign in (1, -1):
                bt = sign * math.sqrt(max(rest, 0))
                bp, xs = bt - y.imag, want.imag - (1 / complex(y.real, bt)).imag
                found.append(("series, then shunt at the load", _two(xs, bp, w, a, b, tag, False)))
        z, yw = rl, 1 / want
        rest = z.real / yw.real - z.real ** 2
        if rest >= -1e-15:
            for sign in (1, -1):
                xt = sign * math.sqrt(max(rest, 0))
                xs, bp = xt - z.imag, yw.imag - (1 / complex(z.real, xt)).imag
                found.append(("shunt at the source, then series", _two(xs, bp, w, a, b, tag, True)))
        return found

    for name, parts in ell(zs, zl):
        kind = "".join(p["type"] for p in parts)
        add(f"L: {name} ({'low-pass' if kind in ('LC', 'CL') and _is_low(parts) else 'high-pass' if kind in ('LC', 'CL') else kind or 'nothing needed'})", parts)
    if q > 0:
        for title, virtual in (("Pi", min(zs.real, zl.real, _par(zs), _par(zl)) / (1 + q * q)), ("T", max(_par(zs), _par(zl)) * (1 + q * q))):
            # two L networks that meet at a resistance beyond both ends
            left = [p for p in ell(zs, complex(virtual), "1", "in", "mid") if _is_low(p[1])]
            right = [p for p in ell(complex(virtual), zl, "2", "mid", "out") if _is_low(p[1])]
            if left and right:
                pick = (0 if title == "Pi" else -1)
                add(f"{title} with Q {q:g}", _merge(left[pick][1] + right[pick][1]))
    # a line of z0 from the load until the conductance is right, then a stub
    if abs(zs.imag) < 1e-9 * abs(zs) and abs(zs.real - z0) < 1e-6 * z0:
        gl = (zl - z0) / (zl + z0)
        if abs(gl) > 1e-9:
            for sign in (1, -1):
                turn = cmath.phase(gl) - sign * math.acos(-abs(gl))
                theta = math.degrees(turn / 2) % 180
                g = abs(gl) * cmath.exp(1j * sign * math.acos(-abs(gl)))
                b = ((1 - g) / (1 + g)).imag
                for kind, name in (("TLOC", "open"), ("TLSC", "shorted")):
                    deg = math.degrees(math.atan2(-b, 1)) % 180 if kind == "TLOC" else math.degrees(math.atan2(1, b)) % 180
                    line = [_part("TL1", "TLIN", ["in", "out"], z=float(z0), deg=round(theta, 3), f0=float(f))] if theta > 1e-3 else []
                    if theta > 1e-3 and deg > 1e-3:
                        add(f"Line and {name} stub ({theta:.0f}°, {deg:.0f}°)", [*line, _part("ST1", kind, ["in"], z=float(z0), deg=round(deg, 3), f0=float(f))])
    if abs(zs.imag) < 1e-9 * abs(zs) and abs(zl.imag) < 1e-9 * abs(zl) and abs(zs - zl) > 1e-9:
        add("Quarter-wave line", [_part("TL1", "TLIN", ["in", "out"], z=float(math.sqrt(zs.real * zl.real)), deg=90, f0=float(f))])
    return sorted((m for m in out if m["return_loss_db"] > 25), key=lambda m: -(m["bandwidth"] or 0))


def _par(z: complex) -> float:
    return 1 / (1 / z).real


def _two(xs: float, bp: float, w: float, a: str, b: str, tag: str, shunt_first: bool) -> list[dict[str, Any]]:
    """The parts of an L network, without those that are not needed."""
    series = [_reactance(f"s{tag}", xs, w, [a, b])] if abs(xs) > 1e-9 else [_part(f"R{tag or 0}", "R", [a, b], r=1e-6)]
    shunt = [_reactance(f"p{tag}", -1 / bp, w, [a if shunt_first else b, "0"])] if abs(bp) > 1e-15 else []
    return shunt + series if shunt_first else series + shunt


def _is_low(parts: list[dict[str, Any]]) -> bool:
    return all(p["type"] == ("C" if p["nodes"][1] == "0" else "L") for p in parts)


def _merge(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Two shunt capacitors, or two series inductors, that meet become one."""
    out: list[dict[str, Any]] = []
    for p in parts:
        twin = next((o for o in out if o["type"] == p["type"] == "C" and o["nodes"] == p["nodes"]), None)
        if twin:
            twin["c"] = engineering(_number(twin["c"]) + _number(p["c"]), 5)
        else:
            out.append(dict(p))
    series = [p for p in out if p["type"] == "L"]
    if len(series) == 2 and not any(p["nodes"][0] == "mid" and p["type"] == "C" for p in out):
        series[0]["nodes"], series[0]["l"] = ["in", "out"], engineering(_number(series[0]["l"]) + _number(series[1]["l"]), 5)
        out.remove(series[1])
    return out


def _input(parts: list[dict[str, Any]], zl: complex, f: Any) -> Any:
    """Impedance at ``in`` with the load at ``out``."""
    from .circuit import Circuit
    fs = np.atleast_1d(np.asarray(f, float))
    c = Circuit({"parts": parts, "ports": [{"node": "in"}, {"node": "out"}]})
    y = c.solve(fs, noise=False).y
    z = 1 / (y[:, 0, 0] - y[:, 0, 1] * y[:, 1, 0] / (y[:, 1, 1] + 1 / zl))
    return z if np.ndim(f) else complex(z[0])


def _bandwidth(parts: list[dict[str, Any]], zl: complex, zs: complex, f: float) -> float | None:
    """Width with more than 10 dB return loss, relative to f; source and load taken as constant."""
    fs = f * np.linspace(0.3, 3, 1351)
    z = _input(parts, zl, fs)
    good = np.abs((z - np.conj(zs)) / (z + zs)) < 10 ** -0.5
    k = int(np.argmin(np.abs(fs - f)))
    if not good[k]:
        return None
    a = b = k
    while a > 0 and good[a - 1]:
        a -= 1
    while b < len(fs) - 1 and good[b + 1]:
        b += 1
    return float((fs[b] - fs[a]) / f)


def transformer(z1: float, z2: float, f: float, sections: int, ripple: float = 0.0) -> dict[str, Any]:
    """Quarter-wave sections from z1 to z2: maximally flat, or equal ripple with this largest reflection (0.05, say)."""
    _need(z1 > 0 and z2 > 0 and 1 <= sections <= 8 and f > 0, "1 to 8 sections between two resistances above 0")
    n, total = sections, math.log(z2 / z1)
    if ripple:
        _need(0 < ripple < abs(total) / 2, "the largest reflection must be above 0 and below that without a transformer")
        sec = math.cosh(math.acosh(abs(total) / (2 * ripple)) / n)
        # coefficients of T_n(sec θm · cos θ) as a cosine series
        cheb = np.polynomial.chebyshev.Chebyshev.basis(n).convert(kind=np.polynomial.Polynomial).coef * sec ** np.arange(n + 1)
        x = np.zeros(n + 1)
        for m, a in enumerate(cheb):                                                         # cos^m θ in terms of e^{j(m-2k)θ}
            for k in range(m + 1):
                index = (n - (m - 2 * k)) / 2
                if index == int(index) and a:
                    x[int(index)] += a * math.comb(m, k) / 2 ** m
        weights = x / x.sum()
    else:
        weights = np.array([math.comb(n, k) for k in range(n + 1)]) / 2 ** n
    parts, z, node = [], z1, "in"
    for k in range(n):
        z *= math.exp(total * weights[k])
        following = "out" if k == n - 1 else f"n{k + 1}"
        parts.append(_part(f"TL{k + 1}", "TLIN", [node, following], z=float(z), deg=90, f0=float(f)))
        node = following
    return {"parts": parts, "ports": [{"node": "in", "z": z1}, {"node": "out", "z": z2}], "notes": [], "sweep": {"start": f / 10, "stop": 2 * f, "points": 301}}


# -- dividers, couplers, pads ---------------------------------------------------------------------------------------------------------------------------
def passive(kind: str, f: float = 1e9, z0: float = 50.0, value: float = 3.0) -> dict[str, Any]:
    """``wilkinson``, ``branchline``, ``ratrace``, ``coupler`` (``value``: coupling in dB), ``pi_pad`` and ``t_pad`` (attenuation in dB)."""
    _need(f > 0 and z0 > 0, "frequency and impedance above 0")
    line = lambda name, a, b, z, deg=90: _part(name, "TLIN", [a, b], z=float(z), deg=deg, f0=float(f))      # noqa: E731
    notes: list[str] = []
    if kind == "wilkinson":
        parts, ports = [line("TL1", "in", "a", z0 * math.sqrt(2)), line("TL2", "in", "b", z0 * math.sqrt(2)), _part("R1", "R", ["a", "b"], r=float(2 * z0))], ["in", "a", "b"]
    elif kind == "branchline":
        parts, ports = [line("TL1", "in", "thru", z0 / math.sqrt(2)), line("TL2", "iso", "cpl", z0 / math.sqrt(2)), line("TL3", "in", "iso", z0), line("TL4", "thru", "cpl", z0)], ["in", "thru", "cpl", "iso"]
    elif kind == "ratrace":
        z = z0 * math.sqrt(2)
        parts, ports = [line("TL1", "sum", "a", z), line("TL2", "sum", "b", z), line("TL3", "b", "diff", z), line("TL4", "diff", "a", z, 270)], ["sum", "a", "b", "diff"]
        notes.append("From sum the outputs are in phase, from diff in opposite phase.")
    elif kind == "coupler":
        _need(value > 0.1, "the coupling is given as dB below the input, above 0.1")
        k = 10 ** (-value / 20)
        parts = [_part("CL1", "CLIN", ["in", "thru", "cpl", "iso"], ze=float(z0 * math.sqrt((1 + k) / (1 - k))), zo=float(z0 * math.sqrt((1 - k) / (1 + k))), deg=90, f0=float(f))]
        ports = ["in", "thru", "cpl", "iso"]
        if value < 8:
            notes.append("Edge-coupled lines reach about 8 to 10 dB; for a tighter coupling use a branch-line or Lange coupler.")
    elif kind in ("pi_pad", "t_pad"):
        _need(value > 0, "the attenuation must be above 0 dB")
        k = 10 ** (value / 20)
        if kind == "pi_pad":
            parts = [_part("R1", "R", ["in", "0"], r=float(z0 * (k + 1) / (k - 1))), _part("R2", "R", ["in", "out"], r=float(z0 * (k * k - 1) / (2 * k))), _part("R3", "R", ["out", "0"], r=float(z0 * (k + 1) / (k - 1)))]
        else:
            parts = [_part("R1", "R", ["in", "m"], r=float(z0 * (k - 1) / (k + 1))), _part("R2", "R", ["m", "0"], r=float(z0 * 2 * k / (k * k - 1))), _part("R3", "R", ["m", "out"], r=float(z0 * (k - 1) / (k + 1)))]
        ports = ["in", "out"]
    else:
        raise DesignError(f"there is no {kind!r}: wilkinson, branchline, ratrace, coupler, pi_pad or t_pad")
    return {"parts": parts, "ports": [{"node": p, "z": z0} for p in ports], "notes": notes, "sweep": {"start": f / 10, "stop": 2 * f, "points": 301}}


__all__ = ["BANDS", "E_SERIES", "NEPER", "SHAPES", "coupled_bandpass", "lumped_filter", "match", "nearest", "order_for", "passive", "prototype",
           "stepped_lowpass", "stub_bandpass", "to_microstrip", "to_series", "transformer"]
