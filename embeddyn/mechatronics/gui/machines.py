"""Whole machines to begin with in the editors of Add component: the mechanisms and systems of a humanoid, a robot cat and a CT.

They are ordinary documents of the Mechanism and the System editor (mechanism.py, systemparts.py): everything in them can be
changed there. The numbers are plausible for such a machine, they are not those of a product.
"""
from __future__ import annotations

import copy
from typing import Any

BONE, SKIN, DARK, BLUE, WARM = "#c9ced6", "#e8eaee", "#3a4049", "#2f6fdf", "#e08a2a"


def _v(*rows: tuple[str, Any, str]) -> list[dict[str, Any]]:
    return [{"name": n, "value": v, "unit": u} for n, v, u in rows]


def _box(size: list[Any], at: list[Any], mass: Any, color: str = BONE, **more: Any) -> dict[str, Any]:
    return {"shape": "box", "size": size, "at": at, "mass": mass, "color": color, **more}


def _rod(wide: Any, long: Any, at: list[Any], mass: Any, color: str = BONE, **more: Any) -> dict[str, Any]:
    return {"shape": "cylinder", "size": [wide, long, 0], "at": at, "mass": mass, "color": color, **more}


def _ball(size: Any, at: list[Any], mass: Any, color: str = DARK) -> dict[str, Any]:
    return {"shape": "ball", "size": [size, size, size], "at": at, "mass": mass, "color": color}


