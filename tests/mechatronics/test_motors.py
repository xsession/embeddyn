"""Motors (motors.py): each kind against its ratings and its physics, their Control templates against the models, the
schematic parts and a co-simulation."""
from __future__ import annotations

import math

import numpy as np
import pytest

from embeddyn.mechatronics import controlkit as ck
from embeddyn.mechatronics import motors as M


def run(model, inputs, T, h, keep=1):
    """Like the python adapter: the inputs held over a step (``inputs(t, x)``), the model's own step (``integrate``) if
    it has one, else RK4, substeps below its ``step_limit``; every ``keep``-th output."""
    limit = getattr(model, "step_limit", None)
    n_sub = max(1, math.ceil(h / limit - 1e-9)) if limit else 1
    hh = h / n_sub
    x = [float(v) for v in model.initial_state()]
    t, rows = 0.0, []
    n = int(round(T / h))
    for k in range(n):
        u = inputs(t, x)
        for _ in range(n_sub):
            x = model.integrate(t, x, hh, u) if hasattr(model, "integrate") else M.rk4(model.derivatives, t, x, hh, u)
            t += hh
        if (k + 1) % keep == 0 or k == n - 1:
            rows.append((t, model.output(t, x, u)))
    return rows


def make(key, **changes):
    kind, parameters = M.preset(key)
    return M.KINDS[kind]["class"](**{**parameters, **changes})


def test_every_preset_runs_without_blowing_up():
    for key, (kind, *_rest) in M.PRESETS.items():
        m = make(key)
        u = {"duty": 1.0, "on": 1.0, "frequency": 40.0 if kind == "induction" else (M.PRESETS[key][3].get("resonance", 175.0)),
             "amplitude": 2.0, "voltage": 1.0 if kind == "vibration" else 100.0, "iq_ref": 1.0,
             "a": 0.6, "b": 0.5, "c": 0.4, "vq": 5.0}
        rows = run(m, lambda t, x: u, 0.02, M.MAX_STEP[kind], keep=100)
        assert all(math.isfinite(v) for _, o in rows for v in o.values()), key
        assert set(rows[-1][1]) == set(m.outputs), key


def test_dc_motor_no_load_speed_and_gearbox():
    rows = run(make("dc_385_12v"), lambda t, x: {"duty": 1.0}, 0.4, 2e-5, keep=1000)
    assert 5800 < rows[-1][1]["rpm"] < 6100
    geared = run(make("dc_gearmotor_25mm_12v"), lambda t, x: {"duty": 1.0}, 0.4, 2e-5, keep=1000)[-1][1]
    assert 240 < geared["rpm"] < 270
    # reversing the duty reverses it; a load beyond the stall torque turns it backwards
    back = run(make("dc_385_12v"), lambda t, x: {"duty": -1.0}, 0.4, 2e-5, keep=1000)[-1][1]
    assert back["rpm"] < -5800
    stall = 12.0 / 2.0 * 0.01815
    pushed = run(make("dc_385_12v"), lambda t, x: {"duty": 1.0, "load": 1.5 * stall}, 0.4, 2e-5, keep=1000)[-1][1]
    assert pushed["speed"] < 0
    # dry friction holds it below its torque
    held = run(make("dc_385_12v"), lambda t, x: {"duty": 0.0, "load": 0.8 * 0.005}, 0.1, 2e-5, keep=1000)[-1][1]
    assert abs(held["speed"]) < 1e-3


def test_pmsm_inverter_is_the_dq_model():
    # a modulator making vq = 100 V at the step's middle angle: the same as the dq drive
    dq = run(make("pmsm_servo_400w", drive="dq"), lambda t, x: {"vq": 100.0}, 0.25, 1e-5, keep=25000)[-1][1]
    m = make("pmsm_servo_400w")

    def modulator(t, x):
        va, vb, vc = M.inverse_park(0.0, 100.0, m.p * (x[3] + x[2] * 0.5e-5))
        return {"a": 0.5 + va / 310, "b": 0.5 + vb / 310, "c": 0.5 + vc / 310}
    inv = run(m, modulator, 0.25, 1e-5, keep=25000)[-1][1]
    assert abs(inv["rpm"] - dq["rpm"]) < 0.002 * dq["rpm"]
    # the phase currents are the dq ones turned back
    assert abs(inv["ia"] + inv["ib"] + inv["ic"]) < 1e-9


