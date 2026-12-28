"""Built-in plant models for the `python` backend (see adapters/python_model.py)."""
from __future__ import annotations

import math
from typing import Mapping, Sequence


class GearedDrivetrain:
    """Motor rotor -> gearbox with backlash -> compliant shaft -> load with friction.

    States: motor angle/speed (motor side) and load angle/speed (output side).
    The gear couples the motor angle divided by `gear_ratio` to the load through
    a spring-damper that only transmits torque outside the backlash gap.
    Load friction is viscous + Coulomb + Stribeck, regularised with tanh so the
    ODE stays smooth (`friction_speed` sets the regularisation width).
    An incremental encoder on the load counts `encoder_cpr` per revolution.
    """

    inputs = ("motor_torque", "load_torque")
    outputs = ("motor_angle", "motor_speed", "motor_acceleration", "load_angle", "load_speed",
               "shaft_torque", "friction_torque", "encoder_count", "backlash_contact",
               "dissipated_power", "stored_energy")
    states = ("motor_angle", "motor_speed", "load_angle", "load_speed")

    def __init__(self, motor_inertia: float = 0.002, motor_damping: float = 1e-4, gear_ratio: float = 10.0,
                 gear_efficiency: float = 1.0, backlash: float = 0.0, shaft_stiffness: float = 2000.0,
                 shaft_damping: float = 2.0, load_inertia: float = 0.5, load_damping: float = 0.05,
                 coulomb_friction: float = 0.0, static_friction: float | None = None, stribeck_speed: float = 0.05,
                 friction_speed: float = 1e-3, encoder_cpr: int = 0, motor_angle: float = 0.0, motor_speed: float = 0.0,
                 load_angle: float = 0.0, load_speed: float = 0.0) -> None:
        if motor_inertia <= 0 or load_inertia <= 0 or gear_ratio == 0:
            raise ValueError("inertias must be positive and gear_ratio non-zero")
        if backlash < 0 or not 0 < gear_efficiency <= 1:
            raise ValueError("backlash must be >= 0 and 0 < gear_efficiency <= 1")
        self.jm, self.bm, self.n, self.eta = motor_inertia, motor_damping, gear_ratio, gear_efficiency
        self.backlash, self.k, self.c = backlash, shaft_stiffness, shaft_damping
        self.jl, self.bl = load_inertia, load_damping
        self.tc = coulomb_friction
        self.ts = coulomb_friction if static_friction is None else static_friction
        self.ws, self.eps, self.cpr = stribeck_speed, friction_speed, int(encoder_cpr)
        self.x0 = [motor_angle, motor_speed, load_angle, load_speed]

    def initial_state(self) -> list[float]:
        return list(self.x0)

    def _shaft(self, x: Sequence[float]) -> tuple[float, bool]:
        twist = x[0] / self.n - x[2]
        half_gap = self.backlash / 2
        if abs(twist) <= half_gap:
            return 0.0, False
        rate = x[1] / self.n - x[3]
        torque = self.k * (twist - math.copysign(half_gap, twist)) + self.c * rate
        # A damper can't pull the teeth apart: no tension through an opening contact.
        if torque * twist < 0:
            torque = 0.0
        return torque, True

    def _friction(self, speed: float) -> float:
        level = self.tc + (self.ts - self.tc) * math.exp(-(speed / self.ws) ** 2) if self.ws > 0 else self.tc
        return level * math.tanh(speed / self.eps) + self.bl * speed

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        shaft, _ = self._shaft(x)
        motor_side = shaft / self.n / (self.eta if shaft * x[1] > 0 else 1.0)
        motor_acc = (u.get("motor_torque", 0.0) - self.bm * x[1] - motor_side) / self.jm
        load_acc = (shaft - self._friction(x[3]) - u.get("load_torque", 0.0)) / self.jl
        return [x[1], motor_acc, x[3], load_acc]

    def _energy(self, x: Sequence[float]) -> tuple[float, float]:
        """(dissipated power, stored energy) for energy-balance checks."""
        shaft, contact = self._shaft(x)
        rate = x[1] / self.n - x[3]
        twist = x[0] / self.n - x[2]
        compression = twist - math.copysign(self.backlash / 2, twist) if contact else 0.0
        damper = self.c * rate * rate if contact and shaft != 0.0 else 0.0
        gear_loss = (1 / self.eta - 1) * shaft * x[1] / self.n if shaft * x[1] > 0 else 0.0
        dissipated = self.bm * x[1] ** 2 + self._friction(x[3]) * x[3] + damper + gear_loss
        stored = 0.5 * self.jm * x[1] ** 2 + 0.5 * self.jl * x[3] ** 2 + 0.5 * self.k * compression ** 2
        return dissipated, stored

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        shaft, contact = self._shaft(x)
        derivative = self.derivatives(t, x, u)
        counts = math.floor(x[2] / (2 * math.pi) * self.cpr) if self.cpr else 0
        dissipated, stored = self._energy(x)
        return {
            "dissipated_power": dissipated, "stored_energy": stored,
            "motor_angle": x[0], "motor_speed": x[1], "motor_acceleration": derivative[1],
            "load_angle": x[2], "load_speed": x[3], "shaft_torque": shaft,
            "friction_torque": self._friction(x[3]), "encoder_count": float(counts),
            "backlash_contact": 1.0 if contact else 0.0,
        }


