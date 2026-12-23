"""Antennas from a frequency: starting dimensions by closed formulas, and models of the flat ones for the 3-D field study.

Balanis, Antenna Theory (round patch, pyramidal horn); Kraus (helix); Viezbicke, NBS Technical Note 688 (Yagi)."""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np
from scipy.optimize import brentq
from scipy.special import jv, jvp

from .circuit import DesignError
from .lines import C0, ETA0, MU0

COPPER = 35e-6
KINDS = ("dipole", "monopole", "ifa", "round", "helix", "horn", "yagi")
STUDIES = ("dipole", "ifa", "round")


def _half_wave(f: float, radius: float) -> float:
    """Length of a dipole that is resonant: a thicker one is shorter."""
    lam = C0 / f
    if not radius * 40 < lam:
        raise DesignError("the conductor is too thick for this frequency")
    return lam / 2 * (1 - 0.2257 / math.log(lam / 2 / radius))


def round_patch(f: float, er: float, h: float, tand: float, sigma: float = 5.8e7, z0: float = 50.0) -> dict[str, float]:
    k0, eps0 = 2 * math.pi * f / C0, 1 / (ETA0 * C0)
    big = 8.791e9 / (f * math.sqrt(er))                                                    # cm
    hc = h * 100
    if hc > big / 2:
        raise DesignError("the board is too thick for a patch at this frequency")
    grow = lambda a: a * math.sqrt(1 + 2 * hc / (math.pi * a * er) * (math.log(math.pi * a / (2 * hc)) + 1.7726))      # noqa: E731
    a = big / math.sqrt(1 + 2 * hc / (math.pi * er * big) * (math.log(math.pi * big / (2 * hc)) + 1.7726))
    ae = grow(a) / 100
    th = np.linspace(1e-6, math.pi / 2, 400)
    x = k0 * ae * np.sin(th)
    j02, j02s = jv(0, x) - jv(2, x), jv(0, x) + jv(2, x)
    u = (j02 ** 2 + np.cos(th) ** 2 * j02s ** 2) * np.sin(th)
    total = float(((u[1:] + u[:-1]) / 2 * np.diff(th)).sum())
    rad = (k0 * ae) ** 2 / 480 * total
    mode = 1.8412 ** 2 - 1
    copper = math.pi * (math.pi * MU0 * f) ** -1.5 / (4 * h * h * math.sqrt(sigma)) * mode
    plastic = tand / (4 * MU0 * h * f) * mode
    edge = 1 / (rad + copper + plastic)
    top = jv(1, 1.8412) ** 2
    if edge <= z0:
        raise DesignError(f"the edge of this patch has only {edge:.0f} Ω: no feed point matches {z0:.0f} Ω")
    feed = brentq(lambda r: edge * jv(1, 1.8412 * r) ** 2 / top - z0, 1e-6, 1) * a / 100
    q = 2 * math.pi * f * (eps0 * er / h) * _energy(ae) * edge
    return {"radius": a / 100, "feed": feed, "edge_ohm": edge, "efficiency": rad * edge, "directivity_db": 10 * math.log10((k0 * ae) ** 2 / (120 * rad)), "bandwidth": 1 / (q * math.sqrt(2)) if q else 0.0, "h": h, "er": er}


def _energy(ae: float) -> float:
    """∫ (J1(kρ) cos φ / J1(ka))² dA: the stored charge's area."""
    r = np.linspace(0, ae, 400)
    v = (jv(1, 1.8412 * r / ae) / jv(1, 1.8412)) ** 2 * r
    return math.pi * float(((v[1:] + v[:-1]) / 2 * np.diff(r)).sum())


