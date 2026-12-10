"""An FPGA beside the MCU: the design description, the generated wrapper and platform lines, the compiled model
driven pin by pin, and (with Renode) the F28069 firmware talking to it over SPI."""
from __future__ import annotations

import ctypes
import shutil
from pathlib import Path

import pytest

from embeddyn.mechatronics import devboards, fpga

DESIGN = devboards.EXAMPLES / "fpga" / "spi_bridge" / "design.json"


def test_the_design_description_maps_ports_to_lanes():
    design = fpga.load(DESIGN)
    assert design.top == "spi_bridge" and design.family == "xc6s" and design.clock_hz == 12_000_000
    assert [pin.name for pin in design.inputs] == ["btn0", "btn1", "btn2", "btn3"]
    assert design.input("btn0").lane == 3 and design.output("led0").lane == 1 and design.output("irq").lane == 9
    assert design.output_address("led7") == fpga.WINDOW_BASE + 4 * 8
    assert design.input_address("btn1") == fpga.WINDOW_BASE + 0x100 + 4 * 4
    with pytest.raises(KeyError):
        design.output("btn0")


def test_the_wrapper_connects_every_port():
    text = fpga.wrapper(fpga.load(DESIGN))
    for expected in (".clk(clk_a)", ".spi_sclk(pins_in[0])", ".spi_mosi(pins_in[1])", ".spi_cs_n(pins_in[2])",
                     ".spi_miso(pins_out[0])", ".rst_n(reset_done)", ".irq(pins_out[9])",
                     ".btn({pins_in[6], pins_in[5], pins_in[4], pins_in[3]})", "assign pins_oe = 32'h000003ff;"):
        assert expected in text


def test_a_description_with_a_too_fast_spi_clock_is_refused(tmp_path):
    source = tmp_path / "top.v"
    source.write_text("module top(input clk, input a, input b, input c, output d); assign d = a; endmodule\n")
    data = {"top": "top", "hdl": ["top.v"], "clock": {"port": "clk", "hz": 4_000_000},
            "spi": {"sclk": "a", "mosi": "b", "cs": "c", "miso": "d", "hz": 1_000_000}}
    with pytest.raises(fpga.FpgaError, match="eighth"):
        fpga.parse(data, tmp_path)
    data["spi"]["hz"] = 500_000
    assert fpga.parse(data, tmp_path).model == "rtl"


def test_platform_lines_put_the_bridge_on_the_controller():
    design = fpga.load(DESIGN)
    text = fpga.platform_text("spia", design, wires={"irq": "gpio@25"})
    assert "fpga: SPI.FpgaSpiBridge @ { spia; sysbus 0xF0900000 }" in text and "    9 -> gpio@25" in text
    lines = fpga.script_lines("spia", design)
    assert lines[-1] == "sysbus.spia.fpga Load $fpga 12000000" and '"miso,led0,' in lines[0]


def test_the_board_with_the_fpga_binds_its_pins_through_the_window():
    b = devboards.board("launchxl_f28069m_fpga")
    design = fpga.load(b.fpga.path)
    by_signal = {entry["signal"]: entry for entry in devboards.bindings(b, "brd")}
    assert by_signal["brd.fpga_led3"]["address"] == design.output_address("led3")
    assert by_signal["brd.fpga_btn2"]["address"] == design.input_address("btn2")
    assert by_signal["brd.fpga_irq"]["direction"] == "output"
    assert by_signal["brd.ld2"]["property"] == "gpio_state"
    spec = dict(devboards.part(b)["template"])
    spec["options"] = dict(spec["options"])
    devboards.instantiate(b, "brd", spec)                 # a dropped board names its design; the script stays its own
    assert spec["options"]["fpga"]["design"] == str(design.path) and spec["options"]["script"] == str(b.script)


class Pins:
    """The compiled model, driven like the Renode bridge drives it."""

    def __init__(self, library: str, hz: int) -> None:
        self.lib = ctypes.CDLL(library)
        self.lib.fpga_create.restype = ctypes.c_void_p
        self.lib.fpga_create.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        self.lib.fpga_advance.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
        self.lib.fpga_drive.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.lib.fpga_outputs.restype = ctypes.c_uint64
        self.lib.fpga_outputs.argtypes = [ctypes.c_void_p]
        self.lib.fpga_destroy.argtypes = [ctypes.c_void_p]
        assert self.lib.fpga_abi() == 1
        self.model = self.lib.fpga_create(hz, 0)
        self.inputs, self.time = 0b100, 0                 # chip select high
        self.lib.fpga_drive(self.model, self.inputs)

    def step(self, ns: int = 500) -> None:
        self.time += ns
        assert self.lib.fpga_advance(self.model, self.time) == 1

    def set(self, lane: int, level: int) -> None:
        self.inputs = self.inputs | (1 << lane) if level else self.inputs & ~(1 << lane)
        self.lib.fpga_drive(self.model, self.inputs)

    def outputs(self) -> int:
        return self.lib.fpga_outputs(self.model) & 0xFFFFFFFF

    def frame(self, word: int) -> int:
        self.set(2, 0)
        self.step()
        answer = 0
        for bit in range(15, -1, -1):
            self.set(1, (word >> bit) & 1)
            self.step()
            answer = (answer << 1) | (self.outputs() & 1)
            self.set(0, 1)
            self.step()
            self.set(0, 0)
        self.step()
        self.set(2, 1)
        self.step()
        return answer

    def close(self) -> None:
        self.lib.fpga_destroy(self.model)


