"""What surrounds a driver: the few lines of a program that feed it (direction pins, a ramp of steps, a guard for a pump) and the tank of a pump."""
from __future__ import annotations

import math
from typing import Mapping, Sequence

from .supplies import clip


class DirectionPins:
    """A speed of -1 … 1 as the two PWM pins of an H-bridge: one carries it, the other stays at 0. ``slowest``: below that both are 0 and the motor coasts."""

    inputs = ("value",)
    outputs = ("forwards", "backwards")
    states = ()

    def __init__(self, slowest: float = 0.02) -> None:
        self.slowest = slowest

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return []

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        v = clip(u.get("value", 0.0), -1.0, 1.0)
        return {"forwards": v if v > self.slowest else 0.0, "backwards": -v if -v > self.slowest else 0.0}


class StepRamp:
    """A step rate that a program changes slowly, ``ramp`` steps/s each second (as AccelStepper does): a stepper that is asked for its full speed at once
    stays where it is and hums. ``count`` is where the program believes the motor to be."""

    inputs = ("wish",)
    outputs = ("rate", "count")
    states = ("rate", "count")

    def __init__(self, ramp: float = 20000.0) -> None:
        if ramp <= 0:
            raise ValueError("ramp must be above 0")
        self.ramp = ramp

    def initial_state(self) -> list[float]:
        return [0.0, 0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0, x[0]]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        rate = x[0] + clip(u.get("wish", 0.0) - x[0], -self.ramp * h, self.ramp * h)
        return [rate, x[1] + h * (x[0] + rate) / 2]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        return {"rate": x[0], "count": x[1]}


class Brake:
    """A brake, a saw or a hand on a shaft: a ``load`` of ``torque`` N·m against the ``speed``, and none at rest. A motor's own load pin alone is a
    torque that pulls all the time, as a hanging weight does. ``push`` is a hand that turns the shaft, up to ``hand_speed`` rad/s. ``slow`` rad/s: from there the brake has its full torque;
    it has to be more than torque · step / inertia, or the shaft trembles."""

    inputs = ("torque", "speed", "push")
    outputs = ("load", "heat")
    states = ()

    def __init__(self, slow: float = 8.0, hand_speed: float = 10.0) -> None:
        if min(slow, hand_speed) <= 0:
            raise ValueError("slow and hand_speed must be above 0")
        self.slow, self.hand = slow, hand_speed

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return []

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        speed, push = u.get("speed", 0.0), u.get("push", 0.0)
        push *= clip(1.0 - math.copysign(speed, speed * push) / self.hand, 0.0, 1.0) if push else 0.0
        load = u.get("torque", 0.0) * clip(speed / self.slow, -1.0, 1.0)
        return {"load": load - push, "heat": load * speed}


class Tank:
    """An open tank of ``area`` m² and ``height`` m: water comes ``in`` and goes ``out``, both in L/min. ``pressure`` is that at its bottom."""

    inputs = ("in", "out")
    outputs = ("level", "volume", "pressure", "overflows")
    states = ("volume",)

    def __init__(self, area: float = 0.03, height: float = 0.3, filled: float = 5.0) -> None:
        if area <= 0 or height <= 0:
            raise ValueError("area and height must be above 0")
        self.area, self.most, self.filled = area, area * height * 1000, filled

    def initial_state(self) -> list[float]:
        return [clip(self.filled, 0.0, self.most)]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [(u.get("in", 0.0) - u.get("out", 0.0)) / 60]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        return [clip(x[0] + h * self.derivatives(t, x, u)[0], 0.0, self.most)]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        level = x[0] / 1000 / self.area
        return {"level": level, "volume": x[0], "pressure": level * 0.0981, "overflows": float(x[0] >= self.most and u.get("in", 0.0) > u.get("out", 0.0))}


class PumpProgram:
    """The program of a pump: it runs while ``run`` is on. With the ``guard`` it stops when the ``level`` falls below ``stop_level`` m, starts again above
    ``start_level``, and never runs longer than ``longest`` s at a time."""

    inputs = ("run", "guard", "level")
    outputs = ("duty", "stopped")
    states = ("runs",)

    def __init__(self, stop_level: float = 0.03, start_level: float = 0.06, longest: float = 600.0) -> None:
        self.low, self.high, self.longest, self.stopped, self.late = stop_level, start_level, longest, False, False

    def initial_state(self) -> list[float]:
        return [0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        run, level = u.get("run", 0.0) > 0.01, u.get("level", 1.0)
        self.late = run and (self.late or x[0] > self.longest)
        # the very first value of a level that is wired is 0, before the tank has said anything
        self.stopped = t > 0.01 and (level < self.low or (self.stopped and level < self.high))
        return [x[0] + h if run and not self.stopped else 0.0 if not run else x[0]]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        held = u.get("guard", 1.0) > 0.5 and (self.stopped or self.late)
        return {"duty": 0.0 if held else clip(u.get("run", 0.0), 0.0, 1.0), "stopped": float(held)}


UNITS: dict[str, dict[str, str]] = {
    "DirectionPins": {}, "Brake": {"torque": "N*m", "push": "N*m", "speed": "rad/s", "load": "N*m"}, "StepRamp": {"wish": "1/s", "rate": "1/s"},
    "Tank": {"in": "L/min", "out": "L/min", "level": "m", "volume": "L", "pressure": "bar"},
    "PumpProgram": {"level": "m"},
}
