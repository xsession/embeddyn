"""Cables over joints: their shape, strain and life (flexlife.py), in a mechanism (leads.py), in the harness (gui/jointcables.py)."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics import flexlife as f

NODE = shutil.which("node") or shutil.which("node", path=os.path.expanduser("~/tools/node/bin"))
STATIC = Path(f.__file__).parent / "gui" / "static"
WIRE = f.WIRES["servo-26"]


def bend(first, last, reach, length):
    return np.abs(f._bend(first, last, f.shapes(first, last, reach, length)[0]) / length)


# -- the physics --------------------------------------------------------------------------------------------------------------
def test_a_quarter_of_a_circle_is_one():
    assert 1 / bend(0, math.pi / 2, (20, 20), 10 * math.pi) == pytest.approx(20, rel=0.01)


def test_a_cable_is_as_long_as_it_is_and_ends_where_it_is_held():
    t = f.shapes(0.3, -0.8, (40, 10), 60)[0]
    line = f.points(t, 60)
    assert line[-1] == pytest.approx([40, 10], abs=1e-4) and np.linalg.norm(np.diff(line, axis=0), axis=1).sum() == pytest.approx(60)
    assert f.shapes(0, 0, (60, 0), 59) is None


def test_the_copper_equation_is_the_one_of_the_test_method():
    n, d = 1000.0, f.DUCTILITY                        # IPC-TM-650 2.4.2.1, 5.3.1.1, written out
    strain = n ** -0.6 * d ** 0.75 + 0.9 * f.STRENGTH / f.MODULUS * (math.exp(d) / 0.36) ** (0.1785 * math.log10(1e5 / n))
    assert float(f.cycles(strain)) == pytest.approx(n, rel=0.01)
    assert float(f.cycles(0.02)) < float(f.cycles(0.01)) < float(f.cycles(0.005))


def test_a_bending_test_tells_how_the_strands_hold_on():
    there = float(f.cycles(f.acting(WIRE, 0.2) / 15))
    assert f.grip_of_test(WIRE, 15, there) == pytest.approx(0.2, abs=0.005)


def test_cycles_are_counted_by_rainflow():
    assert f.turning([0, 10, 0, 10, 0]) == [(0, 10, 0.5)] * 4
    assert (4, 6, 1.0) in f.turning([0, 6, 4, 10, 0])       # a small one inside a large one
    assert f.turning([0, 0.1, 0, 0.1]) == []


def knee(length_of=1.0, low=-100, high=10):
    places = np.linspace(low, high, f.PLACES)
    ends = []
    for a in np.radians(places):
        x, y = 10 * math.cos(a) + 25 * math.sin(a) - 10, 10 * math.sin(a) - 25 * math.cos(a) - 25
        ends.append((round(-y, 3), round(x, 3), 0.0, round(float(a), 6)))
    return tuple(ends), places


def test_short_is_worse_than_right_and_thick_strands_worse_than_thin():
    ends, places = knee()
    far, moves = f.reach(ends), ((-40.0, 8.0, 1.0),)
    # it is pulled where the joint is straight, and it goes there
    life = {k: f.judged(ends, places, far * k, moves, WIRE) for k in (0.9, 1.01, 1.4)}
    assert life[0.9]["short"] == pytest.approx(0.1 * far) and life[0.9]["cycles"][1] == 0
    assert life[1.01]["cycles"][1] < life[1.4]["cycles"][1] / 10
    few, likely, most = life[1.4]["cycles"]
    assert few < likely < most
    lives = [f.judged(ends, places, far * 1.4, moves, f.WIRES[w])["cycles"][1] for w in ("solid-24", "hookup-26", "servo-26", "silicone-26")]
    assert lives == sorted(lives) and lives[0] < lives[-1] / 100
    good = f.best_length(ends, tuple(places), moves, "servo-26")
    assert good > far and f.judged(ends, places, good, moves, WIRE)["cycles"][1] >= f.ENOUGH


def test_it_is_pulled_only_where_the_way_is_longer_than_it():
    ends, places = knee()
    length = f.reach(ends) - 1
    found, there = f.crossing(ends, length), f.judged(ends, places, length, (), WIRE)["tight"]
    for at in np.linspace(-100, 10, 60):
        x, y = np.interp(at, places, [e[0] for e in ends]), np.interp(at, places, [e[1] for e in ends])
        if abs(math.hypot(x, y) - length) > 0.2:
            assert (f.curvature(found, places, at) is None) == (math.hypot(x, y) > length) == (there[0] <= at <= there[1])


# -- in a mechanism -----------------------------------------------------------------------------------------------------------------
m = pytest.importorskip("embeddyn.mechatronics.mechanism")
from embeddyn.mechatronics.gui import harness, machines, partkinds, systemparts  # noqa: E402
from embeddyn.mechatronics.gui.builder import BuilderError  # noqa: E402

BALL = {"shape": "ball", "size": [30, 30, 30], "mass": 0.1}


def arm(length="", turn=0, side=1, **more):
    return {"floor": False, "gravity": 0, "links": [
        {"name": "base", "parts": [dict(BALL)], "turn": [0, turn, 0]},
        {"name": "arm", "parent": "base", "joint": "hinge", "axis": "z", "low": -60, "high": 60, "work_low": -40, "work_high": 40, "pace": 60, "drive": "position", "strength": 2, "parts": [{**BALL, "at": [40, 0, 0]}]}],
        "leads": [{"name": "lead", "wire": "hookup-26", "feeds": "arm", "path": [{"link": "base", "at": [-25, 12 * side, 0], "way": [1, 0, 0], "length": length}, {"link": "arm", "at": [25, 12 * side, 0], "way": [1, 0, 0]}]}], **more}


def test_a_mechanism_says_what_its_cables_need():
    pytest.importorskip("mujoco")
    found = m.check(arm())
    one = found["cables"][0]
    assert one["joint"] == "arm" and not one["given"] and one["length"] > one["needs"] and one["hours"][1] == pytest.approx(one["cycles"][1] / 3600, rel=0.01)
    assert {"name": "lead_left", "unit": "%"} in found["outputs"]
    short = m.check(arm(length=one["needs"] - 5))
    assert short["cables"][0]["state"] == "short" and "5 mm too short" in short["warnings"][0]


@pytest.mark.parametrize("other", [arm(length=70, side=-1), arm(length=70, turn=90)])
def test_left_and_right_and_turned_are_alike(other):
    pytest.importorskip("mujoco")
    one, two = (m.check(d)["cables"][0] for d in (arm(length=70), other))
    assert two["radius"] == one["radius"] and two["cycles"] == pytest.approx(one["cycles"], rel=0.02)


@pytest.mark.parametrize("change, said", [
    (lambda d: d["leads"][0].update(path=d["leads"][0]["path"][:1]), "two places"), (lambda d: d["leads"][0]["path"][1].update(link="nobody"), "no link"),
    (lambda d: d["leads"][0]["path"][1].update(way=[0, 0, 1]), "twisted"), (lambda d: d["leads"][0]["path"][1].update(way=[0, 0, 0]), "which way"),
    (lambda d: d["links"][1].update(low=None, high=None), "slip ring"), (lambda d: d["leads"][0].update(wire="string"), "no wire"),
    (lambda d: d["leads"][0].update(grip=2), "strands slide")])
def test_what_is_wrong_with_a_cable_is_said(change, said):
    doc = arm()
    change(doc)
    with pytest.raises(BuilderError, match=said):
        m.written_out(doc)


def moved(doc, seconds=6.0):
    plant = type("T", (m.Mechanism,), {"doc": doc})()
    x, rows = plant.initial_state(), []
    for k in range(int(seconds * 100)):
        u = {"arm_target": 40 * math.sin(2 * math.pi * k / 100)}
        x = plant.integrate(k / 100, x, 0.01, u)
        rows.append(plant.output(k / 100, x, u))
    return rows


def test_a_worn_cable_breaks_and_its_drive_goes_limp():
    pytest.importorskip("mujoco")
    new, old = moved(arm(length=60)), moved(arm(length=60, wear=1e6))
    assert 99 < new[-1]["lead_left"] <= 100 and max(r["arm_angle"] for r in new[-100:]) > 30
    assert old[0]["lead_left"] == 100 and old[-1]["lead_left"] == 0 and old[-1]["power"] == 0
    assert [r["lead_left"] for r in old] == sorted((r["lead_left"] for r in old), reverse=True)
    tight = moved(arm(length=45), 1)                          # it needs more: pulled off in the first movement
    assert tight[-1]["lead_left"] == 0


def test_the_wear_in_a_run_is_that_of_the_report():
    pytest.importorskip("mujoco")
    doc = arm(length=60)
    rows = moved(doc, 10)
    s = m.written_out(doc)["leads"][0]["sections"][0]
    counted = f.wear(f.crossing(s["ends"], round(s["flat"], 3)), np.array(s["places"]), f.turning([0.0] + [r["arm_angle"] for r in rows]), f.WIRES["hookup-26"], f.GRIPS[1])
    assert 1 - rows[-1]["lead_left"] / 100 == pytest.approx(counted, rel=0.15)


# -- the cat --------------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def cat(tmp_path, monkeypatch):
    pytest.importorskip("mujoco")
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))

    def make(**values):
        doc = machines.servo_cat()
        for row in doc["values"]:
            row["value"] = values.get(row["name"], row["value"])
        part = partkinds.save({**copy.deepcopy(doc), "id": "cat"})["part"]
        return systemparts.place({"name": "cat", "duration_seconds": values.get("seconds", 8), "step_seconds": 0.01, "root": str(tmp_path), "path": None, "nodes": [], "wires": [], "signals": {}, "extra": {}}, part)["graph"]
    return make


def run(graph):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.gui.document import project_from_graph
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    p = project_from_graph(graph)
    return CoSimulationOrchestrator(p, build_adapters(p)).run()


def test_every_cable_of_the_cat_is_right():
    pytest.importorskip("mujoco")
    found = m.check(machines.servo_cat_body())
    assert found["warnings"] == [] and {c["state"] for c in found["cables"]} == {"good"} and len(found["cables"]) == 26
    assert min(c["cycles"][1] for c in found["cables"]) >= f.ENOUGH


def test_the_cat_walks_and_its_cables_hold(cat):
    rows = run(cat())
    key = lambda name: next(k for k in rows[-1] if k.endswith(name))          # noqa: E731
    assert rows[-1][key("body.body_x")] > 400 and abs(rows[-1][key("body.body_z")]) < 150 and rows[-1][key("body.body_y")] > 120
    assert min(v for k, v in rows[-1].items() if k.endswith("_left")) > 99.9


def test_five_millimetres_less_and_the_leads_over_the_hips_crack(cat):
    rows = run(cat(hip_free=79, ageing=5000, seconds=12))
    left = {k.split("body.")[1]: [r[k] for r in rows] for k in rows[-1] if k.endswith("_left")}
    broken = {k for k, v in left.items() if v[-1] <= 0}
    assert broken and all(k.startswith(("knee_lead", "foot_lead")) for k in broken) and left["knee_lead_1_left"][200] > 50
    assert left["hip_lead_1_left"][-1] > 90


def test_the_harness_gets_its_cables(cat):
    graph = cat()
    made = harness.netlist(graph)
    bundles = {w["bundle"] for w in made["wires"] if w.get("bundle")}
    assert len(bundles) == 20                                                   # 12 servos, a head, 4 feet, the eyes, the camera, the battery
    knee_wires = [w for w in made["wires"] if str(w.get("bundle")).endswith(".knee_lead_1")]
    assert len(knee_wires) == 3 and len({w["length_mm"] for w in knee_wires}) == 1 and 250 < knee_wires[0]["length_mm"] < 400
    pins = {(c["id"], p["id"]) for c in made["components"] for p in c["pins"]}
    assert all((w[e]["component"], w[e]["pin"]) in pins for w in made["wires"] for e in ("from", "to"))
    from embeddyn.mechatronics import partsbom
    names = [line["part"].get("name") for line in partsbom.collect(graph)["lines"]]
    assert names.count("MG996R servo") == 12 and names.count("MG90S servo") == 1


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_editor_offers_the_wires_there_are():
    text = (STATIC / "machinebuilder.js").read_text(encoding="utf-8")
    listed = json.loads(re.search(r"WIRES = (\[\[.*?\]\]);", text)[1].replace("'", '"'))
    assert dict(listed) == {k: w["name"] for k, w in f.WIRES.items()}
    subprocess.run([NODE, "--check", str(STATIC / "machinebuilder.js")], check=True)
