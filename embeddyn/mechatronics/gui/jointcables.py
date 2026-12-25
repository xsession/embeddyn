"""The cables over the joints of a mechanism (leads.py) as wires of RouteCore's netlist (harness.py) and lines of the BOM.

A cable that feeds a drive goes from the servo driver of the machine to that servo: signal, supply, ground. The others,
sensors, go to an input connector. The cut length is what the mechanism says: every piece between two clamps together.

On RouteCore's 3-D bench the mechanism stands in its links, each a body with its own look, in the pose it begins with. A cable begins and
ends on them, and is held by a clip at every place between: :func:`bodies`, :func:`dressed`. What is changed there by hand comes back
with cablehand.py."""
from __future__ import annotations

from typing import Any

SERVO = (("GND", "ground", "#7a4b2a"), ("V+", "power", "#cc3333"), ("SIG", "signal-output", "#e08a2a"))


def found(node: dict[str, Any]) -> tuple[dict[str, Any], Any] | None:
    """The mechanism with cables that a node of the schematic is, and the folder it is saved in."""
    from . import partkinds
    name = str(node.get("part") or "")
    if node.get("kind") != "instance" or not name.startswith(partkinds.PREFIX):
        return None
    for _, folder in partkinds._folders():
        for doc in partkinds.saved(folder):
            if partkinds.PREFIX + doc["id"] == name:
                return (doc, folder) if doc["kind"] == "mechanism" and doc.get("leads") else None
    return None


def given(node: dict[str, Any]) -> dict[str, float]:
    return {k: float(v) for k, v in (((node.get("spec") or {}).get("options") or {}).get("parameters") or {}).items() if isinstance(v, (int, float))}


