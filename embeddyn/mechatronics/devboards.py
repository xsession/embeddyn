"""The bench's development boards as one-piece parts: each board is its Renode machine (the board file in the
Renode tree), a firmware slot with a demo program, and the board's own LEDs, buttons and console UART as signals.

The Lab lists them under "Dev boards". Dropping one adds the board and, wired to it, an LED instrument per LED, a
push button per user button and a serial monitor on the console UART, so the board works as it comes out of the
box: the demo blinks an LED, counts on the console, and the button lights the other LED.

``python -m embeddyn.mechatronics.devboards scripts`` writes the Renode scripts (examples/mechatronics/renode/
devboards/<id>.resc); ``check [board ...]`` boots each board's demo headless in Renode and reports what its console
printed.
"""
from __future__ import annotations

import copy
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "mechatronics"
SCRIPTS = EXAMPLES / "renode" / "devboards"
FIRMWARE = EXAMPLES / "firmware" / "devboards" / "bin"


@dataclass(frozen=True)
class Led:
    name: str
    gpio: str            # the GPIO block the LED hangs on (Renode peripheral name)
    pin: int
    active_low: bool = False
    color: str = "#ff3b30"
    label: str = ""


@dataclass(frozen=True)
class Button:
    name: str
    gpio: str
    pin: int
    active_low: bool = False
    label: str = ""


@dataclass(frozen=True)
class FpgaSlot:
    """An FPGA beside the MCU: a design (embeddyn.mechatronics.fpga) on one of the MCU's SPI controllers."""
    design: str                   # the design description, relative to examples/mechatronics
    controller: str               # the SPI controller in the board file
    wires: tuple[tuple[str, str], ...] = ()    # FPGA output pin -> GPIO input of the machine, e.g. ("irq", "gpio@25")

    @property
    def path(self) -> Path:
        return EXAMPLES / self.design


@dataclass(frozen=True)
class Display:
    name: str
    source: str           # the display model in the board file (Renode peripheral name)
    label: str = ""
    tint: int = 0xFFFFFF  # colour of a lit pixel of a grey or monochrome panel
    rotate: int = 0       # how the Lab card turns the picture (degrees)


@dataclass(frozen=True)
class Feed:
    """A physical value the Lab sets live: a sensor model's property (a Miscellaneous.PropertyFeed slot)."""
    name: str
    target: str           # peripheral path and property, e.g. "sysbus.i2c1.hts221.Temperature"
    unit: str
    initial: float
    minimum: float
    maximum: float
    label: str = ""


DISPLAY_BASE = 0xF0000000  # where the boards' Video.DisplayFrame peripherals go (unused on these chips)
FEED_BASE = 0xF0800000     # the boards' Miscellaneous.PropertyFeed


@dataclass(frozen=True)
class DevBoard:
    id: str
    name: str
    mcu: str
    platform: str                 # board file in the Renode tree, without .repl
    machine: str
    console: str                  # console UART (Renode peripheral name)
    leds: tuple[Led, ...] = ()
    buttons: tuple[Button, ...] = ()
    displays: tuple[Display, ...] = ()
    shields: tuple[str, ...] = ()     # board files loaded on top (shields, add-on boards), without .repl
    feeds: tuple[Feed, ...] = ()
    fpga: FpgaSlot | None = None
    demo: bool = True             # examples/mechatronics/firmware/devboards/bin/<id>.elf exists
    load: str = "sysbus LoadELF $bin"
    before: tuple[str, ...] = ()  # monitor lines before the program is loaded (boot ROMs)
    firmware_kinds: str = "ELF"
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def part_id(self) -> str:
        return f"devboard_{self.id}"

    @property
    def script(self) -> Path:
        return SCRIPTS / f"{self.id}.resc"

    @property
    def extras(self) -> Path | None:
        """The generated .repl with the board's display frames and sensor feed (None when it needs none)."""
        return SCRIPTS / f"{self.id}.repl" if self.displays or self.feeds or self.fpga else None

    @property
    def firmware(self) -> Path | None:
        if not self.demo:
            return None
        image = FIRMWARE / f"{self.id}.bin"                # a flash image (ESP32), where the board loads one
        return image if "LoadImage" in self.load else FIRMWARE / f"{self.id}.elf"


GREEN, RED, BLUE, ORANGE, YELLOW = "#34c759", "#ff3b30", "#0a84ff", "#ff9f0a", "#ffd60a"
FPGA_BASE = 0xF0900000     # an FPGA's pin window (SPI.FpgaSpiBridge): output lane k at +4 k, input lane k at +0x100 + 4 k
fpga_design_for_new_boards: Path | None = None    # a design sent from the HDL workspace: new FPGA boards take it


