"""Board descriptions from what already exists of a board: its KiCad layout, its CubeMX project, a board file of Renode
or a photo. What cannot be worked out is listed as a finding, so a person can finish it in the Lab."""
from __future__ import annotations

import math
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..importer.ioc import IocProject, find_ioc, read_ioc
from ..importer.kicad_netlist import (Component, Net, Netlist, Node, _child, _children, _value, find_netlist, parse_sexpr,
                                      read_netlist)
from . import chips, sensors
from .kinds import COLORS, KINDS
from .spec import BoardError, identifier

SUPPLY = re.compile(r"^(\+?\d+V\d*.*|\+?\d+\.\d+V.*|VCC.*|VDD.*|VBUS.*|VIN.*|VBAT.*|\+BATT.*|3V3.*|5V.*|V\+)$", re.I)
GROUND = re.compile(r"^(GND.*|VSS.*|[ADP]GND|EARTH|0)$", re.I)
PIN_NAME = re.compile(r"^(P[A-K]_?\d{1,2}|P[01][._]\d{1,2}|GPIO_?\d{1,2}|GP\d{1,2}|IO\d{1,2}|R[A-G][0-7]|PT[A-E]\d{1,2}|P\d\.\d)(?![\dA-Za-z])", re.I)
RESET = re.compile(r"^(NRST|N?RESET|~?\{?RE?SE?T\}?|MCLR.*|CHIP_PU|EN|RUN)$", re.I)


@dataclass
class Draft:
    """A board description in the making, and what a person should look at."""
    raw: dict[str, Any]
    findings: list[dict[str, str]] = field(default_factory=list)
    files: dict[str, Path] = field(default_factory=dict)          # to copy beside board.yaml

    def note(self, level: str, message: str, part: str = "") -> None:
        self.findings.append({"level": level, "part": part, "message": message})

    def add(self, part: dict[str, Any]) -> None:
        taken = {p["id"] for p in self.raw["parts"]}
        base, n = part["id"], 2
        while part["id"] in taken:
            part["id"] = f"{base}_{n}"
            n += 1
        self.raw["parts"].append({k: v for k, v in part.items() if v not in (None, "", {}, [])})


def _draft(name: str) -> Draft:
    return Draft({"id": identifier(name), "name": name, "parts": []})


def _chip_for(draft: Draft, part_number: str, platform: str = "") -> chips.Chip | None:
    draft.raw["mcu"] = part_number
    if platform:
        draft.raw["platform"] = platform
        return chips.load(platform)
    found = chips.find(part_number)
    if found is None:
        draft.note("error", f"Renode has no chip called {part_number!r}: choose the closest one as the platform")
        return None
    draft.raw["platform"] = found[0]
    if not found[1]:
        draft.note("warning", f"Renode has no {part_number}; {found[0].split('/')[-1]} from the same family stands in for it")
    return chips.load(found[0])


def _console(chip: chips.Chip, ioc: IocProject | None = None) -> str:
    uarts = chip.names("uart")
    if ioc:
        used = [ip.lower() for ip in ioc.ips if ip.lower() in uarts]
        if used:
            return "usart2" if "usart2" in used else used[0]
    return "usart2" if "usart2" in uarts and "/st/" in chip.platform else uarts[0] if uarts else ""


def _color(text: str) -> str:
    text = text.lower()
    return next((c for c in COLORS if re.search(rf"(?<![a-z]){c}(?![a-z])", text.replace("_", " "))), "")


def bus_of_pin(chip: chips.Chip, kind: str, pin: str, ioc: IocProject | None = None, net: str = "") -> str:
    """Which I2C or SPI a pin belongs to: what CubeMX says, the net's name, else the pin's usual function."""
    names = chip.names(kind)
    if not names:
        return ""
    if ioc:
        signal = ioc.signal_of(pin.upper())
        m = re.match(rf"{kind}(\d)", signal, re.I)
        if m and f"{kind}{m[1]}" in names:
            return f"{kind}{m[1]}"
    m = re.search(rf"{kind}_?(\d)", net, re.I)
    if m and f"{kind}{m[1]}" in names:
        return f"{kind}{m[1]}"
    if len(names) == 1:
        return names[0]
    if "/st/" in chip.platform:
        usual = {"i2c": {"i2c1": "PB6 PB7 PB8 PB9 PA9 PA10", "i2c2": "PB10 PB11 PB13 PB14 PF0 PF1 PH4 PH5", "i2c3": "PA8 PC9 PC0 PC1 PH7 PH8"},
                 "spi": {"spi1": "PA5 PA6 PA7 PB3 PB4 PB5 PE12 PE13 PE14", "spi2": "PB10 PB12 PB13 PB14 PB15 PC2 PC3 PD1 PD3 PD4",
                         "spi3": "PC10 PC11 PC12", "spi4": "PE2 PE5 PE6", "spi5": "PF7 PF8 PF9", "spi6": "PG12 PG13 PG14"}}[kind]
        return next((bus for bus, pins in usual.items() if pin.upper() in pins.split() and bus in names), "")
    number = re.search(r"(\d+)$", pin)
    if "rp2" in chip.platform and number:
        return f"{kind}{(int(number[1]) // (2 if kind == 'i2c' else 8)) % 2}"
    return names[0]                                        # chips that route any pin: the first one


# --- KiCad ------------------------------------------------------------------------------------------------------------

@dataclass
class Footprint:
    ref: str
    value: str
    name: str
    x: float
    y: float
    angle: float
    back: bool
    box: tuple[float, float, float, float]                 # in its own frame: left, top, right, bottom
    pads: list[tuple[str, float, float, bool]]             # number, x, y on the board, through-hole


@dataclass
class Layout:
    """What a .kicad_pcb says: the outline, the footprints and the nets."""
    origin: tuple[float, float]
    size: tuple[float, float]
    outline: list[tuple[float, float]]
    footprints: list[Footprint]
    netlist: Netlist
    texts: list[tuple[float, float, float, float, str]]


def _numbers(node: Any) -> list[float]:
    out = []
    for item in node[1:] if node else []:
        try:
            out.append(float(item))
        except (TypeError, ValueError):
            continue
    return out


def _arc(start: list[float], middle: list[float], end: list[float], steps: int = 8) -> list[tuple[float, float]]:
    (ax, ay), (bx, by), (cx, cy) = start[:2], middle[:2], end[:2]
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return [(ax, ay), (cx, cy)]
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    a0, a1, a2 = (math.atan2(y - uy, x - ux) for x, y in ((ax, ay), (bx, by), (cx, cy)))
    sweep = (a2 - a0) % (2 * math.pi)
    if (a1 - a0) % (2 * math.pi) > sweep:
        sweep -= 2 * math.pi
    return [(ux + r * math.cos(a0 + sweep * k / steps), uy + r * math.sin(a0 + sweep * k / steps)) for k in range(steps + 1)]


