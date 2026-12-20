"""Control design for the Lab's Control workspace: a plant from a template (a DC motor, a mass on a spring, a first-order
lag with dead time ...), a transfer function or a state space, made discrete; a controller designed for it (PID with a
filtered derivative and IMC tuning, LQR or LQI with a steady-state Kalman estimator, pole placement); and what they do
together: poles, margins, the loop's frequency response and a closed-loop step with saturation, a load and noise.

Every controller ends up as one discrete state space from [reference, measurement] to the command,

    xc[k+1] = Ac xc[k] + Bc [r; y],   u[k] = Cc xc[k] + Dc [r; y],

with the states that integrate the error marked, so a saturated command stops them (anti-windup). The same matrices
run the step test here, the schematic's DiscreteController (plants.py) and the C code of ``c_code``.

Plain numpy, single input and single output plants. The ideas follow the usual textbook forms (as in Swedish Embedded's
control library: PID from IMC rules, LQI on an integral-augmented model, a predictor-form Kalman filter); the code is
embeddyn's own.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

# --- plants -----------------------------------------------------------------------------------------------------------

# template id -> (title, parameters [(name, title, default, unit)], output unit)
TEMPLATES: dict[str, tuple[str, list[tuple[str, str, float, str]], str]] = {
    "dc_motor_speed": ("DC motor, speed from voltage", [
        ("J", "inertia J", 0.01, "kg·m²"), ("b", "friction b", 0.1, "N·m·s"), ("K", "motor constant K", 0.01, "N·m/A"),
        ("R", "resistance R", 1.0, "Ω"), ("L", "inductance L", 0.5, "H")], "rad/s"),
    "dc_motor_position": ("DC motor, angle from voltage", [
        ("J", "inertia J", 3.2284e-6, "kg·m²"), ("b", "friction b", 3.5077e-6, "N·m·s"), ("K", "motor constant K", 0.0274, "N·m/A"),
        ("R", "resistance R", 4.0, "Ω"), ("L", "inductance L", 2.75e-6, "H")], "rad"),
    "mass_spring_damper": ("Mass, spring and damper, position from force", [
        ("m", "mass m", 1.0, "kg"), ("c", "damping c", 2.0, "N·s/m"), ("k", "stiffness k", 20.0, "N/m")], "m"),
    "first_order": ("First-order lag", [("K", "gain K", 2.0, ""), ("tau", "time constant τ", 1.0, "s")], ""),
    "fopdt": ("First order plus dead time", [("K", "gain K", 1.0, ""), ("tau", "time constant τ", 5.0, "s"),
                                             ("theta", "dead time θ", 1.0, "s")], ""),
    "second_order": ("Second order", [("K", "gain K", 1.0, ""), ("wn", "natural frequency ωn", 5.0, "rad/s"),
                                      ("zeta", "damping ζ", 0.3, "")], ""),
    "double_integrator": ("Double integrator (a free mass)", [("m", "mass m", 1.0, "kg")], "m"),
    "pmsm_speed": ("Synchronous motor (PMSM, id = 0), speed from q voltage", [
        ("J", "inertia J", 3.7e-5, "kg·m²"), ("b", "friction b", 1e-4, "N·m·s"), ("p", "pole pairs p", 4.0, ""),
        ("psi", "magnet flux ψ", 0.0557, "V·s"), ("R", "phase resistance R", 0.9, "Ω"), ("Lq", "q inductance Lq", 3.2e-3, "H")], "rad/s"),
    "pmsm_current": ("Synchronous motor (PMSM), q current from q voltage", [
        ("R", "phase resistance R", 0.9, "Ω"), ("Lq", "q inductance Lq", 3.2e-3, "H")], "A"),
    "bldc_speed": ("BLDC motor (six-step), speed from voltage", [
        ("J", "inertia J", 2.4e-5, "kg·m²"), ("b", "friction b", 2e-5, "N·m·s"), ("ke", "back-EMF a phase ke", 0.0288, "V·s"),
        ("R", "phase resistance R", 0.3, "Ω"), ("L", "phase inductance L", 4e-4, "H")], "rad/s"),
    "induction_speed_vf": ("Induction motor (V/f), speed from frequency", [
        ("J", "inertia J", 0.0025, "kg·m²"), ("b", "friction b", 0.002, "N·m·s"), ("p", "pole pairs p", 2.0, ""),
        ("psi", "rotor flux ψ (V/ω)", 0.98, "V·s"), ("Rr", "rotor resistance Rr", 6.5, "Ω"), ("tau", "torque lag τ (Lr/Rr)", 0.091, "s")], "rad/s"),
    "lra_displacement": ("Linear resonant actuator, travel from voltage", [
        ("m", "moving mass m", 1.5e-3, "kg"), ("f", "resonance f", 175.0, "Hz"), ("Q", "quality Q", 15.0, ""),
        ("kf", "force constant kf", 0.7, "N/A"), ("R", "coil resistance R", 25.0, "Ω"), ("L", "coil inductance L", 0.0, "H")], "m"),
    "ultrasonic_speed": ("Ultrasonic motor, speed from drive frequency", [
        ("fr", "small-signal resonance fr", 42e3, "Hz"), ("Q", "quality Q", 20.0, ""), ("kappa", "softening κ", 0.1, ""),
        ("f0", "working frequency f0", 41e3, "Hz"),
        ("wmax", "speed at resonance ω_max", 15.7, "rad/s"), ("Tmax", "stall torque at resonance", 1.0, "N·m"),
        ("J", "inertia J", 1e-4, "kg·m²")], "rad/s"),
}

# the templates whose output is a speed (an encoder on them reads its integral)
SPEED_TEMPLATES = {"dc_motor_speed", "pmsm_speed", "bldc_speed", "induction_speed_vf", "ultrasonic_speed"}


class ControlError(ValueError):
    pass


@dataclass
class StateSpace:
    A: np.ndarray
    B: np.ndarray
    C: np.ndarray
    D: np.ndarray
    states: list[str] = field(default_factory=list)
    Ts: float = 0.0                         # 0: continuous

    @property
    def n(self) -> int:
        return self.A.shape[0]

    def as_dict(self) -> dict[str, Any]:
        return {"A": self.A.tolist(), "B": self.B.tolist(), "C": self.C.tolist(), "D": self.D.tolist(), "states": self.states, "Ts": self.Ts}


def _matrix(value: Any, rows: int | None = None, cols: int | None = None, what: str = "matrix") -> np.ndarray:
    try:
        m = np.atleast_2d(np.array(value, dtype=float))
    except (TypeError, ValueError):
        raise ControlError(f"{what}: numbers in rows, e.g. [[0, 1], [-2, -3]]") from None
    if m.size == 0:
        m = np.zeros((rows or 0, cols or 0))
    if (rows is not None and m.shape[0] != rows) or (cols is not None and m.shape[1] != cols):
        raise ControlError(f"{what}: {m.shape[0]}×{m.shape[1]}, should be {rows}×{cols}")
    if not np.all(np.isfinite(m)):
        raise ControlError(f"{what}: only finite numbers")
    return m


def tf2ss(num: list[float], den: list[float]) -> StateSpace:
    """Controllable canonical form of num(s)/den(s), highest power first; proper only."""
    num = np.trim_zeros(np.array(num, dtype=float), "f")
    den = np.trim_zeros(np.array(den, dtype=float), "f")
    if den.size == 0 or den[0] == 0:
        raise ControlError("the denominator must not be zero")
    if num.size == 0:
        num = np.array([0.0])
    if num.size > den.size:
        raise ControlError("the transfer function must be proper: no more zeros than poles")
    num, den = num / den[0], den / den[0]
    n = den.size - 1
    if n == 0:
        return StateSpace(np.zeros((0, 0)), np.zeros((0, 1)), np.zeros((1, 0)), np.array([[num[-1]]]))
    num = np.concatenate([np.zeros(den.size - num.size), num])
    d = num[0]
    rest = num[1:] - d * den[1:]
    A = np.zeros((n, n))
    A[0, :] = -den[1:]
    A[1:, :-1] = np.eye(n - 1)
    B = np.zeros((n, 1)); B[0, 0] = 1.0
    C = rest.reshape(1, n)
    return StateSpace(A, B, C, np.array([[d]]), [f"x{k + 1}" for k in range(n)])


def plant(spec: dict[str, Any]) -> tuple[StateSpace, str, float]:
    """(continuous model, unit of its output, dead time handled outside [0]) of a plant description:
    {template, parameters} | {kind: tf, num, den} | {kind: ss, A, B, C, D}."""
    kind = spec.get("kind") or "template"
    if kind == "tf":
        model = tf2ss(list(spec.get("num") or [1]), list(spec.get("den") or [1, 1]))
        return model, str(spec.get("unit") or ""), 0.0
    if kind == "ss":
        A = _matrix(spec.get("A"), what="A")
        n = A.shape[0]
        if A.shape[1] != n:
            raise ControlError("A must be square")
        B = _matrix(spec.get("B"), n, 1, "B (one input)")
        C = _matrix(spec.get("C"), 1, n, "C (one output)")
        D = _matrix(spec.get("D") if spec.get("D") not in (None, []) else [[0]], 1, 1, "D")
        return StateSpace(A, B, C, D, [f"x{k + 1}" for k in range(n)]), str(spec.get("unit") or ""), 0.0
    template = str(spec.get("template") or "dc_motor_speed")
    if template not in TEMPLATES:
        raise ControlError(f"no plant template {template!r}")
    title, fields, unit = TEMPLATES[template]
    unit = str(spec.get("unit") or unit)
    p = {name: float((spec.get("parameters") or {}).get(name, default)) for name, _, default, _ in fields}
    for name, label, _, _ in fields:
        if name not in ("theta",) and p[name] <= 0 and not (name == "b" or name == "c" or (name == "L" and template == "lra_displacement" and p[name] == 0)
                                                         or (name == "kappa" and p[name] == 0)):
            raise ControlError(f"{label} must be above 0")
    if template == "dc_motor_speed":      # J w' = -b w + K i,  L i' = -K w - R i + v
        A = [[-p["b"] / p["J"], p["K"] / p["J"]], [-p["K"] / p["L"], -p["R"] / p["L"]]]
        return StateSpace(np.array(A), np.array([[0.0], [1 / p["L"]]]), np.array([[1.0, 0.0]]), np.zeros((1, 1)), ["speed", "current"]), unit, 0.0
    if template == "dc_motor_position":
        A = [[0, 1, 0], [0, -p["b"] / p["J"], p["K"] / p["J"]], [0, -p["K"] / p["L"], -p["R"] / p["L"]]]
        return StateSpace(np.array(A, dtype=float), np.array([[0.0], [0.0], [1 / p["L"]]]), np.array([[1.0, 0.0, 0.0]]), np.zeros((1, 1)),
                          ["angle", "speed", "current"]), unit, 0.0
    if template == "mass_spring_damper":
        A = [[0, 1], [-p["k"] / p["m"], -p["c"] / p["m"]]]
        return StateSpace(np.array(A, dtype=float), np.array([[0.0], [1 / p["m"]]]), np.array([[1.0, 0.0]]), np.zeros((1, 1)), ["position", "velocity"]), unit, 0.0
    if template == "double_integrator":
        return StateSpace(np.array([[0.0, 1.0], [0.0, 0.0]]), np.array([[0.0], [1 / p["m"]]]), np.array([[1.0, 0.0]]), np.zeros((1, 1)), ["position", "velocity"]), unit, 0.0
    if template == "first_order":
        return StateSpace(np.array([[-1 / p["tau"]]]), np.array([[p["K"] / p["tau"]]]), np.array([[1.0]]), np.zeros((1, 1)), ["output"]), unit, 0.0
    if template == "second_order":
        wn, z = p["wn"], p["zeta"]
        return StateSpace(np.array([[0, 1], [-wn * wn, -2 * z * wn]]), np.array([[0.0], [p["K"] * wn * wn]]), np.array([[1.0, 0.0]]),
                          np.zeros((1, 1)), ["output", "rate"]), unit, 0.0
    if template == "pmsm_speed":           # Lq iq' = vq − R iq − p ψ ω,  J ω' = 1.5 p ψ iq − b ω
        kt, ke = 1.5 * p["p"] * p["psi"], p["p"] * p["psi"]
        A = [[-p["b"] / p["J"], kt / p["J"]], [-ke / p["Lq"], -p["R"] / p["Lq"]]]
        return StateSpace(np.array(A), np.array([[0.0], [1 / p["Lq"]]]), np.array([[1.0, 0.0]]), np.zeros((1, 1)), ["speed", "iq"]), unit, 0.0
    if template == "pmsm_current":         # the q current loop's plant: the back-EMF a slow disturbance
        return StateSpace(np.array([[-p["R"] / p["Lq"]]]), np.array([[1 / p["Lq"]]]), np.array([[1.0]]), np.zeros((1, 1)), ["iq"]), unit, 0.0
    if template == "bldc_speed":           # two phases in series at a time: 2R, 2L, 2 ke
        R2, L2, K2 = 2 * p["R"], 2 * p["L"], 2 * p["ke"]
        A = [[-p["b"] / p["J"], K2 / p["J"]], [-K2 / L2, -R2 / L2]]
        return StateSpace(np.array(A), np.array([[0.0], [1 / L2]]), np.array([[1.0, 0.0]]), np.zeros((1, 1)), ["speed", "current"]), unit, 0.0
    if template == "induction_speed_vf":   # small slip: T' = (1.5 p ψ²/Rr (2π f − p ω) − T)/τ,  J ω' = T − b ω
        ks = 1.5 * p["p"] * p["psi"] ** 2 / p["Rr"]
        A = [[-p["b"] / p["J"], 1 / p["J"]], [-ks * p["p"] / p["tau"], -1 / p["tau"]]]
        return StateSpace(np.array(A), np.array([[0.0], [ks * 2 * np.pi / p["tau"]]]), np.array([[1.0, 0.0]]), np.zeros((1, 1)),
                          ["speed", "torque"]), unit, 0.0
    if template == "lra_displacement":     # m x'' = kf i − c x' − k x,  L i' = v − R i − kf x' (L = 0: i = (v − kf x')/R)
        k, c = p["m"] * (2 * np.pi * p["f"]) ** 2, p["m"] * 2 * np.pi * p["f"] / p["Q"]
        if p["L"] == 0:
            A = [[0, 1], [-k / p["m"], -(c + p["kf"] ** 2 / p["R"]) / p["m"]]]
            return StateSpace(np.array(A, dtype=float), np.array([[0.0], [p["kf"] / (p["R"] * p["m"])]]), np.array([[1.0, 0.0]]),
                              np.zeros((1, 1)), ["position", "velocity"]), unit, 0.0
        A = [[0, 1, 0], [-k / p["m"], -c / p["m"], p["kf"] / p["m"]], [0, -p["kf"] / p["L"], -p["R"] / p["L"]]]
        return StateSpace(np.array(A, dtype=float), np.array([[0.0], [0.0], [1 / p["L"]]]), np.array([[1.0, 0.0, 0.0]]), np.zeros((1, 1)),
                          ["position", "velocity", "current"]), unit, 0.0
    if template == "ultrasonic_speed":     # about f0: a' = (g Δf − a)/τa (g the resonance curve's slope), J ω' = T_max a − (T_max/ω_max) ω
        from .motors import UltrasonicMotor
        usm = UltrasonicMotor(resonance=p["fr"], q=p["Q"], softening=p["kappa"], speed_max=p["wmax"], torque_max=p["Tmax"], inertia=p["J"])
        peak = usm.peak()
        if p["f0"] <= peak:
            raise ControlError(f"the working frequency must be above the speed's peak at {peak:.6g} Hz (below it the motor pulls out)")
        df = p["fr"] / p["Q"] * 1e-3
        slope = (max(usm.roots(p["f0"] + df)) - max(usm.roots(p["f0"] - df))) / (2 * df)
        c = p["Tmax"] / p["wmax"]
        A = [[-1 / usm.tau, 0.0], [p["Tmax"] / p["J"], -c / p["J"]]]
        return StateSpace(np.array(A), np.array([[slope / usm.tau], [0.0]]), np.array([[0.0, 1.0]]), np.zeros((1, 1)),
                          ["amplitude", "speed"]), unit, 0.0
    # fopdt: the lag here, the dead time as whole samples once discrete
    return StateSpace(np.array([[-1 / p["tau"]]]), np.array([[p["K"] / p["tau"]]]), np.array([[1.0]]), np.zeros((1, 1)), ["output"]), unit, max(0.0, p["theta"])


def measures(spec: dict[str, Any]) -> str:
    """Whether the plant's output is a position or a speed (what an encoder on it reads: the output, or its integral)."""
    if spec.get("measures") in ("position", "speed"):
        return str(spec["measures"])
    if spec.get("motor"):
        from .motors import preset
        kind, parameters = preset(str(spec["motor"]))
        return "position" if kind == "vibration" and parameters.get("kind") == "lra" else "speed"
    if spec.get("actuator") or spec.get("template", "dc_motor_speed" if (spec.get("kind") or "template") == "template" else "") in SPEED_TEMPLATES:
        return "speed"
    return "position"


