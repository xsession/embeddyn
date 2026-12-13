"""Wokwi projects in the Lab: import ``diagram.json`` (+ ``wokwi.toml``) as a project, export a project back.

A Wokwi diagram is a pin-level circuit::

    {"version": 1, "author": "...", "editor": "wokwi",
     "parts": [{"type": "wokwi-arduino-uno", "id": "uno", "top": 0, "left": 0, "attrs": {}},
               {"type": "wokwi-led", "id": "led1", "top": -80, "left": 120, "attrs": {"color": "red"}}],
     "connections": [["uno:13", "r1:1", "green", ["v0"]], ["r1:2", "led1:A", "green", []],
                     ["led1:C", "uno:GND.1", "black", []]]}

The Lab works with signals, so the import traces the nets (a resistor passes a logic level through, a push
button joins its two sides when pressed) and turns what it understands into Lab parts:

* a board (Uno, Nano, Mega 2560, Pi Pico, ESP32 DevKit) -> the dev board, running in Renode with the firmware
  named in ``wokwi.toml`` (an Intel HEX is converted to an ELF the board loads);
* an LED between a board pin and GND (or the supply, active low) -> an LED instrument on a GPIO output binding;
* a push button / slide switch between a board pin and GND or the supply -> a switch on a GPIO input binding.

Everything else (resistors, sensors, displays the Lab cannot attach yet) is kept in ``metadata.wokwi`` with the
whole original diagram, so the export gives it back unchanged: export starts from the stored diagram, moves the
parts to their Lab positions, drops the ones deleted in the Lab and adds what was built in the Lab (boards, LEDs,
switches wired to board pins). :func:`import_project` and :func:`export_project` return a report of what was
mapped, kept and skipped.
"""
from __future__ import annotations

import copy
import json
import re
import struct
from pathlib import Path
from typing import Any

try:                                                   # Python 3.11+
    import tomllib
except ModuleNotFoundError:                            # pragma: no cover - 3.10
    try:
        import tomli as tomllib                        # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None                                 # type: ignore[assignment]

# --- boards -------------------------------------------------------------------------------------------------------

BOARDS = {                                             # Wokwi part type -> Lab dev board
    "wokwi-arduino-uno": "arduino_uno",
    "wokwi-arduino-nano": "arduino_nano",
    "wokwi-arduino-mega": "arduino_mega_2560",
    "wokwi-pi-pico": "raspberry_pi_pico",
    "board-pi-pico-w": "raspberry_pi_pico",
    "wokwi-esp32-devkit-v1": "ttgo_t_beam",
    "board-esp32-devkit-c-v4": "ttgo_t_beam",
}
EXPORT_TYPES = {"arduino_uno": "wokwi-arduino-uno", "arduino_nano": "wokwi-arduino-nano",
                "arduino_mega_2560": "wokwi-arduino-mega", "raspberry_pi_pico": "wokwi-pi-pico",
                "ttgo_t_beam": "wokwi-esp32-devkit-v1"}
BOARD_NOTES = {"ttgo_t_beam": "runs as the Lab's classic ESP32 board (LilyGO T-Beam); its firmware is a merged "
                              "4 MB flash image, Wi-Fi and Bluetooth are not emulated",
               "raspberry_pi_pico": "a Pico W runs as a Pico (no radio)"}
SCALE = 2.5        # Lab canvas units per Wokwi unit: Lab nodes are cards, much wider than Wokwi's part drawings
GROUND_PIN = {"raspberry_pi_pico": "GND.1", "ttgo_t_beam": "GND.1"}
SUPPLY_PIN = {"raspberry_pi_pico": "3V3", "ttgo_t_beam": "3V3"}
ELF_MACHINE = {"arduino_uno": (83, 5), "arduino_nano": (83, 5), "arduino_mega_2560": (83, 6)}  # (e_machine, flags)

_MEGA = {0: "PE0", 1: "PE1", 2: "PE4", 3: "PE5", 4: "PG5", 5: "PE3", 6: "PH3", 7: "PH4", 8: "PH5", 9: "PH6",
         10: "PB4", 11: "PB5", 12: "PB6", 13: "PB7", 14: "PJ1", 15: "PJ0", 16: "PH1", 17: "PH0", 18: "PD3",
         19: "PD2", 20: "PD1", 21: "PD0", 38: "PD7", 39: "PG2", 40: "PG1", 41: "PG0", 50: "PB3", 51: "PB2",
         52: "PB1", 53: "PB0"}
