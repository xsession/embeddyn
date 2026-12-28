"""Actuators, drivers and power supplies (drives/): the numbers of their data sheets, the usual mistakes, and the ready-wired sets on a real schematic."""
from __future__ import annotations

import math

import numpy as np
import pytest

from embeddyn.mechatronics.adapters.python_model import load_plant_class
from embeddyn.mechatronics.drives import drivers, movers, programs, supplies
from embeddyn.mechatronics.drives.catalog import PARTS, sets
from embeddyn.mechatronics.gui import partkinds, parts, power, systemparts
from embeddyn.mechatronics.gui.document import graph_from_raw, project_from_graph, raw_from_graph, wiring_issues
from embeddyn.mechatronics.motors import rk4

SETS = dict(enumerate(sets(), 1))


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


def make(ident, **more):
    reference, *_, parameters, step = PARTS[ident]
    return load_plant_class(reference)(**{**parameters, **more}), step


def play(number, seconds, knobs=None, over=None):
    """A ready set, its members one after the other each step, without the schematic. Returns the signals over time: {pin: array}."""
    doc, over = SETS[number], over or {}
    h, plants, units, signals = doc["step"], {}, {}, {}
    for m in doc["members"]:
        if m["part"] in PARTS:
            plants[m["name"]] = make(m["part"], **{**m["set"], **over.get(m["name"], {})})
        elif m["part"] == "slider":
            units[f"{m['name']}.value"] = 1e-6 if m["set"]["unit"] == "us" else 1.0
            signals[f"{m['name']}.value"] = m["set"]["value"] * units[f"{m['name']}.value"]
    states, inbox = {n: list(p.initial_state()) for n, (p, _) in plants.items()}, {n: [] for n in plants}
    feeds = {n: [(w["b"].split(".")[1], w["a"]) for w in doc["wires"] if w["b"].split(".")[0] == n] for n in plants}
    record = {}
    for k in range(1, round(seconds / h) + 1):
        for name, value in (knobs(k * h) if callable(knobs) else knobs or {}).items():
            signals[f"{name}.value"] = value * units[f"{name}.value"]
        for n, (plant, most) in plants.items():
            u = {pin: signals.get(source, 0.0) for pin, source in feeds[n]}
            for event in inbox[n]:
                plant.receive(*event)
            inbox[n] = []
            if hasattr(plant, "advance"):
                plant.advance((k - 1) * h, k * h, u)
            steps = math.ceil(h / most - 1e-9)
            for j in range(steps):
                t, x = (k - 1) * h + j * h / steps, states[n]
                states[n] = plant.integrate(t, x, h / steps, u) if hasattr(plant, "integrate") else rk4(plant.derivatives, t, x, h / steps, u)
            for pin, value in plant.output(k * h, states[n], u).items():
                signals[f"{n}.{pin}"] = value
                record.setdefault(f"{n}.{pin}", []).append(value)
            for t, _, payload in plant.pop_events() if hasattr(plant, "pop_events") else ():
                for other, (listener, _) in plants.items():
                    if hasattr(listener, "receive"):
                        inbox[other].append((t, "rx", payload))
    return {pin: np.array(values) for pin, values in record.items()}


# -- the parts -----------------------------------------------------------------------------------------------------------
def test_every_part_is_in_the_library_with_its_pins_and_units():
    library = {p["id"]: p for p in parts.part_library(made=False)}
    assert set(PARTS) <= set(library)
    for ident in PARTS:
        part = library[ident]
        cls = load_plant_class(part["template"]["model"])
        assert part["ports"] and part["description"].endswith(".") and part["category"] in ("Actuators", "Belts", "Drivers", "Power supplies")
        cls(**part["parameters"])                                                     # its own numbers are allowed ones
        assert set(parts.PORT_UNITS[cls.__name__]) <= {*cls.inputs, *cls.outputs}, ident


def test_a_placed_part_is_known_again_after_the_project_was_saved(tmp_path):
    done = parts.instantiate_part("driver_l298n", "bridge", tmp_path)
    graph = {"name": "t", "duration_seconds": 1, "step_seconds": 0.001, "root": str(tmp_path), "path": None, "nodes": [done["node"]], "wires": [], "signals": done["signals"], "extra": {}}
    again = graph_from_raw(raw_from_graph(graph), tmp_path, None)["nodes"][0]
    assert again["part"] == "driver_l298n" and {p["name"] for p in again["ports"]} == {*drivers.HBridge.inputs, *drivers.HBridge.outputs}