BOARDS: tuple[DevBoard, ...] = (
    DevBoard("nucleo_l476rg", "NUCLEO-L476RG", "STM32L476RG", "st/nucleo_l476rg", "nucleo", "usart2",
             (Led("ld2", "gpioPortA", 5, color=GREEN, label="LD2 (PA5)"),),
             (Button("b1", "gpioPortC", 13, active_low=True, label="B1 user (PC13)"),),
             notes="ST-LINK virtual COM port on USART2."),
    DevBoard("nucleo_l476rg_iks01a2", "NUCLEO-L476RG + X-NUCLEO-IKS01A2", "STM32L476RG", "st/nucleo_l476rg",
             "nucleo_iks", "usart2",
             (Led("ld2", "gpioPortA", 5, color=GREEN, label="LD2 (PA5)"),),
             (Button("b1", "gpioPortC", 13, active_low=True, label="B1 user (PC13)"),),
             shields=("st/x_nucleo_iks01a2",),
             feeds=(Feed("temperature", "sysbus.i2c1.hts221.Temperature", "degC", 22.0, -10.0, 60.0, "temperature"),
                    Feed("humidity", "sysbus.i2c1.hts221.Humidity", "%", 45.0, 0.0, 100.0, "humidity"),
                    Feed("pressure", "sysbus.i2c1.lps22hb.Pressure", "hPa", 1013.0, 900.0, 1100.0, "pressure"),
                    Feed("acc_x", "sysbus.i2c1.lsm6dsl.AccelX", "g", 0.0, -2.0, 2.0, "tilt X (g)"),
                    Feed("acc_y", "sysbus.i2c1.lsm6dsl.AccelY", "g", 0.0, -2.0, 2.0, "tilt Y (g)"),
                    Feed("acc_z", "sysbus.i2c1.lsm6dsl.AccelZ", "g", 1.0, -2.0, 2.0, "acceleration Z (g)"),
                    Feed("gyro_z", "sysbus.i2c1.lsm6dsl.GyroZ", "dps", 0.0, -245.0, 245.0, "rotation Z (dps)"),
                    Feed("field_x", "sysbus.i2c1.lsm303agrMag.FieldX", "gauss", 0.2, -2.0, 2.0, "magnetic field X")),
             notes="The shield's LSM6DSL, LSM303AGR, HTS221 and LPS22HB on I2C1; the demo prints them every blink."),
    DevBoard("stm32l496g_disco", "32L496GDISCOVERY", "STM32L496AG", "st/stm32l496g_disco", "disco_l496", "usart2",
             (Led("ld2", "gpioPortB", 13, active_low=True, color=GREEN, label="LD2 green (PB13)"),),
             (Button("sel", "gpioPortC", 13, label="joystick SEL (PC13)"),
              Button("up", "gpioPortI", 8, label="joystick UP (PI8)"),
              Button("down", "gpioPortI", 10, label="joystick DOWN (PI10)")),
             (Display("lcd", "lcd", "TFT 240x240 (ST7789H2)"),),
             notes="The demo writes the blink count on the TFT (FMC). LD1 is on the MFX expander; camera and audio "
                   "are not modelled yet."),
    DevBoard("stm32l0538_disco", "32L0538DISCOVERY", "STM32L053C8", "st/stm32l0538_disco", "disco_l053", "usart1",
             (Led("ld4", "gpioPortA", 5, color=GREEN, label="LD4 green (PA5)"),
              Led("ld3", "gpioPortB", 4, color=RED, label="LD3 red (PB4)")),
             (Button("b1", "gpioPortA", 0, label="B1 user (PA0)"),),
             (Display("epaper", "epaper", "e-paper 172x72 (GDE021A1)", tint=0xE8E4D8),),
             notes="No virtual COM port on this board: the demo prints on USART1 (PA9/PA10) and draws the count on the "
                   "e-paper."),
    DevBoard("arduino_uno_q", "Arduino UNO Q (STM32U585)", "STM32U585AI", "arduino/arduino_uno_q", "unoq", "usart1",
             (Led("led3_red", "gpioPortH", 10, active_low=True, color=RED, label="LED3 red, LED_BUILTIN (PH10)"),
              Led("led3_green", "gpioPortH", 11, active_low=True, color=GREEN, label="LED3 green (PH11)")),
             displays=(Display("matrix", "matrix", "LED matrix 13x8", tint=0xFF5A3C),),
             notes="The demo shows the blink count on the LED matrix. The STM32U585 half; the Linux (QRB2210) half is not emulated. Serial1 (D0/D1) is the console."),
    DevBoard("nrf52840_supermini", "nRF52840 SuperMini", "nRF52840", "nordic/nrf52840_supermini", "supermini", "uart0",
             (Led("led", "gpio0", 15, color=BLUE, label="blue LED (P0.15)"),),
             notes="No USB-UART on the board: the demo prints on UART0 (TX on P0.06)."),
    DevBoard("raspberry_pi_pico", "Raspberry Pi Pico", "RP2040", "raspberrypi/raspberry_pi_pico", "pico", "uart0",
             (Led("led", "io_bank0", 25, color=GREEN, label="LED (GPIO25)"),),
             before=("sysbus LoadELF @tools/rp2040/bootrom/rp2040_bootrom.elf",),
             firmware_kinds="ELF (a normal Pico SDK flash build)",
             notes="Boots through the behavioural boot ROM like the chip; console on UART0 (GPIO0/1)."),
    DevBoard("samd10_xplained_mini", "SAMD10 Xplained Mini", "ATSAMD10D14AM", "microchip/samd10_xplained_mini",
             "samd10", "sercom2",
             (Led("led0", "port", 9, color=ORANGE, label="LED0 (PA09)"),),
             (Button("sw0", "port", 25, active_low=True, label="SW0 (PA25)"),),
             notes="mEDBG virtual COM port on SERCOM2."),
    DevBoard("lp_mspm0g3507", "LP-MSPM0G3507 LaunchPad", "MSPM0G3507", "ti/lp_mspm0g3507", "mspm0", "uart0",
             (Led("led1", "iomux", 0, color=RED, label="LED1 (PA0)"),
              Led("led2_green", "iomux", 59, color=GREEN, label="LED2 green (PB27)"),
              Led("led2_red", "iomux", 58, color=RED, label="LED2 red (PB26)"),
              Led("led2_blue", "iomux", 54, color=BLUE, label="LED2 blue (PB22)")),
             (Button("s2", "iomux", 53, active_low=True, label="S2 (PB21)"),
              Button("s1", "iomux", 18, label="S1 (PA18)")),
             notes="XDS110 back-channel UART on UART0 (PA10/PA11)."),
    DevBoard("lp_mspm0c1104", "LP-MSPM0C1104 LaunchPad", "MSPM0C1104", "ti/lp_mspm0c1104", "mspm0c1104", "uart0",
             (Led("led1", "iomux", 22, color=RED, label="LED1 (PA22)"),),
             (Button("s1", "iomux", 16, active_low=True, label="S1 (PA16)"),),
             notes="XDS110 back-channel UART on UART0 (PA17/PA18). GPIOA is the only port; "
                   "the C1103 is the same part with 8 KB flash."),
    DevBoard("ek_lm3s2965", "EK-LM3S2965", "LM3S2965", "ti/ek-lm3s2965", "lm3s2965", "uart0",
             (Led("status", "gpioPortG", 2, color=GREEN, label="status LED (PG2)"),),
             (Button("select", "gpioPortG", 4, active_low=True, label="select (PG4)"),),
             (Display("oled", "oled", "OLED 128x96 (SSD1329)", tint=0xFFD24A),),
             notes="The OLED shows what StellarisWare's RIT driver (or your firmware) draws."),
    DevBoard("lpcxpresso812", "LPCXpresso LPC812", "LPC812M101", "nxp/lpcxpresso812max", "lpc812", "usart0",
             (Led("red", "gpio", 7, active_low=True, color=RED, label="LED red (PIO0_7)"),
              Led("green", "gpio", 17, active_low=True, color=GREEN, label="LED green (PIO0_17)"),
              Led("blue", "gpio", 16, active_low=True, color=BLUE, label="LED blue (PIO0_16)")),
             (Button("sw1", "gpio", 5, active_low=True, label="SW1 (PIO0_5)"),),
             notes="Uses the LPCXpresso812-MAX board file (same LEDs, button and console)."),
    DevBoard("frdm_kl05z", "FRDM-KL05Z", "MKL05Z32", "nxp/frdm_kl05z", "kl05z", "uart0",
             (Led("red", "portb", 8, active_low=True, color=RED, label="LED red (PTB8)"),
              Led("green", "portb", 9, active_low=True, color=GREEN, label="LED green (PTB9)"),
              Led("blue", "portb", 10, active_low=True, color=BLUE, label="LED blue (PTB10)")),
             notes="OpenSDA virtual COM port on UART0. The MMA8451Q accelerometer is on I2C0."),
    DevBoard("sk_s7g2", "Renesas SK-S7G2", "R7FS7G27H (Synergy S7G2)", "renesas/renesas-sk_s7g2", "sk_s7g2", "sci3",
             (Led("led1", "port6", 0, active_low=True, color=GREEN, label="LED1 (P600)"),
              Led("led2", "port6", 1, active_low=True, color=RED, label="LED2 (P601)"),
              Led("led3", "port6", 2, active_low=True, color=YELLOW, label="LED3 (P602)")),
             (Button("s4", "port0", 6, active_low=True, label="S4 (P006)"),
              Button("s5", "port0", 5, active_low=True, label="S5 (P005)")),
             (Display("lcd", "lcd", "TFT 240x320 (ILI9341V)"),),
             notes="The console is SCI3, the kit's RS-232 header (no USB serial on the kit). The LEDs' active level "
                   "is assumed low. The demo writes the blink count on the TFT."),
    DevBoard("yrpbrl78g13", "Renesas YRPBRL78G13", "R5F100LEA (RL78/G13)", "renesas/renesas-yrpbrl78g13", "yrpb",
             "sau1",
             (Led("led", "ports", 63, active_low=True, color=GREEN, label="LED D2 (P77, assumed active low)"),),
             notes="RL78 core (RL78-S2). The console is UART2 (SAU1: TxD2 P13, RxD2 P14), the board's USB virtual "
                   "UART. No user switch. Build firmware with GNU rl78-elf-gcc -mcpu=g13."),
    DevBoard("ch32v003_board", "CH32V003F4P6 board", "CH32V003F4P6", "wch/ch32v003f4p6_board", "ch32v003", "usart1",
             (Led("led", "gpioPortD", 0, color=GREEN, label="LED (PD0, assumed)"),),
             notes="RISC-V (QingKe V2A, RV32EC). The LED pin is an assumption (PD0, as on WCH's evaluation board): "
                   "rebind it for your board. The demo also counts SysTick interrupts (uptime in ms)."),
    DevBoard("launchxl_f28069m", "LAUNCHXL-F28069M", "TMS320F28069M", "ti/launchxl_f28069m", "f28069", "scia",
             (Led("ld2", "gpio", 34, active_low=True, color=RED, label="LD2 (GPIO34)"),
              Led("ld3", "gpio", 39, active_low=True, color=BLUE, label="LD3 (GPIO39)")),
             load="cpu LoadTIProgram $bin false\ncpu Reset",      # word-addressed sections; the boot ROM enters
             firmware_kinds="ELF from cl2000 (--abi=eabi)",
             notes="The demo is built with TI cl2000 and starts from flash through the boot ROM. No user button "
                   "(S1 is reset)."),
    DevBoard("launchxl_f28069m_fpga", "F28069M + Spartan-6 (SPI)", "TMS320F28069M + XC6SLX9",
             "ti/launchxl_f28069m", "f28069", "scia",
             (Led("ld2", "gpio", 34, active_low=True, color=RED, label="LD2 (GPIO34)"),
              Led("ld3", "gpio", 39, active_low=True, color=BLUE, label="LD3 (GPIO39): FPGA irq")),
             fpga=FpgaSlot("fpga/spi_bridge/design.json", "spia", (("irq", "gpio@25"),)),
             load="cpu LoadTIProgram $bin false\ncpu Reset",
             firmware_kinds="ELF from cl2000 (--abi=eabi)",
             notes="A LAUNCHXL-F28069M with an FPGA on SPI-A (GPIO16-19). The FPGA design runs as a compiled model; "
                   "its other pins show as LEDs and switches, and an output named irq goes to GPIO25. The design "
                   "that comes with it (examples/mechatronics/fpga/spi_bridge) is an SPI register bank with eight "
                   "LEDs, four buttons and an interrupt line; the firmware checks its ID and walks a light over the "
                   "LEDs. Send your own design from the HDL workspace. Building the model needs Verilator, Yosys "
                   "and a C++ compiler."),
    DevBoard("ttgo_t_beam", "LilyGO T-Beam V1.1 (ESP32)", "ESP32-D0WDQ6", "lilygo/ttgo_t_beam_v1_1", "tbeam", "uart0",
             (Led("led", "gpio", 4, active_low=True, color=BLUE, label="LED (GPIO4)"),),
             (Button("io38", "gpio", 38, active_low=True, label="IO38 user button"),),
             (Display("oled", "oled", "OLED 128x64 (SSD1306)", tint=0x9AD8FF),),
             load="spi1.flash LoadImage $bin 0",
             before=("sysbus LoadELF @tools/esp32/bootrom/esp32_bootrom.elf",),
             firmware_kinds="merged 4 MB flash image (bootloader at 0x1000, partitions 0x8000, app 0x10000)",
             notes="Classic ESP32; also stands in for the NodeMCU-32S until its board file exists. The demo is an "
                   "Arduino sketch (esp32/build.sh) that also shows the count on the OLED. Wi-Fi and Bluetooth are "
                   "not emulated."),
    # AVR Arduino boards (the Renode fork's AVR core): what Wokwi projects mostly use. No demo firmware: choose
    # an arduino-cli / PlatformIO build (.elf; an imported Wokwi project's .hex is converted, see gui/wokwi.py).
    DevBoard("arduino_uno", "Arduino Uno R3", "ATmega328P", "arduino/arduino_uno", "uno", "usart0",
             (Led("l", "portb", 5, color=ORANGE, label="L (D13)"),), demo=False,
             firmware_kinds="ELF (arduino-cli compile --output-dir: the sketch .elf)",
             notes="16 MHz, cycle-exact AVR core; Serial on USART0 (D0/D1). Pins: D0-D7 PD0-7, D8-D13 PB0-5, "
                   "A0-A5 PC0-5."),
    DevBoard("arduino_nano", "Arduino Nano", "ATmega328P", "arduino/arduino_nano", "nano", "usart0",
             (Led("l", "portb", 5, color=ORANGE, label="L (D13)"),), demo=False,
             firmware_kinds="ELF (arduino-cli compile --output-dir: the sketch .elf)",
             notes="The Uno's chip and pin map in the Nano footprint (A6/A7 are analog only)."),
    DevBoard("arduino_mega_2560", "Arduino Mega 2560", "ATmega2560", "arduino/arduino_mega_2560", "mega",
             "usart0", (Led("l", "portb", 7, color=ORANGE, label="L (D13)"),), demo=False,
             firmware_kinds="ELF (arduino-cli compile --output-dir: the sketch .elf)",
             notes="16 MHz; Serial on USART0, Serial1-3 on USART1-3."),
)