_MEGA.update({22 + k: f"PA{k}" for k in range(8)})
_MEGA.update({30 + k: f"PC{7 - k}" for k in range(8)})
_MEGA.update({42 + k: f"PL{7 - k}" for k in range(8)})
_MEGA.update({54 + k: f"PF{k}" for k in range(8)})     # A0-A7
_MEGA.update({62 + k: f"PK{k}" for k in range(8)})     # A8-A15


def _avr_port(code: str) -> tuple[str, int]:
    return f"port{code[1].lower()}", int(code[2])


def pin_location(board_id: str, pin: str) -> tuple[str, int] | None:
    """The GPIO (Renode peripheral, pin number) behind a Wokwi pin name of a board, or None (power, reset, ...)."""
    name = pin.split(".")[0].upper()
    if board_id in {"arduino_uno", "arduino_nano"}:
        number = _arduino_number(name, analog_base=14, analog_count=6)
        if number is None:
            return None
        if number < 8:
            return "portd", number
        if number < 14:
            return "portb", number - 8
        return "portc", number - 14
    if board_id == "arduino_mega_2560":
        number = _arduino_number(name, analog_base=54, analog_count=16)
        return _avr_port(_MEGA[number]) if number in _MEGA else None
    if board_id == "raspberry_pi_pico":
        found = re.fullmatch(r"GP(\d+)", name)
        return ("io_bank0", int(found[1])) if found and int(found[1]) <= 29 else None
    if board_id == "ttgo_t_beam":
        special = {"VP": 36, "VN": 39, "TX": 1, "TX0": 1, "RX": 3, "RX0": 3}
        if name in special:
            return "gpio", special[name]
        found = re.fullmatch(r"(?:D|GPIO|IO)?(\d+)", name)
        return ("gpio", int(found[1])) if found and int(found[1]) <= 39 else None
    return None


def _arduino_number(name: str, analog_base: int, analog_count: int) -> int | None:
    found = re.fullmatch(r"D?(\d+)", name)
    if found:
        return int(found[1]) if int(found[1]) < analog_base else None
    found = re.fullmatch(r"A(\d+)", name)
    if found and int(found[1]) < analog_count:
        return analog_base + int(found[1])
    return None


def pin_name(board_id: str, peripheral: str, pin: int) -> str | None:
    """The Wokwi pin name of a GPIO (inverse of :func:`pin_location`)."""
    for candidate in _pin_names(board_id):
        if pin_location(board_id, candidate) == (peripheral, pin):
            return candidate
    return None


def _pin_names(board_id: str) -> list[str]:
    if board_id in {"arduino_uno", "arduino_nano"}:
        return [str(n) for n in range(14)] + [f"A{n}" for n in range(6)]
    if board_id == "arduino_mega_2560":
        return [str(n) for n in range(54)] + [f"A{n}" for n in range(16)]
    if board_id == "raspberry_pi_pico":
        return [f"GP{n}" for n in range(29)]
    if board_id == "ttgo_t_beam":
        return [f"D{n}" for n in range(40)]
    return []


def _power(pin: str) -> str | None:
    """'gnd' / 'vcc' for a supply pin name of a board (GND.1, 5V, 3V3, VIN, ...)."""
    name = pin.split(".")[0].upper()
    if name in {"GND", "AGND"}:
        return "gnd"
    if name in {"5V", "3.3V", "3V3", "VIN", "VBUS", "VSYS", "IOREF", "VCC", "3V3_OUT"}:
        return "vcc"
    return None


# --- nets ---------------------------------------------------------------------------------------------------------

PASSIVE = {"wokwi-resistor"}                               # passes a logic level from pin 1 to pin 2
GROUND_PARTS = {"wokwi-gnd"}
SUPPLY_PARTS = {"wokwi-vcc"}
LED_COLORS = {"red": "#ff3b30", "green": "#34c759", "blue": "#0a84ff", "yellow": "#ffd60a", "orange": "#ff9f0a",
              "white": "#f5f5f5", "purple": "#bf5af2", "magenta": "#ff2d55", "cyan": "#64d2ff", "limegreen": "#a4f01e"}


