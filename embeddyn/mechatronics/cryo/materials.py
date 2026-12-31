"""What cryostats are made of: conductivity, heat capacity, shrinking, strength, use and a rough price.

Where ``source`` is NIST the numbers are the published fits of its cryogenic materials pages (trc.nist.gov/cryogenics), good to 0.5 to 5 % (heat capacity
of copper below 15 K: 10 %). The others are usual handbook values at a few temperatures, good to about 20 %: lots of the same alloy differ as much.
Below 4 K a power law goes on, as metals (T), superconductors and glasses (T**1.8 to T**2) do."""
from __future__ import annotations

import functools
import math
from typing import Any

import numpy as np

COLD, WARM = 0.004, 330.0                                # K: what the tables span
_GRID = np.geomspace(COLD, WARM, 900)

_NIST_K = {
    "ss304": (-1.4087, 1.3982, 0.2543, -0.6260, 0.2334, 0.4256, -0.4658, 0.1650, -0.0199),
    "al6061": (0.07918, 1.0957, -0.07277, 0.08084, 0.02803, -0.09464, 0.04179, -0.00571),
    "g10": (-4.1236, 13.788, -26.068, 26.272, -14.663, 4.4954, -0.6905, 0.0397),
    "ti64": (-5107.8774, 19240.422, -30789.064, 27134.756, -14226.379, 4438.2154, -763.07767, 55.796592),
    "kapton": (5.73101, -39.5199, 79.9313, -83.8572, 50.9157, -17.9835, 3.42413, -0.27133),
}
_COPPER_K = {"cu50": (1.8743, -0.41538, -0.6018, 0.13294, 0.26426, -0.0219, -0.051276, 0.0014871, 0.003723),
             "cu": (2.2154, -0.47461, -0.88068, 0.13871, 0.29505, -0.02043, -0.04831, 0.001281, 0.003207)}
_NIST_C = {
    "ss304": (22.0061, -127.5528, 303.647, -381.0098, 274.0328, -112.9212, 24.7593, -2.239153),
    "al6061": (46.6467, -314.292, 866.662, -1298.3, 1162.27, -637.795, 210.351, -38.3094, 2.96344),
    "g10": (-2.4083, 7.6006, -8.2982, 7.3301, -4.2386, 1.4294, -0.24396, 0.015236),
    "cu": (-1.91844, -0.15973, 8.61013, -18.996, 21.9661, -12.7328, 3.54322, -0.3797),
}
# handbook points: {temperature: W/(m K)}
_POINTS_K = {
    "al1100": {4: 55, 10: 135, 20: 240, 40: 290, 77: 245, 150: 225, 300: 220},
    "brass": {4: 2.0, 10: 5.7, 20: 12, 77: 40, 150: 70, 300: 120},
    "phbronze": {4: 1.6, 10: 4.6, 20: 10, 77: 25, 150: 34, 300: 48},
    "manganin": {4: 0.5, 10: 2, 20: 3.3, 77: 13, 150: 16, 300: 22},
    "cuni": {4: 0.55, 10: 2.0, 20: 6.0, 77: 17, 150: 22, 300: 29},
    "nbti": {4: 0.16, 10: 0.8, 20: 1.9, 77: 5.0, 150: 7.0, 300: 10},
    "ptfe": {4: 0.046, 10: 0.096, 20: 0.14, 77: 0.23, 150: 0.26, 300: 0.27},
    "cfrp": {4: 0.05, 10: 0.13, 20: 0.28, 77: 1.2, 150: 2.6, 300: 5.0},
}
# below its lowest good temperature: (that temperature, W/(m K) at 4 K or None, exponent)
_BELOW = {"ss304": (1.0, None, 1.1), "al6061": (1.0, None, 1.0), "g10": (12.0, 0.072, 1.8), "ti64": (24.0, 0.25, 1.2), "kapton": (4.0, None, 1.2), "cu": (4.0, None, 1.0), "cu50": (4.0, None, 1.0),
          "nbti": (4.0, None, 1.9), "cuni": (4.0, None, 1.2), "ptfe": (4.0, None, 1.8), "cfrp": (4.0, None, 1.8)}

