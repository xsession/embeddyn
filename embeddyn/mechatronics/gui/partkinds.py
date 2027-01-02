"""The specialised part editors of Add component (static/partforms.js): what they describe, as library parts.

A part is ``<id>.part.json`` in the parts folder (beside the equation parts of builder.py, or in a private library):
``{"id", "name", "kind", "description", ...}``. What follows depends on the kind:

* ``thermal``      bodies with a heat capacity, heat paths between them and to the surroundings,
* ``mechanical``   inertias or masses on springs, dampers, gears and friction, turning or sliding,
* ``detector``     X-ray detector modules side by side, imaging/detectors.py,
* ``antenna``      wires, a patch or a horn, solved by rf/design/ownantenna.py,
* ``environment``  signals that run over the time: points, sine, step, ramp, pulse, with noise.
  These three are written out as equations (:func:`to_spec`) and simulated like an equation part.
* ``electrical``   a circuit, drawn or as a SPICE script, simulated by ngspice (:func:`netlist`).
* ``source``, ``instrument``, ``scene``  one of the Lab's own sources, instruments or 3-D bodies, set up and named.
* ``bus``          a named bus or radio channel.
* ``version``      one's own version of a ready part: a motor, a sensor, a board … with other values or firmware.

:func:`check` says what is wrong or missing in words, :func:`test` runs the part alone.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from pathlib import Path
from typing import Any

from . import bodymodel, builder, panelmodel, partmath
from .builder import BuilderError

SUFFIX = ".part.json"
KINDS = ("electrical", "thermal", "mechanical", "environment", "source", "instrument", "scene", "bus", "version", "mechanism", "system", "antenna", "detector")
MODELLED = ("thermal", "mechanical", "environment")
SETUPS = ("source", "instrument", "scene")
MODELS = {bodymodel.PART: bodymodel, panelmodel.PART: panelmodel}       # made of their own parts: who checks them and knows the pins
MODES = ("mean", "last", "rms", "min", "max")
PREFIX = "made_"
AIR = "surroundings"                                     # the far end of a heat path that leaves the part
GROUND = "ground"                                        # and of a spring or gear that is fixed


def _name(value: Any, what: str) -> str:
    return builder._identifier(value, what)


def _number(value: Any, what: str, low: float | None = None, above: float | None = None) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise BuilderError(f"{what} needs a number") from None
    if not math.isfinite(number) or (low is not None and number < low) or (above is not None and number <= above):
        raise BuilderError(f"{what} must be {'more than' if above is not None else 'at least'} {above if above is not None else low:g}")
    return number


def _unique(names: list[str], what: str) -> None:
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise BuilderError(f"two {what} are called {', '.join(twice)}")


# -- thermal, mechanical, environment: written out as equations ------------------------------------------------------------

def _pushed(body: dict[str, Any], name: str, what: str) -> tuple[str, str]:
    """The pin that heats or drives a body, and its part of it: bodies made by one row can share one pin."""
    if body.get("shared") and int(body.get("_n") or 1) > 1:
        return f"{body['_of']}_{what}", f" / {body['_n']}"
    return f"{name}_{what}", ""


def _thermal(doc: dict[str, Any]) -> dict[str, Any]:
    bodies = list(doc.get("bodies") or [])
    if not bodies:
        raise BuilderError("add a body: something that gets warm")
    names = [_name(b.get("name"), "a body's name") for b in bodies]
    _unique([*names, AIR], "bodies")
    inputs, outputs, equations, states = [], [], {}, []
    follow = bool(doc.get("ambient_pin"))
    parameters = [] if follow else [{"name": "ambient", "value": _number(doc.get("ambient", 25), "the surroundings' temperature"), "unit": "degC"}]
    if follow:
        inputs.append({"name": "ambient", "unit": "degC"})
    flows: dict[str, list[str]] = {n: [] for n in names}
    for number, path in enumerate(doc.get("paths") or [], 1):
        a, b = str(path.get("a")), str(path.get("b"))
        for end in (a, b):
            if end not in (*names, AIR):
                raise BuilderError(f"heat path {number} ends at {end!r}, which is no body")
        if a == b:
            raise BuilderError(f"heat path {number} starts and ends at {a}")
        r, kind = f"R{number}", str(path.get("kind") or "resistance")
        t = {end: "ambient" if end == AIR else f"T_{end}" for end in (a, b)}
        if kind == "resistance":
            parameters.append({"name": r, "value": _number(path.get("resistance"), f"the resistance {a} to {b}", above=0), "unit": "K/W"})
            warm, by = f"({t[a]} - {t[b]})", f" / {r}"
        elif kind == "convection":                       # what a surface gives to the air or a liquid
            parameters.append({"name": r, "value": _number(path.get("area"), f"the area {a} to {b}", above=0) * _number(path.get("film", 10), f"the film coefficient {a} to {b}", above=0), "unit": "W/K"})
            warm, by = f"({t[a]} - {t[b]})", f" * {r}"
        elif kind == "radiation":
            shine = _number(path.get("emissivity", 0.9), f"the emissivity {a} to {b}", above=0)
            if shine > 1:
                raise BuilderError(f"the emissivity {a} to {b} is at most 1")
            parameters.append({"name": r, "value": _number(path.get("area"), f"the area {a} to {b}", above=0) * shine, "unit": "m^2"})
            warm, by = f"(({t[a]} + 273.15) ** 4 - ({t[b]} + 273.15) ** 4)", f" * 5.670374e-8 * {r}"
        elif kind == "flow":                             # a liquid that runs from a to b and takes its warmth along
            parameters.append({"name": r, "value": _number(path.get("rate"), f"the flow {a} to {b}", above=0) * _number(path.get("specific", 4180), f"the specific heat {a} to {b}", above=0), "unit": "W/K"})
            warm, by = f"({t[a]} - {t[b]})", f" * {r}"
        else:
            raise BuilderError(f"heat path {number}: no kind {kind!r}")
        if path.get("pin"):                              # a fan, a pump, a valve: the pin says how much of it, 0 … 1
            pin = _name(path["pin"], f"the pin of heat path {number}")
            if pin not in [p["name"] for p in inputs]:
                inputs.append({"name": pin, "unit": ""})
            by += f" * clamp({pin}, 0, 1)"
            if path.get("power") not in (None, "", 1):   # the heat that moving air takes grows more slowly than its speed
                parameters.append({"name": f"n{number}", "value": _number(path["power"], f"the power of the pin of heat path {number}", above=0), "unit": ""})
                by += f" ** n{number}"
        if a != AIR and kind != "flow":
            flows[a].append(f"-{warm}{by}")
        if b != AIR:
            flows[b].append(f"{warm}{by}")
    for body, name in zip(bodies, names):
        parameters.append({"name": f"C_{name}", "value": _number(body.get("capacity"), f"the heat capacity of {name}", above=0), "unit": "J/K"})
        terms = list(flows[name])
        if body.get("heat"):
            pin, part = _pushed(body, name, "heat")
            if pin not in [p["name"] for p in inputs]:
                inputs.append({"name": pin, "unit": "W"})
            terms.insert(0, pin + part)
        if body.get("power") not in (None, "", 0):
            parameters.append({"name": f"P_{name}", "value": _number(body["power"], f"the own heat of {name}"), "unit": "W"})
            terms.insert(0, f"P_{name}")
        initial = body.get("initial")
        states.append({"name": f"T_{name}", "initial": _number(doc.get("ambient", 25) if initial in (None, "") else initial, f"the start temperature of {name}"),
                       "derivative": f"({' + '.join(terms) or '0'}) / C_{name}"})
        if body.get("output", True):
            outputs.append({"name": f"{name}_temp", "unit": "degC"})
            equations[f"{name}_temp"] = f"T_{name}"
        if body.get("alarm") not in (None, ""):
            parameters.append({"name": f"alarm_{name}", "value": _number(body["alarm"], f"the alarm of {name}"), "unit": "degC"})
            outputs.append({"name": f"{name}_hot", "unit": ""})
            equations[f"{name}_hot"] = f"1.0 if T_{name} >= alarm_{name} else 0.0"
    if not outputs:
        raise BuilderError("no temperature comes out: tick Temperature out on a body")
    return {"domain": "thermal", "icon": "thermo", "inputs": inputs, "outputs": outputs, "parameters": parameters, "states": states, "equations": equations}


def _mechanical(doc: dict[str, Any]) -> dict[str, Any]:
    turning = str(doc.get("motion") or "rotary") == "rotary"
    force, place, speed = ("N*m", "rad", "rad/s") if turning else ("N", "m", "m/s")
    what, pos, vel, push = ("inertia", "angle", "speed", "torque") if turning else ("mass", "position", "speed", "force")
    bodies = list(doc.get("bodies") or [])
    if not bodies:
        raise BuilderError(f"add a body: something with {what}")
    names = [_name(b.get("name"), "a body's name") for b in bodies]
    _unique([*names, GROUND], "bodies")
    inputs, outputs, parameters, states, equations = [], [], [], [], {}
    forces: dict[str, list[str]] = {n: [] for n in names}
    for number, c in enumerate(doc.get("couplings") or [], 1):
        a, b = str(c.get("a")), str(c.get("b"))
        for end in (a, b):
            if end not in (*names, GROUND):
                raise BuilderError(f"coupling {number} ends at {end!r}, which is no body")
        if a == b or a == GROUND:
            raise BuilderError(f"coupling {number}: choose a body, then another body or the ground")
        k, d, n = f"k{number}", f"d{number}", f"ratio{number}"
        parameters += [{"name": k, "value": _number(c.get("stiffness", 0), f"the stiffness {a} to {b}", low=0), "unit": f"{force}/{place}"},
                       {"name": d, "value": _number(c.get("damping", 0), f"the damping {a} to {b}", low=0), "unit": f"{force}*s/{place}"}]
        ratio = _number(c.get("ratio", 1) or 1, f"the gear ratio {a} to {b}")
        if not ratio:
            raise BuilderError(f"the gear ratio {a} to {b} cannot be 0")
        parameters.append({"name": n, "value": ratio, "unit": ""})
        far = ("0", "0") if b == GROUND else (f"x_{b}", f"v_{b}")
        wound = f"(x_{a} / {n} - {far[0]})"
        play = _number(c.get("play", 0) or 0, f"the play {a} to {b}", low=0)
        if play:                                          # loose teeth: nothing is passed on until the gap is closed
            parameters.append({"name": f"play{number}", "value": play, "unit": place})
            wound = f"({wound} - clamp({wound}, -play{number} / 2, play{number} / 2))"
        pull = f"({k} * {wound} + {d} * (v_{a} / {n} - {far[1]}){f' * (1.0 if abs(x_{a} / {n} - {far[0]}) >= play{number} / 2 else 0.0)' if play else ''})"       # on b; a feels it through the gear
        forces[a].append(f"-{pull} / {n}")
        if b != GROUND:
            forces[b].append(pull)
    for body, name in zip(bodies, names):
        parameters += [{"name": f"m_{name}", "value": _number(body.get("inertia"), f"the {what} of {name}", above=0), "unit": "kg*m^2" if turning else "kg"},
                       {"name": f"b_{name}", "value": _number(body.get("friction", 0) or 0, f"the viscous friction of {name}", low=0), "unit": f"{force}*s/{place}"},
                       {"name": f"dry_{name}", "value": _number(body.get("dry", 0) or 0, f"the dry friction of {name}", low=0), "unit": force},
                       {"name": f"load_{name}", "value": _number(body.get("load", 0) or 0, f"the constant load on {name}"), "unit": force}]
        terms = list(forces[name])
        if body.get("push"):
            pin, part = _pushed(body, name, push)
            if pin not in [p["name"] for p in inputs]:
                inputs.append({"name": pin, "unit": force})
            terms.insert(0, pin + part)
        for end, sign in (("low", "<"), ("high", ">")):  # a stop: a stiff buffer that only pushes back
            if body.get(end) not in (None, ""):
                at = f"{end}_{name}"
                parameters.append({"name": at, "value": _number(body[end], f"the {'lowest' if end == 'low' else 'highest'} {pos} of {name}"), "unit": place})
                hard = 4e4 * _number(body.get("inertia"), f"the {what} of {name}", above=0)      # a buffer of 32 Hz, well damped
                terms.append(f"(-({hard!r} * (x_{name} - {at}) + {hard / 200!r} * v_{name}) if x_{name} {sign} {at} else 0.0)")
        if body.get("low") not in (None, "") and body.get("high") not in (None, "") and float(body["low"]) >= float(body["high"]):
            raise BuilderError(f"{name}: its lowest {pos} must be below its highest")
        if turning and body.get("weight") not in (None, "", 0):
            parameters.append({"name": f"weight_{name}", "value": _number(body["weight"], f"the pull of the weight of {name}"), "unit": force})
            terms.append(f"-weight_{name} * sin(x_{name})")
        terms += [f"-b_{name} * v_{name}", f"-dry_{name} * tanh(v_{name} / 0.01)", f"-load_{name}"]
        states += [{"name": f"x_{name}", "initial": _number(body.get("start", 0) or 0, f"the start {pos} of {name}"), "derivative": f"v_{name}"},
                   {"name": f"v_{name}", "initial": 0.0, "derivative": f"({' + '.join(terms)}) / m_{name}"}]
        for wanted, pin, unit, state in (("place", pos, place, "x"), ("speed", vel, speed, "v")):
            if body.get(wanted, True):
                outputs.append({"name": f"{name}_{pin}", "unit": unit})
                equations[f"{name}_{pin}"] = f"{state}_{name}"
    if not outputs:
        raise BuilderError(f"nothing comes out: tick {pos.capitalize()} or Speed on a body")
    return {"domain": "mechanical", "icon": "gear" if turning else "linear", "inputs": inputs, "outputs": outputs, "parameters": parameters,
            "states": states, "equations": equations}


SHAPES: dict[str, list[tuple[str, float]]] = {
    "constant": [("value", 1)], "step": [("before", 0), ("after", 1), ("at", 1)], "ramp": [("start", 0), ("end", 1), ("from", 0), ("to", 10)],
    "sine": [("mean", 0), ("amplitude", 1), ("period", 1), ("phase", 0)], "pulse": [("low", 0), ("high", 1), ("period", 1), ("width", 0.5)], "points": [],
    "move": [("start", 0), ("end", 1), ("at", 0), ("fastest", 1), ("acceleration", 5)], "formula": []}


def _move(p: dict[str, float], name: str, repeat: float) -> str:
    """From one place to another as a drive does it: speed up, run, slow down."""
    way, v, a = p["end"] - p["start"], p["fastest"], p["acceleration"]
    if v <= 0 or a <= 0:
        raise BuilderError(f"{name}: its speed and its acceleration must be above 0")
    far, up = abs(way), v / a
    if far < v * up:                                      # too short to get to full speed
        up = math.sqrt(far / a) if far else 0.0
        v = a * up
    whole = up + (far / v if v else 0.0)
    if repeat and repeat < p["at"] + whole:
        raise BuilderError(f"{name}: the move takes until {p['at'] + whole:.4g} s, but it repeats after {repeat:g} s")
    now, side = f"({f'fmod(t, {repeat!r})' if repeat else 't'} - {p['at']!r})", 1.0 if way >= 0 else -1.0
    if not far:
        return f"{p['start']!r}"
    return (f"({p['start']!r} + {side!r} * (0.0 if {now} <= 0 else {a / 2!r} * {now} ** 2 if {now} < {up!r} else "
            f"{a * up * up / 2!r} + {v!r} * ({now} - {up!r}) if {now} < {whole - up!r} else {far!r} - {a / 2!r} * ({whole!r} - {now}) ** 2 if {now} < {whole!r} else {far!r}))")


def _points(points: Any, name: str, repeat: float) -> str:
    try:
        table = sorted((float(t), float(v)) for t, v in points)
    except (TypeError, ValueError):
        raise BuilderError(f"{name}: every point needs a time and a value") from None
    if len(table) < 2:
        raise BuilderError(f"{name}: at least two points make a curve")
    if len(table) > 40:
        raise BuilderError(f"{name}: at most 40 points; play a longer record with CSV replay")
    if any(b[0] - a[0] <= 0 for a, b in zip(table, table[1:])):
        raise BuilderError(f"{name}: two points have the same time; move one a little later for a step")
    now = f"fmod(t, {repeat!r})" if repeat else "t"
    text = repr(table[-1][1])
    for (t0, v0), (t1, v1) in reversed(list(zip(table, table[1:]))):
        text = f"({v0!r} + {(v1 - v0) / (t1 - t0)!r} * ({now} - {t0!r}) if {now} < {t1!r} else {text})"
    return f"({table[0][1]!r} if {now} < {table[0][0]!r} else {text})"


def _environment(doc: dict[str, Any]) -> dict[str, Any]:
    signals = list(doc.get("signals") or [])
    if not signals:
        raise BuilderError("add a signal: a temperature, a load, a set-point over the time")
    names = [_name(s.get("name"), "a signal's name") for s in signals]
    _unique(names, "signals")
    outputs, parameters, equations = [], [], {}
    inputs = [{"name": _name(p.get("name"), "an input's name"), "unit": str(p.get("unit") or "")} for p in doc.get("inputs") or []]
    _unique([*names, *(p["name"] for p in inputs)], "signals or inputs")
    words = " ".join(str(s.get("formula") or "") for s in signals if s.get("shape") == "formula")
    for key, value in (doc.get("_values") or {}).items():        # so that they can be set on the placed part as well
        if re.search(rf"\b{re.escape(key)}\b", words):
            parameters.append({"name": key, "value": value, "unit": next((str(v.get("unit") or "") for v in doc.get("values") or [] if v.get("name") == key), "")})
    for signal, name in zip(signals, names):
        shape = str(signal.get("shape") or "constant")
        if shape not in SHAPES:
            raise BuilderError(f"{name}: no shape {shape!r}")
        p = {}
        for key, default in SHAPES[shape] if shape != "move" else ():
            p[key] = f"{name}_{key}"
            value = _number(signal.get(key, default), f"{name}: {key}", above=0 if key == "period" else None)
            parameters.append({"name": p[key], "value": value, "unit": "s" if key in ("at", "from", "to", "period", "width") else "deg" if key == "phase" else str(signal.get("unit") or "")})
        if shape == "constant":
            text = p["value"]
        elif shape == "step":
            text = f"({p['before']} if t < {p['at']} else {p['after']})"
        elif shape == "ramp":
            if float(signal.get("to", 10)) <= float(signal.get("from", 0)):
                raise BuilderError(f"{name}: the ramp must end after it starts")
            text = f"({p['start']} + ({p['end']} - {p['start']}) * clamp((t - {p['from']}) / ({p['to']} - {p['from']}), 0, 1))"
        elif shape == "sine":
            text = f"({p['mean']} + {p['amplitude']} * sin(2 * pi * t / {p['period']} + radians({p['phase']})))"
        elif shape == "pulse":
            text = f"({p['high']} if fmod(t, {p['period']}) < {p['width']} else {p['low']})"
        elif shape == "formula":
            text = str(signal.get("formula") or "").strip().replace("^", "**")
            if not text:
                raise BuilderError(f"{name}: write its formula, for example 10 * sin(2 * pi * t)")
            for word, number in (("i", signal.get("_i") or 1), ("n", signal.get("_n") or 1)):
                text = re.sub(rf"\b{word}\b", f"{number}", text)
            text = f"({text})"
        elif shape == "move":
            text = _move({key: _number(signal.get(key, default), f"{name}: {key}") for key, default in SHAPES[shape]}, name, _number(signal.get("repeat", 0) or 0, f"{name}: repeat", low=0))
        else:
            repeat = _number(signal.get("repeat", 0) or 0, f"{name}: repeat", low=0)
            text = _points(signal.get("points") or [], name, repeat)
        noise = _number(signal.get("noise", 0) or 0, f"{name}: noise", low=0)
        if noise:                                         # the same at every run, so that runs can be compared
            parameters.append({"name": f"{name}_noise", "value": noise, "unit": str(signal.get("unit") or "")})
            text += f" + {name}_noise * (sin(t * 811.7 + 1.3) + sin(t * 1319.3 + 4.1) + sin(t * 2203.9 + 2.2)) / 3"
        outputs.append({"name": name, "unit": str(signal.get("unit") or "")})
        equations[name] = text
    return {"domain": "environment", "icon": "wave", "inputs": inputs, "outputs": outputs, "parameters": parameters, "states": [], "equations": equations}


def to_spec(doc: dict[str, Any], given: dict[str, float] | None = None) -> dict[str, Any]:
    """A thermal, mechanical or environment part as an equation part (builder.py); ``given``: other values of its parameters."""
    doc = partmath.plain(doc, given)
    made = {"thermal": _thermal, "mechanical": _mechanical, "environment": _environment}[doc["kind"]](doc)
    return builder.normalize({"id": doc["id"], "name": doc["name"], "category": "My parts", "description": doc.get("description") or "", **made})


# -- electrical: a drawing or a script, as a netlist with its pins ----------------------------------------------------------

# type -> (pins, first letter, what follows the nets, the value it starts with, model card)
ELEMENTS: dict[str, tuple[tuple[str, ...], str, str, str, str]] = {
    "resistor": (("1", "2"), "R", "{v}", "1k", ""), "capacitor": (("1", "2"), "C", "{v}", "100n", ""), "inductor": (("1", "2"), "L", "{v}", "10m", ""),
    "diode": (("A", "K"), "D", "DGEN", "", ".model DGEN D(IS=2.5n RS=0.57 N=1.75 CJO=4p TT=12n)"),
    "led": (("A", "K"), "D", "DLED", "", ".model DLED D(IS=1e-20 N=1.8 RS=5)"),
    "zener": (("A", "K"), "D", "DZ{id}", "5.1", ".model DZ{id} D(IS=1n N=1.5 RS=2 BV={v} IBV=5m)"),
    "npn": (("C", "B", "E"), "Q", "QNPN", "", ".model QNPN NPN(IS=1e-14 BF=200 VAF=100 CJC=4p CJE=8p TF=400p)"),
    "pnp": (("C", "B", "E"), "Q", "QPNP", "", ".model QPNP PNP(IS=1e-14 BF=200 VAF=100 CJC=5p CJE=10p TF=600p)"),
    "nmos": (("D", "G", "S"), "M", "{n2} MNCH W=1 L=1u", "", ".model MNCH NMOS(LEVEL=1 VTO=1.8 KP=20u LAMBDA=0.01)"),
    "pmos": (("D", "G", "S"), "M", "{n2} MPCH W=1 L=1u", "", ".model MPCH PMOS(LEVEL=1 VTO=-1.8 KP=10u LAMBDA=0.01)"),
    "supply": (("+", "-"), "V", "DC {v}", "5", ""), "signal": (("+", "-"), "V", "{v}", "SIN(0 1 1k)", ""),
    "current_source": (("+", "-"), "I", "DC {v}", "10m", ""), "ammeter": (("1", "2"), "V", "0", "", ""),
    "opamp": (("+", "-", "out"), "", "", "0 5", ""), "switch": (("1", "2", "C"), "", "", "2.5", ""),
    "battery": (("+", "-"), "", "", "24 0.05", ""), "transformer": (("p1", "p2", "s1", "s2"), "", "", "0.1", ""), "power_load": (("+", "-"), "", "", "50", ""),
    "ground": (("gnd",), "", "", "", ""), "in_v": (("pin",), "", "", "", ""), "in_i": (("pin",), "", "", "", ""), "out_v": (("pin",), "", "", "mean", ""),
}
_VALUE = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?\s*(t|g|meg|k|m|u|µ|n|p|f)?\s*(ohm|Ω|f|h|v|a|hz)?$", re.I)
_SAFE = re.compile(r"^\s*\.(control|endc|include|inc|lib|shell)\b|\bfile\s*=|`", re.I | re.M)


def _nets(parts: list[dict[str, Any]], links: list[Any]) -> dict[str, str]:
    """pin key ``id|pin`` -> net; everything that touches a ground is ``0``."""
    root = {f"{p['id']}|{pin}": f"{p['id']}|{pin}" for p in parts for pin in ELEMENTS[p["type"]][0]}

    def find(k: str) -> str:
        while root[k] != k:
            root[k] = root[root[k]]
            k = root[k]
        return k

    for a, b in links:
        if a in root and b in root:
            root[find(a)] = find(b)
    grounded = {find(f"{p['id']}|gnd") for p in parts if p["type"] == "ground"}
    names: dict[str, str] = {}
    for p in parts:                                       # a net with a pin of the part is named after it
        if p["type"] in ("in_v", "in_i", "out_v"):
            names.setdefault(find(f"{p['id']}|pin"), "net_" + str(p.get("name") or p["id"]).lower())
    out = {}
    for key in root:
        top = find(key)
        out[key] = "0" if top in grounded else names.setdefault(top, f"n{len(names) + 1}")
    return out


def drawn(doc: dict[str, Any]) -> tuple[str, list[dict[str, Any]], list[str]]:
    """The drawing as (netlist, pins, warnings)."""
    drawing, given = doc.get("drawing") or {}, partmath.values(doc)
    parts, links = list(drawing.get("parts") or []), list(drawing.get("links") or [])
    if not parts:
        raise BuilderError("the drawing is empty: put parts on it from the left")
    for p in parts:
        if p.get("type") not in ELEMENTS:
            raise BuilderError(f"no circuit element {p.get('type')!r}")
        _name(p.get("id"), "an element's name")
    _unique([str(p["id"]).lower() for p in parts], "elements")
    if not any(p["type"] == "ground" for p in parts):
        raise BuilderError("the circuit needs a Ground: every voltage is measured against it")
    nets = _nets(parts, links)
    joined: dict[str, int] = {}
    for net in nets.values():
        joined[net] = joined.get(net, 0) + 1
    warnings, lines, models, pins = [], [], {}, []
    for p in parts:
        kind, ident = p["type"], str(p["id"])
        names, letter, tail, start, model = ELEMENTS[kind]
        at = [nets[f"{ident}|{pin}"] for pin in names]
        value = str(p.get("value") if p.get("value") not in (None, "") else start).strip()
        value = partmath.in_text(value, given, ident)
        if re.search(r"[\r\n;]", value) or _SAFE.search(value):
            raise BuilderError(f"{ident}: {value!r} is not a value")
        if kind in ("resistor", "capacitor", "inductor", "supply", "current_source", "zener") and not _VALUE.match(value):
            raise BuilderError(f"{ident}: {value!r} is no value; write 4.7k, 100n, 10m")
        value = re.sub(r"\s*(ohm|Ω|hz)$", "", value, flags=re.I).replace("µ", "u")
        if letter in ("R", "C", "L", "V", "I"):
            value = re.sub(r"(?i)(?<=[\dtgkmunp])\s*(v|a|h)$", "", value)
        for pin, net in zip(names, at):
            if net != "0" and joined[net] < 2 and kind != "ground":
                warnings.append(f"{ident}: pin {pin} is not connected")
        name = str(p.get("name") or "").strip()
        if kind in ("in_v", "in_i", "out_v"):
            name = _name(name, f"the pin {ident}")
        if kind == "ground":
            continue
        if kind == "in_v":
            lines.append(f"V_{name} {at[0]} 0 0 external")
            pins.append({"name": name, "direction": "in", "unit": "V", "source": f"V_{name}"})
        elif kind == "in_i":
            lines.append(f"I_{name} 0 {at[0]} 0 external")
            pins.append({"name": name, "direction": "in", "unit": "A", "current_source": f"I_{name}"})
        elif kind == "out_v":
            pins.append({"name": name, "direction": "out", "unit": "V", "vector": f"V({at[0]})", "mode": value if value in MODES else "mean"})
        elif kind == "opamp":
            try:
                low, high = (float(v) for v in value.split())
            except ValueError:
                raise BuilderError(f"{ident}: write its lowest and highest output, for example 0 5") from None
            if high <= low:
                raise BuilderError(f"{ident}: the highest output must be above the lowest")
            mid, half = (low + high) / 2, (high - low) / 2
            lines += [f"R{ident}_in {at[0]} {at[1]} 10meg", f"B{ident} {ident}_x 0 V={mid:g}+{half:g}*tanh(1e5*(V({at[0]})-V({at[1]}))/{half:g})",
                      f"R{ident}_p {ident}_x {ident}_y 1k", f"C{ident}_p {ident}_y 0 1n", f"E{ident} {ident}_z 0 {ident}_y 0 1", f"R{ident}_o {ident}_z {at[2]} 50"]
        elif kind == "battery":
            try:
                volt, ohm = (float(v) for v in value.split())
            except ValueError:
                raise BuilderError(f"{ident}: write its voltage and its inner resistance, for example 24 0.05") from None
            lines += [f"V{ident} {ident}_e {at[1]} DC {volt:g}", f"R{ident} {ident}_e {at[0]} {max(ohm, 1e-6):g}"]
        elif kind == "transformer":                       # an ideal one: turns of the second over turns of the first
            try:
                ratio = float(value)
            except ValueError:
                raise BuilderError(f"{ident}: write its ratio, second to first, for example 0.1") from None
            lines += [f"E{ident} {ident}_s {at[3]} {at[0]} {at[1]} {ratio:g}", f"V{ident} {ident}_s {at[2]} 0", f"F{ident} {at[0]} {at[1]} V{ident} {ratio:g}"]
        elif kind == "power_load":                        # takes the same power whatever the voltage, as a converter does; below 1 V it lets go
            try:
                watt = float(value)
            except ValueError:
                raise BuilderError(f"{ident}: write the power it takes in W") from None
            lines.append(f"B{ident} {at[0]} {at[1]} I={watt:g}*V({at[0]},{at[1]})/(V({at[0]},{at[1]})*V({at[0]},{at[1]})+1)")
        elif kind == "switch":
            lines.append(f"S{ident} {at[0]} {at[1]} {at[2]} 0 SW{ident}")
            lines.append(f".model SW{ident} SW(VT={value} VH=0.1 RON=0.05 ROFF=10meg)")
        else:
            element = ident if ident.upper().startswith(letter) else f"{letter}_{ident}"
            lines.append(f"{element} {' '.join(at)} {tail.format(v=value, id=ident, n2=at[2] if len(at) > 2 else '')}".rstrip())
            if model:
                models[model.format(v=value, id=ident)] = True
            if kind == "ammeter" and name:
                pins.append({"name": _name(name, f"the pin {ident}"), "direction": "out", "unit": "A", "vector": f"i({element})", "mode": "mean"})
    title = re.sub(r"\s+", " ", str(doc.get("name") or "circuit"))
    text = "\n".join([f"* {title}: made by embeddyn Lab from its drawing", *lines, *models, ".option rshunt=1e12", ".end"]) + "\n"
    return text, pins, warnings


def _scripted(doc: dict[str, Any]) -> tuple[str, list[dict[str, Any]], list[str]]:
    text = str(doc.get("script") or "").replace("\r\n", "\n")
    if not text.strip():
        raise BuilderError("the script is empty: write SPICE lines, or take them from the drawing")
    names = partmath.values(doc)
    if names:                                            # {formula} over the part's own parameters; SPICE's own .param braces stay
        text = re.sub(r"\{([^{}]+)\}", lambda m: partmath.in_text(m.group(0), names, "the script") if set(re.findall(r"[A-Za-z_]\w*", m.group(1))) & set(names) else m.group(0), text)
    found = _SAFE.search(text)
    if found:
        raise BuilderError(f"{found.group(0).strip()!r} is not allowed in a part: put models and subcircuits into the script itself")
    known = scan(text)
    sources, warnings, pins = {s["name"].lower(): s for s in known["sources"]}, [], []
    for row in doc.get("pins") or []:
        name = _name(row.get("name"), "a pin")
        target = str(row.get("target") or "").strip()
        if row.get("direction") == "in":
            source = sources.get(target.lower())
            if source is None:
                raise BuilderError(f"pin {name}: choose the voltage or current source of the script that it drives")
            if not source["external"]:                    # what a pin drives is set from outside, whatever it was
                text = re.sub(rf"(?im)^(\s*{re.escape(source['name'])}\s+\S+\s+\S+)\b.*$", r"\1 0 external", text)
            pins.append({"name": name, "direction": "in", "unit": str(row.get("unit") or ("V" if source["name"][0] in "vV" else "A")),
                         ("source" if source["name"][0] in "vV" else "current_source"): source["name"]})
        else:
            if not re.fullmatch(r"(?i)[vi]\(\s*[\w.+\-#]+\s*(,\s*[\w.+\-#]+\s*)?\)", target):
                raise BuilderError(f"pin {name}: write what it reads, for example V(out), V(a,b) or i(Vsense)")
            for node in re.findall(r"[\w.+\-#]+", target[2:-1]):
                if target[0] in "vV" and node.lower() not in known["nodes"]:
                    warnings.append(f"pin {name}: the script has no node {node}")
            mode = str(row.get("mode") or "mean")
            pins.append({"name": name, "direction": "out", "unit": str(row.get("unit") or ("V" if target[0] in "vV" else "A")), "vector": target,
                         "mode": mode if mode in MODES else "mean"})
    if text.lstrip().lower().startswith((".", "r", "c", "l", "v", "i", "d", "q", "m", "x", "b", "e", "g", "s")) and not text.lstrip().startswith("*"):
        text = "* made by embeddyn Lab\n" + text          # SPICE takes the first line as a title
    return text, pins, warnings


def scan(text: str) -> dict[str, Any]:
    """The sources and nodes of a script, for choosing what a pin drives and reads."""
    sources, nodes, inside = [], set(), 0
    for raw in re.sub(r"\n\+", " ", text).splitlines():
        words = raw.split(";")[0].split()
        if not words or words[0][0] in "*$":
            continue
        card = words[0].lower()
        inside += card == ".subckt"
        if card == ".ends":
            inside = max(0, inside - 1)
            continue
        if inside or card.startswith("."):
            continue
        count = {"q": 3, "m": 4, "j": 3, "e": 4, "g": 4, "s": 4, "x": max(0, len([w for w in words[1:] if "=" not in w]) - 1)}.get(card[0], 2)
        nodes |= {w.lower() for w in words[1:1 + count]}
        if card[0] in "vi" and len(words) > 2:
            sources.append({"name": words[0], "external": "external" in raw.lower()})
    return {"sources": sources, "nodes": sorted(nodes)}


def netlist(doc: dict[str, Any]) -> tuple[str, list[dict[str, Any]], list[str]]:
    text, pins, warnings = _scripted(doc) if doc.get("mode") == "script" else drawn(doc)
    _unique([p["name"] for p in pins], "pins")
    if not any(p["direction"] == "out" for p in pins):
        raise BuilderError("nothing comes out: add an Output pin" + (" to the list" if doc.get("mode") == "script" else " or name an ammeter"))
    return text, pins, warnings


def bindings(pins: list[dict[str, Any]], node: str) -> list[dict[str, Any]]:
    return [{"signal": f"{node}.{p['name']}", "direction": "input" if p["direction"] == "in" else "output",
             **{k: p[k] for k in ("source", "current_source", "vector", "mode") if k in p}} for p in pins]


# -- the document --------------------------------------------------------------------------------------------------------

def _bases() -> dict[str, dict[str, Any]]:
    from .parts import setup_parts
    return {p["id"]: p for p in setup_parts() if not p.get("base")}      # a ready panel is a panel with settings


_ready: dict[str, Any] = {"at": 0.0, "parts": {}}
_reading = threading.Lock()


def _library() -> dict[str, dict[str, Any]]:
    """The ready parts by id, for the checks while one types: kept, and read again behind one's back when they are some seconds old
    (a slow disk takes many seconds for it, which nobody should wait for at a key press)."""
    if not _ready["parts"]:
        _read_library()
    elif time.monotonic() - _ready["at"] > 20 and _reading.acquire(blocking=False):
        def again() -> None:
            try:
                _read_library()
            finally:
                _reading.release()
        threading.Thread(target=again, daemon=True).start()
    return _ready["parts"]


def _read_library() -> None:
    from .parts import part_library
    parts = {p["id"]: p for p in part_library(made=False)}
    _ready.update(at=time.monotonic(), parts=parts)


def can_vary(part: dict[str, Any]) -> bool:
    """Whether a version of this part says anything: it has values, or firmware."""
    options = (part.get("template") or {}).get("options") or {}
    return part.get("kind") == "instance" and bool(part.get("parameters") or options.get("backend") == "renode")


def _values(base: dict[str, Any], given: dict[str, Any]) -> dict[str, Any]:
    """The values that differ from the part's own, in the type the part has them."""
    out = {}
    for key, own in (base.get("parameters") or {}).items():
        value = given.get(key)
        if value in (None, ""):
            continue
        if isinstance(own, bool):
            value = bool(value)
        elif isinstance(own, (int, float)):
            value = _number(value, key.replace("_", " "))
            value = int(value) if isinstance(own, int) and value == int(value) else value
        elif isinstance(own, list):
            items = value if isinstance(value, list) else str(value).split(",")
            value = [_number(v, key.replace("_", " ")) if own and all(isinstance(o, (int, float)) for o in own) else str(v).strip() if isinstance(v, str) else v
                     for v in items]                                  # a list of texts (tag numbers) stays one
        else:
            value = str(value)
        if value != own:
            out[key] = value
    return out


