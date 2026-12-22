"""A Spartan-6 image as a compiled model with named pins (embeddyn.mechatronics.fpga.spartan6)."""

import ctypes
import os
import shutil
from pathlib import Path

import pytest

from embeddyn.mechatronics.fpga import PILOT, spartan6

TOOLS = Path(os.environ.get("OSS_CAD_SUITE_ROOT", "/nonexistent"))
IMAGE = PILOT / "cases/spartan-chaser/knightrider.bit"
PINS = """NET CLK LOC="P94";\nNET RESET_ LOC="P114";\n""" + "".join(
    f'NET LED{i} LOC="P{pin}";\n' for i, pin in enumerate((123, 124, 126, 127, 131, 132, 133, 134)))


def test_header_lists_pins_and_leaves_out_an_unused_clock():
    verilog = ("module m (CLK, A, Q, pll_x1y2_clkout0);\ninput CLK;\ninput A;\noutput Q;\ninput pll_x1y2_clkout0;\n"
               "wire x0y0_pad0 = CLK;\nwire x0y1_pad0 = A;\nassign Q = x0y1_pad0 & pll_x1y2_clkout0;\nendmodule\n")
    text = spartan6.header(verilog, {"CLK": 20000000, "pll_x1y2_clkout0": 150000000}, "m")
    assert "INPUTS = 1, OUTPUTS = 1, CLOCKS = 1;" in text
    assert "CLOCK_HZ[] = {150000000};" in text and 'INPUT_NAMES = "A"' in text


@pytest.mark.skipif(not (TOOLS / "bin/verilator").is_file() and not shutil.which("verilator"), reason="needs Verilator")
@pytest.mark.skipif(not os.environ.get("PRJCOMBINE_SPARTAN6") or not IMAGE.is_file(), reason="needs PRJCOMBINE_SPARTAN6")
def test_chaser_image_runs_as_a_library(tmp_path):
    (tmp_path / "pins.ucf").write_text(PINS)
    report = spartan6.build(IMAGE, tmp_path / "pins.ucf", tmp_path / "out", part="xc6slx9-tqg144", clocks={"CLK": 32000000})
    assert report["flip_flops"] == 30
    library = ctypes.CDLL(str(tmp_path / "out/fpga.so"))
    library.fpga_create.restype = ctypes.c_void_p
    library.fpga_input_names.restype = library.fpga_output_names.restype = ctypes.c_char_p
    library.fpga_outputs.restype = library.fpga_time.restype = ctypes.c_uint64
    for name in ("run", "time", "drive", "outputs", "destroy"):
        getattr(library, f"fpga_{name}").argtypes = {
            "run": [ctypes.c_void_p, ctypes.c_uint64], "drive": [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32],
            "outputs": [ctypes.c_void_p, ctypes.c_uint32]}.get(name, [ctypes.c_void_p])
    assert library.fpga_abi() == 2
    outputs = library.fpga_output_names().decode().split()
    assert sorted(outputs) == [f"LED{i}" for i in range(8)]
    model = library.fpga_create()
    reset = library.fpga_input_names().decode().split().index("RESET_")
    library.fpga_drive(model, reset, 0)
    library.fpga_run(model, 1000)
    library.fpga_drive(model, reset, 1)
    lit = lambda: [i for i in range(8) if library.fpga_outputs(model, 0) >> outputs.index(f"LED{i}") & 1]
    assert lit() == [7]                                     # the state the reset sets
    assert library.fpga_run(model, 200_000_000) == 1        # stops at the first change of an output
    changed = library.fpga_time(model)
    assert 1000 < changed < 200_000_000 and lit() == [6]
    library.fpga_destroy(model)
