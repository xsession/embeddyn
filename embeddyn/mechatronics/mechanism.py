"""Mechanisms: links and joints with weight, drives and contact, from a gantry to a humanoid, simulated by MuJoCo.

A mechanism is described in the editor of that name (gui/static/mechanismbuilder.js)::

    {values: [{name, value, unit}],
     links: [{name, count, chain, parent, at: [x, y, z], turn: [x, y, z],
              joint: fixed | hinge | slide | free | six, axis: x | y | z, low, high, start, damping, friction, spring, rotor,
              drive: none | position | speed | torque, strength, stiff, damp,
              ways: {x | y | z | yaw | pitch | roll: {low, high, spring, damping}} of a joint ``six``: what is not named there is held,
              forces: with pins for what its carrier gives it at the joint, rated_force, rated_torque,
              parts: [{shape: box | cylinder | ball | gear | rack, size, at, turn, mass, color}], touches: floor | all | nothing, grip,
              speed, load, touch, track, push: '' | x | y | z,
              model: "voron_0/bed", what it looks like once its CAD is here (gui/openmachines.py)}],
     ties: [{kind: gear | pin, a, b, ratio, at}, and toothed gears, racks, belts, screws, ropes, rods, springs: couplings.py], leads: [the cables over its joints: leads.py],
     cameras: [what it sees with: cameras.py], lidars, sounds, mics: [what else it senses with: senses.py], works: [what a tool makes: works.py], floor, gravity}

Millimetres, kilograms and degrees; y is up, x is forward, z is to the right. ``at`` is where the link's joint is, seen from
the joint of the link that carries it. Every number may be a formula (gui/partmath.py). A row with ``count`` stands for many
links; one carried by a row of as many goes with each of them, and with ``chain`` each carries the next.

The pins are in degrees, millimetres, N*m and N: ``knee_target`` in, ``knee_angle`` out. A free link has its place and its
turn as pins (``body_x`` … ``body_roll``). :func:`body` makes the 3-D body (gui/bodymodel.py) that follows those pins.
"""
from __future__ import annotations

import base64
import copy
import math
import re
from typing import Any, Mapping, Sequence
from xml.sax.saxutils import quoteattr

import numpy as np

from . import cameras as seeing
from . import leads as cabling
from . import couplings, senses, works
from .adapters.renode_display import encode_png
from .gui import openmachines, partmath
from .gui.builder import BuilderError, _identifier

JOINTS, DRIVES, SHAPES = ("fixed", "hinge", "slide", "free", "six"), ("none", "position", "speed", "torque"), ("box", "cylinder", "ball", "gear", "rack")
AXES = ("x", "y", "z")
MOST = 200
_ABOUT = {"yaw": "y", "pitch": "z", "roll": "x"}
POSE = (("x", "mm"), ("y", "mm"), ("z", "mm"), ("yaw", "deg"), ("pitch", "deg"), ("roll", "deg"))
FORCES = (("fx", "N"), ("fy", "N"), ("fz", "N"), ("tx", "N*m"), ("ty", "N*m"), ("tz", "N*m"))      # what the carrier gives a link at its joint
_TURN90 = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])         # MuJoCo's cylinders stand along z, those here along y


def _about(axis: int, degrees: float) -> np.ndarray:
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return np.array([[[1, 0, 0], [0, c, -s], [0, s, c]], [[c, 0, s], [0, 1, 0], [-s, 0, c]], [[c, -s, 0], [s, c, 0], [0, 0, 1]]][axis], dtype=float)


def rotation(turn: Sequence[float]) -> np.ndarray:
    """As static/bodymodel.js turns a shape: about x, then y, then z."""
    return _about(0, turn[0]) @ _about(1, turn[1]) @ _about(2, turn[2])


def _quat(m: np.ndarray) -> str:
    # the largest of the four first: the others follow from it without dividing by something small
    parts = [1 + m[0][0] + m[1][1] + m[2][2], 1 + m[0][0] - m[1][1] - m[2][2], 1 - m[0][0] + m[1][1] - m[2][2], 1 - m[0][0] - m[1][1] + m[2][2]]
    k = int(np.argmax(parts))
    a, b, c = m[2][1] - m[1][2], m[0][2] - m[2][0], m[1][0] - m[0][1]
    d, e, f = m[1][0] + m[0][1], m[0][2] + m[2][0], m[2][1] + m[1][2]
    w, x, y, z = (v / (2 * math.sqrt(parts[k])) for v in ((parts[0], a, b, c), (a, parts[1], d, e), (b, d, parts[2], f), (c, e, f, parts[3]))[k])
    return f"{w:.9g} {x:.9g} {y:.9g} {z:.9g}"


def _three(value: Any, names: dict[str, float], what: str, fallback: float = 0.0) -> list[float]:
    row = list(value or [])
    return [fallback if k >= len(row) or row[k] in (None, "") else partmath.evaluate(row[k], names, f"{what}, {AXES[k]}") for k in range(3)]


def _maybe(row: dict[str, Any], key: str, names: dict[str, float], what: str, low: float | None = None) -> float | None:
    if row.get(key) in (None, ""):
        return None
    value = partmath.evaluate(row[key], names, what)
    if low is not None and value < low:
        raise BuilderError(f"{what} is {value:g}; it must be at least {low:g}")
    return value