BY_ID = {b.id: b for b in BOARDS}


def board(board_id: str) -> DevBoard:
    try:
        return BY_ID[board_id.removeprefix("devboard_")]
    except KeyError:
        raise KeyError(f"no dev board {board_id!r} (known: {', '.join(BY_ID)})") from None


# --- Renode scripts ---------------------------------------------------------------------------------------------

def fpga_design(b: DevBoard, options: dict[str, Any] | None = None):
    """The FPGA design of a board instance: its options', else one sent from the HDL workspace, else the board's."""
    from . import fpga
    chosen = ((options or {}).get("fpga") or {}).get("design") or fpga_design_for_new_boards or b.fpga.path
    return fpga.load(chosen)


def fpga_wires(b: DevBoard, design) -> dict[str, str]:
    """The board's FPGA-to-MCU wires that this design has a pin for."""
    names = {pin.name for pin in design.outputs}
    return {pin: target for pin, target in b.fpga.wires if pin in names}


def write_fpga_board(b: DevBoard, design, directory: Path) -> Path:
    """The board's Renode script and platform lines for a design other than the one it comes with."""
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / f"{b.id}.resc"
    script.write_text(script_text(b, design, directory), encoding="utf-8")
    (directory / f"{b.id}.repl").write_text(extras_text(b, design), encoding="utf-8")
    return script


