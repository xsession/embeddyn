"""The bill of materials of a Lab project, and the board connectors a harness plugs into.

The parts store and the BOM live in RouteCore (``externals/route_core``: the ``part``, ``bom_assembly`` and
``bom_line`` tables of its application database, ``/api/parts`` and ``/api/bom``). This module only says what a Lab
project is made of, as BOM lines of origin ``embeddyn``; :mod:`.gui.harness` sends them, and RouteCore adds the lines
of the harness (origin ``harness``: plugs, crimp contacts, wire by length) to the same assembly.

What a project is made of:

* a dev board from the list (``devboards.BOARDS``): one line, the board as it is bought;
* your own board (a ``board.yaml``, boardkit): its PCB, its microcontroller, each part on it (with its chip, or its
  ``mpn``/``manufacturer`` when the part gives them) and each of its ``connectors``;
* a display module (``+ Display…``): the module with its controller chip;
* any other node whose settings or spec carry ``bom: {mpn, manufacturer, description, package, quantity}``.

Simulation-only nodes (plants, sources, instruments, buses) are not parts and are left out.

Every line links back: ``{"label", "app": "embeddyn", "ws", "node", "board", "display"}``; the Lab opens such a link
in the right workspace (``harness.js``), and RouteCore shows it on the harness's components.

Board connectors are a list in ``board.yaml`` (``at``: their middle on the board, for RouteCore's 3-D bench)::

    connectors:
      - {id: J1, label: CAN, mpn: B4B-PH-K-S, manufacturer: JST, pins: {1: 3V3, 2: CANH, 3: CANL, 4: GND}}

``mpn`` is the part on the board (a header of RouteCore's catalogue); a pin's value is one of the board's signals
(a part id or a microcontroller pin, as in ``parts``) or a net name such as GND.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# who makes a chip, by the start of its part number (the common families embeddyn emulates)
MAKERS = (
    ("STM32", "STMicroelectronics"), ("STM8", "STMicroelectronics"), ("LIS", "STMicroelectronics"), ("LSM", "STMicroelectronics"),
    ("VL53", "STMicroelectronics"), ("ATMEGA", "Microchip"), ("ATTINY", "Microchip"), ("ATSAM", "Microchip"), ("SAM", "Microchip"),
    ("PIC", "Microchip"), ("DSPIC", "Microchip"), ("MCP", "Microchip"), ("AT25", "Microchip"), ("AT89", "Microchip"),
    ("NRF", "Nordic Semiconductor"), ("ESP32", "Espressif"), ("ESP8266", "Espressif"), ("RP2040", "Raspberry Pi"), ("RP2350", "Raspberry Pi"),
    ("TMS320", "Texas Instruments"), ("MSP", "Texas Instruments"), ("LM3S", "Texas Instruments"), ("TM4C", "Texas Instruments"),
    ("CC", "Texas Instruments"), ("TMP", "Texas Instruments"), ("ADS", "Texas Instruments"), ("INA", "Texas Instruments"),
    ("MIMXRT", "NXP"), ("LPC", "NXP"), ("MK", "NXP"), ("S32", "NXP"), ("PCA", "NXP"), ("LM75", "NXP"), ("MPC", "NXP"),
    ("EFR32", "Silicon Labs"), ("EFM32", "Silicon Labs"), ("SI", "Silicon Labs"), ("GD32", "GigaDevice"), ("CH32", "WCH"),
    ("BME", "Bosch Sensortec"), ("BMP", "Bosch Sensortec"), ("BMI", "Bosch Sensortec"), ("BNO", "Bosch Sensortec"),
    ("MPU", "TDK InvenSense"), ("ICM", "TDK InvenSense"), ("SHT", "Sensirion"), ("SCD", "Sensirion"), ("SGP", "Sensirion"),
    ("ADXL", "Analog Devices"), ("MAX", "Analog Devices"), ("DS18", "Analog Devices"), ("LTC", "Analog Devices"), ("AD", "Analog Devices"),
    ("XC6S", "AMD Xilinx"), ("XC7", "AMD Xilinx"), ("ICE40", "Lattice"), ("LFE5", "Lattice"), ("10AS", "Intel"), ("5CE", "Intel"),
    ("SSD", "Solomon Systech"), ("SH11", "Sino Wealth"), ("ILI", "Ilitek"), ("ST77", "Sitronix"), ("ST75", "Sitronix"),
    ("TM16", "Titan Micro"), ("WS28", "Worldsemi"), ("SK68", "Opsco"), ("DHT", "Aosong"), ("AHT", "Aosong"),
)
PART_KIND = {"Displays": "display", "Touch": "ic", "Sensors": "sensor", "Actuators": "actuator", "Sound": "module",
             "Indicators": "passive", "Controls": "passive", "Other": "ic"}


def maker(mpn: str) -> str:
    """The manufacturer of a chip, guessed from the start of its part number ('' when unknown)."""
    upper = re.sub(r"[^A-Z0-9]", "", str(mpn).upper())
    for prefix, name in sorted(MAKERS, key=lambda item: -len(item[0])):
        if upper.startswith(prefix):
            return name
    return _popular().get(upper, "")


@lru_cache(maxsize=1)
def _popular() -> dict[str, str]:
    """Makers of the popular parts list (boardkit/popular_parts.json), by part number."""
    try:
        rows = json.loads((Path(__file__).parent / "boardkit" / "popular_parts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {re.sub(r"[^A-Z0-9]", "", str(r.get("part", "")).upper()): str(r.get("maker") or "") for r in rows if r.get("maker")}


def _chip_of_title(title: str) -> str:
    """'OLED, SSD1306' -> 'SSD1306': the controller chip a part kind names after its comma."""
    tail = title.rsplit(",", 1)[-1].strip() if "," in title else ""
    return tail if re.fullmatch(r"[A-Z][A-Z0-9\-]*\d[A-Z0-9\-]*", tail) else ""


def link(label: str, **target: Any) -> dict[str, Any]:
    return {"label": label, "app": "embeddyn", **{k: v for k, v in target.items() if v not in (None, "")}}


def _board_of(node: dict[str, Any]) -> Any:
    board_id = str(((node.get("spec") or {}).get("options") or {}).get("board") or "")
    if not board_id:
        return None
    from . import devboards
    try:
        return devboards.board(board_id)
    except KeyError:
        return None


def board_file(board: Any) -> dict[str, Any]:
    """The board.yaml of an own board (``{}`` for a board of the list)."""
    folder = getattr(board, "folder", None)
    if folder is None or not (Path(folder) / "board.yaml").is_file():
        return {}
    try:
        return yaml.safe_load((Path(folder) / "board.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def connectors(board: Any) -> list[dict[str, Any]]:
    """A board's connectors (board.yaml ``connectors``), checked: id, label, mpn, manufacturer, pins [(pin, value)], and
    where they are: at [x, y] (mm of the picture, their middle), faces (up, or the edge the plug comes out of), turn.
    ``fitted``: on a bought board; its ``mpn`` is then a part of the same kind."""
    from .board_panels import CONNECTORS
    out = []
    for position, item in enumerate(board_file(board).get("connectors") or CONNECTORS.get(getattr(board, "id", ""), [])):
        if not isinstance(item, dict):
            continue
        pins = item.get("pins") or {}
        if isinstance(pins, list):
            pins = {str(i + 1): value for i, value in enumerate(pins)}
        out.append({"id": str(item.get("id") or f"J{position + 1}"), "label": str(item.get("label") or ""),
                    "mpn": str(item.get("mpn") or item.get("like") or ""), "manufacturer": str(item.get("manufacturer") or ""),
                    **({"fitted": True} if item.get("like") else {}), **{k: item[k] for k in ("at", "faces", "turn", "shape") if item.get(k) is not None},
                    "pins": [(str(pin), str(value if value is not None else "")) for pin, value in pins.items()],
                    "loads": {str(pin): value for pin, value in (item.get("loads") or {}).items() if isinstance(value, dict)}
                    if isinstance(item.get("loads") or {}, dict) else {}})
    return out


LOADS = ("current_a", "voltage_v", "fuse_a")


def load(signal: str, board: Any = None, project: Any = None) -> dict[str, Any]:
    """Current, voltage and fuse of a connector pin, each with where it comes from: the project (typed in the Harness
    workspace), the board file (``loads: {1: {current_a: 2, fuse_a: 3}}``), or for a voltage the supply's name (5V, 3V3)."""
    out: dict[str, Any] = {}
    origins: dict[str, str] = {}
    if match := re.fullmatch(r"\+?(\d+)(?:V(\d*)|\.(\d+)V)", signal.strip(), re.I):
        out["voltage_v"], origins["voltage_v"] = float(f"{match[1]}.{match[2] or match[3] or 0}"), "name"
    for origin, values in (("board", board), ("project", project)):
        for field in LOADS:
            try:
                number = float((values or {}).get(field) or 0)
            except (TypeError, ValueError):
                continue
            if 0 < number < 1e6:
                out[field], origins[field] = number, origin
    return {**out, **({"load_from": origins} if origins else {})}