def test_pmsm_foc_torque_reluctance_and_voltage_limit():
    foc = run(make("pmsm_servo_400w", drive="foc"), lambda t, x: {"iq_ref": 3.0}, 0.005, 1e-5, keep=100)[-1][1]
    assert abs(foc["torque"] - 1.5 * 4 * 0.0557 * 3.0) < 0.01 and foc["saturated"] == 0
    fast = run(make("pmsm_servo_400w", drive="foc"), lambda t, x: {"iq_ref": 3.0}, 0.1, 1e-5, keep=1000)[-1][1]
    assert fast["saturated"] == 1 and abs(fast["speed"] * 4 * 0.0557 - 310 / math.sqrt(3)) < 3   # back-EMF at the limit
    ipm = [run(make("pmsm_ipm_48v_2kw"), lambda t, x, i=i: {"iq_ref": 80.0, "id_ref": i}, 0.002, 1e-5, keep=200)[-1][1]["torque"] for i in (0.0, -40.0)]
    assert ipm[1] > ipm[0] * 1.3                                 # Ld < Lq: negative id adds reluctance torque


def test_bldc_six_step_and_firmware_commutation():
    rows = run(make("bldc_42mm_24v"), lambda t, x: {"duty": 1.0}, 0.4, 5e-6, keep=8000)
    assert 3800 < rows[-1][1]["rpm"] < 3980                      # 24 V / (2 ke) less the friction
    m = make("bldc_42mm_24v", drive="inverter")
    sector_of = {levels: i for i, levels in enumerate(M.HALL)}

    def firmware(t, x):                                          # read the halls, drive the table's pair, float the third
        o = m.output(t, x, {})
        plus, minus = M.SIX_STEP[sector_of[(int(o["hall_u"]), int(o["hall_v"]), int(o["hall_w"]))]]
        u = {"a": 0.0, "b": 0.0, "c": 0.0, "en_a": 0.0, "en_b": 0.0, "en_c": 0.0}
        u["abc"[plus]] = 0.8
        u["en_" + "abc"[plus]] = u["en_" + "abc"[minus]] = 1.0
        return u
    rows = run(m, firmware, 0.3, 5e-6, keep=600)
    assert 2900 < rows[-1][1]["rpm"] < 3200
    assert max(abs(o["ia"] + o["ib"] + o["ic"]) for _, o in rows) < 1e-9
    # reversed duty: backwards
    assert run(make("bldc_42mm_24v"), lambda t, x: {"duty": -0.5}, 0.3, 5e-6, keep=60000)[-1][1]["rpm"] < -1500


def test_induction_motor_on_line_and_v_f():
    m = make("induction_0_75kw_4p_400v")
    idle = run(m, lambda t, x: {"on": 1.0}, 0.8, 2e-5, keep=40000)[-1][1]
    assert 1490 < idle["rpm"] < 1500
    rated = run(m, lambda t, x: {"on": 1.0, "load": 5.0 if t > 0.5 else 0.0}, 1.2, 2e-5, keep=60000)[-1][1]
    assert 0.03 < rated["slip"] < 0.06 and 1.5 < rated["current"] < 2.3
    start = run(m, lambda t, x: {"on": 1.0}, 0.05, 2e-5, keep=1)
    assert max(o["current"] for _, o in start) > 4 * rated["current"]   # the starting current
    vf = make("induction_5_5kw_4p_400v_vf")
    rows = run(vf, lambda t, x: {"frequency": min(25.0, 25.0 * t)}, 2.0, 2e-5, keep=100000)
    assert abs(rows[-1][1]["rpm"] - 750) < 10


