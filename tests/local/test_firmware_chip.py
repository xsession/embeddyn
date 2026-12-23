"""Load address candidates, register accesses, SVD and platform names, chip candidates, the Lab's report."""

import io
import struct
from pathlib import Path

import pytest

pytest.importorskip("capstone")
elffile = pytest.importorskip("elftools.elf.elffile")

from embeddyn.local import chip_maps  # noqa: E402
from embeddyn.local.base_address import candidates  # noqa: E402
from embeddyn.local.firmware import FirmwareAnalyzer  # noqa: E402
from embeddyn.local.firmware_chip import inspect  # noqa: E402
from embeddyn.local.memory_image import MemoryImage  # noqa: E402
from embeddyn.local.register_access import find_accesses  # noqa: E402

FIRMWARE = Path(__file__).resolve().parents[2] / "examples/mechatronics/firmware"
NUCLEO, SENSORS = FIRMWARE / "devboards/bin/nucleo_l476rg.elf", FIRMWARE.parent / "sensors-l476.elf"

SVD = """<?xml version="1.0"?><device><name>TEST1</name><size>32</size><peripherals>
<peripheral><name>UART1</name><groupName>UART</groupName><baseAddress>0x40004400</baseAddress><addressBlock><offset>0</offset><size>0x400</size></addressBlock>
 <registers><register><name>CR1</name><description>Control  register</description><addressOffset>0</addressOffset></register>
  <register><name>DR</name><addressOffset>0x28</addressOffset><size>16</size></register>
  <register><dim>4</dim><dimIncrement>4</dimIncrement><dimIndex>A-D</dimIndex><name>BUF%s</name><addressOffset>0x40</addressOffset></register>
  <cluster><dim>2</dim><dimIncrement>0x10</dimIncrement><name>CH[%s]</name><addressOffset>0x80</addressOffset><register><name>CNT</name><addressOffset>4</addressOffset></register></cluster>
 </registers></peripheral>
<peripheral derivedFrom="UART1"><name>UART2</name><baseAddress>0x40004800</baseAddress></peripheral>
</peripherals></device>"""

REPL = """using "./common.repl"
// uart9: UART.X @ sysbus 0x40009000
flash: Memory.MappedMemory @ sysbus 0x08000000
    size: 0x10000
sram: Memory.MappedMemory @ sysbus 0x20000000
    size: 0x5000
gpioA: GPIOPort.X @ sysbus <0x48000000, +0x400>
timer: Timers.X @ {
        sysbus 0x40000000;
        sysbus new Bus.BusMultiRegistration { address: 0x50000000; size: 0x100; region: "s" }
    }
sysbus:
    init:
        Tag <0x40007000, 0x400073FF> "PWR_BASE"
"""
COMMON = "cpu: CPU.CortexM @ sysbus\n    cpuType: \"cortex-m4\"\nuart1: UART.X @ sysbus 0x40004400\n"


def raw(path: Path) -> tuple[int, bytes]:
    elf = elffile.ELFFile(io.BytesIO(path.read_bytes()))
    parts = sorted((s["p_paddr"], s.data()) for s in elf.iter_segments() if s["p_type"] == "PT_LOAD" and s["p_filesz"])
    base, data = parts[0][0], bytearray()
    for address, block in parts:
        data.extend(b"\xff" * (address - base - len(data)))
        data[address - base:address - base + len(block)] = block
    return base, bytes(data)


def code(*halfwords: int, words: tuple[int, ...] = ()) -> bytes:
    data = struct.pack(f"<{len(halfwords)}H", *halfwords)
    return data + b"\0" * (-len(data) % 4) + struct.pack(f"<{len(words)}I", *words)


# ── load address ────────────────────────────────────────────────────────

def test_the_base_is_found_with_and_without_vectors():
    base, data = raw(SENSORS)
    whole = candidates(data)
    assert whole[0]["base"] == base and whole[0]["vectors"] and whole[0]["sure"]
    cut = candidates(data[0x1234:])                                 # no vectors: the pointers alone
    assert cut[0]["base"] == base + 0x1234 and not cut[0]["vectors"] and cut[0]["sure"]
    header = candidates(bytes(range(64)) + data)
    assert header[0]["base"] == base - 64


