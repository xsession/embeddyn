"""The actuator identifier: a simulated actuator with known values is "measured" as the steps say, and its values must come out again."""
from __future__ import annotations

import functools
import math

import numpy as np
import pytest

from embeddyn.mechatronics.drives.belts import BeltAxis, BeltDrive
from embeddyn.mechatronics.drives.movers import BrushedMotor, LinearActuator, Solenoid, StepperMotor
from embeddyn.mechatronics.gui import parts
from embeddyn.mechatronics.identify import fit, guided, record
from embeddyn.mechatronics.motors import BLDC, rk4
from embeddyn.mechatronics.plants import GearedDrivetrain, RCServo

TAU, GRAM = 2 * math.pi, guided.GRAM


def go(plant, seconds, h=1e-4, x=None, **u):
    x, own = list(x or plant.initial_state()), getattr(plant, "integrate", None)
    for k in range(round(seconds / h)):
        x = own(k * h, x, h, u) if own else rk4(plant.derivatives, k * h, x, h, u)
    return plant.output(seconds, x, u), x


@functools.lru_cache
def library():
    return {p["id"]: p for p in parts.part_library(made=False)}


def base(kind, answers=None):
    return library()[guided.base_of(kind, answers or {})]["parameters"]


def found(kind, answers):
    return guided.work_out(kind, answers, base(kind, answers))


def near(result, share, **true):
    for name, value in true.items():
        if abs(result["values"][name] - value) > share * abs(value):
            pytest.fail(f"{name} is {result['values'][name]:.5g}, not {value:.5g}")


# -- guided --------------------------------------------------------------------------------------------------------------
def test_every_kind_has_a_part_a_look_and_values_that_its_model_takes():
    from embeddyn.mechatronics.gui import partlooks
    for kind, row in guided.KINDS.items():
        assert row["base"] in library() and row["look"] in partlooks.LOOKS, kind
        assert len({s["id"] for s in row["steps"]}) == len(row["steps"]) and any(s["need"] for s in row["steps"])


def test_dc_gear_motor():
    true = dict(resistance=3.1, inductance=1.4e-3, ke=0.011, inertia=9e-7, friction=1.5e-6, coulomb=9e-4, gear_ratio=30.0, efficiency=0.7, thermal_resistance=1e-6)
    motor = BrushedMotor(**true)
    free = []
    for volts in (6, 12):
        out, x = go(motor, 1.5, voltage=volts)
        free.append({"volts": volts, "amps": out["current"], "rpm": out["rpm"]})
    speed, t = x[1], 0.0
    while x[1] > 0.5:
        x = motor.integrate(0, x, 1e-4, {"conducts": 0.0})
        t += 1e-4
    torque = (0.011 * 2 / 3.1 - 9e-4) * 30 * 0.7                       # N·m on the lever, standing still at 2 V
    held, _ = go(motor, 0.2, voltage=2, brake=50)
    answers = {"gear": {"motor": 300, "output": 10}, "held": {"rows": [{"volts": 2, "amps": held["current"]}]}, "free": {"rows": free}, "coil": {"henry": 1.4},
               "load": {"rows": [{"amps": 2 / 3.1, "lever": 50, "grams": torque / 0.05 / GRAM}]}, "inertia": {"stop": t * 1e3}}
    result = found("brushed", answers)
    near(result, 0.03, resistance=3.1, ke=0.011, coulomb=9e-4, gear_ratio=30, inductance=1.4e-3)
    near(result, 0.07, friction=1.5e-6, efficiency=0.7, inertia=9e-7)
    assert all(r["off"] < 0.02 for r in result["compare"] if "Free" in r["what"]) and speed > 0
    assert {r["name"]: r["how"] for r in result["table"]}["ke"] == "measured" and result["curve"]["rpm"][-1] == pytest.approx(0, abs=1)
    BrushedMotor(**{k: v for k, v in result["values"].items()})


