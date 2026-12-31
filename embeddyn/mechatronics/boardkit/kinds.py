"""The parts a board can carry: what each is wired to, the Renode model behind it, what the Lab reads and sets, and how
it is drawn. One entry per kind; the wizard, the importers and the loader (spec.py) all work from this table."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import sensors
from ..devboards import Button, Display, Knob, Led, Mic, Speaker, Tap

COLORS = {"red": "#ff3b30", "green": "#34c759", "blue": "#0a84ff", "orange": "#ff9f0a", "yellow": "#ffd60a",
          "white": "#f4f6ff", "amber": "#ffb000", "purple": "#bf5af2", "pink": "#ff6fa5", "cyan": "#40c8ff"}


@dataclass(frozen=True)
class Role:
    """Something a part is wired to: a pin of the MCU, an analog input or a bus."""
    name: str
    title: str = ""
    required: bool = True
    what: str = "pin"              # pin | analog | spi | i2c | bus (I2C or SPI) | uart


@dataclass(frozen=True)
class Option:
    name: str
    default: Any
    title: str = ""
    choices: tuple[Any, ...] = ()


@dataclass(frozen=True)
class Kind:
    id: str
    title: str
    group: str                     # Indicators, Controls, Displays, Touch, Actuators, Sensors, Sound, Other
    roles: tuple[Role, ...]
    options: tuple[Option, ...]
    size: tuple[float, float]      # on the board, millimetres
    build: Callable[["Wiring", "PartView"], None]
    offboard: bool = False         # hangs on a cable: drawn beside the board unless it has a place on it
    text: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "title": self.title, "group": self.group, "size": list(self.size), "text": self.text,
                "offboard": self.offboard,
                "roles": [{"name": r.name, "title": r.title or r.name, "required": r.required, "what": r.what} for r in self.roles],
                "options": [{"name": o.name, "default": o.default, "title": o.title or o.name.replace("_", " "),
                             "choices": list(o.choices)} for o in self.options]}


class PartError(ValueError):
    """The part cannot be emulated as described; it is still drawn."""


@dataclass
class Wiring:
    """What the parts of one board add up to."""
    chip: Any
    leds: list[Led] = field(default_factory=list)
    buttons: list[Button] = field(default_factory=list)
    displays: list[Display] = field(default_factory=list)
    speakers: list[Speaker] = field(default_factory=list)
    microphones: list[Mic] = field(default_factory=list)
    knobs: list[Knob] = field(default_factory=list)
    taps: list[Tap] = field(default_factory=list)
    models: list[str] = field(default_factory=list)                       # entries of the board's .repl
    wires: dict[str, dict[int, list[str]]] = field(default_factory=dict)  # GPIO block -> output -> receivers
    selects: dict[str, list[tuple[str, str, tuple[str, int] | None]]] = field(default_factory=dict)   # SPI bus -> devices
    peripherals: set[str] = field(default_factory=set)                    # models that come with embeddyn
    shapes: list[dict[str, Any]] = field(default_factory=list)

    def wire(self, pin: tuple[str, int], receiver: str) -> None:
        self.wires.setdefault(pin[0], {}).setdefault(pin[1], []).append(receiver)

    def model(self, name: str, kind: str, where: str = "sysbus", **arguments: Any) -> None:
        lines = [f"{name}: {kind} @ {where}"]
        for key, value in arguments.items():
            if value is None:
                continue
            shown = str(value).lower() if isinstance(value, bool) else f'"{value}"' if isinstance(value, str) \
                and not value.startswith("&") else str(value).lstrip("&")
            lines.append(f"    {key}: {shown}")
        self.models.append("\n".join(lines))


class PartView:
    """One part of the description, with its pins looked up on the chip."""

    def __init__(self, raw: dict[str, Any], kind: Kind, chip: Any, folder: Path | None = None) -> None:
        self.raw, self.kind, self.chip, self.folder = raw, kind, chip, folder
        self.id = str(raw["id"])
        self.label = str(raw.get("label") or raw["id"])

    def text(self, role: str) -> str:
        pins = self.raw.get("pins") or {}
        value = pins.get(role)
        if value in (None, "") and role == self.kind.roles[0].name:
            value = self.raw.get("pin")
        if value in (None, "") and role in ("bus", "address"):
            value = self.raw.get(role)
        return str(value) if value not in (None, "") else ""

    def has(self, role: str) -> bool:
        return bool(self.text(role))

    def pin(self, role: str) -> tuple[str, int]:
        text = self.text(role)
        if not text:
            raise PartError(f"{self.id}: which pin is its {role}?")
        try:
            return self.chip.pin(text)
        except ValueError as error:
            raise PartError(f"{self.id}, {role}: {error}") from None

    def maybe(self, role: str) -> tuple[str, int] | None:
        return self.pin(role) if self.has(role) else None

    def analog(self, role: str) -> tuple[str, int]:
        from .chips import analog_input
        text = self.text(role)
        if not text:
            raise PartError(f"{self.id}: which analog input is its {role}?")
        try:
            return analog_input(self.chip, text)
        except ValueError as error:
            raise PartError(f"{self.id}, {role}: {error}") from None

    def bus(self, kind: str) -> str:
        if not self.has("bus"):
            either = any(r.name == "bus" and r.what == "bus" for r in self.kind.roles)      # its bus is what says which
            raise PartError(f"{self.id}: which {'I2C or SPI' if either else kind.upper()} bus is it on?")
        try:
            return self.chip.peripheral(kind, self.text("bus"))
        except ValueError as error:
            raise PartError(f"{self.id}: {error}") from None

    def opt(self, name: str) -> Any:
        default = next((o.default for o in self.kind.options if o.name == name), None)
        value = self.raw.get(name, default)
        if value in ("", None):
            return default
        if isinstance(default, bool):
            return value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "yes", "on")
        if isinstance(default, int) and not isinstance(default, bool):
            return int(str(value), 0)
        if isinstance(default, float):
            return float(value)
        return value

    def color(self, name: str = "color") -> str:
        value = str(self.opt(name) or "red").strip().lower()
        return COLORS.get(value, value if re.match(r"^#[0-9a-f]{6}$", value) else COLORS["red"])

    def place(self, **shape: Any) -> dict[str, Any]:
        """The part's drawing, where it sits on the board."""
        x, y = self.raw.get("at") or (0, 0)
        w, h = self.raw.get("size") or self.kind.size
        return {"x": float(x), "y": float(y), "w": float(w), "h": float(h), "part": self.id,
                **({"turn": float(self.raw["turn"])} if self.raw.get("turn") else {}), **shape}


def tint(color: str) -> int:
    return int(color.lstrip("#"), 16)


ACTIVE_LOW = Option("active_low", False, "lights when the pin is low")
COLOR = Option("color", "red", "colour", tuple(COLORS))


# --- indicators ---------------------------------------------------------------------------------------------------------

def _led(b: Wiring, p: PartView) -> None:
    gpio, pin = p.pin("pin")
    low = p.opt("active_low")
    b.leds.append(Led(p.id, gpio, pin, low, p.color(), p.label, glow=f"{'!' if low else ''}{gpio} {pin}"))
    b.shapes.append(p.place(type="led", color=p.color(), signal=p.id, label=p.label, style=p.opt("shape")))


def _rgb_led(b: Wiring, p: PartView) -> None:
    low, signals = p.opt("active_low"), {}
    for channel in ("red", "green", "blue"):
        if p.has(channel):
            gpio, pin = p.pin(channel)
            name = f"{p.id}_{channel}"
            b.leds.append(Led(name, gpio, pin, low, COLORS[channel], f"{p.label} {channel}",
                              glow=f"{'!' if low else ''}{gpio} {pin}"))
            signals[channel] = name
    if not signals:
        raise PartError(f"{p.id}: none of its channels has a pin")
    b.shapes.append(p.place(type="rgbled", signals=signals, label=p.label))


# --- controls -----------------------------------------------------------------------------------------------------------

def _button(b: Wiring, p: PartView) -> None:
    gpio, pin = p.pin("pin")
    b.buttons.append(Button(p.id, gpio, pin, p.opt("active_low"), p.label))
    b.shapes.append(p.place(type="button", signal=p.id, ref=str(p.raw.get("ref") or p.id), label=p.label, key=str(p.opt("key") or "")))


def _switch(b: Wiring, p: PartView) -> None:
    gpio, pin = p.pin("pin")
    b.buttons.append(Button(p.id, gpio, pin, p.opt("active_low"), p.label, latching=True))
    b.shapes.append(p.place(type="slide", signal=p.id, label=p.label))


def _pot(b: Wiring, p: PartView) -> None:
    converter, channel = p.analog("pin")
    low, high = p.opt("minimum"), p.opt("maximum")
    b.knobs.append(Knob(p.id, f"adc sysbus.{converter} {channel}", "V", round((low + high) / 2, 3), low, high, p.label))
    b.shapes.append(p.place(type="knob", signal=p.id, label=p.label, minimum=low, maximum=high, unit="V"))


def _encoder(b: Wiring, p: PartView) -> None:
    (port_a, a), (port_b, second) = p.pin("a"), p.pin("b")
    b.model(p.id, "Parts.RotaryEncoder")
    b.models.append(f"{p.id}:\n    A -> {port_a}@{a}\n    B -> {port_b}@{second}")
    b.knobs.append(Knob(p.id, f"turn sysbus.{p.id}", "", 0.0, -100.0, 100.0, p.label, step=1.0))
    push = ""
    if p.has("push"):
        gpio, pin = p.pin("push")
        push = f"{p.id}_push"
        b.buttons.append(Button(push, gpio, pin, True, f"{p.label} push"))
    b.shapes.append(p.place(type="knob", signal=p.id, label=p.label, minimum=-100, maximum=100, step=1, endless=True,
                            unit="", **({"push": push} if push else {})))


# --- displays -----------------------------------------------------------------------------------------------------------

def _screen(b: Wiring, p: PartView, source: str, color: str | None = None) -> None:
    b.displays.append(Display(f"{p.id}_screen", source, p.label, tint(color or p.color()), int(p.raw.get("rotate") or 0)))
    b.shapes.append(p.place(type="display", signal=f"{p.id}_screen", label=p.label, rotate=int(p.raw.get("rotate") or 0),
                            bezel=True))


def _on_bus(b: Wiring, p: PartView, model: str, buses: tuple[str, ...], /, dc: bool = True, **arguments: Any) -> None:
    """A part on I2C (with an address) or SPI (with a chip select, and D/C on the model's input 0)."""
    named = p.text("bus").lower()
    kind = buses[0] if len(buses) == 1 else "i2c" if "i2c" in named or "twi" in named else "spi" if "spi" in named \
        else "i2c" if p.has("address") and not p.has("cs") else "spi"
    bus = p.bus(kind)
    if kind == "i2c":
        address = p.text("address") or str(p.opt("address") or "")
        if not address:
            raise PartError(f"{p.id}: what is its I2C address?")
        b.model(p.id, model, f"{bus} 0x{int(address, 0):02X}", **arguments)
        return
    b.selects.setdefault(bus, []).append((p.id, model, p.maybe("cs")))
    b.model(p.id, model, f"<{bus}:{p.id}>", **arguments)          # spec.py puts in the place on the bus
    if dc and p.has("dc"):
        b.wire(p.pin("dc"), f"{p.id}@0")


BUS = Role("bus", "bus")
I2C_ROLES = (Role("bus", "I2C bus", what="i2c"),)
SPI_ROLES = (Role("bus", "SPI bus", what="spi"), Role("cs", "chip select", False))
TFT_ROLES = (*SPI_ROLES, Role("dc", "data/command (D/C)"))
OLED_ROLES = (Role("bus", "I2C or SPI bus", what="bus"), Role("cs", "chip select (SPI)", False), Role("dc", "data/command (SPI)", False))
ADDRESS = Option("address", "0x3C", "I2C address")
WHITE = Option("color", "white", "colour of a lit pixel", tuple(COLORS))


def _oled(model: str) -> Callable[[Wiring, PartView], None]:
    def build(b: Wiring, p: PartView) -> None:
        _on_bus(b, p, model, ("i2c", "spi"), width=p.opt("width"), height=p.opt("height"))
        _screen(b, p, p.id)
    return build


def _platform_screen(b: Wiring, p: PartView) -> None:
    source = str(p.opt("source"))
    if source not in p.chip.peripherals:
        raise PartError(f"{p.id}: the platform has no {source!r}")
    _screen(b, p, source)


def _ssd1351(b: Wiring, p: PartView) -> None:
    _on_bus(b, p, "Parts.SSD1351", ("spi",), width=p.opt("width"), height=p.opt("height"))
    _screen(b, p, p.id, "#ffffff")


def _tft(model: str) -> Callable[[Wiring, PartView], None]:
    def build(b: Wiring, p: PartView) -> None:
        _on_bus(b, p, model, ("spi",), **({"height": p.opt("height")} if model == "Video.ST7789" else {}))
        _screen(b, p, p.id, "#ffffff")
    return build


def _nokia(b: Wiring, p: PartView) -> None:
    _on_bus(b, p, "Parts.PCD8544", ("spi",))
    _screen(b, p, p.id)


def _character_lcd(b: Wiring, p: PartView) -> None:
    size = {"columns": p.opt("columns"), "rows": p.opt("rows")}
    if p.has("bus"):
        _on_bus(b, p, "Parts.LCD_PCF8574", ("i2c",), **size)
    else:
        wires = [(p.pin(role), index) for role, index in (("rs", 0), ("e", 2), ("d4", 7), ("d5", 8), ("d6", 9), ("d7", 10))]
        b.model(p.id, "Parts.HD44780", **size)
        for pin, index in wires:
            b.wire(pin, f"{p.id}@{index}")
    _screen(b, p, p.id)


def _matrix(b: Wiring, p: PartView) -> None:
    if p.has("bus"):
        _on_bus(b, p, "Parts.MAX7219", ("spi",), dc=False, devices=p.opt("devices"))
    else:
        wires = [(p.pin(role), index) for index, role in enumerate(("din", "clk", "cs"))]
        b.model(p.id, "Parts.MAX7219", devices=p.opt("devices"))
        for pin, index in wires:
            b.wire(pin, f"{p.id}@{index}")
    _screen(b, p, p.id)


def _pixels(b: Wiring, p: PartView) -> None:
    pin = p.pin("pin")
    b.model(p.id, "Parts.WS2812", count=p.opt("count"), bytesPerLed=4 if p.opt("white") else 3,
            columns=p.opt("columns") or p.opt("count"))
    b.wire(pin, f"{p.id}@0")
    _screen(b, p, p.id, "#ffffff")


