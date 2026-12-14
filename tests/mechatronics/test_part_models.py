"""Serial flash and air sensor models of the Renode build, driven the way a firmware drives them.

Opt-in: needs a Renode build with the embeddyn part models (``RENODE_BIN``); skipped without it.
"""
from __future__ import annotations

import os
import re
import subprocess

import pytest

RENODE = os.environ.get("RENODE_BIN")
pytestmark = pytest.mark.skipif(not RENODE, reason="needs RENODE_BIN (a Renode build with the embeddyn part models)")

PLATFORM = """using "platforms/cpus/st/stm32f4.repl"

bus: SPI.STM32SPI @ sysbus 0x50100000
    series: STM32Series.F4

bus2: SPI.STM32SPI @ sysbus 0x50100400
    series: STM32Series.F4

nor: Parts.SerialNorFlash @ bus
    part: "MT25QL256ABA1EW9-0SIT"
    image: "{image}"

marked: Parts.SerialNorFlash @ bus2
    part: "RW161"

bus3: SPI.STM32SPI @ sysbus 0x50100800
    series: STM32Series.F4

words: Parts.SerialNorFlash @ bus3
    part: "SST25VF040B"

air: Sensors.CCS811 @ i2c1 0x5A
"""


class Session:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def label(self, name: str, *commands: str) -> None:
        self.lines += [f'echo "@@ {name}"', *commands, 'echo "@@/"']

    def transfer(self, name: str, *sent: int, read: int = 0, device: str = "bus.nor") -> None:
        """One transfer: chip select low, the bytes, then ``read`` more whose answers are kept, chip select high."""
        path = f"sysbus.{device}"
        self.lines += [f"{path} Transmit {value:#x}" for value in sent]
        if read:
            self.label(name, *[f"{path} Transmit 0x0"] * read)
        self.lines.append(f"{path} FinishTransmission")

    def wait(self, seconds: float) -> None:
        self.lines.append(f'emulation RunFor "{seconds}"')

    def air(self, *sent: int, read: int = 0, name: str = "") -> None:
        self.lines.append(f"sysbus.i2c1.air Write [{', '.join(f'{v:#x}' for v in sent)}]")
        if read:
            self.label(name, f"sysbus.i2c1.air Read {read}")
        self.lines.append("sysbus.i2c1.air FinishTransmission")

    def run(self, tmp) -> dict[str, list[int]]:
        (tmp / "image.bin").write_bytes(bytes(range(16)))
        (tmp / "bench.repl").write_text(PLATFORM.format(image=(tmp / "image.bin").as_posix()))
        script = ["mach create", f"machine LoadPlatformDescription @{tmp}/bench.repl", "sysbus.cpu IsHalted true", *self.lines, "quit"]
        (tmp / "bench.resc").write_text("\n".join(script) + "\n")
        out = subprocess.run([RENODE, "--disable-gui", "--plain", "--console", "-e", f"include @{tmp}/bench.resc"],
                             capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL).stdout
        errors = [line for line in out.splitlines() if "There was an error" in line or "Error E" in line]
        assert not errors, "\n".join(errors[:5])
        values: dict[str, list[int]] = {}
        name = None
        for line in out.splitlines():
            if "@@/" in line:
                name = None
            elif match := re.search(r"@@ (.+)$", line):
                name = match[1].strip()
                values[name] = []
            elif name is not None:
                values[name] += [int(v, 16) for v in re.findall(r"0x[0-9A-Fa-f]+", line)]
                values[name] += [int(v == "True") for v in re.findall(r"\b(True|False)\b", line)]
        return values