class _Nets:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, key: str) -> str:
        self.parent.setdefault(key, key)
        while self.parent[key] != key:
            self.parent[key] = self.parent[self.parent[key]]
            key = self.parent[key]
        return key

    def join(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)


def _nets(diagram: dict[str, Any], boards: dict[str, str]) -> tuple[_Nets, dict[str, str]]:
    """Union of connected pins (wires, resistors, board supply pins); and each net's power kind."""
    nets = _Nets()
    types = {p.get("id"): p.get("type", "") for p in diagram.get("parts", [])}
    for connection in diagram.get("connections", []):
        if isinstance(connection, list) and len(connection) >= 2:
            nets.join(str(connection[0]), str(connection[1]))
    endpoints = {str(end) for c in diagram.get("connections", []) if isinstance(c, list) for end in c[:2]}
    for end in endpoints:
        part, _, pin = end.partition(":")
        if types.get(part) in PASSIVE:
            nets.join(f"{part}:1", f"{part}:2")
        if types.get(part, "").startswith("wokwi-pushbutton") and pin[:1] in "12":
            nets.join(f"{part}:{pin[0]}.l", f"{part}:{pin[0]}.r")
        if part in boards and _power(pin):
            nets.join(end, f"$power:{_power(pin)}")
        if types.get(part) in GROUND_PARTS:
            nets.join(end, "$power:gnd")
        if types.get(part) in SUPPLY_PARTS:
            nets.join(end, "$power:vcc")
    power = {}
    for kind in ("gnd", "vcc"):
        power[nets.find(f"$power:{kind}")] = kind
    return nets, power


def _board_pins(nets: _Nets, net: str, boards: dict[str, str]) -> list[tuple[str, str]]:
    """(board part id, pin name) of the GPIO pins on a net."""
    found = []
    for key in list(nets.parent):
        part, _, pin = key.partition(":")
        if part in boards and nets.find(key) == net and pin_location(boards[part], pin):
            found.append((part, pin))
    return sorted(found)


# --- import -------------------------------------------------------------------------------------------------------

def _node_id(wokwi_id: str, taken: set[str]) -> str:
    base = re.sub(r"[^A-Za-z0-9_]", "_", str(wokwi_id)) or "part"
    if not base[0].isalpha():
        base = "p_" + base
    base = base[:56]
    name, k = base, 2
    while name in taken:
        name, k = f"{base}_{k}", k + 1
    taken.add(name)
    return name


def read_toml(text: str) -> dict[str, Any]:
    if not text.strip():
        return {}
    if tomllib is None:                                 # pragma: no cover
        raise ValueError("reading wokwi.toml needs Python 3.11, or the tomli package")
    return dict(tomllib.loads(text).get("wokwi") or {})


