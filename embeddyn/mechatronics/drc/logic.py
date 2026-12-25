"""Rules about connections: the schematic's wiring, what sits on a board's pins and buses, connectors and circuits."""
from __future__ import annotations

import fnmatch
import re
from collections import defaultdict
from typing import Any, Iterator

from . import Context, Param, found, rule

CONNECTIONS, BOARDS = "Connections", "Boards"
Found = Iterator[dict[str, Any]]


def match(text: str, patterns: str) -> bool:
    """Is ``text`` one of the comma separated patterns (* and ?, upper and lower case alike)?"""
    return any(fnmatch.fnmatchcase(text.lower(), p.strip().lower()) for p in str(patterns).split(",") if p.strip())


def pin(node: Any, port: Any) -> str:
    """``node.port``; a firmware's pins are named after their signal, which often starts with the node already."""
    return str(port) if str(port).startswith(f"{node}.") else f"{node}.{port}"


def port_of(c: Context, end: dict[str, Any]) -> dict[str, Any]:
    ports = c.once("ports", lambda: {(n["id"], str(p.get("name"))): p for n in c.nodes for p in n.get("ports") or []})
    return ports.get((end.get("node"), str(end.get("port")))) or {}


def links(c: Context) -> list[dict[str, Any]]:
    """The electrical connections: what each wire joins, instruments and bodies left out."""
    def make() -> list[dict[str, Any]]:
        out = []
        for w in c.graph.get("wires") or []:
            if w.get("kind") != "probe":
                a, b = w.get("source") or {}, w.get("target") or {}
                out.append({"wire": w.get("id", ""), "kind": w.get("kind"), "a": a, "b": b, "w": w,
                            "from": pin(a.get("node"), a.get("port")), "to": pin(b.get("node"), b.get("port"))})
        return out
    return c.once("links", make)


def issues(c: Context, kind: str) -> list[dict[str, Any]]:
    from ..gui.document import wiring_issues
    return [i for i in c.once("wiring", lambda: wiring_issues(c.graph)) if i["kind"] == kind]


@rule("logic.project", "Project file", CONNECTIONS, "error", "The project cannot be run as it is: a signal, coupling, parameter or binding is not valid.")
def _project(c: Context, _: dict[str, Any]) -> Found:
    from ..bindings import validate_project_bindings
    from ..gui.document import project_from_graph
    try:
        errors = validate_project_bindings(project_from_graph(c.graph))["errors"]
    except Exception as error:                             # noqa: BLE001 - the loader's message is the finding
        errors = [str(error)]
    for text in errors:
        yield found(text, text)


@rule("logic.drivers", "Two outputs on one signal", CONNECTIONS, "error", "More than one output writes the same signal: on a real wire they would fight.")
def _drivers(c: Context, _: dict[str, Any]) -> Found:
    writers: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for n in c.nodes:
        if n.get("kind") in {"bus", "terminal"}:
            continue
        options = (n.get("spec") or {}).get("options") or {}
        if options.get("backend") == "gpu-ensemble":        # its pins are guessed from its domain: ask what it writes
            for signal in options.get("outputs") or {}:
                writers[str(signal)].append((n["id"], str(signal)))
            continue
        for p in n.get("ports") or []:
            if p.get("direction") == "out" and p.get("signal") and p.get("kind") != "event" and not str(p["name"]).startswith("uart:"):
                writers[str(p["signal"])].append((n["id"], str(p["name"])))
    onto: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for link in links(c):
        if link["kind"] == "coupling":
            onto[str(link["w"].get("target_signal"))].append(link)
    for signal, who in writers.items():
        if len(who) > 1:
            yield found(f"{signal} is written by {', '.join(pin(*w) for w in who)}", signal, node=who[-1][0])
    for signal, several in onto.items():
        names = [link["from"] for link in several] + [pin(*w) for w in writers.get(signal, [])]
        if len(names) > 1:
            yield found(f"{signal} is driven by {', '.join(names)}", signal, node=several[-1]["b"].get("node", ""), wire=several[-1]["wire"])


