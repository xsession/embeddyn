"""Why it crashed: from the text of common fault handlers, with the source lines of a real ELF file."""

import json
from pathlib import Path

import pytest

from embeddyn.local import crash

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "examples" / "mechatronics" / "sensors-l476.elf"
ZEPHYR = """[00:00:01.250,000] <inf> app: start
[00:00:01.250,000] <err> os: ***** BUS FAULT *****
[00:00:01.250,000] <err> os:   Precise data bus error
[00:00:01.250,000] <err> os:   BFAR Address: 0x40013000
[00:00:01.250,000] <err> os: r0/a1:  0x00000003  r1/a2:  0x20000178  r2/a3:  0x00000000
[00:00:01.250,000] <err> os: r3/a4:  0x40013000 r12/ip:  0x00000000 r14/lr:  0x080003e5
[00:00:01.250,000] <err> os:  xpsr:  0x61000000
[00:00:01.250,000] <err> os: Faulting instruction address (r15/pc): 0x080007e4
[00:00:01.250,000] <err> os: >>> ZEPHYR FATAL ERROR 25: Unknown error on CPU 0
[00:00:01.250,000] <err> os: Current thread: 0x20000178 (main)"""


def test_zephyr_report_with_source_lines():
    report = crash.explain(ZEPHYR, ELF)
    assert [c["name"] for c in report["causes"]] == ["PRECISERR"] and report["thread"] == "main"
    assert "clock is off" in report["notes"][0]
    stopped, caller = report["places"]
    assert stopped["function"] == "cpool_init" and stopped["file"].endswith("cpool.c") and stopped["line"] == 79
    assert caller["function"] == "SysTick_Handler" and caller["address"] == 0x080003E4
    assert crash.crash_lines(ZEPHYR.split("\n")) == [1]


@pytest.mark.parametrize("text, names", [
    ("HardFault! CFSR: 0x02000000, HFSR: 0x40000000, PC: 0x08001234", ["DIVBYZERO"]),
    ("CFSR = 00020000 HFSR = 40000000 pc = 00000000 lr = 08000101", ["INVSTATE"]),
    ("  Imprecise data bus error", ["IMPRECISERR"]), ("Stacking error (context area might be not valid)", ["MSTKERR"]),
    ("HFSR=0x00000002", ["VECTTBL"]), ("all is well at 0x08001234", [])])
def test_status_bits_and_words(text, names):
    report = crash.explain(text)
    assert [c["name"] for c in report["causes"]] == names
    assert report["found"] is bool(names)


def test_registers_of_a_lost_stack_carry_a_doubt():
    report = crash.explain("CFSR=0x00001000 PC=0x080007e4 LR=0xFFFFFFFD", ELF)
    assert all("not valid" in place["doubt"] for place in report["places"])
    assert "process stack" in report["places"][1]["text"]


def test_a_foreign_firmware_is_noticed_and_a_raw_one_has_no_symbols(tmp_path):
    assert "not inside this firmware" in crash.explain("PC=0x00400000", ELF)["notes"][0]
    raw = tmp_path / "x.bin"
    raw.write_bytes(b"\0" * 64)
    assert "no symbols" in crash.explain("PC=0x00400000", raw)["notes"][0]


def test_log_lines_get_their_places():
    places = crash.annotate("called 0x080007e4 with 0x20000000", crash.symbolizer(ELF))
    assert [(p["at"], p["text"]) for p in places] == [(7, "cpool_init+0x4 (cpool.c:79)")]


def test_the_probe_uses_the_same_table():
    other = ROOT / "externals" / "openocd" / "gui" / "shared" / "cortexFaults.json"
    if not other.is_file():
        pytest.skip("externals/openocd is not checked out")
    assert json.loads(other.read_text(encoding="utf-8")) == crash.TABLE