def normal(doc: dict[str, Any]) -> dict[str, Any]:
    kind = str(doc.get("kind") or "")
    if kind not in KINDS:
        raise BuilderError(f"no kind of part {kind!r}")
    out = {**{k: v for k, v in doc.items() if not str(k).startswith("_")}, "kind": kind, "id": _name(doc.get("id"), "the part's id").lower(),
           "name": str(doc.get("name") or "").strip(), "description": str(doc.get("description") or "").strip()}
    out.pop("library", None)
    if not out["name"]:
        raise BuilderError("the part needs a name")
    if kind in SETUPS:
        base = _bases().get(str(doc.get("base")))
        if base is None or base["kind"] != kind:
            raise BuilderError("choose what it is based on")
        settings = {}
        for key, default in base["settings"].items():
            value = (doc.get("settings") or {}).get(key, default)
            if isinstance(default, bool):
                value = bool(value)
            elif isinstance(default, (int, float)) and value != "all":
                value = _number(value, key.replace("_", " "))
            settings[key] = value
        if base["id"] in MODELS:
            wrong = MODELS[base["id"]].check(settings["model"])
            if wrong:
                raise BuilderError(wrong[0])
        for low, high in (("minimum", "maximum"),):
            if low in settings and high in settings and settings[high] <= settings[low]:
                raise BuilderError("the maximum must be above the minimum")
            if low in settings and high in settings and "value" in settings and not settings[low] <= settings["value"] <= settings[high]:
                raise BuilderError(f"it starts at {settings['value']:g}: that is outside {settings[low]:g} … {settings[high]:g}")
        out.update(base=base["id"], settings=settings)
    if kind == "version":
        base = _library().get(str(doc.get("base")))
        if base is None or not can_vary(base):
            raise BuilderError("choose the ready part it is a version of")
        out.update(base=base["id"], values=_values(base, dict(doc.get("values") or {})), firmware=str(doc.get("firmware") or "").strip())
    if kind == "antenna":
        out["antenna"] = _antenna(doc)
    if kind == "detector":
        out["detector"] = _detector(doc)
    if doc.get("body") and kind not in ("mechanism", "system", "bus", "antenna", "detector", *SETUPS):      # a 3-D shape of its own
        from . import bodymodel
        if wrong := bodymodel.check(doc["body"]):
            raise BuilderError(f"its 3-D shape: {wrong[0]}")
    else:
        out.pop("body", None)
    if kind == "bus":
        topic = str(doc.get("topic") or "").strip()
        if not re.fullmatch(r"[A-Za-z][\w.\-/]*", topic):
            raise BuilderError("the bus needs a name without spaces, for example can or uart1")
        out["topic"] = topic
    return out


