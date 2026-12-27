"""Three milling machines that make the same part (millpaths.py): with a table that stands still, with one that turns about A, and with a
trunnion that tilts it about A and turns it about C. The rest is the same for all: a gantry that goes to the back, a slide along it, a
spindle that goes up and down, grblHAL on an emulated STM32F446.

Each joint of the gantry stands at 0 where the machine's own axis is 0. The Lab's z goes to the front, the machine's y to the back.
"""
from __future__ import annotations

from typing import Any

from .. import millpaths

DARK, STEEL, BLUE, BRONZE = "#3b4048", "#a9b0ba", "#2f6fb5", "#b98a4a"
HIGH = 170                                                       # mm: the table's top, or where the turning axes cross
START = {"x": 40.0, "y": 40.0, "z": -40.0}                       # where the axes stand when it is switched on
NAMES = {3: "3-axis mill", 4: "4-axis mill", 5: "5-axis mill"}


def _slide(name: str, parent: str, axis: str, at: list[float], low: float, high: float, start: float, weighs: float, parts: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    """An axis on a ball screw. All follow what they are told with the same delay, 6 ms: so the tool stays on its way in every direction."""
    return {"name": name, "parent": parent, "joint": "slide", "axis": axis, "at": at, "low": low, "high": high, "start": start, "drive": "position", "strength": 1500, "stiff": round(weighs * 110), "damp": round(weighs * 660), "touches": "nothing", "parts": parts, **more}


def _hinge(name: str, parent: str, axis: str, at: list[float], inertia: float, strength: float, parts: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    return {"name": name, "parent": parent, "joint": "hinge", "axis": axis, "at": at, "start": 0, "drive": "position", "strength": strength, "rotor": round(inertia / 2, 5), "stiff": round(inertia * 1920, 2), "damp": round(inertia * 660, 3), "touches": "nothing", "parts": parts, **more}


def mechanics(axes: int) -> dict[str, Any]:
    from .machinetools import _at, _box, _rod, _v
    lead = lambda name, wire, cores, start, end, path, **more: {"name": name, "wire": wire, "cores": cores, "start": start, "end": end, "path": path, **more}       # noqa: E731
    posts = [_box([24, 260, 24], [x, 170, z], 1.5, DARK) for x in (-235, 235) for z in (-215, 105)]
    links = [{"name": "frame", "touches": "nothing", "parts": [_box([520, 40, 420], [0, 20, -45], 40, DARK), *posts, *(_box([30, 14, 380], [x, 307, -55], 3, STEEL) for x in (-235, 235))]},
             _slide("gantry", "frame", "z", [0, 400, 120], -252, 12, -START["y"], 16, [_box([500, 60, 30], [0, 0, -75], 6, BLUE), *(_box([12, 90, 80], [x, -40, -70], 1, BLUE) for x in (-240, 240)), _rod(12, 480, [0, 0, -56], 0.4, STEEL, turn=[0, 0, 90])], work_low=-150, work_high=-90, pace=40),
             _slide("carriage", "gantry", "x", [-150, 0, 0], -12, 312, START["x"], 7, [_box([90, 110, 16], [0, 10, -46], 2, STEEL), _box([14, 124, 14], [0, 120, -61], 0.1, DARK)], work_low=120, work_high=180, pace=40),
             _slide("ram", "carriage", "y", [0, 0, 0], -205, 12, START["z"], 3.5, [_box([70, 90, 10], [0, 50, -34], 0.6, DARK), _box([180, 8, 16], [120, 52, -28], 0.1, DARK), _rod(62, 110, [0, 46, 0], 2.2, STEEL), _rod(24, 36, [0, -27, 0], 0.15, "#d7dbe0"), _rod(50, 40, [0, 121, 0], 0.4, DARK)], work_low=-130, work_high=-60, pace=20)]
    still = lambda *at: _at("frame", list(at[:3]), list(at[3:]))                                          # noqa: E731
    over = lambda k: [still(252 + k, 225, -40, 0, 0, 1) | {"chain": 20}, _at("gantry", [252 + k, -35, -60], [0, 0, -1])]                             # noqa: E731
    along = lambda k: [_at("gantry", [-20, 36, -80 - k], [1, 0, 0], chain=20), _at("carriage", [0, 176, -80 - k], [-1, 0, 0])]                 # noqa: E731
    leads = [lead("spindle_lead", "sheathed-1", 3, "Spindle drive", "Spindle, 500 W", [still(252, 60, -180, 0, 1, 0), *over(0), *along(0), _at("carriage", [60, 70, -20], [0, 1, 0], chain=20), _at("ram", [200, 60, -20], [0, -1, 0])]),
             lead("x_motor", "sheathed-05", 4, "Driver x", "Motor of x", [still(260, 60, -190, 0, 1, 0), *over(9), _at("gantry", [240, 0, -96], [-1, 0, 0])], feeds="carriage"),
             lead("z_motor", "sheathed-05", 4, "Driver z", "Motor of z", [still(268, 60, -200, 0, 1, 0), *over(18), *along(9), _at("carriage", [0, 70, -56], [0, -1, 0])], feeds="ram"),
             lead("y_motor", "sheathed-05", 4, "Driver y", "Motor of y", [still(-220, 60, -200, 0, 1, 0), still(-235, 300, -250, 0, 1, 0)], feeds="gantry")]
    table = "table"
    if axes == 3:
        links.append({"name": "table", "parent": "frame", "at": [0, HIGH, 0], "touches": "nothing", "parts": [_box([200, 12, 160], [0, -6, 0], 4, STEEL), _box([120, 118, 100], [0, -71, 0], 5, DARK)]})
    elif axes == 4:
        links += [{"name": "head", "parent": "frame", "at": [0, HIGH, 0], "touches": "nothing", "parts": [_box([70, 90, 90], [-92, 0, 0], 4, BLUE), _box([90, 85, 100], [-92, -87.5, 0], 6, DARK), _rod(56, 60, [-157, 0, 0], 1.2, DARK, turn=[0, 0, 90])]},
                  _hinge("table", "head", "x", [0, 0, 0], 0.012, 40, [_rod(64, 16, [-48, 0, 0], 0.8, STEEL, turn=[0, 0, 90])])]
        leads.append(lead("a_motor", "sheathed-05", 4, "Driver a", "Motor of a", [still(-200, 50, -150, 0, 0.7, 0.7), _at("head", [-195, 0, 0], [1, 0, 0])], feeds="table"))
    else:
        links += [{"name": "bearings", "parent": "frame", "at": [0, HIGH, 0], "touches": "nothing", "parts": [*(_box([24, 155, 60], [x, -52.5, 0], 2.5, DARK) for x in (-100, 100)), _rod(56, 60, [-142, 0, 0], 1.2, DARK, turn=[0, 0, 90])]},
                  _hinge("tilt", "bearings", "x", [0, 0, 0], 0.03, 60, [_box([170, 10, 70], [0, -42, 0], 0.9, BRONZE), *(_box([12, 70, 60], [x, -12, 0], 0.4, BRONZE) for x in (-79, 79)), _rod(42, 40, [0, -67, 0], 0.5, DARK)], low=-5, high=100, work_low=0, work_high=90, pace=4),
                  _hinge("table", "tilt", "y", [0, 0, 0], 0.006, 25, [_rod(90, 12, [0, -26, 0], 0.6, STEEL)])]
        leads += [lead("a_motor", "sheathed-05", 4, "Driver a", "Motor of a", [still(-200, 50, -150, 0, 0.7, 0.7), _at("bearings", [-180, 0, 0], [1, 0, 0])], feeds="tilt"),
                  lead("c_motor", "silicone-18", 4, "Driver c", "Motor of c", [still(40, 30, -215, 0, 0, 1), still(40, 30, -160, 0, 0.7, 0.7), _at("tilt", [40, -62, -20], [0, 0, 1])], feeds="table")]
    return {"kind": "mechanism", "name": f"{NAMES[axes]} mechanics", "description": f"A gantry mill, 300 x 240 x 200 mm, {['with a table that stands still', 'with a table that turns about x', 'with a trunnion that tilts the part and turns it'][axes - 3]}. It shows what is left of the block, what is as wanted and what was cut away wrongly.",
            "values": _v(("ageing", 1, ""), ("material", 2, "")), "wear": "ageing", "links": links, "leads": leads, "ties": [],
            "works": [{"name": "part", "tool": "ram", "tip": [0, -90, 0], "table": table, **millpaths.solid_row(axes, material="material", coolant={"kind": "emulsion"})}],
            "test": {"inputs": {"gantry_target": -120, "carriage_target": 150, "ram_target": -75, "part_spin": 18000, "part_tool": 1, "part_clamping": 1, "part_coolant": 0, **({"table_target": 45} if axes > 3 else {}), **({"tilt_target": 30} if axes == 5 else {})}, "duration": 1.5}}


def emulation(axes: int) -> str:
    return f"mill_{axes}axis_f446"


def machine(axes: int) -> dict[str, Any]:
    from .machinetools import _formulas, _v
    turning = {4: {"table": "a"}, 5: {"tilt": "a", "table": "c"}}.get(axes, {})
    wiring = _formulas(f"{NAMES[axes]}: switches and drives", "What lies between the controller and the machine: where the motors want the axes, and what the end switches say. The turning axes have no switches: they stand at 0 when it is switched on.", _v(("fastest", 24000, "rpm")),
                       {"carriage": "mm", "gantry": "mm", "ram": "mm", "x": "mm", "y": "mm", "z": "mm", **{a: "deg" for a in turning.values()}, "duty": "", "stopped": ""},
                       {"carriage_target": (f"{START['x']} + x", "mm"), "gantry_target": (f"{-START['y']} - y", "mm"), "ram_target": (f"{START['z']} + z", "mm"), **{f"{link}_target": (a, "deg") for link, a in turning.items()},
                        "place_x": ("carriage", "mm"), "place_y": ("-gantry", "mm"), "place_z": ("ram", "mm"), "x_free": ("0 if carriage < -3 else 1", ""), "y_free": ("0 if gantry > 3 else 1", ""), "z_free": ("0 if ram > 3 else 1", ""),
                        "run_ok": ("0 if stopped > 0.5 else 1", ""), "spin": ("0 if stopped > 0.5 else fastest*duty", "rpm")}, {"duty": 0.5})
    wires = [("run.value", "controller.send"), ("stop.value", "wiring.stopped"), *((f"controller.{a}", f"wiring.{a}") for a in ("x", "y", "z", *turning.values())), ("controller.spindle", "wiring.duty"),
             *((f"machine.{link}_position", f"wiring.{link}") for link in ("carriage", "gantry", "ram")), *((f"wiring.{link}_target", f"machine.{link}_target") for link in ("carriage", "gantry", "ram", *turning)),
             *((f"wiring.{pin}", f"controller.{pin}") for pin in ("x_free", "y_free", "z_free", "run_ok")), ("wiring.spin", "machine.part_spin"), ("controller.tool", "machine.part_tool"), ("controller.clamping", "machine.part_clamping"), ("controller.coolant", "machine.part_coolant"),
             ("machine.uart:part", "part.A"), ("controller.uart:console", "says.A"), ("wiring.place_x", "motion.A"), ("wiring.place_y", "motion.B"), ("wiring.place_z", "motion.C"), ("wiring.spin", "motion.D"),
             ("machine.part_left", "quality.A"), ("machine.part_gouge", "quality.B"), ("machine.part_crash", "quality.C"), ("machine.part_load", "quality.D"),
             ("machine.part_force", "cutting.A"), ("machine.part_hottest", "cutting.B"), ("machine.part_flute", "cutting.C"), ("machine.part_piled", "cutting.D"),
             ("controller.tool", "setup.A"), ("controller.clamping", "setup.B"), *((f"machine.{link}_angle", f"setup.{pin}") for link, pin in zip(turning, "CD"))]
    many = len(millpaths.clampings(axes))
    how = {3: "It can only cut from above, so the part has to be clamped seven times.", 4: "Its table turns the part about x, so two clampings do.",
           5: "Its trunnion turns the part under the tool, so one clamping does, and grblHAL keeps the tool's tip on its way over the part while the table turns (RTCP)."}[axes]
    return {"kind": "system", "name": f"{NAMES[axes]} with grblHAL", "description": f"Mills a valve body with a dome, slanted ports, side pockets and a groove round it, by grblHAL on an emulated STM32F446. {how} The operator who changes tools and clampings is played by the program that sends the G-code. "
            f"The camera shows what still has to go (straw), what is as wanted (grey) and what was cut away wrongly (red); {many} clamping{'s' if many > 1 else ''}, three tools. "
            "The material of the block is a number: 1 foam, 2 POM, 3 aluminium, 4 brass, 5 cast iron, 6 steel, 7 stainless, 8 titanium. The job is made for POM: let Optimize the job fit it to another one.",
            "step": 0.002, "values": _v(("ageing", 1, ""), ("material", 2, "")),
            "members": [{"name": "run", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 1}}, {"name": "stop", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 0}}, {"name": "controller", "part": f"emulation_{emulation(axes)}"},
                        {"name": "wiring", "doc": wiring}, {"name": "machine", "doc": mechanics(axes), "set": {"ageing": "ageing", "material": "material"}}, {"name": "part", "part": "camera_view"}, {"name": "says", "part": "serial_monitor"},
                        {"name": "motion", "part": "oscilloscope"}, {"name": "quality", "part": "oscilloscope"}, {"name": "cutting", "part": "oscilloscope"}, {"name": "setup", "part": "oscilloscope"}],
            "wires": [{"a": a, "b": b} for a, b in wires], "pins": []}
