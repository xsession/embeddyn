"""Whole machines: systems of parts (gui/systemparts.py), the ones to begin with (gui/machines.py), the machine tree, the twin monitor."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from embeddyn.mechatronics import plants
from embeddyn.mechatronics.boardkit import chips
from embeddyn.mechatronics.devboards import EXAMPLES, renode_executable
from embeddyn.mechatronics.gui import machines, partkinds, systemparts
from embeddyn.mechatronics.gui.document import project_from_graph, wiring_issues

NODE = shutil.which("node") or shutil.which("node", path=os.path.expanduser("~/tools/node/bin"))
STATIC = Path(systemparts.__file__).with_name("static")
needs_joint = pytest.mark.skipif(chips.platforms_root() is None or not (EXAMPLES / "firmware/arm-joint-l476.elf").is_file(),
                                 reason="no Renode, or build it: make -C examples/mechatronics/firmware/arm-joint-l476")


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


def body(name="Heater", **more):
    return {"kind": "thermal", "name": name, "ambient": 20, "values": [{"name": "mass", "value": 100, "unit": "J/K"}],
            "bodies": [{"name": "block", "capacity": "mass", "heat": True, "output": True}], "paths": [{"a": "block", "b": "surroundings", "resistance": 2}],
            "test": {"inputs": {"block_heat": 10}, "duration": 5}, **more}


def system(members, wires=(), **more):
    return {"kind": "system", "name": "Box", "values": [], "members": members, "wires": [dict(zip("ab", w)) for w in wires], "pins": [], **more}


def project(tmp_path, seconds=1.0, step=0.01):
    return {"name": "t", "duration_seconds": seconds, "step_seconds": step, "root": str(tmp_path), "path": None, "nodes": [], "wires": [], "signals": {}, "extra": {}}


def placed(doc, tmp_path, **kw):
    made = partkinds.save({**doc, "id": doc.get("id", "box")})
    return systemparts.place(project(tmp_path, **kw), made["part"])


def run(graph):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    p = project_from_graph(graph)
    return CoSimulationOrchestrator(p, build_adapters(p)).run()


# -- systems ------------------------------------------------------------------------------------------------------------
def test_many_of_one_part_with_values_and_patterns(tmp_path):
    doc = system([{"name": "zone", "doc": body(), "count": 3, "set": {"mass": "100*i"}}, {"name": "power", "part": "slider", "set": {"value": 5}}], [("power.value", "zone.block_heat")])
    out = placed(doc, tmp_path)
    names = [n["id"] for n in out["graph"]["nodes"]]
    assert names == ["box_zone_1", "box_zone_2", "box_zone_3", "box_power"]
    assert [w["target"]["node"] for w in out["graph"]["wires"]] == names[:3]
    rows = run(out["graph"])
    rise = [rows[-1][f"box_zone_{i}.block_temp"] - 20 for i in (1, 2, 3)]
    assert rise[0] > rise[1] > rise[2] > 0
    assert rise[0] == pytest.approx(10 * (1 - math.exp(-1 / 200)), rel=0.03)      # 5 W, 2 K/W, 100 J/K


def test_what_is_wired_wrongly_is_said():
    found = partkinds.check(system([{"name": "a", "part": "slider"}, {"name": "b", "part": "slider"}, {"name": "z", "doc": body()}], [("a.value", "z.block_heat"), ("b.value", "z.block_heat")], id="x"))
    assert any("fed twice" in e for e in found["errors"])
    assert partkinds.check(system([{"name": "z", "doc": body()}], [("nobody.value", "z.block_heat")], id="x"))["errors"]
    assert partkinds.check(system([{"name": "z", "doc": body()}, {"name": "z", "doc": body()}], id="x"))["errors"]


def test_a_system_in_a_system_becomes_a_branch_of_the_tree(tmp_path):
    inner = system([{"name": "heater", "doc": body()}], name="Zone", pins=[{"name": "power", "to": "heater.block_heat"}])
    out = placed(system([{"name": "left", "doc": inner}, {"name": "right", "doc": inner}, {"name": "knob", "part": "slider"}], [("knob.value", "left.power"), ("knob.value", "right.power")]), tmp_path)
    tree = systemparts.tree(out["graph"])
    assert [c["path"] for c in tree["children"]] == ["box"]
    top = tree["children"][0]
    assert {c["path"]: c["parts"] for c in top["children"]} == {"box/left": ["box_left_heater"], "box/right": ["box_right_heater"]}
    assert top["parts"] == ["box_knob"] and len(tree["all"]) == 3


def test_a_wire_between_units_converts(tmp_path):
    assert systemparts.conversion("mm", "m") == pytest.approx((0.001, 0))
    gain, offset = systemparts.conversion("degC", "K")
    assert gain * 20 + offset == pytest.approx(293.15)
    assert systemparts.conversion("mm", "V") is None


def test_the_same_system_twice_does_not_mix(tmp_path):
    doc = system([{"name": "z", "doc": body()}, {"name": "knob", "part": "slider"}], [("knob.value", "z.block_heat")])
    part = partkinds.save({**doc, "id": "box"})["part"]
    one = systemparts.place(project(tmp_path), part)
    two = systemparts.place(one["graph"], part)
    ids = [n["id"] for n in two["graph"]["nodes"]]
    assert len(set(ids)) == 4 and two["name"] != one["name"]
    assert {c["name"] for c in systemparts.tree(two["graph"])["children"]} == {one["name"], two["name"]}
    assert len({w["id"] for w in two["graph"]["wires"]}) == 2


def test_other_values_are_a_file_of_their_own_and_follow_the_part(tmp_path):
    out = placed(system([{"name": "z", "doc": body(), "set": {"mass": 50}}]), tmp_path)
    model = out["graph"]["nodes"][0]["spec"]["model"]
    file = Path(model.split(".py:")[0] + ".py")
    file = file if file.is_absolute() else tmp_path / file
    before = file.read_text()
    changed = json.loads(next((tmp_path / "parts").glob("*z*.part.json")).read_text())
    changed["paths"][0]["resistance"] = 4
    partkinds.save(changed)
    assert file.read_text() != before


def test_what_a_machine_brings_along_stands_under_its_name(tmp_path):
    inner = system([{"name": "heater", "doc": body()}], name="Zone")
    partkinds.save({**system([{"name": "left", "doc": inner}], name="Oven"), "id": "oven"})
    partkinds.save({**body("Mine"), "id": "oven_mitt"})
    found = {p["name"]: p["category"] for p in partkinds.library_parts()}
    assert found["Oven"] == found["Mine"] == "My parts"
    assert found["Zone"] == "Parts of Oven" and found["Heater"] == "Parts of Oven"


# -- the machines to begin with ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("which", ["humanoid", "cat", "servo_cat", "ct", "power_unit"])
def test_every_machine_is_right_as_it_is(which):
    pytest.importorskip("mujoco")
    doc = getattr(machines, which)()
    found = partkinds.check({**copy.deepcopy(doc), "id": which})
    assert found["errors"] == [] and found["warnings"] == []


def test_the_humanoid_stands_and_squats(tmp_path):
    pytest.importorskip("mujoco")
    out = placed({**machines.humanoid(), "id": "man"}, tmp_path, seconds=6, step=0.004)
    assert [i for i in wiring_issues(out["graph"]) if i.get("severity") == "error"] == []
    rows = run(out["graph"])
    height, pitch = [r["man_body.body_y"] for r in rows], [abs(r["man_body.body_pitch"]) for r in rows]
    assert min(height) < 800 < 860 < max(height)
    assert max(pitch) < 3 and max(abs(r["man_body.body_roll"]) for r in rows) < 3
    assert rows[-1]["man_power_battery.bus"] < 50.5


def test_the_cat_keeps_its_feet_when_the_heading_jumps(tmp_path):
    pytest.importorskip("mujoco")
    doc = machines.cat()
    next(m for m in doc["members"] if m["name"] == "turn")["set"]["value"] = -1           # 60 degrees at once
    rows = run(placed({**doc, "id": "cat"}, tmp_path, seconds=9, step=0.004)["graph"])
    assert min(r["cat_body.body_y"] for r in rows) > 120
    assert max(abs(r["cat_body.body_roll"]) for r in rows) < 25
    assert rows[-1]["cat_body.body_yaw"] == pytest.approx(-60, abs=8)
    assert math.hypot(rows[-1]["cat_body.body_x"], rows[-1]["cat_body.body_z"]) > 2500


def test_the_ct_scans_and_its_twin_sees_the_worn_tube(tmp_path):
    pytest.importorskip("mujoco")
    rows = run(placed({**machines.ct(), "id": "ct"}, tmp_path, seconds=26, step=0.004)["graph"])
    at = lambda t: rows[int(t / 0.004)]                                                   # noqa: E731
    assert at(8)["ct_gantry.ring_speed"] == pytest.approx(720, rel=0.02)
    assert at(13)["ct_gantry.table_position"] - at(9)["ct_gantry.table_position"] == pytest.approx(4 * 40 / 0.5, rel=0.03)      # pitch 1
    assert at(5)["ct_source_twin.alarm"] == 0 and at(5)["ct_source_twin.match"] > 95
    assert rows[-1]["ct_source_twin.alarm"] == 1 and rows[-1]["ct_source_twin.offset"] > 0


def test_the_twin_monitor():
    twin = plants.TwinMonitor(tolerance=2, window=1)
    x = twin.initial_state()
    assert twin.output(0, x, {"measured": 5, "model": 5}) == {"error": 0, "rms": 0, "offset": 0, "match": 100, "alarm": 0}
    for _ in range(8000):
        x = [a + 0.001 * d for a, d in zip(x, twin.derivatives(0, x, {"measured": 8, "model": 5}))]
    far = twin.output(0, x, {"measured": 8, "model": 5})
    assert far["rms"] == pytest.approx(3, abs=0.01) and far["offset"] == pytest.approx(3, abs=0.01) and far["alarm"] == 1 and far["match"] == pytest.approx(25, abs=0.5)
    with pytest.raises(ValueError):
        plants.TwinMonitor(tolerance=0)


# -- MuJoCo is not there ----------------------------------------------------------------------------------------------------
def test_a_missing_engine_is_installed_by_the_lab(monkeypatch):
    from embeddyn.mechatronics import mechanism
    from embeddyn.mechatronics.gui import provision

    def missing():
        raise mechanism.NoEngine("not installed")
    done = []
    monkeypatch.setattr(mechanism, "_mujoco", missing)
    monkeypatch.setattr(partkinds, "_engine", {"thread": None, "log": [], "failed": ""})
    monkeypatch.setattr(provision, "enabled", lambda: True)
    monkeypatch.setattr(provision, "run", lambda key, title, steps, log: done.append((key, [s.command for s in steps])))
    found = partkinds.check({**machines.cat_body(), "id": "cat"})
    partkinds._engine["thread"].join(10)
    assert found["setup"] and "being installed" in found["errors"][0]
    assert done[0][0] == "mujoco" and any("mujoco>=3.5" in c for c in done[0][1])
    monkeypatch.setattr(partkinds, "_engine", {"thread": None, "log": [], "failed": "no network"})
    found = partkinds.check({**machines.cat_body(), "id": "cat"})
    assert not found["setup"] and "no network" in found["errors"][0]


# -- the tree, in Python and on the page ----------------------------------------------------------------------------------------
@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_page_and_python_see_the_same_tree(tmp_path):
    nodes = [{"id": i} for i in ("a", "b", "c", "d", "e", "f")]
    graph = {"name": "M", "nodes": nodes, "view": {"groups": [{"id": "g1", "label": "arm", "path": "robot/arm", "members": ["a", "b"]}, {"id": "g0", "label": "robot", "path": "robot", "members": ["a", "b", "c"]},
                                                              {"id": "g2", "label": "By hand", "members": ["d", "gone"]}]}, "extra": {"metadata": {"system": {"instances": {"e": "gantry.drive.motor"}}}}}
    script = tmp_path / "tree.mjs"
    script.write_text(f"import {{ treeOf }} from {json.dumps((STATIC / 'clusters.js').as_uri())};\nconsole.log(JSON.stringify(treeOf({json.dumps(graph)})));")
    page = json.loads(subprocess.run([NODE, str(script)], capture_output=True, text=True, check=True).stdout)
    assert page == systemparts.tree(graph)
    robot = next(c for c in page["children"] if c["name"] == "robot")
    assert robot["parts"] == ["c"] and robot["children"][0]["parts"] == ["a", "b"] and page["parts"] == ["f"]


# -- the command line --------------------------------------------------------------------------------------------------------------
def test_a_machine_from_the_command_line(tmp_path):
    pytest.importorskip("mujoco")
    from typer.testing import CliRunner

    from embeddyn.mechatronics.cli import mechatronics_app
    cli, file = CliRunner(), tmp_path / "scan" / "ct.yaml"
    assert "CT scanner twin" in cli.invoke(mechatronics_app, ["machine", "list"]).output
    made = cli.invoke(mechatronics_app, ["machine", "new", "CT scanner twin", str(file), "--set", "patient=120", "--duration", "2"])
    assert made.exit_code == 0, made.output
    tree = json.loads(cli.invoke(mechatronics_app, ["machine", "tree", str(file), "--json"]).output)
    assert tree["children"][0]["children"][0]["name"] == "source" and len(tree["all"]) == 9
    assert "- ct_scanner_twin_gantry" in cli.invoke(mechatronics_app, ["machine", "tree", str(file)]).output
    assert cli.invoke(mechatronics_app, ["machine", "new", "CT scanner twin", str(file)]).exit_code != 0           # it is there already
    wrong = cli.invoke(mechatronics_app, ["machine", "new", "CT scanner twin", str(tmp_path / "x.yaml"), "--set", "colour=3"])
    assert wrong.exit_code == 1 and not (tmp_path / "x.yaml").exists()


# -- boards and firmware --------------------------------------------------------------------------------------------------
@needs_joint
def test_an_emulation_is_a_member_with_values_for_its_unwired_inputs(tmp_path):
    doc = system([{"name": "knob", "part": "slider", "set": {"value": 2}}, {"name": "mcu", "part": "emulation_arm_joint_l476", "count": 2, "set": {"kp": "i + 4"}}], [("knob.value", "mcu.command")], step=0.001)
    found = partkinds.check({**doc, "id": "box"})
    assert not found["errors"] and found["about"]["boards"] == 2 and found["about"]["step"] == 0.001
    assert {p["name"]: p["direction"] for p in found["members"]["mcu"]["ports"]}.items() >= {"command": "in", "kp": "in", "in1": "out"}.items()
    graph = placed(doc, tmp_path)["graph"]
    assert [graph["signals"][f"box_mcu_{k}.kp"]["initial"] for k in (1, 2)] == [5, 6]
    assert graph["signals"]["box_mcu_1.temperature"]["initial"] == 25 and graph["signals"]["box_mcu_1.features"]["initial"] == 4    # as the emulation says
    assert graph["step_seconds"] == 0.001 and graph["extra"]["scheduler"] == {"parallel": True}
    project_from_graph(graph)


def test_a_finer_project_step_stays_and_a_nested_system_passes_its_step_on(tmp_path):
    inner = system([{"name": "knob", "part": "slider"}], step=0.002)
    out = placed(system([{"name": "inner", "doc": {**inner, "name": "Inner"}}], step=0.005), tmp_path, step=0.0005)
    assert out["step"] == 0.002 and out["graph"]["step_seconds"] == 0.0005 and "scheduler" not in out["graph"]["extra"]
    assert any("step" in e for e in partkinds.check({**inner, "id": "box", "step": 5})["errors"])


@needs_joint
def test_an_input_that_the_firmware_does_not_have_is_named(tmp_path):
    with pytest.raises(partkinds.BuilderError, match="no input gain"):
        placed(system([{"name": "mcu", "part": "emulation_arm_joint_l476", "set": {"gain": 1}}]), tmp_path)


def test_a_dev_board_is_a_member_and_a_wire_takes_the_place_of_its_button(tmp_path):
    members = [{"name": "press", "part": "slider"}, {"name": "board", "part": "devboard_nucleo_l476rg"}, {"name": "other", "part": "devboard_nucleo_l476rg"}]
    graph = placed(system(members, [("press.value", "board.b1")]), tmp_path)["graph"]
    ids = [n["id"] for n in graph["nodes"]]
    assert "box_board_b1" not in ids and "box_other_b1" in ids            # the other one keeps its own button
    assert not [w for w in graph["wires"] if any(w[k].get("node") not in ids for k in ("source", "target") if isinstance(w.get(k), dict) and "node" in w[k])]
    project_from_graph(graph)


@needs_joint
def test_firmware_joint_and_model_joint_have_the_same_pins():
    a, b = (partkinds.check({**doc, "id": "j"}) for doc in (machines.joint_firmware(), machines.joint_model()))
    assert not a["errors"] + b["errors"] and (a["inputs"], a["outputs"]) == (b["inputs"], b["outputs"])


def test_the_arm_follows_its_motion_with_model_joints(tmp_path):
    pytest.importorskip("mujoco")
    arm = {**machines.firmware_arm(), "id": "arm"}
    for row in arm["members"]:
        if row["name"] in ("shoulder", "elbow"):
            row["doc"] = machines.joint_model()
    last = run(placed(arm, tmp_path, seconds=2.0, step=0.001)["graph"])[-1]
    assert last["arm_arm.upper_angle"] == pytest.approx(last["arm_motion.upper"], abs=4)


def test_the_joint_firmware_moves_a_motor_in_renode(tmp_path):
    """The program itself: 30 degrees asked, the joint goes there against its inertia."""
    binary = os.environ.get("RENODE_BIN") or shutil.which("renode")
    if not binary or not Path(binary).exists():
        pytest.skip("needs Renode")
    load = {"kind": "environment", "name": "Load", "values": [], "inputs": [{"name": "torque", "unit": "N*m"}],
            "signals": [{"name": "push", "shape": "formula", "formula": "torque", "unit": "N*m"}], "test": {"inputs": {"torque": 1}, "duration": 1}}
    doc = system([{"name": "ask", "part": "slider", "set": {"value": 30}}, {"name": "joint", "doc": machines.joint_firmware()}, {"name": "load", "doc": load}],
                 [("ask.value", "joint.command"), ("joint.torque", "load.torque")])
    last = run(placed(doc, tmp_path, seconds=0.1, step=0.001)["graph"])[-1]
    assert last["box_joint_mcu.target"] == pytest.approx(math.radians(30), abs=0.02)
    assert last["box_joint_mcu.in1"] > last["box_joint_mcu.in2"] and last["box_load.push"] > 0


# -- links between boards -------------------------------------------------------------------------------------------------
MCU = "emulation_serial_link_f405"
needs_platforms = pytest.mark.skipif(chips.platforms_root() is None, reason="no Renode: its platform files describe the chips")
needs_renode = pytest.mark.skipif(renode_executable() is None, reason="no Renode")


def lines(graph):
    return {n["id"]: {s["port"]: s["publish"] for s in n["spec"]["options"].get("serial") or []} for n in graph["nodes"] if n["kind"] == "instance"}


@needs_platforms
def test_linked_boards_share_a_line_and_no_other(tmp_path):
    doc = system([{"name": n, "part": MCU} for n in "abcd"], [("a.usart1", "b.usart1"), ("d.usart3", "c.usart3"), ("b.usart1", "c.usart1")])
    found = lines(placed(doc, tmp_path)["graph"])
    line = found["box_a"]["usart1"]
    assert found["box_b"] == {"usart1": line} and found["box_c"]["usart1"] == line            # a and c over b
    assert found["box_c"]["usart3"] == found["box_d"]["usart3"] != line


@needs_platforms
def test_many_boards_on_the_bus_of_one_master_and_a_link_through_a_subsystem(tmp_path):
    inner = {**system([{"name": "mcu", "part": MCU}]), "name": "Leg", "pins": [{"name": "bus", "to": "mcu.can1"}]}
    doc = system([{"name": "master", "part": "devboard_ek_lm3s2965"}, {"name": "leg", "doc": inner, "count": 3}], [("master.can", "leg.bus")])
    graph = placed(doc, tmp_path)["graph"]
    cans = {n["id"]: n["spec"]["options"]["can"] for n in graph["nodes"] if n["kind"] == "instance"}
    assert len(cans) == 4 and {c["publish"] for c in cans.values()} == {c["subscribe"] for c in cans.values()} == {"can.box"}
    assert len({c["name"] for c in cans.values()}) == 4
    assert [n["protocol"] for n in graph["nodes"] if n["kind"] == "bus" and n["topic"] == "can.box"] == ["CAN"]


@needs_platforms
@pytest.mark.parametrize("wire, says", [(("a.usart1", "b.can1"), "a serial line.*a CAN bus"), (("a.usart1", "a.usart1"), "itself"), (("a.usart1", "knob.value"), "a single pin"), (("a.usart2", "b.usart1"), "no pin usart2")])
def test_a_link_that_cannot_be_is_named(wire, says):
    found = partkinds.check({**system([{"name": "a", "part": MCU}, {"name": "b", "part": MCU}, {"name": "knob", "part": "slider"}], [wire]), "id": "box"})
    assert found["errors"] and re.search(says, found["errors"][0])            # usart2 is the console


def events(graph):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    p = project_from_graph(graph)
    runtime = CoSimulationOrchestrator(p, build_adapters(p))
    runtime.run()
    return list(runtime._event_log)


@needs_renode
def test_linked_boards_hear_each_other(tmp_path):
    graph = placed({**machines.serial_boards(), "id": "two"}, tmp_path, seconds=0.08, step=0.005)["graph"]
    at = {n["id"]: n for n in graph["nodes"]}
    assert at["two_left_hears"]["ports"][0]["signal"] == "two_left.console"
    assert abs(at["two_left"]["x"] - at["two_right"]["x"]) >= 440 or abs(at["two_left"]["y"] - at["two_right"]["y"]) >= 80            # beside, not over each other
    assert at["bus_serial_two"]["y"] > max(n["y"] for i, n in at.items() if i != "bus_serial_two") + 60
    log = events(graph)
    for one in ("two_left", "two_right"):
        assert any("got 00 FF 0A 00 FF" in str(e.payload) for who, e in log if who == one and e.topic == f"{one}.console")


@needs_renode
def test_two_can_buses_in_one_machine_stay_apart(tmp_path):
    a, b = "devboard_ek_lm3s2965", "devboard_lm3s2110_can_device"
    doc = system([{"name": "m1", "part": a}, {"name": "d1", "part": b}, {"name": "m2", "part": a}, {"name": "d2", "part": b}], [("m1.can", "d1.can"), ("m2.can", "d2.can")])
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    p = project_from_graph(placed(doc, tmp_path, seconds=0.5, step=0.01)["graph"])
    runtime = CoSimulationOrchestrator(p, build_adapters(p))
    for _ in runtime.iterate():                          # the program sends when its button goes down: only d1's does
        runtime.forced["box_d1.up"] = float(0.2 <= runtime.current_time < 0.4)
    sent = {(who, e.topic) for who, e in runtime._event_log if e.topic.startswith("can")}
    assert ("box_d1", "can.box") in sent and {topic for _, topic in sent} == {"can.box"}