def from_actuator(actuator_id: str) -> dict[str, Any]:
    """A DC motor template from an actuator of the actuator designer: R = V/I_stall, K = T_stall/I_stall."""
    from .boardkit import actuators
    path = actuators.path_of(actuator_id)
    if path is None:
        raise ControlError(f"no actuator {actuator_id!r}")
    doc = actuators.read(path)
    p = actuators.plant_parameters(doc)
    if p["linear"]:
        raise ControlError("a linear actuator: use its rotary motor, or a mass, spring and damper")
    R = p["voltage"] / p["stall_current"]
    K = p["stall_effort"] / p["stall_current"]
    return {"kind": "template", "template": "dc_motor_speed",
            "parameters": {"J": p["inertia"], "b": max(p["friction"], 1e-9), "K": K, "R": R, "L": max(R * 1e-4, 1e-6)},
            "limits": [-p["voltage"], p["voltage"]], "from": doc["name"]}


def from_motor(key: str, operating: float | None = None, load: float = 0.0) -> dict[str, Any]:
    """The plant of a motor preset (motors.py): its speed loop (an LRA: its travel), with its supply as the limits. A
    BLDC or induction motor's is identified from its full model at the ``operating`` command (a duty; a frequency in Hz)
    and ``load``, which takes in the commutation and the slip; the others have exact templates."""
    from . import motors
    try:
        if key in motors.PRESETS and motors.PRESETS[key][0] in motors.OPERATING:
            found = motors.identify(key, operating, float(load or 0.0))
            return {**found, "from": motors.PRESETS[key][1]}
        found = motors.control_template(key)
    except ValueError as error:
        raise ControlError(str(error)) from None
    return {"kind": "template", **found, "from": motors.PRESETS[key][1]}


