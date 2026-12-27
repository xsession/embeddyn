"""Actuators described by hand (the Lab's actuator designer, "+ Actuator…"): what drives it on a board (any part kind of
the group Actuators: an RC servo, a DC motor on an H-bridge, a stepper, a relay for a solenoid ...), what it does to the
mechanism from its datasheet values, how it looks, and its wires.

An actuator is one file, ``<id>.actuator.yaml``, in an ``actuators/`` folder: beside the open project, your own
(``$EMBEDDYN_ACTUATORS_DIR``, else ``actuators/`` in the Studio's data folder), in a private library, or the ones that
come with embeddyn (examples/mechatronics/actuators). The first of an id wins.

    id: mg996r
    name: MG996R metal-gear servo
    drive: {kind: servo, options: {}}                    # the part kind that emulates it on a board
    motion:
      type: rotary                                       # rotary: deg, rpm, N*m; linear: mm, mm/s, N
      mode: servo                                        # dc | servo | stepper | solenoid: its physics model
                                                         # or a motor: bldc | pmsm | induction | erm | lra | ultrasonic,
                                                         # with its own values under motor: (see MOTOR_MODES)
      voltage: 6.0                                       # V, where the next values hold
      no_load_speed: 55                                  # rpm (mm/s)
      stall_effort: 1.1                                  # N*m (N)
      stall_current: 2.5                                 # A
      inertia: 2.0e-4                                    # kg*m^2 (kg), with what it moves
      friction: 1.0e-3                                   # N*m*s/rad (N*s/m)
      limits: [-90, 90]                                  # deg (mm); none: it turns on and on
      steps: 0                                           # steps a turn (a mm) for a stepper
      return_force: 0                                    # N*m (N): a solenoid's spring
    body: {size: [40.7, 19.7, 42.9], color: "#202020", shaft: 4.8}   # mm: width, depth, height; shaft diameter
    pins:                                                # its wires or connector, first first
      - {name: GND, color: brown, to: ground}
      - {name: V+, color: red, to: power}
      - {name: SIG, color: orange, to: drive.pin}

A board uses it as the part kind ``actuator:<id>``: the drive's roles (the connector's pin names stand for them) and the
drive's options, those that follow from the motion (a servo's range, a motor's rpm and supply, a stepper's steps) taken
from it. A schematic uses it as a part of its own (gui/parts.py): the ActuatorModel plant (plants.py) with its values.
"""
from __future__ import annotations

import math
import os
import re
import threading
from pathlib import Path
from typing import Any

import yaml

from .. import libraries
from ..devboards import EXAMPLES
from .kinds import KINDS, Kind, PartError, PartView, Role, Wiring

SUFFIX = ".actuator.yaml"
PREFIX = "actuator:"
DRIVE = "drive"
POWER = ("power", "ground", "nc")
MODES = ("dc", "servo", "stepper", "solenoid", "bldc", "pmsm", "induction", "erm", "lra", "ultrasonic")
# the motor kinds (motors.py) and the motor's own datasheet values each needs, with their defaults (SI but where noted)
MOTOR_MODES = {
    "bldc": {"pole_pairs": 4.0, "inductance": 4e-4},
    "pmsm": {"pole_pairs": 4.0, "resistance": 0.9, "inductance": 3.2e-3},
    "induction": {"pole_pairs": 2.0, "frequency": 50.0},
    "erm": {"mass": 0.1, "radius": 2.0, "body_mass": 100.0},                # g, mm, g
    "lra": {"resonance": 175.0, "q": 15.0, "resistance": 25.0, "mass": 1.5, "acceleration": 1.0, "body_mass": 100.0},
    "ultrasonic": {"frequency": 40e3, "q": 20.0, "holding": 1.0},
}
_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_lock = threading.RLock()
_registered: tuple = ()
# what a drive kind is, when the description does not say
_MODE_OF = {"servo": "servo", "smart_servo": "servo", "servo_controller": "servo", "stepper": "stepper", "l6470": "stepper",
            "relay": "solenoid"}


class ActuatorError(ValueError):
    pass


# --- where they are ---------------------------------------------------------------------------------------------------

