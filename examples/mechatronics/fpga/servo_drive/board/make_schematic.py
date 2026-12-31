#!/usr/bin/env python3
"""Writes servo-drive.yaml, the Lab schematic of the servo drive, from the FPGA's pin names (after make model)."""
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parents[1]
header = (HERE / "build/image/fpga_pins.h").read_text()
inputs, outputs = (re.search(rf'{kind}_NAMES = "([^"]*)"', header).group(1).split() for kind in ("INPUT", "OUTPUT"))
FPGA, MOTORS = 0xF0900000, 0xF0901000
signals, gui, layout = {}, [], {}


def pin(signal, address, direction, label, unit="", real=False, initial=0.0, wired=False):
    given = signals.setdefault(signal, {"domain": "firmware", "unit": unit, "initial": initial})
    if direction == "input" and not wired:
        given["domain"] = "environment"
    return {"signal": signal, "object": "sysbus", "property": "sysbus", "address": address,
            **({"float32": True} if real else {"width": 4}), "direction": direction, "label": label, **({"wired": True} if wired else {})}


def level_in(name): return FPGA + 0x300 + 4 * inputs.index(name)
def level_out(name): return FPGA + 0x100 + 4 * outputs.index(name)
def share_out(name): return FPGA + 0x500 + 4 * outputs.index(name)


# The wires between the chips are part of the Renode machine: one end reads the level, the other is only drawn.
mcu = [pin("board.spi", FPGA, "output", "SSI0, PA2-PA5 (transfers)")]
fpga = [pin("board.spi", FPGA, "input", "SPI slave (transfers)", wired=True)]
motors = []
for name, gpio, core in (("WD0", "PB2", "M3"), ("WD1", "PB3", "C28x")):
    mcu.append(pin(f"board.{name}", level_in(name), "output", f"{name} ({gpio}, {core})"))
    fpga.append(pin(f"board.{name}", level_in(name), "input", name, wired=True))
for name, gpio, real in (("TICK", "PB0", True), ("FAULT_N", "PB1", False)):
    address = share_out(name) if real else level_out(name)
    fpga.append(pin(f"board.{name}", address, "output", name + (" (duty)" if real else ""), real=real))
    mcu.append(pin(f"board.{name}", address, "input", f"{name} ({gpio})", real=real, wired=True))
for name in (f"M{axis}_{leg}" for axis in (1, 2) for leg in ("AH", "AL", "BH", "BL")):
    fpga.append(pin(f"board.{name}", share_out(name), "output", f"{name} (duty)", real=True))
    motors.append(pin(f"board.{name}", share_out(name), "input", name, real=True, wired=True))
for name in (f"ENC{axis}_{line}" for axis in (1, 2) for line in "ABZ"):
    motors.append(pin(f"board.{name}", level_in(name), "output", name))
    fpga.append(pin(f"board.{name}", level_in(name), "input", name, wired=True))
fpga.append(pin("fpga.speed", FPGA + 0x14, "input", "clock speed (1 = real)", real=True, initial=0.02))
for name in ("RST_N", "ESTOP_N", "DIN0", "DIN1", "DIN2", "DIN3"):
    fpga.append(pin(f"fpga.{name}", level_in(name), "input", name, initial=1.0 if name.endswith("_N") else 0.0))
for name in ("LED0", "LED1", "LED2", "LED3"):
    fpga.append(pin(f"fpga.{name}", level_out(name), "output", name))
for axis in (1, 2):
    base = MOTORS + 0x10 * (axis - 1)
    motors += [pin(f"motor{axis}.position", base, "output", f"axis {axis} position", "mm", real=True),
               pin(f"motor{axis}.speed", base + 4, "output", f"axis {axis} speed", "mm/s", real=True),
               pin(f"motor{axis}.load", base + 12, "input", f"axis {axis} load", real=True)]


def add(ident, kind, part, icon, label, settings, ports, at):
    gui.append({"id": ident, "kind": kind, "part": part, "label": label, "icon": icon, "settings": settings,
                "ports": [{"name": n, "direction": "out" if kind == "source" else "in", "unit": ""} for n, _ in ports],
                "channels": dict(ports)})
    layout[ident] = list(at)


def switch(name, label, at, value=0.0, momentary=False):
    add(name.lower(), "source", "switch", "switch", label, {"off": 0.0, "on": 1.0, "value": value, "momentary": momentary, "unit": ""},
        [("value", f"fpga.{name}")], at)


def slider(ident, label, signal, low, high, value, step, unit, at):
    add(ident, "source", "slider", "slider", label, {"minimum": low, "maximum": high, "value": value, "unit": unit, "step": step},
        [("value", signal)], at)


def many(ident, part, icon, label, settings, names, at):
    add(ident, "instrument", part, icon, label, settings, list(zip("ABCDEFGH", names)), at)


