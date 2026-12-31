"""The heat map of the firmware: block counts on functions, files and lines (embeddyn/local/codeheat.py)."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from embeddyn.local import codeheat, coderuntime

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples/mechatronics"
ELF = EXAMPLES / "firmware/rc-servo-l476.elf"
needs_firmware = pytest.mark.skipif(not ELF.is_file(), reason="build it: make -C examples/mechatronics/firmware/rc-servo-l476")


def core(code, blocks, edges=(), interrupts=(), **more):
    return {"blocks": blocks, "edges": list(edges), "interrupts": list(interrupts), "history": [[0, 0], [500_000, 0], [1_000_000, 50_000_000]],
            "instructions": sum(size * n for _, size, n in blocks), "start_us": 0, "now_us": 1_000_000, "mips": 100, **more}


@pytest.fixture(scope="module")
def code():
    if not ELF.is_file():
        pytest.skip("build it: make -C examples/mechatronics/firmware/rc-servo-l476")
    return codeheat.code_map([str(ELF)], "arm-m")


def index(code, name):
    return next(i for i, f in enumerate(code.functions) if f["name"] == name)


def test_functions_have_their_files_and_sources(code):
    main = code.functions[index(code, "main")]
    assert (main["file"], main["line"] > 0) == ("main.c", True)
    assert code.source(main["source"]) == EXAMPLES / "firmware/rc-servo-l476/main.c"


def test_blocks_become_heat_entries_and_callers(code):
    adc, main = (code.functions[index(code, n)] for n in ("adc_read", "main"))
    data = core(code, [[adc["address"], 3, 10], [main["address"], 2, 1], [main["address"] + 100, 1, 4]],
                edges=[[main["address"], adc["address"], 9], [adc["address"], main["address"] + 100, 9], [adc["address"], adc["address"], 5]],
                interrupts=[[adc["address"], 1]])
    made = codeheat.picture(data, code)
    heat = {row[0]: row[1:] for row in made["heat"]}
    assert heat[index(code, "adc_read")][:2] == [30, 10]          # nine calls and an interrupt; the loop is no entry
    assert heat[index(code, "main")][:2] == [6, 0]                # a return into it is no entry
    assert made["edges"] == [[index(code, "main"), index(code, "adc_read"), 9]]
    assert made["exact"] and sum(row[0] for row in heat.values()) == data["instructions"]
    assert made["load"] == pytest.approx(36 / 100e6)
    assert made["history"] == [[0.5, 0.0], [1.0, 1.0]]


def test_code_outside_the_firmware_is_told_in_pages(code):
    made = codeheat.picture(core(code, [[0x1FFF0010, 4, 2], [0x1FFF0020, 1, 1], [0x1FFF0200, 1, 1]]), code)
    assert [f["name"] for f in made["extra"]] == ["0x1fff0000", "0x1fff0200"]
    assert sum(row[1] for row in made["heat"]) == 10


def test_lines_of_the_source(code):
    adc = code.functions[index(code, "adc_read")]
    data = core(code, [[adc["address"], 3, 10]])
    made = codeheat.source_heat(data, code, adc["source"])
    assert sum(n for _, n in made["heat"]) == 30 and adc["line"] in dict(made["heat"])
    assert "adc_read" in "\n".join(made["lines"][adc["line"] - 6:adc["line"]])   # the first line with code
    with pytest.raises(LookupError):
        codeheat.source_heat(data, code, "/etc/passwd")           # only files of the firmware


def test_lengths_of_instructions():
    thumb, riscv = codeheat.instruction_length("arm-m"), codeheat.instruction_length("riscv")
    assert [thumb(bytes.fromhex(x), 0) for x in ("00bf", "00f0", "ffe7", "4ff0")] == [2, 4, 2, 4]
    assert [riscv(bytes.fromhex(x), 0) for x in ("0100", "13000000")] == [2, 4]
    xtensa = codeheat.instruction_length("xtensa")
    assert [xtensa(bytes.fromhex(x), 0) for x in ("364100", "1df0", "3df0", "e50100")] == [3, 2, 2, 3]   # entry, retw.n, nop.n, call8
    assert codeheat.instruction_length("msp430") is None


@needs_firmware
def test_unknown_instruction_lengths_keep_the_sum():
    code = codeheat.CodeMap([ELF], "msp430")
    main = code.functions[index(code, "main")]
    made = codeheat.picture(core(code, [[main["address"], 7, 3]]), code)
    assert not made["exact"] and made["heat"][0][1] == 21


@needs_firmware
def test_a_hex_file_takes_the_names_of_the_elf_beside_it(tmp_path):
    shutil.copy(ELF, tmp_path / "app.elf")
    (tmp_path / "app.hex").write_text(":00000001FF\n")
    assert codeheat.code_map([str(tmp_path / "app.hex")], "arm-m").functions
    assert not codeheat.code_map([str(tmp_path / "gone.hex")], "arm-m").functions


def test_meter_without_renode_does_not_wait():
    meter = codeheat.Meter()
    assert meter.read() is None and meter.ask("flush") is False
    assert "CodeHeatStart" in meter.commands()
    assert ' "/work/app.bin"' in codeheat.Meter(image="/work/app.bin").commands()


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="RENODE_BIN needed")
def test_renode_counts_every_instruction():
    meter = codeheat.Meter()
    script = (f'$bin=@{ELF}; include @{EXAMPLES}/renode/stm32l476-servo.resc; emulation SetGlobalAdvanceImmediately true; {meter.commands()}; '
              'emulation RunFor "0.2"; sysbus.cpu ExecutedInstructions; emulation CodeHeatStop; quit')
    done = subprocess.run([os.environ["RENODE_BIN"], "--disable-gui", "--console", "--plain", "-e", script], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)
    data = meter.read()
    assert data, done.stdout[-2000:]
    one = data["cores"][0]
    assert f"0x{one['instructions']:016X}" in done.stdout or str(one["instructions"]) in done.stdout
    made = codeheat.picture(one, codeheat.code_map(one["files"], one["architecture"]))
    assert sum(row[1] for row in made["heat"]) == one["instructions"] == sum(s * n for _, s, n in one["blocks"])
    names = [f["name"] for f in codeheat.code_map(one["files"], one["architecture"]).functions]
    assert [names[i] for i, _ in made["interrupts"]] == ["TIM2_IRQHandler"]
    assert json.dumps(made)


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="RENODE_BIN needed")
@pytest.mark.skipif(not (EXAMPLES / "firmware/tbeam-menu-zephyr.elf").exists(), reason="tbeam-menu-zephyr has not been built here")
def test_an_image_in_a_serial_flash_has_names_tasks_and_times():
    """The ESP32 starts from a flash that Renode does not count as loaded, and its second core never runs."""
    image = EXAMPLES / "firmware/tbeam-menu-zephyr.bin"
    meter = codeheat.Meter(image=image.as_posix())
    script = (f'$bin=@{image}; include @{EXAMPLES}/boards/tbeam_touch/tbeam_touch.resc; emulation SetGlobalAdvanceImmediately true; {meter.commands()}; '
              'emulation RunFor "0.4"; emulation CodeHeatStop; quit')
    done = subprocess.run([os.environ["RENODE_BIN"], "--disable-gui", "--console", "--plain", "-e", script], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)
    data, times = meter.read(), meter.read(".time")
    assert data and times, done.stdout[-2000:]
    core = data["cores"][0]
    code = codeheat.code_map(core["files"], core["architecture"])
    made = codeheat.picture(core, code)
    assert made["exact"] and "lv_obj_create" in {code.functions[i]["name"] for i, *_ in made["heat"] if i < len(code.functions)}
    assert {"idle", "sysworkq"} <= set(coderuntime.task_names(core, code).values())
    assert coderuntime.timeline(core, times["cores"][0], code)["moments"] and len(times["cores"]) == 2
