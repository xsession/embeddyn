"""The cables between the boards of a project: which boards share a CAN bus or a serial line, and what has to run
between them, for RouteCore (harness.py), which draws, routes and checks them and counts them in the BOM.

In the simulation a link is a topic two boards send on and listen to. On the bench it is a cable:

* CAN: CANH, CANL and ground, from board to board in one row (a bus has no star), ended with 120 Ω at both ends;
* a serial line of two boards: TX of each to RX of the other, and ground;
* a serial line of more: plain TX and RX cannot be joined, so it is drawn as an RS-485 pair (A, B) and ground.

The cable type and length of each are chosen in the Harness workspace and kept in the project:
``extra.metadata.harness.cables["<topic>:<board>-<board>"]``: ``{type: <RouteCore cable id, or none>, length_mm}``.
"""
from __future__ import annotations

import math
import re
from typing import Any

from .. import partsbom

GROUND = re.compile(r"^(?:D|A|P|S|CAN_?)?GND\d*$|^VSS$", re.I)


def _topics(value: Any) -> set[str]:
    return {str(t) for t in (value if isinstance(value, list) else [value]) if t}


def _ends(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Every CAN controller and serial port of a board that is on a topic."""
    from .nodeform import _cans
    out = []
    for node in graph.get("nodes") or []:
        options = (node.get("spec") or {}).get("options") or {}
        if node.get("kind") != "instance" or options.get("backend") != "renode":
            continue
        added = {str(a.get("name")): str(a.get("controller") or "") for a in options.get("attached") or [] if a.get("kind") == "can"}
        base = {"node": str(node["id"]), "x": float(node.get("x") or 0), "y": float(node.get("y") or 0)}
        for k, can in enumerate(_cans(options)):
            controller = added.get(str(can.get("bus") or "").removeprefix("sysbus."), "")
            out.append({**base, "kind": "can", "port": controller or (f"can{k + 1}" if k else "can"), "place": k + 1, "bare": bool(controller),
                        "out": _topics(can.get("publish")), "in": _topics(can.get("subscribe"))})
        for line in options.get("serial") or []:
            out.append({**base, "kind": "serial", "port": str(line.get("port") or "").removeprefix("sysbus."), "place": 0, "bare": True,
                        "out": _topics(line.get("publish")), "in": _topics(line.get("subscribe"))})
    return out


def _hears(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return bool(a["out"] & b["in"])


def lines(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """The links that join two boards or more: ``{kind, topic, ends}``, the ends in the order the cable runs."""
    groups: list[list[dict[str, Any]]] = []
    for end in _ends(graph):
        near = [g for g in groups if any(o["kind"] == end["kind"] and (_hears(o, end) or _hears(end, o)) for o in g)]
        groups = [g for g in groups if not any(g is n for n in near)] + [[*(o for g in near for o in g), end]]
    out = []
    for group in groups:
        if len({end["node"] for end in group}) < 2:
            continue
        rest = sorted(group, key=lambda e: (e["x"], e["y"], e["node"], e["port"]))
        row = [rest.pop(0)]
        while rest:                                        # from each board to the nearest one that is left
            row.append(min(rest, key=lambda e: math.hypot(e["x"] - row[-1]["x"], e["y"] - row[-1]["y"])))
            rest.remove(row[-1])
        out.append({"kind": group[0]["kind"], "topic": min(t for e in group for t in e["out"] | e["in"]), "ends": row})
    return sorted(out, key=lambda line: (line["kind"], line["topic"]))


def _role(signal: str, end: dict[str, Any]) -> str:
    """What a pin of a board's connector is for this link: CANH, CANL, TX, RX, A, B, GND or ''."""
    if GROUND.match(signal):
        return "GND"
    if end["kind"] == "can":
        match = re.match(r"^CAN(\d*)[_ ]?([HL])$", signal, re.I)
        numbers = {re.sub(r"\D", "", end["port"]) or "1", str(end["place"])}
        return f"CAN{match[2].upper()}" if match and (match[1] in numbers if match[1] else end["place"] == 1) else ""
    match = re.match(rf"^{re.escape(end['port'])}[_ ]?(TX|RX|A|B)D?$", signal, re.I)
    return match[1].upper() if match else ""


def _on_connector(end: dict[str, Any], roles: list[str], connectors: list[dict[str, Any]], used: set[str]) -> dict[str, Any]:
    """The board connector that carries the whole link: ``{connector, pins: {role: pin}}``, or {} when none does."""
    for connector in connectors:
        if connector["node"] != end["node"] or connector["key"] in used:
            continue
        pins: dict[str, str] = {}
        for pin in connector["pins"]:
            role = _role(pin["signal"].strip(), end)
            if role:
                pins.setdefault(role, str(pin["pin"]))
        if all(role in pins for role in roles):
            used.add(connector["key"])
            return {"connector": connector["id"], "pins": {role: pins[role] for role in roles}}
    return {}


def ribbon_ways(connector: dict[str, Any] | None) -> int:
    """How many wires the flat cable of a box header for IDC sockets has (Würth WR-BHD of RouteCore's catalogue), else 0."""
    match = re.match(r"^6120(\d\d)21621$", str((connector or {}).get("mpn") or ""))
    return int(match[1]) if match else 0


def _through(a: dict[str, Any] | None, b: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The wires of a flat cable that are used: it joins pin 1 to pin 1 and so on, ground and supply too."""
    there = {str(p["pin"]): str(p["signal"]) for p in (b or {}).get("pins") or []}
    return [{"from": str(p["signal"]), "to": there[str(p["pin"])], "pins": [str(p["pin"])] * 2} for p in (a or {}).get("pins") or [] if p["signal"] and there.get(str(p["pin"]))]


def usable(cable: dict[str, Any]) -> list[dict[str, Any]]:
    """The cores a signal may use: not the green-yellow earth."""
    return [c for c in (cable.get("definition") or {}).get("cores") or [] if str(c.get("label") or "").strip().upper() != "PE"]


def types_for(kind: str, library: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """RouteCore's cables, the ones that suit the link first: a 120 Ω pair for CAN and RS-485, else enough cores."""
    pair = kind in {"can", "rs485"}

    def rank(cable: dict[str, Any]) -> tuple[Any, ...]:
        cores, ohms = len(usable(cable)), (cable.get("definition") or {}).get("impedanceOhm")
        return (abs(float(ohms or 0) - 120) > 12 if pair else cores < 3, cores, str(cable.get("name")))
    return sorted((c for c in library if usable(c)), key=rank)


def cables(graph: dict[str, Any], library: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """A cable for each step of each link: ``{key, tag, kind, topic, ends: [{node, port, connector}], conductors: [{role, from, to,
    class}], pick, type, cable, notes}``. ``library`` is RouteCore's cables; a CAN bus gets the first 120 Ω pair unless told otherwise."""
    picks = (((graph.get("extra") or {}).get("metadata") or {}).get("harness") or {}).get("cables") or {}
    connectors, used, out = partsbom.board_connectors(graph), set(), []
    for line in lines(graph):
        ends = line["ends"]
        kind = "rs485" if line["kind"] == "serial" and len(ends) > 2 else line["kind"]
        roles = {"can": ["CANH", "CANL", "GND"], "serial": ["TX", "RX", "GND"], "rs485": ["A", "B", "GND"]}[kind]
        places = [_on_connector(end, roles, connectors, used) for end in ends]
        notes = []
        names = [e["node"] for e in ends]
        if kind == "can":
            notes.append(f"The bus needs 120 Ω between CANH and CANL at both ends ({names[0]} and {names[-1]}), on the board or in the plug.")
            bare = [f"{e['node']} ({e['port']})" for e in ends if e["bare"]]
            if bare:
                notes.append(f"The chip's controller has no bus driver of its own: a CAN transceiver is needed at {', '.join(bare)}.")
        elif kind == "rs485":
            notes.append(f"{len(ends)} boards share this line. Plain TX and RX cannot be joined, so it is drawn as an RS-485 pair: each board needs a transceiver, and "
                         f"{names[0]} and {names[-1]} 120 Ω between A and B.")
        else:
            notes.append("TX of each board goes to RX of the other. Both boards must use the same signal voltage.")
        for a, b, at, to in zip(ends, ends[1:], places, places[1:]):
            key = f"{line['topic']}:{a['node']}-{b['node']}"
            if any(c["key"] == key for c in out):          # two ports of one board on the same line
                key += f":{a['port']}-{b['port']}"
            if kind == "serial":
                pairs = [(x, y) for x, y, there in (("TX", "RX", _hears(a, b)), ("RX", "TX", _hears(b, a))) if there] + [("GND", "GND")]
            else:
                pairs = [(role, role) for role in roles]
            pick = dict(picks.get(key) or {})
            fitting = types_for(kind, library or [])
            wanted = str(pick.get("type") or "")
            cable = next((c for c in fitting if c["id"] == wanted), None)
            headers = [next((c for c in connectors if p and c["node"] == e["node"] and c["id"] == p["connector"]), None) for e, p in ((a, at), (b, to))]
            ways = ribbon_ways(headers[0]) if ribbon_ways(headers[0]) == ribbon_ways(headers[1]) else 0
            if ways:                                       # two box headers of a size: the flat cable that is made for them
                flat = [c for c in fitting if (c.get("definition") or {}).get("kind") == "flat-ribbon" and len(usable(c)) == ways]
                cable = flat[0] if flat and not wanted else cable
            straight = _through(*headers) if ways and cable and cable["definition"].get("kind") == "flat-ribbon" else []
            crossed = [role for role in roles if kind != "serial" and at and to and at["pins"][role] != to["pins"][role]]
            if straight and (crossed or any(w["from"] != w["to"] for w in straight)):
                notes = [*notes, f"A flat cable joins pin 1 to pin 1, but the two connectors have {' and '.join(crossed) or 'other signals'} on different pins: choose separate wires."]
                straight = []
            if not wanted and not cable and kind == "can" and fitting and abs(float(fitting[0]["definition"].get("impedanceOhm") or 0) - 120) <= 12:
                cable = fitting[0]
            out.append({"key": key, "tag": f"C{len(out) + 1}", "kind": kind, "topic": line["topic"],
                        "ends": [{"node": e["node"], "port": e["port"], "connector": p.get("connector", ""), "pins": p.get("pins", {})} for e, p in ((a, at), (b, to))],
                        "conductors": straight or [{"from": x, "to": y} for x, y in pairs], "pick": pick, "type": cable["id"] if cable else "none", "cable": cable,
                        "missing": wanted if wanted not in ("", "none") and library is not None and cable is None else "", "notes": notes})
    return out


def on_board(graph: dict[str, Any], carried: set[str]) -> tuple[set[str], set[tuple[str, str]]]:
    """What is soldered on a board and no wire of a harness: (nodes, (board, port)). The picture of a board names the
    signals of its buttons, lamps and displays; a signal that is ``carried`` by a connector of the board does leave it."""
    nodes = {str(n["id"]): n for n in graph.get("nodes") or []}
    near: dict[str, set[str]] = {}
    for wire in graph.get("wires") or []:
        a, b = str((wire.get("source") or {}).get("node")), str((wire.get("target") or {}).get("node"))
        near.setdefault(a, set()).add(b), near.setdefault(b, set()).add(a)
    gone: set[str] = set()
    ports: set[tuple[str, str]] = set()
    for ident, picture in nodes.items():
        if picture.get("part") != "board_panel":
            continue
        gone.add(ident)
        signals = {str(p.get("signal")) for p in picture.get("ports") or [] if p.get("signal")} - carried
        boards = {i for i, n in nodes.items() if n.get("kind") == "instance" and ((n.get("spec") or {}).get("options") or {}).get("board")
                  and signals & {str(p.get("signal")) for p in n.get("ports") or []}}
        mine = {i for i, n in nodes.items() if n.get("kind") in {"source", "instrument"} and n.get("ports") and near.get(i, set()) <= boards | {ident}
                and {str(p.get("signal")) for p in n["ports"]} <= signals}
        gone |= mine
        for board in boards:
            for port in nodes[board].get("ports") or []:
                users = {i for i, n in nodes.items() if i != board and n.get("kind") not in {"bus", "scene"} and any(p.get("signal") == port.get("signal") for p in n.get("ports") or [])}
                if str(port.get("signal")) in signals and users <= mine | {ident}:
                    ports.add((board, str(port.get("name"))))
    return gone, ports


def sockets(connectors: list[dict[str, Any]], panel: dict[str, Any] | None, width: float, height: float, plugs: dict[str, str]) -> list[dict[str, Any]]:
    """A board's connectors for the bench: where each is, from its ``at``, or its shape in the board's picture; in a row at
    the front edge (``assumed``) when nobody says. ``plugs``: connector -> the component plugged into it."""
    out = []
    for k, connector in enumerate(connectors):
        shape = next((s for s in (panel or {}).get("shapes") or [] if connector.get("shape") and s.get("label") == connector["shape"] and "w" in s), None)
        at = connector.get("at")
        if isinstance(at, (list, tuple)) and len(at) == 2:
            place: dict[str, Any] = {"x_mm": float(at[0]), "y_mm": float(at[1])}
        elif shape:
            place = {"x_mm": round(shape["x"] + shape["w"] / 2, 2), "y_mm": round(shape["y"] + shape["h"] / 2, 2), "drawn": True}
        else:
            place = {"x_mm": round(width * (k + 1) / (len(connectors) + 1), 2), "y_mm": height - 5, "assumed": True}
        name = f"{connector['id']} {connector['label']}".strip() if connector["id"] not in connector["label"].split() else connector["label"]
        out.append({"id": connector["id"], "name": name, "mpn": connector["mpn"], **place,
                    **{key: connector[key] for key in ("faces", "turn") if connector.get(key)}, **({"plug": plugs[connector["key"]]} if connector["key"] in plugs else {})})
    return out


def bodies(graph: dict[str, Any], cables: list[dict[str, Any]], component: Any, plugs: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """The cabled boards for RouteCore's 3-D bench, in the order the cables run, then those with something else plugged in:
    ``{id, name, width_mm, height_mm, components, board, sockets}``. ``component(end)`` names the component a cable end is
    on, ``plugs`` ("node/connector" -> component) the wired plugs. A board without a picture has no known size: 80 x 60 mm,
    and its name says so."""
    from ..boardkit import solid
    nodes = {str(n["id"]): n for n in graph.get("nodes") or []}
    out: dict[str, dict[str, Any]] = {}
    known = partsbom.board_connectors(graph)

    def add(node: str) -> None:
        if node in out:
            return
        board = partsbom._board_of(nodes[node])
        panel = getattr(board, "panel", None)
        width, height = solid.model(panel)["board"] if panel else (80, 60)
        mine = sockets([c for c in known if c["node"] == node and c["mpn"]], panel, width, height, plugs or {})
        out[node] = {"id": node, "name": f"{node} ({board.name})" if panel else f"{node} (size assumed)", "width_mm": width, "height_mm": height,
                     "components": [s["plug"] for s in mine if s.get("plug")], **({"board": board.id} if panel else {}), **({"sockets": mine} if mine else {})}
    for cable in cables:
        for end in cable["ends"]:
            add(end["node"])
            ident = component(end)
            if ident not in out[end["node"]]["components"]:
                out[end["node"]]["components"].append(ident)
    for key in plugs or {}:
        add(next(c["node"] for c in known if c["key"] == key))
    return list(out.values())


def pin_class(kind: str, role: str) -> str:
    return "ground" if role == "GND" else {"TX": "signal-output", "RX": "signal-input"}.get(role, "bidirectional") if kind == "serial" else "bidirectional"


def core(cable: dict[str, Any] | None, index: int, tag: str) -> dict[str, Any] | None:
    """Conductor ``index`` as a core of RouteCore's netlist; None when the cable has no core left for it."""
    cores = usable(cable) if cable else []
    if index >= len(cores):
        return None
    one = cores[index]
    given = {"id": one.get("id"), "label": one.get("label"), "color": one.get("color"), "stripe": one.get("stripe"), "gauge_awg": one.get("gaugeAwg"),
             "size_mm2": one.get("crossSectionMm2")}
    whole = {"tag": tag, "id": cable["id"], "name": cable.get("name"), "mpn": cable.get("partNumber"), "manufacturer": cable.get("manufacturer"),
             "cores": len(cable["definition"]["cores"])}
    return {**{k: v for k, v in whole.items() if v}, "core": {k: v for k, v in given.items() if v not in (None, "")}}
