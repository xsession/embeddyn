"""Component builder: describe a part (pins, parameters, states, equations) and get a reusable Lab part.

A part spec is plain data:

    {"id": "lag_sensor", "name": "Lagged sensor", "category": "My parts", "domain": "electrical", "icon": "chip",
     "description": "...",
     "inputs": [{"name": "u", "unit": "V"}], "outputs": [{"name": "y", "unit": "V"}],
     "parameters": [{"name": "tau", "value": 0.05, "unit": "s"}],
     "states": [{"name": "x", "initial": 0.0, "derivative": "(u - x) / tau"}],
     "equations": {"y": "x"}}

Expressions are Python arithmetic over the parameters, inputs, states and ``t`` with the functions of ``math`` (and
``clamp``, ``sign``, ``step``); anything else is refused. Saving writes ``<id>.json`` (the spec, to edit it again)
and ``<id>.py`` (a plant class for adapters/python_model.py) to the parts folder; the part library lists them as
instance parts, so they simulate like the built-in plants.
"""
from __future__ import annotations

import ast
import json
import keyword
import math
import os
import re
from pathlib import Path
from typing import Any, Iterable

MATH_FUNCTIONS = {name for name in ("sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh", "cosh", "tanh",
                                    "sqrt", "exp", "log", "log10", "log2", "floor", "ceil", "hypot", "fmod",
                                    "copysign", "degrees", "radians")}
EXTRA_FUNCTIONS = {"abs", "min", "max", "clamp", "sign", "step"}
CONSTANTS = {"pi", "e", "inf"}
DOMAINS = ("electrical", "mechanical", "thermal", "environment", "firmware")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ALLOWED_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Call, ast.Name,
                  ast.Load, ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
                  ast.USub, ast.UAdd, ast.Not, ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)


class BuilderError(ValueError):
    """The spec is not a valid part; the message says what to fix."""


def parts_dir() -> Path:
    """Where built parts live: $EMBEDDYN_PARTS_DIR, else the Studio data folder's parts/."""
    configured = os.environ.get("EMBEDDYN_PARTS_DIR")
    if configured:
        return Path(configured).expanduser()
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "parts"


def home(library: str | None = None) -> Path:
    """Where a part is saved: the named library, "" the personal folder, None the default one of the two."""
    from .. import libraries
    chosen = libraries.default() if library is None else libraries.find(library) if library else None
    return chosen.folder("parts") if chosen else parts_dir()


def all_saved() -> list[dict[str, Any]]:
    """The specs of the personal folder and of the libraries, each with the ``library`` it is in."""
    from .. import libraries
    out = [{**spec, "library": ""} for spec in saved()]
    for library in libraries.libraries():
        out += [{**spec, "library": library.id} for spec in saved(library.folder("parts"))]
    return out


def _identifier(value: Any, what: str) -> str:
    name = str(value or "").strip()
    if not _IDENT.match(name) or keyword.iskeyword(name):
        raise BuilderError(f"{what} {name!r}: use letters, digits and _ (not starting with a digit)")
    return name