def script_text(b: DevBoard, design=None, directory: Path = SCRIPTS) -> str:
    demo = f"$bin?=$ORIGIN/../../firmware/devboards/bin/{b.firmware.name}\n" if b.firmware else \
        "# No demo firmware for this board: the Lab passes the firmware you choose as $bin.\n"
    before = "".join(line + "\n" for line in b.before)
    shields = "".join(f"machine LoadPlatformDescription @platforms/boards/{shield}.repl\n" for shield in b.shields)
    extras = f"machine LoadPlatformDescription $ORIGIN/{b.id}.repl\n" if b.extras else ""
    fpga_before = fpga_after = ""
    if b.fpga:
        from . import fpga
        design = design or fpga.load(b.fpga.path)
        bridge = (f"$ORIGIN/{os.path.relpath(fpga.PERIPHERAL, SCRIPTS).replace(os.sep, '/')}" if directory == SCRIPTS
                  else f"@{fpga.PERIPHERAL}")
        fpga_before = ("# The FPGA: embeddyn builds the model and passes it as $fpga; $fpga_bridge is the peripheral's "
                       "source.\n"
                       f"$fpga_bridge?={bridge}\n"
                       "include $fpga_bridge\n")
        if directory != SCRIPTS:
            demo = f"$bin?=@{b.firmware}\n" if b.firmware else demo
        fpga_after = "".join(line + "\n" for line in fpga.script_lines(b.fpga.controller, design))
    return (f"# {b.name} ({b.mcu}): generated by `python -m embeddyn.mechatronics.devboards scripts` - do not edit.\n"
            f"# Embeddyn runs Renode with -e '$bin=@<firmware>; include @<this file>; ...' and advances time itself.\n"
            f'{fpga_before}mach create "{b.machine}"\n'
            f"machine LoadPlatformDescription @platforms/boards/{b.platform}.repl\n"
            f"{shields}{extras}{fpga_after}{before}{demo}{b.load}\n"
            f"logLevel 3\n")