def _tm1637(b: Wiring, p: PartView) -> None:
    clk, dio = p.pin("clk"), p.pin("dio")
    b.model(p.id, "Parts.TM1637", digits=p.opt("digits"))
    b.models.append(f"{p.id}:\n    Dio -> {dio[0]}@{dio[1]}")
    b.wire(clk, f"{p.id}@0")
    b.wire(p.chip.open_drain(dio), f"{p.id}@1")
    b.model(f"{p.id}_glass", "Video.SegmentDisplay", digits=p.opt("digits"), driver=f"&{p.id}")
    b.peripherals.add("SegmentDisplay")
    _screen(b, p, f"{p.id}_glass")


SEGMENTS = ("a", "b", "c", "d", "e", "f", "g", "dp")


def _seven_segment(b: Wiring, p: PartView) -> None:
    digits = p.opt("digits")
    wires = [(p.pin(name), k) for k, name in enumerate(SEGMENTS) if name != "dp" or p.has("dp")]
    wires += [(p.pin(f"digit{k + 1}"), 8 + k) for k in range(digits) if digits > 1 or p.has("digit1")]
    b.model(p.id, "Video.SegmentDisplay", digits=digits, segmentsActiveLow=p.opt("active_low"),
            digitsActiveLow=p.opt("digits_active_low"))
    b.peripherals.add("SegmentDisplay")
    for pin, index in wires:
        b.wire(pin, f"{p.id}@{index}")
    _screen(b, p, p.id)


def _apa102(b: Wiring, p: PartView) -> None:
    """DotStar: on an SPI bus (MOSI = DI, SCK = CI, no chip select) or on two pins."""
    arguments = dict(count=p.opt("count"), columns=p.opt("columns") or p.opt("count"))
    if p.has("bus"):
        _on_bus(b, p, "Parts.APA102", ("spi",), dc=False, **arguments)
    else:
        b.model(p.id, "Parts.APA102", **arguments)
        b.wire(p.pin("data"), f"{p.id}@0")
        b.wire(p.pin("clock"), f"{p.id}@1")
    _screen(b, p, p.id, "#ffffff")


def _sh1107(b: Wiring, p: PartView) -> None:
    _on_bus(b, p, "Parts.SH1107", ("i2c", "spi"), rows=p.opt("rows"))
    _screen(b, p, p.id)


def _ssd1331(b: Wiring, p: PartView) -> None:
    _on_bus(b, p, "Parts.SSD1331", ("spi",))
    _screen(b, p, p.id, "#ffffff")


def _tft_rs(model: str) -> Callable[[Wiring, PartView], None]:
    """SPI display with D/C (RS, A0) on input 0 and an optional reset on input 4."""
    def build(b: Wiring, p: PartView) -> None:
        _on_bus(b, p, model, ("spi",))
        if p.has("reset"):
            b.wire(p.pin("reset"), f"{p.id}@4")
        _screen(b, p, p.id, "#ffffff")
    return build


def _st756x(model: str) -> Callable[[Wiring, PartView], None]:
    """ST7565 (SPI) or ST7567 (SPI or I2C) 128 x 64 LCD; the glass may be mirrored as on the common modules."""
    def build(b: Wiring, p: PartView) -> None:
        _on_bus(b, p, model, ("spi", "i2c") if model == "Parts.ST7567" else ("spi",), width=p.opt("width"), height=p.opt("height"),
                mirrorX=p.opt("mirror_x"), mirrorY=p.opt("mirror_y"))
        if p.has("reset"):
            b.wire(p.pin("reset"), f"{p.id}@4")
        _screen(b, p, p.id)
    return build


def _ra8875(b: Wiring, p: PartView) -> None:
    """RA8875 800 x 480 TFT controller on SPI (no D/C line: the first byte says command or data)."""
    _on_bus(b, p, "Parts.RA8875", ("spi",), dc=False)
    if p.has("int"):
        gpio, pin = p.pin("int")
        b.models.append(f"{p.id}:\n    IRQ -> {gpio}@{pin}")       # INT#, low active
    if p.has("reset"):
        b.wire(p.pin("reset"), f"{p.id}@4")
    _screen(b, p, p.id, "#ffffff")


RESET_ROLE = Role("reset", "reset (RST)", False)
ST756X_OPTIONS = (Option("width", 128), Option("height", 64),
                  Option("mirror_x", True, "ADC-reverse glass (U8g2 64128N / JLX12864)"),
                  Option("mirror_y", False, "COM-reverse glass (U8g2 ERC12864)"))


def _tm1638(b: Wiring, p: PartView) -> None:
    """LED & KEY module: 8 digits, 8 LEDs, 8 buttons on one TM1638 (S1-S8 are the model's GPIO inputs 8-15)."""
    dio = p.pin("dio")
    b.model(p.id, "Parts.TM1638")
    b.models.append(f"{p.id}:\n    Dio -> {dio[0]}@{dio[1]}")
    for role, index in (("stb", 0), ("clk", 1), ("dio", 2)):
        b.wire(p.chip.open_drain(p.pin(role)), f"{p.id}@{index}")
    b.model(f"{p.id}_glass", "Video.SegmentDisplay", digits=8, driver=f"&{p.id}")
    b.peripherals.add("SegmentDisplay")
    _screen(b, p, f"{p.id}_glass")
    for k in range(8):
        b.buttons.append(Button(f"{p.id}_s{k + 1}", p.id, 8 + k, False, f"{p.label} S{k + 1}"))


def _is31fl3731(b: Wiring, p: PartView) -> None:
    _on_bus(b, p, "Parts.IS31FL3731", ("i2c",), dc=False, layout="wing" if p.opt("wing") else None)
    _screen(b, p, p.id)


def _tlc5947(b: Wiring, p: PartView) -> None:
    b.model(p.id, "Parts.TLC5947", devices=p.opt("devices"))
    for role, index in (("din", 0), ("clk", 1), ("lat", 2), ("oe", 3)):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    _screen(b, p, p.id, "#ffffff")


def _tlc5940(b: Wiring, p: PartView) -> None:
    """On the SPI bus (MOSI = SIN, SCK = SCLK, no chip select; what the Tlc5940 library uses) or SIN/SCLK on two pins."""
    arguments = dict(devices=p.opt("devices"), dcprgHigh=not p.has("dcprg"))
    if p.has("bus"):
        _on_bus(b, p, "Parts.TLC5940", ("spi",), dc=False, **arguments)
    else:
        b.model(p.id, "Parts.TLC5940", **arguments)
        b.wire(p.pin("sin"), f"{p.id}@0")
        b.wire(p.pin("sclk"), f"{p.id}@1")
    for role, index in (("xlat", 2), ("blank", 3), ("gsclk", 4), ("vprg", 5), ("dcprg", 6)):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    outs = [f"    {name} -> {gpio}@{pin}" for name, role in (("Sout", "sout"), ("Xerr", "xerr")) if p.has(role)
            for gpio, pin in [p.pin(role)]]
    if outs:
        b.models.append(f"{p.id}:\n" + "\n".join(outs))
    _screen(b, p, p.id, "#ffffff")


def _ht1621(b: Wiring, p: PartView) -> None:
    data = p.pin("data")
    b.model(p.id, "Parts.HT1621", layout="six-digit" if p.opt("six_digit") else None)
    b.models.append(f"{p.id}:\n    Data -> {data[0]}@{data[1]}")
    for role, index in (("cs", 0), ("wr", 1), ("data", 2), ("rd", 3)):
        if p.has(role):
            b.wire(p.chip.open_drain(p.pin(role)) if role == "data" else p.pin(role), f"{p.id}@{index}")
    if p.opt("six_digit"):
        b.model(f"{p.id}_glass", "Video.SegmentDisplay", digits=6, driver=f"&{p.id}")
        b.peripherals.add("SegmentDisplay")
        _screen(b, p, f"{p.id}_glass")
    else:
        _screen(b, p, p.id)          # the raw 32 x 4 RAM


# --- actuators ----------------------------------------------------------------------------------------------------------

def _servo(b: Wiring, p: PartView) -> None:
    pin = p.pin("pin")
    b.model(p.id, "Parts.PwmServo", range=p.opt("range"))
    b.peripherals.add("Actuators")
    b.wire(pin, f"{p.id}@0")
    b.taps.append(Tap(p.id, f"sysbus.{p.id}.Angle", "deg", p.label))
    b.shapes.append(p.place(type="servo", signal=p.id, label=p.label, range=p.opt("range")))


def _motor(b: Wiring, p: PartView) -> None:
    wires = [(p.pin("in1"), 0)] + [(p.pin(role), index) for role, index in (("in2", 1), ("enable", 2), ("standby", 3)) if p.has(role)]
    b.model(p.id, "Parts.PwmMotor", supply=p.opt("supply"), ratedVoltage=max(p.opt("supply") - 2.0, 0.5), noLoadRpm=p.opt("rpm"))   # rpm: full on at this supply, less the bridge's 2 V
    b.peripherals.add("Actuators")
    for pin, index in wires:
        b.wire(pin, f"{p.id}@{index}")
    b.taps.append(Tap(p.id, f"sysbus.{p.id}.Speed", "rpm", p.label))
    b.shapes.append(p.place(type="motor", signal=p.id, label=p.label, maximum=p.opt("rpm")))


def _stepper(b: Wiring, p: PartView) -> None:
    if p.has("step"):
        wires = [(p.pin("step"), 0), (p.pin("dir"), 1)] + [(p.pin(r), i) for r, i in (("enable", 2), ("sleep", 3)) if p.has(r)]
        b.model(p.id, "Parts.PulseStepper", stepsPerRevolution=p.opt("steps"), microsteps=p.opt("microsteps"))
        b.peripherals.add("Actuators")
    else:
        wires = [(p.pin(f"in{k + 1}"), k) for k in range(4)]
        b.model(p.id, "Parts.UnipolarStepper")
    for pin, index in wires:
        b.wire(pin, f"{p.id}@{index}")
    b.taps.append(Tap(p.id, f"sysbus.{p.id}.Angle", "deg", p.label))
    b.shapes.append(p.place(type="stepper", signal=p.id, label=p.label))


def _relay(b: Wiring, p: PartView) -> None:
    gpio, pin = p.pin("pin")
    b.leds.append(Led(p.id, gpio, pin, p.opt("active_low"), COLORS["green"], p.label))
    b.shapes.append(p.place(type="relay", signal=p.id, label=p.label))


def _bldc_motor(b: Wiring, p: PartView) -> str:
    motor = f"{p.id}_motor"
    b.model(motor, "Parts.BldcMotor", polePairs=p.opt("pole_pairs"), resistance=p.opt("resistance"), inductance=p.opt("inductance"))
    b.taps.append(Tap(motor, f"sysbus.{motor}.Speed", "rpm", p.label))
    b.shapes.append(p.place(type="motor", signal=motor, label=p.label, maximum=p.opt("rpm")))
    return motor


def _drv8313(b: Wiring, p: PartView) -> None:
    """DRV8313 (chip DRV8313) or the SimpleFOC Shield v2 (chip L6234 + INA240 current sense) with a BLDC motor."""
    motor = _bldc_motor(b, p)
    sense: dict[str, Any] = {}
    if p.has("sense_a"):
        adc, channel_a = p.analog("sense_a")
        sense = dict(adc=f"&{adc}", senseChannelA=channel_a, senseChannelB=p.analog("sense_b")[1] if p.has("sense_b") else None,
                     senseGain=0.5, senseOffset=p.opt("sense_supply") / 2, senseSupply=p.opt("sense_supply"))
    b.model(p.id, "Parts.TripleHalfBridge", chip=str(p.opt("chip")), motor=f"&{motor}", supply=p.opt("supply"),
            nSleep=not p.has("nsleep"), nReset=not p.has("nreset"), **sense)
    b.peripherals.add("Actuators")
    for role, index in (("in1", 0), ("in2", 1), ("in3", 2), ("en1", 3), ("en2", 4), ("en3", 5), ("nsleep", 6),
                        ("nreset", 7), ("enable", 8)):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    if p.has("nfault"):
        gpio, pin = p.pin("nfault")
        b.models.append(f"{p.id}:\n    Fault -> {gpio}@{pin}")
    if p.has("hall_a"):
        halls = [f"    Hall{'ABC'[k]} -> {gpio}@{pin}" for k, role in enumerate(("hall_a", "hall_b", "hall_c")) for gpio, pin in [p.pin(role)]]
        b.models.append(f"{motor}:\n" + "\n".join(halls))


def _drv8302(b: Wiring, p: PartView) -> None:
    """DRV8302 three-phase gate driver (with its current-sense amplifiers and buck) and a BLDC motor."""
    motor = _bldc_motor(b, p)
    arguments: dict[str, Any] = dict(motor=f"&{motor}", pvdd=p.opt("supply"), vref=p.opt("vref"), shunt=p.opt("shunt"),
                                     ocAdj=p.opt("oc_adj"))
    if p.has("so1"):
        adc, channel = p.analog("so1")
        arguments.update(adc=f"&{adc}", so1Channel=channel)
        if p.has("so2"):
            arguments.update(so2Channel=p.analog("so2")[1])
    b.model(p.id, "Parts.DRV8302", **arguments)
    b.peripherals.add("Actuators")
    for role, index in (("inh_a", 0), ("inl_a", 1), ("inh_b", 2), ("inl_b", 3), ("inh_c", 4), ("inl_c", 5),
                        ("en_gate", 6), ("m_pwm", 7), ("m_oc", 8), ("gain", 9), ("dc_cal", 10), ("oc_adj", 11)):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    outs = [f"    {out} -> {gpio}@{pin}" for role, out in (("nfault", "Fault"), ("noctw", "OverCurrentWarning")) if p.has(role)
            for gpio, pin in [p.pin(role)]]
    if outs:
        b.models.append(f"{p.id}:\n" + "\n".join(outs))


def _pwm_fan(b: Wiring, p: PartView) -> None:
    """A 4-wire PWM fan (Intel's 4-wire PWM fan specification): speed from the PWM duty, tach two pulses a turn."""
    b.model(p.id, "Parts.PwmFan", maxRpm=p.opt("rpm"), minRpm=p.opt("min_rpm"), minDuty=p.opt("min_duty") / 100,
            type=str(p.opt("type")), timeConstant=p.opt("spin_up"))
    b.peripherals.add("Actuators")
    if p.has("pwm"):
        b.wire(p.pin("pwm"), f"{p.id}@0")
    gpio, pin = p.pin("tach")
    b.models.append(f"{p.id}:\n    Tach -> {gpio}@{pin}")
    b.taps.append(Tap(p.id, f"sysbus.{p.id}.Rpm", "rpm", p.label))
    b.shapes.append(p.place(type="fan", signal=p.id, label=p.label))


SERIAL_ROLES = (Role("bus", "UART (or leave empty and give rx/tx pins)", False, "uart"),
                Role("rx", "MCU RX pin (software serial)", False), Role("tx", "MCU TX pin (software serial)", False))


