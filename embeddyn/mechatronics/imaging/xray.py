"""X-rays from a tube to a detector cell: what a material takes out of them, which energies the tube gives, what a cell counts.

Cross sections, 16 to 200 keV: fits by SolidCraft (externals/solidcraft, scintillator/attenuation.rs) to EPICS2025 (D. E. Cullen,
Lawrence Livermore National Laboratory, https://nuclear.llnl.gov/EPICS/), used under the Creative Commons Attribution 4.0 licence.
Elements between two of the table (sodium, phosphorus, calcium...) are interpolated in ln Z.

The tube's spectrum is Kramers' law with the absorption in the target itself (electrons slow down after Thomson and Whiddington)
and tungsten's K lines. Its shape is good enough for beam hardening; its amount (`OUTPUT`) and the size of the lines are chosen,
not measured. Everything works on one energy grid, `ENERGIES`, whatever the voltage: above the voltage there is nothing.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

ENERGIES = np.arange(18.0, 142.1, 4.0)                           # keV, middles of the bins
OUTPUT = 2.5e6                                                   # photons per mm2 and mAs at 1 m, 120 kV, behind the filter
BARN = 0.602214076 / 10                                          # g/cm3 / (g/mol) * barn -> 1/mm

# Z: (g/mol, coherent, incoherent, absorption above the K edge, K edge in keV, absorption below it); barn = exp(sum c u^i), u = ln(E / 50 keV)
_FITS: dict[int, tuple] = {
    1: (1.0079, (-6.2974, -1.9896, -0.0112, 0.0087, -0.0031), (-0.5814, -0.142, -0.061, -0.0023, -0.0001), (-10.942, -3.4476, 0.0182, 0.0155)),
    6: (12.011, (-1.2937, -1.826, -0.1034, 0.0314, -0.006), (1.178, -0.0882, -0.1026, 0.0148, -0.003), (-1.572, -3.3385, -0.0053, 0.0191)),
    7: (14.0067, (-0.9062, -1.8118, -0.1036, 0.0341, -0.0092), (1.3257, -0.0784, -0.1081, 0.0135, -0.0012), (-0.8364, -3.3191, -0.0105, 0.0204)),
    8: (15.9994, (-0.5508, -1.8006, -0.1052, 0.0347, -0.0094), (1.4525, -0.0689, -0.113, 0.0123, 0.0004), (-0.2053, -3.2991, -0.0157, 0.02)),
    13: (26.9816, (0.752, -1.7507, -0.1264, 0.0112, 0.0121), (1.9035, -0.0283, -0.1263, 0.0102, 0.0015), (2.0391, -3.2067, -0.0336, 0.0211)),
    14: (28.086, (0.9371, -1.7411, -0.1286, 0.0064, 0.0151), (1.9719, -0.0229, -0.1269, 0.0103, 0.0009), (2.3739, -3.1907, -0.0363, 0.0217)),
    16: (32.06, (1.2691, -1.7235, -0.1278, -0.001, 0.0173), (2.094, -0.0127, -0.1288, 0.0102, 0.0006), (2.9707, -3.1589, -0.0417, 0.0219)),
    18: (39.948, (1.5659, -1.7142, -0.1189, -0.0041, 0.014), (2.2017, -0.004, -0.1308, 0.0107, 0.0002), (3.4888, -3.1287, -0.0466, 0.0224)),
    22: (47.9, (2.0697, -1.7169, -0.0943, 0.008, -0.0046), (2.3849, 0.0102, -0.1349, 0.0099, 0.0016), (4.3559, -3.0726, -0.0566, 0.0238)),
    29: (63.546, (2.7966, -1.7218, -0.0887, 0.0476, -0.0299), (2.6303, 0.04, -0.1514, 0.0163, 0.001), (5.5057, -2.9813, -0.0718, 0.0247)),
    48: (112.4006, (4.0841, -1.5508, -0.1962, 0.0142, 0.0), (3.0589, 0.1032, -0.158, 0.0074, 0.002), (7.4656, -2.7642, -0.1211, 0.0367), 26.715, (5.4958, -2.9175, -0.0706, -0.0072)),
    53: (126.9042, (4.3018, -1.4831, -0.1476, -0.0446, 0.0), (3.1452, 0.111, -0.1599, 0.005, 0.0043), (7.8237, -2.7062, -0.1384, 0.0415), 33.176, (5.9393, -2.8672, -0.0372, 0.0074)),
    55: (132.9057, (4.38, -1.4644, -0.1278, -0.0622, 0.0), (3.1769, 0.1127, -0.1576, 0.0049, 0.0034), (7.9546, -2.6824, -0.1471, 0.0443), 35.987, (6.1031, -2.8539, -0.0308, 0.0112)),
    64: (157.2499, (4.7369, -1.4476, -0.0598, -0.0855, 0.0), (3.3021, 0.1326, -0.1647, 0.0104, 0.0007), (8.4676, -2.5657, -0.1906, 0.0565), 50.243, (6.7617, -2.8132, -0.0339, 0.0136)),
    74: (183.8504, (5.1107, -1.5572, -0.074, 0.0081, 0.0), (3.4147, 0.1643, -0.1801, 0.0114, 0.003), (8.9157, -2.4158, -0.2501, 0.0711), 69.529, (7.3863, -2.7651, -0.0397, 0.0168)),
}
_WEIGHT = {11: 22.99, 12: 24.305, 15: 30.974, 17: 35.45, 19: 39.098, 20: 40.078, 26: 55.845}

# density in g/cm3, parts by weight. Tissues after ICRU 44
MATERIALS: dict[str, tuple[float, dict[int, float]]] = {
    "air": (0.0012, {7: .755, 8: .232, 18: .013}),
    "water": (0.998, {1: .1119, 8: .8881}),
    "tissue": (1.05, {1: .102, 6: .143, 7: .034, 8: .710, 11: .001, 15: .002, 16: .003, 17: .001, 19: .004}),
    "blood": (1.06, {1: .102, 6: .110, 7: .033, 8: .745, 11: .001, 15: .001, 16: .002, 17: .003, 19: .002, 26: .001}),
    "fat": (0.95, {1: .114, 6: .598, 7: .007, 8: .278, 11: .001, 16: .001, 17: .001}),
    "lung": (0.30, {1: .103, 6: .105, 7: .031, 8: .749, 11: .002, 15: .002, 16: .003, 17: .003, 19: .002}),
    "bone": (1.92, {1: .034, 6: .155, 7: .042, 8: .435, 11: .001, 12: .002, 15: .103, 16: .003, 20: .225}),
    "marrow": (1.18, {1: .085, 6: .404, 7: .028, 8: .367, 11: .001, 12: .001, 15: .034, 16: .002, 17: .002, 19: .001, 20: .074, 26: .001}),
    "plastic": (1.19, {1: .0805, 6: .5998, 8: .3196}),                                  # acrylic
    "polyethylene": (0.94, {1: .1437, 6: .8563}),
    "ptfe": (2.16, {6: .2402, 9: .7598}),
    "foam": (0.05, {1: .0805, 6: .5998, 8: .3196}),
    "carbon": (1.55, {6: 1.0}),
    "aluminium": (2.699, {13: 1.0}),
    "titanium": (4.51, {22: 1.0}),
    "tungsten": (19.3, {74: 1.0}),
    # the accreditation phantom's own: bone's recipe thinned to 955 HU, water's recipe a little denser. Chosen for these numbers, so they prove nothing
    "bone rod": (1.397, {1: .034, 6: .155, 7: .042, 8: .435, 11: .001, 12: .002, 15: .103, 16: .003, 20: .225}),
    "water 90": (0.998 * 1.090, {1: .1119, 8: .8881}),
    "water 96": (0.998 * 1.096, {1: .1119, 8: .8881}),
    "gos": (7.34, {64: .8308, 8: .0845, 16: .0847}),                                     # the scintillator
    "csi": (4.51, {55: .5115, 53: .4885}),
    "cdwo4": (7.9, {48: .3120, 74: .5103, 8: .1777}),
    "steel": (7.87, {26: 1.0}),
    "copper": (8.96, {29: 1.0}),
    "glass": (2.5, {8: .46, 14: .336, 11: .096, 20: .107}),
}


def _barns(z: int, kev: np.ndarray) -> np.ndarray:
    if z not in _FITS:
        low, high = max(k for k in _FITS if k < z), min(k for k in _FITS if k > z)
        part = math.log(z / low) / math.log(high / low)
        return np.exp((1 - part) * np.log(_barns(low, kev)) + part * np.log(_barns(high, kev)))
    _, coherent, incoherent, above, *k = _FITS[z]
    u = np.log(kev / 50)
    poly = lambda c: np.exp(np.polynomial.polynomial.polyval(u, c))      # noqa: E731
    absorbed = poly(above) if not k else np.where(kev < k[0], poly(k[1]), poly(above))
    return poly(coherent) + poly(incoherent) + absorbed


def _weight(z: int) -> float:
    return _FITS[z][0] if z in _FITS else {9: 18.998, **_WEIGHT}[z]


def attenuation(material: str, kev: np.ndarray | float = ENERGIES) -> np.ndarray:
    """1/mm of a material at the energies."""
    density, parts = MATERIALS[material]
    kev = np.asarray(kev, float)
    return BARN * density * sum(share / _weight(z) * _barns(z, kev) for z, share in parts.items())


@lru_cache(maxsize=512)
def _bare(kv: float, slope: float) -> np.ndarray:
    return leaving(kv, slope, ENERGIES)


def leaving(kv: float, slope: float, energies: np.ndarray) -> np.ndarray:
    """Photons in each bin (of 4 keV) that leave the target, for one electron, in arbitrary units (the same for all voltages)."""
    fine = np.arange(energies[0] - 2, energies[-1] + 2, 0.5) + 0.25
    speed = np.linspace(0, kv, 241)[1:]                           # energies of the electrons on their way into the target
    depth = (kv ** 2 - speed ** 2) / 0.77e6 / 19.3 * 10           # mm, Thomson-Whiddington: 0.77e6 keV2 cm2/g near 100 keV
    leaves = np.exp(-attenuation("tungsten", fine)[:, None] * depth[None] / math.tan(math.radians(slope)))
    shape = np.where(fine[:, None] < speed[None], leaves, 0).sum(1) * (kv / 240) / fine
    lines = 0.0
    if kv > 69.53:
        size = 0.12 * 100 * (kv / 69.53 - 1) ** 1.63 / (120 / 69.53 - 1) ** 1.63
        for kev, share in ((59.32, 0.50), (57.98, 0.29), (67.2, 0.16), (69.1, 0.05)):
            lines = lines + size * share * (np.floor((energies - kev) / 4 + 0.5) == 0)
    return shape.reshape(len(energies), -1).sum(1) * 0.5 + lines


@lru_cache(maxsize=512)
def spectrum(kv: float, slope: float = 7.0, aluminium: float = 7.0) -> np.ndarray:
    """Photons per mm2 and mAs at 1 m in each bin of `ENERGIES`, behind the filter (`aluminium`: mm of everything together)."""
    behind = np.exp(-attenuation("aluminium") * aluminium)
    scale = OUTPUT / float((_bare(120.0, 7.0) * np.exp(-attenuation("aluminium") * 7.0)).sum())
    return _bare(round(float(kv), 2), slope) * behind * scale


def absorbed(thick: float = 1.4) -> np.ndarray:
    """The part of the photons that a scintillator of `thick` mm stops."""
    return 1 - np.exp(-attenuation("gos") * thick)