def horn(f: float, gain_db: float, a: float, b: float) -> dict[str, float]:
    """An optimum pyramidal horn on a waveguide of a by b."""
    lam, g = C0 / f, 10 ** (gain_db / 10)
    if not (0.5 * lam < a and 0 < b < a):
        raise DesignError("the waveguide does not carry this frequency: its wide side must be above half a wavelength")
    la, lb = a / lam, b / lam

    def off(x: float) -> float:
        return (math.sqrt(2 * x) - lb) ** 2 * (2 * x - 1) - (g / (2 * math.pi) * math.sqrt(3 / (2 * math.pi)) / math.sqrt(x) - la) ** 2 * (g * g / (6 * math.pi ** 3) / x - 1)
    mid = g / (2 * math.pi * math.sqrt(2 * math.pi))
    try:
        x = brentq(off, mid / 4, mid * 4)
    except ValueError as error:
        raise DesignError("no horn of this shape has that gain") from error
    re, rh = x * lam, g * g / (8 * math.pi ** 3) / x * lam
    a1, b1 = g / (2 * math.pi) * math.sqrt(3 / (2 * math.pi * x)) * lam, math.sqrt(2 * x) * lam
    if a1 <= a or b1 <= b:
        raise DesignError("a horn with so little gain is smaller than its waveguide: ask for more")
    return {"chi": x, "wide": a1, "high": b1, "length": (b1 - b) * math.sqrt((re / b1) ** 2 - 0.25), "slant_e": re, "slant_h": rh}


def design(kind: str, a: Mapping[str, float]) -> dict[str, Any]:
    """``a``: f and what the kind takes, in metres. Returns rows to show, the sizes, and what to keep in mind."""
    f = a["f"]
    if f <= 0:
        raise DesignError("the frequency must be above 0")
    if any(a.get(k) is not None and not 0 < a[k] < 1e3 for k in ("w", "h", "height", "a", "b", "board_w", "board_l")) or not 1 <= a.get("er", 1) <= 1000 or not 0 <= a.get("tand", 0) < 1:
        raise DesignError("sizes must be above 0, εr from 1 to 1000 and tan δ from 0 to 1")
    lam = C0 / f
    mm = lambda v: f"{v * 1e3:.4g} mm"                                                      # noqa: E731
    notes, study = [], kind in STUDIES
    if kind in ("dipole", "monopole"):
        w = a["w"]
        full = _half_wave(f, w / 4 if kind == "dipole" else w / 2)                                 # a strip acts like a wire of a quarter of its width
        size = {"length": full if kind == "dipole" else full / 2}
        rows = [["Length", mm(size["length"])], ["Impedance", "about 70 Ω" if kind == "dipole" else "about 36 Ω"], ["Gain", "2.1 dBi" if kind == "dipole" else "5.1 dBi over a large ground, about 2 dBi on a small one"]]
        if kind == "monopole":
            notes.append("The ground should reach a quarter wavelength around the foot; on a small board tune the length.")
    elif kind == "ifa":
        w, height, er = a["w"], a["height"], a["er"]
        if not 2 * w < height < lam / 8:
            raise DesignError("the height above the ground's edge: more than two strip widths, less than an eighth of a wavelength")
        eeff = 1 + (er - 1) * min(0.5, 0.18 * math.log1p(a["h"] / w * 4))                            # copper on one side of a board without ground below
        total = 1.1 * lam / 4 / math.sqrt(eeff)                                                     # the feed's loop shortens the path: fitted to field solutions
        size = {"length": total - height, "height": height, "tap": max(0.09 * total, 1.5 * w), "w": w}
        rows = [["Arm", mm(size["length"])], ["Height", mm(height)], ["Feed from the short", mm(size["tap"])], ["Impedance", "50 Ω by moving the feed"], ["Gain", "0 to 2 dBi"]]
        notes.append("A starting point: the board's ground is half of this antenna. Solve it, then change the arm for the frequency and the feed for the match.")
    elif kind == "round":
        size = round_patch(f, a["er"], a["h"], a["tand"])
        rows = [["Radius", mm(size["radius"])], ["Feed from the middle", mm(size["feed"])], ["Impedance at the edge", f"{size['edge_ohm']:.0f} Ω"], ["Efficiency", f"{100 * size['efficiency']:.0f} %"],
                ["Gain", f"{size['directivity_db'] + 10 * math.log10(size['efficiency']):.1f} dBi"], ["Bandwidth, VSWR 2", f"{100 * size['bandwidth']:.1f} %"]]
    elif kind == "helix":
        n = a["turns"]
        if not 3 <= n <= 40:
            raise DesignError("3 to 40 turns")
        size = {"diameter": lam / math.pi, "pitch": lam / 4, "length": n * lam / 4, "ground": 0.8 * lam}
        rows = [["Diameter", mm(size["diameter"])], ["Pitch", mm(size["pitch"])], ["Length", mm(size["length"])], ["Ground disc", mm(size["ground"])], ["Impedance", "about 140 Ω"], ["Gain", f"about {10.8 + 10 * math.log10(n / 4):.1f} dBi, circular"],
                ["Beam", f"{52 / math.sqrt(n / 4):.0f}°"]]
    elif kind == "horn":
        size = horn(f, a["gain"], a["a"], a["b"])
        rows = [["Mouth", f"{mm(size['wide'])} × {mm(size['high'])}"], ["Length", mm(size["length"])], ["Slant, E and H plane", f"{mm(size['slant_e'])}, {mm(size['slant_h'])}"]]
    elif kind == "yagi":
        size = {"reflector": 0.482 * lam, "driven": 0.47 * lam, "director": 0.442 * lam, "spacing": 0.2 * lam, "diameter": 0.0085 * lam}
        rows = [["Reflector", mm(size["reflector"])], ["Driven dipole", mm(size["driven"])], ["Director", mm(size["director"])], ["Spacing", mm(size["spacing"])], ["Rod diameter", mm(size["diameter"])], ["Gain", "about 9.2 dBi"]]
        notes.append("Three rods on a boom that does not conduct; other rod diameters need other lengths.")
    else:
        raise DesignError(f"an antenna is one of {', '.join(KINDS)}")
    return {"kind": kind, "rows": rows, "size": size, "notes": notes, "wavelength": lam, "study": study}