def _serial(b: Wiring, p: PartView, baud: int) -> str:
    """The UART a serial module talks to, as a reference: one of the chip's (role bus), or a PinUART on two pins for a
    software serial port (the module's TX to the MCU's rx pin, the MCU's tx pin to the module's RX)."""
    if p.has("bus"):
        return f"&{p.bus('uart')}"
    tx, rx = p.pin("tx"), p.pin("rx")
    link = f"{p.id}_uart"
    b.model(link, "Parts.PinUART", f"{tx[0]} {tx[1]}", baud=baud)
    b.wire(p.chip.open_drain(tx), f"{link}@0")          # the bus view: high while the TX pin is still an input
    b.models.append(f"{link}:\n    TX -> {rx[0]}@{rx[1]}")
    return f"&{link}"


# class, default baud index (None: the servo has no baud setting), the bus's baud rate (None: the bus default, 57600)
SERVO_MODELS = {"XL430-W250": ("Parts.DynamixelXL430", 1, None), "STS3215": ("Parts.FeetechSTS3215", 0, None),
                "ST3215": ("Parts.FeetechSTS3215", 0, None),          # Waveshare's ST3215 is the Feetech STS3215
                "LX-16A": ("Parts.LX16A", None, 115200)}


def _smart_servo(b: Wiring, p: PartView) -> None:
    """Smart servos (DYNAMIXEL Protocol 2.0, Feetech SCS/STS, Hiwonder LX-16A) on one half-duplex UART bus, IDs first_id.."""
    model, baud, line_baud = SERVO_MODELS[str(p.opt("model"))]
    bus, direction = f"{p.id}_bus", p.maybe("dir")
    b.model(bus, "Parts.HalfDuplexServoBus", uart=f"&{p.bus('uart')}", directionPin=direction is not None, baud=line_baud)
    if direction:
        b.wire(direction, f"{bus}@0")
    for k in range(p.opt("count")):
        name = f"{p.id}{k + 1}"
        b.model(name, model, bus=f"&{bus}", id=p.opt("first_id") + k, baudIndex=baud)
        b.taps.append(Tap(name, f"sysbus.{name}.{'Position' if model == 'Parts.LX16A' else 'PresentPosition'}", "step", f"{p.label} {k + 1}"))
    b.shapes.append(p.place(type="servo", signal=f"{p.id}1", label=p.label, range=360.0))


# --- sensors ------------------------------------------------------------------------------------------------------------

def _analog_sensor(b: Wiring, p: PartView) -> None:
    converter, channel = p.analog("pin")
    b.knobs.append(Knob(p.id, f"adc sysbus.{converter} {channel}", "V", p.opt("value"), p.opt("minimum"), p.opt("maximum"), p.label))
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit="V"))


def _dht(b: Wiring, p: PartView) -> None:
    gpio, pin = p.pin("pin")
    b.model(p.id, "Parts.DHT", model=p.opt("model"))
    b.wire(p.chip.open_drain((gpio, pin)), f"{p.id}@0")
    b.models.append(f"{p.id}:\n    Data -> {gpio}@{pin}")
    b.knobs += [Knob(f"{p.id}_temperature", f"set sysbus.{p.id}.Temperature", "degC", 23.5, -20.0, 60.0, f"{p.label} temperature"),
                Knob(f"{p.id}_humidity", f"set sysbus.{p.id}.Humidity", "%", 45.0, 0.0, 100.0, f"{p.label} humidity")]
    b.shapes.append(p.place(type="sensor", signal=f"{p.id}_temperature", label=p.label, unit="degC"))


def _sonar(b: Wiring, p: PartView) -> None:
    """HC-SR04, the JSN-SR04T in trigger/echo mode or (MODE pad) in one of its serial modes on a UART or two pins, or the
    US-100 (jumper on: serial at 9600 baud, mode "serial"; off: trigger/echo)."""
    jsn = str(p.opt("model")) == "JSN-SR04T"
    us100 = str(p.opt("model")) == "US-100"
    mode = str(p.opt("mode")) if jsn or us100 else "trigger"
    if us100:
        serial = mode.startswith("serial")
        b.model(p.id, "Parts.US100", uart=_serial(b, p, 9600) if serial else None, mode="serial" if serial else "trigger")
        if not serial:
            trigger, echo = p.pin("trigger"), p.pin("echo")
            b.wire(trigger, f"{p.id}@0")
            b.models.append(f"{p.id}:\n    Echo -> {echo[0]}@{echo[1]}")
    elif mode.startswith("serial"):
        b.model(p.id, "Parts.JSNSR04T", uart=_serial(b, p, 9600), mode=mode)
    else:
        trigger, echo = p.pin("trigger"), p.pin("echo")
        b.model(p.id, "Parts.JSNSR04T" if jsn else "Parts.HCSR04", mode=mode if jsn else None)
        b.wire(trigger, f"{p.id}@0")
        b.models.append(f"{p.id}:\n    Echo -> {echo[0]}@{echo[1]}")
    start, top = (100.0, 600.0) if jsn else (20.0, 450.0) if us100 else (20.0, 400.0)
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.Distance*0.01", "cm", start, 2.0, top, p.label))
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit="cm"))


UART_SENSORS = {   # module -> (Renode class, baud, Lab knobs: name -> (property, unit, start, min, max, scale))
    "PMS5003": ("Parts.PMS5003", 9600, {"pm1": ("Pm1", "ug/m3", 8, 0, 1000, 1), "pm25": ("Pm25", "ug/m3", 12, 0, 1000, 1),
                                        "pm10": ("Pm10", "ug/m3", 15, 0, 1000, 1)}),
    "MH-Z19B": ("Parts.MHZ19B", 9600, {"co2": ("Co2", "ppm", 600, 0, 10000, 1), "temperature": ("Temperature", "degC", 23.5, 0, 50, 1)}),
    "SDS011": ("Parts.SDS011", 9600, {"pm25": ("Pm25", "ug/m3", 12.3, 0, 999.9, 1), "pm10": ("Pm10", "ug/m3", 25.6, 0, 999.9, 1)}),
    "TF-Luna": ("Parts.TFLuna", 115200, {"distance": ("Distance", "cm", 150, 0, 800, 1), "strength": ("Amplitude", "", 1200, 0, 65535, 1)}),
    "TFmini-S": ("Parts.TFminiS", 115200, {"distance": ("Distance", "cm", 150, 0, 1200, 1), "strength": ("Amplitude", "", 1200, 0, 65535, 1)}),
    "AS608": ("Parts.AS608", 57600, {"finger": ("Finger", "", 0, 0, 10, 1)}),
    "LD2410": ("Parts.LD2410", 256000, {"moving_cm": ("MovingDistance", "cm", 150, 0, 600, 1),
                                        "moving_energy": ("MovingEnergy", "", 0, 0, 100, 1),
                                        "still_cm": ("StationaryDistance", "cm", 150, 0, 600, 1),
                                        "still_energy": ("StationaryEnergy", "", 0, 0, 100, 1)}),
    "PMS7003": ("Parts.PMS7003", 9600, {"pm1": ("Pm1", "ug/m3", 8, 0, 1000, 1), "pm25": ("Pm25", "ug/m3", 12, 0, 1000, 1),
                                        "pm10": ("Pm10", "ug/m3", 15, 0, 1000, 1)}),
    "RDM6300": ("Parts.RDM6300", 9600, {"tag": ("Tag", "", 0, 0, 4294967295, 1)}),
    "PZEM-004T": ("Parts.PZEM004T", 9600, {"voltage": ("Voltage", "V", 230, 80, 260, 1), "current": ("Current", "A", 0, 0, 100, 1),
                                           "pf": ("PowerFactor", "", 1, 0, 1, 1)}),
    "BL0942": ("Parts.BL0942", 4800, {"voltage": ("Voltage", "V", 230, 0, 260, 1), "current": ("Current", "A", 0, 0, 16, 1)}),
    # 4800 8E1: a hardware UART with parity (the software-serial PinUART is 8N1)
    "CSE7766": ("Parts.CSE7766", 4800, {"voltage": ("Voltage", "V", 230, 0, 260, 1), "current": ("Current", "A", 0, 0, 16, 1)}),
    "LD2450": ("Parts.LD2450", 256000, {"x": ("X1", "mm", 0, -3000, 3000, 1), "y": ("Y1", "mm", 0, 0, 6000, 1),
                                        "speed": ("Speed1", "cm/s", 0, -300, 300, 1)}),
    "LD2420": ("Parts.LD2420", 115200, {"distance": ("Distance", "cm", 150, 0, 800, 1), "energy": ("Energy", "", 0, 0, 65535, 1)}),
}


def _uart_sensor(b: Wiring, p: PartView) -> None:
    """A serial sensor module on a UART of the chip or on two pins (software serial)."""
    model, baud, inputs = UART_SENSORS[str(p.opt("model"))]
    b.model(p.id, model, uart=_serial(b, p, baud))
    if p.has("set") and model in ("Parts.PMS5003", "Parts.PMS7003"):
        b.wire(p.chip.open_drain(p.pin("set")), f"{p.id}@0")      # SET low: sleep
    if p.has("pwm") and model == "Parts.MHZ19B":
        gpio, pin = p.pin("pwm")
        b.models.append(f"{p.id}:\n    Pwm -> {gpio}@{pin}")
    if p.has("out") and model in ("Parts.LD2410", "Parts.LD2420"):
        gpio, pin = p.pin("out")
        b.models.append(f"{p.id}:\n    Out -> {gpio}@{pin}")
    for name, (prop, unit, value, low, high, scale) in inputs.items():
        b.knobs.append(Knob(f"{p.id}_{name}", f"set sysbus.{p.id}.{prop}" + (f"*{scale:g}" if scale != 1 else ""), unit, value, low, high,
                            f"{p.label} {name}"))
    rows = {f"{p.id}_{name}": row[1] for name, row in inputs.items()}
    b.shapes.append(p.place(type="sensor", signal=next(iter(rows)), label=p.label, unit=next(iter(rows.values())), values=rows))


GNSS_MODELS = {"ATGM336H": ("Parts.ATGM336H", 9600), "NEO-M9N": ("Parts.UbloxNeoM9N", 38400),
               "ZED-F9P": ("Parts.UbloxZedF9P", 38400), "NEO-6M": ("Parts.UbloxNeo6", 9600)}


def _gnss(b: Wiring, p: PartView) -> None:
    """A GNSS receiver on a UART of the chip or on two pins (software serial)."""
    model, default_baud = GNSS_MODELS[str(p.opt("model"))]
    baud = p.opt("baud") or default_baud
    b.model(p.id, model, uart=_serial(b, p, baud), baud=baud)
    b.knobs += [Knob(f"{p.id}_lat", f"set sysbus.{p.id}.Latitude", "deg", 47.4979, -90.0, 90.0, f"{p.label} latitude"),
                Knob(f"{p.id}_lon", f"set sysbus.{p.id}.Longitude", "deg", 19.0402, -180.0, 180.0, f"{p.label} longitude"),
                Knob(f"{p.id}_speed", f"set sysbus.{p.id}.SpeedKnots", "kn", 0.0, 0.0, 100.0, f"{p.label} speed")]
    if model == "Parts.UbloxNeo6":
        b.knobs += [Knob(f"{p.id}_alt", f"set sysbus.{p.id}.Altitude", "m", 110.0, -400.0, 10000.0, f"{p.label} height"),
                    Knob(f"{p.id}_sats", f"set sysbus.{p.id}.Satellites", "", 8.0, 0.0, 12.0, f"{p.label} satellites", step=1.0)]
        if p.has("pps"):
            gpio, pin = p.pin("pps")
            b.models.append(f"{p.id}:\n    Pps -> {gpio}@{pin}")
    elif p.has("pps"):
        raise PartError(f"{p.id}: only the NEO-6M has a time pulse here")
    b.shapes.append(p.place(type="sensor", signal=f"{p.id}_lat", label=p.label, unit="deg"))


MODEM_MODELS = {"BG96": ("Parts.BG96", 115200), "SIM900": ("Parts.SIM900", 9600)}


def _modem(b: Wiring, p: PartView) -> None:
    """A mobile network modem (AT commands) on a UART or on two pins. Without a power key pin it is on from the start."""
    model, baud = MODEM_MODELS[str(p.opt("model"))]
    key = p.maybe("pwrkey")
    b.model(p.id, model, uart=_serial(b, p, baud), powerKey=key is not None)
    if key:
        through_transistor = str(p.opt("key")) == "high"
        b.wire(key if through_transistor else p.chip.open_drain(key), f"{p.id}@{int(through_transistor)}")
    if p.has("status"):
        gpio, pin = p.pin("status")
        b.models.append(f"{p.id}:\n    Status -> {gpio}@{pin}")
    b.knobs += [Knob(f"{p.id}_signal", f"set sysbus.{p.id}.SignalDbm", "dBm", -73.0, -120.0, -51.0, f"{p.label} signal", step=1.0)]
    if model == "Parts.BG96":
        b.knobs += [Knob(f"{p.id}_lat", f"set sysbus.{p.id}.Latitude", "deg", 47.4979, -90.0, 90.0, f"{p.label} latitude"),
                    Knob(f"{p.id}_lon", f"set sysbus.{p.id}.Longitude", "deg", 19.0402, -180.0, 180.0, f"{p.label} longitude"),
                    Knob(f"{p.id}_sats", f"set sysbus.{p.id}.Satellites", "", 8.0, 0.0, 12.0, f"{p.label} satellites", step=1.0)]
    b.shapes.append(p.place(type="sensor", signal=f"{p.id}_signal", label=p.label, unit="dBm"))


def _hall(b: Wiring, p: PartView) -> None:
    """A Hall switch (A3144): open collector, low while the field is past the operate point."""
    gpio, pin = p.pin("pin")
    b.model(p.id, "Parts.HallSwitch", operatePoint=p.opt("operate"), releasePoint=p.opt("release"))
    b.models.append(f"{p.id}:\n    Output -> {gpio}@{pin}")
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.FluxDensity", "G", 0.0, -500.0, 500.0, p.label))
    b.shapes.append(p.place(type="knob", signal=p.id, label=p.label, minimum=-500.0, maximum=500.0, unit="G"))


def _ir_ranger(b: Wiring, p: PartView) -> None:
    """Sharp GP2Y0A21YK0F (10-80 cm) or GP2Y0A02YK0F (20-150 cm): Vo from the distance (data sheet curve)."""
    converter, channel = p.analog("pin")
    model = str(p.opt("model"))
    b.model(p.id, f"Parts.{model}", adc=f"&{converter}", channel=channel, distance=p.opt("distance"), noise=p.opt("noise"))
    low, high = (15.0, 150.0) if model == "GP2Y0A02YK0F" else (5.0, 80.0)
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.Distance", "cm", p.opt("distance"), low, high, p.label))
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit="cm"))


