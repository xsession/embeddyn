"""Four push buttons as the pads of the T-Beam's MPR121: its model takes one number, with a bit for each electrode."""
from __future__ import annotations

ELECTRODES = {"up": 1, "down": 7, "back": 3, "enter": 4}


class TouchPads:
    inputs = tuple(ELECTRODES)
    outputs = ("touched",)
    states = ()

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: dict[str, float]) -> list[float]:
        return []

    def output(self, t: float, x: list[float], u: dict[str, float]) -> dict[str, float]:
        return {"touched": float(sum(1 << electrode for name, electrode in ELECTRODES.items() if u[name] > 0.5))}
