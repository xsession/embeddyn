"""Electric motors as co-simulation plants: brushed DC, synchronous (PMSM), asynchronous (induction), BLDC, vibration
(ERM and LRA) and ultrasonic (travelling-wave piezo) motors, each with what drives it (a duty, an inverter's three
duties, dq voltages or currents, a V/f frequency, a sine) and presets of common sizes.

The parameters are in SI: ohms, henries, V·s/rad (= N·m/A), kg·m², N·m·s/rad, hertz. Every rotary motor has the shaft's
``angle`` (rad) and ``speed`` (rad/s) out, which an encoder part reads, ``rpm``, the ``torque`` it makes and the
``load`` torque in (N·m, against the motion when positive). ``friction`` is viscous (N·m·s/rad), ``coulomb`` dry friction
(N·m, it holds the shaft below that torque: the Karnopp stick model), ``drag`` a fan's or propeller's (N·m·s²/rad²).

Phase currents and voltages are peak values (amplitude-invariant Clarke: id, iq are the phase amplitudes); the
inverters' duties are 0..1 of the supply, centred (the mean of the three is the star point's).
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

TAU = 2 * math.pi
SQRT3 = math.sqrt(3.0)
STICK_SPEED = 1e-3                      # rad/s: below this, dry friction may hold the shaft
HALL = ((1, 0, 1), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 1, 1), (0, 0, 1))   # the sector's U, V, W (adapters/renode.HALL)
SIX_STEP = ((0, 1), (0, 2), (1, 2), (1, 0), (2, 0), (2, 1))                 # sector -> (phase to +, phase to -): A=0 B=1 C=2


def _clip(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def shaft_acceleration(torque: float, speed: float, inertia: float, friction: float, coulomb: float, drag: float,
                       load: float) -> float:
    """dω/dt of a shaft with viscous, dry (stick below ``coulomb``) and quadratic friction and a load torque."""
    net = torque - load - friction * speed - drag * speed * abs(speed)
    if coulomb > 0:
        if abs(speed) < STICK_SPEED and abs(net) <= coulomb:
            return -speed / 1e-3                 # stuck: what speed is left goes in about a ms
        net -= math.copysign(coulomb, speed if abs(speed) >= STICK_SPEED else net)
    return net / inertia


def clarke_park(a: float, b: float, c: float, theta: float) -> tuple[float, float]:
    """Phase values -> d, q (amplitude invariant) at the electrical angle ``theta``."""
    alpha = (2 * a - b - c) / 3
    beta = (b - c) / SQRT3
    co, si = math.cos(theta), math.sin(theta)
    return alpha * co + beta * si, -alpha * si + beta * co


def inverse_park(d: float, q: float, theta: float) -> tuple[float, float, float]:
    co, si = math.cos(theta), math.sin(theta)
    alpha, beta = d * co - q * si, d * si + q * co
    return alpha, -alpha / 2 + SQRT3 / 2 * beta, -alpha / 2 - SQRT3 / 2 * beta


def inverter(u: Mapping[str, float], supply: float) -> tuple[float, float, float]:
    """The phase-to-star voltages of a three-phase bridge from its three duties (0..1)."""
    da, db, dc = (_clip(u.get(k, 0.5), 0.0, 1.0) for k in ("a", "b", "c"))
    mean = (da + db + dc) / 3
    return (da - mean) * supply, (db - mean) * supply, (dc - mean) * supply


def hall_sector(theta_e: float) -> int:
    """The six-step sector of an electrical angle: sector 0 is 30°..90°, where phase A's back-EMF is at its top and B's at
    its bottom (drive A+ B−)."""
    return int(math.floor(((theta_e - math.pi / 6) % TAU) / (math.pi / 3))) % 6


def rk4(f, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
    k1 = f(t, x, u)
    k2 = f(t + h / 2, [a + h / 2 * b for a, b in zip(x, k1)], u)
    k3 = f(t + h / 2, [a + h / 2 * b for a, b in zip(x, k2)], u)
    k4 = f(t + h, [a + h * b for a, b in zip(x, k3)], u)
    return [a + h / 6 * (b1 + 2 * b2 + 2 * b3 + b4) for a, b1, b2, b3, b4 in zip(x, k1, k2, k3, k4)]


def coil_step(model: Any, t: float, x: Sequence[float], h: float, u: Mapping[str, float], index: int, drive: Any,
              resistance: float, inductance: float) -> list[float]:
    """One step of a model with a coil whose L/R may be far below the step: the current exactly (the driving voltage
    less the back-EMF held, ``drive(x, u)``) for half a step, the rest by RK4 with the current held, the current's other
    half (Strang splitting). A coil the step resolves goes by plain RK4."""
    tau = inductance / resistance
    if tau >= 2 * h:
        return rk4(model.derivatives, t, x, h, u)

    def half(xx: list[float]) -> list[float]:
        steady = drive(xx, u) / resistance
        xx = list(xx)
        xx[index] = steady + (xx[index] - steady) * math.exp(-0.5 * h / tau)
        return xx

    def held(tt: float, xx: Sequence[float], uu: Mapping[str, float]) -> list[float]:
        d = model.derivatives(tt, xx, uu)
        d[index] = 0.0
        return d
    return half(rk4(held, t, half(list(x)), h, u))


# --- brushed DC ---------------------------------------------------------------------------------------------------------
class DCMotor:
    """A brushed permanent-magnet DC motor, a gearbox optional: L di/dt = v − R i − ke ω_m, J ω_m' = ke i − friction − load/N.

    ``duty`` (−1..1) of the ``supply`` (V; the ``voltage`` parameter when not wired) drives it, as an H-bridge does;
    ``brush_drop`` is the brushes' voltage drop. The angle, speed, torque and load are the gearbox output's (``gear_ratio``
    N, ``efficiency``); the friction and inertia are the motor's own (the load's inertia goes into ``inertia``/N²).
    """

    inputs = ("duty", "supply", "load")
    outputs = ("angle", "speed", "rpm", "current", "torque", "back_emf", "voltage", "power")
    states = ("current", "motor_speed", "motor_angle")

    def __init__(self, voltage: float = 12.0, resistance: float = 2.0, inductance: float = 6e-4, ke: float = 0.018,
                 inertia: float = 1.5e-6, friction: float = 2e-6, coulomb: float = 0.005, drag: float = 0.0,
                 brush_drop: float = 0.0, gear_ratio: float = 1.0, efficiency: float = 1.0, angle: float = 0.0) -> None:
        if resistance <= 0 or inductance <= 0 or ke <= 0 or inertia <= 0 or gear_ratio <= 0 or not 0 < efficiency <= 1:
            raise ValueError("resistance, inductance, ke, inertia and gear ratio must be above 0, efficiency 0..1")
        self.v, self.r, self.l, self.ke, self.j = voltage, resistance, inductance, ke, inertia
        self.b, self.fc, self.drag, self.drop = max(friction, 0.0), max(coulomb, 0.0), max(drag, 0.0), max(brush_drop, 0.0)
        self.n, self.eff, self.angle0 = gear_ratio, efficiency, angle * gear_ratio

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, self.angle0]

    def _volts(self, x: Sequence[float], u: Mapping[str, float]) -> float:
        v = _clip(u.get("duty", 0.0), -1.0, 1.0) * u.get("supply", self.v)
        if self.drop and (abs(x[0]) > 1e-6 or abs(v) > self.drop):
            v -= math.copysign(min(self.drop, abs(v)) if abs(x[0]) <= 1e-6 else self.drop, x[0] if abs(x[0]) > 1e-6 else v)
        return v

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        i, w = x[0], x[1]
        di = (self._volts(x, u) - self.r * i - self.ke * w) / self.l
        load = u.get("load", 0.0) / (self.n * self.eff)
        return [di, shaft_acceleration(self.ke * i, w, self.j, self.b, self.fc, self.drag, load), w]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        """A small motor's coil (L/R of microseconds) is stepped exactly, so any step works."""
        return coil_step(self, t, x, h, u, 0, lambda xx, uu: self._volts(xx, uu) - self.ke * xx[1], self.r, self.l)

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        v = self._volts(x, u)
        speed = x[1] / self.n
        return {"angle": x[2] / self.n, "speed": speed, "rpm": speed * 60 / TAU, "current": x[0],
                "torque": self.ke * x[0] * self.n * self.eff, "back_emf": self.ke * x[1], "voltage": v, "power": v * x[0]}