@pytest.fixture(scope="module")
def seen(tmp_path_factory):
    s = Session()
    # --- MT25QL256ABA
    s.transfer("id", 0x9F, read=6)
    s.transfer("id of the marking", 0x9F, read=6, device="bus2.marked")
    s.transfer("sfdp", 0x5A, 0, 0, 0, 0, read=4)
    s.transfer("sfdp density", 0x5A, 0, 0, 0x14, 0, read=4)
    s.transfer("image", 0x03, 0, 0, 4, read=4)
    s.transfer("", 0x02, 0, 0x10, 0, 0x55)                      # no write enable: nothing happens
    s.transfer("refused", 0x03, 0, 0x10, 0, read=1)
    s.transfer("", 0x06)
    s.transfer("enabled", 0x05, read=1)
    s.transfer("", 0x02, 0, 0x10, 0xFE, 0xF0, 0x11, 0x22)       # two bytes to the page's end, the third wraps
    s.transfer("busy", 0x05, read=1)
    s.transfer("read while busy", 0x03, 0, 0x10, 0xFE, read=1)
    s.wait(0.001)
    s.transfer("ready", 0x05, read=1)
    s.transfer("page end", 0x03, 0, 0x10, 0xFE, read=2)
    s.transfer("page start", 0x03, 0, 0x10, 0, read=1)
    s.transfer("", 0x06)
    s.transfer("", 0x02, 0, 0x10, 0xFE, 0x3C)                   # programming again only clears bits
    s.wait(0.001)
    s.transfer("twice", 0x0B, 0, 0x10, 0xFE, 0, read=1)
    s.transfer("", 0x06)
    s.transfer("", 0x20, 0, 0x1F, 0xFF)                         # erases the 4 KB the address is in
    s.wait(0.01)
    s.transfer("erasing", 0x70, read=1)
    s.wait(0.1)
    s.transfer("erased", 0x03, 0, 0x10, 0xFE, read=1)
    s.transfer("", 0xB7)                                        # 4-byte addresses: the upper 16 MB
    s.transfer("", 0x06)
    s.transfer("", 0x02, 1, 0, 0, 0, 0xA5)
    s.wait(0.001)
    s.transfer("", 0xE9)
    s.transfer("upper by command", 0x13, 1, 0, 0, 0, read=1)
    s.transfer("lower", 0x03, 0, 0, 0, read=1)
    s.transfer("", 0x06)
    s.transfer("", 0xC5, 1)
    s.transfer("upper by bank", 0x03, 0, 0, 0, read=1)
    s.transfer("", 0x66)
    s.transfer("", 0x99)                                        # reset: bank 0 again
    s.transfer("after reset", 0x03, 0, 0, 1, read=1)
    s.transfer("", 0x06)
    s.transfer("", 0x01, 0x04)                                  # protect
    s.wait(0.01)
    s.transfer("", 0x06)
    s.transfer("", 0x12, 1, 0xFF, 0, 0, 0)                      # BP0: the topmost 64 KB
    s.transfer("protected", 0x13, 1, 0xFF, 0, 0, read=1)
    s.transfer("protection fault", 0x70, read=1)
    s.transfer("", 0x50)
    s.transfer("", 0x06)
    s.transfer("", 0x02, 0, 0x20, 0, 0)
    s.wait(0.001)
    s.transfer("beside it", 0x03, 0, 0x20, 0, read=1)
    # --- SST25VF040B: starts protected, programs a byte at a time or a stream of words
    at = {"device": "bus3.words"}
    s.transfer("", 0x06, **at)
    s.transfer("", 0x02, 0, 0, 0, 0x11, **at)
    s.transfer("starts protected", 0x03, 0, 0, 0, read=1, **at)
    s.transfer("", 0x06, **at)
    s.transfer("", 0x01, 0, **at)
    s.wait(0.01)
    s.transfer("", 0x06, **at)
    s.transfer("", 0x02, 0, 0, 0, 0x11, 0x22, **at)
    s.wait(0.001)
    s.transfer("one byte", 0x03, 0, 0, 0, read=2, **at)
    s.transfer("", 0x06, **at)
    s.transfer("", 0xAD, 0, 0, 0x10, 1, 2, **at)
    s.wait(0.001)
    s.transfer("", 0xAD, 3, 4, **at)
    s.wait(0.001)
    s.transfer("", 0x04, **at)
    s.transfer("words", 0x03, 0, 0, 0x10, read=5, **at)
    # --- CCS811, as Adafruit's driver: ID, reset, start the application, 1 s mode, wait for data
    s.air(0x20, read=1, name="hardware id")
    s.air(0xFF, 0x11, 0xE5, 0x72, 0x8A)
    s.air(0x00, read=1, name="boot status")
    s.air(0xF4)
    s.air(0x00, read=1, name="application status")
    s.air(0x01, 0x18)                                           # every second, nINT on data
    s.lines += ["sysbus.i2c1.air eCO2 1234", "sysbus.i2c1.air TVOC 56"]
    s.wait(0.5)
    s.air(0x00, read=1, name="no data yet")
    s.wait(0.7)
    s.label("interrupt", "sysbus.i2c1.air InterruptActive")
    s.air(0x00, read=1, name="data ready")
    s.air(0x02, read=8, name="result")
    s.air(0x00, read=1, name="data taken")
    s.label("interrupt gone", "sysbus.i2c1.air InterruptActive")
    s.air(0x01, 0x70)                                           # there is no drive mode 7
    s.air(0x00, read=1, name="error")
    s.air(0xE0, read=1, name="error id")
    s.air(0x00, read=1, name="error cleared")
    s.lines.append("sysbus.i2c1.air OnGPIO 0 true")             # nWAKE high
    s.air(0x20, read=1, name="asleep")
    return s.run(tmp_path_factory.mktemp("parts"))


