"""Renode emulations assigned by hand (the Lab's emulation assigner, "+ Emulation…"): a Renode platform, the firmware
that runs on it, and which of its pins, analog inputs, variables and consoles are the component's signals.

An emulation is one file, ``<id>.emulation.yaml``, in an ``emulations/`` folder: beside the open project, your own
(``$EMBEDDYN_EMULATIONS_DIR``, else ``emulations/`` in the Studio's data folder), in a private library, or the ones that
come with embeddyn (examples/mechatronics/emulations). The first of an id wins.

    id: motor_ctrl
    name: Motor controller (STM32L476)
    platform: cpus/st/stm32l476          # a chip or board of Renode's tree, a .repl file of your own, or a .resc script
    machine: mcu                         # the machine's name (a .resc of your own says it)
    firmware: build/motor.elf            # .elf, .hex or .bin (with load_address); beside this file when relative
    quantum: 1.0e-5                      # s: how finely Renode and the Lab meet
    monitor: []                          # Renode monitor lines run after the platform is loaded
    signals:                             # the component's pins on the schematic
      - {name: led, what: digital_out, pin: PA5}
      - {name: drive, what: pwm_duty, pin: PA8}
      - {name: setpoint, what: analog_in, pin: PA1, unit: V}          # or pin: "adc1 6"
      - {name: speed, what: variable_out, symbol: motor_speed, format: float32, unit: rpm}
      - {name: gain, what: variable_in, address: 0x20000010, format: int16, scale: 100, initial: 1.5}   # until something is wired to it
    uarts:
      - {name: console, peripheral: usart2}
    displays:                            # pictures of the program for an LCD instrument (adapters/renode_display.py)
      - {name: lcd, controller: ltdc, base: 0x50001000, period: 0.1}
    fpga:                                # an FPGA on an SPI controller of the chip; without a platform it is alone (fpga/)
      {design: gateware/design.json, controller: spi1, wires: {irq: gpioPortB@0}}

The pins of an FPGA are variables of its window on the bus: :func:`fpga_signals` gives them.

On the schematic it is the part ``emulation_<id>`` (gui/parts.py): the Renode backend launched with a script made from
the platform, and one pin a signal.
"""
from __future__ import annotations

import hashlib
import os
import re
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import yaml

from .. import libraries
from ..devboards import EXAMPLES
from . import chips

SUFFIX = ".emulation.yaml"
PART = "emulation_"
_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# what a signal is: (Renode binding property, direction, what locates it, its unit when none is given, title)
WHATS: dict[str, dict[str, str]] = {
    "digital_out": {"property": "gpio_state", "direction": "output", "where": "pin", "unit": "", "title": "digital output (pin level)"},
    "pwm_duty": {"property": "gpio_duty", "direction": "output", "where": "pin", "unit": "", "title": "PWM duty (0..1 of a pin)"},
    "pulse_width": {"property": "gpio_pulse_width", "direction": "output", "where": "pin", "unit": "s", "title": "pulse width (RC servo, ESC)"},
    "digital_in": {"property": "gpio", "direction": "input", "where": "pin", "unit": "", "title": "digital input (button, switch)"},
    "analog_in": {"property": "adc", "direction": "input", "where": "analog", "unit": "V", "title": "analog input (ADC channel)"},
    "variable_out": {"property": "sysbus", "direction": "output", "where": "address", "unit": "", "title": "variable or register, read"},
    "variable_in": {"property": "sysbus", "direction": "input", "where": "address", "unit": "", "title": "variable or register, written"},
    "encoder_in": {"property": "quadrature", "direction": "input", "where": "pins", "unit": "", "title": "encoder A/B(/Z) pins from a count"},
    "hall_in": {"property": "quadrature", "direction": "input", "where": "pins", "unit": "", "title": "hall U/V/W pins from a count"},
}
FORMATS = {"float32": (4, False), "uint8": (1, False), "int8": (1, True), "uint16": (2, False), "int16": (2, True),
           "uint32": (4, False), "int32": (4, True)}


class EmulationError(ValueError):
    pass


# --- where they are ---------------------------------------------------------------------------------------------------

def emulations_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_EMULATIONS_DIR")
    if configured:
        return Path(configured).expanduser()
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "emulations"


def home(library: str | None = None) -> Path:
    chosen = libraries.default() if library is None else libraries.find(library) if library else None
    return chosen.folder("emulations") if chosen else emulations_dir()


def folders() -> list[Path]:
    from . import library
    places = [*(p / "emulations" for p in library._projects), emulations_dir(),
              *(x.folder("emulations") for x in libraries.libraries()), EXAMPLES / "emulations"]
    out: list[Path] = []
    for place in places:
        if place not in out:
            out.append(place)
    return out


def files() -> list[Path]:
    out, seen = [], set()
    for place in folders():
        try:
            found = sorted(place.glob(f"*{SUFFIX}"))
        except OSError:
            continue
        for path in found:
            key = path.name[: -len(SUFFIX)]
            if key not in seen:
                seen.add(key)
                out.append(path)
    return out