def _antenna(doc: dict[str, Any]) -> dict[str, Any]:
    """The design of an antenna, when it can be built."""
    from ...rf.design import ownantenna
    from ...rf.design.circuit import DesignError
    design = doc.get("antenna")
    if not isinstance(design, dict):
        raise BuilderError("the antenna has no design")
    try:
        ownantenna.Antenna(design)
    except DesignError as error:
        raise BuilderError(str(error)) from error
    return design


def _detector(doc: dict[str, Any]) -> dict[str, Any]:
    """The design of an X-ray detector, when it can be built."""
    from ..imaging import detectors
    if not isinstance(doc.get("detector"), dict):
        raise BuilderError("the detector has no design")
    try:
        detectors.build(doc["detector"])
    except detectors.DetectorError as error:
        raise BuilderError(str(error)) from error
    return doc["detector"]


def _detector_pins() -> list[dict[str, Any]]:
    from ..imaging.detectorpart import DetectorPart as part
    return [{"name": n, "direction": way, "unit": part.units.get(n, "")} for way, names in (("in", part.inputs), ("out", part.outputs)) for n in names]


def _antenna_pins() -> list[dict[str, Any]]:
    from ..radar.antenna import Antenna
    return [{"name": n, "direction": way, "unit": Antenna.units.get(n, "")} for way, names in (("in", Antenna.inputs), ("out", Antenna.outputs)) for n in names]


