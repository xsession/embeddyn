"""Amplifier design from the S-parameters of a transistor: stability, gain and noise circles, and the best terminations."""
from __future__ import annotations

import cmath
import math
from typing import Any

import numpy as np

from .circuit import DesignError, Result


def _c(g: complex) -> list[float]:
    return [float(g.real), float(g.imag)]


def _z(g: complex, z0: float) -> list[float] | None:
    return None if abs(1 - g) < 1e-9 else _c(z0 * (1 + g) / (1 - g))


def circles(result: Result, f: float) -> dict[str, Any]:
    """Everything of one frequency for the Smith chart. Circles are ``{"c": centre, "r": radius}`` in the port impedance."""
    if result.ports != 2:
        raise DesignError("circles need a design with two ports")
    i = result.at(f)
    s11, s12, s21, s22 = (complex(x) for x in (result.s[i, 0, 0], result.s[i, 0, 1], result.s[i, 1, 0], result.s[i, 1, 1]))
    delta = s11 * s22 - s12 * s21
    table = {k: v[i] for k, v in result.two_port().items()}
    out: dict[str, Any] = {"f": float(result.f[i]), "k": float(table["k"]), "mu": float(table["mu"]), "stable": bool(table["stable"]), "gmax_db": float(table["gmax_db"]),
                           "gt_db": 20 * math.log10(max(abs(s21), 1e-15)), "z0": [float(z) for z in result.z], "stability": {}, "gain": [], "noise": []}

    def stability(a: complex, b: complex) -> dict[str, Any] | None:
        """For the plane of ``a`` (S11: source, S22: load); inside tells which side of the circle is stable."""
        d = abs(a) ** 2 - abs(delta) ** 2
        if abs(d) < 1e-12 or abs(s12 * s21) < 1e-15:
            return None
        centre, radius = (a - delta * b.conjugate()).conjugate() / d, abs(s12 * s21 / d)
        centre_stable = abs(b) < 1                                                              # the chart's middle
        return {"c": _c(centre), "r": radius, "stable_inside": (abs(centre) < radius) == centre_stable}

    out["stability"] = {"source": stability(s11, s22), "load": stability(s22, s11)}
    if table["stable"] and abs(s12 * s21) > 1e-15:                                                # both sides matched at once
        def both(a: complex, b: complex) -> complex:
            bb, cc = 1 + abs(a) ** 2 - abs(b) ** 2 - abs(delta) ** 2, a - delta * b.conjugate()
            if abs(cc) < 1e-15:
                return 0j
            root = cmath.sqrt(bb * bb - 4 * abs(cc) ** 2)
            return min(((bb - root) / (2 * cc), (bb + root) / (2 * cc)), key=abs)
        gs, gl = both(s11, s22), both(s22, s11)
        out["match"] = {"source": _c(gs), "load": _c(gl), "zs": _z(gs, result.z[0]), "zl": _z(gl, result.z[1])}
    elif abs(s12 * s21) <= 1e-15 and abs(s11) < 1 and abs(s22) < 1:
        gs, gl = s11.conjugate(), s22.conjugate()
        out["match"] = {"source": _c(gs), "load": _c(gl), "zs": _z(gs, result.z[0]), "zl": _z(gl, result.z[1])}
    # available gain over the source plane, down from the highest
    c1 = s11 - delta * s22.conjugate()
    top = float(table["gmax_db"])
    for below in (0.5, 1, 2, 3, 5):
        g = 10 ** ((top - below) / 10) / max(abs(s21) ** 2, 1e-30)
        den = 1 + g * (abs(s11) ** 2 - abs(delta) ** 2)
        square = 1 - 2 * table["k"] * abs(s12 * s21) * g + abs(s12 * s21) ** 2 * g * g
        if abs(den) > 1e-12 and square >= 0:
            out["gain"].append({"db": round(top - below, 2), "c": _c(g * c1.conjugate() / den), "r": float(math.sqrt(square) / abs(den))})
    noise = result.noise()
    if noise is not None and abs(s21) > 0:
        fmin, rn, gopt = 10 ** (noise["fmin_db"][i] / 10), float(noise["rn"][i]), complex(noise["gopt"][i])
        out |= {"nf_db": float(noise["nf_db"][i]), "fmin_db": float(noise["fmin_db"][i]), "rn": rn, "gopt": _c(gopt), "zopt": _z(gopt, result.z[0])}
        for above in (0.1, 0.25, 0.5, 1, 2):
            f_i = 10 ** ((noise["fmin_db"][i] + above) / 10)
            n = (f_i - fmin) * abs(1 + gopt) ** 2 / (4 * rn / result.z[0])
            out["noise"].append({"db": round(float(noise["fmin_db"][i]) + above, 3), "c": _c(gopt / (n + 1)), "r": float(math.sqrt(n * (n + 1 - abs(gopt) ** 2)) / (n + 1))})
        # the load that matches the output with this source: a low-noise amplifier's usual choice
        if abs(1 - s11 * gopt) > 1e-9:
            gl = (s22 + s12 * s21 * gopt / (1 - s11 * gopt)).conjugate()
            if abs(gl) < 1:
                gain = (1 - abs(gopt) ** 2) * abs(s21) ** 2 / (abs(1 - s11 * gopt) ** 2 * (1 - abs(gl) ** 2))
                out["low_noise"] = {"source": _c(gopt), "load": _c(gl), "zs": _z(gopt, result.z[0]), "zl": _z(gl, result.z[1]), "gain_db": 10 * math.log10(max(gain, 1e-30))}
    return out


def stability_factor_everywhere(result: Result) -> dict[str, Any]:
    """Where a two-port is only conditionally stable: runs of frequencies with μ ≤ 1."""
    mu = result.two_port()["mu"]
    bad = np.flatnonzero(mu <= 1)
    runs = [r for r in np.split(bad, np.flatnonzero(np.diff(bad) > 1) + 1) if len(r)]
    return {"lowest_mu": float(mu.min()), "at": float(result.f[int(np.argmin(mu))]), "unstable": [[float(result.f[r[0]]), float(result.f[r[-1]])] for r in runs]}