def import_project(diagram: dict[str, Any] | str, toml_text: str = "", folder: Path | None = None,
                   name: str = "wokwi-project") -> dict[str, Any]:
    """A Lab project document (``raw``) from a Wokwi diagram, and a report.

    ``folder`` is where the diagram came from: firmware paths in ``wokwi.toml`` are relative to it, and the
    project's root (relative paths in the document) is that folder.
    """
    from .parts import instantiate_part
    if isinstance(diagram, str):
        diagram = json.loads(diagram)
    if not isinstance(diagram, dict) or not isinstance(diagram.get("parts"), list):
        raise ValueError("not a Wokwi diagram: no 'parts' list")
    folder = Path(folder or ".").resolve()
    settings = read_toml(toml_text)
    report: dict[str, list[str]] = {"mapped": [], "kept": [], "warnings": []}
    taken: set[str] = set()
    ids: dict[str, str] = {}                            # Wokwi part id -> Lab node id
    boards: dict[str, str] = {}                         # Wokwi part id -> dev board id
    instances: dict[str, Any] = {}
    signals: dict[str, Any] = {}
    gui_nodes: list[dict[str, Any]] = []
    layout: dict[str, list[float]] = {}

    def position(part: dict[str, Any]) -> list[float]:
        return [round(float(part.get("left", 0) or 0) * SCALE, 1), round(float(part.get("top", 0) or 0) * SCALE, 1)]

    firmware = _firmware(settings, folder, report)
    firmware_option = ""
    for part in diagram["parts"]:
        board_id = BOARDS.get(str(part.get("type")))
        if not board_id:
            continue
        node_id = _node_id(part["id"], taken)
        result = instantiate_part(f"devboard_{board_id}", node_id, folder, signals)
        spec = result["node"]["spec"]
        if firmware:
            spec["options"]["firmware"] = firmware_option = _firmware_for(board_id, firmware, folder, report)
        instances[node_id] = spec
        signals.update(result["signals"])
        ids[part["id"]], boards[part["id"]] = node_id, board_id
        layout[node_id] = position(part)
        for companion in result.get("companions", []):
            dx, dy = companion.pop("dx", 0), companion.pop("dy", 0)
            companion_id = _node_id(companion["id"], taken)
            companion["id"] = companion_id
            ports = companion.get("ports", [])
            gui_nodes.append({**{k: v for k, v in companion.items() if k != "ports"},
                              "ports": [{k: v for k, v in p.items() if k != "signal"} for p in ports],
                              "channels": {p["name"]: p["signal"] for p in ports if p.get("signal")}})
            layout[companion_id] = [layout[node_id][0] + dx, layout[node_id][1] + dy]
        note = BOARD_NOTES.get(board_id)
        report["mapped"].append(f"{part['id']} ({part['type']}) -> dev board {board_id} as {node_id}"
                                + (f": {note}" if note else ""))
    if not boards:
        report["warnings"].append("no board the Lab knows (Uno, Nano, Mega 2560, Pi Pico, ESP32 DevKit): only the "
                                  "diagram is kept")
    nets, power = _nets(diagram, boards)

    def binding(board_part: str, pin: str, direction: str, invert: bool, label: str) -> str:
        board_id, node_id = boards[board_part], ids[board_part]
        peripheral, number = pin_location(board_id, pin)  # type: ignore[misc]
        options = instances[node_id]["options"]
        existing = options.setdefault("inline_bindings", [])
        prop = "gpio_state" if direction == "output" else "gpio"
        for item in existing:
            if (item.get("object") == f"sysbus.{peripheral}" and item.get("pin") == number
                    and item.get("property") == prop and bool(item.get("invert")) == invert):
                return item["signal"]
        slug = re.sub(r"[^A-Za-z0-9_]", "_", pin.split(".")[0]).lower()
        signal = f"{node_id}.{'d' + slug if slug.isdigit() else slug}"
        if prop == "gpio_state" and any(item["signal"] == signal for item in existing):
            signal += "_out"
        existing.append({"signal": signal, "object": f"sysbus.{peripheral}", "property": prop, "pin": number,
                         "invert": invert, "direction": direction, "label": label})
        signals[signal] = {"domain": "firmware" if direction == "output" else "environment", "unit": "",
                           "initial": 0.0}
        return signal

    def net(end: str) -> str:
        return nets.find(end)

    for part in diagram["parts"]:
        kind, wid = str(part.get("type")), part.get("id")
        if kind in BOARDS:
            continue
        attrs = part.get("attrs") or {}
        if kind == "wokwi-led":
            anode, cathode = net(f"{wid}:A"), net(f"{wid}:C")
            on_anode = _board_pins(nets, anode, boards)
            on_cathode = _board_pins(nets, cathode, boards)
            if on_anode and power.get(cathode) != "vcc":
                (board_part, pin), invert = on_anode[0], False
            elif on_cathode and power.get(anode) == "vcc":
                (board_part, pin), invert = on_cathode[0], True
            else:
                report["kept"].append(f"{wid} (LED): not between a board pin and GND/supply")
                continue
            if power.get(cathode if not invert else anode) is None:
                report["warnings"].append(f"{wid}: its other leg goes to no supply; taken as lit when the pin is "
                                          f"{'low' if invert else 'high'}")
            node_id = _node_id(wid, taken)
            color = LED_COLORS.get(str(attrs.get("color", "red")).lower(), str(attrs.get("color") or "#ff3b30"))
            signal = binding(board_part, pin, "output", invert, f"{pin} ({wid})")
            gui_nodes.append({"id": node_id, "kind": "instrument", "part": "led", "label": f"{wid} ({pin})",
                              "icon": "led", "settings": {"threshold": 0.5, "color": color},
                              "ports": [{"name": "A", "direction": "in", "unit": ""}], "channels": {"A": signal}})
            layout[node_id] = position(part)
            ids[wid] = node_id
            report["mapped"].append(f"{wid} (LED) -> LED on {ids[board_part]} pin {pin}"
                                    + (" (active low)" if invert else ""))
        elif kind.startswith("wokwi-pushbutton") or kind == "wokwi-slide-switch":
            momentary = kind != "wokwi-slide-switch"
            sides = (("1.l", "2.l") if momentary else ("2", "3"))
            first, second = net(f"{wid}:{sides[0]}"), net(f"{wid}:{sides[1]}")
            pins_first, pins_second = _board_pins(nets, first, boards), _board_pins(nets, second, boards)
            if pins_first and not pins_second:
                (board_part, pin), other = pins_first[0], second
            elif pins_second and not pins_first:
                (board_part, pin), other = pins_second[0], first
            else:
                report["kept"].append(f"{wid} ({kind}): not between one board pin and GND/supply")
                continue
            invert = power.get(other) != "vcc"           # to GND (INPUT_PULLUP): pressed reads low
            if power.get(other) is None:
                report["warnings"].append(f"{wid}: its other side goes to no supply; taken as pulling the pin low")
            node_id = _node_id(wid, taken)
            signal = binding(board_part, pin, "input", invert, f"{pin} ({wid})")
            gui_nodes.append({"id": node_id, "kind": "source", "part": "switch", "label": f"{wid} ({pin})",
                              "icon": "switch",
                              "settings": {"off": 0.0, "on": 1.0, "value": 0.0, "momentary": momentary, "unit": ""},
                              "ports": [{"name": "value", "direction": "out", "unit": ""}],
                              "channels": {"value": signal}})
            layout[node_id] = position(part)
            ids[wid] = node_id
            report["mapped"].append(f"{wid} ({'push button' if momentary else 'slide switch'}) -> switch on "
                                    f"{ids[board_part]} pin {pin}" + (" (pulls low)" if invert else " (pulls high)"))
        elif kind in PASSIVE or kind in GROUND_PARTS or kind in SUPPLY_PARTS:
            report["kept"].append(f"{wid} ({kind}): passive, kept for the export")
        else:
            report["kept"].append(f"{wid} ({kind}): no Lab model yet, kept for the export")
    raw = {
        "name": re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-") or "wokwi-project",
        "step_seconds": 0.001,
        "duration_seconds": 10.0,
        "instances": instances,
        "signals": signals,
        "metadata": {
            "description": f"Imported from a Wokwi project ({len(diagram['parts'])} parts).",
            "wokwi": {"diagram": diagram, "toml": settings, "ids": {v: k for k, v in ids.items()},
                      "folder": str(folder), "firmware": firmware_option},
            "gui": {"layout": layout, "nodes": gui_nodes},
        },
    }
    return {"raw": raw, "report": report}


