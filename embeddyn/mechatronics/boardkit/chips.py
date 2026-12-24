"""What Renode's platform files say about a microcontroller: its GPIO ports, consoles, buses and converters, and which
Renode pin a name on a schematic ("PA5", "P0.13", "GPIO25") stands for."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .. import libraries


def is_elf(path: str | Path | None) -> bool:
    """Is the program an ELF file? By its content (compilers also call them .out or .axf), else by its name."""
    if not path:
        return False
    try:
        with Path(path).open("rb") as handle:
            return handle.read(4) == b"\x7fELF"
    except OSError:
        return Path(path).suffix.lower() in {".elf", ".out", ".axf"}

_ENTRY = re.compile(r"^([A-Za-z_]\w*)\s*:\s*([\w.]+)\s*@\s*(.+?)\s*(?://.*)?$")
_KINDS = (                                             # (what, pattern on the model's class or namespace)
    ("gpio", re.compile(r"GPIO|PortPair", re.I)), ("uart", re.compile(r"(^|\.|_)(LP)?(UART|USART|SCI|UARTE|USCI|EUSCI|SERCOM)", re.I)),
    ("adc", re.compile(r"ADC", re.I)), ("i2c", re.compile(r"(^|\.|_)(I2C|TWI)", re.I)),
    ("spi", re.compile(r"(?<!d)SPI|SSI|PL022", re.I)), ("can", re.compile(r"CAN", re.I)),
    ("pwm", re.compile(r"PWM", re.I)))
# what a peripheral is called says as much where the model's class does not
_NAMES = (("gpio", re.compile(r"^(gpio(?!r\d|te)|port[a-z]$|port\d+$|pio[a-z]$|io_bank0$)", re.I)), ("uart", re.compile(r"^(lp)?(uart|usart|sercom|sci)", re.I)),
          ("adc", re.compile(r"^s?adc\d*$", re.I)), ("i2c", re.compile(r"^(i2c|twi)", re.I)), ("spi", re.compile(r"^(spi|ssi)\d*", re.I)))
_IGNORED = re.compile(r"^(gpior\d|gpiote|pio\d|sio|io_qspi)$", re.I)     # not pins: AVR scratch registers, RP2040 state machines
_NOT = re.compile(r"Clock|Misc|Results|Router|External|Multiplexer|Flash|Scan|CANCEL", re.I)


@dataclass
class Chip:
    platform: str                        # "cpus/st/stm32f405" or "boards/st/stm32f4_discovery"
    peripherals: dict[str, str] = field(default_factory=dict)       # name -> model

    def names(self, kind: str) -> list[str]:
        return sorted((name for name, model in self.peripherals.items() if _kind(model, name) == kind),
                      key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)])

    def as_dict(self) -> dict[str, object]:
        return {"platform": self.platform, **{kind: self.names(kind) for kind, _ in _KINDS}}

    def pin(self, text: str) -> tuple[str, int]:
        """(GPIO block, pin number) of a pin name; ValueError with what is known when there is none."""
        name = str(text).strip()
        ports = self.names("gpio")
        explicit = re.match(r"^(?:sysbus\.)?([A-Za-z_]\w*?)[ .@:](\d+)$", name)
        explicit = explicit or re.match(r"^(?:sysbus\.)?([A-Za-z_]\w*)[ .@:](\d+)$", name)
        pads = next((n for n, model in self.peripherals.items() if model.endswith("MSPM0_IOMUX")), None)
        port = re.match(r"^gpio([a-c])$", explicit[1]) if explicit and pads else None
        if port:                                           # the pins are on the pad block, 32 for each port
            return pads, 32 * (ord(port[1]) - ord("a")) + int(explicit[2])
        if explicit and explicit[1] in self.peripherals:   # also outputs that are not called GPIO (PWM, an FPGA's LEDs)
            return explicit[1], int(explicit[2])
        bare = re.split(r"[/\s(-]", name)[0]           # "PA13/SWDIO", "PC14-OSC32_IN"
        letter = re.match(r"^(?:P|PT|GPIO|GP|R)?_?([A-Z])_?(\d{1,2})$", bare, re.I)
        if letter and pads:
            return pads, 32 * (ord(letter[1].upper()) - ord("A")) + int(letter[2])
        if letter:
            found = [p for p in ports if re.search(rf"(?:port|gpio|gpio_|pio|pt|^p){letter[1]}$", p, re.I)]
            if found:
                return found[0], int(letter[2])
            if len(ports) == 1 and re.search(r"EFM|EFR|SiLabs", self.peripherals[ports[0]]):      # every port in one block, 16 pins each
                return ports[0], 16 * (ord(letter[1].upper()) - ord("A")) + int(letter[2])
        numbered = re.match(r"^P(?:IO)?(\d)_(\d{1,2})$", bare, re.I) or re.match(r"^P?(\d+)[._](\d{1,2})$", bare, re.I) or (
            re.match(r"^P([\dA-F])(\d\d)$", bare, re.I) if any(re.match(r"port\d", p) for p in ports) else None)
        if numbered:
            pairs = [p for p in ports if self.peripherals[p].endswith("MSP430_PortPair")]      # P1 and P2 in one block
            for pair in pairs:
                first = int(re.search(r"_(\d+)", pair)[1])
                if int(numbered[1], 16) - first in (0, 1):
                    return pair, 8 * (int(numbered[1], 16) - first) + int(numbered[2])
            found = [p for p in ports if re.search(rf"(?<!\d){int(numbered[1], 16)}$", p)]
            if found:
                return found[0], int(numbered[2])
            if len(ports) == 1:                        # one block for every port (LPC): 32 pins each
                return ports[0], 32 * int(numbered[1], 16) + int(numbered[2])
        plain = re.match(r"^(?:GPIO|GP|IO|DIO|P|D)?_?(\d{1,3})$", bare, re.I)
        if plain:
            number = int(plain[1])
            if len(ports) == 1 or "io_bank0" in ports:
                return "io_bank0" if "io_bank0" in ports else ports[0], number
            zero = [p for p in ports if re.search(r"(?<!\d)0$", p)]
            if zero and number < 32 and not re.match(r"^P", bare, re.I):
                return zero[0], number
            if zero and number < 64:
                return re.sub(r"0$", str(number // 32), zero[0]), number % 32
        raise ValueError(f"no pin {name!r} on {self.platform} (GPIO blocks: {', '.join(ports) or 'none'})")

    def open_drain(self, pin: tuple[str, int]) -> tuple[str, int]:
        """The GPIO output that says what a pin with a pull-up carries: ports of the AVR model family have it 8 outputs further on."""
        return (pin[0], pin[1] + 8) if re.search(r"\b(AVR|PIC|MCS51|STM8|MCF5206E)\w*_Port$", self.peripherals.get(pin[0], "")) else pin

    def load_command(self, image: str | Path | None = None) -> str:
        """How the program gets in: the compilers of the small 8-bit processors make Intel HEX files, the others ELF
        (TI's C28x counts in 16-bit words, so its ELF files need a loader of their own)."""
        if any(re.search(r"\bCPU\.C2000$", model) for model in self.peripherals.values()):
            return "cpu LoadTIProgram $bin"
        suffix = Path(image).suffix.lower() if image else ""
        small = any(re.search(r"\bCPU\.(PIC\d+|MCS51|STM8)$", model) for model in self.peripherals.values())
        return "sysbus LoadHEX $bin" if suffix in (".hex", ".ihex", ".ihx") or (small and not is_elf(image)) else "sysbus LoadELF $bin"

    def peripheral(self, kind: str, text: str) -> str:
        """The platform's name for "SPI1", "USART2", "I2C0"..."""
        wanted = re.sub(r"[^a-z0-9]", "", str(text).removeprefix("sysbus.").lower())
        for name in self.peripherals:
            if name.lower() == wanted or name == text:
                return name
        number = re.search(r"(\d*)$", wanted)[1]
        same = [n for n in self.names(kind) if re.search(r"(\d*)$", n)[1] == number]
        if number and same:
            return same[0]
        raise ValueError(f"no {kind} {text!r} on {self.platform} (known: {', '.join(self.names(kind)) or 'none'})")


def _kind(model: str, name: str) -> str | None:
    model = model.split(".")[-1]
    if _NOT.search(model) or _IGNORED.match(name):
        return None
    return next((kind for kind, pattern in _NAMES if pattern.search(name)), None) \
        or next((kind for kind, pattern in _KINDS if pattern.search(model)), None)


def platforms_root() -> Path | None:
    from ..devboards import renode_executable, renode_root
    exe = renode_executable()
    root = renode_root(exe) / "platforms" if exe else None
    return root if root and root.is_dir() else None


def _path(platform: str, root: Path | None = None) -> Path:
    root = root or platforms_root()
    if root is None:
        raise FileNotFoundError("Renode not found (set RENODE_BIN): its platform files describe the chips")
    if platform.startswith("library/"):                    # a chip described in a private library
        own = libraries.platform_files().get(platform.removesuffix(".repl"))
        if own is None:
            raise ValueError(f"no library has the platform {platform!r} (see `library list`)")
        return own
    path = root / f"{platform.removesuffix('.repl').removeprefix('platforms/')}.repl"
    if not path.is_file() or root.resolve() not in path.resolve().parents:
        raise ValueError(f"Renode has no platform {platform!r}")
    return path


# Chips whose file is made from that of a larger relative, and what of it they do not have (their data sheets)
_ABSENT = {"stm32f401": ("can1", "can2"), "stm32f411": ("can1", "can2")}


def entries(path: Path, root: Path, seen: set[Path] | None = None) -> dict[str, tuple[str, str]]:
    """name -> (model, registration) of a platform file and everything it uses."""
    seen = seen if seen is not None else set()
    path = path.resolve()
    if path in seen or not path.is_file():
        return {}
    seen.add(path)
    found: dict[str, tuple[str, str]] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        used = re.match(r'^using\s+"([^"]+)"', line)
        if used:
            target = (path.parent if used[1].startswith(".") else root.parent) / used[1]
            found.update(entries(target, root, seen))
            continue
        m = _ENTRY.match(line)
        if m:
            found[m[1]] = (m[2], m[3])
    for name in _ABSENT.get(path.stem, ()):
        found.pop(name, None)
    return found


def _text(path: Path, root: Path, seen: set[Path]) -> str:
    """A platform file with everything it uses."""
    path = path.resolve()
    if path in seen or not path.is_file():
        return ""
    seen.add(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    used = re.findall(r'^using\s+"([^"]+)"', text, re.M)
    return "\n".join([*(_text((path.parent if name.startswith(".") else root.parent) / name, root, seen) for name in used), text])


# STM32 platforms that lack the wires from the timers to the pins, and the one with the same pin functions
_SAME_PINS = {"cpus/st/stm32l432": "cpus/st/stm32l476", "cpus/st/stm32l496": "cpus/st/stm32l476"}
_ROUTE = re.compile(r"gpioPort[A-Z]#\d+@\d+")


def timer_wiring(chip: Chip) -> tuple[bool, str]:
    """(hardware PWM reaches the pins, platform text to add for it). Only STM32 platforms leave this to the board."""
    root = platforms_root()
    if root is None or not any(model.endswith("STM32_Timer") for model in chip.peripherals.values()):
        return True, ""
    own = _text(_path(chip.platform), root, set())
    if _ROUTE.search(own):
        return True, ""
    like = next((other for name, other in _SAME_PINS.items() if name.split("/")[-1] in own or name == chip.platform), None)
    if like is None:
        return False, ""
    out: list[str] = []
    timer = ""
    for line in _text(_path(like), root, set()).splitlines():
        header = re.match(r"^(\w+):", line)
        if header:
            timer = header[1]
            continue
        row = re.match(r"^\s+(\d+) -> (.*)$", line)
        pins = [p for p in _ROUTE.findall(row[2]) if p.split("#")[0] in chip.peripherals] if row else []
        if pins and timer in chip.peripherals:
            if f"{timer}:" not in out:
                out.append(f"{timer}:")
            out.append(f"    {row[1]} -> {' | '.join(pins)}")
    return bool(out), "\n".join(out)


@lru_cache(maxsize=64)
def _load(path: Path, stamp: float, platform: str, root: Path) -> Chip:
    return Chip(platform, {name: model for name, (model, where) in entries(path, root).items()})


def load(platform: str) -> Chip:
    root = platforms_root()
    path = _path(platform, root)
    return _load(path, path.stat().st_mtime, platform.removesuffix(".repl").removeprefix("platforms/"), root)


# the common part of a chip series, which a board's file completes with the memory sizes: nothing on its own
_SERIES = re.compile(r"^cpus/silabs/(efr32s2/efr32xg2[246]|sixg30x/sixg301)$")


@lru_cache(maxsize=4096)
def _usable(path: Path, stamp: float, kind: str) -> bool:
    """False for a chip that cannot run programs yet (its file says "// UNFINISHED: why" in the first line), and for a
    board file that only adds parts to another one: it has no processor and does not say whose."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return not text.startswith("// UNFINISHED") and (kind == "cpus" or re.search(r"^using |:\s*CPU\.", text, re.M) is not None)


def library() -> list[dict[str, str]]:
    """Every chip and board Renode describes and can run: {platform, name, vendor, kind}."""
    root = platforms_root()
    if root is None:
        return []
    out = [{"platform": name, "name": path.stem, "vendor": name.split("/")[1], "kind": "chip"}
           for name, path in libraries.platform_files().items()]               # first: a company's own chip wins
    for kind in ("cpus", "boards"):
        for path in sorted((root / kind).rglob("*.repl")):
            relative = path.relative_to(root).with_suffix("").as_posix()
            if _SERIES.match(relative) or not _usable(path, path.stat().st_mtime, kind):
                continue
            parts = relative.split("/")
            out.append({"platform": relative, "name": path.stem, "vendor": parts[1] if len(parts) > 2 else "",
                        "kind": "chip" if kind == "cpus" else "board"})
    return out


def find(part_number: str) -> tuple[str, bool] | None:
    """(platform, exact) for a part number: the chip file whose name starts it, else the nearest relative."""
    wanted = re.sub(r"[^a-z0-9]", "", part_number.lower())
    if len(wanted) < 5:
        return None
    best: tuple[int, str, bool] | None = None
    for chip in library():
        if chip["kind"] != "chip":
            continue
        for name in {chip["name"], re.sub(r"^(nxp|renesas|efr32|ambiq|maxim)-", "", chip["name"]), re.sub(r"^at(?=sam)", "", chip["name"])}:
            stem = re.sub(r"[^a-z0-9]", "", name.lower())
            pattern = re.escape(stem).replace("x", "[a-z0-9]") if stem.startswith("stm32") else re.escape(stem)
            if len(stem) < 5:
                continue
            other_esp = stem == "esp32" and re.match(r"esp32(s|c|h|p)\d", wanted)
            if not other_esp and re.search(rf"^(?:at|r5f|r7f|esp)?{pattern}", wanted) or (len(stem) >= 6 and stem in wanted):
                score = (100 + len(stem), chip["platform"], True)
            else:
                common = 0
                while common < min(len(stem), len(wanted)) and stem[common] == wanted[common]:
                    common += 1
                if common < 6 or common < len(stem) - 4:
                    continue
                score = (common, chip["platform"], False)
            if best is None or score[0] > best[0]:
                best = score
    return (best[1], best[2]) if best else None


# --- analog inputs ----------------------------------------------------------------------------------------------------

def _row(port: str, first: int, last: int, channel: int) -> dict[str, int]:
    return {f"{port}{pin}": channel + pin - first for pin in range(first, last + 1)}


# Which ADC channel a pin is, per family (the first converter). From the datasheets' pin tables.
_ANALOG: tuple[tuple[str, dict[str, int]], ...] = (
    (r"stm32(f0|f1|f2|f4|f7)", {**_row("A", 0, 7, 0), **_row("B", 0, 1, 8), **_row("C", 0, 5, 10)}),
    (r"stm32l4", {**_row("C", 0, 3, 1), **_row("A", 0, 7, 5), **_row("C", 4, 5, 13), **_row("B", 0, 1, 15)}),
    (r"stm32g0", {**_row("A", 0, 7, 0), **_row("B", 0, 2, 8), "B10": 11}),
    (r"stm32l0", {**_row("A", 0, 7, 0), **_row("B", 0, 1, 8), **_row("C", 0, 5, 10)}),
    (r"atmega(48|88|168|328)", _row("C", 0, 5, 0)),
    (r"atmega(640|1280|2560)", {**_row("F", 0, 7, 0), **_row("K", 0, 7, 8)}),
    (r"atmega(16|32)u4", {"F0": 0, "F1": 1, "F4": 4, "F5": 5, "F6": 6, "F7": 7}),
    (r"attiny(25|45|85)", {"B5": 0, "B2": 1, "B4": 2, "B3": 3}),
    (r"rp2040|rp2350", _row("", 26, 29, 0)),
    (r"nrf52", {"0.2": 0, "0.3": 1, "0.4": 2, "0.5": 3, "0.28": 4, "0.29": 5, "0.30": 6, "0.31": 7}),
    (r"esp32$", {"36": 0, "37": 1, "38": 2, "39": 3, "32": 4, "33": 5, "34": 6, "35": 7}),
    (r"esp32c3", _row("", 0, 4, 0)),
    (r"samd21", {"A2": 0, "B8": 2, "B9": 3, "A4": 4, "A5": 5, "A6": 6, "A7": 7, "B2": 10, "B3": 11, "A8": 16, "A9": 17,
                 "A10": 18, "A11": 19}),
)


def analog_input(chip: Chip, text: str) -> tuple[str, int]:
    """(converter, channel) of "adc1 5" or of a pin name whose channel is known."""
    explicit = re.match(r"^(?:sysbus\.)?([A-Za-z_]\w*)\s*[ @:]\s*(?:ch|in|ain)?(\d+)$", str(text).strip(), re.I)
    converters = chip.names("adc")
    if explicit and explicit[1].lower() in (c.lower() for c in converters):
        return next(c for c in converters if c.lower() == explicit[1].lower()), int(explicit[2])
    if not converters:
        raise ValueError(f"{chip.platform} has no ADC model in Renode")
    ti = re.match(r"^(?:ADCIN)?_?([ABC])(\d{1,2})$", str(text).strip(), re.I)
    if ti and re.search(r"tms320f28(004|06)", chip.platform.lower()):      # TI's pins carry the name of the input
        port, number = "ABC".index(ti[1].upper()), int(ti[2])
        if "analog" in chip.peripherals:                   # F28004x: one block feeds the three converters
            return "analog", 16 * port + number
        return converters[0], 8 * port + number
    table = next((table for pattern, table in _ANALOG if re.search(pattern, chip.platform.lower())), None)
    if table is None:
        raise ValueError(f"{text!r}: the ADC channels of {chip.platform} are not in the table: write the converter and its "
                         f"channel, e.g. \"{converters[0]} 5\"")
    gpio, number = chip.pin(text)
    if not str(gpio).lower().startswith("gpio0") and (letter := re.search(r"(?:port|gpio_?|^p)([a-z])$", gpio, re.I)):
        key = f"{letter[1].upper()}{number}"
    elif any("." in k for k in table):
        key = re.search(r"(\d+)$", gpio)[1] + f".{number}"
    else:
        key = str(number)
    if key not in table:
        raise ValueError(f"{text!r} is not an analog input of the first converter")
    return converters[0], table[key]