def check_expression(text: str, names: set[str], where: str) -> None:
    """Refuse anything but arithmetic over known names and the allowed functions."""
    try:
        tree = ast.parse(str(text).strip() or "0", mode="eval")
    except SyntaxError as error:
        raise BuilderError(f"{where}: {error.msg} in {text!r}") from error
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise BuilderError(f"{where}: {type(node).__name__} is not allowed in {text!r}")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise BuilderError(f"{where}: only numbers are allowed as constants in {text!r}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in MATH_FUNCTIONS | EXTRA_FUNCTIONS:
                raise BuilderError(f"{where}: unknown function in {text!r}")
            if node.keywords:
                raise BuilderError(f"{where}: keyword arguments are not allowed in {text!r}")
        if isinstance(node, ast.Name) and node.id not in names | MATH_FUNCTIONS | EXTRA_FUNCTIONS | CONSTANTS:
            raise BuilderError(f"{where}: unknown name {node.id!r} in {text!r}")


def normalize(spec: dict[str, Any]) -> dict[str, Any]:
    """A checked copy of the spec (identifiers, numbers, expressions); raises BuilderError."""
    part_id = _identifier(spec.get("id"), "part id").lower()
    name = str(spec.get("name") or "").strip()
    if not name:
        raise BuilderError("the part needs a name")
    domain = str(spec.get("domain") or "electrical")
    if domain not in DOMAINS:
        raise BuilderError(f"domain must be one of {', '.join(DOMAINS)}")

    def pins(key: str) -> list[dict[str, str]]:
        out = []
        for pin in spec.get(key) or []:
            out.append({"name": _identifier(pin.get("name"), f"{key[:-1]} pin"), "unit": str(pin.get("unit") or "")})
        return out

    inputs, outputs = pins("inputs"), pins("outputs")
    if not outputs:
        raise BuilderError("the part needs at least one output pin")
    parameters = []
    for p in spec.get("parameters") or []:
        try:
            value = float(p.get("value"))
        except (TypeError, ValueError) as error:
            raise BuilderError(f"parameter {p.get('name')!r} needs a number") from error
        parameters.append({"name": _identifier(p.get("name"), "parameter"), "value": value, "unit": str(p.get("unit") or "")})
    states = []
    for s in spec.get("states") or []:
        try:
            initial = float(s.get("initial") or 0.0)
        except (TypeError, ValueError) as error:
            raise BuilderError(f"state {s.get('name')!r} needs a numeric initial value") from error
        states.append({"name": _identifier(s.get("name"), "state"), "initial": initial,
                       "derivative": str(s.get("derivative") or "0").strip() or "0"})
    names = [p["name"] for p in inputs + outputs] + [p["name"] for p in parameters] + [s["name"] for s in states]
    duplicates = {n for n in names if names.count(n) > 1}
    if duplicates:
        raise BuilderError(f"names used twice: {', '.join(sorted(duplicates))}")
    reserved = {n for n in names if n in MATH_FUNCTIONS | EXTRA_FUNCTIONS | CONSTANTS | {"t", "self", "_x", "_u"}}
    if reserved:
        raise BuilderError(f"reserved names: {', '.join(sorted(reserved))}")
    known = {p["name"] for p in inputs} | {p["name"] for p in parameters} | {s["name"] for s in states} | {"t"}
    for s in states:
        check_expression(s["derivative"], known, f"d{s['name']}/dt")
    equations = dict(spec.get("equations") or {})
    for pin in outputs:
        text = str(equations.get(pin["name"]) or "").strip()
        if not text:
            raise BuilderError(f"output {pin['name']} needs an equation")
        check_expression(text, known, pin["name"])
        equations[pin["name"]] = text
    return {"id": part_id, "name": name, "category": str(spec.get("category") or "My parts").strip() or "My parts",
            "domain": domain, "icon": str(spec.get("icon") or "chip"), "description": str(spec.get("description") or ""),
            "inputs": inputs, "outputs": outputs, "parameters": parameters, "states": states,
            "equations": {p["name"]: equations[p["name"]] for p in outputs}}


def class_name(spec: dict[str, Any]) -> str:
    return "Part_" + spec["id"]


def generate(spec: dict[str, Any]) -> str:
    """Python source of the plant class for a normalized spec."""
    lines = [
        f'"""{spec["name"]}: generated by the embeddyn Lab component builder from {spec["id"]}.json.',
        "",
        "Edit the part in the builder (Lab, Builder workspace): this file is written again when it is saved.",
        '"""',
        "import math",
        "from math import *  # noqa: F401,F403 - the equations use the math functions by name",
        "",
        "",
        "def clamp(value, low, high):",
        "    return low if value < low else high if value > high else value",
        "",
        "",
        "def sign(value):",
        "    return (value > 0) - (value < 0)",
        "",
        "",
        "def step(value):",
        "    return 1.0 if value >= 0 else 0.0",
        "",
        "",
        f"class {class_name(spec)}:",
        f"    {json.dumps(spec['description'] or spec['name'])}",
        f"    inputs = {tuple(p['name'] for p in spec['inputs'])!r}",
        f"    outputs = {tuple(p['name'] for p in spec['outputs'])!r}",
        f"    states = {tuple(s['name'] for s in spec['states'])!r}",
        "",
        "    def __init__(self, " + ", ".join([f"{p['name']}={p['value']!r}" for p in spec["parameters"]] + ["**_"]) + "):",
    ]
    lines += [f"        self.{p['name']} = float({p['name']})" for p in spec["parameters"]] or ["        pass"]
    bind = [f"        {p['name']} = self.{p['name']}" for p in spec["parameters"]]
    bind += [f"        {p['name']} = float(_u.get({p['name']!r}, 0.0))" for p in spec["inputs"]]
    bind += [f"        {s['name']} = _x[{i}]" for i, s in enumerate(spec["states"])]
    lines += ["", "    def initial_state(self):", f"        return {[s['initial'] for s in spec['states']]!r}",
              "", "    def derivatives(self, t, _x, _u):"] + bind + \
             [f"        return [{', '.join(s['derivative'] for s in spec['states'])}]", "",
              "    def output(self, t, _x, _u):"] + bind + \
             ["        return {" + ", ".join(f"{name!r}: float({text})" for name, text in spec["equations"].items()) + "}",
              ""]
    return "\n".join(lines)


def load(spec: dict[str, Any]) -> type:
    """The plant class of a normalized spec, without writing files."""
    namespace: dict[str, Any] = {"__name__": f"embeddyn_builder_{spec['id']}"}
    exec(compile(generate(spec), f"<builder {spec['id']}>", "exec"), namespace)  # noqa: S102 - checked expressions
    return namespace[class_name(spec)]


def simulate(spec: dict[str, Any], inputs: dict[str, float] | None = None, duration: float = 1.0,
             step: float | None = None, points: int = 400) -> dict[str, Any]:
    """Run the part alone (RK4, inputs held) and return its outputs over time: the builder's Test. The step
    defaults to duration / 20000 (stiff parts such as a motor's armature need it short)."""
    spec = normalize(spec)
    duration = min(max(float(duration), 1e-6), 3600.0)
    step = duration / 20000.0 if not step else float(step)
    step = min(max(step, duration / 200000.0), duration)
    plant = load(spec)(**{p["name"]: p["value"] for p in spec["parameters"]})
    u = {p["name"]: float((inputs or {}).get(p["name"], 0.0)) for p in spec["inputs"]}
    times, series = integrate(plant, u, list(spec["equations"]), duration, step, points)
    return {"time": times, "outputs": series, "units": {p["name"]: p["unit"] for p in spec["outputs"]}}


MOST_STEPS = 400_000                                    # of a test run: some seconds of work


def integrate(plant: Any, u: dict[str, float], outputs: list[str], duration: float, step: float, points: int = 400) -> tuple[list[float], dict[str, list[float]]]:
    """A plant alone (RK4), its inputs held: (times, {output: values}). As in a project (adapters/python_model.py) a model may
    ask for a finer step (``step_limit``) or bring a step of its own (``integrate``)."""
    step = min(step, float(getattr(plant, "step_limit", None) or step))
    if duration / step > MOST_STEPS:
        raise BuilderError(f"this part needs steps of {step:g} s: test it over {step * MOST_STEPS:g} s at most")
    own = getattr(plant, "integrate", None)
    own = own if callable(own) else None
    x = [float(v) for v in plant.initial_state()]
    n = int(math.ceil(duration / step))
    every = max(1, n // points)
    series: dict[str, list[float]] = {name: [] for name in outputs}
    times: list[float] = []

    def record(t: float) -> None:
        out = plant.output(t, x, u)
        times.append(t)
        for name in series:
            series[name].append(float(out[name]))

    t = 0.0
    record(t)
    try:
        for i in range(n):
            h = min(step, duration - t)
            if own is not None:
                x = [float(v) for v in own(t, x, h, u)]
            elif x:
                k1 = plant.derivatives(t, x, u)
                k2 = plant.derivatives(t + h / 2, [a + h / 2 * b for a, b in zip(x, k1)], u)
                k3 = plant.derivatives(t + h / 2, [a + h / 2 * b for a, b in zip(x, k2)], u)
                k4 = plant.derivatives(t + h, [a + h * b for a, b in zip(x, k3)], u)
                x = [a + h / 6 * (b + 2 * c + 2 * d + e) for a, b, c, d, e in zip(x, k1, k2, k3, k4)]
            t += h
            if (i + 1) % every == 0 or i == n - 1:
                record(t)
    except (ArithmeticError, ValueError) as error:
        raise BuilderError(f"the part fails at t = {t:.6g} s: {error}") from error
    for name, values in series.items():
        if any(not math.isfinite(v) for v in values):
            raise BuilderError(f"output {name} is not finite (check the equations and the step)")
    return times, series


def save(spec: dict[str, Any], directory: Path | None = None) -> dict[str, Any]:
    spec = normalize(spec)
    load(spec)                                           # it must compile
    directory = directory or parts_dir()
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{spec['id']}.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    (directory / f"{spec['id']}.py").write_text(generate(spec), encoding="utf-8")
    return {"spec": spec, "path": str(directory / f"{spec['id']}.py")}


def saved(directory: Path | None = None) -> list[dict[str, Any]]:
    """The saved specs (unreadable ones are skipped)."""
    directory = directory or parts_dir()
    specs = []
    if directory.is_dir():
        for path in sorted(directory.glob("*.json")):
            try:
                specs.append(normalize(json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
    return specs


def forget_compiled(paths: Iterable[Path]) -> None:
    """Removes what Python kept of modules that are deleted, and its folder when nothing else is in it."""
    for path in paths:
        if path.suffix == ".py":
            cache = path.parent / "__pycache__"
            for old in cache.glob(f"{path.stem}.*.pyc"):
                old.unlink(missing_ok=True)
            try:
                cache.rmdir()
            except OSError:                                 # not there, or others are in it
                pass


def delete(part_id: str, directory: Path | None = None) -> bool:
    directory = directory or parts_dir()
    part_id = _identifier(part_id, "part id").lower()
    found = False
    for suffix in (".json", ".py"):
        path = directory / f"{part_id}{suffix}"
        if path.exists():
            path.unlink()
            found = True
    forget_compiled([directory / f"{part_id}.py"])
    return found


def library_parts(directory: Path | None = None) -> list[dict[str, Any]]:
    """Lab library entries for the saved parts (instance parts on the python backend)."""
    from .parts import _plant_part
    if directory is None:
        from .. import libraries
        parts = library_parts(parts_dir())
        for library in libraries.libraries():              # of the same id, one's own comes first
            parts += [p for p in library_parts(library.folder("parts")) if p["id"] not in {q["id"] for q in parts}]
        return parts
    parts = []
    for spec in saved(directory):
        source = directory / f"{spec['id']}.py"
        if not source.exists():
            continue
        try:
            part = _plant_part(f"{source}:{class_name(spec)}", f"user_{spec['id']}", spec["name"], spec["category"],
                               spec["domain"], spec["icon"], spec["description"] or spec["name"])
        except Exception:                              # noqa: BLE001 - a broken file must not break the library
            continue
        units = {p["name"]: p["unit"] for p in spec["inputs"] + spec["outputs"]}
        for port in part["ports"]:
            port["unit"] = units.get(port["name"], port["unit"])
        part["builder"] = part["nodeBase"] = spec["id"]
        parts.append(part)
    return parts


TEMPLATES: list[dict[str, Any]] = [
    {"id": "gain_sensor", "name": "Linear sensor", "category": "My parts", "domain": "electrical", "icon": "chip",
     "description": "Output = gain x input + offset, clamped to the supply.",
     "inputs": [{"name": "quantity", "unit": ""}], "outputs": [{"name": "vout", "unit": "V"}],
     "parameters": [{"name": "gain", "value": 0.01, "unit": "V/unit"}, {"name": "offset", "value": 0.5, "unit": "V"},
                    {"name": "vdd", "value": 3.3, "unit": "V"}],
     "states": [], "equations": {"vout": "clamp(gain * quantity + offset, 0, vdd)"}},
    {"id": "first_order_lag", "name": "First-order lag", "category": "My parts", "domain": "electrical", "icon": "chip",
     "description": "A low-pass filter / thermal or sensor lag with time constant tau.",
     "inputs": [{"name": "u", "unit": ""}], "outputs": [{"name": "y", "unit": ""}],
     "parameters": [{"name": "tau", "value": 0.05, "unit": "s"}, {"name": "k", "value": 1.0, "unit": ""}],
     "states": [{"name": "x", "initial": 0.0, "derivative": "(k * u - x) / tau"}], "equations": {"y": "x"}},
    {"id": "integrator", "name": "Integrator with limits", "category": "My parts", "domain": "environment",
     "icon": "chip", "description": "Integrates the input, saturating between low and high.",
     "inputs": [{"name": "rate", "unit": ""}], "outputs": [{"name": "level", "unit": ""}],
     "parameters": [{"name": "low", "value": 0.0, "unit": ""}, {"name": "high", "value": 100.0, "unit": ""}],
     "states": [{"name": "q", "initial": 0.0,
                 "derivative": "0 if (q >= high and rate > 0) or (q <= low and rate < 0) else rate"}],
     "equations": {"level": "clamp(q, low, high)"}},
    {"id": "dc_motor", "name": "DC motor", "category": "My parts", "domain": "mechanical", "icon": "motor",
     "description": "Armature R-L, back-EMF, inertia and viscous friction.",
     "inputs": [{"name": "voltage", "unit": "V"}, {"name": "load_torque", "unit": "N*m"}],
     "outputs": [{"name": "speed", "unit": "rad/s"}, {"name": "current", "unit": "A"}, {"name": "angle", "unit": "rad"}],
     "parameters": [{"name": "R", "value": 2.0, "unit": "ohm"}, {"name": "L", "value": 0.5e-3, "unit": "H"},
                    {"name": "kt", "value": 0.01, "unit": "N*m/A"}, {"name": "J", "value": 1e-6, "unit": "kg*m^2"},
                    {"name": "b", "value": 1e-6, "unit": "N*m*s"}],
     "states": [{"name": "i", "initial": 0.0, "derivative": "(voltage - R * i - kt * w) / L"},
                {"name": "w", "initial": 0.0, "derivative": "(kt * i - b * w - load_torque) / J"},
                {"name": "theta", "initial": 0.0, "derivative": "w"}],
     "equations": {"speed": "w", "current": "i", "angle": "theta"}},
    {"id": "thermal_mass", "name": "Heated body", "category": "My parts", "domain": "thermal", "icon": "chip",
     "description": "Heat capacity with heater power in and losses to ambient through a thermal resistance.",
     "inputs": [{"name": "power", "unit": "W"}, {"name": "ambient", "unit": "degC"}],
     "outputs": [{"name": "temperature", "unit": "degC"}],
     "parameters": [{"name": "C", "value": 50.0, "unit": "J/K"}, {"name": "Rth", "value": 5.0, "unit": "K/W"},
                    {"name": "T0", "value": 25.0, "unit": "degC"}],
     "states": [{"name": "T", "initial": 25.0, "derivative": "(power - (T - ambient) / Rth) / C"}],
     "equations": {"temperature": "T"}},
]

BUS_PINS = {
    "i2c": [("SDA", ""), ("SCL", "")], "spi": [("SCK", ""), ("MOSI", ""), ("MISO", ""), ("CS", "")],
    "qspi": [("SCK", ""), ("IO0", ""), ("IO1", ""), ("IO2", ""), ("IO3", ""), ("CS", "")],
    "uart": [("TX", ""), ("RX", "")], "gpio": [("IO", "")], "pwm": [("PWM", "")], "analog": [("AOUT", "V")],
    "gpio_pwm": [("PWM", "")], "gpio_serial": [("DIN", "")], "gpio_pulse": [("PULSE", "")],
    "gpio_trigger_echo": [("TRIG", ""), ("ECHO", "")], "step_dir": [("STEP", ""), ("DIR", ""), ("EN", "")],
    "quadrature": [("A", ""), ("B", "")], "onewire": [("DQ", "")], "i2s": [("BCLK", ""), ("WS", ""), ("SD", "")],
    "jtag": [("TCK", ""), ("TMS", ""), ("TDI", ""), ("TDO", "")], "swd": [("SWCLK", ""), ("SWDIO", "")], "nand": [("IO0-IO7", ""), ("CLE", ""), ("ALE", ""), ("CE", ""), ("RE", ""), ("WE", ""), ("RB", "")],
    "hub75": [("RGB1", ""), ("RGB2", ""), ("A-E", ""), ("CLK", ""), ("LAT", ""), ("OE", "")],
    "parallel": [("D0-D7", ""), ("WR", ""), ("RS", "")], "dsi": [("CLK", ""), ("D0", ""), ("D1", "")],
}


def bus_pins(bus: str) -> list[str]:
    """The interface pins of a catalog bus value such as "i2c+spi" or "uart_i2c" (each interface once)."""
    bus = bus.lower().strip()
    if bus in BUS_PINS:
        return [name for name, _ in BUS_PINS[bus]]
    pins: list[str] = []
    for part in re.split(r"[+_]", bus):
        for name, _ in BUS_PINS.get(part, []):
            if name not in pins:
                pins.append(name)
    return pins or ["IO"]


def from_catalog(component: dict[str, Any]) -> dict[str, Any]:
    """A starting spec for a catalog component: its bus pins and a value output to shape."""
    model = str(component.get("model") or component.get("id") or "part")
    part_id = re.sub(r"[^a-z0-9_]+", "_", model.lower()).strip("_") or "part"
    if part_id[0].isdigit():
        part_id = "p_" + part_id
    kind = str(component.get("kind") or "sensor")
    bus = str(component.get("bus") or "gpio").lower()
    spec: dict[str, Any] = {
        "id": part_id, "name": f"{component.get('vendor') or ''} {model}".strip(), "category": "My parts",
        "domain": "electrical", "icon": "chip",
        "description": f"{kind} on {bus.upper()} (from the component catalog, {component.get('id')})",
        "parameters": [], "states": [],
    }
    if kind == "actuator":
        spec["inputs"] = [{"name": "command", "unit": ""}]
        spec["outputs"] = [{"name": "position", "unit": ""}]
        spec["parameters"] = [{"name": "tau", "value": 0.1, "unit": "s"}]
        spec["states"] = [{"name": "p", "initial": 0.0, "derivative": "(command - p) / tau"}]
        spec["equations"] = {"position": "p"}
    else:
        spec["inputs"] = [{"name": "quantity", "unit": ""}]
        spec["outputs"] = [{"name": "reading", "unit": ""}]
        spec["parameters"] = [{"name": "scale", "value": 1.0, "unit": ""}, {"name": "offset", "value": 0.0, "unit": ""}]
        spec["equations"] = {"reading": "scale * quantity + offset"}
    spec["bus_pins"] = bus_pins(bus)
    return spec
