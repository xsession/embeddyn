"""The actuators that hang on the drivers of ``drivers.py``: brushed motors with and without a gearbox, a vibration motor, a
continuous servo, a serial bus servo with its master, steppers, a linear actuator, a solenoid, a pump, a valve and a
single-phase motor. The position servo, the brushless, the gimbal, the three-phase and the servo motor are those of ``plants.py`` and ``motors.py``.

What a driver gives a coil is ``voltage`` and ``conducts`` (see drivers.py). Every winding warms with its losses; above ``hottest`` degC
its insulation goes and the actuator is ``burnt``: nothing flows any more.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from ..comms.serial import char_time
from ..motors import TAU, rk4, shaft_acceleration
from .supplies import clip

COPPER = 0.0039                          # 1/K
DIODE = 0.7                              # V


def coil(i: float, volts: float, emf: float, resistance: float, inductance: float, conducts: float, h: float) -> float:
    """A coil's current after ``h`` s, exact while voltage and back-EMF hold. ``conducts``: 2 both ways, 1 forwards only, 0 it dies in the diode."""
    if conducts < 0.5:
        if i == 0.0:
            return 0.0
        volts = -math.copysign(DIODE, i)
    steady = (volts - emf) / resistance
    new = steady + (i - steady) * math.exp(-h * resistance / inductance)
    if conducts < 0.5:
        return new if new * i > 0 and abs(new) < abs(i) else 0.0
    return max(new, 0.0) if conducts < 1.5 else new


def _drawn(volts: float, current: float, supply: float) -> float:
    """What a bridge inside the actuator takes from its supply: the motor's current for its part of the time; none comes back."""
    return max(volts * current / supply, 0.0) if supply > 0.5 else 0.0


class _Winding:
    """Temperature and end of a winding."""

    def _thermal(self, thermal_resistance: float, heat_capacity: float, hottest: float, room: float) -> None:
        if min(thermal_resistance, heat_capacity) <= 0:
            raise ValueError("thermal resistance and heat capacity must be above 0")
        self.rth, self.cth, self.hot, self.room, self.burnt = thermal_resistance, heat_capacity, hottest, room, False

    def _ohms(self, cold: float, temperature: float) -> float:
        return cold * (1 + COPPER * (temperature - 25.0))

    def _warm(self, now: float, losses: float, h: float) -> float:
        steady = self.room + losses * self.rth
        new = steady + (now - steady) * math.exp(-h / (self.rth * self.cth))
        self.burnt = self.burnt or new > self.hot
        return new


