"""What makes cold: cryocoolers of two stages, liquid helium and nitrogen, and dilution of helium-3.

A cooler's rating at its rated point is from its data sheet; the rest of its curve has the usual shape of such machines (nothing left at the lowest
temperature, some hundred watts at room temperature) and is good to about 15 % around the rated point."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

# rated: (W at K) of both stages; lowest: K without load; warm: W at 300 K; kw: electric input
COOLERS: dict[str, dict[str, Any]] = {
    "pt10": {"title": "Pulse tube, 1.0 W at 4.2 K", "kind": "pulse tube", "rated": ((40.0, 45.0), (1.0, 4.2)), "lowest": (30.0, 2.8), "warm": (250.0, 100.0), "kw": 8.0, "price": 45000, "basis": "the usual rating of this size"},
    "pt15": {"title": "Pulse tube, 1.5 W at 4.2 K", "kind": "pulse tube", "rated": ((40.0, 45.0), (1.5, 4.2)), "lowest": (30.0, 2.8), "warm": (300.0, 140.0), "kw": 10.7, "price": 55000, "basis": "data sheet of the PT415"},
    "pt18": {"title": "Pulse tube, 1.8 W at 4.2 K", "kind": "pulse tube", "rated": ((50.0, 45.0), (1.8, 4.2)), "lowest": (30.0, 2.8), "warm": (330.0, 160.0), "kw": 12.0, "price": 65000, "basis": "capacity curve of the PT420; its power is an estimate"},
    "gm10": {"title": "Gifford-McMahon, 1.0 W at 4.2 K", "kind": "Gifford-McMahon", "rated": ((40.0, 43.0), (1.0, 4.2)), "lowest": (28.0, 3.0), "warm": (220.0, 90.0), "kw": 7.0, "price": 30000, "basis": "the usual rating of this size"},
    "gm15": {"title": "Gifford-McMahon, 1.5 W at 4.2 K", "kind": "Gifford-McMahon", "rated": ((35.0, 50.0), (1.5, 4.2)), "lowest": (30.0, 3.0), "warm": (240.0, 110.0), "kw": 7.5, "price": 35000, "basis": "data sheet of the RDK-415D, 50 Hz; its power is an estimate"},
}
FLUIDS = {"helium": {"title": "liquid helium", "t": 4.22, "latent": 20.7e3, "density": 125.0, "gas": 0.1664, "price": 30.0},        # K, J/kg, kg/m3 liquid, kg/m3 gas at 20 °C, EUR/litre
          "nitrogen": {"title": "liquid nitrogen", "t": 77.35, "latent": 199e3, "density": 807.0, "gas": 1.165, "price": 0.5}}
# dilution of helium-3
MIX, EXCHANGE, STILL_HEAT, STILL_AT, STILL_STEEP = 84.0, 0.5, 28.0, 0.8, 3.0    # J/(mol K2), share left for the cold plate, J/mol to evaporate, K at the rated flow, K


def capacity(model: str, stage: int, t: float, first: float | None = None, share: float = 1.0) -> float:
    """W that stage 1 or 2 takes away at ``t`` K; a warm first stage weakens the second. Negative below its lowest temperature: it warms."""
    c = COOLERS.get(model)
    if c is None:
        raise ValueError(f"unknown cooler {model!r}: one of {', '.join(COOLERS)}")
    (watt, at), low, warm = c["rated"][stage - 1], c["lowest"][stage - 1], c["warm"][stage - 1]
    if t <= at:
        out = watt * (t - low) / (at - low)
    else:                                                # rises less and less to what it has at room temperature
        slope = watt / (at - low)
        over = warm - watt
        out = watt + over * (1 - math.exp(-slope * (t - at) / over))
    if stage == 2 and first is not None:
        out *= max(0.2, min(1.05, 1 - 0.004 * (first - c["rated"][0][1])))
    return out * share


def curve(model: str) -> dict[str, list[list[float]]]:
    return {"first": [[float(t), capacity(model, 1, t)] for t in np.linspace(COOLERS[model]["lowest"][0], 100, 36)],
            "second": [[float(t), capacity(model, 2, t)] for t in np.linspace(COOLERS[model]["lowest"][1], 12, 36)]}


def boils(fluid: str, watts: float) -> float:
    """Litres of liquid an hour."""
    f = FLUIDS[fluid]
    return max(0.0, watts) * 3600 / f["latent"] / f["density"] * 1000


def flow(still_watts: float) -> float:
    """mol/s of helium-3 that the heat into the still drives round."""
    return max(0.0, still_watts) / STILL_HEAT


def still_temperature(n: float, rated: float) -> float:
    """K: the pumps take the rated flow at 0.8 K; for more the still must be warmer, for less it is colder."""
    if n <= 0:
        return 0.35
    return max(0.35, 1 / max(0.3, 1 / STILL_AT - math.log(n / rated) / STILL_STEEP))


def mixing(n: float, t: float, base: float) -> float:
    """W that the mixing chamber takes at ``t`` K. ``base``: how cold it gets without load, which its heat exchangers decide."""
    return MIX * n * (t * t - base * base)


def plate(n: float, t: float, lowest: float = 0.08) -> float:
    """W that the streams take from the cold plate between still and mixing chamber."""
    return EXCHANGE * MIX * n * (t * t - lowest * lowest)