class ThermalRC:
    """First-order winding thermal model with copper loss from the current:

        C dT/dt = I^2 R(T) - (T - T_ambient) / R_th,   R(T) = R20 (1 + alpha (T - 20))

    `resistance` is fed back to the electrical model, closing the
    current -> heating -> resistance -> current loop.
    """

    inputs = ("current", "ambient")
    outputs = ("temperature", "resistance", "copper_loss")
    states = ("temperature",)

    def __init__(self, thermal_resistance: float = 2.0, thermal_capacitance: float = 50.0,
                 resistance_20c: float = 2.0, alpha: float = 0.00393, initial_temperature: float = 25.0) -> None:
        if thermal_resistance <= 0 or thermal_capacitance <= 0 or resistance_20c <= 0:
            raise ValueError("thermal resistance, capacitance and R20 must be positive")
        self.rth, self.cth, self.r20, self.alpha, self.t0 = (
            thermal_resistance, thermal_capacitance, resistance_20c, alpha, initial_temperature)

    def initial_state(self) -> list[float]:
        return [self.t0]

    def _resistance(self, temperature: float) -> float:
        return self.r20 * (1 + self.alpha * (temperature - 20.0))

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        loss = u.get("current", 0.0) ** 2 * self._resistance(x[0])
        return [(loss - (x[0] - u.get("ambient", 25.0)) / self.rth) / self.cth]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        resistance = self._resistance(x[0])
        return {"temperature": x[0], "resistance": resistance, "copper_loss": u.get("current", 0.0) ** 2 * resistance}


