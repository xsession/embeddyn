"""Actuators described by hand (boardkit/actuators.py, gui/actuatormods.py, plants.ActuatorModel): the file, its checks,
the physics from datasheet values, the part kind a board uses and the schematic part."""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from embeddyn.mechatronics.boardkit import actuators, displays, kinds, spec
from embeddyn.mechatronics.gui import actuatormods
from embeddyn.mechatronics.plants import ActuatorModel

from test_boardkit import tree  # noqa: F401  (the small Renode platform tree)

EXAMPLES = Path(__file__).resolve().parents[2] / "examples/mechatronics/actuators"


@pytest.fixture
def mine(tmp_path, monkeypatch, tree):  # noqa: F811
    folder = tmp_path / "actuators"
    monkeypatch.setenv("EMBEDDYN_ACTUATORS_DIR", str(folder))
    actuators._registered = ()
    yield folder
    actuators._registered = ()
    actuators.register()


def servo(**more):
    doc = {"id": "big_servo", "name": "Big servo", "drive": {"kind": "servo"},
           "motion": {"type": "rotary", "mode": "servo", "voltage": 6, "no_load_speed": 55, "stall_effort": 1.1, "stall_current": 2.5,
                      "inertia": 2e-4, "friction": 1e-3, "limits": [-90, 90]},
           "pins": [{"name": "GND", "to": "ground"}, {"name": "V+", "to": "power"}, {"name": "SIG", "color": "orange", "to": "drive.pin"}]}
    doc.update(more)
    return doc


def run(plant: ActuatorModel, u: dict, seconds: float, h: float = 1e-4) -> list[float]:
    x = plant.initial_state()
    for _ in range(round(seconds / h)):
        f = plant.derivatives
        k1 = f(0, x, u)
        k2 = f(0, [a + h / 2 * b for a, b in zip(x, k1)], u)
        k3 = f(0, [a + h / 2 * b for a, b in zip(x, k2)], u)
        k4 = f(0, [a + h * b for a, b in zip(x, k3)], u)
        x = [a + h / 6 * (b1 + 2 * b2 + 2 * b3 + b4) for a, b1, b2, b3, b4 in zip(x, k1, k2, k3, k4)]
    return x


def test_the_plant_meets_its_datasheet_values():
    motor = ActuatorModel(mode="dc", voltage=12, no_load_speed=20.0, stall_effort=0.5, stall_current=2.0, inertia=1e-4, friction=0.0)
    assert motor.output(0, [0, 0], {"command": 1})["current"] == pytest.approx(2.0)            # stalled: the stall current
    assert motor.output(0, [0, 0], {"command": 1})["effort"] == pytest.approx(0.5)
    x = run(motor, {"command": 1}, 0.2)
    assert x[1] == pytest.approx(20.0, rel=1e-3)                                               # free: the no-load speed
    assert motor.output(0, x, {"command": 1})["speed"] == pytest.approx(20.0 * 60 / (2 * math.pi), rel=1e-3)
    half = run(motor, {"command": 1, "load": 0.25}, 0.2)
    assert half[1] == pytest.approx(10.0, rel=1e-3)                                            # half the stall torque: half speed


def test_a_servo_settles_at_its_target_and_the_stops_hold():
    plant = ActuatorModel(**actuators.plant_parameters(actuators.normal(servo())))
    x = run(plant, {"command": 45.0}, 0.5)
    assert plant.output(0, x, {"command": 45.0})["position"] == pytest.approx(45.0, abs=0.5)
    x = run(plant, {"command": 170.0}, 1.0)
    assert plant.output(0, x, {"command": 170.0})["position"] == pytest.approx(90.0, abs=1.0)   # the end stop
    assert plant.output(0, x, {"command": 170.0})["at_limit"] == 1.0


def test_a_stepper_moves_in_steps_and_slips_under_too_much_load():
    doc = actuators.normal({"id": "st", "name": "Stepper", "drive": {"kind": "stepper"},
                            "motion": {"mode": "stepper", "voltage": 12, "no_load_speed": 60, "stall_effort": 0.4, "stall_current": 1.5, "steps": 200}})
    plant = ActuatorModel(**actuators.plant_parameters(doc))
    x = run(plant, {"command": 100.0}, 0.5)
    assert plant.output(0, x, {"command": 100.0})["position"] == pytest.approx(100.8)           # 1.8 degree steps: 56 of them
    slipping = run(plant, {"command": 0.0, "load": 0.5}, 0.1)
    assert slipping[1] < -1.0