def test_linear_actuator():
    motor = LinearActuator(resistance=3.0, ke=0.03, coulomb=0.012, friction=1.5e-5, efficiency=0.3, travel=2e-4, stroke=0.15, thermal_resistance=1e-6)
    rows = []
    for volts, force in ((12, 0), (6, 0), (12, 300)):
        out, _ = go(motor, 1.0, voltage=volts, force=force)
        rows.append({"volts": volts, "amps": out["current"], "time": 0.15 / out["speed"], "kilos": force / 9.80665})
    result = found("linear", {"stroke": {"stroke": 150, "pitch": 4, "ratio": 20}, "ohms": {"rows": [{"ohms": 3.2, "leads": 0.2}]}, "free": {"rows": [{k: r[k] for k in ("volts", "amps", "time")} for r in rows[:2]]},
                              "load": {"rows": [{k: rows[2][k] for k in ("volts", "amps", "kilos")}]}})
    near(result, 0.03, resistance=3.0, ke=0.03, coulomb=0.012, friction=1.5e-5, efficiency=0.3, travel=2e-4)


def test_servo():
    own = base("servo")
    servo = RCServo(**{**own, "resistance": 5.0, "kt": 0.0025, "gear_efficiency": 0.55, "pulse_center": 1.47e-3, "pulse_per_rad": 5.5e-4, "supply": 5.0, "travel_limit": 3})
    pulses = []
    for pulse in (1.1e-3, 1.5e-3, 1.9e-3):
        out, _ = go(servo, 1.5, pulse_width=pulse, supply=5.0)
        pulses.append({"pulse": pulse * 1e6, "angle": out["angle_deg"]})
    x, ts = None, []
    for k in range(4000):                                            # the time between two angles while it runs at full speed
        out, x = go(servo, 1e-4, x=x, pulse_width=2.6e-3, supply=5.0)
        ts += [k * 1e-4] if math.radians(25) < out["angle"] < math.radians(75) else []
    held = {"volts": 5.0, "amps": 1.0, "lever": 20, "grams": 0.55 * own["gear_ratio"] * 0.0025 * 1.0 / 0.02 / GRAM}
    result = found("servo", {"angles": {"rows": pulses}, "speed": {"volts": 5, "angle": 50, "time": (ts[-1] - ts[0]) * 1e3}, "stall": held, "band": {"band": 5}, "ends": {"range": 190}})
    near(result, 0.03, resistance=5.0, pulse_center=1.47e-3, pulse_per_rad=5.5e-4, travel_limit=math.radians(95))
    near(result, 0.06, kt=0.0025, gear_efficiency=0.55)
    RCServo(**{**own, **result["values"]})


def test_stepper():
    motor = StepperMotor(holding=0.5, rated_current=1.5, detent=0.0, inertia=8e-6, resistance=2.0, friction=1e-5, coulomb=0.0, thermal_resistance=1e-6)
    peak, x = 1.5, None
    _, x = go(motor, 0.05, h=2e-5, a=peak, b=peak)
    x[3] += 1e-3
    signs, last, mean = 0, 0.0, math.atan2(1, 1) / 50
    for _ in range(5000):
        x = motor.integrate(0, x, 2e-5, {"a": peak, "b": peak})
        signs += (x[3] - mean) * last < 0
        last = x[3] - mean
    result = found("stepper", {"steps": {"output": 200}, "coils": {"ohms": 2.0, "rated": 1.5}, "holding": {"amps": 1.5, "lever": 100, "grams": 0.5 / 0.1 / GRAM}, "ring": {"hertz": signs / 2 / 0.1}})
    near(result, 0.01, holding=0.5, steps_per_turn=200, resistance=2.0)
    near(result, 0.12, inertia=8e-6)


def test_brushless():
    motor = BLDC(resistance=0.12, inductance=2e-5, ke=0.0045, inertia=4e-6, friction=3e-6, coulomb=2e-3, pole_pairs=7, voltage=11.1)
    free = []
    for volts in (11.1, 6.0):
        _, x = go(motor, 0.25, h=1e-5, duty=1.0, supply=volts)
        amps = []
        for _ in range(4000):
            x = rk4(motor.derivatives, 0, x, 1e-5, {"duty": 1.0, "supply": volts})
            amps.append(motor.output(0, x, {"duty": 1.0, "supply": volts})["current"])
        free.append({"volts": volts, "amps": float(np.mean(amps)), "rpm": x[3] * 60 / TAU})
    result = found("brushless", {"poles": {"magnets": 14, "drive": "esc"}, "coils": {"ohms": 0.24, "henry": 0.04}, "free": {"rows": free}})
    near(result, 0.04, ke=0.0045, resistance=0.12, inductance=2e-5, pole_pairs=7)
    near(result, 0.15, coulomb=2e-3)
    foc = found("brushless", {"poles": {"magnets": 14, "drive": "foc"}, "coils": {"ohms": 5.6}, "drill": {"rows": [{"volts": math.sqrt(3) * 7 * 0.0052 * 1000 * TAU / 60 / math.sqrt(2), "rpm": 1000}]}})
    near(foc, 0.001, flux=0.0052, resistance=2.8)
    assert foc["base"] == "mover_gimbal_2804"