def written_out(doc: dict[str, Any], given: dict[str, float] | None = None) -> dict[str, Any]:
    """The mechanism in numbers, one entry for each link: {links, ties, floor, gravity, values}. Raises BuilderError."""
    names = partmath.values(doc, given)
    rows = list(doc.get("links") or [])
    if not rows:
        raise BuilderError("add a link: a body, a leg, a table")
    stands: dict[str, list[str]] = {}
    for row in rows:
        name = _identifier(row.get("name"), "a link's name")
        if name in stands:
            raise BuilderError(f"two links are called {name}")
        many = partmath.count_of(row, names, name)
        stands[name] = [f"{name}_{k}" for k in range(1, many + 1)] if row.get("count") not in (None, "", 1) else [name]
    flat = [n for group in stands.values() for n in group]
    twice = sorted({n for n in flat if flat.count(n) > 1})
    if twice:
        raise BuilderError(f"two links are called {', '.join(twice)}")
    if len(flat) > MOST:
        raise BuilderError(f"{len(flat)} links; {MOST} are the most")
    links = []
    for row in rows:
        mine, carrier = stands[row["name"]], str(row.get("parent") or "")
        if carrier and carrier not in stands:
            raise BuilderError(f"{row['name']}: it is carried by {carrier}, which is not there")
        above = stands.get(carrier, [""])
        if len(above) > 1 and len(above) != len(mine):
            raise BuilderError(f"{row['name']}: {len(mine)} links are carried by {len(above)} {carrier}: they must be as many, or one of them single")
        for k, name in enumerate(mine, 1):
            scope = {**names, "i": float(k), "n": float(len(mine))}
            joint, drive = str(row.get("joint") or "fixed"), str(row.get("drive") or "none")
            if joint not in JOINTS or drive not in DRIVES or row.get("axis", "z") not in AXES:
                raise BuilderError(f"{name}: does it turn, slide or stay, and about which axis?")
            parent = mine[k - 2] if row.get("chain") and k > 1 else above[k - 1 if len(above) > 1 else 0]
            if parent == name:
                raise BuilderError(f"{name} carries itself")
            moving = joint in ("hinge", "slide")
            link = {"name": name, "row": row["name"], "parent": parent, "joint": joint, "axis": str(row.get("axis") or "z"), "drive": drive if moving else "none",
                    "at": _three(row.get("at"), scope, f"{name}, place"), "turn": _three(row.get("turn"), scope, f"{name}, turned"),
                    "touches": str(row.get("touches") or "floor"), "grip": _maybe(row, "grip", scope, f"{name}, grip", 0), "push": str(row.get("push") or ""), "model": str(row.get("model") or ""),
                    **{key: bool(row.get(key)) for key in ("speed", "load", "touch", "track", "forces", "meter")}}
            if joint == "six":
                link["ways"] = _six(row.get("ways") or {}, scope, name)
            for key, what, least in (("low", "lowest", None), ("high", "highest", None), ("start", "start", None), ("damping", "damping", 0), ("friction", "friction", 0),
                                     ("spring", "spring", 0), ("rotor", "rotor", 0), ("strength", "strength", 0), ("work_low", "lowest at work", None), ("work_high", "highest at work", None), ("pace", "movements a minute", 0), ("stiff", "stiffness of the drive", 0), ("damp", "damping of the drive", 0), ("rated_force", "rated force", 0), ("rated_torque", "rated torque", 0)):
                link[key] = _maybe(row, key, scope, f"{name}, {what}", least)
            if (link["low"] is None) != (link["high"] is None):
                raise BuilderError(f"{name}: give both the lowest and the highest place, or neither")
            if link["low"] is not None and link["low"] >= link["high"]:
                raise BuilderError(f"{name}: its lowest place must be below its highest")
            if link["drive"] != "none" and not link["strength"]:
                raise BuilderError(f"{name}: how strong is its drive, at most, in {'N*m' if joint == 'hinge' else 'N'}?")
            parts = []
            for number, part in enumerate(row.get("parts") or [], 1):
                what, shape = f"{name}, shape {number}", str(part.get("shape") or "box")
                if shape not in SHAPES:
                    raise BuilderError(f"{what}: no shape {shape!r}")
                teeth: dict[str, Any] = {}
                if shape in ("gear", "rack"):
                    teeth = couplings.size_of({**part, "shape": shape}, senses.reader(part, scope, what)[0], what)
                size = teeth.pop("size") if teeth else _three(part.get("size"), scope, f"{what}, size", 0)
                need = size[:1] if shape == "ball" else size[:2] if shape in ("cylinder", "gear") else size
                if min(need) <= 0:
                    raise BuilderError(f"{what}: its size must be above 0")
                parts.append({"shape": shape, "size": size, "at": _three(part.get("at"), scope, f"{what}, place"), "turn": _three(part.get("turn"), scope, f"{what}, turned"),
                              "mass": _maybe(part, "mass", scope, f"{what}, mass", 0) or 0.0, "color": part.get("color") or "#8a93a0", "looks": str(part.get("looks") or ""), **teeth})
            link["parts"] = parts
            links.append(link)
    by = {link["name"]: link for link in links}
    for link in links:
        seen, up = {link["name"]}, link["parent"]
        while up:
            if up in seen:
                raise BuilderError(f"{link['name']} is carried by itself, over {up}")
            seen.add(up)
            up = by[up]["parent"]
        if link["joint"] == "free" and link["parent"]:
            raise BuilderError(f"{link['name']} is free: nothing can carry it")
    carried = {link["name"]: sum(p["mass"] for p in link["parts"]) for link in links}
    for link in sorted(links, key=lambda q: -_depth(q, by)):              # what is fixed to it weighs with it
        if link["joint"] != "fixed" and carried[link["name"]] <= 0:
            raise BuilderError(f"{link['name']} moves, but weighs nothing: give one of its shapes a mass")
        if link["joint"] == "fixed" and link["parent"]:
            carried[link["parent"]] += carried[link["name"]]
    ties = []
    for number, tie in enumerate(doc.get("ties") or [], 1):
        if tie.get("kind") in couplings.KINDS:
            continue
        what = f"tie {number}"
        for a, b in partmath.join(tie, stands, what):
            if a not in by or b not in by or a == b:
                raise BuilderError(f"{what}: choose two links")
            if tie.get("kind", "gear") == "gear" and {by[a]["joint"], by[b]["joint"]} - {"hinge", "slide"}:
                raise BuilderError(f"{what}: both {a} and {b} must turn or slide")
            ties.append({"kind": tie.get("kind", "gear"), "a": a, "b": b, "ratio": partmath.evaluate(1 if tie.get("ratio") in (None, "") else tie["ratio"], names, f"{what}, ratio"),
                         "at": _three(tie.get("at"), names, f"{what}, place")})
    floor = doc.get("floor", True) is not False
    gravity = partmath.evaluate(9.81 if doc.get("gravity") in (None, "") else doc["gravity"], names, "the gravity")
    # where every joint stands at rest, and how it is turned: for the 3-D body
    order = sorted(links, key=lambda q: _depth(q, by))
    for link in order:
        up = by.get(link["parent"])
        turned, place = (up["_rot"], up["_at"]) if up else (np.eye(3), np.zeros(3))
        link["_at"], link["_rot"] = place + turned @ np.array(link["at"]), turned @ rotation(link["turn"])
        if link["joint"] in ("hinge", "slide"):
            free = _free_above(link, {"links": links})
            along = ((free["_rot"].T if free else np.eye(3)) @ link["_rot"])[:, AXES.index(link["axis"])]
            k = int(np.argmax(abs(along)))
            if abs(along[k]) < 0.9999:
                raise BuilderError(f"{link['name']}: its axis is slanted. Turn the links that carry a joint by 90 degrees only; a slope can be a start angle")
            link["_axis"], link["_sign"] = AXES[k], 1.0 if along[k] > 0 else -1.0
        elif link["joint"] == "six" and np.sort(abs(link["_rot"]), axis=None)[-3] < 0.9999:
            raise BuilderError(f"{link['name']}: it stands slanted. Turn the links that carry a joint by 90 degrees only")
    coupled = couplings.written_out([(k, tie) for k, tie in enumerate(doc.get("ties") or [], 1) if tie.get("kind") in couplings.KINDS], names, order, stands, [])
    if coupled:                                                    # a motor that may pull hard is not without weight itself
        for link in order:
            if link["drive"] in ("speed", "position") and link["rotor"] is None:
                link["rotor"] = link["strength"] * (0.0005 if link["joint"] == "hinge" else 0.01)
    out = {"links": order, "ties": ties, "couplings": coupled, "fine": 0.0 if doc.get("fine") in (None, "") else partmath.evaluate(doc["fine"], names, "the step of the physics (ms)"), "floor": floor, "gravity": gravity, "values": names, "leads": cabling.written_out(doc, names, stands, by), "cameras": seeing.written_out(doc, names, by),
           **senses.written_out(doc, names, by, [str(c.get("name")) for c in doc.get("cameras") or []]),
           "works": works.written_out(doc, names, by, [str(c.get("name")) for key in ("cameras", "lidars", "sounds", "mics") for c in doc.get(key) or []]),
           "wear": 1.0 if doc.get("wear") in (None, "") else partmath.evaluate(doc["wear"], names, "how much faster the cables age")}
    taken = [p["name"] for p in [*inputs(out), *outputs(out)]]
    twice = sorted({n for n in taken if taken.count(n) > 1})
    if twice:
        raise BuilderError(f"two pins would be called {', '.join(twice)}: rename a link")
    return out