def plans(graph: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(node, the mechanism in numbers) for every mechanism with cables on the schematic."""
    from .. import mechanism
    out = []
    for node in graph.get("nodes") or []:
        one = found(node)
        if one is not None:
            out.append((node, mechanism.written_out(one[0], given(node))))
    return out


def cables(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """``{node, name, feeds, end, wire, cores, length_mm, path}`` for every cable of every mechanism on the schematic."""
    from .. import flexlife
    out = []
    for node, plan in plans(graph):
        stands = stand(plan)
        for lead in plan["leads"]:
            out.append({"node": str(node["id"]), "name": lead["name"], "feeds": lead["feeds"], "end": lead["end"], "start": lead["start"], "wire": flexlife.WIRES[lead["wire"]], "cores": lead["cores"], "path": lead["path"],
                        "length_mm": whole(lead), "guides": guides(plan, lead, stands)})
    return out


def whole(lead: dict[str, Any]) -> float:
    """The cut length, in whole millimetres."""
    return float(round(sum(s["length"] for s in lead["sections"])))


def body_of(node: str, link: str) -> str:
    return f"{node}:{link}"


def stand(plan: dict[str, Any], side: float = 0.0) -> dict[str, tuple[Any, Any]]:
    """How every link is turned and where it is, in the pose the mechanism begins with."""
    import numpy as np

    from .. import leads
    out: dict[str, tuple[Any, Any]] = {}
    for link in plan["links"]:
        turn, at = leads._pose(link, float(link.get("start") or 0.0))
        over_turn, over_at = out.get(link["parent"], (np.eye(3), np.array([0.0, 0.0, side])))
        out[link["name"]] = over_turn @ turn, over_at + over_turn @ at
    return out


def bodies(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """The links of the mechanisms for RouteCore's bench: ``{id, name, components, place: {at, turn}, size_mm, solids}``. The body's own
    millimetres are those of the link, so a clip is where the mechanism says. Several mechanisms stand side by side."""
    from .. import mechanism
    from . import openmachines
    out: list[dict[str, Any]] = []
    side = 0.0
    for node, plan in plans(graph):
        stands, widest = stand(plan, side), 0.0
        for link in plan["links"]:
            turn, at = stands[link["name"]]
            widest = max([widest, abs(float(at[2]) - side) + 150.0])
            solids = [{"id": f"s{k}", "shape": p["shape"], "size": [round(float(v), 4) or 1 for v in p["size"]], "at": [round(float(v), 4) for v in p["at"]], "turn": [round(float(v), 4) for v in p["turn"]], "color": p["color"],
                       "fixed": True, "rides": "", **({"looks": p["looks"]} if p["looks"] else {})} for k, p in enumerate(link["parts"], 1)]
            drawn = openmachines.model(link["model"]) if link["model"] else None
            out.append({"id": body_of(str(node["id"]), link["name"]), "name": link["name"], "components": [], "size_mm": 10, "solids": solids, **({"model": str(drawn)} if drawn else {}),
                        "place": {"at": [round(float(v), 3) for v in at], "turn": [round(v, 4) for v in mechanism._angles(turn)]}})
        side += 2 * widest
    return out


def guides(plan: dict[str, Any], lead: dict[str, Any], stands: dict[str, tuple[Any, Any]] | None = None) -> list[dict[str, Any]]:
    """Where a free loop and a drag chain lie between their two ends, in the pose the mechanism begins with: ``{after, link, at}``, five to
    each, spread over the bend. RouteCore cannot know that shape and would pull the cable round the sharpest corner. They hold nothing."""
    import math

    import numpy as np

    from .. import flexlife, leads
    stands, out = stands or stand(plan), []
    starts = {q["name"]: float(q.get("start") or 0.0) for q in plan["links"]}
    for j, s in enumerate(lead["sections"]):
        if not (s.get("loop") or s.get("chain")):
            continue
        a, b = lead["path"][j], lead["path"][j + 1]
        (turn, base), (turned, other) = stands[a["link"]], stands[b["link"]]
        p, q, v = base + turn @ np.array(a["at"], dtype=float), other + turned @ np.array(b["at"], dtype=float), turn @ np.array(a["way"], dtype=float)
        v = v / np.linalg.norm(v)
        away = q - p - v * float((q - p) @ v)
        axis = np.cross(v, away) if s.get("loop") and np.linalg.norm(away) > 1e-6 else turn @ np.array(s["axis"], dtype=float)
        axis = axis / np.linalg.norm(axis)
        lines, places = flexlife.crossing(s["ends"], s["flat"], s["chain"])["lines"], s["places"]
        near = int(np.argmin(np.abs(np.array(places) - leads.place_of(s, starts.__getitem__))))
        line = lines[near]
        if line is None:
            continue
        along = v - axis * float(v @ axis)
        along = along / np.linalg.norm(along)
        flat = flexlife.points(np.array(line), s["flat"])
        room = p + flat[:, :1] * along + flat[:, 1:] * np.cross(axis, along)
        room = room + np.linspace(0, 1, len(room))[:, None] * (q - room[-1])
        bent = np.concatenate([[0], np.cumsum(np.abs(np.diff(line))), [math.inf]])
        whole_bend = bent[-2] or 1.0
        for part in (0.03, 0.25, 0.5, 0.75, 0.97):
            k = min(int(np.searchsorted(bent, part * whole_bend)), len(room) - 2)
            out.append({"after": j, "link": a["link"], "at": [round(float(w), 2) + 0.0 for w in turn.T @ (room[k] - base)]})
    return out


def ends_of(cable: dict[str, Any]) -> tuple[str, str]:
    """The names of the components at the two ends of a cable."""
    return f"{cable['node']}_{cable['name']}_start", f"{cable['node']}_{cable['name']}_end"


def dressed(cable: dict[str, Any]) -> dict[str, Any]:
    """How a cable looks and where it is held between its ends, for the netlist's ``cables``."""
    wire = cable["wire"]
    return {"bundle": f"{cable['node']}.{cable['name']}", "straight_mm": 2, "bend_mm": 3 if wire.get("pitch") else round(3 * wire["outer"], 2), **({"look": "ffc", "pitch_mm": wire["pitch"]} if wire.get("pitch") else {}),
            "clips": clips(cable)}


def clips(cable: dict[str, Any]) -> list[dict[str, Any]]:
    """What holds a cable between its ends, and the guides of its free loops, whose names have a ~ in them."""
    out = []
    for k, p in enumerate(cable["path"], 1):
        if 1 < k < len(cable["path"]):
            out.append({"id": f"{cable['node']}.{cable['name']}.{k}", "body": body_of(cable["node"], p["link"]), "at": [round(v, 3) for v in p["at"]]})
        out += [{"id": f"{cable['node']}.{cable['name']}.{k}~{n}", "body": body_of(cable["node"], g["link"]), "at": g["at"]} for n, g in enumerate((g for g in cable.get("guides") or () if g["after"] == k - 1), 1)]
    return out


def _mount(cable: dict[str, Any], last: bool) -> dict[str, Any]:
    p = cable["path"][-1 if last else 0]
    return {"body": body_of(cable["node"], p["link"]), "at": [round(v, 3) for v in p["at"]], "axis": [round(-v if last else v, 4) + 0.0 for v in p["way"]] if any(p["way"]) else [0, 1, 0], "plug_mm": 0}


def conductors(cable: dict[str, Any]) -> list[tuple[str, str, str]]:
    if cable["feeds"] and cable["cores"] == 3:
        return list(SERVO)
    if cable["cores"] <= 2 and (cable["wire"] in ("silicone-16", "sheathed-1", "sheathed-15") or (isinstance(cable["wire"], dict) and cable["wire"]["awg"] < 18)):       # it carries power
        return [("+", "power", "#cc3333"), ("-", "ground", "#1c1c1e")][:cable["cores"]]
    if cable["wire"] == "ffc-05" or (isinstance(cable["wire"], dict) and cable["wire"].get("pitch")):
        return [(str(k + 1), "passive", "#eceae2") for k in range(cable["cores"])]
    return [(str(k + 1), "passive", ("#7a4b2a", "#cc3333", "#e08a2a", "#d8c020", "#2e9e5b", "#2f6fdf")[k % 6]) for k in range(cable["cores"])]


def add_to(graph: dict[str, Any], components: list[dict[str, Any]], wires: list[dict[str, Any]], name: Any, link: Any) -> None:
    """Put them into a netlist: the plug at the driver or the inputs of the machine, and what is at the other end."""
    places = {str(n["id"]): (float(n.get("x") or 0) * 1.6, float(n.get("y") or 0) * 1.6) for n in graph.get("nodes") or []}
    rows: dict[str, int] = {}
    for cable in cables(graph):
        node, drives = cable["node"], bool(cable["feeds"])
        x, y = places[node]
        links = [link("Schematic", ws="design", node=node, project=graph.get("path") or "")]
        rows[node] = rows.get(node, 0) + 1
        first, last = ends_of(cable)
        hub = {"id": name(first, "D"), "designator": f"{cable['name']} plug", "kind": "connector", "title": cable["start"] or ("Servo driver" if drives else "Sensor inputs"), "subtitle": cable["name"],
               "x": round(x + 700, 1), "y": round(y + rows[node], 1), "bom": False, "links": links, "pins": [], "mount": _mount(cable, False)}
        components.append(hub)
        end = {"id": name(last, "E"), "mount": _mount(cable, True), "designator": cable["feeds"] or cable["name"], "kind": "device", "title": cable["end"] or ("Servo" if drives else "Sensor"), "subtitle": cable["name"],
               "x": round(x + 1400, 1), "y": round(y + rows[node], 1), "bom": False, "links": links, "pins": []}
        components.append(end)
        for k, (label, kind, color) in enumerate(conductors(cable), 1):
            hub["pins"].append({"id": name(f"{cable['name']}.{label}".replace("+", "P").replace("-", "N"), f"p{k}"), "label": label, "function": label, "side": "east", "class": kind})
            end["pins"].append({"id": name(label.replace("+", "P").replace("-", "N"), f"p{k}"), "label": label, "function": label, "side": "west", "class": "signal-input" if kind == "signal-output" else kind})
            wires.append({"id": name(f"{node}_{cable['name']}_{k}", "W"), "from": {"component": hub["id"], "pin": hub["pins"][-1]["id"]}, "to": {"component": end["id"], "pin": end["pins"][-1]["id"]},
                          "label": f"{cable['name']} {label}", "bundle": f"{node}.{cable['name']}", "key": f"{node}.{cable['name']}", "signal": f"{node} {label}" if label in ("GND", "V+") else f"{node} {cable['name']} {label}",
                          "gauge_awg": cable["wire"]["awg"], "color": color, "length_mm": cable["length_mm"], "part": {"description": cable["wire"]["name"]}, "links": links})


def bom(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """What is at the ends of the cables, for the parts list: ``{ref, name}``."""
    return [{"node": c["node"], "ref": f"{c['node']}.{c['feeds'] or c['name']}", "name": c["end"], "kind": "module"} for c in cables(graph) if c["end"]]
