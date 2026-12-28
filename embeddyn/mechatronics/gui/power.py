"""Where, when and for what a machine needs power: the Power workspace.

``find`` reads from a project what takes power, and how each of them can be known:

* measured: a pin in watts, or volts times amperes of one part;
* mechanical: a drive's force times speed. What it takes from the supply is more: divided by its efficiency, plus what it takes at rest;
* estimated: a processor by its family, a fan, pump, relay or lamp by a usual rating, for as long as the firmware has it on.

Not everything in watts is taken from the supply. The heat of a winding is a part of what its motor took, and the sum of all drives is
shown beside each drive: such pins are in the tree (``counted`` false) and not in the sums. The user can change all that; the changes are
kept with the project in ``view.power``::

    power: {battery_wh: 50, loads: {<id>: {counted, label, idle, efficiency, watts}},
            own: [{id, part, label, watts, signal}]}          # watts, times the value of a signal if one is named

``measure`` works the loads out over the time of a run and adds them up along the machine tree: machine, subsystem, part, load.
"""
from __future__ import annotations

import math
import re
import threading
from typing import Any

import numpy as np

from .systemparts import places

WATTS = {"W": 1.0, "mW": 1e-3, "uW": 1e-6, "µW": 1e-6, "kW": 1e3}
AMPERES = {"A": 1.0, "mA": 1e-3, "uA": 1e-6, "µA": 1e-6}
VOLTS = {"V": 1.0, "mV": 1e-3, "kV": 1e3}
MOST_ROWS = 400_000                                       # of a longer run every n-th row is looked at
SAG = 0.8                                                 # a supply that falls below this part of its usual voltage is told of
EFFICIENCY = 0.75                                         # of a small gear motor with its driver, when nothing better is known
# What a processor takes with its clock at full speed and nothing asleep: rounded from the typical currents of the data sheets at
# 3.3 V, without what else is on its board. An estimate that the user replaces by a measurement.
CHIPS = (("h7", "STM32H7", 0.5), ("f7", "STM32F7", 0.4), ("f40[57]", "STM32F405/407", 0.3), ("f4", "STM32F4", 0.2), ("f1", "STM32F1", 0.12), ("g4", "STM32G4", 0.1),
         ("l4", "STM32L4", 0.035), ("u5", "STM32U5", 0.02), ("nrf5", "nRF5", 0.015), ("rp2|pico", "RP2040", 0.1), ("esp32", "ESP32", 0.25), ("atmega|uno|avr", "AVR", 0.06))
CHIP = 0.2
# what firmware switches on and off: the name of its pin, what it is, watts when it is on
SWITCHED = (("fan", "fan", 1.5), ("pump", "pump", 5.0), ("relay", "relay", 0.4), ("led", "lamp", 0.02))
_INSIDE = re.compile(r"(^|_)(loss|losses|copper|waste|dissipated|dissipation)(_|$)")
_LIGHT = re.compile(r"(^|_)(light|laser|optical)(_|$)")


def settings(graph: dict[str, Any]) -> dict[str, Any]:
    kept = (graph.get("view") or {}).get("power")
    return kept if isinstance(kept, dict) else {}


def _number(value: Any, least: float = 0.0, most: float = 1e9) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return min(max(number, least), most) if math.isfinite(number) else None


def _short(name: str, owner: str) -> str:
    return name[len(owner) + 1:] if name.startswith((f"{owner}.", f"{owner}_")) and len(name) > len(owner) + 1 else name


