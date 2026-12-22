from pathlib import Path

from embeddyn.local.firmware import FirmwareAnalyzer


def test_raw_firmware_and_compare(tmp_path):
    first = tmp_path / "a.bin"
    second = tmp_path / "b.bin"
    first.write_bytes(b"Hello firmware\x00" + bytes(range(64)))
    second.write_bytes(b"Hello firmware\x00" + bytes(range(63)) + b"X")
    analyzer = FirmwareAnalyzer()
    report = analyzer.analyze(first, "arm")
    assert report["format"] == "Raw binary"
    assert report["size"] == first.stat().st_size
    assert any("Hello firmware" in item["value"] for item in report["strings"])
    comparison = analyzer.compare(first, second)
    assert comparison["changed_bytes"] >= 1


def test_intel_hex_detection(tmp_path):
    image = tmp_path / "test.hex"
    image.write_text(":0400000001020304F2\n:00000001FF\n")
    report = FirmwareAnalyzer().analyze(image)
    assert report["format"] == "Intel HEX"
    assert report["intel_hex"]["data_bytes"] == 4


def _intel_hex_record(address: int, record_type: int, payload: bytes) -> str:
    body = bytes([len(payload)]) + address.to_bytes(2, "big") + bytes([record_type]) + payload
    checksum = (-sum(body)) & 0xFF
    return ":" + (body + bytes([checksum])).hex().upper()


def test_standard_uf2_detection_and_block_validation(tmp_path):
    import struct

    block = bytearray(512)
    struct.pack_into(
        "<IIIIIIII",
        block,
        0,
        0x0A324655,
        0x9E5D5157,
        0,
        0x20000000,
        4,
        0,
        1,
        0xE48BFF56,
    )
    block[32:36] = b"UF2!"
    struct.pack_into("<I", block, 508, 0x0AB16F30)
    image = tmp_path / "valid.uf2"
    image.write_bytes(block)

    report = FirmwareAnalyzer().analyze(image)
    assert report["format"] == "UF2"
    assert report["uf2"]["block_count"] == 1
    assert report["uf2"]["invalid_blocks"] == 0
    assert report["uf2"]["address_min"] == 0x20000000


def test_intel_hex_ranges_are_order_independent_and_reject_bad_lengths(tmp_path):
    image = tmp_path / "out-of-order.hex"
    lines = [
        _intel_hex_record(0x1000, 0x00, b"ABCD"),
        _intel_hex_record(0x0000, 0x00, b"EFGH"),
        ":04000000010203F6",  # Declares four payload bytes but encodes only three.
        _intel_hex_record(0x0000, 0x01, b""),
    ]
    image.write_text("\n".join(lines) + "\n", encoding="ascii")
    report = FirmwareAnalyzer().analyze(image)["intel_hex"]
    assert report["ranges"] == [[0, 4], [0x1000, 0x1004]]
    assert report["data_bytes"] == 8
    assert any("length mismatch" in error for error in report["errors"])


def test_cortex_m_elf_is_disassembled_as_thumb():
    import pytest
    pytest.importorskip("elftools")
    pytest.importorskip("capstone")
    elf = Path(__file__).resolve().parents[2] / "examples/mechatronics/firmware/devboards/bin/nucleo_l476rg.elf"
    report = FirmwareAnalyzer().analyze(elf)["elf"]
    assert report["entry"] & 1 and report["disassembled_as"] == "thumb"
    text = next(section for section in report["executable_sections"] if section["name"] == ".text")
    assert len(text["disassembly"]) > 100                     # as ARM it stopped after a few words
    assert {"push", "bl", "ldr"} <= {item["mnemonic"] for item in text["disassembly"]}


