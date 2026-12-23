"""The link between the RF workspace and SolidCraft's antenna studies: models, emission estimate, and the whole way round."""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
import pytest
import yaml

from embeddyn.mechatronics.gui import mechanical, rffield
from embeddyn.rf.design.circuit import DesignError
from embeddyn.rf.models import RectangularPatchSpec

EXAMPLES = Path(rffield.__file__).resolve().parents[2] / "rf" / "design" / "examples"


def _line(length="20mm", width="1.08mm"):
    return {"id": "line", "substrate": {"er": 3.66, "h": "0.508mm", "t": "35um", "tand": 0.0037}, "sweep": {"start": "1G", "stop": "4G", "points": 31},
            "ports": [{"node": "in"}, {"node": "out"}], "parts": [{"id": "TL1", "type": "MLIN", "nodes": ["in", "out"], "w": width, "l": length}]}


def test_a_microstrip_design_becomes_board_ground_copper_and_ports():
    model = rffield.layout_model(_line())
    boxes = {name: (low, high) for name, low, high in model["boxes"]}
    assert set(boxes) == {"board", "ground", "cu_TL1"}
    assert boxes["cu_TL1"][0][2] == pytest.approx(0.508e-3) and boxes["cu_TL1"][1][0] - boxes["cu_TL1"][0][0] == pytest.approx(20e-3)
    assert boxes["board"][1][0] == pytest.approx(boxes["cu_TL1"][1][0])                     # the port sits at the board's edge
    assert boxes["board"][1][1] > boxes["cu_TL1"][1][1] + 3e-3
    assert [p["name"] for p in model["ports"]] == ["port1", "port2"]
    assert model["ports"][0]["across"] == pytest.approx((0, 1.08e-3, 0))
    assert (model["start"], model["stop"]) == (1e9, 4e9)


def test_a_design_with_lumped_parts_says_which_have_no_field_model():
    doc = yaml.safe_load((EXAMPLES / "lna_2g4.rf.yaml").read_text(encoding="utf-8"))
    with pytest.raises(DesignError, match="no field model"):
        rffield.layout_model(doc)


def test_the_stub_filter_keeps_every_piece_of_copper():
    doc = yaml.safe_load((EXAMPLES / "stub_bandstop.rf.yaml").read_text(encoding="utf-8"))
    model = rffield.layout_model(doc)
    lines = [p for p in doc["parts"] if p["type"].startswith("ML")]
    assert len([b for b in model["boxes"] if b[0].startswith("cu_")]) == len(lines)


def test_a_patch_is_fed_from_the_ground_inside_its_copper():
    model = rffield.patch_model(RectangularPatchSpec(2.44e9, 4.4, 1.6e-3))
    port, (_, low, high) = model["ports"][0], model["boxes"][2]
    assert port["from"][2] == 0 and port["to"][2] == pytest.approx(1.6e-3)
    assert low[0] < port["from"][0] < high[0]


def _dipole(power=1.0):
    f = np.linspace(1e8, 1e9, 61)
    return {"distance_m": 3.0, "points": [{"frequency_hz": float(x), "field_v_per_m": math.sqrt(30 * 1.64 * power) / 3} for x in f]}


def test_emission_of_a_level_follows_the_power_the_source_can_deliver():
    # 107 dBuV into 50 ohm is 0 dBm: 1 mW into a half-wave dipole gives sqrt(30 x 1.64 x 1 mW)/3 m at 3 m
    out = rffield.emission(_dipole(), 1.0, {"kind": "level", "dbuv": 106.99, "limit": "fcc-b-radiated-3m", "reflection_db": 0})
    want = 20 * math.log10(math.sqrt(30 * 1.64 * 1e-3) / 3 * 1e6)
    assert out["level"][10] == pytest.approx(want, abs=0.05)
    assert out["pass"] is False and out["margin"] == pytest.approx(20 * math.log10(150) - want, abs=0.1)


def test_emission_of_a_clock_has_its_harmonics_and_falls_faster_past_the_rise_time():
    slow = rffield.emission(_dipole(), 1.0, {"kind": "clock", "clock": 25e6, "volts": 3.3, "rise": 5e-9, "limit": "fcc-b-radiated-3m"})
    fast = rffield.emission(_dipole(), 1.0, {"kind": "clock", "clock": 25e6, "volts": 3.3, "rise": 0.2e-9, "limit": "fcc-b-radiated-3m"})
    assert slow["f"][0] == 1e8 and slow["f"][-1] == 1e9 and len(slow["f"]) == 37
    odd = slow["f"].index(125e6)
    # 5th harmonic of a 3.3 V square wave: 2A/(pi n) peak, 3.3 V from a 50 ohm source, +6 dB of the floor
    volts = 2 * 3.3 / (math.pi * 5) / (math.pi * 125e6 * 5e-9) / math.sqrt(2)
    want = 20 * math.log10(math.sqrt(30 * 1.64 * volts ** 2 / 200) / 3 * 1e6) + 6
    assert slow["level"][odd] == pytest.approx(want, abs=0.1)
    assert fast["level"][-2] - slow["level"][-2] > 10
    edges = rffield.emission(_dipole(), 1.0, {"kind": "clock", "clock": 25e6, "volts": 3.3, "rise": 2e-9, "limit": "fcc-b-radiated-3m"})
    fine = rffield.emission(_dipole(), 1.0, {"kind": "clock", "clock": 5e6, "volts": 3.3, "rise": 1e-9, "limit": "fcc-b-radiated-3m"})
    assert fine["level"][-1] < fine["level"][-2] + 0.1               # the 200th harmonic is no stronger than the 199th
    assert min(edges["level"]) > 0                                  # no harmonic looks silent because it meets 1/rise time


