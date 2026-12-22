"""The electrical and thermal side of a board: a SPICE circuit made from its description (board.yaml).

Every part becomes a small circuit between the MCU's pins, the supply and ground: a built-in one for its kind, a plain
supply current for a chip, or the part's own model (a ``.model`` or ``.subckt`` from its maker). What flows into a part
times the voltage there is its heat; that goes through a thermal resistance into the board and from it into the air.
Temperatures are voltages in that network: ``v(t_led1)`` is the temperature of led1 in degrees Celsius.

In board.yaml, all optional::

    spice: {supply: 3.3, ambient: 25, mcu_ma: 20, mcu_rth: 40}
    parts:
      - {id: q1, kind: relay, pin: PB13, spice: {model: ".subckt DRV in vdd gnd ...", nodes: {in: pin}, rth: 90}}

A part's ``spice``: ``model`` (the text), ``nodes`` (port of the subcircuit: a role of the part, a pin, vdd, v5, gnd or
temp), ``params``, ``current_ma`` (what a chip draws), ``ohm`` (the resistor in series with an LED), ``rth`` (K/W, to the
board), ``cth`` (J/K), ``on`` (is it on, or pressed) and ``off: true`` to leave it out.
The figures not given are typical ones for the kind, not from a datasheet: ``estimated`` names the parts they are used for.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import displays
from .kinds import COLORS, KINDS
from .spec import BoardError, outline

OUTPUT_OHM = 40.0                                          # of an MCU pin that drives
PULL_UP = 40e3
AIR = 10.0                                                 # W/m2K, still air on both sides of the board
# typical supply current in mA: by group, then the kinds that differ
CURRENT = {"Displays": 20.0, "Touch": 3.0, "Sensors": 1.0, "Sound": 5.0, "Actuators": 5.0, "Indicators": 5.0, "Controls": 0.0, "Other": 2.0}
CURRENT_OF = {"flash": 4.0, "servo": 10.0, "gnss": 25.0, "camera": 60.0, "microphone": 0.5, "analog_sensor": 0.5, "stepper": 20.0,
              "smart_servo": 50.0, "hub75": 500.0, "display": 20.0}
ON_5V = {"servo", "pixels", "dotstar", "dotstar_sk9822", "pwm_fan", "smart_servo", "hub75", "relay"}
VF = {"red": 1.9, "orange": 2.0, "amber": 2.0, "yellow": 2.05}      # at 10 mA; blue, white and the rest: 3.0
MODEL_TYPES = {"d", "npn", "pnp", "nmos", "pmos", "njf", "pjf", "nmf", "pmf", "sw", "csw", "r", "res", "c", "l", "vdmos", "vdmosn", "vdmosp"}
_NAME = re.compile(r"^[A-Za-z_][\w.\-+]*$")
_PARAMS = re.compile(r"^[\w=.+\-*/(){}, \t]*$")


# -- the part's own model ------------------------------------------------------------------------------------------------
def read_model(text: str) -> tuple[list[str], dict[str, list[str]], dict[str, str]]:
    """(lines, {subcircuit: its ports}, {model: its type}) of a maker's model.

    Boards are shared, and ngspice can run programs and read files from a netlist: only device lines, .model, .subckt,
    .param and .func go through. Comments are dropped (``*#`` is a command to ngspice)."""
    lines: list[str] = []
    for raw in str(text).replace("\r", "\n").split("\n"):
        line = re.split(r"\s;|\s\$\s", raw)[0].rstrip()
        if not line.strip() or line.lstrip().startswith(("*", ";", "#", "$")):
            continue
        if line.lstrip().startswith("+") and lines:
            lines[-1] += " " + line.lstrip()[1:].strip()
        else:
            lines.append(line.strip())
    ports: dict[str, list[str]] = {}
    models: dict[str, str] = {}
    depth, kept = 0, []
    for line in lines:
        words = line.split()
        first = words[0].lower()
        if first == ".end":
            continue
        if first == ".subckt":
            if len(words) < 3:
                raise BoardError(f"SPICE model: {line!r} needs a name and its ports")
            if depth == 0:
                named = [w for w in words[2:] if "=" not in w and w.lower() != "params:"]
                ports[words[1].lower()] = [w.lower() for w in named]
            depth += 1
        elif first == ".ends":
            depth -= 1
            if depth < 0:
                raise BoardError("SPICE model: .ends without .subckt")
        elif first == ".model":
            kind = re.match(r"\s*\.model\s+(\S+)\s+([A-Za-z_]\w*)", line, re.I)
            if not kind:
                raise BoardError(f"SPICE model: {line[:60]!r} is not understood")
            if kind[2].lower() not in MODEL_TYPES:
                raise BoardError(f"SPICE model: models of type {kind[2]} are not allowed")
            if depth == 0:
                models[kind[1].lower()] = kind[2].lower()
        elif first in (".param", ".params", ".func"):
            pass
        elif first in (".include", ".inc", ".lib"):
            raise BoardError(f"SPICE model: paste the contents of the file instead of {words[0]}")
        elif first.startswith("."):
            raise BoardError(f"SPICE model: {words[0]} is not allowed in a part's model")
        elif not re.match(r"[bcdefghijklmqrstvwxz]", first):
            raise BoardError(f"SPICE model: {line[:60]!r} is not a device this can use")
        elif depth == 0:
            raise BoardError(f"SPICE model: put {words[0]} inside a .subckt")
        kept.append(line)
    if depth:
        raise BoardError("SPICE model: a .subckt without .ends")
    if not ports and not models:
        raise BoardError("SPICE model: neither a .subckt nor a .model in it")
    return kept, ports, models


def _number(source: dict[str, Any], key: str, default: float, low: float, high: float, who: str) -> float:
    value = source.get(key)
    if value in (None, ""):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise BoardError(f"{who}: {key} {value!r} is not a number") from None
    if not (math.isfinite(number) and low <= number <= high):
        raise BoardError(f"{who}: {key} {number:g} is outside {low:g} to {high:g}")
    return number


def _node(text: Any) -> str:
    return "n_" + re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")


def _color(part: dict[str, Any]) -> str:
    value = str(part.get("color") or "red").lower()
    return value if value in COLORS else next((name for name, code in COLORS.items() if code == value), "white" if value.startswith("#") else "red")


def _area(raw: dict[str, Any]) -> float:
    """Of the board, in square metres."""
    points = outline(raw)
    if not points:
        width, height = (float(v) for v in raw.get("size") or (80, 50))
        return max(width * height, 25.0) * 1e-6
    return max(abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))) / 2, 25.0) * 1e-6


