"""One schematic group used many times: copies that stay alike.

A group made by hand lives in ``metadata.gui.view.groups`` as ``{id, label, members}``. A group with copies also has
``reuse: {of, n, map, only}``: the definition it follows, its number, ``{role: node id}``, and ``only`` when edits to it
stay its own. The definitions are in ``view.blocks``::

    blocks: {motor: {nodes: {role: part}, signals: {...}, couplings: [...], schematic: [...], ports: [...]}}

A definition is written with the names of the first copy (its *roles*). A signal belongs to the group when no part
outside produces it, a topic when no part outside is on it; those get a name of their own in every copy
(``motor1.speed`` -> ``motor1_2.speed``). What comes from outside is one copy's own business: it is ``OUTSIDE`` in the
definition, and an edit of the group never touches it.

``sync`` compares each copy with the definition; what differs was edited, and goes to the others.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any, Callable

import yaml

from .document import bus_node_id, graph_from_raw, raw_from_graph

OUTSIDE = "@outside"
MOST = 200
#: keys whose strings are names of signals or topics, however deep
NAMES = {"inputs", "outputs", "events", "subscribe", "publish", "columns", "channels", "signal"}
#: of one emulator, not of the design: two must not share it
OWN_OPTIONS = ("port", "monitor_port", "gdb_port")
_GONE = object()


class GroupError(ValueError):
    """The group cannot be copied or connected as asked."""


# -- a project document, with the groups in it -----------------------------------------------------------------------------
class _Doc:
    def __init__(self, graph: dict[str, Any]) -> None:
        self.given = graph
        self.root = Path(str(graph.get("root") or "."))
        self.raw = copy.deepcopy(raw_from_graph(graph))    # the caller's graph stays as it is
        self.graph = self._derive()
        self.gui = self.raw["metadata"]["gui"]
        self.view = self.gui.setdefault("view", {})
        self.nodes = {n["id"]: n for n in self.graph["nodes"]}
        self.used = {**self.raw.get("simulators", {}), **self.raw.get("instances", {}), **{n["id"]: n for n in self.gui["nodes"]}}

    def _derive(self) -> dict[str, Any]:
        path = Path(self.given["path"]) if self.given.get("path") else None
        fresh = graph_from_raw(self.raw, self.root, path)
        fresh["path"] = self.given.get("path")
        if self.given.get("system"):
            fresh["system"] = self.given["system"]
        return fresh

    def done(self) -> dict[str, Any]:
        return self._derive()

    def groups(self) -> list[dict[str, Any]]:
        return self.view.setdefault("groups", [])

    def part(self, node_id: str) -> dict[str, Any] | None:
        """A part as the definition keeps it: the spec of an instance, or a gadget of the Lab."""
        node = self.nodes.get(node_id)
        if node is None or node_id not in self.used:
            return None
        if node["kind"] != "instance":
            item = next(n for n in self.gui["nodes"] if n["id"] == node_id)
            return {"gadget": {k: v for k, v in item.items() if k not in ("id", "label")}}
        spec = copy.deepcopy(self.used[node_id])
        spec["domain"] = node.get("domain")
        options = spec.get("options") or {}
        for key in OWN_OPTIONS:
            options.pop(key, None)
        if options.get("bindings"):                        # its names are in a file: they have to be here to differ
            options["inline_bindings"] = [*self._bindings(node_id, str(options.pop("bindings"))), *(options.get("inline_bindings") or [])]
        return {"spec": spec}

    def _bindings(self, node_id: str, name: str) -> list[dict[str, Any]]:
        try:
            raw = yaml.safe_load((self.root / name).read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as error:
            raise GroupError(f"{node_id}: its bindings {name} cannot be read: {error}") from None
        if not isinstance(raw, dict) or not isinstance(raw.get("bindings"), list):
            raise GroupError(f"{node_id}: its bindings {name} have a form that cannot be copied")
        return raw["bindings"]


def _signal_port(port: dict[str, Any]) -> bool:
    return port.get("kind") != "event" or str(port["name"]).startswith(("uart:", "display:"))


class _Names:
    """The names of one copy: which are its own, and what they are called in the definition."""

    def __init__(self, doc: _Doc, group: dict[str, Any]) -> None:
        reuse = group.get("reuse") or {}
        self.n = int(reuse.get("n") or 1)
        parts = [m for m in group["members"] if m in doc.used]
        self.map = {role: node for role, node in (reuse.get("map") or {}).items() if node in parts}
        for node in parts:                                 # a part put into the copy since
            if node not in self.map.values():
                self.map[self._role(node)] = node
        self.role = {node: role for role, node in self.map.items()}
        inside, made, topics, seen = set(parts), set(), set(), set()
        for node in doc.graph["nodes"]:
            if node["kind"] in ("bus", "terminal"):
                continue
            for port in node["ports"]:
                name = port.get("signal")
                if not name:
                    continue
                if node["id"] in inside:
                    # an input that only reads a name does not make it the group's: its source may be gone
                    reads = _signal_port(port) and port["direction"] == "in" and (port.get("mappable") or node["kind"] != "instance")
                    if not reads:
                        seen.add(str(name))
                elif not _signal_port(port):
                    topics.add(str(name))
                elif port["direction"] == "out":
                    made.add(str(name))
        self.own = seen - made - topics

    def _role(self, node: str) -> str:
        role = node[: -len(f"_{self.n}")] if self.n > 1 and node.endswith(f"_{self.n}") else node
        while role in self.map:
            role += "x"
        return role

    def canonical(self, name: str) -> str:
        if name not in self.own:
            return OUTSIDE
        head, dot, rest = name.partition(".")
        if dot and head in self.role:
            return f"{self.role[head]}.{rest}"
        return name[: -len(f"_{self.n}")] if self.n > 1 and name.endswith(f"_{self.n}") else name

    def local(self, name: str) -> str:
        head, dot, rest = name.partition(".")
        if dot and head in self.map:
            return f"{self.map[head]}.{rest}"
        return f"{name}_{self.n}" if self.n > 1 else name


def _walk(value: Any, change: Callable[[str, str], Any], key: str = "", named: bool = False) -> Any:
    """``value`` with every signal or topic name changed; empty entries go."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            names = named or str(k) in NAMES
            made = _walk(v, change, str(k), names)
            if made is not _GONE and not (names and (made is None or made == {})):
                out[k] = made
        return out
    if isinstance(value, list):
        return [v for v in (_walk(item, change, key, named) for item in value) if v is not _GONE]
    return change(value, key) if named and isinstance(value, str) else value


