"""The circuit schematic of the Lab: the breadboard's document (breadboard.py) drawn with standard symbols.

Both views show one circuit. The schematic says which pins belong together; :func:`rewire` brings the breadboard in
line with that and changes as little as it can: jumpers that join what is apart now are taken out, parts whose legs share
a strip with another net move to a free place, and jumpers are added where a net is in pieces.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from .breadboard import (RAILS, _Union, board_nets, canonical_net, export_netlist, footprint, hole_bus, rail_hole_ok, save_board, valid_hole,
                         PACKAGES, TRANSISTOR_TYPES, WIRE_COLORS)

MOST_COLUMNS = 400


def _strip_holes(bus: str, columns: int) -> list[str]:
    if bus.startswith("S"):
        return [f"{row}{bus[1:-1]}" for row in ("abcde" if bus.endswith("t") else "jihgf")]
    if bus.startswith("R"):
        return [f"{bus[1:]}{c}" for c in range(1, columns + 1) if rail_hole_ok(c, columns)]
    return [bus]                                          # a module's terminal takes any number of wires


def _legs(part: dict[str, Any], column: int) -> list[str]:
    """The holes of a part set down at a column, as the palette sets it down."""
    kind, count = part["type"], len(part["pins"])
    if kind in PACKAGES:
        return [f"{row}{column + dc}" for dc, row in footprint(kind, count)]
    if count == 2:
        return [f"d{column}", f"d{column + 3}"]
    order = (part.get("pinout") or "").split() if kind in TRANSISTOR_TYPES else []
    names = [pin["name"] for pin in part["pins"]]
    order = order if sorted(order) == sorted(names) else names
    return [f"c{column + order.index(name)}" for name in names]


def rewire(board: dict[str, Any], nets: dict[str, str]) -> dict[str, Any]:
    """The board with the connections ``nets``: "part|pin" -> net name. A pin without a net is on its own."""
    board = copy.deepcopy(board)
    size = board.setdefault("board", {"columns": 63})
    parts = [p for p in board.get("parts") or [] if p.get("pins") and not p.get("bench")]
    wires = board.setdefault("wires", [])
    known = {f"{p['id']}|{pin['name']}" for p in parts for pin in p["pins"]}
    want = {}
    for key in known:
        name = str(nets.get(key) or "").strip()
        want[key] = canonical_net(name) if name else f"\0{key}"
    columns = lambda: int(size.get("columns", 63))         # noqa: E731

    def place_of(part: dict[str, Any], pin: dict[str, Any]) -> str | None:
        hole = f"m:{part['id']}:{pin['name']}" if part.get("module") else pin.get("hole")
        return hole_bus(str(hole)) if hole and valid_hole(str(hole), columns()) else None

    # 1. one net per strip: the net with most pins stays, parts with other nets there move away
    seats: dict[str, dict[str, list[str]]] = {}
    lost: list[dict[str, Any]] = []
    for part in parts:
        for pin in part["pins"]:
            bus = place_of(part, pin)
            if bus is None:
                if part not in lost:
                    lost.append(part)
            else:
                seats.setdefault(bus, {}).setdefault(want[f"{part['id']}|{pin['name']}"], []).append(part["id"])
    for bus, there in seats.items():
        if len(there) > 1:
            keep = max(there, key=lambda net: (len(there[net]), not net.startswith("\0")))
            for part in parts:
                if part not in lost and any(part["id"] in ids for net, ids in there.items() if net != keep):
                    lost.append(part)
    copper = [w for w in wires if not w.get("bench")]
    busy = {hole_bus(str(p["hole"])) for q in parts if q not in lost and not q.get("module") for p in q["pins"] if p.get("hole")}
    busy |= {hole_bus(str(w[end])) for w in copper for end in ("a", "b")}
    for part in lost:
        if part.get("module"):
            continue
        column = 2
        while True:
            holes = _legs(part, column)
            last = max(int(h[1:]) for h in holes)
            if last + 1 > columns():
                if last + 3 > MOST_COLUMNS:
                    raise ValueError("the circuit does not fit on a breadboard")
                size["columns"] = last + 3
            if not any(hole_bus(h) in busy for h in holes):
                break
            column += 1
        for pin, hole in zip(part["pins"], holes):
            pin["hole"] = hole
        busy |= {hole_bus(h) for h in holes}

    # 2. jumpers that join different nets go
    net_at: dict[str, str] = {}
    for part in parts:
        for pin in part["pins"]:
            net_at[place_of(part, pin)] = want[f"{part['id']}|{pin['name']}"]
    union, name = _Union(), dict(net_at)
    kept = []
    for wire in copper:
        if not (valid_hole(str(wire["a"]), columns()) and valid_hole(str(wire["b"]), columns())):
            continue
        a, b = union.find(hole_bus(str(wire["a"]))), union.find(hole_bus(str(wire["b"])))
        net_a, net_b = name.get(a), name.get(b)
        if net_a is not None and net_b is not None and net_a != net_b:
            continue
        union.join(a, b)
        name[union.find(a)] = net_a if net_a is not None else net_b
        if name[union.find(a)] is None:
            del name[union.find(a)]
        kept.append(wire)
    live = {union.find(bus) for bus in net_at}              # what no longer leads to a pin goes too, a rail's feed excepted
    rails = {union.find(f"R{rail}") for rail in RAILS}
    kept = [w for w in kept if union.find(hole_bus(str(w["a"]))) in live | rails]

    # 3. a net in pieces is joined
    used = {str(p["hole"]) for q in parts if not q.get("module") for p in q["pins"]} | {str(w[e]) for w in kept for e in ("a", "b")}
    numbers = {str(w.get("id")) for w in wires}

    def column_of(hole: str) -> float:
        return -5.0 if hole.startswith("m:") else float("".join(c for c in hole if c.isdigit()) or 0)

    for net in dict.fromkeys(want[f"{p['id']}|{pin['name']}"] for p in parts for pin in p["pins"]):
        groups: dict[str, list[str]] = {}
        for bus in [b for b, n in net_at.items() if n == net] + [f"R{r}" for r in RAILS if name.get(union.find(f"R{r}")) == net]:
            groups.setdefault(union.find(bus), []).append(bus)
        pieces = [list(dict.fromkeys(buses)) for buses in groups.values()]
        while len(pieces) > 1:
            free = [[h for bus in piece for h in _strip_holes(bus, columns()) if h.startswith("m:") or h not in used] for piece in pieces]
            best = min(((abs(column_of(a) - column_of(b)), a, b, k) for k in range(1, len(pieces)) for a in free[0] for b in free[k]), default=None)
            if best is None:                                # a strip is full: a rowless strip gives it five more holes
                raise ValueError(f"no free hole left for net {net}: spread its parts out on the breadboard")
            _, a, b, other = best
            index = len(kept) + 1
            while f"w{index}" in numbers:
                index += 1
            numbers.add(f"w{index}")
            plus = net == board.get("supply")
            kept.append({"id": f"w{index}", "a": a, "b": b, "color": "#222222" if net == "0" else "#d12b2b" if plus else WIRE_COLORS[index % 8]})
            used |= {a, b}
            union.join(hole_bus(a), hole_bus(b))
            pieces[0] += pieces.pop(other)
    board["wires"] = kept + [w for w in wires if w.get("bench")]

    # 4. the parts know their nets by the names of the schematic
    count = 0
    names = set(want.values())
    for part in parts:
        nodes = []
        for pin in part["pins"]:
            net = want[f"{part['id']}|{pin['name']}"]
            if net.startswith("\0"):
                count += 1
                while f"N{count:03d}" in names:
                    count += 1
                net = f"N{count:03d}"
                names.add(net)
            nodes.append(net)
        part.pop("added", None)                              # its nets are given now, as those of the netlist's parts
        part["spice"] = {**(part.get("spice") or {}), "nodes": nodes}
    return board


def partition(board: dict[str, Any]) -> set[frozenset[str]]:
    """Which pins the breadboard joins, as sets of "part|pin"."""
    groups: dict[str, set[str]] = {}
    for (part, pin), group in board_nets(board).items():
        groups.setdefault(group, set()).add(f"{part}|{pin}")
    return {frozenset(pins) for pins in groups.values()}


def save_circuit(path: Path, board: dict[str, Any]) -> dict[str, str]:
    """The circuit into its netlist, the layouts of both views beside it."""
    text = export_netlist(board, path.read_text(encoding="utf-8") if path.exists() else None)
    for part in board.get("parts") or []:                    # the netlist has them now
        part.pop("added", None)
    path.write_text(text, encoding="utf-8")
    return {"path": str(path), "sidecar": str(save_board(path, board)), "netlist": text}