class PIController:
    """Continuous PI speed controller with output clamping and anti-windup.

    Mappable inputs (`target`, `measured`), so several controllers can run as
    separate firmware-domain instances (the mock firmware is tied to fixed
    signal names).
    """

    inputs = ("target", "measured")
    outputs = ("command", "error")
    states = ("integral",)

    def __init__(self, kp: float = 0.12, ki: float = 0.8, minimum: float = -1.0, maximum: float = 1.0) -> None:
        if minimum >= maximum:
            raise ValueError("minimum must be below maximum")
        self.kp, self.ki, self.lo, self.hi = kp, ki, minimum, maximum

    def initial_state(self) -> list[float]:
        return [0.0]

    def _raw(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        error = u.get("target", 0.0) - u.get("measured", 0.0)
        return error, self.kp * error + self.ki * x[0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        error, raw = self._raw(x, u)
        # Conditional integration: stop integrating while saturated in the direction of the error.
        if (raw >= self.hi and error > 0) or (raw <= self.lo and error < 0):
            return [0.0]
        return [error]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        error, raw = self._raw(x, u)
        return {"command": min(self.hi, max(self.lo, raw)), "error": error}


class DCMotorRL:
    """Armature circuit of a PWM-driven DC motor: L di/dt = duty*V - R i - Ke w.

    Outputs current, terminal voltage, electrical input power and torque Kt*i.
    """

    inputs = ("duty", "supply", "speed")
    outputs = ("current", "voltage", "power", "torque", "back_emf")
    states = ("current",)

    def __init__(self, resistance: float = 2.0, inductance: float = 0.003, ke: float = 0.08, kt: float = 0.08,
                 current: float = 0.0) -> None:
        if resistance <= 0 or inductance <= 0:
            raise ValueError("resistance and inductance must be positive")
        self.r, self.l, self.ke, self.kt, self.i0 = resistance, inductance, ke, kt, current

    def initial_state(self) -> list[float]:
        return [self.i0]

    def _voltage(self, u: Mapping[str, float]) -> float:
        return max(-1.0, min(1.0, u.get("duty", 0.0))) * u.get("supply", 24.0)

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [(self._voltage(u) - self.r * x[0] - self.ke * u.get("speed", 0.0)) / self.l]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        voltage = self._voltage(u)
        return {"current": x[0], "voltage": voltage, "power": voltage * x[0], "torque": self.kt * x[0],
                "back_emf": self.ke * u.get("speed", 0.0)}


class RCServo:
    """Hobby RC servo: pulse decoder, servo amplifier, DC motor, gearbox, horn.

    The input is the width (seconds) of the last servo pulse, as measured from
    the controller's PWM output. `pulse_center` maps to 0 rad and each
    `pulse_per_rad` seconds of deviation to one radian (1.5 ms +- 1 ms ->
    +-90 deg by default). A width outside `pulse_valid` means no signal: the
    amplifier switches off and the output coasts.

    Inside the servo a proportional amplifier with a dead band (`deadband`,
    rad) and speed feedback (`amp_damping`) drives the motor, saturating at
    the supply. The armature inductance is neglected (its time constant is
    well below the mechanical one), so the current is algebraic. The gearbox
    has a ratio and efficiency; the output carries the horn/arm inertia,
    viscous and Coulomb friction (tanh-regularised), an external load torque
    and soft end stops at +-`travel_limit`.

    The feedback potentiometer gives `pot_volts_at_zero` + `pot_volts_per_rad`
    * angle, as on analog-feedback servos.
    """

    inputs = ("pulse_width", "load_torque", "supply")
    outputs = ("angle", "angle_deg", "speed", "target_angle", "current", "motor_voltage", "power",
               "feedback_voltage", "output_torque", "signal_valid", "supply_current")
    states = ("angle", "speed")

    def __init__(self, supply: float = 6.0, resistance: float = 4.0, kt: float = 0.0023, gear_ratio: float = 200.0,
                 gear_efficiency: float = 0.7, motor_inertia: float = 1e-7, load_inertia: float = 2e-4,
                 viscous_friction: float = 1e-3, coulomb_friction: float = 0.01, friction_speed: float = 0.05,
                 amp_gain: float = 150.0, amp_damping: float = 3.5, deadband: float = 0.008,
                 pulse_center: float = 1.5e-3, pulse_per_rad: float = 1.0e-3 / (math.pi / 2),
                 pulse_valid: Sequence[float] = (4.0e-4, 2.7e-3), travel_limit: float = math.radians(100),
                 stop_stiffness: float = 50.0, stop_damping: float = 0.5,
                 pot_volts_at_zero: float = 1.65, pot_volts_per_rad: float = 2.7 / math.pi,
                 angle: float = 0.0, speed: float = 0.0) -> None:
        if resistance <= 0 or gear_ratio <= 0 or pulse_per_rad <= 0:
            raise ValueError("resistance, gear_ratio and pulse_per_rad must be positive")
        self.supply, self.r, self.kt, self.n, self.eta = supply, resistance, kt, gear_ratio, gear_efficiency
        self.inertia = motor_inertia * gear_ratio ** 2 + load_inertia
        if self.inertia <= 0:
            raise ValueError("inertia must be positive")
        self.viscous, self.coulomb, self.friction_speed = viscous_friction, coulomb_friction, friction_speed
        self.kp, self.kd, self.deadband = amp_gain, amp_damping, deadband
        self.center, self.per_rad = pulse_center, pulse_per_rad
        self.valid = (float(pulse_valid[0]), float(pulse_valid[1]))
        self.limit, self.k_stop, self.d_stop = travel_limit, stop_stiffness, stop_damping
        self.pot0, self.pot_slope = pot_volts_at_zero, pot_volts_per_rad
        self.x0 = [angle, speed]

    def initial_state(self) -> list[float]:
        return list(self.x0)

    def _drive(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float, float, bool]:
        """Target angle, motor voltage, current and whether the pulse is valid."""
        width = u.get("pulse_width", 0.0)
        supply = u.get("supply", self.supply)
        if not self.valid[0] <= width <= self.valid[1]:
            return 0.0, 0.0, 0.0, False
        target = (width - self.center) / self.per_rad
        error = target - x[0]
        error = math.copysign(max(abs(error) - self.deadband, 0.0), error)
        voltage = max(-supply, min(supply, self.kp * error - self.kd * x[1]))
        current = (voltage - self.kt * self.n * x[1]) / self.r
        return target, voltage, current, True

    def _torques(self, x: Sequence[float], current: float, u: Mapping[str, float]) -> tuple[float, float]:
        angle, speed = x
        drive = self.eta * self.n * self.kt * current
        friction = self.viscous * speed + self.coulomb * math.tanh(speed / self.friction_speed)
        overshoot = abs(angle) - self.limit
        stop = 0.0
        if overshoot > 0:
            stop = -math.copysign(self.k_stop * overshoot, angle) - self.d_stop * speed
        return drive, drive - friction + stop - u.get("load_torque", 0.0)

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        _, _, current, _ = self._drive(x, u)
        return [x[1], self._torques(x, current, u)[1] / self.inertia]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        target, voltage, current, valid = self._drive(x, u)
        drive, _ = self._torques(x, current, u)
        return {"angle": x[0], "angle_deg": math.degrees(x[0]), "speed": x[1], "target_angle": target,
                "current": current, "motor_voltage": voltage, "power": voltage * current,
                "feedback_voltage": self.pot0 + self.pot_slope * x[0], "output_torque": drive,
                "signal_valid": float(valid), "supply_current": max(voltage * current / supply, 0.0) if (supply := u.get("supply", self.supply)) > 0.5 else 0.0}


class HBridgePWM:
    """Sign-magnitude H-bridge seen from its two PWM inputs: duty = in1 - in2.

    Algebraic (no states). Feeds `DCMotorRL.duty` when a controller drives the
    bridge's IN1/IN2 with two PWM channels, as on a real board.
    """

    inputs = ("in1", "in2")
    outputs = ("duty",)
    states = ()

    def __init__(self, shoot_through_is_brake: bool = True) -> None:
        self.brake = bool(shoot_through_is_brake)

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t, x, u):
        return []

    def output(self, t, x, u):
        in1 = min(1.0, max(0.0, u.get("in1", 0.0)))
        in2 = min(1.0, max(0.0, u.get("in2", 0.0)))
        return {"duty": in1 - in2}


class ActuatorModel:
    """An actuator from its datasheet values (the Lab's actuator designer, boardkit/actuators.py).

    `mode` says what drives it: ``dc`` (a gearmotor: `command` is the duty -1..1 of the supply), ``servo`` (a position
    servo: `command` is the target position), ``stepper`` (`command` is the target position, reached at most at the
    no-load speed while the load stays under the holding effort, else it slips) or ``solenoid`` (`command` > 0.5 pulls,
    a return spring pushes back). `linear` = 1 makes it a linear actuator: positions in mm and speeds in mm/s, efforts
    in N; else degrees, rpm and N*m. The parameters are in SI (rad, rad/s, m, m/s).

    The motor is the usual permanent-magnet one without its inductance: stall effort and stall current at `voltage`
    give the effort constant and the winding resistance, the no-load speed the back-EMF constant. `inertia` is what
    moves (kg*m^2 or kg, the load included), `friction` viscous. `lower` < `upper` are end stops (stiff springs).
    """

    inputs = ("command", "load", "supply")
    outputs = ("position", "speed", "current", "effort", "power", "at_limit", "si_position")
    states = ("position", "speed")

    def __init__(self, mode: str = "dc", linear: int = 0, voltage: float = 6.0, no_load_speed: float = 6.28,
                 stall_effort: float = 0.5, stall_current: float = 1.5, inertia: float = 1e-4, friction: float = 1e-3,
                 lower: float = 0.0, upper: float = 0.0, servo_band: float = 0.035, steps: float = 0.0,
                 return_force: float = 0.0, position: float = 0.0) -> None:
        if mode not in ("dc", "servo", "stepper", "solenoid"):
            raise ValueError("mode is dc, servo, stepper or solenoid")
        if voltage <= 0 or no_load_speed <= 0 or stall_effort <= 0 or stall_current <= 0 or inertia <= 0:
            raise ValueError("voltage, no-load speed, stall effort, stall current and inertia must be positive")
        self.mode, self.linear = mode, bool(linear)
        self.v, self.v0, self.ts, self.inertia, self.friction = voltage, no_load_speed, stall_effort, inertia, max(friction, 0.0)
        self.r = voltage / stall_current
        self.k = stall_effort / stall_current                 # effort per ampere
        self.ke = voltage / no_load_speed                     # volts per unit of speed
        self.limits = (lower, upper) if upper > lower else None
        self.band = max(servo_band, 1e-6)
        self.step = (1.0 / steps) * (1.0 if self.linear else 2 * math.pi) if steps > 0 else 0.0   # steps per turn or per m
        self.ret = max(return_force, 0.0)
        self.stop_k = stall_effort / (0.0001 if self.linear else 0.002)   # the stall effort presses it 0.1 mm (0.1 deg) in
        self.stop_d = 2 * math.sqrt(self.stop_k * inertia)
        self.x0 = [position, 0.0]

    def initial_state(self) -> list[float]:
        return list(self.x0)

    def _target(self, u: Mapping[str, float]) -> float:
        command = u.get("command", 0.0)
        target = command / 1000.0 if self.linear else math.radians(command)
        return round(target / self.step) * self.step if self.mode == "stepper" and self.step else target   # whole steps

    def _drive(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        """Effort of the motor and its current."""
        supply = u.get("supply", 0.0) or self.v
        if self.mode == "solenoid":
            on = u.get("command", 0.0) > 0.5                  # the plunger's motion induces a counter-voltage too
            current = max(0.0, supply - self.ke * abs(x[1])) / self.r if on else 0.0
            return self.k * current, current
        if self.mode == "dc":
            volts = max(-1.0, min(1.0, u.get("command", 0.0))) * supply
        elif self.mode == "servo":
            gain = supply / self.band
            volts = max(-supply, min(supply, gain * (self._target(u) - x[0]) - gain * 0.01 * x[1]))
        else:
            return 0.0, 0.7 * self.v / self.r
        current = (volts - self.ke * x[1]) / self.r
        return self.k * current, current

    def _stops(self, x: Sequence[float]) -> float:
        if self.limits is None:
            return 0.0
        low, high = self.limits
        if x[0] < low:
            return -self.stop_k * (x[0] - low) - self.stop_d * min(x[1], 0.0)
        if x[0] > high:
            return -self.stop_k * (x[0] - high) - self.stop_d * max(x[1], 0.0)
        return 0.0

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        load = u.get("load", 0.0)
        if self.mode == "stepper":                             # position control at the step rate, slipping under too much load
            if abs(load) > self.ts:
                wanted = -math.copysign(self.v0, load)
            else:
                wanted = max(-self.v0, min(self.v0, (self._target(u) - x[0]) / 0.005))
            return [x[1], (wanted - x[1]) / 0.002 + self._stops(x) / self.inertia]
        effort, _ = self._drive(x, u)
        if self.mode == "solenoid" and self.limits is not None:
            effort -= self.ret                                 # the spring pushes it back to the lower stop
        acceleration = (effort - self.friction * x[1] - load + self._stops(x)) / self.inertia
        return [x[1], acceleration]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        effort, current = self._drive(x, u)
        position = round(x[0] / self.step) * self.step if self.mode == "stepper" and self.step else x[0]
        if self.limits is not None:                            # pressed into an end stop: shown at the stop
            position = min(max(position, self.limits[0]), self.limits[1])
        at_limit = self.limits is not None and not (self.limits[0] + 1e-9 < position < self.limits[1] - 1e-9)
        shown = position * 1000.0 if self.linear else math.degrees(position)
        speed = x[1] * 1000.0 if self.linear else x[1] * 60.0 / (2 * math.pi)
        supply = u.get("supply", 0.0) or self.v
        return {"position": shown, "speed": speed, "current": current, "effort": effort, "power": abs(current) * supply,
                "at_limit": 1.0 if at_limit else 0.0, "si_position": position}


class DiscreteController:
    """A sampled controller of the Control workspace (controlkit.py): one discrete state space from [reference,
    measured] to the command, run every ``period`` seconds with the command held in between, clamped to
    [minimum, maximum], its integrating states stopped while it is clamped.

        x[k+1] = A x[k] + B [r; y],   u[k] = C x[k] + D [r; y]      (A, B, C, D given row by row, flat)
    """

    inputs = ("reference", "measured")
    outputs = ("command", "error")
    states = ()

    def __init__(self, n: int = 1, a: Sequence[float] = (1.0,), b: Sequence[float] = (0.01, -0.01), c: Sequence[float] = (1.0,),
                 d: Sequence[float] = (1.0, -1.0), period: float = 0.01, minimum: float = -1e9, maximum: float = 1e9,
                 integrators: Sequence[float] = (0,)) -> None:
        n = int(n)
        if period <= 0:
            raise ValueError("period must be above 0")
        if len(a) != n * n or len(b) != 2 * n or len(c) != n or len(d) != 2:
            raise ValueError(f"a has {n}×{n} numbers, b {n}×2, c {n}, d 2")
        if minimum >= maximum:
            raise ValueError("minimum must be below maximum")
        self.n, self.period, self.lo, self.hi = n, float(period), float(minimum), float(maximum)
        self.a = [list(map(float, a[i * n:(i + 1) * n])) for i in range(n)]
        self.b = [list(map(float, b[2 * i:2 * i + 2])) for i in range(n)]
        self.c, self.d = list(map(float, c)), list(map(float, d))
        self.integrators = {int(i) for i in integrators}
        self.x = [0.0] * n
        self.command = 0.0
        self.next_sample = 0.0

    def initial_state(self) -> list[float]:
        self.x, self.command, self.next_sample = [0.0] * self.n, 0.0, 0.0
        return []

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return []

    def _sample(self, r: float, y: float) -> None:
        n = self.n
        raw = sum(self.c[i] * self.x[i] for i in range(n)) + self.d[0] * r + self.d[1] * y
        u = min(self.hi, max(self.lo, raw))
        nxt = [sum(self.a[i][j] * self.x[j] for j in range(n)) + self.b[i][0] * r + self.b[i][1] * y for i in range(n)]
        for i in range(n):
            push = self.c[i] * (nxt[i] - self.x[i])
            if i in self.integrators and ((raw > u and push > 0) or (raw < u and push < 0)):
                nxt[i] = self.x[i]                          # at a limit: the integral holds
        self.x, self.command = nxt, u

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        r, y = u.get("reference", 0.0), u.get("measured", 0.0)
        while self.next_sample <= t1 + 1e-12:
            self._sample(r, y)
            self.next_sample += self.period

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        return {"command": self.command, "error": u.get("reference", 0.0) - u.get("measured", 0.0)}


class StateSpacePlant:
    """A plant of the Control workspace on the schematic: continuous x' = A x + B (u + load), y = C x + D (u + load),
    one input and one output (A, B, C, D row by row, flat)."""

    inputs = ("input", "load")
    outputs = ("output",)

    def __init__(self, n: int = 1, a: Sequence[float] = (-1.0,), b: Sequence[float] = (1.0,), c: Sequence[float] = (1.0,),
                 d: float = 0.0) -> None:
        n = int(n)
        if len(a) != n * n or len(b) != n or len(c) != n:
            raise ValueError(f"a has {n}×{n} numbers, b and c {n}")
        self.n = n
        self.a = [list(map(float, a[i * n:(i + 1) * n])) for i in range(n)]
        self.b, self.c, self.d = list(map(float, b)), list(map(float, c)), float(d)
        self.states = tuple(f"x{k + 1}" for k in range(n))

    def initial_state(self) -> list[float]:
        return [0.0] * self.n

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        v = u.get("input", 0.0) + u.get("load", 0.0)
        return [sum(self.a[i][j] * x[j] for j in range(self.n)) + self.b[i] * v for i in range(self.n)]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        v = u.get("input", 0.0) + u.get("load", 0.0)
        return {"output": sum(self.c[i] * x[i] for i in range(self.n)) + self.d * v}


class MotorEncoder:
    """An encoder on a shaft (encoders.py): the true ``angle`` (rad; m for a linear scale) in, or the ``speed`` when
    ``integrate`` = 1 (the part then keeps the angle), and out what a controller reads: the measured ``position``, the
    ``speed`` estimated once every ``period`` s, the ``count`` (incremental and hall: the counter; absolute: the word;
    analog: the interpolated count), the digital A, B, Z and hall U, V, W levels, the analog sin and cos, the absolute
    ``word`` and its ``turns`` counter.

    The pins' levels are those at the co-simulation's step ends: at a speed with more than one edge a step they alias,
    the count stays right. For emulated firmware wire the count to a Renode ``quadrature`` input instead: it toggles
    the pins at every edge inside the step.
    """

    inputs = ("angle", "speed")
    outputs = ("position", "speed_estimate", "count", "a", "b", "z", "u", "v", "w", "sin", "cos", "word", "turns", "error")
    states = ("angle",)

    @classmethod
    def port_names(cls, parameters: Mapping[str, object]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """The pins this encoder has (the Lab shows only those): the kind's own levels and the measurements."""
        from .encoders import EncoderError, normal
        try:
            spec = normal({"preset": parameters.get("preset")} if parameters.get("preset") else
                          {"kind": parameters.get("kind", "incremental"), **{k: v for k, v in parameters.items() if k in ("index", "linear", "multiturn_bits")}})
        except EncoderError:
            return cls.inputs, cls.outputs
        own = {"incremental": ("a", "b", "z") if spec.get("index") and not spec.get("linear") else ("a", "b"), "hall": ("u", "v", "w"),
               "absolute": ("word", "turns") if spec.get("multiturn_bits") else ("word",), "sincos": ("sin", "cos"), "resolver": ("sin", "cos")}[spec["kind"]]
        return cls.inputs, ("position", "speed_estimate", "count", *own, "error")

    def __init__(self, kind: str = "incremental", preset: str = "", ppr: float = 500, decoding: float = 4, index: float = 1,
                 linear: float = 0, pitch: float = 20e-6, pole_pairs: float = 4, bits: float = 14, multiturn_bits: float = 0,
                 latency: float = 0.0, periods: float = 512, adc_bits: float = 12, amplitude: float = 0.5, offset: float = 0.0,
                 gain_mismatch: float = 0.0, phase_error: float = 0.0, gear_ratio: float = 1.0, eccentricity: float = 0.0,
                 noise: float = 0.0, speed_method: str = "period", period: float = 1e-3, tau: float = 0.005, bandwidth: float = 200.0,
                 timeout: float = 0.05, integrate: float = 0, seed: int = 1) -> None:
        from .encoders import KINDS, PRESETS, Encoder
        given: dict = {"preset": preset} if preset else {"kind": kind}
        values = dict(ppr=ppr, decoding=decoding, index=index, linear=linear, pitch=pitch, pole_pairs=pole_pairs, bits=bits,
                      multiturn_bits=multiturn_bits, latency=latency, periods=periods, adc_bits=adc_bits, amplitude=amplitude,
                      offset=offset, gain_mismatch=gain_mismatch, phase_error=phase_error, gear_ratio=gear_ratio,
                      eccentricity=eccentricity, noise=noise)
        if preset and preset not in PRESETS:
            raise ValueError(f"no encoder preset {preset!r}")
        chosen = PRESETS[preset]["kind"] if preset else kind
        if chosen not in KINDS:
            raise ValueError(f"no encoder kind {chosen!r}")
        if not preset:
            given.update({k: v for k, v in values.items() if k in KINDS[chosen]["parameters"] or k in ("gear_ratio", "eccentricity", "noise")})
        given.update(speed=speed_method, tau=tau, bandwidth=bandwidth, timeout=timeout)
        if period <= 0:
            raise ValueError("period must be above 0")
        self.encoder = Encoder(given, seed=int(seed))
        self.period, self.integrate = float(period), bool(integrate)
        self.initial_state()

    def initial_state(self) -> list[float]:
        self.encoder.reset()
        self.next_sample = 0.0
        self.last_t: float | None = None
        self.last_angle = 0.0
        self.values: dict[str, float] = {name: 0.0 for name in self.outputs}
        return [0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [u.get("speed", 0.0) if self.integrate else 0.0]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        angle = x[0] if self.integrate else u.get("angle", 0.0)
        if self.last_t is not None and t <= self.last_t:
            return dict(self.values)
        t0, a0 = (self.last_t, self.last_angle) if self.last_t is not None else (t, angle)
        while self.next_sample <= t + 1e-12:            # the reader's samples inside this step, the angle in between linear
            ts = self.next_sample
            f = (ts - t0) / (t - t0) if t > t0 else 1.0
            reading = self.encoder.read(a0 + (angle - a0) * f, min(max(ts, t0), t))      # a sample due a rounding error later is due now
            self.values["speed_estimate"] = self.encoder.speed(reading, ts, self.period)
            self.next_sample += self.period
        reading = self.encoder.read(angle, t)
        self.values.update({name: 0.0 for name in ("a", "b", "z", "u", "v", "w", "sin", "cos", "word", "turns")})
        self.values.update(reading.signals)
        self.values.update(position=reading.position, count=float(reading.count), error=reading.position - angle)
        self.last_t, self.last_angle = t, angle
        return dict(self.values)


class TwinMonitor:
    """Compares a measured value with the one its digital twin computes: how far apart they are, and whether that is still normal.

    ``match`` is 100 % when they agree and 0 % when the error over the last ``window`` seconds (RMS) reaches twice the
    ``tolerance``; ``alarm`` is 1 from the tolerance on. ``offset`` is the mean error: a slow drift is wear, a sensor out of
    adjustment, a model with a wrong parameter.
    """

    inputs = ("measured", "model")
    outputs = ("error", "rms", "offset", "match", "alarm")
    states = ("square", "mean")

    def __init__(self, tolerance: float = 1.0, window: float = 1.0) -> None:
        if tolerance <= 0 or window <= 0:
            raise ValueError("the tolerance and the window must be above 0")
        self.tolerance, self.window = float(tolerance), float(window)

    def initial_state(self) -> list[float]:
        return [0.0, 0.0]

    def derivatives(self, t, x, u):
        error = u.get("measured", 0.0) - u.get("model", 0.0)
        return [(error * error - x[0]) / self.window, (error - x[1]) / self.window]

    def output(self, t, x, u):
        rms = max(x[0], 0.0) ** 0.5
        return {"error": u.get("measured", 0.0) - u.get("model", 0.0), "rms": rms, "offset": x[1],
                "match": 100.0 * max(0.0, 1.0 - rms / (2 * self.tolerance)), "alarm": 1.0 if rms >= self.tolerance else 0.0}