def path_of(emulation_id: str) -> Path | None:
    return next((p for p in files() if p.name[: -len(SUFFIX)] == emulation_id), None)


def owner_of(path: Path) -> str | None:
    place = Path(path).resolve().parent
    if place == emulations_dir().resolve():
        return ""
    return next((x.id for x in libraries.libraries(plugins=False) if x.folder("emulations").resolve() == place), None)


# --- the file ---------------------------------------------------------------------------------------------------------

def _number(value: Any, what: str, default: float | None = None) -> float | None:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        raise EmulationError(f"{what}: {value!r} is not a number") from None


def _address(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(str(value), 0) if isinstance(value, str) else int(value)
    except ValueError:
        raise EmulationError(f"{value!r} is not an address (write 0x20000010)") from None


def _beside(raw: dict[str, Any]) -> dict[str, Any]:
    out = {"design": str(raw["design"]).strip(), "controller": str(raw.get("controller") or "").strip().removeprefix("sysbus."), "wires": {str(k): str(v) for k, v in (raw.get("wires") or {}).items()}}
    return out | ({"select": str(raw["select"]).strip()} if raw.get("select") else {})


def _fpgas(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [*([doc["fpga"]] if doc.get("fpga") else []), *(doc.get("fpga_more") or [])]


def normal(raw: dict[str, Any]) -> dict[str, Any]:
    """The description with every key in place and its values in their types."""
    if not isinstance(raw, dict):
        raise EmulationError("an emulation is a mapping (id, name, platform, signals ...)")
    name = str(raw.get("name") or raw.get("id") or "").strip()
    doc: dict[str, Any] = {
        "id": str(raw.get("id") or re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")).strip(),
        "name": name, "text": str(raw.get("text") or "").strip(),
        "platform": str(raw.get("platform") or "").strip(),
        "machine": str(raw.get("machine") or "mcu").strip(),
        "firmware": str(raw.get("firmware") or "").strip(),
        "load_address": _address(raw.get("load_address")),
        "quantum": _number(raw.get("quantum"), "quantum", 1e-5),
        "monitor": [str(line) for line in (raw.get("monitor") or []) if str(line).strip()],
        "signals": [], "uarts": [], "displays": []}
    for item in raw.get("signals") or []:
        if not isinstance(item, dict):
            continue
        what = str(item.get("what") or "digital_out")
        signal: dict[str, Any] = {"name": str(item.get("name") or "").strip(), "what": what}
        for key in ("pin", "symbol", "format", "unit", "label", "machine"):
            if item.get(key) not in (None, ""):
                signal[key] = str(item[key]).strip()
        if item.get("address") not in (None, ""):
            signal["address"] = _address(item["address"])
        for key in ("scale", "offset", "timeout", "threshold", "interval", "initial"):
            number = _number(item.get(key), f"signal {signal['name']}: {key}")
            if number is not None:
                signal[key] = number
        for key in ("index_every", "max_edges"):
            number = _number(item.get(key), f"signal {signal['name']}: {key}")
            if number is not None:
                signal[key] = int(number)
        if item.get("invert"):
            signal["invert"] = True
        doc["signals"].append(signal)
    for item in raw.get("uarts") or []:
        if isinstance(item, dict):
            doc["uarts"].append({"name": str(item.get("name") or "console").strip(), "peripheral": str(item.get("peripheral") or "").strip()})
    for item in raw.get("displays") or []:
        if isinstance(item, dict):
            doc["displays"].append({"name": str(item.get("name") or "display").strip(), "controller": str(item.get("controller") or "ltdc").strip().lower(),
                                    "base": _address(item.get("base")) or 0x50001000, "period": _number(item.get("period"), "a display's period", 0.1)})
    beside = raw.get("fpga")
    if isinstance(beside, dict) and beside.get("design"):
        doc["fpga"] = _beside(beside)
    more = [_beside(q) for q in raw.get("fpga_more") or [] if isinstance(q, dict) and q.get("design")]
    if more:
        doc["fpga_more"] = more
    return doc


class _Dumper(yaml.SafeDumper):
    pass


def _flow_dict(dumper: yaml.SafeDumper, data: dict) -> yaml.Node:
    return dumper.represent_mapping("tag:yaml.org,2002:map", data, flow_style=len(data) <= 8 and all(
        not isinstance(v, (dict, list)) for v in data.values()))


_Dumper.add_representer(dict, _flow_dict)


def dump(doc: dict[str, Any]) -> str:
    """The file's text: the empty keys left out, addresses in hex."""
    out: dict[str, Any] = {}
    for key, value in doc.items():
        if value in (None, "", []) or (key == "machine" and value == "mcu"):
            continue
        out[key] = value
    text = yaml.dump(out, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=120, default_flow_style=False)
    return re.sub(r"((?:address|base): )(\d+)", lambda m: f"{m[1]}0x{int(m[2]):08X}", text)


def read(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as error:
        raise EmulationError(f"{path}: {error}") from error
    doc = normal(raw)
    doc["_folder"] = str(Path(path).resolve().parent)
    return doc


def _folder(doc: dict[str, Any]) -> Path:
    return Path(doc.get("_folder") or emulations_dir())


def file_of(doc: dict[str, Any], value: str) -> Path:
    path = Path(os.path.expandvars(value)).expanduser()
    if path.is_absolute():
        return path
    beside = _folder(doc) / path
    # copies of the shipped emulations were once saved with the path as it was beside the original
    shipped = EXAMPLES / "emulations" / path
    return shipped if not beside.exists() and shipped.exists() else beside


# --- the platform -----------------------------------------------------------------------------------------------------

def platform_kind(platform: str) -> str:
    """'script' for a .resc of one's own, 'file' for a .repl of one's own, 'renode' for a name in Renode's tree."""
    lower = platform.lower()
    if lower.endswith(".resc"):
        return "script"
    if lower.endswith(".repl") and (os.path.isabs(os.path.expanduser(platform)) or platform.startswith((".", "~"))):
        return "file"
    return "renode"


def chip(doc: dict[str, Any]) -> chips.Chip | None:
    """What the platform has, when it is a platform (a script is not read)."""
    platform = doc["platform"]
    kind = platform_kind(platform)
    if not platform or kind == "script":
        return None
    if kind == "renode":
        return chips.load(platform)
    path = file_of(doc, platform)
    if not path.is_file():
        raise EmulationError(f"{path}: no such file")
    root = chips.platforms_root() or path.parent / "platforms"      # `using "platforms/..."` is read from Renode's tree
    return chips.Chip(str(path), {name: model for name, (model, _) in chips.entries(path, root).items()})


def peripherals(doc: dict[str, Any]) -> list[dict[str, str]]:
    """The platform's peripherals with what each is: what the assigner offers."""
    found = chip(doc)
    if found is None:
        return []
    kind_of = {name: kind for kind, _ in chips._KINDS for name in found.names(kind)}
    return [{"name": name, "model": model, "kind": kind_of.get(name, "")} for name, model in found.peripherals.items()]


# --- the firmware's variables -----------------------------------------------------------------------------------------

def symbols(path: Path) -> list[dict[str, Any]]:
    """The data objects of an ELF file: {name, address, size}, the global variables one can bind."""
    data = Path(path).read_bytes()
    if data[:4] != b"\x7fELF":
        return []
    wide, little = data[4] == 2, data[5] == 1
    e = "<" if little else ">"
    if wide:
        shoff, = struct.unpack_from(e + "Q", data, 0x28)
        shentsize, shnum = struct.unpack_from(e + "HH", data, 0x3A)
    else:
        shoff, = struct.unpack_from(e + "I", data, 0x20)
        shentsize, shnum = struct.unpack_from(e + "HH", data, 0x2E)
    sections = []
    for k in range(shnum):
        at = shoff + k * shentsize
        if wide:
            _, kind, _, _, offset, size, link, _, _, entsize = struct.unpack_from(e + "IIQQQQIIQQ", data, at)
        else:
            _, kind, _, _, offset, size, link, _, _, entsize = struct.unpack_from(e + "IIIIIIIIII", data, at)
        sections.append((kind, offset, size, link, entsize))
    out = []
    for kind, offset, size, link, entsize in sections:
        if kind != 2 or not entsize:                       # SHT_SYMTAB
            continue
        strings = sections[link]
        for at in range(offset, offset + size, entsize):
            if wide:
                name, info, _, shndx, value, length = struct.unpack_from(e + "IBBHQQ", data, at)
            else:
                name, value, length, info, _, shndx = struct.unpack_from(e + "IIIBBH", data, at)
            if info & 0xF != 1 or shndx == 0 or not length:   # STT_OBJECT, defined, with a size
                continue
            start = strings[1] + name
            label = data[start:data.index(b"\0", start)].decode("utf-8", "replace")
            if label and not label.startswith("$"):
                out.append({"name": label, "address": value, "size": length})
    return sorted({s["name"]: s for s in out}.values(), key=lambda s: s["address"])


def _symbol(text: str) -> tuple[str, int]:
    """("tm", 16) of "tm+16" (a field of a struct), ("speed", 0) of "speed"."""
    m = re.match(r"^\s*([A-Za-z_.$][\w.$]*)\s*(?:\+\s*(0x[0-9a-fA-F]+|\d+))?\s*$", str(text))
    if not m:
        raise EmulationError(f"{text!r}: write the variable, or a field of it as name+offset (tm+16)")
    return m[1], int(m[2], 0) if m[2] else 0


def _symbol_ok(text: str, known: dict[str, Any]) -> str | None:
    """None when the variable (and the offset in it) is in the firmware, else what is wrong."""
    try:
        base, offset = _symbol(text)
    except EmulationError as error:
        return str(error)
    if base not in known:
        return f"the firmware has no variable {base!r}"
    if offset >= known[base]["size"]:
        return f"{base} has {known[base]['size']} bytes: +{offset} is past its end"
    return None


# --- checks -----------------------------------------------------------------------------------------------------------

def check(doc: dict[str, Any]) -> list[dict[str, str]]:
    """What is wrong or missing: {level: error|warning|info, part, message}."""
    out: list[dict[str, str]] = []

    def note(level: str, message: str, part: str = "") -> None:
        out.append({"level": level, "part": part, "message": message})

    if not _ID.match(doc["id"]):
        note("error", f"the id {doc['id']!r}: use small letters, digits and _, starting with a letter")
    if not doc["name"]:
        note("error", "give it a name")
    if not _NAME.match(doc["machine"]):
        note("error", f"the machine name {doc['machine']!r}: letters, digits and _")
    for row in _fpgas(doc):
        from .. import fpga
        try:
            design = fpga.load(file_of(doc, row["design"]))
            for pin in row["wires"]:
                design.output(pin)
            if doc["platform"] and design.spi and not row["controller"]:
                note("error", "on which SPI controller of the chip is the FPGA?", "fpga")
        except fpga.FpgaError as error:
            note("error", str(error), "fpga")
    if not doc["platform"] and not doc.get("fpga"):
        note("error", "choose the platform: a chip or board Renode knows, a .repl or a .resc")
    if doc["quantum"] is not None and not 1e-7 <= doc["quantum"] <= 0.01:
        note("warning", f"a quantum of {doc['quantum']:g} s: 1e-6 to 1e-4 s is usual")
    found = None
    try:
        found = chip(doc)
    except (EmulationError, ValueError, FileNotFoundError) as error:
        if doc["platform"]:
            note("error" if "Renode not found" not in str(error) else "warning", str(error), "platform")
    firmware = file_of(doc, doc["firmware"]) if doc["firmware"] else None
    if firmware is None and doc["platform"]:
        note("info", "no firmware: the platform runs without a program until you choose one")
    elif firmware is not None and not firmware.is_file():
        note("warning", f"firmware {firmware}: no such file yet", "firmware")
    elif firmware is not None and firmware.suffix.lower() == ".bin" and doc["load_address"] is None:
        note("error", "a .bin file needs its load address (where the flash starts, e.g. 0x08000000)", "firmware")
    known = symbols(firmware) if firmware is not None and chips.is_elf(firmware) and firmware.is_file() else []
    by_name = {s["name"]: s for s in known}
    seen: set[str] = set()
    for signal in doc["signals"]:
        name, what = signal["name"], signal["what"]
        part = f"signal {name or '?'}"
        if not _NAME.match(name):
            note("error", f"{part}: a name of letters, digits and _", name)
        elif name in seen or name in {u["name"] for u in doc["uarts"]}:
            note("error", f"{part}: there are two of that name", name)
        seen.add(name)
        if what not in WHATS:
            note("error", f"{part}: {what!r} is not one of {', '.join(WHATS)}", name)
            continue
        where = WHATS[what]["where"]
        if where == "pins":
            pins = [x.strip() for x in str(signal.get("pin") or "").split(",") if x.strip()]
            wanted = "3 (U, V, W)" if what == "hall_in" else "2 or 3 (A, B and an index Z)"
            if len(pins) not in ((3,) if what == "hall_in" else (2, 3)):
                note("error", f"{part}: {wanted} pins, by commas (PA0, PA1)", name)
            elif len(pins) == 3 and what == "encoder_in" and not signal.get("index_every"):
                note("error", f"{part}: an index pin needs the counts between index pulses (index every)", name)
            elif found is not None:
                for one in pins:
                    try:
                        found.pin(one)
                    except ValueError as error:
                        note("error", f"{part}: {error}", name)
        if where in ("pin", "analog") and not signal.get("pin"):
            note("error", f"{part}: which pin?" if where == "pin" else f"{part}: which pin or ADC channel (\"adc1 5\")?", name)
        elif where == "pin" and found is not None:
            try:
                found.pin(signal["pin"])
            except ValueError as error:
                note("error", f"{part}: {error}", name)
        elif where == "analog" and found is not None:
            try:
                chips.analog_input(found, signal["pin"])
            except ValueError as error:
                note("error", f"{part}: {error}", name)
        if where == "address":
            if signal.get("format", "uint32") not in FORMATS:
                note("error", f"{part}: format {signal['format']!r} is not one of {', '.join(FORMATS)}", name)
            if signal.get("address") is None and not signal.get("symbol"):
                note("error", f"{part}: give the variable (its symbol in the ELF) or its address", name)
            elif signal.get("symbol") and signal.get("address") is None and known and _symbol_ok(signal["symbol"], by_name) is not None:
                note("error", f"{part}: {_symbol_ok(signal['symbol'], by_name)}", name)
            elif signal.get("symbol") and signal.get("address") is None and not known:
                note("error", f"{part}: the variable {signal['symbol']!r} is found in an .elf firmware: give its address instead", name)
            if signal.get("symbol") and _symbol_ok(signal["symbol"], by_name) is None:
                base, offset = _symbol(signal["symbol"])
                size = by_name[base]["size"] - offset
                width = FORMATS.get(signal.get("format", "uint32"), (4, False))[0]
                if width > size:
                    note("warning", f"{part}: {signal['symbol']} has {size} bytes left, the format reads {width}", name)
    if found is not None:
        consoles = found.names("uart")
        for uart in doc["uarts"]:
            if uart["peripheral"].removeprefix("sysbus.") not in found.peripherals:
                note("error", f"console {uart['name']}: no {uart['peripheral']!r} on the platform"
                              + (f" (it has {', '.join(consoles)})" if consoles else ""), uart["name"])
        for row in _fpgas(doc):
            if row["controller"] and row["controller"] not in found.peripherals:
                note("error", f"the platform has no {row['controller']!r} for the FPGA (it has {', '.join(found.names('spi')) or 'no SPI controller'})", "fpga")
            if row.get("select"):
                try:
                    found.pin(row["select"])
                except ValueError as error:
                    note("error", f"the pin that selects the FPGA: {error}", "fpga")
        taken = [row["controller"] for row in _fpgas(doc) if row["controller"]]
        if len(set(taken)) < len(taken):
            note("error", "each FPGA needs an SPI controller of its own", "fpga")
    if not doc["signals"] and not doc["uarts"]:
        note("info", "no signals yet: assign pins, analog inputs or variables, or a console")
    return out


# --- what Renode runs -------------------------------------------------------------------------------------------------

def bindings(doc: dict[str, Any], node: str) -> list[dict[str, Any]]:
    """The Renode adapter's inline bindings of a schematic instance called ``node``."""
    found = chip(doc)
    firmware = file_of(doc, doc["firmware"]) if doc["firmware"] else None
    known = {s["name"]: s for s in symbols(firmware)} if firmware is not None and chips.is_elf(firmware) and firmware.is_file() else {}
    out = []
    for signal in doc["signals"]:
        what = WHATS[signal["what"]]
        entry: dict[str, Any] = {"signal": f"{node}.{signal['name']}", "property": what["property"], "direction": what["direction"]}
        if signal.get("machine"):                                 # of another chip that the script makes
            entry["machine"] = str(signal["machine"])
        if what["where"] == "pins":
            pins = []
            for one in [x.strip() for x in str(signal["pin"]).split(",") if x.strip()]:
                if found is None:
                    block, pin = re.match(r"^(?:sysbus\.)?(\w+)[ .@:](\d+)$", one).groups()
                else:
                    block, pin = found.pin(one)
                pins.append([f"sysbus.{block}", int(pin)])
            entry.update(object="sysbus", pins=pins, mode="hall" if signal["what"] == "hall_in" else "quadrature")
            if signal.get("index_every"):
                entry["index_every"] = int(signal["index_every"])
            if signal.get("max_edges"):
                entry["max_edges"] = int(signal["max_edges"])
            label = signal["pin"]
        elif what["where"] == "pin":
            if found is None:
                block, pin = re.match(r"^(?:sysbus\.)?(\w+)[ .@:](\d+)$", signal["pin"]).groups()
            else:
                block, pin = found.pin(signal["pin"])
            entry.update(object=f"sysbus.{block}", pin=int(pin))
            label = signal["pin"]
        elif what["where"] == "analog":
            converter, channel = chips.analog_input(found, signal["pin"]) if found is not None else \
                re.match(r"^(?:sysbus\.)?(\w+)\s+(\d+)$", signal["pin"]).groups()
            entry.update(object=f"sysbus.{converter}", channel=int(channel), scale=1e6, min=0)   # volts in, microvolts to Renode
            label = signal["pin"]
        else:
            address = signal.get("address")
            if address is None:
                base, offset = _symbol(signal["symbol"])
                if base not in known:
                    raise EmulationError(f"signal {signal['name']}: the firmware has no variable {base!r}")
                address = known[base]["address"] + offset
            width, signed = FORMATS[signal.get("format", "uint32")]
            entry.update(object="sysbus", address=int(address))
            if signal.get("format") == "float32":
                entry["float32"] = True
            else:
                entry["width"] = width
                if signed:
                    entry["signed"] = True
            label = signal.get("symbol") or f"0x{int(address):08X}"
        for key in ("scale", "offset", "timeout", "threshold", "interval"):
            if key in signal:
                entry[key] = signal[key] * (entry.get("scale", 1.0) if key == "scale" else 1.0)
        if signal.get("invert"):
            entry["invert"] = True
        entry["label"] = signal.get("label") or f"{signal['name']} ({label})"
        if signal.get("unit") or what["unit"]:
            entry["unit"] = signal.get("unit") or what["unit"]
        out.append(entry)
    return out


def units(doc: dict[str, Any]) -> dict[str, str]:
    return {s["name"]: s.get("unit") or WHATS.get(s["what"], {}).get("unit", "") for s in doc["signals"]}


def load_command(doc: dict[str, Any], found: chips.Chip | None) -> str:
    firmware = Path(doc["firmware"]) if doc["firmware"] else None
    if firmware is None:
        return ""
    if firmware.suffix.lower() == ".bin":
        return f"sysbus LoadBinary $bin 0x{int(doc['load_address'] or 0):08X}"
    if found is not None:
        return found.load_command(firmware)
    return "sysbus LoadHEX $bin" if firmware.suffix.lower() in (".hex", ".ihex") else "sysbus LoadELF $bin"


def _window(k: int) -> int:
    """Where the k-th FPGA beside a chip has its window on the bus."""
    from .. import fpga
    return fpga.WINDOW_BASE + 0x1000 * k


def fpga_signals(design: Any, prefix: str = "", k: int = 0) -> list[dict[str, Any]]:
    """The pins of an FPGA design as signals of an emulation, whose k-th FPGA it is."""
    return ([{"name": prefix + pin.name, "what": "variable_out", "address": design.output_address(pin.name, _window(k)), "format": "uint32"} for pin in design.outputs]
            + [{"name": prefix + pin.name, "what": "variable_in", "address": design.input_address(pin.name, _window(k)), "format": "uint32", "initial": 0} for pin in design.inputs])


def _fpga_lines(doc: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Monitor lines before the machine is made and after its platform is loaded. embeddyn compiles the first model and passes it as $fpga;
    those of the others are compiled here (they are kept, so only once)."""
    if not doc.get("fpga"):
        return [], []
    from .. import fpga
    out = []
    for k, row in enumerate(_fpgas(doc)):
        design = fpga.load(file_of(doc, row["design"]))
        at, name = row["controller"], f"fpga{k + 1}" if k else "fpga"
        rows = [line.strip() for line in fpga.platform_text(at, design, _window(k), name, row["wires"]).splitlines() if not line.startswith("//")]
        inside = " { " + "; ".join(rows[1:]) + " }" if rows[1:] else ""
        out.append(f'machine LoadPlatformDescriptionFromString "{rows[0]}{inside}"')
        if row.get("select"):
            block, pin = chip(doc).pin(row["select"])
            out.append(f'machine LoadPlatformDescriptionFromString "{block}: {{ {pin} -> {name}@2 }}"')
        out += fpga.script_lines(at, design, f"@{fpga.build(design)['library']}" if k else "$fpga", name)
    return [f"include @{fpga.PERIPHERAL}"], out


def script_text(doc: dict[str, Any]) -> str:
    """The .resc embeddyn launches: the machine, its platform, the monitor lines and the program."""
    kind = platform_kind(doc["platform"])
    before, after = _fpga_lines(doc)
    if not doc["platform"]:
        lines = [f'mach create "{doc["machine"]}"']
    elif kind == "script":
        lines = [f"include @{file_of(doc, doc['platform']).resolve()}"]
    else:
        platform = (f"platforms/{doc['platform'].removeprefix('platforms/').removesuffix('.repl')}.repl" if kind == "renode"
                    else str(file_of(doc, doc["platform"]).resolve()))
        if doc["platform"].startswith("library/"):
            platform = str(libraries.platform_files().get(doc["platform"].removesuffix(".repl"), platform))
        lines = [f'mach create "{doc["machine"]}"', f"machine LoadPlatformDescription @{platform}"]
    lines = [*before, *lines, *after, *doc["monitor"]]
    found = None
    try:
        found = chip(doc)
    except (EmulationError, ValueError, FileNotFoundError):
        pass
    load = load_command(doc, found)
    if load and kind != "script":
        lines.append(load)
    if kind != "script":                                   # the Lab passes $quantum; a .resc of one's own sets its own
        lines += [f'$quantum?="{doc["quantum"]:g}"', "emulation SetGlobalQuantum $quantum"]
    return (f"# {doc['name']}: generated by embeddyn from {doc['id']}{SUFFIX} - do not edit.\n"
            "# embeddyn runs Renode with -e '$bin=@<firmware>; include @<this file>; ...' and advances time itself.\n"
            + "\n".join(lines) + "\nlogLevel 3\n")


def script_path(doc: dict[str, Any]) -> Path:
    """Writes the script into the Studio's cache and gives its path. What it says is in its name: two Labs can run emulations of the same
    id at the same time, and neither may start with the machine of the other."""
    from embeddyn.local.config import LocalConfig
    folder = LocalConfig.from_env().data_dir / "cache" / "emulations"
    folder.mkdir(parents=True, exist_ok=True)
    text = script_text(doc)
    path = folder / f"{doc['id']}-{hashlib.sha256(text.encode()).hexdigest()[:10]}.resc"
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        fresh = path.with_suffix(f".{os.getpid()}.new")
        fresh.write_text(text, encoding="utf-8")
        fresh.replace(path)
    return path


def options(doc: dict[str, Any], node: str) -> dict[str, Any]:
    """The schematic instance's options for the Renode adapter."""
    firmware = file_of(doc, doc["firmware"]).resolve() if doc["firmware"] else None
    out: dict[str, Any] = {"backend": "renode", "launch": True, "machine": doc["machine"], "port": "auto",
                           "script": str(script_path(doc)), "firmware": str(firmware) if firmware else "",
                           "emulation": doc["id"], "variables": {"quantum": f"{doc['quantum']:g}"},
                           "inline_bindings": bindings(doc, node)}
    if doc["uarts"]:
        out["uarts"] = [{"name": u["name"], "peripheral": f"sysbus.{u['peripheral'].removeprefix('sysbus.')}", "signal": f"{node}.{u['name']}"}
                        for u in doc["uarts"]]
    if doc.get("fpga"):
        out["fpga"] = {"design": str(file_of(doc, doc["fpga"]["design"]).resolve())}
    if doc["displays"]:
        out["displays"] = [{**d, "signal": f"{node}.{d['name']}"} for d in doc["displays"]]
    return out


# --- a try in Renode, without the Lab ---------------------------------------------------------------------------------

def trial(doc: dict[str, Any], seconds: float = 0.5, timeout: float = 150.0) -> dict[str, Any]:
    """Loads the platform and the firmware in Renode, runs ``seconds`` and reads what the signals point at:
    {ok, error, values: {signal: what Renode answered}, console (of the first serial port), consoles: {serial port: lines}, messages, seconds}."""
    from ..devboards import renode_executable, renode_root
    from .check import _NOISE, _stop
    doc = normal({k: v for k, v in doc.items() if k != "_folder"}) | {"_folder": doc.get("_folder", "")}
    exe = renode_executable()
    if exe is None:
        return {"ok": False, "error": "Renode not found (set RENODE_BIN, or Settings → Tools)", "values": {}, "console": [], "messages": []}
    firmware = file_of(doc, doc["firmware"]).resolve() if doc["firmware"] else None
    if firmware is not None and not firmware.is_file():
        return {"ok": False, "error": f"{firmware}: no such file", "values": {}, "console": [], "messages": []}
    started, model = time.time(), None
    if doc.get("fpga"):
        from .. import fpga
        try:
            model = fpga.build(file_of(doc, doc["fpga"]["design"]))["library"]
        except fpga.FpgaError as error:
            return {"ok": False, "error": f"the FPGA: {error}", "values": {}, "console": [], "messages": []}
    try:
        entries = bindings(doc, "x")
    except (EmulationError, ValueError, KeyError, AttributeError) as error:
        return {"ok": False, "error": f"the signals: {error}", "values": {}, "console": [], "messages": []}
    with tempfile.TemporaryDirectory(prefix="emulation-try-") as tmp:
        folder = Path(tmp)
        script = folder / "emulation.resc"
        script.write_text(script_text(doc).replace("logLevel 3", "logLevel 2"), encoding="utf-8")
        lines = [f"$bin=@{firmware}" if firmware else "", f"$fpga=@{model}" if model else "", f"include @{script}", 'echo "@@loaded"']
        lines += [f"sysbus.{uart['peripheral'].removeprefix('sysbus.')} CreateFileBackend @{folder / f'console{k}.txt'} true" for k, uart in enumerate(doc["uarts"])]
        lines += [f'emulation RunFor "{seconds}"', 'echo "@@ran"']
        for entry in entries:                              # the variables' values (asking for a peripheral the platform
            if entry["object"] != "sysbus":                # lacks stops the script: the pins are checked against its file)
                continue
            width = 4 if entry.get("float32") else entry.get("width", 4)
            lines += [f'echo "@@part {entry["signal"].removeprefix("x.")}"',
                      f"sysbus {({1: 'ReadByte', 2: 'ReadWord', 4: 'ReadDoubleWord'})[width]} 0x{entry['address']:08X}"]
        lines += ['echo "@@end"', "quit"]
        (folder / "try.resc").write_text("\n".join(x for x in lines if x) + "\n", encoding="utf-8")
        try:
            with subprocess.Popen([exe, "--disable-gui", "--console", "--plain", "-e", f"include @{folder / 'try.resc'}"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  cwd=renode_root(exe), start_new_session=True) as process:
                try:
                    output = "\n".join(process.communicate(timeout=timeout))
                except BaseException:
                    _stop(process)
                    raise
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"no answer from Renode in {timeout:g} s", "values": {}, "console": [], "messages": []}
        printed = {uart["name"]: (folder / f"console{k}.txt").read_text(errors="replace").splitlines()[-12:] if (folder / f"console{k}.txt").exists() else [] for k, uart in enumerate(doc["uarts"])}
    sections: dict[str, list[str]] = {}
    current = "load"
    for line in output.splitlines():
        marker = re.match(r"^@@(?:part )?(\w+)$", line.strip())
        if marker:
            current = marker[1]
            sections.setdefault(current, [])
        elif line.strip() and not _NOISE.search(line):
            sections.setdefault(current, []).append(line.strip())
    values = {}
    for entry in entries:
        name = entry["signal"].removeprefix("x.")
        answer = sections.get(name) or [""]
        if entry["object"] == "sysbus":
            values[name] = answer[0]
            raw = re.search(r"0x[0-9A-Fa-f]+", answer[0])
            if raw and entry.get("float32"):
                values[name] = f"{struct.unpack('<f', struct.pack('<I', int(raw[0], 16)))[0]:g}"
        else:
            values[name] = f"{entry['object'].removeprefix('sysbus.')} " + (f"pin {entry['pin']}" if "pin" in entry else f"channel {entry['channel']}")
    trouble = [line for line in output.splitlines() if re.search(r"\[(WARNING|ERROR)\]|\bError\b|rror E\d+|xception", line)]
    messages = list(dict.fromkeys(re.sub(r"^\[?\d\d:\d\d:\d\d\.\d+\]?\s*", "", t.strip())[:300] for t in trouble))[:40]
    error = ""
    if "end" not in sections:
        if "loaded" not in sections:
            lines_ = output.splitlines()
            first = next((k for k, x in enumerate(lines_) if re.search(r"rror [EC]\w*\d+|There was an error", x)), None)
            error = " ".join(x.strip() for x in lines_[first:first + 4] if x.strip()) if first is not None else ("Renode did not start: " + " ".join(x.strip() for x in lines_[-3:] if x.strip()) if "@@" not in output
                                                         else "the platform does not load")
        else:
            error = messages[-1] if messages else "Renode stopped early"
    return {"ok": not error, "error": error, "values": values, "console": next(iter(printed.values()), []), "consoles": printed, "messages": messages,
            "seconds": round(time.time() - started, 1)}


# --- the list, saving ---------------------------------------------------------------------------------------------------

def listing() -> list[dict[str, Any]]:
    out = []
    for path in files():
        owner = owner_of(path)
        row: dict[str, Any] = {"id": path.name[: -len(SUFFIX)], "name": path.name, "file": str(path), "mine": owner is not None,
                               "library": owner or "", "error": ""}
        try:
            doc = read(path)
            row.update(id=doc["id"], name=doc["name"], platform=doc["platform"], signals=len(doc["signals"]) + len(doc["uarts"]))
            errors = [f["message"] for f in check(doc) if f["level"] == "error"]
            row["error"] = errors[0] if errors else ""
        except EmulationError as error:
            row["error"] = str(error)
        out.append(row)
    return out


def save(doc: dict[str, Any], library: str | None = None) -> Path:
    folder = doc.get("_folder")
    doc = normal(doc)
    errors = [f for f in check({**doc, "_folder": folder or ""}) if f["level"] == "error"]
    if errors:
        raise EmulationError(errors[0]["message"])
    existing = path_of(doc["id"])
    place = existing.parent if existing is not None and owner_of(existing) is not None and library is None else home(library)
    place.mkdir(parents=True, exist_ok=True)
    if folder and Path(folder).resolve() != place.resolve():       # still the same files from the new folder
        for key in ("platform", "firmware"):
            if doc[key] and (key == "firmware" or platform_kind(doc[key]) != "renode"):
                source = file_of({"_folder": folder}, doc[key])
                if key == "firmware" or source.exists():
                    doc[key] = str(source.resolve())
        for row in _fpgas(doc):
            row["design"] = str(file_of({"_folder": folder}, row["design"]).resolve())
    path = place / f"{doc['id']}{SUFFIX}"
    path.write_text(dump(doc), encoding="utf-8")
    return path


def delete(emulation_id: str) -> Path:
    path = path_of(emulation_id)
    if path is None:
        raise EmulationError(f"no emulation {emulation_id!r}")
    if owner_of(path) is None:
        raise EmulationError(f"{emulation_id} comes with embeddyn or the project: it is not deleted here")
    path.unlink()
    return path


def preview(doc: dict[str, Any]) -> dict[str, Any]:
    """What the assigner shows: the findings, the platform's peripherals, the firmware's variables and the pins."""
    folder = doc.get("_folder")
    doc = normal(doc)
    doc["_folder"] = folder or ""
    out: dict[str, Any] = {"doc": {k: v for k, v in doc.items() if k != "_folder"}, "findings": check(doc), "units": units(doc),
                           "peripherals": [], "symbols": [], "pins": []}
    out["yaml"] = dump(out["doc"])
    try:
        out["peripherals"] = peripherals(doc)
    except (EmulationError, ValueError, FileNotFoundError):
        pass
    firmware = file_of(doc, doc["firmware"]) if doc["firmware"] else None
    if firmware is not None and chips.is_elf(firmware) and firmware.is_file():
        try:
            out["symbols"] = symbols(firmware)[:2000]
        except (OSError, struct.error, ValueError) as error:
            out["findings"].append({"level": "warning", "part": "firmware", "message": f"its variables could not be read: {error}"})
    if not any(f["level"] == "error" for f in out["findings"]):
        out["pins"] = bindings(doc, doc["id"])
        out["script"] = script_text(doc)
    return out