# --- discrete time ----------------------------------------------------------------------------------------------------

def expm(M: np.ndarray) -> np.ndarray:
    """Matrix exponential: scaling and squaring with a degree-8 Padé approximant."""
    n = M.shape[0]
    if n == 0:
        return np.zeros((0, 0))
    norm = np.linalg.norm(M, 1)
    s = max(0, int(math.ceil(math.log2(norm / 0.5))) if norm > 0.5 else 0)
    A = M / (2 ** s)
    c = [1.0]
    q = 8
    for k in range(1, q + 1):
        c.append(c[-1] * (q - k + 1) / (k * (2 * q - k + 1)))
    X = np.eye(n); N = np.eye(n); Dm = np.eye(n)
    for k in range(1, q + 1):
        X = A @ X
        N = N + c[k] * X
        Dm = Dm + ((-1) ** k) * c[k] * X
    E = np.linalg.solve(Dm, N)
    for _ in range(s):
        E = E @ E
    return E


def c2d(model: StateSpace, Ts: float, method: str = "zoh") -> StateSpace:
    if Ts <= 0:
        raise ControlError("the sample time must be above 0")
    n = model.n
    if method == "tustin":
        I = np.eye(n)
        M = np.linalg.inv(I - model.A * Ts / 2)
        Ad = M @ (I + model.A * Ts / 2)
        Bd = M @ model.B * Ts
        Cd = model.C @ M
        Dd = model.D + model.C @ M @ model.B * Ts / 2
        return StateSpace(Ad, Bd, Cd, Dd, list(model.states), Ts)
    big = np.zeros((n + 1, n + 1))
    big[:n, :n], big[:n, n:] = model.A, model.B
    E = expm(big * Ts)
    return StateSpace(E[:n, :n], E[:n, n:], model.C.copy(), model.D.copy(), list(model.states), Ts)


def add_delay(model: StateSpace, samples: int) -> StateSpace:
    """The output delayed by whole samples (a dead time), as extra states."""
    if samples <= 0:
        return model
    n, d = model.n, samples
    A = np.zeros((n + d, n + d))
    A[:n, :n] = model.A
    A[n, :n] = model.C[0]                    # first delay state takes the output
    for k in range(1, d):
        A[n + k, n + k - 1] = 1.0
    B = np.zeros((n + d, 1)); B[:n] = model.B; B[n, 0] = model.D[0, 0]
    C = np.zeros((1, n + d)); C[0, -1] = 1.0
    return StateSpace(A, B, C, np.zeros((1, 1)), list(model.states) + [f"delay{k + 1}" for k in range(d)], model.Ts)


# --- design -----------------------------------------------------------------------------------------------------------

def dare(A: np.ndarray, B: np.ndarray, Q: np.ndarray, R: np.ndarray, iterations: int = 200) -> np.ndarray:
    """The stabilising solution of P = Q + A'PA - A'PB (R + B'PB)^-1 B'PA, by the structure-preserving doubling
    algorithm (quadratic convergence)."""
    G = B @ np.linalg.solve(R, B.T)
    Ak, Gk, Hk = A.copy(), G.copy(), Q.copy()
    I = np.eye(A.shape[0])
    for _ in range(iterations):
        W = I + Gk @ Hk
        V1 = np.linalg.solve(W, Ak)
        V2 = np.linalg.solve(W, Gk)
        G_next = Gk + Ak @ V2 @ Ak.T
        H_next = Hk + V1.T @ Hk @ Ak
        A_next = Ak @ V1
        done = np.linalg.norm(H_next - Hk, 1) <= 1e-12 * max(1.0, np.linalg.norm(H_next, 1))
        Ak, Gk, Hk = A_next, G_next, H_next
        if done:
            break
    if not np.all(np.isfinite(Hk)):
        raise ControlError("the Riccati equation has no solution: is the plant stabilisable with these weights?")
    return (Hk + Hk.T) / 2


def lqr(A: np.ndarray, B: np.ndarray, Q: np.ndarray, R: np.ndarray) -> np.ndarray:
    P = dare(A, B, Q, R)
    return np.linalg.solve(R + B.T @ P @ B, B.T @ P @ A)


def kalman_gain(A: np.ndarray, C: np.ndarray, Qn: np.ndarray, Rn: np.ndarray) -> np.ndarray:
    """The predictor gain L of x[k+1] = A x + B u + L (y - C x - D u), from the noises' covariances."""
    P = dare(A.T, C.T, Qn, Rn)
    return A @ P @ C.T @ np.linalg.inv(C @ P @ C.T + Rn)


def place(A: np.ndarray, B: np.ndarray, poles: list[complex]) -> np.ndarray:
    """Ackermann's formula: K so that A - B K has these poles (one input)."""
    n = A.shape[0]
    if len(poles) != n:
        raise ControlError(f"give {n} poles, one a state (complex ones in pairs)")
    ctrb = np.hstack([np.linalg.matrix_power(A, k) @ B for k in range(n)])
    if np.linalg.matrix_rank(ctrb) < n:
        raise ControlError("the plant is not controllable: its poles cannot all be placed")
    coefficients = np.real(np.poly(poles))
    phi = sum(c * np.linalg.matrix_power(A, n - k) for k, c in enumerate(coefficients))
    e = np.zeros((1, n)); e[0, -1] = 1.0
    return e @ np.linalg.solve(ctrb, phi)


def fopdt_fit(model: StateSpace) -> dict[str, float]:
    """Gain, time constant and dead time of the plant's step response (the 28 % / 63 % method)."""
    poles = np.linalg.eigvals(model.A) if model.n else np.array([])
    if np.any(np.real(poles) >= -1e-12):
        raise ControlError("IMC tuning needs a stable plant (all poles left of the axis)")
    gain = float((model.D - model.C @ np.linalg.solve(model.A, model.B))[0, 0])
    if abs(gain) < 1e-15:
        raise ControlError("the plant's static gain is 0: IMC tuning needs a plant that settles somewhere else")
    slow = 1 / float(np.min(np.abs(np.real(poles))))
    horizon = 12 * slow
    t = np.linspace(0, horizon, 6001)
    d = c2d(model, t[1] - t[0])
    x = np.zeros((model.n, 1)); y = np.empty(t.size)
    for k in range(t.size):
        y[k] = float((d.C @ x + d.D)[0, 0])
        x = d.A @ x + d.B
    y = y / gain
    t28 = float(t[np.argmax(y >= 0.283)])
    t63 = float(t[np.argmax(y >= 0.632)])
    tau = max(1.5 * (t63 - t28), 1e-9)
    theta = max(t63 - tau, 0.0)
    return {"K": gain, "tau": tau, "theta": theta}