def _six(ways: dict[str, Any], names: dict[str, float], name: str) -> dict[str, dict[str, float | None]]:
    """The ways of a joint that is free, held between two places or by a spring in each of six directions; mm and degrees, N/mm and N*m/deg."""
    if odd := set(ways) - {key for key, _ in POSE}:
        raise BuilderError(f"{name}: a joint has the ways x, y, z, yaw, pitch and roll, not {', '.join(sorted(odd))}")
    out = {}
    for key, unit in POSE:
        if key in ways:
            row = ways[key] or {}
            out[key] = {k: _maybe(row, k, names, f"{name}, {key}, {k}", 0 if k in ("spring", "damping") else None) for k in ("low", "high", "spring", "damping")}
            if (out[key]["low"] is None) != (out[key]["high"] is None) or (out[key]["low"] is not None and out[key]["low"] >= out[key]["high"]):
                raise BuilderError(f"{name}, {key}: give a lowest and a higher highest place ({unit}), or neither")
    if not out:
        raise BuilderError(f"{name}: all six ways of its joint are held. Then it is fixed; free one of them")
    return out


def _depth(link: dict[str, Any], by: dict[str, dict[str, Any]]) -> int:
    n = 0
    while link["parent"] and n <= len(by):
        link, n = by[link["parent"]], n + 1
    return n


# -- pins --------------------------------------------------------------------------------------------------------------------
def _in(link: dict[str, Any]) -> tuple[str, str] | None:
    hinge = link["joint"] == "hinge"
    return {"position": (f"{link['name']}_target", "deg" if hinge else "mm"), "speed": (f"{link['name']}_speed_target", "deg/s" if hinge else "mm/s"),
            "torque": (f"{link['name']}_{'torque' if hinge else 'force'}", "N*m" if hinge else "N")}.get(link["drive"])


def _place(link: dict[str, Any]) -> str:
    return f"{link['name']}_{'angle' if link['joint'] == 'hinge' else 'position'}"


def inputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    out = [{"name": pin[0], "unit": pin[1]} for link in plan["links"] if (pin := _in(link))]
    return out + [{"name": f"{link['name']}_push", "unit": "N"} for link in plan["links"] if link["push"] in AXES] + couplings.inputs(plan) + works.inputs(plan)


def outputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for link in plan["links"]:
        name, hinge = link["name"], link["joint"] == "hinge"
        if link["joint"] in ("hinge", "slide"):
            out.append({"name": _place(link), "unit": "deg" if hinge else "mm"})
            if link["speed"]:
                out.append({"name": f"{name}_speed", "unit": "deg/s" if hinge else "mm/s"})
            if link["load"]:
                out.append({"name": f"{name}_load", "unit": "N*m" if hinge else "N"})
            if link["meter"] and link["drive"] != "none":
                out.append({"name": f"{name}_power", "unit": "W"})
        elif link["joint"] == "free":
            out += [{"name": f"{name}_{key}", "unit": unit} for key, unit in POSE]
            if link["speed"]:
                out += [{"name": f"{name}_{key}_speed", "unit": f"{unit}/s"} for key, unit in POSE]
        elif link["joint"] == "six":
            out += [{"name": f"{name}_{key}", "unit": unit} for key, unit in POSE if key in link["ways"]]
        if link["forces"]:
            out += [{"name": f"{name}_{key}", "unit": unit} for key, unit in FORCES]
        if link["track"] and link["joint"] not in ("free", "six"):
            out += [{"name": f"{name}_{key}", "unit": "mm"} for key in AXES]
        if link["touch"]:
            out.append({"name": f"{name}_touch", "unit": "N"})
    if any(link["drive"] != "none" for link in plan["links"]):
        out.append({"name": "power", "unit": "W"})
    return out + couplings.outputs(plan) + cabling.outputs(plan) + seeing.outputs(plan) + senses.outputs(plan) + works.outputs(plan)


def topics(plan: dict[str, Any]) -> list[str]:
    """The pins that carry pictures, scans and sounds."""
    return seeing.pictures(plan) + senses.topics(plan) + works.pictures(plan)


# -- the physics --------------------------------------------------------------------------------------------------------------
def _rgba(color: str) -> str:
    digits = color.lstrip("#")
    return " ".join(f"{int(digits[k:k + 2], 16) / 255:.3g}" for k in (0, 2, 4)) + " 1" if re.fullmatch(r"[0-9a-fA-F]{6}", digits) else "0.54 0.58 0.63 1"


