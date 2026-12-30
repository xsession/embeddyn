"""Parameters, formulas and repeated rows of the part builders (gui/partmath.py), and the physics that came with them."""
from __future__ import annotations

import math

import pytest

from embeddyn.mechatronics.adapters.ngspice_shared import find_library
from embeddyn.mechatronics.gui import builder, partkinds, partmath
from embeddyn.mechatronics.gui.builder import BuilderError


def ngspice():
    try:
        return find_library()
    except Exception:                                      # noqa: BLE001 - it says so when it is not there
        return None


def doc(kind, **more):
    return {"id": "x", "name": "x", "kind": kind, **more}


def run(d, inputs=None, duration=1.0):
    return partkinds.test(d, inputs or {}, duration)["outputs"]


def test_parameters_may_depend_on_each_other_in_any_order():
    d = {"values": [{"name": "inertia", "value": "mass*radius^2/2"}, {"name": "radius", "value": 0.2}, {"name": "mass", "value": 5}]}
    assert partmath.values(d)["inertia"] == pytest.approx(0.1)
    assert partmath.values(d, {"mass": 10})["inertia"] == pytest.approx(0.2)


@pytest.mark.parametrize("rows, said", [
    ([{"name": "a", "value": "b"}, {"name": "b", "value": "a"}], "depend on each other"), ([{"name": "a", "value": "zz+1"}], "no parameter zz"),
    ([{"name": "a", "value": "1/0"}], "has no value"), ([{"name": "i", "value": 1}], "cannot be called i"), ([{"name": "a", "value": "__import__('os')"}], "a"),
    ([{"name": "a", "value": "9.0**9**9**9"}], "no value"), ([{"name": "a", "value": "(-8)**0.5"}], "no value")])
def test_what_is_wrong_with_a_parameter_is_said(rows, said):
    with pytest.raises(BuilderError, match=said):
        partmath.values({"values": rows})


def test_one_row_stands_for_many_bodies():
    d = doc("thermal", ambient=20, bodies=[{"name": "plate", "capacity": 100, "output": True}, {"name": "fin", "count": 4, "capacity": "10*i", "heat": True, "shared": True}],
            paths=[{"a": "plate", "b": "fin", "resistance": 1}, {"a": "fin", "b": "surroundings", "resistance": 8}, {"a": "fin", "b": "fin", "resistance": 3, "ring": True}])
    spec = partkinds.to_spec(d)
    assert [p["name"] for p in spec["inputs"]] == ["fin_heat"]
    assert [p["value"] for p in spec["parameters"] if p["name"].startswith("C_fin")] == [10, 20, 30, 40]
    assert len([p for p in spec["parameters"] if p["name"].startswith("R")]) == 4 + 4 + 4
    end = {k: v[-1] for k, v in run(d, {"fin_heat": 40}, 5000).items()}
    assert all(end[f"fin_{k}_temp"] == pytest.approx(20 + 40 / 4 * 8, abs=0.5) for k in range(1, 5))


def test_rows_of_different_number_cannot_be_joined():
    with pytest.raises(BuilderError, match="as many"):
        partkinds.to_spec(doc("thermal", bodies=[{"name": "a", "count": 2, "capacity": 1}, {"name": "b", "count": 3, "capacity": 1}], paths=[{"a": "a", "b": "b", "resistance": 1}]))


def test_radiation_convection_flow_and_a_pump():
    hot = doc("thermal", ambient=20, bodies=[{"name": "anode", "capacity": 50, "power": 500, "alarm": 300}], paths=[{"a": "anode", "b": "surroundings", "kind": "radiation", "area": 0.05, "emissivity": 0.8}])
    end = run(hot, {}, 3000)
    want = (500 / (5.670374e-8 * 0.04) + 293.15 ** 4) ** 0.25 - 273.15
    assert end["anode_temp"][-1] == pytest.approx(want, rel=0.01) and end["anode_hot"][-1] == 1
    oil = doc("thermal", ambient=20, bodies=[{"name": "tube", "capacity": 200, "power": 1000}, {"name": "cooler", "capacity": 500}],
              paths=[{"a": "cooler", "b": "tube", "kind": "flow", "rate": 0.05, "specific": 2000, "pin": "pump"}, {"a": "tube", "b": "cooler", "kind": "flow", "rate": 0.05, "specific": 2000, "pin": "pump"},
                     {"a": "cooler", "b": "surroundings", "kind": "convection", "area": 2, "film": 25}])
    on, off = run(oil, {"pump": 1}, 600), run(oil, {"pump": 0}, 600)
    assert on["tube_temp"][-1] - on["cooler_temp"][-1] == pytest.approx(10, abs=0.5)      # P / (rate * specific)
    assert on["cooler_temp"][-1] == pytest.approx(40, abs=1) and off["tube_temp"][-1] > 2000