@rule("logic.unconnected", "Input not connected", CONNECTIONS, "warning", "An input of a part has no wire: the model's default value is used, a real input would float.",
      Param("except", "*.gate", "Except", "patterns of node.port; a generator's gate is open without a wire"))
def _unconnected(c: Context, use: dict[str, Any]) -> Found:
    for n in c.nodes:
        for p in n.get("ports") or []:
            name = pin(n["id"], p.get("name"))
            if n.get("kind") == "instance" and p.get("direction") == "in" and not p.get("signal") and p.get("mappable") and not match(name, use["except"]):
                yield found(f"{name} is not connected", name, node=n["id"])


@rule("logic.undriven", "Input nobody drives", CONNECTIONS, "info", "An input reads a signal that nothing writes, so it stays at its initial value.")
def _undriven(c: Context, _: dict[str, Any]) -> Found:
    for i in issues(c, "undriven"):
        name = i["text"].split(" reads ")[0]
        node = name.split(".")[0]
        yield found(i["text"].replace(f"{node}.{node}.", f"{node}.", 1), pin(node, name.partition(".")[2]), node=node)


@rule("logic.units", "Units differ", CONNECTIONS, "warning", "A wire joins pins with different units, without a coupling that converts.")
def _units(c: Context, _: dict[str, Any]) -> Found:
    for i in issues(c, "units"):
        wire = next((w for w in c.graph.get("wires") or [] if w.get("id") == i["wire"]), {})
        ends = [f"{(wire.get(s) or {}).get('node')}.{(wire.get(s) or {}).get('port')}" for s in ("source", "target")]
        yield found(i["text"], *ends, wire=i["wire"], node=ends[1].split(".")[0], severity="info" if i["severity"] == "info" else None)


@rule("logic.range", "Value beyond the input's range", CONNECTIONS, "warning", "What the source can give, after the coupling's gain and offset, is more than the target allows.")
def _range(c: Context, _: dict[str, Any]) -> Found:
    from ..gui.document import project_from_graph
    signals = c.graph.get("signals") or {}
    try:
        couplings = {(x.source, x.target): x.transform for x in project_from_graph(c.graph).resolved_couplings()}
    except Exception:                                      # noqa: BLE001 - logic.project reports it
        c.note("the project is not valid, so the ranges of its couplings were not checked")
        return
    for link in links(c):
        w = link["w"]
        source, target = signals.get(w.get("signal")), signals.get(w.get("target_signal"))
        change = couplings.get((w.get("signal"), w.get("target_signal")))
        if link["kind"] != "coupling" or change is None or not isinstance(source, dict) or not isinstance(target, dict):
            continue
        if source.get("minimum") is None or source.get("maximum") is None:
            continue
        low, high = sorted((change.apply(float(source["minimum"])), change.apply(float(source["maximum"]))))
        least, most = target.get("minimum"), target.get("maximum")
        slack = 1e-9 * max(1.0, abs(low), abs(high))
        if (least is not None and low < float(least) - slack) or (most is not None and high > float(most) + slack):
            yield found(f"{w['signal']} gives {low:g} … {high:g}, {w['target_signal']} takes {'' if least is None else f'{float(least):g}'} … {'' if most is None else f'{float(most):g}'}",
                        w["signal"], w["target_signal"], wire=link["wire"], node=link["b"].get("node", ""))


@rule("logic.bus", "Bus with one side only", CONNECTIONS, "warning", "A bus somebody sends on and nobody reads, or the other way round. A board's displays and speakers are not counted.")
def _bus(c: Context, _: dict[str, Any]) -> Found:
    shown = {str(d.get("signal")) for n in c.nodes for key in ("displays", "speakers", "microphones") for d in ((n.get("spec") or {}).get("options") or {}).get(key) or [] if isinstance(d, dict)}
    for i in issues(c, "bus"):
        if i["topic"] not in shown:
            node = next((n["id"] for n in c.nodes if n.get("kind") == "bus" and (n.get("topic") or n.get("label")) == i["topic"]), "")
            yield found(i["text"], i["topic"], node=node, severity="info" if i["severity"] == "info" else None)


