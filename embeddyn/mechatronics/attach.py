"""What a placed firmware part has on its buses besides what its Renode script makes: ``attached`` in its options.

    attached:
    - {kind: can, controller: can1, name: can1Bridge}                # the chip's CAN controller on a bus of the project
    - {kind: chip, name: bme, chip: BME280, bus: i2c1, address: 0x76}  # any chip of boardkit/sensors.json
    - {kind: chip, name: probe, chip: MAX6675, bus: spi1, cs: PA4}

The Renode adapter adds them right after the script, before the first step, so the script and the board stay as they are.
``serial`` in the options puts serial ports on lines shared with other boards: see :func:`serial_lines`.
A chip's physical values (temperature, acceleration...) are inputs: slot i of a PropertyFeed at :data:`FEED_BASE`."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

FEED_BASE = 0xF0F00000                                     # next to the boards' own (devboards.py)
SERIAL_BASE, SERIAL_SIZE = 0xF0F10000, 0x1000              # one window per serial port on a line (SerialLine.cs)
BAUD = 115200
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


class AttachError(ValueError):
    pass


# --- what the script makes --------------------------------------------------------------------------------------------

def read_script(path: Path, seen: frozenset[Path] = frozenset()) -> str:
    """A .resc with the scripts it includes in their places; $ORIGIN written out."""
    path = Path(os.path.normpath(path))
    if path in seen or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace").replace("$ORIGIN", str(path.parent))
    return re.sub(r"(?m)^\s*(?:include|i)\s+@?(\S+\.resc)\s*$", lambda m: read_script(Path(m[1]), seen | {path}), text)


def script_of(path: Path | None, machine: str | None = None) -> str:
    """The part of a script that makes one machine (a script can make several)."""
    if path is None:
        return ""
    text = read_script(path)
    pieces = re.split(r'(?m)^\s*mach\s+create\s+"?([\w.-]+)"?.*$', text)
    if len(pieces) > 3:                                    # [before, name, text, name, text...]
        named = dict(zip(pieces[1::2], pieces[2::2]))
        if machine in named:
            return named[machine]
    return text


def entries_of(text: str) -> tuple[str, dict[str, tuple[str, str]]]:
    """(the platform's name, name -> (model, where it is registered)) of every platform file and line the script loads."""
    from .boardkit import chips
    root = chips.platforms_root()
    platform, found = "", {}
    for name in re.findall(r"(?m)^\s*machine\s+LoadPlatformDescription\s+@?(\S+)", text):
        if not os.path.isabs(name) and root is None:
            continue
        path = Path(os.path.normpath(name)) if os.path.isabs(name) else root / name.removeprefix("platforms/")
        more = chips.entries(path, root or path.parent)
        if more:
            platform = platform or (path.stem if os.path.isabs(name) else name.removeprefix("platforms/").removesuffix(".repl"))
            found.update(more)
    for line in re.findall(r'(?m)^\s*machine\s+LoadPlatformDescriptionFromString\s+"([^"]+)"', text):
        single = re.match(r"^\s*(\w+)\s*:\s*([\w.]+)\s*@\s*([^{]+)", line)
        if single:
            found[single[1]] = (single[2], single[3].strip())
    return platform, found


def chip_of(text: str):
    """What the script's machine has, as boardkit's Chip; None when no platform file can be read."""
    from .boardkit import chips
    platform, found = entries_of(text)
    return chips.Chip(platform, {name: model for name, (model, _) in found.items()}) if found else None


def on_buses(text: str) -> list[dict[str, Any]]:
    """The devices the script itself has on the chip's I2C and SPI: {name, model, bus, address}."""
    chip = chip_of(text)
    if chip is None:
        return []
    buses = {*chip.names("i2c"), *chip.names("spi")}
    out = []
    for name, (model, where) in entries_of(text)[1].items():
        place = re.match(r"^(\w+)\s*(0x[0-9A-Fa-f]+|-?\d+)?", where)
        if place and place[1] in buses:
            out.append({"name": name, "model": model, "bus": place[1], "address": int(place[2], 0) if place[2] else None})
    return out


def bridged(text: str) -> dict[str, str]:
    """CAN controller -> the external bridge the script puts on the same hub."""
    hubs: dict[str, list[str]] = {}
    for name, hub in re.findall(r"(?m)^\s*connector\s+Connect\s+(?:sysbus\.)?(\w+)\s+(\w+)", text):
        hubs.setdefault(hub, []).append(name)
    models = {name: model for name, (model, _) in entries_of(text)[1].items()}
    out = {}
    for names in hubs.values():
        outside = next((n for n in names if models.get(n, "").endswith("CANExternalControlBus")), None)
        out.update({n: outside for n in names if outside and n != outside})
    return out


# --- what is added ----------------------------------------------------------------------------------------------------

def _part(item: dict[str, Any]) -> dict[str, Any]:
    pins = {"bus": str(item.get("bus") or ""), **({"cs": str(item["cs"])} if item.get("cs") else {})}
    return {"id": item["name"], "kind": "sensor", "chip": item.get("chip"), "pins": pins,
            **({"address": str(item["address"])} if item.get("address") not in (None, "") else {})}


def build(attached: list[dict[str, Any]], script: str) -> dict[str, Any]:
    """{text: the platform description, commands: monitor lines after it, values: [{of, name, path, unit, value, min, max}]}.
    AttachError names what does not fit."""
    from .boardkit import kinds, sensors, spec
    if not attached:
        return {"text": "", "commands": [], "values": []}
    chip = chip_of(script)
    if chip is None:
        raise AttachError("What chip this is cannot be read from its Renode script, so nothing can be put on its buses")
    there, present, names = entries_of(script)[1], on_buses(script), set()
    wiring, text, commands = kinds.Wiring(chip), [], []
    for item in attached:
        name = str(item.get("name") or "")
        if not _NAME.match(name):
            raise AttachError(f"{name or 'A device'}: its name is a letter first, then letters, digits and _")
        if name in names or name in there:
            raise AttachError(f"There is something called {name!r} on this board already")
        names.add(name)
        if item.get("kind") == "can":
            controller = str(item.get("controller") or "")
            if controller not in chip.names("can"):
                raise AttachError(f"The chip has no CAN controller {controller!r} (it has {', '.join(chip.names('can')) or 'none'})")
            text.append(f"{name}: CAN.CANExternalControlBus @ sysbus")
            commands += [f'emulation CreateCANHub "{name}Hub"', f"connector Connect sysbus.{controller} {name}Hub", f"connector Connect sysbus.{name} {name}Hub"]
            continue
        if item.get("kind") != "chip" or item.get("chip") not in sensors.table():
            raise AttachError(f"{name}: no model of a chip {item.get('chip')!r}")
        known = sensors.table()[item["chip"]]
        part = kinds.PartView(_part(item), kinds.KINDS["sensor"], chip)
        kind = "i2c" if re.search("i2c|twi", str(item.get("bus")), re.I) or chip.peripherals.get(str(item.get("bus"))) and item["bus"] in chip.names("i2c") else "spi"
        if kind not in known["buses"]:
            raise AttachError(f"{name}: the {item['chip']} is not made for {kind.upper()}")
        try:
            bus = part.bus(kind)
            if kind == "i2c":
                address = int(str(item.get("address") or known["address"] or ""), 0)
                if not 0x03 <= address <= 0x77:
                    raise AttachError(f"{name}: an I2C address is from 0x03 to 0x77")
                other = next((d["name"] for d in present if d["bus"] == bus and d["address"] == address), None)
                if other:
                    raise AttachError(f"{name}: {other} has the address 0x{address:02X} on {bus} already. Give one of them another")
                present.append({"name": name, "bus": bus, "address": address})
            elif any(d["bus"] == bus and d["name"] not in names for d in present):
                raise AttachError(f"{name}: {bus} is taken by {next(d['name'] for d in present if d['bus'] == bus)}, from the board's own script")
            wiring_kind = kinds.KINDS["sensor"].build
            wiring_kind(wiring, part)
        except AttachError:
            raise
        except ValueError as error:
            message = str(error)
            raise AttachError(f"{name}: which I2C address? For example 0x48" if "invalid literal" in message else message if message.startswith(name) else f"{name}: {message}") from None
    try:
        models, paths = spec._models(wiring)
    except ValueError as error:
        raise AttachError(str(error)) from None
    values = []
    for knob in wiring.knobs:
        target = re.match(r"^set <(\w+)>\.(.+)$", knob.target)
        owner = target[1]
        values.append({"of": owner, "name": knob.name.removeprefix(f"{owner}_"), "path": f"{paths[owner]}.{target[2]}", "unit": knob.unit,
                       "value": knob.initial, "min": knob.minimum, "max": knob.maximum})
    if models:
        text.append(models)
    if values:
        text.append(f"attachedFeed: Miscellaneous.PropertyFeed @ sysbus 0x{FEED_BASE:08X}\n    targets: \"{', '.join(v['path'] for v in values)}\"")
    return {"text": "\n\n".join(text) + "\n", "commands": commands, "values": values}


def serial_lines(serial: list[dict[str, Any]], script: str) -> str:
    """The platform description that puts serial ports on lines of the project (SerialLine.cs), entry k at SERIAL_BASE + k windows.

        serial:
        - {port: usart1, publish: serial, subscribe: serial, name: n1, baud: 115200}

    What the port sends goes out on ``publish``; what others put on the ``subscribe`` topics comes in on its RX."""
    chip, there, ports, text = chip_of(script), entries_of(script)[1], set(), []
    for index, item in enumerate(serial):
        port = str(item.get("port") or "").removeprefix("sysbus.")
        if chip is not None and port not in chip.names("uart"):
            raise AttachError(f"The chip has no serial port {port!r} (it has {', '.join(chip.names('uart')) or 'none'})")
        if not _NAME.match(port):
            raise AttachError(f"{port or 'A serial line'}: which serial port of the chip? For example usart2")
        if port in ports:
            raise AttachError(f"{port} is on a serial line already")
        ports.add(port)
        try:
            baud = int(item.get("baud") or BAUD)
        except (TypeError, ValueError):
            baud = 0
        if not 50 <= baud <= 20_000_000:
            raise AttachError(f"{port}: the speed is a whole number of bits per second, for example 115200")
        name = f"serialLine{index}"
        if name in there:
            raise AttachError(f"There is something called {name!r} on this board already")
        text.append(f"{name}: UART.EmbeddynSerialLine @ sysbus 0x{SERIAL_BASE + index * SERIAL_SIZE:08X}\n    uart: {port}\n    baud: {baud}")
    return "\n\n".join(text) + "\n"


def serial_commands(serial: list[dict[str, Any]], script: Path, machine: str | None, folder: Path) -> str:
    """Monitor commands for the Renode adapter, as :func:`commands`."""
    text = serial_lines(serial, script_of(script, machine))
    model, path = folder / "SerialLine.cs", folder / "serial.repl"         # copied: the monitor takes no path with a space
    model.write_text((Path(__file__).parent / "peripherals" / "SerialLine.cs").read_text(encoding="utf-8"), encoding="utf-8")
    path.write_text(text, encoding="utf-8")
    return "; ".join([f"include @{model}", *([f'mach set "{machine}"'] if machine else []), f"machine LoadPlatformDescription @{path}"])


def commands(attached: list[dict[str, Any]], script: Path, machine: str | None, folder: Path) -> str:
    """Monitor commands for the Renode adapter; the description goes into ``folder``."""
    made = build(attached, script_of(script, machine))
    path = folder / "attached.repl"
    path.write_text(made["text"], encoding="utf-8")
    return "; ".join([*([f'mach set "{machine}"'] if machine else []), f"machine LoadPlatformDescription @{path}", *made["commands"]])
