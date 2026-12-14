"""The display controller models of the Renode build, driven byte by byte the way a firmware drives them.

Every check sends the commands a driver sends (or a wrong one, to see that the glass shows what the real module
shows), then reads the glass back through a ``Video.DisplayFrame`` exactly as the Lab does. Opt-in: needs a Renode
build with the embeddyn display models (``RENODE_BIN``); skipped without it.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

RENODE = os.environ.get("RENODE_BIN")
pytestmark = pytest.mark.skipif(not RENODE, reason="needs RENODE_BIN (a Renode build with the embeddyn display models)")

FRAME0 = 0xF0000000
SPI0 = 0x50100000

# name, class line (with parameters), bus ("spi" or "<i2c bus> <address>"), frame: grey (True), RGB (False), none (None)
MODELS = [
    ("o32", "Parts.SSD1306\n    width: 128\n    height: 32", "spi", True),
    ("o64", "Parts.SSD1306", "spi", True),
    ("sh", "Parts.SH1106", "spi", True),
    ("g27", "Parts.SSD1327", "spi", True),
    ("rgb", "Parts.SSD1351", "spi", False),
    ("st89", "Video.MipiTftPanel\n    width: 240\n    height: 240\n    ramHeight: 320\n    invertedGlass: true", "spi", False),
    ("st35", "Video.MipiTftPanel\n    width: 128\n    height: 128\n    ramWidth: 132\n    ramHeight: 162\n    columnOffset: 2\n"
             "    rowOffset: 3\n    mirrorX: true\n    mirrorY: true\n    bgrGlass: true", "spi", False),
    ("gc", "Video.MipiTftPanel\n    width: 240\n    height: 240\n    invertedGlass: true\n    bgrGlass: true\n    round: true", "spi", False),
    ("ili", "Video.ILI9341", "spi", False),
    ("ep213", "Parts.SSD168x\n    width: 122\n    height: 250", "spi", False),
    ("ep29b", "Parts.SSD168x\n    width: 128\n    height: 296\n    red: true\n    fullRefresh: 15", "spi", False),
    ("ep75", "Parts.UC81xx\n    width: 800\n    height: 480\n    family: 8179", "spi", False),
    ("chr", "Parts.AIP31068", "i2c1 0x3E", True),
    ("o96", "Parts.SSD1351\n    height: 96", "spi", False),
    ("pcd", "Parts.PCD8544", "spi", True),
    ("st20", "Parts.ST7920", "spi", True),
    ("ep42g", "Parts.SSD168x\n    width: 400\n    height: 300\n    sources: 400\n    gates: 300\n    firstSource: 0", "spi", False),
    ("bl", "Parts.PCA9633", "i2c2 0x60", None),
    ("chrgb", "Parts.AIP31068\n    backlight: bl", "i2c2 0x3E", False),
    ("o223", "Parts.SSD1305", "spi", True),
]
WIDTHS = {"o32": 128, "o64": 128, "sh": 128, "g27": 128, "rgb": 128, "st89": 240, "st35": 128, "gc": 240, "ili": 240,
          "ep213": 122, "ep29b": 128, "ep75": 800, "chr": 95, "o96": 128, "pcd": 84, "st20": 128, "ep42g": 400, "chrgb": 95, "o223": 128}


class Bench:
    """A Renode script being written: commands, and labelled reads whose results come back after the run."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.labels: list[str] = []
        self.width = {}

    def path(self, name: str) -> str:
        bus = dict((m[0], m[2]) for m in MODELS)[name]
        return f"sysbus.{bus.split()[0] if bus != 'spi' else 'spi_' + name}.{name}"

    def cmd(self, name: str, command: int, *data: int) -> None:
        p = self.path(name)
        self.lines += [f"{p} OnGPIO 0 false", f"{p} Transmit {command:#x}"]
        if data:
            self.lines.append(f"{p} OnGPIO 0 true")
            self.lines += [f"{p} Transmit {d:#x}" for d in data]

    def data(self, name: str, *data: int) -> None:
        p = self.path(name)
        self.lines.append(f"{p} OnGPIO 0 true")
        self.lines += [f"{p} Transmit {d:#x}" for d in data]

    def oled(self, name: str, *commands: int) -> None:
        """SSD1306-style SPI: commands and their parameters all with D/C low."""
        p = self.path(name)
        self.lines.append(f"{p} OnGPIO 0 false")
        self.lines += [f"{p} Transmit {c:#x}" for c in commands]

    def i2c(self, name: str, *data: int) -> None:
        self.lines.append(f"{self.path(name)} Write [{', '.join(f'{d:#x}' for d in data)}]")

    def run(self, seconds: float) -> None:
        self.lines.append(f'emulation RunFor "{seconds}"')

    def prop(self, label: str, name: str, prop: str) -> None:
        self.labels.append(label)
        self.lines += [f'echo "@@ {label}"', f"{self.path(name)} {prop}", 'echo "@@/"']

    def pixel(self, label: str, name: str, x: int, y: int) -> None:
        index = [m[0] for m in MODELS].index(name)
        base, grey = FRAME0 + 0x400000 * index, MODELS[index][3]
        self.lines.append(f"sysbus ReadDoubleWord {base + 0x10:#x}")       # refresh the frame
        self.labels.append(label)
        self.lines += [f'echo "@@ {label}"', f"sysbus ReadDoubleWord {base + 4:#x}"]   # the width, as a check
        self.lines.append(f"#PIXEL|{base:#x}|{x}|{y}|{1 if grey else 3}")
        self.lines.append('echo "@@/"')

    def execute(self, tmp: Path) -> dict[str, object]:
        repl = ['using "platforms/cpus/st/stm32f4.repl"', ""]
        for i, (name, cls, bus, _) in enumerate(MODELS):
            if bus == "spi":
                repl += [f"spi_{name}: SPI.STM32SPI @ sysbus {SPI0 + 0x400 * i:#x}", "    series: STM32Series.F4", ""]
            head, _, settings = cls.partition("\n")
            where = f"spi_{name}" if bus == "spi" else bus
            repl += [f"{name}: {head} @ {where}" + (f"\n{settings}" if settings else ""), ""]
            if MODELS[i][3] is not None:
                repl += [f"{name}Frame: Video.DisplayFrame @ sysbus {FRAME0 + 0x400000 * i:#x}", f"    source: {name}", ""]
        (tmp / "bench.repl").write_text("\n".join(repl))
        script = ["mach create", f"machine LoadPlatformDescription @{tmp}/bench.repl", "sysbus.cpu IsHalted true"]
        script += self._expand()
        script.append("quit")
        (tmp / "bench.resc").write_text("\n".join(script) + "\n")
        out = subprocess.run([RENODE, "--disable-gui", "--plain", "--console", "-e", f"include @{tmp}/bench.resc"],
                             capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL).stdout
        errors = [line for line in out.splitlines() if "There was an error" in line or "Error E" in line]
        assert not errors, "\n".join(errors[:5])
        values: dict[str, object] = {}
        label = None
        pending: dict[str, list[int]] = {}
        for line in out.splitlines():
            if "@@/" in line:
                label = None
                continue
            marker = re.search(r"@@ (.+)$", line)
            if marker:
                label = marker.group(1).strip()
                pending[label] = []
                continue
            line = re.sub(r"^\([^)]*\)\s*", "", line.strip())
            if label is not None and re.fullmatch(r"0x[0-9A-Fa-f]+|True|False|-?\d+", line):
                pending[label].append(int(line, 16) if line.startswith("0x") else (line == "True" if line in ("True", "False") else int(line)))
        for name, got in pending.items():
            values[name] = got
        return values

    def _expand(self) -> list[str]:
        # a pixel read becomes: width (already queued), then one ReadByte per channel at the address computed from
        # the frame width the model reports (fixed per model, so it is known here)
        widths = WIDTHS
        out = []
        for line in self.lines:
            if not line.startswith("#PIXEL|"):
                out.append(line)
                continue
            _, b, x, y, size = line.split("|")
            base, x, y, size = int(b, 16), int(x), int(y), int(size)
            name = next(n for n in widths if FRAME0 + 0x400000 * [mm[0] for mm in MODELS].index(n) == base)
            offset = (y * widths[name] + x) * size
            out += [f"sysbus ReadByte {base + 0x20 + offset + k:#x}" for k in range(size)]
        return out


