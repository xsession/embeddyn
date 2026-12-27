"""Open-source machine tools for the editors: the OLSK Small Laser, the OLSK Small CNC and the Voron V0.2, with their cables and their controllers.

The shapes are the machines' own CAD (openmachines.py fetches it; without it plain shapes stand there), the places of motors, switches,
supplies and drag chains are read off it. Where the CAD has no cable the way of it is ours, its kind and cores are the makers' lists.
Coordinates are those of the machine: mm, x to the right, y up, z to the front, 0 on the floor in the middle.
"""
from __future__ import annotations

import json
from typing import Any

from ..devboards import EXAMPLES
from .machines import BONE, DARK, _box, _rod, _v

STEEL, GREEN, BLUE, RED = "#9aa3ad", "#17603a", "#1f5fd0", "#c8261c"


def _at(link: str, at: list[Any], way: list[Any], **more: Any) -> dict[str, Any]:
    return {"link": link, "at": at, "way": way, **more}


def _formulas(name: str, text: str, values: list[dict[str, Any]], inputs: dict[str, str], signals: dict[str, tuple[str, str]], test: dict[str, float] | None = None) -> dict[str, Any]:
    return {"kind": "environment", "name": name, "description": text, "values": values, "inputs": [{"name": n, "unit": u} for n, u in inputs.items()],
            "signals": [{"name": n, "shape": "formula", "formula": f, "unit": u} for n, (f, u) in signals.items()], "test": {"inputs": test or {}, "duration": 1}}


# -- the laser cutter ---------------------------------------------------------------------------------------------------------
LASER_ZERO = {"head": -516, "gantry": -271}                      # where the joints stand when the machine is at its zero, rear left