def actuators_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_ACTUATORS_DIR")
    if configured:
        return Path(configured).expanduser()
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "actuators"


def home(library: str | None = None) -> Path:
    """Where a new one goes: the named library, "" your own folder, None the default one of the two."""
    chosen = libraries.default() if library is None else libraries.find(library) if library else None
    return chosen.folder("actuators") if chosen else actuators_dir()


def folders() -> list[Path]:
    from . import library
    places = [*(p / "actuators" for p in library._projects), actuators_dir(),
              *(x.folder("actuators") for x in libraries.libraries()), EXAMPLES / "actuators"]
    out: list[Path] = []
    for place in places:
        if place not in out:
            out.append(place)
    return out


def files() -> list[Path]:
    """Every actuator file, the first of an id first."""
    out, seen = [], set()
    for place in folders():
        try:
            found = sorted(place.glob(f"*{SUFFIX}"))
        except OSError:
            continue
        for path in found:
            key = path.name[: -len(SUFFIX)]
            if key not in seen:
                seen.add(key)
                out.append(path)
    return out


def path_of(actuator_id: str) -> Path | None:
    return next((p for p in files() if p.name[: -len(SUFFIX)] == actuator_id), None)


def owner_of(path: Path) -> str | None:
    """"" for one of your own, a library's id, None for one that is not yours to change here."""
    place = Path(path).resolve().parent
    if place == actuators_dir().resolve():
        return ""
    return next((x.id for x in libraries.libraries(plugins=False) if x.folder("actuators").resolve() == place), None)


def stamp() -> tuple:
    """Changes when any actuator changes: boards that use one are built again."""
    out = []
    for path in files():
        try:
            out.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            pass
    return tuple(out)


# --- the description ---------------------------------------------------------------------------------------------------

