"""The Arduino bench as catalog components: boards, sensor and display modules, actuators, each with a 3-D shape.

One table (:data:`PARTS`) describes what sits on a maker's desk: the Arduino boards and the usual companions, the
sensor breakouts, the displays and the things that move or make noise. For every part it gives

* the catalog row: kind (``devboard``, ``sensor``, ``display``, ``actuator``), bus, vendor, pins;
* the backend that runs it, where there is one: the Lab dev board (``lab_board``, see ``devboards.py``), the Renode
  model of the part (``renode_class``, the ``Peripherals/Parts`` models of the embeddyn Renode build) and the Arduino
  library a sketch uses for it. Tier ``driver_compatible`` means a Renode model answers the real library;
  ``lab_devboard`` that the board boots firmware in the Lab; ``shape_only`` that the part has geometry, pins and a
  Webots device but no electrical model yet;
* a 3-D shape: boxes and cylinders in millimetres (:func:`shape`), which the Lab draws in the catalog, in the
  breadboard's 3-D view and in the 3-D view of the Design workspace;
* a Webots device where Webots has the matching node (:func:`webots_proto`): a distance sensor becomes a
  ``DistanceSensor``, a servo a ``HingeJoint`` with a ``RotationalMotor``, an LED an ``LED``, and so on. The rest
  becomes a ``Solid`` with the same shape.

``python -m embeddyn.mechatronics.arduino_parts write`` writes ``embeddyn/local/assets/arduino-parts.json`` (the
catalog import), ``check`` fails when that file is out of date, ``proto DIR [id ...]`` writes Webots PROTO files and
``world FILE [id ...]`` a Webots world with the parts laid out on a table.

Shape coordinates: x along the part's length, y up, z along its width; the part stands on y = 0, centred in x and z.
A primitive is ``{"t": "box" | "cyl", "s": [x, y, z], "p": [x, y, z], "c": "#rrggbb"}`` with optional ``"r"``
(rotation in degrees about x, y, z, applied in that order), ``"e"`` (it glows) and ``"m"`` (it is the moving piece:
the horn of a servo, the shaft of a motor). A moving piece turns about ``"a"`` (``x``, ``y`` or ``z``, default ``y``)
through its own centre, or through ``"o": [x, z]`` when given; ``"a": "slide"`` moves it along x instead. A cylinder's
axis is y; ``s`` is diameter, height, diameter.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

ASSET = Path(__file__).resolve().parents[1] / "local" / "assets" / "arduino-parts.json"
SOURCE = "arduino-parts"
PARTS_NAMESPACE = "Antmicro.Renode.Peripherals.Parts"

# --- colours -----------------------------------------------------------------------------------------------------
TEAL, BLUE, GREEN, RED, PURPLE, BLACK_PCB = "#00878f", "#1b4f9c", "#1e7a3c", "#b3202a", "#5b2a86", "#1c1c1e"
CHIP, METAL, HEADER, WHITE, GOLD, GLASS = "#222428", "#c8ccd0", "#18181a", "#f2f2f0", "#d4a94a", "#20303a"

Prim = dict[str, Any]


def box(sx: float, sy: float, sz: float, x: float = 0, y: float = 0, z: float = 0, c: str = CHIP, **extra: Any) -> Prim:
    """A box of the given size whose *bottom* centre is at (x, y, z)."""
    return {"t": "box", "s": [sx, sy, sz], "p": [x, y + sy / 2, z], "c": c, **extra}


def cyl(d: float, h: float, x: float = 0, y: float = 0, z: float = 0, c: str = METAL, r: list[float] | None = None,
        **extra: Any) -> Prim:
    """A cylinder standing on (x, y, z); with ``r`` it is turned about its centre."""
    prim = {"t": "cyl", "s": [d, h, d], "p": [x, y + h / 2, z], "c": c, **extra}
    if r:
        prim["r"] = r
    return prim


def lying(d: float, length: float, x: float, y: float, z: float, c: str = METAL, axis: str = "x", **extra: Any) -> Prim:
    """A cylinder lying along x or z, its axis at height y."""
    return {"t": "cyl", "s": [d, length, d], "p": [x, y, z], "c": c, "r": [0, 0, 90] if axis == "x" else [90, 0, 0], **extra}


def seen(prim: Prim, look: str, size: tuple[float, float, float] | None = None, at: tuple[float, float, float] | None = None, face: int = 0) -> Prim:
    """The same piece, but the Lab draws it as what it is (gui/static/modulelooks.js): ``look`` is ``kind:words:number``, `size` and
    `at` say where when that is more than this piece, `face` turns it (degrees). ``-`` is not drawn: another piece's look has it.
    Everything else (Webots, sizes) keeps the plain primitive."""
    prim["look"] = look
    if size:
        prim["look_s"] = [round(v, 3) for v in size]
    if at:
        prim["look_p"] = [round(v, 3) for v in at]
    if face:
        prim["face"] = face
    return prim


def header(n: int, x: float, z: float, y: float = 1.6, along: str = "x", pins_up: bool = True) -> list[Prim]:
    """A 2.54 mm pin header of n pins centred at (x, z)."""
    length = n * 2.54
    size = (length, 2.5, 2.54) if along == "x" else (2.54, 2.5, length)
    out = [box(*size, x, y, z, HEADER, look="strip")]
    if pins_up:
        pin = (length - 1.2, 6, 0.64) if along == "x" else (0.64, 6, length - 1.2)
        out.append(box(*pin, x, y + 2.5, z, GOLD, look="pins"))
    return out


def socket(n: int, x: float, z: float, along: str = "x") -> list[Prim]:
    """A female header (the sockets of an Uno)."""
    size = (n * 2.54, 8.5, 2.54) if along == "x" else (2.54, 8.5, n * 2.54)
    return [box(*size, x, 1.6, z, HEADER, look="sockets")]


def pcb(length: float, width: float, color: str = BLUE, thick: float = 1.6) -> list[Prim]:
    return [box(length, thick, width, 0, 0, 0, color, **({"look": "pcb"} if thick <= 2 else {}))]


# --- shape templates ---------------------------------------------------------------------------------------------
def board_uno(length: float = 68.6, width: float = 53.4, color: str = TEAL, usb: str = "b", chip: str = "dip",
              wifi: bool = False, matrix: bool = False) -> list[Prim]:
    out = pcb(length, width, color)
    left = -length / 2
    if usb == "b":
        out.append(box(16, 11, 12, left + 6, 1.6, width / 2 - 15, METAL, look="usb:b"))
    else:
        out.append(box(9, 3.2, 9, left + 3, 1.6, width / 2 - 15, METAL, look="usb:c"))
    out.append(box(14, 11, 9, left + 5, 1.6, -width / 2 + 9, "#101010", look="jack"))                    # barrel jack
    out += socket(10, 9, width / 2 - 2.5) + socket(8, 17, width / 2 - 2.5 - 0.01)[:0]       # digital side
    out += socket(8, -6, -width / 2 + 2.5) + socket(6, 16, -width / 2 + 2.5)
    out += socket(8, -14, width / 2 - 2.5)
    if chip == "dip":
        out.append(box(35, 4, 8, 12, 1.6, -9, CHIP, look="ic:ATMEGA328P:14"))
    else:
        out.append(box(10, 1.2, 10, 10, 1.6, -4, CHIP, look="qfp::12"))
    out.append(box(6, 3.5, 6, left + 8, 1.6, width / 2 - 4, "#b0b0b0", look="button"))                     # reset
    out.append(box(2, 0.8, 1.2, 0, 1.6, 12, "#ffb000", e=True))                             # L LED
    if wifi:
        out.append(box(18, 3, 25, length / 2 - 11, 1.6, 0, METAL, look="radio"))
    if matrix:
        out.append(box(22, 1.2, 16, 14, 1.6, 6, "#2a0c0c"))
    return out


def board_mega(length: float = 101.5, width: float = 53.3, color: str = TEAL, usb: str = "b") -> list[Prim]:
    out = board_uno(68.6, width, color, usb, chip="smd")
    out[0] = box(length, 1.6, width, (length - 68.6) / 2, 0, 0, color, look="pcb")
    out += [box(2 * 2.54, 8.5, 18 * 2.54, length - 34.3 - 4, 1.6, 0, HEADER, look="sockets"), box(14, 1.4, 14, 24, 1.6, -2, CHIP, look="qfp:ATMEGA2560:18")]
    out += socket(8, 40, width / 2 - 2.5) + socket(8, 38, -width / 2 + 2.5)
    return out


def board_nano(length: float = 45, width: float = 18, color: str = BLUE, usb: str = "mini", can: bool = False,
               chip: float = 7) -> list[Prim]:
    out = pcb(length, width, color)
    n = int((length - 6) // 2.54)
    for z in (width / 2 - 1.27, -width / 2 + 1.27):
        out.append(box(n * 2.54, 2.5, 2.54, 0, -2.5, z, HEADER, look="strip"))
        out.append(box(n * 2.54 - 1.2, 6, 0.64, 0, -8.5, z, GOLD, look="pins"))
    usb_w = {"mini": 7.7, "micro": 7.5, "c": 9}[usb]
    out.append(box(7 if usb != "mini" else 9, 3 if usb != "mini" else 4, usb_w, -length / 2 + 3, 1.6, 0, METAL, look=f"usb:{usb}"))
    if can:
        out.append(box(12, 2.2, 10, length / 2 - 8, 1.6, 0, METAL, look="radio"))
    out.append(box(chip, 1.1, chip, 2 if can else 6, 1.6, 0, CHIP, look="qfp::8"))
    out.append(box(3, 1.6, 3, -6, 1.6, 0, "#b0b0b0", look="button"))
    out.append(box(1.6, 0.7, 0.8, -length / 2 + 10, 1.6, 4, "#ffb000", e=True))
    return out


def board_devkit(length: float, width: float, color: str = BLACK_PCB, can: tuple[float, float] | None = (18, 16),
                 usb: str = "micro", rows: bool = True) -> list[Prim]:
    out = board_nano(length, width, color, usb, can=False, chip=6)
    if not rows:
        out = [p for p in out if p["c"] not in (HEADER, GOLD)]
    if can:
        out.append(box(can[0], 3.2, can[1], length / 2 - can[0] / 2 - 1, 1.6, 0, METAL, look="radio"))
    return out


def board_lora32(length: float = 65, width: float = 27, card: bool = True) -> list[Prim]:
    """TTGO LoRa32: the OLED in the middle, the LoRa radio in its can under the board, the antenna socket at the end (sizes about right)."""
    out = [p for p in board_nano(length, width, BLACK_PCB, "micro", chip=6) if p.get("look") != "qfp::8"]
    out += [box(27, 2.6, 19, 5, 1.6, 0, "#101216"), box(22, 0.2, 11, 5, 4.2, -1.5, "#0a1630", e=True)]            # OLED
    out += [box(16, 2.4, 16, 8, -2.4, 0, METAL, look="radio"), box(6.4, 6.4, 6.4, length / 2 + 2, -1, 6, GOLD)]     # radio, antenna socket
    out += [box(7, 0.4, 5, length / 2 - 6, 1.6, -6, "#b08d3c")]                                                    # Wi-Fi antenna
    if card:
        out.append(box(14, 1.9, 14, -14, -1.9, 0, METAL))
    return out


def module(length: float, width: float, color: str = BLUE, pins: int = 4, chip: tuple[float, float, float] | None = (4, 1, 4),
           top: list[Prim] | None = None, side: str = "x-", thick: float = 1.6) -> list[Prim]:
    """A breakout: a PCB (or, with ``thick``, a body), a chip and a pin header on one edge."""
    out = pcb(length, width, color, thick)
    if chip:
        out.append(box(chip[0], chip[1], chip[2], 1.5, thick, 0, CHIP, look=f"qfp::{max(4, round(min(chip[0], chip[2]) / 0.8))}"))
    if pins:
        if side == "x-":
            out += header(pins, -length / 2 + 1.5, 0, along="z")
        else:
            out += header(pins, 0, -width / 2 + 1.5, along="x")
    return out + (top or [])


def hcsr04() -> list[Prim]:
    out = pcb(45, 20, BLUE)
    for x in (-13, 13):
        out.append(seen(cyl(16, 12, x, 1.6, 0, METAL), "sonar"))
        out.append(cyl(13.5, 0.4, x, 13.6, 0, "#30343a", look="-"))
    out += [box(10, 3.5, 4, 0, 1.6, 7, METAL)] + header(4, 0, -8.5)
    return out


def dht(color: str = WHITE, length: float = 15.1, height: float = 25) -> list[Prim]:
    out = [box(length, 7.7, height, 0, 0, 0, color)]
    out += [box(length - 3, 0.5, 1, 0, 7.7, z, "#c8c8c0") for z in (-8, -5, -2, 1, 4, 7) if abs(z) < height / 2 - 2]
    out += [box(0.6, 0.6, 7, x, 2, -height / 2 - 3.5, METAL) for x in (-3.8, -1.3, 1.3, 3.8)]
    return out


def pir() -> list[Prim]:
    out = pcb(32, 24, GREEN)
    out += [box(23, 3, 23, 0, 1.6, 0, WHITE), seen(cyl(23, 10, 0, 4.6, 0, "#f6f6f2"), "dome", (23, 13.4, 23), (0, 11.3, 0)), cyl(16, 5, 0, 13, 0, "#fbfbf8", look="-")]
    return out + [box(7.6, 8, 2.5, 0, -8, -10, HEADER)]


def to92(color: str = "#151515", legs: int = 3) -> list[Prim]:
    out = [cyl(4.8, 4.6, 0, 12, 0, color), box(4.6, 4.6, 1.6, 0, 12, -1.5, color)]
    out += [box(0.45, 12, 0.45, (i - (legs - 1) / 2) * 1.27, 0, 0, METAL) for i in range(legs)]
    return out


def probe_ds18b20() -> list[Prim]:
    return [lying(6, 50, 0, 3, 0, METAL), lying(4, 60, 55, 3, 0, "#111111")]


def servo(length: float = 22.8, width: float = 12.6, height: float = 22.7, color: str = "#2b6fd6", horn: float = 32) -> list[Prim]:
    top = height + 4
    whole = (length, top + 3.2, width)
    return [seen(box(length, height, width, 0, 0, 0, color), "servo", whole, (0, whole[1] / 2, 0)), box(length + 9.4, 2.5, width, 0, height * 0.7, 0, color, look="-"),
            cyl(width * 0.92, 4, -length / 2 + width / 2, height, 0, color, look="-"),
            cyl(4.8, 3.2, -length / 2 + width / 2, top, 0, WHITE, look="-"),
            box(horn, 1.6, 5.5, -length / 2 + width / 2 + horn / 2 - 4, top + 3.2, 0, WHITE, m=True, o=[-length / 2 + width / 2, 0], look="arm")]


def dc_motor(d: float = 24, length: float = 31, shaft: float = 2, color: str = METAL) -> list[Prim]:
    y = d / 2
    return [seen(lying(d, length, 0, y, 0, color), "motor", (d, d, length), face=90), lying(d * 0.42, 3, length / 2 + 1.5, y, 0, "#e0e0e0"),
            lying(shaft, 9, length / 2 + 7.5, y, 0, "#e8e8e8", m=True, a="x"), lying(d, 3.5, -length / 2 - 1.7, y, 0, WHITE)]


def tt_motor() -> list[Prim]:
    return [box(37, 22.5, 19, 9, 0, 0, "#f2c300"), seen(lying(21, 27, -23, 11.2, 0, METAL), "motor", (21, 21, 27), face=90),
            lying(5.4, 9, 20, 11.2, 14, WHITE, axis="z", m=True, a="z"), lying(5.4, 9, 20, 11.2, -14, WHITE, axis="z", m=True, a="z")]


def gear_stepper() -> list[Prim]:                               # 28BYJ-48
    return [cyl(28, 19, 0, 0, 0, METAL), box(14.6, 16, 17, 0, 1, -14, "#3f7fd0"), cyl(9, 1.5, 0, 19, 8, METAL),
            cyl(5, 9, 0, 20.5, 8, GOLD, m=True), box(42, 1, 7, 0, 18, 0, METAL)]


def nema(size: float = 42.3, length: float = 40, shaft: float = 5) -> list[Prim]:
    return [box(size, length, size, 0, 0, 0, "#202226", look="stepper:NEMA 17" if size < 45 else "stepper"), box(size, 8, size, 0, 0, 0, METAL, look="-"), box(size, 8, size, 0, length - 8, 0, METAL, look="-"),
            cyl(22, 2, 0, length, 0, METAL), cyl(shaft, 22, 0, length + 2, 0, "#e6e6e6", m=True)]


def relay(channels: int = 1) -> list[Prim]:
    length, width = 50, 26 * channels if channels > 1 else 26
    out = pcb(length, width, BLUE if channels == 1 else "#12306b")
    for i in range(channels):
        z = (i - (channels - 1) / 2) * 17.5 if channels > 1 else 0
        out += [box(19, 15.5, 15.3, 6, 1.6, z, "#2a66c8", look="print:+y RELAY 5 V|10 A 250 V~"), seen(box(8, 10, 15, length / 2 - 4.5, 1.6, z, "#2d7fd0"), "terminal::3", face=90)]
    return out + header(2 + channels, -length / 2 + 1.5, 0, along="z")


def lcd_char(cols: int = 16, rows: int = 2) -> list[Prim]:
    length, width = (80, 36) if cols == 16 else (98, 60)
    win = (64.5, 14.5) if cols == 16 else (76, 26)
    out = pcb(length, width, GREEN)
    out += [box(length - 9, 7.4, width - 12 if rows > 2 else 24, 0, 1.6, 0, "#2c2f33"),
            box(win[0], 0.4, win[1], 0, 9, 0, "#7ed321" if rows == 2 else "#3f6fe0", e=True)]
    return out + header(16, -length / 2 + 28, width / 2 - 2.5)


def oled(length: float = 27.3, width: float = 27.8, screen: tuple[float, float] = (25, 14)) -> list[Prim]:
    out = pcb(length, width, "#14397a")
    out += [box(screen[0] + 1.5, 1.5, screen[1] + 4, 0, 1.6, -1.5, "#101216"), box(screen[0], 0.2, screen[1], 0, 3.1, -1, "#0a1630", e=True)]
    return out + header(4, 0, width / 2 - 1.5)


def tft(length: float, width: float, screen: tuple[float, float], color: str = RED, pins: int = 8) -> list[Prim]:
    out = pcb(length, width, color)
    out += [box(screen[0] + 4, 2.8, screen[1] + 4, 3, 1.6, 0, WHITE), box(screen[0], 0.2, screen[1], 3, 4.4, 0, "#0b0f14", e=True)]
    return out + (header(pins, -length / 2 + 1.5, 0, along="z") if pins else [])


def epaper(length: float, width: float, screen: tuple[float, float], color: str = BLACK_PCB, pins: int = 8,
           x: float = 0) -> list[Prim]:
    """An e-paper module: the glass (wider than its active area, with the FPC side) on the driver board."""
    out = pcb(length, width, color)
    out += [box(screen[0] + 5, 1.0, screen[1] + 6, x, 1.6, 0, "#cfcdc6"),
            box(screen[0], 0.1, screen[1], x, 2.6, 0, "#f2f1ec", scr=True)]
    return out + (header(pins, -length / 2 + 1.5, 0, along="z") if pins else [])


def round_lcd(d: float = 40, screen: float = 32.4, color: str = BLACK_PCB, pins: int = 8) -> list[Prim]:
    """A round LCD module (GC9A01): round board, round glass; the square screen primitive is only the dot matrix."""
    out = [cyl(d, 1.6, 0, 0, 0, color), cyl(screen + 3, 1.4, 0, 1.6, 0, "#101216"),
           box(screen, 0.1, screen, 0, 3.0, 0, "#05070a", scr=True, hide=True)]
    return out + (header(pins, -d / 2 + 4, 0, along="z") if pins else [])


def seven_segment(digits: int = 4) -> list[Prim]:
    out = pcb(42, 24, "#12306b")
    out.append(box(30, 7, 14, 2, 1.6, 0, "#1a1a1c"))
    out += [box(4.5, 0.3, 9, 2 - 11.2 + i * 7.5, 8.6, 0, "#c81818", e=True, look="digit") for i in range(digits)]
    return out + header(4, -19.5, 0, along="z")


def matrix8x8(driver: bool = True) -> list[Prim]:
    out = pcb(50 if driver else 32, 32, GREEN if driver else BLACK_PCB)
    x0 = 9 if driver else 0
    out.append(box(32, 6.5, 32, x0, 1.6, 0, "#151515"))
    out += [cyl(3, 0.4, x0 - 14 + i * 4, 8.1, -14 + j * 4, "#5a1010") for i in range(8) for j in range(8)]
    if driver:
        out.append(box(8, 4, 30, -17, 1.6, 0, CHIP))
    return out


def neopixel_ring(count: int = 16, diameter: float = 44.5) -> list[Prim]:
    import math
    out = [cyl(diameter, 1.6, 0, 0, 0, BLACK_PCB), cyl(diameter - 13, 1.7, 0, 0, 0, "#33373c")]
    radius = diameter / 2 - 3.3
    for i in range(count):
        a = 2 * math.pi * i / count
        out.append(box(5, 1.5, 5, round(radius * math.cos(a), 2), 1.6, round(radius * math.sin(a), 2), WHITE, e=True, look="pixel",
                       r=[0, round(-math.degrees(a), 1), 0], px=i))
    return out


def neopixel_strip(count: int = 8) -> list[Prim]:
    length = count * 6.5 + 1
    out = pcb(length, 10.2, BLACK_PCB)
    return out + [box(5, 1.5, 5, -length / 2 + 3.75 + i * 6.5, 1.6, 0, WHITE, e=True, px=i, look="pixel") for i in range(count)]


def led(color: str = "#e02020", d: float = 5) -> list[Prim]:
    tall = d * 1.5 + 2.4
    return [seen(cyl(d + 0.8, 1, 0, 14, 0, color, e=True), "led", (d + 0.8, tall, d + 0.8), (0, 14 + tall / 2, 0)), cyl(d, d + 2.6, 0, 15, 0, color, e=True, look="-"), cyl(d * 0.98, d * 0.5, 0, 15 + d + 1.4, 0, color, e=True, look="-"),
            box(0.5, 14, 0.5, -1.27, 0, 0, METAL), box(0.5, 14, 0.5, 1.27, 0, 0, METAL)]


def tact_button(cap: str = "#111111") -> list[Prim]:
    out = [box(6, 3.5, 6, 0, 3, 0, "#2a2a2c"), box(6, 0.3, 6, 0, 6.5, 0, METAL), cyl(3.5, 1.5, 0, 6.8, 0, cap)]
    return out + [box(0.7, 3.4, 0.3, x, 0, z, METAL) for x in (-3.25, 3.25) for z in (-2.25, 2.25)]


def potentiometer() -> list[Prim]:
    return [box(9.5, 6.5, 11, 0, 2, 0, "#1f5fbf"), cyl(6.8, 5, 0, 8.5, 0, METAL), cyl(6, 10, 0, 13.5, 0, "#d8d8d8", m=True)] + \
        [box(1, 5, 0.4, x, -3, -5, METAL) for x in (-2.5, 0, 2.5)]


def joystick() -> list[Prim]:
    out = pcb(34, 26, BLACK_PCB)
    out += [box(16, 12, 16, 2, 1.6, 0, "#3a3c40"), cyl(8, 8, 2, 13.6, 0, "#151515"), cyl(20, 6, 2, 21.6, 0, "#151515", m=True, look="dome")]
    return out + header(5, -15.5, 0, along="z")


def encoder() -> list[Prim]:
    out = pcb(26, 19, BLACK_PCB)
    out += [box(12, 6.5, 12, 2, 1.6, 0, METAL), cyl(7, 7, 2, 8.1, 0, METAL), cyl(6, 12, 2, 15.1, 0, "#d0d0d0", m=True)]
    return out + header(5, -11.5, 0, along="z")


def buzzer(active: bool = True) -> list[Prim]:
    return [cyl(12, 8.5, 0, 3, 0, "#151515"), cyl(2.2, 0.3, 0, 11.5, 0, "#404040")] + \
        ([box(6, 0.2, 6, 0, 11.5, 0, WHITE)] if active else []) + [box(0.6, 3, 0.6, x, 0, 0, METAL) for x in (-3.8, 3.8)]


def keypad(cols: int = 4, rows: int = 4) -> list[Prim]:
    length, width = 17.5 * cols, 19 * rows + 1
    out = [box(length, 0.9, width, 0, 0, 0, "#1a1a1a")]
    out += [box(12, 0.3, 11, -length / 2 + 8.7 + 17.5 * i, 0.9, -width / 2 + 10 + 19 * j, "#2f6fdb" if i < 3 else "#d83a2e",
                look=f"print:+y {('123A', '456B', '789C', '*0#D')[j][i]}" if i < 4 and j < 4 else "")
            for i in range(cols) for j in range(rows)]
    return out + [box(2.54 * (cols + rows), 0.3, 80, 0, 0, -width / 2 - 40, "#e8e8e8")]


def soil_probe(capacitive: bool = False) -> list[Prim]:
    if capacitive:
        return pcb(98, 23, BLACK_PCB) + [box(8, 5, 7, -44, 1.6, 0, WHITE)]
    return [box(20, 1.6, 20, -20, 0, 0, RED), box(40, 1.6, 6, 10, 0, 7, GOLD), box(40, 1.6, 6, 10, 0, -7, GOLD)] + header(2, -28, 0, along="z")


def ldr() -> list[Prim]:
    return [cyl(5, 2, 0, 12, 0, "#d9a441"), cyl(4.2, 0.3, 0, 14, 0, "#b33a2a"), box(0.5, 12, 0.5, -1.7, 0, 0, METAL), box(0.5, 12, 0.5, 1.7, 0, 0, METAL)]


def pump() -> list[Prim]:
    return [lying(24, 33, 0, 12, 0, WHITE), lying(27, 12, 22, 13.5, 0, "#e8e8e8"), cyl(7.5, 12, 22, 27, 0, "#e8e8e8"), lying(7.5, 10, 33, 13.5, 0, "#e8e8e8")]


def solenoid() -> list[Prim]:
    return [box(30, 16, 13, 0, 0, 0, METAL), lying(11, 26, 0, 8, 0, "#b05a1e"), lying(6, 18, 22, 8, 0, "#d8d8d8", m=True, a="slide")]


def fan(size: float = 40) -> list[Prim]:
    return [box(size, 10, size, 0, 0, 0, "#1a1a1c", look="casing"), cyl(size - 3, 0.6, 0, 10, 0, "#2c2c30", look="-"),
            seen(cyl(size * 0.42, 1.2, 0, 10.2, 0, "#111111", m=True), "wheel", (size * 0.88, 8, size * 0.88), (0, 5.5, 0))]


def speaker(d: float = 40) -> list[Prim]:
    return [cyl(d, 4, 0, 0, 0, "#1a1a1c"), cyl(d * 0.62, 12, 0, 4, 0, METAL), cyl(d - 4, 0.6, 0, -0.3, 0, "#3a3a3e")]


def breadboard_shape(columns: int = 63) -> list[Prim]:
    length = (columns + 2) * 2.54
    return [box(length, 8.5, 54.6, 0, 0, 0, WHITE), box(length, 0.3, 3, 0, 8.5, 0, "#d8d8d2"),
            box(length - 8, 0.2, 0.6, 0, 8.5, 24.6, "#d12b2b"), box(length - 8, 0.2, 0.6, 0, 8.5, -24.6, "#1f6fd1")]


def shield(top: list[Prim] | None = None, color: str = TEAL) -> list[Prim]:
    out = pcb(68.6, 53.4, color)
    for n, x, z in ((10, 9, 24.2), (8, -14, 24.2), (8, -6, -24.2), (6, 16, -24.2)):
        out += [box(n * 2.54, 8.5, 2.54, x, 1.6, z, HEADER, look="sockets"), box(n * 2.54 - 1.2, 9, 0.64, x, -9, z, GOLD, look="pins")]
    return out + (top or [])


def camera_module() -> list[Prim]:
    return pcb(35, 35, BLACK_PCB) + [box(14, 8, 14, 0, 1.6, 0, "#1a1a1c"), cyl(12, 10, 0, 9.6, 0, "#111111", look="lens"), cyl(7, 0.4, 0, 19.6, 0, "#333355", look="-")] + \
        [box(2 * 2.54, 2.5, 9 * 2.54, -15, -2.5, 0, HEADER, look="strip")]


def gps() -> list[Prim]:
    return module(36, 26, BLUE, pins=4, chip=(12, 2.4, 16)) + [box(25, 4, 25, 60, 0, 0, "#c9b28a"), box(22, 0.3, 22, 60, 4, 0, METAL)]


def modem(length: float = 60, width: float = 50, color: str = BLUE, can: tuple[float, float] = (24, 24), text: str = "SIM900") -> list[Prim]:
    """A GSM or LTE breakout: the module, a card holder, the antenna socket and its short antenna (sizes about right)."""
    out = pcb(length, width, color) + header(6, -length / 2 + 3, 0, along="z")
    out += [box(can[0], 3, can[1], 4, 1.6, 4, METAL, look=f"ic:{text}:0"), box(15, 1.8, 14, 0, 1.6, -width / 2 + 9, "#b8bcc2")]      # module, SIM
    out += [box(6.4, 6.4, 6.4, length / 2 + 2, 1.6, width / 2 - 9, GOLD), cyl(5, 46, length / 2 + 8, 1.6, width / 2 - 9, "#151515")]
    out += [box(3, 0.8, 1.6, -length / 2 + 12, 1.6, width / 2 - 5, "#34c759", e=True), box(5, 3, 5, -length / 2 + 12, 1.6, -width / 2 + 6, "#b0b0b0", look="button")]
    return out


def load_cell() -> list[Prim]:
    return [box(80, 12.7, 12.7, 0, 0, 0, METAL), box(22, 0.4, 10, 0, 12.7, 0, WHITE)]


def rfid() -> list[Prim]:
    return pcb(60, 40, BLUE) + [box(5, 1, 5, -16, 1.6, 0, CHIP), box(36, 0.1, 30, 8, 1.6, 0, "#2c62b8")] + header(8, -28, 0, along="z")


def sd_module() -> list[Prim]:
    return pcb(43, 24, BLUE) + [box(15, 2, 14, 10, 1.6, 0, METAL)] + header(6, -20, 0, along="z")


def motor_driver_l298() -> list[Prim]:
    return pcb(43, 43, RED) + [box(20, 4.5, 16, 0, 1.6, -14, CHIP), box(24, 25, 15, 0, 1.6, -15, "#202020", look="fins::9"),
                               seen(box(8, 10, 10, -17, 1.6, 4, "#2d7fd0"), "terminal::2", face=-90), seen(box(8, 10, 10, 17, 1.6, 4, "#2d7fd0"), "terminal::2", face=90),
                               box(15, 10, 8, 0, 1.6, 17, "#2d7fd0", look="terminal::3")]


SHAPES: dict[str, Callable[..., list[Prim]]] = {
    "uno": board_uno, "mega": board_mega, "nano": board_nano, "devkit": board_devkit, "lora32": board_lora32, "module": module, "hcsr04": hcsr04,
    "dht": dht, "pir": pir, "to92": to92, "probe": probe_ds18b20, "servo": servo, "dc_motor": dc_motor, "tt_motor": tt_motor,
    "gear_stepper": gear_stepper, "nema": nema, "relay": relay, "lcd_char": lcd_char, "oled": oled, "tft": tft,
    "seven_segment": seven_segment, "matrix8x8": matrix8x8, "neopixel_ring": neopixel_ring, "neopixel_strip": neopixel_strip,
    "led": led, "button": tact_button, "pot": potentiometer, "joystick": joystick, "encoder": encoder, "buzzer": buzzer,
    "keypad": keypad, "soil": soil_probe, "ldr": ldr, "pump": pump, "solenoid": solenoid, "fan": fan, "speaker": speaker,
    "breadboard": breadboard_shape, "shield": shield, "camera": camera_module, "gps": gps, "modem": modem, "load_cell": load_cell,
    "rfid": rfid, "sd": sd_module, "l298": motor_driver_l298, "epaper": epaper, "round_lcd": round_lcd,
}

# --- pins --------------------------------------------------------------------------------------------------------
I2C = ["VCC", "GND", "SCL", "SDA"]
SPI = ["VCC", "GND", "SCK", "MISO", "MOSI", "CS"]
UART = ["VCC", "GND", "TX", "RX"]
ONE = ["VCC", "DATA", "GND"]
ANALOG = ["VCC", "GND", "AO"]
UNO_PINS = [f"D{i}" for i in range(14)] + [f"A{i}" for i in range(6)] + ["5V", "3V3", "GND", "VIN", "RESET", "AREF", "SDA", "SCL"]
MEGA_PINS = [f"D{i}" for i in range(54)] + [f"A{i}" for i in range(16)] + ["5V", "3V3", "GND", "VIN", "RESET", "AREF"]
NANO_PINS = [f"D{i}" for i in range(14)] + [f"A{i}" for i in range(8)] + ["5V", "3V3", "GND", "VIN", "RESET", "AREF"]
MKR_PINS = [f"D{i}" for i in range(15)] + [f"A{i}" for i in range(7)] + ["5V", "VCC", "GND", "VIN", "RESET", "AREF"]


def _p(part_id: str, kind: str, model: str, vendor: str, bus: str, shape_name: str, args: dict[str, Any] | None = None,
       pins: list[str] | None = None, **more: Any) -> dict[str, Any]:
    return {"id": part_id, "kind": kind, "model": model, "vendor": vendor, "bus": bus, "shape": [shape_name, args or {}],
            "pins": pins or [], **more}


A, ADA, SPK, ESP, RPI, GEN = "Arduino", "Adafruit", "SparkFun", "Espressif", "Raspberry Pi", "Generic module"


def _boards() -> list[dict[str, Any]]:
    b = lambda *a, **k: _p(a[0], "devboard", a[1], a[2], "usb", a[3], a[4] if len(a) > 4 else {}, a[5] if len(a) > 5 else UNO_PINS, **k)  # noqa: E731
    nano = lambda i, m, mcu, **k: b(i, m, A, "nano", k.pop("args", {"usb": "micro", "can": True}), NANO_PINS, mcu=mcu, **k)  # noqa: E731
    mkr = lambda i, m, mcu, **k: b(i, m, A, "nano", {"length": 61.5, "width": 25, "color": TEAL, "usb": "micro", "can": k.pop("can", True)}, MKR_PINS, mcu=mcu, **k)  # noqa: E731
    return [
        b("arduino-uno-r3", "Arduino UNO R3", A, "uno", {}, mcu="ATmega328P", lab_board="arduino_uno", fqbn="arduino:avr:uno", wokwi="wokwi-arduino-uno"),
        b("arduino-uno-r3-smd", "Arduino UNO R3 SMD", A, "uno", {"chip": "smd"}, mcu="ATmega328P", lab_board="arduino_uno", fqbn="arduino:avr:uno"),
        b("arduino-uno-r4-minima", "Arduino UNO R4 Minima", A, "uno", {"usb": "c", "chip": "smd"}, mcu="RA4M1", fqbn="arduino:renesas_uno:minima", renode_board="arduino_uno_r4_minima"),
        b("arduino-uno-r4-wifi", "Arduino UNO R4 WiFi", A, "uno", {"usb": "c", "chip": "smd", "wifi": True, "matrix": True}, mcu="RA4M1 + ESP32-S3", fqbn="arduino:renesas_uno:unor4wifi", renode_board="arduino_uno_r4_wifi"),
        b("arduino-uno-wifi-rev2", "Arduino UNO WiFi Rev2", A, "uno", {"chip": "smd", "wifi": True}, mcu="ATmega4809", fqbn="arduino:megaavr:uno2018", renode_board="arduino_uno_wifi_rev2"),
        b("arduino-uno-q", "Arduino UNO Q", A, "uno", {"usb": "c", "chip": "smd", "matrix": True}, mcu="STM32U585 + QRB2210", lab_board="arduino_uno_q", fqbn="arduino:zephyr:unoq"),
        b("arduino-leonardo", "Arduino Leonardo", A, "uno", {"usb": "micro", "chip": "smd"}, mcu="ATmega32U4", fqbn="arduino:avr:leonardo", renode_board="arduino_leonardo"),
        b("arduino-mega-2560", "Arduino Mega 2560 Rev3", A, "mega", {}, MEGA_PINS, mcu="ATmega2560", lab_board="arduino_mega_2560", fqbn="arduino:avr:mega", wokwi="wokwi-arduino-mega"),
        b("arduino-due", "Arduino Due", A, "mega", {"usb": "micro"}, MEGA_PINS, mcu="SAM3X8E", fqbn="arduino:sam:arduino_due_x", renode_board="arduino_due"),
        b("arduino-giga-r1-wifi", "Arduino GIGA R1 WiFi", A, "mega", {"usb": "c"}, MEGA_PINS, mcu="STM32H747", fqbn="arduino:mbed_giga:giga", renode_board="arduino_giga_r1"),
        b("arduino-zero", "Arduino Zero", A, "uno", {"usb": "micro", "chip": "smd"}, mcu="SAMD21G18", fqbn="arduino:samd:arduino_zero_native"),
        b("arduino-micro", "Arduino Micro", A, "nano", {"length": 48, "usb": "micro"}, NANO_PINS, mcu="ATmega32U4", fqbn="arduino:avr:micro", renode_board="arduino_micro"),
        b("arduino-nano", "Arduino Nano", A, "nano", {}, NANO_PINS, mcu="ATmega328P", lab_board="arduino_nano", fqbn="arduino:avr:nano", wokwi="wokwi-arduino-nano"),
        b("arduino-nano-every", "Arduino Nano Every", A, "nano", {"usb": "micro"}, NANO_PINS, mcu="ATmega4809", fqbn="arduino:megaavr:nona4809", renode_board="arduino_nano_every"),
        nano("arduino-nano-33-iot", "Arduino Nano 33 IoT", "SAMD21G18 + NINA-W102", fqbn="arduino:samd:nano_33_iot", renode_board="arduino_nano_33_iot"),
        nano("arduino-nano-33-ble", "Arduino Nano 33 BLE", "nRF52840", fqbn="arduino:mbed_nano:nano33ble", renode_board="arduino_nano_33_ble"),
        nano("arduino-nano-33-ble-sense", "Arduino Nano 33 BLE Sense Rev2", "nRF52840", fqbn="arduino:mbed_nano:nano33ble", renode_board="arduino_nano_33_ble_sense_rev2"),
        nano("arduino-nano-rp2040-connect", "Arduino Nano RP2040 Connect", "RP2040 + NINA-W102", fqbn="arduino:mbed_nano:nanorp2040connect", renode_board="arduino_nano_rp2040_connect"),
        nano("arduino-nano-esp32", "Arduino Nano ESP32", "ESP32-S3", fqbn="arduino:esp32:nano_nora", args={"usb": "c", "can": True}),
        nano("arduino-nano-r4", "Arduino Nano R4", "RA4M1", fqbn="arduino:renesas_uno:nanor4", args={"usb": "c"}),
        nano("arduino-nano-matter", "Arduino Nano Matter", "MGM240S", args={"usb": "c", "can": True}),
        mkr("arduino-mkr-zero", "Arduino MKR Zero", "SAMD21G18", fqbn="arduino:samd:mkrzero", can=False),
        mkr("arduino-mkr-wifi-1010", "Arduino MKR WiFi 1010", "SAMD21G18 + NINA-W102", fqbn="arduino:samd:mkrwifi1010", renode_board="arduino_mkr_wifi_1010"),
        mkr("arduino-mkr-wan-1310", "Arduino MKR WAN 1310", "SAMD21G18 + CMWX1ZZABZ", fqbn="arduino:samd:mkrwan1310"),
        mkr("arduino-mkr-gsm-1400", "Arduino MKR GSM 1400", "SAMD21G18 + SARA-U201", fqbn="arduino:samd:mkrgsm1400"),
        mkr("arduino-mkr-nb-1500", "Arduino MKR NB 1500", "SAMD21G18 + SARA-R410M", fqbn="arduino:samd:mkrnb1500"),
        mkr("arduino-mkr-1000", "Arduino MKR1000 WiFi", "SAMW25", fqbn="arduino:samd:mkr1000"),
        mkr("arduino-portenta-h7", "Arduino Portenta H7", "STM32H747", fqbn="arduino:mbed_portenta:envie_m7"),
        mkr("arduino-nicla-vision", "Arduino Nicla Vision", "STM32H747", fqbn="arduino:mbed_nicla:nicla_vision"),
        b("arduino-pro-mini", "Arduino Pro Mini", SPK, "devkit", {"length": 33, "width": 18, "color": BLUE, "can": None}, NANO_PINS, mcu="ATmega328P", fqbn="arduino:avr:pro"),
        b("sparkfun-pro-micro", "SparkFun Pro Micro", SPK, "devkit", {"length": 33, "width": 18, "color": RED, "can": None}, NANO_PINS, mcu="ATmega32U4", renode_board="sparkfun_pro_micro"),
        b("arduino-lilypad", "LilyPad Arduino", A, "module", {"length": 50, "width": 50, "color": PURPLE, "pins": 0, "chip": (7, 1.2, 7)}, mcu="ATmega328P", fqbn="arduino:avr:lilypad"),
        b("digispark-attiny85", "Digispark ATtiny85", "Digistump", "devkit", {"length": 26, "width": 19, "color": BLACK_PCB, "can": None, "rows": False}, ["P0", "P1", "P2", "P3", "P4", "P5", "5V", "GND", "VIN"], mcu="ATtiny85"),
        b("esp32-devkit-v1", "ESP32 DevKit V1 (ESP-WROOM-32)", ESP, "devkit", {"length": 51.5, "width": 28}, [f"GPIO{i}" for i in (0, 2, 4, 5, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33, 34, 35, 36, 39)] + ["3V3", "GND", "VIN", "EN"], mcu="ESP32", lab_board="ttgo_t_beam", fqbn="esp32:esp32:esp32", wokwi="wokwi-esp32-devkit-v1"),
        *(b(f"ttgo-lora32-{key}", f"TTGO LoRa32 {name} 433/470 MHz (SX1278, OLED)", "LilyGO", "lora32", {"card": key != "v1"},
            [f"GPIO{i}" for i in pins] + ["3V3", "5V", "GND", "RST"], mcu="ESP32 + SX1278", lab_board=f"ttgo_lora32_{key}",
            fqbn=f"esp32:esp32:ttgo-lora32:Revision={rev}", renode_board=f"ttgo_lora32_{file}") for key, name, file, rev, pins in (
            ("v21", "V2.1", "v2_1", "TTGO_LoRa32_v21new", (0, 2, 4, 12, 13, 14, 15, 21, 22, 25, 34, 35, 36, 39)),
            ("v2", "V2.0", "v2", "TTGO_LoRa32_V2", (0, 2, 4, 13, 14, 15, 21, 22, 25, 32, 33, 34, 35, 36, 39)),
            ("v1", "V1", "v1", "TTGO_LoRa32_V1", (0, 2, 12, 13, 17, 21, 22, 23, 25, 32, 33, 34, 35, 36, 37, 38, 39)))),
        b("esp32-s3-devkitc-1", "ESP32-S3-DevKitC-1", ESP, "devkit", {"length": 69, "width": 25.5, "usb": "c"}, [f"GPIO{i}" for i in range(1, 22)] + ["3V3", "5V", "GND", "RST"], mcu="ESP32-S3", fqbn="esp32:esp32:esp32s3"),
        b("esp32-c3-devkitm-1", "ESP32-C3-DevKitM-1", ESP, "devkit", {"length": 39, "width": 25.4, "can": (13, 12)}, [f"GPIO{i}" for i in range(0, 11)] + ["3V3", "5V", "GND", "RST"], mcu="ESP32-C3", fqbn="esp32:esp32:esp32c3"),
        b("esp32-cam", "ESP32-CAM (AI-Thinker)", "AI-Thinker", "devkit", {"length": 40.5, "width": 27, "usb": "micro"}, ["GPIO0", "GPIO1", "GPIO2", "GPIO3", "GPIO4", "GPIO12", "GPIO13", "GPIO14", "GPIO15", "GPIO16", "5V", "3V3", "GND"], mcu="ESP32 + OV2640", fqbn="esp32:esp32:esp32cam"),
        b("nodemcu-esp8266", "NodeMCU ESP8266 (ESP-12E)", "Ai-Thinker", "devkit", {"length": 58, "width": 31}, [f"D{i}" for i in range(9)] + ["A0", "3V3", "GND", "VIN", "RST"], mcu="ESP8266", fqbn="esp8266:esp8266:nodemcuv2"),
        b("wemos-d1-mini", "WEMOS D1 mini", "Wemos", "devkit", {"length": 34.2, "width": 25.6, "color": BLUE, "can": (15, 12)}, [f"D{i}" for i in range(9)] + ["A0", "3V3", "5V", "GND", "RST"], mcu="ESP8266", fqbn="esp8266:esp8266:d1_mini"),
        b("raspberry-pi-pico", "Raspberry Pi Pico", RPI, "devkit", {"length": 51, "width": 21, "color": GREEN, "can": None}, [f"GP{i}" for i in range(29)] + ["3V3", "VSYS", "VBUS", "GND", "RUN"], mcu="RP2040", lab_board="raspberry_pi_pico", fqbn="rp2040:rp2040:rpipico", wokwi="wokwi-pi-pico"),
        b("raspberry-pi-pico-w", "Raspberry Pi Pico W", RPI, "devkit", {"length": 51, "width": 21, "color": GREEN, "can": (10, 12)}, [f"GP{i}" for i in range(29)] + ["3V3", "VSYS", "VBUS", "GND", "RUN"], mcu="RP2040 + CYW43439", lab_board="raspberry_pi_pico", fqbn="rp2040:rp2040:rpipicow"),
        b("teensy-4-0", "Teensy 4.0", "PJRC", "devkit", {"length": 35.6, "width": 17.8, "color": GREEN, "can": None}, [f"D{i}" for i in range(24)] + ["3V3", "GND", "VIN"], mcu="i.MX RT1062", fqbn="teensy:avr:teensy40"),
        b("teensy-4-1", "Teensy 4.1", "PJRC", "devkit", {"length": 61, "width": 17.8, "color": GREEN, "can": None}, [f"D{i}" for i in range(42)] + ["3V3", "GND", "VIN"], mcu="i.MX RT1062", fqbn="teensy:avr:teensy41"),
        b("stm32-blue-pill", "STM32 Blue Pill (F103C8)", "Generic board", "devkit", {"length": 53, "width": 22.5, "color": BLUE, "can": None}, [f"PA{i}" for i in range(16)] + [f"PB{i}" for i in range(16)] + ["3V3", "5V", "GND"], mcu="STM32F103C8", fqbn="STMicroelectronics:stm32:GenF1"),
        b("seeed-xiao-samd21", "Seeed Studio XIAO SAMD21", "Seeed Studio", "devkit", {"length": 21, "width": 17.8, "usb": "c", "can": (10, 10)}, [f"D{i}" for i in range(11)] + ["3V3", "5V", "GND"], mcu="SAMD21G18", fqbn="Seeeduino:samd:seeed_XIAO_m0"),
        b("seeed-xiao-esp32c3", "Seeed Studio XIAO ESP32C3", "Seeed Studio", "devkit", {"length": 21, "width": 17.8, "usb": "c", "can": (11, 11)}, [f"D{i}" for i in range(11)] + ["3V3", "5V", "GND"], mcu="ESP32-C3", fqbn="esp32:esp32:XIAO_ESP32C3"),
        b("adafruit-feather-m0", "Adafruit Feather M0", ADA, "devkit", {"length": 51, "width": 23, "can": None}, [f"D{i}" for i in range(14)] + [f"A{i}" for i in range(6)] + ["3V3", "GND", "BAT", "USB", "EN"], mcu="SAMD21G18", fqbn="adafruit:samd:adafruit_feather_m0"),
        b("adafruit-circuit-playground", "Adafruit Circuit Playground Express", ADA, "neopixel_ring", {"count": 10, "diameter": 50.6}, [f"A{i}" for i in range(8)] + ["3V3", "GND", "VOUT"], mcu="SAMD21G18", fqbn="adafruit:samd:adafruit_circuitplayground_m0"),
        b("bbc-microbit-v2", "BBC micro:bit v2", "Micro:bit Educational Foundation", "module", {"length": 52, "width": 42, "color": BLACK_PCB, "pins": 0, "chip": (6, 1, 6), "top": [box(22, 0.8, 22, 0, 1.6, 0, "#2a0c0c")]}, ["P0", "P1", "P2", "3V", "GND"], mcu="nRF52833"),
        # shields and bench furniture
        _p("breadboard-830", "devboard", "Solderless breadboard, 830 points", GEN, "passive", "breadboard", {"columns": 63}, []),
        _p("breadboard-400", "devboard", "Solderless breadboard, 400 points", GEN, "passive", "breadboard", {"columns": 30}, []),
        _p("arduino-motor-shield-rev3", "devboard", "Arduino Motor Shield Rev3 (L298P)", A, "gpio_pwm", "shield", {"top": [box(20, 4, 14, 0, 1.6, 0, CHIP), box(8, 10, 20, 28, 1.6, 0, "#2d7fd0")]}, ["DIR_A", "PWM_A", "BRAKE_A", "SNS_A", "DIR_B", "PWM_B", "BRAKE_B", "SNS_B"]),
        _p("arduino-ethernet-shield-2", "devboard", "Arduino Ethernet Shield 2 (W5500)", A, "spi", "shield", {"top": [box(21, 13.5, 16, -22, 1.6, 8, METAL), box(15, 2, 14, 20, 1.6, -8, METAL)]}, SPI, library="Ethernet"),
        _p("adafruit-motor-shield-v2", "devboard", "Adafruit Motor Shield V2 (PCA9685 + TB6612)", ADA, "i2c", "shield", {"color": BLUE, "top": [box(8, 2, 8, 0, 1.6, 0, CHIP), box(8, 10, 30, 28, 1.6, 0, "#2d7fd0")]}, I2C, library="Adafruit Motor Shield V2 Library", renode_class="PCA9685"),
        _p("cnc-shield-v3", "devboard", "CNC Shield V3 (4 x A4988)", GEN, "step_dir", "shield", {"color": RED, "top": [box(15, 12, 20, x, 1.6, 0, "#7a1010") for x in (-22, -5, 12, 29)]}, ["X_STEP", "X_DIR", "Y_STEP", "Y_DIR", "Z_STEP", "Z_DIR", "EN"], renode_class="StepDirDriver"),
        _p("lcd-keypad-shield", "devboard", "LCD Keypad Shield (1602 + 5 buttons)", "DFRobot", "parallel", "shield", {"color": BLUE, "top": [box(71, 7.4, 24, 0, 10, 6, "#2c2f33"), box(64.5, 0.4, 14.5, 0, 17.4, 6, "#3f6fe0", e=True)]}, ["RS", "E", "D4", "D5", "D6", "D7", "A0"], library="LiquidCrystal", renode_class="HD44780"),
        _p("giga-display-shield", "devboard", "Arduino GIGA Display Shield (800 x 480 touch)", A, "dsi", "tft", {"length": 104, "width": 61, "screen": (86, 52), "color": TEAL, "pins": 0}, [], library="Arduino_GigaDisplay_GFX", renode_class="GT911"),
    ]


def _sensors() -> list[dict[str, Any]]:
    s = lambda i, m, v, bus, shape_name="module", args=None, pins=None, **k: _p(i, "sensor", m, v, bus, shape_name, args, pins or {"i2c": I2C, "spi": SPI, "uart": UART, "onewire": ONE, "analog": ANALOG}.get(bus, ["VCC", "GND", "OUT"]), **k)  # noqa: E731
    small = {"length": 13, "width": 10.5, "color": PURPLE}
    gy = {"length": 20.5, "width": 15.5}
    ky = lambda top, color=BLACK_PCB: {"length": 24, "width": 15, "color": color, "pins": 3, "chip": None, "top": top}  # noqa: E731
    return [
        s("hc-sr04", "HC-SR04 ultrasonic ranger", GEN, "gpio", "hcsr04", pins=["VCC", "TRIG", "ECHO", "GND"], renode_class="HCSR04", library="NewPing", webots=("DistanceSensor", {"type": "sonar", "max": 4.0, "aperture": 0.26}), wokwi="wokwi-hc-sr04"),
        s("ping-28015", "PING))) ultrasonic ranger", "Parallax", "gpio", "hcsr04", pins=["GND", "5V", "SIG"], renode_class="HCSR04", webots=("DistanceSensor", {"type": "sonar", "max": 3.0, "aperture": 0.35})),
        s("dht11", "DHT11 temperature and humidity", "Aosong", "gpio_serial", "dht", {"color": "#3a8fd8", "length": 12, "height": 15.5}, ONE, renode_class="DHT", library="DHT sensor library"),
        s("dht22", "DHT22 / AM2302 temperature and humidity", "Aosong", "gpio_serial", "dht", pins=ONE, renode_class="DHT", library="DHT sensor library", wokwi="wokwi-dht22"),
        s("ds18b20-to92", "DS18B20 temperature (TO-92)", "Analog Devices", "onewire", "to92", renode_class="DS18B20", library="DallasTemperature", wokwi="board-ds18b20"),
        s("ds18b20-probe", "DS18B20 waterproof probe", "Analog Devices", "onewire", "probe", renode_class="DS18B20", library="DallasTemperature"),
        s("bme280-breakout", "BME280 pressure, humidity, temperature breakout", "Bosch", "i2c", args=small, renode_class="BME280", library="Adafruit BME280 Library"),
        s("bmp280-breakout", "BMP280 pressure breakout (GY-BMP280)", "Bosch", "i2c", args=small, renode_class="BME280", library="Adafruit BMP280 Library"),
        s("bmp180-breakout", "BMP180 pressure breakout (GY-68)", "Bosch", "i2c", args=small, library="Adafruit BMP085 Library"),
        s("sht31-breakout", "SHT31 humidity and temperature breakout", "Sensirion", "i2c", args=small, renode_class="SHT31", library="Adafruit SHT31 Library"),
        s("aht20-breakout", "AHT20 humidity and temperature breakout", "Aosong", "i2c", args=small, library="Adafruit AHTX0"),
        s("hts221-breakout", "HTS221 humidity and temperature breakout", "STMicroelectronics", "i2c", args=small, renode_class="HTS221", library="Arduino_HTS221"),
        s("lm35", "LM35 analog temperature (TO-92)", "Texas Instruments", "analog", "to92", pins=["VS", "VOUT", "GND"], renode_class="AnalogSensor"),
        s("tmp36", "TMP36 analog temperature (TO-92)", "Analog Devices", "analog", "to92", pins=["VS", "VOUT", "GND"], renode_class="AnalogSensor"),
        s("ntc-thermistor-module", "NTC thermistor module (KY-013, 10k B3950)", GEN, "analog", args=ky([cyl(3, 4, 6, 1.6, 0, "#151515")]), renode_class="NtcThermistorModule", wokwi="wokwi-ntc-temperature-sensor"),
        s("max6675-module", "MAX6675 K-thermocouple module", "Analog Devices", "spi", args={"length": 32, "width": 15.5, "pins": 5}, pins=["GND", "VCC", "SCK", "CS", "SO"], renode_class="Sensors.MAX6675", library="MAX6675"),
        s("mpu6050-gy521", "MPU-6050 accelerometer and gyro (GY-521)", "TDK InvenSense", "i2c", args=gy, pins=I2C + ["XDA", "XCL", "AD0", "INT"], renode_class="MPU6050", library="Adafruit MPU6050", webots=("InertialUnit", {}), wokwi="wokwi-mpu6050"),
        s("mpu9250-breakout", "MPU-9250 nine-axis IMU breakout", "TDK InvenSense", "i2c", args=gy, library="MPU9250"),
        s("adxl345-breakout", "ADXL345 accelerometer (GY-291)", "Analog Devices", "i2c+spi", args=gy, pins=I2C + ["CS", "SDO", "INT1", "INT2"], library="Adafruit ADXL345", webots=("Accelerometer", {})),
        s("adxl335-breakout", "ADXL335 analog accelerometer (GY-61)", "Analog Devices", "analog", args=gy, pins=["VCC", "X", "Y", "Z", "GND"], renode_class="AnalogSensor", webots=("Accelerometer", {})),
        s("lsm6ds3-breakout", "LSM6DS3 accelerometer and gyro breakout", "STMicroelectronics", "i2c+spi", args=small, renode_class="LSM6DS", library="Arduino_LSM6DS3", webots=("Gyro", {})),
        s("bno055-breakout", "BNO055 absolute orientation breakout", "Bosch", "i2c", args={"length": 27, "width": 20}, library="Adafruit BNO055", webots=("InertialUnit", {})),
        s("hmc5883l-gy273", "HMC5883L compass (GY-273)", "Honeywell", "i2c", args=small, renode_class="HMC5883L", library="Adafruit HMC5883 Unified", webots=("Compass", {})),
        s("qmc5883l-gy271", "QMC5883L compass (GY-271)", "QST", "i2c", args=small, renode_class="QMC5883L", library="QMC5883LCompass", webots=("Compass", {})),
        s("lsm303agr-breakout", "LSM303AGR accelerometer and compass breakout", "STMicroelectronics", "i2c", args=small, renode_class="LSM303AGR_Mag", webots=("Compass", {})),
        s("bh1750-gy302", "BH1750 light sensor (GY-302)", "ROHM", "i2c", args={"length": 18.5, "width": 14}, renode_class="BH1750", library="BH1750", webots=("LightSensor", {})),
        s("tsl2561-breakout", "TSL2561 light sensor breakout", "ams OSRAM", "i2c", args=small, library="Adafruit TSL2561", webots=("LightSensor", {})),
        s("ldr-gl5528", "Photoresistor GL5528", GEN, "analog", "ldr", pins=["A", "B"], renode_class="AnalogSensor", webots=("LightSensor", {}), wokwi="wokwi-photoresistor-sensor"),
        s("ldr-module", "Photoresistor module (KY-018)", GEN, "analog", args=ky([cyl(5, 2, 7, 5, 0, "#d9a441")]), renode_class="AnalogSensor", webots=("LightSensor", {})),
        s("tcs34725-breakout", "TCS34725 colour sensor breakout", "ams OSRAM", "i2c", args={"length": 20.5, "width": 20.5}, library="Adafruit TCS34725", webots=("Camera", {"width": 1, "height": 1})),
        s("apds9960-breakout", "APDS-9960 gesture, proximity, colour breakout", "Broadcom", "i2c", args=small, library="Arduino_APDS9960"),
        s("vl53l0x-breakout", "VL53L0X time-of-flight ranger breakout", "STMicroelectronics", "i2c", args={"length": 25, "width": 10.7, "color": PURPLE}, renode_class="VL53L0X", library="Adafruit_VL53L0X", webots=("DistanceSensor", {"type": "laser", "max": 2.0})),
        s("vl53l1x-breakout", "VL53L1X time-of-flight ranger breakout", "STMicroelectronics", "i2c", args={"length": 25, "width": 10.7, "color": PURPLE}, library="VL53L1X", webots=("DistanceSensor", {"type": "laser", "max": 4.0})),
        s("sharp-gp2y0a21", "Sharp GP2Y0A21YK0F infrared ranger", "Sharp", "analog", "module", {"length": 44.5, "width": 13.5, "color": "#151515", "pins": 0, "chip": None, "top": [box(29.5, 11.5, 13, 0, 1.6, 0, "#151515"), box(7, 0.3, 7, -9, 13.1, 0, "#402020"), box(9, 0.3, 7, 8, 13.1, 0, "#402020")]}, ["VCC", "GND", "VO"], renode_class="GP2Y0A21YK0F", webots=("DistanceSensor", {"type": "infra-red", "max": 0.8})),
        s("ir-obstacle-module", "Infrared obstacle sensor (FC-51)", GEN, "gpio", args={"length": 48, "width": 14, "color": BLUE, "pins": 3, "chip": None, "top": [cyl(5, 8, 20, 1.6, 3, "#e8e8ff"), cyl(5, 8, 20, 1.6, -3, "#151515")]}, renode_class="DigitalSensor", webots=("DistanceSensor", {"type": "infra-red", "max": 0.3})),
        s("tcrt5000-module", "TCRT5000 line sensor module", "Vishay", "analog", args={"length": 32, "width": 14, "color": BLUE, "pins": 4, "chip": None, "top": [box(10, 6, 6, 10, -6, 0, "#151515")]}, pins=["VCC", "GND", "DO", "AO"], renode_class="AnalogSensor", webots=("DistanceSensor", {"type": "infra-red", "max": 0.03})),
        s("qtr-8rc", "QTR-8RC reflectance sensor array", "Pololu", "gpio", args={"length": 75, "width": 12.7, "color": BLACK_PCB, "pins": 0, "chip": None, "top": [box(4, 2.5, 3, -33 + 9.5 * i, -2.5, 0, "#151515") for i in range(8)]}, pins=["VCC", "GND"] + [f"OUT{i}" for i in range(1, 9)], library="QTRSensors"),
        s("hc-sr501", "HC-SR501 PIR motion sensor", GEN, "gpio", "pir", renode_class="DigitalSensor", wokwi="wokwi-pir-motion-sensor"),
        s("rcwl-0516", "RCWL-0516 microwave motion sensor", GEN, "gpio", args={"length": 36, "width": 17.3, "color": GREEN, "pins": 5, "chip": (5, 1.5, 4)}, renode_class="DigitalSensor"),
        s("sw-420", "SW-420 vibration sensor module", GEN, "gpio", args=ky([lying(5, 12, 5, 5, 0, METAL)], BLUE), renode_class="DigitalSensor"),
        s("tilt-sw520d", "Tilt switch module (SW-520D)", GEN, "gpio", args=ky([cyl(5, 10, 6, 1.6, 0, METAL)]), renode_class="DigitalSensor", wokwi="wokwi-tilt-switch"),
        s("hall-a3144-module", "Hall effect switch module (KY-003, A3144)", "Allegro", "gpio", args=ky([box(4, 3, 1.5, 9, 3, 0, CHIP)]), pins=["S", "VCC", "GND"], renode_class="HallSwitch"),
        s("hall-49e-module", "Analog Hall sensor module (KY-035, 49E)", GEN, "analog", args=ky([box(4, 3, 1.5, 9, 3, 0, CHIP)]), renode_class="AnalogSensor"),
        s("guva-s12sd-uv", "GUVA-S12SD analog UV sensor module", "Genicom", "analog", args={"length": 23, "width": 16, "pins": 3, "chip": (3, 1, 3), "top": [box(3.5, 1.2, 3.5, -6, 1.6, 0, "#e8e8e8")]}, pins=["OUT", "VCC", "GND"], renode_class="UvSensorModule", webots=("LightSensor", {})),
        s("reed-module", "Reed switch module (KY-021)", GEN, "gpio", args=ky([lying(2.5, 14, 4, 4, 0, "#9fc8a0")]), renode_class="DigitalSensor"),
        s("sound-ky038", "Sound sensor module (KY-038)", GEN, "analog", args={"length": 36, "width": 15, "color": RED, "pins": 4, "chip": None, "top": [cyl(9.7, 7, 13, 1.6, 0, METAL)]}, pins=["AO", "GND", "VCC", "DO"], renode_class="AnalogSensor", wokwi="wokwi-big-sound-sensor"),
        s("max9814-mic", "MAX9814 microphone amplifier breakout", "Analog Devices", "analog", args={"length": 26, "width": 15, "pins": 5, "top": [cyl(9.7, 4.5, 8, 1.6, 0, METAL)]}, pins=["AR", "OUT", "GAIN", "VDD", "GND"], renode_class="AnalogSensor"),
        s("max4466-mic", "MAX4466 electret microphone amplifier", "Analog Devices", "analog", args={"length": 20, "width": 14, "pins": 3, "top": [cyl(9.7, 4.5, -3, 1.6, 0, METAL)]}, pins=["OUT", "GND", "VCC"], renode_class="ElectretAmplifier"),
        s("inmp441-mic", "INMP441 I2S microphone breakout", "TDK InvenSense", "i2s", args={"length": 14, "width": 14, "color": PURPLE, "pins": 0}, pins=["VDD", "GND", "SD", "WS", "SCK", "L/R"], renode_class="INMP441"),
        *[s(f"mq-{n}", f"MQ-{n} {gas} sensor module", "Winsen", "analog", args={"length": 32, "width": 20, "pins": 4, "chip": None, "top": [cyl(19, 15, 4, 1.6, 0, METAL), cyl(15, 2, 4, 16.6, 0, "#9a6a2a")]}, pins=["VCC", "GND", "DO", "AO"], renode_class="MQGasSensor", **({"wokwi": "wokwi-gas-sensor"} if n == "2" else {}))
          for n, gas in (("2", "smoke and gas (LPG, H2)"), ("3", "alcohol"), ("4", "methane"), ("5", "LPG / natural gas"), ("7", "carbon monoxide"),
                         ("8", "hydrogen"), ("9", "CO and combustible gas"), ("135", "air quality"))],
        s("ccs811-breakout", "CCS811 air quality (eCO2, TVOC) breakout", "ScioSense", "i2c", args={"length": 21, "width": 18}, library="Adafruit CCS811 Library"),
        s("sgp30-breakout", "SGP30 air quality breakout", "Sensirion", "i2c", args=small, library="Adafruit SGP30 Sensor"),
        s("scd30-module", "SCD30 CO2, humidity, temperature module", "Sensirion", "i2c", args={"length": 35, "width": 23, "color": GREEN, "chip": (20, 7, 14)}, library="SparkFun SCD30 Arduino Library"),
        s("pms5003-module", "PMS5003 particulate matter sensor", "Plantower", "uart", "module", {"length": 50, "width": 38, "color": "#2a6fd6", "pins": 0, "chip": None, "top": [box(50, 21, 38, 0, 0, 0, "#2f7fe0")]}, ["VCC", "GND", "SET", "RX", "TX", "RESET"], renode_class="PMS5003", library="PMS Library"),
        s("mh-z19b", "MH-Z19B NDIR CO2 sensor", "Winsen", "uart", "module", {"length": 33, "width": 20, "color": "#1f6f3a", "pins": 0, "chip": None, "top": [box(26, 16, 20, 0, 1.6, 0, "#d4af37")]}, ["Vin", "GND", "Vo", "PWM", "HD", "RX", "TX"], renode_class="MHZ19B", library="MH-Z19"),
        s("sds011", "SDS011 laser PM2.5/PM10 sensor", "Nova Fitness", "uart", "module", {"length": 71, "width": 70, "color": "#2a2a2c", "pins": 0, "chip": None, "top": [box(71, 23, 70, 0, 0, 0, "#3a3a3c")]}, ["NC", "PM2.5", "5V", "PM10", "GND", "RX", "TX"], renode_class="SDS011", library="Nova Fitness Sds dust sensors library"),
        s("tf-luna", "TF-Luna single-point lidar (0.2-8 m)", "Benewake", "uart", "module", {"length": 35, "width": 21.25, "color": "#1a1a1c", "pins": 0, "chip": None, "top": [box(35, 13.5, 21.25, 0, 0, 0, "#202024")]}, ["+5V", "RXD/SDA", "TXD/SCL", "GND", "CFG", "MUX"], renode_class="TFLuna", library="TFMPlus", webots=("DistanceSensor", {"type": "laser", "max": 8.0})),
        s("tfmini-s", "TFmini-S micro lidar (0.1-12 m)", "Benewake", "uart", "module", {"length": 42, "width": 15, "color": "#1a1a1c", "pins": 0, "chip": None, "top": [box(42, 16, 15, 0, 0, 0, "#202024")]}, ["+5V", "GND", "RXD/SDA", "TXD/SCL"], renode_class="TFminiS", library="TFMPlus", webots=("DistanceSensor", {"type": "laser", "max": 12.0})),
        s("soil-moisture-fc28", "Soil moisture probe (FC-28 / YL-69 with LM393 board)", GEN, "analog", "soil", pins=["VCC", "GND", "DO", "AO"], renode_class="ResistiveSoilModule"),
        s("soil-moisture-capacitive", "Capacitive soil moisture sensor v1.2", "DFRobot", "analog", "soil", {"capacitive": True}, renode_class="AnalogSensor"),
        s("rain-sensor-fc37", "Rain sensor board (FC-37)", GEN, "analog", args={"length": 54, "width": 40, "color": "#b98b2a", "pins": 2, "chip": None}, pins=["VCC", "GND", "DO", "AO"], renode_class="AnalogSensor"),
        s("water-level-sensor", "Water level sensor", GEN, "analog", args={"length": 62, "width": 20, "color": RED, "pins": 3, "chip": None}, pins=["S", "VCC", "GND"], renode_class="AnalogSensor"),
        s("yf-s201", "YF-S201 water flow sensor", GEN, "gpio", "pump", pins=["VCC", "GND", "PULSE"], renode_class="DigitalSensor"),
        s("hx711-load-cell", "HX711 amplifier with 5 kg load cell", "Avia Semiconductor", "gpio_serial", "load_cell", pins=["VCC", "GND", "DT", "SCK"], renode_class="HX711", library="HX711", webots=("TouchSensor", {"type": "force"}), wokwi="wokwi-hx711"),
        s("fsr402", "FSR 402 force sensing resistor", "Interlink", "analog", "module", {"length": 60, "width": 18.3, "color": "#2a2a2c", "pins": 0, "chip": None, "thick": 0.5}, ["A", "B"], renode_class="AnalogSensor", webots=("TouchSensor", {"type": "force"})),
        s("flex-sensor", "Flex sensor 2.2 in", "Spectra Symbol", "analog", "module", {"length": 73, "width": 6.4, "color": "#c98b3a", "pins": 0, "chip": None, "thick": 0.5}, ["A", "B"], renode_class="AnalogSensor"),
        s("ina219-breakout", "INA219 current and power monitor breakout", "Texas Instruments", "i2c", args={"length": 25.5, "width": 22.3, "top": [box(8, 10, 8, 8, 1.6, 0, "#2d7fd0")]}, pins=I2C + ["VIN+", "VIN-"], renode_class="INA219", library="Adafruit INA219"),
        s("acs712-module", "ACS712 Hall current sensor module", "Allegro", "analog", args={"length": 31, "width": 13, "pins": 3, "top": [box(8, 10, 10, 11, 1.6, 0, "#2d7fd0")]}, pins=["VCC", "OUT", "GND"], renode_class="AnalogSensor"),
        s("zmpt101b", "ZMPT101B AC voltage sensor module", GEN, "analog", args={"length": 49.5, "width": 19.4, "pins": 4, "chip": None, "top": [box(18, 18.5, 17, -8, 1.6, 0, "#2a66c8")]}, renode_class="AnalogSensor"),
        s("max30102-breakout", "MAX30102 pulse oximeter breakout", "Analog Devices", "i2c", args={"length": 14, "width": 14, "color": PURPLE}, renode_class="MAX30102", library="SparkFun MAX3010x Pulse and Proximity Sensor Library"),
        s("pulse-sensor", "Pulse sensor (PulseSensor.com)", "World Famous Electronics", "analog", "module", {"length": 16, "width": 16, "color": BLACK_PCB, "pins": 0, "chip": (3, 1, 3)}, ["S", "VCC", "GND"], renode_class="AnalogSensor"),
        s("ad8232-ecg", "AD8232 heart monitor breakout", "Analog Devices", "analog", args={"length": 36, "width": 30, "color": RED, "pins": 6}, pins=["GND", "3V3", "OUTPUT", "LO-", "LO+", "SDN"], renode_class="AnalogSensor"),
        s("mlx90614-breakout", "MLX90614 infrared thermometer (GY-906)", "Melexis", "i2c", args={"length": 17, "width": 11.5, "top": [cyl(8.3, 4.2, 3, 1.6, 0, METAL)]}, library="Adafruit MLX90614 Library"),
        s("amg8833-breakout", "AMG8833 8 x 8 thermal camera breakout", "Panasonic", "i2c", args={"length": 25.8, "width": 25.5}, library="Adafruit AMG88xx Library"),
        s("neo-6m-gps", "u-blox NEO-6M GPS module (NEO-6M-0-001, GY-NEO6MV2)", "u-blox", "uart", "gps", pins=["VCC", "RX", "TX", "GND", "PPS"], renode_class="UbloxNeo6", library="TinyGPSPlus", webots=("GPS", {})),
        s("sim900-gsm", "SIM900 GSM/GPRS modem module", "SIMCom", "uart", "modem", {"text": "SIM900"}, ["VCC", "GND", "TX", "RX", "PWRKEY", "STATUS"], renode_class="SIM900", library="TinyGSM"),
        s("bg96-lte", "BG96 LTE-M / NB-IoT / GSM modem module with GPS", "Quectel", "uart", "modem", {"length": 50, "width": 45, "color": BLACK_PCB, "can": (26.5, 22.5), "text": "BG96"}, ["VCC", "GND", "TX", "RX", "PWRKEY", "STATUS"], renode_class="BG96", library="TinyGSM"),
        s("atgm336h-gps", "ATGM336H GPS + BeiDou module (GP-02 / ATGM336H-5N)", "ZhongKeWei", "uart", "gps", renode_class="ATGM336H", library="TinyGPSPlus", webots=("GPS", {})),
        s("neo-m9n-gps", "u-blox NEO-M9N GNSS module", "u-blox", "uart", "gps", renode_class="UbloxNeoM9N", library="TinyGPSPlus", webots=("GPS", {})),
        s("zed-f9p-gps", "u-blox ZED-F9P RTK GNSS module", "u-blox", "uart", "gps", renode_class="UbloxZedF9P", library="TinyGPSPlus", webots=("GPS", {})),
        s("rc522-rfid", "MFRC522 RFID reader (RC522)", "NXP", "spi", "rfid", pins=["SDA", "SCK", "MOSI", "MISO", "IRQ", "GND", "RST", "3V3"], renode_class="MFRC522", library="MFRC522"),
        s("pn532-nfc", "PN532 NFC module", "NXP", "i2c+spi", "rfid", renode_class="PN532", library="Adafruit PN532"),
        s("ir-receiver-vs1838b", "Infrared receiver VS1838B", "Vishay", "gpio", "to92", {"color": "#1a1a1c"}, ["OUT", "GND", "VCC"], renode_class="IRReceiver", library="IRremote", wokwi="wokwi-ir-receiver"),
        s("rotary-encoder-ky040", "Rotary encoder module (KY-040)", GEN, "quadrature", "encoder", pins=["CLK", "DT", "SW", "+", "GND"], renode_class="RotaryEncoder", library="Encoder", webots=("PositionSensor", {}), wokwi="wokwi-ky-040"),
        s("joystick-ky023", "Analog joystick module (KY-023)", GEN, "analog", "joystick", pins=["GND", "+5V", "VRx", "VRy", "SW"], renode_class="AnalogSensor", wokwi="wokwi-analog-joystick"),
        s("potentiometer-10k", "Potentiometer 10 k (B10K)", GEN, "analog", "pot", pins=["GND", "SIG", "VCC"], renode_class="AnalogSensor", webots=("PositionSensor", {}), wokwi="wokwi-potentiometer"),
        s("slide-potentiometer", "Slide potentiometer module", GEN, "analog", args={"length": 90, "width": 20, "color": BLACK_PCB, "pins": 3, "chip": None, "top": [box(75, 7, 9, 2, 1.6, 0, METAL), box(4, 15, 6, 0, 8.6, 0, "#151515", m=True, a="slide")]}, renode_class="AnalogSensor", wokwi="wokwi-slide-potentiometer"),
        s("push-button-6mm", "Tactile push button 6 mm", GEN, "gpio", "button", pins=["1.l", "2.l", "1.r", "2.r"], renode_class="DigitalSensor", webots=("TouchSensor", {"type": "bumper"}), wokwi="wokwi-pushbutton"),
        s("limit-switch", "Micro limit switch with lever", "Omron", "gpio", "module", {"length": 20, "width": 6.4, "color": "#151515", "pins": 0, "chip": None, "thick": 10, "top": [box(18, 0.4, 4, 2, 12, 0, METAL, r=[0, 0, 8])]}, ["COM", "NO", "NC"], renode_class="DigitalSensor", webots=("TouchSensor", {"type": "bumper"})),
        s("keypad-4x4", "Membrane keypad 4 x 4", GEN, "gpio", "keypad", pins=[f"R{i}" for i in range(1, 5)] + [f"C{i}" for i in range(1, 5)], library="Keypad", wokwi="wokwi-membrane-keypad"),
        s("keypad-3x4", "Membrane keypad 3 x 4", GEN, "gpio", "keypad", {"cols": 3}, [f"R{i}" for i in range(1, 5)] + [f"C{i}" for i in range(1, 4)], library="Keypad"),
        s("ttp223-touch", "TTP223 capacitive touch button", "Tontek", "gpio", args={"length": 24, "width": 24, "color": RED, "pins": 3, "chip": (3, 1, 3)}, renode_class="DigitalSensor"),
        s("mpr121-breakout", "MPR121 12-key capacitive touch breakout", "NXP", "i2c", args={"length": 33, "width": 19}, library="Adafruit MPR121"),
        s("cst816s-touch", "CST816S capacitive touch controller (1.28 in round touch LCD)", "Hynitron", "i2c", "round_lcd", {"d": 40, "screen": 32.4}, ["SDA", "SCL", "RST", "INT", "VCC", "GND"], renode_class="CST816S", library="CST816S"),
        s("cst816d-touch", "CST816D capacitive touch controller", "Hynitron", "i2c", "round_lcd", {"d": 40, "screen": 32.4}, ["SDA", "SCL", "RST", "INT", "VCC", "GND"], renode_class="CST816D", library="CST816S"),
        s("ds3231-rtc", "DS3231 real-time clock module (ZS-042)", "Analog Devices", "i2c", args={"length": 38, "width": 22, "top": [cyl(20, 3.2, 8, -4.8, 0, METAL)]}, pins=["32K", "SQW", "SCL", "SDA", "VCC", "GND"], library="RTClib"),
        s("ds1307-rtc", "DS1307 real-time clock module (Tiny RTC)", "Analog Devices", "i2c", args={"length": 28, "width": 27, "top": [cyl(20, 3.2, 0, 1.6, 0, METAL)]}, library="RTClib", wokwi="wokwi-ds1307"),
        s("ov7670-camera", "OV7670 camera module", "OmniVision", "parallel", "camera", pins=["3V3", "GND", "SIOC", "SIOD", "VSYNC", "HREF", "PCLK", "XCLK"] + [f"D{i}" for i in range(8)], renode_class="OV767x", library="Arduino_OV767X", webots=("Camera", {"width": 320, "height": 240})),
        s("sd-card-module", "microSD card module", GEN, "spi", "sd", library="SD", wokwi="wokwi-microsd-card"),
        s("fingerprint-r307", "R307 / AS608 optical fingerprint reader", GEN, "uart", "module", {"length": 56, "width": 20, "color": "#151515", "pins": 0, "chip": None, "thick": 20, "top": [box(18, 0.5, 14, -12, 20, 0, "#4060a0")]}, ["VCC", "TX", "RX", "GND", "TOUCH", "3V3"], renode_class="AS608", library="Adafruit Fingerprint Sensor Library"),
        s("ld2410-radar", "HLK-LD2410(B/C) 24 GHz human presence radar", "Hi-Link", "uart", "module", {"length": 22, "width": 16, "color": "#1a1a1c", "pins": 0, "chip": None}, ["OUT", "TX", "RX", "GND", "VCC"], renode_class="LD2410", library="MyLD2410"),
        s("jsn-sr04t", "JSN-SR04T / AJ-SR04M waterproof ultrasonic ranger", "JSN", "gpio", "module", {"length": 41, "width": 28, "color": "#1f4fa0", "pins": 4, "chip": None}, ["5V", "TRIG/RX", "ECHO/TX", "GND"], renode_class="JSNSR04T", library="NewPing", webots=("DistanceSensor", {"type": "sonar", "max": 6.0, "aperture": 0.65})),
        s("ov2640-camera", "OV2640 2 MP camera module (DVP)", "OmniVision", "parallel", "camera", pins=["3V3", "GND", "SIOC", "SIOD", "VSYNC", "HREF", "PCLK", "XCLK"] + [f"D{i}" for i in range(8)], renode_class="Sensors.OV2640", webots=("Camera", {"width": 320, "height": 240})),
        s("ov5640-camera", "OV5640 5 MP camera module (DVP)", "OmniVision", "parallel", "camera", pins=["3V3", "GND", "SIOC", "SIOD", "VSYNC", "HREF", "PCLK", "XCLK"] + [f"D{i}" for i in range(8)], renode_class="Sensors.OV5640", webots=("Camera", {"width": 320, "height": 240})),
        s("mcp3008-adc", "MCP3008 8-channel 10-bit ADC (DIP-16)", "Microchip", "spi", args={"length": 19.3, "width": 6.4, "pins": 0}, pins=["CH0", "CH1", "CH2", "CH3", "CH4", "CH5", "CH6", "CH7", "VDD", "VREF", "AGND", "CLK", "DOUT", "DIN", "CS", "DGND"], renode_class="Sensors.MCP3008", library="Adafruit MCP3008"),
        s("paj7620-gesture", "PAJ7620U2 gesture sensor module", "PixArt", "i2c", args={"length": 20, "width": 15, "pins": 5}, pins=["VCC", "GND", "SCL", "SDA", "INT"], renode_class="Sensors.PAJ7620", library="RevEng PAJ7620"),
        s("as3935-lightning", "AS3935 lightning detector breakout", "ScioSense (ams)", "i2c+spi", args={"length": 25.4, "width": 25.4, "pins": 8}, pins=["GND", "VCC", "MOSI", "MISO", "SCK", "CS", "INT", "SI"], renode_class="Sensors.AS3935", library="SparkFun AS3935 Lightning Detector Arduino Library"),
        s("xpt2046-touch", "XPT2046 resistive touch controller", "Xptek", "spi", args={"length": 10, "width": 10, "pins": 0}, pins=["DCLK", "CS", "DIN", "DOUT", "PENIRQ"], renode_class="Sensors.TSC2046", library="XPT2046_Touchscreen"),
        # popular parts batch 3: I2C sensor chips (board outlines approximate, not from drawings)
        s("ina3221-monitor", "INA3221 3-channel current/voltage monitor breakout", "Texas Instruments", "i2c", args={"length": 25.4, "width": 20.3, "pins": 8}, pins=["VCC", "GND", "SCL", "SDA", "CRI", "WAR", "PV", "TC"], renode_class="Sensors.INA3221", library="Adafruit INA3221 Library"),
        s("ina238-monitor", "INA238 85 V power monitor breakout", "Texas Instruments", "i2c", args={"length": 25.4, "width": 17.8, "pins": 6}, pins=["VIN", "GND", "SCL", "SDA", "ALERT", "VBUS"], renode_class="Sensors.INA238", library="Adafruit INA237 and INA238 Library"),
        s("sps30-pm", "Sensirion SPS30 particulate matter sensor (I2C)", "Sensirion", "i2c", args={"length": 40.6, "width": 40.6, "pins": 5}, pins=["VDD", "SDA", "SCL", "SEL", "GND"], renode_class="Sensors.SPS30", library="Sensirion I2C SPS30"),
        s("aht10-module", "AHT10 humidity and temperature module", "Aosong", "i2c", args={"length": 16, "width": 11, "pins": 4}, pins=["VIN", "GND", "SCL", "SDA"], renode_class="Sensors.AHT10", library="Adafruit AHTX0"),
        s("apds9930-module", "APDS-9930 light and proximity module", "Broadcom", "i2c", args={"length": 15, "width": 13, "pins": 6}, pins=["VL", "GND", "VCC", "SDA", "SCL", "INT"], renode_class="Sensors.APDS9930", library="APDS9930"),
        s("max17043-gauge", "MAX17043 LiPo fuel gauge breakout", "Analog Devices (Maxim)", "i2c", args={"length": 25.4, "width": 20, "pins": 6}, pins=["GND", "VCC", "SDA", "SCL", "ALT", "QST"], renode_class="Sensors.MAX17043", library="SparkFun MAX1704x Fuel Gauge Arduino Library"),
        s("lm75a-module", "LM75A temperature sensor module", "NXP", "i2c", args={"length": 16, "width": 14, "pins": 5}, pins=["VCC", "GND", "SDA", "SCL", "OS"], renode_class="Sensors.LM75A"),
        s("hm3301-dust", "HM3301 laser PM2.5 sensor (Seeed Grove)", "Seeed", "i2c", args={"length": 40, "width": 40, "pins": 4}, pins=["GND", "VCC", "SDA", "SCL"], renode_class="Sensors.HM3301", library="Grove - Laser PM2.5 Sensor HM3301"),
        # analog, pulse and serial modules (outlines of the common boards, approximate)
        s("sharp-gp2y1010", "Sharp GP2Y1010AU0F optical dust sensor", "Sharp", "analog", "module", {"length": 46, "width": 30, "color": "#151515", "pins": 0, "chip": None}, ["V-LED", "LED-GND", "LED", "S-GND", "VO", "VCC"], renode_class="GP2Y1010AU0F"),
        s("sharp-gp2y0a02", "Sharp GP2Y0A02YK0F infrared ranger (20-150 cm)", "Sharp", "analog", "module", {"length": 44.5, "width": 18.9, "color": "#151515", "pins": 0, "chip": None}, ["VCC", "GND", "VO"], renode_class="GP2Y0A02YK0F", webots=("DistanceSensor", {"type": "infra-red", "max": 1.5})),
        s("temt6000-module", "TEMT6000 ambient light sensor breakout", "Vishay", "analog", "module", {"length": 20, "width": 10, "pins": 3}, ["VCC", "GND", "SIG"], renode_class="TEMT6000"),
        s("sct-013", "YHDC SCT-013 split-core current transformer", "YHDC", "analog", "module", {"length": 40, "width": 30, "color": "#202020", "pins": 0, "chip": None}, ["TIP", "SLEEVE"], renode_class="SCT013"),
        s("hlw8012-module", "HLW8012 energy metering chip (CF / CF1 / SEL)", "HLW", "gpio", "module", {"length": 10, "width": 6, "pins": 0}, ["VDD", "SEL", "CF", "CF1", "GND"], renode_class="HLW8012"),
        s("pms7003-module", "PMS7003 particulate matter sensor", "Plantower", "uart", "module", {"length": 48, "width": 37, "color": "#c0c0c0", "pins": 0, "chip": None}, ["VCC", "GND", "SET", "RX", "TX", "RESET"], renode_class="PMS7003", library="PMS Library"),
        s("rdm6300-rfid", "RDM6300 125 kHz RFID reader (EM4100)", GEN, "uart", "module", {"length": 38.5, "width": 19, "pins": 0}, ["TX", "RX", "GND", "VCC", "ANT1", "ANT2"], renode_class="RDM6300", library="rdm6300"),
        s("pzem-004t-v3", "PZEM-004T v3.0 AC power meter (Modbus RTU)", "Peacefair", "uart", "module", {"length": 73, "width": 31, "pins": 0}, ["5V", "RX", "TX", "GND"], renode_class="PZEM004T", library="PZEM004Tv30"),
        s("bl0942-meter", "BL0942 energy metering chip (UART)", "Shanghai Belling", "uart", "module", {"length": 6, "width": 5, "pins": 0}, ["VDD", "TX", "RX", "CF1", "GND"], renode_class="BL0942"),
        s("cse7766-meter", "CSE7766 energy metering chip (UART 4800 8E1)", "Chipsea", "uart", "module", {"length": 6, "width": 5, "pins": 0}, ["VDD", "TX", "RX", "GND"], renode_class="CSE7766"),
        s("us-100", "US-100 ultrasonic ranger with temperature sensor", GEN, "gpio", "module", {"length": 45, "width": 20, "color": "#1f4fa0", "pins": 5, "chip": None}, ["VCC", "TRIG/TX", "ECHO/RX", "GND", "GND"], renode_class="US100", library="NewPing", webots=("DistanceSensor", {"type": "sonar", "max": 4.5, "aperture": 0.26})),
        s("ld2450-radar", "HLK-LD2450 24 GHz multi-target tracking radar", "Hi-Link", "uart", "module", {"length": 35, "width": 15, "color": "#1a1a1c", "pins": 0, "chip": None}, ["5V", "GND", "TX", "RX"], renode_class="LD2450"),
        s("ld2420-radar", "HLK-LD2420 24 GHz human presence radar", "Hi-Link", "uart", "module", {"length": 20, "width": 20, "color": "#1a1a1c", "pins": 0, "chip": None}, ["3V3", "GND", "OT1", "RX", "OT2"], renode_class="LD2420"),
    ]


def _displays() -> list[dict[str, Any]]:
    d = lambda i, m, v, bus, shape_name, args=None, pins=None, **k: _p(i, "display", m, v, bus, shape_name, args, pins or {"i2c": I2C, "spi": ["VCC", "GND", "CS", "RESET", "DC", "MOSI", "SCK", "LED"]}.get(bus, []), **k)  # noqa: E731
    hd = ["VSS", "VDD", "V0", "RS", "RW", "E"] + [f"D{i}" for i in range(8)] + ["A", "K"]
    return [
        d("lcd-1602", "LCD 1602 character display (HD44780)", "Hitachi", "parallel", "lcd_char", pins=hd, renode_class="HD44780", library="LiquidCrystal", webots=("Display", {"width": 80, "height": 16}), wokwi="wokwi-lcd1602"),
        d("lcd-1602-i2c", "LCD 1602 with I2C backpack (PCF8574)", "Hitachi", "i2c", "lcd_char", renode_class="HD44780", library="LiquidCrystal I2C", webots=("Display", {"width": 80, "height": 16})),
        d("lcd-2004", "LCD 2004 character display (HD44780)", "Hitachi", "parallel", "lcd_char", {"cols": 20, "rows": 4}, hd, renode_class="HD44780", library="LiquidCrystal", webots=("Display", {"width": 100, "height": 32}), wokwi="wokwi-lcd2004"),
        d("lcd-2004-i2c", "LCD 2004 with I2C backpack (PCF8574)", "Hitachi", "i2c", "lcd_char", {"cols": 20, "rows": 4}, renode_class="HD44780", library="LiquidCrystal I2C", webots=("Display", {"width": 100, "height": 32})),
        d("oled-096-ssd1306", "OLED 0.96 in 128 x 64 (SSD1306)", "Solomon Systech", "i2c", "oled", renode_class="SSD1306", library="Adafruit SSD1306", webots=("Display", {"width": 128, "height": 64}), wokwi="board-ssd1306"),
        d("oled-091-ssd1306", "OLED 0.91 in 128 x 32 (SSD1306)", "Solomon Systech", "i2c", "oled", {"length": 38, "width": 12, "screen": (23, 6)}, renode_class="SSD1306", library="Adafruit SSD1306", webots=("Display", {"width": 128, "height": 32})),
        d("oled-223-ssd1305", "OLED 2.23 in 128 x 32 (SSD1305, UG-2832ALBC / PG-2832ALBC)", "Solomon Systech", "spi", "oled", {"length": 62, "width": 24, "screen": (55.01, 13.1)}, renode_class="SSD1305", library="Adafruit SSD1305", webots=("Display", {"width": 128, "height": 32})),
        d("oled-13-sh1106", "OLED 1.3 in 128 x 64 (SH1106)", "Sino Wealth", "i2c", "oled", {"length": 35.4, "width": 33.5, "screen": (30, 15)}, renode_class="SH1106", library="U8g2", webots=("Display", {"width": 128, "height": 64})),
        d("oled-112-sh1107", "OLED 1.12 in 128 x 128 (SH1107)", "Sino Wealth", "i2c", "oled", {"length": 35, "width": 35, "screen": (20.1, 20.1)}, renode_class="SH1107", library="Adafruit SH110X", webots=("Display", {"width": 128, "height": 128})),
        d("oled-13-sh1107-featherwing", "OLED FeatherWing 1.3 in 128 x 64 (SH1107)", "Adafruit", "i2c", "oled", {"length": 51, "width": 23, "screen": (29.4, 14.7)}, renode_class="SH1107", library="Adafruit SH110X", webots=("Display", {"width": 128, "height": 64})),
        d("oled-15-ssd1327", "OLED 1.5 in 128 x 128 greyscale (SSD1327)", "Solomon Systech", "i2c", "oled", {"length": 44, "width": 37, "screen": (27, 27)}, renode_class="SSD1327", library="Adafruit SSD1327", webots=("Display", {"width": 128, "height": 128})),
        d("oled-095-ssd1331", "OLED 0.95 in RGB 96 x 64 (SSD1331)", "Solomon Systech", "spi", "oled", {"length": 31, "width": 22, "screen": (20.1, 13.4)}, pins=["GND", "VCC", "SCL", "SDA", "RES", "DC", "CS"], renode_class="SSD1331", library="Adafruit SSD1331 OLED Driver Library for Arduino", webots=("Display", {"width": 96, "height": 64})),
        d("amoled-191-rm67162", "AMOLED 1.91 in 240 x 536 (RM67162, QSPI)", "Raydium", "qspi", "oled", {"length": 52, "width": 27, "screen": (44.27, 19.82)}, pins=["CS", "SCK", "D0", "D1", "D2", "D3", "RST", "TE"], renode_class="RM67162"),
        d("tft-18-st7735", "TFT 1.8 in 128 x 160 (ST7735)", "Sitronix", "spi", "tft", {"length": 58, "width": 34.5, "screen": (35, 28)}, renode_class="Video.MipiTftPanel", library="Adafruit ST7735 and ST7789 Library", webots=("Display", {"width": 160, "height": 128})),
        d("tft-13-st7789", "TFT 1.3 in 240 x 240 IPS (ST7789)", "Sitronix", "spi", "tft", {"length": 39, "width": 28, "screen": (23.4, 23.4), "color": BLUE, "pins": 7}, renode_class="Video.MipiTftPanel", library="Adafruit ST7735 and ST7789 Library", webots=("Display", {"width": 240, "height": 240})),
        d("tft-24-ili9341", "TFT 2.4 in 240 x 320 (ILI9341)", "Ilitek", "spi", "tft", {"length": 77, "width": 42.7, "screen": (49, 36.7), "pins": 9}, renode_class="Video.ILI9341", library="Adafruit ILI9341", webots=("Display", {"width": 320, "height": 240}), wokwi="wokwi-ili9341"),
        d("tft-28-ili9341-touch", "TFT 2.8 in 240 x 320 touch (ILI9341 + XPT2046)", "Ilitek", "spi", "tft", {"length": 86, "width": 50, "screen": (57.6, 43.2), "pins": 14}, renode_class="Video.ILI9341", library="Adafruit ILI9341", webots=("Display", {"width": 320, "height": 240})),
        d("tft-35-ili9488", "TFT 3.5 in 320 x 480 (ILI9488)", "Ilitek", "spi", "tft", {"length": 98, "width": 56, "screen": (73.4, 49), "pins": 14}, renode_class="Video.MipiTftPanel", library="TFT_eSPI", webots=("Display", {"width": 480, "height": 320})),
        d("tft-24-shield", "TFT 2.4 in touch shield for UNO (parallel)", GEN, "parallel", "shield", {"color": RED, "top": [box(60, 4, 43, 0, 10, 0, WHITE), box(49, 0.2, 36.7, 0, 14, 0, "#0b0f14", e=True)]}, ["LCD_RD", "LCD_WR", "LCD_RS", "LCD_CS", "LCD_RST"] + [f"LCD_D{i}" for i in range(8)], library="MCUFRIEND_kbv", webots=("Display", {"width": 320, "height": 240})),
        d("nokia-5110", "Nokia 5110 LCD 84 x 48 (PCD8544)", "Philips", "spi", "tft", {"length": 45, "width": 43, "screen": (36, 26), "color": BLUE}, ["RST", "CE", "DC", "DIN", "CLK", "VCC", "BL", "GND"], library="Adafruit PCD8544 Nokia 5110 LCD library", webots=("Display", {"width": 84, "height": 48})),
        d("lcd-12864-st7920", "Graphic LCD 128 x 64 (ST7920)", "Sitronix", "spi", "tft", {"length": 93, "width": 70, "screen": (72, 40), "color": GREEN, "pins": 20}, library="U8g2", webots=("Display", {"width": 128, "height": 64})),
        d("tft-22-ili9225", "TFT 2.2 in 176 x 220 (ILI9225)", "Ilitek", "spi", "tft", {"length": 60, "width": 40, "screen": (44, 35)}, renode_class="ILI9225", library="TFT_22_ILI9225", webots=("Display", {"width": 176, "height": 220})),
        d("lcd-12864-st7565", "Graphic LCD 128 x 64 (ST7565)", "Sitronix", "spi", "oled", {"length": 60, "width": 42, "screen": (52, 30)}, renode_class="ST7565", library="U8g2", webots=("Display", {"width": 128, "height": 64})),
        d("lcd-12864-st7567", "Graphic LCD 128 x 64 (ST7567, SPI)", "Sitronix", "spi", "oled", {"length": 60, "width": 42, "screen": (52, 30)}, renode_class="ST7567", library="U8g2", webots=("Display", {"width": 128, "height": 64})),
        d("lcd-12864-st7567-i2c", "Graphic LCD 128 x 64 (ST7567A/S, I2C 0x3C/0x3F)", "Sitronix", "i2c", "oled", {"length": 60, "width": 42, "screen": (52, 30)}, renode_class="ST7567", library="U8g2", webots=("Display", {"width": 128, "height": 64})),
        d("tft-7-ra8875", "TFT 7 in 800 x 480 with RA8875 driver board", "RAiO", "spi", "tft", {"length": 165, "width": 100, "screen": (154, 86)}, renode_class="RA8875", library="Adafruit RA8875", webots=("Display", {"width": 800, "height": 480})),
        d("tft-7-ssd1963", "TFT 7 in 800 x 480 (SSD1963, 8080 parallel)", "Solomon Systech", "parallel", "tft", {"length": 165, "width": 107, "screen": (154, 86)}, renode_class="SSD1963", library="UTFT", webots=("Display", {"width": 800, "height": 480})),
        d("tft-7-rgb-st7262", "TFT 7 in 800 x 480 RGB panel (ST7262)", "Sitronix", "parallel", "tft", {"length": 165, "width": 100, "screen": (154, 86)}, renode_class="ST7262", webots=("Display", {"width": 800, "height": 480})),
        d("epaper-29", "E-paper 2.9 in 296 x 128 V2 (SSD1680)", "Waveshare", "spi", "epaper", {"length": 89.5, "width": 38, "screen": (66.89, 29.06), "color": BLACK_PCB}, ["VCC", "GND", "DIN", "CLK", "CS", "DC", "RST", "BUSY"], renode_class="SSD168x", library="GxEPD2", webots=("Display", {"width": 296, "height": 128})),
        d("epaper-154", "E-paper 1.54 in 200 x 200 V2 (SSD1681)", "Waveshare", "spi", "epaper", {"length": 48, "width": 33, "screen": (27.6, 27.6), "color": BLACK_PCB, "x": 4}, ["VCC", "GND", "DIN", "CLK", "CS", "DC", "RST", "BUSY"], renode_class="SSD168x", library="GxEPD2", webots=("Display", {"width": 200, "height": 200})),
        d("tm1637-4digit", "TM1637 four-digit seven-segment display", "Titan Micro", "gpio_serial", "seven_segment", pins=["CLK", "DIO", "VCC", "GND"], renode_class="TM1637", library="TM1637Display", wokwi="wokwi-tm1637-7segment"),
        d("seven-segment-1digit", "Seven-segment display, one digit", GEN, "gpio", "module", {"length": 19, "width": 12.6, "color": "#1a1a1c", "pins": 0, "chip": None, "thick": 8, "top": [box(8, 0.3, 12, 0, 8, 0, "#c81818", e=True, r=[0, 90, 0])]}, list("ABCDEFG") + ["DP", "COM"], library="SevSeg", wokwi="wokwi-7segment"),
        d("max7219-matrix-8x8", "MAX7219 8 x 8 LED matrix module", "Analog Devices", "spi", "matrix8x8", pins=["VCC", "GND", "DIN", "CS", "CLK"], renode_class="MAX7219", library="MD_MAX72XX", wokwi="wokwi-max7219-matrix"),
        d("max7219-matrix-4in1", "MAX7219 32 x 8 LED matrix (FC-16, four modules)", "Analog Devices", "spi", "module", {"length": 128, "width": 32, "color": "#12306b", "pins": 5, "chip": None, "top": [box(126, 6.5, 32, 0, 1.6, 0, "#151515")]}, ["VCC", "GND", "DIN", "CS", "CLK"], renode_class="MAX7219", library="MD_Parola"),
        d("led-matrix-8x8", "LED matrix 8 x 8 (1588BS)", GEN, "gpio", "matrix8x8", {"driver": False}, [f"R{i}" for i in range(1, 9)] + [f"C{i}" for i in range(1, 9)]),
        d("ht16k33-backpack", "HT16K33 seven-segment backpack 0.56 in", "Holtek", "i2c", "seven_segment", library="Adafruit LED Backpack Library"),
        d("tm1638-led-key", "TM1638 LED & KEY board, 8 digits, 8 LEDs, 8 buttons", "Titan Micro", "gpio_serial", "module", {"length": 76, "width": 50, "color": "#12306b", "pins": 5, "chip": None}, ["VCC", "GND", "STB", "CLK", "DIO"], renode_class="TM1638", library="TM1638plus"),
        d("is31fl3731-charlieplex-16x9", "IS31FL3731 CharliePlex LED matrix 16 x 9", "Lumissil (ISSI)", "i2c", "module", {"length": 42, "width": 27}, renode_class="IS31FL3731", library="Adafruit IS31FL3731 Library"),
        d("is31fl3731-charliewing-15x7", "IS31FL3731 CharlieWing 15 x 7 (Feather)", "Adafruit", "i2c", "module", {"length": 51, "width": 23}, renode_class="IS31FL3731", library="Adafruit IS31FL3731 Library"),
        d("ht1621-lcd-6digit", "HT1621 6-digit segment LCD module (2.4 in)", "Holtek", "gpio_serial", "module", {"length": 60, "width": 32, "color": "#12306b", "pins": 5, "chip": None}, ["CS", "WR", "DATA", "GND", "VCC"], renode_class="HT1621", library="HT1621"),
        d("neopixel-ring-16", "NeoPixel ring, 16 LEDs (WS2812B)", "Worldsemi", "gpio_serial", "neopixel_ring", pins=["VCC", "GND", "DIN", "DOUT"], renode_class="WS2812", library="Adafruit NeoPixel", wokwi="wokwi-led-ring"),
        d("neopixel-ring-12", "NeoPixel ring, 12 LEDs (WS2812B)", "Worldsemi", "gpio_serial", "neopixel_ring", {"count": 12, "diameter": 37}, ["VCC", "GND", "DIN", "DOUT"], renode_class="WS2812", library="Adafruit NeoPixel"),
        d("neopixel-ring-24", "NeoPixel ring, 24 LEDs (WS2812B)", "Worldsemi", "gpio_serial", "neopixel_ring", {"count": 24, "diameter": 66}, ["VCC", "GND", "DIN", "DOUT"], renode_class="WS2812", library="Adafruit NeoPixel"),
        d("neopixel-stick-8", "NeoPixel stick, 8 LEDs (WS2812B)", "Worldsemi", "gpio_serial", "neopixel_strip", pins=["VCC", "GND", "DIN", "DOUT"], renode_class="WS2812", library="Adafruit NeoPixel", wokwi="wokwi-neopixel"),
        d("neopixel-strip-30", "NeoPixel strip, 30 LEDs (WS2812B)", "Worldsemi", "gpio_serial", "neopixel_strip", {"count": 30}, ["VCC", "GND", "DIN"], renode_class="WS2812", library="FastLED"),
        d("dotstar-strip-30", "DotStar strip, 30 LEDs (APA102)", "APA Electronic", "spi", "neopixel_strip", {"count": 30}, ["VCC", "GND", "DI", "CI"], renode_class="APA102", library="FastLED"),
        # popular parts batch 3: grey OLEDs, graphic and reflective LCDs, e-paper (module outlines typical values, not from data sheets)
        d("oled-312-ssd1322", "OLED 3.12 in 256 x 64 grey (SSD1322)", "Solomon Systech", "spi", "oled", {"length": 88, "width": 28, "screen": (76.78, 19.18)}, renode_class="SSD1322", library="U8g2", webots=("Display", {"width": 256, "height": 64})),
        d("oled-27-ssd1325", "OLED 2.7 in 128 x 64 grey (SSD1325)", "Solomon Systech", "spi", "oled", {"length": 74, "width": 42, "screen": (61.4, 30.7)}, renode_class="SSD1325", library="U8g2", webots=("Display", {"width": 128, "height": 64})),
        d("oled-312-ssd1362", "OLED 3.12 in 256 x 64 grey (SSD1362)", "Solomon Systech", "spi", "oled", {"length": 88, "width": 28, "screen": (76.78, 19.18)}, renode_class="SSD1362", library="U8g2", webots=("Display", {"width": 256, "height": 64})),
        d("oled-208-sh1122", "OLED 2.08 in 256 x 64 grey (SH1122)", "Sino Wealth", "spi", "oled", {"length": 66, "width": 22, "screen": (53.7, 13.4)}, renode_class="SH1122", library="U8g2", webots=("Display", {"width": 256, "height": 64})),
        d("lcd-19264-uc1609", "Graphic LCD 192 x 64 (UC1609)", "UltraChip", "spi", "oled", {"length": 70, "width": 32, "screen": (60.0, 20.0)}, renode_class="UC1609", library="U8g2", webots=("Display", {"width": 192, "height": 64})),
        d("lcd-256128-st75256", "Graphic LCD 256 x 128 (ST75256, JLX256128)", "Sitronix", "spi", "oled", {"length": 88, "width": 52, "screen": (72.0, 36.0)}, renode_class="ST75256", library="U8g2", webots=("Display", {"width": 256, "height": 128})),
        d("lcd-168384-st7305", "Reflective LCD 2.9 in 168 x 384 (ST7305)", "Sitronix", "spi", "oled", {"length": 36, "width": 79, "screen": (26.0, 59.4)}, renode_class="ST7305", library="U8g2", webots=("Display", {"width": 168, "height": 384})),
        d("lcd-12864-ks0108", "Graphic LCD 128 x 64 (KS0108, parallel)", "Samsung", "parallel", "oled", {"length": 93, "width": 70, "screen": (72.0, 40.0)}, renode_class="KS0108", library="U8g2", webots=("Display", {"width": 128, "height": 64})),
        d("lcd-128-ls013b7dh03", "Sharp memory LCD 1.28 in 128 x 128 (LS013B7DH03)", "Sharp", "spi", "oled", {"length": 33, "width": 27, "screen": (23.0, 23.0)}, renode_class="SharpMemoryLcd", library="U8g2", webots=("Display", {"width": 128, "height": 128})),
        d("lcd-27-ls027b7dh01", "Sharp memory LCD 2.7 in 400 x 240 (LS027B7DH01)", "Sharp", "spi", "oled", {"length": 70, "width": 45, "screen": (58.8, 35.28)}, renode_class="SharpMemoryLcd", library="U8g2", webots=("Display", {"width": 400, "height": 240})),
        d("epaper-397-ssd1677", "E-paper 3.97 in 800 x 480 (SSD1677)", "Good Display", "spi", "epaper", {"length": 96, "width": 60, "screen": (86.4, 51.84), "color": BLACK_PCB}, ["VCC", "GND", "DIN", "CLK", "CS", "DC", "RST", "BUSY"], renode_class="SSD1677", library="GxEPD2", webots=("Display", {"width": 800, "height": 480})),
        d("epaper-103-it8951", "E-paper HAT 10.3 in 1872 x 1404 (IT8951)", "Waveshare", "spi", "epaper", {"length": 216, "width": 174, "screen": (209.0, 156.8), "color": BLACK_PCB}, ["5V", "GND", "MISO", "MOSI", "SCK", "CS", "RST", "HRDY"], renode_class="IT8951", webots=("Display", {"width": 1872, "height": 1404})),
        # segment and LED drivers, HUB75 panels, QSPI AMOLED / LCD panels (sizes from the diagonals, approximate)
        d("tm1640-16digit", "TM1640 16-digit LED display module", "Titan Micro", "gpio_serial", "module", {"length": 96, "width": 22, "pins": 4}, ["VCC", "GND", "DIN", "SCLK"], renode_class="TM1640"),
        d("tm1640-matrix-8x16", "TM1640 8 x 16 LED matrix module", "Titan Micro", "gpio_serial", "module", {"length": 64, "width": 32, "pins": 4, "chip": None}, ["VCC", "GND", "DIN", "SCLK"], renode_class="TM1640"),
        d("tm1650-4digit-keys", "TM1650 4-digit LED display with keys", "Titan Micro", "gpio_serial", "module", {"length": 50, "width": 19, "pins": 4}, ["VCC", "GND", "SDA", "SCL"], renode_class="TM1650"),
        d("tm1621-lcd-6digit", "TM1621 6-digit segment LCD module", "Titan Micro", "gpio_serial", "module", {"length": 60, "width": 32, "pins": 5}, ["CS", "WR", "DATA", "GND", "VCC"], renode_class="TM1621", library="HT1621"),
        d("hub75-p4-32x16", "RGB LED matrix panel P4 32 x 16 (HUB75, 1/8 scan)", GEN, "hub75", "module", {"length": 128, "width": 64, "color": BLACK_PCB, "pins": 0, "chip": None}, ["R1", "G1", "B1", "R2", "G2", "B2", "A", "B", "C", "D", "CLK", "LAT", "OE", "GND"], renode_class="Hub75Panel"),
        d("hub75-p3-64x32", "RGB LED matrix panel P3 64 x 32 (HUB75, 1/16 scan)", GEN, "hub75", "module", {"length": 192, "width": 96, "color": BLACK_PCB, "pins": 0, "chip": None}, ["R1", "G1", "B1", "R2", "G2", "B2", "A", "B", "C", "D", "E", "CLK", "LAT", "OE", "GND"], renode_class="Hub75Panel"),
        d("amoled-143-co5300", "AMOLED 1.43 in 466 x 466 (CO5300, QSPI)", "Chipone", "qspi", "round_lcd", {"d": 42, "screen": 36.3}, pins=["CS", "SCK", "D0", "D1", "D2", "D3", "RST", "TE"], renode_class="CO5300"),
        d("amoled-18-sh8601", "AMOLED 1.8 in 368 x 448 (SH8601, QSPI)", "Sino Wealth", "qspi", "oled", {"length": 36, "width": 44, "screen": (29.02, 35.33)}, pins=["CS", "SCK", "D0", "D1", "D2", "D3", "RST", "TE"], renode_class="SH8601"),
        d("amoled-241-rm690b0", "AMOLED 2.41 in 450 x 600 (RM690B0, QSPI)", "Raydium", "qspi", "oled", {"length": 42, "width": 56, "screen": (36.72, 48.96)}, pins=["CS", "SCK", "D0", "D1", "D2", "D3", "RST", "TE"], renode_class="RM690B0"),
        d("lcd-round-18-st77916", "Round LCD 1.8 in 360 x 360 (ST77916, QSPI)", "Sitronix", "qspi", "round_lcd", {"d": 52, "screen": 45.72}, pins=["CS", "SCK", "D0", "D1", "D2", "D3", "RST", "BL"], renode_class="ST77916"),
        d("lcd-43-nv3041a", "LCD 4.3 in 480 x 272 (NV3041A, QSPI)", "NewVision", "qspi", "tft", {"length": 105, "width": 67, "screen": (95.04, 53.86), "pins": 8}, pins=["CS", "SCK", "D0", "D1", "D2", "D3", "RST", "BL"], renode_class="NV3041A"),
        d("lcd-35-axs15231b", "LCD 3.5 in 320 x 480 with touch (AXS15231B, QSPI + I2C)", "AXS", "qspi", "tft", {"length": 60, "width": 85, "screen": (48.96, 73.44), "pins": 8}, pins=["CS", "SCK", "D0", "D1", "D2", "D3", "RST", "BL", "SDA", "SCL", "INT"], renode_class="AXS15231B"),
        d("lcd-round-146-spd2010", "Round LCD 1.46 in 412 x 412 (SPD2010, QSPI)", "Solomon Systech", "qspi", "round_lcd", {"d": 44, "screen": 37.08}, pins=["CS", "SCK", "D0", "D1", "D2", "D3", "RST", "BL"], renode_class="SPD2010"),
        d("dotstar-sk9822-strip-30", "SK9822 strip, 30 LEDs", "Opsco", "spi", "neopixel_strip", {"count": 30}, ["VCC", "GND", "DI", "CI"], renode_class="SK9822", library="FastLED"),
        d("neopixel-matrix-8x8", "NeoPixel matrix 8 x 8 (WS2812B)", "Worldsemi", "gpio_serial", "module", {"length": 65, "width": 65, "color": BLACK_PCB, "pins": 0, "chip": None, "top": [box(5, 1.5, 5, -28 + 8 * i, 1.6, -28 + 8 * j, WHITE, e=True, px=8 * j + i) for j in range(8) for i in range(8)]}, ["VCC", "GND", "DIN", "DOUT"], renode_class="WS2812", library="Adafruit NeoMatrix"),
        d("led-5mm-red", "LED 5 mm red", GEN, "gpio", "led", pins=["A", "C"], webots=("LED", {"color": "1 0 0"}), wokwi="wokwi-led"),
        d("led-5mm-green", "LED 5 mm green", GEN, "gpio", "led", {"color": "#22b84a"}, ["A", "C"], webots=("LED", {"color": "0 1 0"})),
        d("led-5mm-blue", "LED 5 mm blue", GEN, "gpio", "led", {"color": "#2a60e8"}, ["A", "C"], webots=("LED", {"color": "0 0 1"})),
        d("led-5mm-yellow", "LED 5 mm yellow", GEN, "gpio", "led", {"color": "#e8c820"}, ["A", "C"], webots=("LED", {"color": "1 1 0"})),
        d("led-5mm-white", "LED 5 mm white", GEN, "gpio", "led", {"color": "#f4f4ee"}, ["A", "C"], webots=("LED", {"color": "1 1 1"})),
        d("led-rgb-5mm", "RGB LED 5 mm, common cathode", GEN, "gpio_pwm", "led", {"color": "#f0f0f0"}, ["R", "COM", "G", "B"], webots=("LED", {"color": "1 0 0, 0 1 0, 0 0 1"}), wokwi="wokwi-rgb-led"),
        d("led-bar-10", "LED bar graph, 10 segments", GEN, "gpio", "module", {"length": 25.4, "width": 10.2, "color": "#1a1a1c", "pins": 0, "chip": None, "thick": 8, "top": [box(1.8, 0.3, 5, -11.4 + 2.54 * i, 8, 0, "#e02020", e=True) for i in range(10)]}, [f"A{i}" for i in range(1, 11)] + [f"C{i}" for i in range(1, 11)], wokwi="wokwi-led-bar-graph"),
        d("traffic-light-module", "Traffic light LED module", GEN, "gpio", "module", {"length": 56, "width": 21, "color": BLACK_PCB, "pins": 4, "chip": None, "top": [cyl(8, 6, x, 1.6, 0, c, e=True) for x, c in ((18, "#e02020"), (6, "#e8c820"), (-6, "#22b84a"))]}, ["GND", "R", "Y", "G"], webots=("LED", {"color": "1 0 0"})),
    ]


def _actuators() -> list[dict[str, Any]]:
    a = lambda i, m, v, bus, shape_name, args=None, pins=None, **k: _p(i, "actuator", m, v, bus, shape_name, args, pins or ["VCC", "GND", "SIG"], **k)  # noqa: E731
    srv = ["GND", "V+", "PWM"]
    drv = lambda color, length=20.3, width=15.2: {"length": length, "width": width, "color": color, "pins": 0, "top": [box(8, 2, 8, 0, 1.6, 0, CHIP)] + [box(length - 1, 2.5, 2.54, 0, -2.5, z, HEADER) for z in (width / 2 - 1.3, -width / 2 + 1.3)]}  # noqa: E731
    return [
        a("servo-sg90", "SG90 micro servo", "Tower Pro", "gpio_pwm", "servo", pins=srv, renode_class="Servo", library="Servo", webots=("RotationalMotor", {"min": -1.5708, "max": 1.5708, "torque": 0.18, "velocity": 10.5}), wokwi="wokwi-servo"),
        a("servo-mg90s", "MG90S metal gear micro servo", "Tower Pro", "gpio_pwm", "servo", {"color": "#30343a"}, srv, renode_class="Servo", library="Servo", webots=("RotationalMotor", {"min": -1.5708, "max": 1.5708, "torque": 0.22, "velocity": 10.5})),
        a("servo-mg996r", "MG996R standard servo", "Tower Pro", "gpio_pwm", "servo", {"length": 40.7, "width": 19.7, "height": 37, "color": "#1a1a1c", "horn": 40}, srv, renode_class="Servo", library="Servo", webots=("RotationalMotor", {"min": -1.5708, "max": 1.5708, "torque": 1.08, "velocity": 6.2})),
        a("servo-ds3218", "DS3218 20 kg digital servo", "DSServo", "gpio_pwm", "servo", {"length": 40, "width": 20, "height": 38.5, "color": "#151515", "horn": 40}, srv, renode_class="Servo", library="Servo", webots=("RotationalMotor", {"min": -2.356, "max": 2.356, "torque": 2.1, "velocity": 6.5})),
        a("servo-continuous-fs90r", "FS90R continuous rotation servo", "Feetech", "gpio_pwm", "servo", {"color": "#30343a"}, srv, renode_class="Servo", library="Servo", webots=("RotationalMotor", {"torque": 0.15, "velocity": 13.6})),
        a("dynamixel-xl430-w250", "ROBOTIS DYNAMIXEL XL430-W250 smart servo", "ROBOTIS", "uart", "servo", {"length": 34, "width": 28.5, "height": 46.5, "color": "#1a1a1c", "horn": 24}, ["GND", "VDD", "DATA"], renode_class="DynamixelXL430", library="Dynamixel2Arduino", webots=("RotationalMotor", {"torque": 1.5, "velocity": 6.39})),
        a("feetech-sts3215", "Feetech STS3215 serial bus servo", "Feetech", "uart", "servo", {"length": 45, "width": 24, "height": 35, "color": "#1a1a1c", "horn": 24}, ["GND", "VCC", "DATA"], renode_class="FeetechSTS3215", webots=("RotationalMotor", {"velocity": 4.71})),
        a("waveshare-st3215", "Waveshare ST3215 serial bus servo (30 kg.cm, 12 V)", "Waveshare", "uart", "servo", {"length": 45, "width": 24, "height": 35, "color": "#1a1a1c", "horn": 24}, ["GND", "VCC", "DATA"], renode_class="FeetechSTS3215", webots=("RotationalMotor", {"velocity": 4.71})),
        a("hiwonder-lx16a", "Hiwonder LX-16A serial bus servo", "Hiwonder", "uart", "servo", {"length": 45, "width": 24, "height": 36, "color": "#1a1a1c", "horn": 24}, ["GND", "VCC", "DATA"], renode_class="LX16A", library="LX16A"),
        a("maestro-micro-6", "Micro Maestro 6-channel servo controller, Pololu", "Pololu", "uart", "module", {"length": 27.9, "width": 21.6, "pins": 9}, ["GND", "VIN", "TX", "RX", "RST"], renode_class="PololuMaestro", library="PololuMaestro"),
        a("maestro-mini-12", "Mini Maestro 12-channel servo controller, Pololu", "Pololu", "uart", "module", {"length": 35.6, "width": 27.9, "pins": 9}, ["GND", "VIN", "TX", "RX", "RST"], renode_class="PololuMaestro", library="PololuMaestro"),
        a("roboclaw-2x15a", "Basicmicro RoboClaw 2x15A motor controller", "Basicmicro", "uart", "module", {"length": 76, "width": 51, "pins": 10}, ["S1", "S2", "GND", "M1A", "M1B", "M2A", "M2B", "B+", "B-"], renode_class="RoboClaw"),
        a("odrive-v36", "ODrive v3.6 dual BLDC controller", "ODrive Robotics", "uart", "module", {"length": 140, "width": 50, "pins": 8}, ["GPIO1", "GPIO2", "GND", "M0", "M1"], renode_class="ODrive", library="ODriveArduino"),
        a("dc-motor-130", "DC motor, 130 size (3 to 6 V)", GEN, "gpio_pwm", "dc_motor", {"d": 20, "length": 25}, ["+", "-"], renode_class="HBridgeMotor", webots=("RotationalMotor", {"torque": 0.002, "velocity": 1000})),
        a("dc-gear-motor-tt", "TT gear motor with wheel shaft (1:48)", GEN, "gpio_pwm", "tt_motor", pins=["+", "-"], renode_class="HBridgeMotor", webots=("RotationalMotor", {"torque": 0.08, "velocity": 21})),
        a("dc-gear-motor-n20", "N20 micro metal gear motor", "Pololu", "gpio_pwm", "dc_motor", {"d": 12, "length": 24, "shaft": 3}, ["+", "-"], renode_class="HBridgeMotor", webots=("RotationalMotor", {"torque": 0.03, "velocity": 31})),
        a("dc-gear-motor-jgb37", "JGB37-520 gear motor with encoder", GEN, "gpio_pwm", "dc_motor", {"d": 37, "length": 55, "shaft": 6}, ["M+", "M-", "ENC_VCC", "ENC_GND", "ENC_A", "ENC_B"], renode_class="HBridgeMotor", webots=("RotationalMotor", {"torque": 0.6, "velocity": 34})),
        a("vibration-motor-module", "Coin vibration motor module", GEN, "gpio", "module", {"length": 22, "width": 20, "color": BLUE, "pins": 3, "chip": None, "top": [cyl(10, 2.7, 4, 1.6, 0, METAL)]}, renode_class="Relay"),
        a("drv2605l-haptic", "DRV2605L haptic motor driver breakout", "Texas Instruments", "i2c", "module", {"length": 25.8, "width": 17.8, "color": PURPLE, "pins": 7}, I2C + ["IN", "+", "-"], renode_class="DRV2605", library="Adafruit DRV2605 Library"),
        a("stepper-28byj48", "28BYJ-48 geared stepper", GEN, "gpio", "gear_stepper", pins=["IN1", "IN2", "IN3", "IN4", "5V"], renode_class="UnipolarStepper", library="Stepper", webots=("RotationalMotor", {"torque": 0.034, "velocity": 1.6})),
        a("uln2003-driver", "ULN2003 stepper driver board", "Texas Instruments", "gpio", "module", {"length": 35, "width": 32, "color": GREEN, "pins": 4, "chip": (19, 4, 7)}, ["IN1", "IN2", "IN3", "IN4", "+", "-"], renode_class="UnipolarStepper", library="Stepper"),
        a("stepper-nema17", "NEMA 17 stepper (17HS4401)", GEN, "step_dir", "nema", pins=["A+", "A-", "B+", "B-"], renode_class="StepDirDriver", library="AccelStepper", webots=("RotationalMotor", {"torque": 0.4, "velocity": 31}), wokwi="wokwi-stepper-motor"),
        a("stepper-nema23", "NEMA 23 stepper (23HS5628)", GEN, "step_dir", "nema", {"size": 56.4, "length": 56, "shaft": 6.35}, ["A+", "A-", "B+", "B-"], renode_class="StepDirDriver", library="AccelStepper", webots=("RotationalMotor", {"torque": 1.26, "velocity": 20})),
        a("a4988-driver", "A4988 stepper driver carrier", "Allegro", "step_dir", "module", drv(RED), ["EN", "MS1", "MS2", "MS3", "RST", "SLP", "STEP", "DIR", "VMOT", "GND", "2B", "2A", "1A", "1B", "VDD"], renode_class="StepDirDriver", library="AccelStepper", wokwi="wokwi-a4988"),
        a("drv8825-driver", "DRV8825 stepper driver carrier", "Texas Instruments", "step_dir", "module", drv(PURPLE), ["EN", "M0", "M1", "M2", "RST", "SLP", "STEP", "DIR", "VMOT", "GND", "B2", "B1", "A1", "A2", "FLT"], renode_class="StepDirDriver", library="AccelStepper"),
        a("tmc2209-driver", "TMC2209 silent stepper driver", "Trinamic", "step_dir", "module", drv(BLACK_PCB), ["EN", "MS1", "MS2", "PDN", "UART", "STEP", "DIR", "VM", "GND", "A2", "A1", "B1", "B2", "VIO"], renode_class="StepDirDriver", library="TMCStepper"),
        a("l298n-module", "L298N dual H-bridge module", "STMicroelectronics", "gpio_pwm", "l298", pins=["ENA", "IN1", "IN2", "IN3", "IN4", "ENB", "12V", "GND", "5V", "OUT1", "OUT2", "OUT3", "OUT4"], renode_class="HBridgeMotor"),
        a("l293d-ic", "L293D quad half-H driver (DIP-16)", "Texas Instruments", "gpio_pwm", "module", {"length": 19.3, "width": 6.4, "color": CHIP, "pins": 0, "chip": None, "thick": 3.3, "top": [box(18, 3, 0.4, 0, -3, z, METAL) for z in (-3.8, 3.8)]}, ["EN1", "IN1", "OUT1", "GND", "GND", "OUT2", "IN2", "VS", "EN2", "IN3", "OUT3", "GND", "GND", "OUT4", "IN4", "VSS"], renode_class="HBridgeMotor"),
        a("tb6612fng-breakout", "TB6612FNG dual motor driver breakout", "Toshiba", "gpio_pwm", "module", drv(RED, 20.5, 20.5), ["PWMA", "AIN2", "AIN1", "STBY", "BIN1", "BIN2", "PWMB", "GND", "VM", "VCC", "AO1", "AO2", "BO2", "BO1"], renode_class="HBridgeMotor"),
        a("drv8833-breakout", "DRV8833 dual motor driver breakout", "Texas Instruments", "gpio_pwm", "module", drv(PURPLE, 18.5, 16), ["IN1", "IN2", "IN3", "IN4", "SLP", "FLT", "VM", "GND", "OUT1", "OUT2", "OUT3", "OUT4"], renode_class="HBridgeMotor"),
        a("bts7960-driver", "BTS7960 43 A H-bridge module", "Infineon", "gpio_pwm", "module", {"length": 50, "width": 50, "color": BLUE, "pins": 8, "chip": None, "top": [box(40, 28, 44, 4, -28, 0, METAL)]}, ["RPWM", "LPWM", "R_EN", "L_EN", "R_IS", "L_IS", "VCC", "GND"], renode_class="HBridgeMotor"),
        a("drv8313-module", "DRV8313 triple half-bridge BLDC driver", "Texas Instruments", "gpio_pwm", "module", drv(RED, 25, 20), ["IN1", "IN2", "IN3", "EN1", "EN2", "EN3", "nSLEEP", "nRESET", "nFAULT", "VM", "GND", "OUT1", "OUT2", "OUT3"], renode_class="TripleHalfBridge", library="Simple FOC"),
        a("simplefoc-shield-v2", "SimpleFOC Shield v2 (L6234, INA240 current sense)", "SimpleFOC", "gpio_pwm", "module", drv(BLUE, 68, 53), ["PWM A (9/10)", "PWM B (3/5)", "PWM C (6/11/13)", "EN (7/8)", "CS A (A0/A1)", "CS B (A2/A3)", "ENC A", "ENC B", "ENC I", "VIN", "GND", "M1", "M2", "M3"], renode_class="TripleHalfBridge", library="Simple FOC"),
        a("drv8302-board", "DRV8302 3-phase gate driver board", "Texas Instruments", "gpio_pwm", "module", drv(RED, 60, 45), ["INH_A", "INL_A", "INH_B", "INL_B", "INH_C", "INL_C", "EN_GATE", "M_PWM", "M_OC", "GAIN", "OC_ADJ", "DC_CAL", "nFAULT", "nOCTW", "SO1", "SO2", "PVDD", "GND", "A", "B", "C"], renode_class="DRV8302", library="Simple FOC"),
        # popular parts batch 3: motor drivers (MD10C 75 x 43 mm, Pololu carriers, TMC6300-BOB 20 x 25 mm; the other board sizes typical values)
        a("md10c-driver", "MD10C 13 A DC motor driver, Cytron (PWM/DIR)", "Cytron", "gpio_pwm", "module", drv(RED, 75, 43), ["PWM", "DIR", "GND", "POWER+", "POWER-", "MOTOR A", "MOTOR B"], renode_class="BrushedDcDriver"),
        a("drv8838-carrier", "DRV8838 single brushed DC motor driver carrier (Pololu)", "Texas Instruments", "gpio_pwm", "module", drv(PURPLE, 10.2, 12.7), ["VIN", "VCC", "VM", "GND", "OUT1", "OUT2", "PHASE", "ENABLE", "SLEEP"], renode_class="BrushedDcDriver"),
        a("max14870-carrier", "MAX14870 single brushed DC motor driver carrier (Pololu)", "Analog Devices", "gpio_pwm", "module", drv(PURPLE, 12.7, 15.2), ["VIN", "GND", "M1", "M2", "DIR", "PWM", "EN", "FAULT", "SNS"], renode_class="BrushedDcDriver"),
        a("drv8301-board", "DRV8301 3-phase gate driver board (SPI)", "Texas Instruments", "spi", "module", drv(RED, 60, 45), ["nSCS", "SDI", "SDO", "SCLK", "INH_A", "INL_A", "INH_B", "INL_B", "INH_C", "INL_C", "EN_GATE", "DC_CAL", "nFAULT", "nOCTW", "SO1", "SO2", "PVDD", "GND", "A", "B", "C"], renode_class="DRV8301", library="Simple FOC"),
        a("drv8323rs-board", "DRV8323RS 3-phase smart gate driver board (SPI)", "Texas Instruments", "spi", "module", drv(RED, 55, 40), ["nSCS", "SDI", "SDO", "SCLK", "INHA", "INLA", "INHB", "INLB", "INHC", "INLC", "ENABLE", "nFAULT", "SOA", "SOB", "SOC", "VM", "GND", "A", "B", "C"], renode_class="DRV8323", library="Simple FOC"),
        a("drv8316r-board", "DRV8316R integrated 3-phase driver board (SPI)", "Texas Instruments", "spi", "module", drv(RED, 40, 35), ["nSCS", "SDI", "SDO", "SCLK", "INHA", "INLA", "INHB", "INLB", "INHC", "INLC", "nSLEEP", "DRVOFF", "nFAULT", "SOA", "SOB", "SOC", "VM", "GND", "OUTA", "OUTB", "OUTC"], renode_class="DRV8316", library="Simple FOC"),
        a("tmc6300-bob", "TMC6300-BOB low-voltage BLDC driver breakout", "Trinamic / ADI", "gpio_pwm", "module", drv(BLACK_PCB, 20, 25), ["UH", "UL", "VH", "VL", "WH", "WL", "VIO", "DIAG", "BRUV", "BRW", "VS", "GND", "U", "V", "W"], renode_class="TMC6300", library="Simple FOC"),
        a("l6234-board", "L6234 3-phase motor driver board", "STMicroelectronics", "gpio_pwm", "module", drv(BLUE, 40, 30), ["IN1", "IN2", "IN3", "EN1", "EN2", "EN3", "VS", "GND", "OUT1", "OUT2", "OUT3"], renode_class="TripleHalfBridge", library="Simple FOC"),
        a("l6470-board", "L6470 dSPIN stepper driver board (SPI motion engine)", "STMicroelectronics", "spi", "module", drv(RED, 40, 30), ["CS", "SDI", "SDO", "CK", "STBY", "BUSY", "FLAG", "SW", "STCK", "VS", "GND", "A1", "A2", "B1", "B2"], renode_class="L6470"),
        a("tpa3116d2-board", "TPA3116D2 2 x 50 W class-D amplifier board", "Texas Instruments", "analog", "module", drv(BLUE, 70, 50), ["L IN", "R IN", "GND", "SDZ", "MUTE", "FAULTZ", "PVCC", "GND", "L+", "L-", "R+", "R-"], renode_class="TPA3116D2", webots=("Speaker", {})),
        a("bldc-gimbal-motor", "BLDC gimbal motor (11 pole pairs)", GEN, "gpio_pwm", "dc_motor", {"d": 40, "length": 20}, ["A", "B", "C"], renode_class="BldcMotor", webots=("RotationalMotor", {})),
        a("pca9685-servo-driver", "PCA9685 16-channel servo driver", "NXP", "i2c", "module", {"length": 62.5, "width": 25.4, "top": [box(40, 8.5, 7.6, 0, 1.6, 6, HEADER), box(8, 10, 8, 0, 1.6, -7, "#2d7fd0")]}, I2C + ["OE", "V+"], renode_class="PCA9685", library="Adafruit PWM Servo Driver Library"),
        a("tlc5947-24ch-pwm", "TLC5947 24-channel 12-bit PWM LED driver", "Texas Instruments", "gpio_serial", "module", {"length": 36, "width": 28}, ["VCC", "GND", "DIN", "CLK", "LAT", "OE", "DOUT", "V+"], renode_class="TLC5947", library="Adafruit TLC5947"),
        a("tlc5940-16ch-pwm", "TLC5940 16-channel 12-bit PWM LED driver (DIP-28)", "Texas Instruments", "gpio_serial", "module", {"length": 36, "width": 9, "pins": 0}, ["SIN", "SCLK", "XLAT", "BLANK", "GSCLK", "VPRG", "DCPRG", "SOUT", "XERR", "VCC", "GND"], renode_class="TLC5940", library="Tlc5940"),
        # I/O expander, DAC, haptic breakouts: Adafruit's listed outlines (MCP23017, PCF8574, DRV2605L); the MCP23008 and MCP4725
        # pages list none, so they take the same 1.0 x 0.7 in board
        a("mcp23017-breakout", "MCP23017 16-bit I/O expander", "Microchip", "i2c", "module", {"length": 43, "width": 18, "pins": 8}, I2C + ["INTA", "INTB", "RST"], renode_class="MCP23017", library="Adafruit MCP23017 Arduino Library"),
        a("mcp23008-breakout", "MCP23008 8-bit I/O expander", "Microchip", "i2c", "module", {"length": 25.5, "width": 17.8, "pins": 6}, I2C + ["INT", "RST"], renode_class="MCP23017", library="Adafruit MCP23017 Arduino Library"),
        a("pcf8574-module", "PCF8574 8-bit I/O expander module", "NXP", "i2c", "module", {"length": 25.5, "width": 17.7, "color": BLUE, "pins": 4}, I2C + ["INT"], renode_class="PCF8574", library="Adafruit PCF8574"),
        a("pcf8574a-module", "PCF8574A 8-bit I/O expander module (0x38)", "NXP", "i2c", "module", {"length": 25.5, "width": 17.7, "color": BLUE, "pins": 4}, I2C + ["INT"], renode_class="PCF8574", library="Adafruit PCF8574"),
        a("mcp4725-dac", "MCP4725 12-bit DAC breakout", "Microchip", "i2c", "module", {"length": 25.5, "width": 17.8, "pins": 6}, I2C + ["A0", "VOUT"], renode_class="MCP4725", library="Adafruit MCP4725"),
        # popular parts batch 3: expanders, shift register, quad DAC (pin lists and sizes approximate)
        a("mcp23s17-chip", "MCP23S17 16-bit SPI I/O expander", "Microchip", "spi", "module", {"length": 25, "width": 18, "pins": 8}, ["SCK", "SI", "SO", "CS", "INTA", "INTB", "RST"], renode_class="MCP23S17", library="Adafruit MCP23017 Arduino Library"),
        a("pcf8575-module", "PCF8575 16-bit I/O expander module", "Texas Instruments", "i2c", "module", {"length": 30, "width": 20, "color": BLUE, "pins": 5}, I2C + ["INT"], renode_class="PCF8574", library="Adafruit PCF8574"),
        a("tca9555-module", "TCA9555 / PCA9555 16-bit I/O expander", "Texas Instruments", "i2c", "module", {"length": 30, "width": 20, "pins": 5}, I2C + ["INT"], renode_class="PCA9555"),
        a("pca9554-module", "PCA9554 / TCA9554 8-bit I/O expander", "NXP", "i2c", "module", {"length": 25, "width": 18, "pins": 5}, I2C + ["INT"], renode_class="PCA9555"),
        a("xl9535-module", "XL9535 16-bit I/O expander", "XINLUDA", "i2c", "module", {"length": 30, "width": 20, "pins": 5}, I2C + ["INT"], renode_class="PCA9555"),
        a("aw9523-breakout", "AW9523 GPIO expander and LED driver", "Awinic", "i2c", "module", {"length": 25.4, "width": 22.9, "pins": 7}, I2C + ["INT", "RST"], renode_class="AW9523", library="Adafruit AW9523"),
        a("sx1509-breakout", "SX1509 16-I/O expander with LED driver", "Semtech", "i2c", "module", {"length": 38, "width": 25, "pins": 8}, I2C + ["INT", "RST", "OSC"], renode_class="SX1509", library="SparkFun SX1509 IO Expander"),
        a("ch422g-chip", "CH422G I/O expander (8 IO + 4 OC)", "WCH", "i2c", "module", {"length": 10, "width": 6, "pins": 4}, I2C, renode_class="CH422G"),
        a("74hc164", "74HC164 8-bit serial-in parallel-out shift register", "Texas Instruments", "gpio", "module", {"length": 19, "width": 6.4, "pins": 14}, ["A", "B", "CLK", "CLR", "QA", "QB", "QC", "QD", "QE", "QF", "QG", "QH"], renode_class="ShiftRegister164"),
        a("mcp4728-dac", "MCP4728 quad 12-bit DAC breakout", "Microchip", "i2c", "module", {"length": 25.5, "width": 17.8, "pins": 8}, I2C + ["LDAC", "RDY", "VA", "VB", "VC", "VD"], renode_class="MCP4728", library="Adafruit MCP4728"),
        a("relay-1ch", "Relay module, 1 channel (SRD-05VDC)", "Songle", "gpio", "relay", pins=["VCC", "GND", "IN", "NO", "COM", "NC"], renode_class="Relay", wokwi="wokwi-relay-module"),
        a("relay-2ch", "Relay module, 2 channels", "Songle", "gpio", "relay", {"channels": 2}, ["VCC", "GND", "IN1", "IN2"], renode_class="Relay"),
        a("relay-4ch", "Relay module, 4 channels", "Songle", "gpio", "relay", {"channels": 4}, ["VCC", "GND", "IN1", "IN2", "IN3", "IN4"], renode_class="Relay"),
        a("ssr-module", "Solid-state relay module (G3MB-202P)", "Omron", "gpio", "relay", pins=["DC+", "DC-", "CH1"], renode_class="Relay"),
        a("mosfet-irf520-module", "IRF520 MOSFET driver module", "Vishay", "gpio_pwm", "module", {"length": 33.5, "width": 25.5, "color": BLACK_PCB, "pins": 3, "chip": None, "top": [box(10, 15, 4.5, 0, 1.6, 0, CHIP), box(8, 10, 10, 11, 1.6, 0, "#2d7fd0")]}, renode_class="Relay"),
        a("buzzer-active", "Active buzzer 5 V", GEN, "gpio", "buzzer", pins=["+", "-"], renode_class="Buzzer", webots=("Speaker", {})),
        a("buzzer-passive", "Passive piezo buzzer", GEN, "gpio_pwm", "buzzer", {"active": False}, ["+", "-"], renode_class="Buzzer", webots=("Speaker", {}), wokwi="wokwi-buzzer"),
        a("speaker-8ohm", "Speaker 8 ohm 0.5 W", GEN, "analog", "speaker", pins=["+", "-"], renode_class="Buzzer", webots=("Speaker", {})),
        a("dfplayer-mini", "DFPlayer Mini MP3 player", "DFRobot", "uart", "module", {"length": 20, "width": 20, "color": BLACK_PCB, "pins": 0, "top": [box(15, 2, 14, 2, 1.6, 0, METAL)]}, ["VCC", "RX", "TX", "DAC_R", "DAC_L", "SPK1", "GND", "SPK2"], renode_class="DFPlayerMini", library="DFRobotDFPlayerMini", webots=("Speaker", {})),
        a("max98357-amp", "MAX98357A I2S amplifier breakout", "Analog Devices", "i2s", "module", {"length": 19.3, "width": 17.8, "pins": 7}, ["LRC", "BCLK", "DIN", "GAIN", "SD", "GND", "VIN"], library="ESP8266Audio", webots=("Speaker", {}), renode_class="MAX98357A"),
        a("lm386-module", "LM386 audio amplifier module", "Texas Instruments", "analog", "module", drv(BLUE, 25, 20), ["VCC", "GND", "IN", "GND", "OUT+", "OUT-"], renode_class="LM386", webots=("Speaker", {})),
        a("pcm5102a-dac", "PCM5102A I2S stereo DAC module", "Texas Instruments", "i2s", "module", {"length": 32, "width": 20, "pins": 10}, ["VIN", "GND", "LCK", "DIN", "BCK", "SCK", "FLT", "DEMP", "XSMT", "FMT"], renode_class="PCM5102A", webots=("Speaker", {})),
        a("pam8403-amp", "PAM8403 stereo amplifier board", "Diodes Inc.", "analog", "module", {"length": 21, "width": 18, "color": RED, "pins": 0}, ["L", "G", "R", "5V", "GND"], renode_class="ClassDAmplifier"),
        a("water-pump-mini", "Mini submersible water pump 3 to 6 V", GEN, "gpio", "pump", pins=["+", "-"], renode_class="Relay"),
        a("peristaltic-pump", "Peristaltic dosing pump 12 V", GEN, "gpio_pwm", "pump", pins=["+", "-"], renode_class="HBridgeMotor"),
        a("solenoid-push-pull", "Push-pull solenoid 5 V", GEN, "gpio", "solenoid", pins=["+", "-"], renode_class="Relay", webots=("LinearMotor", {"min": 0, "max": 0.01, "force": 5})),
        a("solenoid-valve", "Solenoid water valve 12 V", GEN, "gpio", "pump", pins=["+", "-"], renode_class="Relay"),
        a("door-lock-solenoid", "Solenoid door lock 12 V", GEN, "gpio", "solenoid", pins=["+", "-"], renode_class="Relay", webots=("LinearMotor", {"min": 0, "max": 0.01, "force": 8})),
        a("linear-actuator-12v", "Linear actuator 12 V, 100 mm stroke", GEN, "gpio_pwm", "module", {"length": 200, "width": 40, "color": "#3a3c40", "pins": 0, "chip": None, "thick": 40, "top": [lying(20, 110, 150, 20, 0, METAL, m=True, a="slide")]}, ["+", "-"], renode_class="HBridgeMotor", webots=("LinearMotor", {"min": 0, "max": 0.1, "force": 750})),
        a("fan-5v-40mm", "Cooling fan 40 mm, 5 V", GEN, "gpio_pwm", "fan", pins=["+", "-"], renode_class="HBridgeMotor", webots=("RotationalMotor", {"torque": 0.001, "velocity": 600})),
        a("fan-12v-pwm-120mm", "PC fan 120 mm, 12 V, 4-wire PWM", GEN, "gpio_pwm", "fan", {"size": 120}, ["GND", "12V", "TACH", "PWM"], renode_class="PwmFan", webots=("RotationalMotor", {"torque": 0.01, "velocity": 190})),
        a("peltier-tec1-12706", "Peltier cooler TEC1-12706", GEN, "gpio_pwm", "module", {"length": 40, "width": 40, "color": WHITE, "pins": 0, "chip": None, "thick": 3.8}, ["+", "-"]),
        a("ir-led-transmitter", "Infrared transmitter LED module (KY-005)", GEN, "gpio_pwm", "led", {"color": "#d8d8e8"}, ["S", "VCC", "GND"], library="IRremote"),
        a("laser-ky008", "Laser diode module (KY-008)", GEN, "gpio", "module", {"length": 24, "width": 15, "color": BLACK_PCB, "pins": 3, "chip": None, "top": [lying(6, 14, 4, 5, 0, GOLD)]}, renode_class="Relay", webots=("LED", {"color": "1 0 0"})),
        a("electromagnet-5v", "Electromagnet module 5 V", "Seeed Studio", "gpio", "module", {"length": 40, "width": 20, "pins": 3, "chip": None, "top": [cyl(20, 15, 8, 1.6, 0, METAL)]}, renode_class="Relay", webots=("Connector", {})),
        a("esc-30a", "Brushless ESC 30 A", GEN, "gpio_pwm", "module", {"length": 45, "width": 24, "color": "#d8b020", "pins": 0, "chip": None, "thick": 8}, srv, renode_class="Servo", library="Servo"),
        a("bldc-a2212", "A2212 brushless outrunner motor", GEN, "gpio_pwm", "dc_motor", {"d": 27.5, "length": 26, "shaft": 3.17, "color": "#30343a"}, ["A", "B", "C"], webots=("RotationalMotor", {"torque": 0.1, "velocity": 1200})),
    ]


WS = "Waveshare"
EPD_PINS = ["VCC", "GND", "DIN", "CLK", "CS", "DC", "RST", "BUSY"]
LCD_PINS = ["VCC", "GND", "DIN", "CLK", "CS", "DC", "RST", "BL"]
OLED_PINS = ["VCC", "GND", "DIN", "CLK", "CS", "DC", "RST"]


def _waveshare() -> list[dict[str, Any]]:
    """Waveshare's e-paper, OLED and LCD modules (the glass and controller of each is in PANELS)."""
    def w(i, m, bus, shape_name, args, pins, cls, lib, **k):
        return _p(i, "display", m, WS, bus, shape_name, args, pins, renode_class=cls, library=lib, webots=("Display", {}), **k)
    epd, oled_lib, lcd_lib = "GxEPD2 (or Waveshare e-Paper demo)", "U8g2", "TFT_eSPI (or Waveshare LCD demo)"
    return [
        w("ws-epaper-154b-v2", "e-Paper 1.54 in (B) V2 200 x 200 black/white/red (SSD1681)", "spi", "epaper", {"length": 48, "width": 33, "screen": (27.6, 27.6), "x": 4}, EPD_PINS, "SSD168x", epd),
        w("ws-epaper-213-v4", "e-Paper 2.13 in V4 250 x 122 (SSD1680)", "spi", "epaper", {"length": 65, "width": 30.2, "screen": (48.55, 23.71), "x": 2}, EPD_PINS, "SSD168x", epd),
        w("ws-epaper-213b-v4", "e-Paper 2.13 in (B) V4 250 x 122 black/white/red (SSD1680)", "spi", "epaper", {"length": 65, "width": 30.2, "screen": (48.55, 23.71), "x": 2}, EPD_PINS, "SSD168x", epd),
        w("ws-epaper-266", "e-Paper 2.66 in 296 x 152 (SSD1680)", "spi", "epaper", {"length": 75, "width": 36, "screen": (60.09, 30.7), "x": 2}, EPD_PINS, "SSD168x", epd),
        w("ws-epaper-27-v2", "e-Paper 2.7 in V2 264 x 176 (SSD1680)", "spi", "epaper", {"length": 85, "width": 56, "screen": (57.29, 38.19), "x": 3}, EPD_PINS, "SSD168x", epd),
        w("ws-epaper-29b-v4", "e-Paper 2.9 in (B) V4 296 x 128 black/white/red (SSD1680)", "spi", "epaper", {"length": 89.5, "width": 38, "screen": (66.89, 29.06)}, EPD_PINS, "SSD168x", epd),
        w("ws-epaper-42-v2", "e-Paper 4.2 in V2 400 x 300 (SSD1683)", "spi", "epaper", {"length": 103, "width": 78.5, "screen": (84.8, 63.6), "x": 3}, EPD_PINS, "SSD168x", epd),
        w("ws-epaper-42b-v2", "e-Paper 4.2 in (B) V2 400 x 300 black/white/red (SSD1683)", "spi", "epaper", {"length": 103, "width": 78.5, "screen": (84.8, 63.6), "x": 3}, EPD_PINS, "SSD168x", epd),
        w("ws-epaper-583-v2", "e-Paper 5.83 in V2 648 x 480 (UC8179)", "spi", "epaper", {"length": 125.4, "width": 99.5, "screen": (118.8, 88.26)}, EPD_PINS, "UC81xx", epd),
        w("ws-epaper-75-v2", "e-Paper 7.5 in V2 800 x 480 (UC8179)", "spi", "epaper", {"length": 170.2, "width": 111.2, "screen": (163.2, 97.92)}, EPD_PINS, "UC81xx", epd),
        w("ws-epaper-75b-v2", "e-Paper 7.5 in (B) V2 800 x 480 black/white/red (UC8179)", "spi", "epaper", {"length": 170.2, "width": 111.2, "screen": (163.2, 97.92)}, EPD_PINS, "UC81xx", epd),
        w("ws-epaper-213-flex", "e-Paper 2.13 in (D) flexible 212 x 104 (UC8151)", "spi", "epaper", {"length": 59.2, "width": 29.2, "screen": (48.55, 23.71)}, EPD_PINS, "UC81xx", epd),
        w("ws-oled-091", "OLED 0.91 in 128 x 32 (SSD1306, I2C)", "i2c", "oled", {"length": 38, "width": 12, "screen": (22.38, 5.58)}, I2C, "SSD1306", oled_lib),
        w("ws-oled-096", "OLED 0.96 in 128 x 64 white (SSD1306, SPI/I2C)", "spi", "oled", {"length": 33, "width": 30, "screen": (21.74, 10.86)}, OLED_PINS, "SSD1306", oled_lib),
        w("ws-oled-096-yb", "OLED 0.96 in 128 x 64 yellow/blue (SSD1306, SPI/I2C)", "spi", "oled", {"length": 33, "width": 30, "screen": (21.74, 10.86)}, OLED_PINS, "SSD1306", oled_lib),
        w("ws-oled-13", "OLED 1.3 in 128 x 64 (SH1106, SPI/I2C)", "spi", "oled", {"length": 36, "width": 33, "screen": (29.42, 14.7)}, OLED_PINS, "SH1106", oled_lib),
        w("ws-oled-15", "OLED 1.5 in 128 x 128 16 grey levels (SSD1327, SPI/I2C)", "spi", "oled", {"length": 44.5, "width": 37, "screen": (26.86, 26.86)}, OLED_PINS, "SSD1327", oled_lib),
        w("ws-oled-15-rgb", "OLED 1.5 in RGB 128 x 128 (SSD1351)", "spi", "oled", {"length": 45, "width": 37, "screen": (26.86, 26.86)}, OLED_PINS, "SSD1351", "Adafruit SSD1351"),
        w("ws-oled-127-rgb", "OLED 1.27 in RGB 128 x 96 (SSD1351)", "spi", "oled", {"length": 40, "width": 30, "screen": (25.58, 19.18)}, OLED_PINS, "SSD1351", "Adafruit SSD1351"),
        w("ws-oled-151-transparent", "OLED 1.51 in transparent 128 x 64 (SSD1309)", "spi", "oled", {"length": 44, "width": 33, "screen": (35.05, 17.51)}, OLED_PINS, "SSD1306", oled_lib),
        w("ws-oled-242", "OLED 2.42 in 128 x 64 (SSD1309, SPI/I2C)", "spi", "oled", {"length": 70, "width": 45, "screen": (55.01, 27.49)}, OLED_PINS, "SSD1306", oled_lib),
        w("ws-lcd-096", "LCD 0.96 in IPS 160 x 80 (ST7735S)", "spi", "tft", {"length": 24, "width": 30, "screen": (10.8, 21.7), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-114", "LCD 1.14 in IPS 240 x 135 (ST7789)", "spi", "tft", {"length": 25, "width": 36, "screen": (14.86, 26.42), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-128-round", "LCD 1.28 in round IPS 240 x 240 (GC9A01)", "spi", "round_lcd", {"d": 40, "screen": 32.4}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-13", "LCD 1.3 in IPS 240 x 240 (ST7789)", "spi", "tft", {"length": 37, "width": 31, "screen": (23.4, 23.4), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-144", "LCD 1.44 in 128 x 128 (ST7735S)", "spi", "tft", {"length": 37, "width": 34, "screen": (25.5, 26.5), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-147", "LCD 1.47 in IPS 320 x 172 (ST7789V3)", "spi", "tft", {"length": 24, "width": 40, "screen": (17.39, 32.35), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-154", "LCD 1.54 in IPS 240 x 240 (ST7789)", "spi", "tft", {"length": 40, "width": 38, "screen": (27.72, 27.72), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-169", "LCD 1.69 in IPS 280 x 240 (ST7789V2)", "spi", "tft", {"length": 38, "width": 42, "screen": (27.97, 32.63), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-18", "LCD 1.8 in 160 x 128 (ST7735S)", "spi", "tft", {"length": 56.5, "width": 34, "screen": (35.04, 28.03), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-19", "LCD 1.9 in IPS 320 x 170 (ST7789V2)", "spi", "tft", {"length": 30, "width": 52, "screen": (22.7, 42.72), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-20", "LCD 2.0 in IPS 320 x 240 (ST7789V)", "spi", "tft", {"length": 58, "width": 35, "screen": (40.8, 30.6), "color": BLUE, "pins": 8}, LCD_PINS, "Video.MipiTftPanel", lcd_lib),
        w("ws-lcd-24", "LCD 2.4 in 320 x 240 (ILI9341)", "spi", "tft", {"length": 70.5, "width": 43, "screen": (48.96, 36.72), "color": BLUE, "pins": 8}, LCD_PINS, "Video.ILI9341", lcd_lib),
        w("ws-lcd1602-i2c", "LCD1602 I2C module 16 x 2 (AiP31068L)", "i2c", "lcd_char", {}, I2C, "AIP31068", "Waveshare LCD1602 I2C (or Wire)"),
        w("ws-lcd1602-rgb", "LCD1602 RGB backlight module 16 x 2 (AiP31068L)", "i2c", "lcd_char", {}, I2C, "AIP31068", "Waveshare LCD1602 RGB"),
    ]


def parts() -> list[dict[str, Any]]:
    return _boards() + _sensors() + _displays() + _waveshare() + _actuators()


BY_ID = {p["id"]: p for p in parts()}


# --- display panels ----------------------------------------------------------------------------------------------
# What a display is, at the level of its glass and of its controller. ``pixels`` is the dot matrix of the glass and
# ``active_mm`` the area those dots cover, both in the glass's own orientation (column 0, row 0 is where the
# controller's first RAM cell shows with its reset scan direction). ``mount`` says how the glass sits in the module:
# quarter turns clockwise, seen from the front, of its own "right" against the part's x axis (a portrait TFT on a
# landscape board is 1). ``ram`` is the controller's display RAM and ``ram_offset`` the RAM cell behind glass pixel
# (0, 0): what a driver adds as column and row offset. ``dot`` and ``fill`` are the look of one dot (how much of the
# pitch it fills), ``on`` and ``off`` the colours of a monochrome glass. ``cells`` marks a character display: the
# matrix is cols x rows cells of 5 x 8 dots with a one-dot gap between cells. ``frames`` names the Renode model whose
# picture the Lab can show (``Video.DisplayFrame`` serves it); without it the 3-D screen shows the test pattern only.
def _panel(controller: str, pixels: tuple[int, int], active: tuple[float, float], ram: tuple[int, int] | None = None,
           offset: tuple[int, int] = (0, 0), mount: int = 0, color: str = "mono", on: str = "#eaf6ff", off: str = "#05070a",
           dot: str = "square", fill: float = 0.92, frames: str = "", at: tuple[float, float, float] | None = None,
           cells: tuple[int, int] | None = None, note: str = "", renode: dict[str, Any] | None = None,
           zones: list[tuple[int, int, str]] | None = None, round_glass: bool = False) -> dict[str, Any]:
    panel: dict[str, Any] = {"controller": controller, "pixels": list(pixels), "active_mm": list(active),
                             "pitch_mm": [round(active[0] / pixels[0], 4), round(active[1] / pixels[1], 4)],
                             "ram": list(ram or pixels), "ram_offset": list(offset), "mount": mount % 4, "color": color,
                             "on": on, "off": off, "dot": dot, "fill": fill}
    if frames:
        panel["frames"] = frames
    if at:
        panel["at"] = list(at)
    if cells:
        panel["cells"] = {"cols": cells[0], "rows": cells[1], "dots": [5, 8]}
    if note:
        panel["note"] = note
    if renode:
        panel["renode"] = renode                # the Renode model with the settings that make it this module
    if zones:
        panel["zones"] = [list(z) for z in zones]   # glass rows [first, last + 1) lit in their own colour
    if round_glass:
        panel["round"] = True
    return panel


def _r(cls: str, **settings: Any) -> dict[str, Any]:
    return {"class": cls, "settings": settings} if settings else {"class": cls}


def _epd(controller: str, pixels: tuple[int, int], active: tuple[float, float], model: dict[str, Any], mount: int = 0,
         red: bool = False, note: str = "") -> dict[str, Any]:
    return _panel(controller, pixels, active, ram=(model["settings"].get("sources", pixels[0]), model["settings"].get("gates", pixels[1])),
                  offset=(model["settings"].get("firstSource", 0), 0), mount=mount, color="epaper", on="#161616", off="#f2f1ec",
                  fill=1.0, frames=model["class"].split(".")[-1], renode=model,
                  note=("black, white and red; " if red else "") + "the picture changes only on a display update and stays without power"
                  + ("; four grey levels from the two RAMs once the host loads its 4-grey waveform (0x32)"
                     if model["class"].endswith("SSD168x") and not red else "")
                  + (f"; {note}" if note else ""))


def _ssd168x(w: int, h: int, sources: int, gates: int, first: int, red: bool = False, full: float = 2.0, partial: float = 0.3) -> dict[str, Any]:
    settings: dict[str, Any] = {"width": w, "height": h, "sources": sources, "gates": gates, "firstSource": first}
    if red:
        settings.update(red=True, fullRefresh=15.0)
    else:
        settings.update(fullRefresh=full, partialRefresh=partial)
    return _r("Parts.SSD168x", **settings)


def _uc81(w: int, h: int, family: int, red: bool = False, full: float = 4.0, partial: float = 1.0) -> dict[str, Any]:
    settings: dict[str, Any] = {"width": w, "height": h, "family": family}
    settings.update(red=True, fullRefresh=16.0) if red else settings.update(fullRefresh=full, partialRefresh=partial)
    return _r("Parts.UC81xx", **settings)


def _tft(controller: str, pixels: tuple[int, int], active: tuple[float, float], ram: tuple[int, int], offset: tuple[int, int] = (0, 0),
         mount: int = 0, mirror: tuple[bool, bool] = (False, False), bgr: bool = False, ips: bool = True, round_glass: bool = False,
         note: str = "") -> dict[str, Any]:
    settings: dict[str, Any] = {"width": pixels[0], "height": pixels[1]}
    if tuple(ram) != tuple(pixels):
        settings.update(ramWidth=ram[0], ramHeight=ram[1])
    if offset != (0, 0):
        settings.update(columnOffset=offset[0], rowOffset=offset[1])
    if mirror[0]:
        settings["mirrorX"] = True
    if mirror[1]:
        settings["mirrorY"] = True
    if bgr:
        settings["bgrGlass"] = True
    if ips:
        settings["invertedGlass"] = True
    if round_glass:
        settings["round"] = True
    upright = 0x40 * mirror[0] | 0x80 * mirror[1] | 0x08 * bgr
    text = (f"upright with MADCTL 0x{upright:02X}" + (", inversion on (0x21) for the right colours (IPS)" if ips else "")
            + (f"; glass from RAM column {offset[0]}, row {offset[1]}" if offset != (0, 0) else "") + (f"; {note}" if note else ""))
    return _panel(controller, pixels, active, ram=ram, offset=offset, mount=mount, color="rgb565", off="#0b0f14",
                  frames="MipiTftPanel", renode=_r("Video.MipiTftPanel", **settings), round_glass=round_glass, note=text)


def _char(cols: int, rows: int, active: tuple[float, float], on: str, off: str, controller: str = "HD44780", frames: str = "HD44780",
          note: str = "") -> dict[str, Any]:
    return _panel(controller, (cols * 6 - 1, rows * 9 - 1), active, ram=(40, 2), on=on, off=off, fill=0.9, cells=(cols, rows), frames=frames,
                  renode=_r(f"Parts.{frames}") if frames != "HD44780" else None,
                  note="DDRAM is 40 x 2 characters; rows 3 and 4 of a 20 x 4 glass continue rows 1 and 2 (addresses 0x14, 0x54)"
                  + (f"; {note}" if note else ""))


_ILI = ("MADCTL (0x36) turns and mirrors the scan; the glass is portrait, 240 columns wide, upright with MX set (0x48) "
        "and BGR colour order")
PANELS: dict[str, dict[str, Any]] = {
    "lcd-1602": _char(16, 2, (56.2, 11.5), "#1c2a10", "#8fd12a"),
    "lcd-1602-i2c": _char(16, 2, (56.2, 11.5), "#1c2a10", "#8fd12a", frames="LCD_PCF8574"),
    "lcd-keypad-shield": _char(16, 2, (56.2, 11.5), "#f4f7ff", "#2848d8"),
    "lcd-2004": _char(20, 4, (70.4, 20.8), "#f4f7ff", "#2848d8"),
    "lcd-2004-i2c": _char(20, 4, (70.4, 20.8), "#f4f7ff", "#2848d8", frames="LCD_PCF8574"),
    "oled-096-ssd1306": _panel("SSD1306", (128, 64), (21.744, 10.864), frames="SSD1306", renode=_r("Parts.SSD1306"),
                               note="glass wired for alternative COM pins (0xDA 0x12), upright with 0xA1 and 0xC8"),
    "oled-091-ssd1306": _panel("SSD1306", (128, 32), (22.384, 5.584), ram=(128, 64), frames="SSD1306", renode=_r("Parts.SSD1306", height=32),
                               note="32 of the controller's 64 COM lines are bonded: sequential COM pins (0xDA 0x02), multiplex 0xA8 0x1F"),
    "oled-223-ssd1305": _panel("SSD1305", (128, 32), (55.01, 13.1), ram=(132, 64), frames="SSD1305", renode=_r("Parts.SSD1305"), on="#f4f8ff"),
    "oled-13-sh1106": _panel("SH1106", (128, 64), (29.42, 14.7), ram=(132, 64), offset=(2, 0), frames="SH1106", renode=_r("Parts.SH1106"),
                             note="the 128 columns of the glass are RAM columns 2 to 129; no horizontal addressing mode"),
    "is31fl3731-charlieplex-16x9": _panel("IS31FL3731", (16, 9), (32.0, 18.0), color="grey4", on="#ff2a1a", off="#200808", dot="square",
                                          fill=0.6, at=(2, 1.7, 0), frames="IS31FL3731", renode=_r("Parts.IS31FL3731"),
                                          note="LED block on the breakout's top; module outline not from a drawing"),
    "is31fl3731-charliewing-15x7": _panel("IS31FL3731", (15, 7), (37.5, 17.5), color="grey4", on="#ffffff", off="#101010",
                                          fill=0.6, at=(2, 1.7, 0), frames="IS31FL3731", renode=_r("Parts.IS31FL3731", layout="wing"),
                                          note="15 x 7 in the CharlieWing's order; module outline not from a drawing"),
    "oled-15-ssd1327": _panel("SSD1327", (128, 128), (26.855, 26.855), color="grey4", frames="SSD1327", renode=_r("Parts.SSD1327"),
                              note="glass wired for remap 0x51 (column remap, COM remap, COM split)"),
    "oled-112-sh1107": _panel("SH1107", (128, 128), (20.1, 20.1), frames="SH1107", renode=_r("Parts.SH1107", rows=128),
                              note="glass size approximate (not from a data sheet)"),
    "oled-13-sh1107-featherwing": _panel("SH1107", (64, 128), (14.7, 29.4), mount=1, frames="SH1107", renode=_r("Parts.SH1107", rows=64),
                                         note="64 COM rows from COM96 (display offset 0x60); landscape with the driver's rotation 1"),
    "amoled-191-rm67162": _panel("RM67162", (240, 536), (19.82, 44.27), mount=1, color="rgb565", off="#000000", frames="RM67162",
                                 renode=_r("Parts.RM67162"), note="glass size from the 1.91 in diagonal; portrait glass, landscape with MADCTL"),
    "oled-095-ssd1331": _panel("SSD1331", (96, 64), (20.1, 13.4), color="rgb565", frames="SSD1331", renode=_r("Parts.SSD1331"),
                               note="glass wired for remap 0x72; glass size approximate (not from a data sheet)"),
    "tft-18-st7735": _tft("ST7735S", (128, 160), (28.03, 35.04), (132, 162), (2, 1), mount=1, mirror=(True, True), bgr=True, ips=False,
                          note="green-tab glass"),
    "tft-13-st7789": _tft("ST7789V", (240, 240), (23.4, 23.4), (240, 320),
                          note="240 of the 320 RAM rows are bonded; turned by 180 or 270 degrees the row offset is 80"),
    "tft-22-ili9225": _panel("ILI9225", (176, 220), (34.848, 43.56), mount=1, color="rgb565", off="#0b0f14", frames="ILI9225",
                             renode=_r("Parts.ILI9225"), note="portrait glass; active area of the common 2.2 in modules, not from a data sheet"),
    "lcd-12864-st7565": _panel("ST7565", (128, 64), (51.2, 25.6), ram=(132, 65), on="#1a1a1a", off="#9fb88a", fill=0.88, frames="ST7565",
                               renode=_r("Parts.ST7565"), note="RAM 132 x 65 (page 8 is the icon row); the common modules are ADC-reverse "
                                                              "glass (mirror_x); glass size approximate (not from a data sheet)"),
    "lcd-12864-st7567": _panel("ST7567", (128, 64), (51.2, 25.6), ram=(132, 65), on="#1a1a1a", off="#9fb88a", fill=0.88, frames="ST7567",
                               renode=_r("Parts.ST7567"), note="glass size approximate (not from a data sheet)"),
    "lcd-12864-st7567-i2c": _panel("ST7567", (128, 64), (51.2, 25.6), ram=(132, 65), on="#1a1a1a", off="#9fb88a", fill=0.88, frames="ST7567",
                                   renode=_r("Parts.ST7567"), note="ST7567A/S on I2C; glass size approximate (not from a data sheet)"),
    "tft-7-ra8875": _panel("RA8875", (800, 480), (154.08, 85.92), color="rgb565", off="#0b0f14", frames="RA8875", renode=_r("Parts.RA8875"),
                           note="7 in 800 x 480 glass of the usual 50-pin panels"),
    "tft-7-ssd1963": _panel("SSD1963", (800, 480), (154.08, 85.92), ram=(864, 480), color="rgb565", off="#0b0f14", frames="SSD1963",
                            renode=_r("Parts.SSD1963"), note="frame buffer 864 x 480; 8080 parallel bus"),
    "tft-7-rgb-st7262": _panel("ST7262", (800, 480), (154.08, 85.92), color="rgb565", off="#0b0f14", frames="ST7262",
                               renode=_r("Parts.ST7262"), note="no RAM of its own: the picture is the MCU's LTDC frame buffer"),
    "tft-24-ili9341": _panel("ILI9341", (240, 320), (36.72, 48.96), mount=1, color="rgb565", off="#0b0f14", frames="ILI9341",
                             renode=_r("Video.ILI9341"), note=_ILI),
    "tft-28-ili9341-touch": _panel("ILI9341", (240, 320), (43.2, 57.6), mount=1, color="rgb565", off="#0b0f14", frames="ILI9341",
                                   renode=_r("Video.ILI9341"), note=_ILI),
    "tft-24-shield": _panel("ILI9341 (8-bit parallel)", (240, 320), (36.72, 48.96), mount=1, color="rgb565", off="#0b0f14", note=_ILI),
    "tft-35-ili9488": _tft("ILI9488", (320, 480), (48.96, 73.44), (320, 480), mount=1, mirror=(True, False), bgr=True, ips=False,
                           note="18-bit colour over SPI (three bytes per pixel, 0x3A 0x66)"),
    "nokia-5110": _panel("PCD8544", (84, 48), (29.0, 19.5), on="#1a2410", off="#9aa890", fill=0.88, frames="PCD8544", renode=_r("Parts.PCD8544"),
                         note="six banks of 84 bytes, bit 0 of a byte the top dot; powered down and blank until function set 0x20 and display control 0x0C"),
    "lcd-12864-st7920": _panel("ST7920", (128, 64), (66.52, 33.24), ram=(256, 32), on="#10182a", off="#7fa0e8", fill=0.88,
                               frames="ST7920", renode=_r("Parts.ST7920"),
                               note="serial mode; graphic RAM is 256 x 32: the lower half of the glass is the right half of the RAM rows; "
                                    "text is drawn with stand-in 5 x 7 glyphs, not the chip's own font"),
    "epaper-29": _epd("SSD1680", (128, 296), (29.06, 66.89), _ssd168x(128, 296, 176, 296, 8, full=3.0), mount=1,
                      note="glass on sources S8 to S135: drivers select S8-S167 (0x21 second byte 0x80)"),
    "epaper-154": _epd("SSD1681", (200, 200), (27.6, 27.6), _ssd168x(200, 200, 200, 200, 0)),
    # --- Waveshare
    "ws-epaper-154b-v2": _epd("SSD1681", (200, 200), (27.6, 27.6), _ssd168x(200, 200, 200, 200, 0, red=True), red=True),
    "ws-epaper-213-v4": _epd("SSD1680", (122, 250), (23.71, 48.55), _ssd168x(122, 250, 176, 296, 8), mount=1,
                             note="glass on sources S8 to S129 (0x21 second byte 0x80), 250 gates (0x01 0xF9)"),
    "ws-epaper-213b-v4": _epd("SSD1680", (122, 250), (23.71, 48.55), _ssd168x(122, 250, 176, 296, 8, red=True), mount=1, red=True),
    "ws-epaper-266": _epd("SSD1680", (152, 296), (30.7, 60.09), _ssd168x(152, 296, 176, 296, 8), mount=1),
    "ws-epaper-27-v2": _epd("SSD1680", (176, 264), (38.19, 57.29), _ssd168x(176, 264, 176, 296, 0, full=3.0), mount=1),
    "ws-epaper-29b-v4": _epd("SSD1680", (128, 296), (29.06, 66.89), _ssd168x(128, 296, 176, 296, 8, red=True), mount=1, red=True),
    "ws-epaper-42-v2": _epd("SSD1683", (400, 300), (84.8, 63.6), _ssd168x(400, 300, 400, 300, 0, full=3.5, partial=0.5)),
    "ws-epaper-42b-v2": _epd("SSD1683", (400, 300), (84.8, 63.6), _ssd168x(400, 300, 400, 300, 0, red=True), red=True),
    "ws-epaper-583-v2": _epd("UC8179", (648, 480), (118.8, 88.26), _uc81(648, 480, 8179)),
    "ws-epaper-75-v2": _epd("UC8179", (800, 480), (163.2, 97.92), _uc81(800, 480, 8179),
                            note="BUSY is low while busy; refresh only after power on (0x04)"),
    "ws-epaper-75b-v2": _epd("UC8179", (800, 480), (163.2, 97.92), _uc81(800, 480, 8179, red=True), red=True),
    "ws-epaper-213-flex": _epd("UC8151 (IL0373)", (104, 212), (23.71, 48.55), _uc81(104, 212, 8151, full=2.0, partial=0.4), mount=1),
    "ws-oled-091": _panel("SSD1306", (128, 32), (22.38, 5.58), ram=(128, 64), frames="SSD1306", renode=_r("Parts.SSD1306", height=32),
                          note="sequential COM pins (0xDA 0x02), multiplex 0xA8 0x1F"),
    "ws-oled-096": _panel("SSD1306", (128, 64), (21.74, 10.86), frames="SSD1306", renode=_r("Parts.SSD1306"), on="#f4f8ff"),
    "ws-oled-096-yb": _panel("SSD1306", (128, 64), (21.74, 10.86), frames="SSD1306", renode=_r("Parts.SSD1306"),
                             zones=[(0, 16, "#ffd21e"), (16, 64, "#3ec8ff")], note="the top 16 rows glow yellow, the rest blue"),
    "ws-oled-13": _panel("SH1106", (128, 64), (29.42, 14.7), ram=(132, 64), offset=(2, 0), frames="SH1106", renode=_r("Parts.SH1106"),
                         note="the 128 columns of the glass are RAM columns 2 to 129; no horizontal addressing mode"),
    "ws-oled-15": _panel("SSD1327", (128, 128), (26.86, 26.86), color="grey4", frames="SSD1327", renode=_r("Parts.SSD1327"),
                         note="glass wired for remap 0x51 (column remap, COM remap, COM split)"),
    "ws-oled-15-rgb": _panel("SSD1351", (128, 128), (26.86, 26.86), color="rgb565", frames="SSD1351", renode=_r("Parts.SSD1351"),
                             note="glass wired for remap 0x74 (65k colours, COM split, reverse scan, C-B-A); display offset resets to 0x60"),
    "ws-oled-127-rgb": _panel("SSD1351", (128, 96), (25.58, 19.18), ram=(128, 128), color="rgb565", frames="SSD1351",
                              renode=_r("Parts.SSD1351", height=96),
                              note="96 of the 128 COM lines are bonded: with remap 0x74, multiplex 127 and display offset 0 the glass shows RAM rows 0 to 95"),
    "ws-oled-151-transparent": _panel("SSD1309", (128, 64), (35.05, 17.51), frames="SSD1306", renode=_r("Parts.SSD1306"),
                                      on="#cfe8ff", off="#1c232b", note="SSD1306 command set without the charge pump (8D)"),
    "ws-oled-242": _panel("SSD1309", (128, 64), (55.01, 27.49), frames="SSD1306", renode=_r("Parts.SSD1306"), on="#f4f8ff",
                          note="SSD1306 command set without the charge pump (8D)"),
    "ws-lcd-096": _tft("ST7735S", (80, 160), (10.8, 21.7), (132, 162), (26, 1), bgr=True),
    "ws-lcd-114": _tft("ST7789V", (135, 240), (14.86, 26.42), (240, 320), (52, 40)),
    "ws-lcd-128-round": _tft("GC9A01", (240, 240), (32.4, 32.4), (240, 240), bgr=True, round_glass=True, note="round glass, no dots in the corners"),
    "ws-lcd-13": _tft("ST7789V", (240, 240), (23.4, 23.4), (240, 320), note="turned by 180 or 270 degrees the row offset is 80"),
    "ws-lcd-144": _tft("ST7735S", (128, 128), (25.5, 26.5), (132, 162), (2, 3), mirror=(True, True), bgr=True, ips=False),
    "ws-lcd-147": _tft("ST7789V3", (172, 320), (17.39, 32.35), (240, 320), (34, 0)),
    "ws-lcd-154": _tft("ST7789V", (240, 240), (27.72, 27.72), (240, 320), note="turned by 180 or 270 degrees the row offset is 80"),
    "ws-lcd-169": _tft("ST7789V2", (240, 280), (27.97, 32.63), (240, 320), (0, 20)),
    "ws-lcd-18": _tft("ST7735S", (128, 160), (28.03, 35.04), (132, 162), (2, 1), mount=1, mirror=(True, True), bgr=True, ips=False),
    "ws-lcd-19": _tft("ST7789V2", (170, 320), (22.7, 42.72), (240, 320), (35, 0)),
    "ws-lcd-20": _tft("ST7789V", (240, 320), (30.6, 40.8), (240, 320), mount=1),
    "ws-lcd-24": _panel("ILI9341", (240, 320), (36.72, 48.96), mount=1, color="rgb565", off="#0b0f14", frames="ILI9341",
                        renode=_r("Video.ILI9341"), note=_ILI),
    "ws-lcd1602-i2c": _char(16, 2, (56.2, 11.5), "#f4f7ff", "#2848d8", "AiP31068L", "AIP31068", "I2C address 0x3E"),
    "ws-lcd1602-rgb": {**_char(16, 2, (56.2, 11.5), "#181818", "#dfe9f3", "AiP31068L", "AIP31068",
                               "I2C address 0x3E; the backlight is a PCA9633 at 0x60 (PWM2 red, PWM1 green, PWM0 blue) and the frame is "
                               "dark characters on its colour"),
                       "color": "rgb", "renode": {"class": "Parts.AIP31068", "settings": {"backlight": "backlight"},
                                                  "with": [{"name": "backlight", "class": "Parts.PCA9633", "address": "0x60"}]}},
    "max7219-matrix-8x8": _panel("MAX7219", (8, 8), (32.0, 32.0), on="#ff2a1a", off="#3a0c0c", dot="round", fill=0.75, at=(9, 8.15, 0), frames="MAX7219",
                                 renode=_r("Parts.MAX7219"),
                                 note="digit registers 1 to 8 are the rows, segment bits DP,A..G the columns of an FC-16 module"),
    "max7219-matrix-4in1": _panel("MAX7219 x 4", (32, 8), (128.0, 32.0), ram=(8, 8), on="#ff2a1a", off="#3a0c0c", dot="round", fill=0.75, frames="MAX7219",
                                  renode=_r("Parts.MAX7219", devices=4),
                                  at=(0, 8.15, 0), note="four cascaded controllers, the first one is the rightmost module"),
    "led-matrix-8x8": _panel("none (row and column pins)", (8, 8), (32.0, 32.0), on="#ff2a1a", off="#3a0c0c", dot="round", fill=0.75, at=(0, 8.15, 0)),
    # popular parts batch 3 (glass sizes from the module drawings where named, else from the diagonal: approximate)
    "oled-312-ssd1322": _panel("SSD1322", (256, 64), (76.78, 19.18), ram=(480, 128), color="grey4", frames="SSD1322", renode=_r("Parts.SSD1322"),
                               note="16 grey levels; the NHD module's glass starts at RAM column 112 (segment offset)"),
    "oled-27-ssd1325": _panel("SSD1325", (128, 64), (61.4, 30.7), ram=(128, 80), color="grey4", frames="SSD1325", renode=_r("Parts.SSD1325"),
                              note="16 grey levels"),
    "oled-312-ssd1362": _panel("SSD1362", (256, 64), (76.78, 19.18), ram=(256, 64), color="grey4", frames="SSD1362", renode=_r("Parts.SSD1362"),
                               note="16 grey levels"),
    "oled-208-sh1122": _panel("SH1122", (256, 64), (53.7, 13.4), color="grey4", frames="SH1122", renode=_r("Parts.SH1122"), note="16 grey levels"),
    "lcd-19264-uc1609": _panel("UC1609", (192, 64), (60.0, 20.0), on="#1a1a1a", off="#9fb88a", fill=0.88, frames="UC1609", renode=_r("Parts.UC1609")),
    "lcd-256128-st75256": _panel("ST75256", (256, 128), (72.0, 36.0), on="#1a1a1a", off="#9fb88a", fill=0.88, frames="ST75256", renode=_r("Parts.ST75256")),
    "lcd-168384-st7305": _panel("ST7305", (168, 384), (26.0, 59.4), on="#1a1a1a", off="#c8ccc4", fill=0.95, frames="ST7305", renode=_r("Parts.ST7305"),
                                note="reflective, no backlight"),
    "lcd-12864-ks0108": _panel("KS0108 x 2", (128, 64), (72.0, 40.0), on="#1a1a1a", off="#9fb88a", fill=0.88, frames="KS0108", renode=_r("Parts.KS0108"),
                               note="two controllers, 64 columns each (CS1 left half, CS2 right half)"),
    "lcd-128-ls013b7dh03": _panel("LS013B7DH03", (128, 128), (23.0, 23.0), on="#1a1a1a", off="#c8ccc4", fill=0.95, frames="SharpMemoryLcd",
                                  renode=_r("Parts.SharpMemoryLcd"), note="memory-in-pixel, reflective"),
    "lcd-27-ls027b7dh01": _panel("LS027B7DH01", (400, 240), (58.8, 35.28), on="#1a1a1a", off="#c8ccc4", fill=0.95, frames="SharpMemoryLcd",
                                 renode=_r("Parts.SharpMemoryLcd", width=400, height=240), note="memory-in-pixel, reflective"),
    "epaper-397-ssd1677": _panel("SSD1677", (800, 480), (86.4, 51.84), color="epaper", on="#161616", off="#f2f1ec", fill=1.0, frames="SSD1677",
                                 renode=_r("Parts.SSD1677"), note="the picture changes only on a display update and stays without power"),
    "epaper-103-it8951": _panel("IT8951", (1872, 1404), (209.0, 156.8), color="epaper", on="#161616", off="#f2f1ec", fill=1.0, frames="IT8951",
                                renode=_r("Parts.IT8951"), note="16 grey levels through the IT8951 timing controller"),
    "tm1640-matrix-8x16": _panel("TM1640", (16, 8), (60.0, 30.0), on="#ff2a1a", off="#3a0c0c", dot="round", fill=0.75, at=(0, 1.7, 0), frames="TM1640",
                                 renode=_r("Parts.TM1640"), note="grid n = column n, segment bits the rows; module outline not from a drawing"),
    "hub75-p4-32x16": _panel("HUB75 (ICN2037)", (32, 16), (128.0, 64.0), color="rgb565", off="#101010", dot="round", fill=0.6, at=(0, 1.7, 0),
                             frames="Hub75Panel", renode=_r("Parts.Hub75Panel"), note="4 mm pitch, 1/8 scan"),
    "hub75-p3-64x32": _panel("HUB75 (ICN2037)", (64, 32), (192.0, 96.0), color="rgb565", off="#101010", dot="round", fill=0.6, at=(0, 1.7, 0),
                             frames="Hub75Panel", renode=_r("Parts.Hub75Panel", width=64, height=32), note="3 mm pitch, 1/16 scan"),
    "amoled-143-co5300": _panel("CO5300", (466, 466), (36.3, 36.3), ram=(480, 480), offset=(6, 0), color="rgb565", off="#000000", frames="CO5300",
                                renode=_r("Parts.CO5300", viewX=6, viewWidth=466, viewHeight=466), round_glass=True,
                                note="QSPI; emulated on the classic ESP32's SPI2/3 (the ESP32-S3 platform is unfinished)"),
    "amoled-18-sh8601": _panel("SH8601", (368, 448), (29.02, 35.33), ram=(480, 480), color="rgb565", off="#000000", frames="SH8601",
                               renode=_r("Parts.SH8601", viewWidth=368, viewHeight=448),
                               note="QSPI; emulated on the classic ESP32's SPI2/3"),
    "amoled-241-rm690b0": _panel("RM690B0", (450, 600), (36.72, 48.96), ram=(482, 600), offset=(16, 0), color="rgb565", off="#000000",
                                 frames="RM690B0", renode=_r("Parts.RM690B0", viewX=16, viewWidth=450), note="QSPI; emulated on the classic ESP32's SPI2/3"),
    "lcd-round-18-st77916": _panel("ST77916", (360, 360), (45.72, 45.72), color="rgb565", off="#0b0f14", frames="ST77916", renode=_r("Parts.ST77916"),
                                   round_glass=True, note="QSPI; emulated on the classic ESP32's SPI2/3"),
    "lcd-43-nv3041a": _panel("NV3041A", (480, 272), (95.04, 53.86), color="rgb565", off="#0b0f14", frames="NV3041A", renode=_r("Parts.NV3041A"),
                             note="QSPI; emulated on the classic ESP32's SPI2/3"),
    "lcd-35-axs15231b": _panel("AXS15231B", (320, 480), (48.96, 73.44), color="rgb565", off="#0b0f14", frames="AXS15231B",
                               renode=_r("Parts.AXS15231B", width=320, height=480),
                               note="QSPI display + I2C touch (0x3B); emulated on the classic ESP32's SPI2/3"),
    "lcd-round-146-spd2010": _panel("SPD2010", (412, 412), (37.08, 37.08), color="rgb565", off="#0b0f14", frames="SPD2010", renode=_r("Parts.SPD2010"),
                                    round_glass=True, note="QSPI; emulated on the classic ESP32's SPI2/3"),
    "giga-display-shield": _panel("ST7701 (DSI) behind the STM32 LTDC", (480, 800), (51.84, 86.4), mount=1, color="rgb565", off="#0b0f14",
                                  frames="LTDC", note="the frame buffer is portrait; ArduinoGraphics and LVGL turn it in software"),
}
# NeoPixels are not a dot matrix: the frame of the WS2812 chain colours LED n (primitive with "px": n).
CHAINS = {"neopixel-ring-16": 16, "neopixel-ring-12": 12, "neopixel-ring-24": 24, "neopixel-stick-8": 8, "neopixel-strip-30": 30,
          "neopixel-matrix-8x8": 64, "adafruit-circuit-playground": 10, "dotstar-strip-30": 30, "dotstar-sk9822-strip-30": 30}
CHAIN_FRAMES = {"dotstar-strip-30": "APA102", "dotstar-sk9822-strip-30": "SK9822"}      # the Renode model whose frame colours the chain; WS2812 when not named
_TURN = [((1, 0), (0, 1)), ((0, 1), (-1, 0)), ((-1, 0), (0, -1)), ((0, -1), (1, 0))]      # mount -> (u, v) as (x, z) directions


def _screen(prims: list[Prim]) -> Prim | None:
    return next((p for p in prims if p.get("scr")), None) or next(
        (p for p in prims if p.get("e") and p["t"] == "box" and p["s"][1] <= 0.5 and not p.get("r") and "px" not in p), None)


def _known(prims: list[Prim]) -> None:
    """Say what the pieces are that the parts' own lists add: terminals, chips, servo pins, a transistor, a gas sensor's can."""
    for prim in prims:
        if "px" in prim:
            prim["look"] = "pixel"
        if prim.get("look") or prim.get("m") or prim.get("e"):
            continue
        (length, height, width), (x, _, z) = prim["s"], prim["p"]
        if prim["t"] == "cyl":
            if prim["c"] == METAL and (length, height) == (19, 15):   # a gas sensor: the can with its mesh
                seen(prim, "sonar")
            elif prim["c"] == "#9a6a2a" and length == 15:
                seen(prim, "-")
        elif prim["c"] == "#2d7fd0":                                # screw terminals, their wires come from the nearer edge
            along_x = length > width if length != width else abs(z) > abs(x)
            seen(prim, f"terminal::{max(2, round(max(length, width) / 5))}", face=(0 if z > 0 else 180) if along_x else (90 if x > 0 else -90))
        elif prim["c"] == HEADER and 2 <= height <= 3 and min(length, width) < 3:
            seen(prim, "strip")
        elif prim["c"] == HEADER and height == 8.5 and width > 5:
            seen(prim, "pinblock")
        elif prim["c"] == CHIP and height == 15:
            seen(prim, "to220")
        elif prim["c"] == CHIP and height <= 4 and min(length, width) >= 3:
            legs = max(4, round(max(length, width) / 1.27))
            seen(prim, f"ic::{min(legs, 14)}" if max(length, width) > 1.3 * min(length, width) else f"qfp::{legs}", face=90 if width > 1.3 * length else 0)


def _short(model: str) -> str:
    """What fits on the board: the name's first words. A colon would end it."""
    out = ""
    for word in model.replace(":", " ").split():
        if out and len(out) + len(word) > 14:
            break
        out = f"{out} {word}".strip()
    return out


def shape(part: dict[str, Any] | str) -> list[Prim]:
    """The part's primitives, in millimetres. A display's screen primitive has exactly the size of its active area."""
    if isinstance(part, str):
        part = BY_ID[part]
    name, args = part["shape"]
    prims = SHAPES[name](**args)
    _known(prims)
    legs = re.search(r"DIP-(\d+)", part["model"])
    if legs and name == "module":                                   # a chip by itself, on its legs
        for prim in prims[1:]:
            seen(prim, "-")
        seen(prims[0], f"ic:{_short(part['model'])}:{int(legs[1]) // 2}", (prims[0]["s"][0], 6.6, 8.2), (0, 0.3, 0))
        prims[0]["c"] = CHIP
    elif name == "module" and "look" not in prims[0] and prims[0]["t"] == "box":     # a closed box: its name is on it
        seen(prims[0], f"print:+y {_short(part['model'])}")
    board, radio = (next((p for p in prims if p.get("look") == kind), None) for kind in ("pcb", "radio"))
    if board:
        board["look"] = f"pcb:{_short(part['model'])}"
    if radio:
        radio["look"] = f"radio:{next((n for n in ('ESP32-C3', 'ESP32-S3', 'ESP32', 'ESP8266', 'NINA', 'nRF52840') if n.lower() in part['model'].lower()), 'RF')}"
    spec = PANELS.get(part["id"])
    if spec:
        along_x, along_z = spec["active_mm"] if spec["mount"] % 2 == 0 else spec["active_mm"][::-1]
        screen = _screen(prims)
        if screen is None:                                          # a matrix block: the dots are its top face
            x, y, z = spec["at"]
            screen = {"t": "box", "s": [along_x, 0.1, along_z], "p": [x, y + 0.05, z], "c": spec["off"], "e": True}
            prims.append(screen)
        screen["s"] = [along_x, screen["s"][1], along_z]
        screen["c"], screen["scr"] = spec["off"], True
        if spec.get("round"):
            screen["hide"] = True
    return prims


def panel(part: dict[str, Any] | str) -> dict[str, Any] | None:
    """The display's glass and controller, with where its dot matrix is on the part: dot (i, j) has its centre at
    ``origin + (i + 0.5) * pitch_mm[0] * u + (j + 0.5) * pitch_mm[1] * v`` (millimetres, part coordinates)."""
    if isinstance(part, str):
        part = BY_ID[part]
    spec = PANELS.get(part["id"])
    if not spec:
        return None
    screen = _screen(shape(part))
    (ux, uz), (vx, vz) = _TURN[spec["mount"]]
    width, height = spec["active_mm"]
    top = screen["p"][1] + screen["s"][1] / 2 + 0.03
    origin = [round(screen["p"][0] - (ux * width + vx * height) / 2, 3), round(top, 3),
              round(screen["p"][2] - (uz * width + vz * height) / 2, 3)]
    return {**{k: v for k, v in spec.items() if k != "at"}, "origin": origin, "u": [ux, 0, uz], "v": [vx, 0, vz]}


def bounds(prims: list[Prim]) -> tuple[list[float], list[float]]:
    """Axis-aligned box around the primitives (turned ones by their largest extent): (minimum, maximum)."""
    low, high = [1e9] * 3, [-1e9] * 3
    for prim in prims:
        half = [max(prim["s"]) / 2] * 3 if prim.get("r") else [v / 2 for v in prim["s"]]
        for i in range(3):
            low[i], high[i] = min(low[i], prim["p"][i] - half[i]), max(high[i], prim["p"][i] + half[i])
    return [round(v, 2) for v in low], [round(v, 2) for v in high]


def tier(part: dict[str, Any]) -> str:
    if part.get("lab_board"):
        return "lab_devboard"
    if part.get("renode_class") or part.get("renode_board"):
        return "driver_compatible"
    return "shape_only"


def catalog_items() -> list[dict[str, Any]]:
    items = []
    for rank, part in enumerate(parts(), 1):
        prims = shape(part)
        low, high = bounds(prims)
        meta = {"source": SOURCE, "pins": part["pins"], "shape": prims,
                "size_mm": [round(high[i] - low[i], 1) for i in range(3)]}
        for key in ("mcu", "fqbn", "lab_board", "renode_board", "library", "wokwi"):
            if part.get(key):
                meta[key] = part[key]
        if part.get("webots"):
            meta["webots"] = {"device": part["webots"][0], **part["webots"][1]}
        glass = panel(part)
        if glass:
            meta["panel"] = glass
            if "webots" in meta and meta["webots"]["device"] == "Display":
                meta["webots"].update(width=glass["pixels"][0], height=glass["pixels"][1])
        if part["id"] in CHAINS:
            meta["chain"] = {"leds": CHAINS[part["id"]], "frames": CHAIN_FRAMES.get(part["id"], "WS2812")}
        renode = part.get("renode_class", "")
        items.append({"id": part["id"], "kind": part["kind"], "rank": rank, "model": part["model"], "vendor": part["vendor"],
                      "tier": tier(part), "bus": part["bus"], "class": (f"Antmicro.Renode.Peripherals.{renode}" if "." in renode else f"{PARTS_NAMESPACE}.{renode}") if renode else "",
                      "metadata": meta})
    return items


def asset_text() -> str:
    return json.dumps({"components": catalog_items()}, separators=(",", ":"), sort_keys=True) + "\n"


# --- Webots --------------------------------------------------------------------------------------------------------
def _rgb(color: str) -> str:
    value = int(color.lstrip("#"), 16)
    return " ".join(f"{((value >> shift) & 255) / 255:.3f}".rstrip("0").rstrip(".") or "0" for shift in (16, 8, 0))


def _rotation(r: list[float] | None) -> str:
    """Webots axis-angle for our rotations. Only single-axis turns occur in the shapes."""
    import math
    if not r or not any(r):
        return ""
    axis = max(range(3), key=lambda i: abs(r[i]))
    vector = ["1 0 0", "0 1 0", "0 0 1"][axis]
    return f" rotation {vector} {math.radians(r[axis]):.5f}"


def _webots_prim(prim: Prim, indent: str) -> str:
    """One primitive as a Webots node. Webots is z-up: our (x, y, z) becomes (x, -z, y), millimetres become metres."""
    x, y, z = (v / 1000 for v in prim["p"])
    sx, sy, sz = (v / 1000 for v in prim["s"])
    emissive = f" emissiveColor {_rgb(prim['c'])}" if prim.get("e") else ""
    appearance = f"appearance PBRAppearance {{ baseColor {_rgb(prim['c'])} roughness 0.6 metalness 0{emissive} }}"
    r = prim.get("r")
    turned = [r[0], -r[2], r[1]] if r else None                      # the same axes in Webots' frame
    if prim["t"] == "box":
        geometry = f"geometry Box {{ size {sx:.5f} {sz:.5f} {sy:.5f} }}"
        rotation = _rotation(turned)
    else:
        geometry = f"geometry Cylinder {{ radius {sx / 2:.5f} height {sy:.5f} subdivision 20 }}"
        rotation = _rotation(turned)                                # a Webots cylinder already stands along z (our y)
    return (f"{indent}Pose {{ translation {x:.5f} {-z:.5f} {y:.5f}{rotation}\n"
            f"{indent}  children [ Shape {{ {appearance} {geometry} }} ] }}\n")


def _device(part: dict[str, Any], body: str, bounding: str, name: str) -> str:
    """The Webots node of the part: a device where Webots has one, else a Solid."""
    device, options = part.get("webots") or ("Solid", {})
    moving = "".join(_webots_prim(p, "            ") for p in shape(part) if p.get("m") and not p.get("hide"))
    fixed = "".join(_webots_prim(p, "    ") for p in shape(part) if not p.get("m") and not p.get("hide"))
    if device in ("RotationalMotor", "LinearMotor", "PositionSensor"):
        mover = next((p for p in shape(part) if p.get("m")), {"p": [0, 0, 0]})
        pivot = mover.get("o") or [mover["p"][0], mover["p"][2]]
        ax, ay, az = pivot[0] / 1000, -pivot[1] / 1000, mover["p"][1] / 1000
        limits = "".join(f" {key}Position {options[key]}" for key in ("min", "max") if key in options)
        if device != "LinearMotor":
            motor = "" if device == "PositionSensor" else (
                f"RotationalMotor {{ name \"{name}\" maxTorque {options.get('torque', 1)} maxVelocity {options.get('velocity', 10)}{limits} }}")
            joint, axis = "HingeJoint", {"x": "1 0 0", "z": "0 -1 0"}.get(mover.get("a", "y"), "0 0 1")
            parameters = f"HingeJointParameters {{ axis {axis} anchor {ax:.5f} {ay:.5f} {az:.5f} }}"
        else:
            motor = f"LinearMotor {{ name \"{name}\" maxForce {options.get('force', 10)}{limits} }}"
            joint = "SliderJoint"
            parameters = "JointParameters { axis 1 0 0 }"
        return (f"  Solid {{\n    translation IS translation\n    rotation IS rotation\n    name IS name\n    children [\n{fixed}"
                f"      {joint} {{\n        jointParameters {parameters}\n"
                f"        device [ {motor} PositionSensor {{ name \"{name} sensor\" }} ]\n"
                f"        endPoint Solid {{\n          name \"{name} output\"\n          children [\n{moving}          ]\n        }}\n      }}\n"
                f"    ]\n    {bounding}\n  }}\n")
    extra = ""
    if device == "DistanceSensor":
        extra = (f"    type \"{options.get('type', 'generic')}\"\n    lookupTable [ 0 0 0, {options.get('max', 1.0)} {options.get('max', 1.0)} 0 ]\n"
                 + (f"    aperture {options['aperture']}\n" if "aperture" in options else ""))
    elif device == "TouchSensor":
        extra = f"    type \"{options.get('type', 'bumper')}\"\n"
    elif device == "LED":
        extra = f"    color [ {options.get('color', '1 0 0')} ]\n"
    elif device == "Camera":
        extra = f"    width {options.get('width', 64)}\n    height {options.get('height', 64)}\n"
    elif device == "Display":
        glass = panel(part)
        width, height = glass["pixels"] if glass else (options.get("width", 64), options.get("height", 64))
        extra = f"    width {width}\n    height {height}\n"
        if glass:
            # Webots draws a Display's image on its first child Shape that has a texture: a quad of exactly the
            # active area, pixel (0, 0) at the glass's dot (0, 0), columns along u and rows along v.
            (ox, oy, oz), u, v = glass["origin"], glass["u"], glass["v"]
            aw, ah = glass["active_mm"]
            corner = lambda a, b: (f"{(ox + u[0] * a + v[0] * b) / 1000:.5f} {-(oz + u[2] * a + v[2] * b) / 1000:.5f} "
                                   f"{(oy + 0.05) / 1000:.5f}")
            body = (f"      Shape {{ appearance PBRAppearance {{ baseColorMap ImageTexture {{ filtering 0 }} roughness 0.3 metalness 0 "
                    f"emissiveColorMap ImageTexture {{ filtering 0 }} emissiveColor 1 1 1 }}\n"
                    f"        geometry IndexedFaceSet {{ coord Coordinate {{ point [ {corner(0, 0)}, {corner(0, ah)}, {corner(aw, ah)}, {corner(aw, 0)} ] }}\n"
                    f"          texCoord TextureCoordinate {{ point [ 0 1, 0 0, 1 0, 1 1 ] }} coordIndex [ 0 1 2 3 -1 ] texCoordIndex [ 0 1 2 3 -1 ] }} }}\n"
                    + body)
    return (f"  {device} {{\n    translation IS translation\n    rotation IS rotation\n    name IS name\n{extra}"
            f"    children [\n{body}    ]\n    {bounding}\n  }}\n")


def proto_name(part_id: str) -> str:
    return "Embeddyn" + "".join(word.capitalize() for word in part_id.replace("_", "-").split("-"))


def webots_proto(part: dict[str, Any] | str) -> str:
    """A Webots PROTO (R2023b or newer) of the part: its shape, and its Webots device where there is one."""
    if isinstance(part, str):
        part = BY_ID[part]
    prims = shape(part)
    low, high = bounds(prims)
    size = [(high[i] - low[i]) / 1000 for i in range(3)]
    centre = [(high[i] + low[i]) / 2000 for i in range(3)]
    bounding = (f"boundingObject Pose {{ translation {centre[0]:.5f} {-centre[2]:.5f} {centre[1]:.5f} "
                f"children [ Box {{ size {size[0]:.5f} {size[2]:.5f} {size[1]:.5f} }} ] }}")
    body = "".join(_webots_prim(p, "      ") for p in prims if not p.get("hide"))
    name = proto_name(part["id"])
    device = (part.get("webots") or ("Solid",))[0]
    return (f"#VRML_SIM R2023b utf8\n# {part['model']} ({part['vendor']}). Written by embeddyn.mechatronics.arduino_parts.\n"
            f"# Webots node: {device}{'' if device == 'Solid' else ' (put it below a Robot: Webots accepts devices only there)'}. Pins: {', '.join(part['pins']) or 'none'}.\n"
            f"PROTO {name} [\n  field SFVec3f translation 0 0 0\n  field SFRotation rotation 0 0 1 0\n"
            f"  field SFString name \"{part['id']}\"\n]\n{{\n{_device(part, body, bounding, part['id'])}}}\n")


def write_protos(directory: Path, ids: list[str] | None = None) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for part_id in ids or list(BY_ID):
        path = directory / f"{proto_name(part_id)}.proto"
        path.write_text(webots_proto(part_id), encoding="utf-8")
        written.append(path)
    return written


def webots_world(path: Path, ids: list[str] | None = None, columns: int = 8) -> Path:
    """A Webots world with the parts in rows on a table top, their PROTO files in ``protos/`` next to it.

    The parts are the children of one Robot (``bench``): Webots accepts devices and motorised joints only below a
    Robot, and a controller of that robot reaches every device by the part's id."""
    ids = ids or list(BY_ID)
    protos = write_protos(path.parent / "protos", ids)
    lines = ["#VRML_SIM R2023b utf8", ""]
    lines += [f'EXTERNPROTO "protos/{proto.name}"' for proto in protos]
    lines += ["", "WorldInfo { basicTimeStep 16 }",
              "Viewpoint { orientation -0.28 0.28 0.92 1.65 position 0.05 -0.75 0.55 }",
              "Background { skyColor [ 0.75 0.85 0.95 ] }",
              "DirectionalLight { direction -0.4 0.5 -1 intensity 2 }",
              "Solid { translation 0 0 -0.01 children [ Shape { appearance PBRAppearance { baseColor 0.85 0.8 0.7 roughness 0.9 metalness 0 } "
              "geometry Box { size 2 2 0.02 } } ] boundingObject Box { size 2 2 0.02 } }"]
    lines.append('Robot { name "bench" controller "<none>" children [')
    x = y = row_depth = 0.0
    for index, part_id in enumerate(ids):
        low, high = bounds(shape(part_id))
        width, depth = (high[0] - low[0]) / 1000, (high[2] - low[2]) / 1000
        if index % columns == 0 and index:
            x, y, row_depth = 0.0, y + row_depth + 0.03, 0.0
        lift = max(0.0, -low[1] / 1000)                                  # legs and pins stand on the table
        lines.append(f'  {proto_name(part_id)} {{ translation {x + width / 2 - 0.45:.4f} {0.4 - y - depth / 2:.4f} {lift:.4f} name "{part_id}" }}')
        x, row_depth = x + width + 0.03, max(row_depth, depth)
    lines.append("] }")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args.pop(0) if args else "summary"
    if command == "write":
        ASSET.write_text(asset_text(), encoding="utf-8")
        print(f"{ASSET}: {len(BY_ID)} parts")
    elif command == "check":
        if not ASSET.is_file() or ASSET.read_text(encoding="utf-8") != asset_text():
            print(f"{ASSET} is out of date: run `python -m embeddyn.mechatronics.arduino_parts write`", file=sys.stderr)
            return 1
    elif command == "proto":
        print(f"{len(write_protos(Path(args[0]), args[1:] or None))} PROTO files in {args[0]}")
    elif command == "world":
        print(webots_world(Path(args[0]), args[1:] or None))
    else:
        from collections import Counter
        print(dict(Counter(p["kind"] for p in parts())), dict(Counter(tier(p) for p in parts())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
