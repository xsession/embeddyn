"""Belt drives: two pulleys (:class:`BeltDrive`), and a loop that pulls a carriage (:class:`BeltAxis`), as in printers and laser cutters.

A belt is a spring that only pulls. Both its spans are put on with ``tension`` N; torque makes one tighter and the other looser. ``stiffness`` is
the pull that would stretch it to twice its length (N), so a span of L m has stiffness/L N/m: a short belt is stiff, a long one is not.
A smooth or V-belt slips when the pulley asks for more than the tension holds (Euler's rope formula), and creeps a little always. A toothed belt
keeps its place until ``skip_force``; then it jumps a tooth, and nobody is told.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from ..motors import rk4
from .supplies import clip


class _Belt:
    """What both have: tension, teeth, and the way that was lost."""

    def _belt(self, kind: str, stiffness: float, damping: float, tension: float, belt_mass: float, skip_force: float, pitch: float, backlash: float) -> None:
        if kind not in ("toothed", "smooth"):
            raise ValueError("kind is toothed or smooth")
        if min(stiffness, belt_mass, pitch, skip_force) <= 0 or min(damping, tension, backlash) < 0:
            raise ValueError("stiffness, mass, pitch and skip force of the belt must be above 0, damping, tension and play not below")
        self.toothed, self.ea, self.c, self.t0, self.m = kind == "toothed", stiffness, damping, tension, belt_mass
        self.skip, self.pitch, self.play = skip_force, pitch, backlash if kind == "toothed" else 0.0
        self.riding, self.skipped = 0.0, 0                                 # m that the teeth have ridden up so far (0: they hold); jumps

    def _stretch(self, way: float) -> float:
        return way - clip(way, -self.play / 2, self.play / 2)

    def _spans(self, stretch: float, one: float, other: float) -> tuple[float, float]:
        """The pull in both spans, whose stiffness is ``one`` and ``other`` N/m."""
        return max(self.t0 + one * stretch, 0.0), max(self.t0 - other * stretch, 0.0)

    def _most(self, speed: float, wrap: float) -> float:
        """The pull that the pulley can pass on."""
        if self.toothed:
            return 0.3 * self.skip if self.riding else self.skip
        return 2 * max(self.t0 - self.m * speed * speed, 0.0) * math.tanh(self.mu * wrap / 2)

    def _lose(self, slip: float, way: float, one: float, other: float, speed: float, wrap: float, h: float) -> float:
        """The slip after a step: what is asked for beyond the most is lost."""
        most, stretch = self._most(speed, wrap), self._stretch(way)
        tight, slack = self._spans(stretch, one, other)
        pull = tight - slack
        if abs(pull) > most:
            if self.toothed and not self.riding:
                self.riding = 1e-12
                most = self._most(speed, wrap)
            # back along the spring until it asks for no more than that; beyond twice the tension one span hangs loose
            pulls = one if pull > 0 else other
            holds = most / (one + other) if self.t0 >= max(one, other) * most / (one + other) else max(most - self.t0, 0.0) / pulls
            lost = math.copysign(max(abs(stretch) - holds, 0.0), pull)
            slip += lost
            if self.toothed:
                self.riding += abs(lost)
        elif self.riding and abs(pull) < 0.15 * self.skip:                 # it let go before the tooth was over: back into its gap
            slip += -math.copysign(self.riding, stretch or 1.0) if self.riding < self.pitch / 2 else 0.0
            self.riding = 0.0
        if self.riding >= self.pitch:
            self.riding, self.skipped = 0.0, self.skipped + 1
        if not self.toothed:
            slip += pull / self.ea * abs(speed) * h                        # creep: the belt goes on longer than it comes off
        return slip


class BeltDrive(_Belt):
    """Two pulleys and a belt. ``motor_torque`` turns the first, ``load_torque`` holds the second. The ratio is ``pulley_out`` : ``pulley_in``, the
    diameters (m) where the belt runs: for teeth, number × pitch / π. ``friction_factor`` is that of a smooth belt; the groove of a V-belt triples it."""

    inputs = ("motor_torque", "load_torque")
    outputs = ("motor_angle", "motor_speed", "load_angle", "load_speed", "pull", "tight", "slack", "slip", "skipped", "tone", "lost_power")
    states = ("motor_angle", "motor_speed", "load_angle", "load_speed", "slip")

    def __init__(self, kind: str = "toothed", pulley_in: float = 0.012732, pulley_out: float = 0.038197, centres: float = 0.1, stiffness: float = 2e4, damping: float = 8.0,
                 tension: float = 20.0, friction_factor: float = 0.5, skip_force: float = 60.0, pitch: float = 2e-3, backlash: float = 4e-5, belt_mass: float = 0.008,
                 loss: float = 0.002, motor_inertia: float = 5e-6, load_inertia: float = 2e-4, load_damping: float = 1e-4, coulomb_friction: float = 1e-3, friction_speed: float = 0.02) -> None:
        self._belt(kind, stiffness, damping, tension, belt_mass, skip_force, pitch, backlash)
        if min(pulley_in, pulley_out, motor_inertia, load_inertia, friction_speed) <= 0 or centres <= (pulley_in + pulley_out) / 2:
            raise ValueError("diameters and inertias must be above 0, and the pulleys must not touch")
        self.r1, self.r2, self.j1, self.j2 = pulley_in / 2, pulley_out / 2, motor_inertia, load_inertia
        self.mu, self.loss, self.b, self.fc, self.eps = friction_factor, loss, load_damping, coulomb_friction, friction_speed
        self.span = math.sqrt(centres ** 2 - (self.r2 - self.r1) ** 2)
        self.wrap = math.pi - 2 * math.asin(abs(self.r2 - self.r1) / centres)      # on the smaller pulley: there it slips first
        self.k = self.ea / self.span

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0, 0.0]

    def _pull(self, x: Sequence[float]) -> tuple[float, float, float]:
        stretch = self._stretch(self.r1 * x[0] - self.r2 * x[2] - x[4])
        tight, slack = self._spans(stretch, self.k, self.k)
        damped = self.c * (self.r1 * x[1] - self.r2 * x[3]) if stretch else 0.0
        most = self._most(self.r1 * x[1], self.wrap)
        return clip(tight - slack + damped, -most, most), max(tight, slack), min(tight, slack)

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        pull = self._pull(x)[0]
        first = u.get("motor_torque", 0.0) - self.loss * math.tanh(x[1] / self.eps) - pull * self.r1
        second = pull * self.r2 - self.fc * math.tanh(x[3] / self.eps) - self.b * x[3] - u.get("load_torque", 0.0)
        return [x[1], first / self.j1, x[3], second / self.j2, 0.0]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        new = rk4(self.derivatives, t, x, h, u)
        new[4] = self._lose(new[4], self.r1 * new[0] - self.r2 * new[2] - new[4], self.k, self.k, self.r1 * new[1], self.wrap, h)
        return new

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        pull, tight, slack = self._pull(x)
        return {"motor_angle": x[0], "motor_speed": x[1], "load_angle": x[2], "load_speed": x[3], "pull": pull, "tight": tight, "slack": slack, "slip": x[4], "skipped": float(self.skipped),
                "tone": math.sqrt(self.t0 / self.m) / (2 * self.span), "lost_power": abs(pull * (self.r1 * x[1] - self.r2 * x[3])) + abs(self.loss * x[1])}


class BeltAxis(_Belt):
    """A carriage on a toothed belt that runs round the motor's pulley and an idler ``length`` m away. At ``position`` 0 the carriage is ``start`` m from
    the motor. The nearer it is, the shorter and stiffer the piece of belt that holds it: far away it swings slower and further."""

    inputs = ("motor_torque", "load_force")
    outputs = ("motor_angle", "motor_speed", "position", "speed", "pull", "deviation", "skipped", "tone")
    states = ("motor_angle", "motor_speed", "position", "speed", "slip")

    def __init__(self, pulley: float = 0.012732, length: float = 0.4, start: float = 0.05, stiffness: float = 2e4, damping: float = 15.0, tension: float = 20.0, skip_force: float = 60.0,
                 pitch: float = 2e-3, backlash: float = 4e-5, belt_mass: float = 0.008, loss: float = 0.004, motor_inertia: float = 6e-6, carriage: float = 0.35, load_damping: float = 1.0,
                 coulomb_friction: float = 1.0, friction_speed: float = 0.002) -> None:
        self._belt("toothed", stiffness, damping, tension, belt_mass, skip_force, pitch, backlash)
        if min(pulley, motor_inertia, carriage, friction_speed) <= 0 or not 0 < start < length:
            raise ValueError("diameter, inertia and mass must be above 0, and the start between the motor and the idler")
        self.r, self.j, self.mass, self.length, self.start, self.mu = pulley / 2, motor_inertia, carriage, length, start, 0.0
        self.loss, self.b, self.fc, self.eps = loss, load_damping, coulomb_friction, friction_speed

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0, 0.0]

    def _springs(self, at: float) -> tuple[float, float]:
        near = clip(self.start + at, 0.005, self.length)
        return self.ea / near, self.ea / (2 * self.length - near)

    def _pull(self, x: Sequence[float]) -> float:
        stretch = self._stretch(self.r * x[0] - x[2] - x[4])
        one, other = self._spans(stretch, *self._springs(x[2]))
        damped = self.c * (self.r * x[1] - x[3]) if stretch else 0.0
        most = self._most(self.r * x[1], math.pi)
        return clip(one - other + damped, -most, most)

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        pull = self._pull(x)
        first = u.get("motor_torque", 0.0) - self.loss * math.tanh(x[1] * self.r / self.eps) - pull * self.r
        return [x[1], first / self.j, x[3], (pull - self.fc * math.tanh(x[3] / self.eps) - self.b * x[3] - u.get("load_force", 0.0)) / self.mass, 0.0]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        new = rk4(self.derivatives, t, x, h, u)
        new[4] = self._lose(new[4], self.r * new[0] - new[2] - new[4], *self._springs(new[2]), self.r * new[1], math.pi, h)
        return new

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        return {"motor_angle": x[0], "motor_speed": x[1], "position": x[2], "speed": x[3], "pull": self._pull(x), "deviation": x[2] - self.r * x[0], "skipped": float(self.skipped),
                "tone": math.sqrt(self.t0 / self.m) / (2 * self.length)}


_SHAFT = {"motor_torque": "N*m", "motor_angle": "rad", "motor_speed": "rad/s", "pull": "N", "tone": "Hz"}
UNITS: dict[str, dict[str, str]] = {
    "BeltDrive": {**_SHAFT, "load_torque": "N*m", "load_angle": "rad", "load_speed": "rad/s", "tight": "N", "slack": "N", "slip": "m", "lost_power": "W"},
    "BeltAxis": {**_SHAFT, "load_force": "N", "position": "m", "speed": "m/s", "deviation": "m"},
}