def check(doc: dict[str, Any]) -> dict[str, Any]:
    """{errors, warnings, inputs, outputs, equations?, netlist?, scan?}: what the editor shows while one types."""
    out: dict[str, Any] = {"errors": [], "warnings": [], "inputs": [], "outputs": []}
    if doc.get("kind") == "electrical" and doc.get("mode") == "script":
        out["scan"] = scan(str(doc.get("script") or ""))
    try:
        doc = normal(doc)
        if doc["kind"] in MODELLED:
            spec = to_spec(doc)
            out.update(inputs=spec["inputs"], outputs=spec["outputs"], equations=[*(f"d{s['name']}/dt = {s['derivative']}" for s in spec["states"]),
                                                                                *(f"{k} = {v}" for k, v in spec["equations"].items() if doc["kind"] == "environment")])
        elif doc["kind"] == "electrical":
            text, pins, out["warnings"] = netlist(doc)
            out.update(netlist=text, inputs=[p for p in pins if p["direction"] == "in"], outputs=[p for p in pins if p["direction"] == "out"])
        elif doc["kind"] == "version":
            base = _library()[doc["base"]]
            ports = _version_ports(base, doc)
            out.update(inputs=[p for p in ports if p["direction"] != "out"], outputs=[p for p in ports if p["direction"] == "out"], runs=_plant(base, doc) is not None)
            if doc["firmware"] and not Path(doc["firmware"]).expanduser().is_file():
                out["warnings"].append(f"there is no file {doc['firmware']}")
            if not doc["values"] and not doc["firmware"] and not doc.get("body"):
                out["warnings"].append("nothing is different from the ready part yet")
        elif doc["kind"] == "mechanism":
            from .. import mechanism
            out.update(mechanism.check(doc))
        elif doc["kind"] == "system":
            from . import systemparts
            out.update(systemparts.check(doc))
        elif doc["kind"] in ("antenna", "detector"):
            ports = _antenna_pins() if doc["kind"] == "antenna" else _detector_pins()
            if doc["kind"] == "detector":
                from ..imaging import detectors
                out["warnings"] += [line["text"] for line in detectors.checks(detectors.build(doc["detector"])) if line["level"] == "wrong"]
            out.update(inputs=[p for p in ports if p["direction"] == "in"], outputs=[p for p in ports if p["direction"] == "out"])
        elif doc["kind"] in SETUPS:
            ports = _setup_ports(_bases()[doc["base"]], doc)
            out.update(inputs=[p for p in ports if p["direction"] != "out"], outputs=[p for p in ports if p["direction"] == "out"])
    except BuilderError as error:
        from .. import mechanism
        if isinstance(error, mechanism.NoEngine):
            out["setup"], said = engine()
            out["errors"].append(said)
        else:
            out["errors"].append(str(error))
    return out


