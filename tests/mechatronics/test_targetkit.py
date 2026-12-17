"""`embeddyn mechatronics target find|new|check`: reading chip files, writing one from a relative, the UNFINISHED line.

The chip files are written in tmp_path. The Renode run is opt-in: set RENODE_BIN and ARM_GCC (an arm-none-eabi-gcc with its
assembler and linker).
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from embeddyn.mechatronics import targetkit

RELATIVE = """\
cpu: CPU.CortexM @ sysbus
    cpuType: "cortex-m4f"
    nvic: nvic

nvic: IRQControllers.NVIC @ sysbus 0xE000E000

flash: Memory.MappedMemory @ sysbus 0x08000000
    size: 0x100000

systemMemory: Memory.MappedMemory @ sysbus 0x1FFF0000
    size: 0x7000

sram1: Memory.MappedMemory @ {
        sysbus 0x10000000;
        sysbus 0x20000000
    }
    size: 0x18000

lpuart1: UART.STM32F7_USART @ sysbus 0x40008000
    frequency: 80000000

usart1: UART.STM32F7_USART @ sysbus 0x40013800    // the console
    frequency: 80000000
"""


@pytest.fixture()
def platforms(tmp_path: Path) -> Path:
    base = tmp_path / "renode" / "platforms"
    (base / "cpus" / "acme").mkdir(parents=True)
    (base / "cpus" / "acme" / "acm100.repl").write_text(RELATIVE)
    return base


def test_plan_reads_memory_and_uart(platforms: Path) -> None:
    plan = targetkit.plan("cpus/acme/acm100", platforms)
    assert plan == targetkit.Plan("cpu", 0x08000000, 0x20008000, "usart1", 0x40013800, 14, "W(U)=0xD")


def test_plan_knows_the_nrf54_uarte(platforms: Path) -> None:
    (platforms / "cpus" / "acme" / "nrf.repl").write_text(RELATIVE.replace("UART.STM32F7_USART", "UART.NRF54H20_UARTE"))
    plan = targetkit.plan("cpus/acme/nrf", platforms)
    assert (plan.mode, plan.init) == (15, "W(U+0x500)=8")


def test_plan_says_why_not(platforms: Path) -> None:
    (platforms / "cpus" / "acme" / "riscy.repl").write_text('cpu: CPU.RiscV32 @ sysbus\n    cpuType: "rv32imac"\n')
    with pytest.raises(targetkit.TargetError, match="Cortex-M"):
        targetkit.plan("cpus/acme/riscy", platforms)
    (platforms / "cpus" / "acme" / "nouart.repl").write_text(RELATIVE.replace("UART.STM32F7_USART", "UART.Mystery_UART"))
    with pytest.raises(targetkit.TargetError, match="Mystery_UART"):
        targetkit.plan("cpus/acme/nouart", platforms)


def test_new_uses_the_relative_and_resizes(platforms: Path, tmp_path: Path) -> None:
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "acm100.json").write_text(json.dumps({"name": "acm100", "description": "ACM100 chip", "toolchain": {}}))
    written = targetkit.new("ACM120-RG", "cpus/acme/acm100", flash=0x80000, ram=0x8000, base=platforms, profiles=profiles)
    assert [p.name for p in written] == ["acm120rg.repl", "acm120rg.json"]
    text = written[0].read_text()
    assert text.startswith(targetkit.UNFINISHED) and targetkit.unfinished(written[0])
    assert 'using "platforms/cpus/acme/acm100.repl"' in text
    assert "flash:\n    size: 0x80000" in text and "sram1:\n    size: 0x8000" in text
    plan = targetkit.plan("cpus/acme/acm120rg", platforms)       # the sizes of the new file win
    assert plan.stack == 0x20008000
    profile = json.loads(written[1].read_text())
    assert profile["name"] == "acm120rg" and "UNFINISHED" in profile["description"]
    with pytest.raises(targetkit.TargetError, match="exists"):
        targetkit.new("ACM120-RG", "cpus/acme/acm100", base=platforms, profiles=profiles)
    with pytest.raises(targetkit.TargetError, match="UNFINISHED itself"):
        targetkit.new("ACM121", "cpus/acme/acm120rg", base=platforms, profiles=profiles)


def test_new_copy_into_another_vendor(platforms: Path, tmp_path: Path) -> None:
    (platforms / "cpus" / "acme" / "acm100.repl").write_text('using "./acm_common.repl"\n' + RELATIVE)
    written = targetkit.new("XYZ9", "cpus/acme/acm100", vendor="other", copy=True, profile=False, base=platforms)
    text = written[0].read_text()
    assert written[0].parent.name == "other" and 'using "platforms/cpus/acme/acm_common.repl"' in text
    assert "usart1: UART.STM32F7_USART @ sysbus 0x40013800" in text


def test_finish_takes_the_line_away(platforms: Path) -> None:
    targetkit.new("ACM130", "cpus/acme/acm100", profile=False, base=platforms)
    assert targetkit.finish("cpus/acme/acm130", platforms)
    assert targetkit.unfinished(platforms / "cpus" / "acme" / "acm130.repl") is None
    assert not targetkit.finish("cpus/acme/acm130", platforms)


def test_stem() -> None:
    assert targetkit.stem("STM32L486RG") == "stm32l486rg"
    with pytest.raises(targetkit.TargetError):
        targetkit.stem("-")


RENODE = os.environ.get("RENODE_BIN")
GCC = os.environ.get("ARM_GCC") or shutil.which("arm-none-eabi-gcc")


@pytest.mark.skipif(not RENODE or not os.environ.get("ARM_GCC"), reason="set RENODE_BIN and ARM_GCC")
def test_check_runs_a_relative_of_a_real_chip(tmp_path: Path) -> None:
    """A chip file on top of the STM32L476 says OK through its USART, in a tree of its own beside Renode's."""
    from embeddyn.mechatronics.boardkit import chips
    real = chips.platforms_root()
    root = tmp_path / "renode"
    (root / "platforms" / "cpus").mkdir(parents=True)
    (root / "platforms" / "cpus" / "st").symlink_to(real / "cpus" / "st")
    base = root / "platforms"
    targetkit.new("STM32L4X6TEST", "cpus/st/stm32l476", vendor="test", flash=0x80000, profile=False, base=base)
    result = targetkit.check("cpus/test/stm32l4x6test", base=base, renode=RENODE)
    assert result["loads"] and result["ok"], result
    assert "b'OK\\n'" in str(result["ran"])