def _part_walk(part: dict[str, Any], change: Callable[[str, str], Any]) -> dict[str, Any]:
    """Names are in the options of a spec and in the channels of a gadget; nothing else is touched."""
    if "gadget" in part:
        gadget = dict(part["gadget"])
        channels = _walk(gadget.pop("channels", None) or {}, change, named=True)
        return {"gadget": {**copy.deepcopy(gadget), **({"channels": channels} if channels else {})}}
    spec = copy.deepcopy(part["spec"])
    if spec.get("options"):
        spec["options"] = _walk(spec["options"], change)
    return {"spec": spec}


# -- the definition --------------------------------------------------------------------------------------------------------
def _define(doc: _Doc, group: dict[str, Any], names: _Names) -> dict[str, Any]:
    """What a copy is now, in the names of the definition."""
    nodes = {}
    for role, node in names.map.items():
        part = doc.part(node)
        if part:
            nodes[role] = _part_walk(part, lambda name, _key: names.canonical(name))
    couplings = [{**c, "source": names.canonical(c["source"]), "target": names.canonical(c["target"])}
                 for c in doc.raw.get("couplings") or [] if c["source"] in names.own and c["target"] in names.own]
    schematic = [{side: {"node": names.role[w[side]["node"]], "port": _port(w[side]["port"], names.canonical, names.own)} for side in ("source", "target")}
                 for w in doc.gui.get("schematic_wires") or [] if w["source"]["node"] in names.role and w["target"]["node"] in names.role]
    ports = [{"name": p["name"], "role": names.role[p["node"]], "port": _port(p["port"], names.canonical, names.own)}
             for p in group.get("ports") or [] if p.get("node") in names.role]
    signals = {names.canonical(s): copy.deepcopy(spec) for s, spec in (doc.raw.get("signals") or {}).items() if s in names.own}
    order = lambda c: (str(c["source"]), str(c["target"]))                     # noqa: E731
    return {"nodes": nodes, "signals": signals, "couplings": sorted(couplings, key=order), "schematic": sorted(schematic, key=order), "ports": ports}