def _edges(tree: list) -> list[list[tuple[float, float]]]:
    """The board's edge as polylines."""
    lines: list[list[tuple[float, float]]] = []
    for item in tree[1:]:
        if not isinstance(item, list) or not item or not str(item[0]).startswith("gr_") or _value(item, "layer") != "Edge.Cuts":
            continue
        start, end = _numbers(_child(item, "start")), _numbers(_child(item, "end"))
        if item[0] == "gr_line":
            lines.append([tuple(start[:2]), tuple(end[:2])])
        elif item[0] == "gr_rect":
            (x0, y0), (x1, y1) = start[:2], end[:2]
            lines.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)])
        elif item[0] == "gr_circle":
            centre = _numbers(_child(item, "center"))
            r = math.dist(centre[:2], end[:2])
            lines.append([(centre[0] + r * math.cos(t * math.pi / 24), centre[1] + r * math.sin(t * math.pi / 24)) for t in range(49)])
        elif item[0] == "gr_poly":
            points = [tuple(_numbers(xy)[:2]) for xy in _children(_child(item, "pts"), "xy")]
            lines.append([*points, points[0]] if points else [])
        elif item[0] == "gr_arc":
            middle = _numbers(_child(item, "mid"))
            if middle:
                lines.append(_arc(start, middle, end))
            else:                                          # KiCad 5: start is the centre, end the first point
                sweep = math.radians(float(_value(item, "angle", "0")))
                r, a = math.dist(start[:2], end[:2]), math.atan2(end[1] - start[1], end[0] - start[0])
                lines.append([(start[0] + r * math.cos(a + sweep * k / 8), start[1] + r * math.sin(a + sweep * k / 8)) for k in range(9)])
    return [line for line in lines if len(line) > 1]


def _loop(lines: list[list[tuple[float, float]]]) -> list[tuple[float, float]]:
    """The longest closed line the edges make; [] when they leave gaps."""
    rest, best = [list(line) for line in lines], []
    while rest:
        path = rest.pop(0)
        grown = True
        while grown and math.dist(path[0], path[-1]) > 0.02:
            grown = False
            for k, line in enumerate(rest):
                if math.dist(path[-1], line[0]) < 0.02:
                    path += line[1:]
                elif math.dist(path[-1], line[-1]) < 0.02:
                    path += line[-2::-1]
                else:
                    continue
                rest.pop(k)
                grown = True
                break
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(path, path[1:]))) / 2
        if math.dist(path[0], path[-1]) <= 0.02 and area > (best[0] if best else 0):
            best = [area, path]
    return best[1][:-1] if best else []


def read_pcb(path: Path) -> Layout:
    tree = parse_sexpr(path.read_text(encoding="utf-8", errors="replace"))
    if not tree or tree[0] != "kicad_pcb":
        raise BoardError(f"{path.name}: not a KiCad board")
    footprints = _children(tree, "footprint") + _children(tree, "module")
    if not footprints:
        raise BoardError(f"{path.name}: the layout has no parts yet")
    names = {str(net[1]): net[2] for net in _children(tree, "net") if len(net) > 2}
    nets: dict[str, Net] = {}
    netlist = Netlist(source=path)
    found: list[Footprint] = []
    for index, item in enumerate(footprints):
        ref = value = ""
        for text in _children(item, "fp_text"):
            ref = text[2] if text[1] == "reference" else ref
            value = text[2] if text[1] == "value" else value
        component = Component(ref="", footprint=str(item[1]))
        for prop in _children(item, "property"):
            if len(prop) > 2 and isinstance(prop[2], str):
                ref = prop[2] if prop[1] == "Reference" else ref
                value = prop[2] if prop[1] == "Value" else value
                component.fields[prop[1]] = prop[2]
        at = _numbers(_child(item, "at")) + [0.0, 0.0, 0.0]
        x, y, angle = at[0], at[1], at[2]
        turn = math.radians(angle)
        if not ref or ref.startswith(("REF", "G***")):
            ref = f"{ref or 'X'}#{index}"
        component.ref, component.value = ref, value
        component.part = str(_value(item, "descr"))
        extent: dict[str, list[tuple[float, float]]] = {"fab": [], "courtyard": [], "pads": []}
        for kind in ("fp_line", "fp_rect", "fp_circle", "fp_poly"):
            for line in _children(item, kind):
                layer = _value(line, "layer")
                place = "fab" if layer.endswith(".Fab") else "courtyard" if layer.endswith(".CrtYd") else None
                if not place:
                    continue
                if kind == "fp_circle":
                    centre, end = _numbers(_child(line, "center")), _numbers(_child(line, "end"))
                    r = math.dist(centre[:2], end[:2])
                    extent[place] += [(centre[0] - r, centre[1] - r), (centre[0] + r, centre[1] + r)]
                elif kind == "fp_poly":
                    extent[place] += [tuple(_numbers(xy)[:2]) for xy in _children(_child(line, "pts"), "xy")]
                else:
                    extent[place] += [tuple(_numbers(_child(line, "start"))[:2]), tuple(_numbers(_child(line, "end"))[:2])]
        pads = []
        for pad in _children(item, "pad"):
            (px, py), size = (_numbers(_child(pad, "at")) + [0.0, 0.0])[:2], (_numbers(_child(pad, "size")) + [1.0, 1.0])[:2]
            extent["pads"] += [(px - size[0] / 2, py - size[1] / 2), (px + size[0] / 2, py + size[1] / 2)]
            number = str(pad[1])
            pads.append((number, x + px * math.cos(turn) + py * math.sin(turn), y - px * math.sin(turn) + py * math.cos(turn),
                         "thru_hole" in pad[2:4]))
            net = _child(pad, "net")
            if net and number:
                name = net[2] if len(net) > 2 else names.get(str(net[1]), str(net[1]))
                if name:
                    entry = nets.setdefault(name, Net(name))
                    function = _value(pad, "pinfunction")
                    if not any(n.ref == ref and n.pin == number for n in entry.nodes):
                        entry.nodes.append(Node(ref, number, function))
        points = extent["fab"] or extent["courtyard"] or extent["pads"] or [(-1.0, -1.0), (1.0, 1.0)]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        netlist.components[ref] = component
        found.append(Footprint(ref, value, str(item[1]), x, y, angle, _value(item, "layer").startswith("B."),
                               (min(xs), min(ys), max(xs), max(ys)), pads))
    netlist.nets = list(nets.values())
    edges = _edges(tree)
    corners = [p for line in edges for p in line] or [(p[1], p[2]) for f in found for p in f.pads]
    if not edges and corners:                              # no outline drawn: a margin round the pads
        corners += [(min(x for x, _ in corners) - 2, min(y for _, y in corners) - 2), (max(x for x, _ in corners) + 2, max(y for _, y in corners) + 2)]
    left, top = min(x for x, _ in corners), min(y for _, y in corners)
    right, bottom = max(x for x, _ in corners), max(y for _, y in corners)
    texts = []
    for text in _children(tree, "gr_text"):
        at = _numbers(_child(text, "at")) + [0.0, 0.0, 0.0]
        if _value(text, "layer") == "F.SilkS" and isinstance(text[1], str) and 0 < len(text[1]) < 40 and "${" not in text[1]:
            font = _child(_child(text, "effects") or [], "font") or []
            size = (_numbers(_child(font, "size")) or [1.0])[0]
            texts.append((at[0] - left, at[1] - top, -at[2], size, text[1].split("\\n")[0]))
    return Layout((left, top), (round(right - left, 2), round(bottom - top, 2)),
                  [(round(x - left, 2), round(y - top, 2)) for x, y in _loop(edges)], found, netlist, texts)