# title, density kg/m3, shrinks mm/m from room to 4 K, allowed stress MPa at room temperature, EUR/kg (about, as sheet or bar), heat capacity like, use, mistakes
MATERIALS: dict[str, dict[str, Any]] = {k: dict(zip(("title", "density", "shrink", "stress", "price", "like", "source", "use", "avoid"), v)) for k, v in {
    "ss304": ("Stainless steel 304L / 316L", 7900, 3.0, 115, 6, "ss304", "NIST", "Vacuum vessel, helium vessel, necks, bellows, thin support tubes. Welds well and stays tough when cold.",
              "304 welds and cold-worked parts become a little magnetic: 316L or 316LN near a magnet or a qubit."),
    "al6061": ("Aluminium 6061-T6", 2700, 4.15, 95, 7, "al6061", "NIST", "Light vacuum vessels with O-rings, brackets, covers.", "Welding takes away the T6 strength. It becomes superconducting near 1.2 K and then conducts heat badly."),
    "al1100": ("Pure aluminium 1100 / 1050", 2710, 4.15, 25, 6, "al6061", "handbook", "Radiation shields between 30 K and 80 K: conducts five times as well as 6061 there.", "Soft. Currents during a quench of a magnet push on it: slit the shield."),
    "cu": ("Copper OFHC (C10100), RRR 100", 8960, 3.25, 45, 14, "cu", "NIST", "Plates of 4 K and below, cold fingers, thermal straps. Gold plated, joints stay good.", "ETP copper (C110) must not be brazed in hydrogen. Bare copper tarnishes and its joints get worse."),
    "cu50": ("Copper, RRR 50", 8960, 3.25, 45, 11, "cu", "NIST", "Shields and straps where the last bit of conductivity is not needed.", "Cold work lowers its conductivity: anneal after bending."),
    "brass": ("Brass", 8500, 3.8, 90, 9, "cu", "handbook", "Screws in copper (it shrinks more and stays tight), current leads.", "Contains zinc, which evaporates when it is brazed or baked."),
    "g10": ("G-10 / G-11 glass epoxy", 1850, 7.0, 80, 25, "g10", "NIST", "Supports from room temperature to 4 K: strong, and a thousandth of copper's conductivity.", "Shrinks 7 mm/m across the glass, 2.4 along it. Helium goes through it slowly when warm: no thin vacuum walls."),
    "ti64": ("Titanium Ti-6Al-4V", 4430, 1.74, 350, 45, "ss304", "NIST above 23 K", "Tension rods of heavy cold masses.", "Brittle when cold if it is not the ELI grade. Superconducting below about 4 K."),
    "cfrp": ("Carbon fibre tube", 1600, 0.5, 200, 90, "g10", "handbook", "Posts between the plates of a dilution refrigerator: below 10 K better than G-10 for its stiffness.", "Above 50 K it conducts more than G-10. The glued ends are the weak place."),
    "kapton": ("Polyimide (Kapton)", 1420, 4.4, 60, 120, "g10", "NIST", "Insulation of wires and windings, flexible cables.", "Takes up water: long pumping at the beginning."),
    "ptfe": ("PTFE", 2200, 21.0, 5, 20, "g10", "handbook", "Dielectric of coaxial cables.", "Shrinks 21 mm/m: cables pull their pins out of connectors."),
    "phbronze": ("Phosphor bronze wire", 8800, 3.3, 100, 60, "cu", "handbook", "Wires of sensors: conducts little heat and little changes in a magnetic field.", "0.11 µΩ·m: too much for heaters of several amperes."),
    "manganin": ("Manganin wire", 8400, 3.4, 100, 80, "cu", "handbook", "Heaters and sensor wires.", "Hard to solder without flux; wash it off."),
    "cuni": ("Cupronickel 70/30", 8900, 3.0, 80, 30, "cu", "handbook", "Outer conductor of coax, capillaries.", "Slightly magnetic."),
    "nbti": ("Niobium-titanium", 6000, 1.9, 300, 300, "ss304", "handbook", "Magnet wire, coax and looms below 4 K: superconducting below 9 K, so hardly any heat and no loss.", "Only below 9 K. Above, it is a bad conductor."),
    "nbti_cu": ("NbTi wire in copper", 8300, 2.6, 100, 180, "cu", "as copper", "The winding of magnets to about 9 T at 4.2 K.", "The least movement of a wire heats it above its limit: impregnate the winding, preload it."),
    "nb3sn": ("Nb3Sn wire", 8700, 2.0, 60, 900, "cu", "as copper", "Magnets from 9 to 20 T.", "Heated to 650 °C for weeks after winding, then brittle as glass."),
}.items()}
EMISSIVITY = {"polished": (0.05, "polished or aluminium tape"), "clean": (0.1, "as machined, clean"), "oxidised": (0.3, "tarnished or painted thinly"), "black": (0.9, "painted black")}


def _poly(c: tuple[float, ...], t: np.ndarray) -> np.ndarray:
    return 10 ** np.polynomial.polynomial.polyval(np.log10(t), c)


