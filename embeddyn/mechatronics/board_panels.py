"""Pictures of real dev boards for the Lab's board card: every part where it sits on the board, in millimetres.

A panel is plain data: the board's size and a list of shapes drawn in order by ``gui/static/boardpanel.js``. The live
ones name the board's own signals: ``button`` (a tactile switch you can press), ``led`` and ``display``; a shape with
``toggle`` switches that signal on a click. Origin: the top left corner, with the silkscreen text upright.
"""
from __future__ import annotations

from typing import Any

from .boardkit import formfactors

SILK, PASSIVE, TIN = "#e9efe9", "#b9a98c", "#c9ccd0"


def _text(x: float, y: float, text: str, size: float = 1.5, anchor: str = "middle", turn: float = 0,
          fill: str = SILK, weight: str = "normal") -> dict[str, Any]:
    return {"type": "text", "x": x, "y": y, "text": text, "size": size, "anchor": anchor, "turn": turn, "fill": fill,
            "weight": weight}


def _chip(x: float, y: float, w: float, h: float, lines: tuple[str, ...], pins: tuple[int, int], size: float = 1.1,
          pitch: float = 0.5) -> dict[str, Any]:
    """A package centred at (x, y): ``pins`` along the top and bottom edges and along the sides."""
    return {"type": "chip", "x": x, "y": y, "w": w, "h": h, "lines": list(lines), "pins": list(pins), "size": size,
            "pitch": pitch}


def _button(signal: str, x: float, y: float, ref: str, label: str, key: str = "") -> dict[str, Any]:
    return {"type": "button", "signal": signal, "x": x, "y": y, "ref": ref, "label": label, "key": key}