class Tracer:
    """Follows nets from a part to the microcontroller, through resistors and switching transistors."""

    def __init__(self, netlist: Netlist, mcu: str, chip: chips.Chip | None) -> None:
        self.netlist, self.mcu, self.chip = netlist, mcu, chip
        self.pads: list[str] = []                          # pads of the MCU reached that have no name
        self.nets: dict[str, dict[str, Net]] = {}
        self.names: dict[str, dict[str, str]] = {}
        for net in netlist.nets:
            for node in net.nodes:
                self.nets.setdefault(node.ref, {})[node.pin] = net
                self.names.setdefault(node.ref, {})[node.pin] = node.pin_name

    def pins(self, ref: str) -> dict[str, Net]:
        """Every net of a part, by its pins' names and numbers (upper case)."""
        out: dict[str, Net] = {}
        for number, net in self.nets.get(ref, {}).items():
            out[number.upper()] = net
            name = self.names[ref].get(number, "")
            if name:
                out.setdefault(re.sub(r"[~{}]", "", name).upper(), net)
        return out

    def mcu_pin(self, net: Net) -> str:
        for node in net.nodes:
            if node.ref != self.mcu:
                continue
            for text in (node.pin_name, net.short_name):     # old layouts have no pin names: the net often says it
                match = PIN_NAME.match(re.sub(r"[~{}]", "", text or "").strip("/ "))
                if match and self.chip:
                    try:
                        self.chip.pin(match[1])
                        return match[1].upper()
                    except ValueError:
                        continue
            if RESET.match(re.sub(r"[~{}]", "", node.pin_name or net.short_name)):
                return "RESET"
            self.pads.append(f"{node.pin_name}, which is not a GPIO" if re.search(r"[A-Za-z]", node.pin_name or "") else
                             f"pad {node.pin}, whose name the layout does not say")
        return ""

    def reach(self, net: Net | None, depth: int = 3, seen: frozenset[str] = frozenset()) -> tuple[str, bool]:
        """(MCU pin, turned round on the way) or ("", False)."""
        if net is None or SUPPLY.match(net.short_name) or GROUND.match(net.short_name):
            return "", False
        pin = self.mcu_pin(net)
        if pin or depth == 0:
            return pin, False
        for node in net.nodes:
            if node.ref in seen or node.ref == self.mcu:
                continue
            others = {p: n for p, n in self.nets.get(node.ref, {}).items() if n is not net}
            if re.match(r"^(R|FB|L|JP|SB|RN)\d", node.ref) and len(set(map(id, others.values()))) == 1:
                found, turned = self.reach(next(iter(others.values())), depth - 1, seen | {node.ref})
                if found:
                    return found, turned
            elif re.match(r"^(Q|T|TR)\d", node.ref):
                name = (self.names[node.ref].get(node.pin) or node.pin).upper()
                if name in ("G", "B", "1"):                # its gate or base: not the way to the MCU
                    continue
                for number, other in others.items():
                    gate = (self.names[node.ref].get(number) or number).upper()
                    if gate in ("G", "B", "1"):
                        found, turned = self.reach(other, depth - 1, seen | {node.ref})
                        if found:
                            return found, not turned
        return "", False


_DISPLAYS = (
    (r"SH1106", "oled_sh1106"), (r"SSD1305|2832ALBC", "oled_ssd1305"), (r"SSD1327", "oled_ssd1327"), (r"SSD1351", "oled_ssd1351"), (r"SSD13(06|15)|OLED", "oled"),
    (r"ILI9341|ILI9340", "tft_ili9341"), (r"ST7789", "tft_st7789"), (r"PCD8544|5110", "lcd_nokia"),
    (r"HD44780|LCD.?(1602|2004|16X2|20X4)|WC1602|RC1602", "character_lcd"), (r"MAX7219|MAX7221", "led_matrix"), (r"TM1637", "tm1637"),
)
_STEPPERS = re.compile(r"A4988|DRV8825|TMC2(1|2)\d\d|DRV8834|LV8729", re.I)
_BRIDGES = re.compile(r"L298|L293|TB6612|DRV88[347]\d|DRV8871|MX1508|DRV8833|VNH\d|BTS7960", re.I)


# what a bring-up or a test fixture has to reach, by the names of nets and of the microcontroller's pins
_ACCESS = (
    ("supply", re.compile(f"{SUPPLY.pattern}|{GROUND.pattern}", re.I)),
    ("reset", re.compile(r"^N?_?(RST|RESET)|^NRST|^MCLR|^EN$|(^|_)N?RE?SE?T(_?N)?$", re.I)),
    ("debug", re.compile(r"SWDIO|SWCLK|SWDCLK|\bSWO\b|(^|[_-])(TCK|TMS|TDI|TDO|TRST|UPDI|PGC|PGD|BOOT0?)($|[_-])", re.I)),
    ("console", re.compile(r"(^|_)(U?S?ART\d*_?)?(TXD?|RXD?)\d*$", re.I)),
    ("bus", re.compile(r"(^|[_\d])(SDA|SCL|MOSI|MISO|SCLK|SCK|SDI|SDO|CANH|CANL|CAN_[HL])\d*$", re.I)),
)