def laser_mechanics() -> dict[str, Any]:
    duct = lambda z, y=60, way=1: _at("frame", [488, y, z], [0, 0, way])                                # noqa: E731  along the electronics, right in the housing
    into = _at("frame", [510, 13, 183], [0, 0, -1], chain=35)                                       # the ends of the drag chain of y, as in the CAD
    out = _at("gantry", [510, -17, 31], [0, 0, 1])
    lead = lambda name, wire, cores, start, end, path, **more: {"name": name, "wire": wire, "cores": cores, "start": start, "end": end, "path": path, **more}       # noqa: E731
    return {"kind": "mechanism", "name": "Laser cutter mechanics", "description": "OLSK Small Laser V2: 600 x 400 mm, a 40 W CO2 tube, the gantry on two shafts, the head on a rail, a window that lifts; with its electric cables, two of them through the drag chain.",
            "values": _v(("sheet_wide", 300, "mm"), ("sheet_deep", 200, "mm"), ("thick", 3, "mm"), ("cut_energy", 0.8, "J/mm"), ("ageing", 1, "")), "wear": "ageing",
            "links": [
                {"name": "frame", "model": "olsk_small_laser/frame", "touches": "nothing", "parts": [
                    _box([1140, 6, 800], [0, 3, 0], 30, STEEL), *(_box([24, 20, 760], [x, 208, 0], 3, DARK) for x in (-518, 368)), _rod(50, 720, [-70, 295, -297], 1, "#bcd8e6", turn=[0, 0, 90]),
                    _box([600, 36, 480], [-62, 92, 100], 3, STEEL), _box([143, 77, 178], [398, 40, -232], 1.5, BLUE), _box([127, 40, 230], [385, 22, 7], 1, STEEL), _box([97, 30, 129], [370, 58, 10], 0.4, STEEL),
                    *(_box([119, 78, 34], [390, 40, z], 0.3, DARK) for z in (222, 168)), _box([95, 4, 66], [444, 22, 351], 0.05, GREEN), _box([58, 58, 110], [410, 180, -371], 1.2, DARK)]},
                {"name": "covers", "parent": "frame", "model": "olsk_small_laser/covers", "touches": "nothing", "parts": [_box([1160, 370, 3], [0, 185, -412], 4, BONE), _box([3, 370, 810], [-580, 185, 0], 4, BONE)]},
                {"name": "sheet", "parent": "frame", "touches": "nothing", "at": [-341, 110, -108], "parts": [_box(["sheet_wide", "thick", "sheet_deep"], ["sheet_wide/2", "thick/2", "sheet_deep/2"], 0.1, "#debe8e")]},
                # NEMA 24 motors of 3 N*m: 140 mm of belt a turn along x, 80 mm along y
                {"name": "gantry", "parent": "frame", "joint": "slide", "axis": "z", "at": [0, 238, 121], "low": -280, "high": 134, "start": -120, "drive": "position", "strength": 200, "stiff": 300, "damp": 1200, "speed": True, "touches": "nothing",
                 "work_low": -271, "work_high": -100, "pace": 60, "model": "olsk_small_laser/gantry", "parts": [_box([1080, 6, 100], [0, 0, 0], 5, STEEL), _box([850, 15, 15], [-54, 14, 0], 1.2, STEEL), _box([60, 100, 60], [442, -53, -1], 1.4, DARK)]},
                {"name": "head", "parent": "gantry", "joint": "slide", "axis": "x", "at": [182, 32, -2], "low": -528, "high": 90, "start": -300, "drive": "position", "strength": 120, "stiff": 200, "damp": 800, "speed": True, "touches": "nothing",
                 "work_low": -516, "work_high": -216, "pace": 60, "model": "olsk_small_laser/head", "parts": [_box([49, 6, 129], [-3, 0, 2], 0.3, STEEL), _rod(28, 150, [-7, -74, 44], 0.5, DARK), _box([50, 50, 46], [-3, 25, 44], 0.3, DARK)]},
                {"name": "lid", "parent": "frame", "joint": "hinge", "axis": "x", "at": [-53.5, 376.5, -209.5], "low": -75, "high": 0, "start": 0, "drive": "position", "strength": 60, "touches": "nothing",
                 "model": "olsk_small_laser/lid", "parts": [_box([727, 6, 570], [0, 0, 285], 2.5, "#e8a33c")]},
            ],
            "leads": [
                lead("x_motor", "sheathed-05", 4, "DM556T of x", "Motor of x", [_at("frame", [452, 60, 222], [1, 0, 0]), into, out, _at("gantry", [474, -40, 0], [-1, 0, 0])], feeds="head"),
                lead("x_end", "sheathed-025", 3, "Controller, x end", "Inductive switch of x", [_at("frame", [488, 26, 340], [1, 0, 0]), into, out, _at("gantry", [400, -9, -40], [-1, 0, 0]), _at("gantry", [0, -9, -40], [-1, 0, 0]), _at("gantry", [-385, -9, -40], [-1, 0, 0]), _at("gantry", [-417, 3, -30], [0, 0, 1])]),
                lead("y_motor", "sheathed-05", 4, "DM556T of y", "Motor of y", [_at("frame", [452, 60, 168], [1, 0, 0]), duct(100, 70, -1), duct(-180, 90, -1), _at("frame", [440, 175, -316], [0, 0, -1])], feeds="gantry"),
                lead("y_end", "sheathed-025", 3, "Controller, y end", "Inductive switch of y", [_at("frame", [488, 26, 330], [1, 0, 0]), duct(200, 78, -1), duct(-180, 98, -1), _at("frame", [350, 150, -320], [-0.4, 0.9, 0]), _at("frame", [342, 238, -290], [0, 0, 1])]),
                lead("window_lead", "sheathed-025", 2, "Controller, window", "Switch of the window", [_at("frame", [444, 26, 382], [0, 0, 1]), _at("frame", [338, 60, 392], [-0.3, 0.95, 0]), _at("frame", [338, 300, 330], [0, 0.9, -0.4]), _at("frame", [285, 340, 300], [-1, 0, 0])]),
                lead("x_supply", "sheathed-1", 2, "Supply 48 V", "DM556T of x", [_at("frame", [440, 40, -98], [1, 0, 0]), duct(-40, 42), duct(170, 46), _at("frame", [452, 40, 228], [-1, 0, 0])]),
                lead("y_supply", "sheathed-1", 2, "Supply 48 V", "DM556T of y", [_at("frame", [430, 40, -98], [1, 0, 0]), duct(-30, 50), duct(120, 54), _at("frame", [452, 40, 174], [-1, 0, 0])]),
                lead("logic_supply", "sheathed-1", 2, "Supply 24 V", "Controller, supply", [_at("frame", [415, 66, 70], [1, 0, 0]), duct(130, 34), duct(290, 34), _at("frame", [488, 26, 368], [-1, 0, 0])]),
                lead("x_logic", "sheathed-05", 4, "Controller, driver x", "DM556T of x", [_at("frame", [420, 26, 320], [0, 0.5, -0.87]), _at("frame", [420, 80, 236], [0, 0, -1])]),
                lead("y_logic", "sheathed-05", 4, "Controller, driver y", "DM556T of y", [_at("frame", [405, 26, 320], [0, 0.5, -0.87]), _at("frame", [405, 88, 236], [0, 0, -1]), _at("frame", [405, 80, 182], [0, 0, -1])]),
                lead("laser_logic", "sheathed-025", 3, "Controller, laser", "Laser supply MYJG50W", [_at("frame", [488, 26, 356], [1, 0, 0]), duct(240, 86, -1), duct(-120, 86, -1), _at("frame", [440, 82, -160], [-0.7, 0, -0.7])]),
                lead("emergency", "sheathed-15", 2, "Mains inlet", "Emergency stop", [_at("frame", [533, 131, -386], [0, 0, 1]), _at("frame", [540, 110, -200], [0, 0, 1]), _at("frame", [540, 110, 200], [0, 0, 1]), _at("frame", [500, 250, 314], [-0.2, 0.98, 0]), _at("frame", [458, 322, 314], [0, 1, 0])]),
                lead("mains", "sheathed-15", 3, "Mains inlet", "Supplies", [_at("frame", [525, 125, -386], [0, 0, 1]), _at("frame", [500, 60, -250], [0, 0, 1]), _at("frame", [450, 30, -104], [-1, 0, 0])]),
            ],
            "works": [{"name": "plate", "kind": "burn", "tool": "head", "tip": [-7, -151, 44], "table": "sheet", "at": [0, "thick", 0], "wide": "sheet_wide", "deep": "sheet_deep", "spot": 0.3, "need": "cut_energy", "rate": 5}],
            "ties": [], "test": {"inputs": {"gantry_target": -200, "head_target": -400, "lid_target": -60, "plate_power": 20}, "duration": 1.5}}