class _Circuit:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.models: list[str] = []
        self.outputs: dict[str, float] = {}                # node of an MCU pin that drives: its level, 0 or 1
        self.nets: set[str] = set()
        self.subckts: dict[str, str] = {}

    def net(self, text: Any) -> str:
        node = _node(text)
        self.nets.add(node)
        return node

    def drive(self, text: Any, level: float) -> str:
        node = self.net(text)
        self.outputs[node] = max(level, self.outputs.get(node, 0.0))
        return node


def circuit(raw: dict[str, Any]) -> dict[str, Any]:
    """{netlist, parts: [{id, label, model, estimated}], notes} of a board. The parts that are on are all on together."""
    displays.register()
    base = raw.get("spice") if isinstance(raw.get("spice"), dict) else {}
    supply = _number(base, "supply", 3.3, 0.5, 60, "the board")
    ambient = _number(base, "ambient", 25.0, -100, 250, "the board")
    mcu_ma = _number(base, "mcu_ma", 20.0, 0, 5000, "the board")
    mcu_rth = _number(base, "mcu_rth", 40.0, 0.01, 10000, "the board")
    c, rows, notes, thermal = _Circuit(), [], [], []
    seen: set[str] = set()

    for part in raw.get("parts") or []:
        kind = KINDS.get(part.get("kind")) if isinstance(part, dict) else None
        own = part.get("spice") if isinstance(part, dict) and isinstance(part.get("spice"), dict) else {}
        if kind is None or own.get("off") or (kind.id == "picture" and not own):
            continue
        pid = str(part.get("id") or "").lower()
        if not re.match(r"^[a-z][a-z0-9_]*$", pid) or pid in seen or pid == "mcu":
            notes.append(f"{part.get('id')}: left out, its id is not usable or not unique")
            continue
        seen.add(pid)
        at = {role.name: (part.get("pins") or {}).get(role.name) or (part.get("pin") if n == 0 else None) for n, role in enumerate(kind.roles)}
        on = own.get("on", kind.group != "Controls")
        body: list[str] = []                               # its inside, between its own terminals
        terminals: dict[str, str] = {}                     # its terminal: the net outside

        def inside(net: str) -> str:
            """The part's side of a net: all it takes from the net flows through one 0 V source."""
            for name, outer in terminals.items():
                if outer == net:
                    return name
            name = f"{pid}_{len(terminals) + 1}"
            terminals[name] = net
            return name

        estimated: list[str] = []
        try:
            text, said = str(own.get("model") or "").strip(), ""
            parsed = read_model(text) if text else None
            rail = "v5" if kind.id in ON_5V else "vdd"
            if parsed and parsed[1]:                       # a subcircuit of its own
                lines, ports, _ = parsed
                name = list(ports)[-1] if not own.get("name") else str(own["name"]).lower()
                if name not in ports:
                    raise BoardError(f"{pid}: its SPICE model has no .subckt {name}")
                given = {str(k).lower(): v for k, v in (own.get("nodes") or {}).items()}
                nodes = []
                for port in ports[name]:
                    want = str(given.get(port) or "").strip() or port
                    if want.lower() in ("0", "gnd", "vss", "agnd", "ground", "com"):
                        nodes.append(inside("0"))
                    elif want.lower() in ("vdd", "vcc", "v+", "3v3", "avdd", "dvdd"):
                        nodes.append(inside("vdd"))
                    elif want.lower() in ("v5", "5v", "vbus"):
                        nodes.append(inside("v5"))
                    elif want.lower() in ("temp", "tj"):
                        nodes.append(f"t_{pid}")
                    elif want in at:
                        if not at[want]:
                            raise BoardError(f"{pid}: port {port} is its {want}, which has no pin yet")
                        nodes.append(inside(c.net(at[want]) if kind.group == "Controls" else c.drive(at[want], 1.0 if on else 0.0)))
                    elif port in given and _NAME.match(want):
                        nodes.append(inside(c.net(want)))
                    else:
                        raise BoardError(f"{pid}: what is port {port} of {name} connected to? One of {', '.join([*at, 'vdd', 'v5', 'gnd', 'temp'])}, or a pin")
                params = str(own.get("params") or "")
                if not _PARAMS.match(params):
                    raise BoardError(f"{pid}: SPICE parameters look like R=10 C=1u")
                joined = "\n".join(lines)
                for one in [*parsed[1], *parsed[2]]:
                    if c.subckts.setdefault(one, joined) != joined:
                        raise BoardError(f"{pid}: another part has a different SPICE model called {one}")
                if joined not in c.models:
                    c.models.append(joined)
                body.append(f"X{pid} {' '.join(nodes)} {name} {params}".rstrip())
                said = name
            elif not any(at.values()) and kind.roles and any(r.required for r in kind.roles):
                raise BoardError(f"{pid}: left out, it has no pin yet")
            elif kind.id in ("led", "rgb_led"):
                diode = next(iter(parsed[2]), "") if parsed else ""
                if diode and parsed[2][diode] != "d":
                    raise BoardError(f"{pid}: an LED takes a .model of type D")
                if diode:
                    joined = "\n".join(parsed[0])
                    if c.subckts.setdefault(diode, joined) != joined:
                        raise BoardError(f"{pid}: another part has a different SPICE model called {diode}")
                    if joined not in c.models:
                        c.models.append(joined)
                    said = diode
                else:
                    estimated.append("LED")
                ohm = _number(own, "ohm", 330.0, 0.01, 1e7, pid)
                if own.get("ohm") in (None, ""):
                    estimated.append("ohm")
                low = bool(part.get("active_low"))
                for n, (role, pin) in enumerate(((r, p) for r, p in at.items() if p), 1):
                    color = _color(part) if kind.id == "led" else role
                    model = diode
                    if not model:
                        model = f"led_{color}"
                        card = f".model {model} D(Is={0.01 / math.exp((VF.get(color, 3.0) - 0.05) / (2 * 0.02585)):.4g} N=2 Rs=5)"
                        if card not in c.models:
                            c.models.append(card)
                    wire = inside(c.drive(pin, (0.0 if on else 1.0) if low else (1.0 if on else 0.0)))
                    a, k = (inside("vdd"), wire) if low else (wire, inside("0"))
                    body += [f"R{pid}_{n} {a} {pid}_m{n} {ohm:g}", f"D{pid}_{n} {pid}_m{n} {k} {model}"]
                said = said or "LED and resistor"
            elif parsed:
                raise BoardError(f"{pid}: a .model alone fits an LED; for a {kind.title} give a .subckt")
            elif kind.group == "Controls" and kind.id != "potentiometer":
                low = bool(part.get("active_low", kind.id != "switch"))
                for n, pin in enumerate((p for p in at.values() if p), 1):
                    wire = inside(c.net(pin))
                    pull, contact = ("vdd", "0") if low else ("0", "vdd")
                    body += [f"R{pid}_p{n} {wire} {inside(pull)} {PULL_UP:g}", f"R{pid}_s{n} {wire} {inside(contact)} {0.05 if on else 1e9:g}"]
                said = "contact and pull resistor"
            elif kind.id == "potentiometer":
                wire = inside(c.net(at["pin"]))
                ohm = _number(own, "ohm", 10e3, 1, 1e8, pid) / 2
                body += [f"R{pid}_1 {inside('vdd')} {wire} {ohm:g}", f"R{pid}_2 {wire} {inside('0')} {ohm:g}"]
                said = "divider, in the middle"
            elif kind.id == "relay":
                if ".model relay_npn NPN(Is=1e-14 Bf=150)" not in c.models:
                    c.models += [".model relay_npn NPN(Is=1e-14 Bf=150)", ".model relay_d D(Is=1e-14)"]
                wire, up, down = inside(c.drive(at["pin"], 1.0 if on else 0.0)), inside(rail), inside("0")
                body += [f"R{pid}_b {wire} {pid}_b 1k", f"Q{pid} {pid}_c {pid}_b {down} relay_npn",
                         f"R{pid}_coil {up} {pid}_c {_number(own, 'ohm', 70.0, 0.1, 1e6, pid):g}", f"D{pid} {pid}_c {up} relay_d"]
                estimated.append("coil")
                said = "transistor and coil"
            else:                                          # a chip: what it draws, falling to nothing with its supply
                usual = CURRENT_OF.get(kind.id, CURRENT.get(kind.group, 2.0))
                current = _number(own, "current_ma", usual, 0, 50000, pid)
                if own.get("current_ma") in (None, ""):
                    estimated.append("current_ma")
                up, down = inside(rail), inside("0")
                body.append(f"B{pid} {up} {down} I = {current / 1000 if on else 0:g}*min(1, max(0, v({up},{down})))")
                for n, pin in enumerate((p for r, p in at.items() if p and next(x for x in kind.roles if x.name == r).what == "pin"), 1):
                    body.append(f"R{pid}_i{n} {inside(c.net(pin))} {down} 1meg")
                said = "supply current"
            w, h = part.get("size") or kind.size
            usual_rth = min(400.0, max(15.0, 900.0 / math.sqrt(max(float(w) * float(h), 1.0))))
            rth = _number(own, "rth", usual_rth, 0.01, 100000, pid)
            cth = _number(own, "cth", max(0.003, float(w) * float(h) * 0.003), 1e-9, 1e6, pid)
        except BoardError as error:
            message = str(error)
            notes.append(message if message.startswith(f"{pid}:") else f"{pid}: {message}")
            continue
        if own.get("rth") in (None, ""):
            estimated.append("rth")
        away = bool(kind.offboard)
        c.lines += [f"* {pid}: {kind.id}, {said}", *(f"V{name} {outer} {name} 0" for name, outer in terminals.items()), *body]
        heat = " + ".join(f"v({name})*i(V{name})" for name in terminals) or "0"
        thermal += [f"Bheat_{pid} p_{pid} 0 V = {heat}", f"Bt_{pid} 0 t_{pid} I = v(p_{pid})",
                    f"Rt_{pid} t_{pid} {'t_air' if away else 't_board'} {rth:.4g}", f"Ct_{pid} t_{pid} 0 {cth:.4g} IC={ambient:g}"]
        rows.append({"id": str(part["id"]), "label": str(part.get("label") or part["id"]), "model": said, "own": bool(text), "estimated": estimated,
                     "rth": round(rth, 1), "terminals": list(terminals)})

    # the MCU: its own current, and its pins behind their resistance; what they give comes out of its supply
    pins, given, inner = [], [], []
    for node, level in sorted(c.outputs.items()):
        name = node[2:]
        pins += [f"Vlevel_{name} level_{name} 0 {level:g}", f"Bout_{name} out_{name} 0 V = v(mcu_vdd)*v(level_{name})",
                 f"Vout_{name} out_{name} drv_{name} 0", f"Rout_{name} drv_{name} {node} {OUTPUT_OHM:g}"]
        given.append(f"max(0, i(Vout_{name}))")
        inner.append(f"v({node})*i(Vout_{name})")
    area = _area(raw)
    head = [f"* {re.sub(r'[^ -~]', '?', str(raw.get('name') or raw.get('id') or 'board'))}: made by embeddyn from board.yaml, do not edit",
            "* v(t_<part>): its temperature in deg C, v(p_<part>): its heat in W. A pin of the MCU: alter Vlevel_<pin> = 0 or 1",
            f"Vsupply vdd 0 {supply:g}", "V5 v5 0 5", f"Vair t_air 0 {ambient:g}",
            "Vmcu vdd mcu_vdd 0", f"Bmcu mcu_vdd 0 I = {mcu_ma / 1000:g}*min(1, max(0, v(mcu_vdd)))" + "".join(f" + {g}" for g in given)]
    tail = [f"Bheat_mcu p_mcu 0 V = v(mcu_vdd)*i(Vmcu)" + "".join(f" - {i}" for i in inner), "Bt_mcu 0 t_mcu I = v(p_mcu)",
            f"Rt_mcu t_mcu t_board {mcu_rth:g}", f"Ct_mcu t_mcu 0 0.05 IC={ambient:g}",
            "* the board, into still air from both sides", f"Rt_board t_board t_air {1 / (2 * AIR * area):.4g}",
            f"Ct_board t_board 0 {area * 1.6e-3 * 1850 * 1000:.4g} IC={ambient:g}"]
    leaks = [f"Rleak_{node[2:]} {node} 0 100meg" for node in sorted(c.nets)]
    netlist = "\n".join([*head, *c.models, *pins, *leaks, *c.lines, "* heat", *thermal, *tail, ".op", ".end"]) + "\n"
    rows.append({"id": "mcu", "label": str(raw.get("mcu") or "MCU"), "model": "supply current and pins", "own": False,
                 "estimated": [k for k in ("mcu_ma", "mcu_rth") if base.get(k) in (None, "")], "rth": mcu_rth, "terminals": []})
    return {"netlist": netlist, "parts": rows, "notes": notes, "supply": supply, "ambient": ambient}


