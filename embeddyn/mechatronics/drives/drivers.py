"""What stands between a pin of a microcontroller and a motor: MOSFET, H-bridge, stepper driver, speed controller, field-oriented
driver, relay, contactor, overload relay, frequency converter, servo drive.

Between a driver and a brushed motor, solenoid, pump or valve run two wires of the schematic: ``voltage``, the mean over a PWM
cycle, and ``conducts``: 2, current can flow both ways; 1, only forwards (a single MOSFET with its diode); 0, the driver is open and what
current is left dies in the diode. The motor's ``current`` comes back to the driver, for its drop, its heat and its limits.
"""
from __future__ import annotations

import math
import struct
from typing import Any, Mapping, Sequence

from ..comms.serial import char_time, crc16, rtu
from ..motors import TAU
from .supplies import clip


class _Heat:
    """A chip that its losses heat: junction temperature over one thermal resistance and capacity."""

    def warm(self, now: float, losses: float, h: float) -> float:
        steady = self.room + losses * self.rth            # type: ignore[attr-defined]
        return steady + (now - steady) * math.exp(-h / (self.rth * self.cth))      # type: ignore[attr-defined]


class LowSideSwitch(_Heat):
    """One MOSFET between the load and ground: one direction, ``duty`` 0..1.

    Whether it is really on depends on its gate: at ``gate`` V (3.3 from an ESP32) above its ``threshold`` it has ``on_resistance``
    (given at ``rated_gate`` V) times (rated_gate − threshold)/(gate − threshold), and carries no more than ``transconductance``/2 · (gate −
    threshold)² A: past that it only gets hot. ``diode`` = 1: a flyback diode carries the coil's current when it switches off. Without one the
    coil's energy goes into the MOSFET at its ``breakdown`` voltage, every cycle of the PWM ``frequency``. Above ``hottest`` degC it fails,
    and MOSFETs fail closed: the motor runs and nothing stops it. ``pull_down`` = 0: while the ``pin`` input is 0 (the board starts) the gate
    floats and the load twitches.
    """

    inputs = ("duty", "supply", "current", "pin")
    outputs = ("voltage", "conducts", "supply_current", "losses", "temperature", "peak_voltage", "failed")
    states = ("temperature", "cut")

    def __init__(self, gate: float = 3.3, threshold: float = 1.5, on_resistance: float = 0.022, rated_gate: float = 10.0,
                 transconductance: float = 20.0, breakdown: float = 55.0, diode: float = 1, diode_drop: float = 0.7, inductance: float = 5e-4,
                 frequency: float = 20e3, switching_time: float = 1e-7, pull_down: float = 1, thermal_resistance: float = 62.0,
                 heat_capacity: float = 0.8, hottest: float = 175.0, room: float = 25.0) -> None:
        if min(on_resistance, transconductance, breakdown, inductance, frequency, thermal_resistance, heat_capacity) <= 0:
            raise ValueError("on resistance, transconductance, breakdown, inductance, frequency and the thermal values must be above 0")
        over = gate - threshold
        self.r = on_resistance * max(rated_gate - threshold, 0.1) / over if over > 0 else math.inf
        self.most = 0.5 * transconductance * over * over if over > 0 else 0.0
        self.vbr, self.diode, self.vf, self.l, self.f, self.tsw, self.pulled = breakdown, diode > 0.5, diode_drop, inductance, frequency, switching_time, pull_down > 0.5
        self.rth, self.cth, self.hot, self.room, self.failed, self.on = thermal_resistance, heat_capacity, hottest, room, False, False

    def initial_state(self) -> list[float]:
        return [self.room, 0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0, 0.0]

    def _duty(self, t: float, u: Mapping[str, float]) -> float:
        if self.failed:
            return 1.0
        if u.get("pin", 1.0) <= 0.5:
            return 0.0 if self.pulled else 0.5 + 0.5 * math.sin(TAU * 7.0 * t)       # it picks up whatever is around
        return clip(u.get("duty", 0.0), 0.0, 1.0)

    def _drop(self, x: Sequence[float], supply: float, i: float) -> float:
        return clip((0.01 if self.failed else self.r) * i, 0.0, supply) if math.isfinite(self.r) or self.failed else supply

    def _losses(self, x: Sequence[float], d: float, supply: float, i: float) -> float:
        if i <= 0 or d <= 0:
            return 0.0
        across = min(self._drop(x, supply, i) + x[1], supply)
        lost = d * across * i
        if d < 1 and not self.failed:
            lost += 0.5 * supply * i * self.tsw * self.f
            if not self.diode:                            # the coil's energy, and what the supply adds while it empties
                lost += 0.5 * self.l * i * i * self.f * self.vbr / max(self.vbr - supply, 1.0)
        return lost

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        d, supply, i = self._duty(t, u), max(u.get("supply", 12.0), 0.0), max(u.get("current", 0.0), 0.0)
        # past what the gate allows the MOSFET takes up voltage until the current is down to it (an integral regulator)
        cut = clip(x[1] + 500.0 * h * (i - self.most), 0.0, supply) if d > 0 and not self.failed else 0.0
        hot = self.warm(x[0], self._losses(x, d, supply, i), h)
        if self.on and d <= 0 and not self.diode and i > 0:                          # a single switching-off
            hot += 0.5 * self.l * i * i / self.cth * 20                              # the junction itself has a twentieth of the case's heat capacity
        self.on = d > 0
        self.failed = self.failed or hot > self.hot
        return [min(hot, 400.0), cut]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        d, supply, i = self._duty(t, u), max(u.get("supply", 12.0), 0.0), max(u.get("current", 0.0), 0.0)
        blocked = self.most <= 0 and not self.failed
        v = 0.0 if blocked else max(d * (supply - self._drop(x, supply, i) - x[1]) - (1 - d) * self.vf, 0.0)
        switched = i > 0.01 and d < 1
        return {"voltage": v, "conducts": 1.0 if d > 0 and not blocked else 0.0, "supply_current": d * i, "losses": self._losses(x, d, supply, i),
                "temperature": x[0], "peak_voltage": (supply + self.vf if self.diode else self.vbr) if switched else supply, "failed": float(self.failed)}