def _firmware(settings: dict[str, Any], folder: Path, report: dict[str, list[str]]) -> Path | None:
    for key in ("elf", "firmware"):
        value = settings.get(key)
        if value:
            path = (folder / str(value)).resolve()
            if path.is_file():
                return path
            report["warnings"].append(f"wokwi.toml {key} = {value}: no such file under {folder}; build it, then "
                                      "choose it in the board's inspector")
    return None


def _firmware_for(board_id: str, firmware: Path, folder: Path, report: dict[str, list[str]]) -> str:
    """The path the board loads: an Intel HEX becomes an ELF for the AVR boards."""
    target = firmware
    if firmware.suffix.lower() == ".hex" and board_id in ELF_MACHINE:
        target = folder / ".embeddyn" / "wokwi" / f"{firmware.stem}.elf"
        machine, flags = ELF_MACHINE[board_id]
        hex_to_elf(firmware, target, machine, flags)
        report["mapped"].append(f"firmware {firmware.name} -> {target.relative_to(folder).as_posix()} (HEX converted to ELF)")
    elif firmware.suffix.lower() == ".uf2":
        report["warnings"].append(f"{firmware.name}: the Lab loads ELF files; point wokwi.toml's elf at the build's "
                                  ".elf")
    try:
        return target.relative_to(folder).as_posix()
    except ValueError:
        return str(target)