def mjcf(plan: dict[str, Any], timestep: float = 0.002) -> str:
    """The MuJoCo model. Its axes are ours (y up): gravity points along -y."""
    n = lambda *v: " ".join(f"{x:.9g}" for x in v)                         # noqa: E731
    before, around = seeing.scenery(plan)
    sites, tendons, equal = couplings.mjcf(plan)
    around = [*around, *sites.get("", ())]
    looked = bool(before)                                                  # colours matter only to a camera
    by: dict[str, list[dict[str, Any]]] = {}
    for link in plan["links"]:
        by.setdefault(link["parent"], []).append(link)
    out = ['<mujoco model="mechanism">', '<compiler angle="radian" inertiafromgeom="true" autolimits="true"/>',
           f'<option timestep="{timestep:.9g}" gravity="0 {-plan["gravity"]:.9g} 0" integrator="implicitfast"/>', *before, "<worldbody>", *around]
    if plan["floor"]:
        out.append('<geom name="floor" type="plane" size="0 0 1" zaxis="0 1 0" contype="1" conaffinity="2" friction="1 0.02 0.001"' + (' material="ground"' if looked else "") + "/>")

    def write(link: dict[str, Any]) -> None:
        name, joint = link["name"], link["joint"]
        out.append(f"<body name={quoteattr(name)} pos=\"{n(*(v / 1000 for v in link['at']))}\" quat=\"{_quat(rotation(link['turn']))}\">")
        if joint == "free":
            out.append(f"<freejoint name={quoteattr(name)}/>")
        elif joint == "six":
            for key, q in link["ways"].items():
                hinge = key in _ABOUT
                k, scale = AXES.index(_ABOUT.get(key, key)), math.pi / 180 if hinge else 1e-3
                limits = f' range="{n(q["low"] * scale, q["high"] * scale)}"' if q["low"] is not None else ""
                out.append(f"<joint name={quoteattr(f'{name}:{key}')} type=\"{'hinge' if hinge else 'slide'}\" axis=\"{n(*(1 if q_ == k else 0 for q_ in range(3)))}\"{limits} damping=\"{q['damping'] or 0:.9g}\" stiffness=\"{(q['spring'] or 0) / scale:.9g}\"/>")
        elif joint != "fixed":
            hinge = joint == "hinge"
            k, scale = AXES.index(link["axis"]), math.pi / 180 if hinge else 1e-3
            limits = f' range="{n(link["low"] * scale, link["high"] * scale)}"' if link["low"] is not None else ""
            rest = 0.05 if link["drive"] == "none" and link["damping"] is None else link["damping"] or 0.0
            out.append(f"<joint name={quoteattr(name)} type=\"{joint}\" axis=\"{n(*(1 if q == k else 0 for q in range(3)))}\"{limits} damping=\"{rest:.9g}\" "
                       f"frictionloss=\"{link['friction'] or 0:.9g}\" stiffness=\"{link['spring'] or 0:.9g}\" armature=\"{link['rotor'] or 0:.9g}\"/>")
        # floor: only what the floor touches; all: other links as well (bit 1: the floor offers, bit 2: links that touch all offer)
        kind, takes = {"floor": (0, 1), "all": (2, 3), "nothing": (0, 0)}.get(link["touches"], (0, 1))
        for number, part in enumerate(link["parts"], 1):
            x, y, z = (v / 1000 for v in part["size"])
            turned = rotation(part["turn"])
            shape = f'type="box" size="{n(x / 2, y / 2, z / 2)}"' if part["shape"] in ("box", "rack") else f'type="sphere" size="{n(x / 2)}"' if part["shape"] == "ball" else f'type="cylinder" size="{n(x / 2, y / 2)}"'
            quat = _quat(turned @ _TURN90.T if part["shape"] in ("cylinder", "gear") else turned)
            out.append(f"<geom name={quoteattr(f'{name}.{number}')} {shape} pos=\"{n(*(v / 1000 for v in part['at']))}\" quat=\"{quat}\" mass=\"{part['mass']:.9g}\" "
                       f"contype=\"{kind}\" conaffinity=\"{takes}\" friction=\"{1.0 if link['grip'] is None else link['grip']:.9g} 0.02 0.001\"" + (f' rgba="{_rgba(part["color"])}"' if looked else "") + "/>")
        out.extend(seeing.on_link(plan, name))
        out.extend(sites.get(name, ()))
        if link["forces"]:
            out.append(f'<site name={quoteattr(f"joint {name}")} size="0.001"/>')
        for child in by.get(name, []):
            write(child)
        out.append("</body>")

    for link in by.get("", []):
        write(link)
    out.append("</worldbody>")
    if tendons:
        out += ["<tendon>", *tendons, "</tendon>"]
    if plan["ties"] or equal:
        joints = {link["name"]: link for link in plan["links"]}
        out.append("<equality>")
        for tie in plan["ties"]:
            if tie["kind"] == "gear":                                    # a moves ratio times as far as b, in the units of the pins
                scale = [math.pi / 180 if joints[tie[s]]["joint"] == "hinge" else 1e-3 for s in ("a", "b")]
                out.append(f"<joint joint1={quoteattr(tie['a'])} joint2={quoteattr(tie['b'])} polycoef=\"0 {tie['ratio'] * scale[0] / scale[1]:.9g} 0 0 0\"/>")
            else:
                out.append(f"<connect body1={quoteattr(tie['a'])} body2={quoteattr(tie['b'])} anchor=\"{n(*(v / 1000 for v in tie['at']))}\"/>")
        out += [*equal, "</equality>"]
    if any(link["forces"] for link in plan["links"]):
        out += ["<sensor>", *(f"<{kind} name={quoteattr(kind + ' ' + link['name'])} site={quoteattr('joint ' + link['name'])}/>" for link in plan["links"] if link["forces"] for kind in ("force", "torque")), "</sensor>"]
    drives = [link for link in plan["links"] if link["drive"] != "none"]
    if drives:
        out.append("<actuator>")
        for link in drives:
            most = link["strength"]
            reach = ""
            if link["drive"] == "position" and link["low"] is not None:          # a drive is not told to go beyond the stops
                scale = math.pi / 180 if link["joint"] == "hinge" else 1e-3
                reach = f' ctrlrange="{link["low"] * scale:.9g} {link["high"] * scale:.9g}"'
            out.append(f"<general name={quoteattr(link['name'])} joint={quoteattr(link['name'])}{reach} forcerange=\"{-most:.9g} {most:.9g}\" biastype=\"affine\"/>")
        out.append("</actuator>")
    out.append("</mujoco>")
    return "\n".join(out)


class NoEngine(BuilderError):
    """MuJoCo is not there (yet)."""


def _mujoco() -> Any:
    seeing.before_mujoco()
    try:
        import mujoco
    except ImportError as error:
        raise NoEngine("mechanisms are simulated by MuJoCo, which is not installed here: pip install 'mujoco>=3.5'") from error
    except OSError as error:                             # a new Windows: the package is there, a library of the system is not
        from .. import winruntime
        raise NoEngine(f"MuJoCo is installed but does not start here: it needs the {winruntime.TITLE}. Install the module Moving mechanisms again (embeddyn modules install mechanisms), or {winruntime.BY_HAND}" if winruntime.missing() else f"MuJoCo does not start here: {error}") from error
    return mujoco