@pytest.fixture(scope="module")
def glass(tmp_path_factory):
    b = Bench()
    # --- SSD1306 128x32 (0.91 inch): needs multiplex 0x1F and sequential COM pins 0x02, as the real glass
    b.oled("o32", 0xAE, 0xA8, 0x1F, 0xDA, 0x02, 0xA1, 0xC8, 0x20, 0x00, 0x21, 0, 127, 0x22, 0, 3, 0xAF)
    b.data("o32", 0x01)                                         # page 0, column 0: RAM row 0
    b.oled("o32", 0x21, 127, 127, 0x22, 3, 3)
    b.data("o32", 0x80)                                         # page 3, column 127: RAM row 31
    b.pixel("o32 ok (0,0)", "o32", 0, 0)
    b.pixel("o32 ok (127,31)", "o32", 127, 31)
    b.pixel("o32 ok (0,31)", "o32", 0, 31)
    b.oled("o32", 0xDA, 0x12)                                   # the 128x64 setting on a 32-row glass
    b.pixel("o32 alt (0,0)", "o32", 0, 0)
    # --- SSD1306 128x64: alternative COM pins (reset 0x12); sequential interleaves the rows
    b.oled("o64", 0xA1, 0xC8, 0x20, 0x00, 0x21, 0, 127, 0x22, 0, 7, 0xAF)
    b.data("o64", 0x02)                                         # RAM row 1
    b.pixel("o64 alt (0,1)", "o64", 0, 1)
    b.oled("o64", 0xDA, 0x02)
    b.pixel("o64 seq (0,1)", "o64", 0, 1)
    b.pixel("o64 seq (0,2)", "o64", 0, 2)
    # --- SH1106: page addressing, glass from RAM column 2
    b.oled("sh", 0xA1, 0xC8, 0x20, 0x00, 0xB0, 0x02, 0x10, 0xAF)  # 20 00 is no command on the SH1106
    b.data("sh", 0x01, 0x01)                                    # columns 2 and 3
    b.pixel("sh (0,0)", "sh", 0, 0)
    b.pixel("sh (1,0)", "sh", 1, 0)
    b.pixel("sh (2,0)", "sh", 2, 0)
    # --- SSD1327 with the modules' remap 0x51
    b.oled("g27", 0xA0, 0x51, 0xA8, 0x7F, 0x15, 0, 63, 0x75, 0, 127, 0xAF)
    b.data("g27", 0xFA)                                         # dots 0 and 1 of row 0: levels 15 and 10
    b.pixel("g27 (0,0)", "g27", 0, 0)
    b.pixel("g27 (1,0)", "g27", 1, 0)
    b.oled("g27", 0xA0, 0x00)                                   # reset remap: mirrored, interleaved
    b.pixel("g27 raw (0,0)", "g27", 0, 0)
    # --- SSD1351: remap 0x74 (65k, split, reverse, C-B-A)
    b.cmd("rgb", 0xFD, 0x12)
    b.cmd("rgb", 0xA0, 0x74)
    b.cmd("rgb", 0xA1, 0x00)
    b.cmd("rgb", 0xA2, 0x00)
    b.cmd("rgb", 0xAF)
    b.cmd("rgb", 0x15, 0, 127)
    b.cmd("rgb", 0x75, 0, 127)
    b.cmd("rgb", 0x5C, 0xF8, 0x00)                              # red at (0, 0)
    b.pixel("rgb (0,0)", "rgb", 0, 0)
    b.cmd("rgb", 0xA0, 0x70)                                    # A-B-C: red and blue change places
    b.pixel("rgb abc (0,0)", "rgb", 0, 0)
    # --- ST7789 240x240 IPS: inversion on gives the right colours; turned 180 degrees needs 80 rows offset
    b.cmd("st89", 0x11)
    b.cmd("st89", 0x3A, 0x55)
    b.cmd("st89", 0x21)
    b.cmd("st89", 0x36, 0x00)
    b.cmd("st89", 0x29)
    b.cmd("st89", 0x2A, 0, 0, 0, 0)
    b.cmd("st89", 0x2B, 0, 0, 0, 0)
    b.cmd("st89", 0x2C, 0xF8, 0x00)
    b.pixel("st89 (0,0)", "st89", 0, 0)
    b.cmd("st89", 0x36, 0xC0)
    b.cmd("st89", 0x2A, 0, 0, 0, 0)
    b.cmd("st89", 0x2B, 0, 80, 0, 80)
    b.cmd("st89", 0x2C, 0x07, 0xE0)                             # green at logical (0, 80)
    b.pixel("st89 180 (239,239)", "st89", 239, 239)
    b.cmd("st89", 0x20)
    b.pixel("st89 noinv (0,0)", "st89", 0, 0)
    b.cmd("st89", 0x28)
    b.pixel("st89 off (5,5)", "st89", 5, 5)
    # --- ST7735S 1.44 inch: MX|MY|BGR with offsets 2, 3
    b.cmd("st35", 0x11)
    b.cmd("st35", 0x3A, 0x05)
    b.cmd("st35", 0x36, 0xC8)
    b.cmd("st35", 0x29)
    b.cmd("st35", 0x2A, 0, 2, 0, 2)
    b.cmd("st35", 0x2B, 0, 3, 0, 3)
    b.cmd("st35", 0x2C, 0xF8, 0x00)
    b.pixel("st35 (0,0)", "st35", 0, 0)
    b.cmd("st35", 0x04)
    # --- GC9A01: round glass
    b.cmd("gc", 0x11)
    b.cmd("gc", 0x3A, 0x55)
    b.cmd("gc", 0x21)
    b.cmd("gc", 0x36, 0x08)
    b.cmd("gc", 0x29)
    b.cmd("gc", 0x2A, 0, 0, 0, 239)
    b.cmd("gc", 0x2B, 0, 0, 0, 0)
    b.cmd("gc", 0x2C, *([0xFF, 0xFF] * 240))                    # row 0 white
    b.pixel("gc (0,0)", "gc", 0, 0)
    b.pixel("gc (120,0)", "gc", 120, 0)
    # --- ILI9341 before any initialisation: TN glass, white
    b.pixel("ili blank", "ili", 10, 10)
    # --- SSD1680 2.13 inch (Waveshare V4 sequence)
    ep = "ep213"
    b.cmd(ep, 0x12)
    b.prop("ep213 busy after reset", ep, "BusyLevel")
    b.run(0.01)
    b.cmd(ep, 0x01, 0xF9, 0x00, 0x00)
    b.cmd(ep, 0x11, 0x03)
    b.cmd(ep, 0x44, 0x00, 0x0F)
    b.cmd(ep, 0x45, 0x00, 0x00, 0xF9, 0x00)
    b.cmd(ep, 0x21, 0x00, 0x80)
    b.cmd(ep, 0x46, 0xF7)                                       # BW RAM all white
    b.run(0.05)
    b.cmd(ep, 0x4E, 0x00)
    b.cmd(ep, 0x4F, 0x00, 0x00)
    b.cmd(ep, 0x24, 0x7F)                                       # dot (0, 0) black
    b.cmd(ep, 0x22, 0xF7)
    b.cmd(ep, 0x20)
    b.prop("ep213 busy during update", ep, "BusyLevel")
    b.pixel("ep213 before (0,0)", ep, 0, 0)
    b.run(2.2)
    b.prop("ep213 busy after update", ep, "BusyLevel")
    b.pixel("ep213 after (0,0)", ep, 0, 0)
    b.pixel("ep213 after (1,0)", ep, 1, 0)
    b.cmd(ep, 0x21, 0x08, 0x80)                                 # BW RAM inverse
    b.cmd(ep, 0x22, 0xFF)
    b.cmd(ep, 0x20)
    b.run(0.4)
    b.pixel("ep213 inverse partial (1,0)", ep, 1, 0)
    b.cmd(ep, 0x10, 0x01)                                       # deep sleep: commands ignored
    b.cmd(ep, 0x21, 0x00, 0x80)
    b.cmd(ep, 0x20)
    b.run(2.2)
    b.pixel("ep213 asleep (1,0)", ep, 1, 0)
    # --- SSD1680 2.9 inch black-white-red
    ep = "ep29b"
    b.cmd(ep, 0x46, 0xF7)
    b.cmd(ep, 0x47, 0x00)
    b.cmd(ep, 0x21, 0x00, 0x80)
    b.cmd(ep, 0x4E, 0x00)
    b.cmd(ep, 0x4F, 0x00, 0x00)
    b.cmd(ep, 0x26, 0x80)                                       # dot (0, 0) red
    b.cmd(ep, 0x22, 0xF7)
    b.cmd(ep, 0x20)
    b.run(16)
    b.pixel("ep29b (0,0)", ep, 0, 0)
    b.pixel("ep29b (1,0)", ep, 1, 0)
    # --- UC8179 7.5 inch: refresh needs power on; DDX 00 = a 1 bit is black
    ep = "ep75"
    b.cmd(ep, 0x00, 0x1F)
    b.cmd(ep, 0x61, 0x03, 0x20, 0x01, 0xE0)
    b.cmd(ep, 0x50, 0x10, 0x07)
    b.cmd(ep, 0x13, 0x80)
    b.cmd(ep, 0x12)                                             # no power: nothing
    b.run(4.5)
    b.pixel("ep75 unpowered (0,0)", ep, 0, 0)
    b.cmd(ep, 0x04)
    b.prop("ep75 busy_n during power on", ep, "BusyLevel")
    b.run(0.2)
    b.cmd(ep, 0x12)
    b.run(4.5)
    b.pixel("ep75 (0,0)", ep, 0, 0)
    b.pixel("ep75 (1,0)", ep, 1, 0)
    b.cmd(ep, 0x00, 0x1B)                                       # SHL = 0: sources shift left, mirrored
    b.cmd(ep, 0x12)
    b.run(4.5)
    b.pixel("ep75 shl0 (799,0)", ep, 799, 0)
    # --- AiP31068 LCD1602 over I2C
    b.i2c("chr", 0x80, 0x38, 0x80, 0x0C, 0x80, 0x01, 0x40, ord("H"))
    b.pixel("chr H top-left dot", "chr", 0, 0)
    b.pixel("chr H top second dot", "chr", 1, 0)
    # --- SSD1351 128x96 (1.27 inch) with the Waveshare/Adafruit set-up: rows 0 to 95 of the RAM on the glass
    b.cmd("o96", 0xFD, 0x12)
    b.cmd("o96", 0xA0, 0x74)
    b.cmd("o96", 0xCA, 0x7F)
    b.cmd("o96", 0xA1, 0x00)
    b.cmd("o96", 0xA2, 0x00)
    b.cmd("o96", 0xAF)
    b.cmd("o96", 0x15, 0, 127)
    b.cmd("o96", 0x75, 95, 95)
    b.cmd("o96", 0x5C, 0x07, 0xE0)                              # green at (0, 95)
    b.pixel("o96 (0,95)", "o96", 0, 95)
    b.cmd("o96", 0x75, 0, 0)
    b.cmd("o96", 0x5C, 0xF8, 0x00)                              # red at (0, 0)
    b.pixel("o96 (0,0)", "o96", 0, 0)
    # --- PCD8544 (Nokia 5110): powered down and blank after reset
    b.cmd("pcd", 0x21)
    b.cmd("pcd", 0xBF)                                          # Vop
    b.cmd("pcd", 0x14)                                          # bias
    b.cmd("pcd", 0x20)
    b.pixel("pcd blank (0,0)", "pcd", 0, 0)
    b.cmd("pcd", 0x0C)                                          # normal
    b.cmd("pcd", 0x80 | 83)
    b.cmd("pcd", 0x40 | 5)
    b.data("pcd", 0x80)                                         # bank 5, column 83, bit 7: dot (83, 47)
    b.data("pcd", 0x01)                                         # wraps to bank 0, column 0: dot (0, 0)
    b.pixel("pcd (83,47)", "pcd", 83, 47)
    b.pixel("pcd (0,0)", "pcd", 0, 0)
    b.pixel("pcd (0,1)", "pcd", 0, 1)
    b.cmd("pcd", 0x0D)                                          # inverse
    b.pixel("pcd inverse (0,1)", "pcd", 0, 1)
    b.cmd("pcd", 0x24)                                          # power down
    b.pixel("pcd off (0,1)", "pcd", 0, 1)
    # --- ST7920 serial: sync byte, then each value as two nibbles in bits 7-4
    def st(rs, *values):
        b.lines.append(f"{b.path('st20')} Transmit {0xFA if rs else 0xF8:#x}")
        for v in values:
            b.lines += [f"{b.path('st20')} Transmit {v & 0xF0:#x}", f"{b.path('st20')} Transmit {(v << 4) & 0xF0:#x}"]
    st(False, 0x30, 0x0C, 0x01)                                 # basic set, display on, clear
    st(True, ord("H"))                                          # text "H" at line 1, cell 0
    st(False, 0x34, 0x36)                                       # extended set, graphics on
    st(False, 0x80 | 0, 0x80 | 8)                               # GDRAM row 0, word 8: the lower half of the glass
    st(True, 0x80, 0x01)                                        # dots (0, 32) and (15, 32)
    st(False, 0x80 | 31, 0x80 | 7)
    st(True, 0x00, 0x01)                                        # dot (127, 31)
    b.pixel("st20 (0,32)", "st20", 0, 32)
    b.pixel("st20 (15,32)", "st20", 15, 32)
    b.pixel("st20 (127,31)", "st20", 127, 31)
    b.pixel("st20 (0,0)", "st20", 0, 0)
    b.pixel("st20 text H (1,1)", "st20", 1, 1)
    # --- SSD1683 4.2 inch with a 4-grey waveform from the host (0x32)
    ep = "ep42g"
    b.cmd(ep, 0x12)
    b.run(0.01)
    b.cmd(ep, 0x32, *([0x00] * 153))
    b.cmd(ep, 0x4E, 0x00)
    b.cmd(ep, 0x4F, 0x00, 0x00)
    b.cmd(ep, 0x24, 0b11000000)                                 # BW RAM: dots 0, 1 set
    b.cmd(ep, 0x4E, 0x00)
    b.cmd(ep, 0x4F, 0x00, 0x00)
    b.cmd(ep, 0x26, 0b10100000)                                 # second RAM: dots 0, 2 set
    b.cmd(ep, 0x22, 0xC7)
    b.cmd(ep, 0x20)
    b.run(3)
    for i in range(4):
        b.pixel(f"ep42g ({i},0)", ep, i, 0)
    # --- LCD1602 RGB: the PCA9633 backlight colours the glass
    b.i2c("chrgb", 0x80, 0x38, 0x80, 0x0C, 0x80, 0x01, 0x40, ord("H"))
    b.i2c("bl", 0x00, 0x00)                                     # MODE1: wake up
    b.i2c("bl", 0x08, 0xFF)                                     # LEDOUT: all PWM + group
    b.i2c("bl", 0x01, 0x20)                                     # MODE2: blinking group (as the Waveshare driver sets)
    b.i2c("bl", 0xA2, 0x00, 0x80, 0xFF)                         # PWM0-2 auto-increment: blue 0, green 128, red 255
    b.pixel("chrgb background", "chrgb", 2, 2)
    b.pixel("chrgb dot", "chrgb", 0, 0)
    # --- SSD1305 2.23 inch 128x32, the way Waveshare's driver sets it up: multiplex 32, pages 0 to 3, from column 4
    b.oled("o223", 0xAE, 0x04, 0x10, 0x40, 0x81, 0x80, 0xA1, 0xA6, 0xA8, 0x1F, 0xC8, 0xD3, 0x00, 0xD5, 0xF0, 0xD8, 0x05, 0xD9, 0xC2,
           0xDA, 0x12, 0xDB, 0x08, 0xAF, 0xB0)
    b.data("o223", 0x01)                                        # page 0, column 4: dot (0, 0)
    b.oled("o223", 0xB3, 0x03, 0x18)
    b.data("o223", 0x80)                                        # page 3, column 131: dot (127, 31)
    b.pixel("o223 (0,0)", "o223", 0, 0)
    b.pixel("o223 (127,31)", "o223", 127, 31)
    b.pixel("o223 (0,31)", "o223", 0, 31)
    # ... and the way Adafruit's does: multiplex 64, pages 4 to 7; the brightness and look-up table take parameters
    b.oled("o223", 0xAE, 0x81, 0x32, 0x82, 0xAF, 0xA8, 0x3F, 0xAD, 0x8E, 0xD3, 0x40, 0x91, 0x3F, 0x3F, 0x3F, 0x3F)
    b.pixel("o223 still off (0,0)", "o223", 0, 0)               # the AF above was a brightness
    b.oled("o223", 0xAF, 0xB4, 0x04, 0x10)
    b.data("o223", 0x02)                                        # page 4: row 1
    b.pixel("o223 adafruit (0,1)", "o223", 0, 1)
    b.pixel("o223 adafruit (0,0)", "o223", 0, 0)
    return b.execute(tmp_path_factory.mktemp("displays"))