@rule("logic.levels", "Logic levels differ", CONNECTIONS, "warning", "A pin of one board is wired to a pin of another board that works at a different voltage: it needs a level shifter or a pin that tolerates it.",
      Param("volts", "atmega*: 5, attiny*: 5, *: 3.3", "Logic voltage", "microcontroller pattern: volts, the first that fits"), Param("tolerance_v", 0.4, "Allowed difference (V)"))
def _levels(c: Context, use: dict[str, Any]) -> Found:
    from .. import partsbom
    table = []
    for entry in str(use["volts"]).split(","):
        pattern, _, volts = entry.rpartition(":")
        if entry.strip():
            table.append((pattern.strip(), float(volts)))
    level: dict[str, tuple[str, float]] = {}
    for n in c.nodes:
        board = partsbom._board_of(n) if n.get("kind") == "instance" else None
        mcu = str(getattr(board, "mcu", "") or ((n.get("spec") or {}).get("options") or {}).get("mcu") or "")
        volts = next((v for pattern, v in table if match(mcu, pattern)), None) if mcu else None
        if volts is not None:
            level[n["id"]] = (mcu, volts)
    for link in links(c):
        a, b = level.get(link["a"].get("node")), level.get(link["b"].get("node"))
        if a and b and link["kind"] in {"net", "coupling"} and abs(a[1] - b[1]) > use["tolerance_v"]:
            yield found(f"{link['from']} ({a[0]}, {a[1]:g} V) → {link['to']} ({b[0]}, {b[1]:g} V)", link["from"], link["to"], wire=link["wire"], node=link["b"]["node"])


# -- what is on a board -----------------------------------------------------------------------------------------------

def boards(c: Context) -> list[dict[str, Any]]:
    """The project's boards, each once: {board, raw (its board.yaml), node (the first that uses it), nodes}."""
    def make() -> list[dict[str, Any]]:
        from .. import partsbom
        rows: dict[str, dict[str, Any]] = {}
        for n in c.nodes:
            wanted = str(((n.get("spec") or {}).get("options") or {}).get("board") or "") if n.get("kind") == "instance" else ""
            if not wanted:
                continue
            board = partsbom._board_of(n)
            if board is None:
                c.note(f"{n['id']}: the board {wanted} is not in the Lab, so nothing on it was checked")
                continue
            row = rows.setdefault(board.id, {"board": board, "raw": partsbom.board_file(board), "node": n["id"], "nodes": []})
            row["nodes"].append(n["id"])
        return list(rows.values())
    return c.once("boards", make)


@rule("board.file", "Board description", BOARDS, "warning", "What the board file itself gets wrong: a pin the chip does not have, a missing model or file.")
def _board_file(c: Context, _: dict[str, Any]) -> Found:
    from ..boardkit import spec
    for row in boards(c):
        if not row["raw"]:
            continue
        for item in spec.build(row["raw"], row["board"].folder).findings:
            if item["level"] != "info" and " is used by " not in item["message"]:     # shared pins: a rule of their own
                yield found(f"{row['board'].name}: {item['message']}", row["board"].id, item["part"], item["message"], node=row["node"], part=item["part"],
                            severity="error" if item["level"] == "error" else None)


@rule("board.pin", "One pin, two parts", BOARDS, "error", "Two parts of a board are wired to the same microcontroller pin.",
      Param("shared", "reset, rst, clk, clock, sck, mosi, miso, sda, scl, dc, data, latch, backlight", "Roles that may share a pin"))
