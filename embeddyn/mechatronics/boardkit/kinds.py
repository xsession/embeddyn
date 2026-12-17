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
    group: str                     # Indicators, Controls, Displays, Actuators, Sensors, Sound, Other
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
            raise PartError(f"{self.id}: which {kind.upper()} bus is it on?")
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


def _on_bus(b: Wiring, p: PartView, model: str, buses: tuple[str, ...], dc: bool = True, **arguments: Any) -> None:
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


SERVO_MODELS = {"XL430-W250": ("Parts.DynamixelXL430", 1), "STS3215": ("Parts.FeetechSTS3215", 0)}   # class, default baud index


def _smart_servo(b: Wiring, p: PartView) -> None:
    """Smart servos (DYNAMIXEL Protocol 2.0, Feetech SCS/STS) on one half-duplex UART bus, IDs first_id.."""
    model, baud = SERVO_MODELS[str(p.opt("model"))]
    bus, direction = f"{p.id}_bus", p.maybe("dir")
    b.model(bus, "Parts.HalfDuplexServoBus", uart=f"&{p.bus('uart')}", directionPin=direction is not None)
    if direction:
        b.wire(direction, f"{bus}@0")
    for k in range(p.opt("count")):
        name = f"{p.id}{k + 1}"
        b.model(name, model, bus=f"&{bus}", id=p.opt("first_id") + k, baudIndex=baud)
        b.taps.append(Tap(name, f"sysbus.{name}.PresentPosition", "step", f"{p.label} {k + 1}"))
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
    """HC-SR04, or the JSN-SR04T in trigger/echo mode or (MODE pad) in one of its serial modes on a UART or two pins."""
    jsn = str(p.opt("model")) == "JSN-SR04T"
    mode = str(p.opt("mode")) if jsn else "trigger"
    if mode.startswith("serial"):
        b.model(p.id, "Parts.JSNSR04T", uart=_serial(b, p, 9600), mode=mode)
    else:
        trigger, echo = p.pin("trigger"), p.pin("echo")
        b.model(p.id, "Parts.JSNSR04T" if jsn else "Parts.HCSR04", mode=mode if jsn else None)
        b.wire(trigger, f"{p.id}@0")
        b.models.append(f"{p.id}:\n    Echo -> {echo[0]}@{echo[1]}")
    start, top = (100.0, 600.0) if jsn else (20.0, 400.0)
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
}


def _uart_sensor(b: Wiring, p: PartView) -> None:
    """A serial sensor module on a UART of the chip or on two pins (software serial)."""
    model, baud, inputs = UART_SENSORS[str(p.opt("model"))]
    b.model(p.id, model, uart=_serial(b, p, baud))
    if p.has("set") and model == "Parts.PMS5003":
        b.wire(p.chip.open_drain(p.pin("set")), f"{p.id}@0")      # SET low: sleep
    if p.has("pwm") and model == "Parts.MHZ19B":
        gpio, pin = p.pin("pwm")
        b.models.append(f"{p.id}:\n    Pwm -> {gpio}@{pin}")
    if p.has("out") and model == "Parts.LD2410":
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
    b.shapes.append(p.place(type="sensor", signal=f"{p.id}_lat", label=p.label, unit="deg"))


def _hall(b: Wiring, p: PartView) -> None:
    """A Hall switch (A3144): open collector, low while the field is past the operate point."""
    gpio, pin = p.pin("pin")
    b.model(p.id, "Parts.HallSwitch", operatePoint=p.opt("operate"), releasePoint=p.opt("release"))
    b.models.append(f"{p.id}:\n    Output -> {gpio}@{pin}")
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.FluxDensity", "G", 0.0, -500.0, 500.0, p.label))
    b.shapes.append(p.place(type="knob", signal=p.id, label=p.label, minimum=-500.0, maximum=500.0, unit="G"))


def _ir_ranger(b: Wiring, p: PartView) -> None:
    """Sharp GP2Y0A21YK0F: Vo from the distance (data sheet Fig. 2), a new value every 38.3 ms."""
    converter, channel = p.analog("pin")
    b.model(p.id, "Parts.GP2Y0A21YK0F", adc=f"&{converter}", channel=channel, distance=p.opt("distance"), noise=p.opt("noise"))
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.Distance", "cm", p.opt("distance"), 5.0, 80.0, p.label))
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

EXPANDERS = {"MCP23017": ("Parts.MCP23017", 16, "0x20"), "MCP23008": ("Parts.MCP23017", 8, "0x20"),
             "PCF8574": ("Parts.PCF8574", 8, "0x20"), "PCF8574A": ("Parts.PCF8574", 8, "0x38")}   # class, pins, address


