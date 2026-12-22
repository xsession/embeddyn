"""Cables for many copies of a board: counts, node IDs, ratings, bus speed, and RouteCore projects from them."""
import copy
import csv
import shutil
from pathlib import Path

import pytest

from embeddyn.mechatronics.importer.cable_array import CableArray, CableError, routecore_projects
from embeddyn.mechatronics.importer.kicad_netlist import Component, Net, Netlist, Node

PLAN = {
    "name": "Sensors", "board": {"connector": "J1", "count": 20, "prefix": "S"}, "boxes": {"size": 8}, "node_ids": {"first": 1, "skip": [5]}, "length_mm": 2000,
    "housing": {"manufacturer": "ACME", "mpn": "H-5", "voltage_v": 50, "current_a": 1}, "contact": {"mpn": "C-1", "awg": [22, 28]},
    "wire": {"mpn": "W-26", "awg": 26, "voltage_v": 300, "pf_per_m": 100},
    "nets": {"BUS": {"role": "signal", "baud": 9600, "pull_up_ohm": 1000, "board_pf": 50}, "+5V": {"role": "supply", "voltage_v": 5, "current_a": 0.02},
             "GND": {"role": "ground"}, "BIAS": {"role": "own", "voltage_v": 40}}}


@pytest.fixture
def netlist(tmp_path):
    parts = {ref: Component(ref=ref, value=ref) for ref in ("J1", "U1")}
    nets = [Net(name, [Node("J1", str(n)), Node("U1", str(n))]) for n, name in enumerate(("BUS", "+5V", "GND", "BIAS"), 1)]
    return Netlist(tmp_path / "board.net", parts, [*nets, Net("Net-(J1-Pad5)", [Node("J1", "5")])])


def test_boards_boxes_and_order(netlist):
    array = CableArray(netlist, PLAN)
    assert array.boxes == ["X1", "X2", "X3"] and array.boards[-1] == {"board": "S20", "cable": "C20", "box": "X3", "socket": 4, "node": 21}
    assert 5 not in [b["node"] for b in array.boards]
    rows = array.connections()
    assert len(rows) == 80 and len({r["label"] for r in rows}) == 80            # pin 5 goes nowhere: no wire
    assert {r["part"]: r["needed"] for r in array.order()} == {"housing": 40, "contact": 160, "wire": 160}
    cable, system = array.head_cable(), array.system()
    assert len(cable["wires"]) == 4 and len(system["wires"]) == 20 + 3 * 3
    assert not [c for c in array.checks() if c[0] == "PROBLEM"]


def test_what_does_not_fit_is_said(netlist):
    plan = copy.deepcopy(PLAN)
    plan["nets"]["BIAS"]["voltage_v"], plan["nets"]["BUS"]["baud"], plan["wire"]["awg"] = 400, 1000000, 20
    assert {title for state, title, _ in CableArray(netlist, plan).checks() if state == "PROBLEM"} == \
        {"Connector voltage", "Wire voltage", "BUS at 1000000 baud", "Wire in the contact"}


@pytest.mark.parametrize("change, message", [
    (lambda p: p["nets"].pop("BIAS"), "not described: BIAS"), (lambda p: p["nets"].update(X={"role": "own"}), "not on J1: X"),
    (lambda p: p["board"].update(count=300), "node IDs up to"), (lambda p: p["board"].update(connector="J9"), "no J9"), (lambda p: p["nets"]["GND"].update(role="earth"), "role is one of")])
def test_refusals(netlist, change, message):
    plan = copy.deepcopy(PLAN)
    change(plan)
    with pytest.raises(CableError, match=message):
        CableArray(netlist, plan)


def test_routecore_makes_projects_of_it(netlist, tmp_path):
    root, node = Path(__file__).resolve().parents[2] / "externals/route_core", shutil.which("node")
    if not node or not (root / "scripts/import-netlist.mjs").exists():
        pytest.skip("needs RouteCore and Node.js")
    out = tmp_path / "out"
    CableArray(netlist, PLAN).write(out)
    said = routecore_projects(out, root, node)
    assert all("0 errors, 0 warnings" in line for line in said)
    labels, = (out / "head-cable").glob("*wire-labels.csv")
    assert len(list(csv.reader(labels.open(encoding="utf-8")))) > 4
