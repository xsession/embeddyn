"""The specialised part editors (gui/partkinds.py): what each kind describes, tested alone, saved and placed."""
import json
import math
import os
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import builder, partkinds
from embeddyn.mechatronics.gui.parts import instantiate_part, part_library


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "parts"


def ngspice():
    try:
        from embeddyn.mechatronics.adapters.ngspice_shared import find_library
        return bool(find_library())
    except Exception:
        return False


THERMAL = {"kind": "thermal", "id": "sink", "name": "Chip on a heat sink", "ambient": 25,
           "bodies": [{"name": "chip", "capacity": 2, "heat": True}, {"name": "sink", "capacity": 50}],
           "paths": [{"a": "chip", "b": "sink", "resistance": 1.5}, {"a": "sink", "b": "surroundings", "resistance": 4}]}
SPRING = {"kind": "mechanical", "id": "mass", "name": "Mass on a spring", "motion": "linear",
          "bodies": [{"name": "mass", "inertia": 1, "friction": 0, "push": True, "start": 0}],
          "couplings": [{"a": "mass", "b": "ground", "stiffness": 100, "damping": 4}]}
RC = {"kind": "electrical", "id": "lowpass", "name": "RC low-pass", "mode": "drawing", "drawing": {
    "parts": [{"id": "P1", "type": "in_v", "name": "vin"}, {"id": "R1", "type": "resistor", "value": "1k"}, {"id": "C1", "type": "capacitor", "value": "1u"},
              {"id": "G1", "type": "ground"}, {"id": "P2", "type": "out_v", "name": "vout", "value": "last"}],
    "links": [["P1|pin", "R1|1"], ["R1|2", "C1|1"], ["C1|2", "G1|gnd"], ["R1|2", "P2|pin"]]}}


def test_a_heated_chip_settles_at_the_sum_of_its_heat_paths():
    result = partkinds.test(THERMAL, {"chip_heat": 10}, 3000)
    assert result["outputs"]["chip_temp"][-1] == pytest.approx(25 + 10 * 5.5, abs=0.2)
    assert result["outputs"]["sink_temp"][-1] == pytest.approx(25 + 10 * 4, abs=0.2)


def test_a_spring_gives_way_by_force_over_stiffness_and_swings_at_its_frequency():
    result = partkinds.test(SPRING, {"mass_force": 5}, 10)
    assert result["outputs"]["mass_position"][-1] == pytest.approx(0.05, rel=1e-3)
    free = {**SPRING, "couplings": [{**SPRING["couplings"][0], "damping": 0}], "bodies": [{**SPRING["bodies"][0], "start": 1}]}
    period = 2 * math.pi / 10
    x = partkinds.test(free, {}, period)["outputs"]["mass_position"]
    assert x[0] == 1 and x[-1] == pytest.approx(1, abs=0.01) and min(x) == pytest.approx(-1, abs=0.01)


def test_a_gear_turns_torque_and_speed():
    """Rigid enough coupling, 10:1: the motor turns ten times as fast as the load, and energy is not made."""
    doc = {"kind": "mechanical", "id": "gear", "name": "Gear", "motion": "rotary", "bodies": [
        {"name": "motor", "inertia": 1e-4, "push": True}, {"name": "load", "inertia": 1e-2, "friction": 0.1}],
        "couplings": [{"a": "motor", "b": "load", "stiffness": 200, "damping": 1, "ratio": 10}]}
    out = partkinds.test(doc, {"motor_torque": 0.01}, 3)["outputs"]
    assert out["motor_speed"][-1] == pytest.approx(10 * out["load_speed"][-1], rel=1e-3)
    assert out["load_speed"][-1] == pytest.approx(0.01 * 10 / 0.1, rel=0.01)       # torque x ratio over the friction


def test_signals_over_the_time():
    doc = {"kind": "environment", "id": "day", "name": "Day", "signals": [
        {"name": "air", "unit": "degC", "shape": "points", "points": [[0, 10], [2, 20], [4, 0]]},
        {"name": "again", "shape": "points", "points": [[0, 0], [1, 1]], "repeat": 2},
        {"name": "edge", "shape": "step", "before": 1, "after": 3, "at": 2}, {"name": "wave", "shape": "sine", "mean": 1, "amplitude": 2, "period": 4, "phase": 0},
        {"name": "up", "shape": "ramp", "start": 0, "end": 10, "from": 1, "to": 3}]}
    result = partkinds.test(doc, {}, 4)
    at = lambda name, t: result["outputs"][name][min(range(len(result["time"])), key=lambda i: abs(result["time"][i] - t))]
    assert at("air", 1) == pytest.approx(15, abs=0.1) and at("air", 3) == pytest.approx(10, abs=0.2)
    assert at("again", 2.5) == pytest.approx(0.5, abs=0.02) and at("again", 1.5) == pytest.approx(1)
    assert (at("edge", 1.9), at("edge", 2.1)) == (1, 3)
    assert at("wave", 1) == pytest.approx(3, abs=0.01) and at("up", 2) == pytest.approx(5, abs=0.1)