_engine: dict[str, Any] = {"thread": None, "log": [], "failed": ""}


def engine() -> tuple[bool, str]:
    """MuJoCo is missing: the Lab installs it, once, in the background (provision.py). (it is on its way, what to tell)."""
    import importlib
    import sys
    import threading

    from . import provision
    if _engine["thread"] and _engine["thread"].is_alive():
        return True, "MuJoCo, which simulates mechanisms, is being installed. This goes on by itself in a minute or so."
    if _engine["failed"]:
        return False, f"MuJoCo, which simulates mechanisms, could not be installed: {_engine['failed']}"
    if not provision.enabled():
        return False, "mechanisms are simulated by MuJoCo, which is not installed here: pip install 'mujoco>=3.5'"

    def work() -> None:
        try:
            provision.run("mujoco", "MuJoCo", provision.pip_install(sys.executable, ["mujoco>=3.5"]), _engine["log"])
            importlib.invalidate_caches()
        except provision.SetupFailed as error:
            _engine["failed"] = str(error)
    _engine["thread"] = threading.Thread(target=work, daemon=True, name="setup-mujoco")
    _engine["thread"].start()
    return engine()


def _setup_ports(base: dict[str, Any], doc: dict[str, Any]) -> list[dict[str, Any]]:
    """The pins of a set-up part: those of the ready one; a body of one's own has one for each joint, a panel one for each channel."""
    return MODELS[base["id"]].pins(doc["settings"]["model"]) if base["id"] in MODELS else base["ports"]