class HBridge(_Heat):
    """A bridge for a brushed motor, both directions: ``in1`` and ``in2``, levels or PWM duties 0..1, and ``enable`` (PWM or standby).
    The motor gets (in1 − in2) · enable of the supply, less what the bridge keeps: ``drop`` V in bipolar transistors (L298N) and
    ``on_resistance`` · I in MOSFETs. Both inputs at 0 let the motor coast, both at 1 brake it. ``limit`` A: it chops the current there (0: it does
    not); ``peak`` A: above it the bridge switches off until enable or both inputs have gone to 0. At ``hottest`` degC it switches
    off until it is 20 K cooler: the stall current, not the running one, decides."""

    inputs = ("in1", "in2", "enable", "supply", "current")
    outputs = ("voltage", "conducts", "supply_current", "losses", "temperature", "limiting", "fault")
    states = ("temperature", "cut")

    def __init__(self, drop: float = 0.0, on_resistance: float = 0.5, limit: float = 0.0, peak: float = 0.0, idle: float = 0.002,
                 lowest: float = 2.5, thermal_resistance: float = 90.0, heat_capacity: float = 0.3, hottest: float = 170.0, room: float = 25.0) -> None:
        if min(thermal_resistance, heat_capacity) <= 0 or min(drop, on_resistance, limit, peak, idle) < 0:
            raise ValueError("the thermal values must be above 0, the others not below")
        self.d0, self.r, self.limit, self.peak, self.idle, self.low = drop, on_resistance, limit, peak, idle, lowest
        self.rth, self.cth, self.hot, self.room = thermal_resistance, heat_capacity, hottest, room
        self.off = self.latched = False

    def initial_state(self) -> list[float]:
        return [self.room, 0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0, 0.0]

    def _command(self, u: Mapping[str, float]) -> tuple[float, bool]:
        a, b, en = (clip(u.get(k, d), 0.0, 1.0) for k, d in (("in1", 0.0), ("in2", 0.0), ("enable", 1.0)))
        return (a - b) * en, (a > 0 or b > 0) and en > 0

    def _losses(self, i: float, live: bool, supply: float) -> float:
        return (abs(i) * (self.d0 + self.r * abs(i)) if live else 0.0) + supply * self.idle

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        (duty, live), i, supply = self._command(u), u.get("current", 0.0), max(u.get("supply", 12.0), 0.0)
        self.latched = (self.latched or (self.peak > 0 and abs(i) > self.peak)) and live
        hot = self.warm(x[0], self._losses(i, live and not self.off, supply), h)
        self.off = hot > self.hot or (self.off and hot > self.hot - 20.0)
        cut = clip(x[1] + 500.0 * h * (abs(i) - self.limit), 0.0, abs(duty) * supply) if self.limit > 0 and live else 0.0
        return [hot, cut]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        (duty, live), i, supply = self._command(u), u.get("current", 0.0), max(u.get("supply", 12.0), 0.0)
        live = live and not self.off and not self.latched and supply >= self.low
        v = 0.0
        if live:
            size = max(abs(duty) * supply - (self.d0 if duty else 0.0) - x[1], 0.0)
            v = math.copysign(size, duty) - self.r * i
        return {"voltage": v, "conducts": 2.0 if live else 0.0, "supply_current": abs(duty) * i * (1 if duty >= 0 else -1) + self.idle if live else self.idle,
                "losses": self._losses(i, live, supply), "temperature": x[0], "limiting": float(x[1] > 0.05), "fault": float(self.off or self.latched)}