def _pins(c: Context, use: dict[str, Any]) -> Found:
    from ..boardkit import chips
    from ..boardkit.kinds import KINDS
    for row in boards(c):
        if not row["raw"]:
            continue
        try:
            chip = chips.load(row["board"].platform)
        except (ValueError, FileNotFoundError) as error:
            c.note(f"{row['board'].name}: its pins were not compared ({error})")
            continue
        used: dict[tuple[str, int], list[tuple[str, str, str]]] = defaultdict(list)
        for part in row["raw"].get("parts") or []:
            kind = KINDS.get(part.get("kind")) if isinstance(part, dict) else None
            for position, role in enumerate(kind.roles if kind else ()):
                text = (part.get("pins") or {}).get(role.name) or (part.get("pin") if position == 0 else None)
                if not text or role.what not in {"pin", "analog"}:
                    continue
                try:
                    used[chip.pin(str(text))].append((str(part.get("id")), role.name, str(text)))
                except ValueError:
                    continue                                # not a pin of the chip: board.file says so
        for who in used.values():
            parts = {p for p, _, _ in who}
            if len(parts) > 1 and not all(match(role, use["shared"]) for _, role, _ in who):
                yield found(f"{row['board'].name}: {who[0][2]} is wired to {' and '.join(f'{p} ({r})' for p, r, _ in who)}", row["board"].id, who[0][2], *parts,
                            node=row["node"], part=who[0][0])


@rule("board.i2c", "I2C address", BOARDS, "error", "Two devices on one I2C bus answer to the same address, or an address is one of those I2C reserves (0x00-0x07, 0x78-0x7F).")
def _i2c(c: Context, _: dict[str, Any]) -> Found:
    for row in boards(c):
        at: dict[tuple[str, int], list[str]] = defaultdict(list)
        for name, bus, address in re.findall(r"^(\w+): [\w.]+ @ (\w*(?:i2c|twi|iic|sercom)\w*) (0x[0-9A-Fa-f]+)", row["board"].models or "", re.M | re.I):
            at[(bus, int(address, 16))].append(name)
        for (bus, address), who in at.items():
            if len(who) > 1:
                yield found(f"{row['board'].name}: {' and '.join(who)} are both at 0x{address:02X} on {bus}", row["board"].id, bus, *who, node=row["node"], part=who[0])
            if address < 8 or 0x78 <= address < 0x80:
                yield found(f"{row['board'].name}: {who[0]} is at 0x{address:02X}, which I2C reserves", row["board"].id, bus, who[0], "reserved", node=row["node"], part=who[0])


@rule("board.connector", "Connector pins", BOARDS, "warning", "A connector that carries signals or power but no ground, or names something the board does not have.",
      Param("ground", "GND, 0V, VSS, COM, AGND, DGND, PGND", "Ground names"), Param("power", "3V3, 5V, 12V, 24V, V*, *VCC, *VDD, *VIN, NC, SHIELD, PE", "Names that are no signals"))
def _connectors(c: Context, use: dict[str, Any]) -> Found:
    from .. import partsbom
    for row in boards(c):
        board, known = row["board"], {str(p.get("id")) for p in row["raw"].get("parts") or [] if isinstance(p, dict)}
        for connector in partsbom.connectors(board):
            if connector.get("fitted"):                     # a bought board: its maker answers for it
                continue
            values = [v for _, v in connector["pins"] if v]
            if values and not any(match(v, use["ground"]) for v in values):
                yield found(f"{board.name}: {connector['id']} ({connector['label'] or connector['mpn']}) has no ground pin", board.id, connector["id"], "ground", node=row["node"], part=connector["id"])
            for pin, value in connector["pins"]:
                if value and not match(value, use["ground"]) and not match(value, use["power"]) and value not in known \
                        and not any(value.startswith(f"{part}_") for part in known) \
                        and not any(str(p.get("signal") or p.get("name")) == f"{row['node']}.{value}" for n in c.nodes if n["id"] == row["node"] for p in n.get("ports") or []):
                    yield found(f"{board.name}: {connector['id']} pin {pin} carries {value}, which is neither a part of the board nor a supply", board.id, connector["id"], pin,
                                node=row["node"], part=connector["id"])