def test_solenoid():
    own = dict(resistance=20.0, rated_voltage=24.0, force=8.0, force_gap=1e-3, rest_gap=2e-3, stroke=8e-3, spring=50.0, preload=0.3, mass=0.02)
    coil = Solenoid(**own)
    rows = [{"gap": g, "volts": 24, "grams": (coil._force(24 / 20, 8e-3 - g * 1e-3) - 0.3 - 50 * (8e-3 - g * 1e-3)) / GRAM} for g in (0.5, 1.0, 2.0)]
    result = found("solenoid", {"coil": {"ohms": 20, "rated": 24}, "way": {"stroke": 8, "mass": 20}, "spring": {"out": 0.3 / GRAM, "in": 0.7 / GRAM}, "pull": {"rows": rows}})
    near(result, 0.01, spring=50, preload=0.3, rest_gap=2e-3)
    again = Solenoid(**{**own, **result["values"]})
    assert again._force(1.2, 3e-3) == pytest.approx(coil._force(1.2, 3e-3), rel=0.01)


def test_gearbox():
    box = GearedDrivetrain(gear_ratio=12, shaft_stiffness=80.0, backlash=0.02, gear_efficiency=0.8)
    rows = [{"lever": 200, "grams": t / 0.2 / GRAM, "angle": math.degrees(box.backlash / 2 + t / box.k)} for t in (0.5, 1.0, 2.0)]
    result = found("gearbox", {"gear": {"motor": 120, "output": 10}, "play": {"rows": rows}, "load": {"rows": [{"lever": 200, "grams": 1000, "lever_in": 50, "grams_in": 1000 * 200 / 50 / 12 / 0.8}]}})
    near(result, 0.01, gear_ratio=12, shaft_stiffness=80, backlash=0.02, gear_efficiency=0.8)
    GearedDrivetrain(**result["values"])


def held_belt(true, torque):
    """The driven pulley loaded with the driving one locked: by how much it turns, degrees."""
    class Locked(BeltDrive):
        def derivatives(self, t, x, u):
            d = super().derivatives(t, x, u)
            return [0.0, 0.0, *d[2:]]
    return math.degrees(abs(go(Locked(**{**true, "coulomb_friction": 0.0, "load_damping": 0.02}), 1.5, load_torque=torque)[0]["load_angle"]))


def test_toothed_belt():
    true = dict(pulley_in=16 * 3e-3 / math.pi, pulley_out=48 * 3e-3 / math.pi, centres=0.15, pitch=3e-3, stiffness=3e4, tension=40.0, belt_mass=0.012, backlash=6e-5, skip_force=90.0)
    belt = BeltDrive(**true)
    tone = belt.output(0, belt.initial_state(), {})["tone"]
    rows = [{"lever": 100, "grams": t / 0.1 / GRAM, "angle": held_belt(true, t)} for t in (0.3, 0.6, 0.9)]
    result = found("belt", {"pulleys": {"kind": "toothed", "teeth_in": 16, "teeth_out": 48, "pitch": 3, "centres": 150}, "tension": {"hertz": tone, "weight": 12}, "stretch": {"rows": rows},
                            "slip": {"lever": 50, "grams": 90 * belt.r1 / 0.05 / GRAM}, "turning": {"lever": 50, "grams": 5}})
    near(result, 0.02, pulley_in=true["pulley_in"], pulley_out=true["pulley_out"], tension=40.0, stiffness=3e4, skip_force=90.0)
    near(result, 0.05, backlash=6e-5)
    BeltDrive(**result["values"])