def _version_ports(base: dict[str, Any], doc: dict[str, Any]) -> list[dict[str, Any]]:
    from .document import instance_ports
    spec = json.loads(json.dumps(base["template"]))
    spec.setdefault("options", {})["parameters"] = {**(spec["options"].get("parameters") or {}), **doc["values"]}
    try:
        return [{"name": p["name"], "direction": p["direction"], "unit": p.get("unit", "")} for p in instance_ports(spec, Path("."), {}, [])] or base.get("ports") or []
    except Exception:                                    # noqa: BLE001 - what the part has of itself, then
        return base.get("ports") or []


def _plant(base: dict[str, Any], doc: dict[str, Any]) -> Any:
    """The part's model with these values, when it can run alone (a model of equations, not a board on a bus)."""
    template = base.get("template") or {}
    if (template.get("options") or {}).get("backend") != "python" or not template.get("model"):
        return None
    from ..adapters.python_model import load_plant_class
    cls = load_plant_class(template["model"])
    if not all(hasattr(cls, name) for name in ("initial_state", "derivatives", "output")) or getattr(cls, "event_inputs", ()) or getattr(cls, "event_outputs", ()):
        return None
    try:
        return cls(**{**(template["options"].get("parameters") or {}), **doc["values"]})
    except (TypeError, ValueError, KeyError) as error:
        raise BuilderError(f"the part does not take these values: {error}") from error