def laser_cutter() -> dict[str, Any]:
    zero = LASER_ZERO
    wiring = _formulas("Switches and supply of the laser", "Where the step motors want the axes, the end switches, the switch of the window and the emergency stop, and the light that comes out.",
                       _v(("tube", 40, "W"), ("head_at", -300, "mm"), ("gantry_at", -120, "mm")),
                       {"x": "mm", "y": "mm", "duty": "", "head": "mm", "gantry": "mm", "lid": "deg", "opened": "", "stopped": ""},
                       {"head_target": ("head_at + x", "mm"), "gantry_target": ("gantry_at + y", "mm"), "lid_target": ("-70 if opened > 0.5 else 0", "deg"),
                        "x_free": (f"0 if head < {zero['head'] - 5} else 1", ""), "y_free": (f"0 if gantry < {zero['gantry'] - 5} else 1", ""), "run_ok": ("0 if stopped > 0.5 else 1", ""),
                        "light": ("0 if stopped > 0.5 or lid < -2 else tube*duty", "W"), "place_x": (f"head - ({zero['head']})", "mm"), "place_y": (f"gantry - ({zero['gantry']})", "mm")}, {"duty": 0.5})
    return {"kind": "system", "name": "Laser cutter with grblHAL", "description": "The OLSK Small Laser, an open-source CO2 cutter, run by grblHAL on an emulated STM32F446: it looks for its zero with its end switches, then engraves and cuts a coaster out of plywood. Open the window and the light goes out. "
            "Put your own G-code in with the emulation's monitor line, or type it into the serial monitor.",
            "step": 0.002, "values": _v(("ageing", 1, ""), ("cut_energy", 0.8, "J/mm")),
            "members": [{"name": "send", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 1}}, {"name": "window", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 0}}, {"name": "stop", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 0}},
                        {"name": "controller", "part": "emulation_grblhal_f446"}, {"name": "wiring", "doc": wiring}, {"name": "machine", "doc": laser_mechanics(), "set": {"ageing": "ageing", "cut_energy": "cut_energy"}},
                        {"name": "plate", "part": "camera_view"}, {"name": "says", "part": "serial_monitor"}, {"name": "motion", "part": "oscilloscope"}, {"name": "cables", "part": "oscilloscope"}],
            "wires": [{"a": a, "b": b} for a, b in (
                ("send.value", "controller.send"), ("window.value", "wiring.opened"), ("stop.value", "wiring.stopped"), ("controller.x", "wiring.x"), ("controller.y", "wiring.y"), ("controller.laser", "wiring.duty"),
                ("machine.head_position", "wiring.head"), ("machine.gantry_position", "wiring.gantry"), ("machine.lid_angle", "wiring.lid"),
                ("wiring.x_free", "controller.x_free"), ("wiring.y_free", "controller.y_free"), ("wiring.run_ok", "controller.run_ok"),
                ("wiring.head_target", "machine.head_target"), ("wiring.gantry_target", "machine.gantry_target"), ("wiring.lid_target", "machine.lid_target"), ("wiring.light", "machine.plate_power"),
                ("machine.uart:plate", "plate.A"), ("controller.uart:console", "says.A"), ("wiring.place_x", "motion.A"), ("wiring.place_y", "motion.B"), ("wiring.light", "motion.C"), ("controller.lines", "motion.D"),
                ("machine.x_motor_left", "cables.A"), ("machine.x_end_left", "cables.B"), ("machine.plate_cut", "cables.C"))], "pins": []}