# -- supplies ------------------------------------------------------------------------------------------------------------
def hold(plant, seconds, h=1e-4, **u):
    x = list(plant.initial_state())
    for k in range(round(seconds / h)):
        x = plant.integrate(k * h, x, h, u)
    return plant.output(seconds, x, u), x


def test_a_supply_at_its_limit():
    assert hold(supplies.PowerSupply(12, 2, 0.05), 0.1, load1=1.0)[0]["voltage"] == pytest.approx(11.95, abs=0.01)
    held = hold(supplies.PowerSupply(12, 2, 0.05), 0.1, load1=2.5)[0]
    assert held["voltage"] < 0.1 and held["limiting"]
    off = hold(supplies.PowerSupply(12, 2, 0.05, at_limit="trip"), 0.1, load1=2.5)[0]
    assert off["tripped"] and off["voltage"] == 0


def test_a_block_of_9_volts_breaks_down_and_a_lipo_does_not():
    block, _ = hold(make("supply_9v_block")[0], 0.5, load1=1.5)
    lipo, x = hold(make("supply_lipo_3s")[0], 0.5, load1=20.0)
    assert block["voltage"] < 7.2 and lipo["voltage"] > 11.9
    assert (1 - x[2]) * 2.2 * 3600 == pytest.approx(10, rel=0.01)                      # 20 A for half a second


def test_a_linear_regulator_burns_the_difference_and_a_converter_does_not():
    linear = hold(make("supply_7805")[0], 1.0, supply=12.0, load1=1.0)[0]
    buck = hold(make("supply_buck_5v")[0], 1.0, supply=12.0, load1=1.0)[0]
    assert linear["losses"] == pytest.approx(7, rel=0.05) and linear["input_current"] == pytest.approx(1.005, rel=0.01)
    assert buck["losses"] < 1.5 and buck["input_current"] == pytest.approx(5 / 0.8 / 12, rel=0.05)
    hot = make("supply_7805")[0]
    assert hold(hot, 60.0, h=1e-2, supply=12.0, load1=1.0) and hot.off or hot.hot == 150


def test_a_breaker_lets_a_motor_start_and_trips_at_a_short():
    breaker = make("supply_mains_230")[0]
    assert not breaker.output(0, [0.0], {"load1": 60})["tripped"]
    assert breaker.output(0, [0.0], {"load1": 200})["tripped"] and breaker.output(0, [0.0], {"load1": 0})["voltage"] == 0
    assert not breaker.output(0, [0.0], {"on": 0})["tripped"]


# -- the data sheets --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ident, volts, rpm, amperes, held", [("mover_tt_gear", 6.0, 250, 0.16, 1.5), ("mover_dc_130", 3.0, 8000, 0.15, 2.2), ("mover_dc_385", 12.0, 6000, 0.3, 6.0)])
def test_brushed_motors_free_and_held(ident, volts, rpm, amperes, held):
    free = hold(make(ident)[0], 0.6, h=5e-5, voltage=volts)[0]
    stuck = hold(make(ident)[0], 0.1, h=5e-5, voltage=volts, brake=100.0)[0]
    assert free["rpm"] == pytest.approx(rpm, rel=0.08) and free["current"] == pytest.approx(amperes, rel=0.25)
    assert stuck["current"] == pytest.approx(held, rel=0.05) and abs(stuck["rpm"]) < 0.1


def test_hobby_servos_are_as_strong_as_sold():
    for ident, volts, torque in (("mover_servo_sg90", 4.8, 0.1765), ("mover_servo_mg996r", 4.8, 0.922)):
        servo = make(ident)[0]
        assert servo.eta * servo.n * servo.kt * volts / servo.r == pytest.approx(torque, rel=0.03)


def test_current_of_the_stepper_drivers_from_their_screw():
    assert make("driver_a4988")[0].output(0, [25], {"vref": 0.8, "supply": 12})["current_set"] == pytest.approx(1.0)       # vref / (8 · 0.1)
    assert make("driver_drv8825")[0].output(0, [25], {"vref": 0.75, "supply": 12})["current_set"] == pytest.approx(1.5)    # 2 · vref
    for ident, bare in (("driver_a4988", 1.0), ("driver_drv8825", 1.5)):
        gain = {"driver_a4988": 0.8, "driver_drv8825": 0.5}[ident]
        for part, hot in ((0.95, False), (1.3, True)):
            driver = make(ident)[0]
            x = [25.0]
            tripped = False
            for k in range(3000):
                x = driver.integrate(k * 0.1, x, 0.1, {"vref": bare * part * gain, "supply": 12.0})
                tripped = tripped or driver.off
            assert tripped == hot, (ident, part)