# -- working it out ------------------------------------------------------------------------------------------------------
def solve(raw: dict[str, Any], timeout: float = 20.0) -> dict[str, Any]:
    """The circuit with the steady state in it: each part's ``mw`` and ``celsius``, the board's temperature and its supply current."""
    made = circuit(raw)
    names = [f"{kind}_{row['id'].lower()}" for row in made["parts"] for kind in ("p", "t")] + ["t_board", "vsupply#branch", "v5#branch"]
    # in a process of its own: a bad model can end ngspice, and a running simulation has the library already
    try:
        done = subprocess.run([sys.executable, "-c", "from embeddyn.mechatronics.boardkit.spice import _worker; _worker()"], text=True, capture_output=True,
                              input=json.dumps({"netlist": made["netlist"], "names": names}), timeout=timeout, cwd=str(Path(__file__).resolve().parents[3]))
        answer = json.loads(done.stdout.strip().splitlines()[-1]) if done.stdout.strip() else {"error": (done.stderr.strip().splitlines() or ["ngspice ended"])[-1]}
    except subprocess.TimeoutExpired:
        answer = {"error": f"ngspice found no answer in {timeout:g} s"}
    except ValueError:
        answer = {"error": "ngspice gave no usable answer"}
    made["error"] = answer.get("error", "")
    values = answer.get("values")
    if values:
        for row in made["parts"]:
            row["mw"], row["celsius"] = round(values[f"p_{row['id'].lower()}"] * 1000, 3), round(values[f"t_{row['id'].lower()}"], 2)
        made["board_celsius"] = round(values["t_board"], 2)
        made["supply_ma"], made["supply5_ma"] = round(-values["vsupply#branch"] * 1000, 3), round(-values["v5#branch"] * 1000, 3)
    return made


def _worker() -> None:
    from ..adapters.ngspice_shared import NgspiceError, _Ngspice, find_library
    asked = json.loads(sys.stdin.read())
    try:
        spice = _Ngspice.acquire(find_library(), object())
        spice.load([line for line in asked["netlist"].splitlines() if line.strip()])
        spice.command("run")
        try:
            values = {name: spice.vector(name)[-1] for name in asked["names"]}
        except NgspiceError:
            raise NgspiceError("ngspice found no steady state:\n" + "\n".join(spice.output[-8:])) from None
        if not all(math.isfinite(v) for v in values.values()):
            raise NgspiceError("ngspice's answer is not finite")
        answer: dict[str, Any] = {"values": values}
    except (NgspiceError, OSError) as error:
        answer = {"error": str(error)}
    print("\n" + json.dumps(answer), flush=True)
