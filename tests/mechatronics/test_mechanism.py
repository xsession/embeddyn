"""Mechanisms (mechanism.py): from links and joints to physics, pins and a 3-D body."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("mujoco")

from embeddyn.mechatronics import mechanism as m  # noqa: E402
from embeddyn.mechatronics.gui import bodymodel  # noqa: E402
from embeddyn.mechatronics.gui.builder import BuilderError  # noqa: E402

BALL = {"shape": "ball", "size": [40, 40, 40], "mass": 1}
STATIC = Path(m.__file__).parent / "gui" / "static"


def link(name, **more):
    return {"name": name, "parts": [dict(BALL)], **more}


def test_a_pendulum_swings_at_its_own_pace():
    doc = {"links": [link("arm", joint="hinge", axis="z", at=[0, 2000, 0], start=5, damping=0, parts=[{**BALL, "at": [0, -1000, 0]}])], "floor": False}
    out = m.trial(doc, {}, 2 * math.pi * math.sqrt(1 / 9.81), 200)["outputs"]["arm_angle"]
    assert out[0] == pytest.approx(5) and out[-1] == pytest.approx(5, abs=0.05) and min(out) == pytest.approx(-5, abs=0.05)


def test_drives_go_where_they_are_told_and_no_harder_than_they_can():
    arm = lambda **k: {"links": [link("arm", joint="hinge", axis="z", parts=[{**BALL, "at": [500, 0, 0]}], **k)], "floor": False}   # noqa: E731
    place = m.trial(arm(drive="position", strength=60, load=True), {"arm_target": 45}, 3)["outputs"]
    assert place["arm_angle"][-1] == pytest.approx(45, abs=1) and place["arm_load"][-1] == pytest.approx(9.81 * 0.5 * math.cos(math.radians(45)), abs=0.2)
    assert m.trial(arm(drive="position", strength=2), {"arm_target": 45}, 3)["outputs"]["arm_angle"][-1] < 0       # 4.9 N*m would be needed
    turning = m.trial({"gravity": 0, **arm(drive="speed", strength=60, speed=True)}, {"arm_speed_target": 90}, 3)["outputs"]
    assert turning["arm_speed"][-1] == pytest.approx(90, abs=1)
    slide = {"links": [link("table", joint="slide", axis="x", drive="position", strength=500, low=0, high=400, at=[0, 500, 0])]}
    assert "inside the floor" in m.check({"links": [link("table", joint="hinge", axis="y")]})["warnings"][-1]
    assert m.trial(slide, {"table_target": 900}, 3)["outputs"]["table_position"][-1] == pytest.approx(400, abs=3)


def test_what_is_free_falls_on_the_floor_and_is_felt():
    doc = {"links": [link("box", joint="free", at=[0, 500, 0], touch=True, push="x", parts=[{"shape": "box", "size": [200, 100, 200], "mass": 2}])]}
    out = m.trial(doc, {}, 2)["outputs"]
    assert out["box_y"][0] == 500 and out["box_y"][-1] == pytest.approx(50, abs=2) and out["box_touch"][-1] == pytest.approx(19.62, abs=0.3)
    assert m.trial(doc, {"box_push": 40}, 2)["outputs"]["box_x"][-1] > 500


def test_rows_for_many_legs_and_chains():
    doc = {"values": [{"name": "long", "value": 400}], "links": [link("trunk", joint="free", at=[0, 300, 0]),
           link("hip", count=4, parent="trunk", joint="hinge", axis="z", at=["long/2 * (1 if i <= 2 else -1)", 0, "80 * (-1)^i"], drive="position", strength=10),
           link("knee", count=4, parent="hip", joint="hinge", axis="z", at=[0, -120, 0]), link("tail", count=3, chain=True, parent="trunk", joint="hinge", axis="y", at=["-long/2 if i < 2 else -50", 0, 0])]}
    plan = m.written_out(doc)
    by = {q["name"]: q for q in plan["links"]}
    assert by["hip_1"]["at"] == [200, 0, -80] and by["hip_4"]["at"] == [-200, 0, 80] and by["knee_3"]["parent"] == "hip_3"
    assert by["tail_1"]["parent"] == "trunk" and by["tail_3"]["parent"] == "tail_2" and by["tail_3"]["at"][0] == -50
    assert [p["name"] for p in m.inputs(plan)] == [f"hip_{k}_target" for k in range(1, 5)]
    assert m.written_out(doc, {"long": 600})["links"][1]["at"][0] == 300


def test_ties_make_gears_and_closed_loops():
    gear = {"links": [link("a", joint="hinge", axis="z", drive="position", strength=50), link("b", joint="hinge", axis="z", at=[300, 0, 0])], "ties": [{"kind": "gear", "a": "b", "b": "a", "ratio": -2}], "floor": False, "gravity": 0}
    out = m.trial(gear, {"a_target": 30}, 3)["outputs"]
    assert out["b_angle"][-1] == pytest.approx(-60, abs=1)


@pytest.mark.parametrize("links, said", [
    ([], "add a link"), ([link("a"), link("a")], "two links"), ([link("a", parent="b")], "not there"), ([link("a", joint="hinge", parts=[])], "weighs nothing"),
    ([link("a", parent="b"), link("b", parent="a")], "by itself"), ([link("a", joint="hinge", drive="position")], "how strong"), ([link("a", joint="hinge", low=5, high=5)], "below its highest"),
    ([link("a", turn=[0, 30, 0]), link("b", parent="a", joint="hinge", axis="x")], "slanted"), ([link("a", parts=[{"shape": "box", "size": [1, 0, 1]}])], "above 0")])
def test_what_is_wrong_is_said_in_words(links, said):
    with pytest.raises(BuilderError, match=said):
        m.check({"links": links})


def test_its_parameters_can_be_set_on_the_placed_part(tmp_path):
    from embeddyn.mechatronics.adapters.python_model import PythonModelAdapter
    doc = {"name": "Arm", "floor": False, "values": [{"name": "payload", "value": 1}, {"name": "twice", "value": "2*payload"}],
           "links": [link("arm", joint="hinge", axis="z", drive="position", strength=60, load=True, parts=[{**BALL, "mass": "payload", "at": [500, 0, 0]}])]}
    (tmp_path / "arm.py").write_text(m.generate(doc, "Part_arm"))
    found = []
    for payload in (1, 3):
        a = PythonModelAdapter("arm.py:Part_arm", root=str(tmp_path), parameters={"payload": payload}, inputs={"arm_target": "t"}, outputs={"arm_load": "l", "arm_angle": "a"}, max_step=0.05)
        a.start({})
        for k in range(1, 301):
            out = a.step(k * 0.01, 0.01, {"t": 0.0}).outputs
        kept = a.checkpoint()
        later = a.step(3.01, 0.01, {"t": 20.0}).outputs
        a.restore(kept)
        assert a.step(3.01, 0.01, {"t": 20.0}).outputs == later
        found.append(out["l"])
    assert found[1] == pytest.approx(3 * found[0], rel=0.02) and found[0] == pytest.approx(4.905, abs=0.05)


def _node():
    return shutil.which("node") or shutil.which("node", path=os.path.expanduser("~/tools/node/bin"))


@pytest.mark.skipif(not _node(), reason="node is not installed")
def test_the_3d_body_stands_where_the_physics_does(tmp_path):
    """The model that is drawn, moved by the pins, puts every shape where MuJoCo has it."""
    doc = {"links": [link("base", joint="free", at=[100, 900, -50], turn=[0, 90, 0]), link("ring", parent="base", joint="hinge", axis="x", at=[0, 100, 30], start=25, damping=0),
                     link("mast", parent="ring", turn=[0, 0, 90], at=[10, 20, 30], parts=[{"shape": "box", "size": [30, 60, 90], "at": [5, 6, 7], "turn": [10, 20, 30], "mass": 0.5}]),
                     link("rod", parent="mast", joint="slide", axis="y", at=[0, 80, 0], start=30, low=-100, high=100), link("post", at=[600, 300, 0]), link("lid", parent="post", joint="hinge", axis="y", start=70)]}
    plan = m.written_out(doc)
    view = m.body(plan)
    assert bodymodel.check(view) == []
    plant = type("T", (m.Mechanism,), {"doc": doc})()
    x = plant.integrate(0, plant.initial_state(), 0.35, {})
    out = plant.output(0.35, x, {})
    script = tmp_path / "t.mjs"
    script.write_text(f"import {{ solve, frames, placed }} from {json.dumps((STATIC / 'bodymodel.js').as_uri())};\nconst m = {json.dumps(view)}, v = {json.dumps(out)};\n"
                      "const s = solve(m), f = frames(s, v); if (s.findings.length) throw new Error(JSON.stringify(s.findings));\nconsole.log(JSON.stringify(Object.fromEntries(s.solids.map((q) => [q.id, placed(q, f[q.rides])]))));")
    drawn = json.loads(subprocess.run([_node(), str(script)], capture_output=True, text=True, check=True).stdout)
    for name, where in drawn.items():
        g = plant.mujoco.mj_name2id(plant.model, plant.mujoco.mjtObj.mjOBJ_GEOM, name.replace("__", "."))
        assert np.allclose(where["at"], plant.data.geom_xpos[g] * 1000, atol=0.05), name
        assert np.allclose(np.array(where["rot"]), plant.data.geom_xmat[g].reshape(3, 3), atol=1e-3), name