def _header(x: float, y: float, rows: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Two columns of 2.54 mm holes, the pin names outside them."""
    out: list[dict[str, Any]] = []
    for k, (left, right) in enumerate(rows):
        row = round(y + 2.54 * k, 2)
        out += [{"type": "pad", "x": x, "y": row}, {"type": "pad", "x": x + 2.54, "y": row},
                _text(x - 1.2, row + 0.5, left, 1.12, "end"), _text(x + 3.74, row + 0.5, right, 1.12, "start")]
    return out


# Measured from a photo of the board, rectified on the 2.54 mm pin grid of its two headers (0.6 pixel rms).
EK_LM3S2965: dict[str, Any] = {
    "name": "EK-LM3S2965", "width": 62.2, "height": 104.4, "color": "#11483f",
    "shapes": [
        *({"type": "hole", "x": x, "y": y, "r": 1.6} for x, y in ((3.2, 7.9), (59.0, 7.9), (3.2, 100.6), (59.0, 100.6))),
        # the JTAG/SWD connector, the debug LED
        _text(2.7, 4.1, "DEBUG OUT", 1.6, "start"),
        {"type": "led", "x": 8.2, "y": 5.9, "color": "#ff3b30", "signal": "debug_out", "label": "DEBUG OUT (LED2)"},
        {"type": "boxheader", "x": 14.8, "y": 0.2, "w": 35.1, "h": 10.6, "columns": 10, "label": "P3",
         "toggle": "debug_out", "title": "JTAG/SWD (P3): click to plug in a board for the on-board debugger to work on"},
        _text(29.6, 15.4, "JTAG/SWD", 1.8),
        # navigation buttons, select, reset
        _button("up", 8.2, 13.3, "SW3", "up (PF4)", "ArrowUp"),
        _button("left", 4.3, 23.9, "SW5", "left (PF6)", "ArrowLeft"),
        _button("right", 12.1, 23.9, "SW6", "right (PF7)", "ArrowRight"),
        _button("down", 8.3, 34.1, "SW4", "down (PF5)", "ArrowDown"),
        _button("reset", 54.7, 13.3, "SW1", "RESET", "r"),
        _button("select", 54.7, 34.1, "SW2", "SELECT (PG4)", " "),
        *({"type": "polygon", "points": points, "fill": "#8fa39c"} for points in (
            "7.3,9.4 9.1,9.4 8.2,7.5", "7.4,38.4 9.2,38.4 8.3,40.3", "4.2,17.2 4.2,19 2.3,18.1", "12.2,17.2 12.2,19 14.1,18.1")),
        _text(60.1, 13.6, "RESET", 1.8, "middle", -90),
        _text(53.6, 29.4, "SELECT", 1.6),
        _text(1.9, 34.6, "POWER", 1.6, "middle", -90),
        _text(61.3, 35.4, "STATUS", 1.6, "middle", -90),
        {"type": "led", "x": 3.8, "y": 34.8, "color": "#34c759", "state": "power", "label": "POWER (LED3)", "turn": 90},
        {"type": "led", "x": 58.9, "y": 34.8, "color": "#34c759", "signal": "status", "label": "STATUS (LED1, PG2)",
         "turn": 90},
        {"type": "rect", "x": 50.6, "y": 20.6, "w": 3.4, "h": 4.2, "fill": "#8d9298", "r": 0.3},
        _chip(56.2, 23.5, 2.6, 1.7, (), (3, 0), pitch=0.95),
        # the OLED: glass, flex connector at the bottom, 28.5 x 21.4 mm of pixels
        {"type": "rect", "x": 16.2, "y": 17.4, "w": 34.0, "h": 28.6, "fill": "#2a3340", "stroke": "#9fb0bd", "r": 0.4},
        {"type": "rect", "x": 17.0, "y": 43.0, "w": 32.4, "h": 2.2, "fill": "#b8b59c", "r": 0.2},
        {"type": "rect", "x": 25.0, "y": 41.6, "w": 16.0, "h": 1.3, "fill": "#7a4f1d", "r": 0.2},
        {"type": "display", "signal": "oled", "x": 19.0, "y": 19.3, "w": 28.5, "h": 21.4},
        _text(31.0, 49.3, "LM3S2965 CAN EVAL BOARD", 1.95),
        *({"type": "rect", "x": round(16.2 + 2.56 * k, 2), "y": y, "w": 0.9, "h": 0.6, "fill": TIN}
          for k in range(12) for y in (50.1, 51.6)),
        _text(31.0, 54.6, "LUMINARY MICRO", 2.0, weight="bold"),
        # the pin headers
        *_header(5.8, 41.1, [("GND", "+3.3V"), ("C1-", "C0+"), ("CCP3", "C0-"), ("Fault", "CCP4"), ("GND", "IDX0"),
                             ("ADC1", "ADC0"), ("ADC3", "ADC2"), ("GND", "CAN0RX*"), ("U1RX", "CAN0TX*"),
                             ("*PWM1", "U1TX"), ("GND", "PWM0*"), ("U2TX", "U2RX"), ("C2-", "C2+*"), ("C1+", "PHA0"),
                             ("PHB1", "U0RX*"), ("*U0TX", "SSI0CLK*"), ("*SFSS", "SSI0RX*"), ("*SSITX", "SCL1"),
                             ("SDA1", "PHA1"), ("GND", "+3.3V")]),
        *_header(54.2, 41.1, [("12V", "+5V"), ("GND", "GND"), ("PB7", "PWM2"), ("PWM3", "IDX1"), ("PHB0", "PC2*"),
                              ("*PC3", "SSI1TX"), ("GND", "SSI1RX"), ("SSI1FSS", "SSI1CK"), ("SDA0", "SCL0"),
                              ("CCP2", "GND"), ("CAN1TX", "CCP0"), ("PWM5", "PWM4"), ("OSC32O", "PF4"),
                              ("CAN1RX", "OS32I"), ("PF6", "PF5"), ("PG4", "PF7"), ("CCP5", "GND")]),
        # the microcontroller, the on-board debugger, the CAN transceiver and connectors
        _chip(32.0, 65.8, 14.0, 14.0, ("LM3S2965", "IQC50A2X"), (25, 25), 1.5),
        *({"type": "rect", "x": x, "y": y, "w": w, "h": h, "fill": PASSIVE, "r": 0.1} for x, y, w, h in (
            (27.4, 55.0, 1.9, 1.0), (34.3, 55.0, 1.9, 1.0), (19.2, 61.5, 1.2, 2.6), (20.5, 69.4, 1.0, 2.2),
            (43.8, 62.7, 1.0, 2.2), (43.8, 66.6, 1.0, 2.2), (31.1, 75.7, 0.9, 2.3), (34.5, 75.7, 0.9, 2.3),
            (42.6, 77.7, 2.3, 1.0), (46.9, 77.7, 2.3, 1.0), (16.5, 83.1, 2.8, 1.2), (36.0, 81.6, 2.1, 1.0),
            (36.0, 83.6, 2.1, 1.0), (36.0, 85.6, 2.1, 1.0), (24.0, 86.2, 1.0, 2.4), (45.0, 93.0, 2.2, 1.0))),
        {"type": "rect", "x": 25.3, "y": 79.8, "w": 7.8, "h": 4.6, "fill": "#8e8a86", "stroke": "#c8c4bd", "r": 0.5},
        _chip(28.5, 88.3, 3.9, 4.9, ("VP1050",), (0, 4), 0.8, 1.27),
        _chip(17.8, 88.2, 3.1, 3.6, (), (0, 4), 0.7, 0.8),
        _chip(45.6, 86.6, 7.0, 7.0, ("FTDI", "FT2232D"), (12, 12), 1.2),
        _chip(53.5, 87.5, 2.9, 4.9, ("93C46",), (0, 4), 0.7, 1.1),
        _chip(50.8, 98.7, 7.0, 7.0, ("LC4032V",), (12, 12), 1.2),
        {"type": "rect", "x": 57.2, "y": 85.0, "w": 3.9, "h": 10.6, "fill": "#aaa59a", "stroke": "#d9d5c9", "r": 1.9},
        _text(4.6, 94.4, "USB TO", 1.6), _text(4.2, 96.5, "JTAG/", 1.6), _text(3.6, 98.6, "SWD", 1.6),
        {"type": "rect", "x": 11.0, "y": 97.8, "w": 7.6, "h": 8.0, "fill": "#c5c8cb", "stroke": "#8f9499", "r": 0.5},
        {"type": "rect", "x": 12.2, "y": 100.6, "w": 5.2, "h": 4.8, "fill": "#c9741a", "r": 0.4},
        {"type": "boxheader", "x": 21.4, "y": 93.2, "w": 21.6, "h": 10.9, "columns": 5, "label": "CAN"},
    ],
}

# The CAN connector of the kit: 10 pins, 2.54 mm, for the flat cable between the two boards. Pins from the schematics of TI's
# EK-LM3S8962 user's manual (SPMU032: P1, and P100 of the same device board); the LM3S2965 takes the same cable and board.
# ``like``: a box header of RouteCore's catalogue with the same pins and pitch, not the part that TI fitted.
_CAN_PINS = {"1": "GND", "3": "CANL", "4": "CANH", "5": "GND", "8": "+5V"}
CONNECTORS: dict[str, list[dict[str, Any]]] = {
    "ek_lm3s2965": [{"id": "CAN", "label": "CAN bus", "like": "61201021621", "shape": "CAN", "pins": _CAN_PINS}],
    "lm3s2110_can_device": [{"id": "P100", "label": "CAN bus", "like": "61201021621", "shape": "P100", "pins": _CAN_PINS}],
}


def _pads(x: float, y: float, columns: int, rows: int) -> list[dict[str, Any]]:
    return [{"type": "pad", "x": round(x + 2.54 * i, 2), "y": round(y + 2.54 * j, 2)} for j in range(rows) for i in range(columns)]


# 1.60 x 2.45 inches; placement from figures 1-2 and B-3 of TI's EK-LM3S8962 user's manual (SPMU032), whose kit has the
# same device board.
LM3S2110_CAN_DEVICE: dict[str, Any] = {
    "name": "LM3S2110 CAN device board", "width": 40.6, "height": 62.2, "color": "#124a3c",
    "shapes": [
        *({"type": "hole", "x": x, "y": y, "r": 1.6} for x, y in ((3.0, 14.6), (36.9, 13.9), (2.9, 59.6), (37.3, 59.6))),
        _text(0.7, 2.1, "STATUS", 1.7, "start"), _text(40.0, 2.1, "POWER", 1.7, "end"),
        {"type": "led", "x": 1.9, "y": 5.2, "color": "#34c759", "signal": "status", "label": "STATUS (LED100, PF2)", "turn": 90},
        {"type": "led", "x": 39.1, "y": 5.2, "color": "#34c759", "state": "power", "label": "POWER (LED101)", "turn": 90},
        {"type": "boxheader", "x": 4.0, "y": 2.4, "w": 34.0, "h": 9.2, "columns": 10, "label": "P101"},
        _text(20.9, 14.9, "LUMINARY MICRO", 1.9, weight="bold"),
        *_pads(13.2, 16.8, 7, 2), *_pads(2.9, 21.7, 2, 9), *_pads(36.3, 24.1, 2, 10), *_pads(13.2, 44.4, 7, 2),
        *(_text(x, y, text, 1.1) for x, y, text in (
            (1.4, 22.1, "2"), (7.2, 22.1, "1"), (1.2, 42.4, "18"), (7.4, 42.4, "17"), (13.1, 21.5, "65"), (28.6, 21.5, "53"),
            (34.6, 27.1, "49"), (34.6, 37.3, "41"), (13.2, 43.3, "19"), (13.2, 49.2, "20"), (28.6, 49.2, "32"))),
        {"type": "rect", "x": 3.2, "y": 17.4, "w": 4.6, "h": 3.4, "fill": "#1f7a5c", "r": 0.1},
        _chip(9.7, 19.1, 3.1, 3.5, (), (0, 3), 0.7, 0.9),
        _button("reset", 35.4, 19.8, "SW102", "RESET", "r"),
        _text(32.4, 24.3, "RESET", 1.4),
        _text(21.0, 23.2, "LM3S2110", 1.6),
        _chip(21.0, 31.9, 12.6, 12.6, ("LM3S2110", "IQC25A2E"), (25, 25), 1.4),
        _text(20.5, 42.9, "CAN DEVICE", 1.8),
        *({"type": "rect", "x": x, "y": y, "w": 2.0, "h": 1.0, "fill": PASSIVE, "r": 0.1} for x, y in (
            (8.4, 15.4), (8.4, 23.2), (8.4, 26.2), (8.4, 29.0), (8.4, 32.4), (8.4, 35.3), (8.4, 36.9), (30.8, 28.8),
            (30.8, 31.9), (30.8, 35.3), (30.8, 38.1), (30.0, 15.2))),
        {"type": "rect", "x": 30.1, "y": 40.0, "w": 4.5, "h": 8.0, "fill": "#8e8a86", "stroke": "#c8c4bd", "r": 0.5},
        _button("up", 6.1, 47.0, "SW100", "volume up (PF0)", "+"),
        _button("down", 6.1, 54.1, "SW101", "volume down (PF1)", "-"),
        {"type": "polygon", "points": "9.6,48.3 11.2,48.3 10.4,46.1", "fill": "#8fa39c"},
        {"type": "polygon", "points": "9.6,52.8 11.2,52.8 10.4,55", "fill": "#8fa39c"},
        _chip(37.1, 52.4, 4.9, 3.9, ("VP1050",), (4, 0), 0.8, 1.27),
        {"type": "boxheader", "x": 11.9, "y": 51.2, "w": 21.6, "h": 9.2, "columns": 5, "label": "P100"},
        _text(29.8, 61.7, "CAN", 1.6),
    ],
}



def _plain(name: str, form: formfactors.Format, chip: dict[str, Any], *shapes: dict[str, Any],
           title: tuple[float, float] | None = None) -> dict[str, Any]:
    """A board of a common format: its connectors from there, its chip, and what is its own."""
    width, height = form.size
    x, y = title or (width / 2, height - 1.6)
    ink = "#1c2530" if form.color == "#f2f4f5" else SILK
    return {"name": name, "width": width, "height": height, "color": form.color,
            "shapes": [*formfactors.drawing(form), chip, *shapes, _text(x, y, name, round(min(2.4, 1.3 * width / len(name)), 1), fill=ink)]}


def _led(signal: str, x: float, y: float, color: str, label: str, turn: float = 0) -> dict[str, Any]:
    return {"type": "led", "x": x, "y": y, "color": color, "signal": signal, "label": label, "turn": turn}


def _key(x: float, y: float, label: str) -> dict[str, Any]:
    """A button the board in Renode does not have."""
    return {"type": "key", "x": x, "y": y, "w": 6.2, "h": 6.2, "label": label}


GREEN, ORANGE, RED = "#34c759", "#ff9f0a", "#ff3b30"
_FORM = {form.id: form for form in formfactors.FORMATS}


def _nucleo_l476rg(name: str) -> dict[str, Any]:
    # ST UM1724, figures 4 (top layout) and 5 (mechanical drawing)
    return _plain(name, _FORM["nucleo64"], _chip(33.4, 58.5, 10.0, 10.0, ("STM32", "L476RG"), (16, 16), 1.4),
                  _led("ld2", 43.1, 44.1, GREEN, "LD2 (PA5)"), _button("b1", 28.0, 30.4, "B1", "USER"), _key(44.0, 30.4, "B2 RESET"))


# ST UM2160, figures 4 (top layout) and 6 (mechanical drawing)
STM32L496G_DISCO = _plain(
    "32L496GDISCOVERY", formfactors.Format("l496disco", "", (130.0, 67.0), color="#f2f4f5"), _chip(72.5, 30.5, 7.0, 7.0, ("STM32", "L496AG"), (0, 0), 1.1),
    {"type": "display", "signal": "lcd", "x": 5.2, "y": 18.8, "w": 31.6, "h": 31.6},
    _led("ld2", 37.5, 3.1, GREEN, "LD2 (PB13)"), *({**_button(name, 14.3, y, "B2", f"joystick {name}"), "w": 3.8, "h": 3.8} for name, y in (("up", 54.1), ("sel", 58.3), ("down", 62.5))),
    _key(37.1, 59.2, "B1 RESET"), {"type": "boxheader", "x": 50.0, "y": 0.4, "w": 18.0, "h": 5.0, "columns": 12, "label": "CN1"},
    {"type": "plug", "style": "micro", "x": 72.9, "y": 64.5, "w": 7.6, "h": 5.6, "edge": "bottom"}, title=(72.5, 56.0))

# ST UM1775, figures 3 (top layout) and 12 (mechanical drawing)
STM32L0538_DISCO = _plain(
    "32L0538DISCOVERY", formfactors.Format("l0538disco", "", (55.88, 120.02), (("pins", 6.35, 43.18, 1, 25), ("pins", 49.53, 43.18, 1, 25), ("pins", 6.35, 20.35, 1, 6)),
                                           (("mini", 27.9, 4.0, "top"), ("mini", 47.6, 4.0, "top")), color="#f2f4f5"),
    {"type": "rect", "x": 14.6, "y": 33.4, "w": 30.4, "h": 61.2, "fill": "#e4e4de", "stroke": "#b9bcc0", "r": 0.5},
    {"type": "display", "signal": "epaper", "x": 17.9, "y": 38.0, "w": 23.8, "h": 48.6, "rotate": 90},
    _led("ld3", 9.35, 91.9, GREEN, "LD3 (PB4)"), _led("ld4", 11.0, 91.9, RED, "LD4 (PA5)"),
    _button("b1", 15.1, 100.3, "B1", "USER"), _key(40.8, 100.3, "B2 RESET"),
    {"type": "rect", "x": 2.8, "y": 107.6, "w": 50.2, "h": 9.8, "fill": "#24563a", "r": 0.3}, title=(27.9, 29.0))

# Arduino's datasheets A000066 and A000067, "Board topology"
ARDUINO_UNO = _plain(
    "Arduino UNO R3", _FORM["uno"], _chip(46.2, 36.9, 35.0, 6.6, ("ATMEGA328P-PU",), (14, 0), 1.9, 2.54), _led("l", 27.8, 11.0, ORANGE, "L (pin 13)"),
    _key(6.2, 3.9, "RESET"), {"type": "rect", "x": 0, "y": 41.4, "w": 12.8, "h": 9.0, "fill": "#17181a", "r": 0.4}, title=(47.0, 13.0))
ARDUINO_MEGA = _plain(
    "Arduino Mega 2560", _FORM["mega"], _chip(50.9, 24.9, 14.0, 14.0, ("ATMEGA2560", "16AU"), (25, 25), 1.4), _led("l", 27.8, 11.2, ORANGE, "L (pin 13)"),
    _key(6.2, 4.5, "RESET"), {"type": "rect", "x": 0, "y": 41.4, "w": 11.6, "h": 9.0, "fill": "#17181a", "r": 0.4}, title=(60.0, 12.0))

# Raspberry Pi's Pico datasheet, figure 3 (mechanical drawing); the LED and the chip measured on its photo
RASPBERRY_PI_PICO = _plain("Pico", _FORM["pico"], _chip(10.6, 25.7, 7.0, 7.0, ("RP2040",), (14, 14), 1.1, 0.4), _led("led", 4.7, 7.4, GREEN, "LED (GP25)"), _key(14.0, 13.9, "BOOTSEL"))

PANELS: dict[str, dict[str, Any]] = {
    "ek_lm3s2965": EK_LM3S2965, "lm3s2110_can_device": LM3S2110_CAN_DEVICE, "nucleo_l476rg": _nucleo_l476rg("NUCLEO-L476RG"),
    "nucleo_l476rg_iks01a2": _nucleo_l476rg("NUCLEO-L476RG + IKS01A2"), "stm32l496g_disco": STM32L496G_DISCO, "stm32l0538_disco": STM32L0538_DISCO,
    "arduino_uno": ARDUINO_UNO, "arduino_mega_2560": ARDUINO_MEGA, "raspberry_pi_pico": RASPBERRY_PI_PICO}