def test_vibration_motors():
    erm = run(make("erm_coin_10mm_3v"), lambda t, x: {"duty": 1.0}, 0.3, 2e-5, keep=1000)[-1][1]
    assert 11000 < erm["rpm"] < 13500 and 0.2 < erm["acceleration"] < 0.5
    peak = {}
    for f in (120.0, 175.0, 240.0):
        rows = run(make("lra_coin_175hz"), lambda t, x, f=f: {"amplitude": 2.83, "frequency": f}, 0.12, 2e-5)
        peak[f] = max(abs(o["vibration"]) for _, o in rows[-1000:])
    assert peak[175.0] > 3 * peak[120.0] and peak[175.0] > 3 * peak[240.0]


def test_ultrasonic_motor():
    m = make("usm_60mm_40khz")
    peak = m.peak()
    assert 39.5e3 < peak < 40.2e3                                   # the softened resonance, where the speed peaks
    speed = {f: run(make("usm_60mm_40khz"), lambda t, x, f=f: {"frequency": f}, 0.1, 2e-5, keep=5000)[-1][1]["rpm"]
             for f in (peak + 200, peak + 1000, peak + 3000)}
    assert speed[peak + 200] > speed[peak + 1000] > speed[peak + 3000] > 0
    assert speed[peak + 200] == pytest.approx(150, rel=0.03)
    back = run(make("usm_60mm_40khz"), lambda t, x: {"frequency": 41e3, "direction": -1}, 0.1, 2e-5, keep=5000)[-1][1]["rpm"]
    forth = run(make("usm_60mm_40khz"), lambda t, x: {"frequency": 41e3}, 0.1, 2e-5, keep=5000)[-1][1]["rpm"]
    assert back == pytest.approx(-forth, rel=1e-6)
    held = run(make("usm_60mm_40khz"), lambda t, x: {"load": 0.8}, 0.05, 2e-5, keep=2500)[-1][1]["rpm"]
    slips = run(make("usm_60mm_40khz"), lambda t, x: {"load": 1.2}, 0.05, 2e-5, keep=2500)[-1][1]["rpm"]
    assert abs(held) < 1e-3 and slips < -1


def test_ultrasonic_pull_out_and_hysteresis():
    """Sweeping down past the peak the wave collapses (the pull-out); it comes back only nearer resonance."""
    def sweep(t, x):
        return {"frequency": 41e3 - 5000 * t / 0.15 if t < 0.15 else 36e3 + 5000 * (t - 0.15) / 0.15}
    rows = run(make("usm_60mm_40khz"), sweep, 0.3, 2e-5, keep=50)
    down = next(sweep(t, None)["frequency"] for t, o in rows if 0.01 < t < 0.15 and o["amplitude"] < 0.5)
    up = next(sweep(t, None)["frequency"] for t, o in rows if t > 0.15 and o["amplitude"] > 0.8)
    assert down < up < 40.2e3                                       # it jumps down lower than it jumps back up


def test_ultrasonic_cycles_follow_the_averaged_drive():
    for df in (200.0, 1000.0, 3000.0):
        f = make("usm_60mm_40khz").peak() + df
        averaged = run(make("usm_60mm_40khz"), lambda t, x: {"frequency": f}, 0.03, 1e-4)[-1][1]
        cycles = run(make("usm_60mm_40khz", drive="cycles"), lambda t, x: {"frequency": f, "phase": 90.0}, 0.03, 1e-4)[-1][1]
        assert cycles["rpm"] == pytest.approx(averaged["rpm"], rel=0.03), df
    m = make("usm_60mm_40khz", drive="cycles")
    assert m.step_limit == pytest.approx(1 / (25 * m.fr))
    f = m.peak() + 1000

    def at(phase):
        return run(make("usm_60mm_40khz", drive="cycles"), lambda t, x: {"frequency": f, "phase": phase}, 0.03, 1e-4)[-1][1]["rpm"]
    forth, back, standing = at(90.0), at(-90.0), at(0.0)
    assert back == pytest.approx(-forth, rel=0.01) and abs(standing) < 1e-6
    # the voltages drive: firmware's two bridges as instant voltages, at a step that resolves the drive
    def wave(t, x):
        return {"phase_a": 130 * math.sqrt(2) * math.sin(2 * math.pi * f * t),
                "phase_b": 130 * math.sqrt(2) * math.sin(2 * math.pi * f * t - math.pi / 2)}
    volts = run(make("usm_60mm_40khz", drive="voltages"), wave, 0.03, 1 / (25 * m.fr), keep=1000)[-1][1]["rpm"]
    assert volts == pytest.approx(forth, rel=0.03)
    assert set(M.UltrasonicMotor.port_names({"drive": "voltages"})[0]) == {"phase_a", "phase_b", "load"}