def _points(row: dict[float, float], t: np.ndarray) -> np.ndarray:
    return np.exp(np.interp(np.log(t), np.log(list(row)), np.log(list(row.values()))))


@functools.lru_cache(maxsize=None)
def _table(name: str) -> tuple[np.ndarray, np.ndarray]:
    """(conductivity on the grid, its integral from the cold end)."""
    if name == "nbti_cu" or name == "nb3sn":
        return _table("cu")
    if name not in MATERIALS:
        raise ValueError(f"unknown material {name!r}: one of {', '.join(MATERIALS)}")
    t = np.clip(_GRID, 1e-9, None)
    if name in _NIST_K:
        k = _poly(_NIST_K[name], np.maximum(t, _BELOW[name][0]))                 # below: see there
    elif name in _COPPER_K:
        a, b, c, d, e, f, g, h, i = _COPPER_K[name]
        s = np.maximum(t, 4.0)
        k = 10 ** ((a + c * s ** 0.5 + e * s + g * s ** 1.5 + i * s ** 2) / (1 + b * s ** 0.5 + d * s + f * s ** 1.5 + h * s ** 2))
    else:
        k = _points(_POINTS_K[name], t)
    edge, four, power = _BELOW.get(name, (4.0, None, 1.0))
    if four:                                             # between 4 K and where the fit begins a straight line in the logarithms
        at_edge = float(np.interp(edge, t, k))
        between = (t < edge) & (t >= 4.0)
        k[between] = four * (t[between] / 4.0) ** (math.log(at_edge / four) / math.log(edge / 4.0))
        edge = 4.0
        k[t < edge] = four * (t[t < edge] / edge) ** power
    else:
        k[t < edge] = float(np.interp(edge, t, k)) * (t[t < edge] / edge) ** power
    area = np.concatenate([[k[0] * t[0] / (1 + power)], np.diff(t) * (k[1:] + k[:-1]) / 2])
    return k, np.cumsum(area)


def conductivity(name: str, t: float) -> float:
    """W/(m K) at ``t`` K."""
    return float(np.interp(t, _GRID, _table(name)[0]))


def integral(name: str, cold: float, warm: float) -> float:
    """W/m: what flows through 1 m2 over 1 m between the two temperatures. Divide by the length, multiply by the area."""
    whole = _table(name)[1]
    a, b = np.interp((cold, warm), _GRID, whole)
    return float(b - a)


@functools.lru_cache(maxsize=None)
def _capacity(name: str) -> tuple[np.ndarray, np.ndarray]:
    like = MATERIALS[name]["like"]
    c = _poly(_NIST_C[like], np.maximum(_GRID, 4.0))
    low = _GRID < 4.0
    if like == "cu":                                     # electrons and lattice
        c[low] = (0.01094 * _GRID[low] + 7.53e-4 * _GRID[low] ** 3) * (c[~low][0] / (0.01094 * 4 + 7.53e-4 * 64))
    else:
        c[low] *= (_GRID[low] / 4.0) ** (1.0 if like != "g10" else 2.0)
    heat = np.concatenate([[0.0], np.cumsum(np.diff(_GRID) * (c[1:] + c[:-1]) / 2)])
    return c, heat


def capacity(name: str, t: float) -> float:
    """J/(kg K) at ``t`` K."""
    if name not in MATERIALS:
        raise ValueError(f"unknown material {name!r}: one of {', '.join(MATERIALS)}")
    return float(np.interp(t, _GRID, _capacity(name)[0]))


def heat(name: str, cold: float, warm: float) -> float:
    """J/kg that must be taken out from ``warm`` to ``cold``."""
    capacity(name, 4.0)
    a, b = np.interp((cold, warm), _GRID, _capacity(name)[1])
    return float(b - a)


def copper_resistivity(t: float, rrr: float = 100.0, field: float = 0.0) -> float:
    """Ohm m, with what a magnetic field adds."""
    t = max(t, 1.0)
    lattice = 1.171e-17 * t ** 4.49 / (1 + 4.48e-7 * t ** 3.35 * math.exp(-min((50.0 / t) ** 6.428, 700.0)))
    return 1.553e-8 / rrr + lattice + 4.8e-11 * abs(field)


def table() -> list[dict[str, Any]]:
    """For the page and the command."""
    return [{"id": k, **{f: m[f] for f in ("title", "density", "shrink", "stress", "price", "source", "use", "avoid")}, "k": {str(t): conductivity(k, t) for t in (0.1, 4, 20, 77, 300)},
             "warm": integral(k, 77, 300) / 1000, "cold": integral(k, 4, 77) / 1000, "heat": heat(k, 4, 293) / 1000} for k, m in MATERIALS.items()]