def _port(port: str, change: Callable[[str], str], known: set[str] | None = None) -> str:
    """The pins of a board are called after their signals."""
    name, colon, side = port, "", ""
    if port.endswith(":in"):
        name, colon, side = port[:-3], ":", "in"
    if known is not None and name not in known:
        return port
    return f"{change(name)}{colon}{side}"


def _fold(old: Any, new: Any) -> Any:
    """The definition after an edit: ``new``, but what ``new`` has from outside stays as it was."""
    if new == OUTSIDE:
        return OUTSIDE if old is _GONE else old
    if isinstance(new, dict):
        before = old if isinstance(old, dict) else {}
        out = {k: _fold(before.get(k, _GONE), v) for k, v in new.items()}
        for k, v in before.items():
            if k in new:
                continue
            if v == OUTSIDE:
                out[k] = v
            elif isinstance(v, dict) and k in NAMES:       # all its names gone but those from outside
                kept = {a: b for a, b in v.items() if b == OUTSIDE}
                if kept:
                    out[k] = kept
        return out
    if isinstance(new, list) and isinstance(old, list) and len(new) == len(old):
        return [_fold(a, b) for a, b in zip(old, new)]
    return new


def _merge(old: Any, new: Any, now: Any) -> Any:
    """What the edit from ``old`` to ``new`` makes of a copy that is ``now``: only what was edited changes in it."""
    if new is not _GONE and old is not _GONE and new == old:
        return now
    if new is _GONE:
        return now if now == OUTSIDE else _GONE
    if new == OUTSIDE:
        return now
    if isinstance(new, dict) and (isinstance(now, dict) or now is _GONE):
        before, have = old if isinstance(old, dict) else {}, now if isinstance(now, dict) else {}
        out = {}
        for k in [*have, *(k for k in new if k not in have)]:
            if k in new or k in before:
                made = _merge(before.get(k, _GONE), new.get(k, _GONE), have.get(k, _GONE))
            else:
                made = have[k]
            if made is not _GONE:
                out[k] = made
        return out
    if isinstance(new, list) and isinstance(old, list) and isinstance(now, list) and len(new) == len(old) == len(now):
        return [v for v in map(_merge, old, new, now) if v is not _GONE]
    return new


def _outside_back(made: Any, now: Any, origin: Any) -> Any:
    """``OUTSIDE`` replaced by what the copy (or, for a new entry, the edited one) really has there."""
    if made == OUTSIDE:
        return now if isinstance(now, str) else origin if isinstance(origin, str) else _GONE
    if isinstance(made, dict):
        a, b = now if isinstance(now, dict) else {}, origin if isinstance(origin, dict) else {}
        out = {k: _outside_back(v, a.get(k, _GONE), b.get(k, _GONE)) for k, v in made.items()}
        return {k: v for k, v in out.items() if v is not _GONE}
    if isinstance(made, list):
        a, b = now if isinstance(now, list) else [], origin if isinstance(origin, list) else []
        out = [_outside_back(v, a[k] if k < len(a) else _GONE, b[k] if k < len(b) else _GONE) for k, v in enumerate(made)]
        return [v for v in out if v is not _GONE]
    return made


