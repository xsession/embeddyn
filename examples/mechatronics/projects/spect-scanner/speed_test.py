"""How fast does this computer run a scanner with several controllers?

    python speed_test.py 4 8 12 [--seconds 0.3] [--step 1e-4] [--one-by-one]

Each controller is the gantry firmware in an emulator of its own, stopped and read once in every step, as in a real project.
Prints the wall time for one simulated second, without the time the emulators need to start.
"""
import argparse
import json
import os
import time
from pathlib import Path

import yaml

from embeddyn.mechatronics.factory import build_adapters
from embeddyn.mechatronics.model import MechatronicProject
from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator

HERE = Path(__file__).resolve().parent


def project(controllers: int, seconds: float, step: float) -> dict:
    instances, signals = {}, {}
    for n in range(controllers):
        name = f"mcu{n + 1}"
        signals |= {f"{name}.angle": {"domain": "firmware", "initial": 0.0}, f"{name}.torque": {"domain": "firmware", "initial": 0.0}, f"{name}.encoder": {"domain": "mechanical", "kind": "discrete", "initial": 0.0},
                    f"{name}.ticks": {"domain": "firmware", "initial": 0.0}, f"{name}.stop_chain": {"domain": "electrical", "kind": "discrete", "initial": 1.0}}
        instances[name] = {"domain": "firmware", "options": {
            "backend": "renode", "launch": True, "api": "message", "machine": "gantry", "port": "auto", "script": str(HERE / "renode/stm32l476-gantry.resc"), "firmware": str(HERE / "firmware/gantry-l476.elf"),
            "inline_bindings": [{"signal": f"{name}.encoder", "property": "sysbus", "direction": "input", "object": "sysbus", "address": 0x40000424, "width": 4, "signed": True},
                                {"signal": f"{name}.stop_chain", "property": "gpio", "direction": "input", "object": "sysbus.gpioPortC", "pin": 5},
                                {"signal": f"{name}.ticks", "property": "sysbus", "direction": "output", "object": "sysbus", "address": 0x20000100, "width": 4},
                                {"signal": f"{name}.angle", "property": "sysbus", "direction": "output", "object": "sysbus", "address": 0x20000114, "float32": True},
                                {"signal": f"{name}.torque", "property": "sysbus", "direction": "output", "object": "sysbus", "address": 0x2000011C, "float32": True}]}}
    return {"name": f"speed-{controllers}", "step_seconds": step, "duration_seconds": seconds, "metadata": {"description": "speed test"}, "instances": instances, "signals": signals}


def measure(path: Path, one_by_one: bool) -> dict:
    project = MechatronicProject.load(path)
    runtime = CoSimulationOrchestrator(project, build_adapters(project))
    runtime.parallel = not one_by_one
    asked = time.perf_counter()
    rows = runtime.iterate()
    next(rows)
    begun = time.perf_counter()
    for last in rows:
        pass
    wall = time.perf_counter() - begun
    alive = sum(last[f"mcu{n + 1}.ticks"] >= 900 * project.duration_seconds for n in range(len(project.instances)))      # its control loop has run 1000 times a second
    return {"controllers": len(project.instances), "step_us": project.step_seconds * 1e6, "side_by_side": not one_by_one, "start_s": round(begun - asked, 1),
            "wall_s_for_1_s": round(wall / project.duration_seconds, 1), "ms_for_a_step": round(1000 * wall * project.step_seconds / project.duration_seconds, 2), "working": alive}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("controllers", type=int, nargs="+")
    parser.add_argument("--seconds", type=float, default=0.3)
    parser.add_argument("--step", type=float, default=1e-4)
    parser.add_argument("--one-by-one", action="store_true", help="step the controllers after each other")
    given = parser.parse_args()
    for count in given.controllers:
        path = Path(os.environ.get("TMPDIR", "/tmp")) / f"speed-{os.getpid()}-{count}.yaml"
        path.write_text(yaml.safe_dump(project(count, given.seconds, given.step)), encoding="utf-8")
        try:
            print(json.dumps(measure(path, given.one_by_one)), flush=True)
        finally:
            path.unlink()


if __name__ == "__main__":
    main()
