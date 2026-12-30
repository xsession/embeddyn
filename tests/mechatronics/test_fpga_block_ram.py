"""The block RAM models of the netlist mode against plain Verilog memories: Yosys maps a memory to RAMB18E1 or RAMB36E1, and
random reads and writes must give the same words from both (Icarus Verilog)."""
from __future__ import annotations

import random
import re
import subprocess

import pytest

from embeddyn.mechatronics import fpga

# width, address bits, bits per write enable, what a writing port reads (rf: the old word, nc: nothing new), both ports write,
# output register
SHAPES = [(1, 14, 1, "rf", False, False), (2, 13, 2, "rf", True, False), (4, 12, 4, "rf", False, True), (8, 11, 8, "rf", True, False),
          (9, 11, 9, "nc", True, False), (16, 10, 8, "rf", True, True), (18, 10, 9, "rf", False, False), (32, 11, 8, "rf", False, False),
          (32, 10, 8, "rf", True, False), (36, 9, 9, "rf", False, False), (36, 9, 36, "rf", False, True), (64, 9, 8, "rf", False, False),
          (72, 9, 9, "rf", False, False), (12, 12, 12, "nc", True, False), (1, 15, 1, "rf", True, False)]


def memory(width: int, bits: int, lane: int, mode: str, both: bool, register: bool, content) -> str:
    def port(p: str, writes: bool, reads: bool) -> str:
        store = "\n".join(f"    if (w{p}[{i}]) m[a{p}][{i * lane + lane - 1}:{i * lane}] <= d{p}[{i * lane + lane - 1}:{i * lane}];"
                          for i in range(width // lane)) if writes else ""
        read = f"    {f'if (!(|w{p})) ' if mode == 'nc' and writes else ''}q{p}r <= m[a{p}];" if reads else ""
        return f"""  reg [{width - 1}:0] q{p}r = 0, q{p}s = 0;
  always @(posedge clk) q{p}s <= q{p}r;
  assign q{p} = q{p}{'s' if register else 'r'};
  always @(posedge clk) if (e{p}) begin
{store}
{read}
  end"""
    return f"""module dut(input clk, ea, eb, input [{bits - 1}:0] aa, ab, input [{width - 1}:0] da, db,
           input [{width // lane - 1}:0] wa, wb, output [{width - 1}:0] qa, qb);
  (* ram_style = "block" *) reg [{width - 1}:0] m [0:{(1 << bits) - 1}];
  initial $readmemh("{content}", m);
{port('a', True, both)}
{port('b', both, True)}
endmodule
"""


@pytest.mark.parametrize("shape", SHAPES, ids=lambda s: f"{s[0]}x{1 << s[1]}-{s[3]}{'-both' if s[4] else ''}{'-reg' if s[5] else ''}")
def test_a_mapped_memory_answers_as_its_source(shape, tmp_path):
    tools = {name: fpga._which(name) for name in ("yosys", "yosys-config", "iverilog", "vvp")}
    if not all(tools.values()):
        pytest.skip("needs Yosys and Icarus Verilog")
    width, bits, lane, _, both, _ = shape
    run = lambda *command: subprocess.run([str(c) for c in command], capture_output=True, text=True, cwd=tmp_path,    # noqa: E731
                                          env=fpga.tool_environment(), timeout=300)
    source = random.Random(width * bits)
    (tmp_path / "m.hex").write_text("\n".join(f"{source.getrandbits(width):x}" for _ in range(1 << bits)))
    (tmp_path / "dut.v").write_text(memory(*shape, tmp_path / "m.hex"))
    done = run(tools["yosys"], "-q", "-p", "read_verilog -sv dut.v; synth_xilinx -family xc7 -top dut; rename dut mapped; write_verilog -noattr mapped.v")
    assert done.returncode == 0, done.stderr[-800:]
    assert re.search(r"RAMB(18|36)E1", (tmp_path / "mapped.v").read_text())
    data = run(tools["yosys-config"], "--datdir").stdout.strip()
    cells = open(f"{data}/xilinx/cells_sim.v", encoding="utf-8").read()
    (tmp_path / "cells.v").write_text(re.sub(r"^module RAMB(?:18|36)E1 \(.*?^endmodule$", "", cells, flags=re.M | re.S))
    ports = "clk, ea, eb, aa, ab, da, db, wa, wb, "
    (tmp_path / "bench.v").write_text(f"""`timescale 1ns/1ps
module bench;
  reg clk = 0, ea = 1, eb = 1; always #5 clk = ~clk;
  reg [{bits - 1}:0] aa = 0, ab = 1; reg [{width - 1}:0] da = 0, db = 0; reg [{width // lane - 1}:0] wa = 0, wb = 0;
  wire [{width - 1}:0] q1, q2, q3, q4;
  dut one({ports}q1, q2); mapped two({ports}q3, q4);
  integer i, wrong = 0, seen = 0;
  initial begin
    repeat (3) @(negedge clk);
    for (i = 0; i < 8000; i = i + 1) begin
      ea = $random; eb = |($random & 3); aa = $random & (i[8] ? 15 : -1); ab = $random & (i[8] ? 15 : -1);
      if (aa == ab) ab = ab ^ 1;
      da = {{$random, $random, $random}}; db = {{$random, $random, $random}};
      wa = $random & $random; wb = {'$random & $random' if both else 0};
      @(negedge clk) #1;
      if (q1 !== q3 || q2 !== q4) wrong = wrong + 1;
      if (q2 != 0) seen = seen + 1;
    end
    $display("wrong %0d, words %0s", wrong, seen > 1000 ? "seen" : "missing");
    $finish;
  end
endmodule
""")
    done = run(tools["iverilog"], "-g2012", "-s", "bench", "-o", "bench.vvp", "bench.v", "dut.v", "mapped.v", "cells.v",
               fpga.RUNTIME / "xilinx_block_ram.v")
    assert done.returncode == 0, done.stderr[-800:]
    assert "wrong 0, words seen" in run(tools["vvp"], "-n", "bench.vvp").stdout