def classify(component: Component) -> str:
    """The kind of part a schematic component is; "" for what is not worth a place on the card."""
    ref = component.ref
    text = " ".join([component.value, component.footprint, component.part, component.lib, component.fields.get("Description", "")])
    shape = component.footprint.split(":")[-1]             # without its library, which may be called Button_Switch_SMD
    short = f"{component.value} {component.footprint}"
    if re.match(r"^TP\d", ref) or re.search(r"TestPoint|Test_?Point", text, re.I):
        return "testpoint"
    if re.match(r"^(R|C|L|FB|F|JP|NT|RN|FID|SB)\d", ref) or re.search(r"Fiducial|LOGO|NetTie|Jumper", text, re.I):
        return ""
    if re.search(r"MountingHole", text, re.I) or re.match(r"^(H|MH)\d", ref):
        return "hole"
    if re.search(r"WS281[1-5]|SK6812|NeoPixel", text, re.I):
        return "pixels"
    for pattern, kind in _DISPLAYS:
        if re.search(pattern, short, re.I):
            return kind
    if re.search(r"7.?SEG|SEVEN.?SEG", text, re.I):
        return "seven_segment"
    if re.match(r"^(D|LED|LD|DS)\d", ref) and re.search(r"(?<![A-Z])LED(?![A-Z]*O)|LTST|19-\d\d\d|KINGBRIGHT", text, re.I) \
            or re.match(r"^LED", ref) or (re.match(r"^D\d", ref) and _color(component.value)):
        return "rgb_led" if re.search(r"RGB|RGBA", text, re.I) else "led"
    if re.search(r"Rotary|Encoder|EC1[12]", text, re.I):
        return "encoder"
    if re.match(r"^(SW|S|BTN|KEY|PB|B|K)\d", ref) or re.search(r"Button|Tactile|SW_Push|TS-?1\d\d\d", text, re.I):
        if re.search(r"RELAY", text, re.I):
            return "relay"
        if re.search(r"SPDT|SPST(?!.*push)|Slide|DIP|Toggle|MS-?22|SW_DIP", f"{component.value} {shape}", re.I) \
                and not re.search(r"Push|Button|Tact", f"{component.value} {shape}", re.I):
            return "switch"
        if re.search(r"Button|Push|Tact|TS-?1|SW|KEY|PTS\d", text + ref, re.I):
            return "button"
    if re.match(r"^(RV|POT|VR)\d", ref) or re.search(r"Potentiometer|Trimmer", text, re.I):
        return "potentiometer"
    if re.match(r"^(BZ|LS|SP|SPK)\d", ref) or re.search(r"Buzzer|Speaker|MLT-\d", text, re.I):
        return "speaker"
    if re.match(r"^(MK|MIC)\d", ref) or re.search(r"Microphone", text, re.I):
        return "microphone"
    if re.search(r"Relay|G5[A-Z]|SRD-0", text, re.I):
        return "relay"
    if re.search(r"DHT11|DHT22|AM2302", text, re.I):
        return "dht"
    if re.search(r"HC-?SR04", text, re.I):
        return "sonar"
    if _STEPPERS.search(short):
        return "stepper"
    if _BRIDGES.search(short):
        return "dc_motor"
    if re.search(r"SERVO", f"{ref} {short}", re.I):
        return "servo"
    if sensors.find(component.value) and re.match(r"^(U|IC|SEN)", ref):
        return "sensor"
    if re.match(r"^(J|P|CN|X|CON|USB)\d", ref) and not re.search(r"Crystal|XTAL|Hz", text, re.I) or re.search(r"Connector|PinHeader|USB_", text):
        return "connector"
    if re.match(r"^(Y|X|XTAL)\d", ref) or re.search(r"Crystal|XTAL", text, re.I):
        return "crystal"
    return "chip" if re.match(r"^(U|IC|M|MOD|A)\d", ref) else ""


def _pick(pins: dict[str, Net], *patterns: str) -> Net | None:
    for pattern in patterns:
        for name, net in pins.items():
            if re.fullmatch(pattern, name, re.I) or re.fullmatch(pattern, net.short_name, re.I):
                return net
    return None


