"""The patient table: its mechanics, every guard with and without itself, accuracy and sway, and the firmware in emulated chips."""
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics.imaging.table import HIGHEST, LOWEST, PatientTable, TablePlant, height_of, nut_of

PROJECT = Path(__file__).parents[2] / "examples/mechatronics/projects/patient-table"
spec = importlib.util.spec_from_file_location("patient_table_bench", PROJECT / "bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def bench_part(name):
    spec = importlib.util.spec_from_file_location(name, PROJECT / f"parts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


compiler = pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")


# -- the machine alone ---------------------------------------------------------------------------------------------------------------
def test_the_lift_needs_the_most_force_when_it_is_low():
    assert all(height_of(nut_of(h)) == pytest.approx(h) for h in (LOWEST, 600, HIGHEST))
    low, high = (TablePlant(h, load=135)._force(nut_of(h)) for h in (LOWEST, HIGHEST))
    assert low == pytest.approx(285 * 9.81 / 0.21256, rel=1e-3) and low > 4 * high           # weight / tan 12 degrees


def _closed(plant, seconds):
    for _ in range(round(seconds * 1000)):
        plant.step(1e-3, 0, 0, False, False, False, False)
    return plant


def test_each_lift_brake_holds_alone_and_none_does_not():
    for broken, falls in (({}, False), ({"motor_brake": 0.0}, False), ({"screw_brake": 0.0}, False), ({"motor_brake": 0.0, "screw_brake": 0.0}, True)):
        plant = TablePlant(600, load=229)
        vars(plant).update(broken)
        start = plant.height
        assert (start - _closed(plant, 0.5).height > 20) == falls, broken


def test_the_tabletop_sways_at_5_hz_with_little_damping():
    plant, seen = TablePlant(600, 500), []
    plant.sway = 10.0
    for _ in range(4000):
        plant.step(1e-3, 0, 0, False, False, False, False)
        seen.append(plant.sway)
    peaks = [k for k in range(1, 3999) if seen[k - 1] < seen[k] >= seen[k + 1]]
    assert (len(peaks) - 1) / (peaks[-1] - peaks[0]) * 1000 == pytest.approx(5.0, abs=0.05)
    assert seen[peaks[0]] / seen[peaks[10]] == pytest.approx(4.81, rel=0.03)                 # exp(10 * 2 pi * 0.025)


def test_the_end_sags_with_load_and_reach():
    assert TablePlant(travel=2000, load=135).sag() == pytest.approx(3.0, abs=0.01)
    assert TablePlant(travel=1000, load=135).sag() == pytest.approx(3.0 / 8, abs=0.01)


# -- both controllers, compiled for this computer -------------------------------------------------------------------------------------
@compiler
@pytest.mark.parametrize("key", bench.GUARDS, ids=" ".join)
def test_a_guard_catches_its_fault_and_nothing_else_would(key):
    harmless, harm = bench.GUARDS[key][7:9]
    alone, seen = bench.try_guard(key, "alone")
    assert key[1] in (alone.faults() if key[0] == "table" else alone.trips()) and seen <= harmless
    assert bench.try_guard(key, "none")[1] >= harm                     # without it, the harm is real: the trial can fail
    assert bench.try_guard(key, "all")[1] <= harmless


def test_every_guard_has_its_trial():
    assert set(bench.GUARDS) == {("table", n) for n in bench.TABLE} | {("safety", n) for n in bench.SAFETY}


@compiler
def test_places_are_reached_within_the_tolerance():
    worst = bench.accuracy()
    assert worst["height"] <= 0.5 and worst["travel"] <= 0.25


@compiler
def test_smooth_ramps_leave_the_tabletop_quiet():
    plain, hertz, late = bench.sway(False)
    smooth, _, soon = bench.sway(True)
    assert hertz == pytest.approx(5.0, abs=0.05) and plain > 0.7
    assert smooth < 0.12 and soon < late


@compiler
def test_a_lost_brake_is_seen_on_the_load_side_only():
    """The brake turns with the motor, not with the load: the motor's encoder says that nothing moves."""
    table = bench.Bench(600, 0, 135)
    motor = table.sensors["lift_encoder"]

    def lost(b):
        b.plant.coupling = b.plant.screw_brake = 0.0
    while not table.faults() and table.time < 1:
        table.run(0.001, lost)
    assert table.faults() == {"brake"} and table.sensors["lift_encoder"] == motor
    assert 0.5 < 600 - table.plant.height < 1.5


@compiler
@pytest.mark.parametrize("load", [0, 135, 229])
def test_the_motor_holds_the_table_when_both_brakes_are_gone(load):
    table = bench.Bench(480, 0, load)
    start = table.plant.height
    table.run(3, lambda b: vars(b.plant).update(motor_brake=0.0, screw_brake=0.0))
    assert start - table.plant.height < 1 and table.faults() == {"brake"} and not table.trips()


@compiler
def test_after_a_stop_it_waits_for_reset_and_a_new_order():
    table = bench.Bench()
    table.go(travel=900)
    table.run(2, lambda b: None)
    table.safety_in.chain = 0
    table.run(0.5)
    table.safety_in.chain = 1
    place = table.run(0.5).plant.travel
    assert table.state == "fault" and table.trips() == {"stop"}
    table.table_in.reset = table.safety_in.reset = 1
    table.run(0.1)
    table.table_in.reset = table.safety_in.reset = 0
    table.run(1)
    assert table.state == "hold" and not table.trips() and table.plant.travel == pytest.approx(place, abs=0.05)
    table.go(travel=300)
    assert table.run(15, until_still=True).plant.travel == pytest.approx(300, abs=0.25)


@compiler
def test_a_stop_during_a_move_does_not_blame_the_brakes():
    """The stop line alone: the safety node still lets the drives run."""
    table = bench.Bench()
    table.go(travel=900)
    table.run(2)
    assert table.state == "move"
    table.table_in.stop = 1
    table.run(0.02)
    table.table_in.stop = 0
    place = table.run(0.3).plant.travel
    assert table.state == "fault" and table.faults() == {"safety"}
    assert table.run(1).plant.travel == pytest.approx(place, abs=0.05) and table.faults() == {"safety"}


@compiler
def test_an_order_during_a_move_is_refused_and_changes_nothing():
    table = bench.Bench()
    table.go(travel=600)
    table.run(2)
    table.go(travel=100)
    table.run(0.1)
    assert table.table.refused == 1024 and table.state == "move"
    table.run(10)
    assert table.state == "hold" and table.plant.travel == pytest.approx(600, abs=0.25)


def test_the_scan_plan_waits_for_rest_and_ends_with_a_fault():
    plan = bench_part("scan_plan").ScanPlan("800 0 100; 800 700 200; 800 900 200", wait=0.5, begin=0.0)
    orders = lambda start, state, fault: [plan.step(start + k / 10, 0, {"state": state, "fault": fault})["order"] for k in range(8)][-1]      # noqa: E731
    assert orders(0, 1, 0) == 2                                        # nobody moved: the next one after 0.5 s
    assert orders(1, 4, 0) == 2                                        # it moves
    assert orders(2, 8, 128) == 2 and orders(3, 1, 0) == 2             # a fault, and after the reset


# -- the project ----------------------------------------------------------------------------------------------------------------------
def _raw():
    return yaml.safe_load((PROJECT / "patient-table.yaml").read_text(encoding="utf-8"))


def test_the_project_joins_every_pin_and_shows_the_true_table():
    from embeddyn.mechatronics.gui import bodymodel
    raw = _raw()
    table = raw["instances"]["table"]["options"]
    assert set(table["inputs"]) == set(PatientTable.inputs) and set(table["outputs"]) == set(PatientTable.outputs)
    body = next(node for node in raw["metadata"]["gui"]["nodes"] if node["part"] == "scene_model")
    assert not bodymodel.check(body["settings"]["model"])
    assert body["channels"] == {"lift": "table.lifted", "out": "table.out", "lean_a": "table.lean"}


def test_the_chips_have_the_logic_of_the_bench(tmp_path):
    """The .elf files are not older than table.c and safety.c: built again, they are the same code."""
    if not shutil.which("arm-none-eabi-gcc"):
        pytest.skip("needs arm-none-eabi-gcc")
    shutil.copytree(PROJECT / "firmware", tmp_path / "firmware", ignore=shutil.ignore_patterns("build", "*.elf"))
    subprocess.run(["sh", tmp_path / "firmware/build.sh"], check=True, capture_output=True)

    def code(elf):
        out = tmp_path / "code.bin"
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", elf, out], check=True)
        return out.read_bytes()
    for name in ("table-l476.elf", "safety-l476.elf"):
        assert code(PROJECT / "firmware" / name) == code(tmp_path / "firmware" / name), name


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode")
def test_two_emulated_chips_catch_a_broken_coupling(tmp_path):
    """The lift is under way when its coupling breaks: about a minute."""
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    raw = _raw()
    raw["duration_seconds"] = 2.4
    raw["faults"] = [{"signal": "broken.coupling", "type": "stuck", "value": 0.0, "start": 2.0}]
    raw = json.loads(json.dumps(raw).replace('"renode/', f'"{PROJECT}/renode/').replace('"firmware/', f'"{PROJECT}/firmware/').replace('"parts/', f'"{PROJECT}/parts/'))
    (tmp_path / "short.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    project = MechatronicProject.load(tmp_path / "short.yaml")
    rows = CoSimulationOrchestrator(project, build_adapters(project)).run()
    last, top = rows[-1], max(row["table.height"] for row in rows)
    assert top > 745 and int(last["safety_mcu.trip"]) & (bench.SAFETY["speed"] | bench.SAFETY["disagree"])
    assert last["safety_mcu.enable"] == 0 and last["table.height_speed"] == 0 and top - last["table.height"] < 10
