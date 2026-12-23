"""Two firmware files compared by address."""

import shutil
import subprocess

import pytest
from test_memory_image import BASE, as_hex, as_srec, cortex_image

from embeddyn.local.firmware_compare import compare


def files(tmp_path, a: bytes, b: bytes, names=("a.bin", "b.bin")):
    out = [tmp_path / name for name in names]
    for path, data in zip(out, (a, b)):
        path.write_bytes(data)
    return out


def test_a_chip_dump_is_the_release(tmp_path):
    image = cortex_image()
    report = compare(*files(tmp_path, as_hex(image, BASE), image + b"\xff" * 4096, ("release.hex", "dump.bin")))
    assert (report["verdict"], report["ranges"]) == ("same", [])
    assert report["b"]["base"] == BASE                                     # from its vectors


def test_a_dump_with_settings_behind_the_code(tmp_path):
    image = cortex_image()
    dump = image + b"\xff" * 512 + b"serial 0042" + b"\xff" * 100
    report = compare(*files(tmp_path, as_srec(image, BASE), dump, ("release.s19", "dump.bin")))
    assert report["verdict"] == "a_in_b" and report["bytes"] == {"same": report["a"]["content"], "changed": 0, "only_a": 0, "only_b": 11}
    assert [(r["address"], r["size"], r["kind"]) for r in report["ranges"]] == [(BASE + len(image) + 512, 11, "only_b")]
    assert compare(tmp_path / "dump.bin", tmp_path / "release.s19")["verdict"] == "b_in_a"


def test_a_patched_instruction_is_named(tmp_path):
    image = bytearray(cortex_image())
    image[0x120] = 0x00                                                    # movs r0, #0 instead of #1
    report = compare(*files(tmp_path, cortex_image(), bytes(image)))
    assert report["verdict"] == "different"
    change, = report["ranges"]
    assert (change["address"], change["size"], change["kind"], change["where"], change["a"], change["b"]) == (
        BASE + 0x120, 1, "changed", f"sub_{BASE + 0x120:x}", "01", "00")


def test_a_raw_file_without_vectors_goes_where_the_other_starts(tmp_path):
    data = bytes(range(200))
    a, b = files(tmp_path, as_hex(data, 0x08010000), data, ("a.hex", "b.bin"))
    report = compare(a, b)
    assert report["verdict"] == "same" and "0x08010000" in report["notes"][0]
    assert compare(a, b, base_b=0x1000)["verdict"] == "apart"


def test_nothing_to_compare(tmp_path):
    assert compare(*files(tmp_path, b"\xff" * 64, b"abc"))["verdict"] == "empty"
    with pytest.raises(ValueError, match="Windows"):
        compare(*files(tmp_path, b"MZ" + bytes(100), b"abc"))


@pytest.mark.skipif(not (shutil.which("arm-none-eabi-gcc") and shutil.which("arm-none-eabi-as")), reason="needs arm-none-eabi-gcc")
def test_functions_of_two_builds(tmp_path):
    def build(name, limit, extra=""):
        source = tmp_path / f"{name}.c"
        source.write_text(f"int table[2] = {{1, {limit}}};\nint stay(int x) {{ return x * 3; }}\n"
                          f"int limit(int x) {{ return x > {limit} ? 0 : x; }}\n{extra}")
        out, script = tmp_path / f"{name}.elf", tmp_path / "flash.ld"
        script.write_text("MEMORY { F (rx) : ORIGIN = 0x08000000, LENGTH = 64K  R (rw) : ORIGIN = 0x20000000, LENGTH = 16K }\n"
                          "SECTIONS { .text : { *(.text*) } > F  .data : { *(.data*) } > R AT > F }\n")
        subprocess.run(["arm-none-eabi-gcc", "-B", shutil.which("arm-none-eabi-as")[:-2], "-mcpu=cortex-m4", "-mthumb", "-O1", "-nostdlib", "-nostartfiles", "-T", str(script), "-Wl,-e,stay", "-o", str(out), str(source)], check=True, capture_output=True)
        return out
    a, b = build("a", 20), build("b", 30, "int more(void) { return 7; }\n")
    report = compare(a, b)
    assert {(f["name"], f["change"]) for f in report["functions"]} == {("limit", "changed"), ("more", "added")}
    named = {name for r in report["ranges"] for name in r["where"].split(", ")}
    assert {"limit", "more"} <= named and "stay" not in named
    assert compare(a, a)["functions"] == []