def extras_text(b: DevBoard, design=None) -> str:
    """The board's additions for the Lab: display frames (read on demand) and the sensor feed. Not hardware."""
    lines = [f"// {b.name}: what the Lab reads and sets - generated by `python -m embeddyn.mechatronics.devboards "
             "scripts`, do not edit.", "// Not hardware: the firmware has no reason to use these addresses.", ""]
    for d in b.displays:
        lines += [f"// {d.label or d.name}: its picture", f"{d.name}Frame: Video.DisplayFrame @ sysbus 0x{display_base(b, d):08X}",
                  f"    source: {d.source}", f"    tint: 0x{d.tint:06X}", ""]
    if b.feeds:
        targets = ", ".join(f.target for f in b.feeds)
        lines += ["// physical values the Lab sets: slot i (float32 at +4 i) -> the i-th property",
                  f"feed: Miscellaneous.PropertyFeed @ sysbus 0x{FEED_BASE:08X}", f'    targets: "{targets}"', ""]
    if b.fpga:
        from . import fpga
        design = design or fpga.load(b.fpga.path)
        lines = [f"// {b.name}: the FPGA beside the MCU - generated by `python -m embeddyn.mechatronics.devboards "
                 "scripts`, do not edit.", "",
                 fpga.platform_text(b.fpga.controller, design, FPGA_BASE, wires=fpga_wires(b, design))]
    return "\n".join(lines)


def display_base(b: DevBoard, d: Display) -> int:
    return DISPLAY_BASE + 0x400000 * b.displays.index(d)


def write_scripts(directory: Path = SCRIPTS) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for b in BOARDS:
        path = directory / f"{b.id}.resc"
        path.write_text(script_text(b), encoding="utf-8")
        written.append(path)
        if b.extras:
            b.extras.write_text(extras_text(b), encoding="utf-8")
            written.append(b.extras)
    return written


# --- Lab part ---------------------------------------------------------------------------------------------------

def bindings(b: DevBoard, node: str, design=None) -> list[dict[str, Any]]:
    """Renode bindings for a board instance named ``node``: LEDs out (pin level, 1 = lit), buttons in (1 = held),
    and the pins of the board's FPGA design through its bus window."""
    out: list[dict[str, Any]] = []
    if b.fpga:
        design = design or fpga_design(b)
        for pin in design.outputs:
            out.append({"signal": f"{node}.fpga_{pin.name}", "object": "sysbus", "property": "sysbus",
                        "address": design.output_address(pin.name, FPGA_BASE), "width": 4, "direction": "output",
                        "label": f"FPGA {pin.name}"})
        for pin in design.inputs:
            out.append({"signal": f"{node}.fpga_{pin.name}", "object": "sysbus", "property": "sysbus",
                        "address": design.input_address(pin.name, FPGA_BASE), "width": 4, "direction": "input",
                        "label": f"FPGA {pin.name}"})
    for led in b.leds:
        out.append({"signal": f"{node}.{led.name}", "object": f"sysbus.{led.gpio}", "property": "gpio_state",
                    "pin": led.pin, "invert": led.active_low, "direction": "output", "label": led.label or led.name})
    for button in b.buttons:
        out.append({"signal": f"{node}.{button.name}", "object": f"sysbus.{button.gpio}", "property": "gpio",
                    "pin": button.pin, "invert": button.active_low, "direction": "input",
                    "label": button.label or button.name})
    for k, feed in enumerate(b.feeds):
        out.append({"signal": f"{node}.{feed.name}", "object": "sysbus", "property": "sysbus",
                    "address": FEED_BASE + 4 * k, "float32": True, "direction": "input",
                    "label": f"{feed.label or feed.name} ({feed.unit})"})
    return out


def part(b: DevBoard) -> dict[str, Any]:
    description = (f"{b.mcu} board in Renode with its LEDs, buttons and console. "
                   + ("Runs a demo (blink, console count, button LED) until you choose your own firmware. "
                      if b.demo else "Choose its firmware: ") + f"Firmware: {b.firmware_kinds}. {b.notes}").strip()
    options: dict[str, Any] = {"backend": "renode", "launch": True, "machine": b.machine,
                               "port": "auto", "script": str(b.script),
                               "firmware": str(b.firmware) if b.firmware else "",
                               "board": b.id, "variables": {"quantum": "0.00001"}}
    return {"id": b.part_id, "name": b.name, "category": "Dev boards", "kind": "instance", "domain": "firmware",
            "icon": "board", "description": description, "template": {"domain": "firmware", "options": options}}


