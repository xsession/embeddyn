"""Superconducting magnets of round coils: field and its evenness, stored energy, how far the wire is from its limit, and a quench.

A coil is {z, r, wide, long, turns, sign}: middle and inner radius, thickness and length of the winding in mm. Each is cut into rings of current;
their fields and mutual inductances are exact (elliptic integrals). The peak field on the wire is taken at the inner face of the windings, good to about 5 %;
the hoop stress is that of a free ring in half of it, as the field falls to about nothing across a winding.

The quench is adiabatic: a normal zone spreads along and across the coil with the highest field; only heaters make the others normal too; each piece heats by the current in its copper, the resistance brings the
current down. No helium cools it, so the hot spot is on the safe side."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from . import materials

MU0 = 4e-7 * math.pi
GAMMA = 42.577                                           # MHz/T of protons
WIRES = {"nbti": {"title": "NbTi in copper", "bc": 14.5, "tc": 9.2, "material": "nbti_cu"}, "nb3sn": {"title": "Nb3Sn", "bc": 28.0, "tc": 18.0, "material": "nb3sn"}}


def _elliptic(m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """K(m) and E(m) by the arithmetic-geometric mean."""
    a, b, c = np.ones_like(m), np.sqrt(1 - m), np.sqrt(m)
    total, power = c * c / 2, 0.5
    for _ in range(9):
        a, b, c = (a + b) / 2, np.sqrt(a * b), (a - b) / 2
        power *= 2
        total = total + power * c * c
    k = np.pi / (2 * a)
    return k, k * (1 - total)


def rings(coils: list[dict[str, Any]], size: float = 0.012) -> dict[str, np.ndarray]:
    """The coils as rings: radius, place (m), turns with their direction, and cross-section."""
    rows = []
    for n, c in enumerate(coils):
        wide, long = c["wide"] / 1000, c["long"] / 1000
        nr, nz = max(2, min(8, round(wide / size))), max(4, min(60, round(long / size)), min(400, round(long / (0.1 * c["r"] / 1000))))          # and short against the radius, or a slim coil has too little inductance
        rr = c["r"] / 1000 + wide * (np.arange(nr) + 0.5) / nr
        zz = c["z"] / 1000 + long * ((np.arange(nz) + 0.5) / nz - 0.5)
        share = float(c["turns"]) * float(c.get("sign", 1)) / nr / nz
        rows += [(a, z, share, wide / nr, long / nz, n) for a in rr for z in zz]
    a, z, turns, dr, dz, which = np.array(rows).T
    return {"a": a, "z": z, "turns": turns, "dr": dr, "dz": dz, "coil": which.astype(int)}


def field(ring: dict[str, np.ndarray], r: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(Br, Bz) in T for 1 A at the points ``r``, ``z`` in m."""
    r, z = np.atleast_1d(np.asarray(r, float)), np.atleast_1d(np.asarray(z, float))
    br, bz = np.zeros(r.shape), np.zeros(r.shape)
    for start in range(0, r.size, 200):
        rr, zz = np.maximum(r.flat[start:start + 200][:, None], 1e-9), z.flat[start:start + 200][:, None] - ring["z"][None]
        a = ring["a"][None]
        far, near = (a + rr) ** 2 + zz ** 2, np.maximum((a - rr) ** 2 + zz ** 2, 1e-12)
        k, e = _elliptic(np.minimum(4 * a * rr / far, 1 - 1e-12))
        c = MU0 * ring["turns"][None] / (2 * np.pi * np.sqrt(far))
        bz.flat[start:start + 200] = (c * (k + (a ** 2 - rr ** 2 - zz ** 2) / near * e)).sum(1)
        br.flat[start:start + 200] = (c * zz / rr * (-k + (a ** 2 + rr ** 2 + zz ** 2) / near * e)).sum(1)
    return br, bz


def inductance(ring: dict[str, np.ndarray]) -> float:
    """H of all coils in series."""
    a, z, n = ring["a"], ring["z"], ring["turns"]
    total = 0.0
    for i in range(0, a.size, 256):
        ai, zi = a[i:i + 256][:, None], z[i:i + 256][:, None]
        near = np.maximum((ai - a) ** 2 + (zi - z) ** 2, (0.2235 * (ring["dr"] + ring["dz"])) ** 2)       # flat pieces on each other are further apart than their middles
        far = near + 4 * ai * a
        m = np.minimum(4 * ai * a / far, 1 - 1e-12)
        k, e = _elliptic(m)
        root = np.sqrt(m)
        mutual = MU0 * np.sqrt(ai * a) * ((2 / root - root) * k - 2 / root * e)
        rows = np.arange(ai.shape[0])
        gmd = 0.2235 * (ring["dr"] + ring["dz"])
        mutual[rows, i + rows] = (MU0 * a * (np.log(8 * a / gmd) - 2))[i:i + 256]
        total += float((n[i:i + 256][:, None] * mutual * n).sum())
    return total