IMC = {"aggressive": 0.1, "moderate": 0.8, "conservative": 2.0}     # closed-loop time constant λ / θ (λ ≥ 0.1 τ)


def imc_pid(fit: dict[str, float], mode: str) -> dict[str, float]:
    """PID gains from the IMC rules for a first order plus dead time plant (Rivera, Morari & Skogestad)."""
    K, tau, theta = fit["K"], fit["tau"], fit["theta"]
    lam = max(IMC.get(mode, 0.8) * max(theta, 1e-9), {"aggressive": 0.1, "moderate": 0.5, "conservative": 1.0}.get(mode, 0.5) * tau)
    Kc = (tau + theta / 2) / (K * (lam + theta / 2))
    Ti = tau + theta / 2
    Td = tau * theta / (2 * tau + theta) if theta > 0 else 0.0
    return {"kp": Kc, "ki": Kc / Ti, "kd": Kc * Td, "lambda": lam}


@dataclass
class Controller:
    """One discrete state space from [r, y] to u; ``integrators`` are the states that integrate (anti-windup)."""
    A: np.ndarray
    B: np.ndarray
    C: np.ndarray
    D: np.ndarray
    integrators: list[int]
    states: list[str]
    Ts: float
    kind: str
    gains: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"A": self.A.tolist(), "B": self.B.tolist(), "C": self.C.tolist(), "D": self.D.tolist(), "integrators": self.integrators,
                "states": self.states, "Ts": self.Ts, "kind": self.kind, "gains": self.gains}


def pid_controller(kp: float, ki: float, kd: float, N: float, Ts: float, setpoint_weight: float = 1.0) -> Controller:
    """u = kp (b r - y) + ki ∫(r - y) + kd d/dt(-y) filtered at N/Ts... in its discrete form: the integral by forward
    Euler (the command does not depend on the error's integral of this very sample), the derivative on the measurement
    with the first-order filter Td/N (backward Euler), so a step of the reference does not kick."""
    if Ts <= 0:
        raise ControlError("the sample time must be above 0")
    Td = kd / kp if kp else 0.0
    Tf = Td / N if N > 0 and Td > 0 else 0.0
    a = Tf / (Tf + Ts) if Tf > 0 else 0.0
    # states: [integral of the error, the filtered derivative's memory]
    # derivative term: d[k] = a d[k-1] - kd (1-a)/Ts (y[k] - y[k-1]); keep m = a d - kd (1-a)/Ts * (-y) ... written as
    # d[k] = w[k] - c y[k], w[k+1] = a w[k] + (c a ... ) solved below
    c = kd * (1 - a) / Ts if kd else 0.0
    # d[k] = a d[k-1] - c (y[k] - y[k-1]).  With w[k] = d[k] + c y[k]:  w[k+1] = a w[k] + c (1 - a) y[k]... check:
    # d[k+1] + c y[k+1] = a d[k] - c y[k+1] + c y[k] + c y[k+1] = a (w[k] - c y[k]) + c y[k] = a w[k] + c (1 - a) y[k]
    A = np.array([[1.0, 0.0], [0.0, a]])
    B = np.array([[Ts, -Ts], [0.0, c * (1 - a)]])
    C = np.array([[ki, 1.0]])
    D = np.array([[kp * setpoint_weight, -kp - c]])
    return Controller(A, B, C, D, [0], ["integral", "derivative"], Ts, "pid",
                      {"kp": kp, "ki": ki, "kd": kd, "N": N, "b": setpoint_weight})


def state_feedback(model: StateSpace, K: np.ndarray, Ki: float | None, L: np.ndarray | None, kind: str, gains: dict[str, Any]) -> Controller:
    """u = -K x̂ - Ki xi (+ a reference gain without an integrator), x̂ from a predictor-form estimator with gain L
    (None: the measurement is the whole state, C = I is not possible with one output, so only when n == 1)."""
    A, B, Cp, Dp, Ts = model.A, model.B, model.C, model.D, model.Ts
    n = model.n
    if L is None:
        if n != 1:                                    # no estimator: one state, measured
            raise ControlError("with one measurement the state comes from an estimator")
        # x = y / C directly: a static controller
        Kx = K / Cp[0, 0]
        if Ki is None:
            Nbar = _reference_gain(model, K)
            return Controller(np.zeros((0, 0)), np.zeros((0, 2)), np.zeros((1, 0)), np.array([[Nbar, -float(Kx[0, 0])]]), [], [], Ts, kind, gains)
        return Controller(np.array([[1.0]]), np.array([[Ts, -Ts]]), np.array([[-Ki]]), np.array([[0.0, -float(Kx[0, 0])]]), [0], ["integral"], Ts, kind, gains)
    # x̂[k+1] = A x̂ + B u + L (y - C x̂ - D u);  u = -K x̂ - Ki xi + Nbar r;  xi[k+1] = xi + Ts (r - y)
    Nbar = 0.0 if Ki is not None else _reference_gain(model, K)
    ki = 0.0 if Ki is None else Ki
    Acl = np.zeros((n + 1, n + 1))
    BK = (B - L @ Dp)
    Acl[:n, :n] = A - L @ Cp - BK @ K
    Acl[:n, n:] = -BK * ki
    Acl[n, n] = 1.0
    Bcl = np.zeros((n + 1, 2))
    Bcl[:n, 0:1] = BK * Nbar
    Bcl[:n, 1:2] = L
    Bcl[n, 0], Bcl[n, 1] = Ts, -Ts
    Ccl = np.hstack([-K, [[-ki]]])
    Dcl = np.array([[Nbar, 0.0]])
    if Ki is None:                                    # no integrator: drop its state
        return Controller(Acl[:n, :n], Bcl[:n], Ccl[:, :n], Dcl, [], [f"{s} (estimate)" for s in model.states], Ts, kind, gains)
    return Controller(Acl, Bcl, Ccl, Dcl, [n], [f"{s} (estimate)" for s in model.states] + ["integral"], Ts, kind, gains)


def _reference_gain(model: StateSpace, K: np.ndarray) -> float:
    """The static gain that makes y = r in steady state for u = -K x + N r."""
    n = model.n
    M = np.eye(n) - (model.A - model.B @ K)
    try:
        dc = float(((model.C - model.D @ K) @ np.linalg.solve(M, model.B) + model.D)[0, 0])
    except np.linalg.LinAlgError:
        return 0.0
    return 1.0 / dc if abs(dc) > 1e-12 else 0.0


def design(plant_d: StateSpace, spec: dict[str, Any], plant_c: StateSpace | None = None) -> Controller:
    kind = str(spec.get("kind") or "pid")
    Ts = plant_d.Ts
    if kind == "pid":
        gains = {k: float(spec.get(k, d)) for k, d in (("kp", 1.0), ("ki", 0.0), ("kd", 0.0), ("N", 10.0), ("b", 1.0))}
        return pid_controller(gains["kp"], gains["ki"], gains["kd"], gains["N"], Ts, gains["b"])
    n = plant_d.n
    estimator = spec.get("estimator") or {}
    q_noise = float(estimator.get("process", 1.0)); r_noise = float(estimator.get("measurement", 0.01))
    if q_noise <= 0 or r_noise <= 0:
        raise ControlError("the estimator's noise levels must be above 0")
    L = kalman_gain(plant_d.A, plant_d.C, q_noise * np.eye(n), np.array([[r_noise]])) if n > 1 or abs(plant_d.C[0, 0]) < 1e-12 else None
    if kind in ("lqr", "lqi"):
        q = spec.get("q") or [1.0] * n
        q = [float(v) for v in (q if isinstance(q, list) else [q])][:n] + [1.0] * max(0, n - len(q if isinstance(q, list) else [q]))
        r = float(spec.get("r", 1.0))
        if r <= 0 or any(v < 0 for v in q):
            raise ControlError("the weights: R above 0, Q at least 0")
        if kind == "lqr":
            K = lqr(plant_d.A, plant_d.B, np.diag(q), np.array([[r]]))
            return state_feedback(plant_d, K, None, L, kind, {"K": K.tolist(), "L": None if L is None else L.tolist(), "q": q, "r": r})
        qi = float(spec.get("qi", 1.0))
        Aa = np.block([[plant_d.A, np.zeros((n, 1))], [-plant_d.C * Ts, np.ones((1, 1))]])
        Ba = np.vstack([plant_d.B, -plant_d.D * Ts])
        Ka = lqr(Aa, Ba, np.diag(q + [qi]), np.array([[r]]))
        K, Ki = Ka[:, :n], float(Ka[0, n])
        # the augmented state is the integral of -y·Ts; the controller's integrates (r - y)·Ts: the same state for r = 0
        return state_feedback(plant_d, K, Ki, L, kind, {"K": K.tolist(), "Ki": Ki, "L": None if L is None else L.tolist(), "q": q, "qi": qi, "r": r})
    if kind == "place":
        poles = [complex(str(p).replace(" ", "").replace("i", "j")) for p in (spec.get("poles") or [])]
        if spec.get("continuous_poles", True):
            poles = [complex(np.exp(p * Ts)) for p in poles]
        K = np.real(place(plant_d.A, plant_d.B, poles))
        return state_feedback(plant_d, K, None, L, kind, {"K": K.tolist(), "L": None if L is None else L.tolist(), "poles": [str(p) for p in spec.get("poles") or []]})
    raise ControlError(f"no controller {kind!r}: pid, lqr, lqi or place")