def _soil_probe(b: Wiring, p: PartView) -> None:
    """FC-28 / YL-69 probe on its LM393 board: AO falls as the soil gets wetter, DO low when wetter than the trimmer."""
    converter, channel = p.analog("pin")
    b.model(p.id, "Parts.ResistiveSoilModule", adc=f"&{converter}", channel=channel, vcc=p.opt("vcc"), moisture=p.opt("moisture"),
            threshold=p.opt("threshold"))
    if p.has("do"):
        gpio, pin = p.pin("do")
        b.models.append(f"{p.id}:\n    DigitalOut -> {gpio}@{pin}")
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.Moisture", "%", p.opt("moisture"), 0.0, 100.0, p.label))
    b.shapes.append(p.place(type="knob", signal=p.id, label=p.label, minimum=0.0, maximum=100.0, unit="%"))


CAMERAS = {"OV2640": ("Sensors.OV2640", 0x30), "OV5640": ("Sensors.OV5640", 0x3C), "OV7670": ("Parts.OV767x", 0x21)}


def _camera(b: Wiring, p: PartView) -> None:
    """A DVP camera: SCCB on an I2C bus, pixels through the chip's DCMI (frame size follows the sensor for OV2640/OV5640)."""
    model, address = CAMERAS[str(p.opt("model"))]
    bus = p.bus("i2c")
    extra = {}
    if model.startswith("Sensors."):
        if "dcmi" not in p.chip.peripherals:
            raise PartError(f"{p.id}: the platform has no DCMI named dcmi (an STM32H7_DCMI, as on the GIGA R1)")
        extra = {"dcmi": "&dcmi"}
    b.model(p.id, model, f"{bus} 0x{address:02X}", **extra)
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit=""))


def _sensor_chip(b: Wiring, p: PartView) -> None:
    """A chip of sensors.json, or any Renode model: {model: Sensors.X, inputs: {name: [property, unit, value, min, max, scale]}}."""
    known = sensors.table().get(str(p.raw.get("chip") or ""))
    if known:
        model, buses, inputs = known["model"], tuple(known["buses"]), known["values"]
        if known["address"] and not p.has("address"):
            p.raw = {**p.raw, "address": f"0x{known['address']:02X}"}
    else:
        model, buses = str(p.raw.get("model") or ""), ("i2c", "spi")
        inputs = {name: (list(row) + [1.0])[:6] for name, row in (p.raw.get("inputs") or {}).items()}
        if not re.match(r"^[A-Z][\w.]+$", model):
            raise PartError(f"{p.id}: choose the sensor, or name its Renode model")
    _on_bus(b, p, model, buses, dc=False, **(known.get("arguments", {}) if known else {}))
    for name, (prop, unit, value, low, high, scale) in inputs.items():
        # spec.py knows the model's full path once every part is on its bus
        b.knobs.append(Knob(f"{p.id}_{name}", f"set <{p.id}>.{prop}" + (f"*{scale:g}" if scale != 1.0 else ""), unit, value,
                            low, high, f"{p.label} {name.replace('_', ' ')}"))
    rows = {f"{p.id}_{name}": row[1] for name, row in inputs.items()}
    b.shapes.append(p.place(type="sensor", signal=next(iter(rows), ""), label=p.label, unit=next(iter(rows.values()), ""),
                            values=rows))


# --- I/O expanders, DAC, haptic driver -----------------------------------------------------------------------------------

# chip -> class, pins, address, takes chip=, bus
EXPANDERS = {"MCP23017": ("Parts.MCP23017", 16, "0x20", True, "i2c"), "MCP23008": ("Parts.MCP23017", 8, "0x20", True, "i2c"),
             "MCP23S17": ("Parts.MCP23S17", 16, "", True, "spi"), "MCP23S08": ("Parts.MCP23S17", 8, "", True, "spi"),
             "PCF8574": ("Parts.PCF8574", 8, "0x20", True, "i2c"), "PCF8574A": ("Parts.PCF8574", 8, "0x38", True, "i2c"),
             "PCF8575": ("Parts.PCF8574", 16, "0x20", True, "i2c"),
             **{c: ("Parts.PCA9555", 16, "0x20", True, "i2c") for c in ("PCA9555", "TCA9555", "XL9555", "PCA9535", "TCA9535", "XL9535")},
             **{c: ("Parts.PCA9555", 8, "0x20", True, "i2c") for c in ("PCA9554", "TCA9554", "PCA9534", "TCA9534")},
             **{c: ("Parts.PCA9555", 8, "0x38", True, "i2c") for c in ("PCA9554A", "TCA9554A")},
             "AW9523": ("Parts.AW9523", 16, "0x58", False, "i2c"), "SX1509": ("Parts.SX1509", 16, "0x3E", False, "i2c")}


def _io_expander(b: Wiring, p: PartView) -> None:
    chip = str(p.opt("chip"))
    model, pins, address, takes_chip, bus = EXPANDERS[chip]
    if bus == "i2c" and not p.has("address"):
        p.raw = {**p.raw, "address": address}
    extra: dict[str, Any] = {"chip": chip} if takes_chip else {}
    if bus == "spi":
        extra["hardwareAddress"] = p.opt("hardware_address")
    _on_bus(b, p, model, (bus,), dc=False, **extra)
    # INT/INTA (and INTB) to MCU input pins: the model's GPIO outputs after the port pins
    lines = [f"    {pins + k} -> {gpio}@{pin}" for k, role in enumerate(("int", "intb")) if p.has(role) for gpio, pin in [p.pin(role)]]
    if lines:
        b.models.append(f"{p.id}:\n" + "\n".join(lines))
    if bus == "i2c":
        b.taps.append(Tap(p.id, f"sysbus.{p.bus('i2c')}.{p.id}.Levels", "", p.label))
    b.shapes.append(p.place(type="body", label=p.label, style="chip"))


def _ch422g(b: Wiring, p: PartView) -> None:
    """CH422G: no single address - the chip at 0x24 and its command addresses 0x38 (IO), 0x23 (OC), 0x26 (read)."""
    bus = p.bus("i2c")
    b.model(p.id, "Parts.CH422G", f"{bus} 0x24")
    for name, address in (("io", 0x38), ("oc", 0x23), ("read", 0x26)):
        b.model(f"{p.id}_{name}", "Parts.CH422GCommand", f"{bus} 0x{address:02X}", chip=f"&{p.id}", command=name)
    b.taps.append(Tap(p.id, f"sysbus.{bus}.{p.id}.Levels", "", p.label))
    b.shapes.append(p.place(type="body", label=p.label, style="chip"))


def _shift164(b: Wiring, p: PartView) -> None:
    """74HC164 (cascaded: chips): inputs A 0, B 1, CLK 2, CLR 3; outputs QA..QH of each chip."""
    b.model(p.id, "Parts.ShiftRegister164", chips=p.opt("chips"))
    for k, role in enumerate(("a", "b", "clk", "clr")):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{k}")
    b.shapes.append(p.place(type="body", label=p.label, style="chip"))


def _quad_dac(b: Wiring, p: PartView) -> None:
    """MCP4728: four channels (VOUT A-D to analog inputs), LDAC on input 0, RDY/BSY on output 0, the I2C general call."""
    bus = p.bus("i2c")
    call = f"{bus}_gc"
    if not any(m.startswith(f"{call}: ") for m in b.models):
        b.model(call, "Parts.I2CGeneralCall", f"{bus} 0x00")
    arguments: dict[str, Any] = {"vdd": p.opt("vdd"), "generalCall": f"&{call}"}
    for role, name in (("va", "channelA"), ("vb", "channelB"), ("vc", "channelC"), ("vd", "channelD")):
        if p.has(role):
            converter, channel = p.analog(role)
            arguments.update(adc=f"&{converter}", **{name: channel})
    _on_bus(b, p, "Parts.MCP4728", ("i2c",), dc=False, **arguments)
    if p.has("ldac"):
        b.wire(p.pin("ldac"), f"{p.id}@0")
    if p.has("rdy"):
        gpio, pin = p.pin("rdy")
        b.models.append(f"{p.id}:\n    0 -> {gpio}@{pin}")
    b.shapes.append(p.place(type="body", label=p.label, style="chip"))


def _dac(b: Wiring, p: PartView) -> None:
    arguments: dict[str, Any] = {}
    if p.has("out"):                               # V_OUT wired to an analog input of the MCU
        converter, channel = p.analog("out")
        arguments = {"adc": f"&{converter}", "channel": channel}
    _on_bus(b, p, "Parts.MCP4725", ("i2c",), dc=False, vdd=p.opt("vdd"), **arguments)
    b.taps.append(Tap(p.id, f"sysbus.{p.bus('i2c')}.{p.id}.Voltage", "V", p.label))
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit="V"))


def _haptic(b: Wiring, p: PartView) -> None:
    _on_bus(b, p, "Parts.DRV2605", ("i2c",), dc=False, chip=p.opt("chip"))
    if p.has("trig"):
        b.wire(p.pin("trig"), f"{p.id}@0")         # IN/TRIG follows the MCU pin
    b.taps.append(Tap(p.id, f"sysbus.{p.bus('i2c')}.{p.id}.Strength", "", p.label))
    b.shapes.append(p.place(type="motor", signal=p.id, label=p.label, maximum=1))


FLASHES = tuple(json.loads((Path(__file__).with_name("flashes.json")).read_text(encoding="utf-8")))     # tools/serial_flash_chips.py


def _flash(b: Wiring, p: PartView) -> None:
    image = str(p.opt("image") or "")
    if image:
        path = ((p.folder or Path()) / image).resolve()
        if not path.is_file():
            raise PartError(f"{p.id}: no image file {image}")
        image = path.as_posix()
    _on_bus(b, p, "Parts.SerialNorFlash", ("spi",), dc=False, part=str(p.opt("chip")), image=image or None)
    b.shapes.append(p.place(type="body", label=p.label, style="chip"))


# --- sound --------------------------------------------------------------------------------------------------------------

def _speaker(b: Wiring, p: PartView) -> None:
    text = p.text("pin")
    if re.match(r"^(sysbus\.)?dac", text, re.I):
        source = text if text.startswith("sysbus.") else f"sysbus.{text}"
    else:
        gpio, pin = p.pin("pin")
        source = f"sysbus.{gpio} {pin}"
    b.speakers.append(Speaker(p.id, source, p.label, high_pass=p.opt("high_pass")))
    b.shapes.append(p.place(type="speaker", signal=p.id, label=p.label))


def _microphone(b: Wiring, p: PartView) -> None:
    converter, channel = p.analog("pin")
    b.microphones.append(Mic(p.id, f"sysbus.{converter} {channel}", p.label, p.opt("bias"), p.opt("swing")))
    b.shapes.append(p.place(type="microphone", signal=p.id, label=p.label))


def _i2s(p: PartView) -> str:
    i2s = str(p.opt("i2s"))
    if i2s not in p.chip.peripherals:
        raise PartError(f"{p.id}: the platform has no {i2s!r} (an nRF52840 I2S)")
    return f"&{i2s}"


def _i2s_amp(b: Wiring, p: PartView) -> None:
    b.model(p.id, "Parts.MAX98357A", i2s=_i2s(p), gain=p.opt("gain"), sdModeVoltage=p.opt("sd_mode"))
    b.speakers.append(Speaker(p.id, f"sysbus.{p.id}.Level", p.label, high_pass=p.opt("high_pass")))
    b.shapes.append(p.place(type="speaker", signal=p.id, label=p.label))


def _i2s_mic(b: Wiring, p: PartView) -> None:
    b.model(p.id, "Parts.INMP441", i2s=_i2s(p), sampleWidth=p.opt("sample_width"), sampleRate=p.opt("sample_rate"),
            right=p.opt("right"), toneFrequency=p.opt("tone"), soundLevel=p.opt("level"))
    b.shapes.append(p.place(type="microphone", signal=p.id, label=p.label))


def _lm386(b: Wiring, p: PartView) -> None:
    """LM386 amplifier fed from a tone pin, with its speaker."""
    b.model(p.id, "Parts.LM386", supply=p.opt("supply"), gainResistor=p.opt("gain_resistor"), volume=p.opt("volume"),
            sourceHigh=p.opt("source_high"))
    b.wire(p.pin("pin"), f"{p.id}@0")
    b.speakers.append(Speaker(p.id, f"sysbus.{p.id}.Level", p.label, high_pass=p.opt("high_pass")))
    b.shapes.append(p.place(type="speaker", signal=p.id, label=p.label))


def _i2s_dac(b: Wiring, p: PartView) -> None:
    """PCM5102A stereo DAC on the chip's I2S, with its line output as a speaker."""
    b.model(p.id, "Parts.PCM5102A", i2s=_i2s(p), sckWired=p.opt("sck_wired"), fmt=p.opt("left_justified"), flt=p.opt("low_latency"),
            demp=p.opt("deemphasis"))
    if p.has("xsmt"):
        b.wire(p.pin("xsmt"), f"{p.id}@0")
    b.speakers.append(Speaker(p.id, f"sysbus.{p.id}.Level", p.label, high_pass=p.opt("high_pass")))
    b.shapes.append(p.place(type="speaker", signal=p.id, label=p.label))


# --- just drawn --------------------------------------------------------------------------------------------------------

def _picture(b: Wiring, p: PartView) -> None:
    b.shapes.append(p.place(type="body", label=p.label, style=p.opt("look")))


# --- popular parts batch 3 ---------------------------------------------------------------------------------------------

def _three_phase_spi(b: Wiring, p: PartView) -> None:
    """DRV8301 / DRV8323 / DRV8316 (SPI variants) with a BLDC motor: chip option, SPI bus + nSCS, six gate inputs."""
    chip = str(p.opt("chip"))
    motor = _bldc_motor(b, p)
    supply = {"DRV8301": "pvdd"}.get(chip, "vm")
    arguments: dict[str, Any] = {"motor": f"&{motor}", supply: p.opt("supply"), "vref": p.opt("vref")}
    if chip != "DRV8316":
        arguments.update(shunt=p.opt("shunt"), rdsOn=p.opt("rds_on"))
    sense = ("so1", "so2") if chip == "DRV8301" else ("soa", "sob", "soc")
    names = ("so1Channel", "so2Channel") if chip == "DRV8301" else ("soAChannel", "soBChannel", "soCChannel")
    for role, name in zip(sense, names):
        if p.has(role):
            adc, channel = p.analog(role)
            arguments.update(adc=f"&{adc}", **{name: channel})
    _on_bus(b, p, f"Parts.{chip}", ("spi",), dc=False, **arguments)
    b.peripherals.add("Actuators")
    enable = {"DRV8301": "en_gate", "DRV8323": "enable", "DRV8316": "nsleep"}[chip]
    for role, index in (("inh_a", 0), ("inl_a", 1), ("inh_b", 2), ("inl_b", 3), ("inh_c", 4), ("inl_c", 5), (enable, 6),
                        ("dc_cal" if chip == "DRV8301" else "drvoff", 7)):
        if p.has(role) and not (chip == "DRV8323" and index == 7):
            b.wire(p.pin(role), f"{p.id}@{index}")
    outs = [f"    {out} -> {gpio}@{pin}" for role, out in (("nfault", "Fault"), ("noctw", "OverCurrentWarning")) if p.has(role)
            for gpio, pin in [p.pin(role)]]
    if outs:
        b.models.append(f"{p.id}:\n" + "\n".join(outs))


