"""The SPECT gantry: the ring that turns both heads, the drive of each head towards the axis, and their sensors.

``drive_a``, ``drive_b``: 1 is healthy; 0: the drive has no power, the head stays; -1: it runs towards the axis, whatever it is told.
``shift_a`` and ``shift_b`` (mm) are how far a head sits off its place across the patient, as in the example spect-scanner. Mass, friction and
speeds are chosen, not those of a real gantry."""
from __future__ import annotations

import math
from typing import Mapping

from embeddyn.mechatronics.adapters.engine import Engine

COUNTS = 655360                                                  # of the motor's encoder in one turn of the gantry
INERTIA, RUB, DAMPING, BRAKE = 45.0, 15.0, 20.0, 2000.0          # kg m2, N m, N m s/rad, N m
FASTEST, PULL = 120.0, 600.0                                     # of a head, mm/s and mm/s2
NEAR, FAR, CLEAR = 100.0, 335.0, 320.0                           # mm: stops of the heads; from here on they are out of the table's way


class SpectGantry(Engine):
    inputs = ("torque", "brake", "to_a", "to_b", "drive_a", "drive_b")
    outputs = ("angle", "radius_a", "radius_b", "encoder", "home", "volts_a", "volts_b", "clear", "shift_a", "shift_b")
    units = {"torque": "N*m", "to_a": "mm", "to_b": "mm", "angle": "rad", "radius_a": "m", "radius_b": "m", "volts_a": "V", "volts_b": "V", "shift_a": "mm", "shift_b": "mm"}

    def __init__(self, shift_a: float = 0.0, shift_b: float = 0.0, angle: float = -0.06) -> None:
        self.shift, self.began, self.angle, self.speed = (float(shift_a), float(shift_b)), float(angle), float(angle), 0.0
        self.radius, self.moving = [330.0, 330.0], [0.0, 0.0]    # mm, mm/s

    def _turn(self, dt: float, torque: float, free: bool) -> None:
        push, hold = torque - DAMPING * self.speed, RUB + (0.0 if free else BRAKE)
        if self.speed == 0.0:
            self.speed = 0.0 if abs(push) <= hold else (push - math.copysign(hold, push)) / INERTIA * dt
        else:
            after = self.speed + (push - math.copysign(hold, self.speed)) / INERTIA * dt
            self.speed = 0.0 if after * self.speed < 0 and abs(push) <= hold else after
        self.angle += self.speed * dt

    def _slide(self, n: int, dt: float, to: float, drive: float) -> None:
        way = to - self.radius[n]
        want = min(FASTEST, 25 * abs(way), math.sqrt(1.6 * PULL * abs(way))) * (1 if way > 0 else -1)
        want = want if drive > 0.5 else -FASTEST if drive < -0.5 else 0.0
        self.moving[n] += min(max(want - self.moving[n], -PULL * dt), PULL * dt)
        self.radius[n] = min(max(self.radius[n] + self.moving[n] * dt, NEAR), FAR)

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        parts = max(1, math.ceil((until - now) / 1e-4 - 1e-9))
        dt = (until - now) / parts
        for _ in range(parts):
            self._turn(dt, values["torque"], values["brake"] > 0.5)
        for n, name in enumerate("ab"):
            self._slide(n, until - now, values[f"to_{name}"], values[f"drive_{name}"])
        a, b = (r / 1000 for r in self.radius)
        return {"angle": self.angle, "radius_a": a, "radius_b": b, "encoder": math.floor((self.angle - self.began) / (2 * math.pi) * COUNTS), "home": float(self.angle >= 0),
                "volts_a": a / 0.2, "volts_b": b / 0.2, "clear": float(min(self.radius) >= CLEAR), "shift_a": self.shift[0], "shift_b": self.shift[1]}
