"""The servo drive example: two processors with their firmware, an FPGA design as HDL and as its bitstream, two motors."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics import CoSimulationOrchestrator, MechatronicProject
from embeddyn.mechatronics.factory import build_adapters
from embeddyn.mechatronics.fpga import pins
from embeddyn.mechatronics.gui.document import load_graph, wiring_issues

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/mechatronics/fpga/servo_drive"
CORE = [EXAMPLE / "hdl" / f"{name}.v" for name in ("servo_core", "spi_frame", "quadrature", "bridge_pwm", "supervisor", "trace_ram")]
TOOLS = Path(os.environ.get("OSS_CAD_SUITE_ROOT", "/nonexistent")) / "bin"
tool = lambda name: shutil.which(name) or (str(TOOLS / name) if (TOOLS / name).is_file() else None)
needs_verilator = pytest.mark.skipif(not tool("verilator") or not tool("yosys"), reason="needs Verilator and Yosys")
needs_database = pytest.mark.skipif(not os.environ.get("XRAY_DB"), reason="needs XRAY_DB")
needs_renode = pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs RENODE_BIN")


@pytest.fixture(scope="module")
def hdl_model(tmp_path_factory):
    out = tmp_path_factory.mktemp("models") / "rtl"
    pins.build(CORE, out, top="servo_core", clocks={"clk": 80000000})
    return out / "fpga.so"


def run_board(model):
    done = subprocess.run([sys.executable, str(EXAMPLE / "board/run.py"), "--model", str(model)], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0 and "FAIL" not in done.stdout, done.stdout + done.stderr


@pytest.mark.skipif(not tool("iverilog"), reason="needs Icarus Verilog")
def test_the_design_passes_its_testbench(tmp_path):
    subprocess.run([tool("iverilog"), "-g2012", "-o", str(tmp_path / "tb"), str(EXAMPLE / "hdl/servo_core_tb.v"), *map(str, CORE)], check=True)
    done = subprocess.run([tool("vvp"), str(tmp_path / "tb")], capture_output=True, text=True, timeout=120)
    assert "PASS" in done.stdout, done.stdout


def test_the_schematic_is_wired():
    assert wiring_issues(load_graph(EXAMPLE / "servo-drive.yaml")) == []


@needs_verilator
@needs_renode
def test_the_drive_runs_with_the_hdl(hdl_model):
    run_board(hdl_model)


@pytest.fixture(scope="module")
def image_model(hdl_model):
    out = hdl_model.parent.parent / "image"
    report = pins.build([EXAMPLE / "image/servo_io.bit"], out, part="xc7a35tcsg324-1", constraints=EXAMPLE / "image/arty_a7.xdc",
                        clocks={"CLK": 100000000}, direct=not os.environ.get("OPENFPGALOADER"))
    assert report["unnamed_bits"] == 0 and report["clocks"]["pll_clkout"] == 80000000
    return out / "fpga.so"


@needs_verilator
@needs_database
def test_the_bitstream_does_what_the_hdl_does(hdl_model, image_model):
    done = subprocess.run([sys.executable, str(EXAMPLE / "board/compare.py"), "2", "--build", str(hdl_model.parent.parent)],
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0 and "identical at every nanosecond" in done.stdout, done.stdout + done.stderr
    assert "issues: []" in done.stdout, done.stdout


@needs_verilator
@needs_renode
@needs_database
def test_the_drive_runs_with_the_bitstream(image_model):
    run_board(image_model)


@needs_verilator
@needs_renode
def test_the_schematic_moves_the_axes(hdl_model, tmp_path):
    raw = yaml.safe_load((EXAMPLE / "servo-drive.yaml").read_text())
    (tmp_path / "lab.resc").write_text(f"$fpga=@{hdl_model}\ninclude @{EXAMPLE / 'board/lab.resc'}\n")
    del raw["instances"]["mcu"]["options"]["fpga"]         # the model of this test, not one built from fpga.json
    raw["instances"]["mcu"]["options"]["script"] = str(tmp_path / "lab.resc")
    raw["duration_seconds"], raw["signals"]["target"]["initial"] = 2.5, 0.2
    project = MechatronicProject.from_mapping(raw, tmp_path)
    last = CoSimulationOrchestrator(project, build_adapters(project)).run()[-1]
    assert last["master.nodes_operational"] == 1 and last["fpga.LED1"] == 1 and last["fpga.LED2"] == 0
    assert last["motor1.position"] == pytest.approx(0.2, abs=0.02) and last["motor2.position"] == pytest.approx(0.1, abs=0.02)
    assert last["master.axis_position_mm"] == pytest.approx(0.2, abs=0.02)


def test_bus_bits_become_plain_pins():
    text = "module d (\\duty[0] , \\io[1]__oe , pwm);\ninput \\duty[0] ;\noutput \\io[1]__oe ;\noutput pwm;\nassign pwm = \\duty[0] ;\n"
    assert pins._plain_names(text) == "module d (duty_0, io_1__oe, pwm);\ninput duty_0;\noutput io_1__oe;\noutput pwm;\nassign pwm = duty_0;\n"
    with pytest.raises(ValueError, match="same plain name"):
        pins._plain_names("input \\a[0] ;\ninput a_0;\n")