def critical(wire: str, b: float, t: float) -> float:
    """A/mm2 in the superconductor. NbTi: Bottura's fit with 3000 A/mm2 at 5 T and 4.2 K; Nb3Sn: Summers' form with 1500 A/mm2 at 12 T and 4.2 K."""
    w = WIRES.get(wire)
    if w is None:
        raise ValueError(f"unknown wire {wire!r}: nbti or nb3sn")

    def shape(b: float, t: float) -> float:
        s = t / w["tc"]
        if s >= 1:
            return 0.0
        if wire == "nbti":
            x = max(b, 0.1) / (w["bc"] * (1 - s ** 1.7))
            return 0.0 if x >= 1 else x ** 0.57 * (1 - x) ** 0.9 * (1 - s ** 1.7) ** 2.32 / max(b, 0.1)
        x = max(b, 0.1) / (w["bc"] * (1 - s ** 2) * (1 - 0.31 * s ** 2 * (1 - 1.77 * math.log(max(s, 1e-3)))))
        return 0.0 if x >= 1 else (1 - x) ** 2 * (1 - s ** 2) ** 2 / math.sqrt(max(b, 0.1))
    at = (5.0, 3000.0) if wire == "nbti" else (12.0, 1500.0)
    return at[1] * shape(b, t) / shape(at[0], 4.22)


def margin(wire: str, j: float, peak: float, t: float) -> dict[str, float]:
    """``j`` in the superconductor, A/mm2, at the peak field: share of the way to the limit along the load line, and the K left."""
    low, high = 0.0, 50.0
    for _ in range(50):                                  # the factor by which current and field can still grow
        mid = (low + high) / 2
        low, high = (mid, high) if critical(wire, mid * peak, t) > mid * j else (low, mid)
    share = 1 / low if low > 0 else 99.0
    a, b = 0.5, WIRES[wire]["tc"]
    for _ in range(50):
        mid = (a + b) / 2
        a, b = (mid, b) if critical(wire, peak, mid) > j else (a, mid)
    return {"load_line": share, "sharing": a, "kelvin": a - t}


def checked(doc: dict[str, Any]) -> dict[str, Any]:
    out = {"wire": "nbti", "current": 400.0, "copper": 6.0, "fill": 0.75, "rrr": 100.0, "volume": 450.0, "protection": "heaters", "dump": 0.0, "temperature": 4.22, **(doc or {})}
    if out["wire"] not in WIRES:
        raise ValueError("the wire is nbti or nb3sn")
    if not out.get("coils"):
        raise ValueError("a magnet needs a coil")
    for c in out["coils"]:
        if min(float(c.get(k, 0)) for k in ("r", "wide", "long", "turns")) <= 0:
            raise ValueError("each coil needs an inner radius, a thickness, a length and turns above 0")
    if sum(max(2, min(8, round(c["wide"] / 12))) * max(4, min(60, round(c["long"] / 12))) for c in out["coils"]) > 4000 or len(out["coils"]) > 20:
        raise ValueError("at most 20 coils")
    if float(out["current"]) <= 0 or not 0.5 <= float(out["copper"]) <= 50 or not 0.1 <= float(out["fill"]) <= 1:
        raise ValueError("current above 0, copper to superconductor 0.5 to 50, filling 0.1 to 1")
    if out["protection"] not in ("none", "heaters", "dump"):
        raise ValueError("the protection is none, heaters or dump")
    return out


def solve(doc: dict[str, Any]) -> dict[str, Any]:
    """Field, evenness, energy, margin and conductor of a magnet."""
    d = checked(doc)
    ring, current = rings(d["coils"]), float(d["current"])
    centre = float(field(ring, [0.0], [0.0])[1][0]) * current
    radius = float(d["volume"]) / 2000
    angle = np.linspace(0, np.pi / 2, 25)
    _, ball = field(ring, radius * np.sin(angle), radius * np.cos(angle))
    even = float(np.ptp(np.append(ball * current, centre)) / abs(centre) * 1e6) if centre else 0.0
    peak, amps, length, volume, coils = 0.0, 0.0, 0.0, 0.0, []
    for c in d["coils"]:
        half = c["long"] / 2000
        z = c["z"] / 1000 + np.linspace(-half, half, 9)
        br, bz = field(ring, np.full(9, c["r"] / 1000), z)
        most = float(np.max(np.hypot(br, bz))) * current
        section = c["wide"] * c["long"]                  # mm2
        around = 2 * math.pi * (c["r"] + c["wide"] / 2) / 1000
        density = float(c["turns"]) * current / section
        coils.append({"peak": most, "density": density, "km": around * c["turns"] / 1000, "kg": around * section * 1e-6 * d["fill"] * materials.MATERIALS[WIRES[d["wire"]]["material"]]["density"],
                      "hoop": density * 1e6 * most / 2 * (c["r"] + c["wide"] / 2) / 1000 / 1e6 / d["fill"]})
        peak, amps, length, volume = max(peak, most), max(amps, density), length + coils[-1]["km"], volume + around * section * 1e-6
        coils[-1] = {k: float(v) for k, v in coils[-1].items()}
    in_wire = amps / d["fill"] * (1 + d["copper"])       # A/mm2 of superconductor
    henry = inductance(ring)
    axis = np.linspace(-3.0, 3.0, 121) if radius > 0.1 else np.linspace(-1.0, 1.0, 121) * 12 * max(radius, 0.02)
    onaxis = field(ring, np.zeros(121), axis)[1] * current
    stray = None
    for x in np.linspace(12.0, 0.6, 200):                # from outside: where 0.5 mT begins, along the axis and beside it
        if abs(float(field(ring, [0.0], [x])[1][0])) * current > 5e-4:
            stray = float(x)
            break
    side = next((float(x) for x in np.linspace(12.0, 0.6, 200) if abs(float(field(ring, [x], [0.0])[1][0])) * current > 5e-4), None)
    return {"field": centre, "ppm": even, "peak": peak, "henry": henry, "energy": henry * current ** 2 / 2, "larmor": abs(centre) * GAMMA, "km": length, "kg": sum(c["kg"] for c in coils), "volume": volume, "density": amps,
            "coils": coils, "margin": margin(d["wire"], in_wire, peak, float(d["temperature"])), "axis": [[float(x), float(b)] for x, b in zip(axis, onaxis)], "stray_axis": stray, "stray_side": side, "wire": WIRES[d["wire"]]["title"], "current": current}