class StepperDriver(_Heat):
    """A stepper driver. ``step`` and ``dir`` (each rising edge of step one microstep: the project's step has to be shorter than the pulse),
    or ``steps``, the count of a timer, or ``rate``, microsteps a second. ``kind`` = ``chopper`` (A4988, DRV8825): it holds the current
    vref / (``gain`` · ``sense``) in the coils, the screw of the board is ``vref``; without a heat sink it gets too hot above
    ``bare_current`` A and switches off until it has cooled. ``kind`` = ``switches`` (ULN2003): the coils are simply switched on, the current
    follows from the supply and ``coil`` ohms. ``a`` and ``b`` are the currents that the two phases of a StepperMotor are given."""

    inputs = ("step", "dir", "steps", "rate", "enable", "vref", "supply", "motor_power")
    outputs = ("a", "b", "motor_supply", "supply_current", "current_set", "count", "losses", "temperature", "fault")
    states = ("temperature",)

    def __init__(self, kind: str = "chopper", vref: float = 0.8, gain: float = 8.0, sense: float = 0.1, most: float = 2.0, microsteps: float = 16,
                 on_resistance: float = 0.75, bare_current: float = 1.0, heat_sink: float = 0, coil: float = 50.0, drop: float = 0.9,
                 lowest: float = 8.0, heat_capacity: float = 0.4, hottest: float = 165.0, room: float = 25.0) -> None:
        if kind not in ("chopper", "switches") or min(gain, sense, microsteps, coil, heat_capacity, bare_current) <= 0:
            raise ValueError("kind is chopper or switches; gain, sense, microsteps, coil, bare_current and heat capacity above 0")
        self.kind, self.vref, self.gain, self.sense, self.most, self.micro = kind, vref, gain, sense, most, float(microsteps)
        self.r, self.coil, self.drop, self.low = on_resistance, coil, drop, lowest
        # the makers of the boards give a current that needs no heat sink: there it runs just below its limit in a 50 degC case
        self.rth = (hottest - 50.0) / (on_resistance * bare_current ** 2 + 0.15) * (0.45 if heat_sink > 0.5 else 1.0)
        self.cth, self.hot, self.room, self.off = heat_capacity * (6 if heat_sink > 0.5 else 1), hottest, room, False
        self.count, self.level, self.last_steps = 0.0, 0.0, None

    def initial_state(self) -> list[float]:
        return [self.room]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0]

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        on, way = u.get("enable", 1.0) > 0.5, 1.0 if u.get("dir", 1.0) > 0.5 else -1.0
        moved = u.get("rate", 0.0) * (t1 - t0)
        level = u.get("step", 0.0)
        if level > 0.5 >= self.level:
            moved += way
        self.level = level
        if "steps" in u:
            if self.last_steps is not None:
                moved += u["steps"] - self.last_steps
            self.last_steps = u["steps"]
        if on:
            self.count += moved

    def _current(self, u: Mapping[str, float]) -> float:
        supply = u.get("supply", 12.0)
        if u.get("enable", 1.0) <= 0.5 or self.off or supply < self.low:
            return 0.0
        if self.kind == "switches":
            return max(supply - self.drop, 0.0) / self.coil
        return clip(u.get("vref", self.vref) / (self.gain * self.sense), 0.0, self.most)

    def _losses(self, i: float) -> float:
        return self.r * i * i + 0.15 if self.kind == "chopper" else 2 * self.drop * i

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        hot = self.warm(x[0], self._losses(self._current(u)), h)
        self.off = hot > self.hot or (self.off and hot > self.hot - 15.0)
        return [hot]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        i = self._current(u)
        phase = math.floor(self.count + 1e-6) / self.micro * TAU / 4 + (TAU / 8 if self.micro <= 1 else 0.0)
        c, s = math.cos(phase), math.sin(phase)
        if self.kind == "switches":
            c, s = (0.0 if abs(v) < 0.38 else math.copysign(1.0, v) for v in (c, s))
        supply = u.get("supply", 12.0)
        across = max(supply - (self.drop if self.kind == "switches" else 0.0), 0.0)
        own = self._losses(i) if self.kind == "chopper" else 0.0          # a switch to ground takes no more current than its coil
        drawn = max(u.get("motor_power", 0.0) + own, 0.0) / max(across, 1.0) if i else 0.0
        return {"a": i * c, "b": i * s, "motor_supply": across if i else 0.0, "supply_current": drawn, "current_set": i,
                "count": self.count, "losses": self._losses(i), "temperature": x[0], "fault": float(self.off)}


