"""Mechanisms with gears, ropes, cylinders and springs, to begin with in the mechanism editor: what couplings.py can do, each with the
forces and torques at its joints. Sizes of the workshop kind, not of a certain machine; the rated values are examples.
"""
from __future__ import annotations

import copy
from typing import Any

DARK, STEEL, BLUE, BRONZE, YELLOW, RED = "#3b4048", "#a9b0ba", "#2f6fb5", "#b98a4a", "#e0a52a", "#c0392b"


def _gear(teeth: int, module: float, wide: float, at: list[float], mass: float, color: str = STEEL, axis: str = "z", **more: Any) -> dict[str, Any]:
    return {"shape": "gear", "teeth": teeth, "module": module, "wide": wide, "at": at, "mass": mass, "color": color, "turn": {"x": [0, 0, 90], "y": [0, 0, 0], "z": [90, 0, 0]}[axis], **more}


def _along(axis: str, across: float, long: float, at: list[float], mass: float, color: str = STEEL) -> dict[str, Any]:
    return {"shape": "cylinder", "size": [across, long], "at": at, "mass": mass, "color": color, "turn": {"x": [0, 0, 90], "y": [0, 0, 0], "z": [90, 0, 0]}[axis]}


def _link(name: str, parent: str, joint: str, axis: str, at: list[float], parts: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    return {"name": name, "parent": parent, "joint": joint, "axis": axis, "at": at, "touches": "nothing", "drive": "none", "parts": parts, **more}


def crane() -> dict[str, Any]:
    """Two stages of gears between motor and drum (13.33 : 1), a rope over the jib with a load that swings, and a pinion that turns it all."""
    from .machinetools import _box, _v
    links = [
        {"name": "tower", "touches": "nothing", "parts": [_box([500, 40, 500], [0, 20, 0], 120, DARK), _box([160, 1100, 160], [0, 590, 0], 60, YELLOW), _gear(90, 4, 30, [0, 1155, 0], 12, STEEL, "y")]},
        _link("slew", "tower", "hinge", "y", [0, 1180, 0], [_box([700, 30, 220], [-200, 15, 0], 30, DARK), _box([1650, 60, 60], [775, 90, 0], 25, YELLOW), _along("z", 60, 40, [1500, 140, 0], 1, DARK),
                                                           _box([160, 160, 220], [-620, 60, 0], 150, DARK), *(_box([420, 130, 8], [-360, 95, z], 4, BLUE) for z in (-48, 122))],
              forces=True, rated_force=9000, rated_torque=8000, damping=5),
        _link("slew_pinion", "slew", "hinge", "y", [0, -25, 210], [_gear(15, 4, 34, [0, 0, 0], 0.7, BRONZE, "y"), _along("y", 24, 90, [0, 55, 0], 0.3)], drive="speed", strength=60, load=True),
        _link("motor", "slew", "hinge", "z", [-450, 80, 0], [_gear(18, 2, 24, [0, 0, 60], 0.2, BRONZE), _along("z", 100, 130, [0, 0, -20], 6, BLUE)], drive="speed", strength=25, rotor=0.02, load=True, speed=True),
        _link("shaft", "slew", "hinge", "z", [-360, 80, 0], [_gear(72, 2, 20, [0, 0, 60], 2.2), _gear(18, 3, 30, [0, 0, 92], 0.5, BRONZE), _along("z", 22, 160, [0, 0, 40], 0.4)], forces=True, rated_force=2500),
        _link("drum", "slew", "hinge", "z", [-243, 80, 0], [_gear(60, 3, 26, [0, 0, 92], 4.5), _along("z", 112, 80, [0, 0, 0], 5, RED), *(_along("z", 150, 6, [0, 0, z], 0.6, DARK) for z in (-42, 42))],
              forces=True, rated_force=6000, rated_torque=200),
        {"name": "load", "joint": "free", "at": [1500, 520, 0], "touches": "floor", "parts": [{"shape": "box", "size": [260, 260, 260], "at": [0, -150, 0], "mass": "load", "color": BRONZE}, {"shape": "ball", "size": [40], "at": [0, 0, 0], "mass": 1, "color": DARK}]}]
    ties = [{"kind": "mesh", "name": "first", "a": "motor", "b": "shaft", "rated": 700}, {"kind": "mesh", "name": "second", "a": "shaft", "b": "drum", "rated": 2200},
            {"kind": "mesh", "name": "ring", "a": "slew_pinion", "b": "tower", "rated": 2500, "play": 0.2},
            {"kind": "rope", "name": "hoist", "a": "drum", "b": "load", "at": [0, 60, 0], "at_b": [0, 0, 0], "drum": 120, "over": [{"link": "slew", "at": [1500, 140, 0]}], "rated": 3000}]
    return {"kind": "mechanism", "name": "Winch crane", "description": "Gears, a drum and a rope with a swinging load: the force at every tooth and bearing", "values": _v(("load", 150, "kg")), "links": links, "ties": ties,
            "test": {"inputs": {"motor_speed_target": -700, "slew_pinion_speed_target": 90}, "duration": 4}}


def excavator() -> dict[str, Any]:
    """Three hydraulic cylinders that move a boom, a stick and a bucket: closed loops, each pinned at both ends."""
    from .machinetools import _box, _rod, _v

    def cylinder(name: str, carrier: str, foot: list[float], way: str, sign: int, long: float, eye: tuple[str, list[float]], low: float, high: float) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        k = "xy".index(way)
        on = lambda v: [sign * v if q == k else 0 for q in range(3)]             # noqa: E731
        return [_link(f"{name}_barrel", carrier, "hinge", "z", foot, [_along(way, 90, 0.62 * long, on(0.33 * long), 14, DARK), _along("z", 60, 80, [0, 0, 0], 1)], damping=5),
                _link(f"{name}_rod", f"{name}_barrel", "slide", way, on(0), [_along(way, 50, 0.6 * long, on(0.7 * long), 9), _along("z", 60, 80, on(long), 1)], low=low, high=high,
                      drive="position", strength=45000, stiff=3000, damp=400000, rotor=400, load=True, forces=True, rated_force=60000)], {"kind": "pin", "a": f"{name}_rod", "b": eye[0], "at": on(long)}
    boom, boom_pin = cylinder("boom", "base", [420, 180, 0], "y", 1, 520, ("boom", [420, 0, 0]), -90, 190)
    stick, stick_pin = cylinder("stick", "boom", [560, 260, 0], "x", 1, 1040, ("stick", [0, 260, 0]), -150, 200)
    bucket, bucket_pin = cylinder("bucket", "stick", [230, -60, 0], "y", -1, 840, ("bucket", [230, 0, 0]), -120, 150)
    links = [
        {"name": "base", "touches": "nothing", "parts": [_box([1100, 120, 800], [0, 60, 0], 900, DARK), *(_box([200, 640, 40], [0, 440, z], 60, YELLOW) for z in (-110, 110)), _box([160, 120, 220], [420, 150, 0], 40, YELLOW)]},
        _link("boom", "base", "hinge", "z", [0, 700, 0], [_box([1600, 160, 120], [800, 0, 0], 110, YELLOW), _box([90, 260, 60], [560, 150, 0], 10, YELLOW)], forces=True, rated_force=80000, damping=20),
        _link("stick", "boom", "hinge", "z", [1600, 0, 0], [_box([120, 1200, 100], [0, -300, 0], 60, YELLOW)], forces=True, rated_force=60000, damping=20),
        _link("bucket", "stick", "hinge", "z", [0, -900, 0], [_box([300, 60, 380], [130, -20, 0], 20, DARK), _box([40, 300, 380], [-20, -160, 0], 20, DARK), _box([280, 40, 380], [110, -300, 0], 20, DARK), _box([220, 200, 340], [110, -170, 0], "soil", BRONZE)],
              forces=True, rated_force=30000, damping=10), *boom, *stick, *bucket]
    return {"kind": "mechanism", "name": "Excavator arm", "description": "Boom, stick and bucket on hydraulic cylinders: how hard each must push, and what its bolts bear", "values": _v(("soil", 120, "kg")), "links": links,
            "ties": [boom_pin, stick_pin, bucket_pin], "fine": 0.5, "test": {"inputs": {"boom_rod_target": 120, "stick_rod_target": 120, "bucket_rod_target": 100}, "duration": 4}}


def differential() -> dict[str, Any]:
    """A pinion on a crown wheel (4 : 1), and in its cage two planets between the gears of the two half shafts."""
    from .machinetools import _box
    wheel = lambda z: [_along("z", 300, 70, [0, 0, z], 9, DARK), _along("z", 160, 74, [0, 0, z], 4), _box([20, 130, 80], [0, 75, z], 0.4, YELLOW)]         # noqa: E731
    links = [
        {"name": "housing", "touches": "nothing", "parts": [_box([400, 20, 300], [0, 10, 0], 20, DARK), *(_box([40, 230, 16], [0, 125, z], 3, BLUE) for z in (-140, 140)), _box([16, 230, 50], [-190, 125, 0], 3, BLUE)]},
        _link("engine", "housing", "hinge", "x", [-72, 240, 0], [_gear(12, 3, 24, [0, 0, 0], 0.4, BRONZE, "x"), _along("x", 22, 190, [-100, 0, 0], 0.7)], drive="speed", strength=120, rotor=0.05, load=True, speed=True),
        _link("cage", "housing", "hinge", "z", [0, 240, 0], [_gear(48, 3, 18, [0, 0, 18], 2.0, STEEL), *(_box([26, 8, 90], [0, y, 0], 0.4, BLUE) for y in (46, -46)), _along("y", 8, 90, [0, 0, 0], 0.1)],
              forces=True, rated_force=6000, speed=True),
        *(_link(f"planet_{k}", "cage", "hinge", "y", [0, y, 0], [_gear(12, 2.5, 12, [0, 0, 0], 0.1, BRONZE, "y")], damping=0.002) for k, y in ((1, 25), (2, -25))),
        *(_link(name, "housing", "hinge", "z", [0, 240, 0], [_gear(20, 2.5, 12, [0, 0, s * 15], 0.2, STEEL), _along("z", 20, 330, [0, 0, s * 185], 0.8), *wheel(s * 330)], drive="torque", strength=200, damping=drag, speed=True, forces=True, rated_torque=150)
          for name, s, drag in (("left", -1, 2.0), ("right", 1, 8.0)))]
    ties = [{"kind": "mesh", "name": "crown", "a": "engine", "b": "cage", "rated": 4000},
            *({"kind": "mesh", "name": f"{side}_{k}", "a": f"planet_{k}", "b": side, "rated": 1500} for side in ("left", "right") for k in (1, 2))]
    return {"kind": "mechanism", "name": "Differential", "description": "Both wheels get the same torque, and share the turns as they grip: here the left one slips", "values": [], "links": links, "ties": ties,
            "test": {"inputs": {"engine_speed_target": 1440, "left_torque": 0, "right_torque": 0}, "duration": 2}}


def front_axle() -> dict[str, Any]:
    """A quarter of a ton on two struts with springs, steered by a pinion on a rack over two tie rods."""
    from .machinetools import _box, _v
    links = [
        {"name": "rig", "touches": "nothing", "parts": [_box([40, 1100, 40], [-420, 550, z], 20, DARK) for z in (-250, 250)]},
        _link("chassis", "rig", "slide", "y", [0, 520, 0], [_box([760, 60, 260], [-90, 0, 0], "weight", BLUE), _box([90, 60, 900], [0, 170, 0], 12, BLUE), *(_box([60, 180, 40], [0, 90, z], 4, BLUE) for z in (-110, 110)), _along("z", 60, 420, [-150, -60, 0], 4, DARK)],
              push="y", track=True, damping=1),
        _link("wheel", "chassis", "hinge", "x", [-150, -28, 0], [_gear(16, 2.5, 40, [0, 0, 0], 0.3, BRONZE, "x"), _along("x", 20, 300, [-160, 0, 0], 0.5), _along("x", 260, 16, [-310, 0, 0], 1, DARK)], low=-400, high=400, drive="position", strength=25, stiff=0.6, damp=8, load=True),
        _link("rack", "chassis", "slide", "z", [-150, -48, 0], [{"shape": "rack", "teeth": 36, "module": 2.5, "wide": 24, "at": [0, 0, 0], "turn": [0, -90, 0], "mass": 1.2, "color": STEEL}, _along("z", 18, 560, [0, -14, 0], 1)], low=-80, high=80, forces=True, rated_force=5000)]
    ties = [{"kind": "rack", "name": "steering", "a": "wheel", "b": "rack", "rated": 3000}]
    for side, s in (("left", -1), ("right", 1)):
        links += [_link(f"{side}_strut", "chassis", "slide", "y", [0, -80, s * 400], [_along("y", 50, 260, [0, 90, 0], 6, DARK), _along("y", 28, 160, [0, 200, 0], 2)], low=-110, high=140, damping=20),
                  _link(f"{side}_hub", f"{side}_strut", "hinge", "y", [0, -140, 0], [_box([60, 120, 40], [0, 0, 0], 5, STEEL), _box([170, 20, 24], [-75, 72, 0], 1.5, STEEL)], low=-45, high=45, damping=2, forces=True, rated_force=9000),
                  _link(f"{side}_wheel", f"{side}_hub", "hinge", "z", [0, 0, s * 70], [_along("z", 600, 150, [0, 0, 0], 14, DARK), _along("z", 360, 154, [0, 0, 0], 6)], touches="floor", grip=0.9, touch=True)]
        ties += [{"kind": "spring", "name": f"{side}_spring", "a": "chassis", "b": f"{side}_strut", "at": [0, 170, s * 400], "at_b": [0, 40, 0], "long": 260, "stiff": 25, "damp": 1800, "rated": 6000},
                 {"kind": "rod", "name": f"{side}_rod", "a": "rack", "b": f"{side}_hub", "at": [0, -14, s * 280], "at_b": [-150, 72, 0], "rated": 4000}]
    return {"kind": "mechanism", "name": "Steered front axle", "description": "Rack and pinion, tie rods and spring struts under a car's weight", "values": _v(("weight", 250, "kg")), "links": links, "ties": ties,
            "test": {"inputs": {"wheel_target": 200, "chassis_push": 0}, "duration": 3}}


def all_of_them() -> list[dict[str, Any]]:
    return [crane(), excavator(), differential(), front_axle()]


def _with_levers(machine: dict[str, Any], name: str, about: str, levers: list[tuple[str, str, float, float]], watched: list[str]) -> dict[str, Any]:
    """The mechanism with a slider for each drive and a scope for what it bears."""
    return {"kind": "system", "name": name, "description": about, "step": 0.002, "values": copy.deepcopy(machine["values"]),
            "members": [*({"name": lever, "part": "slider", "set": {"minimum": low, "maximum": high, "value": 0}} for lever, _, low, high in levers),
                        {"name": "machine", "doc": machine, "set": {v["name"]: v["name"] for v in machine["values"]}}, {"name": "bears", "part": "oscilloscope"}],
            "wires": [*({"a": f"{lever}.value", "b": f"machine.{pin}"} for lever, pin, _, _ in levers), *({"a": f"machine.{pin}", "b": f"bears.{channel}"} for pin, channel in zip(watched, "ABCD"))], "pins": []}


def crane_with_levers() -> dict[str, Any]:
    return _with_levers(crane(), "Winch crane with levers", "Lower, lift and swing a load with two sliders while it runs: the 3-D view shows the force at every tooth, bearing and in the rope.",
                        [("hoist", "motor_speed_target", -1500, 1500), ("swing", "slew_pinion_speed_target", -150, 150)], ["hoist_force", "first_force", "ring_force", "motor_load"])


def excavator_with_levers() -> dict[str, Any]:
    return _with_levers(excavator(), "Excavator arm with levers", "Move boom, stick and bucket with three sliders while it runs: the 3-D view shows how hard each cylinder pushes.",
                        [("boom", "boom_rod_target", -80, 180), ("stick", "stick_rod_target", -140, 190), ("bucket", "bucket_rod_target", -110, 140)], ["boom_rod_load", "stick_rod_load", "bucket_rod_load", "boom_angle"])