def test_intel_hex_and_srec_are_found_by_content_without_a_suffix(tmp_path):
    from embeddyn.local.firmware import detect_format
    ihex = b":10000000000000200D00000800000000000000002B\n:00000001FF\n"
    assert detect_format(ihex, "") == "Intel HEX"
    assert detect_format(b"S00600004844521B\nS9030000FC\n", "") == "Motorola S-record"
    assert detect_format(b":not hex at all", "") == "Raw binary"


def _ti_coff(target: int, code: bytes, unit: int = 1) -> bytes:
    """A COFF2 file as TI's linker writes it: one .text and one .bss section, two symbols (one with a long name)."""
    import struct
    head, optional, sections = 22, 28, 2 * 48
    raw = head + optional + sections
    table = raw + len(code)
    long_name = b"a_function_with_a_long_name\0"
    data = struct.pack("<HHIIIHHH", 0xC2, 2, 0, table, 3, optional, 0x2, target)
    data += struct.pack("<HHIIIIII", 0x108, 0, len(code), 0, 0, 0x8000, 0x8000, 0)
    data += struct.pack("<8sIIIIIIIIIHH", b".text", 0x8000, 0x8000, len(code) // unit, raw, 0, 0, 0, 0, 0x20, 0, 0)
    data += struct.pack("<8sIIIIIIIIIHH", b".bss", 0x400, 0x400, 16, 0, 0, 0, 0, 0, 0x80, 0, 1)
    data += code
    data += struct.pack("<8sIhHBB", b"_main", 0x8000, 1, 0x24, 2, 1) + bytes(18)      # followed by an auxiliary entry
    data += struct.pack("<IIIhHBB", 0, 4, 0x8004, 1, 0x24, 2, 0)
    return data + struct.pack("<I", 4 + len(long_name)) + long_name


def test_ti_out_files_are_elf_or_coff(tmp_path):
    from embeddyn.local.firmware import detect_format

    image = tmp_path / "stored"                                        # an upload is stored without its name
    image.write_bytes(_ti_coff(0x0097, bytes.fromhex("0000a0e1") * 2))
    report = FirmwareAnalyzer().analyze(image)
    coff = report["coff"]
    assert report["format"] == "TI COFF" and coff["machine"] == "TI ARM (TMS470)" and coff["entry"] == 0x8000
    assert [(s["name"], s["type"], s["address"], s["size"]) for s in coff["sections"]] == [(".text", "code", 0x8000, 8), (".bss", "uninitialised", 0x400, 16)]
    assert [(s["name"], s["address"]) for s in coff["symbols"]] == [("_main", 0x8000), ("a_function_with_a_long_name", 0x8004)]
    image.write_bytes(_ti_coff(0x009D, bytes(8), unit=2))
    assert FirmwareAnalyzer().analyze(image)["coff"]["sections"][0]["size"] == 8       # the C2800 counts in 16-bit words
    assert detect_format(b"\xc2\x00" + bytes(40)) == "Raw binary" and detect_format(b"\x7fELF" + bytes(40), ".out") == "ELF"


def test_a_session_loads_the_firmware_by_its_content(tmp_path):
    from types import SimpleNamespace

    import pytest

    from embeddyn.local.emulation import EmulationManager

    manager = EmulationManager.__new__(EmulationManager)
    manager.toolchain = SimpleNamespace(renode="renode", openocd=None)
    platform = tmp_path / "board.repl"
    platform.write_text("")

    def loads(name, data):
        (tmp_path / name).write_bytes(data)
        return " ".join(manager._build_command(target="renode", script=None, platform=platform, firmware=tmp_path / name, extra_args=[], custom_command=None))

    assert "LoadELF" in loads("app.out", b"\x7fELF" + bytes(60)) and "LoadELF" in loads("0f3a", b"\x7fELF" + bytes(60))
    assert "LoadHEX" in loads("0f3b", b":0400000001020304F2\n:00000001FF\n") and "LoadBinary" in loads("app.bin", bytes(64))
    with pytest.raises(ValueError, match="COFF"):
        loads("old.out", _ti_coff(0x0097, bytes(8)))