def test_nothing_speaks_for_a_base():
    assert candidates(b"") == [] and candidates(b"\xff" * 4096) == [] and candidates(b"text\0" * 13) == []
    assert not any(one["sure"] for one in candidates(bytes((i * 7919 >> 3) & 255 for i in range(8192))))


def test_a_part_of_a_program_is_placed_and_read(tmp_path):
    base, data = raw(SENSORS)
    file = tmp_path / "dump.bin"
    file.write_bytes(data[0x1234:])
    report = FirmwareAnalyzer().analyze(file)["raw"]
    assert (report["base_address"], report["base_from"]) == (base + 0x1234, "evidence") and report["base_candidates"]
    assert len(FirmwareAnalyzer().analyze(file)["image"]["functions"]) > 50        # followed from its pointers, without vectors
    assert FirmwareAnalyzer().analyze(file, "riscv32")["raw"]["base_candidates"] == []
    given = FirmwareAnalyzer().analyze(file, None, 0x1000)["raw"]
    assert (given["base_address"], given["base_from"]) == (0x1000, "given") and given["base_candidates"][0]["base"] == base + 0x1234


# ── register accesses ───────────────────────────────────────────────────

def test_the_accesses_are_those_renode_logs():
    """Taken from ``sysbus LogAllPeripheralsAccess`` with the same firmware."""
    report = inspect(NUCLEO)
    places = {(p["at"], p["kind"]): (r["address"], p["value"]) for one in report["peripherals"] for r in one["registers"] for p in r["places"]}
    assert len(places) == 18
    assert places[0x80001BA, "read"] == (0x4002104C, None)
    assert places[0x80001D6, "write"] == (0x48000018, 0x200000)


def test_two_ways_leave_only_what_both_say():
    # cbz r0, +4; ldr r1, [pc] (A); b; ldr r1 (B); str r0, [r1]; str r0, [r2] with r2 known on both ways
    data = code(0x4A04, 0xB108, 0x4904, 0xE000, 0x4904, 0x6008, 0x6010, 0x4770, 0xBF00, 0xBF00, words=(0x40001000, 0x40002000, 0x40003000))
    found = find_accesses(MemoryImage([(0x08000000, data)]), [0x08000001])["accesses"]
    assert [(a["kind"], a["address"]) for a in found] == [("write", 0x40001000)]


def test_a_call_forgets_and_a_short_write_is_cut():
    # ldr r1,[pc]; mvns r0 (of 0); strh r0,[r1]; bl f; str r0,[r1]; bx lr   f: bx lr
    data = code(0x4904, 0x2000, 0x43C0, 0x8008, 0xF000, 0xF802, 0x6008, 0x4770, 0x4770, 0xBF00, words=(0x40001000,))
    found = find_accesses(MemoryImage([(0x08000000, data)]), [0x08000001])["accesses"]
    assert [(a["kind"], a["address"], a["value"]) for a in found if a["kind"] == "write"] == [("write", 0x40001000, 0xFFFF)]
    assert [a["address"] for a in found if a["kind"] == "passed"] == [0x40001000]


# ── names ───────────────────────────────────────────────────────────────

def test_svd_names(tmp_path):
    file = tmp_path / "t.svd"
    file.write_text(SVD)
    chip = chip_maps.load_svd(file)
    name = lambda address: chip.name_of(address)["text"]  # noqa: E731
    assert [name(a) for a in (0x40004400, 0x40004828, 0x40004448, 0x40004494, 0x40004429, 0x40004500)] == [
        "UART1.CR1", "UART2.DR", "UART1.BUFC", "UART1.CH1.CNT", "UART1.DR+1", "UART1+0x100"]
    assert chip.name_of(0x40004400)["description"] == "Control register" and chip.name_of(0x40009000) is None
    assert name(0xE000ED08) == "SCB.VTOR" and name(0xE000E104) == "NVIC.ISER1"