# -- writing a copy --------------------------------------------------------------------------------------------------------
def _write(doc: _Doc, node_id: str, part: dict[str, Any], role_label: str, like: str) -> None:
    layout = doc.gui.setdefault("layout", {})
    if "gadget" in part:
        item = {"id": node_id, "label": role_label, **copy.deepcopy(part["gadget"])}
        at = next((k for k, n in enumerate(doc.gui["nodes"]) if n["id"] == node_id), None)
        if at is None:
            doc.gui["nodes"].append(item)
        else:
            item["label"] = doc.gui["nodes"][at].get("label", role_label)
            doc.gui["nodes"][at] = item
        doc.used[node_id] = item
    else:
        spec = copy.deepcopy(part["spec"])
        section = "simulators" if node_id in (doc.raw.get("simulators") or {}) else "instances"
        before = (doc.raw.get(section) or {}).get(node_id) or {}
        for key in OWN_OPTIONS:
            if key in (before.get("options") or {}):
                spec.setdefault("options", {})[key] = before["options"][key]
        if section == "simulators":
            spec.pop("domain", None)
        doc.raw.setdefault(section, {})[node_id] = spec
        doc.used[node_id] = spec
    layout.setdefault(node_id, list(layout.get(like) or [0, 0]))


def _drop(doc: _Doc, node_id: str) -> None:
    for section in ("simulators", "instances"):
        (doc.raw.get(section) or {}).pop(node_id, None)
    doc.gui["nodes"] = [n for n in doc.gui["nodes"] if n["id"] != node_id]
    doc.gui.get("layout", {}).pop(node_id, None)
    doc.used.pop(node_id, None)
    own = f"{node_id}."
    doc.raw["signals"] = {s: v for s, v in doc.raw["signals"].items() if not s.startswith(own)}
    if doc.raw.get("couplings"):
        doc.raw["couplings"] = [c for c in doc.raw["couplings"] if not (c["source"].startswith(own) or c["target"].startswith(own))]
    if doc.gui.get("schematic_wires"):
        doc.gui["schematic_wires"] = [w for w in doc.gui["schematic_wires"] if node_id not in (w["source"]["node"], w["target"]["node"])]


def _wire(doc: _Doc, names: _Names, definition: dict[str, Any], before: set[str]) -> None:
    """The couplings and drawing wires inside a copy, as the definition has them."""
    inner = [{**c, "source": names.local(c["source"]), "target": names.local(c["target"])} for c in definition["couplings"]]
    kept = [c for c in doc.raw.get("couplings") or [] if not (c["source"] in before and c["target"] in before)]
    if kept or inner:
        doc.raw["couplings"] = kept + inner
    else:
        doc.raw.pop("couplings", None)
    nodes = set(names.map.values())
    known = {names.canonical(s) for s in names.own} | set(definition["signals"])
    wires = [{side: {"node": names.map[w[side]["node"]], "port": _port(w[side]["port"], names.local, known)} for side in ("source", "target")}
             for w in definition["schematic"] if w["source"]["node"] in names.map and w["target"]["node"] in names.map]
    others = [w for w in doc.gui.get("schematic_wires") or [] if not (w["source"]["node"] in nodes and w["target"]["node"] in nodes)]
    if wires or others:
        doc.gui["schematic_wires"] = others + wires


def _finish(doc: _Doc, group: dict[str, Any], names: _Names, definition: dict[str, Any], key: str) -> None:
    known = set(definition["signals"]) | {names.canonical(s) for s in names.own}
    group["members"] = [*names.map.values(), *(m for m in group["members"] if m not in doc.used and m in doc.nodes)]
    group["reuse"] = {**(group.get("reuse") or {}), "of": key, "n": names.n, "map": dict(names.map)}
    ports = [{"name": p["name"], "node": names.map[p["role"]], "port": _port(p["port"], names.local, known)} for p in definition["ports"] if p["role"] in names.map]
    if ports:
        group["ports"] = ports
    else:
        group.pop("ports", None)


def _group(doc: _Doc, group_id: str) -> dict[str, Any]:
    group = next((g for g in doc.groups() if g.get("id") == str(group_id).removeprefix("hand:")), None)
    if group is None:
        raise GroupError("make a group of the parts first (select them, then Group)")
    return group