# -- the router ----------------------------------------------------------------------------------------------------------------
def router() -> dict[str, Any]:
    """The OLSK Small CNC, as the import (machineimport.py) made it of its CAD and its settings: examples/mechatronics/milling/olsk-small-cnc/make.py."""
    return json.loads((EXAMPLES / "milling" / "olsk-small-cnc" / "system.json").read_text(encoding="utf-8"))


def router_mechanics() -> dict[str, Any]:
    return next(m["doc"] for m in router()["members"] if m["name"] == "machine")


# -- the printer --------------------------------------------------------------------------------------------------------------
# where the joints stand at 0 of the printer's axes, and which way they go: x and the head, y (to the back) and the bridge, z (down) and the bed
PRINTER_ZERO = {"head": (-60, 1), "bridge": (67.4, -1), "bed": (3.85, -1)}
TIP = [0, 224.55, 24.6]                                          # the nozzle, from the CAD


# what can be wrong with a spool (filament.py), as values that the printer shows: here it hung in a damp room, has bubbles and a thick place
SPOOL = (("plastic", 1, ""), ("humidity", 85, "%"), ("days", 30, ""), ("dry_hours", 0, "h"), ("voids", 4, "%"), ("across", 1.75, "mm"), ("scatter", 0.02, "mm"), ("lump", 0.45, "mm"), ("lump_at", 42, "mm"), ("clog", 0, "%"))


