#!/usr/bin/env python3
"""Run each installed service once, the way the Lab will: every variable the catalog promises points at something that
exists, and the programs start (`--version` and the like). Exit 1 if one fails.

    EMBEDDYN_LOCAL_DATA_DIR=... python tools/services/check.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from embeddyn import services  # noqa: E402

# what to run for each variable that names a program, and what its output must hold
PROBES = {
    "RENODE_BIN": (["--version"], "Renode"),
    "OPENOCD_BIN": (["--version"], "Open On-Chip Debugger"),
    "ARM_GCC": (["--version"], "arm-none-eabi-gcc"),
    "GDB_BIN": (["--version"], "GNU gdb"),
    "EMBEDDYN_NODE": (["--version"], "v"),
    "PIN_CONFIGURATOR_PYTHON": (["-c", "import flask, pdfplumber, waitress; print('pins ok')"], "pins ok"),
    "OPENFPGALOADER_EXECUTABLE": (["--version"], "openFPGALoader"),
    "SOLIDCRAFT_CLI": (["--version"], ""),
}
ON_PATH = {"gdb-mcu": [("pic30-elf-gdb", ["-nx", "-batch", "-ex", "set architecture pic30"]),
                       ("c28x-elf-gdb", ["-nx", "-batch", "-ex", "set architecture c28x"])],
           "fpga-tools": [("yosys", ["-V"])]}


def main() -> int:
    found = services.installed()
    if not found:
        print("no services installed", file=sys.stderr)
        return 1
    values, _ = services.environment(found)
    failed = []
    for service in services.CATALOG:
        if service.name not in found:
            continue
        for variable in service.env:
            if variable not in values:
                failed.append(f"{service.name}: {variable} names nothing in {found[service.name]['folder']}")
        for variable, (args, expected) in PROBES.items():
            if variable not in service.env or variable not in values:
                continue
            try:
                result = subprocess.run([values[variable], *args], capture_output=True, text=True, timeout=120)
                output = result.stdout + result.stderr
                ok = (result.returncode == 0 or variable == "OPENOCD_BIN") and expected in output
            except (OSError, subprocess.TimeoutExpired) as error:
                output, ok = str(error), False
            print(f"{'ok  ' if ok else 'FAIL'} {service.name}: {variable} {' '.join(args)}: {output.strip().splitlines()[:1]}")
            if not ok:
                failed.append(f"{service.name}: {variable}")
        # Prefer this tool's own DLLs over DLLs shipped by other toolchains.
        _, folders = services.environment({service.name: found[service.name]})
        env = {**os.environ, **values, "PATH": os.pathsep.join([*folders, os.environ.get("PATH", "")])}
        for program, args in ON_PATH.get(service.name, []):
            try:
                executable = shutil.which(program, path=os.pathsep.join(folders))
                if not executable:
                    raise FileNotFoundError(f"{program} missing from {folders}")
                result = subprocess.run([executable, *args], capture_output=True, text=True, timeout=120, env=env)
                ok = result.returncode == 0
                output = result.stdout + result.stderr
                if not ok:
                    output = f"{executable} exited {result.returncode} (0x{result.returncode & 0xffffffff:08X})\n{output}"
            except OSError as error:
                ok, output = False, str(error)
            print(f"{'ok  ' if ok else 'FAIL'} {service.name}: {program}: {output.strip().splitlines()[:1]}")
            if not ok:
                failed.append(f"{service.name}: {program}")
    for line in failed:
        print("FAILED", line, file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
