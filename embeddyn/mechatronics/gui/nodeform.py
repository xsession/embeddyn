"""A placed firmware part as a form (nodeform.js): its options hold Renode's own words (``sysbus.gpioPortA``, ``pin: 5``,
an address); the form shows what they are (PA5, the variable ``speed``), with the chip's pins, converters and serial ports
and the firmware's variables to choose from. What is not changed in the form stays in the options exactly as it was."""
from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from typing import Any

import yaml

from ..boardkit import chips, emulations

FORMATS = emulations.FORMATS
MOST_SYMBOLS = 4000
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PLACE = ("object", "pin", "pins", "channel", "address", "mode", "width", "signed", "float32")
_NUMBERS = ("scale", "offset", "timeout", "interval", "threshold", "index_every", "max_edges")
_MACHINES = {2: "SPARC", 8: "MIPS", 20: "PowerPC", 40: "Arm", 62: "x86-64", 83: "AVR", 94: "Xtensa", 105: "MSP430", 141: "TI C2000",
             183: "Arm 64-bit", 197: "RL78", 243: "RISC-V"}


# --- the part's files -------------------------------------------------------------------------------------------------

def _file(root: Path, value: Any) -> Path | None:
    if not value:
        return None
    path = Path(os.path.expandvars(str(value))).expanduser()
    return path if path.is_absolute() else (root / path).resolve()


def _script(spec: dict[str, Any], root: Path) -> tuple[Path | None, str]:
    """The Renode script and the part of it that makes this part's machine (a script can make several)."""
    options = spec.get("options") or {}
    path = _file(root, options.get("script") or spec.get("model"))
    if path is None or not path.is_file():
        return path, ""
    text = path.read_text(encoding="utf-8", errors="replace")
    pieces = re.split(r'(?m)^\s*mach\s+create\s+"?([\w.-]+)"?.*$', text)
    if len(pieces) > 3:                                    # [before, name, text, name, text...]
        named = dict(zip(pieces[1::2], pieces[2::2]))
        if options.get("machine") in named:
            text = named[options["machine"]]
    return path, text


def _own_firmware(script: Path | None, text: str) -> Path | None:
    """The program the script loads when the part names none ($bin?=...)."""
    found = re.search(r"(?m)^\s*\$bin\s*\?=\s*@?(\S+)", text)
    name = found[1].strip('"') if found else ""             # "" on a board of one's own that has no program yet
    if not name or script is None:
        return None
    return Path(os.path.normpath(name.replace("$ORIGIN", str(script.parent))))


def _chip(script: Path | None, text: str) -> chips.Chip | None:
    """What the machine has: every platform file its script loads, together."""
    root = chips.platforms_root()
    platform, peripherals = "", {}
    for name in re.findall(r"(?m)^\s*machine\s+LoadPlatformDescription\s+@?(\S+)", text):
        if "$" in name or os.path.isabs(name):
            path = Path(os.path.normpath(name.replace("$ORIGIN", str(script.parent if script else ""))))
        elif root is not None:
            path = root / name.removeprefix("platforms/")
        else:
            continue
        found = chips.entries(path, root or path.parent)
        if found:
            platform = platform or (name.removeprefix("platforms/").removesuffix(".repl") if "$" not in name else path.stem)
            peripherals.update({key: model for key, (model, _) in found.items()})
    return chips.Chip(platform, peripherals) if peripherals else None


def _machine(path: Path) -> int | None:
    """What processor an ELF file is for."""
    with path.open("rb") as file:
        head = file.read(20)
    return int.from_bytes(head[18:20], "little" if head[5] == 1 else "big") if len(head) == 20 and head[:4] == b"\x7fELF" else None


def _symbols(path: Path | None) -> list[dict[str, Any]]:
    try:
        return emulations.symbols(path) if path is not None and path.is_file() else []
    except (OSError, ValueError, IndexError, emulations.struct.error):
        return []                                          # not readable as an ELF file: no variables to offer