# --- analysis ---------------------------------------------------------------------------------------------------------

def _freq(A: np.ndarray, B: np.ndarray, C: np.ndarray, D: np.ndarray, z: complex) -> complex:
    n = A.shape[0]
    if n == 0:
        return complex(D[0, 0])
    return complex((C @ np.linalg.solve(z * np.eye(n) - A, B) + D)[0, 0])


def loop(plant_d: StateSpace, ctrl: Controller, points: int = 300) -> dict[str, Any]:
    """The loop broken at the plant's input, L(z) = -Cy(z) P(z), over frequency; the margins from it."""
    Ts = plant_d.Ts
    nyquist = math.pi / Ts
    w = np.logspace(math.log10(nyquist) - 5, math.log10(nyquist * 0.999), points)
    out = []
    for wk in w:
        z = complex(math.cos(wk * Ts), math.sin(wk * Ts))
        P = _freq(plant_d.A, plant_d.B, plant_d.C, plant_d.D, z)
        Cy = _freq(ctrl.A, ctrl.B[:, 1:2], ctrl.C, ctrl.D[:, 1:2], z)
        out.append(-Cy * P)
    L = np.array(out)
    mag = 20 * np.log10(np.maximum(np.abs(L), 1e-300))
    phase = np.unwrap(np.angle(L)) * 180 / math.pi
    if phase.size and phase[0] > 0:                  # one branch for all: the phase near 0 or below
        phase -= 360 * math.ceil(phase[0] / 360)
    margins: dict[str, Any] = {"gain_margin_db": None, "phase_crossover": None, "phase_margin": None, "gain_crossover": None}
    at = lambda k, f, values: values[k] + f * (values[k + 1] - values[k])          # noqa: E731
    between = lambda k, f: float(w[k] * (w[k + 1] / w[k]) ** f)                    # noqa: E731
    for k in range(len(w) - 1):
        if margins["gain_crossover"] is None and (mag[k] >= 0 > mag[k + 1]):        # |L| falls through 1
            f = mag[k] / (mag[k] - mag[k + 1])
            pm = (at(k, f, phase) + 180) % 360
            margins.update(gain_crossover=between(k, f), phase_margin=float(pm - 360 if pm > 180 else pm))
        band = math.floor((phase[k] + 180) / 360), math.floor((phase[k + 1] + 180) / 360)
        if margins["phase_crossover"] is None and band[0] != band[1]:               # the phase passes an odd multiple of 180°
            edge = 360 * max(band) - 180
            f = (phase[k] - edge) / (phase[k] - phase[k + 1])
            margins.update(phase_crossover=between(k, f), gain_margin_db=float(-at(k, f, mag)))
    return {"w": w.tolist(), "mag": mag.tolist(), "phase": phase.tolist(), **margins}


def closed_loop(plant_d: StateSpace, ctrl: Controller) -> np.ndarray:
    """The closed loop's state matrix (plant and controller, unsaturated)."""
    n, m = plant_d.n, ctrl.A.shape[0]
    Dy = ctrl.D[0, 1]
    den = 1 - Dy * plant_d.D[0, 0]
    if abs(den) < 1e-12:
        raise ControlError("an algebraic loop: the controller and the plant both pass the signal straight through")
    # u = Cc xc + Dr r + Dy y,  y = Cp x + Dp u  =>  u = (Cc xc + Dy Cp x + Dr r) / den
    Ux = Dy * plant_d.C / den; Uc = ctrl.C / den
    Y_x = plant_d.C + plant_d.D @ Ux
    Y_c = plant_d.D @ Uc
    top = np.hstack([plant_d.A + plant_d.B @ Ux, plant_d.B @ Uc])
    bottom = np.hstack([ctrl.B[:, 1:2] @ Y_x, ctrl.A + ctrl.B[:, 1:2] @ Y_c])
    return np.vstack([top, bottom]) if m else top


def sensed(model: StateSpace, discrete: StateSpace, sensor: dict[str, Any], measures: str, dead_time: float = 0.0) -> StateSpace:
    """The discrete plant as the controller sees it through an encoder: its speed estimate (difference, filter or PLL;
    the edge period as the difference) and its read delay, for the margins and poles. The counts' steps are not
    linear: only the step test has them."""
    Ts = discrete.Ts
    nz = discrete.n
    if measures == "speed":
        if dead_time or model.n != nz:              # with a dead time: the angle a sample from the delayed output
            M, N = discrete.C * Ts, discrete.D * Ts
        else:                                       # exactly: the output's integral over the sample
            n = model.n
            big = np.zeros((n + 2, n + 2))
            big[:n, :n], big[:n, n + 1:], big[n, :n], big[n, n + 1:] = model.A, model.B, model.C, model.D
            E = expm(big * Ts)
            M, N = E[n:n + 1, :n], E[n:n + 1, n + 1:]
        Ad, Bd = discrete.A, discrete.B
        method = sensor.get("speed", "difference")
        if method == "pll":
            bw = float(sensor.get("bandwidth", 200.0))
            # states [z, e, w]: e = θ − θ̂, ŷ = w + bw²·Ts·e
            A = np.zeros((nz + 2, nz + 2)); B = np.zeros((nz + 2, 1)); C = np.zeros((1, nz + 2))
            A[:nz, :nz], B[:nz] = Ad, Bd
            C[0, nz], C[0, nz + 1] = bw * bw * Ts, 1.0
            A[nz, :nz] = M[0]; B[nz, 0] = N[0, 0]
            A[nz, nz] = 1 - 2 * bw * Ts - Ts * C[0, nz]
            A[nz, nz + 1] = -Ts
            A[nz + 1, :] = C[0]
            out = StateSpace(A, B, C, np.zeros((1, 1)), [*discrete.states, "pll error", "pll speed"], Ts)
        else:
            A = np.zeros((nz + 1, nz + 1)); B = np.zeros((nz + 1, 1)); C = np.zeros((1, nz + 1))
            A[:nz, :nz], B[:nz] = Ad, Bd
            A[nz, :nz], B[nz, 0] = M[0], N[0, 0]          # Δ[k+1]: the angle turned in the sample
            C[0, nz] = 1 / Ts
            out = StateSpace(A, B, C, np.zeros((1, 1)), [*discrete.states, "angle a sample"], Ts)
            if method == "filtered":
                a = Ts / (float(sensor.get("tau", 0.005)) + Ts)
                A2 = np.zeros((nz + 2, nz + 2)); B2 = np.zeros((nz + 2, 1)); C2 = np.zeros((1, nz + 2))
                A2[:nz + 1, :nz + 1], B2[:nz + 1] = A, B
                C2[0, nz] = a / Ts; C2[0, nz + 1] = 1 - a
                A2[nz + 1, :] = C2[0]
                out = StateSpace(A2, B2, C2, np.zeros((1, 1)), [*out.states, "filtered speed"], Ts)
    else:
        out = discrete
    latency = float(sensor.get("latency", 0.0) or 0.0)
    return add_delay(out, int(round(latency / Ts))) if latency >= Ts / 2 else out