def test_flash_names_itself(seen):
    assert seen["id"] == seen["id of the marking"] == [0x20, 0xBA, 0x19, 0x10, 0x44, 0x00]
    assert bytes(seen["sfdp"]) == b"SFDP"
    assert int.from_bytes(bytes(seen["sfdp density"]), "little") == 256 * 1024 * 1024 - 1


def test_flash_programs_pages_and_erases(seen):
    assert seen["image"] == [4, 5, 6, 7]
    assert seen["refused"] == [0xFF] and seen["enabled"] == [0x02]
    assert seen["busy"] == [0x03] and seen["read while busy"] == [0] and seen["ready"] == [0]
    assert seen["page end"] == [0xF0, 0x11] and seen["page start"] == [0x22]
    assert seen["twice"] == [0x30]
    assert seen["erasing"] == [0x00] and seen["erased"] == [0xFF]


def test_flash_reaches_its_upper_half(seen):
    assert seen["upper by command"] == seen["upper by bank"] == [0xA5]
    assert seen["lower"] == [0] and seen["after reset"] == [1]


def test_flash_block_protection(seen):
    assert seen["protected"] == [0xFF] and seen["protection fault"] == [0x92]
    assert seen["beside it"] == [0]


def test_sst25_programs_bytes_and_words(seen):
    assert seen["starts protected"] == [0xFF] and seen["one byte"] == [0x11, 0xFF]
    assert seen["words"] == [1, 2, 3, 4, 0xFF]


def test_ccs811_boots_measures_and_reports(seen):
    assert seen["hardware id"] == [0x81]
    assert seen["boot status"] == [0x10] and seen["application status"] == [0x90]
    assert seen["no data yet"] == [0x90] and seen["data ready"] == [0x98]
    assert seen["result"][:6] == [0x04, 0xD2, 0x00, 56, 0x98, 0x00]
    assert seen["data taken"] == [0x90]
    assert seen["interrupt"] == [1] and seen["interrupt gone"] == [0]


def test_ccs811_errors_and_sleep(seen):
    assert seen["error"] == [0x91] and seen["error id"] == [0x04] and seen["error cleared"] == [0x90]
    assert seen["asleep"] == [0xFF]
