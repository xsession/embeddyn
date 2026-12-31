"""The operator's side of the scanner: the start button, and the contacts of the safety chain in series."""
from __future__ import annotations

from typing import Mapping

from embeddyn.mechatronics.adapters.engine import Engine


class Panel(Engine):
    """``go``: the start button; every press is a new order. ``door``: closed contact of door and emergency stop. ``safety``: contact of the
    table's safety node. ``begin``: the first scan starts by itself when the chain has been closed so many seconds; 0: only the button starts."""
    inputs = ("go", "door", "safety")
    outputs = ("order", "chain")

    def __init__(self, begin: float = 0.3) -> None:
        self.begin, self.closed, self.orders, self.pressed = float(begin), 0.0, 0, False

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        chain = values["door"] > 0.5 and values["safety"] > 0.5
        self.closed = self.closed + until - now if chain else 0.0
        pressed = values["go"] > 0.5
        if pressed and not self.pressed or self.begin and not self.orders and self.closed >= self.begin:
            self.orders += 1
        self.pressed = pressed
        return {"order": float(self.orders), "chain": float(chain)}