def _step(doc: _Doc, group: dict[str, Any]) -> tuple[float, float]:
    """The room a closed group takes on the sheet."""
    pins = max(4, len(group.get("ports") or []))
    return 420.0, 110.0 + 20.0 * pins


def copies(graph: dict[str, Any], group_id: str, count: int, outside: str = "same") -> dict[str, Any]:
    """The graph with ``count`` of the group in all. ``outside``: what feeds the group feeds the copies too (``same``),
    or their inputs stay ``open``."""
    count = int(count)
    if not 1 <= count <= MOST:
        raise GroupError(f"1 to {MOST} copies")
    if outside not in ("same", "open"):
        raise GroupError("outside: same or open")
    doc = _Doc(graph)
    group = _group(doc, group_id)
    names = _Names(doc, group)
    if not names.map:
        raise GroupError("there is no part in the group that can be copied")
    if len(set(names.map)) != len([m for m in group["members"] if m in doc.used]):
        raise GroupError("the group has a part twice")
    blocks = doc.view.setdefault("blocks", {})
    key = (group.get("reuse") or {}).get("of")
    if not key or key not in blocks:
        base = re.sub(r"[^a-z0-9]+", "_", str(group.get("label") or "group").lower()).strip("_") or "group"
        key, k = base, 2
        while key in blocks:
            key, k = f"{base}_{k}", k + 1
    now = _define(doc, group, names)
    definition = blocks[key] = _fold(blocks[key], now) if key in blocks else now
    _finish(doc, group, names, definition, key)
    family = [g for g in doc.groups() if (g.get("reuse") or {}).get("of") == key]
    numbers = {int(g["reuse"]["n"]) for g in family}
    label = re.sub(r"\s+\d+$", "", str(group.get("label") or key))
    if len(family) == 1 and count > 1 and group["label"] == label:
        group["label"] = f"{label} {names.n}"
    layout = doc.gui.setdefault("layout", {})
    spots = [layout.get(m) or [0, 0] for m in names.map.values()]
    left, top = min(p[0] for p in spots), min(p[1] for p in spots)
    wide, high = _step(doc, group)
    columns = max(1, min(12, round((count * high / wide) ** 0.5 * 1.3)))
    taken_ids = {n["id"] for n in doc.graph["nodes"]}
    taken_names = set(doc.raw["signals"]) | {str(p["signal"]) for n in doc.graph["nodes"] for p in n["ports"] if p.get("signal")}
    group_ids = {g["id"] for g in doc.groups()}
    parts = {role: doc.part(node) for role, node in names.map.items()}
    labels = {role: str(doc.nodes[node].get("label") or node) for role, node in names.map.items()}
    private = sorted(names.own)
    media = doc.raw.get("media") or {}
    # below everything that is on the sheet
    floor = max((p[1] for p in layout.values()), default=0) + 400
    made, n = [], 1
    while len(family) + len(made) < count:
        n += 1
        if n in numbers:
            continue
        there = copy.copy(names)
        there.n, there.map = n, {role: f"{role}_{n}"[:64] for role in names.map}
        there.role = {node: role for role, node in there.map.items()}
        renamed = {name: there.local(names.canonical(name)) for name in private}
        if taken_ids & set(there.map.values()) or taken_names & set(renamed.values()):
            if n > 10 * MOST:
                raise GroupError("no free names for the copies")
            continue
        there.own = set(renamed.values())

        def change(name: str, key_: str) -> Any:
            if name in renamed:
                return renamed[name]
            if outside == "same":
                return name
            return f"{there.local(name)}" if key_ == "signal" else _GONE
        place = len(family) + len(made) - 1
        dx, dy = (place % columns) * wide, floor - top + (place // columns) * high
        for role, node in names.map.items():
            _write(doc, there.map[role], _part_walk(parts[role], change), f"{labels[role]} {n}", node)
            x, y = layout.get(node) or [0, 0]
            layout[there.map[role]] = [x + dx, y + dy]
        for name, spec in list(doc.raw["signals"].items()):
            if name in renamed:
                doc.raw["signals"][renamed[name]] = copy.deepcopy(spec)
        _wire(doc, there, definition, there.own)
        if outside == "same":                              # what is coupled in from outside
            doc.raw.setdefault("couplings", []).extend({**c, "target": renamed[c["target"]]} for c in list(doc.raw.get("couplings") or [])
                                                      if c["target"] in renamed and c["source"] not in names.own)
            if not doc.raw["couplings"]:
                doc.raw.pop("couplings")
        for topic in media:
            if topic in renamed:
                media = {**media, renamed[topic]: copy.deepcopy(media[topic])}
        k = n
        while f"g{k}" in group_ids:
            k += 1
        buses = [bus_node_id(renamed[str(node.get("topic") or node.get("label"))]) for m in group["members"] if (node := doc.nodes.get(m))
                 and node["kind"] == "bus" and str(node.get("topic") or node.get("label")) in renamed]
        twin = {"id": f"g{k}", "label": f"{label} {n}", "members": [*there.map.values(), *buses]}
        _finish(doc, twin, there, definition, key)
        twin["members"] += [m for m in buses if m not in twin["members"]]
        group_ids.add(twin["id"])
        taken_ids |= set(there.map.values())
        taken_names |= there.own
        made.append(twin)
    if media:
        doc.raw["media"] = media
    doc.view["groups"] = [*doc.groups(), *made]
    closed = doc.view.setdefault("collapsed", {})
    for one in made:
        closed[f"hand:{one['id']}"] = True
    if made:
        closed[f"hand:{group['id']}"] = True
    return {"graph": doc.done(), "made": [g["id"] for g in made], "of": key}


def duplicate(graph: dict[str, Any], node_ids: list[str]) -> dict[str, Any]:
    """The graph with the parts once more, as parts of their own: their settings and the wires between them are the
    same, they are fed by what feeds the first ones, and later edits of either stay apart."""
    graph = copy.deepcopy(graph)
    view = graph["view"] = graph.get("view") or {}
    before = {key: copy.deepcopy(view.get(key)) for key in ("groups", "blocks", "collapsed")}
    known = {n["id"]: n for n in graph["nodes"]}
    ids = [i for i in dict.fromkeys(node_ids) if known.get(i, {}).get("kind") not in (None, "bus", "terminal")]
    if not ids:
        raise GroupError("nothing here can be duplicated: a bus or a terminal is there once")
    view["groups"] = [{"id": "duplicate", "label": "Duplicate", "members": ids}]
    view["blocks"] = {}
    out = copies(graph, "duplicate", 2)["graph"]
    twin = next(g for g in out["view"]["groups"] if g["id"] != "duplicate")
    places = {role: known[role] for role in twin["reuse"]["map"]}
    new = set(twin["reuse"]["map"].values())
    for role, name in twin["reuse"]["map"].items():
        node = next(n for n in out["nodes"] if n["id"] == name)
        node["x"], node["y"] = places[role]["x"] + 40, places[role]["y"] + 40
    for key, value in before.items():
        if value is None:
            out["view"].pop(key, None)
        else:
            out["view"][key] = value
    return {"graph": out, "made": sorted(new)}


def sync(graph: dict[str, Any], prefer: str = "") -> dict[str, Any]:
    """The edit made in one copy, in the others too. ``prefer``: the copy that was worked on."""
    blocks = (graph.get("view") or {}).get("blocks") or {}
    if not blocks:
        return {"changed": 0}
    doc = _Doc(graph)
    blocks = doc.view["blocks"]
    alive = {n["id"] for n in doc.graph["nodes"]}
    before = len(doc.groups())
    doc.view["groups"] = [g for g in doc.groups() if not g.get("reuse") or any(m in alive for m in g["members"])]
    pruned, changed = before != len(doc.view["groups"]), 0
    said = []
    for key in list(blocks):
        family = [g for g in doc.groups() if (g.get("reuse") or {}).get("of") == key]
        if not family:
            del blocks[key]
            pruned = True
            continue
        family.sort(key=lambda g: g["id"] != str(prefer).removeprefix("hand:"))
        old = blocks[key]
        for group in family:
            if group["reuse"].get("only"):
                continue
            names = _Names(doc, group)
            new = _fold(old, _define(doc, group, names))
            new["ports"] = [p for p in new["ports"] if p["role"] in new["nodes"]]
            if new == old:
                continue
            origin = {role: doc.part(node) for role, node in names.map.items()}
            _finish(doc, group, names, new, key)
            for other in family:
                if other is not group:
                    _follow(doc, other, old, new, names, origin, key)
                    changed += 1
            blocks[key] = new
            said.append(f"{group['label']}: the change is in all {len(family)} copies")
            break
    if not changed and not pruned and not said:
        return {"changed": 0}
    return {"graph": doc.done(), "changed": changed, "said": "; ".join(said)}


def _follow(doc: _Doc, group: dict[str, Any], old: dict[str, Any], new: dict[str, Any], edited: _Names, origin: dict[str, Any], key: str) -> None:
    names = _Names(doc, group)
    now = _define(doc, group, names)
    before = set(names.own)
    layout = doc.gui.setdefault("layout", {})
    for role in [r for r in names.map if r not in new["nodes"] and r in old["nodes"]]:
        _drop(doc, names.map.pop(role))
    shared = next((r for r in names.map if r in edited.map), None)
    here, there = (layout.get(names.map[shared]) or [0, 0], layout.get(edited.map[shared]) or [0, 0]) if shared else ([0, 0], [0, 0])
    for role in new["nodes"]:
        if role not in names.map and role not in old["nodes"]:
            node, k = f"{role}_{names.n}"[:64], 2
            while node in doc.used:
                node, k = f"{role}_{names.n}_{k}"[:64], k + 1
            names.map[role] = node
    names.role = {node: role for role, node in names.map.items()}
    for role, part in new["nodes"].items():
        node = names.map.get(role)
        if node is None:                                   # taken out of this copy on purpose
            continue
        have = now["nodes"].get(role, _GONE)
        merged = _merge(old["nodes"].get(role, _GONE), part, have)
        if merged is _GONE or (have is not _GONE and merged == have):
            continue
        local = _part_walk(merged, lambda name, _key: name if name == OUTSIDE else names.local(name))
        real = doc.part(node) if have is not _GONE else _GONE
        _write(doc, node, _outside_back(local, real, origin.get(role, _GONE)), f"{role} {names.n}", edited.map[role])
        if have is _GONE:
            x, y = layout.get(edited.map[role]) or [0, 0]
            layout[node] = [x - there[0] + here[0], y - there[1] + here[1]]
    signals = _merge(old["signals"], new["signals"], now["signals"])
    for name in now["signals"]:
        if name not in signals:
            doc.raw["signals"].pop(names.local(name), None)
    for name, spec in signals.items():
        doc.raw["signals"][names.local(name)] = copy.deepcopy(spec)
    if new["couplings"] != old["couplings"] or new["schematic"] != old["schematic"]:
        _wire(doc, names, new, before)
    _finish(doc, group, names, new, key)


def follow(graph: dict[str, Any], group_id: str) -> dict[str, Any]:
    """A copy that kept its edits to itself is like the others again; what it is connected to stays."""
    doc = _Doc(graph)
    group = _group(doc, group_id)
    key = (group.get("reuse") or {}).get("of")
    definition = doc.view.get("blocks", {}).get(key)
    if definition is None:
        raise GroupError("the group is no copy")
    group["reuse"].pop("only", None)
    other = next((g for g in doc.groups() if g is not group and (g.get("reuse") or {}).get("of") == key), None)
    if other is None:
        return {"graph": doc.done()}
    names = _Names(doc, group)
    now = _define(doc, group, names)
    for role in [r for r in definition["nodes"] if r not in now["nodes"]]:      # taken out here: comes back
        names.map.pop(role, None)
    model = _Names(doc, other)
    _follow(doc, group, now, definition, model, {role: doc.part(node) for role, node in model.map.items()}, key)
    return {"graph": doc.done()}