@rule("board.access", "Net without test access", BOARDS, "info",
      "A supply, reset, debug, console or bus net that reaches no test point and no connector: a bring-up has to solder to it, a fixture cannot test it. "
      "Checked on boards that carry a test_access list (a KiCad import writes one).",
      Param("kinds", "supply, reset, debug, console, bus", "Kinds of nets", "leave out what you test in another way"),
      Param("size_mm", 1.0, "Smallest test point (mm)", "your fixture's probes; 0: not checked"))
def _access(c: Context, use: dict[str, Any]) -> Found:
    looked = False
    for row in boards(c):
        name, id = row["board"].name, row["board"].id
        listed = [n for n in row["raw"].get("test_access") or [] if isinstance(n, dict)]
        looked = looked or bool(listed)
        for net in listed:
            if not net.get("by") and match(str(net.get("kind") or ""), use["kinds"]):
                yield found(f"{name}: {net.get('net')} ({net.get('kind')}) has no test point and is on no connector", id, net.get("net"), "access", node=row["node"])
        for point in row["raw"].get("test_points") or []:
            if isinstance(point, dict) and 0 < float(point.get("size") or 0) < use["size_mm"]:
                yield found(f"{name}: test point {point.get('id')} ({point.get('net')}) is {point['size']} mm wide, the smallest allowed is {use['size_mm']:g} mm",
                            id, point.get("id"), "size", node=row["node"], severity="warning")
    if not looked and boards(c):
        c.note("Test access was not checked: no board has a test_access list (import the board's KiCad files to get one)")


# -- electronic circuits ----------------------------------------------------------------------------------------------

def circuits(c: Context) -> list[tuple[dict[str, Any], Any]]:
    def make() -> list[tuple[dict[str, Any], Any]]:
        from pathlib import Path

        from ..gui import breadboard as bb
        out = []
        for item in bb.circuit_instances(c.graph):
            if item["exists"]:
                out.append((item, bb.parse_netlist(Path(item["netlist"]).read_text(encoding="utf-8"))))
            else:
                c.note(f"{item['instance']}: its netlist {item['relative']} is not there")
        return out
    return c.once("circuits", make)


@rule("circuit.floating", "Net with one end", CONNECTIONS, "warning", "A net of a circuit that only one part pin is on (and no binding uses): the part hangs in the air.")
def _floating(c: Context, _: dict[str, Any]) -> Found:
    for item, netlist in circuits(c):
        bound = " ".join(str(b.get("vector") or b.get("target")) for b in [*item["inputs"], *item["outputs"]]).lower()
        used = set(re.findall(r"[\w#.+\-]+", bound + " " + " ".join(e.value for e in netlist.elements).lower()))
        for net, pins in netlist.nets().items():
            if net != "0" and len(pins) == 1 and net.lower() not in used:
                yield found(f"{item['instance']}: only {pins[0][0]} is on net {net}", item["instance"], net, node=item["instance"], part=pins[0][0])


@rule("circuit.ground", "Circuit without ground", CONNECTIONS, "error", "A circuit with no net 0 (or gnd): SPICE cannot solve it.")
def _ground(c: Context, _: dict[str, Any]) -> Found:
    for item, netlist in circuits(c):
        if netlist.elements and "0" not in netlist.nets():
            yield found(f"{item['instance']}: no part is connected to ground", item["instance"], node=item["instance"])


@rule("circuit.breadboard", "Breadboard against its netlist", CONNECTIONS, "error", "A saved breadboard joins nets that the circuit keeps apart, or splits one.")
def _breadboard(c: Context, _: dict[str, Any]) -> Found:
    from pathlib import Path

    from ..gui import breadboard as bb
    for item, _ in circuits(c):
        path = Path(item["netlist"])
        if not bb.sidecar_path(path).exists():
            continue                                        # laid out afresh each time: right by construction
        for issue in bb.check_board(bb.load_board(path))["issues"]:
            yield found(f"{item['instance']}: {issue['text']}", item["instance"], issue["text"], node=item["instance"], part=issue.get("part", ""))