def compiled(plan: dict[str, Any], timestep: float = 0.002) -> Any:
    """The MuJoCo model with the drives set: how stiff they are follows from their strength and what they carry, unless it is given."""
    mujoco = _mujoco()
    timestep = plan["fine"] / 1000 or (couplings.FINE if plan["couplings"] else timestep)
    try:
        model = mujoco.MjModel.from_xml_string(mjcf(plan, timestep))
    except ValueError as error:
        raise BuilderError(f"the mechanism cannot be simulated: {re.sub(chr(10) + '.*', '', str(error))}") from None
    felt = couplings.felt(plan, mujoco, model) if plan["couplings"] else {}
    for link in plan["links"]:
        if link["drive"] == "none":
            continue
        actuator = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, link["name"])
        joint = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, link["name"])
        weighs, hinge = felt.get(link["name"], float(model.dof_M0[model.jnt_dofadr[joint]])), link["joint"] == "hinge"
        gain, bias = model.actuator_gainprm[actuator], model.actuator_biasprm[actuator]
        gain[:], bias[:] = 0, 0
        if link["drive"] == "torque":
            gain[0] = 1
        elif link["drive"] == "speed":
            kv = link["damp"] if link["damp"] is not None else weighs / 0.05          # there in a few times 50 ms
            if felt and link["damp"] is None:
                # What hangs on a gear or a rope must not run away with it: it gives all it has when it is 6 degrees or mm a second off, or
                # a little more than all it has can change in one step, or it would push to and fro.
                kv = max(kv, link["strength"] / max(math.radians(6) if hinge else 0.006, 1.2 * link["strength"] * timestep / weighs))
            gain[0], bias[2] = kv, -kv
        else:
            kp = (link["stiff"] * (180 / math.pi if hinge else 1000)) if link["stiff"] is not None else link["strength"] / (math.radians(4) if hinge else 0.004)
            if felt and link["stiff"] is None:                                         # a strong motor on a light gear: not stiffer than the steps of the physics can follow
                kp = min(kp, weighs * (0.3 / timestep) ** 2)
            kv = link["damp"] if link["damp"] is not None else 1.4 * math.sqrt(kp * weighs)
            gain[0], bias[1], bias[2] = kp, -kp, -kv
    return model


def about(plan: dict[str, Any]) -> dict[str, Any]:
    """What the editor says of it: weight, the ways it can move, where its middle of mass is at the start."""
    mujoco = _mujoco()
    model = compiled(plan)
    data = mujoco.MjData(model)
    _begin(plan, mujoco, model, data)
    mujoco.mj_forward(model, data)
    floor = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
    within = lambda c: model.body(model.geom_bodyid[c.geom2 if c.geom1 == floor else c.geom1]).name            # noqa: E731
    inside = sorted({within(c) for c in data.contact[:data.ncon] if floor in (c.geom1, c.geom2) and c.dist < -0.002}) if floor >= 0 else []
    own = [model.body(link["name"]).id for link in plan["links"]]                        # without the helpers of a drum (couplings.py)
    mass = float(model.body_mass[own].sum())
    return {"inside": inside, "mass": mass, "links": len(plan["links"]), "freedoms": int(model.nv) - 2 * sum(bool(c.get("drum")) for c in plan["couplings"]), "drives": int(model.nu),
            "middle": [float(v) * 1000 for v in model.body_mass[own] @ data.xipos[own] / (mass or 1.0)]}


def _begin(plan: dict[str, Any], mujoco: Any, model: Any, data: Any) -> None:
    for link in plan["links"]:
        if link["start"] is not None and link["joint"] in ("hinge", "slide"):
            joint = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, link["name"])
            data.qpos[model.jnt_qposadr[joint]] = link["start"] * (math.pi / 180 if link["joint"] == "hinge" else 1e-3)
    if plan["couplings"]:
        couplings.begin(plan, mujoco, model, data)


