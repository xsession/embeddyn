"""An FPGA design as a compiled model with named pins, for the ``FpgaPins`` Renode peripheral: from its HDL or its image.

    python -m embeddyn.mechatronics.fpga.pins top.bit top.xdc out/ --part xc7a35tcsg324-1 --clock CLK=100000000
    python -m embeddyn.mechatronics.fpga.pins top.mcs top.xdc out/ --part xc7a35tcsg324-1 --clock CLK=100000000 --flash S25FL128S
    python -m embeddyn.mechatronics.fpga.pins core.v fifo.v out/ --top core --clock clk=80000000

An image goes through the emulated programming first (see :mod:`embeddyn.mechatronics.jtag`; ``--direct`` skips it) and is
decoded back into the logic it configures: Artix-7 and Spartan-7 with the Project X-Ray database (``XRAY_DB``), Spartan-6
through :mod:`.spartan6`. HDL (``.v``, ``.sv``) is compiled as it is and runs several times faster; it has no clock
generators, so give the clock its logic runs at. Either way the library has the same functions and the same pin names.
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
from . import PILOT, RUNTIME, spartan6, verilate

HDL = (".v", ".sv")


def _tools() -> tuple[Path, dict[str, str]]:
    home = Path(os.environ.get("OSS_CAD_SUITE_ROOT", "/nonexistent")) / "bin"
    return home, {**os.environ, "PATH": f"{home}:{os.environ['PATH']}"}


def compile_library(sources: list[Path], header: str, module: str, out: Path, jobs: int = 4, debug: bool = False) -> Path:
    """``out/fpga.so`` from the design's Verilog and its ``fpga_pins.h``; ``debug``: with its signals in reach of the debugger (:mod:`.debug`)."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "fpga_pins.h").write_text(header)
    if debug:
        library, log = out.resolve() / "obj" / "fpga.so", out.resolve() / "build.log"
        log.touch()
        verilate([Path(s).resolve() for s in sources], module, library, RUNTIME / "pins.cpp", log, 1800, options=["-Wno-lint"],
                 cflags=f"-std=c++17 -O3 -fPIC -I{out.resolve()}", debug=True)
        return library.replace(out / "fpga.so")
    home, environment = _tools()
    command = [shutil.which("verilator") or str(home / "verilator"), "--cc", "--exe", "--build", "-O3", "--top-module", module,
               "-Wno-fatal", "-Wno-lint", "-CFLAGS", f"-O3 -march=native -fPIC -I{out.resolve()}", "-LDFLAGS", "-shared",
               "-Mdir", str(out / "obj"), "-o", str((out / "fpga.so").resolve()), "-j", str(jobs),
               *(str(Path(s).resolve()) for s in sources), str(RUNTIME / "pins.cpp")]
    done = subprocess.run(command, env=environment, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"Verilator failed:\n{(done.stdout + done.stderr)[-3000:]}")
    return out / "fpga.so"


def ports(sources: list[Path], top: str) -> str:
    """The port lines (``input name;``) of an HDL top; every port must be one bit wide."""
    home, environment = _tools()
    reads = "; ".join(f'read_verilog -sv "{Path(s).resolve()}"' for s in sources)
    done = subprocess.run([shutil.which("yosys") or str(home / "yosys"), "-q", "-p", f"{reads}; hierarchy -top {top}; proc; write_json -"],
                          env=environment, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"Yosys failed:\n{(done.stdout + done.stderr)[-2000:]}")
    module = next(m for name, m in json.loads(done.stdout[done.stdout.index("{"):])["modules"].items() if name == top)
    wide = [name for name, port in module["ports"].items() if len(port["bits"]) != 1]
    if wide:
        raise ValueError(f"{', '.join(wide)}: the pins of the top must be one bit wide")
    return "".join(f"{port['direction']} {name};\n" for name, port in module["ports"].items())


