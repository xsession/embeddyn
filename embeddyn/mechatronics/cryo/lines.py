"""Wires, coaxial cables and current leads: the heat they bring, and the noise that comes down a line to a qubit."""
from __future__ import annotations

import math
from typing import Any

from . import materials

H_K = 0.0479924                                          # K/GHz: a photon of 1 GHz as a temperature
LORENZ = 2.44e-8                                         # V2/K2


def _ring(outer: float, inner: float = 0.0) -> float:
    return math.pi / 4 * (outer ** 2 - inner ** 2)       # mm2


# parts: {material: mm2} of one of them; ohm: ohm m of its conductors when warm; loss: dB/m at 6 GHz, cold
WIRES: dict[str, dict[str, Any]] = {
    "coax_ss": {"title": "Coax 0.085 in, stainless steel", "rf": True, "parts": {"ss304": _ring(2.19, 1.68) + _ring(0.51), "ptfe": _ring(1.68, 0.51)}, "loss": 10.0, "price": 90, "text": "Drive and flux lines down to the mixing chamber. Its own loss helps against noise."},
    "coax_cuni": {"title": "Coax 0.085 in, cupronickel", "rf": True, "parts": {"cuni": _ring(2.19, 1.68) + _ring(0.51), "ptfe": _ring(1.68, 0.51)}, "loss": 7.0, "price": 90, "text": "Less loss than steel, about twice the heat."},
    "coax_nbti": {"title": "Coax 0.085 in, NbTi", "rf": True, "parts": {"nbti": _ring(2.19, 1.68) + _ring(0.51), "ptfe": _ring(1.68, 0.51)}, "loss": 0.0, "price": 450, "text": "Readout from the mixing chamber to the amplifier at 4 K: no loss below 9 K."},
    "pair_phbronze": {"title": "Twisted pair, phosphor bronze 0.127 mm", "parts": {"phbronze": 2 * _ring(0.127)}, "ohm": 1.1e-7, "price": 4, "text": "Sensors. Two pairs for each: four-wire measurement."},
    "pair_manganin": {"title": "Twisted pair, manganin 0.1 mm", "parts": {"manganin": 2 * _ring(0.1)}, "ohm": 4.6e-7, "price": 5, "text": "Sensors, where the last microwatt counts."},
    "pair_nbti": {"title": "Twisted pair, NbTi in cupronickel 0.1 mm", "parts": {"nbti": 2 * _ring(0.063), "cuni": 2 * _ring(0.1, 0.063)}, "ohm": 0.0, "price": 12, "text": "Below 4 K: carries current without heat."},
    "pair_copper": {"title": "Pair, copper 0.25 mm", "parts": {"cu50": 2 * _ring(0.25)}, "ohm": 1.7e-8, "price": 1, "text": "Heaters and valves down to the first stage. Not further down."},
    "lead": {"title": "Current lead, brass above, HTS below 80 K", "lead": True, "parts": {}, "price": 900, "text": "For a magnet. Best sized, it brings 47 W a kiloampere from room temperature to the first stage, with or without current about half of it."},
    "tube_ss": {"title": "Steel tube 12.7 x 0.4 mm (fill, pump, vent)", "parts": {"ss304": _ring(12.7, 11.9)}, "price": 25, "text": "Filling, pumping, gas return."},
}


def heat(kind: str, warm: float, cold: float, length: float, current: float = 0.0) -> float:
    """W that one of them brings to the cold end over ``length`` m."""
    w = WIRES.get(kind)
    if w is None:
        raise ValueError(f"unknown wire {kind!r}: one of {', '.join(WIRES)}")
    if warm <= cold:
        return 0.0
    if w.get("lead"):
        if warm > 80.0:                                  # the best length and section for this current; idle it still brings half
            return max(abs(current), 1.0) * math.sqrt(LORENZ * (warm ** 2 - cold ** 2)) * (1.0 if current else 0.5)
        return 1e-4 * max(abs(current), 1.0) * (warm - cold) / 60.0
    out = sum(a * 1e-6 / length * materials.integral(m, cold, warm) for m, a in w["parts"].items())
    if current and w.get("ohm"):                         # half of what the current makes goes to the cold end
        out += current ** 2 * 2 * w["ohm"] * length / (sum(w["parts"].values()) / 2 * 1e-6) / 2
    return out


def photons(t: float, ghz: float) -> float:
    """Noise photons of a matched resistor of ``t`` K at this frequency."""
    x = H_K * ghz / max(t, 1e-6)
    return 1 / math.expm1(x) if x < 600 else 0.0


def noise(chain: list[tuple[float, float]], ghz: float, room: float = 300.0) -> list[float]:
    """Photons after each attenuator of ``chain`` [(temperature K, dB)]."""
    n, out = photons(room, ghz), []
    for t, db in chain:
        a = 10 ** (db / 10)
        n = n / a + (1 - 1 / a) * photons(t, ghz)
        out.append(n)
    return out


def temperature_of(n: float, ghz: float) -> float:
    """K of a resistor with ``n`` noise photons."""
    return H_K * ghz / math.log1p(1 / n) if n > 1e-250 else 0.0


def qubit(n_drive: float, n_readout: float, t: float, ghz: float, t1: float = 100.0, chi: float = 0.5, kappa: float = 1.0) -> dict[str, float]:
    """What the noise does to a transmon. ``t1`` µs when all is cold, ``chi`` and ``kappa`` MHz of its readout resonator.

    Photons in the resonator shift the qubit at random: 1/Tphi = kappa/2 * Re(sqrt((1+2i chi/kappa)^2 + 8i chi n/kappa) - 1), as Clerk and Utami have it."""
    k, x = 2 * math.pi * kappa * 1e6, 2 * chi / kappa
    root = ((1 + 1j * x) ** 2 + 4j * x * max(n_readout, 0.0)) ** 0.5
    dephasing = k / 2 * max(0.0, root.real - 1)
    bath = photons(t, ghz)                               # the qubit sees mostly its chip, and its drive line weakly
    n = 0.95 * bath + 0.05 * n_drive
    one = t1 / (1 + 2 * n)
    rate = 1 / (2 * one * 1e-6) + dephasing
    return {"t1": one, "t2": 1e6 / rate, "excited": n / (1 + 2 * n), "dephasing": 1e6 / dephasing if dephasing > 0 else 1e9}
