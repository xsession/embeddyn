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

``spi`` may be left out, and a design can have a serial port: ``"uart": {"rx": "rx", "tx": "tx", "baud": 115200}``. It is
a UART in Renode, so a terminal or the Lab's serial monitor connects to it. That is how a processor inside the FPGA
is used (examples/mechatronics/fpga/soft_mcu).

``model`` chooses what runs: ``rtl`` is the HDL as written; ``netlist`` is the design synthesised by Yosys for the
part's family (Spartan-6: LUT6, CARRY4, FDRE, pad buffers) on the open cell models, so the logic is what the device
would be built from. ``image`` is the configuration image of an Artix-7 or Spartan-7, decoded back into the logic
it configures: ``"image": "top.bit", "constraints": "top.xdc"`` names one made by Vivado or the open tools (``hdl``
may then be left out). A ``.mcs`` is for the flash beside the FPGA: it goes through a bridge design into an emulated
``"flash": "MT25QL256ABA"``, and what the FPGA loads from there is decoded. Without ``image`` the HDL is placed and
routed with the open tools first. None has pad or routing delays. Spartan-6 has no ``image`` model here,
because its place and route needs the vendor tool; a finished image runs through :mod:`.spartan6`.

A processor in the design is told to the debugger (:mod:`.debug`) by ``"processor": {"program": "firmware/monitor.elf"}``; see
:mod:`.processor` for the names it can have. ``build(design, debug=True)`` makes the model that can be debugged; ``debug="netlist"``
chooses which one (:func:`debuggable`). ``"keep": ["tick"]`` are nets that synthesis must leave in the netlist for it.