def build(files: list[Path], out: Path, *, clocks: dict[str, int], part: str = "", constraints: Path | None = None,
          top: str = "", flash: str | None = None, direct: bool = False, jobs: int = 4, debug: bool = False) -> dict:
    """Compile HDL or a configuration image to ``out/fpga.so``; returns a report, also in ``out/report.json``."""
    files, out = [Path(f) for f in files], Path(out)
    if all(f.suffix.lower() in HDL for f in files):
        if not top:
            raise ValueError("name the top module of the HDL")
        header = spartan6.header(ports(files, top), clocks, top)
        compile_library(files, header, top, out, jobs, debug)
        report = {"model": "rtl", "top": top, "clocks": clocks, "pins": _pins(header)}
        (out / "report.json").write_text(json.dumps(report, indent=1))
        return report
    if len(files) != 1 or constraints is None or not part:
        raise ValueError("an image needs its part and the constraints that name its pads")
    if part.lower().startswith("xc6s"):
        return {"model": "image", **spartan6.build(files[0], constraints, out, part=part, clocks=clocks, flash=flash, direct=direct, jobs=jobs, debug=debug)}
    if str(PILOT) not in sys.path:
        sys.path.insert(0, str(PILOT))
    from xilinx import xray
    data, loaded = spartan6.configuration(files[0], part.split("-")[0], flash, direct)
    out.mkdir(parents=True, exist_ok=True)
    held = out / "configuration.bin"
    held.write_bytes(data)
    sources, _, report = xray.build(held, constraints, out, part)
    verilog, clocks = sources[0].read_text(), dict(clocks)
    if any(entry.get("ports") for entry in report["clock_synthesisers"]) and len(clocks) != 1:
        raise ValueError("a design with a PLL needs exactly one --clock, the pad that feeds it")
    given = next(iter(clocks.values()))
    for entry in report["clock_synthesisers"]:             # outputs that are no plain division are clocks of their own
        for output, port in entry.get("ports", {}).items():
            clocks[port] = round(given * entry["multiply"] / (entry["divide"] * entry["outputs"][output]["divide"]))
    plain = _plain_names(verilog)
    if plain != verilog:
        sources[0].write_text(plain)
        verilog = plain
    module = xray.MODULE
    header = spartan6.header(verilog, clocks, module)
    compile_library(sources, header, module, out, jobs, debug)
    report.update(model="image", clocks=clocks, loaded=loaded, pins=_pins(header))
    (out / "report.json").write_text(json.dumps(report, indent=1))
    return report


def _pins(header: str) -> dict[str, list[str]]:
    """{inputs, outputs, clocks: [name, ...]} of a model, in its order."""
    return {**{way: re.search(rf'{way.upper()[:-1]}_NAMES = "([^"]*)"', header)[1].split() for way in ("inputs", "outputs")},
            "clocks": re.findall(r"^    clock\[\d+\] = &d\.(\w+);", header, re.M)}


def _plain_names(verilog: str) -> str:
    """Bus bits are ports with escaped names in the decoded module: ``\\duty[0]`` becomes ``duty_0``."""
    names = {name: re.sub(r"\W+", "_", name.replace("]", "")) for name in set(re.findall(r"\\(\S+) ", verilog))}
    taken = set(re.findall(r"^(?:input|output) (\w+);$", verilog, re.M))
    double = sorted(name for name, new in names.items() if new in taken or list(names.values()).count(new) > 1)
    if double:
        raise ValueError(f"pins with the same plain name: {', '.join(double)}")
    return re.sub(r"\\(\S+) ", lambda found: names[found[1]], verilog)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", type=Path, nargs="+", metavar="FILE", help="image and constraints, or HDL files; then the output folder")
    parser.add_argument("--part", default="", help="for an image: xc7a35tcsg324-1, xc6slx9-tqg144")
    parser.add_argument("--top", default="", help="for HDL: the top module")
    parser.add_argument("--clock", action="append", default=[], metavar="PORT=HZ", required=True)
    parser.add_argument("--flash", help="the flash chip beside the FPGA, for a .mcs file")
    parser.add_argument("--direct", action="store_true", help="read the image without programming an emulated chip")
    given = parser.parse_args(arguments)
    *files, out = given.files
    constraints = files.pop() if files and files[-1].suffix.lower() in (".xdc", ".ucf") else None
    clocks = {name: int(hz) for name, _, hz in (item.partition("=") for item in given.clock)}
    try:
        report = build(files, out, clocks=clocks, part=given.part, constraints=constraints, top=given.top, flash=given.flash,
                       direct=given.direct)
    except (jtag.ProgramError, ValueError) as error:
        raise SystemExit(str(error)) from None
    keys = ("model", "loaded", "part", "luts", "flip_flops", "block_rams", "dsp_slices", "lut_memories", "unnamed_bits", "clocks", "notes")
    print(json.dumps({k: report[k] for k in keys if k in report}, indent=1))


if __name__ == "__main__":
    main()