def test_a_drawing_becomes_a_netlist_with_named_pins():
    text, pins, warnings = partkinds.netlist(RC)
    assert "V_vin net_vin 0 0 external" in text and "R1 net_vin net_vout 1k" in text and "C1 net_vout 0 1u" in text
    assert [(p["name"], p["direction"]) for p in pins] == [("vin", "in"), ("vout", "out")] and not warnings


@pytest.mark.parametrize("change, said", [
    (lambda d: d["drawing"]["parts"].pop(3), "needs a Ground"), (lambda d: d["drawing"]["parts"].pop(4), "nothing comes out"),
    (lambda d: d["drawing"]["parts"][1].update(value="lots"), "no value"), (lambda d: d["drawing"]["parts"][1].update(value="1k\n.shell ls"), "not a value"),
    (lambda d: d.update(mode="script", script="V1 a 0 1\n.control\nshell ls\n.endc", pins=[]), "not allowed")])
def test_what_is_wrong_with_a_circuit_is_said(change, said):
    doc = json.loads(json.dumps(RC))
    change(doc)
    assert said in partkinds.check(doc)["errors"][0]


def test_an_open_pin_is_a_warning():
    doc = json.loads(json.dumps(RC))
    doc["drawing"]["links"].pop(2)
    assert partkinds.check(doc)["warnings"] == ["C1: pin 2 is not connected"]


def test_a_script_names_its_pins():
    doc = {"kind": "electrical", "id": "div", "name": "Divider", "mode": "script", "script": "V1 in 0 5\nR1 in out 1k\nR2 out 0 1k\n",
           "pins": [{"name": "supply", "direction": "in", "target": "V1"}, {"name": "half", "direction": "out", "target": "V(out)"}]}
    text, pins, warnings = partkinds.netlist(doc)
    assert "V1 in 0 0 external" in text and text.startswith("*") and not warnings
    assert partkinds.scan(doc["script"]) == {"sources": [{"name": "V1", "external": False}], "nodes": ["0", "in", "out"]}


@pytest.mark.skipif(not ngspice(), reason="ngspice's library is not there")
def test_circuits_run():
    result = partkinds.test(RC, {"vin": 5}, 0.01)
    out, time = result["outputs"]["vout"], result["time"]
    assert out[0] == pytest.approx(0, abs=1e-6) and out[-1] == pytest.approx(5, rel=0.01)      # switched on after a tenth of the time
    after = min(range(len(time)), key=lambda i: abs(time[i] - 0.002))
    assert out[after] == pytest.approx(5 * (1 - math.exp(-(time[after] - 0.001) / 1e-3)), rel=0.02)      # one time constant later
    follower = {"kind": "electrical", "id": "amp", "name": "Amplifier", "mode": "drawing", "drawing": {
        "parts": [{"id": "P1", "type": "in_v", "name": "vin"}, {"id": "U1", "type": "opamp", "value": "0 5"}, {"id": "R1", "type": "resistor", "value": "1k"},
                  {"id": "R2", "type": "resistor", "value": "1k"}, {"id": "G1", "type": "ground"}, {"id": "P2", "type": "out_v", "name": "vout"}],
        "links": [["P1|pin", "U1|+"], ["U1|out", "R1|1"], ["R1|2", "U1|-"], ["R1|2", "R2|1"], ["R2|2", "G1|gnd"], ["U1|out", "P2|pin"]]}}
    assert partkinds.test(follower, {"vin": 1}, 0.01)["outputs"]["vout"][-1] == pytest.approx(2, rel=0.01)
    assert partkinds.test(follower, {"vin": 4}, 0.01)["outputs"]["vout"][-1] == pytest.approx(5 * 2000 / 2050, rel=0.01)      # at its rail, less what its 50 ohm drop


SETUP = [{"kind": "source", "id": "throttle", "name": "Throttle", "base": "slider", "settings": {"maximum": 100, "unit": "%"}},
         {"kind": "instrument", "id": "wide", "name": "Wide scope", "base": "oscilloscope", "settings": {"timebase": 5}},
         {"kind": "scene", "id": "long_arm", "name": "Long arm", "base": "scene_servo", "settings": {"length": 0.3}}]