def _io_expander(b: Wiring, p: PartView) -> None:
    chip = str(p.opt("chip"))
    model, pins, address = EXPANDERS[chip]
    if not p.has("address"):
        p.raw = {**p.raw, "address": address}
    _on_bus(b, p, model, ("i2c",), dc=False, chip=chip)
    # INT/INTA (and INTB) to MCU input pins: the model's GPIO outputs after the port pins
    lines = [f"    {pins + k} -> {gpio}@{pin}" for k, role in enumerate(("int", "intb")) if p.has(role) for gpio, pin in [p.pin(role)]]
    if lines:
        b.models.append(f"{p.id}:\n" + "\n".join(lines))
    b.taps.append(Tap(p.id, f"sysbus.{p.bus('i2c')}.{p.id}.Levels", "", p.label))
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
    Kind("smart_servo", "Smart servos on a serial bus (DYNAMIXEL, Feetech)", "Actuators",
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
    Kind("sonar", "Distance, HC-SR04 / JSN-SR04T", "Sensors",
         (Role("trigger", "TRIG (JSN-SR04T serial modes: leave empty)", False), Role("echo", "ECHO", False),
          Role("bus", "UART (JSN-SR04T serial modes)", False, "uart"), Role("rx", "MCU RX pin (serial modes)", False),
          Role("tx", "MCU TX pin (serial modes)", False)),
         (Option("model", "HC-SR04", "module", ("HC-SR04", "JSN-SR04T")),
          Option("mode", "trigger", "JSN-SR04T MODE pad", ("trigger", "serial-auto", "serial-trigger", "pwm-auto", "low-power", "switch"))),
         (45.0, 20.0), _sonar, True),
    Kind("ir_ranger", "IR distance, Sharp GP2Y0A21YK0F", "Sensors", ANALOG,
         (Option("distance", 30.0, "cm at the start"), Option("noise", 0.0, "V rms")), (44.5, 13.5), _ir_ranger, True),
    Kind("soil_probe", "Soil moisture probe, FC-28 / YL-69", "Sensors", (*ANALOG, Role("do", "DO (comparator)", False)),
         (Option("moisture", 30.0, "% at the start"), Option("vcc", 5.0, "supply (V)"), Option("threshold", 2.5, "trimmer (V)")),
         (20.0, 60.0), _soil_probe, True),
    Kind("camera", "Camera (DVP: OV2640, OV5640, OV7670) on the DCMI", "Sensors", (Role("bus", "SCCB (I2C) bus", what="i2c"),),
         (Option("model", "OV2640", "sensor", tuple(CAMERAS)),), (32.0, 32.0), _camera, True),
    Kind("hall_switch", "Hall switch, A3144", "Sensors", PIN, (Option("operate", 155.0, "operate point (G)"),
         Option("release", 100.0, "release point (G)")), (4.0, 3.0), _hall, True),
    Kind("uart_sensor", "Serial sensor module (PMS5003, MH-Z19B, SDS011, TF-Luna, TFmini-S, AS608, LD2410)", "Sensors",
         (*SERIAL_ROLES, Role("set", "PMS5003 SET", False), Role("pwm", "MH-Z19B PWM", False),
          Role("out", "LD2410 OUT pin (LD2410 at 256000 baud needs a hardware UART)", False)),
         (Option("model", "PMS5003", "module", tuple(UART_SENSORS)),), (40.0, 30.0), _uart_sensor, True),
    Kind("gnss", "GNSS receiver (GPS, BeiDou, ...)", "Sensors", SERIAL_ROLES,
         (Option("model", "NEO-M9N", "receiver", tuple(GNSS_MODELS)), Option("baud", 0, "baud rate (0: the module's default)")),
         (25.0, 35.0), _gnss, True),
    Kind("sensor", "Sensor or other chip on I2C or SPI", "Sensors", (Role("bus", "I2C or SPI bus", what="bus"), Role("cs", "chip select (SPI)", False)),
         (Option("chip", "", "chip", tuple(sensors.table())), Option("address", "", "I2C address")), (3.0, 3.0), _sensor_chip),
    Kind("flash", "Serial flash memory", "Other", (Role("bus", "SPI bus", what="spi"), Role("cs", "chip select")), (Option("chip", "MT25QL256ABA", "chip", FLASHES),
         Option("image", "", "file it holds at the start")), (8.0, 6.0), _flash),
    Kind("io_expander", "I/O expander, MCP23017 / MCP23008 / PCF8574", "Other",
         (*I2C_ROLES, Role("int", "INT / INTA", False), Role("intb", "INTB (MCP23017)", False)),
         (Option("chip", "MCP23017", "chip", tuple(EXPANDERS)), Option("address", "", "I2C address")), (12.0, 8.0), _io_expander),
    Kind("dac", "DAC, MCP4725", "Other", (*I2C_ROLES, Role("out", "V_OUT to an analog input", False, "analog")),
         (Option("address", "0x62", "I2C address"), Option("vdd", 5.0, "VDD = reference (V)")), (8.0, 6.0), _dac),
    Kind("picture", "Chip, connector or other body (only drawn)", "Other", (), (Option("look", "chip", "look", ("chip", "connector", "metal", "crystal")),),
         (8.0, 8.0), _picture),
)}