def simulate(plant_c: StateSpace, dead_time: float, ctrl: Controller, test: dict[str, Any], substeps: int = 10,
             sensor: dict[str, Any] | None = None, measures: str = "position") -> dict[str, Any]:
    """The closed loop over time: the plant continuous (exact between samples, ``substeps`` points a sample), the
    controller sampled with its command held, saturated and with its integrators stopped while saturated.

    With a ``sensor`` (an encoder, encoders.py) the controller gets what the encoder reports instead of the output:
    the measured position when the output is a position, the speed estimate when it is a speed (``measures``; the
    encoder's angle is then the output's integral). The encoder is read at every substep, so its edges have their
    times."""
    Ts = ctrl.Ts
    duration = float(test.get("duration") or 0) or 40 * Ts
    steps = int(min(round(duration / Ts), 20000))
    r_step, r_at = float(test.get("reference", 1.0)), float(test.get("reference_at", 0.0))
    d_step, d_at = float(test.get("disturbance", 0.0)), float(test.get("disturbance_at", duration / 2))
    noise = float(test.get("noise", 0.0))
    lo, hi = (list(test.get("limits") or []) + [None, None])[:2]
    lo = None if lo in (None, "") else float(lo); hi = None if hi in (None, "") else float(hi)
    rng = np.random.default_rng(int(test.get("seed", 1)))
    fine = c2d(plant_c, Ts / substeps)
    delay = int(round(dead_time / Ts))
    buffer = [0.0] * delay
    x = np.zeros((plant_c.n, 1)); xc = np.zeros((ctrl.A.shape[0], 1))
    rows = []
    sat = 0
    encoder = None
    if sensor:
        from .encoders import Encoder
        encoder = Encoder(sensor)
        angle = 0.0
        reading = encoder.read(0.0, 0.0)
    held = 0.0                                       # the delayed output between samples (for the encoder)
    for k in range(steps + 1):
        t = k * Ts
        r = r_step if t >= r_at - 1e-12 else 0.0
        d = d_step if t >= d_at - 1e-12 else 0.0
        y_true = float((plant_c.C @ x)[0, 0])
        if delay:
            buffer.append(y_true); y_true = buffer.pop(0)
        held = y_true
        if encoder is not None:
            seen = encoder.speed(reading, t, Ts) if measures == "speed" else reading.position
        else:
            seen = y_true
        y = seen + (noise * rng.standard_normal() if noise else 0.0)
        e = np.array([[r], [y]])
        raw = float((ctrl.C @ xc + ctrl.D @ e)[0, 0])
        u = raw
        if hi is not None and u > hi:
            u = hi
        if lo is not None and u < lo:
            u = lo
        saturated = u != raw
        sat += saturated
        rows.append([round(t, 9), r, y_true, u, d, y])
        x_next = ctrl.A @ xc + ctrl.B @ e
        if saturated and ctrl.integrators:          # anti-windup: the integrators hold while the command is clamped
            for i in ctrl.integrators:
                pushes = (raw > u and (ctrl.C[0, i] * (x_next[i, 0] - xc[i, 0])) > 0) or (raw < u and (ctrl.C[0, i] * (x_next[i, 0] - xc[i, 0])) < 0)
                if pushes:
                    x_next[i, 0] = xc[i, 0]
        xc = x_next
        if k < steps:
            h = Ts / substeps
            for j in range(substeps):
                y0 = held if delay else float((plant_c.C @ x)[0, 0])
                x = fine.A @ x + fine.B * (u + d)
                if encoder is not None:
                    y1 = held if delay else float((plant_c.C @ x)[0, 0])
                    angle = angle + (y0 + y1) / 2 * h if measures == "speed" else y1
                    reading = encoder.read(angle, t + (j + 1) * h)
    data = np.array(rows)
    return {"columns": ["t", "r", "y", "u", "d", "ym"], "rows": data.tolist(), "metrics": metrics(data, r_at, r_step, d_at if d_step else None),
            "saturated": sat / max(1, len(rows))}


def metrics(data: np.ndarray, r_at: float, r_step: float, d_at: float | None) -> dict[str, Any]:
    t, y, u = data[:, 0], data[:, 2], data[:, 3]
    end = d_at if d_at is not None and d_at > r_at else t[-1] + 1
    seg = (t >= r_at) & (t < end)
    ts, ys = t[seg], y[seg]
    out: dict[str, Any] = {"peak_u": float(np.max(np.abs(u))) if u.size else 0.0}
    if not r_step or ys.size < 3:
        return out
    rel = ys / r_step
    out["overshoot"] = float(max(0.0, (np.max(rel) - 1) * 100))
    above10 = np.argmax(rel >= 0.1) if np.any(rel >= 0.1) else None
    above90 = np.argmax(rel >= 0.9) if np.any(rel >= 0.9) else None
    out["rise_time"] = float(ts[above90] - ts[above10]) if above10 is not None and above90 is not None else None
    outside = np.nonzero(np.abs(rel - 1) > 0.02)[0]
    out["settling_time"] = (float(ts[outside[-1] + 1] - r_at) if outside.size and outside[-1] + 1 < ts.size else None) if outside.size else 0.0
    out["steady_error"] = float(r_step - ys[-1])
    out["iae"] = float(np.sum(np.abs(r_step - ys)) * (t[1] - t[0]))
    if d_at is not None:
        after = t >= d_at
        out["disturbance_peak"] = float(np.max(np.abs(y[after] - r_step))) if np.any(after) else None
    return out


def describe(model: StateSpace) -> dict[str, Any]:
    n = model.n
    poles = np.linalg.eigvals(model.A) if n else np.array([])
    ctrb = np.hstack([np.linalg.matrix_power(model.A, k) @ model.B for k in range(n)]) if n else np.zeros((0, 0))
    obsv = np.vstack([model.C @ np.linalg.matrix_power(model.A, k) for k in range(n)]) if n else np.zeros((0, 0))
    stable = bool(np.all(np.abs(poles) < 1 - 1e-12)) if model.Ts else bool(np.all(np.real(poles) < -1e-12))
    return {"poles": [[float(p.real), float(p.imag)] for p in poles], "stable": stable,
            "controllable": bool(n == 0 or np.linalg.matrix_rank(ctrb) == n), "observable": bool(n == 0 or np.linalg.matrix_rank(obsv) == n)}


# --- the whole of it --------------------------------------------------------------------------------------------------