def _firmware(options: dict[str, Any], root: Path, own: Path | None) -> tuple[Path | None, dict[str, Any]]:
    chosen = _file(root, options.get("firmware"))
    path, note = chosen or own, ""
    if chosen is not None and not chosen.is_file():
        fallback = _file(root, options.get("firmware_fallback"))
        if fallback is not None and fallback.is_file():
            path, note = fallback, f"{chosen.name} is not there: {fallback.name} runs in its place"
    info: dict[str, Any] = {"path": str(path or ""), "own": path is not None and own is not None and path == own, "note": note,
                            "exists": bool(path and path.is_file())}
    if not info["exists"]:
        return path, info
    machine = _machine(path)
    info.update(size=path.stat().st_size, changed=path.stat().st_mtime, kind="ELF" if machine is not None else path.suffix.lstrip(".").upper() or "file",
                cpu=_MACHINES.get(machine or 0, ""))
    meant = _machine(own) if own is not None and own.is_file() else None
    if machine is not None and meant is not None and machine != meant:
        info["wrong"] = (f"This program is for another processor ({_MACHINES.get(machine, f'type {machine}')}); "
                         f"this board runs {_MACHINES.get(meant, f'type {meant}')} programs")
    return path, info


# --- options -> form --------------------------------------------------------------------------------------------------

def _pin_name(chip: chips.Chip | None, block: str, pin: int) -> str:
    """PA5 of ("gpioPortA", 5), as long as the chip reads that name back as the same pin; else "gpioPortA 5"."""
    if chip is not None:
        tries = []
        letter = re.search(r"(?:port|gpio_?|pio|pt|^p)([a-z])$", block, re.I)
        number = re.search(r"(\d+)$", block)
        if letter:
            tries.append(f"P{letter[1].upper()}{pin}")
        if chip.peripherals.get(block, "").endswith("MSPM0_IOMUX"):
            tries.append(f"P{'ABC'[pin // 32]}{pin % 32}" if pin < 96 else "")
        if number:
            tries.append(f"P{number[1]}.{pin}")
        tries.append(f"GPIO{pin}")
        for name in filter(None, tries):
            try:
                if chip.pin(name) == (block, pin):
                    return name
            except ValueError:
                pass
    return f"{block} {pin}"


def _symbol_at(symbols: list[dict[str, Any]], address: int) -> str:
    for s in symbols:
        if s["address"] <= address < s["address"] + s["size"]:
            return s["name"] + (f"+{address - s['address']}" if address > s["address"] else "")
    return ""


def _whole(value: Any) -> int:
    return int(value, 0) if isinstance(value, str) else int(value)


def _short(signal: str, node: str) -> str:
    return signal.removeprefix(f"{node}.")