@pytest.mark.parametrize("doc", [THERMAL, SPRING, RC, *SETUP], ids=lambda d: d["kind"])
def test_a_saved_part_is_in_the_library_and_can_be_placed(doc, folder, tmp_path):
    done = partkinds.save(doc)
    part = next(p for p in part_library() if p["id"] == done["part"])
    assert part["name"] == doc["name"]
    placed = instantiate_part(done["part"], "x1", tmp_path)
    node = placed["node"]
    assert node["ports"]
    if doc in SETUP:                                      # the instrument itself, so that the Lab draws it
        assert node["part"] == doc["base"] and node["settings"].items() >= doc["settings"].items()
    if doc is RC:
        assert {p["signal"] for p in node["ports"]} == {"x1.vin", "x1.vout"}
    assert builder.saved() == []                          # the equation builder does not take it for one of its own
    assert partkinds.delete(doc["id"]) and list(folder.iterdir()) == []


def test_a_named_bus_is_a_part():
    done = partkinds.save({"kind": "bus", "id": "drive_can", "name": "Drive CAN", "topic": "can.drive"})
    assert next(p for p in part_library() if p["id"] == done["part"])["topic"] == "can.drive"


@pytest.mark.skipif(not ngspice(), reason="ngspice's library is not there")
def test_two_circuits_and_a_thermal_part_run_in_one_project(tmp_path):
    """Placed as the Lab places them. ngspice holds one circuit a process: the second gets its own by itself."""
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    from embeddyn.mechatronics.gui.document import project_from_graph
    half = {"kind": "electrical", "id": "half", "name": "Divider", "mode": "script", "script": "V1 in 0 0\nR1 in out 1k\nR2 out 0 1k\n",
            "pins": [{"name": "vin", "direction": "in", "target": "V1"}, {"name": "vout", "direction": "out", "target": "V(out)", "mode": "last"}]}
    signals, nodes = {}, []
    for doc, name in ((half, "one"), (half, "two"), (THERMAL, "chip")):
        placed = instantiate_part(partkinds.save(doc)["part"], name, tmp_path, signals)
        signals.update(placed["signals"])
        nodes.append(placed["node"])
    signals["one.vin"]["initial"] = 8.0
    nodes[2]["spec"]["options"]["inputs"] = {"chip_heat": "two.vout"}
    wire = {"id": "w1", "kind": "coupling", "source": {"node": "one", "port": "one.vout"}, "target": {"node": "two", "port": "two.vin"}, "signal": "one.vout", "target_signal": "two.vin"}
    graph = {"name": "two", "duration_seconds": 0.02, "step_seconds": 0.001, "root": str(tmp_path), "path": None, "nodes": nodes, "wires": [wire], "signals": signals, "extra": {}}
    project = project_from_graph(graph)
    adapters = build_adapters(project)
    assert sorted(type(a).__name__ for a in adapters.values()) == ["NgspiceSharedAdapter", "ProcessAdapterProxy", "PythonModelAdapter"]
    last = CoSimulationOrchestrator(project, adapters).run()[-1]
    assert last["one.vout"] == pytest.approx(4, rel=0.01)
    assert last["two.vout"] == pytest.approx(2, rel=0.01)
    assert last["chip.chip_temp"] > 25.01                 # 2 W for 20 ms into 2 J/K


MOTOR = {"kind": "version", "id": "slow_motor", "name": "Slow motor", "base": "motor_dc", "values": {"resistance": "8", "voltage": 12}}


def test_a_version_of_a_ready_part_differs_in_what_was_written_only():
    doc = partkinds.normal(MOTOR)
    assert doc["values"] == {"resistance": 8}                      # 12 V is what the motor has
    ready = partkinds.test({**MOTOR, "values": {}}, {"duty": 1, "supply": 12, "load": 0.02}, 0.5)["outputs"]["speed"][-1]
    slow = partkinds.test(MOTOR, {"duty": 1, "supply": 12, "load": 0.02}, 0.5)["outputs"]["speed"][-1]
    assert 0 < slow < ready
    assert "takes" not in "".join(partkinds.check(MOTOR)["errors"]) and partkinds.check(MOTOR)["runs"]
    assert "needs a number" in partkinds.check({**MOTOR, "values": {"resistance": "much"}})["errors"][0]