class SpeedController:
    """A brushless speed controller (ESC) that takes a servo pulse: ``pulse`` s wide, 1 ms stop, 2 ms full. It arms only after ``arm_time``
    s of the stop pulse, stops when the pulse is lost, follows the throttle in ``ramp`` s, and turns down above ``limit`` A and below
    ``cutoff`` V. ``duty`` and ``voltage`` go to a BLDC motor; its ``current`` comes back."""

    inputs = ("pulse", "supply", "current")
    outputs = ("duty", "voltage", "supply_current", "armed", "limiting", "losses")
    states = ("duty", "cut", "stopped")

    def __init__(self, low: float = 1.0e-3, high: float = 2.0e-3, arm_time: float = 1.0, ramp: float = 0.15, limit: float = 30.0,
                 cutoff: float = 0.0, idle: float = 0.05, on_resistance: float = 0.01) -> None:
        if high <= low or min(low, ramp, limit) <= 0:
            raise ValueError("high above low, ramp and limit above 0")
        self.low, self.high, self.wait, self.ramp, self.limit, self.cutoff, self.idle, self.r = low, high, arm_time, ramp, limit, cutoff, idle, on_resistance
        self.armed, self.limiting = False, False

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0, 0.0, 0.0]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        pulse, supply = u.get("pulse", 0.0), u.get("supply", 11.1)
        valid = 0.7 * self.low <= pulse <= 1.15 * self.high and supply > 5.0
        if not valid:
            self.armed = False
            return [max(x[0] - h / 0.05, 0.0), 0.0, 0.0]
        throttle = clip((pulse - self.low) / (self.high - self.low), 0.0, 1.0)
        stopped = x[2] + h if throttle < 0.03 else x[2] if self.armed else 0.0
        self.armed = self.armed or stopped >= self.wait
        wish = throttle if self.armed and throttle >= 0.03 else 0.0
        over = max(u.get("current", 0.0) / self.limit - 1.0, (self.cutoff - supply) / 2.0 if self.cutoff > 0 else -1.0)
        cut = clip(x[1] + (h / 0.02 if over > 0 else h / 0.2) * clip(over, -1.0, 1.0), 0.0, 0.9)
        self.limiting = cut > 0.02
        wish *= 1.0 - cut
        step = h / self.ramp
        return [x[0] + clip(wish - x[0], -step, step), cut, stopped]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        supply = u.get("supply", 11.1)
        i, idle = u.get("current", 0.0), self.idle if supply > 1 else 0.0
        return {"duty": x[0], "voltage": max(supply - self.r * i, 0.0), "supply_current": i + idle, "armed": float(self.armed), "limiting": float(self.limiting),
                "losses": self.r * i * i + idle * supply}


class FocDriver:
    """A three-phase driver with field-oriented control as SimpleFOC does it: every 1/``loop`` s it reads the ``angle`` sensor (``bits``) and gives
    the three duties ``a``, ``b``, ``c`` a voltage of up to ``voltage_limit`` V at right angles to the rotor. ``mode``: ``angle`` (``target`` in
    rad), ``speed`` (rad/s), ``torque`` (V), or ``knob``: ``clicks`` detents a turn that a hand feels and no mechanics has."""

    inputs = ("target", "angle", "supply", "enable", "motor_power")
    outputs = ("a", "b", "c", "voltage", "speed_seen", "supply_current", "losses")
    states = ()

    def __init__(self, mode: str = "angle", pole_pairs: float = 7, voltage_limit: float = 6.0, p: float = 20.0, speed_limit: float = 20.0,
                 speed_p: float = 0.2, speed_i: float = 2.0, clicks: float = 12, stiffness: float = 25.0, loop: float = 1000.0, bits: float = 14,
                 idle: float = 0.01) -> None:
        if mode not in ("angle", "speed", "torque", "knob") or min(pole_pairs, voltage_limit, loop, bits, clicks) <= 0:
            raise ValueError("mode is angle, speed, torque or knob; pole pairs, limits, loop, bits and clicks above 0")
        self.mode, self.pp, self.most, self.p, self.fast, self.kp, self.ki = mode, pole_pairs, voltage_limit, p, speed_limit, speed_p, speed_i
        self.clicks, self.stiff, self.dt, self.counts, self.idle = clicks, stiffness, 1.0 / loop, 2.0 ** bits, idle
        self.next, self.before, self.speed, self.sum, self.uq, self.duties = 0.0, None, 0.0, 0.0, 0.0, (0.5, 0.5, 0.5)

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return []

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        while self.next <= t1 + 1e-12:
            self.next += self.dt
            self._loop(u)

    def _loop(self, u: Mapping[str, float]) -> None:
        angle = round(u.get("angle", 0.0) / TAU * self.counts) / self.counts * TAU
        if self.before is not None:
            self.speed += 0.2 * ((angle - self.before) / self.dt - self.speed)
        self.before = angle
        supply, target = u.get("supply", 12.0), u.get("target", 0.0)
        if u.get("enable", 1.0) <= 0.5 or supply < 5.0:
            self.uq, self.sum, self.duties = 0.0, 0.0, (0.5, 0.5, 0.5)
            return
        if self.mode == "torque":
            uq = target
        elif self.mode == "knob":
            step = TAU / self.clicks
            uq = -self.stiff * (angle - round(angle / step) * step) - 0.02 * self.speed
        else:
            wish = clip(self.p * (target - angle), -self.fast, self.fast) if self.mode == "angle" else target
            error = wish - self.speed
            self.sum = clip(self.sum + self.ki * error * self.dt, -self.most, self.most)
            uq = self.kp * error + self.sum
        self.uq = clip(uq, -self.most, self.most)
        theta = self.pp * angle
        alpha, beta = -self.uq * math.sin(theta), self.uq * math.cos(theta)
        phases = (alpha, -alpha / 2 + math.sqrt(3) / 2 * beta, -alpha / 2 - math.sqrt(3) / 2 * beta)
        middle = (max(phases) + min(phases)) / 2
        self.duties = tuple(clip(0.5 + (v - middle) / supply, 0.0, 1.0) for v in phases)

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        a, b, c = self.duties
        return {"a": a, "b": b, "c": c, "voltage": self.uq, "speed_seen": self.speed,
                "supply_current": max(u.get("motor_power", 0.0), 0.0) / max(u.get("supply", 12.0), 1.0) + self.idle,
                "losses": self.idle * u.get("supply", 12.0)}