def is_fpga(board: Any) -> bool:
    return bool(getattr(board, "fpga", None)) and not getattr(board, "platform", "")


def project_links(graph: dict[str, Any]) -> list[dict[str, Any]]:
    return [link("Lab project", ws="design", project=graph.get("path") or "")]


def collect(graph: dict[str, Any]) -> dict[str, Any]:
    """The BOM lines of a Lab project (origin ``embeddyn``): ``{assembly, title, links, lines}``.

    A line is ``{ref, quantity, unit, links}`` with either ``mpn`` (+ ``manufacturer``: a part RouteCore's store knows,
    such as a catalogue header) or ``part`` (the part itself: kind, manufacturer, mpn, name, description, package,
    datasheet, url); RouteCore resolves an MPN first and falls back to the part.
    """
    project = graph.get("path") or ""
    lines: list[dict[str, Any]] = []

    def add(ref: str, part: dict[str, Any], links: list[dict[str, Any]], quantity: float = 1, unit: str = "each",
            by_mpn: bool = False) -> None:
        part = {k: v for k, v in part.items() if v not in (None, "")}
        part.setdefault("source", "embeddyn")
        line = {"ref": ref, "quantity": quantity, "unit": unit, "links": links, "part": part}
        if by_mpn and part.get("mpn"):
            line.update(mpn=part["mpn"], manufacturer=part.get("manufacturer", ""))
        lines.append(line)

    for node in graph.get("nodes") or []:
        node_id = str(node.get("id"))
        at_node = link("Schematic", ws="design", node=node_id, project=project)
        override = (node.get("settings") or {}).get("bom") or (node.get("spec") or {}).get("bom")
        if isinstance(override, dict) and (override.get("mpn") or override.get("description")):
            add(node_id, {"id": f"embeddyn:{override.get('manufacturer', '')}:{override.get('mpn') or node_id}".lower(),
                          "kind": override.get("kind", "module"), **{k: override.get(k) for k in
                          ("manufacturer", "mpn", "name", "description", "package", "datasheet", "supplier", "supplierPn")}},
                [at_node], float(override.get("quantity", 1)), str(override.get("unit", "each")), by_mpn=True)
            continue
        board = _board_of(node) if node.get("kind") == "instance" else None
        if board is not None:
            lines.extend(_board_lines(node_id, board, project))
            continue
        part_id = str(node.get("part") or "")
        if part_id.startswith("displaymod_"):
            lines.extend(_display_lines(node_id, part_id.removeprefix("displaymod_"), project))
    from .gui import jointcables
    for item in jointcables.bom(graph):
        add(item["ref"], {"id": f"embeddyn:{item['name']}".lower(), "kind": item["kind"], "name": item["name"], "description": item["name"]},
            [link("Schematic", ws="design", node=item["node"], project=project)])
    title = str(graph.get("name") or "untitled")
    return {"assembly": title, "title": title, "links": project_links(graph), "lines": lines}


