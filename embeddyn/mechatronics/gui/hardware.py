"""The Hardware workspace: what is plugged in, the real parts of a project (hil/real.py), and who may drive them.

Arming is for the person at the machine: it is only possible from the Lab's page, for the run that goes on, and no tool of the AI assistant
does it. ``by_hand`` takes "at once" out of a project that something else than a person starts.
"""
from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from typing import Any

from ..hil import found, names, sketch
from ..hil.names import Given, NamesError, Taken

MODELS = {"embeddyn.mechatronics.hil.real:RealBoard": "board", "embeddyn.mechatronics.hil.probe:RealChip": "chip",
          "embeddyn.mechatronics.hil.real:RealSerial": "serial", "embeddyn.mechatronics.hil.real:RealCan": "can"}
BOARD = next(iter(MODELS))


def real(node: dict[str, Any]) -> str:
    """Which kind of real hardware a part of the schematic is; "" for none."""
    return MODELS.get(str((node.get("spec") or {}).get("model") or ""), "")


def by_hand(graph: dict[str, Any]) -> dict[str, Any]:
    """The graph with every real part disarmed until a person arms it."""
    if not any(real(n) for n in graph.get("nodes") or []):
        return graph
    graph = copy.deepcopy(graph)
    for node in graph["nodes"]:
        if real(node):
            (node["spec"].setdefault("options", {}).setdefault("parameters", {}))["arm"] = "by hand"
    return graph


# -- the lines as a table --------------------------------------------------------------------------------------------------
def rows(gives: str, takes: str) -> dict[str, Any]:
    out: dict[str, Any] = {"gives": [], "takes": [], "wrong": []}
    for side, read in (("gives", names.gives), ("takes", names.takes)):
        try:
            for r in read(gives if side == "gives" else takes):
                more = {"low": r.low if r.ready else None, "high": r.high if r.ready else None, "safe": r.safe if r.ready else None, "slew": r.slew} if isinstance(r, Taken) else {}
                out[side].append({"name": r.name, "unit": r.unit, "where": r.where, **more})
        except NamesError as error:
            out["wrong"].append(f"{side}: {error}")
    return out


def _number(row: dict[str, Any], key: str) -> float | None:
    value = row.get(key)
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise NamesError(f"{row.get('name')}: {value!r} is no number") from None


def text(table: dict[str, Any]) -> dict[str, str]:
    """The table as the two lines of the part's settings; what is wrong is an error."""
    gives = [names.written(Given(str(r.get("name") or "").strip(), str(r.get("unit") or "").strip(), str(r.get("where") or "").strip())) for r in table.get("gives") or []]
    takes = []
    if any(not str(r.get("name") or "").strip() for side in ("gives", "takes") for r in table.get(side) or []):
        raise NamesError("every value needs a name: a letter first, then letters, digits and _")
    for r in table.get("takes") or []:
        low, high, safe, slew = (_number(r, k) for k in ("low", "high", "safe", "slew"))
        line = str(r.get("name") or "").strip() + (f" [{unit}]" if (unit := str(r.get("unit") or "").strip()) else "")
        if low is not None and high is not None:
            line += f" {low:g}..{high:g}" + (f" safe {safe:g}" if safe is not None else "") + (f" slew {slew:g}" if slew else "")
        elif low is not None or high is not None:
            raise NamesError(f"{r.get('name')}: its range needs both ends")
        takes.append(line + (f" = {where}" if (where := str(r.get("where") or "").strip()) else ""))
    line = {"gives": ", ".join(gives), "takes": ", ".join(takes)}
    names.gives(line["gives"])
    names.takes(line["takes"])
    return line


# -- the real one in the place of a simulated one -----------------------------------------------------------------------------
def _call(signal: str, taken: set[str]) -> str:
    name = re.sub(r"\W+", "_", signal).strip("_") or "value"
    name = name if name[0].isalpha() or name[0] == "_" else f"v_{name}"
    base, n = name, 2
    while name in taken:
        name, n = f"{base}_{n}", n + 1
    taken.add(name)
    return name


