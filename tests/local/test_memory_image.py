"""One memory image from every format; code found from the vectors; names of processors; log levels; newest points."""

import struct

import pytest

from embeddyn.local.firmware import FirmwareAnalyzer, disassemble, infer_architecture
from embeddyn.local.loglevel import detect_level
from embeddyn.local.memory_image import block_map, load_image, MemoryImage
from embeddyn.local.models import TelemetryPoint
from embeddyn.local.store import LocalStore

BASE = 0x08004000


def cortex_image(base: int = BASE) -> bytes:
    """Vectors, constants that decode to nothing, reset at 0x100 that calls 0x120, a callback at 0x140 only pointed to."""
    data = bytearray(b"\xff" * 0x200)
    vectors = [0x20010000, base + 0x101, base + 0x111, base + 0x111] + [0xFFFFFFFF] * 12
    struct.pack_into("<16I", data, 0, *vectors)
    data[0x100:0x108] = bytes.fromhex("00b5" "00f00df8" "00bd")          # push {lr}; bl 0x120; pop {pc}
    data[0x110:0x112] = bytes.fromhex("fee7")                              # b .
    data[0x120:0x124] = bytes.fromhex("0120" "7047")                       # movs r0, #1; bx lr
    data[0x140:0x144] = bytes.fromhex("10b5" "10bd")                       # push {r4, lr}; pop {r4, pc}
    struct.pack_into("<I", data, 0x180, base + 0x141)
    return bytes(data)


def as_hex(data: bytes, base: int) -> bytes:
    def line(address, kind, payload):
        body = bytes([len(payload)]) + address.to_bytes(2, "big") + bytes([kind]) + payload
        return ":" + (body + bytes([-sum(body) & 0xFF])).hex().upper()
    rows = [line(0, 4, (base >> 16).to_bytes(2, "big"))]
    rows += [line((base + at) & 0xFFFF, 0, data[at:at + 16]) for at in range(0, len(data), 16)]
    return "\n".join([*rows, line(0, 1, b"")]).encode()


def as_srec(data: bytes, base: int) -> bytes:
    rows = []
    for at in range(0, len(data), 16):
        body = (base + at).to_bytes(4, "big") + data[at:at + 16]
        body = bytes([len(body) + 1]) + body
        rows.append("S3" + (body + bytes([~sum(body) & 0xFF])).hex().upper())
    return "\n".join(rows).encode()


def as_uf2(data: bytes, base: int) -> bytes:
    out = b""
    for at in range(0, len(data), 256):
        head = struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0, base + at, 256, at // 256, len(data) // 256, 0)
        out += (head + data[at:at + 256]).ljust(508, b"\0") + struct.pack("<I", 0x0AB16F30)
    return out


@pytest.mark.parametrize("name, write", [("raw.bin", lambda d, b: d), ("a.hex", as_hex), ("a.s19", as_srec), ("a.uf2", as_uf2)])
def test_every_format_gives_the_same_code(tmp_path, name, write):
    file = tmp_path / name
    file.write_bytes(write(cortex_image(), BASE))
    report = FirmwareAnalyzer().analyze(file)
    image = report["image"]
    assert [t["address"] for t in image["vector_tables"]] == [BASE]
    assert image["functions"] == [BASE + at for at in (0x100, 0x110, 0x120, 0x140)]
    listing = image["executable_sections"][0]["disassembly"]
    assert [i["mnemonic"] for i in listing] == ["push", "bl", "pop", "b", "movs", "bx", "push", "pop"]    # and no vector read as code
    if name == "raw.bin":
        assert (report["raw"]["base_address"], report["raw"]["base_from"]) == (BASE, "vectors")


def test_a_given_load_address_wins(tmp_path):
    file = tmp_path / "raw.bin"
    file.write_bytes(cortex_image())
    report = FirmwareAnalyzer().analyze(file, None, 0x1000)
    assert report["raw"]["base_address"] == 0x1000 and report["image"]["vector_tables"] == []


def test_reading_goes_on_behind_constants():
    code = bytes.fromhex("0120" "ffffffff" "0220")
    names = [i["mnemonic"] for i in disassemble(code, 0, "cortex_m4")]
    assert names[0] == "movs" and names[-1] == "movs" and "(data)" in names


def test_block_map_names_what_it_holds():
    import random
    noise = random.Random(1).randbytes(4096)
    kinds = [run["kind"] for region in block_map(MemoryImage([(0, noise), (0x2000, b"\xff" * 1024 + b"Hello, world. " * 40)]))["regions"]
             for run in region["runs"]]
    assert kinds[:3] == ["packed", "erased", "text"]


def test_overlapping_records_and_damaged_lines():
    assert MemoryImage([(0, b"aaaa"), (2, b"bbbb")]).blocks == [(0, b"aabbbb")]
    assert load_image(b":0400000001020304F2\n:04000000010203FF00\nnoise\n", "Intel HEX").blocks == [(0, b"\1\2\3\4")]


@pytest.mark.parametrize("machine, bits, name", [
    ("EM_RISCV", 32, "riscv32"), ("EM_RISCV", 64, "riscv64"), ("EM_386", 32, "x86"), ("EM_X86_64", 64, "x86_64"),
    ("EM_PPC", 32, "ppc"), ("EM_ARM", 32, "arm"), ("EM_AARCH64", 64, "arm64"), ("EM_AVR", 32, None), ("AArch64", 64, "arm64")])
def test_processor_names(machine, bits, name):
    assert infer_architecture(machine, bits) == name


def test_compressed_riscv_is_read():
    assert [i["mnemonic"] for i in disassemble(bytes.fromhex("411106c6" "13050000"), 0, "riscv32")][:2] == ["c.addi", "c.swsp"]


@pytest.mark.parametrize("line, level", [
    ("Info : Listening on port 3333 for gdb connections", "INFO"), ("Error: unable to open CMSIS-DAP device", "ERROR"),
    ("Warn : target not halted", "WARNING"), ("Debug: 12 34 command.c", "DEBUG"), ("12:10:09.1234 [WARNING] sysbus: read from unknown", "WARNING"),
    ("[00:00:01.250,000] <err> can: bus off", "ERROR"), ("<wrn> i2c: nack", "WARNING"), ("E (312) wifi: init failed", "ERROR"),
    ("main.c:12:3: error: expected ';'", "ERROR"), ("Open On-Chip Debugger 0.12.0", "INFO"), ("Traceback (most recent call last):", "ERROR"),
    ("temperature: 21.5", "INFO"), ("information is not a level", "INFO"), ("Dumped 12 blocks", "INFO"),
    ("[ERROR] cpu: abort", "ERROR"), ("ValueError: bad", "ERROR"), ("error_count: 0", "INFO")])
def test_the_level_comes_from_the_text(line, level):
    assert detect_level(line) == level


def test_telemetry_keeps_the_newest(tmp_path):
    store = LocalStore(tmp_path)
    store.initialize() if hasattr(store, "initialize") else None
    session = store.create_session(target="native", firmware_asset_id=None, project_id=None, command=["x"])
    store.append_telemetry(session, [TelemetryPoint(timestamp=float(i), channel="a", value=i) for i in range(50)])
    assert [p["value"] for p in store.query_telemetry(session, limit=5)] == [45, 46, 47, 48, 49]
    assert store.count_telemetry(session) == 50 and store.count_telemetry(session, since=40) == 10