def test_ssd1351_96_rows_show_ram_rows_0_to_95(glass):
    assert colour(glass, "o96 (0,0)") == (255, 0, 0) and colour(glass, "o96 (0,95)") == (0, 255, 0)


def test_pcd8544_banks_modes_and_power(glass):
    assert not lit(glass, "pcd blank (0,0)")
    assert lit(glass, "pcd (83,47)") and lit(glass, "pcd (0,0)") and not lit(glass, "pcd (0,1)")
    assert lit(glass, "pcd inverse (0,1)") and not lit(glass, "pcd off (0,1)")


def test_st7920_serial_graphics_halves_and_text(glass):
    assert lit(glass, "st20 (0,32)") and lit(glass, "st20 (15,32)") and lit(glass, "st20 (127,31)")
    assert not lit(glass, "st20 (0,0)")
    assert lit(glass, "st20 text H (1,1)")


def test_ssd1683_four_grey_levels_with_a_host_waveform(glass):
    assert [colour(glass, f"ep42g ({i},0)") for i in range(4)] == [(0xF2, 0xF1, 0xEC), (0xA9, 0xA8, 0xA3), (0x5C, 0x5C, 0x5A), (0x16, 0x16, 0x16)]


def test_lcd1602_rgb_backlight_colours_the_glass(glass):
    # PWM 0xFF is a duty of 255/256; an unlit channel leaves the glass at its own dark grey (0x28)
    assert colour(glass, "chrgb background") == (254, 128, 0x28)
    assert colour(glass, "chrgb dot") == (0x18, 0x18, 0x18)


