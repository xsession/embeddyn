"""A flat haptic panel for the editors: 8 x 8 electroosmotic cells under a film, a finger that feels them, and the firmware that shapes them.

The idea is *Flat Panel Haptics* (CMU, CHI 2023); what is from its authors and what is assumed stands in haptics.py. The board and the housing are ours.
"""
from __future__ import annotations

from typing import Any

from .machines import DARK, _ball, _box, _rod, _v
from .machinetools import GREEN, STEEL, _formulas

SIDE = 56                                                        # mm, eight cells 7 mm apart


def panel_mechanics() -> dict[str, Any]:
    skin = "#d9a58a"
    return {"kind": "mechanism", "name": "Haptic panel with a finger", "description": "8 x 8 electroosmotic cells of 5 mm, 5 mm thick with their film, on a driver board, and a finger over them. Each pin pad_row holds the eight cells "
            "of a row, four bits each. The finger is held by a spring, so the cells push it away: wire pad_force to finger_push.",
            "values": _v(("cell", 5, "mm"), ("film", 0.15, "mm"), ("supply", 300, "V")),
            "links": [
                {"name": "panel", "touches": "nothing", "parts": [_box([80, 1.6, 76], [0, 0.8, 0], 0.02, GREEN, looks="pcb::4"), _box([SIDE + 4, 5, SIDE + 4], [0, 4.1, 0], 0.02, "#30343a"), *(_box([7, 1.2, 10], [35.5, 2.2, z], 0.001, DARK, looks="ic:HV507:8") for z in (-24, -8, 8, 24)),
                                                                   _box([4, 3, 30], [-37, 3.1, 0], 0.003, STEEL)]},
                {"name": "hand", "parent": "panel", "joint": "slide", "axis": "x", "at": [0, 6.6, 0], "low": -30, "high": 30, "start": 0, "drive": "position", "strength": 10, "stiff": 2, "damp": 20, "touches": "nothing", "parts": [_rod(5, 44, [0, 70, 0], 0.05, STEEL)]},
                {"name": "finger", "parent": "hand", "joint": "slide", "axis": "y", "at": [0, 0, 0], "low": -4, "high": 30, "start": 12, "drive": "position", "strength": 8, "stiff": 1, "damp": 10, "touches": "nothing", "push": "y",
                 "parts": [_ball(16, [0, 8, 0], 0.01, skin), _rod(16, 40, [0, 28, 0], 0.03, skin, looks="fingertip")]}],
            "works": [{"name": "pad", "kind": "cells", "tool": "finger", "tip": [0, 0, 0], "table": "panel", "at": [-SIDE / 2, 6.6, -SIDE / 2], "wide": SIDE, "deep": SIDE, "columns": 8, "rows": 8, "spot": "cell", "film": "film", "volts": "supply"}],
            "test": {"inputs": {"pad_row3": 487424, "pad_row4": 487424, "pad_volts": 300, "hand_target": 0, "finger_target": 0}, "duration": 2}}


def panel() -> dict[str, Any]:
    finger = _formulas("The finger", "It goes down on the panel and up again, slowly, or is held by hand: turn auto off and use press.", _v(("every", 4, "s"), ("supply", 300, "V")),
                       {"press": "", "auto": "", "side": "mm"},
                       {"height": ("8 - 11*(0.5 - 0.5*cos(6.2832*t/every) if auto > 0.5 else press)", "mm"), "across": ("side", "mm"), "volts": ("supply", "V")}, {"auto": 1})
    knob = lambda name, high, value, step=0: {"name": name, "part": "slider", "set": {"minimum": 0, "maximum": high, "value": value, "step": step}}          # noqa: E731
    return {"kind": "system", "name": "Haptic panel with its firmware", "description": "A flat panel of 64 electroosmotic pumps that raise its film into shapes, as in Flat Panel Haptics (CMU, 2023), shaped by the firmware of an emulated STM32F405: "
            "a key that gives way under the finger (shape 2), a wave (1), letters (3).",
            "step": 0.002, "values": [],
            "members": [knob("shape", 3, 2, 1), knob("auto", 1, 1, 1), knob("press", 1, 0), {"name": "side", "part": "slider", "set": {"minimum": -28, "maximum": 28, "value": 0}}, {"name": "controller", "part": "emulation_haptic_panel_f405"},
                        {"name": "finger", "doc": finger}, {"name": "machine", "doc": panel_mechanics()}, {"name": "above", "part": "camera_view"}, {"name": "says", "part": "serial_monitor"}, {"name": "felt", "part": "oscilloscope"}],
            "wires": [{"a": a, "b": b} for a, b in (
                ("shape.value", "controller.shape"), ("auto.value", "finger.auto"), ("press.value", "finger.press"), ("side.value", "finger.side"), *((f"controller.row{k}", f"machine.pad_row{k}") for k in range(8)),
                ("finger.volts", "machine.pad_volts"), ("finger.height", "machine.finger_target"), ("finger.across", "machine.hand_target"), ("machine.pad_force", "machine.finger_push"), ("machine.pad_force", "controller.force"),
                ("machine.uart:pad", "above.A"), ("controller.uart:console", "says.A"), ("machine.pad_force", "felt.A"), ("machine.finger_position", "felt.B"), ("machine.pad_top", "felt.C"), ("machine.pad_power", "felt.D"))], "pins": []}
