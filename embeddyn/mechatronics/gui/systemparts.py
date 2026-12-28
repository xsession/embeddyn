"""The System editor of Add component: a machine from parts and from other systems, placed on the schematic in one go.

A system is ``{kind: "system", values, members, wires, pins}``:

* a **member** is ``{name, part, count, set: {parameter: formula}}``: a part of the library (a system as well), so many times,
  with values of its own; a parameter that is a word (``mode``, ``unit``) gets the word as it is written. Instead of ``part`` it may carry ``doc``, a part that is saved together with the system;
* a **wire** is ``{a: "motion.*", b: "robot.*_target"}``. A pin may hold one ``*`` (every pin of that pattern goes to the one
  that differs from it only by names) and formulas in braces (``servo_{i}``; ``i`` is the number of the wire, ``n`` how many
  there are). A member of many is wired one to each: to as many others, or to a single one. A wire between two pins of
  different units gets a coupling that converts;
* ``step`` (s) is how coarse the project's step may be at most for it: a controller whose program reads its sensors every
  millisecond needs 0.001. Of nested systems the finest counts;
* a wire between the bus connections of two boards, ``master.can`` to ``pump.can`` or ``left.usart1`` to ``right.usart1``, is
  a **link**: boards that are linked, also over a third one, are on one CAN bus or serial line, and on no other;
* a **pin** ``{name, to: "leg.hip_target"}`` is what a system shows to the system that contains it.

Placed, every subsystem is a group of the schematic whose ``path`` says where it belongs: ``robot/leg_1``. The tree of a
machine (``tree`` below) is made of these paths, so it stays right when parts are renamed, moved or taken away.
"""
from __future__ import annotations

import copy
import fnmatch
import math
import re
from pathlib import Path
from typing import Any

from . import builder, partmath
from .builder import BuilderError, _identifier

MOST_PARTS = 600
DEEPEST = 8


def _library() -> dict[str, dict[str, Any]]:
    from .parts import part_library
    return {p["id"]: p for p in part_library()}


def _doc_ports(doc: dict[str, Any], library: dict[str, Any], stack: tuple[str, ...]) -> list[dict[str, Any]]:
    from . import partkinds
    if doc.get("kind") == "system":
        return [{k: p[k] for k in ("name", "direction", "unit")} for p in expand(doc, library, stack=stack)["pins"]]
    found = partkinds.check({"id": "x", "name": "x", **doc})
    if found["errors"]:
        raise BuilderError(found["errors"][0])
    seen = [{"name": f"uart:{c['name']}", "direction": "out", "unit": "", "kind": "event"} for key in ("cameras", "lidars", "mics", "works") for c in doc.get(key) or [] if c.get("name")]     # pictures, scans, sounds
    return [*seen, *({"name": p["name"], "direction": "in", "unit": p.get("unit", "")} for p in found["inputs"]), *({"name": p["name"], "direction": "out", "unit": p.get("unit", "")} for p in found["outputs"])]