# --- firmware -----------------------------------------------------------------------------------------------------

def read_hex(text: str) -> list[tuple[int, bytes]]:
    """Contiguous (address, data) segments of an Intel HEX file."""
    chunks: dict[int, int] = {}
    base = 0
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            raise ValueError(f"Intel HEX line {number}: no ':'")
        record = bytes.fromhex(line[1:])
        if sum(record) & 0xFF:
            raise ValueError(f"Intel HEX line {number}: bad checksum")
        count, address, kind, data = record[0], (record[1] << 8) | record[2], record[3], record[4:4 + record[0]]
        if kind == 0:
            for k, value in enumerate(data):
                chunks[base + address + k] = value
        elif kind == 1:
            break
        elif kind == 2:
            base = int.from_bytes(data, "big") << 4
        elif kind == 4:
            base = int.from_bytes(data, "big") << 16
    segments: list[tuple[int, bytearray]] = []
    for address in sorted(chunks):
        if segments and segments[-1][0] + len(segments[-1][1]) == address:
            segments[-1][1].append(chunks[address])
        else:
            segments.append((address, bytearray([chunks[address]])))
    return [(address, bytes(data)) for address, data in segments]


def hex_to_elf(source: Path, target: Path, machine: int, flags: int = 0, entry: int = 0) -> Path:
    """An ELF32 (little endian, executable) with one loadable segment per contiguous HEX block."""
    segments = read_hex(Path(source).read_text(encoding="ascii", errors="replace"))
    if not segments:
        raise ValueError(f"{source}: no data")
    header, phentsize = 52, 32
    offset = header + phentsize * len(segments)
    program, body = b"", b""
    for address, data in segments:
        program += struct.pack("<IIIIIIII", 1, offset + len(body), address, address, len(data), len(data), 5, 1)
        body += data
    ident = b"\x7fELF" + bytes([1, 1, 1, 0]) + bytes(8)
    elf = ident + struct.pack("<HHIIIIIHHHHHH", 2, machine, 1, entry, header, 0, flags, header, phentsize,
                              len(segments), 40, 0, 0)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(elf + program + body)
    return target


# --- export -------------------------------------------------------------------------------------------------------