def test(doc: dict[str, Any], inputs: dict[str, float], duration: float) -> dict[str, Any]:
    """The part alone, its inputs held: {time, outputs: {name: values}, units}."""
    doc = normal(doc)
    if doc["kind"] in MODELLED:
        return builder.simulate(to_spec(doc), inputs, duration)
    if doc["kind"] == "mechanism":
        from .. import mechanism
        return mechanism.trial(doc, inputs, duration)
    if doc["kind"] == "version":
        base = _library()[doc["base"]]
        plant = _plant(base, doc)
        if plant is None:
            raise BuilderError("this part does not run alone: add it to the schematic and run the project")
        ports, duration = _version_ports(base, doc), min(max(float(duration), 1e-6), 3600.0)
        held = {p["name"]: float(inputs.get(p["name"]) or 0.0) for p in ports if p["direction"] != "out"}
        held = {**{name: 0.0 for name in getattr(plant, "inputs", ())}, **held}
        names = [p["name"] for p in ports if p["direction"] == "out"]
        finest = float((base["template"].get("options") or {}).get("max_step") or 1e-4)
        times, series = builder.integrate(plant, held, names, duration, min(duration / 2000, finest))
        return {"time": times, "outputs": series, "units": {p["name"]: p["unit"] for p in ports if p["direction"] == "out"}}
    if doc["kind"] != "electrical":
        raise BuilderError("this kind of part has nothing to run")
    from ..adapters.ngspice_shared import NgspiceError, find_library
    from ..importer import spice_lab
    text, pins, _ = netlist(doc)
    duration = min(max(float(duration), 1e-9), 100.0)
    for p in pins:
        if p["direction"] == "in":                        # switched on after a tenth of the time: ngspice starts from the settled
            source = p.get("source") or p["current_source"]      # circuit, and a filter would show nothing but its end value
            value = float(inputs.get(p["name"]) or 0.0)
            on = f"PULSE(0 {value:.9g} {duration / 10:.6g} {duration / 1e4:.6g} {duration / 1e4:.6g} {duration * 10:.6g} {duration * 30:.6g})"
            text = re.sub(rf"(?im)^(\s*{re.escape(source)}\s+\S+\s+\S+)\b.*$", rf"\g<1> {on}", text)
    try:
        find_library()
        result = spice_lab.run(text, f".tran {duration / 1000:.6g} {duration:.6g} 0 {duration / 500:.6g}", timeout=30)
        series, times = {}, None
        for p in pins:
            if p["direction"] == "out":
                x, y = result.trace(p["vector"])
                keep = max(1, len(x) // 600)
                times = [float(v) for v in x[::keep]]
                series[p["name"]] = [float(v) for v in y[::keep]]
    except (NgspiceError, spice_lab.LabError) as error:
        raise BuilderError(str(error)) from error
    if times is None:
        raise BuilderError("; ".join(result.errors.values()) or "the circuit gave no result")
    return {"time": times, "outputs": series, "units": {p["name"]: p["unit"] for p in pins if p["direction"] == "out"}}


# -- files and the library -------------------------------------------------------------------------------------------------

def save(doc: dict[str, Any], folder: Path | None = None) -> dict[str, Any]:
    doc = normal(doc)
    found = check(doc)
    if found["errors"]:
        raise BuilderError(found["errors"][0])
    folder = folder or builder.parts_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if doc["kind"] in MODELLED:
        spec = to_spec(doc)
        builder.load(spec)                               # it must compile
        (folder / f"{doc['id']}_part.py").write_text(_written(spec), encoding="utf-8")
    elif doc["kind"] == "electrical":
        (folder / f"{doc['id']}_part.cir").write_text(found["netlist"], encoding="utf-8")
    elif doc["kind"] == "mechanism":
        from .. import mechanism
        (folder / f"{doc['id']}_part.py").write_text(mechanism.generate(doc, _class_name(doc["id"])), encoding="utf-8")
    elif doc["kind"] == "system":
        from . import systemparts
        doc = systemparts.keep_members(doc, folder, save)
    elif doc["kind"] == "antenna":
        from ...rf.design import ownantenna
        from ..radar import antenna
        (folder / f"{doc['id']}_part.py").write_text(antenna.written(f"Antenna_{doc['id']}", ownantenna.keep(doc["antenna"])), encoding="utf-8")
    elif doc["kind"] == "detector":
        from ..imaging import detectorpart
        (folder / f"{doc['id']}_part.py").write_text(detectorpart.written(f"Detector_{doc['id']}", doc["detector"]), encoding="utf-8")
    for old in folder.glob(f"{doc['id']}_part_*"):       # with other values: written again as they are asked for
        if _VARIANT.fullmatch(old.name[len(doc["id"]):]):
            _write_variant(doc, json.loads(old.with_name(old.name + ".json").read_text(encoding="utf-8")) if old.with_name(old.name + ".json").is_file() else {}, old)
    path = folder / f"{doc['id']}{SUFFIX}"
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"doc": doc, "path": str(path), "part": PREFIX + doc["id"]}


_VARIANT = re.compile(r"_part_[0-9a-f]{10}\.(py|cir)")


def _class_name(part_id: str) -> str:
    return "Mechanism_" + part_id


def _written(spec: dict[str, Any]) -> str:
    """The generated plant, with the longest step it may take: slow bodies need no 0.1 ms, a stiff shaft needs less."""
    head = f"    states = {tuple(s['name'] for s in spec['states'])!r}\n"
    text = builder.generate(spec)
    return text.replace(head, f"{head}    step_limit = {_pace(spec):.3g}\n", 1)


def _pace(spec: dict[str, Any], longest: float = 0.05) -> float:
    """A tenth of the shortest time constant (or swing, in radians) of the model, tried at its start and far away from it."""
    import numpy as np
    if not spec["states"]:
        return longest
    plant = builder.load(spec)()
    start, fastest = [float(v) for v in plant.initial_state()], 0.0
    for far in (0.0, 1500.0, -200.0, 1e4, -1e4):
        for on in (0.0, 1.0):
            u = {p["name"]: on for p in spec["inputs"]}
            x = [v + far for v in start]
            try:
                here = np.array(plant.derivatives(0.0, x, u), dtype=float)
                slope = np.empty((len(x), len(x)))
                for k in range(len(x)):
                    d = 1e-4 * max(1.0, abs(x[k]))
                    slope[:, k] = (np.array(plant.derivatives(0.0, [v + d * (q == k) for q, v in enumerate(x)], u), dtype=float) - here) / d
                if np.isfinite(slope).all():
                    fastest = max(fastest, float(abs(np.linalg.eigvals(slope)).max()))
            except (ArithmeticError, ValueError):
                continue
    return min(longest, max(0.1 / fastest, 1e-7)) if fastest else longest