def test_ssd1305_shows_the_same_dots_for_both_common_drivers(glass):
    assert lit(glass, "o223 (0,0)") and lit(glass, "o223 (127,31)") and not lit(glass, "o223 (0,31)")
    assert not lit(glass, "o223 still off (0,0)")
    assert lit(glass, "o223 adafruit (0,1)") and not lit(glass, "o223 adafruit (0,0)")


def colour(values, label):
    got = values[label]
    return tuple(got[1:4])


def lit(values, label):
    return values[label][1] > 0


def test_ssd1306_32_rows_need_their_own_com_setting(glass):
    assert lit(glass, "o32 ok (0,0)") and lit(glass, "o32 ok (127,31)") and not lit(glass, "o32 ok (0,31)")
    assert not lit(glass, "o32 alt (0,0)")


def test_ssd1306_64_rows_interleave_with_sequential_com(glass):
    assert lit(glass, "o64 alt (0,1)")
    assert not lit(glass, "o64 seq (0,1)") and lit(glass, "o64 seq (0,2)")


def test_sh1106_shows_ram_from_column_2_in_page_mode(glass):
    assert lit(glass, "sh (0,0)") and lit(glass, "sh (1,0)") and not lit(glass, "sh (2,0)")


def test_ssd1327_levels_and_remap(glass):
    assert glass["g27 (0,0)"][1] == 255 and glass["g27 (1,0)"][1] == 170
    assert glass["g27 raw (0,0)"][1] == 0