def printer_mechanics(spool: bool = False) -> dict[str, Any]:
    lead = lambda name, wire, cores, start, end, path, **more: {"name": name, "wire": wire, "cores": cores, "start": start, "end": end, "path": path, **more}       # noqa: E731
    still = lambda *at: _at("frame", list(at[:3]), list(at[3:]))                                          # noqa: E731
    # the free loop from the board on the head to the tie at the back, over x and y at once
    loop = lambda k: [_at("head", [k, 304, -31], [0, 1, 0]), still(k, 252, -84, 0, -1, 0)]                  # noqa: E731
    # the drag chain of the bed: up from the frame, a half circle of 15 mm, down to the bed
    chain = lambda k: [_at("frame", [47, 76, -56 + k], [0, 1, 0], chain=12), _at("bed", [77, -14, -56 + k], [0, -1, 0])]      # noqa: E731
    # the SKR Pico: plugs along its upper and its lower edge; into them, and out of them
    board = lambda x, y: _at("frame", [x, y, -92], [0, 1 if y < 150 else -1, 0])                      # noqa: E731
    leaves = lambda x, y: _at("frame", [x, y, -92], [0, -1 if y < 150 else 1, 0])                     # noqa: E731
    return {"kind": "mechanism", "name": "3-D printer mechanics", "description": "Voron V0.2: 120 x 120 x 120 mm, CoreXY, the bed on a lead screw; with its cables: the free loop to the head, the bed's in a drag chain, and all that lie still.",
            "values": _v(("ageing", 1, ""), *(SPOOL if spool else ())), "wear": "ageing",
            "links": [
                {"name": "frame", "model": "voron_0/frame", "touches": "nothing", "parts": [
                    *(_box([15, 290, 15], [x, 155, z], 0.15, DARK) for x in (-107, 107) for z in (-107, 107)), *(_box([200, 15, 15], [0, y, z], 0.1, DARK) for y in (58, 243, 292) for z in (-107, 107)),
                    *(_box([15, 15, 200], [x, y, 0], 0.1, DARK) for y in (58, 243, 292) for x in (-107, 107)), _box([159, 30, 97], [20, 40, 51], 0.5, STEEL), *(_box([35, 76, 35], [x, 235, -96], 0.18, DARK) for x in (-82, 82)),
                    _box([35, 40, 35], [0, 35, -53], 0.25, DARK), _box([52, 85, 3], [-31, 142, -95], 0.05, GREEN), _box([57, 85, 3], [49, 142, -95], 0.05, GREEN)]},
                {"name": "covers", "parent": "frame", "model": "voron_0/covers", "touches": "nothing", "parts": [_box([212, 185, 3], [0, 142, -117], 0.2, DARK)]},
                # two NEMA 14 motors on belts of 40 mm a turn
                {"name": "bridge", "parent": "frame", "joint": "slide", "axis": "z", "at": [0, 266, 0], "low": -56, "high": 69, "start": 7.4, "drive": "position", "strength": 45, "stiff": 60, "damp": 240, "speed": True, "touches": "nothing",
                 "work_low": -20, "work_high": 35, "pace": 40, "model": "voron_0/bridge", "parts": [_box([227, 12, 15], [0, -7, 5], 0.2, STEEL)]},
                {"name": "head", "parent": "bridge", "joint": "slide", "axis": "x", "at": [0, -266, 0], "low": -62, "high": 63, "start": 10, "drive": "position", "strength": 30, "stiff": 40, "damp": 160, "speed": True, "touches": "nothing",
                 "work_low": -30, "work_high": 30, "pace": 40, "model": "voron_0/head", "parts": [_box([50, 95, 35], [0, 280, 28], 0.3, RED), _rod(6, 6, [0, 227.6, 24.6], 0.01, "#c9a227")]},
                {"name": "bed", "parent": "frame", "joint": "slide", "axis": "y", "at": [0, 195, 0], "low": -120, "high": 4.5, "start": -96.15, "drive": "position", "strength": 100, "stiff": 200, "damp": 800, "speed": True, "touches": "nothing",
                 "work_low": -100, "work_high": 3, "pace": 0.05, "model": "voron_0/bed", "parts": [_box([120, 7, 120], [0, 21, 32], 0.35, STEEL), _box([130, 15, 100], [0, 0, 10], 0.25, DARK)]},
            ],
            "leads": [
                lead("hotend_power", "silicone-24", 2, "SKR Pico, heater", "Heater of the hotend, 40 W", [*loop(-6), still(-6, 215, -88, 0, -1, 0), board(-18, 184)]),
                lead("extruder_motor", "silicone-26", 4, "SKR Pico, extruder", "Motor of the extruder", [*loop(-2), still(-2, 215, -88, 0, -1, 0), board(-26, 184)]),
                lead("hotend_sensor", "silicone-26", 2, "SKR Pico, thermistor", "Thermistor of the hotend", [*loop(2), still(2, 215, -88, 0, -1, 0), board(-34, 184)]),
                lead("head_fans", "silicone-26", 3, "SKR Pico, fans", "Fans of the head", [*loop(6), still(6, 215, -88, 0, -1, 0), board(-42, 184)]),
                lead("bed_power", "silicone-24", 2, "SKR Pico, bed", "Heater of the bed, 60 W", [leaves(-14, 100), still(20, 72, -80, 0.8, 0, 0.6), *chain(-2), _at("bed", [70, -4, -30], [0, 0.5, 0.87]), _at("bed", [40, 8, 20], [-0.7, 0.7, 0])]),
                lead("bed_sensor", "silicone-26", 2, "SKR Pico, thermistor", "Thermistor of the bed", [leaves(-20, 100), still(20, 76, -80, 0.8, 0, 0.6), *chain(1.5), _at("bed", [66, -4, -30], [0, 0.5, 0.87]), _at("bed", [20, 9, 30], [-0.9, 0.4, 0])]),
                lead("a_motor", "silicone-26", 4, "SKR Pico, motor A", "Motor A, left", [leaves(-50, 184), still(-70, 196, -88, -0.7, 0.7, 0), still(-82, 199, -83, 0, 1, 0)], feeds="head"),
                lead("b_motor", "silicone-26", 4, "SKR Pico, motor B", "Motor B, right", [leaves(-46, 184), still(10, 198, -90, 1, 0, 0), still(70, 194, -88, 0.8, 0.6, 0), still(82, 199, -83, 0, 1, 0)], feeds="bridge"),
                lead("z_motor", "silicone-26", 4, "SKR Pico, motor Z", "Motor of the lead screw", [leaves(-26, 100), still(-24, 62, -84, 0, -1, 0), still(-18, 34, -66, 0.7, 0, 0.7)], feeds="bed"),
                lead("z_switch", "silicone-26", 2, "SKR Pico, end switch", "End switch of z", [leaves(-32, 100), still(-34, 70, -76, 0, -0.6, 0.8), still(-32, 60, -50, 0, 0, 1)]),
                lead("filament_switch", "silicone-26", 2, "SKR Pico, filament", "Filament switch", [leaves(-38, 100), still(0, 64, -90, 1, 0, 0), still(86, 50, -96, 1, 0, 0)]),
                lead("case_fan", "silicone-26", 2, "SKR Pico, case fan", "Fan of the electronics", [leaves(-44, 100), still(-10, 68, -94, 1, 0, 0), still(30, 60, -98, 1, 0, 0)]),
                lead("pi_link", "silicone-26", 4, "SKR Pico, serial and 5 V", "Raspberry Pi", [still(-8, 150, -92, 1, 0, 0), still(21, 160, -92, 1, 0, 0)]),
                lead("display_link", "silicone-26", 4, "Raspberry Pi, USB", "Display", [still(62, 98, -92, 0, -1, 0), still(100, 40, -60, 0, -0.3, 1), still(103, 30, 60, 0, 0, 1), still(36, 26, 116, -1, 0, 0)]),
                lead("board_supply", "silicone-18", 2, "Supply 24 V", "SKR Pico, supply", [still(-58, 38, 40, -1, 0, 0), still(-74, 36, -20, 0, 0, -1), still(-70, 66, -84, 0, 1, 0), still(-54, 112, -91, 1, 0, 0)]),
                lead("mains", "sheathed-1", 3, "Mains inlet and switch", "Supply 24 V", [still(-66, 29, -94, 0, 0, 1), still(-84, 28, -30, 0, 0, 1), still(-58, 32, 24, 1, 0, 0)]),
            ],
            "works": [{"name": "part", "kind": "bead", "tool": "head", "tip": TIP, "table": "bed", "at": [-60, 25.7, -28], "wide": 120, "deep": 120, "spot": 0.4, "filament": 1.75, "rate": 5, **({"spool": {"material": "plastic", "humidity": "humidity", "days": "days", "dry_hours": "dry_hours", "voids": "voids", "across": "across", "rough": "scatter", "lump": "lump", "lumps_every": "lump_at", "clog": "clog"}} if spool else {})}],
            "ties": [], "test": {"inputs": {"bridge_target": -40, "head_target": 40, "bed_target": -20}, "duration": 1}}


