"""Cables for many copies of one board: from its netlist and a short description to RouteCore projects.

    python -m embeddyn.mechatronics.importer.cable_array board.net cabling.yaml --out cabling/

Writes ``head-cable`` (one cable, built N times) and ``system`` (feed, distribution boxes, all boards; one line per cable) as
RouteCore netlists, and as projects with their documents if RouteCore is there; ``connections.csv`` (every wire of every
cable, with labels), ``boards.csv`` (box, socket, node ID), ``order.csv`` and ``report.md`` with the electrical checks.

The description (YAML)::

    name: Sensor heads
    board: {connector: J2, title: Head board, count: 123, prefix: H}
    boxes: {size: 16, prefix: X}
    node_ids: {first: 1, skip: [85]}
    length_mm: 1000
    housing: {manufacturer: Molex, mpn: 51110-1651, voltage_v: 125, current_a: 2}
    contact: {manufacturer: Molex, mpn: 50394-8051, awg: [24, 30]}
    wire: {manufacturer: any, mpn: M22759/11-26, awg: 26, voltage_v: 600, color: white, pf_per_m: 100}
    nets:
      SERD: {role: signal, baud: 115200, pull_up_ohm: 470, board_pf: 60, board_pull_up_ohm: 40000}
      +Vin: {role: supply, voltage_v: 5, current_a: 0.0077}
      GND: {role: ground}
      A2: {role: own, voltage_v: 1200}      # own: one wire per board, not joined in the box

Every net of the connector has to be described; a pin without a net stays empty.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from .kicad_netlist import Netlist, read_netlist

ROLES = {"signal": "bidirectional", "supply": "power-input", "ground": "ground", "own": "passive"}
COLORS = {"signal": "#2563eb", "supply": "#dc2626", "ground": "#475569", "own": "#f97316"}
COPPER = 0.0175                                            # ohm mm2/m


class CableError(ValueError):
    pass


def _natural(text: str) -> tuple:
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"(\d+)", text))


def _mm2(awg: float) -> float:
    return math.pi / 4 * (0.127 * 92 ** ((36 - awg) / 39)) ** 2


class CableArray:
    def __init__(self, netlist: Netlist, plan: dict[str, Any]) -> None:
        self.plan = plan
        for key in ("board", "nets", "housing", "contact", "wire"):
            if not isinstance(plan.get(key), dict):
                raise CableError(f"the description needs {key}:")
        board = plan["board"]
        self.connector, self.count = str(board.get("connector") or ""), int(board.get("count") or 0)
        self.size = int((plan.get("boxes") or {}).get("size") or 16)
        if self.count < 1 or self.size < 1:
            raise CableError("board count and boxes size have to be at least 1")
        if self.connector not in netlist.components:
            raise CableError(f"the netlist has no {self.connector}")
        joined = {net.name: [n for n in net.nodes if n.ref != self.connector] for net in netlist.nets}
        pins = {pin: net.name for pin, net in netlist.nets_of(self.connector).items()}
        self.all_pins = sorted(pins, key=_natural)
        self.pins = {pin: pins[pin] for pin in self.all_pins if joined[pins[pin]]}         # pin -> net, only what goes somewhere
        nets = plan["nets"]
        unknown, unused = set(self.pins.values()) - set(nets), set(nets) - set(self.pins.values())
        if unknown or unused:
            raise CableError("; ".join([f"not described: {', '.join(sorted(unknown))}"] * bool(unknown)
                                       + [f"not on {self.connector}: {', '.join(sorted(unused))}"] * bool(unused)))
        for name, net in nets.items():
            if net.get("role") not in ROLES:
                raise CableError(f"{name}: role is one of {', '.join(ROLES)}")
        self.length = float(plan.get("length_mm") or 1000)
        self.boards = self._boards()

    def _boards(self) -> list[dict[str, Any]]:
        ids = self.plan.get("node_ids")
        skip = set((ids or {}).get("skip") or [])
        node, rows = int((ids or {}).get("first", 1)), []
        head, box = str(self.plan["board"].get("prefix") or "B"), str((self.plan.get("boxes") or {}).get("prefix") or "X")
        digits = len(str(self.count))
        for n in range(self.count):
            while node in skip:
                node += 1
            rows.append({"board": f"{head}{n + 1:0{digits}d}", "cable": f"C{n + 1:0{digits}d}", "box": f"{box}{n // self.size + 1}",
                         "socket": n % self.size + 1, "node": node if ids else None})
            node += 1
        last = rows[-1]["node"]
        limit = int((ids or {}).get("last", 254))
        if last is not None and last > limit:
            raise CableError(f"{self.count} boards need node IDs up to {last}; the highest is {limit}")
        return rows

    @property
    def boxes(self) -> list[str]:
        return list(dict.fromkeys(row["box"] for row in self.boards))

    # -- RouteCore ------------------------------------------------------------------------------------------------------
    def head_cable(self) -> dict[str, Any]:
        housing, contact, wire = (self.plan[k] for k in ("housing", "contact", "wire"))
        part = {k: wire[k] for k in ("manufacturer", "mpn", "description") if wire.get(k)}

        def end(name: str, title: str, side: str, x: int) -> dict[str, Any]:
            return {"id": name, "kind": "connector", "designator": name, "title": title, "subtitle": f"{housing.get('manufacturer', '')} {housing['mpn']}".strip(),
                    "manufacturer": housing.get("manufacturer", ""), "mpn": housing["mpn"], "contact": contact["mpn"], "x": x, "y": 100,
                    "pins": [{"id": pin, "side": side, "function": self.pins.get(pin, "empty"),
                              "class": "passive"} for pin in self.all_pins]}
        wires = []
        for pin, net in self.pins.items():
            about = self.plan["nets"][net]
            wires.append({"id": f"W{pin}", "label": net, "from": {"component": "P1", "pin": pin}, "to": {"component": "P2", "pin": pin},
                          "color": COLORS[about["role"]], "part": part, "length_mm": self.length, "gauge_awg": wire.get("awg"),
                          "current_a": about.get("current_a"), "voltage_v": abs(float(about.get("voltage_v") or 0)) or None, "bundle": "C"})
        return {"name": f"{self._name}: cable", "description": f"Build {self.count}. One label pair each, see connections.csv.", "source": "cable_array",
                "components": [end("P1", "To the distribution box", "east", 80), end("P2", f"To {self.plan['board'].get('title', 'the board')} {self.connector}", "west", 760)],
                "wires": wires}

    def system(self) -> dict[str, Any]:
        shared = [n for n in dict.fromkeys(self.pins.values()) if self.plan["nets"][n]["role"] != "own"]
        supplies = [n for n in shared if self.plan["nets"][n]["role"] in ("supply", "ground")]
        signals = [n for n in shared if self.plan["nets"][n]["role"] == "signal"]
        gap, columns = 36, 4
        tall = self.size * gap + 260
        parts, wires = [], []
        parts.append({"id": "PSU", "kind": "device", "title": "Supply", "x": 60, "y": 80, "bom": False,
                      "pins": [{"id": f"{b}:{n}", "function": f"{n} {b}", "side": "east", "class": "ground" if self.plan["nets"][n]["role"] == "ground" else "power-output"}
                               for b in self.boxes for n in supplies]})
        if signals:
            parts.append({"id": "HOST", "kind": "device", "title": "Controller", "subtitle": "one serial port per box", "x": 60, "y": 80 + 26 * len(self.boxes) * len(supplies) + 160,
                          "bom": False, "pins": [{"id": f"{b}:{n}", "function": f"{n} {b}", "side": "east", "class": "bidirectional"} for b in self.boxes for n in signals]})
        for index, box in enumerate(self.boxes):
            mine = [r for r in self.boards if r["box"] == box]
            x, y = 620 + (index % columns) * 900, 80 + (index // columns) * tall
            parts.append({"id": box, "kind": "device", "title": f"Distribution box {box}", "subtitle": f"{mine[0]['board']} to {mine[-1]['board']}", "x": x, "y": y,
                          "pins": [{"id": n, "side": "west", "class": ROLES[self.plan["nets"][n]["role"]]} for n in shared]
                          + [{"id": f"J{r['socket']}", "function": r["board"], "side": "east", "class": "passive"} for r in mine]})
            for net in shared:
                about = self.plan["nets"][net]
                wires.append({"id": f"{box}-{net}", "label": f"{net} {box}", "color": COLORS[about["role"]], "bundle": f"T{box}",
                              "from": {"component": "HOST" if net in signals else "PSU", "pin": f"{box}:{net}"}, "to": {"component": box, "pin": net},
                              "current_a": round(self._current(net) * len(mine), 4) or None, "voltage_v": abs(float(about.get("voltage_v") or 0)) or None,
                              "size_mm2": self.plan.get("trunk", {}).get("size_mm2"), "length_mm": self.plan.get("trunk", {}).get("length_mm")})
            parts.append({"id": f"{box}-boards", "kind": "device", "title": f"Boards on {box}", "x": x + 420, "y": y, "bom": False,
                          "pins": [{"id": r["board"], "side": "west", "class": "passive", "function": f"node {r['node']}" if r["node"] is not None else self.connector} for r in mine]})
            for r in mine:
                wires.append({"id": r["cable"], "label": r["cable"], "color": "#0891b2", "length_mm": self.length, "bundle": f"{box} cables",
                              "from": {"component": box, "pin": f"J{r['socket']}"}, "to": {"component": f"{box}-boards", "pin": r["board"]}})
        return {"name": f"{self._name}: system", "description": f"{self.count} boards on {len(self.boxes)} boxes; every line C... is one cable of the cable project.",
                "source": "cable_array", "components": parts, "wires": wires}

    @property
    def _name(self) -> str:
        return str(self.plan.get("name") or "Boards")

    def _current(self, net: str) -> float:
        about = self.plan["nets"][net]
        if about["role"] == "ground":                      # what the supplies bring has to go back
            return abs(sum(math.copysign(float(n.get("current_a") or 0), float(n.get("voltage_v") or 0)) for n in self.plan["nets"].values() if n["role"] == "supply"))
        return float(about.get("current_a") or 0)

    # -- tables and checks ----------------------------------------------------------------------------------------------
    def connections(self) -> list[dict[str, Any]]:
        return [{"label": f"{r['cable']}-{pin}", "cable": r["cable"], "from": f"{r['box']}.J{r['socket']}.{pin}", "to": f"{r['board']}.{self.connector}.{pin}", "net": net,
                 "joined": "in the box" if self.plan["nets"][net]["role"] != "own" else "no", "node": r["node"]} for r in self.boards for pin, net in self.pins.items()]

    def order(self) -> list[dict[str, Any]]:
        spare, wires = 1 + float(self.plan.get("spare", 0.05)), len(self.pins)
        rows = []
        for key, quantity, unit in (("housing", 2 * self.count, "each"), ("contact", 2 * self.count * wires, "each"),
                                    ("wire", self.count * wires * self.length / 1000, "m")):
            part = self.plan[key]
            rows.append({"part": key, "manufacturer": part.get("manufacturer", ""), "mpn": part["mpn"], "needed": round(quantity, 1), "order": math.ceil(quantity * spare), "unit": unit})
        return rows

    def checks(self) -> list[tuple[str, str, str]]:
        housing, contact, wire, out = self.plan["housing"], self.plan["contact"], self.plan["wire"], []

        def check(good: bool, title: str, text: str) -> None:
            out.append(("OK" if good else "PROBLEM", title, text))
        nets = self.plan["nets"]
        for part, title in ((housing, "Connector voltage"), (wire, "Wire voltage")):
            limit = float(part.get("voltage_v") or 0)
            over = [n for n in nets if abs(float(nets[n].get("voltage_v") or 0)) > limit]
            check(bool(limit) and not over, title, f"{part['mpn']} is rated {limit:g} V" + ("" if not over else "; more is on " + ", ".join(f"{n} ({abs(float(nets[n]['voltage_v'])):g} V)" for n in over)))
        most = max((self._current(n) for n in nets), default=0)
        check(most <= float(housing.get("current_a") or 0), "Connector current", f"{most * 1000:.1f} mA at most, rated {housing.get('current_a', 0)} A")
        if contact.get("awg") and wire.get("awg"):
            low, high = sorted(contact["awg"])
            check(low <= wire["awg"] <= high, "Wire in the contact", f"AWG {wire['awg']}, the contact takes {low} to {high}")
        if wire.get("awg"):
            drop = 2 * COPPER / _mm2(wire["awg"]) * self.length / 1000 * most
            check(drop < 0.1, "Voltage lost in a cable", f"{drop * 1000:.1f} mV there and back over {self.length / 1000:g} m")
        for name, net in nets.items():
            if net["role"] != "signal" or not net.get("baud"):
                continue
            one = float(net.get("board_pf") or 0) + float(wire.get("pf_per_m") or 100) * self.length / 1000
            trunk = float(wire.get("pf_per_m") or 100) * float((self.plan.get("trunk") or {}).get("length_mm") or 0) / 1000

            def edge(boards: int) -> tuple[float, float]:
                ohm = 1 / (1 / float(net.get("pull_up_ohm") or 1e9) + boards / float(net.get("board_pull_up_ohm") or 1e12))
                return ohm, 2.2 * ohm * (one * boards + trunk) * 1e-12
            bit, most_on = 1 / float(net["baud"]), min(self.size, self.count)
            ohm, rise = edge(most_on)
            check(rise < 0.3 * bit, f"{name} at {net['baud']} baud", f"{most_on} boards on a box: it rises in {rise * 1e6:.1f} us, a bit is {bit * 1e6:.1f} us (pull-up {ohm:.0f} ohm altogether)")
            if self.count > self.size:
                together = edge(self.count)[1]
                out.append(("NOTE", f"{name} of all boxes joined", f"would rise in {together * 1e6:.1f} us: " + ("keep one serial port per box" if together >= 0.3 * bit else "possible too")))
        for name in nets:
            if nets[name]["role"] == "supply":
                out.append(("NOTE", f"Supply {name}", f"{self._current(name) * self.count:.2f} A for all {self.count} boards, {self._current(name) * min(self.size, self.count) * 1000:.0f} mA per box"))
        ids = [r["node"] for r in self.boards if r["node"] is not None]
        if ids:
            check(len(set(ids)) == len(ids), "Node IDs", f"{min(ids)} to {max(ids)}, each once" + (f"; left out: {', '.join(map(str, self.plan['node_ids'].get('skip') or []))}" if self.plan["node_ids"].get("skip") else ""))
        for text in self.plan.get("notes") or []:
            out.append(("NOTE", "Given", str(text)))
        return out

    def report(self) -> str:
        rows = [f"# {self._name}: cabling", "", f"{self.count} boards, {len(self.boxes)} boxes of up to {self.size}, {self.count * len(self.pins)} wires "
                f"in {self.count} equal cables of {len(self.pins)}.", ""]
        rows += [f"- **{state}** {title}: {text}" for state, title, text in self.checks()]
        rows += ["", "| Part | Number | Needed | Order |", "|---|---|---:|---:|"]
        rows += [f"| {r['part']} | {r['manufacturer']} {r['mpn']} | {r['needed']:g} {r['unit']} | {r['order']} |" for r in self.order()]
        return "\n".join(rows) + "\n"

    def write(self, out: Path) -> list[Path]:
        out.mkdir(parents=True, exist_ok=True)
        files = []
        for name, data in (("head-cable", self.head_cable()), ("system", self.system())):
            files.append(out / f"{name}.netlist.json")
            files[-1].write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        for name, rows in (("connections", self.connections()), ("boards", self.boards), ("order", self.order())):
            files.append(out / f"{name}.csv")
            with open(files[-1], "w", newline="", encoding="utf-8") as stream:
                table = csv.DictWriter(stream, list(rows[0]))
                table.writeheader()
                table.writerows(rows)
        files.append(out / "report.md")
        files[-1].write_text(self.report(), encoding="utf-8")
        return files


DOCUMENTS = "svg,workbook-xlsx,wire-labels-csv,harness-test-csv,cabling-csv,validation-csv"


def routecore_projects(out: Path, routecore: Path, node: str) -> list[str]:
    """Makes the RouteCore projects of the netlists in ``out``, with their documents; returns RouteCore's own findings."""
    said = []
    for name in ("head-cable", "system"):
        project = out / f"{name}.routecore"
        for command in (["scripts/import-netlist.mjs", str(out / f"{name}.netlist.json"), "--output", str(project), "--force"],
                        ["scripts/routecore.mjs", "project", "export", str(project), "--format", DOCUMENTS, "--output", str(out / name)]):
            done = subprocess.run([node, *command], cwd=routecore, capture_output=True, text=True, timeout=120)
            if done.returncode:
                raise CableError(f"RouteCore, {' '.join(command[:3])}: {(done.stderr or done.stdout).strip()[-600:]}")
        done = subprocess.run([node, "scripts/routecore.mjs", "project", "validate", str(project)], cwd=routecore, capture_output=True, text=True, timeout=120)
        said.append(f"{name}: {done.stdout.strip()[-400:]}")
    return said


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cable_array", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("netlist", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--routecore", type=Path, default=Path(__file__).resolve().parents[3] / "externals/route_core")
    parser.add_argument("--node", default=os.environ.get("NODE") or shutil.which("node") or "")
    args = parser.parse_args(argv)
    try:
        array = CableArray(read_netlist(args.netlist), yaml.safe_load(args.plan.read_text(encoding="utf-8")) or {})
        out = args.out.resolve()
        array.write(out)
        print(array.report())
        if args.node and (args.routecore / "scripts/import-netlist.mjs").exists():
            print("\n".join(routecore_projects(out, args.routecore.resolve(), args.node)))
        else:
            print("RouteCore or Node.js not found: only the netlists were written.")
    except (CableError, OSError, yaml.YAMLError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 2 if any(state == "PROBLEM" for state, _, _ in array.checks()) else 0


if __name__ == "__main__":
    sys.exit(main())