class ServoDrive:
    """The drive of an industrial servo motor: it counts ``steps`` (``steps_per_turn`` of them turn the motor once), closes the position and
    the speed loop with the encoder's ``angle`` and ``speed``, and gives a PMSM (drive foc) its ``iq_ref`` and the ``bus`` voltage of the rectified
    ``supply`` (V rms). ``alarm``: 1 the motor is more than ``error_limit`` turns behind, 2 overload, 3 no mains. An alarm switches the motor
    off until ``enable`` has been taken away. A stepper would only lose its place."""

    inputs = ("steps", "rate", "enable", "angle", "speed", "supply", "motor_power")
    outputs = ("iq_ref", "bus", "target", "position_error", "alarm", "supply_current", "losses")
    states = ()

    def __init__(self, steps_per_turn: float = 10000, position_gain: float = 60.0, speed_gain: float = 0.03, speed_time: float = 0.02,
                 rated_current: float = 2.8, peak_current: float = 8.4, error_limit: float = 0.5, overload_time: float = 3.0, loop: float = 4000.0,
                 idle: float = 15.0) -> None:
        if min(steps_per_turn, position_gain, speed_gain, speed_time, rated_current, peak_current, error_limit, loop) <= 0:
            raise ValueError("the drive's numbers must be above 0")
        self.per, self.kp, self.kv, self.tn, self.rated, self.peak = steps_per_turn, position_gain, speed_gain, speed_time, rated_current, peak_current
        self.far, self.long, self.dt, self.idle = error_limit * TAU, overload_time, 1.0 / loop, idle
        self.next, self.count, self.last, self.start, self.fed = 0.0, 0.0, None, None, False
        self.sum, self.iq, self.alarm, self.heat, self.error, self.target, self.quick, self.was = 0.0, 0.0, 0, 0.0, 0.0, 0.0, 0.0, 0.0

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return []

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        on = u.get("enable", 1.0) > 0.5
        moved = u.get("rate", 0.0) * (t1 - t0)
        if "steps" in u:
            moved += 0.0 if self.last is None else u["steps"] - self.last
            self.last = u["steps"]
        self.count += moved
        angle, speed = u.get("angle", 0.0), u.get("speed", 0.0)
        if not on:
            self.alarm, self.start, self.sum, self.iq, self.heat = 0, None, 0.0, 0.0, 0.0
        elif u.get("supply", 230.0) < 160.0:
            self.alarm = self.alarm or (3 if self.fed else 0)
            on = False                                    # not on the mains yet: no alarm, but no motor either
        else:
            self.fed = True
        if self.start is None:
            self.start, self.count, self.was = angle, 0.0, angle
        self.target = self.start + self.count / self.per * TAU
        self.error = self.target - angle
        while self.next <= t1 + 1e-12:
            self.next += self.dt
            if not on or self.alarm:
                self.iq = 0.0
                continue
            self.quick += 0.2 * ((self.target - self.was) / self.dt - self.quick)       # the speed that is asked for goes ahead of the error
            self.was = self.target
            behind = self.quick + self.kp * self.error - speed
            wish = self.kv * behind + self.sum
            self.iq = clip(wish, -self.peak, self.peak)
            if self.iq == wish:
                self.sum += self.kv * behind * self.dt / self.tn
            self.heat = max(self.heat + ((self.iq / self.rated) ** 2 - 1.0) * self.dt, 0.0)
            if abs(self.error) > self.far:
                self.alarm = 1
            elif self.heat > ((self.peak / self.rated) ** 2 - 1.0) * self.long:
                self.alarm = 2

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        mains = max(u.get("supply", 230.0), 0.0)
        return {"iq_ref": 0.0 if self.alarm else self.iq, "bus": mains * math.sqrt(2.0), "target": math.degrees(self.target), "position_error": math.degrees(self.error),
                "alarm": float(self.alarm), "supply_current": (max(u.get("motor_power", 0.0), 0.0) + self.idle) / mains / 0.7 if mains > 50 else 0.0,
                "losses": self.idle if mains > 50 else 0.0}