def _board_lines(node_id: str, board: Any, project: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    own = getattr(board, "folder", None) is not None
    at_node = link("Schematic", ws="design", node=node_id, project=project)
    links = [at_node, *([link("Board editor", board=board.id)] if own else []), link("3-D", ws="mechanical", board=board.id)]
    if is_fpga(board):
        links.append(link("HDL", ws="hdl", board=board.id))
    elif board.mcu:
        links.append(link("Pins", ws="pins", board=board.id, mcu=board.mcu))
    if not own:                                           # bought as it is
        lines.append({"ref": node_id, "quantity": 1, "unit": "each", "links": links,
                      "part": {"id": f"embeddyn:board:{board.id}", "kind": "board", "manufacturer": maker(board.mcu) if board.mcu else "",
                               "mpn": board.name.split(" (")[0], "name": board.name, "description": f"dev board with {board.mcu}".strip(),
                               "source": "embeddyn"}})
        return lines
    raw = board_file(board)
    lines.append({"ref": node_id, "quantity": 1, "unit": "each", "links": links,
                  "part": {"id": f"embeddyn:pcb:{board.id}", "kind": "board", "mpn": f"{board.id} PCB", "name": board.name,
                           "description": f"own board {board.name}" + (f", {raw['size'][0]} × {raw['size'][1]} mm" if raw.get("size") else ""),
                           "source": "embeddyn"}})
    chip = board.mcu or ""
    if chip:
        kind = "fpga" if is_fpga(board) else "mcu"
        lines.append({"ref": f"{node_id}/U1", "quantity": 1, "unit": "each", "links": links,
                      "part": {"id": f"embeddyn:chip:{chip}".lower(), "kind": kind, "manufacturer": maker(chip), "mpn": chip, "name": chip,
                               "description": "FPGA" if kind == "fpga" else "microcontroller", "source": "embeddyn"},
                      "mpn": chip})
    from .boardkit.kinds import KINDS
    from .boardkit import displays
    try:
        displays.register()
    except Exception:                                     # noqa: BLE001 - the BOM must list the rest without them
        pass
    for part in raw.get("parts") or []:
        if not isinstance(part, dict) or part.get("kind") == "picture":
            continue
        kind = KINDS.get(str(part.get("kind")))
        title = kind.title if kind else str(part.get("kind"))
        mpn = str(part.get("mpn") or part.get("chip") or _chip_of_title(title) or "")
        group = kind.group if kind else "Other"
        part_links = [at_node, *([link("Board editor", board=board.id, part=part.get("id"))]),
                      *([link("UI designer", ws="uidesign", board=board.id, part=part.get("id"))] if group == "Displays" else [])]
        lines.append({"ref": f"{node_id}/{part.get('id')}", "quantity": 1, "unit": "each", "links": part_links,
                      "part": {"id": (f"embeddyn:chip:{mpn}" if mpn else f"embeddyn:kind:{part.get('kind')}").lower(),
                               "kind": PART_KIND.get(group, "ic"), "manufacturer": str(part.get("manufacturer") or maker(mpn) if mpn else ""),
                               "mpn": mpn, "name": mpn or title, "description": title, "package": str(part.get("package") or ""),
                               "source": "embeddyn"},
                      **({"mpn": mpn} if mpn else {})})
    for connector in connectors(board):
        if not connector["mpn"]:
            continue
        lines.append({"ref": f"{node_id}/{connector['id']}", "quantity": 1, "unit": "each",
                      "links": [at_node, link("Harness", ws="harness", node=node_id, connector=connector["id"]),
                                link("Board editor", board=board.id)],
                      "mpn": connector["mpn"], "manufacturer": connector["manufacturer"],
                      "part": {"kind": "connector", "manufacturer": connector["manufacturer"], "mpn": connector["mpn"],
                               "description": f"board connector {connector['label']}".strip(), "source": "embeddyn"}})
    return lines


def _display_lines(node_id: str, module_id: str, project: str) -> list[dict[str, Any]]:
    from .boardkit import displays
    from .boardkit.kinds import KINDS
    row = next((r for r in displays.listing() if r["id"] == module_id), None)
    if row is None:
        return []
    controller = KINDS.get(str(row.get("controller")))
    chip = _chip_of_title(controller.title) if controller else ""
    links = [link("Schematic", ws="design", node=node_id, project=project), link("Display editor", display=module_id),
             link("UI designer", ws="uidesign", display=module_id)]
    return [{"ref": node_id, "quantity": 1, "unit": "each", "links": links,
             "part": {"id": f"embeddyn:display:{module_id}", "kind": "display", "mpn": module_id, "name": row.get("name") or module_id,
                      "manufacturer": "", "description": f"display module, {controller.title if controller else row.get('controller')}"
                      + (f" (+ {', '.join(row.get('peripherals') or [])})" if row.get("peripherals") else ""),
                      "package": f"controller {chip}" if chip else "", "source": "embeddyn"}}]


def board_connectors(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """The connectors of every board in a project, with the schematic ports their pins carry and the harness choice
    saved for them (graph ``extra.metadata.harness.connectors["node/J1"]``)."""
    picks = (((graph.get("extra") or {}).get("metadata") or {}).get("harness") or {}).get("connectors") or {}
    out = []
    for node in graph.get("nodes") or []:
        board = _board_of(node) if node.get("kind") == "instance" else None
        if board is None:
            continue
        ports = {str(p.get("name")): p for p in node.get("ports") or []}
        for connector in connectors(board):
            pins = []
            key = f"{node['id']}/{connector['id']}"
            picked = (picks.get(key) or {}).get("loads") or {}
            for pin, value in connector["pins"]:
                port = next((name for name in (f"{node['id']}.{value}", value) if name in ports), "")
                pins.append({"pin": pin, "signal": value, "port": port, **load(value, connector["loads"].get(pin), picked.get(pin))})
            out.append({"key": key, "node": node["id"], "board": board.id, "board_name": board.name, **connector,
                        "pins": pins, "pick": dict(picks.get(key) or {})})
    return out