def export_project(graph: dict[str, Any], folder: Path | None = None) -> dict[str, Any]:
    """A Wokwi diagram (and wokwi.toml text) for a Lab graph, and a report. ``folder`` is where they will be
    written: the firmware path in wokwi.toml is relative to it."""
    report: dict[str, list[str]] = {"mapped": [], "kept": [], "warnings": []}
    metadata = ((graph.get("extra") or {}).get("metadata") or {})
    stored = copy.deepcopy((metadata.get("wokwi") or {}).get("diagram") or {})
    node_of = dict((metadata.get("wokwi") or {}).get("ids") or {})          # Lab node id -> Wokwi part id
    diagram = {"version": 1, "author": stored.get("author", "embeddyn Lab"), "editor": "wokwi",
               "parts": [], "connections": [], **{k: v for k, v in stored.items()
                                                 if k not in {"version", "author", "editor", "parts", "connections"}}}
    nodes = {node["id"]: node for node in graph.get("nodes") or []}
    wokwi_of = {wid: nid for nid, wid in node_of.items()}                     # Wokwi id -> Lab node id
    removed = {wid for wid, nid in wokwi_of.items() if nid not in nodes}
    for part in stored.get("parts", []):
        wid = part.get("id")
        if wid in removed:
            report["warnings"].append(f"{wid} ({part.get('type')}): deleted in the Lab, left out")
            continue
        part = dict(part)
        node = nodes.get(wokwi_of.get(wid, ""))
        if node is not None:
            part["left"], part["top"] = _wokwi_position(node)
        diagram["parts"].append(part)
    for connection in stored.get("connections", []):
        ends = [str(end).partition(":")[0] for end in connection[:2]]
        if not any(end in removed for end in ends):
            diagram["connections"].append(connection)
    if stored:
        report["kept"].append(f"{len(diagram['parts'])} parts and {len(diagram['connections'])} connections of the "
                              "imported diagram")

    # boards and their GPIO bindings
    used = {part["id"] for part in diagram["parts"]}
    board_parts: dict[str, tuple[str, str]] = {}      # Lab node id -> (Wokwi id, dev board id)
    gpio: dict[str, tuple[str, str, bool, str]] = {}  # signal -> (node id, pin name, invert, direction)
    for node in nodes.values():
        options = (node.get("spec") or {}).get("options") or {}
        board_id = options.get("board")
        if node.get("kind") != "instance" or options.get("backend") != "renode" or not board_id:
            continue
        if board_id not in EXPORT_TYPES:
            report["warnings"].append(f"{node['id']}: Wokwi has no {board_id} board, left out")
            continue
        wid = node_of.get(node["id"])
        if wid is None:
            wid = _wokwi_id(node["id"], used)
            node_of[node["id"]] = wid
            left, top = _wokwi_position(node)
            diagram["parts"].append({"type": EXPORT_TYPES[board_id], "id": wid, "top": top, "left": left, "attrs": {}})
            report["mapped"].append(f"{node['id']} -> {EXPORT_TYPES[board_id]} {wid}")
        board_parts[node["id"]] = (wid, board_id)
        for item in options.get("inline_bindings") or []:
            peripheral = str(item.get("object", "")).removeprefix("sysbus.")
            if item.get("property") not in {"gpio", "gpio_state"} or item.get("pin") is None:
                continue
            name = pin_name(board_id, peripheral, int(item["pin"]))
            if name:
                gpio[item["signal"]] = (node["id"], name, bool(item.get("invert")), item.get("direction", ""))
        _toml_firmware(options, graph, folder, report, diagram, metadata.get("wokwi") or {})

    # LEDs and switches built in the Lab (not a board's own LEDs and buttons: the Wokwi board has them)
    from ..devboards import board as devboard
    builtin = {f"{nid}.{item.name}" for nid, (_wid, bid) in board_parts.items()
               for item in (*devboard(bid).leds, *devboard(bid).buttons)}
    for node in nodes.values():
        if node["id"] in node_of or node.get("part") not in {"led", "switch"}:
            continue
        signal = next((p.get("signal") for p in node.get("ports") or [] if p.get("signal")), None)
        if signal not in gpio or signal in builtin:
            continue
        board_node, pin, invert, _direction = gpio[signal]
        board_wid, board_id = board_parts[board_node]
        ground = f"{board_wid}:{GROUND_PIN.get(board_id, 'GND.1')}"
        supply = f"{board_wid}:{SUPPLY_PIN.get(board_id, '5V')}"
        wid = _wokwi_id(node["id"], used)
        x, y = _wokwi_position(node)
        if node["part"] == "led":
            color = _color_name(str((node.get("settings") or {}).get("color", "#ff3b30")))
            diagram["parts"].append({"type": "wokwi-led", "id": wid, "top": y, "left": x, "attrs": {"color": color}})
            pin_end = f"{board_wid}:{pin}"
            diagram["connections"] += ([[supply, f"{wid}:A", "red", []], [f"{wid}:C", pin_end, "green", []]] if invert
                                       else [[pin_end, f"{wid}:A", "green", []], [f"{wid}:C", ground, "black", []]])
        else:
            momentary = bool((node.get("settings") or {}).get("momentary", True))
            kind = "wokwi-pushbutton" if momentary else "wokwi-slide-switch"
            diagram["parts"].append({"type": kind, "id": wid, "top": y, "left": x, "attrs": {}})
            a, b = ("1.l", "2.l") if momentary else ("2", "3")
            diagram["connections"] += [[f"{board_wid}:{pin}", f"{wid}:{a}", "green", []],
                                       [f"{wid}:{b}", ground if invert else supply, "black" if invert else "red", []]]
        report["mapped"].append(f"{node['id']} -> {diagram['parts'][-1]['type']} {wid} on {board_wid}:{pin}")
    toml = diagram.pop("_toml", None)
    for node in nodes.values():
        if node.get("kind") in {"instrument", "source", "scene", "component"} and node["id"] not in node_of \
                and node.get("part") not in {"led", "switch", "serial_monitor", "display"}:
            report["warnings"].append(f"{node['id']} ({node.get('part')}): no Wokwi part, left out")
    return {"diagram": diagram, "toml": toml or "", "report": report}


