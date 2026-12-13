"""The shapes boards share: sizes, connectors and where they sit, from the makers' mechanical drawings.

Places are millimetres from the top left corner, in the position named. A header is (what, x, y, columns, rows) with the
centre of its first pin; ``socket`` stands 8.5 mm high and takes wires, ``pins`` stick up, ``holes`` are bare."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

PITCH = 2.54


@dataclass(frozen=True)
class Format:
    id: str
    pattern: str                                           # in the board's Zephyr name or its title
    size: tuple[float, float]
    headers: tuple[tuple[str, float, float, int, int], ...] = ()
    usb: tuple[tuple[str, float, float, str], ...] = ()    # (micro | mini | c | b, x, y, the edge it looks out of)
    chip: tuple[float, float] | None = None                # where the microcontroller usually is
    holes: tuple[tuple[float, float, float], ...] = ()
    color: str = ""
    connector: str = ""                                    # a connector of the devicetree that tells it as well


def _uno(x: float = 0.0, y: float = 0.0) -> tuple[tuple[str, float, float, int, int], ...]:
    """The four Arduino UNO R3 connectors of a board that lies with its USB to the left; x, y: its corner."""
    return (("socket", x + 18.796, y + 2.54, 10, 1), ("socket", x + 45.72, y + 2.54, 8, 1),
            ("socket", x + 27.94, y + 50.8, 8, 1), ("socket", x + 50.8, y + 50.8, 6, 1))


def _turned(rows: tuple[tuple[str, float, float, int, int], ...], height: float) -> tuple[tuple[str, float, float, int, int], ...]:
    """The same a quarter turn clockwise: what was on the left is on top."""
    return tuple((what, height - y - (n - 1) * PITCH, x, n, m) for what, x, y, m, n in rows)


_UNO_PORTRAIT = _turned(_uno(), 53.34)
_MORPHO = (("pins", 3.25, 34.24, 2, 19), ("pins", 64.21, 34.24, 2, 19))

FORMATS: tuple[Format, ...] = (
    Format("nucleo144", r"^nucleo_\w+?z[a-z]([_-][qp])?$|^nucleo_(n657|h7s3l8|wba65|h563zi)|nucleo[_ -]?144", (70.0, 133.35),
           (("socket", 10.87, 38.1, 2, 8), ("socket", 10.87, 60.96, 2, 15), ("socket", 56.59, 31.75, 2, 10), ("socket", 56.59, 58.42, 2, 17),
            ("holes", 3.25, 30.48, 2, 35), ("holes", 64.21, 30.48, 2, 35)), (("micro", 48.0, 2.5, "top"),), (34.8, 61.8), color="#f2f4f5"),
    Format("nucleo32", r"^nucleo_\w+k[468bc]$|nucleo[_ -]?32\b", (18.54, 50.29), (("pins", 1.65, 8.2, 1, 15), ("pins", 16.89, 8.2, 1, 15)),
           (("micro", 9.27, 2.4, "top"),), (9.3, 31.0), color="#f2f4f5"),
    Format("nucleo64", r"nucleo", (70.0, 82.5), (*_MORPHO, *((w, x + 8.33, y + 16.9, m, n) for w, x, y, m, n in _UNO_PORTRAIT)),
           (("mini", 46.0, 3.5, "top"),), (33.4, 58.5), ((10.5, 29.0, 1.6), (59.0, 26.0, 1.6)), "#f2f4f5"),
    Format("stm32f4disco", r"stm32f4.?_?disco|stm32f411e_disco|stm32f3_disco$", (66.0, 97.0), (("pins", 6.2, 34.3, 2, 25), ("pins", 57.6, 34.3, 2, 25)),
           (("mini", 32.5, 3.5, "top"),), (32.9, 48.5), color="#0e5a34"),
    Format("stm32f429disc1", r"stm32f429i_disc1|stm32f429.*disc", (66.0, 119.3), (("pins", 6.2, 33.8, 2, 32), ("pins", 57.6, 33.8, 2, 32)),
           (("mini", 33.0, 3.5, "top"),), None, color="#2f6a3a"),
    Format("uno_r4", r"arduino_uno_r4", (68.6, 53.4), _uno(), (("c", 3.0, 14.4, "left"),), (44.3, 21.9), color="#00737c"),
    Format("uno", r"arduino.*uno|uno[_ ]?r[34]|\buno\b", (68.6, 53.4), _uno(), (("b", 5.0, 15.2, "left"),), (44.5, 22.0),
           ((13.97, 2.54, 1.6), (15.24, 50.8, 1.6), (66.04, 17.78, 1.6), (66.04, 45.72, 1.6)), "#00737c"),
    Format("mega", r"arduino.*(mega|due|giga)", (101.6, 53.34), (*_uno(), ("socket", 93.98, 5.08, 2, 18), ("socket", 68.58, 50.8, 8, 1), ("socket", 68.58, 2.54, 8, 1)),
           (("b", 5.0, 15.2, "left"),), (58.0, 26.0), color="#00737c"),
    Format("iotnode", r"disco_l475_iot1|b_l4s5i_iot01a", (89.0, 61.0), tuple((w, x + 9.5, y + 3.5, m, n) for w, x, y, m, n in _uno()), (("micro", 37.0, 2.5, "top"),), (41.0, 29.5), color="#123a66"),
    Format("mkr", r"arduino.*mkr", (61.5, 25.0), (("socket", 14.0, 2.4, 14, 1), ("socket", 14.0, 22.7, 14, 1)), (("micro", 2.5, 12.5, "left"),), (34.0, 12.5), color="#00737c"),
    Format("nano", r"arduino.*nano|nano[_ ]?33|nano_every", (45.0, 18.0), (("pins", 4.6, 1.4, 15, 1), ("pins", 4.6, 16.6, 15, 1)), (("micro", 2.5, 9.0, "left"),), (24.0, 9.0), color="#00458a"),
    Format("pico", r"\bpico2?w?\b|rpi_pico|pico_(plus|2)|rp2\d{3}_zero_x", (21.0, 51.0), (("holes", 1.61, 1.37, 1, 20), ("holes", 19.39, 1.37, 1, 20)),
           (("micro", 10.5, 1.3, "top"),), (10.6, 24.6), ((4.8, 2.0, 1.05), (16.2, 2.0, 1.05), (4.8, 49.0, 1.05), (16.2, 49.0, 1.05)), "#1f7a43", "pico_header"),
    Format("feather", r"feather|thing_plus", (50.8, 22.86), (("holes", 16.51, 1.27, 12, 1), ("holes", 6.35, 21.59, 16, 1)), (("c", 3.0, 11.43, "left"),), (30.0, 11.0),
           ((2.54, 2.54, 1.3), (48.26, 2.54, 1.3), (48.26, 20.32, 1.3), (2.54, 20.32, 1.3)), "#1c1c1e", "feather_header"),
    Format("xiao", r"xiao|qt_?py", (17.8, 21.0), (("holes", 1.28, 2.88, 1, 7), ("holes", 16.52, 2.88, 1, 7)), (("c", 8.9, 2.2, "top"),), (8.9, 12.0), color="#1c1c1e", connector="xiao_d"),
    Format("itsybitsy", r"itsybitsy", (35.8, 17.8), (("holes", 1.8, 1.3, 14, 1), ("holes", 1.8, 16.5, 14, 1)), (("micro", 2.5, 8.9, "left"),), (20.0, 9.0), color="#1c1c1e"),
    Format("blackpill", r"blackpill", (20.78, 52.81), (("holes", 2.77, 2.3, 1, 20), ("holes", 18.01, 2.3, 1, 20)), (("c", 10.4, 3.0, "top"),), (10.4, 24.0), color="#18181a"),
    Format("bluepill", r"bluepill|stm32_min_dev", (22.86, 53.34), (("pins", 3.81, 2.5, 1, 20), ("pins", 19.05, 2.5, 1, 20)), (("micro", 11.43, 2.5, "top"),), (11.43, 26.0), color="#17479e"),
    Format("teensy4x", r"teensy_?41", (17.78, 60.96), (("holes", 1.27, 1.27, 1, 24), ("holes", 16.51, 1.27, 1, 24)), (("micro", 8.9, 2.0, "top"),), (8.9, 22.0), color="#16532f"),
    Format("teensy40", r"teensy_?40", (17.78, 35.56), (("holes", 1.27, 1.27, 1, 14), ("holes", 16.51, 1.27, 1, 14)), (("micro", 8.9, 2.0, "top"),), (8.9, 16.0), color="#16532f"),
    Format("esp32devkitc", r"esp32_devkitc|esp32.*devkitc$", (27.9, 54.4), (("pins", 1.27, 8.0, 1, 19), ("pins", 26.63, 8.0, 1, 19)), (("micro", 13.95, 52.0, "bottom"),), (13.95, 14.0), color="#18181a"),
    Format("frdm", r"frdm_k(l\d\dz|64f|22f|82f)|frdm.*(kl\d\dz|k64f|k22f|k82f)", (81.0, 53.3), tuple((w, x + 8.4, y, m, n) for w, x, y, m, n in _uno()), (("mini", 3.0, 14.0, "left"), ("mini", 3.0, 40.0, "left")), (56.0, 30.0), color="#1d2150"),
    Format("nrfdk", r"nrf5\w*dk|nrf9160dk", (136.0, 63.5), tuple((w, x + 16.0, y + 5.1, m, n) for w, x, y, m, n in _uno()), (("micro", 3.0, 31.0, "left"),), (42.0, 36.0), color="#0d4f86"),
    Format("microbit", r"micro_?bit", (52.0, 42.0), (), (("micro", 26.0, 2.0, "top"),), (15.0, 20.0), color="#17181a"),
    Format("launchpad_mspm0", r"lp_mspm0g3507|lp_mspm0l1306|lp_mspm0g3519", (101.0, 58.0), (("pins", 5.0, 5.5, 2, 10), ("pins", 46.0, 5.5, 2, 10)), (("micro", 98.0, 12.0, "right"),), (37.0, 32.0), color="#b3131b"),
    Format("rpi", r"rpi_[2345]b?$|raspberry pi [2-5]", (85.0, 56.0), (("pins", 8.37, 4.77, 20, 2),), (("c", 11.2, 53.0, "bottom"),), (29.0, 27.0), color="#1f7a43"),
    Format("rpizero", r"rpi_zero", (65.0, 30.0), (("holes", 8.37, 4.77, 20, 2),), (("micro", 41.4, 28.0, "bottom"),), (28.0, 16.0), color="#1f7a43"),
)


# Where the parts are on boards whose manual does not tell in words: measured on the maker's photo. {board: {part's id in
# the devicetree, or "mcu": (x, y)}}
PLACES: dict[str, dict[str, tuple[float, float]]] = {
    "rpi_pico": {"led0": (4.7, 7.4), "mcu": (10.6, 25.7)},
    "nrf52840dk": {"led0": (112.6, 8.6), "led1": (119.1, 8.6), "led2": (112.6, 12.5), "led3": (119.1, 12.5), "button0": (106.7, 50.7), "button1": (117.2, 50.7),
                   "button2": (106.7, 60.7), "button3": (117.2, 60.7), "mcu": (43.5, 37.7)},
    "lp_mspm0g3507": {"led0": (64.3, 2.1), "btn0": (56.8, 55.8), "btn1": (56.8, 1.9), "mcu": (35.5, 31.2)},
    "frdm_kl25z": {"rgb": (51.0, 34.6), "mcu": (41.0, 20.6)},
    "bbc_microbit_v2": {"buttona": (5.8, 21.5), "buttonb": (46.4, 21.5)},
    "arduino_uno_r4": {"green_led": (28.2, 10.8), "mcu": (44.3, 21.9)},
}


def find(name: str, title: str = "", connectors: tuple[str, ...] = ()) -> Format | None:
    """The format of a board, from its name, else from a connector that only one format has."""
    for text in (name.lower(), title.lower()):
        for form in FORMATS:
            if text and re.search(form.pattern, text):
                return form
    return next((f for f in FORMATS if f.connector and any(f.connector in c for c in connectors)), None)


def drawing(form: Format) -> list[dict[str, Any]]:
    """The connectors and holes as shapes of a board's picture. A photo shows them already: there they only add height."""
    out: list[dict[str, Any]] = []
    for what, x, y, columns, rows in form.headers:
        out.append({"type": "header", "style": what, "x": round(x, 2), "y": round(y, 2), "columns": columns, "rows": rows, "in_photo": True})
    for what, x, y, edge in form.usb:
        w, d = {"micro": (7.6, 5.6), "mini": (7.7, 9.2), "c": (9.0, 7.4), "b": (12.0, 16.2)}[what]
        out.append({"type": "plug", "style": what, "x": x, "y": y, "w": w if edge in ("top", "bottom") else d, "h": d if edge in ("top", "bottom") else w, "edge": edge, "in_photo": True})
    for x, y, r in form.holes:
        out.append({"type": "hole", "x": x, "y": y, "r": r, "in_photo": True})
    return out


def quarter(shape: dict[str, Any], height: float) -> dict[str, Any]:
    """A shape after a quarter turn clockwise of its board, which was ``height`` high."""
    out = dict(shape)
    if shape["type"] == "header":
        out.update(x=round(height - shape["y"] - (shape["rows"] - 1) * PITCH, 2), y=shape["x"], columns=shape["rows"], rows=shape["columns"])
        return out
    out.update(x=round(height - shape["y"], 2), y=shape["x"])
    if "w" in shape:
        out.update(w=shape["h"], h=shape["w"])
    if shape.get("edge"):
        out["edge"] = {"top": "right", "right": "bottom", "bottom": "left", "left": "top"}[shape["edge"]]
    if shape["type"] == "chip" and shape.get("pins"):
        out["pins"] = shape["pins"][::-1]
    return out
