"""CHSM's device modules (externals/chsm/languages/c/modules/devices) as firmware, each against its chip's model.

examples/mechatronics/chsm-devices runs one module, as it is, on an emulated STM32L476 with the I2C and SPI masters
below it and prints its events; which one is the number the test writes to SRAM2 before the start.
Opt-in: set RENODE_BIN (a Renode with embeddyn's models) and build the firmware (`make -C examples/mechatronics/chsm-devices`).
"""
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = ROOT / "examples/mechatronics/chsm-devices-l476.elf"
RENODE = os.environ.get("RENODE_BIN")

pytestmark = pytest.mark.skipif(not RENODE or not FIRMWARE.exists(),
                                reason="set RENODE_BIN and build examples/mechatronics/chsm-devices")

SPI = ("select: SPI.SPIMultiplexer @ spi1\n    multipleSelection: true\n    init:\n        SetActiveLow 0\n\n"
       "gpioPortA:\n    4 -> select@0\n\n")
FRAM = ("fram: I2C.MB85RC1MT\n\nframLo: I2C.MB85RC1MTLo @ i2c1 0x50\n    mb85rc1mt: fram\n\n"
        "framHi: I2C.MB85RC1MTHi @ i2c1 0x51\n    mb85rc1mt: fram\n")

# module: (number in the firmware, the model in the .repl, monitor lines before the run)
MODULES = {
    "ltc2471": (0, "chip: Sensors.LTC2471 @ i2c1 0x14\n", ["sysbus.i2c1.chip Voltage 0.75"]),
    "lm73": (1, "chip: Sensors.LM73 @ i2c1 0x48\n", ["sysbus.i2c1.chip Temperature 31.25"]),
    "sht30": (2, "chip: Parts.SHT31 @ i2c1 0x44\n", ["sysbus.i2c1.chip Temperature 27.5", "sysbus.i2c1.chip Humidity 61.5"]),
    "tmp468": (3, "chip: Sensors.TMP468 @ i2c1 0x48\n", [f"sysbus.i2c1.chip RemoteTemperature{i} {20 + 7.5 * i}" for i in range(1, 5)]),
    "fram": (4, FRAM, []),
    "dac8565": (5, SPI + "chip: Parts.DAC8565 @ select 0\n", []),
}


def _run(tmp_path: Path, name: str, after: tuple[str, ...] = ()) -> tuple[str, str]:
    number, chip, before = MODULES[name]
    out = tmp_path / f"{name}.txt"
    (tmp_path / f"{name}.repl").write_text('using "platforms/cpus/st/stm32l476.repl"\n\nnvic:\n    systickFrequency: 4000000\n\n' + chip,
                                           encoding="utf-8")
    (tmp_path / f"{name}.resc").write_text("\n".join([
        f'mach create "{name}"', f"machine LoadPlatformDescription @{tmp_path / name}.repl", f"sysbus LoadELF @{FIRMWARE}",
        "sysbus WriteDoubleWord 0x10000000 0xC4D5DE71", f"sysbus WriteDoubleWord 0x10000004 {number}",
        f"sysbus.usart2 CreateFileBackend @{out} true", *before, 'emulation RunFor "3"', *after, "quit", ""]), encoding="utf-8")
    done = subprocess.run([RENODE, "--disable-gui", "--plain", "--console", "-e", f"include @{tmp_path / name}.resc"],
                          timeout=600, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
    return out.read_text(encoding="utf-8").replace("\r", "") if out.exists() else "", done.stdout


def _numbers(text: str, start: str) -> list[list[float]]:
    return [[float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", line[len(start):])] for line in text.splitlines() if line.startswith(start)]


def test_ltc2471(tmp_path):
    text, _ = _run(tmp_path, "ltc2471")
    assert _numbers(text, "ltc2471 sample")[-1] == [39322]          # 0.75 V of 1.25 V in 16 bits
    assert "error" not in text


def test_lm73(tmp_path):
    text, _ = _run(tmp_path, "lm73")
    assert "lm73 online" in text
    # The module reads once before the chip's first conversion ends, so the first value is the power-on 0x7FFC.
    assert _numbers(text, "lm73 temperature")[-1] == [31.25]


def test_sht30(tmp_path):
    text, _ = _run(tmp_path, "sht30")
    assert "sht30 online" in text
    temperature, humidity = _numbers(text, "sht30 temperature")[-1]
    assert abs(temperature - 27.5) < 0.01 and abs(humidity - 61.5) < 0.01


def test_tmp468(tmp_path):
    text, _ = _run(tmp_path, "tmp468")
    assert "tmp468 online" in text
    # The module sets an n-factor of +1 on remotes 1-3, which reads 0.12 degC higher (the model applies it).
    assert _numbers(text, "tmp468 remote")[-1] == pytest.approx([27.62, 35.12, 42.62, 50.0], abs=0.01)


def test_fram(tmp_path):
    text, _ = _run(tmp_path, "fram")
    assert "fram written" in text                                   # 300 bytes from 0xFF80: over the 64 KB page boundary
    assert "fram read back the same" in text


def test_dac8565(tmp_path):
    text, monitor = _run(tmp_path, "dac8565", tuple(f"sysbus.spi1.select.chip Voltage{c}" for c in "ABCD"))
    assert text.count("dac8565 written") == 2                       # the second set waited for the first
    volts = [float(line) for line in monitor.splitlines() if re.fullmatch(r"\s*\d+(\.\d+)?\s*", line)][-4:]
    assert volts == pytest.approx([0.15625, 0.3125, 0.46875, 0.9375])  # 0x1000, 0x2000, 0x3000, 0x6000 of 2.5 V