class Mechanism:
    """The plant (adapters/python_model.py): a subclass has ``doc``, ``inputs`` and ``outputs``; its parameters are the design values.
    The whole state is MuJoCo's, so that a run can be stopped, kept and gone on with."""

    doc: dict[str, Any] = {}
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    states: tuple[str, ...] = ()
    event_outputs: tuple[str, ...] = ()                    # its cameras: the pictures, as those of a display
    text_outputs: tuple[str, ...] = ()
    eyes: Any = None
    senses: Any = None
    works: Any = None

    def __init__(self, **values: float) -> None:
        self.plan = written_out(self.doc, {k: float(v) for k, v in values.items()})
        for ours, now in ((self.inputs, inputs(self.plan)), (self.outputs, outputs(self.plan))):
            if ours and {p["name"] for p in now} != set(ours):
                raise ValueError("these values change how many links there are: change that in the editor of the mechanism")
        self.mujoco = _mujoco()
        self.model = compiled(self.plan)
        self.data = self.mujoco.MjData(self.model)
        self.finest = float(self.model.opt.timestep)
        self.spec = self.mujoco.mjtState.mjSTATE_INTEGRATION
        self.worn = cabling.Wear(self.plan)
        self.moves = self.mujoco.mj_stateSize(self.model, self.spec)              # the rest of the state is how worn the cables are
        self.states = tuple(f"s{k}" for k in range(self.moves + self.worn.size))
        self.drives = {link["name"]: self.mujoco.mj_name2id(self.model, self.mujoco.mjtObj.mjOBJ_ACTUATOR, link["name"]) for link in self.plan["links"] if link["drive"] != "none"}
        self.powered = (self.model.actuator_gainprm.copy(), self.model.actuator_biasprm.copy())
        self._writers, self._readers = self._pins()
        if self.event_outputs:                                # else it is only tried out: its senses stay at rest
            self.eyes = seeing.Eyes(self.plan, self.mujoco, self.model)
            self.senses = senses.Senses(self.plan, self.mujoco, self.model)
            self.works = works.Works(self.plan, self.model)

    def _pins(self) -> tuple[list[Any], list[Any]]:
        mj, model, writers, readers = self.mujoco, self.model, [], []
        ids = lambda kind, name: mj.mj_name2id(model, kind, name)            # noqa: E731
        for link in self.plan["links"]:
            name, hinge = link["name"], link["joint"] == "hinge"
            joint, body, scale = ids(mj.mjtObj.mjOBJ_JOINT, name), ids(mj.mjtObj.mjOBJ_BODY, name), math.pi / 180 if hinge else 1e-3
            pin = _in(link)
            if pin:
                resting = (link["start"] or 0.0) if link["drive"] == "position" else 0.0
                writers.append(("ctrl", ids(mj.mjtObj.mjOBJ_ACTUATOR, name), pin[0], 1.0 if link["drive"] == "torque" else scale, resting))
            if link["push"] in AXES:
                writers.append(("push", (body, AXES.index(link["push"])), f"{name}_push", 1.0, 0.0))
            if link["joint"] in ("hinge", "slide"):
                q, v = model.jnt_qposadr[joint], model.jnt_dofadr[joint]
                readers.append((_place(link), lambda d, q=q, k=scale: d.qpos[q] / k))
                if link["speed"]:
                    readers.append((f"{name}_speed", lambda d, v=v, k=scale: d.qvel[v] / k))
                if link["load"]:
                    readers.append((f"{name}_load", lambda d, v=v: d.qfrc_actuator[v]))
                if link["meter"] and link["drive"] != "none":              # as "power" adds them up: braking costs as much as driving
                    readers.append((f"{name}_power", lambda d, a=ids(mj.mjtObj.mjOBJ_ACTUATOR, name): abs(d.actuator_force[a] * d.actuator_velocity[a])))
            elif link["joint"] == "free":
                for k, axis in enumerate(AXES):
                    readers.append((f"{name}_{axis}", lambda d, b=body, k=k: d.xpos[b][k] * 1000))
                readers += [(f"{name}_yaw", lambda d, b=body: math.degrees(math.atan2(-d.xmat[b][6], d.xmat[b][0]))),
                            (f"{name}_pitch", lambda d, b=body: math.degrees(math.asin(max(-1.0, min(1.0, d.xmat[b][3]))))),
                            (f"{name}_roll", lambda d, b=body: math.degrees(math.atan2(-d.xmat[b][5], d.xmat[b][4])))]
                if link["speed"]:                                  # the turning about its own axes, as a gyroscope on it says
                    v = model.jnt_dofadr[joint]
                    readers += [(f"{name}_{axis}_speed", lambda d, v=v + k: d.qvel[v] * 1000) for k, axis in enumerate(AXES)]
                    readers += [(f"{name}_{key}_speed", lambda d, v=v + 3 + k: math.degrees(d.qvel[v])) for key, k in (("yaw", 1), ("pitch", 2), ("roll", 0))]
            elif link["joint"] == "six":
                for key in link["ways"]:
                    q = model.jnt_qposadr[ids(mj.mjtObj.mjOBJ_JOINT, f"{name}:{key}")]
                    readers.append((f"{name}_{key}", lambda d, q=q, k=math.pi / 180 if key in _ABOUT else 1e-3: d.qpos[q] / k))
            if link["track"] and link["joint"] not in ("free", "six"):
                readers += [(f"{name}_{axis}", lambda d, b=body, k=k: d.xpos[b][k] * 1000) for k, axis in enumerate(AXES)]
            if link["touch"]:
                mine = {g for g in range(model.ngeom) if model.geom_bodyid[g] == body}
                readers.append((f"{name}_touch", lambda d, mine=mine: self._touch(d, mine)))
        coupled = couplings.readers(self.plan, mj, model)
        readers += coupled
        self.bearings = couplings.Bearings(self.plan, mj, model, coupled) if any(link["forces"] for link in self.plan["links"]) else None
        for c in self.plan["couplings"]:
            if c.get("winch"):
                writers.append(("rope", ids(mj.mjtObj.mjOBJ_TENDON, f"tie {c['name']}"), f"{c['name']}_long", 1e-3, c["long"]))
        if model.nu:
            readers.append(("power", lambda d: float(np.abs(d.actuator_force * d.actuator_velocity).sum())))
        return writers, readers

    def _touch(self, data: Any, geoms: set[int]) -> float:
        force, total = np.zeros(6), 0.0
        for k in range(data.ncon):
            if data.contact[k].geom1 in geoms or data.contact[k].geom2 in geoms:
                self.mujoco.mj_contactForce(self.model, data, k, force)
                total += float(force[0])
        return total

    def initial_state(self) -> list[float]:
        self.mujoco.mj_resetData(self.model, self.data)
        _begin(self.plan, self.mujoco, self.model, self.data)
        self.mujoco.mj_forward(self.model, self.data)
        return self._kept() + self.worn.begin(self._angle)

    def _angle(self, link: str) -> float:
        joint = self.model.joint(link)
        return float(self.data.qpos[joint.qposadr[0]]) / (math.pi / 180 if joint.type[0] == self.mujoco.mjtJoint.mjJNT_HINGE else 1e-3)

    def _powered(self, worn: Sequence[float]) -> None:
        """A drive whose cable has broken gives nothing any more."""
        self.model.actuator_gainprm[:], self.model.actuator_biasprm[:] = self.powered
        for link in self.worn.dead(worn):
            if link in self.drives:
                self.model.actuator_gainprm[self.drives[link]], self.model.actuator_biasprm[self.drives[link]] = 0, 0

    def _kept(self) -> list[float]:
        state = np.empty(self.moves)
        self.mujoco.mj_getState(self.model, self.data, state, self.spec)
        return state.tolist()

    def _given(self, u: Mapping[str, float]) -> None:
        self.data.xfrc_applied[:] = 0
        for kind, slot, pin, scale, resting in self._writers:
            value = float(u.get(pin, resting)) * scale               # a pin that nothing is wired to keeps its joint where it began
            if kind == "ctrl":
                self.data.ctrl[slot] = value
            elif kind == "rope":
                self.model.tendon_range[slot][1] = max(value, 1e-4)
            else:
                self.data.xfrc_applied[slot[0]][slot[1]] = value

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        self.mujoco.mj_setState(self.model, self.data, np.asarray(x[:self.moves], dtype=float), self.spec)
        self._powered(x[self.moves:])
        self._given(u)
        steps = max(1, math.ceil(h / self.finest - 1e-9))
        self.model.opt.timestep = h / steps
        for _ in range(steps):
            self.mujoco.mj_step(self.model, self.data)
        if self.data.warning[self.mujoco.mjtWarning.mjWARN_BADQACC].number:
            raise FloatingPointError("the mechanism flew apart: its drives are too strong for what they move, or shapes begin inside each other")
        return self._kept() + self.worn.step(x[self.moves:], self._angle)

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        raise NotImplementedError("a mechanism is stepped by MuJoCo")

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        self.mujoco.mj_setState(self.model, self.data, np.asarray(x[:self.moves], dtype=float), self.spec)
        self._powered(x[self.moves:])
        self._given(u)
        self.mujoco.mj_forward(self.model, self.data)
        out = {**{name: float(read(self.data)) for name, read in self._readers}, **self.worn.read(x[self.moves:], self._angle)}
        if self.bearings is not None:
            out.update(self.bearings.read(self.data))
        if self.eyes is not None:
            self.eyes.look(t, self.data)
            self.senses.look(t, self.data)
            self.works.look(t, self.data, u)
            out.update({**self.eyes.pins(), **self.senses.pins(), **self.works.pins()})
        else:
            out.update({p["name"]: 0.0 for p in [*seeing.outputs(self.plan), *senses.outputs(self.plan), *works.outputs(self.plan)]})
        return out

    def pop_events(self) -> list[tuple[float, str, Any]]:
        return [*self.eyes.pop(), *self.senses.pop(), *self.works.pop()] if self.eyes is not None else []

    def picture(self, name: str) -> Any:
        """The latest picture of a camera (rows, columns, RGB), None before the first."""
        if self.eyes is None:
            return None
        found = self.eyes.picture(name)
        return self.works.picture(name) if found is None else found

    def shape(self, name: str, view: str = "") -> bytes | None:
        """The surface of a block that is milled from several sides (solidwork.py), None if there is none of this name."""
        return self.works.shape(name, view) if self.works is not None else None

    def depth(self, name: str) -> Any:
        """The latest distances of a time-of-flight camera (rows, columns, mm)."""
        return self.eyes.depth(name) if self.eyes is not None else None

    def track(self, name: str) -> Any:
        """What a microphone has heard so far."""
        return self.senses.track(name) if self.senses is not None else None

    def close(self) -> None:
        if self.eyes is not None:
            self.eyes.close()