def test_flat_belt_slips_where_it_was_measured():
    row = {"kind": "smooth", "d_in": 20, "d_out": 60, "centres": 120}
    belt = BeltDrive(kind="smooth", pulley_in=0.02, pulley_out=0.06, centres=0.12, tension=15, friction_factor=0.4, belt_mass=0.015)
    result = found("belt", {"pulleys": row, "tension": {"hertz": belt.output(0, belt.initial_state(), {})["tone"], "weight": 15}, "slip": {"lever": 50, "grams": belt._most(0, belt.wrap) * 0.01 / 0.05 / GRAM}})
    near(result, 0.01, friction_factor=0.4, tension=15)
    assert result["values"]["kind"] == "smooth" and "kind" in {r["name"] for r in result["table"]}
    with pytest.raises(guided.IdentifyError, match="touch"):
        found("belt", {"pulleys": {**row, "centres": 30}})


def test_belt_axis():
    axis = BeltAxis(stiffness=1.5e4, tension=25, backlash=0, start=0.06, length=0.5)
    k = sum(axis._springs(0.1))
    rows = [{"grams": f / GRAM, "moved": f / k * 1e3, "at": 100} for f in (5, 10)]
    result = found("belt_axis", {"pulleys": {"teeth": 20, "pitch": 2, "length": 500, "start": 60}, "stretch": {"rows": rows}, "masses": {"kilos": 0.4, "inertia": 57}})
    near(result, 0.01, stiffness=1.5e4, carriage=0.4, motor_inertia=5.7e-6, pulley=0.04 / math.pi)
    BeltAxis(**result["values"])


def test_wrong_readings_are_said_in_words():
    free = {"rows": [{"volts": 12, "amps": 1, "rpm": 3000}]}
    for answers, words in (({}, "Running free"), ({"free": free}, "resistance"), ({"free": free, "ohms": {"rows": [{"ohms": 20}]}}, "more than the voltage"), ({"free": {"rows": [{"volts": "x"}]}}, "not a number"),
                           ({"free": free, "ohms": {"rows": [{"ohms": 0.1, "leads": 0.2}]}}, "leads alone"), ({"free": {"rows": [{"volts": -3}]}}, "above 0")):
        with pytest.raises(guided.IdentifyError, match=words):
            found("brushed", answers)
    one = found("brushed", {"free": {"rows": [{"volts": "12,0", "amps": 0.3, "rpm": 6000}]}, "ohms": {"rows": [{"ohms": 2}]}})
    assert any("One speed" in n["text"] for n in one["notes"])


# -- belts ---------------------------------------------------------------------------------------------------------------
def test_a_belt_passes_speed_and_torque_on():
    out, _ = go(BeltDrive(coulomb_friction=0, load_damping=0.004, loss=0, backlash=0), 2.0, motor_torque=0.05)
    assert out["motor_speed"] / out["load_speed"] == pytest.approx(3, rel=0.001) and out["load_speed"] == pytest.approx(0.15 / 0.004, rel=0.01)
    assert out["pull"] == pytest.approx(0.05 / 0.006366, rel=0.02) and out["skipped"] == 0


def test_an_overloaded_belt_jumps_teeth_or_slips():
    held = dict(load_inertia=1e3)                                                    # as good as locked
    ok, _ = go(BeltDrive(**held), 0.3, motor_torque=0.2)
    over, _ = go(BeltDrive(**held), 0.3, motor_torque=0.5)
    assert ok["skipped"] == 0 and over["skipped"] > 3
    smooth = dict(kind="smooth", tension=15.0, friction_factor=0.5, **held)
    most = BeltDrive(**smooth)._most(0, BeltDrive(**smooth).wrap) * 0.006366
    ok, over = (go(BeltDrive(**smooth), 0.3, motor_torque=most * share)[0] for share in (0.5, 1.5))
    assert abs(ok["slip"]) < 1e-4 and over["slip"] > 0.01


def test_a_carriage_swings_slower_far_from_the_motor():
    def hertz(at):
        axis = BeltAxis(damping=0.2, coulomb_friction=0, load_damping=0, backlash=0, motor_inertia=1e3)
        x, last, signs = [0.0, 0.0, 0.0, 0.0, -at], 0.0, 0
        x[2], x[3] = at, 0.05
        for _ in range(5000):
            x = axis.integrate(0, x, 1e-4, {})
            signs += (x[2] - at) * last < 0
            last = x[2] - at
        return signs / 2 / 0.5
    k = lambda at: sum(BeltAxis()._springs(at))                                       # noqa: E731
    assert hertz(0.3) < hertz(0.05) and hertz(0.3) == pytest.approx(math.sqrt(k(0.3) / 0.35) / TAU, rel=0.05)