# --- synchronous: PMSM --------------------------------------------------------------------------------------------------
class PMSM:
    """A permanent-magnet synchronous motor in the rotor's dq frame:
    Ld id' = vd − R id + ωe Lq iq,  Lq iq' = vq − R iq − ωe (Ld id + ψ),  torque 1.5 p (ψ iq + (Ld − Lq) id iq).

    ``drive`` says what drives it: ``inverter`` (``a``, ``b``, ``c``: a three-phase bridge's duties 0..1 of the ``supply``,
    as firmware's PWM gives them; the firmware does the FOC or the sine), ``dq`` (``vd``, ``vq`` in volts: an ideal
    modulator), or ``foc`` (``id_ref``, ``iq_ref`` in amperes: a drive whose current loops have ``current_bandwidth``
    rad/s, its voltage limited to the supply's √3). ``ld`` ≠ ``lq`` makes it an interior-magnet (IPM) motor with
    reluctance torque.
    """

    inputs = ("a", "b", "c", "vd", "vq", "id_ref", "iq_ref", "supply", "load")
    outputs = ("angle", "speed", "rpm", "electrical_angle", "torque", "id", "iq", "ia", "ib", "ic", "vd_out", "vq_out",
               "power", "saturated")
    states = ("id", "iq", "speed", "angle")
    DRIVES = {"inverter": ("a", "b", "c", "supply"), "dq": ("vd", "vq"), "foc": ("id_ref", "iq_ref", "supply")}

    @classmethod
    def port_names(cls, parameters: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        drive = str(parameters.get("drive") or "inverter")
        outs = tuple(o for o in cls.outputs if drive == "foc" or o != "saturated")
        return (*cls.DRIVES.get(drive, cls.DRIVES["inverter"]), "load"), outs

    def __init__(self, drive: str = "inverter", voltage: float = 310.0, pole_pairs: float = 4, resistance: float = 0.9,
                 ld: float = 3.2e-3, lq: float = 3.2e-3, flux: float = 0.0557, inertia: float = 3.7e-5, friction: float = 1e-4,
                 coulomb: float = 0.02, drag: float = 0.0, current_bandwidth: float = 2000.0, max_current: float = 12.0,
                 angle: float = 0.0) -> None:
        if drive not in self.DRIVES:
            raise ValueError(f"drive is one of {', '.join(self.DRIVES)}")
        if min(resistance, ld, lq, flux, inertia, pole_pairs) <= 0:
            raise ValueError("resistance, inductances, flux, inertia and pole pairs must be above 0")
        self.drive, self.v, self.p, self.r, self.ld, self.lq, self.psi = drive, voltage, int(pole_pairs), resistance, ld, lq, flux
        self.j, self.b, self.fc, self.drag = inertia, max(friction, 0.0), max(coulomb, 0.0), max(drag, 0.0)
        self.bw, self.imax, self.angle0 = current_bandwidth, max_current, angle

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, self.angle0]

    def _voltages(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float, bool]:
        i_d, i_q, w, th = x
        we = self.p * w
        if self.drive == "dq":
            return u.get("vd", 0.0), u.get("vq", 0.0), False
        if self.drive == "inverter":
            va, vb, vc = inverter(u, u.get("supply", self.v))
            vd, vq = clarke_park(va, vb, vc, self.p * th)
            return vd, vq, False
        # foc: the voltage that makes the currents follow their references at the bandwidth, limited to the hexagon's circle
        ref_d = _clip(u.get("id_ref", 0.0), -self.imax, self.imax)
        ref_q = _clip(u.get("iq_ref", 0.0), -self.imax, self.imax)
        vd = self.ld * self.bw * (ref_d - i_d) + self.r * i_d - we * self.lq * i_q
        vq = self.lq * self.bw * (ref_q - i_q) + self.r * i_q + we * (self.ld * i_d + self.psi)
        limit = u.get("supply", self.v) / SQRT3
        size = math.hypot(vd, vq)
        if size > limit:
            return vd * limit / size, vq * limit / size, True
        return vd, vq, False

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        i_d, i_q, w, _ = x
        we = self.p * w
        vd, vq, _ = self._voltages(x, u)
        did = (vd - self.r * i_d + we * self.lq * i_q) / self.ld
        diq = (vq - self.r * i_q - we * (self.ld * i_d + self.psi)) / self.lq
        torque = 1.5 * self.p * (self.psi * i_q + (self.ld - self.lq) * i_d * i_q)
        return [did, diq, shaft_acceleration(torque, w, self.j, self.b, self.fc, self.drag, u.get("load", 0.0)), w]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        i_d, i_q, w, th = x
        vd, vq, saturated = self._voltages(x, u)
        theta_e = (self.p * th) % TAU
        ia, ib, ic = inverse_park(i_d, i_q, theta_e)
        torque = 1.5 * self.p * (self.psi * i_q + (self.ld - self.lq) * i_d * i_q)
        return {"angle": th, "speed": w, "rpm": w * 60 / TAU, "electrical_angle": theta_e, "torque": torque, "id": i_d,
                "iq": i_q, "ia": ia, "ib": ib, "ic": ic, "vd_out": vd, "vq_out": vq, "power": 1.5 * (vd * i_d + vq * i_q),
                "saturated": 1.0 if saturated else 0.0}


# --- BLDC ---------------------------------------------------------------------------------------------------------------
def trapezoid(theta_e: float) -> float:
    """The shape of a BLDC phase's back-EMF: +1 from 30° to 150°, −1 from 210° to 330°, straight in between."""
    d = math.degrees(theta_e % TAU)
    if d < 30:
        return d / 30
    if d < 150:
        return 1.0
    if d < 210:
        return (180 - d) / 30
    if d < 330:
        return -1.0
    return (d - 360) / 30