def test_coils_are_stepped_exactly():
    """The vibration motors' coils (L/R of microseconds) at a step 4x their time constant: the same as without L."""
    for key in ("erm_coin_10mm_3v", "erm_cylinder_3v"):
        with_l = run(make(key), lambda t, x: {"duty": 1.0}, 0.3, 2e-5, keep=15000)[-1][1]
        without = run(make(key, inductance=0.0), lambda t, x: {"duty": 1.0}, 0.3, 2e-5, keep=15000)[-1][1]
        assert make(key).l > 0 and with_l["rpm"] == pytest.approx(without["rpm"], rel=1e-3)

    def sine(t, x):
        return {"amplitude": 2.83, "frequency": 175.0}
    with_l = max(abs(o["vibration"]) for _, o in run(make("lra_coin_175hz"), sine, 0.12, 2e-5)[-1000:])
    without = max(abs(o["vibration"]) for _, o in run(make("lra_coin_175hz", inductance=0.0), sine, 0.12, 2e-5)[-1000:])
    assert with_l == pytest.approx(without, rel=0.01)
    # a DC motor at a step 50x its L/R: stable and right
    slow = run(make("dc_coreless_16mm_12v"), lambda t, x: {"duty": 1.0}, 0.3, 1e-3)[-1][1]["rpm"]
    fine = run(make("dc_coreless_16mm_12v"), lambda t, x: {"duty": 1.0}, 0.3, 2e-5, keep=15000)[-1][1]["rpm"]
    assert slow == pytest.approx(fine, rel=1e-3)


@pytest.mark.parametrize("key, operating, load", [("bldc_42mm_24v", 0.5, 0.0), ("bldc_42mm_24v", 0.8, 0.15),
                                                   ("induction_0_75kw_4p_400v", 50.0, 5.0), ("induction_0_18kw_2p_230v", 40.0, 0.2)])