def _tmc6300(b: Wiring, p: PartView) -> None:
    """TMC6300 low-voltage three-phase driver (six inputs, DIAG) with a BLDC motor."""
    motor = _bldc_motor(b, p)
    b.model(p.id, "Parts.TMC6300", motor=f"&{motor}", supply=p.opt("supply"))
    b.peripherals.add("Actuators")
    for role, index in (("uh", 0), ("ul", 1), ("vh", 2), ("vl", 3), ("wh", 4), ("wl", 5), ("vio", 6)):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    if p.has("diag"):
        gpio, pin = p.pin("diag")
        b.models.append(f"{p.id}:\n    Diag -> {gpio}@{pin}")


def _brushed_driver(b: Wiring, p: PartView) -> None:
    """Single brushed DC motor driver (Cytron MD10C, DRV8838, MAX14870) with its motor (the tree's HBridgeMotor)."""
    chip = str(p.opt("chip"))
    motor = f"{p.id}_motor"
    b.model(motor, "Parts.HBridgeMotor", supply=p.opt("supply"), drop=0, ratedVoltage=p.opt("supply"),
            noLoadRpm=p.opt("rpm"), coastOnLow=True)
    b.model(p.id, "Parts.BrushedDcDriver", chip=chip, motor=f"&{motor}", supply=p.opt("supply"),
            motorResistance=p.opt("resistance"), senseResistor=p.opt("sense_resistor"))
    roles = {"MD10C": (("dir", 0), ("pwm", 1)), "DRV8838": (("ph", 0), ("en", 1), ("nsleep", 2)),
             "MAX14870": (("dir", 0), ("pwm", 1), ("nen", 2))}[chip]
    for role, index in roles:
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    if p.has("nfault"):
        gpio, pin = p.pin("nfault")
        b.models.append(f"{p.id}:\n    Fault -> {gpio}@{pin}")
    b.taps.append(Tap(motor, f"sysbus.{motor}.Speed", "rpm", p.label))
    b.shapes.append(p.place(type="motor", signal=motor, label=p.label, maximum=p.opt("rpm")))


def _l6470(b: Wiring, p: PartView) -> None:
    """L6470 dSPIN (SPI motion engine) and its stepper; devices > 1: a daisy chain on one CS."""
    _on_bus(b, p, "Parts.L6470", ("spi",), dc=False, devices=p.opt("devices"), supply=p.opt("supply"), stepsPerRev=p.opt("steps"))
    for role, index in (("stby", 0), ("sw", 1), ("stck", 2)):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    outs = [f"    {out} -> {gpio}@{pin}" for role, out in (("busy", "Busy"), ("flag", "Flag")) if p.has(role)
            for gpio, pin in [p.pin(role)]]
    if outs:
        b.models.append(f"{p.id}:\n" + "\n".join(outs))
    b.shapes.append(p.place(type="stepper", signal=p.id, label=p.label))


def _tpa3116(b: Wiring, p: PartView) -> None:
    """TPA3116D2 class-D amplifier fed from tone pins, with its speakers (left; right unless PBTL)."""
    b.model(p.id, "Parts.TPA3116D2", pvcc=p.opt("supply"), gainDb=p.opt("gain_db"), pbtl=p.opt("pbtl"),
            volume=p.opt("volume"), sourceHigh=p.opt("source_high"), plimit=p.opt("plimit"))
    for role, index in (("left", 0), ("right", 1), ("sdz", 2), ("mute", 3)):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    if p.has("faultz"):
        gpio, pin = p.pin("faultz")
        b.models.append(f"{p.id}:\n    Fault -> {gpio}@{pin}")
    b.speakers.append(Speaker(p.id, f"sysbus.{p.id}.Level", p.label, high_pass=p.opt("high_pass")))
    if not p.opt("pbtl") and p.has("right"):
        b.speakers.append(Speaker(f"{p.id}_r", f"sysbus.{p.id}.LevelRight", f"{p.label} R", high_pass=p.opt("high_pass")))
    b.shapes.append(p.place(type="speaker", signal=p.id, label=p.label))


SERVO_CONTROLLERS = {"Pololu Maestro": "Parts.PololuMaestro", "RoboClaw": "Parts.RoboClaw", "ODrive v3.6": "Parts.ODrive"}


def _servo_controller(b: Wiring, p: PartView) -> None:
    """Serial motion controllers on a UART (or two pins): Pololu Maestro (servos on its channels), RoboClaw, ODrive."""
    controller = str(p.opt("model"))
    model = SERVO_CONTROLLERS[controller]
    if model == "Parts.PololuMaestro":
        b.model(p.id, model, uart=_serial(b, p, 9600), channels=p.opt("channels"))
        b.peripherals.add("Actuators")
        lines = []
        for k in range(min(p.opt("servos"), p.opt("channels"))):
            servo = f"{p.id}_servo{k}"
            b.model(servo, "Parts.PwmServo", range=180.0)
            lines.append(f"    {k} -> {servo}@0")
            b.taps.append(Tap(servo, f"sysbus.{servo}.Angle", "deg", f"{p.label} {k}"))
        if lines:
            b.models.append(f"{p.id}:\n" + "\n".join(lines))
    elif model == "Parts.RoboClaw":
        b.model(p.id, model, uart=_serial(b, p, 38400), address=0x80)
    else:
        b.model(p.id, model, uart=_serial(b, p, 115200))
    b.shapes.append(p.place(type="body", label=p.label, style="chip"))


def _grey_oled(model: str, buses: tuple[str, ...] = ("spi", "i2c")) -> Callable[[Wiring, PartView], None]:
    """SSD1322 / SSD1325 / SSD1362 / SH1122 grey OLED: SPI with D/C on input 0 (or I2C), RES# on input 4."""
    def build(b: Wiring, p: PartView) -> None:
        _on_bus(b, p, model, buses, width=p.opt("width"), height=p.opt("height"))
        if p.has("reset"):
            b.wire(p.pin("reset"), f"{p.id}@4")
        _screen(b, p, p.id)
    return build


def _sharp_memory(b: Wiring, p: PartView) -> None:
    """Sharp memory LCD: SCS is high active - the model listens on the SPI bus (-1) while its input 0 is high."""
    bus = p.bus("spi")
    b.model(p.id, "Parts.SharpMemoryLcd", f"{bus} -1", width=p.opt("width"), height=p.opt("height"))
    b.wire(p.pin("cs"), f"{p.id}@0")
    if p.has("disp"):
        b.wire(p.pin("disp"), f"{p.id}@1")
    if p.has("extcomin"):
        b.wire(p.pin("extcomin"), f"{p.id}@2")
    _screen(b, p, p.id, "#e8e8e0")


def _ssd1677(b: Wiring, p: PartView) -> None:
    """SSD1677 e-paper: D/C on input 0, RES# on input 1, BUSY back to the MCU."""
    _on_bus(b, p, "Parts.SSD1677", ("spi",), width=p.opt("width"), height=p.opt("height"))
    if p.has("reset"):
        b.wire(p.pin("reset"), f"{p.id}@1")
    if p.has("busy"):
        gpio, pin = p.pin("busy")
        b.models.append(f"{p.id}:\n    Busy -> {gpio}@{pin}")
    _screen(b, p, p.id, "#f2f1ec")


def _it8951(b: Wiring, p: PartView) -> None:
    """IT8951 e-paper controller (SPI, no D/C): RESET on input 0, HRDY back to the MCU."""
    _on_bus(b, p, "Parts.IT8951", ("spi",), dc=False, width=p.opt("width"), height=p.opt("height"))
    if p.has("reset"):
        b.wire(p.pin("reset"), f"{p.id}@0")
    if p.has("hrdy"):
        gpio, pin = p.pin("hrdy")
        b.models.append(f"{p.id}:\n    Hrdy -> {gpio}@{pin}")
    _screen(b, p, p.id, "#f2f1ec")


def _st75256(b: Wiring, p: PartView) -> None:
    _on_bus(b, p, "Parts.ST75256", ("spi",), height=p.opt("height"))
    if p.has("reset"):
        b.wire(p.pin("reset"), f"{p.id}@4")
    _screen(b, p, p.id)


def _ks0108(b: Wiring, p: PartView) -> None:
    """KS0108 128 x 64 on GPIO pins: D/I 0, E 1, R/W 2, CS1 3, RST 4, CS2 5, DB0-DB7 8-15."""
    b.model(p.id, "Parts.KS0108", csActiveHigh=p.opt("cs_active_high"))
    for role, n in (("di", 0), ("e", 1), ("rw", 2), ("cs1", 3), ("rst", 4), ("cs2", 5), *((f"d{k}", 8 + k) for k in range(8))):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{n}")
    _screen(b, p, p.id)


def _sk9822(b: Wiring, p: PartView) -> None:
    """SK9822 strip: as _apa102 (SPI bus, MOSI = DI, SCK = CI, no chip select, or two pins)."""
    arguments = dict(count=p.opt("count"), columns=p.opt("columns") or p.opt("count"))
    if p.has("bus"):
        _on_bus(b, p, "Parts.SK9822", ("spi",), dc=False, **arguments)
    else:
        b.model(p.id, "Parts.SK9822", **arguments)
        b.wire(p.pin("data"), f"{p.id}@0")
        b.wire(p.pin("clock"), f"{p.id}@1")
    _screen(b, p, p.id, "#ffffff")


def _tm1640(b: Wiring, p: PartView) -> None:
    """16-digit module or 8 x 16 matrix: SCLK input 0, DIN input 1 (write only, no ACK)."""
    b.model(p.id, "Parts.TM1640", digits=p.opt("digits"))
    b.wire(p.pin("sclk"), f"{p.id}@0")
    b.wire(p.pin("din"), f"{p.id}@1")
    if p.opt("matrix"):
        _screen(b, p, p.id)                  # 16 x 8 picture
    else:
        b.model(f"{p.id}_glass", "Video.SegmentDisplay", digits=p.opt("digits"), driver=f"&{p.id}")
        b.peripherals.add("SegmentDisplay")
        _screen(b, p, f"{p.id}_glass")


def _tm1650(b: Wiring, p: PartView) -> None:
    """4-digit module with keys: SCL input 0, SDA input 1 (open-drain views), Sda back to the SDA pin; keys inputs 8-35."""
    sda = p.pin("sda")
    b.model(p.id, "Parts.TM1650")
    b.models.append(f"{p.id}:\n    Sda -> {sda[0]}@{sda[1]}")
    b.wire(p.chip.open_drain(p.pin("scl")), f"{p.id}@0")
    b.wire(p.chip.open_drain(sda), f"{p.id}@1")
    b.model(f"{p.id}_glass", "Video.SegmentDisplay", digits=4, driver=f"&{p.id}")
    b.peripherals.add("SegmentDisplay")
    _screen(b, p, f"{p.id}_glass")


def _tm1621(b: Wiring, p: PartView) -> None:
    data = p.pin("data")
    b.model(p.id, "Parts.TM1621", variant=p.opt("variant"), layout="six-digit" if p.opt("six_digit") else None)
    b.models.append(f"{p.id}:\n    Data -> {data[0]}@{data[1]}")
    for role, index in (("cs", 0), ("wr", 1), ("data", 2), ("rd", 3)):
        if p.has(role):
            b.wire(p.chip.open_drain(p.pin(role)) if role == "data" else p.pin(role), f"{p.id}@{index}")
    if p.opt("six_digit"):
        b.model(f"{p.id}_glass", "Video.SegmentDisplay", digits=6, driver=f"&{p.id}")
        b.peripherals.add("SegmentDisplay")
        _screen(b, p, f"{p.id}_glass")
    else:
        _screen(b, p, p.id)


HUB75_PINS = ("r1", "g1", "b1", "r2", "g2", "b2", "a", "b", "c", "d", "e", "clk", "lat", "oe")
HUB75_ROLES = tuple(Role(r, r.upper(), r not in ("d", "e")) for r in HUB75_PINS)


def _hub75(b: Wiring, p: PartView) -> None:
    b.model(p.id, "Parts.Hub75Panel", width=p.opt("width"), height=p.opt("height"), driver=p.opt("driver"))
    for index, role in enumerate(HUB75_PINS):
        if p.has(role):
            b.wire(p.pin(role), f"{p.id}@{index}")
    _screen(b, p, p.id)


QSPI_ROLES = (Role("bus", "SPI/QSPI bus (SCK, D0-D3)", True, "spi"), Role("cs", "CS"), Role("rst", "RST", False))
QSPI_OPTIONS = (Option("width", 0, "frame memory width (0 = controller maximum)"), Option("height", 0, "frame memory height"),
                Option("view_x", 0, "glass column offset"), Option("view_width", 0, "glass width (0 = all)"),
                Option("view_height", 0, "glass height (0 = all)"))


def _qspi_panel(cls: str) -> Callable[[Wiring, PartView], None]:
    def build(b: Wiring, p: PartView) -> None:
        """QSPI panel on an SPI master (the ESP32's SPI2/SPI3 carry its byte stream); CS input 0, RST input 1."""
        sizes = {name: p.opt(option) or None for name, option in (("width", "width"), ("height", "height"), ("viewX", "view_x"),
                                                                    ("viewWidth", "view_width"), ("viewHeight", "view_height"))}
        _on_bus(b, p, f"Parts.{cls}", ("spi",), dc=False, **sizes)
        b.wire(p.pin("cs"), f"{p.id}@0")
        if p.has("rst"):
            b.wire(p.pin("rst"), f"{p.id}@1")
        _screen(b, p, p.id)
    return build


def _axs15231b(b: Wiring, p: PartView) -> None:
    """AXS15231B: the QSPI panel and, with an I2C bus, its touch side at 0x3B (INT to the int pin)."""
    _qspi_panel("AXS15231B")(b, p)
    if p.has("i2c"):
        try:
            bus = p.chip.peripheral("i2c", p.text("i2c"))
        except ValueError as error:
            raise PartError(f"{p.id}: {error}") from None
        b.model(f"{p.id}_touch", "Parts.AXS15231BTouch", f"{bus} 0x3B")
        if p.has("int"):
            gpio, pin = p.pin("int")
            b.models.append(f"{p.id}_touch:\n    Interrupt -> {gpio}@{pin}")


# --- touch panels ---------------------------------------------------------------------------------------------------------

TOUCH_ROLES = (Role("bus", "I2C bus", what="i2c"), Role("int", "INT / IRQ", False), Role("rst", "RST", False))
TOUCH_OPTIONS = (Option("screen", "", "the display it lies on (its part id)"), Option("width", 240, "touch columns (pixels across)"),
                 Option("height", 320, "touch rows (pixels down)"), Option("swap_xy", False, "the panel's X runs down the glass"),
                 Option("invert_x", False, "X counts from the right"), Option("invert_y", False, "Y counts from the bottom"))