def test_an_l298n_keeps_two_volts_and_a_tb6612_half_a_volt():
    for ident, kept in (("driver_l298n", 1.8), ("driver_tb6612", 0.5)):
        assert make(ident)[0].output(0, [25, 0], {"in1": 1, "supply": 12, "current": 1.0})["voltage"] == pytest.approx(12 - kept, abs=0.02)


def test_the_geared_stepper_needs_2038_steps_a_turn_and_not_2048():
    motor, driver = make("mover_stepper_28byj")[0], make("driver_uln2003")[0]
    x, h = list(motor.initial_state()), 2e-4
    for k in range(round(2 * 2048 / 600 / h)):                                          # as many half steps as a turn of 2048 full ones would take
        u = {"rate": 600.0, "supply": 5.0}
        driver.advance(k * h, (k + 1) * h, u)
        out = driver.output(0, [25.0], u)
        fed = {"a": out["a"], "b": out["b"], "motor_supply": out["motor_supply"]}
        motor.advance(0, h, fed)
        for _ in range(2):
            x = motor.integrate(0, x, h / 2, fed)
    result = motor.output(0, x, fed)
    assert result["lost"] == 0 and math.degrees(result["angle"]) == pytest.approx(360 * 2048 / 2037.9, abs=0.3)


# -- the video's mistakes ----------------------------------------------------------------------------------------------------
IRFZ = PARTS["driver_irfz44n"][5]


def test_a_mosfet_that_is_barely_on_starves_the_motor():
    good, bad = play(1, 1.0, {"hold": 0.02}), play(1, 1.0, {"hold": 0.02}, {"driver": IRFZ})
    assert good["load.rpm"][-1] > 1800 and abs(bad["load.rpm"][-1]) < 1
    assert bad["driver.temperature"][-1] > good["driver.temperature"][-1] + 1


def test_without_its_diode_the_mosfet_dies_and_the_motor_stays_on():
    out = play(1, 6.0, lambda t: {"hold": 0.03, "speed": 0.6 if t < 5.7 else 0.0}, {"driver": {"diode": 0}})
    assert out["driver.failed"][-1] and out["driver.conducts"][-1] == 1
    assert not play(1, 1.0, {"hold": 0.03})["driver.failed"][-1]


def wave(t):
    return {"angle": 2200 if t % 1 > 0.5 else 800}


def test_a_servo_on_the_boards_supply_restarts_the_board():
    shared, own = play(5, 1.5, wave), play(5, 1.5, wave, {"supply": {"resistance": 0.08, "limit": 5.0}})
    assert shared["board.restarts"][-1] >= 3 and shared["supply.voltage"].min() < 3.6
    assert own["board.restarts"][-1] == 0 and own["servo.angle_deg"].max() > 60


def test_a_continuous_servo_creeps_until_it_is_trimmed():
    assert 1 < abs(play(6, 1.0)["servo.rpm"][-1]) < 15
    assert play(6, 1.0, over={"servo": {"trim": 4e-5}})["servo.rpm"][-1] == 0
    assert play(6, 1.0, {"pulse": 2000})["servo.rpm"][-1] > 90


def test_two_bus_servos_with_one_number():
    good, bad = play(7, 0.8), play(7, 0.8, over={"three": {"unit": 2}})
    assert good["program.position3"][-1] == pytest.approx(60, abs=1) and good["program.garbled"][-1] == good["program.silent"][-1] == 0
    assert bad["program.garbled"][-1] > 10 and bad["program.silent"][-1] > 10            # number 3 does not answer at all
    assert good["program.voltage"][-1] == pytest.approx(12, abs=0.2) and good["program.temperature"][-1] == 25


def test_steppers_lose_steps_without_a_word():
    assert play(8, 0.8, {"rate": 700})["motor.lost"][-1] == 0 and play(8, 0.8, {"rate": 1500})["motor.lost"][-1] > 100
    fine, weak = play(9, 0.6), play(9, 0.6, {"vref": 0.15, "load": 0.2})
    assert fine["motor.lost"][-1] == 0 and weak["motor.lost"][-1] > 50
    mean = fine["motor.rpm"][-2000:].mean()
    assert mean == pytest.approx(120, rel=0.02)                                          # 6400 of 1/16 steps a second


def test_a_speed_controller_arms_only_at_the_stop():
    assert play(10, 1.6, {"throttle": 1500})["motor.rpm"][-1] == 0
    out = play(10, 2.2, lambda t: {"throttle": 1000 if t < 1.2 else 2000})
    assert out["motor.rpm"][-1] == pytest.approx(7700, rel=0.05) and 9 < out["esc.supply_current"][-800:].mean() < 14