class KicadBoard:
    """One layout (with what its schematic and CubeMX project add) on its way to a board description."""

    def __init__(self, pcb: Path, netlist: Path | None = None, ioc: Path | None = None, mcu: str = "", platform: str = "") -> None:
        self.layout = read_pcb(pcb)
        self.draft = _draft(pcb.stem)
        self.ioc = read_ioc(ioc) if ioc else None
        self._merge(netlist)
        components = self.layout.netlist.components
        self.mcu_ref = self._find_mcu(mcu)
        part = mcu or components[self.mcu_ref].value or (self.ioc.mcu if self.ioc else "")
        if self.ioc and not chips.find(part) and not platform:
            part = self.ioc.mcu
        self.chip = _chip_for(self.draft, part, platform)
        self.trace = Tracer(self.layout.netlist, self.mcu_ref, self.chip)
        named = sum(1 for net in self.layout.netlist.nets for n in net.nodes if n.ref == self.mcu_ref and (PIN_NAME.match(n.pin_name or "")
                                                                                                       or PIN_NAME.match(net.short_name)))
        if self.chip and named < 4:
            self.draft.note("warning", f"the layout does not name {self.mcu_ref}'s pins (KiCad 5 or another tool made it): add the "
                                       "netlist (File > Export > Netlist in the schematic), or choose the pins by hand")

    def _merge(self, path: Path | None) -> None:
        if path is None:
            return
        other, mine = read_netlist(path), self.layout.netlist
        names = {(node.ref, node.pin): node.pin_name for net in other.nets for node in net.nodes if node.pin_name}
        for net in mine.nets:
            for node in net.nodes:
                node.pin_name = node.pin_name or names.get((node.ref, node.pin), "")
        for ref, component in other.components.items():
            if ref in mine.components:
                component.footprint = component.footprint or mine.components[ref].footprint
                mine.components[ref] = component

    def _find_mcu(self, wanted: str) -> str:
        candidates = []
        for ref, c in self.layout.netlist.components.items():
            text = [c.mpn, c.value, c.part]
            found = next((f for t in text if t and (f := chips.find(re.sub(r"[_ ].*", "", t)))), None)
            if found and not re.match(r"^(R|C|L|D|J|Q|Y)\d", ref):
                pads = sum(1 for f in self.layout.footprints if f.ref == ref for _ in f.pads)
                candidates.append((found[1], pads, ref))
        if wanted or not candidates:                       # the biggest chip
            pads = Counter({f.ref: len(f.pads) for f in self.layout.footprints if re.match(r"^(U|IC|ESP|MCU|M|MOD)", f.ref)})
            if not pads:
                raise BoardError("no microcontroller found on the layout")
            biggest = pads.most_common(1)[0][0]
            return next((ref for _, _, ref in sorted(candidates, reverse=True)), biggest)
        return max(candidates)[2]

    # --- the parts ----------------------------------------------------------------------------------------------------
    def run(self) -> Draft:
        raw, layout = self.draft.raw, self.layout
        raw["size"] = list(layout.size)
        if len(layout.outline) > 4:
            raw["outline"] = [list(p) for p in layout.outline]
        if self.chip:
            raw["console"] = _console(self.chip, self.ioc)
        raw["drawing"] = [{"type": "text", "x": round(x, 2), "y": round(y + size * 0.35, 2), "text": text, "size": round(size * 1.2, 2),
                           "fill": "#e9efe9", **({"turn": turn} if turn else {})} for x, y, turn, size, text in layout.texts[:80]
                          if -1 <= x <= layout.size[0] + 1 and -1 <= y <= layout.size[1] + 1]
        strip: dict[str, Any] | None = None
        points: list[dict[str, Any]] = []
        counted: Counter[str] = Counter()
        for footprint in sorted(layout.footprints, key=lambda f: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", f.ref)]):
            component = layout.netlist.components[footprint.ref]
            kind = "mcu" if footprint.ref == self.mcu_ref else "sensor" if footprint.ref in self._known() else classify(component)
            if not kind:
                continue
            place = self._place(footprint)
            if kind == "testpoint":
                net = next(iter(self.trace.nets.get(footprint.ref, {}).values()), None)
                points.append({"id": footprint.ref, "net": net.short_name if net else component.value, "at": place["at"],
                               "size": round(max(place["size"]), 2), "side": "bottom" if footprint.back else "top"})
                if not footprint.back:
                    raw["drawing"].append({"type": "pad", "x": place["at"][0], "y": place["at"][1]})
                continue
            if kind == "hole":
                if not footprint.back or footprint.pads:
                    raw["drawing"].append({"type": "hole", "x": place["at"][0], "y": place["at"][1],
                                           "r": round(min(3.5, max(0.8, (footprint.box[2] - footprint.box[0]) / 4)), 2)})
                continue
            if footprint.back and kind in ("chip", "connector", "crystal", "mcu"):
                continue
            if kind in ("mcu", "chip", "connector", "crystal"):
                look = {"mcu": "chip"}.get(kind, kind)
                label = component.value if kind in ("mcu", "chip") else footprint.ref
                if footprint.ref.count("#"):
                    continue
                if kind == "connector":
                    raw["drawing"] += [{"type": "pad", "x": round(x - layout.origin[0], 2), "y": round(y - layout.origin[1], 2)}
                                       for _, x, y, through in footprint.pads if through][:60]
                    if any(through for *_, through in footprint.pads):
                        continue
                self.draft.add({"id": identifier(footprint.ref, "u"), "kind": "picture", "look": look, "label": label, **place})
                continue
            made = getattr(self, f"_{kind}", self._display if kind in dict(map(reversed, _DISPLAYS)) else None)(footprint, component, kind)
            if made is None:
                continue
            part = {"id": identifier(footprint.ref, kind), "kind": kind, "ref": footprint.ref, "label": self._label(component, kind), **made, **place}
            if kind == "pixels":                           # a chain is one strip
                if strip is not None and not made.get("pin"):
                    strip["count"] += 1
                    continue
                strip = part
                part.update(count=1, size=[max(6.0, place["size"][0]), max(4.0, place["size"][1])])
            if kind == "sensor" and self._dies(footprint.ref, part):
                counted[component.value] += 1
                continue
            if not (part.get("pin") or part.get("pins")):
                part["emulate"] = False                    # drawn only, until someone gives it a pin
            self.draft.add(part)
            counted[KINDS[kind].title if kind in KINDS else kind] += 1
        self._reset_button()
        if points:
            raw["test_points"] = points
        if access := self._test_access():
            raw["test_access"] = access
            closed = [row["net"] for row in access if not row["by"]]
            self.draft.note("info", f"{len(points)} test points" + (f"; no test point or connector on {', '.join(closed[:12])}" if closed else
                                                                    ": every supply, reset, debug and bus net can be reached"))
        if counted:
            self.draft.note("info", "found " + ", ".join(f"{n} × {title}" for title, n in counted.most_common()))
        else:
            self.draft.note("warning", "found no LEDs, buttons, displays or drivers: add them by hand")
        for part in raw["parts"]:
            if part["kind"] == "pixels" and part["count"] > 1:
                part["columns"] = part["count"]
        return self.draft

    def _test_access(self) -> list[dict[str, Any]]:
        """Nets a test fixture or a bring-up needs, with the test points and connector pins they come out on."""
        rows = []
        kinds = {ref: classify(component) for ref, component in self.layout.netlist.components.items()}
        for net in self.layout.netlist.nets:
            if len(net.nodes) < 2 or not net.short_name or net.short_name.startswith("unconnected"):
                continue
            names = [net.short_name, *(node.pin_name for node in net.nodes if node.ref == self.mcu_ref and node.pin_name)]
            what = next((kind for kind, pattern in _ACCESS for name in names if pattern.search(re.sub(r"[~{}]", "", name))), "")
            if what:
                rows.append({"net": net.short_name, "kind": what, "by": sorted(
                    {node.ref if kinds.get(node.ref) == "testpoint" else f"{node.ref}.{node.pin}" for node in net.nodes
                     if kinds.get(node.ref) in ("testpoint", "connector")})[:6]})
        order = [kind for kind, _ in _ACCESS]
        return sorted(rows, key=lambda row: (order.index(row["kind"]), row["net"]))

    def _known(self) -> dict[str, list[Any]]:
        """Chips of the import library (importer/parts.yaml) with the buses and chip selects found for them."""
        from ..importer.analysis import Resolver, load_library
        if not hasattr(self, "_devices"):
            self._devices: dict[str, list[Any]] = {}
            try:
                for device in Resolver(self.layout.netlist, self.ioc, load_library()).resolve().devices:
                    self._devices.setdefault(device.ref, []).append(device)
            except (KeyError, ValueError, AttributeError):  # the library speaks STM32 pin names
                pass
        return self._devices

    def _dies(self, ref: str, part: dict[str, Any]) -> bool:
        """A chip the import library knows better: each die of it on its own bus place."""
        devices = self._known().get(ref)
        if not devices:
            return False
        for k, device in enumerate(devices):
            chip = next((name for name, row in sensors.table().items() if row["model"] == device.model), None)
            x, y = part["at"]
            w, h = part["size"]
            extra = {"at": [round(x + (k - (len(devices) - 1) / 2) * w / len(devices), 2), y], "size": [round(w / len(devices), 2), h]}
            self.draft.add({**part, **(extra if len(devices) > 1 else {}), "kind": "sensor", "id": identifier(ref if len(devices) == 1 else f"{ref} {device.name}"),
                            "label": f"{part['label']} {device.name}" if len(devices) > 1 else part["label"], "chip": chip,
                            **({} if chip else {"model": device.model}),
                            "pins": {"bus": device.bus, **({"cs": device.cs.name} if device.cs else {})},
                            **({"address": f"0x{device.i2c_address:02X}"} if device.i2c_address else {})})
        return True

    def _place(self, f: Footprint) -> dict[str, Any]:
        left, top, right, bottom = f.box
        cx, cy, turn = (left + right) / 2, (top + bottom) / 2, math.radians(f.angle)
        x = f.x + cx * math.cos(turn) + cy * math.sin(turn) - self.layout.origin[0]
        y = f.y - cx * math.sin(turn) + cy * math.cos(turn) - self.layout.origin[1]
        angle = (-f.angle) % 360
        return {"at": [round(x, 2), round(y, 2)], "size": [round(right - left, 2), round(bottom - top, 2)],
                **({"turn": angle if angle <= 180 else angle - 360} if angle else {})}

    def _label(self, c: Component, kind: str) -> str:
        net = next((n.short_name for n in self.trace.pins(c.ref).values() if re.search(r"LED|BTN|BUT|KEY|SW|SERVO|MOTOR|RELAY|BUZ", n.short_name, re.I)
                    and not n.short_name.startswith(("Net-", "unconnected"))), "")
        if kind in ("led", "button", "switch", "relay", "servo") and net:
            return f"{c.ref} {net}"
        return f"{c.ref} {c.value}".strip() if kind not in ("led", "button") or re.search(r"[a-z]{3}", c.value) else c.ref

    def _lost(self, c: Component, what: str) -> None:
        self.trace.pads.clear()
        for net in self.trace.nets.get(c.ref, {}).values():
            self.trace.reach(net, 4)
        if self.trace.pads:
            what = f"goes to {self.mcu_ref}'s {' and '.join(dict.fromkeys(self.trace.pads))}"
        self.draft.note("warning", f"{c.ref} ({c.value or c.footprint}): {what}", identifier(c.ref, "part"))

    def _led(self, f: Footprint, c: Component, kind: str) -> dict[str, Any] | None:
        pins = self.trace.pins(c.ref)
        anode, cathode = _pick(pins, "A", "ANODE", "2"), _pick(pins, "K", "C", "CATHODE", "1")
        for net, low in ((cathode, True), (anode, False)):
            pin, turned = self.trace.reach(net)
            if pin and pin != "RESET":
                return {"pin": pin, "active_low": low != turned, "color": _color(f"{c.value} {c.footprint} {' '.join(c.fields.values())}") or "red"}
        if any(n and SUPPLY.match(n.short_name) for n in (anode, cathode)) and any(n and GROUND.match(n.short_name) for n in (anode, cathode)) \
                or self._on_rails(anode) and self._on_rails(cathode):
            self.draft.raw["drawing"].append({"type": "led", "state": "power", "label": f"{c.ref}: power", "x": self._place(f)["at"][0],
                                              "y": self._place(f)["at"][1], "color": COLORS[_color(c.value) or "green"]})
            return None
        self._lost(c, "found no way from this LED to a pin of the microcontroller")
        return {"color": _color(c.value) or "red"}

    def _on_rails(self, net: Net | None) -> bool:
        """The net is a supply, or a resistor away from one."""
        if net is None:
            return False
        if SUPPLY.match(net.short_name) or GROUND.match(net.short_name):
            return True
        for node in net.nodes:
            if re.match(r"^R\d", node.ref) and any(SUPPLY.match(n.short_name) or GROUND.match(n.short_name)
                                                   for n in self.trace.nets.get(node.ref, {}).values() if n is not net):
                return True
        return False

    def _rgb_led(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        pins, out, low = self.trace.pins(c.ref), {}, True
        common = _pick(pins, "A", "K", "COM", "CA", "CC", "VDD")
        for channel, letter in (("red", "R"), ("green", "G"), ("blue", "B")):
            net = _pick(pins, f"{letter}[KAC]?", f"[KAC]?{letter}", channel, f".*(LED_?{letter}|{channel}|_{letter})")
            pin, turned = self.trace.reach(net)
            if pin:
                out[channel] = pin
                low = not turned if not (common and GROUND.match(common.short_name)) else turned
        if not out:
            self._lost(c, "found no pins for the channels of this RGB LED")
        return {"pins": out, "active_low": low}

    def _pixels(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        pin, _ = self.trace.reach(_pick(self.trace.pins(c.ref), "DIN?", "DATA.?IN", "4"))
        return {"pin": pin}

    def _contact(self, f: Footprint, c: Component, what: str) -> dict[str, Any] | None:
        nets = list({id(n): n for n in self.trace.nets.get(c.ref, {}).values()}.values())
        for net in nets:
            pin, _ = self.trace.reach(net)
            if pin == "RESET":
                place = self._place(f)
                self.draft.raw["drawing"].append({"type": "button", "signal": "reset", "ref": c.ref, "label": "RESET", "x": place["at"][0],
                                                  "y": place["at"][1], "w": place["size"][0], "h": place["size"][1]})
                return None
            if pin:
                others = [n for n in nets if n is not net]
                low = any(GROUND.match(n.short_name) for n in others) or not any(SUPPLY.match(n.short_name) for n in others)
                return {"pin": pin, "active_low": low}
        self._lost(c, f"found no way from this {what} to a pin of the microcontroller")
        return {}

    def _button(self, f: Footprint, c: Component, kind: str) -> dict[str, Any] | None:
        return self._contact(f, c, "button")

    def _switch(self, f: Footprint, c: Component, kind: str) -> dict[str, Any] | None:
        return self._contact(f, c, "switch")

    def _reset_button(self) -> None:
        """Nothing to do when the layout has one; the board card's own RESET part is there anyway."""

    def _encoder(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        pins = self.trace.pins(c.ref)
        found = {role: self.trace.reach(_pick(pins, *names))[0] for role, names in
                 (("a", ("A", "CLK")), ("b", ("B", "DT")), ("push", ("S1", "SW", "D", "4")))}
        if not found["push"]:
            found["push"] = self.trace.reach(_pick(pins, "S2", "E", "5"))[0]
        if not (found["a"] and found["b"]):
            self._lost(c, "found no pins for A and B of this encoder")
        return {"pins": {k: v for k, v in found.items() if v}}

    def _analog(self, c: Component, what: str, *names: str) -> dict[str, Any]:
        pins = self.trace.pins(c.ref)
        for net in [_pick(pins, *names), *pins.values()]:
            pin, _ = self.trace.reach(net)
            if pin and pin != "RESET":
                return {"pin": pin}
        self._lost(c, f"found no analog input for this {what}")
        return {}

    def _potentiometer(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._analog(c, "potentiometer", "2", "W", "WIPER")

    def _microphone(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._analog(c, "microphone", "OUT", "1", r"\+")

    def _driven(self, c: Component, what: str) -> dict[str, Any]:
        for net in self.trace.pins(c.ref).values():
            pin, _ = self.trace.reach(net, 4)
            if pin and pin != "RESET":
                return {"pin": pin}
        self._lost(c, f"found no pin that drives this {what}")
        return {}

    def _speaker(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._driven(c, "speaker or buzzer")

    def _relay(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._driven(c, "relay")

    def _servo(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._driven(c, "servo connector")

    def _dht(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._driven(c, "sensor")

    def _roles(self, c: Component, what: str, wanted: dict[str, tuple[str, ...]], needs: tuple[str, ...]) -> dict[str, Any]:
        pins = self.trace.pins(c.ref)
        found = {role: pin for role, names in wanted.items() if (pin := self.trace.reach(_pick(pins, *names))[0])}
        missing = [role.upper() for role in needs if role not in found]
        if missing:
            self._lost(c, f"found no pin for {', '.join(missing)} of this {what}")
        return {"pins": found}

    def _sonar(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._roles(c, "distance sensor", {"trigger": ("TRIG(GER)?", "2"), "echo": ("ECHO", "3")}, ("trigger", "echo"))

    def _stepper(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._roles(c, "stepper driver", {"step": ("STEP",), "dir": ("DIR",), "enable": ("N?EN(N|ABLE)?", "nEN.*"), "sleep": ("N?SLP", "N?SLEEP")},
                           ("step", "dir"))

    def _dc_motor(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return self._roles(c, "motor driver", {"in1": ("A?IN1", "1A", "PH", "INA", "AIN1"), "in2": ("A?IN2", "2A", "INB", "AIN2"),
                                               "enable": ("EN", "ENA", "PWMA", "1,2EN", "PWM"), "standby": ("STBY", "N?SLEEP", "NSLP")}, ("in1",))

    def _seven_segment(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        wanted = {s: (s.upper(),) for s in "abcdefg"} | {"dp": ("DP", "DPX", "H")} | {f"digit{k}": (f"D?IG{k}", f"CC{k}", f"CA{k}", f"DIGIT{k}") for k in range(1, 5)}
        made = self._roles(c, "display", wanted, tuple("abcdefg"))
        digits = sum(1 for k in made["pins"] if k.startswith("digit"))
        return {**made, "digits": max(1, digits), "active_low": bool(re.search(r"CA|anode", f"{c.value} {c.part}", re.I))}

    def _bus(self, c: Component, what: str) -> dict[str, Any]:
        """The bus a chip sits on, from where its clock goes."""
        pins = self.trace.pins(c.ref)
        for kind, clocks in (("i2c", ("SCL", "SCL/.*", ".*/SCL", "SCL_?.*", "SCK/SCL")), ("spi", ("SCK", "SCLK", "CLK", "SPC", "SCL/SPC", "SCK/.*"))):
            net = _pick(pins, *clocks) or next((n for n in pins.values() if re.search(r"SCL" if kind == "i2c" else r"SCLK|SCK", n.short_name, re.I)), None)
            pin, _ = self.trace.reach(net)
            if not pin or not self.chip:
                continue
            select = self.trace.reach(_pick(pins, "N?CSB?", "N?SS", "~?CS", "CE", "CSN", "SS/CS", "CSB"))[0]
            if kind == "i2c" and re.fullmatch(r"SC[KL].*", net.short_name, re.I) is None and select and _pick(pins, "SDO.*", "MISO.*"):
                continue                                   # SCL/SPC of a chip used over SPI
            bus = bus_of_pin(self.chip, kind, pin, self.ioc, net.short_name)
            if bus:
                out = {"bus": bus}
                if kind == "spi":
                    out.update({role: p for role, names in (("cs", ("N?CSB?", "N?SS", "CE", "CSN")), ("dc", ("D/?C", "A0", "RS", "DC.*", "D/C#?")))
                                if (p := self.trace.reach(_pick(pins, *names))[0])})
                return {"pins": out}
        self._lost(c, f"could not tell which bus this {what} is on")
        return {}

    def _display(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        if kind in ("tm1637",):
            return self._roles(c, "display driver", {"clk": ("CLK",), "dio": ("DIO",)}, ("clk", "dio"))
        if kind == "character_lcd":
            made = self._roles(c, "display", {"rs": ("RS", "4"), "e": ("E", "EN", "6"), "d4": ("D4", "DB4", "11"), "d5": ("D5", "DB5", "12"),
                                              "d6": ("D6", "DB6", "13"), "d7": ("D7", "DB7", "14")}, ("rs", "e", "d4"))
            return {**made, **({"columns": 20, "rows": 4} if re.search(r"2004|20X4", c.value, re.I) else {})}
        made = self._bus(c, "display")
        if re.search(r"128X32|0\.91", f"{c.value} {c.footprint}", re.I):
            made["height"] = 32
        return made

    def _sensor(self, f: Footprint, c: Component, kind: str) -> dict[str, Any]:
        return {"chip": sensors.find(c.value), **({"pins": {}} if c.ref in self._known() else self._bus(c, "sensor"))}


def from_kicad(pcb: Path, netlist: Path | None = None, ioc: Path | None = None, mcu: str = "", platform: str = "") -> Draft:
    draft = KicadBoard(Path(pcb), netlist, ioc, mcu, platform).run()
    draft.raw["pcb"] = Path(pcb).name                    # kept beside board.yaml: the exact 3-D board (exact3d)
    draft.files[Path(pcb).name] = Path(pcb)
    return draft


# --- CubeMX -----------------------------------------------------------------------------------------------------------

_LABELS = (
    (r"RELAY|VALVE|PUMP|HEATER|SSR", "relay"), (r"SERVO", "servo"), (r"BUZ|BEEP|SPK|SPEAKER", "speaker"),
    (r"LED|^LD\d|LAMP", "led"), (r"^B\d|BTN|BUTTON|KEY|^SW|JOY|USER", "button"),
)


def from_ioc(path: Path, mcu: str = "", platform: str = "") -> Draft:
    """A board from a CubeMX project: what its pin labels say (LD2, B1, SERVO...)."""
    ioc = read_ioc(Path(path))
    draft = _draft(Path(path).stem)
    if not ioc.mcu:
        raise BoardError(f"{Path(path).name}: not a CubeMX project")
    chip = _chip_for(draft, mcu or ioc.mcu, platform)
    if chip is None:
        return draft
    draft.raw["console"] = _console(chip, ioc)
    unknown = []
    for pin in sorted(ioc.pins.values(), key=lambda p: (p.port, p.number)):
        label, signal = pin.label, pin.signal
        output, entrance = "Output" in signal, "Input" in signal or "GPXTI" in signal or "EXTI" in signal
        analog = re.match(r"ADC\w*_IN", signal) or signal.startswith("ADC")
        kind = next((k for pattern, k in _LABELS if label and re.search(pattern, label, re.I)), "")
        if kind in ("led", "relay") and entrance or kind == "button" and output:
            kind = ""
        if analog:
            kind = "potentiometer" if re.search(r"POT|KNOB|TRIM", label, re.I) else "microphone" if re.search(r"MIC", label, re.I) \
                else "analog_sensor" if label else ""
        if not kind:
            if label and (output or entrance):
                unknown.append(f"{pin.name} {label}")
            continue
        title = label.split("[")[0].strip()
        part: dict[str, Any] = {"id": identifier(title, kind), "kind": kind, "pin": pin.name,
                                "label": f"{title} ({pin.name})"}
        if kind == "led":
            part["color"] = _color(label) or "green"
            part["active_low"] = ioc.raw.get(f"{pin.name}.PinState") == "GPIO_PIN_SET"
        if kind == "button":
            pull, edge = ioc.raw.get(f"{pin.name}.GPIO_PuPd", ""), ioc.raw.get(f"{pin.name}.GPIO_ModeDefaultEXTI", "")
            part["active_low"] = "PULLUP" in pull or "FALLING" in edge or not ("PULLDOWN" in pull or "RISING" in edge)
        draft.add(part)
    for ip in ioc.ips:
        if re.match(r"(I2C|SPI)\d", ip):
            draft.note("info", f"{ip} is on: add the displays and sensors on it")
    if unknown:
        draft.note("info", f"labelled pins that are not a part yet: {', '.join(unknown[:20])}")
    if not draft.raw["parts"]:
        draft.note("warning", "the project labels no pins as LEDs or buttons: add the parts by hand")
    return draft


# --- Renode's boards --------------------------------------------------------------------------------------------------

_SCREENS = re.compile(r"^(Parts\.(SSD1306|SH1106|SSD1327|SSD1351|PCD8544|HD44780|LCD_PCF8574|AIP31068|MAX7219|ST7920|WS2812|SSD168x|UC81xx)|"
                      r"Video\.(ILI9341|ST7789|STM32LTDC|\w*TFT\w*|\w*LCD\w*))$")


def from_renode(platform: str) -> Draft:
    """A board Renode already describes: its LEDs, buttons and displays."""
    platform = platform.removesuffix(".repl").removeprefix("platforms/")
    chip = chips.load(platform)
    root = chips.platforms_root()
    path = root / f"{platform}.repl"
    draft = _draft(path.stem)
    draft.raw.update(name=path.stem.replace("_", " "), platform=platform, console=_console(chip), mcu="")
    texts, queue, seen = [], [path], set()
    while queue:                                           # the board file and other board files it builds on
        file = queue.pop()
        if file in seen or not file.is_file():
            continue
        seen.add(file)
        text = file.read_text(encoding="utf-8", errors="replace")
        texts.append(text)
        for used in re.findall(r'^using\s+"([^"]+)"', text, re.M):
            target = (file.parent if used.startswith(".") else root.parent) / used
            if "/cpus/" in target.as_posix():
                draft.raw["mcu"] = draft.raw["mcu"] or target.stem.upper()
            else:
                queue.append(target)
    blocks: list[tuple[str, str, str, list[str]]] = []
    for text in texts:
        for line in text.splitlines():
            line = re.sub(r"\s*//.*$", "", line).rstrip()
            head = re.match(r"^([A-Za-z_]\w*)\s*:\s*(?:([\w.]+)\s*@\s*(.*))?$", line)
            if head:
                blocks.append((head[1], head[2] or "", head[3] or "", []))
            elif blocks and line.startswith(" ") and line.strip():
                blocks[-1][3].append(line.strip())
    drives: dict[str, tuple[str, int]] = {}
    for name, model, where, lines in blocks:
        for line in lines:
            match = re.match(r"^(\d+)\s*->\s*(.+)$", line)
            for receiver in re.split(r"\s*\|\s*", match[2]) if match else ():
                drives.setdefault(receiver.split("@")[0], (name, int(match[1])))
    for name, model, where, lines in blocks:
        invert = any(re.match(r"^invert:\s*true", line) for line in lines)
        if model == "Miscellaneous.LED" and name in drives:
            gpio, pin = drives[name]
            draft.add({"id": identifier(name, "led"), "kind": "led", "pin": f"{gpio} {pin}", "active_low": invert, "label": f"{name} ({gpio} {pin})",
                       "color": _color(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)) or "green"})
        elif model == "Miscellaneous.Button":
            target = next((m for line in lines if (m := re.search(r"->\s*(\w+)@(\d+)", line))), None)
            if target:
                draft.add({"id": identifier(name, "button"), "kind": "button", "pin": f"{target[1]} {target[2]}", "active_low": invert,
                           "label": f"{name} ({target[1]} {target[2]})"})
        elif _SCREENS.match(model):
            draft.add({"id": identifier(f"{name}_view"), "kind": "platform_display", "source": name, "label": name})
    if not draft.raw["parts"]:
        draft.note("warning", "Renode's file describes no LEDs, buttons or displays: add them by hand")
    return draft


def from_devboard(board_id: str) -> Draft:
    """One of the Lab's ready dev boards, to make a board of one's own from it: what Renode's file says, and the LEDs and
    buttons only the ready board knows."""
    from ..devboards import BOARDS
    ready = next((b for b in BOARDS if b.id == board_id.removeprefix("devboard_")), None)
    if ready is None or not ready.platform:
        raise ValueError(f"{board_id} cannot be taken over: it has no board file")
    draft = from_renode(f"boards/{ready.platform}")
    draft.raw.update(name=f"My {ready.name}", id=identifier(f"my_{ready.id}", "board"), console=ready.console or draft.raw.get("console"))
    there = {(p["kind"], p.get("pin")) for p in draft.raw["parts"]}
    for kind, found in (("led", ready.leds), ("button", ready.buttons)):
        for item in found:
            pin = f"{item.gpio} {item.pin}"
            if (kind, pin) not in there:
                draft.add({"id": identifier(item.name, kind), "kind": kind, "pin": pin, "active_low": item.active_low, "label": item.label or f"{item.name} ({pin})",
                           **({"color": "green"} if kind == "led" else {})})
    return draft


# --- photo ------------------------------------------------------------------------------------------------------------

def straighten_photo(photo: Path, output: Path, width: float = 0.0, height: float = 0.0) -> dict[str, Any]:
    """The board in a photo as a straight top view, for the card's background: {size: [mm, mm], notes}."""
    try:
        from ..importer.pcb_photo import image
    except ImportError:
        raise BoardError("straightening a photo needs numpy, Pillow and SciPy: pip install 'embeddyn[boards]'") from None
    board = (width, height) if width and height else None
    made = image.straighten(Path(photo), "top", board, px_per_mm=12.0)
    rgb = made.rgb
    size = [width, round(width * rgb.shape[0] / rgb.shape[1], 1)] if width and not height else \
        [width, height] if board else [80.0, round(80.0 * rgb.shape[0] / rgb.shape[1], 1)]
    if board and (rgb.shape[1] > rgb.shape[0]) != (width > height) and abs(width - height) > 1:
        size = [height, width]
    output.parent.mkdir(parents=True, exist_ok=True)
    if max(rgb.shape[:2]) > 1600:
        from PIL import Image
        picture = Image.fromarray(rgb)
        picture.thumbnail((1600, 1600))
        picture.save(output)
    else:
        image.save(rgb, output)
    notes = [n for n in made.notes if "estimated later" not in n]
    if not width:
        notes.append("the board's width is a guess (80 mm): enter the real one")
    return {"size": size, "notes": notes}


# --- a project folder -------------------------------------------------------------------------------------------------

def from_path(source: Path, work: Path, mcu: str = "", platform: str = "") -> Draft:
    """Whatever there is: a layout, a CubeMX project, a folder or archive with them, or the name of a Renode board."""
    source = Path(source)
    if not source.exists():
        return from_renode(str(source))
    if source.suffix.lower() == ".zip":
        folder = work / "source"
        with zipfile.ZipFile(source) as archive:
            if sum(i.file_size for i in archive.infolist()) > 2_000_000_000:
                raise BoardError(f"{source.name}: too large")
            for item in archive.infolist():
                target = (folder / item.filename).resolve()
                if folder.resolve() not in target.parents and target != folder.resolve():
                    raise BoardError(f"{source.name}: {item.filename} points outside the archive")
            archive.extractall(folder)
        source = folder
    if source.suffix == ".ioc":
        return from_ioc(source, mcu, platform)
    if source.suffix == ".repl":
        root = chips.platforms_root()
        if root and root.resolve() in source.resolve().parents:
            return from_renode(source.resolve().relative_to(root.resolve()).as_posix())
        raise BoardError("only the board files of the Renode tree can be read")
    if source.suffix == ".kicad_pcb":
        pcbs, folder = [source], source.parent
    elif source.is_dir():
        folder = source
        pcbs = [p for p in source.rglob("*.kicad_pcb") if not p.name.startswith("_autosave") and "-backups" not in str(p)]
    else:
        raise BoardError(f"{source.name}: expected a .kicad_pcb, an .ioc, a .zip or a folder with them")
    iocs = find_ioc(folder)
    ioc = iocs[0] if iocs else None
    if not pcbs:
        if ioc:
            return from_ioc(ioc, mcu, platform)
        raise BoardError(f"{source}: no .kicad_pcb and no .ioc in it")
    pcb = max(pcbs, key=lambda p: p.stat().st_size)
    work.mkdir(parents=True, exist_ok=True)
    draft = from_kicad(pcb, find_netlist(folder, work), ioc, mcu, platform)
    if len(pcbs) > 1:
        draft.note("info", f"several layouts: used {pcb.name}, the largest")
    return draft