def touch_knob(b: Wiring, p: PartView, span: tuple[float, float], screen: str = "") -> None:
    """The Lab's finger on the glass: a slot of BoardIO (touch), and a mark for the display card that lies under it."""
    sx, sy = span
    if p.opt("swap_xy"):
        sx, sy = sy, sx
    sx, sy = -sx if p.opt("invert_x") else sx, -sy if p.opt("invert_y") else sy
    b.knobs.append(Knob(f"{p.id}_finger", f"touch <{p.id}> {sx:g} {sy:g}{' swap' if p.opt('swap_xy') else ''}", "", -1.0, -1.0,
                        16777215.0, f"{p.label} finger", step=1.0))
    b.shapes.append({"type": "touch", "part": p.id, "signal": f"{p.id}_finger", "screen": screen or str(p.opt("screen") or ""), "x": 0.0, "y": 0.0})


def _touch(model: str, irq: str = "Interrupt", span: str = "pixels", **fixed: Any) -> Callable[[Wiring, PartView], None]:
    """An I2C touch controller; the Lab's clicks on the display reach its Touch(x, y) (pixels, percent or raw 12-bit)."""
    def build(b: Wiring, p: PartView) -> None:
        address = p.text("address") or str(p.opt("address") or "")
        sizes = {"width": p.opt("width"), "height": p.opt("height")} if span == "construct" else {}
        b.model(p.id, model, f"{p.bus('i2c')} 0x{int(address, 0):02X}", **sizes,
                **{k: p.opt(k) if k in {o.name for o in p.kind.options} else v for k, v in fixed.items()})
        if p.has("int"):
            gpio, pin = p.pin("int")
            b.models.append(f"{p.id}:\n    {irq} -> {gpio}@{pin}")
        w, h = p.opt("width"), p.opt("height")
        touch_knob(b, p, (100.0, 100.0) if span == "percent" else (4095.0, 4095.0) if span == "raw" else (max(1, w - 1), max(1, h - 1)))
    return build


def _gas_sensor(b: Wiring, p: PartView) -> None:
    """MQ-series gas sensor module: AO = VCC·RL/(RL+Rs) from the data sheet curve, DO low above the trimmer."""
    converter, channel = p.analog("pin")
    b.model(p.id, "Parts.MQGasSensor", adc=f"&{converter}", channel=channel, type=str(p.opt("type")), ppm=p.opt("ppm"),
            loadResistance=p.opt("rl"), r0=p.opt("r0"), threshold=p.opt("threshold"), warmUpTime=p.opt("warmup"))
    if p.has("do"):
        gpio, pin = p.pin("do")
        b.models.append(f"{p.id}:\n    DigitalOut -> {gpio}@{pin}")
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.Ppm", "ppm", p.opt("ppm"), 0.0, 10000.0, p.label))
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit="ppm"))


def _dust_sensor(b: Wiring, p: PartView) -> None:
    """Sharp GP2Y1010AU0F: Vo during the MCU's LED pulse (LED pin active low on the bare sensor)."""
    converter, channel = p.analog("pin")
    b.model(p.id, "Parts.GP2Y1010AU0F", adc=f"&{converter}", channel=channel, density=p.opt("density"),
            ledActiveLow=p.opt("led_active_low"))
    b.wire(p.pin("led"), f"{p.id}@0")
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.Density", "mg/m3", p.opt("density"), 0.0, 0.8, p.label))
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit="mg/m3"))


SIMPLE_ANALOG = {   # module -> (class, property, unit, start, min, max)
    "TEMT6000": ("Parts.TEMT6000", "Illuminance", "lx", 100.0, 0.0, 2000.0),
    "NTC 10k (KY-013)": ("Parts.NtcThermistorModule", "Temperature", "degC", 25.0, -40.0, 125.0),
    "SCT-013-000": ("Parts.SCT013", "Current", "A", 0.0, 0.0, 100.0),
    "SCT-013-030": ("Parts.SCT013", "Current", "A", 0.0, 0.0, 30.0),
}


def _analog_module(b: Wiring, p: PartView) -> None:
    """Analog modules with an electrical model: light (TEMT6000), temperature (NTC), AC current (SCT-013)."""
    model, prop, unit, start, low, high = SIMPLE_ANALOG[str(p.opt("model"))]
    converter, channel = p.analog("pin")
    extra = {"variant": str(p.opt("model"))[8:]} if model == "Parts.SCT013" else {}
    b.model(p.id, model, adc=f"&{converter}", channel=channel, **extra)
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.{prop}", unit, start, low, high, p.label))
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit=unit))


def _power_meter_pulse(b: Wiring, p: PartView) -> None:
    """HLW8012: CF (power) and CF1 (current or voltage by SEL) square waves."""
    b.model(p.id, "Parts.HLW8012")
    for role, out in (("cf", "CF"), ("cf1", "CF1")):
        gpio, pin = p.pin(role)
        b.models.append(f"{p.id}:\n    {out} -> {gpio}@{pin}")
    b.wire(p.pin("sel"), f"{p.id}@0")
    b.knobs += [Knob(f"{p.id}_v", f"set sysbus.{p.id}.Voltage", "V", 230.0, 0.0, 260.0, f"{p.label} voltage"),
                Knob(f"{p.id}_i", f"set sysbus.{p.id}.Current", "A", 0.0, 0.0, 16.0, f"{p.label} current")]
    b.shapes.append(p.place(type="sensor", signal=f"{p.id}_i", label=p.label, unit="A"))


PIN = (Role("pin", "pin"),)
ANALOG = (Role("pin", "analog input", what="analog"),)

