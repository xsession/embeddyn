"""The whole project on the bench: the breadboard (and its 3-D view) built from the schematic.

The breadboard of :mod:`breadboard` lays out one ngspice circuit. A project holds more: the microcontroller boards
(Renode), device and plant models, sources, instruments and buses, wired on the schematic. :func:`bench_from_graph`
puts all of it on one board document:

* the project's first ngspice circuit on the breadboard, as its own breadboard shows it (the saved layout, else the
  automatic one), or an empty board when there is none;
* every other part of the schematic as a module beside the board (``bench: true``), one terminal for each wired pin;
* the schematic's wires as jumper wires between those terminals, and the signals the circuit takes in or gives out
  as jumpers from the module pin to the circuit's net.

Bench modules have no SPICE element: :func:`breadboard.export_netlist` leaves them out, so the circuit simulates as
before. The layout is kept next to the project as ``<project>.bench.yaml`` once it is saved.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import yaml

from . import breadboard as bb

SUFFIX = ".bench.yaml"
MODULE_W, GAP = 12.0, 1.5            # breadboard.js MODULE_W, in hole pitches
KINDS = {"board": "MCU board", "device": "Device", "plant": "Plant", "source": "Source", "instrument": "Instrument",
         "bus": "Bus", "circuit": "Circuit", "part": "Part"}
WIRE_COLORS = bb.WIRE_COLORS


def bench_path(project: str | Path | None) -> Path | None:
    if not project:
        return None
    path = Path(project)
    return path.with_name(path.name[: -len(path.suffix)] + SUFFIX if path.suffix else path.name + SUFFIX)


def _kind(node: dict[str, Any]) -> str:
    spec = node.get("spec") or {}
    options = spec.get("options") or {}
    backend = str(options.get("backend") or spec.get("backend") or "")
    model = str(spec.get("model") or "")
    if node.get("kind") == "bus":
        return "bus"
    if node.get("kind") in {"instrument", "source", "terminal"}:
        return "instrument" if node.get("kind") == "instrument" else "source"
    if node.get("kind") == "component":
        return "device"
    if backend in {"renode", "qemu", "simavr"} or options.get("board") or re.search(r"(mcu|firmware|stm32|esp32|rp2040|nrf)", node["id"], re.I):
        return "board"
    if backend == "ngspice-shared":
        return "circuit"
    if re.search(r"(plant|motor|servo|drive|actuator|world|mujoco|webots|\.wbt)", model + " " + node["id"], re.I):
        return "plant"
    return "device"


def _model(node: dict[str, Any]) -> str:
    spec = node.get("spec") or {}
    options = spec.get("options") or {}
    for value in (options.get("board"), options.get("component"), node.get("component"), spec.get("model"), options.get("backend"),
                  node.get("model"), node.get("kind")):
        if value:
            text = str(value)
            return text.split(":")[-1].split("/")[-1] if ":" in text or "/" in text else text
    return ""


def _vector_net(vector: str) -> str | None:
    """The node a probe vector reads: v(out) -> out, v(a, b) -> a."""
    found = re.match(r"\s*v\s*\(\s*([^,)\s]+)", vector or "", re.I)
    return bb.canonical_net(found.group(1)) if found else None


def _free_hole_on(board: dict[str, Any], net: str) -> str | None:
    """A free hole in a strip (or on a rail) of ``net``: where one more jumper can go."""
    check = bb.check_board(board)
    columns = int((board.get("board") or {}).get("columns", 63))
    used = {str(p.get("hole")) for part in board.get("parts") or [] for p in part.get("pins") or [] if p.get("hole")}
    used |= {str(w.get(end)) for w in board.get("wires") or [] for end in ("a", "b")}
    for part in board.get("parts") or []:
        for pin in part.get("pins") or []:
            hole = str(pin.get("hole") or "")
            if check["nets"].get(f"{part['id']}.{pin['name']}") != net or not bb.valid_hole(hole, columns) or hole.startswith("m:"):
                continue
            rail = bb._RAIL.match(hole)
            if rail:
                for column in range(1, columns + 1):
                    candidate = f"{rail.group(1)}{column}"
                    if bb.rail_hole_ok(column, columns) and candidate not in used:
                        return candidate
                continue
            found = bb._HOLE.match(hole)
            rows = bb.ROWS_TOP if found.group(1) in bb.ROWS_TOP else bb.ROWS_BOTTOM
            for row in reversed(rows) if rows == bb.ROWS_TOP else rows:
                candidate = f"{row}{found.group(2)}"
                if candidate not in used:
                    return candidate
    for wire in board.get("wires") or []:            # a net only a module reaches: the hole its jumper lands in
        for end, other in (("a", "b"), ("b", "a")):
            hole = str(wire.get(end) or "")
            if hole.startswith("m:") and check["nets"].get(hole[2:].replace(":", ".", 1)) == net and not str(wire.get(other)).startswith("m:"):
                found = bb._HOLE.match(str(wire[other]))
                if found:
                    rows = bb.ROWS_TOP if found.group(1) in bb.ROWS_TOP else bb.ROWS_BOTTOM
                    for row in rows:
                        if f"{row}{found.group(2)}" not in used:
                            return f"{row}{found.group(2)}"
    return None


def _circuit_board(circuit: dict[str, Any]) -> tuple[dict[str, Any], str]:
    path = Path(circuit["netlist"])
    text = path.read_text(encoding="utf-8")
    return bb.load_board(path), text


def bench_from_graph(graph: dict[str, Any], fresh: bool = False) -> dict[str, Any]:
    """{board, netlist, path, circuit, sidecar, saved}: the project's bench (the saved one unless ``fresh``)."""
    sidecar = bench_path(graph.get("path"))
    circuits = [c for c in bb.circuit_instances(graph) if c.get("exists")]
    circuit = circuits[0] if circuits else None
    netlist = ""
    if circuit:
        netlist = Path(circuit["netlist"]).read_text(encoding="utf-8")
    if sidecar and sidecar.exists() and not fresh:
        board = yaml.safe_load(sidecar.read_text(encoding="utf-8")) or {}
        board.setdefault("board", {"columns": 30})
        board.setdefault("parts", [])
        board.setdefault("wires", [])
        board["saved"] = True
        return {"board": board, "netlist": netlist, "path": circuit["netlist"] if circuit else None, "circuit": circuit,
                "sidecar": str(sidecar), "saved": True}
    if circuit:
        board, netlist = _circuit_board(circuit)
        board = copy.deepcopy(board)
    else:
        board = {"version": 1, "name": graph.get("name") or "bench", "board": {"columns": 30}, "parts": [], "wires": []}
    board["name"] = graph.get("name") or board.get("name") or "bench"
    board["bench"] = True
    nodes = graph.get("nodes") or []
    wires = graph.get("wires") or []
    taken = {p["id"] for p in board["parts"]}

    # which ports carry a wire on the schematic (only those become terminals)
    wired: dict[str, list[str]] = {}
    for wire in wires:
        for end in ("source", "target"):
            ref = wire.get(end) or {}
            if ref.get("node") and ref.get("port"):
                wired.setdefault(ref["node"], [])
                if ref["port"] not in wired[ref["node"]]:
                    wired[ref["node"]].append(ref["port"])

    modules: dict[str, dict[str, Any]] = {}
    for node in nodes:
        if circuit and node["id"] == circuit["instance"]:
            continue
        kind = _kind(node)
        pins = wired.get(node["id"], [])
        part_id = node["id"] if node["id"] not in taken else f"{node['id']}_bench"
        taken.add(part_id)
        modules[node["id"]] = {"id": part_id, "ref": node["id"], "label": node.get("label") or "", "type": kind, "bench": True,
                               "module": True, "node": node["id"], "title": KINDS.get(kind, "Part"), "model": _model(node),
                               "pins": [{"name": p} for p in pins]}

    # place them: boards at the left, the rest in rows under the board, each row as wide as the board
    columns = int(board["board"].get("columns", 30))
    heights = {m["id"]: max(4.6, 1.0 + len(m["pins"]) * 1.7) for m in modules.values()}
    left = [m for m in modules.values() if m["type"] == "board"]
    rest = [m for m in modules.values() if m["type"] != "board"]
    lowest_circuit = max([(p.get("pos") or [0, 0])[1] + 6 for p in board["parts"] if p.get("module")] + [0.0])
    y = lowest_circuit
    for m in left:
        m["pos"] = [-15.0 - MODULE_W - GAP * 2 if any(p.get("module") for p in board["parts"]) else -15.0, y]
        y += heights[m["id"]] + GAP
    x, y, row_h = 0.0, 24.0, 0.0
    for m in rest:
        if x + MODULE_W > max(columns, 6 * (MODULE_W + GAP)):
            x, y, row_h = 0.0, y + row_h + GAP, 0.0
        m["pos"] = [x, y]
        x += MODULE_W + GAP
        row_h = max(row_h, heights[m["id"]])
    board["parts"].extend(modules.values())

    # jumpers: schematic wires between modules
    n = len(board["wires"])
    def jumper(a: str, b: str, color: str | None = None) -> None:
        nonlocal n
        n += 1
        board["wires"].append({"id": f"bw{n}", "a": a, "b": b, "color": color or WIRE_COLORS[n % len(WIRE_COLORS)], "bench": True})

    circuit_id = circuit["instance"] if circuit else None
    for wire in wires:
        a, b = wire.get("source") or {}, wire.get("target") or {}
        if a.get("node") in modules and b.get("node") in modules:
            jumper(f"m:{modules[a['node']]['id']}:{a['port']}", f"m:{modules[b['node']]['id']}:{b['port']}")

    # the circuit's inputs and outputs: from the module pin into the circuit's net
    if circuit:
        port_of: dict[str, tuple[str, str]] = {}           # signal -> (node, port) of the schematic part that has it
        for node in nodes:
            for port in node.get("ports") or []:
                if port.get("signal") and node["id"] in modules:
                    port_of.setdefault(port["signal"], (node["id"], port["name"]))
        targets = {p.get("ref", "").lower(): p for p in board["parts"] if p.get("module") and not p.get("bench")}
        for binding in circuit.get("inputs") or []:
            origin = binding.get("from_node")
            source = targets.get(str(binding.get("target") or "").lower())
            if not origin or origin not in modules or not source:
                continue
            node_id, port = port_of.get(binding.get("from_signal") or binding["signal"], (origin, None))
            if port is None:
                port = next((p for p in wired.get(origin, [])), None)
            if port is None:
                continue
            first = (source.get("spice") or {}).get("nodes") or []
            net = bb.canonical_net(first[0]) if first else None
            hole = _free_hole_on(board, net) if net else None
            if hole:
                jumper(f"m:{modules[origin]['id']}:{port}", hole)
                source["driven_by"] = f"{origin}.{port}"
        for binding in circuit.get("outputs") or []:
            net = _vector_net(str(binding.get("vector") or ""))
            for reader in binding.get("to_nodes") or []:
                if reader not in modules or not net:
                    continue
                port = next((p for p in wired.get(reader, [])
                             if any(p == q.get("name") and (q.get("signal") in (binding.get("to_signals") or []) or q.get("signal") == binding.get("signal"))
                                    for q in next((n.get("ports") or [] for n in nodes if n["id"] == reader), []))), None)
                hole = _free_hole_on(board, net)
                if port and hole:
                    jumper(f"m:{modules[reader]['id']}:{port}", hole)
    board.pop("saved", None)
    return {"board": board, "netlist": netlist, "path": circuit["netlist"] if circuit else None, "circuit": circuit,
            "sidecar": str(sidecar) if sidecar else None, "saved": False}


def save_bench(project: str | Path, board: dict[str, Any]) -> Path:
    path = bench_path(project)
    if path is None:
        raise ValueError("save the project first: the bench is kept next to its file")
    clean = {k: copy.deepcopy(v) for k, v in board.items() if k not in {"saved", "check", "path", "sidecar"}}
    path.write_text(yaml.safe_dump(clean, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8")
    return path