def test_identified_plants_follow_the_full_model(key, operating, load):
    found = M.identify(key, operating, load)
    i = found["identified"]
    assert found["kind"] == "ss" and i["error"] < 0.05 and i["operating"] == operating
    # a fresh check: the full model's mean response to the step against the identified model's
    kind, parameters = M.preset(key)
    if kind == "bldc":
        m, h, settle = M.BLDC(**{**parameters, "drive": "six_step"}), 5e-6, 0.3
        x, cmd, du = m.initial_state(), "duty", i["step"] * m.v
    else:
        m, h, settle = M.InductionMotor(**{**parameters, "drive": "vf"}), 2e-5, 0.05
        x, cmd, du = m.steady_state(operating, load), "frequency", i["step"]
    t = 0.0
    for _ in range(int(settle / h)):
        x = M.rk4(m.derivatives, t, x, h, {cmd: operating, "load": load})
        t += h
    T, speeds = 0.25, []
    for _ in range(int(T / h)):
        x = M.rk4(m.derivatives, t, x, h, {cmd: operating + i["step"], "load": load})
        t += h
        speeds.append(x[3] if kind == "bldc" else x[4])
    final = np.mean(speeds[-len(speeds) // 10:]) - i["speed"]
    lin = _linear_step(found, du, T, 1e-4)
    assert abs(final - lin[-1]) < 0.05 * abs(lin[-1])
    r = ck.analyse({"plant": {"kind": "template", "motor": key, "operating": operating, "load": load}, "sample_time": 1e-3,
                    "controller": {"kind": "pid", "kp": 0.001, "ki": 0.01}})
    assert r["plant"]["identified"]["operating"] == operating


def test_identify_refuses_what_it_cannot():
    with pytest.raises(ValueError):
        M.identify("pmsm_servo_400w")
    with pytest.raises(ValueError):
        M.identify("bldc_42mm_24v", 1.5)
    with pytest.raises(ck.ControlError):
        ck.from_motor("induction_0_75kw_4p_400v", 200.0)


def test_induction_from_nameplate_meets_it():
    p = M.induction_from_nameplate(400, 50, 2, 1433, 5.0, 1.87)
    m = M.InductionMotor(**p)
    x = m.steady_state(50, 5.0)
    assert x[4] * 60 / (2 * math.pi) == pytest.approx(1433, rel=1e-3) and m.steady_current(x) == pytest.approx(1.87, rel=1e-3)
    with pytest.raises(ValueError):
        M.induction_from_nameplate(400, 50, 2, 1600, 5.0, 1.87)


def _linear_step(spec, du, T, h):
    model, _, _ = ck.plant(spec)
    d = ck.c2d(model, h)
    x = np.zeros((model.n, 1))
    out = []
    for _ in range(int(round(T / h))):
        x = d.A @ x + d.B * du
        out.append(float((d.C @ x)[0, 0]))
    return out


@pytest.mark.parametrize("key, make_inputs, du, settle, T, h, tol, shape", [
    # the PMSM with a d current loop holding id at 0, q voltage 40 -> 42 V
    ("pmsm_servo_400w", lambda vq: (lambda t, x, m: {"vd": -m.p * x[2] * m.lq * x[1] - 200 * m.ld * x[0], "vq": vq}), 2.0, 0.3, 0.05, 1e-5, 0.01, 0.1),
])
def test_control_templates_follow_the_motors(key, make_inputs, du, settle, T, h, tol, shape):
    m = make(key, drive="dq") if key.startswith("pmsm") else make(key)
    base = 40.0 if key.startswith("pmsm") else 12.0
    rows = run(m, lambda t, x: (make_inputs(base + du) if t >= settle else make_inputs(base))(t, x, m), settle + T, h, keep=int(1e-3 / h))
    y0 = next(o["speed"] for t, o in rows if t >= settle - 1e-3)
    lin = _linear_step(ck.from_motor(key), du, T, 1e-3)
    model = [o["speed"] - y0 for t, o in rows if t > settle + 1e-9]
    assert abs(model[-1] - lin[-1]) < tol * abs(lin[-1])
    assert max(abs(a - b) for a, b in zip(model, lin)) < shape * abs(lin[-1])


def test_lra_template_is_the_model():
    rows = run(make("lra_x_axis_150hz"), lambda t, x: {"voltage": 0.1}, 0.03, 2e-5, keep=50)
    lin = _linear_step(ck.from_motor("lra_x_axis_150hz"), 0.1, 0.03, 1e-3)
    for (t, o), y in zip(rows, lin):
        assert abs(o["displacement"] / 1000 - y) < 0.02 * max(abs(v) for v in lin)


def test_every_motor_preset_is_a_control_plant():
    for key in M.PRESETS:
        r = ck.analyse({"plant": {"kind": "template", "motor": key}, "sample_time": 1e-4 if M.PRESETS[key][0] != "induction" else 1e-3,
                        "controller": {"kind": "pid", "kp": 0.01, "ki": 0.1}})
        assert r["plant"].get("from") == M.PRESETS[key][1]
        assert ck.measures({"motor": key}) == ("position" if key.startswith("lra") else "speed")


def test_motor_parts_and_reload(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    from embeddyn.mechatronics.gui import parts, document
    lib = {p["id"]: p for p in parts.part_library()}
    for key in M.PRESETS:
        assert f"motor_{key}" in lib
    pmsm = lib["motor_pmsm_ipm_48v_2kw"]
    assert {p["name"] for p in pmsm["ports"] if p["direction"] == "in"} == {"id_ref", "iq_ref", "supply", "load"}
    assert {p["name"] for p in lib["motor_lra_coin_175hz"]["ports"] if p["direction"] == "in"} == {"amplitude", "frequency"}
    assert lib["motor_bldc_42mm_24v"]["template"]["options"]["max_step"] == M.MAX_STEP["bldc"]
    spec = dict(lib["motor_bldc_42mm_24v"]["template"])
    raw = {"name": "m", "signals": {}, "instances": {"motor1": spec}}
    graph = document.graph_from_raw(raw, tmp_path)
    assert graph["nodes"][0]["part"] == "motor_bldc_42mm_24v"


def test_motor_with_encoder_co_simulation(tmp_path, monkeypatch):
    """A BLDC fan at 60 % duty through the orchestrator, an encoder on its shaft: the encoder reads its speed."""
    import subprocess
    import sys
    import csv
    import yaml
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    signal = lambda d, u="": {"domain": d, "unit": u, "initial": 0.0}          # noqa: E731
    project = {"name": "fan", "step_seconds": 0.001, "duration_seconds": 0.6,
               "signals": {"duty": signal("electrical"), "fan.angle": signal("mechanical", "rad"), "fan.rpm": signal("mechanical", "rpm"),
                           "enc.speed": signal("mechanical", "rad/s")},
               "instances": {
                   "src": {"domain": "environment", "model": "embeddyn.mechatronics.gui.sources:FunctionGenerator",
                           "options": {"backend": "python", "max_step": 1e-3, "inputs": {}, "outputs": {"value": "duty"},
                                       "parameters": {"waveform": "dc", "amplitude": 0.6}}},
                   "fan": {"domain": "mechanical", "model": M.model_reference("bldc"),
                           "options": {"backend": "python", "max_step": M.MAX_STEP["bldc"], "inputs": {"duty": "duty"},
                                       "outputs": {"angle": "fan.angle", "rpm": "fan.rpm"}, "parameters": M.preset("bldc_fan_12v")[1]}},
                   "enc": {"domain": "mechanical", "model": "embeddyn.mechatronics.plants:MotorEncoder",
                           "options": {"backend": "python", "max_step": 1e-4, "inputs": {"angle": "fan.angle"},
                                       "outputs": {"speed_estimate": "enc.speed"},
                                       "parameters": {"preset": "incremental_500", "speed_method": "filtered", "tau": 0.02, "period": 0.001}}}}}
    (tmp_path / "p.yaml").write_text(yaml.safe_dump(project, sort_keys=False))
    done = subprocess.run([sys.executable, "-m", "embeddyn", "mechatronics", "run", str(tmp_path / "p.yaml"), "-o", str(tmp_path / "r.csv"),
                           "--output-root", str(tmp_path / "runs")], capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr[-2000:]
    last = list(csv.DictReader(open(tmp_path / "r.csv")))[-1]
    rpm = float(last["fan.rpm"])
    assert 1500 < rpm < 3000
    assert abs(float(last["enc.speed"]) * 60 / (2 * math.pi) - rpm) < 0.03 * rpm


def test_the_adapter_and_the_fmu_use_the_hooks(tmp_path):
    """The python adapter takes the model's own step (``integrate``) and its ``step_limit``; the exported FMU the same."""
    from embeddyn.mechatronics.adapters.python_model import PythonModelAdapter
    usm = PythonModelAdapter("embeddyn.mechatronics.motors:UltrasonicMotor", parameters={"drive": "cycles"},
                             inputs={"frequency": "f", "phase": "ph"}, outputs={"rpm": "rpm"}, max_step=1e-4)
    usm.start({})
    result = usm.step(1e-3, 1e-3, {"f": 40.5e3, "ph": 90.0})
    assert result.diagnostics["substeps"] == math.ceil(1e-3 * 25 * usm.plant.fr)          # the step limit, not max_step
    erm = PythonModelAdapter("embeddyn.mechatronics.motors:VibrationMotor", parameters=M.preset("erm_coin_10mm_3v")[1],
                             inputs={"duty": "d"}, outputs={"rpm": "rpm"}, max_step=1e-3)   # 50x the coil's L/R
    erm.start({})
    t, rpm = 0.0, 0.0
    for _ in range(300):
        t += 1e-3
        rpm = erm.step(t, 1e-3, {"d": 1.0}).outputs["rpm"]
    assert rpm == pytest.approx(12382, rel=0.01)
    pytest.importorskip("pythonfmu3")
    pytest.importorskip("fmpy")
    from embeddyn.mechatronics.adapters.fmu import FmuAdapter
    from embeddyn.mechatronics.fmi_export import export_plant
    fmu = export_plant("embeddyn.mechatronics.motors:VibrationMotor", tmp_path, parameters=M.preset("erm_coin_10mm_3v")[1], max_step=1e-3,
                       input_start={"supply": 3.0})          # an FMU's inputs are all there: the supply's start
    adapter = FmuAdapter(str(fmu), inputs={"duty": "d"}, outputs={"rpm": "rpm"})
    adapter.start({})
    t = 0.0
    for _ in range(300):
        t += 1e-3
        out = adapter.step(t, 1e-3, {"d": 1.0}).outputs["rpm"]
    adapter.stop()
    assert out == pytest.approx(rpm, rel=1e-9)


MOTOR_DOCS = {
    "bldc": dict(voltage=24, no_load_speed=3900, stall_effort=2.3, stall_current=40, inertia=2.4e-5, friction=2e-5, motor={"pole_pairs": 4}),
    "pmsm": dict(voltage=310, no_load_speed=4500, stall_current=12, inertia=3.7e-5, friction=1e-4, motor={"pole_pairs": 4, "resistance": 0.9, "inductance": 3.2e-3}),
    "induction": dict(voltage=400, no_load_speed=1433, stall_effort=5.0, stall_current=1.87, inertia=0.0025, friction=0.002, motor={"pole_pairs": 2, "frequency": 50}),
    "erm": dict(voltage=3, no_load_speed=12400, stall_current=0.15, inertia=2e-9, friction=2e-8),
    "lra": dict(type="linear", voltage=2, motor={"acceleration": 1.0}),
    "ultrasonic": dict(voltage=130, no_load_speed=150, stall_effort=1.0, inertia=1e-4, friction=0, motor={"frequency": 40e3}),
}


@pytest.mark.parametrize("mode", list(MOTOR_DOCS))
def test_the_actuator_designer_makes_motors_from_datasheets(mode):
    from embeddyn.mechatronics.boardkit import actuators as A
    doc = {"id": f"my_{mode}", "name": mode, "drive": {"kind": "dc_motor"}, "motion": {"type": "rotary", "mode": mode, **MOTOR_DOCS[mode]}}
    r = A.preview(doc)
    assert not [f for f in r["findings"] if f["level"] == "error"], r["findings"]
    s, m = r["response"]["summary"], A.normal(doc)["motion"]
    if mode in ("bldc", "erm", "ultrasonic", "pmsm"):           # it reaches its no-load speed (the PMSM's with an overshoot)
        assert s["top_speed"] == pytest.approx(m["no_load_speed"], rel=0.18 if mode == "pmsm" else 0.08)
    if mode == "lra":
        assert s["top_speed"] == pytest.approx(1.0, rel=0.05)       # the datasheet's acceleration, g
    if mode == "induction":
        p = A.motor_model(A.normal(doc))[1]
        x = M.InductionMotor(**p).steady_state(50, 5.0)
        assert x[4] * 60 / (2 * math.pi) == pytest.approx(1433, rel=1e-3)
    assert A.normal(A.normal(doc))["motion"] == A.normal(doc)["motion"]


def test_a_motor_actuator_is_a_schematic_part(tmp_path, monkeypatch):
    from embeddyn.mechatronics.boardkit import actuators as A
    from embeddyn.mechatronics.gui import parts
    monkeypatch.setenv("EMBEDDYN_ACTUATORS_DIR", str(tmp_path))
    A.save({"id": "my_usm", "name": "My USM", "drive": {"kind": "dc_motor"},
            "motion": {"type": "rotary", "mode": "ultrasonic", **MOTOR_DOCS["ultrasonic"]}})
    part = next(p for p in parts.actuator_parts() if p["id"] == "actuatormod_my_usm")
    assert part["template"]["model"] == "embeddyn.mechatronics.motors:UltrasonicMotor"
    assert {p["name"] for p in part["ports"] if p["direction"] == "in"} == {"frequency", "voltage", "direction", "load"}
    assert part["template"]["options"]["actuator"] == "my_usm"