def test_the_verdict_says_which_frequencies_it_does_not_cover():
    wide = {"distance_m": 3.0, "points": [{"frequency_hz": x, "field_v_per_m": 1e-3} for x in (1e8, 9e8, 3e10, 6e10)]}
    out = rffield.emission(wide, 1.0, {"kind": "level", "dbuv": 0, "limit": "fcc-b-radiated-3m"})
    assert out["pass"] and out["unjudged"]["at_hz"] > out["unjudged"]["to_hz"]


def test_a_power_budget_that_does_not_close_is_said():
    field = {"frequency_hz": 2.75e9, "accepted_w": 0.0143, "balance": 2.7}
    f, s = np.array([2e9, 3e9]), {"s11": np.array([0.99, 0.99])}
    assert "not reliable" in rffield._power_notes([field], 1.0, f, s, [])[0]
    assert rffield._power_notes([{**field, "balance": 1.02}], 1.0, f, s, []) == []


def test_power_that_leaves_by_the_other_port_is_not_missing():
    field, f = {"frequency_hz": 2.5e9, "accepted_w": 0.99, "balance": 0.013}, np.array([2e9, 3e9])
    line = {"s11": np.array([0.1, 0.1]), "s21": np.array([0.98j, 0.98j]), "s12": np.array([0.98j, 0.98j]), "s22": np.array([0.1, 0.1])}
    assert rffield._power_notes([field], 1.0, f, line, []) == []
    half = {**line, "s21": np.array([0.7, 0.7])}
    assert rffield._power_notes([field], 1.0, f, half, [])
    assert rffield._power_notes([field], 1.0, f, half, [{"name": "R1", "at": [{"frequency_hz": 2.5e9, "heat_w": 0.49}]}]) == []


def test_a_limit_for_ten_metres_is_moved_to_the_study_distance():
    three = rffield.emission(_dipole(), 1.0, {"kind": "level", "dbuv": 60, "limit": "fcc-a-radiated-10m", "reflection_db": 0})
    at = min(range(61), key=lambda i: abs(three["f"][i] - 5e8))
    assert three["limit"][at] == pytest.approx(20 * math.log10(210) + 20 * math.log10(10 / 3), abs=0.05)
    with pytest.raises(ValueError, match="radiated"):
        rffield.emission(_dipole(), 1.0, {"kind": "level", "dbuv": 60, "limit": "fcc-b-conducted-qp"})


def test_still_air_temperature_is_like_a_measured_board():
    # 100 x 100 mm in still air sheds about 1 W for every 5 K of rise: some 10 W/(m2 K) over both faces
    rise = rffield.still_air([0.1, 0.1, 0.0016], 2.0, 25.0) - 25.0
    assert 8 < rise < 14
    assert rffield.still_air([0.1, 0.1, 0.0016], 0.0, 25.0) == pytest.approx(25.0, abs=1e-3)


built = pytest.mark.skipif(not (mechanical.cli() and mechanical.solver()), reason="SolidCraft's command line and field solver are not built")


@pytest.fixture
def designs(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    return mechanical.Mechanical()


@built
def test_a_line_goes_to_solidcraft_and_its_answer_agrees_with_the_circuit(designs):
    doc = _line(length="12mm")
    made = rffield.build(designs, rffield.layout_model(doc), "line", "Line")
    assert made["design"] == "line.sc" and rffield.build(designs, rffield.layout_model(doc), "line", "Line") == {"exists": "line.sc"}
    found = rffield.open_design(designs, "line.sc")
    assert found["bodies"] == ["board", "ground", "cu_TL1"] and found["studies"][0]["runs"] == []
    runner = rffield.Runner(designs)
    runner.start("line.sc", made["study"])
    with pytest.raises(ValueError, match="running"):
        runner.start("line.sc", made["study"])
    until = time.time() + 300
    while runner.status()["state"] == "running" and time.time() < until:
        time.sleep(0.3)
    assert runner.status()["state"] == "done", runner.status()
    r = rffield.result(designs, "line.sc", made["study"], doc)
    assert np.max(np.abs(np.array(r["db"]["s21"]) - np.array(r["circuit"]["s21"]))) < 0.15
    assert max(r["db"]["s11"]) < -20
    assert r["touchstone"].splitlines()[1].startswith("# HZ S RI R 50")
    warm = rffield.heat(designs, {"design": "line.sc", "study": made["study"], "power": 5.0, "ambient": 25.0})
    assert warm["board"] > 25.5 and sum(b["heat_w"] for b in warm["bodies"]) > 0


@built
def test_a_noise_source_is_added_to_a_design_that_is_there(designs):
    designs_path = rffield.build(designs, rffield.patch_model(RectangularPatchSpec(2.44e9, 4.4, 1.6e-3)), "case", "Patch")["design"]
    made = rffield.add_source(designs, designs_path, {"name": "Clock", "from": [5, 0, 0], "to": [5, 0, 1.6], "start": 1e9, "stop": 2e9, "dielectric": {"board": 4.4}})
    names = [s["name"] for s in rffield.open_design(designs, designs_path)["studies"]]
    assert names == ["Patch", "Clock"] and made["study"]


@built
@pytest.mark.parametrize("name", ["lowpass_1ghz", "stub_bandstop"])
def test_the_solver_takes_the_example(name, designs):
    """The shipped layouts start: every port and soldered part finds its place on the grid."""
    file = Path(rffield.__file__).parents[2] / "rf/design/examples" / f"{name}.rf.yaml"
    study = rffield.build(designs, rffield.layout_model({**yaml.safe_load(file.read_text()), "id": name}), name, name)
    steps = []
    with designs.session(study["design"]) as s, pytest.raises(Exception) as stopped:
        rffield.run_study(s, study["study"], lambda: bool(steps), steps.append)
    assert steps, stopped.value