def printer_heat() -> dict[str, Any]:
    return {"kind": "thermal", "name": "Hotend and bed", "description": "A 40 W heater in the hotend and 60 W under the bed. The two fans of the head take heat from the hotend while they turn. They warm up faster than they do: quick times the hotend, bed_quick times the bed; 1 is the true time.", "ambient": 25,
            "values": _v(("quick", 8, ""), ("bed_quick", 25, "")), "bodies": [{"name": "hotend", "capacity": "14/quick", "heat": True, "output": True, "alarm": 300}, {"name": "plate", "capacity": "190/bed_quick", "heat": True, "output": True, "alarm": 130}],
            # the part's fan: from an air flow study of the head's CAD at five fan speeds (docs/machines/printer, "How the fan cools the hotend");
            # the hotend's fan (60 K/W through the heat break) and still air (12 K/W) are estimated
            "paths": [{"a": "hotend", "b": "surroundings", "resistance": 12}, {"a": "hotend", "b": "surroundings", "resistance": 21, "pin": "part_fan", "power": 0.78}, {"a": "hotend", "b": "surroundings", "resistance": 60, "pin": "hotend_fan"}, {"a": "plate", "b": "surroundings", "resistance": 2.2}], "test": {"inputs": {"hotend_heat": 20, "plate_heat": 30}, "duration": 60}}


