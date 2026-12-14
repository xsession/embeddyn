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
    what: str = "pin"              # pin | analog | spi | i2c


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
    trigger, echo = p.pin("trigger"), p.pin("echo")
    b.model(p.id, "Parts.HCSR04")
    b.wire(trigger, f"{p.id}@0")
    b.models.append(f"{p.id}:\n    Echo -> {echo[0]}@{echo[1]}")
    b.knobs.append(Knob(p.id, f"set sysbus.{p.id}.Distance*0.01", "cm", 20.0, 2.0, 400.0, p.label))
    b.shapes.append(p.place(type="sensor", signal=p.id, label=p.label, unit="cm"))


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
    Kind("oled_ssd1327", "Grey OLED, SSD1327", "Displays", OLED_ROLES, (ADDRESS, Option("width", 128), Option("height", 128), WHITE),
         (27.0, 27.0), _oled("Parts.SSD1327")),
    Kind("oled_ssd1351", "Colour OLED, SSD1351", "Displays", TFT_ROLES, (Option("width", 128), Option("height", 128)), (27.0, 27.0), _ssd1351),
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
    Kind("relay", "Relay or solid-state switch", "Actuators", (Role("pin", "control"),), (Option("active_low", False, "closes when the pin is low"),),
         (15.5, 19.0), _relay),
    Kind("speaker", "Speaker or buzzer", "Sound", (Role("pin", "PWM pin (or dac.OutputVoltage)"),), (Option("high_pass", 120.0, "lowest tone (Hz)"),),
         (12.0, 12.0), _speaker),
    Kind("microphone", "Microphone", "Sound", ANALOG, (Option("bias", 1.65, "volts in silence"), Option("swing", 1.65, "volts at full scale")),
         (6.0, 6.0), _microphone),
    Kind("analog_sensor", "Analog sensor", "Sensors", ANALOG, (Option("value", 1.0, "volts at the start"), Option("minimum", 0.0, "lowest voltage"),
         Option("maximum", 3.3, "highest voltage")), (6.0, 5.0), _analog_sensor),
    Kind("dht", "Temperature and humidity, DHT", "Sensors", PIN, (Option("model", "DHT22", "", ("DHT22", "DHT11")),), (15.5, 20.0), _dht, True),
    Kind("sonar", "Distance, HC-SR04", "Sensors", (Role("trigger"), Role("echo")), (), (45.0, 20.0), _sonar, True),
    Kind("sensor", "Sensor or other chip on I2C or SPI", "Sensors", (Role("bus", "I2C or SPI bus", what="bus"), Role("cs", "chip select (SPI)", False)),
         (Option("chip", "", "chip", tuple(sensors.table())), Option("address", "", "I2C address")), (3.0, 3.0), _sensor_chip),
    Kind("flash", "Serial flash memory", "Other", (Role("bus", "SPI bus", what="spi"), Role("cs", "chip select")), (Option("chip", "MT25QL256ABA", "chip", FLASHES),
         Option("image", "", "file it holds at the start")), (8.0, 6.0), _flash),
    Kind("picture", "Chip, connector or other body (only drawn)", "Other", (), (Option("look", "chip", "look", ("chip", "connector", "metal", "crystal")),),
         (8.0, 8.0), _picture),
)}