def _row(binding: dict[str, Any], node: str, chip: chips.Chip | None, symbols: list[dict[str, Any]]) -> dict[str, Any]:
    """One binding in the form's words; ``what`` is empty for one the form has no words for (it stays as it is)."""
    signal, prop, direction = str(binding.get("signal", "")), str(binding.get("property", "")), str(binding.get("direction", "input"))
    row: dict[str, Any] = {"signal": signal, "name": _short(signal, node), "label": str(binding.get("label") or ""),
                           "unit": str(binding.get("unit") or ""), "direction": direction, "what": "", "place": ""}
    row.update({key: binding[key] for key in _NUMBERS if binding.get(key) is not None})
    if binding.get("invert"):
        row["invert"] = True
    block = str(binding.get("object") or "sysbus").removeprefix("sysbus.")
    try:
        if prop == "quadrature":
            row["what"] = "hall_in" if binding.get("mode") == "hall" else "encoder_in"
            row["pins"] = [[str(o).removeprefix("sysbus."), _whole(p)] for o, p in binding["pins"]]
            row["place"] = ", ".join(_pin_name(chip, o, p) for o, p in row["pins"])
        elif prop == "adc" and not binding.get("counts_vref"):
            row.update(what="analog_in", place=f"{block} {_whole(binding['channel'])}")
            row["scale"] = float(binding.get("scale", 1.0)) / 1e6        # the form counts volts, Renode microvolts
        elif prop == "sysbus":
            address, symbol = _whole(binding["address"]), ""
            symbol = _symbol_at(symbols, address)
            width = 4 if binding.get("float32") else int(binding.get("width", 4))
            shape = next((k for k, (w, s) in FORMATS.items() if k != "float32" and w == width and s == bool(binding.get("signed"))), None)
            if shape is None and not binding.get("float32") or binding.get("mask"):
                raise KeyError("width")
            row.update(what="variable_out" if direction == "output" else "variable_in", place=symbol or f"0x{address:08X}",
                       address=address, format="float32" if binding.get("float32") else shape)
        else:
            row["what"] = next(k for k, w in emulations.WHATS.items() if (w["property"], w["direction"], w["where"]) == (prop, direction, "pin"))
            row["pins"] = [[block, _whole(binding["pin"])]]
            row["place"] = _pin_name(chip, *row["pins"][0])
    except (KeyError, StopIteration, TypeError, ValueError):
        row["what"] = ""
        row["place"] = " ".join(str(x) for x in (block, prop, *(f"{k} {binding[k]}" for k in ("pin", "channel", "address") if k in binding)))
    if row.get("scale") == 1:
        del row["scale"]
    return row


def _manifest(options: dict[str, Any], root: Path) -> tuple[Path | None, dict[str, Any], list[dict[str, Any]]]:
    """The bindings a file of its own holds (``bindings:``), each as an inline one is written."""
    path = _file(root, options.get("bindings"))
    if path is None or not path.is_file():
        return path, {}, []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for item in raw.get("bindings") or []:
        endpoint = dict(item.get("endpoint") or {})
        if str(endpoint.pop("adapter", raw.get("adapter", "renode"))) != "renode":
            continue
        entry = {**{k: v for k, v in item.items() if k != "endpoint"}, **endpoint}
        entry["direction"] = endpoint.get("direction", item.get("direction", "input"))
        out.append(entry)
    return path, raw, out