def test_clicks_that_are_only_software():
    light, firm = play(11, 0.4, {"hand": 0.03}), play(11, 0.4, lambda t: {"hand": 0.15 if t < 0.1 else 0.0})
    assert 0.01 < light["motor.angle"][-1] < math.radians(15)                            # it leans against the click
    clicks = firm["motor.angle"][-1] / math.radians(30)
    assert clicks > 0.9 and clicks == pytest.approx(round(clicks), abs=0.08)              # and rests in another one


def test_the_linear_actuator_stops_by_itself_and_holds_without_current():
    out = play(12, 1.5, {"move": 1}, {"load": {"start": 0.092}})
    assert out["load.at_end"][-1] and out["load.current"][-1] == 0 and out["load.position"][-1] == pytest.approx(0.1, abs=5e-4)
    still = play(12, 0.5, {"move": 0, "force": 900}, {"load": {"start": 0.05}})
    assert still["load.position"][-1] == pytest.approx(0.05, abs=1e-6)


def test_a_solenoid_holds_with_less_than_it_pulls_and_burns():
    assert play(13, 0.3, {"pull": 0.4})["load.position"][-1] == 0
    assert play(13, 0.5, lambda t: {"pull": 1.0 if t < 0.2 else 0.4})["load.position"][-1] == pytest.approx(0.01)
    coil, hot, seconds = make("mover_solenoid")[0], 25.0, 0
    while not coil.burnt and seconds < 1000:
        ohms = coil._ohms(coil.r, hot)
        hot, seconds = coil._warm(hot, 12.0 ** 2 / ohms, 1.0), seconds + 1
    assert coil.burnt and 100 < seconds < 500


def test_a_dry_pump_runs_hot_unless_the_program_watches():
    dry, watched = play(14, 6.0, None, {"tank": {"filled": 0.65}, "load": {"seal_limit": 27.0}}), play(14, 6.0, {"guard": 1}, {"tank": {"filled": 0.95}, "load": {"seal_limit": 27.0}})
    assert dry["load.failed"][-1] and dry["load.flow"][-1] == 0
    assert not watched["load.failed"][-1] and watched["load.current"][-1] == 0 and watched["tank.level"][-1] > 0.02


def test_a_pilot_valve_needs_pressure_and_a_direct_one_does_not():
    assert play(15, 0.3)["load.flow"][-1] > 15 and play(15, 0.3, {"pressure": 0.05})["load.flow"][-1] == 0
    direct = make("mover_valve_direct")[0]
    assert hold(direct, 0.3, voltage=12.0, pressure=0.05)[0]["flow"] > 0.5
    assert hold(make("mover_valve")[0], 0.3, voltage=0.0, pressure=0.0, back_pressure=1.0)[0]["flow"] < 0       # from the wrong side it opens by itself


def test_a_single_phase_motor_starts_with_its_capacitor_and_only_hums_without():
    good = play(16, 1.0)
    assert 1400 < good["motor.rpm"][-1] < 1500 and good["motor.current"].max() > 3 * good["motor.current"][-1]
    dead = play(16, 1.0, over={"motor": {"capacitance": 2.5e-6, "start_capacitance": 1.2e-5}, "overload": {"trip_class": 0.1}})
    assert abs(dead["motor.rpm"]).max() < 5 and dead["overload.tripped"][-1] and dead["motor.current"][-1] < 0.5


def test_the_inrush_welds_a_small_relay_and_not_a_contactor():
    off = lambda t: {"run": 1 if t < 0.6 else 0}                                          # noqa: E731
    assert play(16, 0.8, off)["contactor.closed"][-1] == 0
    small = play(16, 0.8, off, {"contactor": {"weld_current": 6.0}})
    assert small["contactor.welded"][-1] and small["motor.rpm"][-1] > 1400


def test_a_frequency_converter_over_modbus():
    out = play(17, 2.6)
    assert out["program.frequency"][-1] == 50 and 1400 < out["motor.rpm"][-1] < 1490 and out["program.timeouts"][-1] == 0
    x, vfd = [0.0], drivers.FrequencyConverter(control="modbus", silence=0.5)
    master = drivers.ConverterMaster()
    u = {"run": 1.0, "wish": 40.0}
    faults = []
    for k in range(3000):
        t = k * 1e-3
        if t < 2.0:                                                                       # then the cable is pulled
            master.advance(t - 1e-3, t, u)
            for at, _, payload in master.pop_events():
                vfd.receive(at, "rx", payload)
        x = vfd.integrate(t, x, 1e-3, {"supply": 400.0})
        for at, _, payload in vfd.pop_events():
            master.receive(at, "rx", payload)
        faults.append(vfd.fault)
    assert faults[1999] == 0 and faults[-1] == 3 and x[0] == 0 and master.frequency == 40