# -- a library part, its trial and its 3-D body --------------------------------------------------------------------------------
def generate(doc: dict[str, Any], class_name: str) -> str:
    """The Python file of the part: the description, its pins, and its design values as parameters."""
    plan = written_out(doc)
    kept = {key: doc[key] for key in ("values", "links", "ties", "leads", "cameras", "lidars", "sounds", "mics", "works", "wear", "floor", "gravity", "fine") if key in doc}
    names = list(plan["values"])
    free = [row["name"] for row in doc.get("values") or [] if isinstance(row.get("value"), (int, float))]     # the others follow from these
    signature = "".join(f", {name}={plan['values'][name]!r}" for name in free)
    return "\n".join([f'"""{str(doc.get("name") or "").replace(chr(34), "")}: a mechanism of the embeddyn Lab, written when it is saved in its editor."""',
                      "from embeddyn.mechatronics.mechanism import Mechanism", "", "", f"class {class_name}(Mechanism):",
                      f"    doc = {kept!r}", f"    inputs = {tuple(p['name'] for p in inputs(plan))!r}", f"    outputs = {tuple(p['name'] for p in outputs(plan))!r}",
                      *([f"    event_outputs = text_outputs = {tuple(seen)!r}"] if (seen := topics(plan)) else []), "",
                      f"    def __init__(self{signature}, **_):", "        super().__init__(" + ", ".join(f"{name}={name}" for name in free if name in names) + ")", ""])