def printer(spool: bool = False) -> dict[str, Any]:
    zero, start = PRINTER_ZERO, {"head": 10, "bridge": 7.4, "bed": -96.15}
    level = lambda t: f"4095/(1 + 4700/(100000*exp(3950*(1/({t} + 273.15) - 1/298.15))))"                 # noqa: E731  a thermistor of 100 kOhm below 4.7 kOhm
    at = lambda joint: f"({joint} - {zero[joint][0]})*{zero[joint][1]}"                                      # noqa: E731
    wiring = _formulas("Belts, switches and heaters", "Two motors on crossed belts move the head and the bridge; what the controller hears of the ends and the thermistors; the heaters.", [],
                       {"a": "mm", "b": "mm", "z": "mm", "head": "mm", "bridge": "mm", "bed": "mm", "hotend": "degC", "plate": "degC", "hotend_on": "", "plate_on": ""},
                       {"head_target": (f"{start['head']} + (a + b)/2", "mm"), "bridge_target": (f"{start['bridge']} - (a - b)/2", "mm"), "bed_target": (f"{start['bed']} - z", "mm"),
                        "place_x": (at("head"), "mm"), "place_y": (at("bridge"), "mm"), "place_z": (at("bed"), "mm"), "x_end": (f"1 if {at('head')} >= 120 else 0", ""), "y_end": (f"1 if {at('bridge')} >= 120 else 0", ""), "z_end": (f"1 if {at('bed')} >= 120 else 0", ""),
                        "hotend_level": (level("hotend"), ""), "bed_level": (level("plate"), ""), "hotend_heat": ("40*hotend_on", "W"), "plate_heat": ("60*plate_on", "W")}, {"hotend": 25, "plate": 25})
    wires = (("print.value", "controller.print"), ("controller.a", "wiring.a"), ("controller.b", "wiring.b"), ("controller.z", "wiring.z"), ("controller.hotend_heater", "wiring.hotend_on"), ("controller.bed_heater", "wiring.plate_on"),
             ("machine.head_position", "wiring.head"), ("machine.bridge_position", "wiring.bridge"), ("machine.bed_position", "wiring.bed"), ("heat.hotend_temp", "wiring.hotend"), ("heat.plate_temp", "wiring.plate"),
             ("wiring.x_end", "controller.x_end"), ("wiring.y_end", "controller.y_end"), ("wiring.z_end", "controller.z_end"), ("wiring.hotend_level", "controller.hotend_level"), ("wiring.bed_level", "controller.bed_level"),
             ("wiring.head_target", "machine.head_target"), ("wiring.bridge_target", "machine.bridge_target"), ("wiring.bed_target", "machine.bed_target"), ("wiring.hotend_heat", "heat.hotend_heat"), ("wiring.plate_heat", "heat.plate_heat"),
             ("controller.part_fan", "heat.part_fan"), ("controller.hotend_fan", "heat.hotend_fan"), ("controller.feed", "machine.part_feed"), ("machine.uart:part", "part.A"), ("controller.uart:console", "says.A"), ("wiring.place_x", "motion.A"), ("wiring.place_y", "motion.B"), ("wiring.place_z", "motion.C"), ("controller.feed", "motion.D"),
             ("heat.hotend_temp", "warm.A"), ("heat.plate_temp", "warm.B"), ("machine.hotend_power_left", "cables.A"), ("machine.extruder_motor_left", "cables.B"), ("machine.bed_power_left", "cables.C"))
    if spool:
        wires += (("heat.hotend_temp", "machine.part_hot"), ("machine.part_wheel", "controller.spool"), ("machine.part_flow", "filament.A"), ("machine.part_force", "filament.B"), ("machine.part_across", "filament.C"), ("machine.part_stuck", "filament.D"))
    return {"kind": "system", "name": "3-D printer with a bad spool" if spool else "3-D printer with Klipper", "description": ("With filament that hung in a damp room, has bubbles inside and a thick place that gets stuck: set its values and see what comes out. A sensor on the filament lets Klipper pause. " if spool else "") + "The Voron V0.2, an open-source CoreXY printer, run by Klipper: its firmware on an emulated STM32F407 and its host program beside it, both in simulated time. "
            "It homes, warms up (quick and bed_quick times as fast as the real one) and prints a small tag. The serial monitor is Klipper's console.",
            "step": 0.002, "values": _v(("ageing", 1, ""), ("quick", 8, ""), ("bed_quick", 25, ""), *(SPOOL if spool else ())),
            "members": [{"name": "print", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 1}}, {"name": "controller", "part": "emulation_klipper_f407_spool" if spool else "emulation_klipper_f407"}, {"name": "wiring", "doc": wiring}, {"name": "heat", "doc": printer_heat(), "set": {"quick": "quick", "bed_quick": "bed_quick"}},
                        {"name": "machine", "doc": printer_mechanics(spool), "set": {"ageing": "ageing", **({name: name for name, *_ in SPOOL} if spool else {})}}, {"name": "part", "part": "camera_view"}, {"name": "says", "part": "serial_monitor"},
                        {"name": "motion", "part": "oscilloscope"}, {"name": "warm", "part": "oscilloscope"}, {"name": "cables", "part": "oscilloscope"}, *([{"name": "filament", "part": "oscilloscope"}] if spool else [])],
            "wires": [{"a": a, "b": b} for a, b in wires], "pins": []}