def test_a_servo_drive_stops_with_an_alarm_where_a_stepper_loses_steps():
    fine, much = play(18, 0.5), play(18, 0.5, {"load": 5})
    assert fine["motor.rpm"][-1] == pytest.approx(600, rel=0.01) and abs(fine["drive.position_error"][-1]) < 0.1 and fine["drive.alarm"][-1] == 0
    assert much["drive.alarm"][-1] == 1 and abs(much["motor.rpm"][-1]) < 5


def test_a_tank_and_a_ramp():
    tank = programs.Tank(area=0.01, height=0.1, filled=0.5)
    assert tank.integrate(0, [0.5], 60, {"in": 5.0}) == [1.0] and tank.output(0, [1.0], {"in": 5.0})["overflows"]
    assert programs.StepRamp(1000).integrate(0, [0.0, 0.0], 0.1, {"wish": 1e4})[0] == 100


@pytest.mark.parametrize("cls, wrong", [(supplies.PowerSupply, {"voltage": 0}), (supplies.PowerSupply, {"at_limit": "x"}), (supplies.Battery, {"chemistry": "coal"}), (supplies.Converter, {"kind": "x"}),
                                        (drivers.LowSideSwitch, {"on_resistance": 0}), (drivers.StepperDriver, {"kind": "x"}), (drivers.FocDriver, {"mode": "x"}), (drivers.FrequencyConverter, {"control": "x"}),
                                        (movers.BrushedMotor, {"resistance": 0}), (movers.SolenoidValve, {"kind": "x"}), (movers.BusServoMaster, {"count": 9}), (programs.Tank, {"area": 0})])
def test_values_that_cannot_be_are_refused(cls, wrong):
    with pytest.raises(ValueError):
        cls(**wrong)


# -- on the schematic ----------------------------------------------------------------------------------------------------------
def placed(number, tmp_path, seconds):
    made = partkinds.save({**SETS[number], "id": f"set_{number}"})
    blank = {"name": "t", "duration_seconds": seconds, "step_seconds": 0.001, "root": str(tmp_path), "path": None, "nodes": [], "wires": [], "signals": {}, "extra": {}}
    return systemparts.place(blank, made["part"])["graph"]


@pytest.mark.parametrize("number", sorted(SETS))
def test_every_set_runs_in_a_project(number, tmp_path):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    graph = placed(number, tmp_path, 0.05)
    assert not [i for i in wiring_issues(graph) if i.get("severity") == "error"], wiring_issues(graph)
    _, supplied = power.find(graph)
    assert [s["label"] for s in supplied] in ([], ["supply"], ["battery"], ["five"])       # no driver is taken for a supply, and the mains are no watts
    project = project_from_graph(graph)
    result = CoSimulationOrchestrator(project, build_adapters(project)).run()
    assert result is not None


def test_a_slider_in_microseconds_is_a_pulse_in_seconds(tmp_path):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    graph = placed(5, tmp_path, 0.05)
    slider = next(n for n in graph["nodes"] if n["part"] == "slider")
    wire = next(w for w in graph["wires"] if w["source"]["node"] == slider["id"])
    assert wire["kind"] == "coupling" and wire["spec"]["gain"] == pytest.approx(1e-6)
    project = project_from_graph(graph)
    runtime = CoSimulationOrchestrator(project, build_adapters(project))
    runtime.run()
    servo = next(n["id"] for n in graph["nodes"] if n["part"] == "mover_servo_mg996r")
    assert runtime.values[f"{servo}.signal_valid"] == 1


def test_no_set_has_anything_to_remark():
    library = {p["id"]: p for p in parts.part_library()}
    assert not [note for one in sets() for note in systemparts.expand(one, library)["notes"]]


def test_the_power_of_a_set_adds_up(tmp_path):
    """What the Power workspace counts in motor and driver is what the supply gives."""
    graph = placed(2, tmp_path, 1)
    loads, supplied = power.find(graph)
    counted = {q["signal"].rsplit(".", 1)[1] for q in loads if q["counted"]}
    assert counted == {"power", "losses"} and len(supplied) == 1
    out = play(2, 1.0, {"speed": 1, "hold": 0.03})
    taken = out["load.power"][-500:].mean() + out["driver.losses"][-500:].mean()
    assert taken == pytest.approx(out["supply.power"][-500:].mean(), rel=0.03)