def _servo(name: str, parent: str, axis: str, at: list[Any], strength: Any, low: float, high: float, parts: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    return {"name": name, "parent": parent, "joint": "hinge", "axis": axis, "at": at, "low": low, "high": high, "drive": "position", "strength": strength,
            "rotor": 0.02, "load": True, "parts": parts, **more}


# -- a humanoid ------------------------------------------------------------------------------------------------------------
def humanoid_body() -> dict[str, Any]:
    side = "(-1)^i"                                      # 1 is the left leg (z is to the right), 2 the right one
    return {"kind": "mechanism", "name": "Humanoid body", "description": "18 driven joints on a free body: 1.6 m, about 45 kg. Every joint has a position drive of limited torque.",
            "values": _v(("thigh", 400, "mm"), ("shin", 400, "mm"), ("ankle", 80, "mm"), ("hips", 200, "mm"), ("shoulders", 380, "mm"), ("arm", 280, "mm"), ("body_mass", 45, "kg"), ("strong", 150, "N*m")),
            "links": [
                {"name": "body", "joint": "free", "at": [0, "thigh + shin + ankle + 1", 0], "speed": True, "parts": [_box([140, 120, "hips + 80"], [0, 40, 0], "0.2*body_mass", DARK)]},
                _servo("waist", "body", "z", [0, 120, 0], "strong", -30, 60, [_box([170, 380, "shoulders - 90"], [0, 210, 0], "0.3*body_mass", SKIN), _box([20, 120, 160], [90, 260, 0], 0, BLUE)]),
                _servo("neck", "waist", "y", [0, 420, 0], 10, -80, 80, [_rod(60, 60, [0, 20, 0], 0.3, DARK), _box([170, 200, 150], [10, 140, 0], "0.05*body_mass", SKIN), _box([10, 60, 120], [98, 160, 0], 0, DARK)]),
                _servo("shoulder", "waist", "z", [0, 350, f"shoulders/2 * {side}"], "0.4*strong", -170, 170, [_ball(100, [0, 0, 0], "0.01*body_mass")], count=2),
                _servo("spread", "shoulder", "x", [0, 0, 0], "0.4*strong", -100, 100, [_rod(70, "arm - 40", [0, "-arm/2", 0], "0.02*body_mass")], count=2),
                _servo("elbow", "spread", "z", [0, "-arm", 0], "0.3*strong", 0, 140, [_ball(75, [0, 0, 0], 0.1), _rod(60, "arm - 40", [0, "-arm/2", 0], "0.015*body_mass"), _box([50, 90, 30], [0, "-arm - 30", 0], 0.3, DARK)], count=2),
                _servo("sway", "body", "x", [0, 0, f"hips/2 * {side}"], "strong", -30, 30, [_ball(110, [0, 0, 0], "0.02*body_mass")], count=2),
                _servo("hip", "sway", "z", [0, 0, 0], "strong", -40, 120, [_rod(110, "thigh - 60", [0, "-thigh/2", 0], "0.08*body_mass", SKIN)], count=2),
                _servo("knee", "hip", "z", [0, "-thigh", 0], "strong", -150, 0, [_ball(110, [0, 0, 0], 0.3), _rod(90, "shin - 60", [0, "-shin/2", 0], "0.05*body_mass", SKIN)], count=2),
                _servo("ankle", "knee", "z", [0, "-shin", 0], "0.8*strong", -60, 60, [_ball(70, [0, 0, 0], 0.2)], count=2),
                _servo("foot", "ankle", "x", [0, 0, 0], "0.6*strong", -30, 30, [_box([250, 40, 110], [40, "-ankle + 20", 0], "0.015*body_mass", DARK)], count=2, touch=True, grip=1),
            ], "ties": [], "test": {"inputs": {}, "duration": 2}}


def humanoid_motion() -> dict[str, Any]:
    f = lambda name, text, count=2: {"name": name, "shape": "formula", "formula": text, "unit": "deg", **({"count": count} if count > 1 else {})}      # noqa: E731
    squat = "squat * 0.5 * (1 - cos(2*pi*max(t - 1, 0)/6))"                      # 0 … squat … 0 every 6 s, from 1 s on
    return {"kind": "environment", "name": "Humanoid motion", "description": "Squats, waves and looks round; the ankles, the waist and the feet hold the balance from the tilt of the body.",
            "values": _v(("squat", 50, "deg"), ("wave", 25, "deg"), ("hold", 1.2, ""), ("calm", 0.15, "s")),
            "inputs": [{"name": n, "unit": u} for n, u in (("body_pitch", "deg"), ("body_pitch_speed", "deg/s"), ("body_roll", "deg"), ("body_roll_speed", "deg/s"))],
            "signals": [f("hip", squat), f("knee", f"-2 * {squat}"), f("ankle", f"{squat} + clamp(hold*body_pitch + calm*body_pitch_speed, -15, 15)"),
                        f("sway", "0"), f("foot", "clamp(hold*body_roll + calm*body_roll_speed, -10, 10)"),
                        f("waist", f"-0.25 * {squat}", 1), f("neck", "35 * sin(2*pi*t/5)", 1),
                        f("shoulder", f"0.9 * {squat} * (2 - i) + (i - 1) * 150 * clamp(t/2, 0, 1)"), f("spread", "8 * (-1)^(i+1)"),
                        f("elbow", "20 + (i - 1) * (30 + wave * sin(2*pi*1.2*t))")],
            "test": {"inputs": {}, "duration": 8}}


def power_unit() -> dict[str, Any]:
    """The battery and what the drives draw from it: a system of its own, in the humanoid and in the cat."""
    draw = {"kind": "environment", "name": "Drive electronics", "description": "What the drives and the computer take from the battery, and the heat that is left in the motors.",
            "values": _v(("efficiency", 0.75, ""), ("computer", 40, "W"), ("voltage", 48, "V")), "inputs": [{"name": "mechanical", "unit": "W"}],
            "signals": [{"name": "current", "shape": "formula", "formula": "(computer + mechanical/efficiency) / voltage", "unit": "A"}, {"name": "loss", "shape": "formula", "formula": "mechanical * (1/efficiency - 1) + 5", "unit": "W"}],
            "test": {"inputs": {"mechanical": 200}, "duration": 1}}
    battery = {"kind": "electrical", "name": "Battery pack", "description": "Cells in series with their inner resistance.", "mode": "drawing", "values": _v(("cells", 13, ""), ("cell_voltage", 3.7, "V"), ("cell_resistance", 0.008, "ohm")),
               "drawing": {"parts": [{"id": "B1", "type": "battery", "value": "{cells*cell_voltage} {cells*cell_resistance}", "at": [0, 40]}, {"id": "GND1", "type": "ground", "value": "", "at": [0, 100]},
                                     {"id": "OUT1", "type": "out_v", "name": "bus", "value": "mean", "at": [180, 0]}, {"id": "IIN1", "type": "in_i", "name": "load", "value": "", "at": [-60, 0], "turn": 0}],
                           "links": [["B1|-", "GND1|gnd"], ["B1|+", "OUT1|pin"], ["IIN1|pin", "B1|+"]]}, "test": {"inputs": {"load": -5}, "duration": 0.01}}
    return {"kind": "system", "name": "Power unit", "description": "Battery and drive electronics.", "values": _v(("cells", 13, "")),
            "members": [{"name": "draw", "doc": draw, "set": {"voltage": "cells*3.7"}}, {"name": "sink", "doc": {"kind": "environment", "name": "Load of the battery", "values": [], "inputs": [{"name": "taken", "unit": "A"}],
                         "signals": [{"name": "load", "shape": "formula", "formula": "-taken", "unit": "A"}], "test": {"inputs": {}, "duration": 1}}}, {"name": "battery", "doc": battery, "set": {"cells": "cells"}}],
            "wires": [{"a": "draw.current", "b": "sink.taken"}, {"a": "sink.load", "b": "battery.load"}],
            "pins": [{"name": "power", "to": "draw.mechanical"}, {"name": "loss", "to": "draw.loss"}, {"name": "bus", "to": "battery.bus"}, {"name": "current", "to": "draw.current"}]}


def motor_heat(motors: int) -> dict[str, Any]:
    return {"kind": "thermal", "name": "Motor heat", "description": "Every motor warms its housing, and the housing the air.", "ambient": 25, "values": _v(("motors", motors, ""), ("winding", 60, "J/K"), ("housing", 400, "J/K")),
            "bodies": [{"name": "motor", "count": "motors", "capacity": "winding", "heat": True, "shared": True, "output": True, "alarm": 110}, {"name": "case", "count": "motors", "capacity": "housing"}],
            "paths": [{"a": "motor", "b": "case", "resistance": 1.5}, {"a": "case", "b": "surroundings", "kind": "convection", "area": 0.03, "film": 12}], "test": {"inputs": {"motor_heat": 50}, "duration": 600}}


def humanoid() -> dict[str, Any]:
    return {"kind": "system", "name": "Humanoid robot", "description": "A 1.6 m humanoid with 18 joints: body, motion with balance, power and heat. It stands, squats and waves; it does not walk.",
            "values": _v(("size", 1, ""), ("mass", 45, "kg")),
            "members": [{"name": "motion", "doc": humanoid_motion()}, {"name": "body", "doc": humanoid_body(), "set": {"thigh": "400*size", "shin": "400*size", "arm": "280*size", "body_mass": "mass"}},
                        {"name": "power", "doc": power_unit()}, {"name": "heat", "doc": motor_heat(18)},
                        {"name": "scope", "part": "oscilloscope"}],
            "wires": [{"a": "motion.*", "b": "body.*_target"}, {"a": "body.*", "b": "motion.*"}, {"a": "body.power", "b": "power.power"}, {"a": "power.loss", "b": "heat.motor_heat"},
                      {"a": "body.body_y", "b": "scope.A"}, {"a": "body.body_pitch", "b": "scope.B"}, {"a": "body.knee_1_load", "b": "scope.C"}, {"a": "power.bus", "b": "scope.D"}],
            "pins": []}


# -- a robot cat ------------------------------------------------------------------------------------------------------------
def cat_body() -> dict[str, Any]:
    fore = "(1 if i <= 2 else -1)"                         # 1 front left, 2 front right, 3 hind left, 4 hind right
    return {"kind": "mechanism", "name": "Cat body", "description": "A cat of 45 cm with four legs of three joints, a head and a springy tail.",
            "values": _v(("length", 300, "mm"), ("width", 130, "mm"), ("upper", 110, "mm"), ("lower", 110, "mm"), ("body_mass", 3.5, "kg"), ("strong", 9, "N*m")),
            "links": [
                {"name": "body", "joint": "free", "at": [0, "0.87*(upper + lower) + 13", 0], "speed": True, "parts": [_box(["length + 40", 90, "width - 50"], [0, 10, 0], "0.6*body_mass", WARM), _box(["0.6*length", 20, 50], [0, 62, 0], 0, DARK)]},
                _servo("head", "body", "z", ["length/2 + 20", 40, 0], 2, -40, 50, [_ball(90, [45, 35, 0], "0.07*body_mass", WARM), _box([40, 25, 40], [92, 22, 0], 0.02, SKIN), _box([12, 34, 22], [40, 88, -26], 0, WARM), _box([12, 34, 22], [40, 88, 26], 0, WARM)], rotor=0.0005),
                _servo("side", "body", "x", [f"length/2 * {fore}", 0, "width/2 * (-1)^i"], "strong", -30, 30, [_ball(46, [0, 0, 0], "0.02*body_mass")], count=4, rotor=0.001),
                _servo("hip", "side", "z", [0, 0, 0], "strong", -80, 80, [_rod(30, "upper - 20", [0, "-upper/2", 0], "0.03*body_mass", WARM)], count=4, rotor=0.001),
                _servo("knee", "hip", "z", [0, "-upper", 0], "strong", -130, 130, [_ball(30, [0, 0, 0], 0.01), _rod(20, "lower - 15", [0, "-lower/2", 0], "0.012*body_mass", DARK), _ball(26, [0, "-lower", 0], 0.015, SKIN)], count=4, touch=True, grip=1.2, rotor=0.001),
                {"name": "tail", "parent": "body", "count": 5, "chain": True, "joint": "hinge", "axis": "z", "at": ["-length/2 - 20 if i < 2 else -50", "40 if i < 2 else 0", 0], "spring": 0.15, "damping": 0.004, "low": -60, "high": 60,
                 "parts": [_rod("22 - 2*i", 50, [-25, 0, 0], 0.012, WARM, turn=[0, 0, 90])]},
            ], "ties": [], "test": {"inputs": {}, "duration": 2}}


def cat_motion() -> dict[str, Any]:
    f = lambda name, text, count=4: {"name": name, "shape": "formula", "formula": text, "unit": "deg", **({"count": count} if count > 1 else {})}      # noqa: E731
    phase = "2*pi*(steps*max(t - 1, 0) + (0 if (i - 1)*(4 - i) == 0 else 0.5))"         # a trot: the legs across move together
    go, swing = "clamp(go, -1, 1) * clamp((t - 1)/1.5, 0, 1)", f"max(0, -sin({phase}))"
    lift = f"lift * min(1, 3*abs({go})) * {swing}"
    steer = "clamp(steer*(heading - 60*clamp(turn, -1, 1)), -0.2, 0.2) * (-1)^(i + 1) * (1 if go >= 0 else -1)"
    return {"kind": "environment", "name": "Cat gait", "description": "A trot: the two legs across from each other swing together. go: 0 stands, 1 trots, -0.5 goes back; turn: the heading, 1 is 60 degrees to the left.",
            "values": _v(("steps", 3.5, "Hz"), ("stride", 12, "deg"), ("lift", 45, "deg"), ("crouch", 30, "deg"), ("lean", -6, "deg"), ("steer", 0.06, "1/deg")),
            "inputs": [{"name": "go", "unit": ""}, {"name": "turn", "unit": ""}, {"name": "heading", "unit": "deg"}, {"name": "roll", "unit": "deg"}],
            "signals": [f("side", "-0.5*clamp(roll, -20, 20)"), f("hip", f"crouch + lean + {go} * stride * (1 + {steer}) * cos({phase}) + 0.5 * {lift}"),
                        f("knee", f"-2*crouch - {lift}"), f("head", "8 + 6*sin(2*pi*0.4*t)", 1)], "test": {"inputs": {"go": 1}, "duration": 4}}


def cat() -> dict[str, Any]:
    small = power_unit()
    small["values"][0]["value"] = 3
    return {"kind": "system", "name": "Robot cat", "description": "A cat robot with 13 driven joints that trots at the push of a slider and holds the heading it is given.", "values": _v(("mass", 3.5, "kg"), ("steps", 3.5, "Hz")),
            "members": [{"name": "go", "part": "slider", "set": {"minimum": -0.5, "maximum": 1, "value": 1}}, {"name": "turn", "part": "slider", "set": {"minimum": -1, "maximum": 1, "value": 0}},
                        {"name": "gait", "doc": cat_motion(), "set": {"steps": "steps"}}, {"name": "body", "doc": cat_body(), "set": {"body_mass": "mass"}}, {"name": "power", "doc": small}, {"name": "scope", "part": "oscilloscope"}],
            "wires": [{"a": "go.value", "b": "gait.go"}, {"a": "turn.value", "b": "gait.turn"}, {"a": "body.body_yaw", "b": "gait.heading"}, {"a": "body.body_roll", "b": "gait.roll"}, {"a": "gait.*", "b": "body.*_target"}, {"a": "body.power", "b": "power.power"},
                      {"a": "body.body_x", "b": "scope.A"}, {"a": "body.body_y", "b": "scope.B"}, {"a": "body.hip_1_angle", "b": "scope.C"}, {"a": "body.knee_1_touch", "b": "scope.D"}], "pins": []}


# -- a cat of hobby servos, with its cables ------------------------------------------------------------------------------------
MG996R = {"size": [40.7, 42.9, 19.7], "mass": 0.055, "torque": 1.08, "speed": 7.48}          # at 6 V: 11 kgf*cm, 0.14 s for 60 degrees
MG90S = {"size": [22.8, 28.5, 12.2], "mass": 0.0134, "torque": 0.216, "speed": 10.5}         # at 6 V: 2.2 kgf*cm, 0.10 s


def _rc(name: str, parent: str, axis: str, at: list[Any], servo: dict[str, Any], low: float, high: float, parts: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    """A joint on the horn of a hobby servo: the faster it turns, the less it gives, down to nothing at its no-load speed."""
    return {"name": name, "parent": parent, "joint": "hinge", "axis": axis, "at": at, "low": low, "high": high, "drive": "position", "strength": servo["torque"],
            "damping": round(servo["torque"] / servo["speed"], 4), "rotor": 0.0004, "load": True, "parts": parts, **more}


def _case(servo: dict[str, Any], at: list[Any], turn: list[Any]) -> dict[str, Any]:
    return _box(list(servo["size"]), at, servo["mass"], BLUE, turn=turn)


def servo_cat_body() -> dict[str, Any]:
    fore, out = "(1 if i <= 2 else -1)", "(-1)^i"            # 1 front left, 2 front right, 3 hind left, 4 hind right; out: away from the middle
    place = lambda link, at, way, length="": {"link": link, "at": at, "way": way, **({"length": length} if length else {})}      # noqa: E731
    # from the servo driver in the middle of the body to the shoulder, where every cable of a leg is tied down
    board = lambda row: place("body", [f"{fore}*20", 30, f"{out}*{row}"], [fore, 0, 0])                                         # noqa: E731
    shoulder = place("body", [f"{fore}*(length/2 + 6)", 26, f"{out}*(width/2 - 36)"], [0, -0.5, f"0.866*{out}"], "side_free")               # noqa: E731
    # from in front of the hip to behind it: that way the cable is bent least (18 mm), straight down it would be 7 mm
    on_side = place("side", [f"6*{fore}", 4, f"{out}*20"], [0, 0.5, f"0.866*{out}"])
    over_hip, under_hip = place("side", [14, 24, f"{out}*36"], [0, -1, 0], "hip_free"), place("hip", [-14, -48, 0], [0.5, -0.866, 0])
    sensor = [_box([20, 20, 45], [62, 10, 0], 0.009, DARK)]
    return {"kind": "mechanism", "name": "Servo cat body", "description": "A cat of 1.4 kg on twelve MG996R servos and one MG90S, with every cable that runs over its joints: servo leads and foot switches.",
            "values": _v(("length", 220, "mm"), ("width", 90, "mm"), ("upper", 85, "mm"), ("lower", 90, "mm"), ("steps", 2, "Hz"), ("side_free", 66, "mm"), ("hip_free", 84, "mm"), ("knee_free", 80, "mm"), ("head_free", 82, "mm"), ("ageing", 1, "")),
            "wear": "ageing",
            "links": [
                {"name": "body", "joint": "free", "at": [0, "0.914*upper + 0.809*lower + 11", 0], "speed": True, "parts": [
                    _box(["length + 30", 6, "width - 10"], [0, -18, 0], 0.16, SKIN), _box([105, 26, 34], [0, 0, 0], 0.19, DARK), _box([62.5, 4, 25.4], [0, 22, 0], 0.012, "#1c6b3a"),
                    *(_case(MG996R, [x, 0, z], [0, 0, 90]) for x in ("length/2 - 40", "40 - length/2") for z in ("width/2 - 16", "16 - width/2")), _case(MG90S, ["length/2 + 4", 32, 0], [90, 0, 0])]},
                _rc("head", "body", "z", ["length/2 + 14", 40, 0], MG90S, -35, 45, [_ball(58, [32, 20, 0], 0.05, WARM), *sensor, _box([8, 22, 14], [28, 55, -17], 0, WARM), _box([8, 22, 14], [28, 55, 17], 0, WARM)], rotor=0.0001, work_low=2, work_high=14, pace=24),
                _rc("side", "body", "x", [f"length/2 * {fore}", 0, f"width/2 * {out}"], MG996R, -25, 25, [_box([26, 34, 5], [0, -6, 0], 0.02, SKIN), _case(MG996R, [f"-22*{fore}", 6, f"{out}*16"], [90, 0, 0])], count=4, work_low=-7, work_high=7, pace="60*steps"),
                _rc("hip", "side", "z", [0, 0, f"{out}*40"], MG996R, -60, 75, [_box([24, "upper - 10", 5], [0, "-upper/2", 0], 0.022, WARM), _case(MG996R, [0, "26 - upper", f"-{out}*14"], [90, 0, 0])], count=4, start=24, work_low=13, work_high=42, pace="60*steps"),
                _rc("knee", "hip", "z", [0, "-upper", 0], MG996R, -115, 5, [_ball(24, [0, 0, 0], 0.006), _rod(14, "lower - 12", [0, "-lower/2", 0], 0.018, DARK), _ball(22, [0, "-lower", 0], 0.008, SKIN)], count=4, touch=True, grip=1.2, start=-60, work_low=-95, work_high=-59, pace="60*steps"),
            ],
            "leads": [
                {"name": "side_lead", "count": 4, "wire": "servo-26", "cores": 3, "feeds": "side", "end": "MG996R servo", "path": [board(6), place("body", [f"{fore}*(length/2 - 60)", 4, f"{out}*(width/2 - 16)"], [0, -1, 0])]},
                {"name": "hip_lead", "count": 4, "wire": "servo-26", "cores": 3, "feeds": "hip", "end": "MG996R servo", "path": [board(8), shoulder, on_side]},
                {"name": "knee_lead", "count": 4, "wire": "servo-26", "cores": 3, "feeds": "knee", "end": "MG996R servo", "path": [board(10), shoulder, on_side, over_hip,
                                                                                                    under_hip, place("hip", [0, "34 - upper", 0], [0, -1, 0])]},
                {"name": "foot_lead", "count": 4, "wire": "servo-26", "cores": 2, "end": "Foot switch", "path": [board(12), shoulder, on_side, over_hip,
                                                                                         under_hip, place("hip", [14, "24 - upper", 0], [0, -1, 0], "knee_free"), place("knee", [0, -48, 0], [0, -1, 0]), place("knee", [0, "8 - lower", 0], [0, -1, 0])]},
                {"name": "head_lead", "wire": "servo-26", "cores": 3, "feeds": "head", "end": "MG90S servo", "path": [place("body", [25, 30, -6], [1, 0, 0]), place("body", ["length/2 - 12", 32, 0], [1, 0, 0])]},
                {"name": "eye_lead", "wire": "servo-26", "cores": 4, "end": "Ultrasonic sensor HC-SR04", "path": [place("body", [25, 30, 0], [1, 0, 0]), place("body", ["length/2 - 32", 52, 16], [0.866, -0.5, 0], "head_free"), place("head", [30, 8, 16], [0.866, 0.5, 0])]},
            ], "ties": [], "test": {"inputs": {**{f"hip_{k}_target": 24 for k in range(1, 5)}, **{f"knee_{k}_target": -60 for k in range(1, 5)}}, "duration": 2}}


def servo_cat() -> dict[str, Any]:
    supply, gait = power_unit(), cat_motion()
    supply["values"][0]["value"] = 2                         # two lithium cells
    next(m for m in supply["members"] if m["name"] == "draw")["set"]["computer"] = 3
    given = {"steps": 2, "stride": 9, "lift": 32, "steer": 0.02}
    for row in gait["values"]:
        row["value"] = given.get(row["name"], row["value"])
    return {"kind": "system", "name": "Servo cat with cables", "description": "A cat of thirteen hobby servos that trots, with the cables over its joints. They age while it walks. Make hip_free 5 mm shorter and ageing 5000: the leads over the hips crack within seconds and the legs go limp.",
            "values": _v(("steps", 2, "Hz"), ("hip_free", 84, "mm"), ("knee_free", 80, "mm"), ("ageing", 1, "")),
            "members": [{"name": "go", "part": "slider", "set": {"minimum": -0.5, "maximum": 1, "value": 1}}, {"name": "turn", "part": "slider", "set": {"minimum": -1, "maximum": 1, "value": 0}},
                        {"name": "gait", "doc": gait, "set": {"steps": "steps"}}, {"name": "body", "doc": servo_cat_body(), "set": {"steps": "steps", "hip_free": "hip_free", "knee_free": "knee_free", "ageing": "ageing"}}, {"name": "power", "doc": supply},
                        {"name": "motion", "part": "oscilloscope"}, {"name": "cables", "part": "oscilloscope"}],
            "wires": [{"a": "go.value", "b": "gait.go"}, {"a": "turn.value", "b": "gait.turn"}, {"a": "body.body_yaw", "b": "gait.heading"}, {"a": "body.body_roll", "b": "gait.roll"}, {"a": "gait.*", "b": "body.*_target"}, {"a": "body.power", "b": "power.power"},
                      {"a": "body.body_x", "b": "motion.A"}, {"a": "body.body_y", "b": "motion.B"}, {"a": "body.hip_1_angle", "b": "motion.C"}, {"a": "body.knee_1_angle", "b": "motion.D"},
                      {"a": "body.foot_lead_1_left", "b": "cables.A"}, {"a": "body.knee_lead_1_left", "b": "cables.B"}, {"a": "body.hip_lead_1_left", "b": "cables.C"}, {"a": "body.eye_lead_left", "b": "cables.D"}], "pins": []}


# -- a CT as a digital twin ---------------------------------------------------------------------------------------------------
def ct_mechanics() -> dict[str, Any]:
    ring = lambda r, turn="0": [f"0", f"{r}*cos(2*pi*({turn}))", f"{r}*sin(2*pi*({turn}))"]                 # noqa: E731,F541
    return {"kind": "mechanism", "name": "CT mechanics", "description": "A gantry that tilts, its ring with tube and detector on a slip ring, and a table that goes up and in. The patient lies along x.",
            "values": _v(("bore", 780, "mm"), ("source", 600, "mm"), ("modules", 24, ""), ("tube_mass", 80, "kg"), ("patient", 90, "kg"), ("centre", 1050, "mm")), "floor": True,
            "links": [
                {"name": "stand", "touches": "nothing", "parts": [_box([500, 120, 2000], [0, 60, 0], 600, DARK), _box([240, "centre - 60", 200], [0, "centre/2 + 30", -900], 100, SKIN), _box([240, "centre - 60", 200], [0, "centre/2 + 30", 900], 100, SKIN)]},
                {"name": "tilt", "touches": "nothing", "parent": "stand", "joint": "hinge", "axis": "z", "at": [0, "centre", 0], "low": -30, "high": 30, "drive": "position", "strength": 6000, "damp": 9000, "load": True, "parts": [_box([200, 120, 1500], [0, -760, 0], 150, DARK), _box([200, 120, 1500], [0, 760, 0], 150, DARK)]},
                {"name": "ring", "touches": "nothing", "parent": "tilt", "joint": "hinge", "axis": "x", "drive": "speed", "strength": 900, "damp": 700, "damping": 0.6, "friction": 6, "speed": True, "load": True,
                 "parts": [_box([260, 260, 340], [0, "source", 0], "tube_mass", BLUE), _box([200, 200, 300], [0, 0, "source + 60"], 60, BONE), _box([200, 200, 300], [0, 0, "-source - 60"], 60, BONE), _box([60, 60, 60], [0, "-source - 60", 0], "tube_mass - 60", DARK)]},
                {"name": "module", "touches": "nothing", "parent": "ring", "count": "modules", "at": [0, "-(source + 20)*cos((i - (n+1)/2)/n*pi/2.6)", "(source + 20)*sin((i - (n+1)/2)/n*pi/2.6)"], "turn": ["-(i - (n+1)/2)/n*180/2.6", 0, 0], "parts": [_box([160, 60, 28], [0, 0, 0], 2.5, WARM)]},
                {"name": "shell", "touches": "nothing", "parent": "tilt", "count": 20, "at": [0, "(bore/2 + 30)*cos(2*pi*i/n)", "(bore/2 + 30)*sin(2*pi*i/n)"], "turn": ["360*i/n", 0, 0], "parts": [_box([300, 20, "(bore + 60)*pi/n"], [0, 0, 0], 2, SKIN)]},
                {"name": "lift", "touches": "nothing", "joint": "slide", "axis": "y", "at": [-1500, 500, 0], "low": 0, "high": 450, "drive": "position", "strength": 9000, "load": True, "parts": [_box([900, 160, 420], [0, 0, 0], 120, DARK)]},
                {"name": "table", "touches": "nothing", "parent": "lift", "joint": "slide", "axis": "x", "at": [0, 130, 0], "low": 0, "high": 1700, "drive": "position", "strength": 1500, "friction": 20, "load": True,
                 "parts": [_box([2200, 50, 420], [-200, 0, 0], 45, SKIN), _box([1500, 180, 340], [-100, 115, 0], "patient", "#d9b08c"), _ball(190, [760, 120, 0], 0, "#d9b08c")]},
            ], "ties": [], "test": {"inputs": {"ring_speed_target": 360, "lift_target": 300, "table_target": 800}, "duration": 6}}


def ct_protocol() -> dict[str, Any]:
    return {"kind": "environment", "name": "Scan protocol", "description": "Table up and in, the ring to speed, then a helical scan with X-rays on.",
            "values": _v(("rotation", 0.5, "s"), ("pitch", 1, ""), ("collimation", 40, "mm"), ("kilovolt", 120, "kV"), ("milliamp", 250, "mA"), ("begin", 8, "s"), ("scan", 6, "s"), ("height", 340, "mm"), ("start_at", 700, "mm"), ("slant", 0, "deg")), "inputs": [],
            "signals": [{"name": "lift", "shape": "move", "start": 0, "end": "height", "at": 0.2, "fastest": 150, "acceleration": 200, "unit": "mm"},
                        {"name": "table", "shape": "formula", "formula": "start_at*(3*clamp((t - 2.5)/5, 0, 1)^2 - 2*clamp((t - 2.5)/5, 0, 1)^3) + pitch*collimation/rotation*clamp(t - begin, 0, scan)", "unit": "mm"},
                        {"name": "tilt", "shape": "formula", "formula": "slant*clamp(t/3, 0, 1)", "unit": "deg"},
                        {"name": "ring_speed", "shape": "formula", "formula": "360/rotation*clamp((t - 1)/6, 0, 1)*clamp((begin + scan + 5 - t)/4, 0, 1)", "unit": "deg/s"},
                        {"name": "beam", "shape": "formula", "formula": "1 if begin <= t <= begin + scan else 0"}, {"name": "tube_power", "shape": "formula", "formula": "kilovolt*milliamp if begin <= t <= begin + scan else 0", "unit": "W"}],
            "test": {"inputs": {}, "duration": 20}}


def ct_tube() -> dict[str, Any]:
    return {"kind": "thermal", "name": "X-ray tube", "description": "The anode gives its heat off by radiation to the housing; oil carries it to the cooler.", "ambient": 24,
            "values": _v(("anode", 350, "J/K"), ("glow_area", 0.06, "m^2"), ("emissivity", 0.8, ""), ("oil", 0.2, "kg/s")),
            "bodies": [{"name": "anode", "capacity": "anode", "heat": True, "output": True, "alarm": 1300}, {"name": "housing", "capacity": 12000, "output": True, "alarm": 75}, {"name": "cooler", "capacity": 6000, "output": True}],
            "paths": [{"a": "anode", "b": "housing", "kind": "radiation", "area": "glow_area", "emissivity": "emissivity"}, {"a": "anode", "b": "housing", "resistance": 5},
                      {"a": "housing", "b": "cooler", "kind": "flow", "rate": "oil", "specific": 1900, "pin": "pump"}, {"a": "cooler", "b": "housing", "kind": "flow", "rate": "oil", "specific": 1900, "pin": "pump"},
                      {"a": "cooler", "b": "surroundings", "kind": "convection", "area": 4, "film": 45}], "test": {"inputs": {"anode_heat": 30000, "pump": 1}, "duration": 30}}


def ct() -> dict[str, Any]:
    tube = {"kind": "system", "name": "X-ray source", "description": "The tube, and beside it the one that stands for the measurements.", "values": _v(("worn", 0.6, "")),
            "members": [{"name": "model", "doc": ct_tube()}, {"name": "real", "doc": {**ct_tube(), "name": "X-ray tube, as measured"}, "set": {"emissivity": "0.8*worn"}}, {"name": "twin", "part": "twin_monitor", "set": {"tolerance": 10, "window": 2}}],
            "wires": [{"a": "real.anode_temp", "b": "twin.measured"}, {"a": "model.anode_temp", "b": "twin.model"}],
            "pins": [{"name": "power", "to": "model.anode_heat"}, {"name": "real_power", "to": "real.anode_heat"}, {"name": "pump", "to": "model.pump"}, {"name": "real_pump", "to": "real.pump"}, {"name": "anode", "to": "model.anode_temp"},
                     {"name": "match", "to": "twin.match"}, {"name": "alarm", "to": "twin.alarm"}, {"name": "drift", "to": "twin.offset"}]}
    return {"kind": "system", "name": "CT scanner twin", "description": "A CT as a digital twin: gantry, table, scan protocol and the heat of the X-ray tube, with a second tube that stands for the measured one until a CSV replay takes its place.",
            "values": _v(("rotation", 0.5, "s"), ("milliamp", 250, "mA"), ("patient", 90, "kg")),
            "members": [{"name": "protocol", "doc": ct_protocol(), "set": {"rotation": "rotation", "milliamp": "milliamp"}}, {"name": "gantry", "doc": ct_mechanics(), "set": {"patient": "patient"}}, {"name": "source", "doc": tube},
                        {"name": "pump", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 1}}, {"name": "motion", "part": "oscilloscope"}, {"name": "twin", "part": "oscilloscope"}],
            "wires": [{"a": "protocol.*", "b": "gantry.*_target"}, {"a": "protocol.tube_power", "b": "source.power"}, {"a": "protocol.tube_power", "b": "source.real_power"}, {"a": "pump.value", "b": "source.pump"}, {"a": "pump.value", "b": "source.real_pump"},
                      {"a": "gantry.ring_speed", "b": "motion.A"}, {"a": "gantry.table_position", "b": "motion.B"}, {"a": "gantry.lift_position", "b": "motion.C"}, {"a": "protocol.beam", "b": "motion.D"},
                      {"a": "source.anode", "b": "twin.A"}, {"a": "source.drift", "b": "twin.B"}, {"a": "source.match", "b": "twin.C"}, {"a": "source.alarm", "b": "twin.D"}], "pins": []}


# -- a robot arm whose joints are driven by firmware ----------------------------------------------------------------------------
JOINT_PINS = ("command", "angle", "speed", "torque", "temperature", "current", "power", "fault")


def _joint(name: str, text: str, controller: list[dict[str, Any]], wires: list[tuple[str, str]], pins: dict[str, str], values: list[dict[str, Any]]) -> dict[str, Any]:
    """Motor, gear and winding of a joint; what controls it is a processor or a model, behind the same pins."""
    gear = {"kind": "environment", "name": "Joint gear", "description": "20 turns of the motor for one of the joint.", "values": _v(("ratio", 20, ""), ("efficiency", 0.9, "")),
            "inputs": [{"name": "speed", "unit": "deg/s"}, {"name": "torque", "unit": "N*m"}],
            "signals": [{"name": "motor_speed", "shape": "formula", "formula": "ratio*speed*pi/180", "unit": "rad/s"}, {"name": "joint_torque", "shape": "formula", "formula": "ratio*efficiency*torque", "unit": "N*m"}],
            "test": {"inputs": {"speed": 90, "torque": 0.5}, "duration": 1}}
    around = {"kind": "environment", "name": "Joint supply", "description": "The voltage the bridge switches and the air round the motor.", "values": _v(("supply", 24, "V"), ("ambient", 25, "degC")), "inputs": [],
              "signals": [{"name": "volts", "shape": "formula", "formula": "supply", "unit": "V"}, {"name": "air", "shape": "formula", "formula": "ambient", "unit": "degC"}], "test": {"inputs": {}, "duration": 1}}
    return {"kind": "system", "name": name, "description": text, "step": 0.001, "values": values,
            "members": [*controller, {"name": "around", "doc": around, "set": {"supply": "supply", "ambient": "ambient"}}, {"name": "motor", "part": "dc_motor_rl", "set": {"resistance": "resistance"}}, {"name": "gear", "doc": gear}, {"name": "winding", "part": "thermal_rc", "set": {"resistance_20c": "resistance"}}],
            "wires": [{"a": a, "b": b} for a, b in (*wires, ("around.volts", "motor.supply"), ("around.air", "winding.ambient"), ("gear.motor_speed", "motor.speed"), ("motor.torque", "gear.torque"), ("motor.current", "winding.current"))],
            "pins": [{"name": n, "to": {"speed": "gear.speed", "torque": "gear.joint_torque", "temperature": "winding.temperature", "current": "motor.current", "power": "motor.power", **pins}[n]} for n in JOINT_PINS]}


GAINS = _v(("kp", 9, "1/rad"), ("ki", 1, "1/(rad*s)"), ("kd", 0.16, "s/rad"), ("resistance", 2, "Ohm"), ("supply", 24, "V"), ("ambient", 25, "degC"))


def joint_firmware() -> dict[str, Any]:
    line = {"kind": "environment", "name": "Command line", "description": "The angle as the voltage that the controller reads: 0 to 3.3 V for -86 to 86 degrees.", "values": [], "inputs": [{"name": "command", "unit": "deg"}],
            "signals": [{"name": "volts", "shape": "formula", "formula": "clamp(1.65 + 1.1*command*pi/180, 0, 3.3)", "unit": "V"}], "test": {"inputs": {"command": 30}, "duration": 1}}
    return _joint("Joint with firmware", "A robot joint whose controller is a real program: an STM32L476 in Renode reads the command and the encoder and drives the H-bridge of the motor.",
                  [{"name": "line", "doc": line}, {"name": "mcu", "part": "emulation_arm_joint_l476", "set": {"kp": "kp", "ki": "ki", "kd": "kd"}}, {"name": "bridge", "part": "h_bridge"}],
                  [("line.volts", "mcu.command"), ("mcu.in1", "bridge.in1"), ("mcu.in2", "bridge.in2"), ("bridge.duty", "motor.duty"), ("winding.temperature", "mcu.temperature")],
                  {"command": "line.command", "angle": "mcu.encoder", "fault": "mcu.fault"}, copy.deepcopy(GAINS))


def joint_model() -> dict[str, Any]:
    control = {"kind": "environment", "name": "Joint controller, as a model", "description": "What the firmware of the joint does, as a formula: position and speed, less power when hot. Without the integral.",
               "values": _v(("kp", 9, "1/rad"), ("kd", 0.16, "s/rad")), "inputs": [{"name": n, "unit": u} for n, u in (("command", "deg"), ("angle", "deg"), ("speed", "deg/s"), ("temperature", "degC"))],
               "signals": [{"name": "duty", "shape": "formula", "formula": "clamp((kp*(clamp(command, -86, 86) - angle) - kd*speed)*pi/180, -1, 1)*clamp((110 - temperature)/40, 0, 1)"},
                           {"name": "fault", "shape": "formula", "formula": "2 if temperature >= 110 else 0"}], "test": {"inputs": {"command": 30, "temperature": 25}, "duration": 1}}
    both = _joint("Joint as a model", "The same joint with the same pins, its controller as a formula: fast, for the joints whose program is not what you look at.",
                  [{"name": "control", "doc": control, "set": {"kp": "kp", "kd": "kd"}}], [("control.duty", "motor.duty"), ("winding.temperature", "control.temperature")],
                  {"command": "control.command", "angle": "control.angle", "fault": "control.fault"}, [v for v in copy.deepcopy(GAINS) if v["name"] != "ki"])
    both["wires"].append({"a": "gear.seen", "b": "control.speed"})
    gear = next(m for m in both["members"] if m["name"] == "gear")["doc"]
    gear["signals"].append({"name": "seen", "shape": "formula", "formula": "speed", "unit": "deg/s"})
    return both


def firmware_arm() -> dict[str, Any]:
    drive = lambda name, parent, axis, at, parts: {"name": name, "parent": parent, "joint": "hinge", "axis": axis, "at": at, "low": -86, "high": 86, "drive": "torque", "strength": 25, "rotor": 0.03, "damping": 0.05, "speed": True, "parts": parts}      # noqa: E731
    body = {"kind": "mechanism", "name": "Arm with three motors", "description": "Three joints that are turned by torques. At 0 degrees it stands upright.", "values": _v(("reach", 250, "mm"), ("payload", 0.5, "kg")),
            "links": [{"name": "post", "parts": [_rod(160, 200, [0, 100, 0], 5, DARK)]}, drive("turn", "post", "y", [0, 200, 0], [_rod(120, 60, [0, 30, 0], 1.2)]),
                      drive("upper", "turn", "z", [0, 80, 0], [_ball(80, [0, 0, 0], 0.4), _box([50, "reach", 50], [0, "reach/2", 0], 0.8, BLUE)]),
                      drive("fore", "upper", "z", [0, "reach", 0], [_ball(65, [0, 0, 0], 0.3), _box([40, "reach", 40], [0, "reach/2", 0], 0.5, BLUE), _ball(60, [0, "reach", 0], "payload", WARM)])],
            "ties": [], "test": {"inputs": {"upper_torque": 2}, "duration": 1}}
    f = lambda name, text: {"name": name, "shape": "formula", "formula": text, "unit": "deg"}      # noqa: E731
    motion = {"kind": "environment", "name": "Arm motion", "description": "Bends down and up again every period while it turns.", "values": _v(("period", 4, "s"), ("bend", 50, "deg")),
              "signals": [f("turn", "40*sin(2*pi*t/(2*period))"), f("upper", "-bend/2*(1 - cos(2*pi*max(t - 0.2, 0)/period))"), f("fore", "-0.6*bend*(1 - cos(2*pi*max(t - 0.2, 0)/period))")], "test": {"inputs": {}, "duration": 8}}
    joints = (("base", "turn"), ("shoulder", "upper"), ("elbow", "fore"))
    return {"kind": "system", "name": "Robot arm with firmware", "description": "An arm of three joints. Shoulder and elbow each have an STM32 in Renode that runs the joint's program; the base is a model with the same pins. "
            "A second of it takes about ten: an emulated processor is slower than a real one.", "values": _v(("payload", 0.5, "kg"), ("period", 4, "s")),
            "members": [{"name": "motion", "doc": motion, "set": {"period": "period"}}, {"name": "base", "doc": joint_model()}, {"name": "shoulder", "doc": joint_firmware()}, {"name": "elbow", "doc": joint_firmware()},
                        {"name": "arm", "doc": body, "set": {"payload": "payload"}}, {"name": "scope", "part": "oscilloscope"}],
            "wires": [w for joint, link in joints for w in ({"a": f"motion.{link}", "b": f"{joint}.command"}, {"a": f"arm.{link}_angle", "b": f"{joint}.angle"}, {"a": f"arm.{link}_speed", "b": f"{joint}.speed"}, {"a": f"{joint}.torque", "b": f"arm.{link}_torque"})]
            + [{"a": "motion.upper", "b": "scope.A"}, {"a": "arm.upper_angle", "b": "scope.B"}, {"a": "shoulder.current", "b": "scope.C"}, {"a": "elbow.current", "b": "scope.D"}], "pins": []}


def serial_boards() -> dict[str, Any]:
    return {"kind": "system", "name": "Boards on a serial line", "description": "Two emulated STM32F405, USART1 of each on one line. The same program runs on both: it sends five bytes and tells on its console what the other board sent.",
            "step": 0.005, "values": [], "members": [{"name": "left", "part": "emulation_serial_link_f405"}, {"name": "right", "part": "emulation_serial_link_f405"},
                                                    {"name": "left_hears", "part": "serial_monitor"}, {"name": "right_hears", "part": "serial_monitor"}],
            "wires": [{"a": "left.usart1", "b": "right.usart1"}, {"a": "left.uart:console", "b": "left_hears.A"}, {"a": "right.uart:console", "b": "right_hears.A"}], "pins": []}


def starts() -> dict[str, list[dict[str, Any]]]:
    """What the editors offer to begin with: {kind: [{name, text, doc}]}."""
    def card(doc: dict[str, Any]) -> dict[str, Any]:
        doc = copy.deepcopy(doc)
        return {"name": doc["name"], "text": doc["description"], "doc": doc}
    arm = {"kind": "mechanism", "name": "Robot arm", "description": "Three driven joints on a post.", "values": _v(("reach", 400, "mm"), ("payload", 1, "kg")),
           "links": [{"name": "post", "parts": [_rod(120, 300, [0, 150, 0], 5, DARK)]}, _servo("turn", "post", "y", [0, 300, 0], 60, -170, 170, [_rod(110, 60, [0, 30, 0], 1.5)]),
                     _servo("upper", "turn", "z", [0, 60, 0], 80, -10, 160, [_box(["reach", 60, 60], ["reach/2", 0, 0], 2, BLUE)]), _servo("fore", "upper", "z", ["reach", 0, 0], 40, -150, 150, [_box(["reach", 45, 45], ["reach/2", 0, 0], 1.2, SKIN), _ball(70, ["reach + 20", 0, 0], "payload", WARM)], track=True)],
           "ties": [], "test": {"inputs": {"turn_target": 60, "upper_target": 70, "fore_target": -60}, "duration": 3}}
    blank = {"kind": "mechanism", "name": "My mechanism", "description": "", "values": [], "links": [{"name": "base", "parts": [_box([200, 40, 200], [0, 20, 0], 2, DARK)]},
             {"name": "arm", "parent": "base", "joint": "hinge", "axis": "z", "at": [0, 60, 0], "drive": "position", "strength": 5, "parts": [_box([200, 20, 30], [100, 0, 0], 0.3, BLUE)]}], "ties": [], "test": {"inputs": {"arm_target": 40}, "duration": 2}}
    empty = {"kind": "system", "name": "My system", "description": "", "values": [], "members": [], "wires": [], "pins": []}
    texts = {"My mechanism": "A base with one driven arm, to build on", "My system": "Empty: put parts of the library in it and wire them"}
    out = {"mechanism": [blank, arm, humanoid_body(), cat_body(), servo_cat_body(), ct_mechanics()], "system": [empty, humanoid(), cat(), servo_cat(), ct(), firmware_arm(), joint_firmware(), joint_model(), serial_boards(), power_unit()]}
    return {kind: [{**card(d), "text": texts.get(d["name"], d["description"])} for d in docs] for kind, docs in out.items()}