def test_rename_only_the_chip() -> None:
    text = "-DSTM32L476xx stm32l476.repl STM32L476xG NUCLEO-L476RG nucleo_l476rg stm32l4767"
    assert targetkit.rename(text, "stm32l476", "stm32l486") == "-DSTM32L486xx stm32l486.repl STM32L486xG NUCLEO-L476RG nucleo_l476rg stm32l4767"


def test_relatives_nearest_number_first(platforms: Path) -> None:
    for name in ("acme150", "acme200", "acme110", "acme100"):
        (platforms / "cpus" / "acme" / f"{name}.repl").write_text(RELATIVE)
    (platforms / "cpus" / "acme" / "acme160.repl").write_text(targetkit.UNFINISHED + "\n" + RELATIVE)
    # the longest common start (acme1) first, among those the nearest number; UNFINISHED files and acme200 are left out
    assert targetkit.relatives("ACME170", platforms) == ["cpus/acme/acme150", "cpus/acme/acme110", "cpus/acme/acme100"]


def test_finish_cleans_the_profile(platforms: Path, tmp_path: Path) -> None:
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "acm100.json").write_text(json.dumps({"name": "acm100", "description": "ACM100 chip, -DACM100xx"}))
    targetkit.new("ACM140", "cpus/acme/acm100", base=platforms, profiles=profiles)
    assert json.loads((profiles / "acm140.json").read_text())["description"].startswith("UNFINISHED")
    targetkit.finish("cpus/acme/acm140", platforms, profiles)
    assert json.loads((profiles / "acm140.json").read_text())["description"] == "ACM140 chip, -DACM140xx"