@pytest.mark.parametrize("model", ["rtl", "netlist"])
def test_the_compiled_model_answers_spi_frames(model, tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_FPGA_CACHE", str(tmp_path))
    design = fpga.load(DESIGN)
    design = fpga.Design(**{**design.__dict__, "model": model})
    if not all(fpga.tools(design).values()):
        pytest.skip("needs Verilator, make, a C++ compiler" + (" and Yosys" if model == "netlist" else ""))
    report = fpga.build(design)
    assert not report["cached"] and Path(report["library"]).is_file()
    assert fpga.build(design)["cached"]
    if model == "netlist":
        assert report["cells"]["FDRE"] > 50 and report["cells"]["LUT6"] > 0 and "BUFG" in report["cells"]
    pins = Pins(report["library"], design.clock_hz)
    try:
        pins.step(10_000)                                 # past the power-on reset
        assert pins.frame(0x0000) == 0xA6A6               # ID
        assert pins.frame(0x0100) == 0xA610               # VERSION
        pins.frame(0x8200 | 0x81)                         # LED = 0x81
        assert (pins.outputs() >> 1) & 0xFF == 0x81
        assert pins.frame(0x0200) == 0xA681
        assert not (pins.outputs() >> 9) & 1              # irq low
        pins.set(design.input("btn2").lane, 1)
        pins.step(2_000)
        assert (pins.outputs() >> 9) & 1                  # a button changed
        assert pins.frame(0x0300) == 0xA604
        pins.step(2_000)
        assert not (pins.outputs() >> 9) & 1              # reading BTN cleared it
        assert pins.frame(0x0500) == 0xA605               # five frames before this one
    finally:
        pins.close()


def test_the_firmware_talks_to_the_fpga_in_renode():
    b = devboards.board("launchxl_f28069m_fpga")
    exe = devboards.renode_executable()
    if exe is None or not (devboards.renode_root(exe) / "platforms" / "boards" / f"{b.platform}.repl").exists():
        pytest.skip("needs a Renode with the F28069 board (RENODE_BIN)")
    if not all(fpga.tools(fpga.load(b.fpga.path)).values()) or shutil.which("dotnet") is None:
        pytest.skip("needs Verilator, Yosys, make and a C++ compiler")
    result = devboards.check(b, seconds=1.0)
    assert result["ok"], result
    assert any("leds 0x" in line and "MISMATCH" not in line for line in result["console"])


def test_a_designer_project_becomes_a_design_description(tmp_path):
    import json
    project_file = devboards.EXAMPLES.parents[1] / "externals" / "openhdl-designer" / "examples" / \
        "spartan6-spi-bridge" / "project.ohdl.json"
    if not project_file.is_file():
        pytest.skip("the openhdl-designer submodule is not checked out")
    project = json.loads(project_file.read_text(encoding="utf-8"))
    source = (DESIGN.parent / "hdl" / "spi_bridge.v").read_text(encoding="utf-8")
    files = {"spi_bridge.v": source, "tb/spi_bridge_tb.sv": "module tb; endmodule\n", "constraints/x.ucf": "#\n"}
    design = fpga.load(fpga.from_designer(project, files, tmp_path / "emulation"))
    shipped = fpga.load(DESIGN)
    assert design.top == "spi_bridge" and design.part == "XC6SLX9-TQG144" and design.model == "netlist"
    assert design.clock_hz == 12_000_000 and design.reset_port == "rst_n" and design.reset_low
    assert design.spi == shipped.spi
    assert design.inputs == shipped.inputs and design.outputs == shipped.outputs
    assert [path.name for path in design.sources] == ["spi_bridge.v"]
    # a board dropped with this design gets its own script, written next to the design
    b = devboards.board("launchxl_f28069m_fpga")
    spec = {"options": {"fpga": {"design": str(design.path)}}}
    signals, companions = devboards.instantiate(b, "brd", spec)
    script = Path(spec["options"]["script"])
    assert script.parent == design.path.parent / "renode" and "Load $fpga 12000000" in script.read_text()
    assert "9 -> gpio@25" in script.with_suffix(".repl").read_text()
    assert "brd.fpga_led7" in signals and any(c["id"] == "brd_fpga_btn0" for c in companions)

    del project["debug"]["spi"]                           # without the SPI tab's choice the names decide
    assert fpga.load(fpga.from_designer(project, files, tmp_path / "again")).spi == shipped.spi
    project["constraints"]["clocks"] = []
    project["simulation"]["clock"] = ""
    with pytest.raises(fpga.FpgaError, match="clock"):
        fpga.from_designer(project, files, tmp_path / "no-clock")