def _number(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _targets(value: Any) -> list[str]:
    items = value if isinstance(value, list) else re.split(r"[,\s]+", str(value or ""))
    return [str(x).strip().lower() if str(x).strip().lower() in POWER else str(x).strip() for x in items if str(x).strip()]


def normal(raw: dict[str, Any]) -> dict[str, Any]:
    """The description with every field there and in its form."""
    if not isinstance(raw, dict):
        raise ActuatorError("an actuator is a mapping (id, name, drive, motion, ...)")
    drive = raw.get("drive") or {}
    if isinstance(drive, str):
        drive = {"kind": drive}
    motion, body = dict(raw.get("motion") or {}), dict(raw.get("body") or {})
    kind = str(drive.get("kind") or "")
    linear = motion.get("type") == "linear"
    limits = motion.get("limits")
    try:
        low, high = (float(limits[0]), float(limits[1])) if limits else (0.0, 0.0)
    except (TypeError, ValueError, IndexError):
        low, high = 0.0, 0.0
    size = body.get("size") or []
    try:
        size = [float(v) for v in size][:3]
    except (TypeError, ValueError):
        size = []
    size = (size + [40.0, 20.0, 30.0][len(size):]) if len(size) < 3 else size
    mode = str(motion.get("mode") or _MODE_OF.get(kind, "dc"))
    return {
        "id": str(raw.get("id") or "").strip(),
        "name": str(raw.get("name") or raw.get("id") or "").strip(),
        "text": str(raw.get("text") or ""),
        "drive": {"kind": kind, "options": dict(drive.get("options") or {})},
        "motion": {"type": "linear" if linear else "rotary", "mode": mode,
                   "voltage": _number(motion.get("voltage"), 6.0),
                   "no_load_speed": _number(motion.get("no_load_speed"), 20.0 if linear else 60.0),
                   "stall_effort": _number(motion.get("stall_effort"), 50.0 if linear else 0.5),
                   "stall_current": _number(motion.get("stall_current"), 1.5),
                   "inertia": _number(motion.get("inertia"), 0.2 if linear else 1e-4),
                   "friction": _number(motion.get("friction"), 5.0 if linear else 1e-3),
                   "limits": [low, high] if high > low else [],
                   "steps": _number(motion.get("steps"), 0.0),
                   "return_force": _number(motion.get("return_force"), 0.0),
                   **({"motor": {k: _number((motion.get("motor") or {}).get(k), v) for k, v in MOTOR_MODES[mode].items()}}
                      if mode in MOTOR_MODES else {})},
        "body": {"size": size, "color": str(body.get("color") or "#2b2b2b"), "shaft": _number(body.get("shaft"), 4.0 if not linear else 6.0)},
        "pins": [{"name": str(p.get("name") or ""), "to": _targets(p.get("to")), **({"color": str(p["color"])} if p.get("color") else {})}
                 for p in raw.get("pins") or [] if isinstance(p, dict)],
    }


def read(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise ActuatorError(f"{Path(path).name}: {error}") from None
    raw.setdefault("id", Path(path).name[: -len(SUFFIX)])
    return normal(raw)


def dump(doc: dict[str, Any]) -> str:
    from .displays import _Dumper
    doc = normal(doc)
    motion = {k: v for k, v in doc["motion"].items() if v not in ([],) and not (k in ("steps", "return_force") and v == 0)}
    compact = {k: v for k, v in {**doc, "motion": motion}.items() if v not in ("", [], {})}
    return yaml.dump(compact, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=130)


def units(doc: dict[str, Any]) -> dict[str, str]:
    """The units its values and the schematic part's pins are in."""
    if doc["motion"]["type"] == "linear":
        return {"position": "mm", "speed": "mm/s", "effort": "N", "inertia": "kg", "friction": "N*s/m", "si_position": "m"}
    return {"position": "deg", "speed": "rpm", "effort": "N*m", "inertia": "kg*m^2", "friction": "N*m*s/rad", "si_position": "rad"}


def drive_kinds() -> list[Kind]:
    return [k for k in KINDS.values() if k.group == "Actuators" and not k.id.startswith(PREFIX)]


def check(doc: dict[str, Any]) -> list[dict[str, str]]:
    """What is wrong or missing: [{level, part, message}]."""
    found: list[dict[str, str]] = []

    def note(level: str, message: str, part: str = "") -> None:
        found.append({"level": level, "part": part, "message": message})

    if not _ID.match(doc["id"]):
        note("error", f"the id {doc['id']!r}: use small letters, digits and _, starting with a letter")
    if not doc["name"]:
        note("error", "it needs a name")
    drive = KINDS.get(doc["drive"]["kind"])
    if drive is None or drive.group != "Actuators" or drive.id.startswith(PREFIX):
        note("error", "choose what drives it on a board (a part kind of the Actuators)", DRIVE)
        drive = None
    m = doc["motion"]
    if m["mode"] not in MODES:
        note("error", f"mode {m['mode']!r}: one of {', '.join(MODES)}")
    if m["mode"] in MOTOR_MODES:
        if m["type"] != "rotary" and m["mode"] != "lra":
            note("error", f"a {m['mode']} motor turns: its motion is rotary")
        for key, value in m["motor"].items():
            if value <= 0:
                note("error", f"{key.replace('_', ' ')} must be above 0")
    for key in ("voltage", "no_load_speed", "stall_effort", "stall_current", "inertia"):
        if m[key] <= 0:
            note("error", f"{key.replace('_', ' ')} must be above 0")
    if m["mode"] in ("servo", "solenoid") and not m["limits"]:
        note("error" if m["mode"] == "solenoid" else "warning",
             "a solenoid needs its stroke as limits (from 0)" if m["mode"] == "solenoid" else "a servo usually has limits (its travel)")
    if m["mode"] == "solenoid" and m["return_force"] <= 0:
        note("warning", "a solenoid without a return spring stays pulled in")
    if m["mode"] == "stepper" and m["steps"] <= 0:
        note("warning", "a stepper's steps a turn (a mm) make its position move in steps")
    if m["mode"] == "solenoid" and m["return_force"] >= m["stall_effort"]:
        note("error", "the return spring is stronger than the solenoid's pull: it never moves")
    names = [p["name"] for p in doc["pins"]]
    for name in {n for n in names if names.count(n) > 1 and n}:
        note("warning", f"two pins are called {name}")
    used: set[str] = set()
    for pin in doc["pins"]:
        if not pin["name"]:
            note("error", "a pin has no name")
        for target in pin["to"]:
            if target in POWER:
                continue
            part, _, role = target.partition(".")
            if part != DRIVE or drive is None:
                note("error", f"pin {pin['name']}: {target!r} is not one of the drive's pins (drive.<pin>)")
            elif role not in {r.name for r in drive.roles}:
                note("error", f"pin {pin['name']}: the drive has no {role!r} (it has {', '.join(r.name for r in drive.roles) or 'no pins'})")
            used.add(role)
    if drive is not None and doc["pins"]:
        for role in drive.roles:
            if role.required and role.name not in used:
                note("info", f"no pin carries the drive's {role.title or role.name}: the board wires it by that name")
    return found


# --- the plant: what it does to the mechanism -------------------------------------------------------------------------

def plant_parameters(doc: dict[str, Any]) -> dict[str, Any]:
    """ActuatorModel's parameters (SI) from the description's values."""
    m = doc["motion"]
    linear = m["type"] == "linear"
    position = (lambda v: v / 1000.0) if linear else math.radians
    speed = (m["no_load_speed"] / 1000.0) if linear else m["no_load_speed"] * 2 * math.pi / 60.0
    low, high = (position(m["limits"][0]), position(m["limits"][1])) if m["limits"] else (0.0, 0.0)
    span = high - low if high > low else (0.1 if linear else 2 * math.pi)
    steps = (m["steps"] * 1000.0 if linear else m["steps"]) if m["steps"] > 0 else 0.0   # steps a m (a turn)
    start = low if m["mode"] == "solenoid" else min(max(0.0, low), high) if high > low else 0.0
    return {"mode": m["mode"] if m["mode"] in MODES else "dc", "linear": 1 if linear else 0, "voltage": m["voltage"],
            "no_load_speed": speed, "stall_effort": m["stall_effort"], "stall_current": m["stall_current"], "inertia": m["inertia"],
            "friction": m["friction"], "lower": low, "upper": high, "servo_band": span * 0.02, "steps": steps,
            "return_force": m["return_force"], "position": start}


def motor_model(doc: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The motors.py class (its module path) and its parameters for a motor mode, from the datasheet values: a BLDC's
    and an ERM's constants from the no-load speed and the stall current, a PMSM's flux from its no-load speed (its stall
    current is its current limit), an induction motor's equivalent circuit from its nameplate (the no-load speed field is
    the rated speed, the stall values the rated torque and current), an LRA's coil from its acceleration, an ultrasonic
    motor's resonance from its working frequency."""
    from .. import motors
    m = doc["motion"]
    mode, x = m["mode"], m["motor"]
    w0 = m["no_load_speed"] * 2 * math.pi / 60.0
    v, i_s, inertia, friction = m["voltage"], m["stall_current"], m["inertia"], m["friction"]
    if mode == "bldc":                    # two phases conduct: line-to-line EMF 2 ke ω, resistance 2 R
        params = dict(drive="six_step", voltage=v, pole_pairs=x["pole_pairs"], resistance=v / (2 * i_s), inductance=x["inductance"],
                      ke=v / (2 * w0), inertia=inertia, friction=friction, coulomb=0.0)
        return "embeddyn.mechatronics.motors:BLDC", params
    if mode == "pmsm":                    # the inverter's largest phase peak, V/√3, at the no-load speed
        params = dict(drive="foc", voltage=v, pole_pairs=x["pole_pairs"], resistance=x["resistance"], ld=x["inductance"], lq=x["inductance"],
                      flux=v / math.sqrt(3.0) / (x["pole_pairs"] * w0), inertia=inertia, friction=friction, coulomb=0.0, max_current=i_s)
        return "embeddyn.mechatronics.motors:PMSM", params
    if mode == "induction":
        params = motors.induction_from_nameplate(v, x["frequency"], x["pole_pairs"], m["no_load_speed"], m["stall_effort"], i_s,
                                                 inertia=inertia, friction=friction)
        return "embeddyn.mechatronics.motors:InductionMotor", params
    if mode == "erm":
        mass, body = x["mass"] / 1000.0, x["body_mass"] / 1000.0
        params = dict(kind="erm", voltage=v, resistance=v / i_s, inductance=1e-4, ke=v / w0, inertia=inertia, friction=friction,
                      coulomb=0.0, mass=mass, radius=x["radius"] / 1000.0, body_mass=body)
        return "embeddyn.mechatronics.motors:VibrationMotor", params
    if mode == "lra":
        mass, body = x["mass"] / 1000.0, x["body_mass"] / 1000.0
        kf = motors.lra_coupling(v, x["resistance"], mass, x["resonance"], x["q"], body, x["acceleration"])
        params = dict(kind="lra", drive="sine", resistance=x["resistance"], inductance=1e-4, mass=mass, resonance=x["resonance"],
                      q=x["q"], kf=kf, body_mass=body)
        return "embeddyn.mechatronics.motors:VibrationMotor", params
    if mode == "ultrasonic":              # the working frequency half a bandwidth above the speed's peak (the pull-out)
        probe = motors.UltrasonicMotor(resonance=x["frequency"], q=x["q"])
        resonance = x["frequency"] ** 2 / (probe.peak() + x["frequency"] / (2 * x["q"]))
        usm = motors.UltrasonicMotor(resonance=resonance, q=x["q"])
        amplitude = max(usm.roots(x["frequency"]))           # the datasheet's speed and torque hold there
        params = dict(drive="averaged", resonance=resonance, q=x["q"], rated_voltage=v, speed_max=w0 / amplitude,
                      torque_max=m["stall_effort"] / amplitude, holding=x["holding"], inertia=inertia)
        return "embeddyn.mechatronics.motors:UltrasonicMotor", params
    raise ActuatorError(f"{mode} is not a motor mode")


def _motor_response(doc: dict[str, Any], points: int) -> dict[str, Any]:
    """The motor modes' test: its rated drive for 2/3 of the time, then off."""
    from .. import motors
    path, params = motor_model(doc)
    cls = getattr(motors, path.split(":")[1])
    model = cls(**params)
    m, mode = doc["motion"], doc["motion"]["mode"]
    x = m.get("motor", {})
    w0 = max(m["no_load_speed"] * 2 * math.pi / 60.0, 1e-6)
    h = motors.MAX_STEP[{"erm": "vibration", "lra": "vibration"}.get(mode, mode)]
    if mode == "bldc":
        tau = m["inertia"] * w0 / max(m["stall_effort"], 1e-9)
        on, what, units_ = {"duty": 1.0}, "full duty, six-step, for 2/3 of the time", None
    elif mode == "pmsm":
        tau = m["inertia"] * w0 / max(1.5 * params["pole_pairs"] * params["flux"] * params["max_current"], 1e-9)
        on, what, units_ = {"iq_ref": params["max_current"]}, "the current limit as the q current for 2/3 of the time", None
    elif mode == "induction":
        tau = 0.0
        on, what, units_ = {"on": 1.0}, "on the mains for 2/3 of the time, then off", None
    elif mode == "erm":
        tau = m["inertia"] * w0 / max(params["ke"] * m["stall_current"], 1e-12)
        on, what, units_ = {"duty": 1.0}, "full on for 2/3 of the time, then off", {"position": "g"}
    elif mode == "lra":
        tau = x["q"] / (math.pi * x["resonance"])
        on = {"amplitude": math.sqrt(2.0) * m["voltage"], "frequency": x["resonance"]}
        what, units_ = f"a {m['voltage']:g} V rms sine at {x['resonance']:g} Hz for 2/3 of the time", {"position": "mm", "speed": "g"}
    else:
        tau = m["inertia"] * w0 / max(m["stall_effort"], 1e-9) + params["q"] / (math.pi * params["resonance"])
        on, what, units_ = {"frequency": x["frequency"], "voltage": m["voltage"], "direction": 1.0}, f"{x['frequency']:g} Hz for 2/3 of the time", None
    if mode == "induction":                # about its start: the rated torque against its inertia
        tau = m["inertia"] * w0 / max(m["stall_effort"], 1e-9) * 3 + 0.05
    duration = min(max(8 * tau, 0.02), 5.0)
    n = int(math.ceil(duration / h))
    every = max(1, n // points)
    off = {k: 0.0 for k in on}
    state, t, rows = [float(v) for v in model.initial_state()], 0.0, []
    stepper = getattr(model, "integrate", None)
    for k in range(n):
        uu = on if t < duration * 2 / 3 else off
        if k % every == 0:
            out = model.output(t, state, uu)
            if mode == "lra":
                position, speed = out["displacement"], out["vibration"]
            elif mode == "erm":
                position, speed = out["vibration"], out["rpm"]
            else:
                position, speed = math.degrees(out["angle"]), out["rpm"]
            current = out["current"] if "current" in out else math.hypot(out.get("id", 0.0), out.get("iq", 0.0))
            rows.append([round(t, 7), round(position, 4), round(speed, 4), round(current, 4), 1.0 if uu is on else 0.0])
        state = [float(v) for v in stepper(t, state, h, uu)] if stepper else motors.rk4(model.derivatives, t, state, h, uu)
        t += h
        if not all(math.isfinite(v) for v in state):
            raise ActuatorError("the model runs away: check the inertia (too small) and the values")
    speeds, currents = [abs(r[2]) for r in rows], [abs(r[3]) for r in rows]
    summary = {"peak_current": round(max(currents), 3), "top_speed": round(max(speeds), 3), "final_position": rows[-1][1],
               "duration": round(duration, 4)}
    u = units(doc)
    if units_:
        u = {**u, **units_}
    return {"what": what, "columns": ["t", "position", "speed", "current", "command"], "rows": rows, "summary": summary, "units": u,
            "model": {"class": path, "parameters": {k: (round(v, 9) if isinstance(v, float) else v) for k, v in params.items()}}}


def response(doc: dict[str, Any], points: int = 240) -> dict[str, Any]:
    """A test of the plant: full on, a step to 3/4 of its travel, or pulled in and let go, with what it shows."""
    doc = normal(doc)
    if doc["motion"]["mode"] in MOTOR_MODES:
        return _motor_response(doc, points)
    return _actuator_response(doc, points)


def _actuator_response(doc: dict[str, Any], points: int = 240) -> dict[str, Any]:
    from ..plants import ActuatorModel
    p = plant_parameters(doc)
    plant = ActuatorModel(**p)
    m, u = doc["motion"], units(doc)
    low, high = (m["limits"] or [0.0, 0.0])
    if m["mode"] == "dc":
        tau = p["inertia"] * plant.r / max(plant.k * plant.ke, 1e-12)
        travel = 1.2 * (p["upper"] - p["lower"]) / p["no_load_speed"] if m["limits"] else 0.0   # into the end stop
        duration, what = min(max(6 * tau, travel * 1.5, 0.05), 10.0), "full on for 2/3 of the time, then off"
        command = lambda t: 1.0 if t < duration * 2 / 3 else 0.0   # noqa: E731
    elif m["mode"] == "solenoid":
        travel = math.sqrt(2 * max(high - low, 1e-6) / 1000.0 * p["inertia"] / max(p["stall_effort"] - p["return_force"], 1e-9))
        duration, what = min(max(8 * travel, 0.02), 5.0), "pulled in for half the time, then let go"
        command = lambda t: 1.0 if t < duration / 2 else 0.0   # noqa: E731
    else:
        target = low + 0.75 * (high - low) if m["limits"] else (90.0 if m["type"] == "rotary" else 10.0)
        start = p["position"] * (1000.0 if p["linear"] else 180 / math.pi)
        distance = abs(target - start) / (1000.0 if p["linear"] else 180 / math.pi)
        duration, what = min(max(3 * distance / p["no_load_speed"], 0.05), 5.0), f"a step to {target:g} {u['position']}"
        command = lambda t: target if t >= duration * 0.05 else start   # noqa: E731
    fastest = math.sqrt(plant.stop_k / p["inertia"])          # the end stops' spring; the motor's own time constant
    tau = p["inertia"] * plant.r / max(plant.k * plant.ke, 1e-12)
    h = max(min(duration / 2000, 1.0 / fastest, tau / 2 if m["mode"] in ("dc", "servo") else 0.002), duration / 200_000)
    x, t, rows, every = plant.initial_state(), 0.0, [], max(1, round(duration / h / points))
    n = 0
    while t < duration - 1e-12:
        uu = {"command": command(t), "load": 0.0, "supply": 0.0}
        if n % every == 0:
            out = plant.output(t, x, uu)
            rows.append([round(t, 6), round(out["position"], 4), round(out["speed"], 4), round(out["current"], 4), uu["command"]])
        f = plant.derivatives
        k1 = f(t, x, uu)
        k2 = f(t + h / 2, [a + h / 2 * b for a, b in zip(x, k1)], uu)
        k3 = f(t + h / 2, [a + h / 2 * b for a, b in zip(x, k2)], uu)
        k4 = f(t + h, [a + h * b for a, b in zip(x, k3)], uu)
        x = [a + h / 6 * (b1 + 2 * b2 + 2 * b3 + b4) for a, b1, b2, b3, b4 in zip(x, k1, k2, k3, k4)]
        t += h
        n += 1
        if not all(math.isfinite(v) for v in x):
            raise ActuatorError("the model runs away: check the inertia (too small) and the values")
    speeds, currents = [abs(r[2]) for r in rows], [abs(r[3]) for r in rows]
    summary = {"peak_current": round(max(currents), 3), "top_speed": round(max(speeds), 3),
               "final_position": rows[-1][1], "duration": round(duration, 4)}
    if m["mode"] in ("servo", "stepper"):
        goal, first = command(duration), rows[-1][1]
        span = abs(goal - rows[0][1]) or 1.0
        settled = next((r[0] for k, r in enumerate(rows) if all(abs(q[1] - goal) <= 0.02 * span for q in rows[k:])), None)
        summary.update(target=goal, settled=None if settled is None else round(settled - duration * 0.05, 4), error=round(first - goal, 4))
    return {"what": what, "columns": ["t", "position", "speed", "current", "command"], "rows": rows, "summary": summary, "units": u}


# --- the part kind a board uses -----------------------------------------------------------------------------------------

def drive_options(doc: dict[str, Any]) -> dict[str, Any]:
    """The drive kind's options: the ones that follow from the motion, then those given."""
    kind = KINDS.get(doc["drive"]["kind"])
    names = {o.name for o in kind.options} if kind else set()
    m, out = doc["motion"], {}
    if "range" in names and m["limits"] and m["type"] == "rotary":
        out["range"] = m["limits"][1] - m["limits"][0]
    if "rpm" in names and m["type"] == "rotary":
        out["rpm"] = m["no_load_speed"]
    if "supply" in names:
        out["supply"] = m["voltage"]
    if "steps" in names and m["steps"] > 0 and m["type"] == "rotary":
        out["steps"] = int(round(m["steps"]))
    return {**out, **doc["drive"]["options"]}


def roles(doc: dict[str, Any]) -> tuple[Role, ...]:
    """The drive's roles, titled by the pins that carry them."""
    kind = KINDS.get(doc["drive"]["kind"])
    if kind is None:
        return ()
    by_role: dict[str, list[str]] = {}
    for pin in doc["pins"]:
        for target in pin["to"]:
            if target.startswith(f"{DRIVE}."):
                by_role.setdefault(target.split(".", 1)[1], []).append(pin["name"])
    return tuple(Role(r.name, ("/".join(by_role[r.name]) + f" ({r.title or r.name})") if r.name in by_role else r.title, r.required, r.what)
                 for r in kind.roles)


def _builder(doc: dict[str, Any], folder: Path) -> Any:
    def build(b: Wiring, p: PartView) -> None:
        kind = KINDS.get(doc["drive"]["kind"])
        if kind is None:
            raise PartError(f"{p.id}: its drive {doc['drive']['kind']!r} is not a part kind")
        given = {k: v for k, v in (p.raw.get("pins") or {}).items() if v not in (None, "")}
        by_pin = {pin["name"]: t.split(".", 1)[1] for pin in doc["pins"] for t in pin["to"] if t.startswith(f"{DRIVE}.")}
        for name, value in list(given.items()):            # a pin's name stands for its role
            if name in by_pin and name not in {r.name for r in kind.roles}:
                given.setdefault(by_pin[name], value)
        raw = {**{k: v for k, v in p.raw.items() if k not in ("kind", "pins", "options")}, **drive_options(doc),
               **{k: v for k, v in p.raw.items() if k in {o.name for o in kind.options}},
               "kind": kind.id, "pins": given, "label": p.label}
        start = len(b.shapes)
        try:
            kind.build(b, PartView(raw, kind, p.chip, folder))
        except PartError as error:
            raise PartError(f"{p.id} ({doc['name']}): {str(error).split(': ', 1)[-1]}") from None
        for shape in b.shapes[start:]:
            shape.setdefault("label", p.label)
            shape["actuator"] = doc["id"]
    return build


def kind_of(doc: dict[str, Any], path: Path) -> Kind:
    drive = KINDS.get(doc["drive"]["kind"])
    w, d, _ = doc["body"]["size"]
    return Kind(f"{PREFIX}{doc['id']}", doc["name"] or doc["id"], "Actuators", roles(doc), (), (w, d),
                _builder(doc, path.parent), offboard=True, text=f"actuator: {drive.title if drive else doc['drive']['kind']}")


def register() -> None:
    """Brings KINDS up to date with the actuator files: one kind ``actuator:<id>`` each."""
    global _registered
    now = stamp()
    with _lock:
        if now == _registered:
            return
        for key in [k for k in KINDS if k.startswith(PREFIX)]:
            del KINDS[key]
        for path in files():
            try:
                doc = read(path)
                if not any(f["level"] == "error" for f in check(doc)):
                    KINDS[f"{PREFIX}{doc['id']}"] = kind_of(doc, path)
            except (ActuatorError, OSError, KeyError, TypeError, ValueError):
                continue
        _registered = now


def listing() -> list[dict[str, Any]]:
    out = []
    for path in files():
        owner = owner_of(path)
        row: dict[str, Any] = {"id": path.name[: -len(SUFFIX)], "name": path.name, "file": str(path), "mine": owner is not None,
                               "library": owner or "", "error": ""}
        try:
            doc = read(path)
            errors = [f["message"] for f in check(doc) if f["level"] == "error"]
            row.update(id=doc["id"], name=doc["name"], drive=doc["drive"]["kind"], mode=doc["motion"]["mode"], type=doc["motion"]["type"],
                       error=errors[0] if errors else "")
        except ActuatorError as error:
            row["error"] = str(error)
        out.append(row)
    return out


def save(doc: dict[str, Any], library: str | None = None) -> Path:
    """Writes the actuator into your actuators folder (or a library's)."""
    doc = normal(doc)
    errors = [f for f in check(doc) if f["level"] == "error"]
    if errors:
        raise ActuatorError(errors[0]["message"])
    existing = path_of(doc["id"])
    place = existing.parent if existing is not None and owner_of(existing) is not None and library is None else home(library)
    place.mkdir(parents=True, exist_ok=True)
    path = place / f"{doc['id']}{SUFFIX}"
    path.write_text(dump(doc), encoding="utf-8")
    register()
    return path


def delete(actuator_id: str) -> Path:
    path = path_of(actuator_id)
    if path is None:
        raise ActuatorError(f"no actuator {actuator_id!r}")
    if owner_of(path) is None:
        raise ActuatorError(f"{actuator_id} comes with embeddyn or the project: it is not deleted here")
    path.unlink()
    register()
    return path


def preview(doc: dict[str, Any]) -> dict[str, Any]:
    """What the designer shows: findings, the drive's roles and options, the plant's values and its test run."""
    doc = normal(doc)
    findings = check(doc)
    out: dict[str, Any] = {"doc": doc, "yaml": dump(doc), "findings": findings, "units": units(doc),
                           "roles": [{"name": r.name, "title": r.title, "required": r.required} for r in roles(doc)],
                           "drive_options": drive_options(doc) if KINDS.get(doc["drive"]["kind"]) else {}}
    if not any(f["level"] == "error" for f in findings if "drive" not in f["message"] and "id" not in f["message"] and "name" not in f["message"]):
        try:
            out["parameters"] = motor_model(doc)[1] if doc["motion"]["mode"] in MOTOR_MODES else plant_parameters(doc)
            out["response"] = response(doc)
        except (ActuatorError, ValueError) as error:
            findings.append({"level": "error", "part": "", "message": str(error)})
    return out