KINDS: dict[str, Kind] = {k.id: k for k in (
    Kind("led", "LED", "Indicators", PIN, (COLOR, ACTIVE_LOW, Option("shape", "chip", "shape", ("chip", "round"))), (2.0, 1.25), _led),
    Kind("rgb_led", "RGB LED", "Indicators", (Role("red"), Role("green"), Role("blue")), (ACTIVE_LOW,), (3.5, 2.8), _rgb_led),
    Kind("pixels", "Addressable LEDs (WS2812)", "Indicators", PIN,
         (Option("count", 8, "LEDs"), Option("columns", 0, "per row (0 = one row)"), Option("white", False, "has a white LED (RGBW)")),
         (40.0, 5.0), _pixels),
    Kind("dotstar", "Addressable LEDs (APA102 / DotStar)", "Indicators",
         (Role("bus", "SPI bus (MOSI = DI, SCK = CI)", False, "spi"), Role("data", "DI", False), Role("clock", "CI", False)),
         (Option("count", 8, "LEDs"), Option("columns", 0, "per row (0 = one row)")), (40.0, 5.0), _apa102),
    Kind("button", "Push button", "Controls", PIN, (Option("active_low", True, "pressed pulls the pin low"),
         Option("key", "", "keyboard key")), (6.2, 6.2), _button),
    Kind("switch", "Slide or DIP switch", "Controls", PIN, (Option("active_low", False, "on pulls the pin low"),), (8.6, 4.0), _switch),
    Kind("potentiometer", "Potentiometer", "Controls", ANALOG, (Option("minimum", 0.0, "lowest voltage"),
         Option("maximum", 3.3, "highest voltage")), (10.0, 10.0), _pot),
    Kind("encoder", "Rotary encoder", "Controls", (Role("a", "A (CLK)"), Role("b", "B (DT)"), Role("push", "push switch", False)),
         (), (12.0, 12.0), _encoder),
    Kind("oled", "OLED, SSD1306", "Displays", OLED_ROLES, (ADDRESS, Option("width", 128), Option("height", 64, "", (64, 32)), WHITE),
         (24.7, 13.6), _oled("Parts.SSD1306")),
    Kind("oled_ssd1305", "OLED 2.23 in 128 × 32, SSD1305", "Displays", OLED_ROLES, (ADDRESS, Option("width", 128), Option("height", 32), WHITE),
         (55.0, 13.1), _oled("Parts.SSD1305")),
    Kind("oled_sh1106", "OLED, SH1106", "Displays", OLED_ROLES, (ADDRESS, Option("width", 128), Option("height", 64), WHITE),
         (29.4, 14.7), _oled("Parts.SH1106")),
    Kind("oled_sh1107", "OLED 128 × 128 / 128 × 64, SH1107", "Displays", OLED_ROLES,
         (ADDRESS, Option("rows", 128, "COM rows", (128, 64)), WHITE), (23.0, 23.0), _sh1107),
    Kind("oled_ssd1327", "Grey OLED, SSD1327", "Displays", OLED_ROLES, (ADDRESS, Option("width", 128), Option("height", 128), WHITE),
         (27.0, 27.0), _oled("Parts.SSD1327")),
    Kind("oled_ssd1351", "Colour OLED, SSD1351", "Displays", TFT_ROLES, (Option("width", 128), Option("height", 128)), (27.0, 27.0), _ssd1351),
    Kind("oled_ssd1331", "Colour OLED 96 × 64, SSD1331", "Displays", TFT_ROLES, (), (20.1, 13.4), _ssd1331),
    Kind("tft_ili9341", "Colour TFT 240 × 320, ILI9341", "Displays", TFT_ROLES, (), (43.2, 57.6), _tft("Video.ILI9341")),
    Kind("tft_st7789", "Colour TFT, ST7789", "Displays", TFT_ROLES, (Option("height", 240, "lines", (240, 320)),), (23.4, 23.4), _tft("Video.ST7789")),
    Kind("lcd_nokia", "Nokia 5110 LCD, PCD8544", "Displays", TFT_ROLES, (Option("color", "#9fc08a", "colour"),), (30.0, 20.0), _nokia),
    Kind("character_lcd", "Character LCD, HD44780", "Displays",
         (Role("bus", "I2C bus (with a PCF8574 backpack)", False, "i2c"), *(Role(r, r.upper(), False) for r in ("rs", "e", "d4", "d5", "d6", "d7"))),
         (Option("columns", 16), Option("rows", 2), Option("address", "0x27", "I2C address"), Option("color", "cyan", "colour", tuple(COLORS))),
         (64.5, 16.0), _character_lcd),
    Kind("seven_segment", "Seven-segment digits", "Displays",
         (*(Role(s, f"segment {s.upper()}" if s != "dp" else "point", s != "dp") for s in SEGMENTS),
          *(Role(f"digit{k}", f"digit {k}", False) for k in range(1, 9))),
         (Option("digits", 1), COLOR, Option("active_low", False, "segments light when low (common anode)"),
          Option("digits_active_low", True, "a digit is on when its pin is low")), (12.7, 19.0), _seven_segment),
    Kind("tft_ili9225", "Colour TFT 176 × 220, ILI9225", "Displays", (*TFT_ROLES, RESET_ROLE), (), (35.0, 44.0), _tft_rs("Parts.ILI9225")),
    Kind("lcd_st7565", "Graphic LCD 128 × 64, ST7565", "Displays", (*TFT_ROLES, RESET_ROLE), ST756X_OPTIONS, (52.0, 30.0),
         _st756x("Parts.ST7565")),
    Kind("lcd_st7567", "Graphic LCD 128 × 64, ST7567 (SPI or I2C)", "Displays", (*OLED_ROLES, RESET_ROLE), (*ST756X_OPTIONS, ADDRESS),
         (52.0, 30.0), _st756x("Parts.ST7567")),
    Kind("tft_ra8875", "TFT controller 800 × 480, RA8875", "Displays", (*SPI_ROLES, Role("int", "INT (touch)", False), RESET_ROLE), (),
         (154.0, 86.0), _ra8875),
    Kind("tm1638", "LED & KEY board, TM1638", "Displays", (Role("stb", "STB"), Role("clk", "CLK"), Role("dio", "DIO")), (COLOR,),
         (76.0, 50.0), _tm1638),
    Kind("led_matrix_is31fl3731", "Charlieplexed LED matrix, IS31FL3731", "Displays", I2C_ROLES,
         (Option("address", "0x74", "I2C address", ("0x74", "0x75", "0x76", "0x77")), Option("wing", False, "15 × 7 CharlieWing"), COLOR),
         (42.0, 27.0), _is31fl3731),
    Kind("lcd_ht1621", "Segment LCD, HT1621", "Displays", (Role("cs", "CS"), Role("wr", "WR"), Role("data", "DATA"), Role("rd", "RD", False)),
         (Option("six_digit", True, "the common 6-digit module"),), (60.0, 32.0), _ht1621),
    Kind("tm1637", "Clock display, TM1637", "Displays", (Role("clk", "CLK"), Role("dio", "DIO")), (Option("digits", 4), COLOR),
         (30.0, 14.0), _tm1637),
    Kind("led_matrix", "LED matrix 8 × 8, MAX7219", "Displays",
         (Role("bus", "SPI bus", False, "spi"), Role("din", "DIN", False), Role("clk", "CLK", False), Role("cs", "CS/LOAD", False)),
         (Option("devices", 1, "matrices in the chain"), COLOR), (32.0, 32.0), _matrix),
    Kind("platform_display", "A display the platform file already has", "Displays", (), (Option("source", "", "its name in the platform file"), WHITE),
         (40.0, 30.0), _platform_screen),
    Kind("servo", "RC servo", "Actuators", (Role("pin", "pulse"),), (Option("range", 180.0, "range (degrees)"),), (23.0, 23.0), _servo, True),
    Kind("dc_motor", "DC motor on an H-bridge", "Actuators",
         (Role("in1", "IN1"), Role("in2", "IN2", False), Role("enable", "enable or PWM", False), Role("standby", "standby", False)),
         (Option("supply", 9.0, "supply (V)"), Option("rpm", 200.0, "speed without load (rpm)")), (24.0, 24.0), _motor, True),
    Kind("stepper", "Stepper motor", "Actuators",
         (Role("step", "STEP", False), Role("dir", "DIR", False), Role("enable", "enable (low = on)", False), Role("sleep", "sleep (low = off)", False),
          *(Role(f"in{k}", f"IN{k} (without a STEP pin)", False) for k in range(1, 5))),
         (Option("steps", 200, "steps per turn"), Option("microsteps", 1)), (28.0, 28.0), _stepper, True),
    Kind("smart_servo", "Smart servos on a serial bus (DYNAMIXEL, Feetech / Waveshare ST3215, Hiwonder LX-16A)", "Actuators",
         (Role("bus", "UART", what="uart"), Role("dir", "direction pin (buffer DIR)", False)),
         (Option("model", "XL430-W250", "servo", tuple(SERVO_MODELS)), Option("count", 1, "servos on the bus"),
          Option("first_id", 1, "ID of the first servo")), (28.5, 34.0), _smart_servo, True),
    Kind("haptic", "Haptic motor driver, DRV2605L", "Actuators", (*I2C_ROLES, Role("trig", "IN/TRIG", False)),
         (Option("chip", "DRV2605L", "chip", ("DRV2605L", "DRV2605")), Option("address", "0x5A", "I2C address")), (10.0, 10.0), _haptic, True),
    Kind("bldc_driver", "BLDC driver + motor (DRV8313, SimpleFOC Shield v2 / L6234)", "Actuators",
         (*(Role(r, r.upper(), False) for r in ("in1", "in2", "in3", "en1", "en2", "en3")),
          Role("enable", "EN (all three, the shield's enable pin)", False), Role("nsleep", "nSLEEP", False),
          Role("nreset", "nRESET", False), Role("nfault", "nFAULT (open drain, pull-up on the MCU)", False),
          Role("hall_a", "hall A", False), Role("hall_b", "hall B", False), Role("hall_c", "hall C", False),
          Role("sense_a", "current sense A (shield: A0 or A1)", False, "analog"),
          Role("sense_b", "current sense B (shield: A2 or A3)", False, "analog")),
         (Option("chip", "DRV8313", "driver", ("DRV8313", "L6234")), Option("supply", 12.0, "VM (V)"),
          Option("pole_pairs", 7), Option("resistance", 5.0, "phase resistance (ohm)"),
          Option("inductance", 0.002, "phase inductance (H)"), Option("rpm", 1000.0, "scale of the speed gauge"),
          Option("sense_supply", 5.0, "INA240 ADC range pads (V)", (3.3, 5.0))), (40.0, 30.0), _drv8313, True),
    Kind("gate_driver", "3-phase gate driver + motor, DRV8302", "Actuators",
         (*(Role(r, r.upper(), False) for r in ("inh_a", "inl_a", "inh_b", "inl_b", "inh_c", "inl_c")),
          Role("en_gate", "EN_GATE"), Role("m_pwm", "M_PWM (high = 3-PWM)", False), Role("m_oc", "M_OC (high = latch)", False),
          Role("gain", "GAIN (high = 40 V/V)", False), Role("dc_cal", "DC_CAL", False), Role("oc_adj", "OC_ADJ from a pin", False),
          Role("nfault", "nFAULT", False), Role("noctw", "nOCTW", False),
          Role("so1", "SO1", False, "analog"), Role("so2", "SO2", False, "analog")),
         (Option("supply", 24.0, "PVDD (V)"), Option("vref", 3.3, "REF (V)"), Option("shunt", 0.002, "shunt (ohm)"),
          Option("oc_adj", 3.3, "OC_ADJ (V, >= 3.3 = protection off)"), Option("pole_pairs", 7),
          Option("resistance", 0.1, "phase resistance (ohm)"), Option("inductance", 0.0001, "phase inductance (H)"),
          Option("rpm", 3000.0, "scale of the speed gauge")), (60.0, 45.0), _drv8302, True),
    Kind("pwm_fan", "4-wire PWM fan (Intel spec)", "Actuators", (Role("pwm", "PWM (25 kHz)", False), Role("tach", "tach (pull-up)")),
         (Option("rpm", 2000.0, "maximum speed (rpm)"), Option("min_rpm", 400.0, "minimum speed (rpm, <= 30 %)"),
          Option("min_duty", 20.0, "minimum duty (%)"), Option("type", "B", "below the minimum duty", ("A", "B", "C")),
          Option("spin_up", 1.0, "time constant (s)")), (40.0, 40.0), _pwm_fan, True),
    Kind("tlc5947", "24-channel PWM LED driver, TLC5947", "Indicators",
         (Role("din", "DIN"), Role("clk", "CLK"), Role("lat", "LAT"), Role("oe", "/OE (BLANK)", False)),
         (Option("devices", 1, "boards in the chain"),), (36.0, 28.0), _tlc5947),
    Kind("tlc5940", "16-channel PWM LED driver, TLC5940", "Indicators",
         (Role("bus", "SPI bus (MOSI = SIN, SCK = SCLK)", False, "spi"), Role("sin", "SIN", False), Role("sclk", "SCLK", False),
          Role("xlat", "XLAT"), Role("blank", "BLANK"), Role("gsclk", "GSCLK"), Role("vprg", "VPRG", False), Role("dcprg", "DCPRG", False),
          Role("sout", "SOUT", False), Role("xerr", "XERR", False)),
         (Option("devices", 1, "chips in the chain"),), (36.0, 9.0), _tlc5940),
    Kind("relay", "Relay or solid-state switch", "Actuators", (Role("pin", "control"),), (Option("active_low", False, "closes when the pin is low"),),
         (15.5, 19.0), _relay),
    Kind("speaker", "Speaker or buzzer", "Sound", (Role("pin", "PWM pin (or dac.OutputVoltage)"),), (Option("high_pass", 120.0, "lowest tone (Hz)"),),
         (12.0, 12.0), _speaker),
    Kind("microphone", "Microphone", "Sound", ANALOG, (Option("bias", 1.65, "volts in silence"), Option("swing", 1.65, "volts at full scale")),
         (6.0, 6.0), _microphone),
    Kind("i2s_amp", "I2S amplifier, MAX98357A", "Sound", (),
         (Option("i2s", "i2s", "I2S controller"), Option("gain", 9, "dB", (3, 6, 9, 12, 15)),
          Option("sd_mode", 0.45, "SD_MODE volts (<0.16 off, (L+R)/2, >0.77 right, >1.4 left)"),
          Option("high_pass", 120.0, "lowest tone (Hz)")), (17.8, 19.3), _i2s_amp),
    Kind("i2s_mic", "I2S microphone, INMP441", "Sound", (),
         (Option("i2s", "i2s", "I2S controller"), Option("sample_width", 32, "bits per slot", (16, 32)),
          Option("sample_rate", 15625, "Hz (as the firmware sets it)"), Option("right", False, "L/R high (right word)"),
          Option("tone", 1000.0, "Hz"), Option("level", 94.0, "dB SPL")), (14.0, 14.0), _i2s_mic),
    Kind("audio_amp", "Audio amplifier LM386 + speaker", "Sound", (Role("pin", "input (tone pin)"),),
         (Option("supply", 9.0, "VS (V)"), Option("gain_resistor", -1.0, "R in series with C across pins 1-8 (ohm; -1 open = 20, 0 = 200)"),
          Option("volume", 0.05, "volume pot (0..1)"), Option("source_high", 5.0, "high level of the MCU pin (V)"),
          Option("high_pass", 120.0, "lowest tone (Hz)")), (25.0, 20.0), _lm386),
    Kind("i2s_dac", "I2S stereo DAC, PCM5102A", "Sound", (Role("xsmt", "XSMT (soft mute)", False),),
         (Option("i2s", "i2s", "I2S controller"), Option("sck_wired", False, "SCK from the controller's MCK (else PLL from BCK)"),
          Option("left_justified", False, "FMT high"), Option("low_latency", False, "FLT high"), Option("deemphasis", False, "DEMP high"),
          Option("high_pass", 20.0, "lowest tone (Hz)")), (32.0, 20.0), _i2s_dac),
    Kind("analog_sensor", "Analog sensor", "Sensors", ANALOG, (Option("value", 1.0, "volts at the start"), Option("minimum", 0.0, "lowest voltage"),
         Option("maximum", 3.3, "highest voltage")), (6.0, 5.0), _analog_sensor),
    Kind("dht", "Temperature and humidity, DHT", "Sensors", PIN, (Option("model", "DHT22", "", ("DHT22", "DHT11")),), (15.5, 20.0), _dht, True),
    Kind("sonar", "Distance, HC-SR04 / JSN-SR04T / US-100", "Sensors",
         (Role("trigger", "TRIG (JSN-SR04T serial modes: leave empty)", False), Role("echo", "ECHO", False),
          Role("bus", "UART (JSN-SR04T serial modes)", False, "uart"), Role("rx", "MCU RX pin (serial modes)", False),
          Role("tx", "MCU TX pin (serial modes)", False)),
         (Option("model", "HC-SR04", "module", ("HC-SR04", "JSN-SR04T", "US-100")),
          Option("mode", "trigger", "JSN-SR04T MODE pad (US-100: serial = jumper on)",
                 ("trigger", "serial-auto", "serial-trigger", "pwm-auto", "low-power", "switch", "serial"))),
         (45.0, 20.0), _sonar, True),
    Kind("ir_ranger", "IR distance, Sharp GP2Y0A21YK0F / GP2Y0A02YK0F", "Sensors", ANALOG,
         (Option("model", "GP2Y0A21YK0F", "sensor", ("GP2Y0A21YK0F", "GP2Y0A02YK0F")), Option("distance", 30.0, "cm at the start"), Option("noise", 0.0, "V rms")), (44.5, 13.5), _ir_ranger, True),
    Kind("soil_probe", "Soil moisture probe, FC-28 / YL-69", "Sensors", (*ANALOG, Role("do", "DO (comparator)", False)),
         (Option("moisture", 30.0, "% at the start"), Option("vcc", 5.0, "supply (V)"), Option("threshold", 2.5, "trimmer (V)")),
         (20.0, 60.0), _soil_probe, True),
    Kind("camera", "Camera (DVP: OV2640, OV5640, OV7670) on the DCMI", "Sensors", (Role("bus", "SCCB (I2C) bus", what="i2c"),),
         (Option("model", "OV2640", "sensor", tuple(CAMERAS)),), (32.0, 32.0), _camera, True),
    Kind("hall_switch", "Hall switch, A3144", "Sensors", PIN, (Option("operate", 155.0, "operate point (G)"),
         Option("release", 100.0, "release point (G)")), (4.0, 3.0), _hall, True),
    Kind("uart_sensor", "Serial sensor module (PMS5003/7003, MH-Z19B, SDS011, TF-Luna, TFmini-S, AS608, LD2410/2420/2450, RDM6300, "
         "PZEM-004T, BL0942, CSE7766)", "Sensors",
         (*SERIAL_ROLES, Role("set", "PMS5003 / PMS7003 SET", False), Role("pwm", "MH-Z19B PWM", False),
          Role("out", "LD2410 OUT / LD2420 OT2 pin (LD2410 and LD2450 at 256000 baud need a hardware UART)", False)),
         (Option("model", "PMS5003", "module", tuple(UART_SENSORS)),), (40.0, 30.0), _uart_sensor, True),
    Kind("gnss", "GNSS receiver (GPS, BeiDou, ...)", "Sensors", (*SERIAL_ROLES, Role("pps", "time pulse of a NEO-6M (NEO-6M-0-001): MCU pin", False)),
         (Option("model", "NEO-M9N", "receiver", tuple(GNSS_MODELS)), Option("baud", 0, "baud rate (0: the module's default)")),
         (25.0, 35.0), _gnss, True),
    Kind("modem", "Mobile network modem, BG96 (LTE-M, NB-IoT, GPS) / SIM900 (GSM)", "Other",
         (*SERIAL_ROLES, Role("pwrkey", "PWRKEY of the module: MCU pin (empty: always on)", False),
          Role("status", "STATUS of the module: MCU pin (BG96: low while on)", False)),
         (Option("model", "BG96", "modem", tuple(MODEM_MODELS)), Option("key", "low", "level that presses PWRKEY (high: through a transistor)", ("low", "high"))), (30.0, 30.0), _modem, True),
    Kind("sensor", "Sensor or other chip on I2C or SPI", "Sensors", (Role("bus", "I2C or SPI bus", what="bus"), Role("cs", "chip select (SPI)", False)),
         (Option("chip", "", "chip", tuple(sensors.table())), Option("address", "", "I2C address")), (3.0, 3.0), _sensor_chip),
    Kind("flash", "Serial flash memory", "Other", (Role("bus", "SPI bus", what="spi"), Role("cs", "chip select")), (Option("chip", "MT25QL256ABA", "chip", FLASHES),
         Option("image", "", "file it holds at the start")), (8.0, 6.0), _flash),
    Kind("io_expander", "I/O expander, MCP23017/S17 / PCF8574/75 / PCA9555 / TCA9554 / AW9523 / SX1509", "Other",
         (Role("bus", "I2C bus (SPI for the MCP23S17 / S08)", what="bus"), Role("cs", "chip select (MCP23S17 / S08)", False),
          Role("int", "INT / INTA", False), Role("intb", "INTB (MCP23x17)", False)),
         (Option("chip", "MCP23017", "chip", tuple(EXPANDERS)), Option("address", "", "I2C address"),
          Option("hardware_address", 0, "A2..A0 of an MCP23S17 (HAEN)")), (12.0, 8.0), _io_expander),
    Kind("io_expander_ch422g", "I/O expander CH422G (8 IO + 4 OC)", "Other", I2C_ROLES, (), (10.0, 6.0), _ch422g),
    Kind("shift_register_164", "Shift register 74HC164 (serial in, parallel out)", "Other",
         (Role("a", "A"), Role("b", "B", False), Role("clk", "CLK"), Role("clr", "CLR", False)),
         (Option("chips", 1, "cascaded chips"),), (19.0, 6.4), _shift164),
    Kind("quad_dac", "Quad DAC, MCP4728", "Other",
         (*I2C_ROLES, Role("ldac", "LDAC", False), Role("rdy", "RDY/BSY", False),
          *(Role(r, f"V{r[1].upper()} to an analog input", False, "analog") for r in ("va", "vb", "vc", "vd"))),
         (Option("address", "0x60", "I2C address"), Option("vdd", 5.0, "VDD = reference (V)")), (25.5, 17.8), _quad_dac),
    Kind("dac", "DAC, MCP4725", "Other", (*I2C_ROLES, Role("out", "V_OUT to an analog input", False, "analog")),
         (Option("address", "0x62", "I2C address"), Option("vdd", 5.0, "VDD = reference (V)")), (8.0, 6.0), _dac),
    # popular parts batch 3
    Kind("spi_bldc_driver", "3-phase driver with SPI + motor (DRV8301, DRV8323, DRV8316)", "Actuators",
         (*SPI_ROLES, *(Role(r, r.upper(), False) for r in ("inh_a", "inl_a", "inh_b", "inl_b", "inh_c", "inl_c")),
          Role("en_gate", "EN_GATE (DRV8301)", False), Role("enable", "ENABLE (DRV8323)", False),
          Role("nsleep", "nSLEEP (DRV8316)", False), Role("dc_cal", "DC_CAL (DRV8301)", False),
          Role("drvoff", "DRVOFF (DRV8316)", False), Role("nfault", "nFAULT", False), Role("noctw", "nOCTW (DRV8301)", False),
          *(Role(r, r.upper(), False, "analog") for r in ("so1", "so2", "soa", "sob", "soc"))),
         (Option("chip", "DRV8323", "chip", ("DRV8301", "DRV8323", "DRV8316")), Option("supply", 12.0, "PVDD / VM (V)"),
          Option("vref", 3.3, "VREF (V)"), Option("shunt", 0.01, "low-side shunts (ohm; not DRV8316)"),
          Option("rds_on", 0.05, "FET on-resistance (ohm, VDS over-current; not DRV8316)"), Option("pole_pairs", 7),
          Option("resistance", 2.0, "phase resistance (ohm)"), Option("inductance", 0.0001, "phase inductance (H)"),
          Option("rpm", 3000.0, "scale of the speed gauge")), (50.0, 40.0), _three_phase_spi, True),
    Kind("tmc6300", "Low-voltage 3-phase driver + motor, TMC6300", "Actuators",
         (*(Role(r, r.upper(), False) for r in ("uh", "ul", "vh", "vl", "wh", "wl")), Role("vio", "VIO/NSTDBY", False),
          Role("diag", "DIAG", False)),
         (Option("supply", 8.0, "VS (V, 2-11)"), Option("pole_pairs", 7), Option("resistance", 5.0, "phase resistance (ohm)"),
          Option("inductance", 0.002, "phase inductance (H)"), Option("rpm", 1000.0, "scale of the speed gauge")),
         (20.0, 25.0), _tmc6300, True),
    Kind("brushed_driver", "Brushed DC driver + motor (MD10C, DRV8838, MAX14870)", "Actuators",
         (Role("dir", "DIR (MD10C, MAX14870)", False), Role("pwm", "PWM (MD10C, MAX14870)", False), Role("ph", "PH (DRV8838)", False),
          Role("en", "EN (DRV8838)", False), Role("nsleep", "SLEEP (DRV8838)", False), Role("nen", "EN, low = on (MAX14870)", False),
          Role("nfault", "FAULT (MAX14870)", False)),
         (Option("chip", "DRV8838", "chip", ("MD10C", "DRV8838", "MAX14870")), Option("supply", 6.0, "motor supply (V)"),
          Option("rpm", 200.0, "speed without load (rpm)"), Option("resistance", 5.0, "winding resistance (ohm)"),
          Option("sense_resistor", 0.0, "MAX14870 SNS resistor (ohm, 0 = no current limit)")), (20.0, 15.0), _brushed_driver, True),
    Kind("l6470", "Stepper driver with motion engine (SPI), L6470 dSPIN", "Actuators",
         (*SPI_ROLES, Role("stby", "STBY/RST", False), Role("sw", "SW (switch)", False), Role("stck", "STCK", False),
          Role("busy", "BUSY", False), Role("flag", "FLAG", False)),
         (Option("devices", 1, "drivers in the daisy chain"), Option("supply", 12.0, "VS (V)"), Option("steps", 200, "steps per turn")),
         (40.0, 30.0), _l6470, True),
    Kind("servo_controller", "Serial servo / motor controller (Pololu Maestro, RoboClaw, ODrive)", "Actuators",
         SERIAL_ROLES,
         (Option("model", "Pololu Maestro", "controller", tuple(SERVO_CONTROLLERS)), Option("channels", 6, "Maestro channels", (6, 12, 18, 24)),
          Option("servos", 2, "Maestro: servos on channels 0..")), (28.0, 22.0), _servo_controller, True),
    Kind("class_d_amp", "Class-D amplifier TPA3116D2 + speakers", "Sound",
         (Role("left", "left input (tone pin)", False), Role("right", "right input (tone pin)", False), Role("sdz", "SDZ", False),
          Role("mute", "MUTE", False), Role("faultz", "FAULTZ", False)),
         (Option("supply", 12.0, "PVCC (V)"), Option("gain_db", 20, "GAIN/SLV divider (dB)", (20, 26, 32, 36)),
          Option("pbtl", False, "mono PBTL"), Option("volume", 0.05, "volume pot (0..1)"),
          Option("source_high", 5.0, "high level of the MCU pin (V)"), Option("plimit", 0.0, "PLIMIT (V, 0 = no limit)"),
          Option("high_pass", 120.0, "lowest tone (Hz)")), (50.0, 40.0), _tpa3116),
    Kind("oled_ssd1322", "Grey OLED 256 × 64, SSD1322", "Displays", (*TFT_ROLES, RESET_ROLE), (Option("width", 256), Option("height", 64)),
         (69.0, 17.3), _grey_oled("Parts.SSD1322", ("spi",))),
    Kind("oled_ssd1325", "Grey OLED 128 × 64, SSD1325", "Displays", (*OLED_ROLES, RESET_ROLE), (ADDRESS, Option("width", 128), Option("height", 64)),
         (55.0, 27.5), _grey_oled("Parts.SSD1325")),
    Kind("oled_ssd1362", "Grey OLED 256 × 64, SSD1362", "Displays", (*OLED_ROLES, RESET_ROLE), (ADDRESS, Option("width", 256), Option("height", 64)),
         (69.0, 17.3), _grey_oled("Parts.SSD1362")),
    Kind("oled_sh1122", "Grey OLED 256 × 64, SH1122", "Displays", (*OLED_ROLES, RESET_ROLE), (ADDRESS, Option("width", 256), Option("height", 64)),
         (69.0, 17.3), _grey_oled("Parts.SH1122")),
    Kind("lcd_uc1609", "Graphic LCD 192 × 64, UC1609", "Displays", (*TFT_ROLES, RESET_ROLE), (), (60.0, 22.0), _tft_rs("Parts.UC1609")),
    Kind("lcd_st75256", "Graphic LCD 256 × 128 / 160, ST75256", "Displays", (*TFT_ROLES, RESET_ROLE), (Option("height", 128, "lines", (128, 160)),),
         (72.0, 40.0), _st75256),
    Kind("lcd_st7305", "Reflective LCD 168 × 384, ST7305", "Displays", (*TFT_ROLES, RESET_ROLE), (), (26.0, 59.0), _tft_rs("Parts.ST7305")),
    Kind("lcd_st7302", "Reflective LCD, ST7302", "Displays", (*TFT_ROLES, RESET_ROLE), (), (37.0, 49.0), _tft_rs("Parts.ST7302")),
    Kind("lcd_ks0108", "Graphic LCD 128 × 64, KS0108 (parallel)", "Displays",
         tuple(Role(r, r.upper(), r not in ("rw", "rst")) for r in ("di", "e", "rw", "cs1", "cs2", "rst", *(f"d{k}" for k in range(8)))),
         (Option("cs_active_high", True, "CS1 / CS2 select a half when high (U8g2 modules)"),), (72.0, 40.0), _ks0108),
    Kind("lcd_sharp_memory", "Sharp memory LCD (LS013B7DH03 / LS027B7DH01)", "Displays",
         (Role("bus", "SPI bus", what="spi"), Role("cs", "SCS (high active)"), Role("disp", "DISP", False), Role("extcomin", "EXTCOMIN", False)),
         (Option("width", 128, "", (128, 400)), Option("height", 128, "", (128, 240))), (23.0, 23.0), _sharp_memory),
    Kind("epaper_ssd1677", "E-paper 800 × 480, SSD1677", "Displays", (*TFT_ROLES, RESET_ROLE, Role("busy", "BUSY", False)),
         (Option("width", 800), Option("height", 480)), (86.0, 52.0), _ssd1677),
    Kind("epaper_it8951", "E-paper HAT, IT8951", "Displays", (*SPI_ROLES, RESET_ROLE, Role("hrdy", "HRDY", False)),
         (Option("width", 1872), Option("height", 1404)), (209.0, 157.0), _it8951),
    Kind("dotstar_sk9822", "SK9822 LED strip", "Indicators",
         (Role("bus", "SPI bus (MOSI = DI, SCK = CI)", False, "spi"), Role("data", "DI", False), Role("clock", "CI", False)),
         (Option("count", 8, "LEDs"), Option("columns", 0, "LEDs per row (0 = one row)")), (100.0, 12.0), _sk9822),
    Kind("tm1640", "16-digit LED display / 8 × 16 matrix, TM1640", "Displays", (Role("sclk", "SCLK"), Role("din", "DIN")),
         (Option("digits", 16, "digits"), Option("matrix", False, "8 × 16 LED matrix module"), COLOR), (96.0, 22.0), _tm1640),
    Kind("tm1650", "4-digit LED display with keys, TM1650", "Displays", (Role("scl", "SCL"), Role("sda", "SDA")), (COLOR,), (50.0, 19.0), _tm1650),
    Kind("lcd_tm1621", "Segment LCD, TM1621", "Displays",
         (Role("cs", "CS"), Role("wr", "WR"), Role("data", "DATA"), Role("rd", "RD", False)),
         (Option("variant", "TM1621", "chip", ("TM1621", "TM1621E")), Option("six_digit", True, "the common 6-digit module")),
         (60.0, 32.0), _tm1621),
    Kind("hub75", "RGB LED matrix panel (HUB75)", "Displays", HUB75_ROLES,
         (Option("width", 32, "columns", (32, 64, 128)), Option("height", 16, "rows", (16, 32, 64)),
          Option("driver", "ICN2037", "column driver", ("ICN2037", "FM6126A"))), (192.0, 96.0), _hub75),
    Kind("qspi_sh8601", "AMOLED (QSPI), SH8601", "Displays", QSPI_ROLES, QSPI_OPTIONS, (36.0, 44.0), _qspi_panel("SH8601")),
    Kind("qspi_co5300", "AMOLED (QSPI), CO5300", "Displays", QSPI_ROLES, QSPI_OPTIONS, (36.0, 36.0), _qspi_panel("CO5300")),
    Kind("qspi_rm690b0", "AMOLED 2.41 in (QSPI), RM690B0", "Displays", QSPI_ROLES, QSPI_OPTIONS, (40.0, 56.0), _qspi_panel("RM690B0")),
    Kind("qspi_st77916", "Round LCD 360 × 360 (QSPI), ST77916", "Displays", QSPI_ROLES, QSPI_OPTIONS, (40.0, 40.0), _qspi_panel("ST77916")),
    Kind("qspi_nv3041a", "LCD 4.3 in 480 × 272 (QSPI), NV3041A", "Displays", QSPI_ROLES, QSPI_OPTIONS, (105.0, 67.0), _qspi_panel("NV3041A")),
    Kind("qspi_axs15231b", "LCD 3.5 in 320 × 480 + touch (QSPI), AXS15231B", "Displays",
         (*QSPI_ROLES, Role("i2c", "I2C bus of the touch side", False, "i2c"), Role("int", "touch INT", False)),
         QSPI_OPTIONS, (55.0, 85.0), _axs15231b),
    Kind("qspi_spd2010", "Round LCD 412 × 412 (QSPI), SPD2010", "Displays", QSPI_ROLES, QSPI_OPTIONS, (40.0, 40.0), _qspi_panel("SPD2010")),
    Kind("touch_ft6206", "Capacitive touch, FT6206 / FT6236 / FT6336U", "Touch", TOUCH_ROLES,
         (Option("address", "0x38", "I2C address"), Option("variant", "FT6206", "chip", ("FT6206", "FT6236", "FT6336U")), *TOUCH_OPTIONS),
         (6.0, 4.0), _touch("Parts.FT6206", variant="FT6206"), text="Adafruit_FT6206, LVGL and most 2.4-3.5 in capacitive panels"),
    Kind("touch_cst816s", "Capacitive touch, CST816S", "Touch", TOUCH_ROLES, (Option("address", "0x15", "I2C address"), *TOUCH_OPTIONS),
         (5.0, 4.0), _touch("Parts.CST816S"), text="round 1.28 in panels and small watch displays"),
    Kind("touch_cst816d", "Capacitive touch, CST816D", "Touch", TOUCH_ROLES, (Option("address", "0x15", "I2C address"), *TOUCH_OPTIONS),
         (5.0, 4.0), _touch("Parts.CST816D")),
    Kind("touch_gt911", "Capacitive touch, GT911", "Touch", TOUCH_ROLES,
         (Option("address", "0x5D", "I2C address", ("0x5D", "0x14")), *TOUCH_OPTIONS), (6.0, 4.0), _touch("Parts.GT911", "IRQ", "construct"),
         text="4.3-7 in panels; the width and height are what the chip reports"),
    Kind("touch_gt9271", "Capacitive touch, GT9271 (10 points)", "Touch", TOUCH_ROLES,
         (Option("address", "0x5D", "I2C address", ("0x5D", "0x14")), *TOUCH_OPTIONS), (6.0, 4.0), _touch("Parts.GT9271", "IRQ", "construct")),
    Kind("touch_tsc2007", "Resistive touch, TSC2007", "Touch", TOUCH_ROLES, (Option("address", "0x48", "I2C address", ("0x48", "0x49", "0x4A", "0x4B")), *TOUCH_OPTIONS),
         (5.0, 4.0), _touch("Parts.TSC2007", span="percent")),
    Kind("touch_ns2009", "Resistive touch, NS2009", "Touch", TOUCH_ROLES, (Option("address", "0x48", "I2C address", ("0x48", "0x49")), *TOUCH_OPTIONS),
         (5.0, 4.0), _touch("Parts.NS2009", span="percent")),
    Kind("touch_stmpe610", "Resistive touch, STMPE610 (I2C)", "Touch", TOUCH_ROLES, (Option("address", "0x41", "I2C address", ("0x41", "0x44")), *TOUCH_OPTIONS),
         (5.0, 4.0), _touch("Parts.STMPE610", span="raw")),
    Kind("gas_sensor", "Gas sensor module, MQ-2 ... MQ-135", "Sensors", (*ANALOG, Role("do", "DO (comparator)", False)),
         (Option("type", "mq2", "sensor", ("mq2", "mq3", "mq4", "mq5", "mq7", "mq8", "mq9", "mq135")), Option("ppm", 0.0, "main gas at the start"),
          Option("rl", 1000.0, "board load resistor (ohm)"), Option("r0", 10000.0, "R0 (ohm)"), Option("threshold", 1.0, "trimmer (V)"),
          Option("warmup", 20.0, "warm-up (s)")), (32.0, 20.0), _gas_sensor, True),
    Kind("dust_sensor", "Dust sensor, Sharp GP2Y1010AU0F", "Sensors", (*ANALOG, Role("led", "LED drive")),
         (Option("density", 0.05, "mg/m3 at the start"), Option("led_active_low", True, "low lights the LED (bare sensor)")),
         (46.0, 30.0), _dust_sensor, True),
    Kind("analog_module", "Analog module (TEMT6000, NTC 10k, SCT-013)", "Sensors", ANALOG,
         (Option("model", "TEMT6000", "module", tuple(SIMPLE_ANALOG)),), (20.0, 10.0), _analog_module, True),
    Kind("power_meter_pulse", "Energy meter chip, HLW8012 (pulse outputs)", "Sensors",
         (Role("cf", "CF (power)"), Role("cf1", "CF1 (current / voltage)"), Role("sel", "SEL")), (), (10.0, 6.0), _power_meter_pulse, True),
    Kind("picture", "Chip, connector or other body (only drawn)", "Other", (), (Option("look", "chip", "look", ("chip", "connector", "metal", "crystal")),),
         (8.0, 8.0), _picture),
)}