class _Wires:
    """Who makes a signal, and what comes into and out of each part."""

    def __init__(self, graph: dict[str, Any]) -> None:
        self.nodes = {n["id"]: n for n in graph.get("nodes") or []}
        self.given = graph.get("signals") or {}
        self.maker: dict[str, str] = {}
        self.carried: dict[str, set[str]] = {}
        self.outs: dict[str, list[tuple[str, str, str]]] = {}
        self.ins: dict[str, list[tuple[str, str, str]]] = {}
        for node in self.nodes.values():
            if node.get("kind") not in ("instance", "source"):
                continue
            for port in node.get("ports") or []:
                signal = port.get("signal")
                if not signal:
                    continue
                row = (_short(str(port.get("name") or signal), node["id"]), str(signal), str(port.get("unit") or (self.given.get(signal) or {}).get("unit") or ""))
                if port.get("direction") == "out":
                    self.maker.setdefault(str(signal), node["id"])
                    self.outs.setdefault(node["id"], []).append(row)
                else:
                    self.ins.setdefault(node["id"], []).append(row)

        for wire in graph.get("wires") or []:                      # a coupling carries one signal into another of its own name
            source, target = str(wire.get("signal") or ""), str(wire.get("target_signal") or "")
            if source in self.maker and target and target != source and target not in self.maker:
                self.carried.setdefault(source, set()).add(target)
                self.maker[target] = self.maker[source]

    def before(self, part: str, hops: int = 4) -> set[str]:
        """The parts whose signals reach this one."""
        seen, edge = set(), {part}
        for _ in range(hops):
            edge = {self.maker[s] for p in edge for _, s, _ in self.ins.get(p, []) if s in self.maker} - seen - {part}
            seen |= edge
        return seen

    def passes_on(self, part: str) -> bool:
        """A driver or converter: fed with a voltage, it feeds something and hands the current on to its own supply. A battery has no voltage coming in."""
        ins, outs = [u for _, _, u in self.ins.get(part, [])], [u for _, _, u in self.outs.get(part, [])]
        return any(u in VOLTS for u in ins) and any(u in AMPERES for u in ins) and any(u in VOLTS for u in outs) and any(u in AMPERES for u in outs)

    def supply_of(self, signal: str, hops: int = 3) -> str | None:
        """The voltage of the battery or supply that a current ends in."""
        reached, seen = {signal, *self.carried.get(signal, ())}, set()
        for _ in range(hops):
            ahead = {p for p, rows in self.ins.items() for _, s, _ in rows if s in reached} - seen
            for part in ahead:
                volts = [s for _, s, unit in self.outs.get(part, []) if unit in VOLTS]
                if volts and not self.passes_on(part) and any(unit in AMPERES for _, _, unit in self.ins.get(part, [])):
                    return volts[0]
            seen |= ahead
            made = {s for p in ahead for _, s, unit in self.outs.get(p, []) if unit in AMPERES}
            reached = made | {t for s in made for t in self.carried.get(s, ())}
        return None


def _chip(node: dict[str, Any]) -> tuple[str, float]:
    options = (node.get("spec") or {}).get("options") or {}
    words = " ".join(str(v) for v in (options.get("machine"), options.get("platform"), options.get("emulation"), node.get("part"), options.get("firmware"))).lower()
    return next(((name, watts) for pattern, name, watts in CHIPS if re.search(rf"(?:stm32|(?<![a-z0-9]))(?:{pattern})", words)), ("processor", CHIP))