def analyse(doc: dict[str, Any]) -> dict[str, Any]:
    """Everything the Control workspace shows of a design: {plant, discrete, controller, loop, closed, step, findings}."""
    findings: list[dict[str, str]] = []
    spec = dict(doc.get("plant") or {})
    if spec.get("actuator"):
        found = from_actuator(str(spec["actuator"]))
        spec = {**found, **{k: v for k, v in spec.items() if k not in ("kind", "template", "parameters")}}
    elif spec.get("motor"):
        operating = spec.get("operating")
        found = from_motor(str(spec["motor"]), None if operating in (None, "") else float(operating), float(spec.get("load") or 0.0))
        spec = {**found, **{k: v for k, v in spec.items() if k not in ("kind", "template", "parameters", "operating", "load")}}
        if found.get("identified"):
            i = found["identified"]
            findings.append({"level": "warning" if i["error"] > 0.05 else "info", "message":
                             f"the motor's plant is identified at {i['command']} {i['operating']:g} and {i['load']:g} N·m "
                             f"({i['speed'] * 60 / 6.283185307179586:.0f} rpm): it fits the full model's step to {i['error'] * 100:.1f} % "
                             "of its change; far from that point the loop differs"})
    model, unit, dead_time = plant(spec)
    Ts = float(doc.get("sample_time") or 0.01)
    method = str(doc.get("method") or "zoh")
    if model.n == 0:
        raise ControlError("the plant has no dynamics (a constant gain): nothing to control over time")
    poles_c = np.linalg.eigvals(model.A)
    fastest = float(np.max(np.abs(poles_c))) if poles_c.size else 0.0
    if fastest * Ts > 1.5:
        findings.append({"level": "warning", "message": f"the plant's fastest pole ({fastest:.3g} rad/s) is fast for Ts = {Ts:g} s: sample at least {fastest / 1.5:.3g}× a second faster or accept it is not seen"})
    discrete = add_delay(c2d(model, Ts, method), int(round(dead_time / Ts)))
    if dead_time and abs(dead_time / Ts - round(dead_time / Ts)) > 1e-6:
        findings.append({"level": "info", "message": f"the dead time is rounded to {round(dead_time / Ts)} samples"})
    ctrl_spec = dict(doc.get("controller") or {"kind": "pid"})
    tuned = None
    if ctrl_spec.get("kind") == "pid" and ctrl_spec.get("tune"):
        fit = fopdt_fit(model)
        fit["theta"] += dead_time
        tuned = {**fit, **imc_pid(fit, str(ctrl_spec["tune"]))}
        ctrl_spec.update(kp=tuned["kp"], ki=tuned["ki"], kd=tuned["kd"])
    ctrl = design(discrete, ctrl_spec, model)
    sensor_spec = doc.get("sensor") or {}
    seen_plant = discrete
    if sensor_spec and sensor_spec.get("kind", sensor_spec.get("preset")) not in (None, "", "none"):
        from . import encoders
        seen_plant = sensed(model, discrete, encoders.normal(sensor_spec), measures(spec), dead_time)
    closed = closed_loop(seen_plant, ctrl)
    cl_poles = np.linalg.eigvals(closed)
    stable = bool(np.all(np.abs(cl_poles) < 1 - 1e-9))
    if not stable:
        findings.append({"level": "error", "message": "the closed loop is unstable: a pole is outside the unit circle"})
    plant_info = describe(model)
    if not plant_info["controllable"]:
        findings.append({"level": "warning", "message": "the plant is not controllable: some of its states the input never moves"})
    if not plant_info["observable"]:
        findings.append({"level": "warning", "message": "the plant is not observable from its output: an estimator cannot see every state"})
    test = dict(doc.get("test") or {})
    if not test.get("limits") and spec.get("limits"):
        test["limits"] = spec["limits"]
    sensor = doc.get("sensor") or {}
    measured = measures(spec)
    if sensor and sensor.get("kind", sensor.get("preset")) not in (None, "", "none"):
        from . import encoders
        sensor = encoders.normal(sensor)
        step = simulate(model, dead_time, ctrl, test, sensor=sensor, measures=measured)
        rows = np.array(step["rows"])
        fastest = float(np.max(np.abs(rows[:, 2]))) if measured == "speed" else float(np.max(np.abs(np.diff(rows[:, 2])))) / Ts
        for item in encoders.check(sensor, Ts, max_speed=fastest):
            findings.append({**item, "message": "encoder: " + item["message"]})
        findings.append({"level": "info", "message": "encoder: the margins and poles include its speed estimate and read delay "
                         "(the edge period counted as the difference); the steps of its counts only the step test has"})
        ym = rows[:, 5] - rows[:, 2]
        step["sensor"] = {**sensor, "resolution": encoders.resolution(sensor), "counts": encoders.counts_per_unit(sensor),
                          "error_rms": float(np.sqrt(np.mean(ym[1:] ** 2))) if len(ym) > 1 else 0.0, "measures": measured}
        scale = abs(float(test.get("reference", 1.0) or 0.0)) or float(np.max(np.abs(rows[:, 2]))) or 1.0
        if step["sensor"]["error_rms"] > 0.05 * scale:
            findings.append({"level": "warning", "message": f"encoder: what the controller reads is off by {step['sensor']['error_rms']:.3g} rms "
                             f"({step['sensor']['error_rms'] / scale * 100:.0f} % of the reference): the loop chases the encoder's steps. "
                             "More counts, the edge period or a PLL"})
    else:
        step = simulate(model, dead_time, ctrl, test)
    if step["saturated"] > 0.2:
        findings.append({"level": "info", "message": f"the command is at its limit {step['saturated'] * 100:.0f} % of the time: the response is limited by it, not by the gains"})
    return {"plant": {"continuous": model.as_dict(), "unit": unit, "dead_time": dead_time, **plant_info,
                      **({"from": spec["from"]} if spec.get("from") else {}),
                      **({"identified": spec["identified"]} if spec.get("identified") else {})},
            "discrete": {**discrete.as_dict(), **describe(discrete)}, "controller": ctrl.as_dict(), "tuned": tuned,
            "loop": loop(seen_plant, ctrl), "closed": {"poles": [[float(p.real), float(p.imag)] for p in cl_poles], "stable": stable},
            "step": step, "findings": findings}


# --- C code -----------------------------------------------------------------------------------------------------------

def _c_float(v: float) -> str:
    text = f"{float(v):.9g}"
    if not math.isfinite(float(v)):
        raise ControlError("a coefficient is not finite: the design has no C form")
    return (text if any(c in text for c in ".e") else text + ".0") + "f"


def _c_array(name: str, m: np.ndarray) -> str:
    values = ", ".join(_c_float(v) for v in np.asarray(m, dtype=float).ravel()) or "0.0f"
    return f"static const float {name}[{max(1, m.size)}] = {{ {values} }};"


def c_code(name: str, ctrl: Controller, limits: list[float | None] | None = None, title: str = "") -> str:
    """A C99 file with the controller: one call a sample, floats, no allocation."""
    ident = "".join(c if c.isalnum() else "_" for c in name.lower()).strip("_") or "controller"
    n = ctrl.A.shape[0]
    lo, hi = ((limits or []) + [None, None])[:2]
    lines = [f"/* {title or name}: a {ctrl.kind.upper()} controller sampled every {ctrl.Ts:g} s, made by embeddyn's Control workspace.",
             " *",
             " *   xc[k+1] = A xc[k] + B [r; y],   u[k] = C xc[k] + D [r; y]",
             " *",
             f" * Call {ident}_step(&state, reference, measurement) once every {ctrl.Ts:g} s; it returns the command.",
             " * The states that integrate stop while the command is at a limit (anti-windup). */",
             "#include <stdint.h>", "",
             f"#define {ident.upper()}_STATES {n}",
             f"#define {ident.upper()}_SAMPLE_TIME {_c_float(ctrl.Ts)}", ""]
    if n:
        lines += [_c_array(f"{ident}_A", ctrl.A), _c_array(f"{ident}_B", ctrl.B), _c_array(f"{ident}_C", ctrl.C)]
    lines += [_c_array(f"{ident}_D", ctrl.D)]
    integrating = [1 if i in ctrl.integrators else 0 for i in range(n)] or [0]
    lines += [f"static const uint8_t {ident}_integrates[{max(1, n)}] = {{ {', '.join(map(str, integrating))} }};", "",
              f"struct {ident} {{ float x[{max(1, n)}]; }};", "",
              f"static inline void {ident}_reset(struct {ident} *s)", "{",
              f"\tfor (int i = 0; i < {max(1, n)}; i++)", "\t\ts->x[i] = 0.0f;", "}", "",
              f"static inline float {ident}_step(struct {ident} *s, float r, float y)", "{",
              f"\tfloat u = {ident}_D[0] * r + {ident}_D[1] * y;"]
    if n:
        lines += [f"\tfor (int i = 0; i < {n}; i++)", f"\t\tu += {ident}_C[i] * s->x[i];"]
    lines += ["\tfloat raw = u;"]
    if hi is not None:
        lines += [f"\tif (u > {_c_float(hi)})", f"\t\tu = {_c_float(hi)};"]
    if lo is not None:
        lines += [f"\tif (u < {_c_float(lo)})", f"\t\tu = {_c_float(lo)};"]
    if n:
        lines += [f"\tfloat next[{n}];",
                  f"\tfor (int i = 0; i < {n}; i++) {{",
                  f"\t\tnext[i] = {ident}_B[2 * i] * r + {ident}_B[2 * i + 1] * y;",
                  f"\t\tfor (int j = 0; j < {n}; j++)",
                  f"\t\t\tnext[i] += {ident}_A[{n} * i + j] * s->x[j];",
                  "\t}",
                  f"\tfor (int i = 0; i < {n}; i++) {{",
                  f"\t\tfloat push = {ident}_C[i] * (next[i] - s->x[i]);",
                  f"\t\tif ({ident}_integrates[i] && ((raw > u && push > 0.0f) || (raw < u && push < 0.0f)))",
                  "\t\t\tcontinue;           /* at a limit: hold the integral */",
                  "\t\ts->x[i] = next[i];",
                  "\t}"]
    else:
        lines += ["\t(void)s;", "\t(void)raw;"]
    lines += ["\treturn u;", "}", ""]
    gains = ", ".join(f"{k} = {v:.6g}" for k, v in ctrl.gains.items() if isinstance(v, (int, float)))
    if gains:
        lines.insert(5, f" * Gains: {gains}.")
    return "\n".join(lines)