def model(kind: str, a: Mapping[str, float]) -> dict[str, Any]:
    """The antenna for a field study (see ``rffield.build``)."""
    d = design(kind, a)
    s, f, t = d["size"], a["f"], COPPER
    out: dict[str, Any] = {"vias": [], "dielectric": {}, "prisms": [], "start": 0.6 * f, "stop": 1.4 * f, "field": [f], "notes": d["notes"], "margin": 0.0}
    if kind == "dipole":
        w, half = a["w"], s["length"] / 2
        gap = min(w, half / 20)
        out["boxes"] = [("cu_left", (-half, -w / 2, 0), (-gap / 2, w / 2, t)), ("cu_right", (gap / 2, -w / 2, 0), (half, w / 2, t))]
        out["ports"] = [{"name": "feed", "from": (-gap / 2, 0, t / 2), "to": (gap / 2, 0, t / 2), "z": 73.0, "across": (0.0, w, 0.0)}]
    elif kind == "ifa":
        w, hi, tap, arm, h = s["w"], s["height"], s["tap"], s["length"], a["h"]
        wide, deep = max(a.get("board_w") or 0.04, arm + 4 * w), a.get("board_l") or 0.08
        x = -wide / 2 + 2 * w                                                                        # the short stands near a corner
        out["dielectric"] = {"board": {"er": a["er"], "tand": a["tand"]}}
        out["boxes"] = [("board", (-wide / 2, -deep, 0), (wide / 2, hi + w, h)), ("ground", (-wide / 2, -deep, h), (wide / 2, 0, h + t)),
                        ("cu_short", (x, 0, h), (x + w, hi - w, h + t)), ("cu_arm", (x, hi - w, h), (x + arm, hi, h + t)), ("cu_feed", (x + tap, w, h), (x + tap + w, hi - w, h + t))]
        out["ports"] = [{"name": "feed", "from": (x + tap + w / 2, 0, h + t / 2), "to": (x + tap + w / 2, w, h + t / 2), "z": 50.0, "across": (w, 0.0, 0.0)}]
    elif kind == "round":
        r, h = s["radius"], a["h"]
        side = r + max(6 * h, C0 / f / 12)
        turn = 2 * np.pi * (np.arange(64) + 0.5) / 64
        fit = r * math.sqrt(2 * math.pi / 64 / math.sin(2 * math.pi / 64))                                  # as large as the circle
        out["dielectric"] = {"board": {"er": a["er"], "tand": a["tand"]}}
        out["boxes"] = [("board", (-side, -side, 0), (side, side, h)), ("ground", (-side, -side, -t), (side, side, 0))]
        out["prisms"] = [("patch", [(float(fit * math.cos(q)), float(fit * math.sin(q))) for q in turn], h, h + t)]
        out["ports"] = [{"name": "feed", "from": (s["feed"], 0, 0), "to": (s["feed"], 0, h), "z": 50.0}]
    else:
        raise DesignError("this antenna has no field model here: dipole, inverted-F and round patch do")
    return out


__all__ = ["KINDS", "STUDIES", "design", "horn", "model", "round_patch"]