A design that is wired pin by pin (:mod:`.pins`, Renode's ``FpgaPins``) has ``"clocks": {"clk": 80000000}`` in place of ``clock``, ``spi``
and the rest: every port of its top is a pin. For its bitstream the clocks are those of the pads: ``"image_clocks": {"CLK": 100000000}``.

Build needs Verilator, a C++ compiler and make on the path (``netlist`` also Yosys); the OSS CAD Suite has all but
the compiler. ``image`` needs the fpga_emulator checkout (the Renode submodule's, or ``FPGA_EMULATOR_HOME``), a
Project X-Ray database (``XRAY_DB``) and, to make the image, the openXC7 package (``OPENXC7``). ``python -m embeddyn.mechatronics.fpga build <design.json>`` builds a model by hand.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

RUNTIME = Path(__file__).resolve().parent / "runtime"
PERIPHERAL = RUNTIME / "FpgaSpiBridge.cs"
WINDOW_BASE = 0xF0900000        # the bridge's bus window in the Lab's boards (not hardware)
UART_LANE = 31                  # the serial port: RX is input lane 31, TX output lane 31
SPI_LANES = 3                   # input lanes 0, 1, 2: SCLK, MOSI, chip select; output lane 0: MISO
FAMILIES = (("xc6s", r"xc6s|spartan-?6"), ("xc7", r"xc7|artix|kintex|virtex|zynq|spartan-?7"))
NAME = re.compile(r"[A-Za-z_]\w*\Z")
SERIES7 = re.compile(r"""(xc7[as]\d+t?)[-\s]*(?:(\d)(l?)[-\s]*)?     # die, speed grade as ordered: XC7A100T-2FGG484
                         ((?:cpg|csg|fgg|ftg|fbg|fbv|ffg|ffv|sbg|sbv)[ab]?\d{3,4}?)(?:ab\w\d{4})?   # package, date code
                         (?:-(\d)(l?))?[cie]?\Z""", re.I | re.X)            # or speed at the end, temperature grade
PILOT = Path(__file__).resolve().parents[3] / "externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot"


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
    spi: dict[str, Any] | None
    inputs: tuple[Pin, ...]         # lanes from 3 up
    outputs: tuple[Pin, ...]        # lanes from 1 up
    model: str
    path: Path | None = None
    image: Path | None = None       # a bitstream, for the image model
    constraints: Path | None = None     # its pads (.xdc)
    flash: str = "MT25QL256ABA"         # the flash chip a .mcs image is written to
    uart: dict[str, Any] | None = None      # {"rx": port, "tx": port, "baud": rate}
    processor: dict[str, Any] | None = None     # what the debugger is to know of a processor in the design (processor.py)
    keep: tuple[str, ...] = ()                  # nets that stay in the netlist for the debugger
    clocks: dict[str, int] | None = None        # {port: hz} of a design that is wired pin by pin (pins.py)
    image_clocks: dict[str, int] | None = None  # ... and of its bitstream, at the pads

    @property
    def family(self) -> str | None:
        return next((family for family, pattern in FAMILIES if re.search(pattern, self.part, re.I)), None)

    @property
    def links(self) -> dict[str, str]:
        """Ports of the SPI and serial connections and their lanes in the wrapper."""
        spi, uart = self.spi, self.uart
        return {**({spi["sclk"]: "pins_in[0]", spi["mosi"]: "pins_in[1]", spi["cs"]: "pins_in[2]", spi["miso"]: "pins_out[0]"} if spi else {}),
                **({uart["rx"]: f"pins_in[{UART_LANE}]", uart["tx"]: f"pins_out[{UART_LANE}]"} if uart else {})}

    def input(self, name: str) -> Pin:
        return _named(self.inputs, name, "input")

    def output(self, name: str) -> Pin:
        return _named(self.outputs, name, "output")

    def input_address(self, name: str, base: int = WINDOW_BASE) -> int:
        return base + 0x100 + 4 * self.input(name).lane

    def output_address(self, name: str, base: int = WINDOW_BASE) -> int:
        return base + 4 * self.output(name).lane


def series7_part(part: str) -> str:
    """The database's name of an Artix-7 or Spartan-7, from an order code or from the print on the package.

    >>> series7_part("XC7A100T-2FGG484C"), series7_part("xc7s50csga324abx2617")
    ('xc7a100tfgg484-2', 'xc7s50csga324-2')

    Without a speed grade it is grade 2: the image does not depend on it.
    """
    match = SERIES7.match(part.strip())
    if not match:
        raise FpgaError(f"{part!r} is not an Artix-7 or Spartan-7 part such as XC7A100T-2FGG484 or XC7S50-2CSGA324")
    die, speed, low, package, speed_end, low_end = match.groups()
    return f"{die}{package}".lower() + f"-{speed or speed_end or 2}{(low or low_end or '').upper()}"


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
        clocks = {str(port): int(hz) for port, hz in (data.get("clocks") or {}).items()} or None
        clock = data["clock"] if clocks is None else {"port": next(iter(clocks)), "hz": next(iter(clocks.values()))}
        spi, uart = data.get("spi"), data.get("uart")
        sources = tuple((folder / str(name)).resolve() for name in data.get("hdl") or [])
        beside = lambda key: (folder / str(data[key])).resolve() if data.get(key) else None       # noqa: E731
        reset = data.get("reset") or {}
        design = Design(
            name=str(data.get("name") or top), part=str(data.get("part", "")), top=top, sources=sources,
            clock_port=str(clock["port"]), clock_hz=int(clock["hz"]),
            reset_port=str(reset["port"]) if reset else None,
            reset_low=str(reset.get("active", "low")).lower() != "high",
            spi={"sclk": str(spi["sclk"]), "mosi": str(spi["mosi"]), "cs": str(spi["cs"]), "miso": str(spi["miso"]),
                 "mode": int(spi.get("mode", 0)), "hz": int(spi.get("hz", 1_000_000))} if spi else None,
            uart={"rx": str(uart["rx"]), "tx": str(uart["tx"]), "baud": int(uart.get("baud", 115200))} if uart else None,
            inputs=_pins(data.get("inputs"), SPI_LANES), outputs=_pins(data.get("outputs"), 1),
            model=str(data.get("model", "rtl")), path=path, image=beside("image"), constraints=beside("constraints"),
            flash=str(data.get("flash", "MT25QL256ABA")), processor=dict(data["processor"]) if data.get("processor") else None,
            keep=tuple(str(n) for n in data.get("keep") or ()), clocks=clocks,
            image_clocks={str(port): int(hz) for port, hz in (data.get("image_clocks") or {}).items()} or None)
    except (KeyError, TypeError, ValueError) as error:
        raise FpgaError(f"incomplete FPGA design description: {error!r}") from None
    if not design.spi and not design.uart and not (design.inputs or design.outputs or clocks):
        raise FpgaError("the design needs an \"spi\" or a \"uart\" connection, or inputs and outputs")
    names = [design.top, design.clock_port, *design.links]
    if design.reset_port:
        names.append(design.reset_port)
    if not all(NAME.match(name) for name in names):
        raise FpgaError("port and module names must be plain identifiers")
    if design.model not in ("rtl", "netlist", "image"):
        raise FpgaError("model is 'rtl', 'netlist' or 'image'")
    if design.model == "image":
        if not clocks:
            series7_part(design.part)
        if clocks and not design.image:
            raise FpgaError("the image model of a design with \"clocks\" needs its \"image\"")
        if design.constraints is None:
            raise FpgaError("the image model needs \"constraints\": the .xdc file that gives every port its pad")
    spi = design.spi or {"mode": 0, "hz": 1}
    if not 0 < design.clock_hz <= 500_000_000 or not 0 <= spi["mode"] <= 3 or spi["hz"] <= 0:
        raise FpgaError("clock up to 500 MHz, SPI mode 0 to 3, SPI rate above zero")
    if design.uart and not (0 < design.uart["baud"] * 8 <= design.clock_hz):
        raise FpgaError("the baud rate must be at most an eighth of the FPGA clock")
    if design.uart and max((pin.lane for pin in (*design.inputs, *design.outputs)), default=0) >= UART_LANE:
        raise FpgaError("a design with a serial port has at most 31 input and 31 output lanes")
    if spi["hz"] * 8 > design.clock_hz:
        raise FpgaError("the SPI rate must be at most an eighth of the FPGA clock: the design samples its SPI pins")
    for source in (*sources, design.image, design.constraints):
        if source and not source.is_file():
            raise FpgaError(f"file of the design not found: {source}")
    if not sources and not (design.model == "image" and design.image):
        raise FpgaError("the design names no HDL source")
    return design


def wrapper(design: Design, decoded: str | None = None) -> str:
    """fpga_top: the design's ports on the model's lanes, with a power-on reset of eight clock periods.

    ``decoded`` is the Verilog read back from an image: its module has one port for each pad.
    """
    def vector(pins: tuple[Pin, ...], lane_of: str) -> dict[str, str]:
        ports: dict[str, list[Pin]] = {}
        for pin in pins:
            ports.setdefault(pin.port, []).append(pin)
        return {port: (f"{lane_of}[{bits[0].lane}]" if bits[0].bit is None else
                       "{" + ", ".join(f"{lane_of}[{p.lane}]" for p in reversed(bits)) + "}")
                for port, bits in ports.items()}

    connections = [f".{design.clock_port}(clk_a)", *(f".{port}({lane})" for port, lane in design.links.items())]
    if design.reset_port:
        connections.append(f".{design.reset_port}({'reset_done' if design.reset_low else '~reset_done'})")
    connections += [f".{port}({lanes})" for port, lanes in vector(design.inputs, "pins_in").items()]
    connections += [f".{port}({lanes})" for port, lanes in vector(design.outputs, "pins_out").items()]
    module = design.top
    if decoded is not None:
        module, connections = "xc7_design", _pads(design, decoded)
    used, top = 1 + len(design.outputs), 30 if design.uart else 31
    unused = f"    assign pins_out[{top}:{used}] = {top + 1 - used}'d0;\n" if used <= top else ""
    unused += "" if design.spi else "    assign pins_out[0] = 1'b1;\n"
    driven = (1 << used) - 1 | (1 << UART_LANE if design.uart else 0)
    return (f"// Generated by embeddyn.mechatronics.fpga for {design.name}: do not edit.\n"
            "module fpga_top(input wire clk_a, clk_b, input wire [31:0] pins_in,\n"
            "                output wire [31:0] pins_out, pins_oe);\n"
            "    reg [3:0] power_on = 4'd0;\n"
            "    wire reset_done = power_on[3];\n"
            "    always @(posedge clk_a) if (!reset_done) power_on <= power_on + 4'd1;\n"
            f"    {module} design_top(\n        " + ",\n        ".join(connections) + ");\n"
            f"{unused}    assign pins_oe = 32'h{driven:08x};\n"
            "endmodule\n")


def _pads(design: Design, decoded: str) -> list[str]:
    reset = "reset_done" if design.reset_low else "~reset_done"
    lanes = {design.clock_port: "clk_a", design.reset_port: reset, **design.links}
    for pins, lane_of in ((design.inputs, "pins_in"), (design.outputs, "pins_out")):
        for pin in pins:
            lanes[pin.port if pin.bit is None else f"{pin.port}[{pin.bit}]"] = f"{lane_of}[{pin.lane}]"
    found = [plain or escaped for escaped, plain in
             re.findall(r"^(?:input|output) (?:\\(\S+) |(\w+));$", decoded, re.M)]
    if strange := [name for name in found if name not in lanes]:
        raise FpgaError(f"the image drives or reads pads the description does not name: {', '.join(strange[:6])}")
    if missing := [pin for pin in (design.clock_port, *design.links)
                   if pin not in found and pin != (design.spi or {}).get("cs")]:
        raise FpgaError(f"the image does not use the pads of {', '.join(missing)}: do the constraints belong to it?")
    return [f".\\{name} ({lanes[name]})" for name in found]


def tools(design: Design) -> dict[str, str | None]:
    """The programs a build of this design needs, and where they are (None: missing)."""
    wanted = ["verilator", "make", os.environ.get("CXX") or "g++"]
    if design.model == "netlist":
        wanted += ["yosys", "yosys-config"]
    if design.model == "image" and design.image is None:
        wanted += ["yosys"]
    return {name: _which(name) for name in wanted}


def _which(name: str) -> str | None:
    found = shutil.which(name)
    suite = os.environ.get("OSS_CAD_SUITE_ROOT")
    if not found and suite:
        candidate = Path(suite) / "bin" / name
        found = str(candidate) if candidate.is_file() else None
    return found


def tool_environment() -> dict[str, str]:
    """This process's environment with the FPGA suite, and on Windows its libraries, first on PATH."""
    env = dict(os.environ)
    suite = os.environ.get("OSS_CAD_SUITE_ROOT")
    if suite:
        from embeddyn.services import BY_NAME, platform_tag
        entries = BY_NAME["fpga-tools"].path_entries(platform_tag())
        env["PATH"] = os.pathsep.join([*(str(Path(suite) / entry) for entry in entries), env.get("PATH", "")])
    return env


def cache_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_FPGA_CACHE")
    if configured:
        return Path(configured).expanduser()
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "embeddyn" / "fpga"


def debug_models(design: Design) -> list[str]:
    """Which models of a design the debugger can run, the best first."""
    out = ["rtl"] if design.sources else []
    if design.sources and design.family and not design.clocks:
        out.append("netlist")
    if design.constraints and (design.image and design.clocks or SERIES7.match(design.part.strip()) and (design.image or os.environ.get("OPENXC7") and not design.clocks)):
        out.append("image")
    return out


def debuggable(design: Design, model: str | bool = True) -> Design:
    """The design as it is debugged: its HDL, in which every signal has its name, unless another model is asked for."""
    chosen = model if isinstance(model, str) and model else "rtl" if design.sources else design.model
    if chosen not in ("rtl", "netlist", "image"):
        raise FpgaError("model is 'rtl', 'netlist' or 'image'")
    if chosen != design.model and chosen not in debug_models(design):
        why = {"rtl": "it names no HDL", "netlist": "it needs HDL and a Spartan-6 or 7-series part" + (", and no pin-by-pin design" if design.clocks else ""),
               "image": "it needs an Artix-7 or Spartan-7 part, constraints, and an image (or OPENXC7 to make one)"}
        raise FpgaError(f"the debugger cannot run the {chosen} model of {design.name}: {why[chosen]}")
    return replace(design, model=chosen)


def fingerprint(design: Design, debug: bool = False) -> str:
    digest = hashlib.sha256()
    here = Path(__file__).parent
    for path in (*design.sources, design.image, design.constraints, RUNTIME / ("pins.cpp" if design.clocks else "model.cpp"), RUNTIME / "debug.h" if debug else None,
                 here / "netlist.py" if debug and design.model == "netlist" else None, RUNTIME / "xilinx_block_ram.v" if design.model == "netlist" else None):
        if path:
            digest.update(path.read_bytes())
    digest.update((json.dumps([design.clocks, design.image_clocks]) if design.clocks else wrapper(design)).encode())
    if debug:
        digest.update(json.dumps([design.processor, design.keep, defines(design)], default=str).encode())
    digest.update(f"{design.model}|{design.part}|{design.top}{'|debug' if debug else ''}".encode())
    return digest.hexdigest()[:16]


def defines(design: Design) -> list[str]:
    """Verilog macros of the model for the debugger, such as RISCV_FORMAL, with which many processors show what they do."""
    return [str(name) for name in (design.processor or {}).get("defines") or []]


def _run(command: list[str], cwd: Path, log: Path, timeout: float) -> None:
    with log.open("ab") as stream:
        stream.write(("$ " + " ".join(command) + "\n").encode())
        stream.flush()
        try:
            result = subprocess.run(command, cwd=cwd, env=tool_environment(), stdout=stream, stderr=subprocess.STDOUT,
                                    timeout=timeout)
        except subprocess.TimeoutExpired:
            raise FpgaError(f"{Path(command[0]).name} did not finish in {timeout:.0f} s (see {log})") from None
    if result.returncode:
        tail = log.read_text(errors="replace").strip().splitlines()[-6:]
        raise FpgaError(f"{Path(command[0]).name} failed (see {log}): " + " | ".join(tail))


def _netlist(design: Design, work: Path, log: Path, timeout: float, debug: bool = False) -> tuple[list[Path], list[str], Path | None]:
    if design.family is None:
        raise FpgaError(f"no synthesis family for part {design.part!r}: use \"model\": \"rtl\", or a Spartan-6 or "
                        "7-series part")
    from . import netlist
    return netlist.synthesise(design, work, log, timeout, _run, _which("yosys") or "yosys",
                              netlist.datdir(_which("yosys-config") or "yosys-config", tool_environment()), debug)


def verilate(sources: list[Path], top: str, library: Path, runner: Path, log: Path, timeout: float, *, options: list[str], cflags: str,
             debug: bool = False, names: list[str] | None = None, memory: bool = False) -> None:
    """The Verilog and its runner (model.cpp, pins.cpp) as a shared library, in the folder ``library`` is to be in.

    For the debugger every signal can be read, or those in ``names``. It writes one with the model at rest and then has all that
    follows from it computed anew (settle.h, which calls what Verilator made for the start of the model). That costs far less speed
    than ``--public-flat-rw``, which expects a write at any time; that is still used where a Verilator has no such function."""
    folder, work = library.parent, log.parent
    command = [_which("verilator") or "verilator", "--cc", "--exe", "--top-module", top, "--Mdir", str(folder), "-Wno-fatal", "-O3", *options]
    if debug:
        from .netlist import exposed
        (work / "names.vlt").write_text(exposed(names or [], memory))
        flags = f"{cflags} -DFPGA_DEBUG -I{work}" + ("" if sys.platform == "win32" or "-march" in cflags else " -march=native")
        tail = ["-CFLAGS", flags, "-LDFLAGS", "-shared", "-o", library.name, *(str(s) for s in sources), str(runner)]
        _run([*command, str(work / "names.vlt"), *tail], work, log, timeout)
        text = settle(folder, f"V{top}")
        (work / "settle.h").write_text(text or "template <class Model> void settle(Model&) {}\n")
        command += ["--build", "-j", "4", *([str(work / "names.vlt")] if text else ["--public-flat-rw"]), *tail]
    else:
        command += ["--build", "-j", "2", "-CFLAGS", cflags, "-LDFLAGS", "-shared", "-o", library.name, *(str(s) for s in sources), str(runner)]
    _run(command, work, log, timeout)
    if not library.is_file():
        raise FpgaError(f"Verilator produced no model (see {log})")


def settle(folder: Path, model: str) -> str | None:
    """settle.h for a generated model: everything combinational computed again from the present registers."""
    text, root = "".join(path.read_text(errors="replace") for path in sorted(folder.glob(f"{model}*.cpp"))), f"{model}___024root"
    if re.search(rf"\bbool {root}___eval_stl\({root}\* vlSelf, (?:::)?CData[^,)]*\) \{{", text):
        declared, call = f"bool {root}___eval_stl({root}*, CData);", f"for (bool first = true; {root}___eval_stl(model.rootp, first); first = false) {{}}"
    elif re.search(rf"\bvoid {root}___eval_settle\({root}\* vlSelf\) \{{", text):
        declared, call = f"void {root}___eval_settle({root}*);", f"{root}___eval_settle(model.rootp);"
    else:
        return None
    return f"{declared}\ninline void settle({model}& model) {{ {call} }}\n"


def _image(design: Design, work: Path, log: Path, timeout: float) -> tuple[list[Path], dict[str, Any]]:
    """The design as its configuration image has it; the image is made first when the description names none."""
    home = Path(os.environ.get("FPGA_EMULATOR_HOME") or PILOT)
    if not (home / "xilinx" / "xray.py").is_file():
        raise FpgaError("the image model needs the fpga_emulator checkout: fetch the Renode submodule with its own "
                        "submodules, or set FPGA_EMULATOR_HOME to its FPGA-Emulation-Pilot folder")
    if not os.environ.get("XRAY_DB"):
        raise FpgaError("the image model needs the Project X-Ray database: set XRAY_DB to its folder "
                        "(github.com/f4pga/prjxray-db)")
    part, image = series7_part(design.part), design.image
    if image is None:
        if not os.environ.get("OPENXC7"):
            raise FpgaError("making the image needs nextpnr-xilinx: set OPENXC7 to the folder of the openXC7 package, "
                            "or name an \"image\" made by Vivado")
        _run([sys.executable, str(home / "tools" / "xc7_flow.py"), *(str(s) for s in design.sources), "--part", part,
              "--top", design.top, "--xdc", str(design.constraints), "-o", str(work / "image")], work, log, max(timeout, 1800))
        image = work / "image" / f"{design.top}.bit"
    if image.suffix.lower() == ".mcs":                # for the flash: through a bridge design, then the FPGA loads it itself
        from .. import jtag
        try:
            held = jtag.program(image, part.split("-")[0], design.flash, timeout)
        except jtag.ProgramError as error:
            raise FpgaError(str(error)) from None
        image = work / "configuration.bin"
        image.write_bytes(held.configuration)
    code = ("import sys, json, pathlib; sys.path.insert(0, sys.argv[1]); from xilinx import xray; "
            "s, _, r = xray.build(*map(pathlib.Path, sys.argv[2:5]), sys.argv[5]); "
            "pathlib.Path(sys.argv[4], 'image.json').write_text(json.dumps({'sources': [str(p) for p in s], **r}))")
    _run([sys.executable, "-c", code, str(home), str(image), str(design.constraints), str(work), part], work, log, timeout)
    report = json.loads((work / "image.json").read_text())
    return [Path(source) for source in report.pop("sources")], report


def cells(netlist: Path) -> dict[str, int]:
    """How many of each library cell a synthesised netlist instantiates."""
    counts: dict[str, int] = {}
    for name in re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s+(?:#\s*\(|\\?\S+\s*\()", netlist.read_text(errors="replace"), re.M):
        counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items()))


def build(design: Design | str | Path, directory: Path | None = None, timeout: float = 600.0,
          force: bool = False, debug: bool | str = False) -> dict[str, Any]:
    """Compile the design to ``fpga.so``. A model built from the same sources is reused.

    ``debug``: with the signals in reach of the debugger (:mod:`.debug`), at about two thirds of the speed; ``"netlist"`` or ``"image"``
    is another model than the HDL (:func:`debuggable`). ``names`` in the report is a file for :class:`.debug.Debugger`."""
    if not isinstance(design, Design):
        design = load(design)
    if debug:
        design, debug = debuggable(design, debug), True
    missing = [name for name, found in tools(design).items() if not found]
    if missing:
        raise FpgaError(f"building the FPGA model needs {', '.join(missing)} on the path (set OSS_CAD_SUITE_ROOT "
                        "for Verilator and Yosys)")
    work = Path(directory) if directory else cache_dir() / f"{design.name}-{fingerprint(design, debug)}"
    library, report_path = work / "fpga.so" if design.clocks else work / "obj" / "fpga.so", work / "model.json"
    if library.is_file() and report_path.is_file() and not force:
        report = json.loads(report_path.read_text())
        if report.get("fingerprint") == fingerprint(design, debug):
            return {**report, "cached": True}
    if any(ch.isspace() or ch in ';"' for ch in str(work)):
        raise FpgaError(f"the model folder must not contain whitespace, ';' or quotes: {work}")
    work.mkdir(parents=True, exist_ok=True)
    log = work / "build.log"
    log.write_bytes(b"")
    report: dict[str, Any] = {"name": design.name, "part": design.part, "top": design.top, "model": design.model,
                              "clock_hz": design.clock_hz, "fingerprint": fingerprint(design, debug), "debug": debug,
                              "library": str(library), "log": str(log)}
    if design.clocks:
        from . import pins
        try:
            made = pins.build(list(design.sources) if design.model == "rtl" else [design.image], work, clocks=design.clocks if design.model == "rtl" else design.image_clocks or design.clocks,
                              part=series7_part(design.part) if SERIES7.match(design.part.strip()) else design.part, constraints=design.constraints, top=design.top, flash=design.flash if design.image and design.image.suffix.lower() == ".mcs" else None,
                              direct=not _which("openFPGALoader") and not os.environ.get("OPENFPGALOADER"), debug=debug)
        except (RuntimeError, ValueError, KeyError) as error:
            raise FpgaError(str(error)) from None
        report.update(library=str(work / "fpga.so"), clocks=made["clocks"], pins=made["pins"])
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        return {**report, "cached": False}
    lenient: list[str] = []
    names: list[str] = []
    if design.model == "netlist":
        sources, names, pieces = _netlist(design, work, log, timeout, debug)
        report["names"] = str(pieces) if pieces else None
        report["cells"] = cells(sources[0])
        lenient = ["-Wno-PINMISSING", "-Wno-PINCONNECTEMPTY"]      # a fitted netlist leaves unused cell pins open
    elif design.model == "image":
        sources, read = _image(design, work, log, timeout)
        report["image"] = {key: read[key] for key in ("part", "luts", "flip_flops", "block_rams", "lut_memories",
                                                      "dsp_slices", "unnamed_bits", "notes") if key in read}
    else:
        sources = list(design.sources)
    decoded = sources[0].read_text() if design.model == "image" else None
    (work / "fpga_top.v").write_text(wrapper(design, decoded))
    if library.parent.is_dir():
        shutil.rmtree(library.parent)
    macros = [f"+define+{name}" for name in defines(design)] if debug and design.model == "rtl" else []
    verilate([*sources, work / "fpga_top.v"], "fpga_top", library, RUNTIME / "model.cpp", log, timeout, cflags="-std=c++17 -fPIC -O3", debug=debug, names=names, memory=bool(names),
             options=["--x-assign", "fast", "--x-initial", "fast", "--noassert", *lenient, *macros])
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
    pads = [p for p in constraints.get("pins") or [] if p.get("location")]
    if data["model"] == "netlist" and SERIES7.match(part) and pads:
        (folder / "pins.xdc").write_text("".join(
            f"set_property -dict {{PACKAGE_PIN {p['location']} IOSTANDARD {p.get('ioStandard') or 'LVCMOS33'}"
            f"{' PULLUP true' if p.get('pull') == 'up' else ''}}} [get_ports {{{p['port']}}}]\n" for p in pads),
            encoding="utf-8")
        data["constraints"] = "pins.xdc"
        if (project.get("debug") or {}).get("emulatorModel") == "image" and os.environ.get("XRAY_DB") \
                and os.environ.get("OPENXC7"):
            data["model"] = "image"              # what the designer's own Debug runs: the bitstream
    path = folder / "design.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    load(path)                                   # refuse here what a build would refuse later
    return path


_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_MODULE = re.compile(r"\bmodule\s+(\w+)\s*(?:import[^;]*;\s*)?(#\s*\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)\s*)?\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)\s*;(.*?)\bendmodule\b", re.S)


def from_sources(sources: list[Path], name: str, part: str = "", hz: float | None = None, baud: int = 115200) -> tuple[dict[str, Any], list[str]]:
    """(a design description, what was only guessed) for Verilog files that have none: the top module is the one that no other uses,
    and its ports are known by their names. Give ``hz`` where neither a constraints file beside the HDL nor the clock's name says it."""
    texts = {path: _defined(_COMMENT.sub(" ", path.read_text(encoding="utf-8", errors="replace"))) for path in sources}
    modules = {m[1]: m for path, text in texts.items() for m in _MODULE.finditer(text) if not re.search(r"\$finish|\$dumpfile", m[4])}
    if not modules:
        raise FpgaError(f"{name}: no module with its ports in the heading (Verilog-2001) in {', '.join(p.name for p in sources) or 'no file'}")
    uses = {m[1]: {q for q in modules if q != m[1] and re.search(rf"\b{q}\s*(#\s*\(|\w+\s*\()", m[4])} for m in modules.values()}
    tops = [q for q in modules if not any(q in below for below in uses.values())]
    places = {part.lower() for path in sources for part in path.resolve().parts[-4:-1]} | {name.lower()}

    def below(q: str, seen: set[str]) -> set[str]:
        for one in uses[q] - seen:
            seen |= {one} | below(one, seen | {one})
        return seen
    top = max(tops or modules, key=lambda q: (bool(re.search(r"(^|_)top(_|$)", q, re.I)), q.lower() in places, len(below(q, {q})), len(modules[q][0])))
    said = {k: int(v.replace("_", "")) for k, v in re.findall(r"\b(\w+)\s*=\s*([\d_]+)\b", modules[top][2] or "")}
    ports: list[tuple[str, str, int]] = []
    way, wide = "", 1
    for piece in re.split(r",(?![^\[]*\])", modules[top][3]):
        got = re.match(r"\s*(?:(input|output|inout)\b)?\s*(?:wire|reg|logic|signed|\s)*(?:\[([^\]]+)\])?\s*(\w+)\s*(?:=.*)?$", piece, re.S)
        if not got:
            if piece.strip():
                raise FpgaError(f"{top}: the port {piece.strip()!r} is not understood: write a design description (docs/guides/fpga-mcu-spi.md)")
            continue
        if got[1]:
            way, wide = got[1], 1
        if got[2]:
            ends = [re.sub(r"[A-Za-z_]\w*", lambda q: str(said.get(q[0], q[0])), e) for e in got[2].split(":")]
            if len(ends) != 2 or not all(re.fullmatch(r"[\d\s+\-*]+", e) for e in ends):
                raise FpgaError(f"{top}: the width of {got[3]} is not a number: write a design description")
            numbers = [_whole(e) for e in ends]
            wide = abs(numbers[0] - numbers[1]) + 1
        if way == "inout":
            raise FpgaError(f"{top}: {got[3]} goes both ways, which the model's pins do not")
        if not way:
            raise FpgaError(f"{top}: its ports have no direction in the heading: write a design description")
        ports.append((got[3], way, wide))
    notes: list[str] = []
    taken: set[str] = set()

    def find(pattern: str, way: str) -> str | None:
        port = next((q for q, w, n in ports if w == way and n == 1 and q not in taken and re.search(pattern, q, re.I)), None)
        taken.update({port} if port else ())
        return port
    clock = find(r"^(?!.*(spi|sck|sclk)).*(clk|clock|osc)", "input")
    if clock is None:
        raise FpgaError(f"{top}: no input is called clk or clock")
    if hz is None:
        for file in sorted(q for folder in {p.parent for p in sources} for q in folder.glob("*") if q.suffix.lower() in (".xdc", ".sdc", ".pcf", ".lpf", ".cst")):
            text = file.read_text(encoding="utf-8", errors="replace")
            period = re.search(r"create_clock\b[^\n]*-period\s+([\d.]+)", text)
            rate = re.search(r"(?:FREQUENCY\s+PORT\s+\S+|set_frequency\s+\S+)\s+([\d.]+)", text)
            if period or rate:
                hz = 1e9 / float(period[1]) if period else float(rate[1]) * 1e6
                break
    if hz is None:
        named = next((v for k, v in said.items() if re.search(r"(clk|clock|freq|hz)", k, re.I) and v >= 1_000_000), None)
        mega = re.search(r"(\d+)\s*_?m(hz)?$", clock, re.I)
        hz = named or (float(mega[1]) * 1e6 if mega else None)
    if hz is None:
        hz = 12e6
        notes.append(f"{name}: nothing says how fast {clock} is; 12 MHz was taken")
    reset = find(r"(^|_)(a?rst|reset|resetn|rstn|nrst|nreset)", "input")
    data: dict[str, Any] = {"name": re.sub(r"\W+", "_", name).strip("_") or "design", "part": part, "top": top, "hdl": [str(p.resolve()) for p in sources], "clock": {"port": clock, "hz": round(hz)}}
    if reset:
        data["reset"] = {"port": reset, "active": "low" if re.search(r"(n|_ni|_l|_b)$|^n", reset, re.I) else "high"}
    spi = {role: find(pattern, "output" if role == "miso" else "input") for role, pattern in SPI_NAMES.items()}
    if all(spi.values()):
        data["spi"] = {**spi, "mode": 0, "hz": min(1_000_000, int(hz // 8))}
    else:
        taken -= {q for q in spi.values() if q}
        serial = {"rx": find(r"(^|_)(rx|rxd)(_|$)", "input"), "tx": find(r"(^|_)(tx|txd)(_|$)", "output")}
        if all(serial.values()):
            data["uart"] = {**serial, "baud": next((v for k, v in said.items() if re.search("baud", k, re.I)), baud)}
        else:
            taken -= {q for q in serial.values() if q}
    data["inputs"], data["outputs"] = ([{"port": q, "width": n} for q, w, n in ports if w == way and q not in taken] for way in ("input", "output"))
    data["model"] = "rtl"
    return data, notes


def _defined(text: str) -> str:
    """Verilog with nothing defined: what stands under `ifdef goes, what stands under `ifndef or `else stays."""
    out, keep = [], [True]
    for line in text.splitlines():
        word = re.match(r"\s*`(ifdef|ifndef|elsif|else|endif)\b", line)
        if not word:
            if all(keep):
                out.append("" if re.match(r"\s*`(define|undef|timescale|default_nettype|include|resetall|celldefine|endcelldefine)\b", line) else line)
        elif word[1] in ("ifdef", "ifndef"):
            keep.append(word[1] == "ifndef")
        elif word[1] == "endif" and len(keep) > 1:
            keep.pop()
        elif word[1] == "else" and len(keep) > 1:
            keep[-1] = not keep[-1]
    return "\n".join(out)


def _whole(text: str) -> int:
    """The value of a width such as 8-1 or 4*2-1."""
    total = 0
    for sign, term in re.findall(r"([+-]?)\s*([\d\s*]+)", text):
        value = 1
        for factor in term.split("*"):
            value *= int(factor)
        total += -value if sign == "-" else value
    return total


def platform_text(controller: str, design: Design, base: int = WINDOW_BASE, name: str = "fpga",
                  wires: dict[str, str] | None = None) -> str:
    """Renode platform lines: the bridge on an SPI controller ("" for an FPGA without one), and FPGA outputs wired to
    MCU pins.

    ``wires`` maps an FPGA output pin to a GPIO input of the machine: ``{"irq": "gpio@25"}``.
    """
    where = f"{{ {controller}; sysbus 0x{base:08X} }}" if controller else f"sysbus 0x{base:08X}"
    lines = [f"// {design.name} ({design.part or 'FPGA'}): {f'on {controller}, ' if controller else ''}generated by embeddyn - do not edit.",
             f"{name}: SPI.FpgaSpiBridge @ {where}"]
    if design.spi:
        lines += [f"    mode: {design.spi['mode']}", f"    spiHz: {design.spi['hz']}"]
    if design.uart:
        lines.append(f"    baudRate: {design.uart['baud']}")
    for pin, target in (wires or {}).items():
        lines.append(f"    {design.output(pin).lane} -> {target}")
    return "\n".join(lines) + "\n"


def script_lines(controller: str, design: Design, library: str = "$fpga", name: str = "fpga") -> list[str]:
    """Monitor lines that load the model into the bridge (after the platform lines are loaded)."""
    path = f"sysbus.{controller}.{name}" if controller else f"sysbus.{name}"
    inputs = ",".join(["sclk", "mosi", "cs_n", *(pin.name for pin in design.inputs)])
    outputs = ",".join(["miso", *(pin.name for pin in design.outputs)])
    return [f'{path} NamePins "{inputs}" "{outputs}"', f"{path} Load {library} {design.clock_hz}"]


def _debug(args: Any) -> int:
    from .attached import Attached
    from .debug import Local
    from .gdb import commands
    try:
        design = debuggable(load(args.design), args.model or True)
        print("building the design for the debugger", file=sys.stderr)

        def show(data: bytes) -> None:
            sys.stdout.write(data.decode("utf-8", "replace").replace("\r", ""))
            sys.stdout.flush()
        report = build(design, debug=design.model)
        link = Local(report["library"], design, show)
        attached = Attached(link, design, report)
        if attached.note:
            raise FpgaError(attached.note)
        if attached.processor is None:
            raise FpgaError("the debugger knows no processor in this design. Its signals are debugged in the Lab: the FPGA debug workspace")
        if args.program:
            attached.processor.load(args.program.resolve())
        program = attached.processor.program
        port = attached.gdb(args.port)
    except FpgaError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"{attached.processor.about['title']} in {design.name}. In another terminal:\n  "
          f"{commands(str(program.path) if program else 'program.elf', port)}\nWhat you type here goes to the serial port. Ctrl+C ends it.", file=sys.stderr)
    if args.run:
        attached.debugger.run()
    try:
        for line in sys.stdin:
            link.write(line.rstrip("\n").encode() + b"\r")
        while True:                              # no terminal: until it is ended
            link.thread.join(1)
    except KeyboardInterrupt:
        pass
    attached.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="python -m embeddyn.mechatronics.fpga", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("build", help="compile a design description to a model for Renode")
    one.add_argument("design", type=Path)
    one.add_argument("--out", type=Path, help="folder for the model (default: the cache)")
    one.add_argument("--model", choices=("rtl", "netlist", "image"), help="override the description's model")
    one.add_argument("--force", action="store_true")
    two = sub.add_parser("debug", help="run a design alone, with the debugger: GDB for the processor in it, its serial port in this terminal")
    two.add_argument("design", type=Path)
    two.add_argument("--model", choices=("rtl", "netlist", "image"), help="what is debugged: the HDL (default), the synthesised netlist, or the bitstream")
    two.add_argument("--port", type=int, default=3335, help="where GDB connects (default 3335)")
    two.add_argument("--program", type=Path, help="an ELF file to load into the processor's memory")
    two.add_argument("--run", action="store_true", help="do not wait for GDB before the first clock")
    args = parser.parse_args(argv)
    if args.command == "debug":
        return _debug(args)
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