def _num(v: float, digits: int = 9) -> str:
    """A float literal valid in Rust and TypeScript (always with a point or an exponent)."""
    v = float(v)
    if not math.isfinite(v):
        raise ControlError("a coefficient is not finite: the design has no code form")
    text = f"{v:.{digits}g}"
    return text if any(c in text for c in ".e") else text + ".0"


def _header(ctrl: Controller, title: str, call: str, comment: str) -> list[str]:
    gains = ", ".join(f"{k} = {v:.6g}" for k, v in ctrl.gains.items() if isinstance(v, (int, float)))
    text = [f"{title}: a {ctrl.kind.upper()} controller sampled every {ctrl.Ts:g} s, made by embeddyn's Control workspace.", "",
            "  xc[k+1] = A xc[k] + B [r; y],   u[k] = C xc[k] + D [r; y]", "",
            f"Call {call} once every {ctrl.Ts:g} s with the reference and the measurement; it returns the command.",
            "The states that integrate hold while the command is at a limit (anti-windup)."]
    if gains:
        text.append(f"Gains: {gains}.")
    return [f"{comment}{(' ' + line) if line else ''}" for line in text]


def _parts(ctrl: Controller, digits: int = 9) -> tuple[int, list[list[str]], list[list[str]], list[str], list[str], list[bool]]:
    n = ctrl.A.shape[0]
    A = [[_num(v, digits) for v in row] for row in ctrl.A.tolist()] if n else []
    B = [[_num(v, digits) for v in row] for row in ctrl.B.tolist()] if n else []
    C = [_num(v, digits) for v in ctrl.C.ravel()] if n else []
    D = [_num(v, digits) for v in ctrl.D.ravel()]
    return n, A, B, C, D, [i in ctrl.integrators for i in range(n)]


def rust_code(name: str, ctrl: Controller, limits: list[float | None] | None = None, title: str = "") -> str:
    """A Rust module with the controller: no_std friendly (core only), f32, no allocation."""
    ident = "".join(c if c.isalnum() else "_" for c in name.lower()).strip("_") or "controller"
    if ident[0].isdigit():
        ident = "c_" + ident
    type_name = "".join(part.capitalize() for part in ident.split("_") if part) or "Controller"
    n, A, B, C, D, integ = _parts(ctrl)
    lo, hi = ((limits or []) + [None, None])[:2]
    rows = lambda m: ", ".join(f"[{', '.join(r)}]" for r in m)          # noqa: E731
    lines = _header(ctrl, title or name, f"`{type_name}::step(&mut self, reference, measurement)`", "//!")
    lines += ["", "#![allow(clippy::excessive_precision, clippy::needless_range_loop, dead_code)]", "",
              f"pub const STATES: usize = {n};", f"pub const SAMPLE_TIME: f32 = {_num(ctrl.Ts)};",
              f"pub const MIN: Option<f32> = {'None' if lo is None else f'Some({_num(lo)})'};",
              f"pub const MAX: Option<f32> = {'None' if hi is None else f'Some({_num(hi)})'};", "",
              f"const A: [[f32; {n}]; {n}] = [{rows(A)}];",
              f"const B: [[f32; 2]; {n}] = [{rows(B)}];",
              f"const C: [f32; {n}] = [{', '.join(C)}];",
              f"const D: [f32; 2] = [{', '.join(D)}];",
              f"const INTEGRATES: [bool; {n}] = [{', '.join('true' if v else 'false' for v in integ)}];", "",
              "#[derive(Clone, Copy, Debug, Default)]",
              f"pub struct {type_name} {{", f"    x: [f32; {n}],", "}", "",
              f"impl {type_name} {{",
              f"    pub const fn new() -> Self {{", f"        Self {{ x: [0.0; {n}] }}", "    }", "",
              "    pub fn reset(&mut self) {", f"        self.x = [0.0; {n}];", "    }", "",
              "    /// One sample: the reference and the measurement in, the command out.",
              "    pub fn step(&mut self, r: f32, y: f32) -> f32 {",
              "        let mut u = D[0] * r + D[1] * y;",
              "        for i in 0..STATES {", "            u += C[i] * self.x[i];", "        }",
              "        let raw = u;",
              "        if let Some(hi) = MAX {", "            if u > hi {", "                u = hi;", "            }", "        }",
              "        if let Some(lo) = MIN {", "            if u < lo {", "                u = lo;", "            }", "        }",
              f"        let mut next = [0.0f32; {n}];",
              "        for i in 0..STATES {",
              "            next[i] = B[i][0] * r + B[i][1] * y;",
              "            for j in 0..STATES {", "                next[i] += A[i][j] * self.x[j];", "            }", "        }",
              "        for i in 0..STATES {",
              "            let push = C[i] * (next[i] - self.x[i]);",
              "            if INTEGRATES[i] && ((raw > u && push > 0.0) || (raw < u && push < 0.0)) {",
              "                continue; // at a limit: the integral holds",
              "            }",
              "            self.x[i] = next[i];", "        }",
              "        u", "    }", "}", ""]
    return "\n".join(lines)


def typescript_code(name: str, ctrl: Controller, limits: list[float | None] | None = None, title: str = "") -> str:
    """A TypeScript module with the controller as a class (numbers are doubles here)."""
    ident = "".join(c if c.isalnum() else "_" for c in name.lower()).strip("_") or "controller"
    type_name = "".join(part.capitalize() for part in ident.split("_") if part) or "Controller"
    if type_name[0].isdigit():
        type_name = "C" + type_name
    n, A, B, C, D, integ = _parts(ctrl, 17)                         # doubles: every digit
    lo, hi = ((limits or []) + [None, None])[:2]
    rows = lambda m: ", ".join(f"[{', '.join(r)}]" for r in m)          # noqa: E731
    lines = ["/**", *[f" *{line[2:]}" for line in _header(ctrl, title or name, f"`{type_name.lower()}.step(reference, measurement)`", "//")], " */", "",
             f"export class {type_name} {{",
             f"  static readonly STATES = {n};", f"  static readonly SAMPLE_TIME = {_num(ctrl.Ts)};",
             f"  static readonly MIN: number | null = {'null' if lo is None else _num(lo, 17)};",
             f"  static readonly MAX: number | null = {'null' if hi is None else _num(hi, 17)};", "",
             f"  private static readonly A: readonly (readonly number[])[] = [{rows(A)}];",
             f"  private static readonly B: readonly (readonly number[])[] = [{rows(B)}];",
             f"  private static readonly C: readonly number[] = [{', '.join(C)}];",
             f"  private static readonly D: readonly number[] = [{', '.join(D)}];",
             f"  private static readonly INTEGRATES: readonly boolean[] = [{', '.join('true' if v else 'false' for v in integ)}];", "",
             f"  private x: number[] = new Array({n}).fill(0);", "",
             "  reset(): void {", "    this.x.fill(0);", "  }", "",
             "  /** One sample: the reference and the measurement in, the command out. */",
             "  step(r: number, y: number): number {",
             f"    const K = {type_name};",
             "    let u = K.D[0] * r + K.D[1] * y;",
             "    for (let i = 0; i < K.STATES; i++) u += K.C[i] * this.x[i];",
             "    const raw = u;",
             "    if (K.MAX !== null && u > K.MAX) u = K.MAX;",
             "    if (K.MIN !== null && u < K.MIN) u = K.MIN;",
             "    const next = new Array<number>(K.STATES);",
             "    for (let i = 0; i < K.STATES; i++) {",
             "      next[i] = K.B[i][0] * r + K.B[i][1] * y;",
             "      for (let j = 0; j < K.STATES; j++) next[i] += K.A[i][j] * this.x[j];",
             "    }",
             "    for (let i = 0; i < K.STATES; i++) {",
             "      const push = K.C[i] * (next[i] - this.x[i]);",
             "      if (K.INTEGRATES[i] && ((raw > u && push > 0) || (raw < u && push < 0))) continue;   // at a limit: the integral holds",
             "      this.x[i] = next[i];",
             "    }",
             "    return u;",
             "  }",
             "}", ""]
    return "\n".join(lines)


CODE = {"rust": ("Rust", ".rs", rust_code), "typescript": ("TypeScript", ".ts", typescript_code), "c": ("C", ".h", c_code)}
