"""An FPGA next to the microcontroller: the design runs as a compiled model inside the board's Renode machine.

The FPGA's SPI pins hang on one of the MCU's SPI controllers, so the firmware talks to the design through its real
SPI driver; every byte is clocked into the design pin by pin. The design's other pins (LEDs, buttons, an interrupt
line) are GPIO lines in Renode and signals in the Lab.

A design is described by a small JSON file next to its HDL::

    {
      "name": "spi_bridge", "part": "XC6SLX9-2TQG144C",
      "top": "spi_bridge", "hdl": ["hdl/spi_bridge.v"],
      "clock": {"port": "clk", "hz": 50000000},
      "reset": {"port": "rst_n", "active": "low"},
      "spi": {"sclk": "spi_sclk", "mosi": "spi_mosi", "cs": "spi_cs_n", "miso": "spi_miso", "mode": 0, "hz": 1000000},
      "inputs": [{"port": "btn", "width": 4}],
      "outputs": [{"port": "led", "width": 8}, {"port": "irq"}],
      "model": "netlist"
    }

``model`` chooses what runs: ``rtl`` is the HDL as written; ``netlist`` is the design synthesised by Yosys for the
part's family (Spartan-6: LUT6, CARRY4, FDRE, pad buffers) on the open cell models, so the logic is what the device
would be built from. Neither has pad or routing delays. A bitstream is not produced: Spartan-6 place and route
needs the vendor tool.

Build needs Verilator, a C++ compiler and make on the path (``netlist`` also Yosys); the OSS CAD Suite has all but
the compiler. ``python -m embeddyn.mechatronics.fpga build <design.json>`` builds a model by hand.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RUNTIME = Path(__file__).resolve().parent / "runtime"
PERIPHERAL = RUNTIME / "FpgaSpiBridge.cs"
WINDOW_BASE = 0xF0900000        # the bridge's bus window in the Lab's boards (not hardware)
SPI_LANES = 3                   # input lanes 0, 1, 2: SCLK, MOSI, chip select; output lane 0: MISO
FAMILIES = (("xc6s", r"xc6s|spartan-?6"), ("xc7", r"xc7|artix|kintex|virtex|zynq|spartan-?7"))
NAME = re.compile(r"[A-Za-z_]\w*\Z")


class FpgaError(RuntimeError):
    pass


@dataclass(frozen=True)
class Pin:
    """One bit of a port on a lane of the model."""
    name: str           # "led3", or "irq" for a port one bit wide
    port: str
    bit: int | None
    lane: int


@dataclass(frozen=True)
class Design:
    name: str
    part: str
    top: str
    sources: tuple[Path, ...]
    clock_port: str
    clock_hz: int
    reset_port: str | None
    reset_low: bool
    spi: dict[str, Any]
    inputs: tuple[Pin, ...]         # lanes from 3 up
    outputs: tuple[Pin, ...]        # lanes from 1 up
    model: str
    path: Path | None = None

    @property
    def family(self) -> str | None:
        return next((family for family, pattern in FAMILIES if re.search(pattern, self.part, re.I)), None)

    def input(self, name: str) -> Pin:
        return _named(self.inputs, name, "input")

    def output(self, name: str) -> Pin:
        return _named(self.outputs, name, "output")

    def input_address(self, name: str, base: int = WINDOW_BASE) -> int:
        return base + 0x100 + 4 * self.input(name).lane

    def output_address(self, name: str, base: int = WINDOW_BASE) -> int:
        return base + 4 * self.output(name).lane


def _named(pins: tuple[Pin, ...], name: str, kind: str) -> Pin:
    for pin in pins:
        if pin.name == name:
            return pin
    raise KeyError(f"no {kind} pin {name!r} (known: {', '.join(p.name for p in pins)})")


def _pins(entries: Any, first_lane: int) -> tuple[Pin, ...]:
    pins: list[Pin] = []
    for entry in entries or []:
        entry = {"port": entry} if isinstance(entry, str) else dict(entry)
        port, width = str(entry["port"]), int(entry.get("width", 1))
        if not NAME.match(port) or not 1 <= width <= 32:
            raise FpgaError(f"invalid pin entry {entry!r}")
        for bit in range(width):
            pins.append(Pin(f"{port}{bit}" if width > 1 else port, port, bit if width > 1 else None,
                            first_lane + len(pins)))
    if first_lane + len(pins) > 32:
        raise FpgaError("a design has at most 32 input and 32 output lanes")
    return tuple(pins)


def load(path: str | Path) -> Design:
    """Read a design description; HDL paths are relative to the file."""
    path = Path(path).resolve()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise FpgaError(f"cannot read the FPGA design {path}: {error}") from None
    return parse(data, path.parent, path)


def parse(data: dict[str, Any], folder: Path, path: Path | None = None) -> Design:
    try:
        top = str(data["top"])
        clock = data["clock"]
        spi = dict(data["spi"])
        sources = tuple((folder / str(name)).resolve() for name in data["hdl"])
        reset = data.get("reset") or {}
        design = Design(
            name=str(data.get("name") or top), part=str(data.get("part", "")), top=top, sources=sources,
            clock_port=str(clock["port"]), clock_hz=int(clock["hz"]),
            reset_port=str(reset["port"]) if reset else None,
            reset_low=str(reset.get("active", "low")).lower() != "high",
            spi={"sclk": str(spi["sclk"]), "mosi": str(spi["mosi"]), "cs": str(spi["cs"]), "miso": str(spi["miso"]),
                 "mode": int(spi.get("mode", 0)), "hz": int(spi.get("hz", 1_000_000))},
            inputs=_pins(data.get("inputs"), SPI_LANES), outputs=_pins(data.get("outputs"), 1),
            model=str(data.get("model", "rtl")), path=path)
    except (KeyError, TypeError, ValueError) as error:
        raise FpgaError(f"incomplete FPGA design description: {error!r}") from None
    names = [design.top, design.clock_port, *(design.spi[k] for k in ("sclk", "mosi", "cs", "miso"))]
    if design.reset_port:
        names.append(design.reset_port)
    if not all(NAME.match(name) for name in names):
        raise FpgaError("port and module names must be plain identifiers")
    if design.model not in ("rtl", "netlist"):
        raise FpgaError("model is 'rtl' or 'netlist'")
    if not 0 < design.clock_hz <= 500_000_000 or not 0 <= design.spi["mode"] <= 3 or design.spi["hz"] <= 0:
        raise FpgaError("clock up to 500 MHz, SPI mode 0 to 3, SPI rate above zero")
    if design.spi["hz"] * 8 > design.clock_hz:
        raise FpgaError("the SPI rate must be at most an eighth of the FPGA clock: the design samples its SPI pins")
    for source in sources:
        if not source.is_file():
            raise FpgaError(f"HDL source not found: {source}")
    if not sources:
        raise FpgaError("the design names no HDL source")
    return design


def wrapper(design: Design) -> str:
    """fpga_top: the design's ports on the model's lanes, with a power-on reset of eight clock periods."""
    def vector(pins: tuple[Pin, ...], lane_of: str) -> dict[str, str]:
        ports: dict[str, list[Pin]] = {}
        for pin in pins:
            ports.setdefault(pin.port, []).append(pin)
        return {port: (f"{lane_of}[{bits[0].lane}]" if bits[0].bit is None else
                       "{" + ", ".join(f"{lane_of}[{p.lane}]" for p in reversed(bits)) + "}")
                for port, bits in ports.items()}

    connections = [f".{design.clock_port}(clk_a)", f".{design.spi['sclk']}(pins_in[0])",
                   f".{design.spi['mosi']}(pins_in[1])", f".{design.spi['cs']}(pins_in[2])",
                   f".{design.spi['miso']}(pins_out[0])"]
    if design.reset_port:
        connections.append(f".{design.reset_port}({'reset_done' if design.reset_low else '~reset_done'})")
    connections += [f".{port}({lanes})" for port, lanes in vector(design.inputs, "pins_in").items()]
    connections += [f".{port}({lanes})" for port, lanes in vector(design.outputs, "pins_out").items()]
    used = 1 + len(design.outputs)
    unused = f"    assign pins_out[31:{used}] = {32 - used}'d0;\n" if used < 32 else ""
    return (f"// Generated by embeddyn.mechatronics.fpga for {design.name}: do not edit.\n"
            "module fpga_top(input wire clk_a, clk_b, input wire [31:0] pins_in,\n"
            "                output wire [31:0] pins_out, pins_oe);\n"
            "    reg [3:0] power_on = 4'd0;\n"
            "    wire reset_done = power_on[3];\n"
            "    always @(posedge clk_a) if (!reset_done) power_on <= power_on + 4'd1;\n"
            f"    {design.top} design_top(\n        " + ",\n        ".join(connections) + ");\n"
            f"{unused}    assign pins_oe = 32'h{(1 << used) - 1:08x};\n"
            "endmodule\n")


def tools(design: Design) -> dict[str, str | None]:
    """The programs a build of this design needs, and where they are (None: missing)."""
    wanted = ["verilator", "make", os.environ.get("CXX") or "g++"]
    if design.model == "netlist":
        wanted += ["yosys", "yosys-config"]
    return {name: _which(name) for name in wanted}


def _which(name: str) -> str | None:
    found = shutil.which(name)
    suite = os.environ.get("OSS_CAD_SUITE_ROOT")
    if not found and suite:
        candidate = Path(suite) / "bin" / name
        found = str(candidate) if candidate.is_file() else None
    return found


def _environment() -> dict[str, str]:
    env = dict(os.environ)
    suite = os.environ.get("OSS_CAD_SUITE_ROOT")
    if suite:
        env["PATH"] = str(Path(suite) / "bin") + os.pathsep + env.get("PATH", "")
    return env


def cache_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_FPGA_CACHE")
    if configured:
        return Path(configured).expanduser()
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "embeddyn" / "fpga"


def fingerprint(design: Design) -> str:
    digest = hashlib.sha256()
    for path in (*design.sources, RUNTIME / "model.cpp"):
        digest.update(path.read_bytes())
    digest.update(wrapper(design).encode())
    digest.update(f"{design.model}|{design.part}|{design.top}".encode())
    return digest.hexdigest()[:16]


def _run(command: list[str], cwd: Path, log: Path, timeout: float) -> None:
    with log.open("ab") as stream:
        stream.write(("$ " + " ".join(command) + "\n").encode())
        stream.flush()
        try:
            result = subprocess.run(command, cwd=cwd, env=_environment(), stdout=stream, stderr=subprocess.STDOUT,
                                    timeout=timeout)
        except subprocess.TimeoutExpired:
            raise FpgaError(f"{Path(command[0]).name} did not finish in {timeout:.0f} s (see {log})") from None
    if result.returncode:
        tail = log.read_text(errors="replace").strip().splitlines()[-6:]
        raise FpgaError(f"{Path(command[0]).name} failed (see {log}): " + " | ".join(tail))


def _netlist(design: Design, work: Path, log: Path, timeout: float) -> list[Path]:
    family = design.family
    if family is None:
        raise FpgaError(f"no synthesis family for part {design.part!r}: use \"model\": \"rtl\", or a Spartan-6 or "
                        "7-series part")
    reads = "; ".join(f"read_verilog -sv {json.dumps(str(source))}" for source in design.sources)
    netlist = work / "netlist.v"
    _run([_which("yosys") or "yosys", "-q", "-l", str(work / "yosys.log"), "-p",
          f"{reads}; synth_xilinx -family {family} -top {design.top} -iopad; write_verilog -noattr {netlist.name}"],
         work, log, timeout)
    data = subprocess.run([_which("yosys-config") or "yosys-config", "--datdir"], capture_output=True, text=True,
                          env=_environment(), timeout=60).stdout.strip()
    library = Path(data) / "xilinx" / "cells_sim.v"
    if not library.is_file():
        raise FpgaError(f"the Yosys Xilinx cell models are missing at {library}")
    cells = work / "xilinx_cells_sim.v"
    cells.write_text(re.sub(r"^`timescale.*$", "", library.read_text(), flags=re.M))
    return [netlist, cells]


def cells(netlist: Path) -> dict[str, int]:
    """How many of each library cell a synthesised netlist instantiates."""
    counts: dict[str, int] = {}
    for name in re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s+(?:#\s*\(|\\?\S+\s*\()", netlist.read_text(errors="replace"), re.M):
        counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items()))


def build(design: Design | str | Path, directory: Path | None = None, timeout: float = 600.0,
          force: bool = False) -> dict[str, Any]:
    """Compile the design to ``fpga.so``. A model built from the same sources is reused."""
    if not isinstance(design, Design):
        design = load(design)
    missing = [name for name, found in tools(design).items() if not found]
    if missing:
        raise FpgaError(f"building the FPGA model needs {', '.join(missing)} on the path (set OSS_CAD_SUITE_ROOT "
                        "for Verilator and Yosys)")
    work = Path(directory) if directory else cache_dir() / f"{design.name}-{fingerprint(design)}"
    library, report_path = work / "obj" / "fpga.so", work / "model.json"
    if library.is_file() and report_path.is_file() and not force:
        report = json.loads(report_path.read_text())
        if report.get("fingerprint") == fingerprint(design):
            return {**report, "cached": True}
    if any(ch.isspace() or ch in ';"' for ch in str(work)):
        raise FpgaError(f"the model folder must not contain whitespace, ';' or quotes: {work}")
    work.mkdir(parents=True, exist_ok=True)
    log = work / "build.log"
    log.write_bytes(b"")
    (work / "fpga_top.v").write_text(wrapper(design))
    report: dict[str, Any] = {"name": design.name, "part": design.part, "top": design.top, "model": design.model,
                              "clock_hz": design.clock_hz, "fingerprint": fingerprint(design),
                              "library": str(library), "log": str(log)}
    lenient: list[str] = []
    if design.model == "netlist":
        sources = _netlist(design, work, log, timeout)
        report["cells"] = cells(sources[0])
        lenient = ["-Wno-PINMISSING", "-Wno-PINCONNECTEMPTY"]      # a fitted netlist leaves unused cell pins open
    else:
        sources = list(design.sources)
    if library.parent.is_dir():
        shutil.rmtree(library.parent)
    _run([_which("verilator") or "verilator", "--cc", "--exe", "--build", "-j", "2", "--top-module", "fpga_top",
          "--Mdir", str(library.parent), "-Wno-fatal", "-O3", "--x-assign", "fast", "--x-initial", "fast",
          "--noassert", "-CFLAGS", "-std=c++17 -fPIC -O3", "-LDFLAGS", "-shared",
          *lenient, "-o", library.name, *(str(s) for s in sources), str(work / "fpga_top.v"),
          str(RUNTIME / "model.cpp")], work, log, timeout)
    if not library.is_file():
        raise FpgaError(f"Verilator produced no model (see {log})")
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    return {**report, "cached": False}


SPI_NAMES = {"sclk": r"(^|_)(sclk|sck|scl?k)(_|$)|spi_?clk", "mosi": r"mosi|(^|_)(sdi|si|din)(_|$)",
             "miso": r"miso|(^|_)(sdo|so|dout)(_|$)", "cs": r"(^|_)(cs|csn|ss|ssn|ncs|nss|sel)(_|$)|chip_?sel"}


def from_designer(project: dict[str, Any], files: dict[str, str], folder: Path) -> Path:
    """Write a design description for an OpenHDL Designer project and its generated HDL into ``folder``.

    The clock comes from the project's clock constraint (else its simulation setup), the reset from the simulation
    setup, the SPI pins from the Debug workspace's SPI master (else from their names). Every other port of the top
    unit becomes a pin of the model.
    """
    modules = project.get("modules") or []
    top = next((m for m in modules if project.get("top") in (m.get("id"), m.get("name"))), modules[0] if modules else None)
    if top is None:
        raise FpgaError("the project has no top unit")
    ports = top.get("ports") or []
    if any(port.get("direction") == "inout" for port in ports):
        raise FpgaError("bidirectional ports are not supported by the model's pin interface")
    width = lambda port: int(port["width"]) if str(port.get("width") or "").strip().isdigit() else 1    # noqa: E731
    names = {port["name"]: port for port in ports}
    constraints, simulation = project.get("constraints") or {}, project.get("simulation") or {}
    clocks = [c for c in constraints.get("clocks") or [] if c.get("port") in names and float(c.get("periodNs") or 0) > 0]
    if clocks:
        clock, period = clocks[0]["port"], float(clocks[0]["periodNs"])
    elif simulation.get("clock") in names:
        clock, period = simulation["clock"], float(simulation.get("periodNs") or 10)
    else:
        raise FpgaError("the design needs a clock: add a clock constraint in the Pins workspace")
    hz = 1e9 / period
    hz = round(hz / 1000) * 1000 if abs(round(hz / 1000) * 1000 - hz) / hz < 1e-5 else round(hz)
    reset = simulation.get("reset") if simulation.get("reset") in names else None
    chosen = ((project.get("debug") or {}).get("spi")) or {}
    spi: dict[str, Any] = {}
    for role, pattern in SPI_NAMES.items():
        wanted = "output" if role == "miso" else "input"
        name = chosen.get(role) or next((p["name"] for p in ports if p.get("direction") == wanted and width(p) == 1
                                         and p["name"] not in (clock, reset) and re.search(pattern, p["name"], re.I)), None)
        if name not in names:
            raise FpgaError(f"no SPI {role.upper()} pin: name it in the Debug workspace's SPI tab")
        spi[role] = name
    spi["mode"] = int(chosen.get("mode") or 0)
    spi["hz"] = min(1_000_000, int(hz // 8))
    taken = {clock, reset, *(spi[role] for role in SPI_NAMES)}
    pins = lambda direction: [{"port": p["name"], "width": width(p)} for p in ports                      # noqa: E731
                              if p.get("direction") == direction and p["name"] not in taken]
    device = constraints.get("device") or {}
    part = "-".join(str(device[k]) for k in ("part", "package") if device.get(k)).upper()
    sources = {name: text for name, text in files.items()
               if name.lower().endswith((".v", ".sv")) and not name.startswith(("tb/", "debug/"))}
    if not sources:
        raise FpgaError("the project generates no Verilog: VHDL units are not supported by the model builder")
    folder = Path(folder)
    for name, text in sources.items():
        target = (folder / "hdl" / name).resolve()
        if folder.resolve() not in target.parents:
            raise FpgaError(f"unsafe file name from the designer: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    data = {"name": re.sub(r"\W+", "_", str(project.get("name") or top["name"])).strip("_") or "design", "part": part,
            "top": top["name"], "hdl": [f"hdl/{name}" for name in sorted(sources)], "clock": {"port": clock, "hz": hz},
            **({"reset": {"port": reset, "active": simulation.get("resetActive", "low")}} if reset else {}),
            "spi": spi, "inputs": pins("input"), "outputs": pins("output")}
    data["model"] = "netlist" if any(re.search(pattern, f"{device.get('family', '')} {part}", re.I)
                                     for _, pattern in FAMILIES) else "rtl"
    path = folder / "design.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    load(path)                                   # refuse here what a build would refuse later
    return path


def platform_text(controller: str, design: Design, base: int = WINDOW_BASE, name: str = "fpga",
                  wires: dict[str, str] | None = None) -> str:
    """Renode platform lines: the bridge on an SPI controller, and FPGA outputs wired to MCU pins.

    ``wires`` maps an FPGA output pin to a GPIO input of the machine: ``{"irq": "gpio@25"}``.
    """
    spi = design.spi
    lines = [f"// {design.name} ({design.part or 'FPGA'}): on {controller}, generated by embeddyn - do not edit.",
             f"{name}: SPI.FpgaSpiBridge @ {{ {controller}; sysbus 0x{base:08X} }}",
             f"    mode: {spi['mode']}", f"    spiHz: {spi['hz']}"]
    for pin, target in (wires or {}).items():
        lines.append(f"    {design.output(pin).lane} -> {target}")
    return "\n".join(lines) + "\n"


def script_lines(controller: str, design: Design, library: str = "$fpga", name: str = "fpga") -> list[str]:
    """Monitor lines that load the model into the bridge (after the platform lines are loaded)."""
    path = f"sysbus.{controller}.{name}"
    inputs = ",".join(["sclk", "mosi", "cs_n", *(pin.name for pin in design.inputs)])
    outputs = ",".join(["miso", *(pin.name for pin in design.outputs)])
    return [f'{path} NamePins "{inputs}" "{outputs}"', f"{path} Load {library} {design.clock_hz}"]


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="python -m embeddyn.mechatronics.fpga", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("build", help="compile a design description to a model for Renode")
    one.add_argument("design", type=Path)
    one.add_argument("--out", type=Path, help="folder for the model (default: the cache)")
    one.add_argument("--model", choices=("rtl", "netlist"), help="override the description's model")
    one.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    try:
        design = load(args.design)
        if args.model:
            design = Design(**{**design.__dict__, "model": args.model})
        report = build(design, args.out, force=args.force)
    except FpgaError as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0
