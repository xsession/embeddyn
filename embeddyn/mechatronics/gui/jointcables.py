"""The cables over the joints of a mechanism (leads.py) as wires of RouteCore's netlist (harness.py) and lines of the BOM.

A cable that feeds a drive goes from the servo driver of the machine to that servo: signal, supply, ground. The others,
sensors, go to an input connector. The cut length is what the mechanism says: every piece between two clamps together."""
from __future__ import annotations

from typing import Any

SERVO = (("GND", "ground", "#7a4b2a"), ("V+", "power", "#cc3333"), ("SIG", "signal-output", "#e08a2a"))


def _doc(node: dict[str, Any]) -> dict[str, Any] | None:
    from . import partkinds
    name = str(node.get("part") or "")
    if node.get("kind") != "instance" or not name.startswith(partkinds.PREFIX):
        return None
    for _, folder in partkinds._folders():
        for doc in partkinds.saved(folder):
            if partkinds.PREFIX + doc["id"] == name:
                return doc if doc["kind"] == "mechanism" and doc.get("leads") else None
    return None


def cables(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """``{node, name, feeds, end, wire, cores, length_mm}`` for every cable of every mechanism on the schematic."""
    from .. import flexlife, mechanism
    out = []
    for node in graph.get("nodes") or []:
        doc = _doc(node)
        if doc is None:
            continue
        given = {k: float(v) for k, v in (((node.get("spec") or {}).get("options") or {}).get("parameters") or {}).items() if isinstance(v, (int, float))}
        for lead in mechanism.written_out(doc, given)["leads"]:
            out.append({"node": str(node["id"]), "name": lead["name"], "feeds": lead["feeds"], "end": lead["end"], "wire": flexlife.WIRES[lead["wire"]], "cores": lead["cores"],
                        "length_mm": float(round(sum(s["length"] for s in lead["sections"])))})
    return out


def conductors(cable: dict[str, Any]) -> list[tuple[str, str, str]]:
    if cable["feeds"] and cable["cores"] == 3:
        return list(SERVO)
    return [(str(k + 1), "passive", ("#7a4b2a", "#cc3333", "#e08a2a", "#d8c020", "#2e9e5b", "#2f6fdf")[k % 6]) for k in range(cable["cores"])]


def add_to(graph: dict[str, Any], components: list[dict[str, Any]], wires: list[dict[str, Any]], name: Any, link: Any) -> None:
    """Put them into a netlist: a driver and an input connector for each mechanism, a component at the end of each cable."""
    places = {str(n["id"]): (float(n.get("x") or 0) * 1.6, float(n.get("y") or 0) * 1.6) for n in graph.get("nodes") or []}
    hubs: dict[str, dict[str, Any]] = {}
    rows: dict[str, int] = {}
    for cable in cables(graph):
        node, drives = cable["node"], bool(cable["feeds"])
        x, y = places[node]
        links = [link("Schematic", ws="design", node=node, project=graph.get("path") or "")]
        key = f"{node}_{'driver' if drives else 'inputs'}"
        hub = hubs.get(key)
        if hub is None:
            hub = hubs[key] = {"id": name(key, "D"), "designator": key, "kind": "device" if drives else "connector", "title": "Servo driver" if drives else "Sensor inputs", "subtitle": node,
                               "x": round(x + 700, 1), "y": round(y + (0 if drives else 1), 1), "bom": False, "links": links, "pins": []}
            components.append(hub)
        rows[node] = rows.get(node, 0) + 1
        end = {"id": name(f"{node}_{cable['name']}_end", "E"), "designator": cable["feeds"] or cable["name"], "kind": "device", "title": cable["end"] or ("Servo" if drives else "Sensor"), "subtitle": cable["name"],
               "x": round(x + 1400, 1), "y": round(y + rows[node], 1), "bom": False, "links": links, "pins": []}
        components.append(end)
        for k, (label, kind, color) in enumerate(conductors(cable), 1):
            hub["pins"].append({"id": name(f"{cable['name']}.{label}".replace("+", "P"), f"p{k}"), "label": f"{cable['name']} {label}"[:24], "function": label, "side": "east", "class": kind})
            end["pins"].append({"id": name(label.replace("+", "P"), f"p{k}"), "label": label, "function": label, "side": "west", "class": "signal-input" if kind == "signal-output" else kind})
            wires.append({"id": name(f"{node}_{cable['name']}_{k}", "W"), "from": {"component": hub["id"], "pin": hub["pins"][-1]["id"]}, "to": {"component": end["id"], "pin": end["pins"][-1]["id"]},
                          "label": f"{cable['name']} {label}", "bundle": f"{node}.{cable['name']}", "key": f"{node}.{cable['name']}", "signal": f"{node} {label}" if label in ("GND", "V+") else f"{node} {cable['name']} {label}",
                          "gauge_awg": cable["wire"]["awg"], "color": color, "length_mm": cable["length_mm"], "part": {"description": cable["wire"]["name"]}, "links": links})


def bom(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """What is at the ends of the cables, for the parts list: ``{ref, name}``."""
    return [{"node": c["node"], "ref": f"{c['node']}.{c['feeds'] or c['name']}", "name": c["end"], "kind": "module"} for c in cables(graph) if c["end"]]