# -- recordings ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,names,row", [
    ("time_ms,rpm\n0,0\n10,5\n20,9\n30,12\n", ["time_ms", "rpm"], 5), ("Zeit;Strom\n0,00;1,5\n0,01;2,5\n0,02;3,5\n0,03;4\n", ["Zeit", "Strom"], 2.5),
    ("# made by x\n0\t1\n1\t2\n2\t3\n3\t4\n", ["column 1", "column 2"], 2), ("ready\nt=0 speed=1\nt=1 speed=2.5e0\nt=2 speed=3\n", ["t", "speed"], 2.5), ("0 1\n1 2\n2 3\n", ["column 1", "column 2"], 2)])
def test_tables_of_any_usual_shape(text, names, row):
    columns = record.read(text)
    assert list(columns) == names
    assert [v for v in columns[names[1]] if v == v][1] == row


def test_units_and_pins_are_read_from_the_headings():
    assert record.time_of({"time_us": np.arange(3.0)}) == ("time_us", 1e-6) and record.time_of({"t [ms]": np.arange(3.0)})[1] == 1e-3
    assert record.unit_factor("Speed (rpm)", "rad/s") == pytest.approx(TAU / 60) and record.unit_factor("angle_deg", "rad") == pytest.approx(TAU / 360) and record.unit_factor("current_mA", "A") == 1e-3
    pins = [{"name": n} for n in ("voltage", "current", "angle")]
    assert record.guess(["time_us", "voltage_V", "current_A", "angle_rad"], pins) == {"voltage": "voltage_V", "current": "current_A", "angle": "angle_rad"}


def test_the_sketch_waits_and_refuses_nonsense():
    text = record.sketch({"supply": 12, "counts": 330})
    checks = ["!= 'g'" in text, "const float SUPPLY = 12.0f;" in text, "{{" not in text, text.count("{") == text.count("}")]
    assert all(checks)
    for wrong in ({"pwm": "9;x"}, {"supply": 900}, {"a": "9"}):
        with pytest.raises(record.RecordError):
            record.sketch(wrong)


def test_a_board_is_recorded_over_its_port():
    import os
    pytest.importorskip("termios")                        # no pseudo terminals on Windows
    import pty
    import threading
    import time
    ours, theirs = pty.openpty()
    got = []

    def board():
        time.sleep(0.2)
        os.write(ours, b"ready\n")
        got.append(os.read(ours, 1))
        os.write(ours, b"time_us,voltage_V,angle_rad\n" + b"".join(b"%d,6,%.2f\n" % (k * 1000, k / 10) for k in range(20)) + b"end\n")
        got.append(os.read(ours, 1))
    threading.Thread(target=board, daemon=True).start()
    listener = record.Listener()
    listener.start(os.ttyname(theirs), 115200, 5, "g")
    listener.thread.join(8)
    now = listener.now()
    assert now["state"] == "done", now
    assert len(record.read(now["text"])["angle_rad"]) == 20
    time.sleep(0.1)
    assert got == [b"g", b"x"]


# -- advanced ------------------------------------------------------------------------------------------------------------
TRUE = dict(resistance=2.6, inductance=9e-4, ke=0.021, inertia=2.4e-6, friction=3e-6, coulomb=0.003)
START = dict(resistance=2.0, inductance=6e-4, ke=0.01815, inertia=1.5e-6, friction=2e-6, coulomb=0.005)
LIMITS = {k: (v / 20, v * 20) for k, v in START.items()}


def motor(values):
    return BrushedMotor(**values)


def recording(noise=1.0, current=True):
    t = np.arange(0, 1.6, 0.002)
    u = np.select([t < 0.4, t < 0.8, t < 1.2], [9.0, 0.0, 4.0], -6.0)
    y = fit.run(motor, TRUE, fit.Trace(t, {"voltage": u}, {"speed": t, "current": t}, {}), 2e-4)
    rng = np.random.default_rng(3)
    columns = {"time_ms": t * 1000, "voltage": u, "rpm": y["speed"] * 60 / TAU + noise * rng.normal(0, 20, len(t)), "current": y["current"] + noise * rng.normal(0, 0.03, len(t))}
    outputs = {"speed": {"column": "rpm", "factor": TAU / 60}, **({"current": {"column": "current"}} if current else {})}
    return fit.prepare(columns, {"column": "time_ms", "factor": 1e-3}, {"voltage": {"column": "voltage"}}, outputs, {})