def find(graph: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(loads, supplies). A load: {id, part, label, kind, counted, why, watts, signal, times, less, efficiency, idle, tunable}; it takes
    (idle + watts * signal * times / efficiency) - the signals of ``less``."""
    wires, loads, supplies = _Wires(graph), [], []

    def add(ident: str, part: str, label: str, kind: str, why: str, **more: Any) -> dict[str, Any]:
        loads.append({"id": ident, "part": part, "label": label, "kind": kind, "why": why, "counted": True, "watts": 1.0, "signal": None, "times": None,
                      "less": [], "efficiency": 1.0, "idle": 0.0, "tunable": [], **more})
        return loads[-1]

    electrical = {p for p, rows in wires.outs.items() if wires.nodes[p].get("domain") == "electrical" and any(unit in WATTS for _, _, unit in rows)}
    # parts that take the watts of others in and say what current that is: what they show beyond it is their own
    converters = {p for p, rows in wires.outs.items() if any(unit in AMPERES and wires.supply_of(s) for _, s, unit in rows) and any(unit in WATTS for _, _, unit in wires.ins.get(p, []))}
    fed_by = {t: s for s, targets in wires.carried.items() for t in targets}
    converted = {fed_by.get(s, s) for p in converters for _, s, unit in wires.ins[p] if unit in WATTS}

    for part, node in wires.nodes.items():
        if node.get("kind") != "instance":
            continue
        rows, taken = wires.outs.get(part, []), wires.ins.get(part, [])
        volts_out = [r for r in rows if r[2] in VOLTS]
        if wires.passes_on(part):                                                    # a driver: what it gives is counted where it ends, its own losses here
            for pin, signal, unit in rows:
                if unit in WATTS:
                    add(signal, part, pin.replace("_", " "), "measured", f"What the driver keeps for itself: its pin {pin} in {unit}.", watts=WATTS[unit], signal=signal)
            continue
        if volts_out and any(unit in AMPERES for _, _, unit in taken):               # a battery: it gives what the others take
            if any(unit == "Hz" for _, _, unit in rows):                             # the mains: volts times amperes of three phases, or out of phase, are not watts
                continue
            amperes = next(r for r in taken if r[2] in AMPERES)
            supplies.append({"id": volts_out[0][1], "part": part, "label": _short(part, places(graph).get(part, "").replace("/", "_")), "signal": amperes[1], "times": volts_out[0][1],
                             "watts": VOLTS[volts_out[0][2]] * AMPERES[amperes[2]]})
            continue
        if ((node.get("spec") or {}).get("options") or {}).get("backend") == "renode":
            name, watts = _chip(node)
            add(f"{part}#chip", part, name, "estimate", f"{name} awake at full speed: a usual value from data sheets, without the rest of the board. Sleep is not taken off.", watts=watts, tunable=["watts"])
            for pin, signal, unit in rows:
                found = next(((what, w) for word, what, w in SWITCHED if re.search(rf"(^|_){word}s?\d*(_|$)", pin)), None)
                if found and not unit:
                    add(signal, part, pin.replace("_", " "), "estimate", f"A usual {found[0]} of {found[1]:g} W, for the part of the time that the firmware has it on.", watts=found[1], signal=signal, tunable=["watts"])
        powers = [r for r in rows if r[2] in WATTS]
        names, mechanical = {pin for pin, _, _ in powers}, node.get("domain") == "mechanical"
        moved = {re.sub(r"_(speed_target|target|torque|force)$", "", pin) for pin, _, _ in taken}
        drives = {pin for pin in names if pin.endswith("_power") and pin[:-6] in moved} if mechanical else set()
        driven = mechanical and bool(electrical & wires.before(part))
        for pin, signal, unit in powers:
            label, scale = pin.replace("_", " "), WATTS[unit]
            stem = pin[:-5] if pin.endswith("_heat") else None
            if node.get("domain") == "thermal" or _INSIDE.search(pin) or (stem and f"{stem}_load" in names):
                add(signal, part, label, "inside", "Heat that is left from power which is counted where it is taken.", watts=scale, signal=signal, counted=False)
            elif mechanical and (pin == "power" or pin in drives):
                own, total = pin in drives, pin == "power" and bool(drives)
                fed = bool(converted & {signal, f"{part}.power"} or converted & {s for p, s, _ in powers if p == "power"})
                add(signal, part, pin[:-6].replace("_", " ") if own else "all drives", "sum" if total else "mechanical",
                    "The sum of the drives above and below." if total else "The motors are parts of their own, and counted there." if driven else
                    "Force times speed of the drive. The part that feeds it adds its losses." if fed else
                    "Force times speed of the drive, divided by the efficiency of motor and driver. A stepper motor or a servo that holds still takes power too: give it as power at rest.",
                    watts=scale, signal=signal, counted=not (total or driven), efficiency=1.0 if fed or driven or total else EFFICIENCY, tunable=[] if total else ["efficiency", "idle"])
            elif _LIGHT.search(pin):
                add(signal, part, label, "estimate", "The light that comes out. A CO2 laser tube with its supply takes about ten times as much.", watts=scale, signal=signal, efficiency=0.1, tunable=["efficiency", "idle"])
            elif mechanical and pin.endswith("_load"):
                add(signal, part, "spindle", "mechanical", "What the cut takes at the tool, divided by the efficiency of the spindle and its converter. What it takes when it turns in air is its power at rest.",
                    watts=scale, signal=signal, efficiency=0.8, tunable=["efficiency", "idle"])
            else:
                add(signal, part, f"{pin[:-5].replace('_', ' ')} heater" if stem else label, "measured", f"The pin {pin} in {unit}.", watts=scale, signal=signal, tunable=["efficiency", "idle"])
        if any(q["part"] == part and q["counted"] and q["kind"] != "estimate" for q in loads):
            continue
        for pin, signal, unit in rows:                                                 # no watts of its own: volts times amperes
            if unit not in AMPERES:
                continue
            here = next((r for r in [*taken, *volts_out] if r[2] in VOLTS), None)
            volts = (here[1], VOLTS[here[2]]) if here else (wires.supply_of(signal), 1.0)
            if not volts[0] or (not here and not (part in converters or len(taken) == 0)):
                continue
            less = [(s, WATTS[u]) for _, s, u in taken if u in WATTS] if part in converters else []
            add(signal, part, "losses and electronics" if less else pin.replace("_", " "), "measured", "What the battery gives to it, less the drives that it feeds: the losses of the conversion and the electronics." if less else f"{pin} times its voltage.",
                watts=volts[1] * AMPERES[unit], signal=signal, times=volts[0], less=less)
            break

    kept = settings(graph)
    for number, own in enumerate(kept.get("own") or []):
        if isinstance(own, dict) and (watts := _number(own.get("watts"))) is not None:
            signal = str(own.get("signal") or "") or None
            add(str(own.get("id") or f"own#{number}"), str(own.get("part") or ""), str(own.get("label") or "own load"), "own",
                f"Given by hand: {watts:g} W" + (f" times {signal}." if signal else " all the time."), watts=watts, signal=signal, own=True, tunable=["watts"])
    changed = kept.get("loads") if isinstance(kept.get("loads"), dict) else {}
    for load in loads:
        mine = changed.get(load["id"])
        load["changed"] = isinstance(mine, dict) and bool(mine)
        if not load["changed"]:
            continue
        if isinstance(mine.get("counted"), bool):
            load["counted"] = mine["counted"]
        if mine.get("label"):
            load["label"] = str(mine["label"])[:80]
        for key, least, most in (("idle", 0.0, 1e9), ("efficiency", 0.001, 1.0), ("watts", 0.0, 1e9)):
            if key in load["tunable"] and (value := _number(mine.get(key), least, most)) is not None:
                load[key] = value
    return loads, supplies


def needed(loads: list[dict[str, Any]], supplies: list[dict[str, Any]]) -> list[str]:
    """The signals that these are worked out from."""
    out: dict[str, None] = {}
    for q in [*loads, *supplies]:
        for name in (q.get("signal"), q.get("times"), *(s for s, _ in q.get("less") or [])):
            if name:
                out[name] = None
    return list(out)


class Columns:
    """The columns of a run that are wanted, gathered as its rows come."""

    def __init__(self) -> None:
        self.key: tuple[str, ...] = ()
        self.taken, self.parts, self.lock = 0, [], threading.Lock()

    def read(self, session: Any, wanted: list[str]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        index = {name: k + 1 for k, name in enumerate(session.names)}
        names = tuple(n for n in wanted if n in index)
        with self.lock:
            if names != self.key:
                self.key, self.taken, self.parts = names, 0, []
            rows, self.taken = session.snapshot(self.taken)
            if rows:
                take = [0, *(index[n] for n in names)]
                self.parts.append(np.array([[r[k] for k in take] for r in rows], dtype=float))      # None becomes nan
            if len(self.parts) > 1:
                self.parts = [np.concatenate(self.parts)]
            table = self.parts[0] if self.parts else np.zeros((0, 1 + len(names)))
        return table[:, 0], {n: table[:, k + 1] for k, n in enumerate(names)}


def _filled(values: np.ndarray) -> np.ndarray:
    """A value that is missing is the one before it, 0 at the beginning."""
    bad = ~np.isfinite(values)
    if not bad.any():
        return values
    at = np.where(bad, 0, np.arange(len(values)))
    np.maximum.accumulate(at, out=at)
    return np.nan_to_num(values[at], nan=0.0, posinf=0.0, neginf=0.0)


def _power(load: dict[str, Any], columns: dict[str, np.ndarray], count: int) -> np.ndarray | None:
    """Watts at every sample; None if the run does not have what it needs."""
    if any(n not in columns for n in needed([load], [])):
        return None
    out = np.full(count, float(load["watts"]))
    if load["signal"]:
        out = out * np.abs(_filled(columns[load["signal"]]))
    if load["times"]:                                                                      # a voltage that broke down gives nothing
        out = out * np.maximum(_filled(columns[load["times"]]), 0.0)
    out = out / load.get("efficiency", 1.0) + load.get("idle", 0.0)
    for name, scale in load.get("less") or []:
        out = out - scale * np.abs(_filled(columns[name]))
    return np.maximum(out, 0.0)


class _Clock:
    """The times of a run, the part of them that is looked at, and the bins of the picture."""

    def __init__(self, time: np.ndarray, start: float | None, end: float | None, bins: int) -> None:
        self.time, first, last = time, float(time[0]), float(time[-1])
        self.start = min(max(start if start is not None else first, first), last)
        self.end = min(max(end if end is not None else last, self.start), last)
        if self.end <= self.start:
            self.start, self.end = first, last
        self.edges = np.linspace(self.start, self.end, bins + 1)
        self.inside = (time >= self.start) & (time <= self.end)
        self.step = np.diff(time)

    def told(self, power: np.ndarray) -> dict[str, Any]:
        joules = np.concatenate([[0.0], np.cumsum(self.step * (power[1:] + power[:-1]) / 2)])
        at = np.interp(self.edges, self.time, joules)
        span, wide = self.end - self.start, (self.end - self.start) / (len(self.edges) - 1)
        seen, when = power[self.inside], self.time[self.inside]
        top = int(np.argmax(seen)) if len(seen) else 0
        peak = float(seen[top]) if len(seen) else 0.0
        total = float(at[-1] - at[0])
        return {"joules": total, "average": total / span if span > 0 else float(power[-1]), "peak": peak, "peak_at": float(when[top]) if len(when) else self.start, "now": float(power[-1]),
                "busy": float(np.mean(seen > max(0.1 * float(np.mean(seen)), 1e-9))) if len(seen) else 0.0,
                "curve": [float(f"{v:.4g}") for v in (np.diff(at) / wide if wide > 0 else np.full(len(self.edges) - 1, power[-1]))]}


def measure(graph: dict[str, Any], time: np.ndarray, columns: dict[str, np.ndarray], start: float | None = None, end: float | None = None, bins: int = 300) -> dict[str, Any]:
    """The machine tree with the power of everything in it, over the time of a run or a part of it."""
    loads, supplies = find(graph)
    bins = max(1, min(int(bins), 1000))
    if len(time) < 2:
        return {"seconds": 0.0, "tree": None, "loads": len(loads), "notes": []}
    whole = [float(time[0]), float(time[-1])]
    every = -(-len(time) // MOST_ROWS)
    if every > 1:
        time, columns = time[::every], {n: c[::every] for n, c in columns.items()}
    clock, at, silent = _Clock(time, start, end, bins), places(graph), []
    nodes = {n["id"]: n for n in graph.get("nodes") or []}
    root: dict[str, Any] = {"key": "/", "kind": "machine", "label": graph.get("name") or "project", "children": [], "sum": np.zeros(len(time))}
    known = {"/": root}

    def branch(key: str, above: dict[str, Any], **more: Any) -> dict[str, Any]:
        if key not in known:
            known[key] = {"key": key, "children": [], "sum": np.zeros(len(time)), **more}
            above["children"].append(known[key])
        return known[key]

    for load in loads:
        power = _power(load, columns, len(time))
        if power is None:
            silent.append(load["label"])
            continue
        way, line = [w for w in at.get(load["part"], "").split("/") if w], [root]
        for k, name in enumerate(way):
            path = "/".join(way[:k + 1])
            line.append(branch(f"/{path}", line[-1], kind="group", label=name.replace("_", " ")))
        if load["part"] in nodes:
            name = str(nodes[load["part"]].get("label") or load["part"])
            line.append(branch(f"part:{load['part']}", line[-1], kind="part", part=load["part"], label=_short(name, "_".join(way)).replace("_", " ")))
        if load["counted"]:
            for above in line:
                above["sum"] += power
        line[-1]["children"].append({"key": f"load:{load['id']}", "kind": "load", "part": load["part"], "label": load["label"], "children": [],
                                     "load": {k: load.get(k) for k in ("id", "kind", "why", "counted", "signal", "efficiency", "idle", "watts", "tunable", "changed", "own")}, **clock.told(power)})

    def done(branch: dict[str, Any]) -> dict[str, Any]:
        power = branch.pop("sum", None)
        if power is not None:
            branch.update(clock.told(power))
        for child in branch["children"]:
            done(child)
        branch["children"].sort(key=lambda c: (c["kind"] == "load" and not c["load"]["counted"], -c["joules"]))
        return branch

    given = []
    for supply in supplies:
        power = _power({**supply, "efficiency": 1.0, "idle": 0.0}, columns, len(time))
        if power is not None:
            volts, when = _filled(columns[supply["times"]])[clock.inside], clock.time[clock.inside]
            low = int(np.argmin(volts[1:])) + 1 if len(volts) > 1 else 0                      # the first sample is from before it was switched on
            given.append({"id": supply["id"], "part": supply["part"], "label": supply["label"], "volts": float(np.median(volts)), "lowest": float(volts[low]), "lowest_at": float(when[low]), **clock.told(power)})
    return {"seconds": whole[1], "whole": whole, "from": clock.start, "to": clock.end, "every": every, "tree": done(root), "supplies": given, "silent": silent, "loads": len(loads),
            "battery_wh": _number(settings(graph).get("battery_wh"))}


def of_record(record: dict[str, Any], rows: np.ndarray, graph: dict[str, Any] | None, **window: Any) -> dict[str, Any]:
    """A run of the history. ``graph``: the open project, whose settings hold if the run is one of its own."""
    from .document import graph_from_raw
    from .runs import same_project
    here = {"path": (graph or {}).get("path") or "", "title": (graph or {}).get("name") or "untitled"}
    then = graph_from_raw(record["project"], ".", None)
    then["name"] = record.get("title") or then.get("name")
    ours = graph is not None and same_project(here, record)
    groups: dict[str, list[str]] = {}
    for part, path in (record.get("places") or {}).items():
        groups.setdefault(path, []).append(part)
    then["view"] = {"groups": [{"id": path, "path": path, "members": members} for path, members in groups.items()], **({"power": settings(graph)} if ours else {})}
    wanted, index = needed(*find(then)), {n: k + 1 for k, n in enumerate(record["names"])}
    return measure(then, rows[:, 0], {n: rows[:, index[n]] for n in wanted if n in index}, **window)


def lines(result: dict[str, Any], depth: int = 99) -> list[str]:
    """The tree as text, for the terminal and the assistant."""
    if not result.get("tree"):
        return ["nothing was recorded"]
    total, out = result["tree"]["joules"] or 1.0, []

    def write(branch: dict[str, Any], level: int) -> None:
        load = branch.get("load")
        aside = load and not load["counted"]
        mark = " (not counted)" if aside else " (estimate)" if load and load["kind"] == "estimate" else ""
        share = "" if aside else f"{100 * branch['joules'] / total:5.1f} %"
        out.append(f"{'  ' * level + branch['label'] + mark:<52} {branch['average']:10.4g} W {branch['peak']:10.4g} W at {branch['peak_at']:8.3g} s {branch['joules'] / 3600:10.4g} Wh {share}")
        if level < depth:
            for child in branch["children"]:
                write(child, level + 1)
    out.append(f"{'':<52} {'average':>12} {'peak':>12} {'':>12} {'energy':>12}   share")
    write(result["tree"], 0)
    for supply in result["supplies"]:
        out.append(f"given by {supply['label']}: {supply['average']:.4g} W on average, {supply['peak']:.4g} W at most, {supply['volts']:.4g} V")
        if supply["lowest"] < SAG * supply["volts"]:
            out.append(f"  its voltage breaks down to {supply['lowest']:.3g} V at {supply['lowest_at']:.3g} s: it cannot give what is asked of it there")
    return out


class Power:
    """What the page asks for: a run that goes on, or one that is kept."""

    def __init__(self, state: Any) -> None:
        self.state, self.columns = state, {}
        self.kept: tuple[str, dict[str, Any], np.ndarray] | None = None

    def look(self, body: dict[str, Any]) -> dict[str, Any]:
        graph, run = body.get("graph") or {}, str(body.get("run") or "")
        window = {"start": _number(body.get("from"), -1e9), "end": _number(body.get("to"), -1e9), "bins": int(body.get("bins") or 300)}
        session = self.state.sessions.get(run)
        if session is not None:
            own = {**session.graph, "view": {**(session.graph.get("view") or {}), "power": settings(graph)}}       # as it ran, with the settings of now
            for gone in set(self.columns) - set(self.state.sessions):
                self.columns.pop(gone, None)
            time, columns = self.columns.setdefault(run, Columns()).read(session, needed(*find(own)))
            return {"run": run, "status": session.status, **measure(own, time, columns, **window)}
        if run:
            if self.kept is None or self.kept[0] != run:
                self.kept = (run, self.state.history.get(run), self.state.history.rows(run))
            _, record, rows = self.kept
            return {"run": run, "status": record.get("status"), "title": record.get("title"), **of_record(record, rows, graph, **window)}
        loads, _ = find(graph)
        return {"run": "", "status": "", "seconds": 0.0, "tree": None, "loads": len(loads), "counted": sum(q["counted"] for q in loads)}