def _ports(chip: chips.Chip, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The chip's GPIO ports for the pin map: {block, title, first, pins: their names}. How many pins a port has is not in the
    platform files: the family's usual number, and as many more as the signals use. Which of them the package brings out is
    not known here."""
    most: dict[str, int] = {}
    for block, pin in (p for row in rows for p in row.get("pins") or []):
        most[block] = max(most.get(block, 0), pin)
    out = []
    for block in chip.names("gpio"):
        model = chip.peripherals.get(block, "")
        usual = 16 if "STM32" in model else 8 if re.search(r"AVR|PIC|MCS51|STM8|CH32V00", model) else 30 if block == "io_bank0" else 32
        count = max(usual, -(-(most.get(block, 0) + 1) // 8) * 8)
        part = 32 if model.endswith("MSPM0_IOMUX") else count          # its ports share one block, 32 pins each
        for first in range(0, count, part):
            names = [_pin_name(chip, block, k) for k in range(first, min(first + part, count))]
            title = re.sub(r"[ .]?\d+$", "", names[0])
            out.append({"block": block, "title": block if title in ("GPIO", "") else title, "first": first, "pins": names})
    return out


def look(body: dict[str, Any]) -> dict[str, Any]:
    """{firmware, chip, whats, formats, rows, file, consoles, symbols, findings} of a placed Renode part."""
    spec, root, node = dict(body["spec"]), Path(str(body.get("root") or ".")), str(body.get("node") or "")
    options = spec.get("options") or {}
    script, text = _script(spec, root)
    chip = _chip(script, text)
    own = _own_firmware(script, text)
    path, firmware = _firmware(options, root, own)
    symbols = _symbols(path)
    firmware["variables"] = len(symbols)
    rows = [_row(b, node, chip, symbols) for b in options.get("inline_bindings") or []]
    manifest, _, entries = _manifest(options, root)
    findings = []
    if script is None and options.get("launch", False):
        findings.append({"level": "error", "message": "No Renode script: choose one under Emulation, or take a board from the library"})
    elif script is not None and not script.is_file():
        findings.append({"level": "error", "message": f"The Renode script is not there: {script}"})
    if firmware["path"] and not firmware["exists"]:
        findings.append({"level": "error", "part": "firmware", "message": f"No such file: {firmware['path']}"})
    if firmware.get("wrong"):
        findings.append({"level": "error", "part": "firmware", "message": firmware["wrong"]})
    if firmware["note"]:
        findings.append({"level": "warning", "part": "firmware", "message": firmware["note"]})
    filed = [_row(b, node, chip, symbols) for b in entries]
    driven: dict[str, str] = {}
    for row in rows + filed:
        if row["direction"] == "input" and row["what"]:
            if row["place"] in driven:
                findings.append({"level": "warning", "part": row["signal"], "message": f"{row['place']} is driven by {driven[row['place']]} too"})
            driven.setdefault(row["place"], row["name"])
    return {"firmware": firmware, "script": str(script or ""), "whats": [{"id": k, **v} for k, v in emulations.WHATS.items()], "formats": list(FORMATS),
            "chip": None if chip is None else {"name": chip.platform.rsplit("/", 1)[-1], **{k: chip.names(k) for k in ("gpio", "adc", "uart", "can", "spi", "i2c")},
                                                 "ports": _ports(chip, rows + filed)},
            "rows": rows, "symbols": symbols[:MOST_SYMBOLS], "findings": findings,
            "file": None if manifest is None else {"path": str(manifest), "exists": manifest.is_file(), "rows": filed}}


# --- form -> options --------------------------------------------------------------------------------------------------

def _pin(chip: chips.Chip | None, text: str) -> tuple[str, int]:
    if chip is not None:
        return chip.pin(text)
    explicit = re.match(r"^(?:sysbus\.)?(\w+)[ .@:](\d+)$", text.strip())
    if not explicit:
        raise ValueError(f"{text!r}: the chip is not known here, so write the port and the pin: gpioPortA 5")
    return explicit[1], int(explicit[2])


def _place(row: dict[str, Any], chip: chips.Chip | None, symbols: list[dict[str, Any]]) -> dict[str, Any]:
    """Where a signal is, in Renode's words."""
    what, text = row["what"], str(row.get("place") or "").strip()
    where = emulations.WHATS[what]["where"]
    if not text:
        raise ValueError({"pin": "which pin? For example PA5", "pins": "which pins? For example PA0, PA1", "analog": "which analog input? For example adc1 5",
                          "address": "which variable? Its name, or an address such as 0x20000010"}[where])
    if where == "pin":
        block, pin = _pin(chip, text)
        return {"object": f"sysbus.{block}", "pin": pin}
    if where == "pins":
        pins = [[f"sysbus.{b}", p] for b, p in (_pin(chip, one) for one in re.split(r"\s*,\s*", text) if one)]
        wanted = (3,) if what == "hall_in" or row.get("index_every") else (2,)
        if len(pins) not in wanted:
            raise ValueError("three pins: U, V, W" if what == "hall_in" else "three pins: A, B, Z" if row.get("index_every") else "two pins: A, B")
        return {"object": "sysbus", "pins": pins, "mode": "hall" if what == "hall_in" else "quadrature"}
    if where == "analog":
        if chip is not None:
            converter, channel = chips.analog_input(chip, text)
        else:
            converter, channel = _pin(None, text)
        return {"object": f"sysbus.{converter}", "channel": int(channel)}
    if re.match(r"^(0x[0-9a-f]+|\d+)$", text, re.I):
        address = int(text, 0)
    else:
        wrong = emulations._symbol_ok(text, {s["name"]: s for s in symbols})
        if wrong:
            raise ValueError(wrong)
        base, offset = emulations._symbol(text)
        address = next(s["address"] for s in symbols if s["name"] == base) + offset
    shape = str(row.get("format") or "uint32")
    if shape not in FORMATS:
        raise ValueError(f"no number format {shape!r}")
    width, signed = FORMATS[shape]
    return {"object": "sysbus", "address": address, **({"float32": True} if shape == "float32" else {"width": width, **({"signed": True} if signed else {})})}


def _binding(row: dict[str, Any], was: dict[str, Any] | None, before: dict[str, Any] | None, node: str, chip, symbols) -> dict[str, Any]:
    if was is not None and all(row.get(k) == before.get(k) for k in {*row, *before} - {"key"}):
        return was
    what = str(row.get("what") or "")
    if before is not None and not before["what"]:          # one the form has no words for: only its texts
        if what:
            raise ValueError("this one is changed in the text (YAML)")
        entry = dict(was or {})
    else:
        if what not in emulations.WHATS:
            raise ValueError(f"no kind of signal {what!r}")
        moved = before is None or any(row.get(k) != before.get(k) for k in ("what", "place", "format", "index_every"))
        kind = emulations.WHATS[what]
        if before is not None and kind["direction"] != before["direction"]:
            raise ValueError("a signal keeps its direction: its wires depend on it. Remove it and add another")
        entry = {k: v for k, v in (was or {}).items() if not (moved and k in _PLACE)}
        entry.update(property=kind["property"], direction=kind["direction"])
        if moved:
            entry.update(_place(row, chip, symbols))
        for key in _NUMBERS:
            value = row.get(key)
            if value in (None, ""):
                entry.pop(key, None)
                continue
            try:
                entry[key] = int(value) if key in ("index_every", "max_edges") else float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{key}: {value!r} is not a number") from None
        if what == "analog_in":
            entry["scale"] = entry.get("scale", 1.0) * 1e6
            entry.setdefault("min", 0)
        if row.get("invert"):
            entry["invert"] = True
        elif "invert" in entry:
            entry["invert"] = False
        if before is None and kind["unit"] and not row.get("unit"):
            row = {**row, "unit": kind["unit"]}
    if was is None:
        name = str(row.get("name") or "").strip()
        if not _NAME.match(name):
            raise ValueError("its name: a letter first, then letters, digits and _")
        entry = {"signal": f"{node}.{name}", **entry}
    for key in ("label", "unit"):
        value = str(row.get(key) or "").strip()
        if value:
            entry[key] = value
        else:
            entry.pop(key, None)
    if was is None and "label" not in entry:
        entry["label"] = f"{row['name']} ({row['place']})"
    return entry


def apply(body: dict[str, Any]) -> dict[str, Any]:
    """The part's options with the form's signals and consoles: ``rows`` and ``consoles`` as :func:`look` gives them, each with
    ``key``, its place in the options as they are (None: a new one). One that is left out is removed."""
    spec, root, node = dict(body["spec"]), Path(str(body.get("root") or ".")), str(body.get("node") or "")
    options = copy.deepcopy(spec.get("options") or {})
    script, text = _script(spec, root)
    chip = _chip(script, text)
    path, _ = _firmware(options, root, _own_firmware(script, text))
    symbols = _symbols(path)
    taken = {str(b.get("signal")) for b in _manifest(options, root)[2]}
    if "rows" in body:
        old, new = list(options.get("inline_bindings") or []), []
        for row in body["rows"]:
            key = row.get("key")
            was = old[int(key)] if key is not None else None
            before = _row(was, node, chip, symbols) if was is not None else None
            try:
                entry = _binding(row, was, before, node, chip, symbols)
            except ValueError as error:
                called = before or row
                raise ValueError(f"{called.get('label') or called.get('name') or 'The new signal'}: {error}") from None
            # one signal both ways (read and written) is two bindings of it
            seen = (entry["signal"], entry["direction"]) if was is not None else entry["signal"]
            if seen in taken or (was is None and any(isinstance(t, tuple) and t[0] == entry["signal"] for t in taken)):
                raise ValueError(f"{node} has a signal {_short(entry['signal'], node)!r} already")
            taken.add(seen)
            new.append(entry)
        options["inline_bindings"] = new
        if not new:
            del options["inline_bindings"]
    if "consoles" in body:
        old, new, names = list(options.get("uarts") or []), [], set()
        for row in body["consoles"]:
            key, name, port = row.get("key"), str(row.get("name") or "").strip(), str(row.get("peripheral") or "").strip().removeprefix("sysbus.")
            if not _NAME.match(name):
                raise ValueError("A serial port needs a name: a letter first, then letters, digits and _")
            if name in names:
                raise ValueError(f"{node} has a serial port {name!r} already")
            if not re.match(r"^[A-Za-z_][\w.]*$", port):
                raise ValueError(f"{name}: which serial port of the chip? For example usart2")
            names.add(name)
            was = dict(old[int(key)]) if key is not None else {"name": name, "signal": f"{node}.{name}"}
            new.append({**was, "name": name, "peripheral": f"sysbus.{port}"})
        options["uarts"] = new
        if not new:
            del options["uarts"]
    return {"options": options}


def firmware(body: dict[str, Any]) -> dict[str, Any]:
    """The part's options with another program. A variable has another address in another program: the signals that are
    variables follow by name; ``lost`` are those the new program does not have."""
    spec, root, node = dict(body["spec"]), Path(str(body.get("root") or ".")), str(body.get("node") or "")
    options = copy.deepcopy(spec.get("options") or {})
    script, text = _script(spec, root)
    own = _own_firmware(script, text)
    before = _symbols(_firmware(options, root, own)[0])
    chosen = str(body.get("firmware") or "").strip()
    if chosen:
        from .parts import _relative
        options["firmware"] = _relative(chosen, root) if os.path.isabs(chosen) and str(root) != "." else chosen     # as a placed part has it
    else:
        options.pop("firmware", None)
    after = {s["name"]: s for s in _symbols(_firmware(options, root, own)[0])}
    moved, lost = [], []
    if after:                                              # no variables to be read (no file, a HEX file): nothing is known
        for entry in options.get("inline_bindings") or []:
            if entry.get("property") != "sysbus" or "address" not in entry:
                continue
            symbol = _symbol_at(before, _whole(entry["address"]))
            if not symbol:
                continue                                   # a register: it is where it was
            if emulations._symbol_ok(symbol, after):
                lost.append(_short(str(entry.get("signal")), node))
                continue
            base, offset = emulations._symbol(symbol)
            address = after[base]["address"] + offset
            if address != _whole(entry["address"]):
                entry["address"] = address
                moved.append(_short(str(entry.get("signal")), node))
    return {"options": options, "moved": moved, "lost": lost}


def detach(body: dict[str, Any]) -> dict[str, Any]:
    """The signals of the part's bindings file taken into the part, to be changed there; the file stays as it is."""
    spec, root = dict(body["spec"]), Path(str(body.get("root") or "."))
    options = copy.deepcopy(spec.get("options") or {})
    path, raw, entries = _manifest(options, root)
    if path is None or not path.is_file():
        raise ValueError(f"No such file: {path}" if path else "This part has no file of signals")
    options["inline_bindings"] = entries + list(options.get("inline_bindings") or [])
    if not options.get("machine") and raw.get("machine"):
        options["machine"] = raw["machine"]
    del options["bindings"]
    return {"options": options}
