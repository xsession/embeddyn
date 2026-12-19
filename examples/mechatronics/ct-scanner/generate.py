#!/usr/bin/env python3
"""A dummy CT scanner as a load test: write its project files at any size.

The scanner is made up, not a model of any product. It has the parts a CT has, each as the kind of emulation
embeddyn offers for it:

* **Motion and supervision, on CAN** (behaviour models, `ct-scanner.yaml`, a system file built from
  `blocks/axis.yaml`): one CANopen segment per axis
  controller (gantry rotation, gantry tilt, table height, table travel, two collimator blades, the filter
  wheel). Each segment has a master that boots it and sends SYNC and the set-point, a drive that follows it,
  and sensor nodes (temperatures, positions) that report on their own timers.
* **The detector, as emulated firmware** (`detector-ring-N.yaml`): rings of data-acquisition modules. Each
  module is an LP-MSPM0C1104 running the real `mspm0c1104-uartnet` firmware in Renode; a ring is one
  multi-drop UART line whose first node polls the others.

    python generate.py                               # the default size
    python generate.py --sensors 20 --modules 124 --rings 8 --servers 2

`stress.py` generates growing sizes, runs them and measures.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
AXES = [  # name, unit, set-point waveform (amplitude, offset, frequency), what it is
    ("rotation", "deg", ("sawtooth", 180.0, 180.0, 2.0), "gantry rotation, two turns a second"),
    ("tilt", "deg", ("sine", 15.0, 0.0, 0.2), "gantry tilt"),
    ("table_height", "mm", ("square", 60.0, 700.0, 0.25), "patient table, vertical"),
    ("table_travel", "mm", ("sawtooth", 400.0, 400.0, 0.5), "patient table, into the bore"),
    ("collimator_a", "mm", ("square", 10.0, 20.0, 1.0), "collimator blade A"),
    ("collimator_b", "mm", ("square", 10.0, 20.0, 1.0), "collimator blade B"),
    ("filter", "deg", ("square", 45.0, 45.0, 0.5), "bow-tie filter wheel"),
]
FIRMWARE = "../firmware/mspm0c1104-uartnet/build/lp_mspm0c1104.elf"


def project(axes: int, sensors: int, duration: float, step: float) -> dict:
    """The CAN side: `axes` segments, each with a master, a drive and `sensors` sensor nodes."""
    if not 1 <= axes <= len(AXES):
        raise SystemExit(f"--axes takes 1..{len(AXES)}")
    if not 0 <= sensors <= 124:
        raise SystemExit("--sensors takes 0..124 (CANopen node ids 3..126)")
    instances: dict = {}
    signals: dict = {}
    metrics: dict = {}
    for name, unit, (waveform, amplitude, offset, frequency), what in AXES[:axes]:
        bus = f"{name}_can"
        ids = list(range(2, 3 + sensors))
        instances[f"{name}_setpoint"] = {
            "domain": "environment", "model": "embeddyn.mechatronics.gui.sources:FunctionGenerator",
            "options": {"backend": "python",
                        "parameters": {"waveform": waveform, "amplitude": amplitude, "offset": offset, "frequency": frequency},
                        "outputs": {"value": f"{name}.target"}}}
        instances[bus] = {
            "domain": "electrical", "model": "embeddyn.mechatronics.comms.can:CanBus",
            "options": {"backend": "python", "parameters": {"bitrate": 1000000},
                        "outputs": {"load": f"{bus}.load", "load_avg": f"{bus}.load_avg", "frames": f"{bus}.frames"},
                        "subscribe": {"tx": f"{bus}.tx"}, "events": {"wire": bus}}}
        instances[f"{name}_master"] = {
            "domain": "firmware", "model": "embeddyn.mechatronics.comms.boards:CanopenMaster",
            "options": {"backend": "python", "parameters": {"node_id": 1, "nodes": ids, "sync_ms": 5.0},
                        "inputs": {"target_mm": f"{name}.target"},
                        "outputs": {"nodes_operational": f"{name}.nodes_operational", "axis_position_mm": f"{name}.reported",
                                    "nodes_lost": f"{name}.nodes_lost"},
                        "events": {"can_tx": f"{bus}.tx"}, "subscribe": {"can_rx": bus}}}
        instances[f"{name}_drive"] = {
            "domain": "firmware", "model": "embeddyn.mechatronics.comms.boards:AxisNode",
            "options": {"backend": "python", "parameters": {"node_id": 2, "max_speed": 2000.0, "acceleration": 20000.0},
                        "outputs": {"position_mm": f"{name}.position", "velocity_mm_s": f"{name}.velocity"},
                        "events": {"can_tx": f"{bus}.tx"}, "subscribe": {"can_rx": bus}}}
        signals[f"{name}.target"] = {"domain": "environment", "unit": unit, "initial": 0.0, "description": what}
        for key, domain in (("load", "electrical"), ("load_avg", "electrical"), ("frames", "electrical")):
            signals[f"{bus}.{key}"] = {"domain": domain, "initial": 0.0}
        for key in ("nodes_operational", "reported", "nodes_lost", "position", "velocity"):
            signals[f"{name}.{key}"] = {"domain": "firmware", "initial": 0.0}
        for index in range(sensors):
            node = 3 + index
            sensor = f"{name}_sensor{node:03d}"
            instances[sensor] = {
                "domain": "firmware", "model": "embeddyn.mechatronics.comms.boards:SensorNode",
                "options": {"backend": "python",
                            # periods spread from 10 to 50 ms; a limit most never reach, so the bus is not all alarms
                            "parameters": {"node_id": node, "period_ms": 10.0 + (index % 5) * 10.0, "temp_limit": 60.0 + index},
                            "inputs": {"distance_mm": f"{name}.position"},
                            "outputs": {"temperature_c": f"{sensor}.temperature_c"},
                            "events": {"can_tx": f"{bus}.tx"}, "subscribe": {"can_rx": bus}}}
            signals[f"{sensor}.temperature_c"] = {"domain": "firmware", "unit": "degC", "initial": 25.0}
        metrics[f"{name}_bus_load"] = {"type": "stats", "signal": f"{bus}.load_avg"}
    return {
        "name": "ct-scanner", "step_seconds": step, "duration_seconds": duration,
        "metadata": {"description": f"Dummy CT scanner load test: {axes} CANopen segments (1 Mbit/s), each a master, a drive "
                                    f"and {sensors} sensor nodes: {axes * (2 + sensors)} nodes. Written by generate.py."},
        "instances": instances, "signals": signals, "metrics": metrics,
    }


def system(axes: int, sensors: int, duration: float, step: float, block: str = "blocks/axis.yaml") -> dict:
    """The CAN side as a system file: one `blocks/axis.yaml` element per axis (what `ct-scanner.yaml` is).
    Compiled (embeddyn.mechatronics.system) it is `project()` with hierarchical names: `rotation.can` for the bus
    `rotation_can`, `rotation.sensor003.temperature_c` for `rotation_sensor003.temperature_c`."""
    if not 1 <= axes <= len(AXES):
        raise SystemExit(f"--axes takes 1..{len(AXES)}")
    if not 0 <= sensors <= 124:
        raise SystemExit("--sensors takes 0..124 (CANopen node ids 3..126)")
    contains = {}
    for name, unit, (waveform, amplitude, offset, frequency), what in AXES[:axes]:
        contains[name] = {"use": block, "with": {"sensors": "${sensors}", "unit": unit, "waveform": waveform,
                                                 "amplitude": amplitude, "offset": offset, "frequency": frequency,
                                                 "description": what}}
    return {
        "system": "ct-scanner", "schema_version": 3,
        "metadata": {"description": f"Dummy CT scanner load test: {axes} CANopen segments (1 Mbit/s), each a master, "
                                    f"a drive and {sensors} sensor nodes: {axes * (2 + sensors)} nodes. Written by generate.py."},
        "step_seconds": step, "duration_seconds": duration, "params": {"sensors": sensors}, "contains": contains,
    }


def ring(index: int, modules: int, servers: int) -> dict:
    """One detector ring: `modules` emulated MCUs on a UART line (the first one polls the rest)."""
    if not 2 <= modules <= 124:
        raise SystemExit("--modules takes 2..124 (what the firmware and the line are verified for)")
    spec = {
        "name": f"detector-ring-{index}", "board": "lp_mspm0c1104", "nodes": modules, "firmware": FIRMWARE,
        "uart": "sysbus.uart0", "baud": 115200, "node_id": {"address": 0x3FF8, "width": 4, "count": True},
        "quantum": 0.0001, "line": {}, "monitor": {"protocol": "uartnet", "topic": f"ring{index}"},
    }
    if servers > 1:
        spec["servers"] = servers
    return spec


def write(folder: Path, axes: int, sensors: int, modules: int, rings: int, servers: int, duration: float, step: float) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("detector-ring-*.yaml"):
        old.unlink()
    data = project(axes, sensors, duration, step)
    block = "blocks/axis.yaml" if folder.resolve() == HERE else str(HERE / "blocks" / "axis.yaml")
    (folder / "ct-scanner.yaml").write_text(yaml.safe_dump(system(axes, sensors, duration, step, block), sort_keys=False,
                                                           width=120), encoding="utf-8")
    files = []
    for index in range(1, rings + 1):
        spec = ring(index, modules, servers)
        if folder != HERE:                                # a size written elsewhere still finds the firmware
            spec["firmware"] = str((HERE / FIRMWARE).resolve())
        path = folder / f"detector-ring-{index}.yaml"
        path.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
        files.append(path)
    return {"can_nodes": axes * (2 + sensors), "can_segments": axes, "instances": len(data["instances"]),
            "signals": len(data["signals"]), "mcus": rings * modules, "rings": rings, "ring_files": [str(p) for p in files]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=HERE, help="folder for the files (default: beside this script)")
    parser.add_argument("--axes", type=int, default=len(AXES), help="CANopen segments, one per axis controller (1..7)")
    parser.add_argument("--sensors", type=int, default=6, help="sensor nodes per segment (0..124)")
    parser.add_argument("--modules", type=int, default=32, help="emulated MCUs per detector ring (2..124)")
    parser.add_argument("--rings", type=int, default=2, help="detector rings, one Renode emulation each")
    parser.add_argument("--servers", type=int, default=1, help="split each ring over this many Renode processes")
    parser.add_argument("--duration", type=float, default=2.0, help="virtual seconds of the CAN side")
    parser.add_argument("--step", type=float, default=5.0e-4, help="co-simulation step [s]")
    args = parser.parse_args()
    size = write(args.out, args.axes, args.sensors, args.modules, args.rings, args.servers, args.duration, args.step)
    print(f"{args.out}: {size['can_nodes']} CAN nodes on {size['can_segments']} segments, "
          f"{size['mcus']} emulated MCUs in {size['rings']} rings")


if __name__ == "__main__":
    main()