def _toml_firmware(options: dict[str, Any], graph: dict[str, Any], folder: Path | None,
                   report: dict[str, list[str]], diagram: dict[str, Any], imported: dict[str, Any]) -> None:
    firmware = str(options.get("firmware") or "")
    if not firmware or diagram.get("_toml"):
        return
    if imported.get("toml") and imported.get("firmware") == firmware:
        # unchanged since the import: the project's own wokwi.toml, its paths moved to the export folder
        source = Path(imported.get("folder") or graph.get("root") or ".")
        lines = ["[wokwi]"]
        for key, value in imported["toml"].items():
            if isinstance(value, str) and key in {"firmware", "elf"}:
                value = _rebase(source / value, folder)
            lines.append(f"{key} = {json.dumps(value) if not isinstance(value, str) else repr(value)}")
        diagram["_toml"] = "\n".join(lines) + "\n"
        report["mapped"].append("wokwi.toml: the imported settings")
        return
    path = Path(firmware)
    if not path.is_absolute():
        path = Path(graph.get("root") or ".") / path
    path = path.resolve()
    shown = str(path)
    if folder is not None:
        try:
            shown = Path(_relpath(path, Path(folder).resolve())).as_posix()
        except ValueError:
            pass
    lines = ["[wokwi]", "version = 1", f"firmware = '{shown}'"]
    if path.suffix.lower() == ".elf":
        lines.append(f"elf = '{shown}'")
    diagram["_toml"] = "\n".join(lines) + "\n"
    report["mapped"].append(f"wokwi.toml: firmware {shown}")


def _rebase(path: Path, folder: Path | None) -> str:
    path = Path(path).resolve()
    if folder is None:
        return str(path)
    return Path(_relpath(path, Path(folder).resolve())).as_posix()


def _relpath(path: Path, start: Path) -> str:
    import os
    return os.path.relpath(path, start)


def _wokwi_position(node: dict[str, Any]) -> tuple[float, float]:
    def value(key: str) -> float:
        number = round(float(node.get(key, 0) or 0) / SCALE, 1)
        return int(number) if number == int(number) else number
    return value("x"), value("y")


def _wokwi_id(node_id: str, used: set[str]) -> str:
    name, k = node_id, 2
    while name in used:
        name, k = f"{node_id}{k}", k + 1
    used.add(name)
    return name


def _color_name(value: str) -> str:
    value = value.lower()
    for name, code in LED_COLORS.items():
        if code == value:
            return name
    try:
        r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        return "red"
    return min(LED_COLORS, key=lambda name: sum((int(LED_COLORS[name][i:i + 2], 16) - c) ** 2
                                                 for i, c in zip((1, 3, 5), (r, g, b))))


# --- files --------------------------------------------------------------------------------------------------------

def read_folder(path: Path) -> tuple[dict[str, Any], str, Path]:
    """diagram.json and wokwi.toml from a project folder (or the path of its diagram.json)."""
    path = Path(path).expanduser().resolve()
    diagram_path = path / "diagram.json" if path.is_dir() else path
    if not diagram_path.is_file():
        raise FileNotFoundError(f"no diagram.json at {path}")
    toml_path = diagram_path.parent / "wokwi.toml"
    toml = toml_path.read_text(encoding="utf-8") if toml_path.is_file() else ""
    return json.loads(diagram_path.read_text(encoding="utf-8")), toml, diagram_path.parent


def write_folder(folder: Path, exported: dict[str, Any]) -> list[str]:
    folder = Path(folder).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    written = [folder / "diagram.json"]
    written[0].write_text(json.dumps(exported["diagram"], indent=2) + "\n", encoding="utf-8")
    if exported.get("toml"):
        (folder / "wokwi.toml").write_text(exported["toml"], encoding="utf-8")
        written.append(folder / "wokwi.toml")
    return [str(p) for p in written]
