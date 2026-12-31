"""The debugger of the emulated FPGA: stop conditions, clocks, signals, the program of a processor inside, GDB, and a run in the Lab."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import replace

import pytest

from embeddyn.mechatronics import devboards, fpga
from embeddyn.mechatronics.fpga.attached import Attached
from embeddyn.mechatronics.fpga.debug import Local, condition, number, vcd
from embeddyn.mechatronics.fpga.gdb import commands, vscode
from embeddyn.mechatronics.fpga.program import Program
from embeddyn.mechatronics.gui import fpgadebug
from embeddyn.mechatronics.gui.document import graph_from_raw, load_graph
from embeddyn.mechatronics.gui.session import RunSession

SOFT = devboards.EXAMPLES / "fpga" / "soft_mcu"
SERVO = devboards.EXAMPLES / "fpga" / "servo_drive"
ELF = SOFT / "firmware" / "monitor.elf"
GDB = shutil.which("gdb-multiarch") or shutil.which("riscv-none-elf-gdb")


def test_numbers_and_conditions():
    assert [number(t) for t in ("12", "0x1f", "0b101", "8'h1F", "'d12", "'V'", "'\\r'", "'_'")] == [12, 31, 5, 31, 12, 86, 13, 95]
    assert condition("a.b == 'V' && !c && changes(d) && e") == [("a.b", "==", 86), ("c", "==", 0), ("d", "changes", 0), ("e", "!=", 0)]
    for wrong in ("", "a ==", "== 5", "!a == 1", "a == b"):
        with pytest.raises(fpga.FpgaError):
            condition(wrong)


def test_the_program_knows_its_lines_and_has_no_private_paths():
    program = Program(ELF)
    names = [f["name"] for f in program.files]
    assert "monitor.c" in names and program.named("main") is not None
    place = program.place(program.named("main"))
    assert place["function"] == "main" and program.files[place["file"]]["name"] == "monitor.c"
    assert place["line"] in program.code_lines(names.index("monitor.c"))
    assert b"/home/" not in ELF.read_bytes() and b"/media/" not in ELF.read_bytes()


def test_the_commands_name_the_port_and_work_in_the_folder_of_the_program():
    assert "target remote :4000" in commands(str(ELF), 4000, "gdb") and str(ELF.parent) in commands(str(ELF), 4000, "gdb")
    assert vscode(str(ELF), 4000)["miDebuggerServerAddress"] == "localhost:4000"


def _built(design, model=True):
    """The report of the build; without Verilator or Yosys the test is skipped, any other failure is one."""
    if missing := [name for name, found in fpga.tools(fpga.debuggable(design, model)).items() if not found]:
        pytest.skip(f"needs {', '.join(missing)}")
    return fpga.build(design, debug=model)


@pytest.fixture(scope="module")
def library():
    return _built(fpga.load(SOFT / "artix7.json"))["library"]


@pytest.fixture
def attached(library):
    said: list[bytes] = []
    design = fpga.load(SOFT / "artix7.json")
    link = Local(library, design, said.append)
    found = Attached(link, design)
    found.said, found.link = said, link
    yield found
    found.close()


def test_clocks_values_and_the_record_agree(attached):
    d, names = attached.debugger, ["soc.address", "soc.valid", "soc.wdata"]
    assert d.status()["clock"] == 0
    d.capture(names, 100)
    for n in range(1, 60):
        d.clocks(1)
        wave = d.wave()
        assert wave["last"] == n and d.read(*names) == [s["changes"][-1][1] for s in wave["signals"]]
    d.write("soc.led", 9)
    assert d.read("led") == [9]                          # the wire follows its register at once
    text = vcd(d.wave(), 12_000_000)
    assert "$enddefinitions" in text and "soc.address" in text
    with pytest.raises(fpga.FpgaError):
        d.read("soc.nothing")


def test_a_condition_stops_at_the_bus_write_of_a_character(attached):
    d, p = attached.debugger, attached.processor
    ident = d.add_break("soc.wdata == 'V' && soc.wstrb")
    d.run()
    found = d.wait(20)
    assert found["why"] == "break" and found["id"] == ident and d.read("soc.wdata") == [ord("V")]
    assert [f["function"] for f in p.stack()][:3] == ["put", "print", "main"]
    d.remove_break(ident)
    d.run()
    assert not d.status()["stopped"]


def test_steps_and_breakpoints_of_the_program(attached):
    p, d = attached.processor, attached.debugger
    assert attached.note == "" and not p.differs()
    p.add_stop("main")
    d.run()
    assert d.wait(20)["why"] == "pc" and p.pc() == p.program.named("main")
    p.step()
    assert p.pc() == p.program.named("main") + 4 or p.pc() == p.program.named("main") + 2
    p.line(True)
    assert p.stack()[0]["function"] == "main"
    p.write(0x1F00, b"embeddyn!")
    assert p.read(0x1F00, 9) == b"embeddyn!"
    p.reset()
    assert p.pc() == 0 and d.status()["stopped"]
    with pytest.raises(fpga.FpgaError):
        p.add_stop("no_such_function")


@pytest.mark.skipif(not GDB, reason="no GDB for RISC-V")
def test_a_real_gdb(attached):
    port = attached.gdb()
    steps = ["watch *(int*)0x1f8c", "continue", "delete", "break print", "monitor reset", "flushregs", "continue", "backtrace", "p/x $pc", "monitor read soc.led", "delete", "load", "p/x $pc", "detach"]
    done = subprocess.run([GDB, "-nx", "-batch", "-cd", str(ELF.parent), str(ELF), "-ex", f"target remote :{port}", *(x for s in steps for x in ("-ex", s))],
                          capture_output=True, text=True, timeout=60)
    assert "Old value = 0" in done.stdout and "Breakpoint 2, print" in done.stdout and "in main ()" in done.stdout, done.stdout + done.stderr
    assert done.stdout.rstrip().split("$2 = ")[1].startswith("0x0"), done.stdout


SMALL = """
module little(input clk, input rst_n, input [3:0] in, output [7:0] out);
    reg [9:0] tick; reg [7:0] seen, again, slow; reg [2:0] last;
    reg [7:0] few [0:31];                       // becomes LUT RAM, twice: it is read at two places
    reg [15:0] many [0:1023];                   // becomes a block RAM
    reg [5:0] three [0:2];                      // becomes registers
    reg [15:0] word;
    wire middle = tick[4] ^ in[0];              // disappears in the synthesis, unless it is kept
    integer i;
    initial for (i = 0; i < 1024; i = i + 1) many[i] = 16'h5a00 ^ (i * 37);
    always @(posedge clk) begin
        if (tick[0]) few[tick[5:1]] <= tick[8:1] ^ {4'd0, in};
        if (&tick[1:0]) many[tick] <= word + 16'd3;
        word <= many[tick ^ 10'h155];
    end
    always @(posedge clk)
        if (!rst_n) begin tick <= 0; seen <= 0; again <= 0; last <= 0; slow <= 0; three[0] <= 1; three[1] <= 2; three[2] <= 3; end
        else begin
            tick <= tick + 1'b1; seen <= few[tick[4:0]]; again <= few[in]; last <= {last[1:0], middle};
            slow <= slow + word[7:0];
            if (last[2]) begin three[0] <= three[1]; three[1] <= three[2]; three[2] <= three[0] + 6'd5; end
        end
    assign out = seen ^ again ^ slow ^ {2'd0, three[0]};
endmodule
"""


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    folder = tmp_path_factory.mktemp("small")
    (folder / "small.v").write_text(SMALL)
    (folder / "small.json").write_text(json.dumps({"name": "small", "part": "XC7A35T-1CSG324", "top": "little", "hdl": ["small.v"], "clock": {"port": "clk", "hz": 12000000}, "keep": ["middle"],
                                                   "reset": {"port": "rst_n"}, "inputs": [{"port": "in", "width": 4}], "outputs": [{"port": "out", "width": 8}]}))
    return fpga.load(folder / "small.json")


def _alone(design, model):
    report = _built(design, model)
    design = fpga.debuggable(design, model)
    link = Local(report["library"], design)
    return Attached(link, design, report), link


def test_the_synthesised_netlist_has_its_names_and_its_memories_back(small):
    both = [_alone(small, model) for model in ("rtl", "netlist")]
    try:
        assert [a.design.model for a, _ in both] == ["rtl", "netlist"]
        (hdl, _), (net, _) = both
        assert {s["name"]: (s["bits"], s["first"], s["count"]) for s in net.debugger.signals if s["count"]} == {"few": (8, 0, 32), "many": (16, 0, 1024), "three": (6, 0, 3)}
        assert not any("RAM" in s["name"] or s["name"].startswith("few.") for s in net.debugger.signals)
        names = [s["name"] for s in net.debugger.signals if s["name"] in hdl.debugger.by_name and not s["count"]]
        assert {"tick", "middle", "out", "in", "word", "seen"} <= set(names)
        for n in range(40):
            for a, link in both:
                link.set("in0", n >> 1 & 1)
                link.set("in2", n >> 3 & 1)
                if n == 10:
                    a.debugger.write("many[340]", 0xBEEF, 0x1234)
                    a.debugger.write("few[7]", 0x99)
                    a.debugger.write("three[1]", 0x2A)
                    a.debugger.write("tick", 0x155)
                a.debugger.clocks(1 if n < 20 else 97)
            state = [(a.debugger.status()["clock"], a.debugger.read(*names), *(a.debugger.words(m, 0, c) for m, c in (("many", 1024), ("three", 3)))) for a, _ in both]
            assert state[0] == state[1], n
        assert hdl.debugger.words("few", 0, 32) == net.debugger.words("few", 0, 32)
        for a, _ in both:                                       # a stop at a word of a memory, and a reset that keeps one
            a.debugger.write("many[1]", 77)
            a.debugger.add_break("few[3] == 0x22")
            a.debugger.run()
        found = [a.debugger.wait(20) for a, _ in both]
        assert found[0] == found[1] and found[0]["why"] == "break"
        net.debugger.reset("many")
        assert net.debugger.read("many[1]", "tick") == [77, 0]
    finally:
        for a, _ in both:
            a.close()


def test_which_models_can_be_debugged(small, monkeypatch):
    monkeypatch.delenv("OPENXC7", raising=False)
    assert fpga.debug_models(small) == ["rtl", "netlist"] and fpga.debuggable(replace(small, model="netlist")).model == "rtl"
    assert fpga.debug_models(fpga.load(SERVO / "fpga.json")) == ["rtl", "image"]
    with pytest.raises(fpga.FpgaError, match="cannot run the image model"):
        fpga.debuggable(small, "image")


OWN = {"title": "My own", "at": "soc.cpu", "launch": "launch_next_insn", "pc": "reg_pc", "registers": "cpuregs", "memory": "soc.store.words", "program": "firmware/monitor.elf",
       "bus": {"valid": "mem_valid", "ready": "mem_ready", "instruction": "mem_instr", "address": "mem_addr", "strobes": "mem_wstrb"}}


@pytest.mark.parametrize("told", [OWN, {"core": "rvfi", "defines": ["RISCV_FORMAL"], "program": "firmware/monitor.elf"}], ids=["described", "rvfi"])
def test_a_processor_by_its_signals_or_by_rvfi(told):
    a, _ = _alone(replace(fpga.load(SOFT / "artix7.json"), processor=told), "rtl")
    try:
        p, d = a.processor, a.debugger
        assert a.note == "" and p.about["title"] == told.get("title", "RISC-V (RVFI)") and not p.differs()
        p.add_stop("print")
        d.run()
        assert d.wait(20)["why"] == "pc" and [f["function"] for f in p.stack()][:2] == ["print", "main"]
        before = p.pc()
        assert p.step()["why"] == "step" and 0 < p.pc() - before <= 4
        for ident in list(p.stops):
            p.remove_stop(ident)
        p.reset()
        p.set_other("stack", ("w", 0x1F8C, 0x1F90))
        d.run()
        found = d.wait(20)
        assert found["why"] == "guard" and found["address"] == 0x1F8C
        p.set_register(10, 0x12345678)
        assert p.registers()[10] == 0x12345678
    finally:
        a.close()


def test_a_wrong_description_of_a_processor_says_what_is_missing(attached):
    from embeddyn.mechatronics.fpga.processor import find
    for told, words in (({**OWN, "pc": "no_pc"}, "no_pc"), ({k: v for k, v in OWN.items() if k != "registers"}, "registers"), ({"core": "z80"}, "z80"), ({**OWN, "registers": "reg_pc"}, "no array"),
                        ({**OWN, "memory": {"array": ["soc.store.words", "soc.cpu.cpuregs"]}}, "memory")):
        with pytest.raises(fpga.FpgaError, match=words):
            find(attached.debugger, told)


def test_a_design_wired_pin_by_pin():
    a, link = _alone(fpga.load(SERVO / "fpga.json"), "rtl")
    try:
        d = a.debugger
        assert a.clocks == ["clk"] and a.clock_hz == 80_000_000 and {"SPI_SCLK", "TICK"} <= set(a.told()["ports"])
        link.set("RST_N", 1)
        link.set("ESTOP_N", 1)
        d.add_break("changes(TICK)")
        d.run()
        first = d.wait(20)
        d.run()
        d.run()
        assert first["why"] == "break" and d.wait(20)["clock"] > first["clock"]
        level = link.get("TICK")
        assert d.read("TICK") == [level]
        with pytest.raises(fpga.FpgaError, match="no clock"):
            a.look_at("other")
    finally:
        a.close()


@pytest.mark.skipif(not os.environ.get("XRAY_DB"), reason="needs XRAY_DB")
def test_a_bitstream_with_two_clocks():
    a, _ = _alone(fpga.load(SERVO / "fpga.json"), "image")
    try:
        assert len(a.clocks) > 1
        for clock in a.clocks:
            a.look_at(clock)
            assert a.debugger.clocks(20)["clock"] == 20
    finally:
        a.close()


def _graph(board: str, folder) -> dict:
    found = devboards.board(board)
    spec = dict(devboards.part(found)["template"])
    spec["options"] = dict(spec["options"])
    signals = devboards.instantiate(found, "brd", spec)[0]
    return graph_from_raw({"name": "t", "step_seconds": 0.001, "duration_seconds": 60, "signals": signals, "instances": {"brd": spec}}, folder, None)


def test_the_parts_with_an_fpga_are_listed(tmp_path):
    row = fpgadebug.do(None, {"do": "parts", "graph": _graph("artix7_riscv", tmp_path)})["parts"]
    assert [(r["id"], r["design"]) for r in row] == [("brd", "soft_mcu")]
    assert [m["id"] for m in row[0]["models"]][:2] == ["rtl", "netlist"]
    row = fpgadebug.do(None, {"do": "parts", "graph": load_graph(SERVO / "servo-drive.yaml")})["parts"]
    assert [(r["id"], r["design"]) for r in row] == [("mcu", "servo_drive")]


@pytest.mark.skipif(not devboards.renode_executable(), reason="Renode not installed (RENODE_BIN)")
@pytest.mark.parametrize(("board", "stop"), [("artix7_riscv", "soc.wdata == 'V' && soc.wstrb"), ("launchxl_f28069m_fpga", "changes(led)"), ("servo", "!SPI_CS_N && SPI_SCLK")])
def test_a_run_in_the_lab_waits_for_the_debugger_and_ends_while_held(board, stop, tmp_path):
    _built(fpga.load(SERVO / "fpga.json" if board == "servo" else SOFT / "artix7.json"))
    session = (RunSession(load_graph(SERVO / "servo-drive.yaml"), debug="mcu") if board == "servo" else RunSession(_graph(board, tmp_path), debug="brd")).start()

    class Lab:
        session = staticmethod(lambda ident: run)
    run = session

    def ask(**body):
        return fpgadebug.do(Lab, {"session": "x", **body})

    def until(ready, seconds=90):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            now = ask(do="look", about=True)
            if ready(now):
                return now
            assert not session.finished, session.error
            time.sleep(0.05)
        raise AssertionError("nothing happened")
    try:
        first = until(lambda now: now["ready"])
        assert first["stopped"] and first["clock"] == 0 and first["about"]["hdl"]
        time.sleep(0.5)
        rows = len(session.rows)
        time.sleep(0.5)
        assert len(session.rows) == rows                 # the whole run waits
        ask(do="break-add", text=stop)
        ask(do="run")
        held = until(lambda now: now["stopped"])
        assert held["why"] == "break" and held["clock"] > 0
        clock, rows = held["clock"], len(session.rows)
        time.sleep(0.5)
        assert ask(do="look")["clock"] == clock and len(session.rows) == rows      # also in the middle of a transfer
        if first["about"]["processor"]:
            assert held["processor"]["stack"][0]["function"] == "put"
    finally:
        began = time.monotonic()
        session.stop()
        session.join(20)
    assert session.finished and session.status == "stopped" and time.monotonic() - began < 10
    with pytest.raises(ValueError):
        ask(do="run")