def trial(doc: dict[str, Any], held: Mapping[str, float], duration: float, points: int = 240) -> dict[str, Any]:
    """The mechanism alone, its pins held: what the editor's test run and its moving picture show."""
    plan = written_out(doc)
    cls = type("Trial", (Mechanism,), {"doc": doc})
    plant = cls()
    duration = min(max(float(duration), 0.01), 120.0)
    given = {k: float(v) for k, v in held.items() if v not in (None, "")}
    x, times, series = plant.initial_state(), [0.0], {p["name"]: [] for p in outputs(plan)}
    now = plant.output(0.0, x, given)
    eyes, seen = seeing.Eyes(plan, plant.mujoco, plant.model, feed=False) if plan["cameras"] else None, {name: [] for name in seeing.pictures(plan)}
    ears = senses.Senses(plan, plant.mujoco, plant.model) if plan["lidars"] or plan["mics"] else None
    made = works.Works(plan, plant.model)
    looks = max(1, points // 48)                                 # 48 pictures of a trial are enough to see what it looks at

    def look(k: int) -> None:
        for c in eyes.rows if eyes and k % looks == 0 else ():
            seen[c["name"]].append({"time": k * duration / points, "png": "data:image/png;base64," + base64.b64encode(encode_png(c["width"], c["height"], eyes.draw(c, plant.data).tobytes())).decode()})
        if eyes:
            now.update({name: value for name, value in eyes.pins().items() if name.endswith("_near")})
        made.look(times[-1], plant.data, given)
        for _, name, _ in made.pop():
            rgb = made.picture(name)
            seen.setdefault(name, []).append({"time": times[-1], "png": "data:image/png;base64," + base64.b64encode(encode_png(rgb.shape[1], rgb.shape[0], rgb.tobytes())).decode()})
        now.update(made.pins())
        if ears:
            ears.look(times[-1], plant.data)
            ears.pop()
            now.update(ears.pins())
    look(0)
    for name in series:
        series[name].append(round(now[name], 6) + 0.0)
    step = duration / points
    for k in range(1, points + 1):
        try:
            x = plant.integrate(times[-1], x, step, given)
        except FloatingPointError as error:
            raise BuilderError(str(error)) from None
        times.append(k * step)
        now = plant.output(times[-1], x, given)
        look(k)
        for name in series:
            series[name].append(round(now[name], 6) + 0.0)
    if eyes:
        eyes.close()
    return {"time": times, "outputs": series, "units": {p["name"]: p["unit"] for p in outputs(plan)}, **({"pictures": seen} if seen else {})}


def body(plan: dict[str, Any]) -> dict[str, Any]:
    """The 3-D body that follows the mechanism's pins: a model of gui/bodymodel.py, a joint for every pin that moves it."""
    solids, joints, rides, rest = [], [], {"": ""}, {}
    turned_teeth = couplings.phases(plan)
    for link in plan["links"]:
        name, at = link["name"], [round(float(v), 4) for v in link["_at"]]
        under = rides[link["parent"]]
        if link["joint"] in ("hinge", "slide"):
            pin = _place(link)
            joints.append({"id": pin, "type": "turn" if link["joint"] == "hinge" else "slide", "axis": link["_axis"], "of": "", "at": at, "rides": under,
                           "min": "", "max": "", "reverse": link["_sign"] < 0, "drive": "pin"})
            rides[name] = pin
        elif link["joint"] == "free":
            for axis, key in ((0, "x"), (1, "y"), (2, "z")):       # the pin is where it is; the body is drawn from where it began
                joints.append({"id": f"{name}_{key}", "type": "slide", "axis": AXES[axis], "of": "", "at": [0, 0, 0], "rides": under, "min": "", "max": "", "reverse": False, "drive": "pin"})
                under = f"{name}_{key}"
            for key, axis in (("yaw", "y"), ("pitch", "z"), ("roll", "x")):
                joints.append({"id": f"{name}_{key}", "type": "turn", "axis": axis, "of": "", "at": [0, 0, 0], "rides": under, "min": "", "max": "", "reverse": False, "drive": "pin"})
                under = f"{name}_{key}"
            rides[name] = under
        elif link["joint"] == "six":
            over = _free_above(link, plan)
            seen = (over["_rot"].T if over else np.eye(3)) @ link["_rot"]
            place = [round(float(v), 4) for v in ((over["_rot"].T @ (link["_at"] - over["_at"])) if over else link["_at"])]
            for key in link["ways"]:
                along = seen[:, AXES.index(_ABOUT.get(key, key))]
                k = int(np.argmax(abs(along)))
                joints.append({"id": f"{name}_{key}", "type": "turn" if key in _ABOUT else "slide", "axis": AXES[k], "of": "", "at": place, "rides": under, "min": "", "max": "", "reverse": bool(along[k] < 0), "drive": "pin"})
                under = f"{name}_{key}"
            rides[name] = under
        else:
            rides[name] = under
        # below a free link everything is drawn about the world's middle, for its pins say the whole of where it is
        origin = _free_above(link, plan)
        shift = np.array(origin["_at"]) if origin else np.zeros(3)
        back = origin["_rot"].T if origin else np.eye(3)
        if origin and link["joint"] in ("hinge", "slide"):
            joints[-1]["at"] = [round(float(v), 4) for v in back @ (link["_at"] - shift)]
        drawn = openmachines.model(link["model"]) if link["model"] else None
        if drawn is not None:                                    # as its maker drew it, instead of the shapes that the physics has
            size, middle = openmachines.box(drawn)
            solids.append({"id": f"{name}__model", "shape": "file", "file": str(drawn), "size": size, "at": [round(float(v), 3) for v in back @ (link["_at"] + link["_rot"] @ np.array(middle) - shift)],
                           "turn": [round(v, 4) for v in _angles(back @ link["_rot"])], "color": "#8a93a0", "fixed": True, "rides": rides[name]})
        for number, part in enumerate(link["parts"] if drawn is None else (), 1):
            place = back @ (link["_at"] + link["_rot"] @ np.array(part["at"]) - shift)
            solids.append({"id": f"{name}__{number}", "shape": part["shape"], "size": [round(float(v), 4) or 1 for v in _across(part)], "at": [round(float(v), 3) for v in place],
                           "turn": [round(v, 4) for v in _angles(back @ link["_rot"] @ rotation(part["turn"]))], "color": part["color"], "fixed": True, "rides": rides[name], **({"looks": part["looks"]} if part["looks"] else {}),
                           **({"teeth": part["teeth"], "module": part["module"], "inside": part["inside"], "phase": turned_teeth.get((name, number - 1), 0.0)} if "teeth" in part else {})})
        rest[name] = (rides[name], back @ link["_rot"], back @ (link["_at"] - shift))
    return {"params": [], "solids": solids, "rules": [], "joints": joints, **cabling.view(plan, rest), **works.view(plan, rest), **couplings.view(plan, rest), **_loads(plan, rest)}


def _across(part: dict[str, Any]) -> list[float]:
    """Its size along x, y and z: what is round is as wide as it is deep."""
    x, y, z = part["size"]
    return [x, x, x] if part["shape"] == "ball" else [x, y, x] if part["shape"] in ("cylinder", "gear") else [x, y, z]


def _loads(plan: dict[str, Any], rest: dict[str, tuple[str, np.ndarray, np.ndarray]]) -> dict[str, Any]:
    """Where the 3-D view draws the forces and torques of the joints (static/loads3d.js)."""
    out = [{"name": q["name"], "rides": rest[q["name"]][0], "at": [round(float(v), 3) for v in rest[q["name"]][2]], "rated_force": q["rated_force"] or 0, "rated_torque": q["rated_torque"] or 0} for q in plan["links"] if q["forces"]]
    return {"loads": out} if out else {}


def _free_above(link: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any] | None:
    by = {q["name"]: q for q in plan["links"]}
    while link["joint"] != "free":
        if not link["parent"]:
            return None
        link = by[link["parent"]]
    return link


def _angles(m: np.ndarray) -> list[float]:
    """The turns about x, y and z that make up a rotation (the inverse of :func:`rotation`)."""
    y = math.asin(max(-1.0, min(1.0, m[0][2])))
    if abs(m[0][2]) > 0.999999:
        return [math.degrees(math.atan2(m[2][1], m[1][1])), math.degrees(y), 0.0]
    return [math.degrees(v) for v in (math.atan2(-m[1][2], m[2][2]), y, math.atan2(-m[0][1], m[0][0]))]


def check(doc: dict[str, Any]) -> dict[str, Any]:
    """{inputs, outputs, body, about, warnings, cables} for the editor. Raises BuilderError when it is not whole."""
    plan = written_out(copy.deepcopy(doc))
    facts, warnings = about(plan), []
    if not any(link["joint"] != "fixed" for link in plan["links"]):
        warnings.append("nothing moves yet: give a link a hinge or a slide")
    if any(link["joint"] == "free" for link in plan["links"]) and not plan["floor"] and plan["gravity"]:
        warnings.append("there is no floor: what is free falls for ever")
    if facts["inside"]:
        warnings.append(f"{', '.join(facts['inside'][:4])}: begins inside the floor. Put it higher, let it touch nothing, or take the floor away")
    for which in openmachines.missing(link["model"] for link in plan["links"]):
        warnings.append(f"the CAD of {openmachines.MACHINES[which]['name']} is not here yet: it is drawn as plain shapes until you fetch it")
    view, cables = body(plan), cabling.report(plan)
    if len(view["solids"]) > 400:
        warnings.append(f"{len(view['solids'])} shapes: the 3-D view shows bodies of at most 400")
    lacking = [openmachines.state(which) for which in openmachines.missing(link["model"] for link in plan["links"])]
    return {"inputs": inputs(plan), "outputs": outputs(plan), "body": view, "about": facts, "lacking": lacking, "warnings": warnings + cabling.warnings(cables), "cables": cables}