def quench(doc: dict[str, Any], found: dict[str, Any] | None = None, detect: float = 0.5, seconds: float = 120.0) -> dict[str, Any]:
    """What happens when a spot of the winding becomes normal at full current."""
    d = checked(doc)
    s = found or solve(d)
    i, henry, volume = float(d["current"]), s["henry"], s["volume"]
    copper = d["fill"] * d["copper"] / (1 + d["copper"])
    density = s["density"] * 1e6                          # A/m2 over the winding
    cp = lambda t: materials.capacity("cu", t) * 8960 * d["fill"] + materials.capacity("g10", t) * 1850 * (1 - d["fill"])      # noqa: E731
    grid = np.geomspace(4.0, 900.0, 260)
    heat_of = np.array([cp(min(t, 320.0)) for t in grid])
    ohm_of = np.array([materials.copper_resistivity(t, d["rrr"], s["peak"] / 2) for t in grid]) / copper
    first = max(s["coils"], key=lambda c: c["peak"])       # it begins where the field is highest, and does not jump to another coil by itself
    room = volume * first["kg"] / s["kg"]
    begin = max(5.0, s["margin"]["sharing"])
    # speed along the wire, adiabatic: J * sqrt(L0 * T) / (gamma cp); across it a fortieth
    along = min(60.0, max(0.3, density / copper * math.sqrt(2.44e-8 * (begin + 1)) / cp(begin + 1) * copper))
    t, dt, reach, normal, all_at = 0.0, 0.002, 0.0, 0.0, None
    vol, temp = [volume * 1e-7], [begin]
    rows, most_volts, joule = [], 0.0, 0.0
    dump = float(d["dump"]) if d["protection"] == "dump" else 0.0
    seen, whole = None, float(s["energy"])
    while t < seconds and i > 0.002 * d["current"]:
        tt, vv = np.array(temp), np.array(vol)
        share = i / d["current"]
        rho = np.interp(tt, grid, ohm_of)
        loss = rho * (density * share) ** 2              # W/m3
        watts = float((loss * vv).sum())
        ohm = watts / i ** 2
        volts = ohm * i * (1 - normal / volume)          # what the rest of the winding, still superconducting, has to hold against
        most_volts = max(most_volts, volts, i * dump if seen is not None else 0.0)
        if seen is None and volts > detect:
            seen = t
        if d["protection"] == "heaters" and all_at is None and seen is not None and t > seen + 0.3:
            rest = volume - normal                       # heaters make the whole winding normal
            if rest > 0:
                vol.append(rest)
                temp.append(max(10.0, begin))
                normal = volume
            all_at = t
            continue
        if not rows or t - rows[-1][0] > max(0.01, t / 150):
            rows.append([t, i, float(tt.max()), volts, normal / volume])
        rate = loss / np.interp(tt, grid, heat_of)
        dt = max(2e-4, min(0.05, 0.03 * float((tt / np.maximum(rate, 1e-9)).min()), 0.02 * henry / max(ohm + dump, 1e-9)))
        temp = list(np.minimum(tt + rate * dt, 900.0))
        joule += watts * dt
        i -= i * (ohm + (dump if seen is not None else 0.0)) / henry * dt
        reach += along * share * dt
        grown = min(room, 4 / 3 * math.pi * reach ** 3 / 1600)
        if grown > normal * 1.02 + volume * 1e-6 and all_at is None:
            vol.append(grown - normal)
            temp.append(begin + 1)
            normal = grown
        t += dt
    hot = float(max(temp))
    rows.append([t, i, hot, 0.0, normal / volume])
    mean = float(np.dot(temp, vol) / sum(vol))
    return {"rows": rows, "hot": hot, "volts": most_volts, "seconds": t, "detected": seen, "in_magnet": min(1.0, joule / whole), "joule": joule, "mean": mean, "left": float(i),
            "verdict": "bad" if hot > 300 or most_volts > 5000 else "watch" if hot > 150 or most_volts > 1500 else "good"}