def _ports(member: dict[str, Any], library: dict[str, Any], given: dict[str, float], stack: tuple[str, ...]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """The pins of a member, and what is inside when it is a system itself."""
    doc = member.get("doc")
    part = None if doc else library.get(str(member.get("part") or ""))
    if not doc and part is None:
        raise BuilderError(f"{member['name']}: " + ("choose its part" if not member.get("part") else f"there is no part {member['part']} in the library"))
    if part and part.get("made") == "system":
        doc = part["system"]
    if doc and doc.get("kind") == "system":
        key = part["id"] if part else member["name"]
        if part and key in stack:
            raise BuilderError(f"{member['name']}: the system {part['name']} would contain itself")
        inside = expand(doc, library, given, (*stack, key))
        return [{k: p[k] for k in ("name", "direction", "unit", "to", "link") if k in p} for p in inside["pins"]], inside
    if doc:
        return _doc_ports(doc, library, stack), None
    if part["kind"] == "bus":
        raise BuilderError(f"{member['name']}: a bus needs no place of its own here: wire the parts that talk on it to each other")
    if runs_firmware(part) and not part.get("ports"):
        return _board_ports(part), None
    ports = [dict(p) for p in part.get("ports") or []]
    if part["kind"] == "source" and not ports:
        ports = [{"name": "value", "direction": "out", "unit": (part.get("settings") or {}).get("unit", "")}]
    if part.get("made") == "electrical":
        ports = [{"name": p["name"], "direction": p["direction"], "unit": p.get("unit", "")} for p in part["pins"]]
    return ports, None


def runs_firmware(part: dict[str, Any]) -> bool:
    """A board or an emulation: a processor in Renode, whose pins are those of the placed part."""
    return bool(part.get("category") == "Dev boards" or part.get("emulation") or ((part.get("template") or {}).get("options") or {}).get("backend") == "renode")


def _board_ports(part: dict[str, Any]) -> list[dict[str, Any]]:
    from .parts import instantiate_part
    node = instantiate_part(part["id"], "NAME", Path("."), {})["node"]
    ports = [{**p, "name": str(p["name"]).replace("NAME.", "")} for p in node["ports"]]
    return ports + [p for p in _links(node["spec"]) if p["name"] not in {q["name"] for q in ports}]


def _links(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The CAN and serial connections of a board, each a pin that goes both ways: ``can`` (``can2``) where the board has a CAN bus,
    else the controllers of the chip; the serial ports of the chip that are not its console."""
    from .. import attach
    from . import nodeform
    options = spec.get("options") or {}
    cans = [f"can{k + 1}" if k else "can" for k in range(len(nodeform._cans(options)))]
    serial: list[str] = []
    if options.get("launch"):
        try:
            chip = attach.chip_of(nodeform._script(spec, Path("."))[1])
        except (ValueError, OSError):                    # no Renode, or a platform that is not there: the board says so itself
            chip = None
        if chip is not None:
            used = {str(u.get("peripheral") or "").removeprefix("sysbus.") for u in options.get("uarts") or []}
            cans = cans or list(chip.names("can"))
            serial = [name for name in chip.names("uart") if name not in used]
    return [{"name": name, "direction": "bidir", "unit": "", "kind": "link", "link": what} for what, names in (("can", cans), ("serial", serial)) for name in names]


def _link(graph: dict[str, Any], nodes: dict[str, dict[str, Any]], ids: dict[Any, str], links: list[Any], top: str, root: Path) -> list[str]:
    """Linked connections become buses: one topic for all that hang together, ``can.arm`` or ``serial.arm_2``. Their names."""
    from . import nodeform
    from .document import instance_ports
    buses: list[tuple[str, list[Any]]] = []
    for what, a, b in links:
        touching = [bus for bus in buses if a in bus[1] or b in bus[1]]
        buses = [bus for bus in buses if bus not in touching] + [(what, list(dict.fromkeys([*(end for bus in touching for end in bus[1]), a, b])))]
    topics: list[str] = []
    taken = set(graph["signals"]) | {p.get("signal") for n in graph["nodes"] for p in n.get("ports") or []}
    for what, ends in buses:
        topic = next(t for t in (f"{what}.{top}", *(f"{what}.{top}_{k}" for k in range(2, 9999))) if t not in taken)
        taken.add(topic)
        topics.append(topic)
        graph["signals"][topic] = {"domain": "environment", "kind": "event"}
        for path, pin in ends:
            node = nodes[ids[path]]
            options, own = node["spec"]["options"], re.fullmatch(r"can(\d*)", pin)
            cans = nodeform._cans(options)
            place = int(own[1] or 1) - 1 if own else -1
            if what == "can" and own and place < len(cans):
                entry = cans[place]
            else:
                try:
                    made = nodeform.attach({"spec": node["spec"], "root": str(root), "node": node["id"], "add": {"kind": what, "controller": pin, "port": pin}})
                except ValueError as error:
                    raise BuilderError(f"{node['id']}.{pin}: {error}") from error
                options = node["spec"]["options"] = made["options"]
                graph["signals"].update(made["signals"])
                entry = nodeform._cans(options)[-1] if what == "can" else options["serial"][-1]
            entry.update(publish=topic, subscribe=topic)
    for ident in {ids[path] for _, ends in buses for path, _ in ends}:
        nodes[ident]["ports"] = instance_ports(nodes[ident]["spec"], root, graph["signals"], [])
    return topics


def conversion(source: str, target: str) -> tuple[float, float] | None:
    """(gain, offset) from one unit to another, over a third one if it takes that: rpm to deg/s."""
    from .document import UNIT_CONVERSIONS, unit_conversion
    direct = unit_conversion(source, target)
    if direct:
        return direct
    for middle in {u for pair in UNIT_CONVERSIONS for u in pair}:
        first, second = unit_conversion(source, middle), unit_conversion(middle, target)
        if first and second:
            return first[0] * second[0], first[1] * second[0] + second[1]
    return None


def _end(text: Any, what: str) -> tuple[str, str]:
    name, dot, pin = str(text or "").strip().partition(".")
    if not dot or not name or not pin:
        raise BuilderError(f"{what}: write a member and its pin, for example motor.speed")
    return name, pin


def expand(doc: dict[str, Any], library: dict[str, Any] | None = None, given: dict[str, float] | None = None, stack: tuple[str, ...] = ()) -> dict[str, Any]:
    """Every part of the system: {parts: [{path, member, part | doc, set}], wires: [((path, pin), (path, pin))], pins, notes}.
    ``path`` is a tuple of names. Raises BuilderError."""
    if len(stack) > DEEPEST:
        raise BuilderError(f"systems are nested more than {DEEPEST} deep")
    library = _library() if library is None else library
    names = partmath.values(doc, given)
    parts: list[dict[str, Any]] = []
    wires: list[tuple[tuple[tuple[str, ...], str], tuple[tuple[str, ...], str]]] = []
    links: list[tuple[str, Any, Any]] = []
    notes: list[str] = []
    steps_wanted = [partmath.evaluate(doc["step"], names, "the step")] if doc.get("step") not in (None, "") else []
    if steps_wanted and not 1e-6 <= steps_wanted[0] <= 1:
        raise BuilderError("the step: between 0.000001 and 1 s")
    members: dict[str, dict[str, Any]] = {}
    for row in doc.get("members") or []:
        name = _identifier(row.get("name"), "a member's name")
        if name in members:
            raise BuilderError(f"two members are called {name}")
        many = partmath.count_of(row, names, name)
        stands = [f"{name}_{k}" for k in range(1, many + 1)] if row.get("count") not in (None, "", 1) else [name]
        found = members[name] = {"stands": stands, "ports": {}, "inside": {}}
        plain = library.get(row.get("part") or "") or {}
        words = {key for has in (plain.get("settings"), plain.get("parameters")) if isinstance(has, dict) for key, value in has.items() if isinstance(value, str)}
        for k, one in enumerate(stands, 1):
            scope = {**names, "i": float(k), "n": float(len(stands))}
            values = {key: partmath.evaluate(value, scope, f"{one}, {key}") if not isinstance(value, bool) and not (isinstance(value, str) and key in words) else value for key, value in (row.get("set") or {}).items() if value not in (None, "")}
            if k > 1 and found["last"] == values:         # as the one before: nothing new to work out
                ports, inside = found["ports"][stands[0]], found["inside"][stands[0]]
            else:
                ports, inside = _ports(row, library, values, stack)
            found["last"] = values
            found["ports"][one], found["inside"][one] = ports, inside
            if inside:
                parts += [{**p, "path": (one, *p["path"])} for p in inside["parts"]]
                wires += [tuple(((one, *path), pin) for path, pin in wire) for wire in inside["wires"]]
                links += [(what, *(((one, *path), pin) for path, pin in ends)) for what, *ends in inside["links"]]
                notes += [n for n in inside["notes"] if n not in notes]
                steps_wanted += [inside["step"]] if inside["step"] else []
            else:
                parts.append({"path": (one,), "member": name, "set": values, **({"doc": row["doc"]} if row.get("doc") else {"part": row["part"]})})
            if len(parts) > MOST_PARTS:
                raise BuilderError(f"more than {MOST_PARTS} parts")
    if not members:
        raise BuilderError("add a member: a part of the library, or another system")
    twice = sorted({s for m in members.values() for s in m["stands"] if sum(s in q["stands"] for q in members.values()) > 1})
    if twice:
        raise BuilderError(f"two members are called {', '.join(twice)}")

    def real(one: str, port: dict[str, Any]) -> tuple[tuple[str, ...], str]:
        """The pin of a part behind a pin of a member: a nested system only passes it on."""
        return ((one, *port["to"][0]), port["to"][1]) if port.get("to") else ((one,), port["name"])

    def port_of(one: str, member: str, pin: str, what: str) -> dict[str, Any]:
        ports = members[member]["ports"][one]
        port = next((p for p in ports if p["name"] == pin), None)
        if port is None:
            near = [p["name"] for p in ports if pin.lower() in p["name"].lower() or p["name"].lower() in pin.lower()][:3] or [p["name"] for p in ports[:4]]
            raise BuilderError(f"{what}: {one} has no pin {pin}" + (f". It has {', '.join(near)}{' …' if len(ports) > len(near) else ''}" if near else ""))
        return port

    for number, wire in enumerate(doc.get("wires") or [], 1):
        what = f"wire {number}"
        ends = [_end(wire.get(side), what) for side in ("a", "b")]
        for name, _ in ends:
            if name not in members:
                raise BuilderError(f"{what}: there is no member {name}")
        (a, pin_a), (b, pin_b) = ends
        stand_a, stand_b = members[a]["stands"], members[b]["stands"]
        if len(stand_a) > 1 and len(stand_b) > 1 and len(stand_a) != len(stand_b):
            raise BuilderError(f"{what}: {len(stand_a)} {a} cannot go to {len(stand_b)} {b}, one to each")
        steps = max(len(stand_a), len(stand_b))
        if wire.get("times") not in (None, "") and steps == 1:          # many pins of one member: servo_{i} for i = 1 … times
            steps = partmath.count_of({"count": wire["times"]}, names, what)
        chain = a == b and len(stand_a) > 1                               # each to the next one
        made = 0
        for k in range(1, steps + 1 - (1 if chain and not wire.get("ring") else 0)):
            scope = {**names, "i": float(k), "n": float(steps)}
            one_a = stand_a[k - 1 if len(stand_a) > 1 else 0]
            one_b = stand_b[(k % steps if chain else k - 1) if len(stand_b) > 1 else 0]
            text_a, text_b = partmath.in_text(pin_a, scope, what), partmath.in_text(pin_b, scope, what)
            pairs = [(text_a, text_b)]
            if "*" in text_a or "*" in text_b:
                if text_a.count("*") != 1 or text_b.count("*") != 1:
                    raise BuilderError(f"{what}: give both ends one *, for example motion.* to robot.*_target")
                (la, _, ra), (lb, _, rb) = text_a.partition("*"), text_b.partition("*")
                there = {p["name"]: p["direction"] for p in members[b]["ports"][one_b]}
                pairs = [(p["name"], other) for p in members[a]["ports"][one_a] if fnmatch.fnmatchcase(p["name"], text_a.replace("[", "[[]"))
                         and len(p["name"]) >= len(la + ra) and there.get(other := lb + p["name"][len(la): len(p["name"]) - len(ra)] + rb, p["direction"]) != p["direction"]]
            for x, y in pairs:
                port_a, port_b = port_of(one_a, a, x, what), port_of(one_b, b, y, what)
                if port_a.get("link") or port_b.get("link"):
                    if port_a.get("link") != port_b.get("link"):
                        names_ = {"can": "a CAN bus", "serial": "a serial line", None: "a single pin"}
                        raise BuilderError(f"{what}: {one_a}.{x} is {names_[port_a.get('link')]}, {one_b}.{y} is {names_[port_b.get('link')]}")
                    if (one_a, x) == (one_b, y):
                        raise BuilderError(f"{what}: {one_a}.{x} goes to itself")
                    links.append((port_a["link"], real(one_a, port_a), real(one_b, port_b)))
                    made += 1
                    continue
                if port_a["direction"] == port_b["direction"] and "bidir" not in (port_a["direction"], port_b["direction"]):
                    raise BuilderError(f"{what}: {one_a}.{x} and {one_b}.{y} are both {'inputs' if port_a['direction'] == 'in' else 'outputs'}")
                first, second = (port_a, port_b), (real(one_a, port_a), real(one_b, port_b))
                if port_a["direction"] == "in":
                    first, second = first[::-1], second[::-1]
                wires.append(second)
                made += 1
                units = [str(p.get("unit") or "") for p in first]
                if all(units) and units[0].replace("·", "*") != units[1].replace("·", "*"):
                    text = f"{wire['a']} to {wire['b']}: {units[0]} into {units[1]}, " + ("converted" if conversion(*units) else "which cannot be converted")
                    if text not in notes:
                        notes.append(text)
        if not made:
            raise BuilderError(f"{what}: no pin of {a} and {b} fits {pin_a} to {pin_b}")
    fed: dict[Any, Any] = {}
    for source, target in wires:
        if fed.setdefault(target, source) != source:
            raise BuilderError(f"{'.'.join(target[0])}.{target[1]} is fed twice: by {'.'.join(fed[target][0])}.{fed[target][1]} and by {'.'.join(source[0])}.{source[1]}")
    pins = []
    for row in doc.get("pins") or []:
        what = f"the pin {row.get('name') or ''}".strip()
        name, pin = _end(row.get("to"), what)
        if name not in members:
            raise BuilderError(f"{what}: there is no member {name}")
        for k, one in enumerate(members[name]["stands"], 1):
            text = partmath.in_text(pin, {**names, "i": float(k), "n": float(len(members[name]["stands"]))}, what)
            hits = [p for p in members[name]["ports"][one] if fnmatch.fnmatchcase(p["name"], text.replace("[", "[[]"))] if "*" in text else [port_of(one, name, text, what)]
            for port in hits:
                own = str(row.get("name") or "*")
                if "*" in own:
                    left, _, right = text.partition("*") if "*" in text else ("", "", "")
                    own = own.replace("*", port["name"][len(left): len(port["name"]) - len(right)] if "*" in text else port["name"])
                if len(members[name]["stands"]) > 1:
                    own += f"_{k}"
                pins.append({"name": _identifier(own, what), "direction": port["direction"], "unit": port.get("unit", ""), "to": real(one, port), **({"link": port["link"]} if port.get("link") else {})})
    twice = sorted({p["name"] for p in pins if sum(q["name"] == p["name"] for q in pins) > 1})
    if twice:
        raise BuilderError(f"two pins are called {', '.join(twice[:4])}")
    return {"parts": parts, "wires": list(dict.fromkeys(wires)), "links": list(dict.fromkeys(links)), "pins": pins, "notes": notes, "values": names, "step": min(steps_wanted, default=None),
            "members": {name: {"stands": m["stands"], "ports": [{k: p.get(k, "") for k in ("name", "direction", "unit", "link")} for p in m["ports"][m["stands"][0]]], "system": bool(m["inside"][m["stands"][0]])} for name, m in members.items()}}


def check(doc: dict[str, Any]) -> dict[str, Any]:
    """For the editor: its pins, its size, its members with their pins, and what stays unconnected."""
    library = _library()
    plan = expand(doc, library)
    fed = {target for _, target in plan["wires"]}
    warnings = [note for note in plan["notes"] if "cannot" in note]
    return {"inputs": [{"name": p["name"], "unit": p["unit"]} for p in plan["pins"] if p["direction"] == "in"], "outputs": [{"name": p["name"], "unit": p["unit"]} for p in plan["pins"] if p["direction"] == "out"],
            "warnings": warnings, "notes": [n for n in plan["notes"] if n not in warnings], "members": plan["members"], "about": {"boards": sum(runs_firmware(library.get(p.get("part")) or {}) for p in plan["parts"]), "step": plan["step"], "parts": len(plan["parts"]), "wires": len(plan["wires"]) + len(plan["links"]), "fed": len(fed),
            "subsystems": len({p["path"][:-1] for p in plan["parts"]} - {()})}, "tree": outline(plan)}


def outline(plan: dict[str, Any]) -> dict[str, Any]:
    root: dict[str, Any] = {"name": "", "parts": [], "children": {}}
    for p in plan["parts"]:
        at = root
        for step in p["path"][:-1]:
            at = at["children"].setdefault(step, {"name": step, "parts": [], "children": {}})
        at["parts"].append(p["path"][-1])

    def listed(node: dict[str, Any]) -> dict[str, Any]:
        return {"name": node["name"], "parts": node["parts"], "children": [listed(c) for c in node["children"].values()]}
    return listed(root)


def keep_members(doc: dict[str, Any], folder: Path, save: Any) -> dict[str, Any]:
    """Before a system is saved: the parts it brings along become parts of the library, and it names them."""
    doc = copy.deepcopy(doc)
    for row in doc.get("members") or []:
        inner = row.pop("doc", None)
        if not inner:
            continue
        base = name = re.sub(r"[^a-z0-9_]+", "_", f"{doc['id']}_{row['name']}".lower())
        k = 1
        while (folder / f"{name}.part.json").is_file():               # never over a part that is there already
            k += 1
            name = f"{base}_{k}"
        done = save({"description": f"Part of {doc['name']}", **inner, "id": name, "name": inner.get("name") or f"{doc['name']}: {row['name']}"}, folder)
        row["part"] = done["part"]
    return doc


# -- on the schematic --------------------------------------------------------------------------------------------------------
def _port(node: dict[str, Any], name: str) -> dict[str, Any] | None:
    ports = node.get("ports") or []
    return next((p for p in ports if p["name"] == name), None) or next((p for p in ports if p["name"] == f"{node['id']}.{name}"), None)


def set_values(node: dict[str, Any], part: dict[str, Any], values: dict[str, Any], root: Path, signals: dict[str, Any]) -> None:
    """Give a placed part values of its own."""
    from . import partkinds
    from .document import instance_ports
    if not values:
        return
    if node["kind"] != "instance":
        unknown = [k for k in values if k not in node["settings"]]
        if unknown:
            raise BuilderError(f"{node['id']}: {part['name']} has no setting {unknown[0]}. It has {', '.join(k for k, v in node['settings'].items() if isinstance(v, (int, float)))}")
        node["settings"].update(values)
        if node["kind"] == "source" and "value" in values:
            signals[f"{node['id']}.value"]["initial"] = float(values["value"])
        if node["kind"] == "source" and "unit" in values:                      # so that its wires convert
            signals[f"{node['id']}.value"]["unit"] = str(values["unit"])
        return
    options = node["spec"].setdefault("options", {})
    if options.get("backend") == "renode":               # a program: what its inputs have until something is wired to them
        inputs = {p["name"].removeprefix(f"{node['id']}."): p["signal"] for p in node["ports"] if p["direction"] == "in" and p.get("signal") in signals}
        unknown = [k for k in values if k not in inputs]
        if unknown:
            raise BuilderError(f"{node['id']}: {part['name']} has no input {unknown[0]}" + (f". It has {', '.join(sorted(inputs)[:8])}" if inputs else ""))
        for name, value in values.items():
            signals[inputs[name]]["initial"] = float(value)
        return
    own = {row["name"] for row in (part.get("values") or [])} if isinstance(part.get("values"), list) else set()
    if part.get("made") in (*partkinds.MODELLED, "electrical") and set(values) <= own:
        node["spec"]["model"] = partkinds.variant(part, values, root)
        options["values"] = dict(values)
        return
    known = {**(part.get("parameters") or {}), **(options.get("parameters") or {})}
    names = own | set(known) | set(_arguments(node["spec"], root))
    unknown = [k for k in values if k not in names]
    if unknown:
        raise BuilderError(f"{node['id']}: {part['name']} has no parameter {unknown[0]}" + (f". It has {', '.join(sorted(names)[:8])}" if names else ""))
    options["parameters"] = {**(options.get("parameters") or {}), **values}
    node["ports"] = instance_ports(node["spec"], root, signals, [])


def _reshape(node: dict[str, Any], companions: list[dict[str, Any]], root: Path) -> None:
    """The 3-D body of a mechanism as its values make it: longer links, shorter cables."""
    from .. import mechanism
    from ..adapters.python_model import load_plant_class
    given = {k: float(v) for k, v in (node["spec"]["options"].get("parameters") or {}).items() if isinstance(v, (int, float))}
    for other in companions:
        if "model" in (other.get("settings") or {}):
            other["settings"]["model"] = mechanism.body(mechanism.written_out(load_plant_class(str(node["spec"]["model"]), root).doc, given))


def _arguments(spec: dict[str, Any], root: Path) -> list[str]:
    import inspect

    from ..adapters.python_model import load_plant_class
    if (spec.get("options") or {}).get("backend") != "python":
        return []
    try:
        return [p.name for p in inspect.signature(load_plant_class(str(spec["model"]), root)).parameters.values() if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)]
    except Exception:                                    # noqa: BLE001 - then nothing is known of it
        return []


def join(graph: dict[str, Any], nodes: dict[str, dict[str, Any]], source: tuple[str, str], target: tuple[str, str], number: int) -> None:
    """One wire, as static/ops.js connects two pins; with a coupling when the units have to be converted."""
    a, b = nodes[source[0]], nodes[target[0]]
    out, into = _port(a, source[1]), _port(b, target[1])
    if out is None or into is None:
        raise BuilderError(f"{'.'.join(source if out is None else target)}: there is no such pin on the placed part")
    if out.get("kind") == "event" and str(out["name"]).startswith(("uart:", "display:")) and b["kind"] == "instrument":
        into["signal"] = out["signal"]                   # a console on a serial monitor, a picture on a display
        return
    if "event" in (out.get("kind"), into.get("kind")):
        if out.get("kind") != into.get("kind"):
            raise BuilderError(f"{'.'.join(source)} and {'.'.join(target)}: messages and values cannot be joined")
        topic = out.get("signal") or f"{a['id']}.{out.get('event') or 'tx'}"
        for node, port in ((a, out), (b, into)):
            port["signal"] = topic
            options = node["spec"]["options"]
            if port["name"].startswith("event:"):
                options.setdefault("events" if port["direction"] == "out" else "subscribe", {})[port["event"]] = topic
            elif re.match(r"^can\d*:tx", port["name"]):
                options.setdefault("can", {})["publish"] = topic
            elif re.match(r"^can\d*:rx", port["name"]):
                have = options.setdefault("can", {}).get("subscribe") or []
                have = [have] if isinstance(have, str) else list(have)
                options["can"]["subscribe"] = have + ([topic] if topic not in have else [])
        return
    signals = graph["signals"]
    if not out.get("signal"):
        name = f"{a['id']}.{re.sub(r'[^A-Za-z0-9_]+', '_', out['name']).strip('_')}"
        out["signal"] = a["spec"]["options"].setdefault("outputs", {})[out["name"]] = name
        signals.setdefault(name, {"domain": a.get("domain") or "environment", "unit": out.get("unit") or "", "initial": 0.0})
    signal = out["signal"]
    unit_a = str((signals.get(signal) or {}).get("unit") or out.get("unit") or "")
    unit_b = str(into.get("unit") or "")
    wire: dict[str, Any] = {"id": f"s{number}", "source": {"node": a["id"], "port": out["name"]}, "target": {"node": b["id"], "port": into["name"]}}
    change = conversion(unit_a, unit_b) if unit_a and unit_b and unit_a != unit_b else None
    if b["kind"] in ("instrument", "scene"):
        into["signal"] = signal
        wire.update(kind="probe", signal=signal)
    elif b["kind"] == "instance" and into.get("mappable") and not change:
        into["signal"] = b["spec"]["options"].setdefault("inputs", {})[into["name"]] = signal
        wire.update(kind="net", signal=signal)
    elif into.get("signal") or (change and into.get("mappable")):
        if not into.get("signal"):
            own = f"{b['id']}.{into['name']}"
            into["signal"] = b["spec"]["options"].setdefault("inputs", {})[into["name"]] = own
            signals[own] = {"domain": b.get("domain") or "environment", "unit": unit_b, "initial": 0.0}
        spec = {} if not change else {"gain": change[0], **({"offset": change[1]} if change[1] else {})}
        wire.update(kind="coupling", signal=signal, target_signal=into["signal"], spec=spec)
    else:
        raise BuilderError(f"{'.'.join(target)} has no signal to drive")
    graph["wires"].append(wire)


def place(graph: dict[str, Any], part_id: str, x: float = 0, y: float = 0) -> dict[str, Any]:
    """The project with the system ``part_id`` in it: {graph, made: [node ids], name}."""
    from .document import bus_node_id, graph_from_raw, raw_from_graph
    from . import partlooks
    from .parts import instantiate_part
    library = _library()
    part = library.get(part_id)
    if part is None or part.get("made") != "system":
        raise LookupError(f"there is no system {part_id} in the library")
    plan = expand(part["system"], library, stack=(part_id,))
    root = Path(str(graph.get("root") or "."))
    graph = copy.deepcopy(graph)
    graph.setdefault("signals", {}), graph.setdefault("wires", []), graph.setdefault("nodes", [])
    taken = {n["id"] for n in graph["nodes"]} | {g.get("id") for g in (graph.get("view") or {}).get("groups") or []}
    top, k = part["nodeBase"], 1
    while any(t == top or str(t).startswith(f"{top}_") for t in taken):
        k += 1
        top = f"{part['nodeBase']}_{k}"
    ids = {p["path"]: "_".join((top, *p["path"])) for p in plan["parts"]}
    if len(set(ids.values())) < len(ids):
        raise BuilderError("two parts would get the same name on the schematic: rename a member")
    made: list[str] = []
    nodes: dict[str, dict[str, Any]] = {}
    groups: dict[tuple[str, ...], list[str]] = {}
    for p in plan["parts"]:
        ident, item = ids[p["path"]], library[p["part"]]
        done = instantiate_part(p["part"] if item.get("made") == "version" else copy.deepcopy(item), ident, root, graph["signals"])
        node = done["node"]
        node["label"] = ident
        graph["signals"].update(done["signals"])
        set_values(node, item, p["set"], root, graph["signals"])
        if item.get("made") == "mechanism" and p["set"]:
            _reshape(node, done.get("companions") or [], root)
        mine = [node]
        for other in done.get("companions") or []:
            if item.get("made") != "mechanism" and "model" in (other.get("settings") or {}):
                partlooks.beside(other, [*graph["nodes"], *nodes.values()])
            other = {key: v for key, v in other.items() if key not in ("dx", "dy")} | {"_off": (other.get("dx", 0), other.get("dy", 0))}
            mine.append(other)
        for one in mine:
            nodes[one["id"]] = one
            made.append(one["id"])
            groups.setdefault(p["path"][:-1], []).append(one["id"])
    for source, target in plan["wires"]:                 # a button of a board gives way to what the system wires there
        into = _port(nodes[ids[target[0]]], target[1]) or {}
        for ident in [i for i, n in nodes.items() if n["kind"] == "source" and into.get("signal") and i not in ids.values()
                      and any(p.get("signal") == into["signal"] for p in n["ports"])]:
            nodes.pop(ident)
            made.remove(ident)
            for members in groups.values():
                if ident in members:
                    members.remove(ident)
    for number, (source, target) in enumerate(plan["wires"], 1):
        join(graph, nodes, (ids[source[0]], source[1]), (ids[target[0]], target[1]), number + len(graph["wires"]) + 1000)
    topics = _link(graph, nodes, ids, plan["links"], top, root)
    settle(graph, nodes)
    if plan["step"] and float(graph.get("step_seconds") or 0.001) > plan["step"]:
        graph["step_seconds"] = plan["step"]
    extra = graph.setdefault("extra", {})
    if sum(((n.get("spec") or {}).get("options") or {}).get("backend") == "renode" for n in graph["nodes"] + list(nodes.values())) > 1 and not extra.get("scheduler"):
        extra["scheduler"] = {"parallel": True}          # several processors: each in a Renode of its own, side by side
    _arrange(nodes, groups, plan["wires"] + [(a, b) for _, a, b in plan["links"]], ids, x, y)
    graph["nodes"] += [nodes[i] for i in made]
    raw = raw_from_graph(graph)
    low = max((n["y"] + 60 + 20 * len(n["ports"]) for n in nodes.values()), default=y)
    for k, topic in enumerate(topics):                   # the buses in a row under the parts
        raw["metadata"]["gui"].setdefault("layout", {})[bus_node_id(topic)] = [min(n["x"] for n in nodes.values()) + 220 * k, round(low / 10) * 10 + 60]
    view = raw["metadata"]["gui"].setdefault("view", {})
    for path, members in groups.items():
        view.setdefault("groups", []).append({"id": "_".join((top, *path)) + "_group", "label": path[-1] if path else top, "path": "/".join((top, *path)), "members": members})
    folder = Path(graph["path"]) if graph.get("path") else None
    fresh = graph_from_raw(raw, root, folder)
    fresh["path"] = graph.get("path")
    if graph.get("system"):
        fresh["system"] = graph["system"]
    return {"graph": fresh, "made": made, "name": top, "notes": plan["notes"], "step": plan["step"]}


def places(graph: dict[str, Any]) -> dict[str, str]:
    """The place of every part that has one: {node id: "machine/subsystem"} (clusters.js ``places`` says the same)."""
    ids, at = {n["id"] for n in graph.get("nodes") or []}, {}
    for ident, path in ((((graph.get("extra") or {}).get("metadata") or {}).get("system") or {}).get("instances") or {}).items():
        if ident in ids:
            way = str(path).split(".")
            at[ident] = "/".join(way[:-1]) or way[0]
    groups = [(str(g.get("path") or g.get("label") or g["id"]).strip("/"), g["members"]) for g in (graph.get("view") or {}).get("groups") or []
              if isinstance(g, dict) and g.get("id") and isinstance(g.get("members"), list)]
    for path, members in sorted(groups, key=lambda g: len(g[0].split("/"))):       # the deepest group a part is in is its own
        at.update({m: path for m in members if m in ids and path})
    return at


def tree(graph: dict[str, Any]) -> dict[str, Any]:
    """Machine, subsystems, parts: {name, path, parts, children, all}."""
    at = places(graph)
    root: dict[str, Any] = {"name": graph.get("name") or "project", "path": "", "parts": [], "children": [], "all": []}
    for node in graph.get("nodes") or []:
        here = root
        here["all"].append(node["id"])
        way = [w for w in at.get(node["id"], "").split("/") if w]
        for k, name in enumerate(way):
            path = "/".join(way[:k + 1])
            found = next((c for c in here["children"] if c["path"] == path), None)
            if found is None:
                found = {"name": name, "path": path, "parts": [], "children": [], "all": []}
                here["children"].append(found)
            here = found
            here["all"].append(node["id"])
        here["parts"].append(node["id"])
    return root


def settle(graph: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> None:
    """The signals begin with what the parts say at the start, so that nothing jumps there from 0 in the first step."""
    from ..adapters.python_model import load_plant_class
    signals, root, plants = graph["signals"], Path(str(graph.get("root") or ".")), []
    for node in nodes.values():
        options = (node.get("spec") or {}).get("options") or {}
        if options.get("backend") != "python":
            continue
        try:
            plant = load_plant_class(str(node["spec"]["model"]), root)(**(options.get("parameters") or {}))
            plants.append((plant, plant.initial_state(), options))
        except Exception:                                # noqa: BLE001 - it says so itself when the project runs
            continue
    for _ in range(2):                                   # what is computed from another part's value sees it the second time
        for plant, state, options in plants:
            try:
                given = {pin: float((signals.get(name) or {}).get("initial") or 0.0) for pin, name in (options.get("inputs") or {}).items()}
                now = plant.output(0.0, state, given)
            except Exception:                            # noqa: BLE001
                continue
            for pin, name in (options.get("outputs") or {}).items():
                value = now.get(pin)
                if name in signals and isinstance(value, (int, float)) and math.isfinite(value):
                    signals[name]["initial"] = round(float(value), 9)


def _arrange(nodes: dict[str, dict[str, Any]], groups: dict[tuple[str, ...], list[str]], wires: list[Any], ids: dict[Any, str], x: float, y: float) -> None:
    """Each subsystem a block of its own, inside it from the source to the reader; the blocks in rows."""
    feeds: dict[str, set[str]] = {}
    for (a, _), (b, _) in wires:
        feeds.setdefault(ids[b], set()).add(ids[a])
    tall = lambda n: 60 + 20 * max(sum(p["direction"] == "in" for p in n["ports"]), sum(p["direction"] != "in" for p in n["ports"]), 2)      # noqa: E731
    def width(node: dict[str, Any]) -> float:            # schematic.js nodeSize: the pins of a bus also say its name, which makes a box wide
        long = {side: max((len(str(p.get("label") or p["name"])) if p.get("kind") != "event" else len(str(p["name"])) + 3 + len(str(p.get("signal") or "")) for p in node["ports"] if p["direction"] == side), default=0)
                for side in ("in", "out")}
        return min(440.0, 6.1 * (long["in"] + long["out"]) + 34) if any(p.get("kind") == "event" for p in node["ports"]) else 210.0
    left, top, row = x, y, 0.0
    wide = max(1400.0, 330.0 * math.sqrt(len(nodes)))
    for path in sorted(groups, key=lambda q: (len(q), q)):
        members, level = groups[path], {}

        def depth(one: str, seen: frozenset[str] = frozenset()) -> int:
            if one in level:
                return level[one]
            if one in seen:
                return 0
            got = max((depth(f, seen | {one}) + 1 for f in feeds.get(one, ()) if f in members and f not in seen), default=0)
            if not seen:
                level[one] = got
            return got
        columns: dict[int, list[str]] = {}
        for one in members:
            follows = nodes[one].pop("_off", None)
            columns.setdefault(min(depth(one), 5) if follows is None else 6, []).append(one)
        used, at_x, low = sorted(columns), 0.0, 0.0
        spots: dict[str, tuple[float, float]] = {}
        for c in used:
            down, across = 0.0, 0.0
            for one in columns[c]:
                height = tall(nodes[one])
                if down and down + height > 1100:
                    down, across = 0.0, across + max(290.0, 80 + max(width(nodes[q]) for q in columns[c]))
                spots[one] = (at_x + across, down)
                down += height
                low = max(low, down)
            at_x += across + max(330.0, 120 + max(width(nodes[q]) for q in columns[c]))
        if left > x and left + at_x > x + wide:
            left, top, row = x, top + row + 120, 0.0
        for one, (dx, dy) in spots.items():
            nodes[one]["x"], nodes[one]["y"] = round((left + dx) / 10) * 10, round((top + dy) / 10) * 10
        left, row = left + at_x + 80, max(row, low)