def swap(graph: dict[str, Any], node_id: str, address: str = "") -> tuple[dict[str, Any], list[str]]:
    """The graph with a real board instead of the part, on the same signals; the part is kept in its options. And what the user has to do."""
    from .document import graph_from_raw, raw_from_graph
    node = next((n for n in graph.get("nodes") or [] if n.get("id") == node_id), None)
    if node is None or node.get("kind") != "instance":
        raise ValueError(f"{node_id} is no part that is simulated")
    if real(node):
        raise ValueError(f"{node_id} is real already")
    taken: set[str] = {"link"}
    sides: dict[str, dict[str, str]] = {"in": {}, "out": {}}
    lines: dict[str, list[str]] = {"in": [], "out": []}
    left = []
    signals = graph.get("signals") or {}
    for port in node.get("ports") or []:
        signal = port.get("signal")
        if port.get("kind") == "event" or str(port.get("name")).split(":")[0] in ("speaker", "microphone", "display"):
            if signal:
                left.append(str(port["name"]))
            continue
        if not signal or signal in sides[port["direction"]].values():
            continue
        name = _call(str(signal).removeprefix(f"{node_id}."), taken)
        sides[port["direction"]][name] = str(signal)
        unit = str(port.get("unit") or (signals.get(signal) or {}).get("unit") or "").replace("]", "")
        lines[port["direction"]].append(name + (f" [{unit}]" if unit else ""))
    if not sides["in"] and not sides["out"]:
        raise ValueError(f"{node_id} has no numbers that a real one could give or take: wire it first")
    raw = raw_from_graph(graph)
    section = raw["simulators" if node.get("section") == "simulators" else "instances"]
    old = section[node_id]
    section[node_id] = {**{k: v for k, v in old.items() if k in ("domain", "step_seconds", "step")}, "model": BOARD,
                        "options": {"backend": "python", "parameters": {"address": address, "gives": ", ".join(lines["out"]), "takes": ", ".join(lines["in"])},
                                    "inputs": sides["in"], "outputs": sides["out"], "simulated": old}}
    notes = [f"Say in which range {', '.join(sides['in'])} may be, and which value is safe"] if sides["in"] else []
    if left:
        notes.append(f"{', '.join(left)}: not connected any more. A Real serial port or Real CAN adapter on the same bus takes their place")
    return _again(graph, raw), notes


def back(graph: dict[str, Any], node_id: str) -> dict[str, Any]:
    """The simulated part again."""
    from .document import raw_from_graph
    raw = raw_from_graph(graph)
    for section in ("simulators", "instances"):
        kept = (((raw.get(section) or {}).get(node_id) or {}).get("options") or {}).get("simulated")
        if kept:
            raw[section][node_id] = kept
            return _again(graph, raw)
    raise ValueError(f"{node_id} did not take the place of a simulated part")


def _again(graph: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    from .document import graph_from_raw
    path = Path(graph["path"]) if graph.get("path") else None
    fresh = graph_from_raw(raw, Path(str(graph.get("root") or os.getcwd())), path)
    fresh["path"] = graph.get("path")
    return fresh


# -- the run that goes on ------------------------------------------------------------------------------------------------------
def _parts(session: Any) -> dict[str, Any]:
    from ..hil.real import Real
    orchestrator = getattr(session, "_orchestrator", None)
    adapters = dict(orchestrator.adapters) if orchestrator is not None else {}
    return {str(name): plant for name, adapter in adapters.items() if isinstance(plant := getattr(adapter, "plant", None), Real)}


def look(state: Any, body: dict[str, Any]) -> dict[str, Any]:
    do = str(body.get("do") or "state")
    session = state.latest_session()
    if do == "state":
        live = session is not None and not session.finished
        return {"run": session.id if session is not None else "", "status": session.status if session is not None else "", "ended": re.sub(r"^\w+Error: ", "", str(session.error or "")) if session is not None else "",   # not "error": the page takes that for a question that failed
                "parts": {name: part.state() for name, part in _parts(session).items()} if live else {}}
    if do in ("arm", "disarm"):
        parts = _parts(session) if session is not None else {}
        wanted = [str(body["part"])] if body.get("part") else list(parts)
        if do == "arm" and not body.get("part"):
            raise ValueError("arm one part at a time")
        if do == "arm" and (session is None or session.status != "running" or wanted[0] not in parts):
            raise LookupError("this part is in no run that goes on: press Run first")
        for name in wanted:
            if name in parts:
                parts[name].arm() if do == "arm" else parts[name].disarm("made safe by hand")
        return look(state, {"do": "state"})
    if do == "devices":
        if place := str(body.get("place") or ""):
            from ..stations import client
            return client.devices(place)
        return {"devices": found.devices()}
    if do == "listen":
        if any(getattr(p, "address", None) == body.get("address") for p in (_parts(session).values() if session is not None and not session.finished else ())):
            raise ValueError("the run uses it: its lines are shown there")
        return found.listen(str(body.get("address") or ""), body.get("baud") or 115200, float(body.get("seconds") or 1.5))
    if do == "rows":
        return rows(str(body.get("gives") or ""), str(body.get("takes") or ""))
    if do == "text":
        return text(dict(body.get("rows") or {}))
    if do == "sketch":
        return {"text": sketch.sketch(str(body.get("gives") or ""), str(body.get("takes") or ""), body.get("baud") or 115200, title=str(body.get("title") or ""))}
    if do == "swap":
        graph, notes = swap(body["graph"], str(body["node"]), str(body.get("address") or ""))
        return {"graph": graph, "notes": notes}
    if do == "back":
        return {"graph": back(body["graph"], str(body["node"]))}
    raise ValueError(f"no such thing to do: {do!r}")