@pytest.mark.parametrize("text", ["no xml", "<device/>", '<!DOCTYPE d [<!ENTITY a "b">]><device><peripherals/></device>'])
def test_what_is_no_svd(tmp_path, text):
    (tmp_path / "x.svd").write_text(text)
    with pytest.raises(ValueError, match="SVD"):
        chip_maps.load_svd(tmp_path / "x.svd")


def test_platform_names_and_candidates(tmp_path):
    (tmp_path / "common.repl").write_text(COMMON)
    (tmp_path / "chip99.repl").write_text(REPL)
    chip = chip_maps.load_repl(tmp_path / "chip99.repl")
    assert {(p.name, p.base) for p in chip.peripherals} == {("gpioA", 0x48000000), ("timer", 0x40000000), ("timer", 0x50000000), ("PWR", 0x40007000), ("uart1", 0x40004400)}
    assert chip.memories == [(0x08000000, 0x10000, "flash"), (0x20000000, 0x5000, "sram")]
    other = chip_maps.ChipMap("other12", "Renode", "o", [chip_maps.Peripheral("a", 0x48000000, 0x400)])
    found = chip_maps.candidates([0x48000000, 0x40004400, 0x40007000], [0x20005000], 0x08000000, 100, maps=[other, chip])
    assert [g["chips"][0]["name"] for g in found] == ["chip99"] and len(found[0]["evidence"]) == 2
    marked = chip_maps.candidates([0x48000000, 0x40004400, 0x40007000], maps=[other, chip], marking="OTHER12-X")
    assert marked[0]["chips"][0]["name"] == "other12" and marked[0]["evidence"][0] == "the marking names it"
    assert chip_maps.candidates([0x48000000], maps=[chip]) == []    # one address says too little


@pytest.mark.parametrize("marking, chip, fits", [
    ("STM32L476 / RGT6", "stm32l476", 2), ("STM32L476RG", "stm32l496", 1), ("STM32L476RG", "stm32f407", 0), ("N52840\nQIAAD0", "nrf52840", 2),
    ("RP2-B2", "rp2040", 2), ("", "stm32l476", 0), ("GH22A", "stm32l476", 0), ("ATSAMD10D14A", "atsamd10d14am", 2)])
def test_markings(marking, chip, fits):
    assert chip_maps.marking_fits(marking, chip) == fits


# ── the Lab ─────────────────────────────────────────────────────────────

def test_the_studio_names_registers_from_a_stored_svd(tmp_path):
    from embeddyn.mechatronics.gui.studio import Studio, StudioError
    studio = Studio(tmp_path / "data")
    ids = []
    for name, content in (("fw.bin", raw(NUCLEO)[1]), ("t.svd", SVD.encode())):
        ids.append(studio.store.put_asset(content, name=name).id)
    plain = studio.firmware_chip({"asset_id": ids[0]})
    assert plain["map"] is None and {p["name"] for p in plain["peripherals"]} == {""} and plain["base_address"] == 0x08000000
    named = studio.firmware_chip({"asset_id": ids[0], "svd_id": ids[1]})
    assert named["map"]["name"] == "TEST1" and "UART1.CR1" in {r["name"] for p in named["peripherals"] for r in p["registers"]}
    assert any(note.startswith("writes UART1.CR1 = 0x") for note in named["notes"].values())
    for wrong in ({"asset_id": ids[1]}, {"asset_id": ids[0], "chip": "/etc/passwd"}, {"asset_id": ids[0], "svd_id": ids[0]}, {"asset_id": 999}):
        with pytest.raises(StudioError):
            studio.firmware_chip(wrong)


def test_the_command(tmp_path):
    from typer.testing import CliRunner
    from embeddyn.local.cli import studio_app
    (tmp_path / "t.svd").write_text(SVD)
    result = CliRunner().invoke(studio_app, ["peripherals", str(NUCLEO), "--svd", str(tmp_path / "t.svd")])
    assert result.exit_code == 0 and "UART1.CR1" in result.output
    assert CliRunner().invoke(studio_app, ["peripherals", str(tmp_path / "t.svd")]).exit_code == 2
