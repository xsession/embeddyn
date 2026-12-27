"""The Power workspace: what takes power in a project, and the tree that a run gives (gui/power.py)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from embeddyn.mechatronics.gui import power

STATIC = Path(power.__file__).with_name("static")


def _node(ident: str, domain: str, ins=(), outs=(), **options):
    ports = [{"name": n, "direction": d, "unit": u, "signal": s} for d, rows in (("in", ins), ("out", outs)) for n, u, s in rows]
    return {"id": ident, "kind": "instance", "label": ident, "part": ident, "domain": domain, "spec": {"options": options}, "ports": ports}


def _graph(*nodes, wires=(), view=None, name="machine"):
    return {"name": name, "nodes": list(nodes), "wires": list(wires), "signals": {}, "view": view or {}}


def _flat(branch):
    return [branch, *(b for c in branch["children"] for b in _flat(c))]


def _rows(result):
    return {b["label"]: b for b in _flat(result["tree"])}


ROBOT = _graph(
    _node("body", "mechanical", [("knee_target", "deg", "goal")], [("knee_power", "W", "body.knee_power"), ("power", "W", "body.power")]),
    _node("draw", "environment", [("mechanical", "W", "body.power")], [("current", "A", "draw.current"), ("loss", "W", "draw.loss")]),
    _node("sink", "environment", [("taken", "A", "draw.current")], [("load", "A", "sink.load")]),
    _node("battery", "electrical", [("load", "A", "battery.load")], [("bus", "V", "battery.bus")]),
    wires=[{"kind": "coupling", "signal": "sink.load", "target_signal": "battery.load"}])


def _robot_run(volts=None):
    t = np.linspace(0, 10, 1001)
    knee = np.where(t < 5, 100.0, 0.0)
    bus = np.full_like(t, 50.0) if volts is None else volts(t)
    amperes = (knee / 0.8 + 40) / 50
    return t, {"body.knee_power": knee, "body.power": knee, "draw.current": amperes, "draw.loss": knee * 0.25, "battery.load": -amperes, "battery.bus": bus}


def test_the_parts_add_up_to_what_the_battery_gives():
    result = power.measure(ROBOT, *_robot_run())
    rows, battery = _rows(result), result["supplies"][0]
    assert result["tree"]["joules"] == pytest.approx(battery["joules"], rel=1e-9)
    assert rows["knee"]["joules"] == pytest.approx(500, rel=0.01)                     # with no loss of its own: the drive electronics have it
    assert rows["losses and electronics"]["joules"] == pytest.approx(40 * 10 + 25 * 5, rel=0.01)
    assert not rows["all drives"]["load"]["counted"] and not rows["loss"]["load"]["counted"]


def test_when_the_power_was_needed():
    result = power.measure(ROBOT, *_robot_run(), bins=10)
    knee = _rows(result)["knee"]
    assert knee["curve"][:4] == pytest.approx([100] * 4) and knee["curve"][6:] == [0] * 4
    assert knee["peak"] == 100 and knee["busy"] == pytest.approx(0.5, abs=0.01)
    late = power.measure(ROBOT, *_robot_run(), start=6, end=8, bins=10)
    assert _rows(late)["knee"]["joules"] == 0 and late["tree"]["average"] == pytest.approx(40)
    assert (late["from"], late["to"], late["whole"]) == (6, 8, [0, 10])


def test_a_battery_that_breaks_down_is_told_of():
    result = power.measure(ROBOT, *_robot_run(lambda t: np.where(abs(t - 2) < 0.05, -3.0, 50.0)))
    battery = result["supplies"][0]
    assert battery["volts"] == 50 and battery["lowest"] == -3 and battery["lowest_at"] == pytest.approx(1.96, abs=0.011)
    assert min(battery["curve"]) >= 0 and "breaks down" in "\n".join(power.lines(result))


def test_a_drive_alone_is_divided_by_its_efficiency_and_the_user_can_change_it():
    graph = _graph(ROBOT["nodes"][0])
    columns = {"body.knee_power": np.full(11, 30.0), "body.power": np.full(11, 30.0)}
    assert power.measure(graph, np.arange(11.0), columns)["tree"]["average"] == pytest.approx(30 / power.EFFICIENCY)
    graph["view"] = {"power": {"battery_wh": 5, "loads": {"body.knee_power": {"efficiency": 0.5, "idle": 4, "label": "Knee motor"}, "body.power": {"counted": "yes"}, "gone": {"idle": 1}},
                               "own": [{"id": "own-1", "label": "radio", "watts": 2, "part": "body"}, {"id": "own-2", "label": "lamp", "watts": 3, "signal": "missing"}, "nonsense"]}}
    result = power.measure(graph, np.arange(11.0), columns)
    rows = _rows(result)
    assert rows["Knee motor"]["average"] == pytest.approx(64) and result["tree"]["average"] == pytest.approx(66)
    assert result["silent"] == ["lamp"] and result["battery_wh"] == 5
    graph["view"]["power"]["loads"]["body.knee_power"] = {"counted": False}
    assert power.measure(graph, np.arange(11.0), columns)["tree"]["average"] == pytest.approx(2)


def test_heat_is_not_counted_twice_and_motors_that_are_parts_are_counted_there():
    joint = _graph(_node("motor", "electrical", [("command", "", "u")], [("torque", "N*m", "motor.torque"), ("power", "W", "motor.power")]),
                   _node("winding", "thermal", [], [("copper_loss", "W", "winding.copper_loss")]),
                   _node("arm", "mechanical", [("upper_torque", "N*m", "motor.torque")], [("upper_power", "W", "arm.upper_power"), ("power", "W", "arm.power")]))
    assert [q["id"] for q in power.find(joint)[0] if q["counted"]] == ["motor.power"]
    mill = _graph(_node("machine", "mechanical", [], [("part_load", "W", "m.load"), ("part_heat", "W", "m.heat"), ("bed_heat", "W", "m.bed")]))
    assert {q["label"]: q["counted"] for q in power.find(mill)[0]} == {"spindle": True, "part heat": False, "bed heater": True}


def test_a_processor_and_what_it_switches_are_estimates():
    graph = _graph(_node("board", "firmware", [], [("part_fan", "", "b.fan"), ("fan_speed", "rpm", "b.rpm")], backend="renode", machine="stm32f407"), _node("twin", "firmware", [], [], backend="fmu"))
    loads = {q["label"]: q for q in power.find(graph)[0]}
    assert set(loads) == {"STM32F405/407", "part fan"} and all(q["kind"] == "estimate" and q["tunable"] == ["watts"] for q in loads.values())
    result = power.measure(graph, np.arange(11.0), {"b.fan": np.array([0, 0, 0, 0, 0, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5])})
    assert _rows(result)["part fan"]["peak"] == pytest.approx(0.75)


def test_volts_times_amperes_and_other_units():
    graph = _graph(_node("radio", "electrical", [("supply", "V", "v")], [("current", "mA", "i")]), _node("lamp", "electrical", [], [("power", "mW", "p")]))
    rows = _rows(power.measure(graph, np.arange(3.0), {"v": np.full(3, 3.3), "i": np.full(3, 100.0), "p": np.array([np.nan, 500, np.nan])}))
    assert rows["radio"]["average"] == pytest.approx(0.33) and rows["lamp"]["now"] == pytest.approx(0.5)


def test_the_tree_follows_the_subsystems():
    view = {"groups": [{"id": "leg", "path": "robot/leg", "members": ["body"]}]}
    assert "leg" in _rows(power.measure({**ROBOT, "view": view}, *_robot_run()))


def test_an_empty_run_and_a_project_without_loads():
    assert power.measure(ROBOT, np.zeros(0), {})["tree"] is None
    assert power.measure(_graph(), np.arange(3.0), {})["tree"]["joules"] == 0


def test_a_run_that_goes_on_is_read_on():
    class Session(SimpleNamespace):
        def snapshot(self, cursor):
            return self.rows[cursor:], len(self.rows)
    session, columns = Session(names=["a", "b"], rows=[[0.0, 1.0, None], [1.0, 2.0, 5.0]]), power.Columns()
    columns.read(session, ["b", "none"])
    session.rows.append([2.0, 3.0, 6.0])
    time, found = columns.read(session, ["b", "none"])
    assert time.tolist() == [0, 1, 2] and found["b"][1:].tolist() == [5, 6] and set(found) == {"b"}
    assert columns.read(session, ["a"])[1]["a"].tolist() == [1, 2, 3]


def test_every_drive_of_a_mechanism_has_its_power():
    mj = pytest.importorskip("mujoco")
    from embeddyn.mechatronics import mechanism
    from embeddyn.mechatronics.gui import machines
    doc = next(d for d in machines.starts()["mechanism"] if d["name"] == "Humanoid body")
    doc = doc.get("doc", doc)
    plan = mechanism.written_out(doc)
    names = [o["name"] for o in mechanism.outputs(plan)]
    assert "power" in names and sum(n.endswith("_power") for n in names) >= 10 and mj
    for link in doc["links"]:
        link.pop("meter", None)
    plan = mechanism.written_out(doc)
    assert not [n for n in (o["name"] for o in mechanism.outputs(plan)) if n.endswith("_power")]           # parts of before stay as they are


def test_the_page_has_the_workspace():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'data-ws="power"' in html and 'id="ws-power"' in html and 'src="/power.js"' in html
    assert "'power'" in (STATIC / "studio.js").read_text(encoding="utf-8") and "'power'" in (STATIC / "workspaces.js").read_text(encoding="utf-8")