class BrushedMotor(_Winding):
    """A brushed DC motor between the two wires of a driver, a gearbox optional. On the gearbox's shaft ``load`` is a torque that
    pulls all the time, as a weight does, ``brake`` one that only holds against the motion, as a hand or a saw does. ``drag`` is a propeller's on the motor's own, in N·m/(rad/s)². ``unbalance`` kg·m on the shaft makes it a vibration motor that shakes with ``force`` N."""

    inputs = ("voltage", "conducts", "load", "brake")
    outputs = ("angle", "speed", "rpm", "current", "torque", "force", "power", "temperature", "burnt")
    states = ("current", "motor_speed", "motor_angle", "temperature")

    def __init__(self, resistance: float = 2.0, inductance: float = 6e-4, ke: float = 0.018, inertia: float = 1.5e-6, friction: float = 2e-6,
                 coulomb: float = 5e-4, drag: float = 0.0, gear_ratio: float = 1.0, efficiency: float = 1.0, unbalance: float = 0.0,
                 thermal_resistance: float = 25.0, heat_capacity: float = 15.0, hottest: float = 130.0, room: float = 25.0) -> None:
        if min(resistance, inductance, ke, inertia, gear_ratio) <= 0 or not 0 < efficiency <= 1:
            raise ValueError("resistance, inductance, ke, inertia and gear ratio must be above 0, efficiency 0..1")
        self.r, self.l, self.ke, self.j, self.b, self.fc, self.drag = resistance, inductance, ke, inertia, friction, coulomb, drag
        self.n, self.eff, self.mr = gear_ratio, efficiency, unbalance
        self._thermal(thermal_resistance, heat_capacity, hottest, room)

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, self.room]

    def _drive(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        return u.get("voltage", 0.0), 0.0 if self.burnt else u.get("conducts", 2.0)

    def _load(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        """(torque against the motor, dry friction that comes on top of the motor's own)."""
        return u.get("load", 0.0) / (self.n * self.eff), abs(u.get("brake", 0.0)) / (self.n * self.eff)

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        load, dry = self._load(x, u)
        return [0.0, shaft_acceleration(self.ke * x[0], x[1], self.j, self.b, self.fc + dry, self.drag, load), x[1], 0.0]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        volts, way = self._drive(x, u)
        r = self._ohms(self.r, x[3])
        i = 0.0 if self.burnt else coil(x[0], volts, self.ke * x[1], r, self.l, way, h / 2)
        x = rk4(self.derivatives, t, [i, *x[1:]], h, u)
        volts, way = self._drive(x, u)
        i = 0.0 if self.burnt else coil(i, volts, self.ke * x[1], r, self.l, way, h / 2)
        return [i, x[1], x[2], self._warm(x[3], r * i * i, h)]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        speed = x[1] / self.n
        return {"angle": x[2] / self.n, "speed": speed, "rpm": speed * 60 / TAU, "current": x[0], "torque": self.ke * x[0] * self.n * self.eff,
                "force": self.mr * x[1] * x[1], "power": (self._ohms(self.r, x[3]) * x[0] + self.ke * x[1]) * x[0], "temperature": x[3], "burnt": float(self.burnt)}


class ContinuousServo(BrushedMotor):
    """A hobby servo that turns without end: the pulse sets the speed, ``centre`` s stops it, ``span`` s more or less is full speed. The electronics
    are never exact: ``offset`` s of centre error make it creep, until the ``trim`` of the program (or its screw) takes it away. It knows no angle."""

    inputs = ("pulse", "supply", "load", "brake")

    def __init__(self, centre: float = 1.5e-3, span: float = 4e-4, offset: float = 4e-5, trim: float = 0.0, dead: float = 5e-6, resistance: float = 10.0,
                 inductance: float = 1e-3, ke: float = 0.0021, inertia: float = 6e-8, friction: float = 6e-8, coulomb: float = 5e-5,
                 gear_ratio: float = 185.0, efficiency: float = 0.63, thermal_resistance: float = 40.0, heat_capacity: float = 5.0,
                 hottest: float = 120.0, room: float = 25.0) -> None:
        super().__init__(resistance, inductance, ke, inertia, friction, coulomb, 0.0, gear_ratio, efficiency, 0.0, thermal_resistance, heat_capacity, hottest, room)
        if span <= 0:
            raise ValueError("span must be above 0")
        self.centre, self.span, self.dead = centre + offset - trim, span, dead

    def _drive(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        pulse, supply = u.get("pulse", 0.0), u.get("supply", 5.0)
        if not 4e-4 <= pulse <= 2.7e-3 or self.burnt:
            return 0.0, 0.0
        off = pulse - self.centre
        return (0.0 if abs(off) < self.dead else clip(off / self.span, -1.0, 1.0)) * supply, 2.0

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        return {**super().output(t, x, u), "current": _drawn(self._drive(x, u)[0], x[0], u.get("supply", 5.0))}


class LinearActuator(BrushedMotor):
    """A brushed motor with gears and a lead screw that pushes a rod: ``stroke`` m, ``travel`` m for each turn of the motor. Switches at both
    ends open the circuit and a diode lets it run back, so it stops by itself; its driver sees only that no current flows. ``force`` N
    pushes against the rod. A screw below 50 % ``efficiency`` holds the load without current."""

    inputs = ("voltage", "conducts", "force")
    outputs = ("position", "speed", "current", "pushes", "at_start", "at_end", "power", "temperature", "burnt")

    def __init__(self, stroke: float = 0.1, travel: float = 1.6e-4, start: float = 0.0, resistance: float = 2.4, inductance: float = 2e-3, ke: float = 0.0285,
                 inertia: float = 2e-6, friction: float = 2e-6, coulomb: float = 0.018, efficiency: float = 0.35, thermal_resistance: float = 12.0,
                 heat_capacity: float = 60.0, hottest: float = 130.0, room: float = 25.0) -> None:
        super().__init__(resistance, inductance, ke, inertia, friction, coulomb, 0.0, 1.0, efficiency, 0.0, thermal_resistance, heat_capacity, hottest, room)
        if min(stroke, travel) <= 0:
            raise ValueError("stroke and travel must be above 0")
        self.stroke, self.k, self.start = stroke, travel / TAU, clip(start, 0.0, stroke)

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, self.start / self.k, self.room]

    def _load(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        torque = u.get("force", 0.0) * self.k
        return torque, abs(torque) * (1 / self.eff - 1)

    def _drive(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        volts, way = super()._drive(x, u)
        at = x[2] * self.k
        if (at <= 0.0 and volts < 0) or (at >= self.stroke and volts > 0):
            return 0.0, 0.0
        return volts, way

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        out = super().output(t, x, u)
        at = x[2] * self.k
        return {"position": at, "speed": x[1] * self.k, "current": x[0], "pushes": self.ke * x[0] / self.k * self.eff, "at_start": float(at <= 0.0), "at_end": float(at >= self.stroke),
                "power": out["power"], "temperature": x[3], "burnt": float(self.burnt)}


class StepperMotor(_Winding):
    """A two-phase stepper: ``steps_per_turn`` full steps, ``holding`` N·m with both phases at ``rated_current`` A. The driver gives it the two
    currents ``a`` and ``b`` that it should have; its coils follow as fast as ``motor_supply`` V, their inductance and their back-EMF allow: at
    speed they do not, and the torque goes. Asked for more than it has, the rotor falls out of step and nobody is told: ``lost`` counts the full
    steps between what was asked and where it is. ``gear_ratio`` for one with a gearbox."""

    inputs = ("a", "b", "motor_supply", "load", "brake")
    outputs = ("angle", "speed", "rpm", "torque", "ia", "ib", "lost", "power", "temperature", "burnt")
    states = ("ia", "ib", "speed", "angle", "temperature")

    def __init__(self, steps_per_turn: float = 200, resistance: float = 1.5, inductance: float = 2.8e-3, holding: float = 0.4, rated_current: float = 1.7,
                 detent: float = 0.015, inertia: float = 5.4e-6, load_inertia: float = 0.0, friction: float = 6e-4, coulomb: float = 0.004, gear_ratio: float = 1.0,
                 efficiency: float = 1.0, supply: float = 12.0, thermal_resistance: float = 14.0, heat_capacity: float = 110.0, hottest: float = 130.0, room: float = 25.0) -> None:
        if min(steps_per_turn, resistance, inductance, holding, rated_current, inertia, gear_ratio) <= 0 or not 0 < efficiency <= 1:
            raise ValueError("steps, resistance, inductance, holding torque, rated current, inertia and gear ratio must be above 0, efficiency 0..1")
        self.p, self.r, self.l, self.km = steps_per_turn / 4, resistance, inductance, holding / (math.sqrt(2) * rated_current)
        self.detent, self.j, self.b, self.fc = detent, inertia + load_inertia / gear_ratio ** 2, friction, coulomb
        self.n, self.eff, self.v = gear_ratio, efficiency, supply
        self.asked, self.last = 0.0, None
        self._thermal(thermal_resistance, heat_capacity, hottest, room)

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0, self.room]

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        a, b = u.get("a", 0.0), u.get("b", 0.0)
        if math.hypot(a, b) < 1e-3:
            self.last = None                              # without current nothing is asked of it
            return
        phase = math.atan2(b, a)
        if self.last is not None:
            self.asked += (phase - self.last + math.pi) % TAU - math.pi
        self.last = phase

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        el = self.p * x[3]
        torque = self.km * (x[1] * math.cos(el) - x[0] * math.sin(el)) - self.detent * math.sin(4 * el)
        return [0.0, 0.0, shaft_acceleration(torque, x[2], self.j, self.b, self.fc + abs(u.get("brake", 0.0)) / (self.n * self.eff), 0.0,
                                                     u.get("load", 0.0) / (self.n * self.eff)), x[2], 0.0]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        supply, r, el, w = max(u.get("motor_supply", self.v), 0.0), self._ohms(self.r, x[4]), self.p * x[3], x[2]
        currents, decay = [], math.exp(-h * r / self.l)
        for i, wish, emf in ((x[0], u.get("a", 0.0), -self.km * w * math.sin(el)), (x[1], u.get("b", 0.0), self.km * w * math.cos(el))):
            if self.burnt:
                currents.append(0.0)
                continue
            volts = clip((wish - i * decay) / (1 - decay) * r + emf, -supply, supply)      # the chopper gives what brings the current there, if it can
            currents.append((volts - emf) / r * (1 - decay) + i * decay)
        x = rk4(self.derivatives, t, [*currents, *x[2:]], h, u)
        return [*currents, x[2], x[3], self._warm(x[4], r * (currents[0] ** 2 + currents[1] ** 2), h)]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        el, speed = self.p * x[3], x[2] / self.n
        torque = self.km * (x[1] * math.cos(el) - x[0] * math.sin(el))
        r = self._ohms(self.r, x[4])
        return {"angle": x[3] / self.n, "speed": speed, "rpm": speed * 60 / TAU, "torque": torque * self.n * self.eff, "ia": x[0], "ib": x[1],
                "lost": 4.0 * round((self.asked - el) / TAU), "power": r * (x[0] ** 2 + x[1] ** 2) + torque * x[2], "temperature": x[4], "burnt": float(self.burnt)}


class Solenoid(_Winding):
    """A push-pull solenoid: a coil that pulls a plunger over ``stroke`` m against a spring. Its force is ½·k·i²/(gap + ``rest_gap``)²: weak at the
    start, strong when it is in, so far less current holds than pulls. ``force`` N at ``force_gap`` m from its end with ``rated_voltage`` on the
    cold coil. It has no idea when to stop taking current, and small ones are made for seconds: held on it burns."""

    inputs = ("voltage", "conducts", "load")
    outputs = ("position", "speed", "current", "force", "power", "temperature", "burnt")
    states = ("current", "position", "speed", "temperature")

    def __init__(self, rated_voltage: float = 12.0, resistance: float = 13.0, force: float = 5.0, force_gap: float = 1e-3, rest_gap: float = 2.5e-3, stroke: float = 10e-3,
                 leak: float = 5e-3, spring: float = 20.0, preload: float = 0.1, mass: float = 0.012, damping: float = 0.8, thermal_resistance: float = 22.0,
                 heat_capacity: float = 18.0, hottest: float = 130.0, room: float = 25.0) -> None:
        if min(rated_voltage, resistance, force, rest_gap, stroke, mass) <= 0:
            raise ValueError("voltage, resistance, force, rest gap, stroke and mass must be above 0")
        self.r, self.k = resistance, 2 * force * (force_gap + rest_gap) ** 2 / (rated_voltage / resistance) ** 2
        self.g0, self.s, self.leak, self.spring, self.pre, self.m, self.d = rest_gap, stroke, leak, spring, preload, mass, damping
        self._thermal(thermal_resistance, heat_capacity, hottest, room)

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, self.room]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0]

    def _force(self, i: float, at: float) -> float:
        return 0.5 * self.k * i * i / (self.s - at + self.g0) ** 2

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        i, at, v, hot = x
        r, gap = self._ohms(self.r, hot), self.s - at + self.g0
        emf = i * self.k / gap ** 2 * v                                   # what the moving plunger takes: the dip in the current
        i = 0.0 if self.burnt else coil(i, u.get("voltage", 0.0), emf, r, self.leak + self.k / gap, u.get("conducts", 2.0), h)
        push = self._force(i, at) - self.pre - self.spring * at - u.get("load", 0.0) - self.d * v
        v += h * push / self.m
        at += h * v
        if at <= 0.0 or at >= self.s:
            at, v = clip(at, 0.0, self.s), 0.0 if abs(v) < 0.05 else -0.2 * v
        return [i, at, v, self._warm(hot, r * i * i, h)]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        r = self._ohms(self.r, x[3])
        return {"position": x[1], "speed": x[2], "current": x[0], "force": self._force(x[0], x[1]), "power": r * x[0] ** 2 + self._force(x[0], x[1]) * x[2],
                "temperature": x[3], "burnt": float(self.burnt)}


class Pump(BrushedMotor):
    """A small centrifugal pump with a brushed motor. Its head falls from ``most_head`` m without flow to 0 at ``most_flow`` L/min, both at ``rated_rpm``; it
    lifts the water by ``lift`` m through a hose that takes ``hose`` m at 1 L/min squared. The water also cools it: with the ``level`` below ``inlet`` m
    it runs dry, faster and with less current, and its seal gets hot. Past ``seal_limit`` degC it is stuck for good."""

    inputs = ("voltage", "conducts", "level", "lift")
    outputs = ("flow", "pumped", "head", "angle", "rpm", "current", "dry", "seal_temperature", "failed", "power", "temperature", "burnt")
    states = (*BrushedMotor.states, "seal", "pumped")

    def __init__(self, most_head: float = 3.0, most_flow: float = 4.0, rated_rpm: float = 3000.0, lift: float = 1.0, hose: float = 0.02, inlet: float = 0.02,
                 resistance: float = 6.0, inductance: float = 4e-3, ke: float = 0.0315, inertia: float = 4e-6, friction: float = 2e-6, coulomb: float = 1.5e-3,
                 hydraulic_efficiency: float = 0.28, seal_limit: float = 90.0, seal_heat: float = 8.0, thermal_resistance: float = 15.0, heat_capacity: float = 40.0,
                 hottest: float = 130.0, room: float = 25.0) -> None:
        super().__init__(resistance, inductance, ke, inertia, friction, coulomb, 0.0, 1.0, 1.0, 0.0, thermal_resistance, heat_capacity, hottest, room)
        if min(most_head, most_flow, rated_rpm, hydraulic_efficiency, seal_heat) <= 0:
            raise ValueError("head, flow, rpm, efficiency and seal heat must be above 0")
        self.h0, self.q0, self.w0, self.lift, self.hose, self.inlet = most_head, most_flow, rated_rpm * TAU / 60, lift, hose, inlet
        self.eta, self.limit, self.cs, self.failed = hydraulic_efficiency, seal_limit, seal_heat, False
        # the torque of an impeller in water grows with the speed squared; half of it is there without flow
        self.torque0 = 1000 * 9.81 * most_flow / 6e4 * most_head * 0.385 / hydraulic_efficiency / self.w0

    def initial_state(self) -> list[float]:
        return [*super().initial_state(), self.room, 0.0]

    def _wet(self, u: Mapping[str, float]) -> bool:
        return u.get("level", 1.0) > self.inlet

    def _flow(self, w: float, u: Mapping[str, float]) -> float:
        if w <= 0 or not self._wet(u) or self.failed:
            return 0.0
        s = w / self.w0
        spare = self.h0 * s * s - u.get("lift", self.lift)
        return math.sqrt(spare / (self.h0 / self.q0 ** 2 + self.hose)) if spare > 0 else 0.0

    def _load(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        if self.failed:
            return 0.0, 1.0                                               # more dry friction than the motor has torque
        if not self._wet(u):
            return 0.0, 0.0
        s = x[1] / self.w0
        return self.torque0 * s * abs(s) * (0.5 + 0.5 * self._flow(x[1], u) / self.q0 / 0.577), 0.0

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [*super().derivatives(t, x, u), 0.0, 0.0]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        new = super().integrate(t, [*x], h, u)
        rubs, away = 0.02 * abs(new[1]), 5.0 if self._wet(u) else 0.03    # W of the seal, W/K into the water or the air
        seal = x[4] + h / self.cs * (rubs - away * (x[4] - self.room))
        self.failed = self.failed or seal > self.limit
        return [*new[:4], seal, x[5] + self._flow(new[1], u) * h / 60]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        out, flow = super().output(t, x, u), self._flow(x[1], u)
        return {"flow": flow, "pumped": x[5], "head": u.get("lift", self.lift) + self.hose * flow * flow if flow else 0.0, "angle": out["angle"], "rpm": out["rpm"], "current": x[0],
                "dry": float(not self._wet(u) and x[1] > 1.0), "seal_temperature": x[4], "failed": float(self.failed), "power": out["power"], "temperature": x[3],
                "burnt": float(self.burnt)}


class SolenoidValve(_Winding):
    """A valve that a coil opens, closed without current. ``kind`` = ``pilot`` (washing machines, garden watering): the coil only opens a small hole and
    the water itself lifts the membrane, so it needs ``least`` bar across it and stays shut in a tank that stands on the table; from the wrong
    side the water lifts the membrane by itself. ``kind`` = ``direct``: the coil lifts the seal, from 0 up to ``most`` bar. ``flow_factor`` is
    the Kv, m³/h at 1 bar."""

    inputs = ("voltage", "conducts", "pressure", "back_pressure")
    outputs = ("flow", "passed", "opening", "current", "power", "temperature", "burnt")
    states = ("current", "opening", "temperature", "passed")

    def __init__(self, kind: str = "pilot", rated_voltage: float = 12.0, resistance: float = 37.5, inductance: float = 0.15, pulls_at: float = 0.7, drops_at: float = 0.3,
                 least: float = 0.2, most: float = 8.0, flow_factor: float = 0.8, move_time: float = 0.03, thermal_resistance: float = 14.0, heat_capacity: float = 60.0,
                 hottest: float = 130.0, room: float = 25.0) -> None:
        if kind not in ("pilot", "direct") or min(rated_voltage, resistance, inductance, flow_factor, move_time) <= 0:
            raise ValueError("kind is pilot or direct; voltage, resistance, inductance, flow factor and move time above 0")
        self.kind, self.r, self.l, self.rated = kind, resistance, inductance, rated_voltage / resistance
        self.pull, self.drop, self.least, self.most, self.kv, self.tau, self.lifted = pulls_at, drops_at, least, most, flow_factor, move_time, False
        self._thermal(thermal_resistance, heat_capacity, hottest, room)

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, self.room, 0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0]

    def _flow(self, opening: float, u: Mapping[str, float]) -> float:
        across = u.get("pressure", 2.0) - u.get("back_pressure", 0.0)
        return math.copysign(self.kv * math.sqrt(abs(across)), across) * opening * 1000 / 60

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        r = self._ohms(self.r, x[2])
        i = 0.0 if self.burnt else coil(x[0], u.get("voltage", 0.0), 0.0, r, self.l, u.get("conducts", 2.0), h)
        self.lifted = abs(i) > (self.drop if self.lifted else self.pull) * self.rated
        across = u.get("pressure", 2.0) - u.get("back_pressure", 0.0)
        if self.kind == "direct":
            wish = 1.0 if self.lifted and (across <= self.most or x[1] > 0.5) else 0.0
        elif across < 0:
            wish = min(-across / self.least, 1.0)
        else:
            wish = clip(across / self.least - 0.5, 0.0, 1.0) if self.lifted and across >= self.least * 0.75 else 0.0
        opening = wish + (x[1] - wish) * math.exp(-h / self.tau)
        return [i, opening, self._warm(x[2], r * i * i, h), x[3] + self._flow(opening, u) * h / 60]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        return {"flow": self._flow(x[1], u), "passed": x[3], "opening": x[1], "current": x[0], "power": self._ohms(self.r, x[2]) * x[0] ** 2, "temperature": x[2],
                "burnt": float(self.burnt)}


class SinglePhaseMotor(_Winding):
    """A single-phase induction motor with a run capacitor, on ``voltage`` V rms (0: off) of ``frequency`` Hz. One winding alone only makes the field swing, not
    turn; the second one, at right angles and behind the ``capacitance``, turns it; a second, larger capacitor (``start_capacitance``, 0 for none) helps until a switch on the
    shaft opens it at three quarters of the speed. With dead capacitors (a tenth of their value) it hums, takes its
    starting current and burns, unless a hand turns it (``push`` N·m). Starting takes several times the running ``current``, A rms."""

    inputs = ("voltage", "load", "brake", "push")
    outputs = ("angle", "speed", "rpm", "torque", "current", "capacitor_voltage", "power", "temperature", "burnt")
    states = ("psi_main", "psi_aux", "psi_ra", "psi_rb", "speed", "angle", "phase", "capacitor", "current2", "watts", "temperature")

    def __init__(self, frequency: float = 50.0, pole_pairs: float = 2, main_resistance: float = 5.0, aux_resistance: float = 9.0, rotor_resistance: float = 5.0,
                 leakage: float = 0.02, magnetizing: float = 0.33, capacitance: float = 25e-6, start_capacitance: float = 1.2e-4, inertia: float = 0.002, friction: float = 5e-4, coulomb: float = 0.05,
                 drag: float = 0.0, thermal_resistance: float = 0.5, heat_capacity: float = 900.0, hottest: float = 150.0, room: float = 25.0) -> None:
        if min(frequency, pole_pairs, main_resistance, aux_resistance, rotor_resistance, leakage, magnetizing, capacitance, inertia) <= 0:
            raise ValueError("the motor's values must be above 0")
        self.w, self.p, self.r1, self.r2, self.rr, self.lm = TAU * frequency, int(pole_pairs), main_resistance, aux_resistance, rotor_resistance, magnetizing
        self.ls = leakage + magnetizing
        self.start, self.starting = max(start_capacitance, 0.0), True
        self.det, self.c, self.j, self.b, self.fc, self.drag = self.ls ** 2 - magnetizing ** 2, capacitance, inertia, friction, coulomb, drag
        self._thermal(thermal_resistance, heat_capacity, hottest, room)

    def initial_state(self) -> list[float]:
        return [0.0] * 10 + [self.room]

    def _currents(self, x: Sequence[float]) -> tuple[float, float, float, float]:
        ls, lm, d = self.ls, self.lm, self.det
        return (ls * x[0] - lm * x[2]) / d, (ls * x[1] - lm * x[3]) / d, (ls * x[2] - lm * x[0]) / d, (ls * x[3] - lm * x[1]) / d

    def _volts(self, x: Sequence[float], u: Mapping[str, float]) -> float:
        return 0.0 if self.burnt else math.sqrt(2) * u.get("voltage", 0.0) * math.sin(x[6])

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        i1, i2, ra, rb = self._currents(x)
        v, wr, hot = self._volts(x, u), self.p * x[4], 1 + COPPER * (x[10] - 25)
        if u.get("voltage", 0.0) < 1.0 or self.burnt:                    # the contact is open: the windings carry nothing in from outside
            r1, r2 = 200.0, 200.0
        else:
            r1, r2 = self.r1 * hot, self.r2 * hot
        torque = self.p * (x[0] * i2 - x[1] * i1)
        losses = self.r1 * hot * i1 * i1 + self.r2 * hot * i2 * i2 if r1 < 200 else 0.0
        total = i1 - i2 if r1 < 200 else 0.0
        farads = self.c + (self.start if self.starting else 0.0)
        return [v - r1 * i1, -v - x[7] - r2 * i2, -self.rr * ra - wr * x[3], -self.rr * rb + wr * x[2],
                shaft_acceleration(torque, x[4], self.j, self.b, self.fc + abs(u.get("brake", 0.0)), self.drag, u.get("load", 0.0) - u.get("push", 0.0)), x[4], self.w, i2 / farads,
                (total * total - x[8]) / 0.02, (v * total - x[9]) / 0.02, (losses - (x[10] - self.room) / self.rth) / self.cth]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        fast = abs(x[4]) * self.p / self.w
        self.starting = fast < (0.75 if self.starting else 0.5)
        x = rk4(self.derivatives, t, x, h, u)
        self.burnt = self.burnt or x[10] > self.hot
        return x

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        i1, i2, _, _ = self._currents(x)
        return {"angle": x[5], "speed": x[4], "rpm": x[4] * 60 / TAU, "torque": self.p * (x[0] * i2 - x[1] * i1), "current": math.sqrt(max(x[8], 0.0)),
                "capacitor_voltage": x[7], "power": max(x[9], 0.0), "temperature": x[10], "burnt": float(self.burnt)}


# -- servos on one serial wire: Feetech's STS series ------------------------------------------------------------------------
ENABLE, GOAL, SPEED, PRESENT = 40, 42, 46, 56
_PING, _READ, _WRITE = 1, 2, 3


def _packet(ident: int, body: Sequence[int]) -> bytes:
    data = bytes([ident & 0xFF, len(body) + 1, *(b & 0xFF for b in body)])
    return b"\xff\xff" + data + bytes([~sum(data) & 0xFF])


def _packets(data: bytes) -> list[tuple[int, bytes]]:
    """The whole packets with a right check sum: (identity, body)."""
    out, k = [], 0
    while k + 6 <= len(data):
        n = data[k + 3]
        if data[k:k + 2] == b"\xff\xff" and n >= 2 and k + 4 + n <= len(data) and ~sum(data[k + 2:k + 3 + n]) & 0xFF == data[k + 3 + n]:
            out.append((data[k + 2], data[k + 4:k + 3 + n]))
            k += 4 + n
        else:
            k += 1
    return out


class BusServo(BrushedMotor):
    """A serial bus servo (Feetech STS3215): a geared motor with a magnetic encoder of 4096 counts a turn and its own controller, on one wire with
    many others. It answers to its ``unit`` number: goal position (register 42), speed (46), torque on and off (40), and it tells where it is, how
    fast, how loaded, its voltage and its temperature (56 … 63). All leave the factory as number 1: two of the same number answer at once, and nobody
    understands them. Above ``protects`` degC it lets go."""

    inputs = ("supply", "load", "brake")
    outputs = ("angle", "angle_deg", "goal", "speed", "current", "torque", "power", "temperature", "holds", "burnt")
    event_inputs = ("rx",)
    event_outputs = ("tx",)

    def __init__(self, unit: int = 1, start: float = 0.0, stiffness: float = 60.0, protects: float = 70.0, resistance: float = 4.44, inductance: float = 5e-4,
                 ke: float = 0.0069, inertia: float = 1.2e-7, friction: float = 1e-8, coulomb: float = 5e-4, gear_ratio: float = 345.0, efficiency: float = 0.49,
                 thermal_resistance: float = 14.0, heat_capacity: float = 25.0, hottest: float = 130.0, room: float = 25.0, baud: float = 1e6, name: str = "") -> None:
        super().__init__(resistance, inductance, ke, inertia, friction, coulomb, 0.0, gear_ratio, efficiency, 0.0, thermal_resistance, heat_capacity, hottest, room)
        self.unit, self.k, self.baud, self.cool = int(unit), stiffness, float(baud), protects
        self.name = name or f"servo{id(self)}"
        self.start = math.radians(start)
        self.regs = bytearray(80)
        self.regs[5], self.regs[ENABLE] = self.unit, 1
        self._put(GOAL, round(2048 + start / 360 * 4096))
        self.now: tuple[float, float, float, float, float] = (self.start, 0.0, 0.0, 0.0, room)
        self._out: list[tuple[float, str, Any]] = []

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, self.start * self.n, self.room]

    def _put(self, address: int, value: int) -> None:
        self.regs[address:address + 2] = (value & 0xFFFF).to_bytes(2, "little")

    def _goal(self) -> float:
        return (int.from_bytes(self.regs[GOAL:GOAL + 2], "little") - 2048) / 4096 * TAU

    def _drive(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        supply = u.get("supply", 12.0)
        if self.burnt or not self.regs[ENABLE] & 1 or x[3] > self.cool or supply < 4.0:
            return 0.0, 0.0
        steps = int.from_bytes(self.regs[SPEED:SPEED + 2], "little") & 0x7FFF
        fast = steps / 4096 * TAU if steps else 1e3
        speed = clip(25.0 * (self._goal() - x[2] / self.n), -fast, fast)       # the speed that brings it there; the motor gets what that takes
        return clip(self.ke * self.n * speed + self.k / 25.0 * (speed - x[1] / self.n), -supply, supply), 2.0

    def receive(self, t: float, port: str, payload: Any) -> None:
        if not isinstance(payload, Mapping) or payload.get("proto") != "uart" or payload.get("src") == self.name or payload.get("answer"):
            return
        data = bytes.fromhex(str(payload.get("data", "")))
        for ident, body in _packets(data):
            if ident not in (self.unit, 0xFE) or not body:
                continue
            answer = None
            if body[0] == _PING:
                answer = [0]
            elif body[0] == _READ and len(body) == 3:
                self._measure()
                answer = [0, *self.regs[body[1]:body[1] + body[2]]] if body[1] + body[2] <= len(self.regs) else [0x20]
            elif body[0] == _WRITE and len(body) >= 3 and body[1] + len(body) - 2 <= PRESENT:
                self.regs[body[1]:body[1] + len(body) - 2] = body[2:]
                answer = [0]
            if answer is not None and ident != 0xFE:
                self._out.append((t + (len(data) + 2) * char_time(self.baud), "tx",
                                  {"proto": "uart", "data": _packet(self.unit, answer).hex(), "baud": self.baud, "format": "8N1", "src": self.name, "answer": True}))

    def _measure(self) -> None:
        angle, speed, share, supply, hot = self.now
        self._put(PRESENT, round(2048 + angle / TAU * 4096))
        self._put(PRESENT + 2, min(round(abs(speed) / TAU * 4096), 0x7FFF) | (0x8000 if speed < 0 else 0))
        self._put(PRESENT + 4, min(round(abs(share) * 1000), 1000) | (0x400 if share < 0 else 0))
        self.regs[62], self.regs[63] = int(clip(supply * 10, 0, 255)), int(clip(hot, 0, 255))

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        out, supply = super().output(t, x, u), u.get("supply", 12.0)
        volts, way = self._drive(x, u)
        self.now = (out["angle"], out["speed"], volts / supply if supply > 1 else 0.0, supply, x[3])
        return {"angle": out["angle"], "angle_deg": math.degrees(out["angle"]), "goal": math.degrees(self._goal()), "speed": out["speed"], "current": _drawn(volts, x[0], supply),
                "torque": out["torque"], "power": out["power"], "temperature": x[3], "holds": float(way > 0), "burnt": out["burnt"]}

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self._out = self._out, []
        return out


class BusServoMaster:
    """What a program does with the wire of the bus servos: it sends the servos 1 … ``count`` their ``goal1`` … (deg) and reads back position, load,
    voltage and temperature, one servo after the other. An answer that does not come, or two at once, counts in ``silent`` and ``garbled``."""

    inputs = ("goal1", "goal2", "goal3", "goal4", "speed")
    outputs = ("position1", "position2", "position3", "position4", "load", "voltage", "temperature", "good", "silent", "garbled")
    states = ()
    event_inputs = ("rx",)
    event_outputs = ("tx",)

    def __init__(self, count: float = 3, period: float = 0.01, baud: float = 1e6, name: str = "esp32") -> None:
        if not 1 <= count <= 4 or period <= 0:
            raise ValueError("count is 1 to 4, period above 0")
        self.n, self.period, self.baud, self.name = int(count), float(period), float(baud), name
        self.next, self.turn, self.asked = 0.02, 0, None
        self.answers: list[bytes] = []
        self.seen = {k: 0.0 for k in self.outputs}
        self._out: list[tuple[float, str, Any]] = []

    @classmethod
    def port_names(cls, parameters: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        n = int(clip(float(parameters.get("count") or 3), 1, 4))
        far = {f"{k}{i}" for k in ("goal", "position") for i in range(n + 1, 5)}
        return tuple(p for p in cls.inputs if p not in far), tuple(p for p in cls.outputs if p not in far)

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return []

    def receive(self, t: float, port: str, payload: Any) -> None:
        if isinstance(payload, Mapping) and payload.get("proto") == "uart" and payload.get("src") != self.name and self.asked is not None:
            self.answers.append(bytes.fromhex(str(payload.get("data", ""))))

    def _close(self) -> None:
        if self.asked is None:
            return
        ident, reads = self.asked
        if not self.answers:
            self.seen["silent"] += 1
        elif len(self.answers) > 1:                                       # they pull the one wire at the same time
            self.seen["garbled"] += 1
        else:
            self.seen["good"] += 1
            body = next((b for i, b in _packets(self.answers[0]) if i == ident), b"")
            if reads and len(body) == 9:
                self.seen[f"position{ident}"] = (int.from_bytes(body[1:3], "little") - 2048) / 4096 * 360
                share = int.from_bytes(body[5:7], "little")
                self.seen["load"] = (share & 0x3FF) / 10 * (-1 if share & 0x400 else 1)
                self.seen["voltage"], self.seen["temperature"] = body[7] / 10, float(body[8])
        self.asked, self.answers = None, []

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        while self.next <= t1:
            self._close()
            ident, reads = self.turn // 2 % self.n + 1, self.turn % 2 == 1
            if reads:
                body = [_READ, PRESENT, 8]
            else:
                goal = int(clip(round(2048 + u.get(f"goal{ident}", 0.0) / 360 * 4096), 0, 4095))
                speed = int(clip(u.get("speed", 0.0) / 360 * 4096, 0, 0x7FFF))
                body = [_WRITE, GOAL, goal & 255, goal >> 8, 0, 0, speed & 255, speed >> 8]
            self._out.append((self.next, "tx", {"proto": "uart", "data": _packet(ident, body).hex(), "baud": self.baud, "format": "8N1", "src": self.name}))
            self.asked = (ident, reads)
            self.turn, self.next = self.turn + 1, self.next + self.period

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        return dict(self.seen)

    pop_events = BusServo.pop_events


_SHAFT = {"load": "N*m", "brake": "N*m", "angle": "rad", "speed": "rad/s", "rpm": "rpm", "torque": "N*m", "current": "A", "power": "W", "temperature": "degC"}
UNITS: dict[str, dict[str, str]] = {
    "BrushedMotor": {**_SHAFT, "voltage": "V", "force": "N"},
    "ContinuousServo": {**_SHAFT, "pulse": "s", "supply": "V", "force": "N"},
    "LinearActuator": {"voltage": "V", "force": "N", "position": "m", "speed": "m/s", "current": "A", "pushes": "N", "power": "W", "temperature": "degC"},
    "StepperMotor": {**{k: v for k, v in _SHAFT.items() if k != "current"}, "a": "A", "b": "A", "ia": "A", "ib": "A", "motor_supply": "V"},
    "Solenoid": {"voltage": "V", "load": "N", "position": "m", "speed": "m/s", "current": "A", "force": "N", "power": "W", "temperature": "degC"},
    "Pump": {"voltage": "V", "angle": "rad", "level": "m", "lift": "m", "flow": "L/min", "pumped": "L", "head": "m", "rpm": "rpm", "current": "A", "seal_temperature": "degC", "power": "W",
             "temperature": "degC"},
    "SolenoidValve": {"voltage": "V", "pressure": "bar", "back_pressure": "bar", "flow": "L/min", "passed": "L", "current": "A", "power": "W", "temperature": "degC"},
    "SinglePhaseMotor": {**_SHAFT, "voltage": "V", "push": "N*m", "capacitor_voltage": "V"},
    "BusServo": {**{k: v for k, v in _SHAFT.items() if k != "rpm"}, "supply": "V", "angle_deg": "deg", "goal": "deg"},
    "BusServoMaster": {**{f"{k}{i}": "deg" for k in ("goal", "position") for i in range(1, 5)}, "speed": "deg/s", "load": "%", "voltage": "V", "temperature": "degC"},
}