def test_ssd1351_colour_order(glass):
    assert colour(glass, "rgb (0,0)") == (255, 0, 0)
    assert colour(glass, "rgb abc (0,0)") == (0, 0, 255)


def test_mipi_tft_ips_rotation_offsets_and_blank(glass):
    assert colour(glass, "st89 (0,0)") == (255, 0, 0)
    assert colour(glass, "st89 180 (239,239)") == (0, 255, 0)
    assert colour(glass, "st89 noinv (0,0)") == (0, 255, 255)
    assert colour(glass, "st89 off (5,5)") == (0, 0, 0)
    assert colour(glass, "st35 (0,0)") == (255, 0, 0)
    assert colour(glass, "gc (0,0)") == (0, 0, 0) and colour(glass, "gc (120,0)") == (255, 255, 255)
    assert colour(glass, "ili blank") == (255, 255, 255)


def test_ssd1680_updates_after_the_refresh_time_with_busy(glass):
    white, black = (0xF2, 0xF1, 0xEC), (0x16, 0x16, 0x16)
    assert glass["ep213 busy after reset"] == [True]
    assert glass["ep213 busy during update"] == [True] and glass["ep213 busy after update"] == [False]
    assert colour(glass, "ep213 before (0,0)") == white
    assert colour(glass, "ep213 after (0,0)") == black and colour(glass, "ep213 after (1,0)") == white
    assert colour(glass, "ep213 inverse partial (1,0)") == black
    assert colour(glass, "ep213 asleep (1,0)") == black
    assert colour(glass, "ep29b (0,0)") == (0xC8, 0x1E, 0x1E) and colour(glass, "ep29b (1,0)") == white


def test_uc8179_needs_power_and_follows_the_panel_setting(glass):
    white, black = (0xF2, 0xF1, 0xEC), (0x16, 0x16, 0x16)
    assert colour(glass, "ep75 unpowered (0,0)") == white
    assert glass["ep75 busy_n during power on"] == [False]
    assert colour(glass, "ep75 (0,0)") == black and colour(glass, "ep75 (1,0)") == white
    assert colour(glass, "ep75 shl0 (799,0)") == black


def test_aip31068_character_lcd_over_i2c(glass):
    # "H" in the A00 ROM: column 0 is 0x7F (all seven rows), the top row is dot, gap, gap, gap, dot
    assert glass["chr H top-left dot"][1] == 255 and glass["chr H top second dot"][1] == 0