def instantiate(b: DevBoard, node: str, spec: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fill a board instance named ``node``: its bindings and console, the signals they use, and the companion
    nodes (LED instruments, push buttons, serial monitor) already wired to them."""
    options = spec.setdefault("options", {})
    design = None
    if b.fpga:
        design = fpga_design(b, options)
        options["fpga"] = {**(options.get("fpga") or {}), "design": str(design.path)}
        if design.path != b.fpga.path.resolve():          # not the design the board's own script is written for
            options["script"] = str(write_fpga_board(b, design, design.path.parent / "renode"))
    options["inline_bindings"] = bindings(b, node, design)
    options["uarts"] = [{"name": "console", "peripheral": f"sysbus.{b.console}", "signal": f"{node}.console"}]
    if b.displays:
        options["displays"] = [{"name": d.name, "signal": f"{node}.{d.name}", "controller": "frame",
                                "base": display_base(b, d), "period": 0.1, "label": d.label or d.name}
                               for d in b.displays]
    signals: dict[str, Any] = {}
    for led in b.leds:
        signals[f"{node}.{led.name}"] = {"domain": "firmware", "unit": "", "initial": 0.0}
    for button in b.buttons:
        signals[f"{node}.{button.name}"] = {"domain": "environment", "unit": "", "initial": 0.0}
    for feed in b.feeds:
        signals[f"{node}.{feed.name}"] = {"domain": "environment", "unit": feed.unit, "initial": feed.initial}
    signals[f"{node}.console"] = {"domain": "firmware", "kind": "event"}
    for d in b.displays:
        signals[f"{node}.{d.name}"] = {"domain": "firmware", "kind": "event"}
    companions: list[dict[str, Any]] = []
    near, title = (340, "MCU") if b.fpga else (260, b.name)    # an FPGA board is a wide part with many pins
    if design is not None:                                 # the FPGA's pins: a lamp per output, a switch per input
        for k, pin in enumerate(design.outputs):
            signal = f"{node}.fpga_{pin.name}"
            signals[signal] = {"domain": "firmware", "unit": "", "initial": 0.0}
            companions.append({"id": f"{node}_fpga_{pin.name}", "kind": "instrument", "part": "led",
                               "label": f"FPGA {pin.name}", "icon": "led",
                               "settings": {"threshold": 0.5, "color": GREEN if pin.port.startswith("led") else ORANGE},
                               "ports": [{"name": "A", "direction": "in", "unit": "", "signal": signal}],
                               "channels": {"A": signal}, "dx": 620, "dy": 70 * k})
        for k, pin in enumerate(design.inputs):
            signal = f"{node}.fpga_{pin.name}"
            signals[signal] = {"domain": "environment", "unit": "", "initial": 0.0}
            companions.append({"id": f"{node}_fpga_{pin.name}", "kind": "source", "part": "switch",
                               "label": f"FPGA {pin.name}", "icon": "switch",
                               "settings": {"off": 0.0, "on": 1.0, "value": 0.0, "momentary": False, "unit": ""},
                               "ports": [{"name": "value", "direction": "out", "unit": "", "signal": signal}],
                               "dx": -240, "dy": 70 * (len(b.buttons) + k)})
    for k, led in enumerate(b.leds):
        companions.append({"id": f"{node}_{led.name}", "kind": "instrument", "part": "led",
                           "label": f"{title}: {led.label or led.name}", "icon": "led",
                           "settings": {"threshold": 0.5, "color": led.color},
                           "ports": [{"name": "A", "direction": "in", "unit": "", "signal": f"{node}.{led.name}"}],
                           "channels": {"A": f"{node}.{led.name}"}, "dx": near, "dy": 70 * k})
    for k, button in enumerate(b.buttons):
        companions.append({"id": f"{node}_{button.name}", "kind": "source", "part": "switch",
                           "label": f"{b.name}: {button.label or button.name}", "icon": "switch",
                           "settings": {"off": 0.0, "on": 1.0, "value": 0.0, "momentary": True, "unit": ""},
                           "ports": [{"name": "value", "direction": "out", "unit": "",
                                      "signal": f"{node}.{button.name}"}],
                           "dx": -240, "dy": 70 * k})
    for k, feed in enumerate(b.feeds):
        companions.append({"id": f"{node}_{feed.name}", "kind": "source", "part": "slider",
                           "label": f"{b.name}: {feed.label or feed.name}", "icon": "slider",
                           "settings": {"minimum": feed.minimum, "maximum": feed.maximum, "value": feed.initial,
                                        "unit": feed.unit, "step": 0.0},
                           "ports": [{"name": "value", "direction": "out", "unit": feed.unit,
                                      "signal": f"{node}.{feed.name}"}],
                           "dx": -240, "dy": 70 * (len(b.buttons) + k)})
    for k, d in enumerate(b.displays):
        companions.append({"id": f"{node}_{d.name}", "kind": "instrument", "part": "display",
                           "label": f"{b.name}: {d.label or d.name}", "icon": "lcd",
                           "settings": {"rotate": d.rotate},
                           "ports": [{"name": "A", "direction": "in", "unit": "", "signal": f"{node}.{d.name}"}],
                           "channels": {"A": f"{node}.{d.name}"}, "dx": 520, "dy": 160 * k})
    companions.append({"id": f"{node}_console", "kind": "instrument", "part": "serial_monitor",
                       "label": f"{title}: console ({b.console})", "icon": "terminal",
                       "settings": {"line_end": "CRLF"},
                       "ports": [{"name": "A", "direction": "in", "unit": "", "signal": f"{node}.console"}],
                       "channels": {"A": f"{node}.console"}, "dx": near, "dy": 70 * max(1, len(b.leds))})
    return signals, companions


def parts() -> list[dict[str, Any]]:
    return [part(b) for b in BOARDS]


# --- headless check ---------------------------------------------------------------------------------------------

def renode_executable() -> str | None:
    for key in ("RENODE_BIN", "RENODE"):
        value = os.environ.get(key)
        if value and Path(value).is_file():
            return value
    from shutil import which
    found = which("renode")
    if found:
        return found
    # the official installers do not always put renode on PATH
    candidates = {"nt": [Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Renode" / "bin" / "renode.exe"],
                  "darwin": [Path("/Applications/Renode.app/Contents/MacOS/macos_run.command")]}
    key = "darwin" if sys.platform == "darwin" else os.name
    for candidate in candidates.get(key, []):
        if candidate.is_file():
            return str(candidate)
    return None


def renode_root(executable: str) -> Path:
    path = Path(executable).resolve()
    for parent in [path.parent, *path.parents]:
        if (parent / "platforms" / "boards").is_dir():
            return parent
    return path.parent


def check(b: DevBoard, seconds: float = 2.0, firmware: Path | None = None, timeout: float = 240.0) -> dict[str, Any]:
    """Boot the board with its demo (or ``firmware``) for ``seconds`` of virtual time: ok when the console
    counted at least two blinks."""
    exe = renode_executable()
    if exe is None:
        return {"board": b.id, "ok": False, "error": "Renode not found (set RENODE_BIN)"}
    image = firmware or b.firmware
    if image is None or not Path(image).is_file():
        return {"board": b.id, "ok": None, "error": "no firmware to run"}
    with tempfile.TemporaryDirectory(prefix="devboard-") as tmp:
        log = Path(tmp) / "console.txt"
        feeds = "".join(f"sysbus WriteDoubleWord 0x{FEED_BASE + 4 * k:08X} "
                        f"0x{struct.unpack('<I', struct.pack('<f', f.initial))[0]:08X}; "
                        for k, f in enumerate(b.feeds))            # the sensors' values, as the Lab sets them
        model = ""
        if b.fpga:
            from . import fpga
            try:
                model = f'$fpga="{fpga.build(b.fpga.path)["library"]}"; '
            except fpga.FpgaError as error:
                return {"board": b.id, "ok": False, "error": str(error)}
        monitor = (f"{model}$bin=@{Path(image).resolve()}; include @{b.script}; {feeds}"
                   f"{b.console} CreateFileBackend @{log} true; "
                   f'emulation RunFor "{seconds}"; quit')
        started = time.time()
        proc = subprocess.run([exe, "--disable-gui", "--console", "--plain", "-e", monitor],
                              capture_output=True, text=True, timeout=timeout, cwd=renode_root(exe))
        console = log.read_text(errors="replace") if log.exists() else ""
    output = proc.stdout + proc.stderr
    ok = "blink 2" in console
    return {"board": b.id, "ok": ok, "console": console.strip().splitlines()[-4:],
            "seconds": round(time.time() - started, 1),
            "error": "" if ok else _first_error(output)}


def _first_error(output: str) -> str:
    for line in output.splitlines():
        if any(k in line for k in ("rror", "Could not", "exception", "Exception")):
            return line.strip()[:200]
    return output.strip().splitlines()[-1][:200] if output.strip() else ""


# --- source-level debugging (cortex-debug, gdb) ---------------------------------------------------------

# Renode's GDB server knows `reset init` (pause, reset, run the `reset` macro) and rejects `reset halt`. GDB does not
# notice that a monitor command changed the registers, hence the flush.
GDB_RESET = ("monitor reset init", "maintenance flush register-cache")


def debug_reset(b: DevBoard) -> str | None:
    """The body of the ``reset`` macro, which loads the program again; None for boards that do not run an ELF."""
    if b.load != "sysbus LoadELF $bin":
        return None
    return "; ".join([line for line in b.before if line.startswith("sysbus LoadELF ")] + [b.load])


def debug_request(b: DevBoard) -> dict[str, Any]:
    """How cortex-debug starts the session.

    ``launch`` with the flashing commands replaced by a reset: the .resc already loaded the ELF, and cortex-debug
    honours ``runToEntryPoint`` only for ``launch``. The reset also takes in a rebuilt ELF when Renode kept running.
    """
    if debug_reset(b) is None:
        return {"request": "attach"}
    return {"request": "launch", "overrideLaunchCommands": list(GDB_RESET), "overrideResetCommands": list(GDB_RESET)}


def debug_monitor(b: DevBoard, port: int = 3333, firmware: Path | str | None = None) -> str:
    """The Renode Monitor commands that boot the board and wait for a GDB client on ``port``.

    No ``start``: the emulation begins when the debugger connects (StartGdbServer's autostart),
    so the CPU is still at the reset vector and breakpoints can be set before any code runs.
    """
    image = Path(firmware or b.firmware or "").resolve()
    model = ""
    if b.fpga:
        from . import fpga
        model = f'$fpga="{fpga.build(b.fpga.path)["library"]}"; '
    body = debug_reset(b)
    reset = f'macro reset "{body}"; ' if body else ""
    # the board scripts log errors only; VS Code's task waits for the "GDB server ... started" line (an INFO)
    return (f"{model}$bin=@{image}; include @{b.script}; {reset}"
            f"logLevel 1; machine StartGdbServer {port}; logLevel 3")


def debug_command(b: DevBoard, port: int = 3333, firmware: Path | str | None = None) -> list[str]:
    """The full Renode command line for a debug session (interactive console, GDB server on ``port``)."""
    exe = renode_executable() or "renode"
    return [exe, "--disable-gui", "--console", "--plain", "-e", debug_monitor(b, port, firmware)]


def cortex_debug_configuration(b: DevBoard, port: int = 3333, firmware: Path | str | None = None,
                               gdb: str | None = None, svd: Path | str | None = None,
                               root: Path | None = None) -> dict[str, Any]:
    """A cortex-debug launch.json entry: ``servertype: external`` against Renode's GDB server.

    The .resc already loaded the ELF into flash, so nothing is flashed: see ``debug_request``.
    """
    image = Path(firmware or b.firmware or "")
    root = root or Path.cwd()
    try:
        rel = image.resolve().relative_to(root.resolve())
        executable = "${workspaceFolder}/" + rel.as_posix()
    except ValueError:
        executable = str(image).replace("\\", "/")
    config: dict[str, Any] = {
        "name": f"{b.name} (Renode)",
        "type": "cortex-debug",
        **debug_request(b),
        "servertype": "external",
        "gdbTarget": f"localhost:{port}",
        "executable": executable,
        "runToEntryPoint": "main",
        "showDevDebugOutput": "off",
    }
    if gdb:
        config["gdbPath"] = gdb
    if svd:
        config["svdFile"] = str(svd).replace("\\", "/")
    return config


def gdb_executable() -> str | None:
    value = os.environ.get("GDB_BIN")
    if value and Path(value).is_file():
        return value
    from shutil import which
    for name in ("arm-none-eabi-gdb", "gdb-multiarch", "gdb"):
        found = which(name)
        if found:
            return found
    return None


def write_vscode_launch(path: Path, config: dict[str, Any]) -> str:
    """Add or replace ``config`` (matched by name) in a .vscode/launch.json. Returns what happened."""
    import json
    if path.is_file():
        try:
            launch = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as error:
            raise ValueError(f"{path} is not plain JSON (comments?); add the printed configuration by hand") from error
    else:
        launch = {"version": "0.2.0", "configurations": []}
    configurations = launch.setdefault("configurations", [])
    for k, existing in enumerate(configurations):
        if existing.get("name") == config["name"] and existing.get("type") == "cortex-debug":
            configurations[k] = config
            action = "updated"
            break
    else:
        configurations.append(config)
        action = "added"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(launch, indent=4) + "\n", encoding="utf-8")
    return action


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m embeddyn.mechatronics.devboards", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="the boards")
    sub.add_parser("scripts", help="write the Renode scripts")
    c = sub.add_parser("check", help="boot each board's demo in Renode")
    c.add_argument("boards", nargs="*")
    c.add_argument("--seconds", type=float, default=2.0)
    d = sub.add_parser("debug", help="GDB/cortex-debug session: Renode command line and launch.json entry")
    d.add_argument("board")
    d.add_argument("--port", type=int, default=3333)
    d.add_argument("--firmware", type=Path, default=None, help="debug this ELF instead of the demo")
    d.add_argument("--svd", type=Path, default=None, help="CMSIS-SVD file for the peripheral view")
    d.add_argument("--write-vscode", type=Path, nargs="?", const=Path(".vscode/launch.json"), default=None,
                   help="add the configuration to this launch.json (default .vscode/launch.json)")
    d.add_argument("--run", action="store_true", help="start Renode now instead of printing the command line")
    s = sub.add_parser("setup", help="emulation environment of a firmware project: env.sh, debug.sh, gdb.sh, "
                                     "VS Code tasks + cortex-debug launch, and a Lab project (lab.yaml)")
    s.add_argument("board")
    s.add_argument("project", type=Path, help="the firmware project folder")
    s.add_argument("--elf", required=True, help="the firmware ELF, relative to the project (e.g. build/app.elf)")
    s.add_argument("--pinout", type=Path, default=None, help="Pin Configurator project (.zpinproj): its pins "
                                                             "become Lab parts")
    s.add_argument("--port", type=int, default=3333)
    s.add_argument("--build", default=None, help="the build command of the VS Code build task (default: "
                                                 "./build.sh, generated for CMake projects)")
    s.add_argument("--svd", default=None, help="CMSIS-SVD file for cortex-debug's peripheral view")
    s.add_argument("--force", action="store_true", help="also rewrite env.sh, build.sh and lab.yaml")
    u = sub.add_parser("user-env", help="write ~/.config/embeddyn/env.sh: Renode and toolchain paths for run.sh, "
                                        "embeddyn-lab and firmware projects")
    u.add_argument("--renode", default=None, help="the Renode executable, when it is not on PATH or in RENODE_BIN")
    a = ap.parse_args(argv)
    if a.command == "user-env":
        from .emusetup import write_user_env
        path, values = write_user_env(a.renode)
        print(f"wrote {path}")
        for key, value in values.items():
            print(f"  {key}={value}")
        if "RENODE_BIN" not in values:
            print("  Renode not found: pass --renode /path/to/renode", file=sys.stderr)
            return 1
        print("restart the Lab (./run.sh) to use it")
        return 0
    if a.command == "setup":
        from .emusetup import setup as emu_setup
        pinout = a.pinout
        if pinout is not None and not pinout.exists() and (a.project / pinout).exists():
            pinout = a.project / pinout                  # relative to the project, like --elf
        report = emu_setup(a.board, a.project, a.elf, pinout=pinout, port=a.port, build_command=a.build,
                           svd=a.svd, force=a.force)
        print(f"{report['board']} emulation set up in {report['project']}")
        for name in report["written"]:
            print(f"  wrote {name}")
        for name in report["kept"]:
            print(f"  kept  {name} (yours; --force rewrites it)")
        for note in report["notes"]:
            print(f"  note: {note}")
        print("\nnext: build the firmware, then F5 in VS Code (or ./debug.sh + ./gdb.sh), "
              "or open lab.yaml in the embeddyn Lab")
        return 0
    if a.command == "list":
        for b in BOARDS:
            print(f"{b.id:22s} {b.name:32s} {b.mcu:16s} {'demo' if b.demo else '-'}")
        return 0
    if a.command == "scripts":
        for path in write_scripts():
            print(path)
        return 0
    if a.command == "debug":
        import json
        b = board(a.board)
        image = a.firmware or b.firmware
        if image is None or not Path(image).is_file():
            print(f"error: no firmware to debug ({image or 'none built'}); "
                  "make -C examples/mechatronics/firmware/devboards or pass --firmware", file=sys.stderr)
            return 1
        config = cortex_debug_configuration(b, a.port, a.firmware, gdb_executable(), a.svd)
        command = debug_command(b, a.port, a.firmware)
        if a.write_vscode:
            try:
                action = write_vscode_launch(a.write_vscode, config)
                print(f"{action} '{config['name']}' in {a.write_vscode}")
            except ValueError as error:
                print(f"error: {error}", file=sys.stderr)
                print(json.dumps(config, indent=4))
                return 1
        else:
            print("launch.json configuration (cortex-debug):\n")
            print(json.dumps(config, indent=4))
        print("\nstart Renode with:\n")
        print(" ".join(f'"{part}"' if " " in part else part for part in command))
        print("\nthen in VS Code pick the configuration and press F5; the emulation starts when the "
              "debugger connects, halted at the reset vector.")
        if a.run:
            if renode_executable() is None:
                print("error: Renode not found (set RENODE_BIN)", file=sys.stderr)
                return 1
            print()
            return subprocess.call(command, cwd=renode_root(command[0]))
        return 0
    failed = 0
    for b in [board(x) for x in a.boards] or list(BOARDS):
        result = check(b, a.seconds)
        mark = {True: "ok  ", False: "FAIL", None: "skip"}[result["ok"]]
        failed += result["ok"] is False
        print(f"{mark} {b.id:22s} {result.get('seconds', '')}s "
              f"{(result.get('console') or [''])[-1] if result['ok'] else result.get('error', '')}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