class Contact:
    """A relay or a contactor. ``command`` above 0.5 puts ``coil_supply`` on the coil; it pulls in above ``pulls_at`` of its rated ``coil_voltage`` after
    ``delay`` s and lets go below 0.15 of it. ``line`` volts pass to ``voltage`` while it is closed. The contacts bounce when they close:
    if more than ``weld_current`` A flows then, they weld, and nothing opens them again. ``active_low`` = 1: a module that closes with its pin at 0."""

    inputs = ("command", "coil_supply", "line", "current")
    outputs = ("voltage", "closed", "coil_current", "line_current", "welded", "switched", "losses")
    states = ("moving",)

    def __init__(self, coil_voltage: float = 5.0, coil_resistance: float = 70.0, pulls_at: float = 0.75, delay: float = 0.008, weld_current: float = 25.0,
                 active_low: float = 0) -> None:
        if min(coil_voltage, coil_resistance, delay, weld_current) <= 0:
            raise ValueError("coil voltage, resistance, delay and weld current must be above 0")
        self.v, self.r, self.pull, self.delay, self.weld, self.low = coil_voltage, coil_resistance, pulls_at, delay, weld_current, active_low > 0.5
        self.closed = self.welded = False
        self.since, self.switched = 1e9, 0

    def initial_state(self) -> list[float]:
        return [0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0]

    def _coil(self, u: Mapping[str, float]) -> float:
        on = (u.get("command", 1.0 if self.low else 0.0) > 0.5) != self.low
        return u.get("coil_supply", self.v) if on else 0.0

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        wish = self._coil(u) > (0.15 if self.closed else self.pull) * self.v
        moving = x[0] + h if wish != self.closed else 0.0
        if moving >= self.delay:
            self.closed, moving, self.since = wish, 0.0, 0.0
            self.switched += 1
        elif self.closed:
            self.since += h
            if self.since < 0.1 and u.get("current", 0.0) > self.weld:
                self.welded = True
        return [moving]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        shut = self.closed or self.welded
        return {"voltage": u.get("line", 1.0) if shut else 0.0, "closed": float(shut), "coil_current": self._coil(u) / self.r,
                "line_current": u.get("current", 0.0) if shut else 0.0, "welded": float(self.welded), "switched": float(self.switched), "losses": self._coil(u) ** 2 / self.r}