def test_a_slider_starts_between_its_ends():
    slider = {"kind": "source", "id": "pot", "name": "Pot", "base": "slider", "settings": {"minimum": 0, "maximum": 10, "value": 20}}
    assert "outside 0 … 10" in partkinds.check(slider)["errors"][0]
    assert partkinds.check({**slider, "settings": {**slider["settings"], "value": 10}})["errors"] == []


def test_a_version_keeps_a_list_of_texts_as_texts():
    base = next(p for p in part_library(made=False) if p["id"] == "gen2_tags")
    own = base["parameters"]["epcs"]
    doc = partkinds.normal({"kind": "version", "id": "tags", "name": "Tags", "base": "gen2_tags", "values": {"epcs": f"{own[0]}, {own[0][:-1]}7"}})
    assert doc["values"]["epcs"] == [own[0], own[0][:-1] + "7"]
    assert partkinds.check(doc)["errors"] == []


def test_a_version_is_placed_as_its_part_and_keeps_what_it_is(tmp_path):
    from embeddyn.mechatronics.gui.document import graph_from_raw, raw_from_graph
    made = [partkinds.save(d)["part"] for d in (MOTOR, RC, SETUP[1])]
    board = partkinds.save({"kind": "version", "id": "my_pico", "name": "My Pico", "base": "devboard_raspberry_pi_pico", "firmware": "/tmp/mine.elf"})["part"]
    signals, nodes = {}, []
    for number, part in enumerate([*made, board, "devboard_nucleo_l476rg"]):
        placed = instantiate_part(part, f"n{number}", tmp_path, signals)
        signals.update(placed["signals"])
        nodes.append(placed["node"])
    assert nodes[0]["spec"]["options"]["parameters"]["resistance"] == 8
    assert nodes[3]["spec"]["options"]["firmware"].endswith("mine.elf")
    graph = {"name": "g", "duration_seconds": 1, "step_seconds": 0.001, "root": str(tmp_path), "nodes": nodes, "wires": [], "signals": signals}
    again = {n["id"]: n for n in graph_from_raw(raw_from_graph(graph), tmp_path)["nodes"]}      # saved and opened
    assert [again[f"n{k}"]["part"] for k in (0, 1, 3, 4)] == [made[0], made[1], board, "devboard_nucleo_l476rg"]
    assert again["n2"]["part"] == "oscilloscope" and again["n2"]["made"] == "wide"


def test_every_ready_part_with_values_can_be_varied():
    ready = [p for p in part_library(made=False) if partkinds.can_vary(p)]
    assert len(ready) > 90
    for part in ready:
        assert partkinds.check({"kind": "version", "id": "v", "name": "V", "base": part["id"], "values": {}})["errors"] == [], part["id"]


def test_a_ready_board_can_be_taken_over():
    from embeddyn.mechatronics.boardkit import chips, importers
    if chips.platforms_root() is None:
        pytest.skip("Renode is not there")
    raw = importers.from_devboard("devboard_ek_lm3s2965").raw
    assert raw["name"].startswith("My ") and sum(p["kind"] == "button" for p in raw["parts"]) >= 5      # Renode's file has one


@pytest.mark.parametrize("part", ["encoder", "encoder_hall_bldc_4pp", "encoder_resolver_1x", "motor_erm_coin_10mm_3v", "motor_lra_coin_175hz", "motor_bldc_fan_12v", "rc_servo"])
def test_a_ready_part_runs_alone_as_it_is(part):
    """An encoder's sample that falls due a rounding error after the step; motors that ask for a finer step than the test's."""
    result = partkinds.test({"kind": "version", "id": "v", "name": "V", "base": part, "values": {}}, {"duty": 1, "supply": 3, "speed": 50}, 0.12)
    assert result["time"][-1] == pytest.approx(0.12) and all(math.isfinite(v) for values in result["outputs"].values() for v in values)


def test_a_test_run_that_would_take_minutes_is_refused():
    with pytest.raises(builder.BuilderError, match="at most"):
        partkinds.test({"kind": "version", "id": "v", "name": "V", "base": "motor_bldc", "values": {}}, {}, 60)


def test_the_emulation_templates_name_platforms_renode_has():
    import re
    from embeddyn.mechatronics.boardkit import chips
    if chips.platforms_root() is None:
        pytest.skip("Renode is not there")
    page = (Path(partkinds.__file__).parent / "static" / "emulationbuilder.js").read_text(encoding="utf-8")
    named = [name for name in re.findall(r"platform: '([^']+)'", page)]
    assert len(named) >= 3
    for name in named:
        assert (chips.platforms_root() / f"{name}.repl").is_file(), name