signals["target"] = {"domain": "environment", "unit": "mm", "initial": 0.0}
signals["can"] = {"domain": "environment", "kind": "event"}
for name, unit in (("nmt_state", ""), ("nodes_operational", ""), ("axis_position_mm", "mm")):
    signals[f"master.{name}"] = {"domain": "firmware", "unit": unit, "initial": 0.0}

A, B, C, D = 40, 460, 900, 1380
layout.update(master=[A, 170], bus_can=[A, 430], mcu=[B, 60], fpga=[C, 60], motors=[D, 60])
slider("target", "Target, axis 1", "target", -5.0, 5.0, 0.0, 0.1, "mm", (A, 60))
slider("clock", "FPGA clock speed", "fpga.speed", 0.0, 1.0, 0.02, 0.01, "", (B, 330))
switch("ESTOP_N", "Emergency stop (off = pressed)", (A, 620), 1.0)
switch("DIN0", "Fault reset", (A, 690), momentary=True)
switch("RST_N", "FPGA reset (off = reset)", (A, 760), 1.0)
for k in (1, 2, 3):
    switch(f"DIN{k}", f"Input {k}", (A + 210 * (k - 1), 830))
slider("load1", "Load, axis 1", "motor1.load", -0.5, 0.5, 0.0, 0.05, "", (D, 520))
slider("load2", "Load, axis 2", "motor2.load", -0.5, 0.5, 0.0, 0.05, "", (D + 220, 520))
for k, (label, color) in enumerate((("Alive", "#34c759"), ("Bridges on", "#0a84ff"), ("Fault", "#ff3b30"), ("Operational", "#34c759"))):
    add(f"led{k}", "instrument", "led", "led", label, {"threshold": 0.5, "color": color}, [("A", f"fpga.LED{k}")], (C + 210 * (k % 2), 760 + 70 * (k // 2)))
many("motion", "oscilloscope", "scope", "Target and positions", {"timebase": 1.0, "mode": "roll", "layout": "overlay"},
     ["target", "motor1.position", "motor2.position"], (B, 440))
many("bridges", "data_table", "table", "Bridge duty", {},
     [f"board.M{axis}_{leg}" for axis in (1, 2) for leg in ("AH", "AL", "BH", "BL")], (D, 640))

ORDER = ["target", "motion", "estop_n", "din0", "bridges", "clock"]              # the instruments below the schematic
gui.sort(key=lambda n: ORDER.index(n["id"]) if n["id"] in ORDER else len(ORDER) + (n["part"] != "led"))
project = {
    "name": "servo-drive", "step_seconds": 0.005, "duration_seconds": 3600.0, "signals": signals,
    "instances": {
        "mcu": {"domain": "firmware", "options": {
            "backend": "renode", "launch": True, "machine": "servo", "port": "auto", "script": "board/lab.resc", "fpga": {"design": "fpga.json"},
            "can": {"bus": "extcan", "signal": "mcu.can", "publish": "can", "subscribe": "can", "name": "mcu"},
            "inline_bindings": mcu}},
        "fpga": {"domain": "firmware", "options": {"backend": "renode-part", "of": "mcu", "fpga": True, "inline_bindings": fpga}},
        "motors": {"domain": "firmware", "options": {"backend": "renode-part", "of": "mcu", "inline_bindings": motors}},
        "master": {"domain": "firmware", "model": "embeddyn.mechatronics.comms.boards:CanopenMaster", "options": {
            "backend": "python", "parameters": {"node_id": 1, "nodes": [2], "heartbeat_ms": 500.0, "sync_ms": 50.0},
            "inputs": {"target_mm": "target"},
            "outputs": {n: f"master.{n}" for n in ("nmt_state", "nodes_operational", "axis_position_mm")},
            "events": {"can_tx": "can"}, "subscribe": {"can_rx": "can"}}}},
    "metadata": {
        "description": "A two-axis servo drive: a dual-core F28M35H52C1 (Cortex-M3 and C28x) and an XC7A35T. The Lab builds "
                       "the FPGA from its HDL; fpga.json can choose its bitstream, decoded back into logic.",
        "analyzer": {"topics": ["can"], "canopen": {"master": 1, "nodes": {1: "master", 2: "servo drive"}}},
        "gui": {"layout": layout, "nodes": gui, "view": {"groups": [
            {"id": "inputs", "label": "Buttons and inputs", "members": [n["id"] for n in gui if n["part"] == "switch"]},
            {"id": "lamps", "label": "LEDs", "members": [n["id"] for n in gui if n["part"] == "led"]},
            {"id": "loads", "label": "Loads", "members": ["load1", "load2"]}]}}}}
target = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "servo-drive.yaml"
target.write_text("# Made by board/make_schematic.py; open it in the Lab.\n"
                  + yaml.safe_dump(project, sort_keys=False, allow_unicode=True, width=110))
print(f"{target.name}: {len(signals)} signals, {len(gui)} controls and instruments")