class BLDC:
    """A brushless DC motor with trapezoidal back-EMF (ke per phase, at its top), three star-connected phases
    L di/dt = v − R i − e − v_star, torque Σ ke f(θe) i.

    ``drive`` = ``six_step``: ``duty`` (−1..1) and the motor's own hall sensors commutate it (a sensored ESC or driver
    chip); ``inverter``: firmware drives the three half-bridges, ``a``, ``b``, ``c`` duties 0..1 and ``en_a``, ``en_b``,
    ``en_c`` (0: the phase floats, its current dies through the diodes in ``off_time`` s), and reads ``hall_u/v/w``.
    The commutation: hall sector 0 = (U,V,W) 101 drives A+ B−, then A+ C−, B+ C−, B+ A−, C+ A−, C+ B−.
    """

    inputs = ("duty", "a", "b", "c", "en_a", "en_b", "en_c", "supply", "load")
    outputs = ("angle", "speed", "rpm", "electrical_angle", "torque", "ia", "ib", "ic", "current", "power",
               "hall_u", "hall_v", "hall_w", "sector")
    states = ("ia", "ib", "ic", "speed", "angle")
    DRIVES = {"six_step": ("duty", "supply"), "inverter": ("a", "b", "c", "en_a", "en_b", "en_c", "supply")}

    @classmethod
    def port_names(cls, parameters: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        drive = str(parameters.get("drive") or "six_step")
        return (*cls.DRIVES.get(drive, cls.DRIVES["six_step"]), "load"), cls.outputs

    def __init__(self, drive: str = "six_step", voltage: float = 24.0, pole_pairs: float = 4, resistance: float = 0.3,
                 inductance: float = 4e-4, ke: float = 0.0288, inertia: float = 2.4e-5, friction: float = 2e-5,
                 coulomb: float = 0.01, drag: float = 0.0, off_time: float = 5e-5, angle: float = 0.0) -> None:
        if drive not in self.DRIVES:
            raise ValueError(f"drive is one of {', '.join(self.DRIVES)}")
        if min(resistance, inductance, ke, inertia, pole_pairs, off_time) <= 0:
            raise ValueError("resistance, inductance, ke, inertia, pole pairs and off time must be above 0")
        self.drive, self.v, self.p, self.r, self.l, self.ke = drive, voltage, int(pole_pairs), resistance, inductance, ke
        self.j, self.b, self.fc, self.drag, self.toff, self.angle0 = inertia, max(friction, 0.0), max(coulomb, 0.0), max(drag, 0.0), off_time, angle

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0, self.angle0]

    def _phases(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[list[float], list[bool]]:
        """The three terminal voltages (from the supply's minus) and which phases are driven."""
        supply = u.get("supply", self.v)
        if self.drive == "six_step":
            duty = _clip(u.get("duty", 0.0), -1.0, 1.0)
            plus, minus = SIX_STEP[hall_sector(self.p * x[4])]
            if duty < 0:
                plus, minus = minus, plus
            volts, driven = [0.0, 0.0, 0.0], [False, False, False]
            volts[plus], volts[minus] = abs(duty) * supply, 0.0
            driven[plus] = driven[minus] = True
            return volts, driven
        volts = [_clip(u.get(k, 0.0), 0.0, 1.0) * supply for k in ("a", "b", "c")]
        return volts, [u.get(k, 1.0) > 0.5 for k in ("en_a", "en_b", "en_c")]

    def _emf(self, x: Sequence[float]) -> list[float]:
        te = self.p * x[4]
        return [self.ke * x[3] * trapezoid(te - k * TAU / 3) for k in range(3)]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        volts, driven = self._phases(x, u)
        emf = self._emf(x)
        n = sum(driven)
        di = [0.0, 0.0, 0.0]
        if n >= 2:
            # the star point's voltage keeps the sum of the currents at zero: the floating phases' currents decay
            floating = sum(x[k] / self.toff for k in range(3) if not driven[k])
            star = (sum(volts[k] - self.r * x[k] - emf[k] for k in range(3) if driven[k]) - self.l * floating) / n
            for k in range(3):
                di[k] = (volts[k] - self.r * x[k] - emf[k] - star) / self.l if driven[k] else -x[k] / self.toff
        else:
            di = [-x[k] / self.toff for k in range(3)]
        torque = sum(self.ke * trapezoid(self.p * x[4] - k * TAU / 3) * x[k] for k in range(3))
        return [*di, shaft_acceleration(torque, x[3], self.j, self.b, self.fc, self.drag, u.get("load", 0.0)), x[3]]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        te = (self.p * x[4]) % TAU
        sector = hall_sector(te)
        volts, driven = self._phases(x, u)
        torque = sum(self.ke * trapezoid(te - k * TAU / 3) * x[k] for k in range(3))
        supply = u.get("supply", self.v)
        # the supply's current: what the high sides draw (the duties' share of the phase currents flowing out)
        drawn = sum((volts[k] / supply if supply else 0.0) * x[k] for k in range(3) if driven[k])
        hu, hv, hw = HALL[sector]
        return {"angle": x[4], "speed": x[3], "rpm": x[3] * 60 / TAU, "electrical_angle": te, "torque": torque,
                "ia": x[0], "ib": x[1], "ic": x[2], "current": drawn, "power": drawn * supply,
                "hall_u": float(hu), "hall_v": float(hv), "hall_w": float(hw), "sector": float(sector)}


# --- asynchronous: induction --------------------------------------------------------------------------------------------
class InductionMotor:
    """A squirrel-cage induction motor in the stator frame, its fluxes the states:
    ψs' = vs − Rs is,  ψr' = −Rr ir + j p ω ψr,  [ψs ψr] = [[Ls Lm] [Lm Lr]] [is ir],  torque 1.5 p (ψs × is).

    ``drive`` = ``grid``: the rated ``voltage`` (line-to-line rms) and ``frequency`` when ``on`` > 0.5 (direct on line);
    ``vf``: an inverter with V/f control, the ``frequency`` input in Hz (negative: reversed), the voltage rising from
    ``boost`` to the rated one at the rated frequency, held above it (field weakening); ``inverter``: firmware drives the
    bridge's three duties ``a``, ``b``, ``c`` from the ``supply`` (V DC).
    """

    inputs = ("on", "frequency", "a", "b", "c", "supply", "load")
    outputs = ("angle", "speed", "rpm", "torque", "ia", "ib", "ic", "current", "slip", "power", "flux")
    states = ("psi_s_alpha", "psi_s_beta", "psi_r_alpha", "psi_r_beta", "speed", "angle", "phase")
    DRIVES = {"grid": ("on",), "vf": ("frequency",), "inverter": ("a", "b", "c", "supply")}

    @classmethod
    def port_names(cls, parameters: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        drive = str(parameters.get("drive") or "grid")
        return (*cls.DRIVES.get(drive, cls.DRIVES["grid"]), "load"), cls.outputs

    def __init__(self, drive: str = "grid", voltage: float = 400.0, frequency: float = 50.0, pole_pairs: float = 2,
                 rs: float = 10.5, rr: float = 6.5, lls: float = 0.035, llr: float = 0.035, lm: float = 0.56,
                 inertia: float = 0.0025, friction: float = 0.002, coulomb: float = 0.05, drag: float = 0.0,
                 boost: float = 10.0, angle: float = 0.0) -> None:
        if drive not in self.DRIVES:
            raise ValueError(f"drive is one of {', '.join(self.DRIVES)}")
        if min(rs, rr, lls, llr, lm, inertia, pole_pairs, voltage, frequency) <= 0:
            raise ValueError("resistances, inductances, inertia, pole pairs, voltage and frequency must be above 0")
        self.drive, self.vll, self.f, self.p = drive, voltage, frequency, int(pole_pairs)
        self.rs, self.rr, self.lm = rs, rr, lm
        self.ls, self.lr = lls + lm, llr + lm
        self.det = self.ls * self.lr - lm * lm
        self.j, self.b, self.fc, self.drag, self.boost, self.angle0 = inertia, max(friction, 0.0), max(coulomb, 0.0), max(drag, 0.0), max(boost, 0.0), angle
        self.vpk = voltage * math.sqrt(2.0 / 3.0)        # the phase voltage's peak

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0, 0.0, self.angle0, 0.0]

    def _supply(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float, float]:
        """vα, vβ and the electrical frequency (rad/s) fed."""
        if self.drive == "inverter":
            va, vb, vc = inverter(u, u.get("supply", self.vll * math.sqrt(2.0)))
            return (2 * va - vb - vc) / 3, (vb - vc) / SQRT3, 0.0
        if self.drive == "grid":
            if u.get("on", 1.0) <= 0.5:
                return 0.0, 0.0, 0.0
            amplitude, w = self.vpk, TAU * self.f
        else:
            f = u.get("frequency", 0.0)
            amplitude = min(self.vpk, self.boost + (self.vpk - self.boost) * abs(f) / self.f) if f else 0.0
            w = TAU * f
        return amplitude * math.cos(x[6]), amplitude * math.sin(x[6]), w

    def steady_state(self, frequency: float, load: float = 0.0) -> list[float]:
        """The state running steadily on a V/f supply of ``frequency`` Hz against ``load`` (at the supply's phase 0): the
        fluxes as phasors, the speed where the torque meets the load and friction."""
        ws = TAU * frequency
        amplitude = min(self.vpk, self.boost + (self.vpk - self.boost) * abs(frequency) / self.f) if self.drive == "vf" else self.vpk
        inv = np.linalg.inv(np.array([[self.ls, self.lm], [self.lm, self.lr]]))

        def fluxes(w: float) -> tuple[complex, complex, float]:
            # synchronous frame: V = Rs is + j ws ψs,  0 = Rr ir + j (ws − p ω) ψr,  [is ir] = inv [ψs ψr]
            slip = ws - self.p * w
            m = np.array([[self.rs * inv[0, 0] + 1j * ws, self.rs * inv[0, 1]],
                          [self.rr * inv[1, 0], self.rr * inv[1, 1] + 1j * slip]])
            psi_s, psi_r = np.linalg.solve(m, np.array([amplitude, 0.0], dtype=complex))
            i_s = inv[0, 0] * psi_s + inv[0, 1] * psi_r
            return psi_s, psi_r, 1.5 * self.p * float((np.conj(psi_s) * i_s).imag)

        def excess(w: float) -> float:
            return fluxes(w)[2] - load - self.b * w - self.drag * w * abs(w) - math.copysign(self.fc, w if w else 1.0)
        top = ws / self.p
        lo, hi = (0.0, top) if ws >= 0 else (top, 0.0)
        if excess(lo if ws >= 0 else hi) <= 0:
            raise ValueError("the load is more than the motor gives at standstill on that supply")
        for _ in range(80):                                     # bisection: the torque falls to zero at synchronism
            mid = (lo + hi) / 2
            if (excess(mid) > 0) == (ws >= 0):
                lo = mid
            else:
                hi = mid
        w = (lo + hi) / 2
        psi_s, psi_r, _ = fluxes(w)
        return [psi_s.real, psi_s.imag, psi_r.real, psi_r.imag, w, self.angle0, 0.0]

    def steady_current(self, x: Sequence[float]) -> float:
        """The stator current (A rms) of a state."""
        i_a, i_b, _, _ = self._currents(x)
        return math.hypot(i_a, i_b) / math.sqrt(2.0)

    def _currents(self, x: Sequence[float]) -> tuple[float, float, float, float]:
        sa, sb, ra, rb = x[0], x[1], x[2], x[3]
        return ((self.lr * sa - self.lm * ra) / self.det, (self.lr * sb - self.lm * rb) / self.det,
                (self.ls * ra - self.lm * sa) / self.det, (self.ls * rb - self.lm * sb) / self.det)

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        va, vb, w_supply = self._supply(x, u)
        isa, isb, ira, irb = self._currents(x)
        wr = self.p * x[4]
        torque = 1.5 * self.p * (x[0] * isb - x[1] * isa)
        return [va - self.rs * isa, vb - self.rs * isb, -self.rr * ira - wr * x[3], -self.rr * irb + wr * x[2],
                shaft_acceleration(torque, x[4], self.j, self.b, self.fc, self.drag, u.get("load", 0.0)), x[4], w_supply]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        isa, isb, _, _ = self._currents(x)
        va, vb, w_supply = self._supply(x, u)
        ia, ib, ic = isa, -isa / 2 + SQRT3 / 2 * isb, -isa / 2 - SQRT3 / 2 * isb
        torque = 1.5 * self.p * (x[0] * isb - x[1] * isa)
        slip = (w_supply - self.p * x[4]) / w_supply if w_supply else 0.0
        return {"angle": x[5], "speed": x[4], "rpm": x[4] * 60 / TAU, "torque": torque, "ia": ia, "ib": ib, "ic": ic,
                "current": math.hypot(isa, isb) / math.sqrt(2.0), "slip": slip, "power": 1.5 * (va * isa + vb * isb),
                "flux": math.hypot(x[2], x[3])}


# --- vibration: ERM and LRA ---------------------------------------------------------------------------------------------
class VibrationMotor:
    """A vibration motor shaking a body of ``body_mass`` kg.

    ``kind`` = ``erm``: an eccentric rotating mass, a small DC motor (``duty`` of the ``supply``) turning ``mass`` kg at
    ``radius`` m: the force m r ω², at the rotation's frequency. ``lra``: a linear resonant actuator, a ``mass`` on a
    spring resonating at ``resonance`` Hz with quality ``q``, moved by a coil (``kf`` N/A, which is also its back-EMF in
    V·s/m): driven by a ``voltage`` (a haptic driver's output) or, with ``drive`` = ``sine``, by a sine of ``amplitude``
    V peak and ``frequency`` Hz. ``vibration`` is the body's acceleration now (g), ``acceleration`` its amplitude (g).
    The coil's ``inductance`` (L/R of microseconds) is stepped exactly, so it needs no small step; 0 leaves it out.
    """

    inputs = ("duty", "supply", "voltage", "amplitude", "frequency")
    outputs = ("vibration", "acceleration", "force", "speed", "rpm", "frequency_out", "displacement", "current", "back_emf", "power")
    states = ("current", "speed_or_velocity", "angle_or_position", "phase", "envelope")

    @classmethod
    def port_names(cls, parameters: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        if str(parameters.get("kind") or "erm") == "erm":
            return ("duty", "supply"), ("vibration", "acceleration", "force", "speed", "rpm", "frequency_out", "current", "power")
        ins = ("amplitude", "frequency") if str(parameters.get("drive") or "voltage") == "sine" else ("voltage",)
        return ins, ("vibration", "acceleration", "force", "displacement", "current", "back_emf", "power")

    def __init__(self, kind: str = "erm", drive: str = "voltage", voltage: float = 3.0, resistance: float = 20.0,
                 inductance: float = 1e-4, ke: float = 0.00127, inertia: float = 2e-9, friction: float = 2e-8,
                 coulomb: float = 6e-5, mass: float = 1e-4, radius: float = 2e-3, resonance: float = 175.0, q: float = 15.0,
                 kf: float = 0.7, body_mass: float = 0.1) -> None:
        if kind not in ("erm", "lra") or drive not in ("voltage", "sine"):
            raise ValueError("kind is erm or lra, drive voltage or sine")
        if min(resistance, mass, body_mass) <= 0 or inductance < 0 or (kind == "erm" and min(ke, inertia, radius) <= 0) or \
                (kind == "lra" and min(resonance, q, kf) <= 0):
            raise ValueError("resistance, inductance, masses and the kind's constants must be above 0")
        self.kind, self.drive, self.v, self.r, self.l = kind, drive, voltage, resistance, inductance
        self.ke, self.j, self.b, self.fc, self.m, self.rad = ke, inertia, max(friction, 0.0), max(coulomb, 0.0), mass, radius
        self.k = mass * (TAU * resonance) ** 2
        self.c = mass * TAU * resonance / q
        self.kf, self.body = kf, body_mass

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0, 0.0]

    def _volts(self, x: Sequence[float], u: Mapping[str, float]) -> float:
        if self.kind == "erm":
            return _clip(u.get("duty", 0.0), -1.0, 1.0) * u.get("supply", self.v)
        if self.drive == "sine":
            return u.get("amplitude", 0.0) * math.sin(x[3])
        return u.get("voltage", 0.0)

    def _current(self, x: Sequence[float], v: float) -> tuple[float, float]:
        """The coil's current and its derivative (0 when the inductance is left out: the current is then algebraic)."""
        back = self.ke * x[1] if self.kind == "erm" else self.kf * x[1]
        if self.l == 0:
            return (v - back) / self.r, 0.0
        return x[0], (v - self.r * x[0] - back) / self.l

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        v = self._volts(x, u)
        i, di = self._current(x, v)
        if self.kind == "erm":
            w = x[1]
            return [di, shaft_acceleration(self.ke * i, w, self.j, self.b, self.fc, 0.0, 0.0), w, 0.0, 0.0]
        vel, pos = x[1], x[2]
        acc = (self.kf * i - self.c * vel - self.k * pos) / self.m
        force = self.m * acc                                  # what the moving mass pushes the body with
        # the envelope follows the body's acceleration amplitude (a peak detector, 5 ms)
        env = abs(force) / self.body / 9.80665
        return [di, acc, vel, TAU * u.get("frequency", 0.0),
                (env - x[4]) / (0.005 if env < x[4] else 0.0005)]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        """The coil (L/R of microseconds) stepped exactly, so its inductance costs no small step."""
        if self.l == 0:
            return rk4(self.derivatives, t, x, h, u)
        constant = self.ke if self.kind == "erm" else self.kf
        return coil_step(self, t, x, h, u, 0, lambda xx, uu: self._volts(xx, uu) - constant * xx[1], self.r, self.l)

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        v = self._volts(x, u)
        i, _ = self._current(x, v)
        if self.kind == "erm":
            w = x[1]
            force = self.m * self.rad * w * w
            g = force / self.body / 9.80665
            return {"vibration": g * math.sin(x[2]), "acceleration": g, "force": force, "speed": w, "rpm": w * 60 / TAU,
                    "frequency_out": abs(w) / TAU, "displacement": 0.0, "current": i, "back_emf": self.ke * w, "power": v * i}
        vel, pos = x[1], x[2]
        force = self.kf * i - self.c * vel - self.k * pos
        return {"vibration": force / self.body / 9.80665, "acceleration": x[4], "force": force, "speed": vel, "rpm": 0.0,
                "frequency_out": 0.0, "displacement": pos * 1000.0, "current": i, "back_emf": self.kf * vel, "power": v * i}


# --- ultrasonic ---------------------------------------------------------------------------------------------------------
class UltrasonicMotor:
    """A travelling-wave ultrasonic (piezo) motor.

    Two phases of ``voltage`` V rms at ``frequency`` Hz drive the stator near its ``resonance`` (its small-signal one;
    quality ``q``; at the rated drive it softens to about 1 − ``softening``/2 of it, where the speed peaks); the
    travelling wave's amplitude (1 at resonance and the ``rated_voltage``) drives the rotor through the contact: a
    straight speed-torque line from ``speed_max`` (rad/s) to ``torque_max``, both in proportion to the amplitude;
    unpowered, the rotor is held up to ``holding`` N·m. Speed is controlled by the frequency (above resonance: higher is
    slower), the voltage or the phase between the two.

    ``drive`` = ``averaged``: the wave's envelope only, settling in q/(π f) s to the steady amplitude of the same
    softened resonance (its branch: below resonance the wave jumps down, the pull-out, and comes back only nearer
    resonance), ``direction`` the sign of the phase shift; quick, any step. ``cycles``: the stator's two
    modes resolved cycle by cycle (steps of 1/25 of a period, taken by the part itself), driven by a ``sine`` or
    ``square`` ``waveform`` with phase B ``phase`` degrees behind A (+90 forward, −90 back, 0 a standing wave, others an
    elliptic wave); the modes soften with amplitude (``softening``), which bends the resonance and makes the pull-out.
    ``voltages``: the same modes driven by the two phases' voltages now (``phase_a``, ``phase_b``, V), from firmware's
    bridges at a step that resolves the drive. ``current`` is the drive's (rms; mostly the piezo's ``capacitance``).
    """

    inputs = ("frequency", "voltage", "direction", "phase", "phase_a", "phase_b", "load")
    outputs = ("angle", "speed", "rpm", "torque", "amplitude", "current", "power")
    states = ("amplitude", "speed", "angle", "q1", "v1", "q2", "v2", "drive_phase")
    DRIVES = {"averaged": ("frequency", "voltage", "direction"), "cycles": ("frequency", "voltage", "phase"),
              "voltages": ("phase_a", "phase_b")}

    @classmethod
    def port_names(cls, parameters: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        drive = str(parameters.get("drive") or "averaged")
        return (*cls.DRIVES.get(drive, cls.DRIVES["averaged"]), "load"), cls.outputs

    def __init__(self, drive: str = "averaged", resonance: float = 42e3, q: float = 20.0, rated_voltage: float = 130.0,
                 speed_max: float = 15.7, torque_max: float = 1.0, holding: float = 1.0, inertia: float = 1e-4,
                 capacitance: float = 6e-9, waveform: str = "sine", softening: float = 0.1, angle: float = 0.0) -> None:
        if drive not in self.DRIVES or waveform not in ("sine", "square"):
            raise ValueError(f"drive is one of {', '.join(self.DRIVES)}, waveform sine or square")
        if min(resonance, q, rated_voltage, speed_max, torque_max, inertia) <= 0 or softening < 0:
            raise ValueError("resonance, q, rated voltage, speed, torque and inertia must be above 0")
        self.drive, self.waveform, self.kappa = drive, waveform, softening
        self.fr, self.q, self.vr, self.wmax, self.tmax = resonance, q, rated_voltage, speed_max, torque_max
        self.hold, self.j, self.cap, self.angle0 = max(holding, 0.0), inertia, max(capacitance, 0.0), angle
        self.tau = q / (math.pi * resonance)
        self.wr = TAU * resonance
        self.step_limit = None if drive == "averaged" else 1.0 / (25.0 * resonance)
        self._roots: dict[tuple[float, float], list[float]] = {}

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, self.angle0, 0.0, 0.0, 0.0, 0.0, 0.0]

    def roots(self, frequency: float, scale: float = 1.0) -> list[float]:
        """The steady amplitudes of the wave at a frequency and voltage (``scale`` of the rated): the resonance curve
        bent by the softening, a = scale / √(1 + ((f − f_r √(1 − κ a²)) / half-width)²); below resonance it can have
        three (the middle one unstable): the jump between them is the pull-out."""
        key = (round(frequency, 3), round(scale, 6))
        found = self._roots.get(key)
        if found is None:
            found = []
            if frequency > 0 and scale > 0:
                half = self.fr / (2 * self.q)
                a = np.linspace(0.0, 1.05 * scale, 421)
                g = scale / np.sqrt(1.0 + ((frequency - self.fr * np.sqrt(np.maximum(0.1, 1.0 - self.kappa * a * a))) / half) ** 2) - a
                for k in np.nonzero(np.sign(g[:-1]) != np.sign(g[1:]))[0]:
                    found.append(float(a[k] - g[k] * (a[k + 1] - a[k]) / (g[k + 1] - g[k])))
            if len(self._roots) > 512:
                self._roots.clear()
            self._roots[key] = found = found or [0.0]
        return found

    def response(self, frequency: float, near: float = 1.0) -> float:
        """The wave's steady amplitude at a frequency at the rated voltage (about 1 at resonance), on the branch nearest
        ``near`` (the averaged drive's)."""
        return min(self.roots(frequency), key=lambda r: abs(r - near))

    def peak(self) -> float:
        """The frequency of the highest steady speed at the rated drive (the upper branch): below it is the pull-out."""
        half = self.fr / (2 * self.q)
        grid = np.linspace(self.fr - 6 * half, self.fr + 2 * half, 801)
        return float(grid[int(np.argmax([max(self.roots(f)) for f in grid]))])

    def _phase_volts(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        if self.drive == "voltages":
            return u.get("phase_a", 0.0), u.get("phase_b", 0.0)
        volts = max(u.get("voltage", self.vr), 0.0)
        lag = math.radians(u.get("phase", 90.0))
        if self.waveform == "square":                          # a bridge's square wave: its rms is its height
            return volts * (1.0 if math.sin(x[7]) >= 0 else -1.0), volts * (1.0 if math.sin(x[7] - lag) >= 0 else -1.0)
        peak = math.sqrt(2.0) * volts
        return peak * math.sin(x[7]), peak * math.sin(x[7] - lag)

    def _travelling(self, x: Sequence[float]) -> float:
        """The travelling part of the stator's wave, signed by its direction: A for a pure travelling wave, 0 standing."""
        if self.drive == "averaged":
            direction = 1.0
            return max(x[0], 0.0) * direction
        c = (x[3] * x[6] - x[5] * x[4]) / self.wr
        return math.copysign(math.sqrt(abs(c)), c)

    def _drive(self, x: Sequence[float], u: Mapping[str, float]) -> tuple[float, float]:
        if self.drive == "averaged":
            direction = u.get("direction", 1.0)
            a = max(x[0], 0.0) * (0.0 if abs(direction) < 0.5 else math.copysign(1.0, direction))
        else:
            a = self._travelling(x)
        # the contact: a straight line from the stall torque a·T_max to the no-load speed a·ω_max; its slope T_max/ω_max
        # is the rotor's drag on the stator, there at every amplitude
        return a * self.tmax - self.tmax / self.wmax * x[1], abs(a)

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        torque, a = self._drive(x, u)
        holding = self.hold * max(0.0, 1.0 - a / 0.05)        # the stator's grip, released once it vibrates
        acc = shaft_acceleration(torque, x[1], self.j, 0.0, holding, 0.0, u.get("load", 0.0))
        if self.drive == "averaged":                      # the envelope settles to the branch it is on
            scale = max(u.get("voltage", self.vr), 0.0) / self.vr
            target = min(self.roots(u.get("frequency", 0.0), scale), key=lambda r: abs(r - x[0]))
            return [(target - x[0]) / self.tau, acc, x[1], 0.0, 0.0, 0.0, 0.0, 0.0]
        va, vb = self._phase_volts(x, u)
        w2 = self.wr * self.wr
        mean_square = (x[3] ** 2 + x[5] ** 2 + (x[4] ** 2 + x[6] ** 2) / w2) / 2
        stiff = w2 * max(0.1, 1.0 - self.kappa * mean_square)  # softening: the resonance drops as the wave grows
        gain = w2 / self.q / (math.sqrt(2.0) * self.vr)        # 1 at resonance with the rated sine
        damp = self.wr / self.q
        return [0.0, acc, x[1],
                x[4], gain * va - damp * x[4] - stiff * x[3],
                x[6], gain * vb - damp * x[6] - stiff * x[5],
                TAU * u.get("frequency", 0.0) if self.drive == "cycles" else 0.0]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        torque, a = self._drive(x, u)
        if self.drive == "voltages":                           # about resonance: the capacitance at its frequency
            va, vb = self._phase_volts(x, u)
            current = self.wr * self.cap * (abs(va) + abs(vb)) / math.sqrt(2.0)
        else:
            current = TAU * u.get("frequency", 0.0) * self.cap * max(u.get("voltage", self.vr), 0.0) * 2   # two phases
        return {"angle": x[2], "speed": x[1], "rpm": x[1] * 60 / TAU, "torque": torque, "amplitude": a,
                "current": current, "power": torque * x[1]}


# --- the catalogue ------------------------------------------------------------------------------------------------------
KINDS: dict[str, dict[str, Any]] = {
    "dc": {"title": "Brushed DC motor", "class": DCMotor, "icon": "gear"},
    "pmsm": {"title": "Synchronous motor (PMSM)", "class": PMSM, "icon": "gear"},
    "bldc": {"title": "Brushless DC motor (BLDC)", "class": BLDC, "icon": "gear"},
    "induction": {"title": "Asynchronous (induction) motor", "class": InductionMotor, "icon": "gear"},
    "vibration": {"title": "Vibration motor (ERM, LRA)", "class": VibrationMotor, "icon": "gear"},
    "ultrasonic": {"title": "Ultrasonic (piezo) motor", "class": UltrasonicMotor, "icon": "gear"},
}

# preset -> (kind, name, note, parameters): made-up typical motors of each size, not a maker's data
PRESETS: dict[str, tuple[str, str, str, dict[str, Any]]] = {
    "dc_130_3v": ("dc", "DC motor, 130 size, 3 V", "the toy motor: 8000 rpm, 0.15 A no-load",
                  dict(voltage=3.0, resistance=1.36, inductance=1.5e-4, ke=0.00334, inertia=1.3e-7, friction=1e-7, coulomb=4e-4)),
    "dc_385_12v": ("dc", "DC motor, 385 size, 12 V", "6000 rpm, 0.3 A no-load, 6 A stall",
                   dict(voltage=12.0, resistance=2.0, inductance=6e-4, ke=0.01815, inertia=1.5e-6, friction=2e-6, coulomb=0.005)),
    "dc_gearmotor_25mm_12v": ("dc", "DC gearmotor, 25 mm, 12 V, 34:1", "about 260 rpm at the output, 2 A stall",
                              dict(voltage=12.0, resistance=6.0, inductance=1e-3, ke=0.0121, inertia=5e-7, friction=1e-6, coulomb=0.001,
                                   gear_ratio=34.0, efficiency=0.7)),
    "dc_coreless_16mm_12v": ("dc", "Coreless DC motor, 16 mm, 12 V", "10000 rpm, a light rotor: quick",
                             dict(voltage=12.0, resistance=8.5, inductance=2.5e-4, ke=0.0109, inertia=1e-7, friction=3e-7, coulomb=2e-4)),
    "pmsm_servo_400w": ("pmsm", "PMSM servo motor, 400 W, 310 V", "8 poles, 3000 rpm, 1.27 N·m rated",
                        dict(drive="inverter", voltage=310.0, pole_pairs=4, resistance=0.9, ld=3.2e-3, lq=3.2e-3, flux=0.0557,
                             inertia=3.7e-5, friction=1e-4, coulomb=0.02, max_current=12.0)),
    "pmsm_gimbal_12v": ("pmsm", "Gimbal motor, 14 poles, 12 V", "slow and smooth: 5.5 Ω, 0.08 N·m/A",
                        dict(drive="inverter", voltage=12.0, pole_pairs=7, resistance=5.5, ld=2e-3, lq=2e-3, flux=0.0076,
                             inertia=2e-5, friction=1e-5, coulomb=0.005, max_current=1.5)),
    "pmsm_ipm_48v_2kw": ("pmsm", "IPM synchronous motor, 48 V, 2 kW", "interior magnets: Lq = 2 Ld, reluctance torque",
                         dict(drive="foc", voltage=48.0, pole_pairs=4, resistance=0.02, ld=3e-4, lq=6e-4, flux=0.03,
                              inertia=1e-3, friction=5e-4, coulomb=0.1, max_current=120.0, current_bandwidth=3000.0)),
    "bldc_2205_2300kv": ("bldc", "BLDC outrunner 2205, 2300 kV", "a drone motor on 4 cells: 14 poles",
                         dict(drive="six_step", voltage=14.8, pole_pairs=7, resistance=0.045, inductance=6e-6, ke=0.002076,
                              inertia=5e-6, friction=1e-7, coulomb=0.002, drag=0.0)),
    "bldc_42mm_24v": ("bldc", "BLDC motor, 42 mm, 24 V", "8 poles, 4000 rpm, hall sensors",
                      dict(drive="six_step", voltage=24.0, pole_pairs=4, resistance=0.3, inductance=4e-4, ke=0.0288,
                           inertia=2.4e-5, friction=2e-5, coulomb=0.01)),
    "bldc_fan_12v": ("bldc", "BLDC fan, 12 V", "4 poles, the air's drag grows with the speed squared",
                     dict(drive="six_step", voltage=12.0, pole_pairs=2, resistance=4.0, inductance=1.5e-3, ke=0.012,
                          inertia=3e-6, friction=2e-6, coulomb=5e-4, drag=6e-8)),
    "induction_0_75kw_4p_400v": ("induction", "Induction motor, 0.75 kW, 4 poles, 400 V", "1400 rpm at 50 Hz",
                                 dict(drive="grid", voltage=400.0, frequency=50.0, pole_pairs=2, rs=10.5, rr=6.5, lls=0.035, llr=0.035,
                                      lm=0.56, inertia=0.0025, friction=0.002, coulomb=0.05)),
    "induction_0_18kw_2p_230v": ("induction", "Induction motor, 0.18 kW, 2 poles, 230 V", "2800 rpm at 50 Hz",
                                 dict(drive="grid", voltage=230.0, frequency=50.0, pole_pairs=1, rs=20.0, rr=11.0, lls=0.06, llr=0.06,
                                      lm=0.75, inertia=2.5e-4, friction=2e-4, coulomb=0.01)),
    "induction_5_5kw_4p_400v_vf": ("induction", "Induction motor, 5.5 kW, 4 poles, on a V/f inverter", "the frequency in, 1450 rpm at 50 Hz",
                                   dict(drive="vf", voltage=400.0, frequency=50.0, pole_pairs=2, rs=0.6, rr=0.45, lls=0.0045, llr=0.0045,
                                        lm=0.13, inertia=0.035, friction=0.01, coulomb=0.3, boost=15.0)),
    "erm_coin_10mm_3v": ("vibration", "Coin vibration motor (ERM), 10 mm, 3 V", "12000 rpm, about 0.3 g in a 100 g body",
                         dict(kind="erm", voltage=3.0, resistance=20.0, inductance=1e-4, ke=0.00127, inertia=2e-9, friction=2e-8,
                              coulomb=6e-5, mass=1e-4, radius=2e-3, body_mass=0.1)),
    "erm_cylinder_3v": ("vibration", "Cylinder vibration motor (ERM), 3 V", "11000 rpm, a heavier eccentric",
                        dict(kind="erm", voltage=3.0, resistance=12.0, inductance=1e-4, ke=0.0018, inertia=1.5e-8, friction=3e-8,
                             coulomb=1e-4, mass=6e-4, radius=1.5e-3, body_mass=0.15)),
    "lra_coin_175hz": ("vibration", "Coin LRA, 175 Hz", "drive it with a sine at its resonance (2 V rms)",
                       dict(kind="lra", drive="sine", resistance=25.0, inductance=1e-4, mass=1.5e-3, resonance=175.0, q=15.0, kf=0.7,
                            body_mass=0.1)),
    "lra_x_axis_150hz": ("vibration", "X-axis LRA, 150 Hz", "a wider, stronger linear actuator",
                         dict(kind="lra", drive="voltage", resistance=20.0, inductance=1.5e-4, mass=2e-3, resonance=150.0, q=20.0, kf=0.8,
                              body_mass=0.15)),
    "usm_60mm_40khz": ("ultrasonic", "Ultrasonic motor, 60 mm, 40 kHz", "about 150 rpm at its 40 kHz peak, 1 N·m held unpowered",
                       dict(resonance=42e3, q=20.0, rated_voltage=130.0, speed_max=15.7, torque_max=1.0, holding=1.0, inertia=1e-4,
                            capacitance=6e-9)),
    "usm_30mm_45khz": ("ultrasonic", "Ultrasonic motor, 30 mm, 45 kHz", "about 380 rpm at its 45 kHz peak, 0.1 N·m",
                       dict(resonance=47.3e3, q=25.0, rated_voltage=100.0, speed_max=40.0, torque_max=0.1, holding=0.1, inertia=5e-6,
                            capacitance=2.5e-9)),
}

PORT_UNITS: dict[str, dict[str, str]] = {
    "DCMotor": {"duty": "", "supply": "V", "load": "N·m", "angle": "rad", "speed": "rad/s", "rpm": "rpm", "current": "A",
                "torque": "N·m", "back_emf": "V", "voltage": "V", "power": "W"},
    "PMSM": {"a": "", "b": "", "c": "", "vd": "V", "vq": "V", "id_ref": "A", "iq_ref": "A", "supply": "V", "load": "N·m",
             "angle": "rad", "speed": "rad/s", "rpm": "rpm", "electrical_angle": "rad", "torque": "N·m", "id": "A", "iq": "A",
             "ia": "A", "ib": "A", "ic": "A", "vd_out": "V", "vq_out": "V", "power": "W", "saturated": ""},
    "BLDC": {"duty": "", "a": "", "b": "", "c": "", "en_a": "", "en_b": "", "en_c": "", "supply": "V", "load": "N·m",
             "angle": "rad", "speed": "rad/s", "rpm": "rpm", "electrical_angle": "rad", "torque": "N·m", "ia": "A", "ib": "A",
             "ic": "A", "current": "A", "power": "W", "hall_u": "", "hall_v": "", "hall_w": "", "sector": ""},
    "InductionMotor": {"on": "", "frequency": "Hz", "a": "", "b": "", "c": "", "supply": "V", "load": "N·m", "angle": "rad",
                       "speed": "rad/s", "rpm": "rpm", "torque": "N·m", "ia": "A", "ib": "A", "ic": "A", "current": "A", "slip": "",
                       "power": "W", "flux": "V·s"},
    "VibrationMotor": {"duty": "", "supply": "V", "voltage": "V", "amplitude": "V", "frequency": "Hz", "vibration": "g",
                       "acceleration": "g", "force": "N", "speed": "rad/s", "rpm": "rpm", "frequency_out": "Hz", "displacement": "mm",
                       "current": "A", "back_emf": "V", "power": "W"},
    "UltrasonicMotor": {"frequency": "Hz", "voltage": "V", "direction": "", "load": "N·m", "angle": "rad", "speed": "rad/s",
                        "rpm": "rpm", "torque": "N·m", "amplitude": "", "current": "A", "power": "W"},
}

# the co-simulation step each needs (its fastest electrical time constant, or the drive's sine)
MAX_STEP = {"dc": 2e-5, "pmsm": 1e-5, "bldc": 5e-6, "induction": 2e-5, "vibration": 2e-5, "ultrasonic": 2e-5}


def model_reference(kind: str) -> str:
    return f"embeddyn.mechatronics.motors:{KINDS[kind]['class'].__name__}"


def preset(key: str) -> tuple[str, dict[str, Any]]:
    """A preset's kind and its full parameters."""
    if key not in PRESETS:
        raise ValueError(f"no motor preset {key!r}")
    kind, _, _, parameters = PRESETS[key]
    return kind, dict(parameters)


def control_template(key: str) -> dict[str, Any]:
    """The Control workspace's plant for a motor preset (controlkit's templates): the speed loop of each kind."""
    kind, p = preset(key)
    cls = KINDS[kind]["class"]
    full = {**{k: v.default for k, v in __import__("inspect").signature(cls.__init__).parameters.items() if k != "self"}, **p}
    if kind == "dc":
        n = full["gear_ratio"]
        return {"template": "dc_motor_speed", "parameters": {"J": full["inertia"] * n * n, "b": max(full["friction"] * n * n, 1e-9),
                "K": full["ke"] * n, "R": full["resistance"], "L": full["inductance"]}, "limits": [-full["voltage"], full["voltage"]]}
    if kind == "pmsm":
        return {"template": "pmsm_speed", "parameters": {"J": full["inertia"], "b": max(full["friction"], 1e-9), "p": full["pole_pairs"],
                "psi": full["flux"], "R": full["resistance"], "Lq": full["lq"]}, "limits": [-full["voltage"] / SQRT3, full["voltage"] / SQRT3]}
    if kind == "bldc":
        return {"template": "bldc_speed", "parameters": {"J": full["inertia"], "b": max(full["friction"], 1e-9), "ke": full["ke"],
                "R": full["resistance"], "L": full["inductance"]}, "limits": [-full["voltage"], full["voltage"]]}
    if kind == "induction":
        vpk = full["voltage"] * math.sqrt(2.0 / 3.0)
        lr = full["llr"] + full["lm"]
        return {"template": "induction_speed_vf", "parameters": {"J": full["inertia"], "b": max(full["friction"], 1e-9), "p": full["pole_pairs"],
                "psi": vpk / (TAU * full["frequency"]) * full["lm"] / (full["lls"] + full["lm"]), "Rr": full["rr"],
                "tau": lr / full["rr"]}, "limits": [-2 * full["frequency"], 2 * full["frequency"]]}
    if kind == "vibration" and full["kind"] == "lra":
        return {"template": "lra_displacement", "parameters": {"m": full["mass"], "f": full["resonance"], "Q": full["q"],
                "kf": full["kf"], "R": full["resistance"], "L": full["inductance"]}, "limits": [-3.0, 3.0]}
    if kind == "vibration":                 # an ERM: its DC motor; without the inductance a first-order lag
        J, b, K, R, L = full["inertia"], max(full["friction"], 1e-12), full["ke"], full["resistance"], full["inductance"]
        if L / R > 0.01 * J * R / (K * K):                       # the coil's lag matters next to the rotor's
            return {"template": "dc_motor_speed", "parameters": {"J": J, "b": b, "K": K, "R": R, "L": L}, "limits": [-full["voltage"], full["voltage"]]}
        damping = b + K * K / R
        return {"template": "first_order", "parameters": {"K": K / R / damping, "tau": J / damping}, "unit": "rad/s",
                "measures": "speed", "limits": [-full["voltage"], full["voltage"]]}
    usm = UltrasonicMotor(**{k: v for k, v in full.items() if k in ("resonance", "q", "softening")})
    peak = usm.peak()
    return {"template": "ultrasonic_speed", "parameters": {"fr": full["resonance"], "Q": full["q"], "kappa": full["softening"],
            "f0": peak + full["resonance"] / (2 * full["q"]), "wmax": full["speed_max"], "Tmax": full["torque_max"], "J": full["inertia"]},
            "limits": [-full["resonance"] / full["q"], full["resonance"] / full["q"]]}


# --- from datasheet values (the actuator designer) ----------------------------------------------------------------------
def induction_from_nameplate(voltage: float, frequency: float, pole_pairs: float, rated_speed: float, rated_torque: float,
                             rated_current: float, inertia: float = 0.0025, friction: float = 0.0, **extra: Any) -> dict[str, Any]:
    """An induction motor's equivalent circuit from its nameplate (line voltage V rms, Hz, pole pairs, rated rpm, N·m, A):
    the rotor resistance and the magnetizing inductance solved so the model runs at the rated speed under the rated torque
    drawing the rated current; the stator resistance as the rotor's, the leakages 6 % of the magnetizing."""
    ws = TAU * frequency
    sync = ws / pole_pairs
    w = rated_speed * TAU / 60
    if not 0 < w < sync:
        raise ValueError(f"the rated speed must be below the synchronous {sync * 60 / TAU:.0f} rpm")
    if min(voltage, rated_torque, rated_current) <= 0:
        raise ValueError("the voltage, rated torque and current must be above 0")
    vph = voltage / math.sqrt(3.0)
    slip = (sync - w) / sync
    rr = 3 * pole_pairs * vph ** 2 * slip / (ws * rated_torque)
    lm = vph / (ws * 0.5 * rated_current)
    params = {}
    for _ in range(60):
        params = dict(drive="grid", voltage=voltage, frequency=frequency, pole_pairs=pole_pairs, rs=rr, rr=rr, lls=0.06 * lm,
                      llr=0.06 * lm, lm=lm, inertia=inertia, friction=friction, coulomb=0.0, **extra)
        m = InductionMotor(**params)
        try:
            x = m.steady_state(frequency, rated_torque)
        except ValueError:
            rr *= 1.5                                           # too weak at standstill: more rotor resistance
            continue
        s_model = (sync - x[4]) / sync
        current = m.steady_current(x)
        rr *= _clip(slip / max(s_model, 1e-9), 0.5, 2.0) ** 0.8
        lm *= _clip(current / rated_current, 0.5, 2.0) ** 1.2
        if abs(s_model / slip - 1) < 1e-4 and abs(current / rated_current - 1) < 1e-4:
            break
    else:
        raise ValueError("no equivalent circuit gives that speed, torque and current: check the nameplate values")
    return params


def lra_coupling(voltage: float, resistance: float, mass: float, resonance: float, q: float, body_mass: float,
                 acceleration: float) -> float:
    """An LRA's coil constant (N/A) for its datasheet acceleration (g peak in the body) with a sine of ``voltage`` V rms at
    resonance: the coil's force against the spring's losses and its own back-EMF."""
    w = TAU * resonance
    c_m = mass * w / q
    target = acceleration * 9.80665 * body_mass / (mass * w)   # the moving mass's velocity amplitude
    vpk = math.sqrt(2.0) * voltage
    # target (c_m + kf²/R) = kf vpk/R  ->  target kf² − vpk kf + target c_m R = 0
    disc = vpk * vpk - 4 * target * target * c_m * resistance
    if disc < 0:
        best = vpk * vpk / (4 * target * c_m * resistance) * acceleration
        raise ValueError(f"that drive gives at most {best:.3g} g: check the voltage, resistance and masses")
    return (vpk - math.sqrt(disc)) / (2 * target)

# --- identified plants --------------------------------------------------------------------------------------------------
# kind -> (the command's name, its unit, the template input's unit, default operating point, step, what one unit of it is)
OPERATING = {"bldc": ("duty", "", "V", 0.5, 0.04), "induction": ("frequency", "Hz", "Hz", None, 1.0)}


def _fit_second_order(t: np.ndarray, y: np.ndarray, du: float) -> tuple[dict[str, float], float]:
    """K (1 + z s) / (s²/ωn² + 2ζ s/ωn + 1) fitted to a step response (Nelder–Mead on its rms error)."""
    final = float(np.mean(y[-max(3, len(y) // 20):]))
    K0 = final / du
    above = np.nonzero(np.abs(y) >= 0.63 * abs(final))[0]
    t63 = float(t[above[0]]) if len(above) else float(t[-1]) / 3
    scale = abs(final) or 1.0

    def response(params: np.ndarray) -> np.ndarray:
        K, lw, lz, z = params
        wn, zeta = math.exp(lw), math.exp(lz)
        if abs(zeta - 1.0) < 1e-4:
            zeta += 2e-4
        A = np.array([[0.0, 1.0], [-wn * wn, -2 * zeta * wn]])
        lam, V = np.linalg.eig(A)
        Vi = np.linalg.inv(V)
        b = Vi @ np.array([0.0, wn * wn])
        # x(t) = V diag((e^{λt} − 1)/λ) V⁻¹ B
        x = (V[:, :, None] * (((np.exp(np.outer(lam, t)) - 1.0) / lam[:, None]) * b[:, None])[None, :, :]).sum(axis=1).real
        return K * du * (x[0] + z * x[1])

    def cost(params: np.ndarray) -> float:
        return float(np.sqrt(np.mean((response(params) - y) ** 2))) / scale

    best = None
    for zeta0 in (0.5, 1.5):                       # Nelder–Mead from an underdamped and an overdamped start
        simplex = [np.array([K0, math.log(1.8 / max(t63, 1e-6)), math.log(zeta0), 0.0])]
        for k, step in enumerate((0.1 * abs(K0) + 1e-9, 0.5, 0.5, 0.2 * t63)):
            v = simplex[0].copy()
            v[k] += step
            simplex.append(v)
        values = [cost(v) for v in simplex]
        for _ in range(600):
            order = np.argsort(values)
            simplex, values = [simplex[i] for i in order], [values[i] for i in order]
            centre = np.mean(simplex[:-1], axis=0)
            r = centre + (centre - simplex[-1])
            fr_ = cost(r)
            if fr_ < values[0]:
                e = centre + 2 * (centre - simplex[-1])
                fe = cost(e)
                simplex[-1], values[-1] = (e, fe) if fe < fr_ else (r, fr_)
            elif fr_ < values[-2]:
                simplex[-1], values[-1] = r, fr_
            else:
                c = centre + 0.5 * (simplex[-1] - centre)
                fc = cost(c)
                if fc < values[-1]:
                    simplex[-1], values[-1] = c, fc
                else:
                    simplex = [simplex[0]] + [simplex[0] + 0.5 * (v - simplex[0]) for v in simplex[1:]]
                    values = [values[0]] + [cost(v) for v in simplex[1:]]
            if max(values) - min(values) < 1e-7:
                break
        k = int(np.argmin(values))
        if best is None or values[k] < best[1]:
            best = (simplex[k], values[k])
    K, lw, lz, z = best[0]
    return {"K": float(K), "wn": math.exp(lw), "zeta": math.exp(lz), "z": float(z)}, float(best[1])


def _bin(t: np.ndarray, y: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Means over n equal bins (the commutation's ripple averaged out), at the bins' ends."""
    edges = np.linspace(0.0, t[-1], n + 1)
    which = np.minimum(np.searchsorted(edges, t, side="right") - 1, n - 1)
    sums = np.bincount(which, weights=y, minlength=n)
    counts = np.maximum(np.bincount(which, minlength=n), 1)
    return edges[1:], sums / counts


_IDENTIFIED: dict[tuple, dict[str, Any]] = {}


def identify(key: str, operating: float | None = None, load: float = 0.0) -> dict[str, Any]:
    """The speed loop of a BLDC (six-step) or induction (V/f) preset identified from its full model: run steadily at the
    ``operating`` command (a duty; a frequency in Hz) against ``load`` N·m, step the command a little, fit a second-order
    model with a zero to the speed's mean response. It holds about that operating point, commutation and slip included.
    Returns the continuous state space (input in V for a BLDC, Hz for an induction motor), the fit and its error."""
    kind, parameters = preset(key)
    if kind not in OPERATING:
        raise ValueError(f"{key}: only BLDC and induction motors are identified; the others have exact templates")
    name, unit, input_unit, default, step = OPERATING[kind]
    cache = (key, operating, load)
    if cache in _IDENTIFIED:
        return _IDENTIFIED[cache]
    if kind == "bldc":
        m = BLDC(**{**parameters, "drive": "six_step"})
        op = 0.5 if operating is None else float(operating)
        if not 0.05 <= abs(op) <= 0.95:
            raise ValueError("the operating duty must be within 0.05..0.95")
        du_cmd = math.copysign(step, op) * (-1 if abs(op) + step > 1 else 1)
        volts = m.v
        tau_m = m.j * 2 * m.r / (2 * m.ke) ** 2 + 2 * m.l / (2 * m.r)
        h = min(1e-5, 2 * m.l / (2 * m.r) / 20)
        settle, window = min(2.0, 8 * tau_m + 0.02), min(2.0, 8 * tau_m + 0.01)

        def command(c: float) -> dict[str, float]:
            return {"duty": c, "load": load}
        x = m.initial_state()
        du = du_cmd * volts
    else:
        m = InductionMotor(**{**parameters, "drive": "vf"})
        op = m.f if operating is None else float(operating)
        if not 0.1 * m.f <= abs(op) <= 1.5 * m.f:
            raise ValueError(f"the operating frequency must be within {0.1 * m.f:g}..{1.5 * m.f:g} Hz")
        du_cmd = du = step * (1 if op > 0 else -1)
        lr = m.lr
        ks = 1.5 * m.p * (m.vpk / (TAU * m.f) * m.lm / m.ls) ** 2 / m.rr
        tau_m = m.j / (ks * m.p) + lr / m.rr
        h = 2e-5
        settle, window = 0.05, min(2.0, 10 * tau_m + 0.05)
        x = m.steady_state(op, load)

        def command(c: float) -> dict[str, float]:
            return {"frequency": c, "load": load}
    t = 0.0
    u = command(op)
    for _ in range(int(round(settle / h))):
        x = rk4(m.derivatives, t, x, h, u)
        t += h
    base_t, base = [], []
    for _ in range(int(round(min(settle, 0.02) / h))):    # the speed before the step, ripple averaged
        x = rk4(m.derivatives, t, x, h, u)
        t += h
        base.append(x[3] if kind == "bldc" else x[4])
    y0 = float(np.mean(base))
    u = command(op + du_cmd)
    times, speeds = [], []
    for k in range(int(round(window / h))):
        x = rk4(m.derivatives, t, x, h, u)
        t += h
        times.append((k + 1) * h)
        speeds.append((x[3] if kind == "bldc" else x[4]) - y0)
    tb, yb = _bin(np.array(times), np.array(speeds), 300)
    fit, error = _fit_second_order(tb, yb, du)
    wn, zeta, K, z = fit["wn"], fit["zeta"], fit["K"], fit["z"]
    found = {"kind": "ss", "A": [[0.0, 1.0], [-wn * wn, -2 * zeta * wn]], "B": [[0.0], [wn * wn]], "C": [[K, K * z]], "D": [[0.0]],
             "unit": "rad/s", "measures": "speed", "speed": y0,
             "identified": {"command": name, "operating": op, "load": load, "step": du_cmd, "input": input_unit,
                            "gain": K, "wn": wn, "zeta": zeta, "zero": z, "error": error, "speed": y0},
             "limits": ([-m.v, m.v] if kind == "bldc" else [-1.5 * m.f, 1.5 * m.f])}
    if len(_IDENTIFIED) > 64:
        _IDENTIFIED.clear()
    _IDENTIFIED[cache] = found
    return found