def _write_variant(doc: dict[str, Any], given: dict[str, float], path: Path) -> None:
    given = {k: v for k, v in given.items() if k in {row.get("name") for row in doc.get("values") or []}}
    if path.suffix == ".py":
        path.write_text(_written(to_spec(doc, given)), encoding="utf-8")
    else:
        path.write_text(netlist({**doc, "values": [{**row, "value": given.get(row["name"], row["value"])} for row in doc.get("values") or []]})[0], encoding="utf-8")
    path.with_name(path.name + ".json").write_text(json.dumps(given), encoding="utf-8")


def variant(part: dict[str, Any], given: dict[str, float], root: Path) -> str:
    """The model of a saved part with other values of its parameters: a file beside it, the same for the same values."""
    import hashlib

    from .parts import _relative
    model = str(part["template"]["model"])
    file, colon, cls = model.rpartition(":") if ".py:" in model else (model, "", "")      # C:\... has a colon too
    folder, given = Path(file).parent, {k: float(v) for k, v in sorted(given.items())}
    doc = json.loads((folder / f"{part['nodeBase']}{SUFFIX}").read_text(encoding="utf-8"))
    key = hashlib.sha256(json.dumps(given).encode()).hexdigest()[:10]
    path = Path(file).with_name(f"{part['nodeBase']}_part_{key}{Path(file).suffix}")
    _write_variant(doc, given, path)
    return _relative(f"{path}{colon}{cls}", root)


def saved(folder: Path | None = None) -> list[dict[str, Any]]:
    folder, docs = folder or builder.parts_dir(), []
    for path in sorted(folder.glob(f"*{SUFFIX}")) if folder.is_dir() else []:
        try:
            docs.append(normal(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return docs


def _folders() -> list[tuple[str, Path]]:
    from .. import libraries
    return [("", builder.parts_dir()), *((library.id, library.folder("parts")) for library in libraries.libraries())]


def all_saved() -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for library, folder in _folders():
        for doc in saved(folder):
            found.setdefault(doc["id"], {**doc, "library": library})      # of the same id, one's own comes first
    return list(found.values())


def delete(part_id: str, folder: Path | None = None) -> bool:
    folder, part_id = folder or builder.parts_dir(), _name(part_id, "the part's id").lower()
    if not (folder / f"{part_id}{SUFFIX}").is_file():
        return False
    gone = [folder / f"{part_id}{suffix}" for suffix in (SUFFIX, "_part.py", "_part.cir")]
    gone += [old for old in folder.glob(f"{part_id}_part_*") if _VARIANT.fullmatch(old.name[len(part_id):].removesuffix(".json"))]
    for path in gone:
        path.unlink(missing_ok=True)
    builder.forget_compiled(gone)
    return True


def library_parts(ready: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    from . import partlooks
    from .parts import _plant_part
    from .. import libraries
    parts, taken, bases, plugins = [], set(), _bases(), {x.folder("parts"): x.name for x in libraries.libraries() if x.plugin}
    if ready:
        import time
        _ready.update(at=time.monotonic(), parts={p["id"]: p for p in ready})
    for _, folder in _folders():
        for doc in saved(folder):
            if doc["id"] in taken:
                continue
            common = {"id": PREFIX + doc["id"], "name": doc["name"], "category": plugins.get(folder, "My parts"), "nodeBase": doc["id"], "made": doc["kind"],
                      "description": doc["description"] or doc["name"]}
            try:
                if doc["kind"] in MODELLED:
                    spec = to_spec(doc)
                    part = _plant_part(f"{folder / (doc['id'] + '_part.py')}:{builder.class_name(spec)}", common["id"], doc["name"], "My parts", spec["domain"], spec["icon"],
                                       common["description"])
                    units = {p["name"]: p["unit"] for p in spec["inputs"] + spec["outputs"]}
                    for port in part["ports"]:
                        port["unit"] = units.get(port["name"], port["unit"])
                    from ..adapters.python_model import load_plant_class
                    if getattr(load_plant_class(part["template"]["model"]), "step_limit", None):
                        part["template"]["options"]["max_step"] = 0.05        # it says itself how fine it must be
                    part.update(common, values=doc.get("values") or [])
                elif doc["kind"] == "mechanism":
                    from .. import mechanism
                    plan = mechanism.written_out(doc)
                    part = _plant_part(f"{folder / (doc['id'] + '_part.py')}:{_class_name(doc['id'])}", common["id"], doc["name"], "My parts", "mechanical", "gear", common["description"])
                    units = {p["name"]: p["unit"] for p in [*mechanism.inputs(plan), *mechanism.outputs(plan)]}
                    for port in part["ports"]:
                        port["unit"] = units.get(port["name"], port["unit"])
                    part["template"]["options"]["max_step"] = 0.01            # MuJoCo takes finer steps by itself
                    part.update(common, values=doc.get("values") or [], body=mechanism.body(plan))
                elif doc["kind"] == "antenna":
                    from .antennabody import body
                    part = _plant_part(f"{folder / (doc['id'] + '_part.py')}:Antenna_{doc['id']}", common["id"], doc["name"], "My parts", "electrical", "antenna", common["description"],
                                       {"air": "air", "hears": "air"})
                    part["template"]["options"].update(max_step=5e-3, control="antenna")
                    part.update(common, body=body(doc["antenna"]))
                elif doc["kind"] == "detector":
                    from ..imaging.detectorpart import body
                    part = _plant_part(f"{folder / (doc['id'] + '_part.py')}:Detector_{doc['id']}", common["id"], doc["name"], "My parts", "electrical", "camera", common["description"])
                    part["template"]["options"].update(max_step=0.01)
                    part.update(common, body=body(doc["detector"]))
                elif doc["kind"] == "system":
                    part = {**common, "kind": "system", "icon": "box", "ports": [], "system": doc, "values": doc.get("values") or []}
                elif doc["kind"] == "electrical":
                    _, pins, _ = netlist(doc)
                    part = {**common, "values": doc.get("values") or [], "kind": "instance", "domain": "electrical", "icon": "circuit", "pins": pins,
                            "template": {"domain": "electrical", "model": str(folder / f"{doc['id']}_part.cir"),
                                         "options": {"backend": "ngspice-shared", "inline_bindings": []}}}
                elif doc["kind"] == "version":
                    base = _library()[doc["base"]]
                    part = {**json.loads(json.dumps(base)), **common, "base": base["id"], "values": doc["values"], "firmware": doc["firmware"],
                            "parameters": {**(base.get("parameters") or {}), **doc["values"]}, "ports": _version_ports(base, doc)}
                    part.pop("board_file", None)
                elif doc["kind"] == "bus":
                    part = {**common, "kind": "bus", "icon": "bus", "topic": doc["topic"], "ports": []}
                else:
                    base = bases[doc["base"]]
                    part = {**common, "kind": doc["kind"], "icon": base["icon"], "base": base["id"], "ports": _setup_ports(base, doc), "settings": doc["settings"]}
            except Exception:                            # noqa: BLE001 - a broken file must not break the library
                continue
            if doc.get("body"):
                part["body"] = doc["body"]
            part.setdefault("look", partlooks.key_of(part))
            taken.add(doc["id"])
            parts.append(part)
    owner = {row["part"]: p["id"] for p in parts if p.get("made") == "system" for row in p["system"].get("members") or []
             if str(row.get("part") or "").startswith(p["id"] + "_")}          # what a machine brought along stands under its name
    names = {p["id"]: p["name"] for p in parts}
    for part in parts:
        top = part["id"]
        while top in owner:
            top = owner[top]
        if top != part["id"]:
            part["category"] = f"Parts of {names[top]}"
    return parts
