"""A Spartan-6 configuration image as a compiled model with named pins, for the ``FpgaPins`` Renode peripheral.

    python -m embeddyn.mechatronics.fpga.spartan6 top.bit board.ucf out/ --part xc6slx9-tqg144 --clock CLK=20000000
    python -m embeddyn.mechatronics.fpga.spartan6 top.mcs board.ucf out/ --part xc6slx9-tqg144 --clock CLK=20000000 --flash M25P40

Both files are first programmed into an emulated chip by the real openFPGALoader, each on its own route (see
:mod:`embeddyn.mechatronics.jtag`): a ``.bit`` into the FPGA itself, a ``.mcs`` through a bridge design into the flash,
from which the FPGA then configures itself. What the chip holds afterwards is what runs. ``--direct`` skips the
programming and reads the file as it is; the flat bytes of a flash (``.bin``) are always read so.

The image is decoded back into the logic it configures; the ``.ucf`` names
the pads. PLL outputs are generated from the pad clock by the ratio the image sets. The database of the part comes
from ``PRJCOMBINE_SPARTAN6``. No pad, routing or logic delays, and the PLLs are locked from the start.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .. import jtag
from . import PILOT, RUNTIME


def header(verilog: str, clocks: dict[str, int], module: str) -> str:
    """fpga_pins.h: the model's pins by name. Clocks are toggled by the runner and are not inputs."""
    pins = {way: re.findall(rf"^{way} (\w+);$", verilog, re.M) for way in ("input", "output")}
    inputs = [name for name in pins["input"] if name not in clocks]
    if len(pins["output"]) > 128:
        raise ValueError(f"{len(pins['output'])} output pins; the interface carries 128")
    # a pad clock that only feeds PLLs does not have to be toggled
    used = {name: hz for name, hz in clocks.items() if _used(verilog, name)}
    lines = [f'#include "V{module}.h"', f"using Design = V{module};",
             f"constexpr int INPUTS = {len(inputs)}, OUTPUTS = {len(pins['output'])}, CLOCKS = {len(used)};",
             f"constexpr uint64_t CLOCK_HZ[] = {{{', '.join(str(hz) for hz in used.values())}}};",
             f'constexpr const char* INPUT_NAMES = "{" ".join(inputs)}";',
             f'constexpr const char* OUTPUT_NAMES = "{" ".join(pins["output"])}";',
             "inline void connect(Design& d, CData** in, CData** out, CData** clock)", "{"]
    for array, names in (("in", inputs), ("out", pins["output"]), ("clock", used)):
        lines += [f"    {array}[{i}] = &d.{name};" for i, name in enumerate(names)]
    return "\n".join(lines + ["}", ""])


def _used(verilog: str, name: str) -> bool:
    alias = re.search(rf"^wire (\w+) = {name};$", verilog, re.M)
    if not alias:
        return True
    return len(re.findall(rf"\b{alias[1]}\b", verilog)) > 1


def configuration(file: Path, part: str, flash: str | None = None, direct: bool = False) -> tuple[bytes, dict]:
    """(configuration data, how they got there) of a .bit, .mcs or .bin file."""
    kind = file.suffix.lower()
    if direct or kind not in (".bit", ".mcs"):
        data = jtag.intel_hex(file.read_text(encoding="ascii")) if kind == ".mcs" else file.read_bytes()
        return data, {"route": "direct"}
    done = jtag.program(file, part.replace("-", ""), flash)
    return done.configuration, {"route": done.route, "bridge": done.bridge, "flash": flash if done.route == "flash" else None}


def build(image: Path, constraints: Path, out: Path, *, part: str, clocks: dict[str, int], jobs: int = 4,
          flash: str | None = None, direct: bool = False) -> dict:
    """Program and decode the image and compile it to ``out/fpga.so``; returns the decoder's report with the clocks used."""
    if str(PILOT) not in sys.path:
        sys.path.insert(0, str(PILOT))
    from xilinx import spartan6

    data, loaded = configuration(image, part, flash, direct)
    out.mkdir(parents=True, exist_ok=True)
    held = out / "configuration.bin"
    held.write_bytes(data)
    sources, _, report = spartan6.build(held, constraints, out, part)
    verilog = sources[0].read_text()
    clocks = dict(clocks)
    pads = dict((wire, pad) for wire, pad in re.findall(r"^wire (\w+_pad\d) = (\w+);$", verilog, re.M))
    for name, clock in report["generated_clocks"].items():
        source = pads.get(clock["source"], clock["source"])
        if source not in clocks:
            raise ValueError(f"{name} is made from {source}: give its frequency")
        clocks[name] = clocks[source] * clock["multiply"] // clock["divide"]
    module = spartan6.MODULE
    (out / "fpga_pins.h").write_text(header(verilog, clocks, module))
    tools = Path(os.environ.get("OSS_CAD_SUITE_ROOT", "/nonexistent"))
    verilator = shutil.which("verilator") or str(tools / "bin/verilator")
    environment = {**os.environ, "PATH": f"{tools / 'bin'}:{os.environ['PATH']}"}
    objects = out / "obj"
    command = [verilator, "--cc", "--exe", "--build", "-O3", "--top-module", module, "-Wno-fatal", "-Wno-lint",
               "-CFLAGS", f"-O3 -march=native -fPIC -I{out.resolve()}", "-LDFLAGS", "-shared", "-Mdir", str(objects),
               "-o", str((out / "fpga.so").resolve()), "-j", str(jobs), *map(str, sources), str(RUNTIME / "pins.cpp")]
    done = subprocess.run(command, env=environment, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"Verilator failed:\n{(done.stdout + done.stderr)[-3000:]}")
    report.update(clocks=clocks, loaded=loaded)
    (out / "report.json").write_text(json.dumps(report, indent=1))
    return report


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("image", type=Path)
    parser.add_argument("constraints", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--part", required=True, help="for example xc6slx9-tqg144")
    parser.add_argument("--clock", action="append", default=[], metavar="PORT=HZ", required=True)
    parser.add_argument("--flash", help="the flash chip beside the FPGA, for a .mcs file: for example M25P40")
    parser.add_argument("--direct", action="store_true", help="read the file without programming an emulated chip")
    given = parser.parse_args(arguments)
    clocks = {name: int(hz) for name, _, hz in (item.partition("=") for item in given.clock)}
    try:
        report = build(given.image, given.constraints, given.out, part=given.part, clocks=clocks, flash=given.flash,
                       direct=given.direct)
    except jtag.ProgramError as error:
        raise SystemExit(str(error)) from None
    print(json.dumps({k: report[k] for k in ("loaded", "part", "luts", "flip_flops", "lut_memories", "clocks") if k in report}, indent=1))


if __name__ == "__main__":
    main()