def test_a_stop_holds_and_play_is_felt():
    d = doc("mechanical", motion="linear", bodies=[{"name": "table", "inertia": 100, "friction": 50, "push": True, "low": 0, "high": 0.5}], couplings=[])
    place = run(d, {"table_force": 200}, 5)["table_position"]
    assert 0.5 < place[-1] < 0.501 and max(place) < 0.53
    g = doc("mechanical", bodies=[{"name": "motor", "inertia": 1e-3, "friction": 1e-3, "push": True}, {"name": "arm", "inertia": 1e-2, "friction": 1e-2, "weight": 1}],
            couplings=[{"a": "motor", "b": "arm", "stiffness": 50, "damping": 0.05, "play": 0.1}])
    out = run(g, {"motor_torque": 0.5}, 10)
    assert out["arm_angle"][-1] == pytest.approx(math.asin(0.5), abs=0.02)
    assert out["motor_angle"][-1] - out["arm_angle"][-1] == pytest.approx(0.05 + 0.5 / 50, abs=0.004)


def test_a_chain_of_masses():
    d = doc("mechanical", values=[{"name": "m", "value": 2}], bodies=[{"name": "link", "count": 5, "inertia": "m/n", "friction": 0.1, "speed": False}], couplings=[{"a": "link", "b": "link", "stiffness": 100, "damping": 1}])
    spec = partkinds.to_spec(d)
    assert sum(p["value"] for p in spec["parameters"] if p["name"].startswith("m_")) == pytest.approx(2) and sum(p["name"].startswith("k") for p in spec["parameters"]) == 4


def test_signals_from_formulas_inputs_and_moves():
    d = doc("environment", values=[{"name": "swing", "value": 10}], inputs=[{"name": "speed", "unit": "Hz"}],
            signals=[{"name": "leg", "count": 4, "shape": "formula", "formula": "swing * speed * i / n", "unit": "deg"}, {"name": "table", "shape": "move", "start": 1, "end": 0, "at": 1, "fastest": 0.5, "acceleration": 1}])
    out = partkinds.test(d, {"speed": 2}, 5)
    assert [out["outputs"][f"leg_{k}"][-1] for k in (1, 2, 3, 4)] == [5, 10, 15, 20]
    table = out["outputs"]["table"]
    assert table[0] == 1 and table[-1] == pytest.approx(0) and max(abs(b - a) / (out["time"][1] - out["time"][0]) for a, b in zip(table, table[1:])) <= 0.501
    assert "swing" in [p["name"] for p in partkinds.to_spec(d)["parameters"]]
    with pytest.raises(BuilderError, match="repeats"):
        partkinds.to_spec(doc("environment", signals=[{"name": "a", "shape": "move", "end": 10, "repeat": 2}]))


@pytest.mark.skipif(not ngspice(), reason="libngspice not found (set NGSPICE_LIBRARY)")
def test_a_circuit_with_formulas_a_battery_a_transformer_and_a_converter():
    parts = [{"id": "B1", "type": "battery", "value": "{cells*3.7} 0.1"}, {"id": "L1", "type": "power_load", "value": "{p}"}, {"id": "G", "type": "ground"}, {"id": "O", "type": "out_v", "name": "bus"},
             {"id": "V1", "type": "supply", "value": "10"}, {"id": "T1", "type": "transformer", "value": "0.5"}, {"id": "R1", "type": "resistor", "value": "10"}, {"id": "P", "type": "out_v", "name": "half"}]
    links = [["B1|+", "L1|+"], ["B1|-", "G|gnd"], ["L1|-", "G|gnd"], ["O|pin", "B1|+"], ["V1|+", "T1|p1"], ["V1|-", "G|gnd"], ["T1|p2", "G|gnd"], ["T1|s1", "R1|1"], ["T1|s2", "G|gnd"], ["R1|2", "G|gnd"], ["P|pin", "R1|1"]]
    d = doc("electrical", mode="drawing", values=[{"name": "cells", "value": 10}, {"name": "p", "value": 100}], drawing={"parts": parts, "links": links})
    out = run(d, {}, 0.01)
    assert out["bus"][-1] == pytest.approx((37 + math.sqrt(37 ** 2 - 4 * 0.1 * 100)) / 2, abs=0.05) and out["half"][-1] == pytest.approx(5, abs=0.01)


def test_a_part_without_any_of_it_is_what_it_was():
    d = doc("thermal", ambient=25, bodies=[{"name": "body", "capacity": 20, "heat": True, "output": True}], paths=[{"a": "body", "b": "surroundings", "resistance": 5}])
    spec = partkinds.to_spec(d)
    assert [p["name"] for p in spec["parameters"]] == ["ambient", "R1", "C_body"] and [p["name"] for p in spec["inputs"]] == ["body_heat"]
    assert builder.simulate(spec, {"body_heat": 5}, 1000)["outputs"]["body_temp"][-1] == pytest.approx(50, abs=0.1)