def test_a_solenoid_pulls_in_and_its_spring_brings_it_back():
    doc = actuators.normal({"id": "sol", "name": "Solenoid", "drive": {"kind": "relay"},
                            "motion": {"type": "linear", "mode": "solenoid", "voltage": 12, "no_load_speed": 300, "stall_effort": 5,
                                       "stall_current": 0.8, "inertia": 0.015, "friction": 2, "limits": [0, 10], "return_force": 1}})
    plant = ActuatorModel(**actuators.plant_parameters(doc))
    pulled = run(plant, {"command": 1.0}, 0.3)
    assert plant.output(0, pulled, {"command": 1.0})["position"] == pytest.approx(10.0, abs=0.3)
    plant.x0 = pulled
    back = run(plant, {"command": 0.0}, 0.5)
    assert plant.output(0, back, {"command": 0.0})["position"] == pytest.approx(0.0, abs=0.3)


def test_check_finds_what_is_wrong():
    said = " | ".join(f["message"] for f in actuators.check(actuators.normal(servo(
        id="Bad Id", drive={"kind": "tft_ili9341"}, motion={"mode": "solenoid", "stall_current": 0, "stall_effort": 1, "return_force": 2},
        pins=[{"name": "X", "to": "drive.nope"}]))))
    assert "the id 'Bad Id'" in said and "choose what drives it" in said and "stall current must be above 0" in said
    assert "needs its stroke" in said and "return spring is stronger" in said and "'drive.nope' is not one of the drive's pins" in said


def test_the_example_is_clean_and_its_test_run_settles():
    for path in sorted(EXAMPLES.glob(f"*{actuators.SUFFIX}")):
        doc = actuators.read(path)
        assert [f for f in actuators.check(doc) if f["level"] != "info"] == [], path.name
    shown = actuators.preview(actuators.read(EXAMPLES / "micro_servo.actuator.yaml"))
    summary = shown["response"]["summary"]
    assert summary["target"] == 45.0 and abs(summary["error"]) < 0.5 and 0 < summary["settled"] < 0.3
    assert shown["drive_options"] == {"range": 180.0} and shown["roles"][0]["title"] == "PWM (pulse)"


def test_a_saved_actuator_is_a_part_kind_and_builds_on_a_board(mine, tmp_path):
    made = actuatormods.save({"doc": servo()})
    assert Path(made["saved"]) == mine / f"big_servo{actuators.SUFFIX}" and any(r["id"] == "big_servo" and r["mine"] for r in made["actuators"])
    displays.register()                                    # what boards call: the actuators come along
    kind = kinds.KINDS["actuator:big_servo"]
    assert kind.group == "Actuators" and [r.name for r in kind.roles] == ["pin"] and kind.roles[0].title == "SIG (pulse)"
    built = spec.build({"id": "demo", "name": "Demo", "mcu": "STM32F405RGT6", "parts": [
        {"id": "arm", "kind": "actuator:big_servo", "label": "Arm", "pins": {"SIG": "PA8"}}]}, tmp_path)
    assert built.errors == [], built.findings
    assert "arm: Parts.PwmServo @ sysbus\n    range: 180.0" in built.board.models and "8 -> arm@0" in built.board.models
    assert any(s.get("actuator") == "big_servo" and s.get("type") == "servo" for s in built.board.picture["shapes"])
    actuatormods.delete({"id": "big_servo"})
    displays.register()
    assert "actuator:big_servo" not in kinds.KINDS
    with pytest.raises(actuators.ActuatorError, match="comes with embeddyn"):
        actuators.delete("micro_servo")


def test_a_saved_actuator_is_a_schematic_part_with_its_values(mine, tmp_path):
    from embeddyn.mechatronics.gui.parts import actuator_parts, instantiate_part
    actuatormods.save({"doc": servo(motion={**servo()["motion"], "type": "linear", "limits": [0, 50], "no_load_speed": 20})})
    part = next(p for p in actuator_parts() if p["id"] == "actuatormod_big_servo")
    assert part["category"] == "Actuators" and part["actuator"] == "big_servo"
    units = {p["name"]: p["unit"] for p in part["ports"]}
    assert units["command"] == "mm" and units["position"] == "mm" and units["speed"] == "mm/s" and units["effort"] == "N"
    node = instantiate_part(part["id"], "rod", tmp_path)["node"]
    parameters = node["spec"]["options"]["parameters"]
    assert parameters["linear"] == 1 and parameters["upper"] == pytest.approx(0.05) and parameters["no_load_speed"] == pytest.approx(0.02)