def test_a_motor_is_found_in_a_noisy_recording():
    kept = {k: TRUE[k] for k in ("friction", "inductance")}                         # what is not looked for is taken as it is
    job = fit.Fit(motor, {**START, **kept}, {k: LIMITS[k] for k in ("resistance", "ke", "inertia", "coulomb")}, recording(), 4e-4)
    job.work()
    assert job.state == "done", job.said
    for row in job.result["table"]:
        assert abs(row["value"] - TRUE[row["name"]]) < max(4 * row["error"], 0.02 * TRUE[row["name"]]), row
        assert row["error"] < 0.1 * row["value"]
    assert min(f["seen"] for f in job.result["fits"] if f["name"] == "speed") > 0.95 and job.result["fits"][0]["unseen"] > 0.95


def test_it_says_what_the_recording_cannot_tell():
    """Without the current only ratios are known: R, ke and all that is torque go together."""
    job = fit.Fit(motor, {**TRUE}, {k: LIMITS[k] for k in ("resistance", "inertia", "coulomb")}, recording(current=False), 4e-4, tries=1)
    job.work()
    said = " ".join(n["text"] for n in job.result["notes"])
    assert "cannot be told apart" in said or "cannot tell it" in said
    assert "inductance" not in fit.telling(motor, START, LIMITS, recording(current=False), 4e-4)[:3]


def test_a_fit_can_be_stopped_and_refuses_what_makes_no_sense():
    job = fit.Fit(motor, START, LIMITS, recording(), 4e-4)
    job.ends.set()
    job.work()
    assert job.state == "stopped" and job.result is None
    with pytest.raises(fit.FitError, match="lower limit"):
        fit.Fit(motor, START, {"ke": (1, 1)}, recording(), 4e-4)
    with pytest.raises(fit.FitError, match="time"):
        fit.prepare({"a": np.arange(9.0)}, {"column": "t"}, {}, {"speed": {"column": "a"}}, {})


# -- as the Lab asks for it ----------------------------------------------------------------------------------------------
def test_from_a_table_to_the_values_as_the_window_does_it():
    from embeddyn.mechatronics.gui import identifier
    trace, y = recording(noise=0.0), None
    y = trace.outputs
    text = "time_s,voltage_V,rpm,current_A\n" + "\n".join(f"{t:.4f},{u:g},{w * 60 / TAU:.3f},{i:.5f}" for t, u, w, i in zip(trace.t, trace.inputs["voltage"], y["speed"], y["current"]))
    kept = identifier.keep(text, "run.csv")
    assert kept["time"] == {"column": "time_s", "factor": 1.0} and kept["seconds"] == pytest.approx(1.598, abs=0.01)
    pins = identifier.assign(kept["id"], "mover_dc_385")
    assert pins["inputs"]["voltage"]["column"] == "voltage_V" and set(pins["outputs"]) >= {"rpm", "current"}
    outputs = {k: pins["outputs"][k] for k in ("rpm", "current")}
    body = {"part": "mover_dc_385", "record": kept["id"], "time": kept["time"], "inputs": pins["inputs"], "outputs": outputs, "values": {"inductance": 9e-4, "friction": 3e-6, "to": ""}}
    body["values"].pop("to")
    names = identifier.choose(body)["names"]
    assert {"ke", "resistance", "inertia", "coulomb"} <= set(names) and "gear_ratio" not in names
    identifier.begin({**body, "free": {n: list(LIMITS[n]) for n in ("resistance", "ke", "inertia", "coulomb")}})
    import time
    for _ in range(600):
        now = identifier.now()
        if now["state"] != "working":
            break
        time.sleep(0.1)
    assert now["state"] == "done", now["said"]
    for name, value in now["result"]["values"].items():
        if abs(value / TRUE[name] - 1) > 0.05:
            pytest.fail(f"{name} {value} {TRUE[name]}")


def test_the_window_gets_words_instead_of_an_exception():
    from embeddyn.mechatronics.gui import identifier
    assert "Running free" in identifier.work("brushed", {"ohms": {"rows": [{"ohms": 3}]}})["missing"]
    parts = set(identifier.parts())
    assert all(k["base"] in parts for k in guided.KINDS.values())