class OverloadRelay:
    """A motor's thermal overload relay: it warms with the square of ``current`` over ``setting`` A and opens when a motor would get too hot, about
    ``trip_class`` s at 7.2 times the setting from cold, minutes at 1.5 times. The ``command`` for the contactor goes through it (``allowed``).
    ``reset`` closes it again once it has cooled."""

    inputs = ("current", "command", "reset")
    outputs = ("allowed", "tripped", "heat")
    states = ("heat",)

    def __init__(self, setting: float = 4.0, trip_class: float = 10.0) -> None:
        if setting <= 0 or trip_class <= 0:
            raise ValueError("setting and class must be above 0")
        self.setting = setting
        self.tau = 0.8 * trip_class / math.log(7.2 ** 2 / (7.2 ** 2 - 1.32))         # 1.15 times the setting is where it just opens
        self.tripped = False

    def initial_state(self) -> list[float]:
        return [0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [((u.get("current", 0.0) / self.setting) ** 2 - x[0]) / self.tau]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        if x[0] > 1.32:
            self.tripped = True
        elif u.get("reset", 0.0) > 0.5 and x[0] < 1.0:
            self.tripped = False
        return {"allowed": 0.0 if self.tripped else u.get("command", 1.0), "tripped": float(self.tripped), "heat": 100 * x[0] / 1.32}


# Registers of the frequency converter, laid out as Delta's drives have them
COMMAND, WISH, ERROR, STATUS, SHOWN, REAL, AMPS, VOLTS = 0x2000, 0x2001, 0x2100, 0x2101, 0x2102, 0x2103, 0x2104, 0x2105


class FrequencyConverter:
    """A frequency converter (VFD) for a three-phase motor: it ramps its output ``frequency`` at ``ramp`` Hz/s to what is asked, from its pins (``run``,
    ``wish`` Hz) or, with ``control`` = ``modbus``, from RS-485: Modbus RTU as ``unit``, register 2000h run and stop (12h forwards, 22h
    backwards, 1 stop), 2001h the frequency in 0.01 Hz; 2102h … 2105h tell what it does. ``fault``: 1 current above ``limit`` A, 2 no mains, 3
    nobody has spoken for ``silence`` s (0: it does not care, and the motor runs on). A fault stays until a stop command."""

    inputs = ("run", "wish", "supply", "motor_current", "motor_power")
    outputs = ("frequency", "running", "fault", "supply_current", "requests", "losses")
    states = ("frequency",)
    event_inputs = ("rx",)
    event_outputs = ("tx",)

    def __init__(self, control: str = "pins", unit: int = 1, highest: float = 60.0, ramp: float = 25.0, limit: float = 5.0, silence: float = 2.0,
                 baud: float = 9600, fmt: str = "8N1", idle: float = 12.0, name: str = "vfd") -> None:
        if control not in ("pins", "modbus") or min(highest, ramp, limit, baud) <= 0:
            raise ValueError("control is pins or modbus; highest, ramp, limit and baud above 0")
        self.control, self.unit, self.top, self.ramp, self.limit, self.silence = control, int(unit), highest, ramp, limit, silence
        self.baud, self.fmt, self.idle, self.name = float(baud), str(fmt), idle, name
        self.command, self.wish, self.fault, self.requests, self.heard, self.over, self.fed = 0, 0.0, 0, 0, 0.0, 0.0, False
        self.now: dict[int, int] = {}
        self._out: list[tuple[float, str, Any]] = []

    def initial_state(self) -> list[float]:
        return [0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0]

    def receive(self, t: float, port: str, payload: Any) -> None:
        if not isinstance(payload, Mapping) or payload.get("proto") != "rs485" or payload.get("src") == self.name:
            return
        data = bytes.fromhex(str(payload.get("data", "")))
        if len(data) < 4 or crc16(data[:-2]) != data[-2:] or data[0] != self.unit:
            return
        self.requests, self.heard, fn = self.requests + 1, t, data[1]
        if fn == 6 and len(data) == 8:
            address, value = struct.unpack_from(">HH", data, 2)
            reply = data[1:6] if self._write(address, value) else bytes([0x86, 2])
        elif fn == 16 and len(data) >= 9:
            address, count = struct.unpack_from(">HH", data, 2)
            fits = len(data) == 9 + 2 * count and all(self._write(address + k, struct.unpack_from(">H", data, 7 + 2 * k)[0]) for k in range(count))
            reply = data[1:6] if fits else bytes([0x90, 2])
        elif fn == 3 and len(data) == 8:
            address, count = struct.unpack_from(">HH", data, 2)
            known = {**self.now, COMMAND: self.command, WISH: round(self.wish * 100)}
            there = 1 <= count <= 32 and all(address + k in known for k in range(count))
            reply = bytes([3, 2 * count]) + b"".join(struct.pack(">H", known[address + k] & 0xFFFF) for k in range(count)) if there else bytes([0x83, 2])
        else:
            reply = bytes([fn | 0x80, 1])
        at = t + len(data) * char_time(self.baud, self.fmt) + 3e-3
        self._out.append((at, "tx", {"proto": "rs485", "data": rtu(self.unit, reply).hex(), "baud": self.baud, "format": self.fmt, "src": self.name}))

    def _write(self, address: int, value: int) -> bool:
        if address == COMMAND:
            self.command = value
            if value & 3 == 1:
                self.fault = 0
        elif address == WISH:
            self.wish = value / 100.0
        return address in (COMMAND, WISH)

    def _asked(self, t: float, u: Mapping[str, float]) -> float:
        if self.control == "pins":
            if u.get("run", 0.0) <= 0.5:
                self.fault = 0
                return 0.0
            return clip(u.get("wish", 0.0), -self.top, self.top)
        run = self.command & 3 == 2
        if run and self.silence > 0 and t - self.heard > self.silence:
            self.fault = self.fault or 3
        return clip(self.wish, 0.0, self.top) * (-1.0 if self.command >> 4 & 3 == 2 else 1.0) if run else 0.0

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        wish, amps = self._asked(t, u), u.get("motor_current", 0.0)
        self.over = self.over + h if amps > self.limit else 0.0
        if self.over > 0.03 and wish:
            self.fault = self.fault or 1
        live = u.get("supply", 400.0) >= 100.0
        self.fed = self.fed or live
        if self.fed and not live:
            self.fault = self.fault or 2
        f = 0.0 if self.fault or not live else x[0] + clip(wish - x[0], -self.ramp * h, self.ramp * h)
        self.now = {ERROR: self.fault, STATUS: 3 if f else 0, SHOWN: round(abs(wish) * 100), REAL: round(abs(f) * 100), AMPS: round(amps * 100),
                    VOLTS: round(u.get("supply", 400.0) * math.sqrt(2) * 10)}
        return [f]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        mains = u.get("supply", 400.0)
        taken = max(u.get("motor_power", 0.0), 0.0) / 0.96 + self.idle
        return {"frequency": x[0], "running": float(x[0] != 0.0), "fault": float(self.fault), "supply_current": taken / mains / math.sqrt(3) / 0.75 if mains > 50 else 0.0,
                "requests": float(self.requests), "losses": max(u.get("motor_power", 0.0), 0.0) * (1 / 0.96 - 1) + self.idle if mains > 50 else 0.0}

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self._out = self._out, []
        return out


class ConverterMaster:
    """What a program on an ESP32 does with an RS-485 transceiver: it writes run or stop and the frequency to a frequency converter (registers 2000h, 2001h)
    and reads back how it runs, every ``period`` s."""

    inputs = ("run", "wish", "backwards")
    outputs = ("frequency", "motor_current", "fault", "good", "timeouts")
    states = ()
    event_inputs = ("rx",)
    event_outputs = ("tx",)

    def __init__(self, unit: int = 1, period: float = 0.1, baud: float = 9600, fmt: str = "8N1", name: str = "esp32") -> None:
        self.unit, self.period, self.baud, self.fmt, self.name = int(unit), float(period), float(baud), str(fmt), name
        self.next, self.turn, self.waits = 0.02, 0, None
        self.frequency = self.amps = self.fault = 0.0
        self.good = self.timeouts = 0
        self._out: list[tuple[float, str, Any]] = []

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return []

    def receive(self, t: float, port: str, payload: Any) -> None:
        if not isinstance(payload, Mapping) or payload.get("proto") != "rs485" or payload.get("src") == self.name or self.waits is None:
            return
        data = bytes.fromhex(str(payload.get("data", "")))
        if len(data) < 4 or crc16(data[:-2]) != data[-2:] or data[0] != self.unit:
            return
        self.waits = None
        if data[1] & 0x80:
            return
        self.good += 1
        if data[1] == 3 and len(data) >= 15:
            error, _, _, real, amps = struct.unpack_from(">5H", data, 3)
            self.fault, self.frequency, self.amps = float(error), real / 100.0, amps / 100.0

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        while self.next <= t1:
            at, self.next = self.next, self.next + self.period
            if self.waits is not None:
                self.timeouts += 1
            self.turn += 1
            if self.turn % 2:
                run = u.get("run", 0.0) > 0.5
                word = (0x22 if u.get("backwards", 0.0) > 0.5 else 0x12) if run else 1
                pdu = struct.pack(">BHHBHH", 16, COMMAND, 2, 4, word, round(clip(u.get("wish", 0.0), 0.0, 600.0) * 100))
            else:
                pdu = struct.pack(">BHH", 3, ERROR, 5)
            self._out.append((at, "tx", {"proto": "rs485", "data": rtu(self.unit, pdu).hex(), "baud": self.baud, "format": self.fmt, "src": self.name}))
            self.waits = at

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        return {"frequency": self.frequency, "motor_current": self.amps, "fault": self.fault, "good": float(self.good), "timeouts": float(self.timeouts)}

    pop_events = FrequencyConverter.pop_events


_LOAD = {"supply": "V", "current": "A", "voltage": "V", "supply_current": "A", "losses": "W", "temperature": "degC"}
UNITS: dict[str, dict[str, str]] = {
    "LowSideSwitch": {**_LOAD, "peak_voltage": "V"}, "HBridge": _LOAD,
    "StepperDriver": {"rate": "1/s", "vref": "V", "supply": "V", "a": "A", "b": "A", "motor_supply": "V", "supply_current": "A", "motor_power": "W", "current_set": "A", "losses": "W", "temperature": "degC"},
    "SpeedController": {"pulse": "s", "supply": "V", "current": "A", "voltage": "V", "supply_current": "A", "losses": "W"},
    "FocDriver": {"angle": "rad", "supply": "V", "motor_power": "W", "voltage": "V", "speed_seen": "rad/s", "supply_current": "A", "losses": "W"},
    "ServoDrive": {"rate": "1/s", "angle": "rad", "speed": "rad/s", "supply": "V", "motor_power": "W", "iq_ref": "A", "bus": "V", "target": "deg",
                   "position_error": "deg", "supply_current": "A", "losses": "W"},
    "Contact": {"coil_supply": "V", "line": "V", "current": "A", "voltage": "V", "coil_current": "A", "line_current": "A", "losses": "W"},
    "OverloadRelay": {"current": "A", "heat": "%"},
    "FrequencyConverter": {"wish": "Hz", "supply": "V", "motor_current": "A", "motor_power": "W", "frequency": "Hz", "supply_current": "A", "losses": "W"},
    "ConverterMaster": {"wish": "Hz", "frequency": "Hz", "motor_current": "A"},
}
