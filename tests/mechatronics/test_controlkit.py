"""The Control workspace: controlkit's maths, the DiscreteController part, the C code and the design files."""
from __future__ import annotations

import math
import shutil
import subprocess

import numpy as np
import pytest

from embeddyn.mechatronics import controlkit as ck
from embeddyn.mechatronics.plants import DiscreteController, StateSpacePlant


def motor():
    model, unit, dead = ck.plant({"template": "dc_motor_speed"})
    return model, ck.c2d(model, 0.01)


def test_tf2ss_and_zoh_of_a_first_order_lag():
    model = ck.tf2ss([2.0], [1.0, 1.0])                  # 2 / (s + 1)
    d = ck.c2d(model, 0.1)
    a = math.exp(-0.1)
    assert d.A[0, 0] == pytest.approx(a)
    assert (d.C @ d.B)[0, 0] == pytest.approx(2 * (1 - a))   # the step's first sample: K (1 - e^-Ts/τ)
    with pytest.raises(ck.ControlError):
        ck.tf2ss([1, 0, 0], [1, 1])                        # not proper


def test_expm_and_tustin_against_closed_forms():
    A = np.array([[0.0, 1.0], [-1.0, 0.0]])               # a rotation
    E = ck.expm(A * 0.7)
    assert np.allclose(E, [[math.cos(0.7), math.sin(0.7)], [-math.sin(0.7), math.cos(0.7)]], atol=1e-12)
    d = ck.c2d(ck.tf2ss([1.0], [1.0, 1.0]), 0.2, "tustin")
    assert d.A[0, 0] == pytest.approx((1 - 0.1) / (1 + 0.1))


def test_scalar_riccati_and_lqr():
    a, q, r = 1.2, 2.0, 0.5
    P = ck.dare(np.array([[a]]), np.array([[1.0]]), np.array([[q]]), np.array([[r]]))[0, 0]
    c = r - a * a * r - q
    assert P == pytest.approx((-c + math.sqrt(c * c + 4 * q * r)) / 2)
    K = ck.lqr(np.array([[a]]), np.array([[1.0]]), np.array([[q]]), np.array([[r]]))
    assert abs(a - K[0, 0]) < 1                            # an unstable plant made stable


def test_pid_is_the_textbook_difference_equation():
    kp, ki, kd, N, Ts = 2.0, 5.0, 0.1, 10.0, 0.01
    c = ck.pid_controller(kp, ki, kd, N, Ts)
    Tf = kd / kp / N
    a = Tf / (Tf + Ts)
    x = np.zeros((2, 1)); integral = 0.0; deriv = 0.0; y_prev = 0.0
    rng = np.random.default_rng(1)
    for k in range(50):
        r, y = rng.normal(), rng.normal()
        e = np.array([[r], [y]])
        u = float((c.C @ x + c.D @ e)[0, 0])
        deriv = a * deriv - kd * (1 - a) / Ts * (y - (y_prev if k else 0.0))
        expected = kp * (r - y) + ki * integral + deriv
        assert u == pytest.approx(expected, abs=1e-9)
        integral += Ts * (r - y)
        y_prev = y
        x = c.A @ x + c.B @ e


@pytest.mark.parametrize("spec", [
    {"kind": "pid", "kp": 20, "ki": 40, "kd": 0.5},
    {"kind": "pid", "tune": "moderate"},
    {"kind": "lqi", "q": [1, 0], "qi": 100, "r": 0.01},
    {"kind": "lqr", "q": [10, 1], "r": 0.1},
    {"kind": "place", "poles": ["-10+5j", "-10-5j"]},
])
def test_designs_settle_on_the_reference(spec):
    r = ck.analyse({"plant": {"template": "dc_motor_speed"}, "sample_time": 0.01, "controller": spec,
                    "test": {"duration": 3, "limits": [-24, 24]}})
    assert r["closed"]["stable"]
    assert abs(r["step"]["metrics"]["steady_error"]) < 0.03
    assert not [f for f in r["findings"] if f["level"] == "error"]


def test_pole_placement_puts_the_poles_there():
    model, d = motor()
    wanted = [complex(np.exp(p * 0.01)) for p in (-10 + 5j, -10 - 5j)]
    K = np.real(ck.place(d.A, d.B, wanted))
    got = np.linalg.eigvals(d.A - d.B @ K)
    assert sorted(got, key=lambda z: z.imag) == pytest.approx(sorted(wanted, key=lambda z: z.imag), abs=1e-9)


def test_gain_margin_is_where_the_loop_goes_unstable():
    model, d = motor()
    c = ck.pid_controller(20, 40, 0.5, 10, 0.01)
    gm = ck.loop(d, c)["gain_margin_db"]
    assert gm is not None and gm > 0
    g = 10 ** (gm / 20)
    edge = ck.Controller(c.A, c.B, c.C * g, c.D * g, c.integrators, c.states, c.Ts, "pid")
    assert max(abs(np.linalg.eigvals(ck.closed_loop(d, edge)))) == pytest.approx(1.0, abs=2e-3)


def test_imc_fit_of_a_first_order_plant():
    fit = ck.fopdt_fit(ck.tf2ss([3.0], [2.0, 1.0]))       # 3 / (2 s + 1)
    assert fit["K"] == pytest.approx(3.0)
    assert fit["tau"] == pytest.approx(2.0, rel=0.03)
    assert fit["theta"] < 0.1


def test_unstable_and_bad_inputs_are_reported():
    r = ck.analyse({"plant": {"template": "first_order"}, "sample_time": 0.1, "controller": {"kind": "pid", "kp": -50}, "test": {"duration": 2}})
    assert not r["closed"]["stable"] and any(f["level"] == "error" for f in r["findings"])
    with pytest.raises(ck.ControlError):
        ck.plant({"kind": "ss", "A": [[0, 1]], "B": [[1]], "C": [[1]]})
    with pytest.raises(ck.ControlError):
        ck.analyse({"plant": {"template": "double_integrator"}, "controller": {"kind": "pid", "tune": "moderate"}})


def test_discrete_controller_part_follows_the_design_with_anti_windup():
    model, d = motor()
    c = ck.design(d, {"kind": "lqi", "q": [1, 0], "qi": 100, "r": 0.01})
    part = DiscreteController(n=c.A.shape[0], a=c.A.ravel().tolist(), b=c.B.ravel().tolist(), c=c.C.ravel().tolist(),
                              d=c.D.ravel().tolist(), period=0.01, minimum=-5, maximum=5, integrators=c.integrators)
    sim = ck.simulate(model, 0.0, c, {"duration": 1.0, "limits": [-5, 5]})
    part.initial_state()
    plant = StateSpacePlant(n=2, a=model.A.ravel().tolist(), b=model.B.ravel().tolist(), c=model.C.ravel().tolist())
    x = np.array(plant.initial_state(), dtype=float)
    fine = ck.c2d(model, 0.001)
    for k, row in enumerate(sim["rows"][:100]):
        y = float((model.C @ x.reshape(-1, 1))[0, 0])
        assert y == pytest.approx(row[2], abs=1e-6)
        part.advance(k * 0.01 - 0.01, k * 0.01, {"reference": row[1], "measured": y})
        assert part.output(0, [], {})["command"] == pytest.approx(row[3], abs=1e-6)
        for _ in range(10):
            x = (fine.A @ x.reshape(-1, 1) + fine.B * part.command).ravel()


@pytest.mark.skipif(shutil.which("gcc") is None, reason="no gcc")
def test_c_code_compiles_and_matches(tmp_path):
    model, d = motor()
    c = ck.design(d, {"kind": "pid", "kp": 2, "ki": 5, "kd": 0.1})
    (tmp_path / "pid.h").write_text(ck.c_code("pid", c, [-1.5, 1.5]))
    (tmp_path / "main.c").write_text('#include <stdio.h>\n#include "pid.h"\nint main(void)\n{\n\tstruct pid s;\n\tfloat r, y;\n\tpid_reset(&s);\n'
                                     '\twhile (scanf("%f %f", &r, &y) == 2)\n\t\tprintf("%.7g\\n", pid_step(&s, r, y));\n\treturn 0;\n}\n')
    subprocess.run(["gcc", "-std=c99", "-Wall", "-Wextra", "-Wpedantic", "-Werror", "-o", str(tmp_path / "pid"), str(tmp_path / "main.c")], check=True)
    rng = np.random.default_rng(2)
    inputs = rng.normal(size=(100, 2)) * [1, 3]
    out = subprocess.run([str(tmp_path / "pid")], input="\n".join(f"{a} {b}" for a, b in inputs), capture_output=True, text=True, check=True).stdout.split()
    part = DiscreteController(n=2, a=c.A.ravel().tolist(), b=c.B.ravel().tolist(), c=c.C.ravel().tolist(), d=c.D.ravel().tolist(),
                              period=0.01, minimum=-1.5, maximum=1.5, integrators=c.integrators)
    part.initial_state()
    for (r, y), got in zip(inputs, out):
        part._sample(r, y)
        assert float(got) == pytest.approx(part.command, abs=1e-4)


def test_design_files_and_schematic_parts(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("EMBEDDYN_CONTROLS_DIR", str(tmp_path / "controls"))
    from embeddyn.mechatronics.gui import control
    examples = {d["id"] for d in control.status()["designs"]}
    assert {"dc_motor_speed_lqi", "heater_pid_imc"} <= examples
    doc = control.open_design("dc_motor_speed_lqi")["doc"]
    with pytest.raises(ValueError):
        control.delete({"id": "dc_motor_speed_lqi"})          # an example stays
    doc.update(id="mine_one", name="Mine")
    saved = control.save({"doc": doc})
    assert (tmp_path / "controls" / "mine_one.control.yaml").is_file() and saved["id"] == "mine_one"
    with pytest.raises(ValueError):
        control.save({"doc": {**doc, "id": "Bad id"}})
    parts = {p["id"]: p for p in control.parts()}
    ctrl, plant = parts["control_mine_one"], parts["controlplant_mine_one"]
    assert [p["name"] for p in ctrl["ports"]] == ["reference", "measured", "command", "error"]
    assert ctrl["template"]["options"]["control"] == "control_mine_one"
    params = ctrl["template"]["options"]["parameters"]
    DiscreteController(**params)                               # the part's parameters make the model
    StateSpacePlant(**plant["template"]["options"]["parameters"])
    code = control.compute({"doc": doc})["code"]
    assert "mine_one_step" in code["c"] and "pub struct MineOne" in code["rust"] and "export class MineOne" in code["typescript"]
    control.delete({"id": "mine_one"})
    assert not (tmp_path / "controls" / "mine_one.control.yaml").exists()


def _reference(c, inputs, lo, hi):
    part = DiscreteController(n=c.A.shape[0], a=c.A.ravel().tolist(), b=c.B.ravel().tolist(), c=c.C.ravel().tolist(),
                              d=c.D.ravel().tolist(), period=c.Ts, minimum=lo, maximum=hi, integrators=c.integrators)
    part.initial_state()
    out = []
    for r, y in inputs:
        part._sample(r, y)
        out.append(part.command)
    return out


@pytest.mark.skipif(shutil.which("rustc") is None, reason="no rustc")
@pytest.mark.parametrize("spec", [{"kind": "pid", "kp": 2, "ki": 5, "kd": 0.1}, {"kind": "lqi", "q": [1, 0], "qi": 100, "r": 0.01}])
def test_rust_code_compiles_and_matches(tmp_path, spec):
    model, d = motor()
    c = ck.design(d, spec)
    (tmp_path / "ctl.rs").write_text(ck.rust_code("speed_loop", c, [-1.5, 1.5]))
    (tmp_path / "main.rs").write_text("#![deny(warnings)]\nmod ctl;\nuse std::io::BufRead;\nfn main() {\n    let mut s = ctl::SpeedLoop::new();\n"
                                      "    for line in std::io::stdin().lock().lines() {\n        let line = line.unwrap();\n"
                                      "        let v: Vec<f32> = line.split_whitespace().map(|t| t.parse().unwrap()).collect();\n"
                                      "        println!(\"{}\", s.step(v[0], v[1]));\n    }\n}\n")
    subprocess.run(["rustc", "--edition", "2021", "-O", "-o", str(tmp_path / "ctl"), str(tmp_path / "main.rs")], check=True, capture_output=True)
    inputs = np.random.default_rng(4).normal(size=(100, 2)) * [1, 3]
    out = subprocess.run([str(tmp_path / "ctl")], input="\n".join(f"{a} {b}" for a, b in inputs), capture_output=True, text=True, check=True).stdout.split()
    assert [float(v) for v in out] == pytest.approx(_reference(c, inputs, -1.5, 1.5), abs=2e-4)


@pytest.mark.skipif(shutil.which("node") is None, reason="no node")
def test_typescript_code_runs_and_matches(tmp_path):
    version = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")
    if int(version[0]) < 23:
        pytest.skip("node runs .ts files from version 23")
    model, d = motor()
    c = ck.design(d, {"kind": "lqi", "q": [1, 0], "qi": 100, "r": 0.01})
    (tmp_path / "ctl.ts").write_text(ck.typescript_code("speed_loop", c, [-1.5, 1.5]))
    inputs = np.random.default_rng(5).normal(size=(100, 2)) * [1, 3]
    (tmp_path / "main.ts").write_text("import { SpeedLoop } from './ctl.ts';\nconst s = new SpeedLoop();\n"
                                      f"const inputs: number[][] = {inputs.tolist()};\n"
                                      "console.log(inputs.map(([r, y]) => s.step(r, y)).join('\\n'));\n")
    out = subprocess.run(["node", str(tmp_path / "main.ts")], capture_output=True, text=True, check=True).stdout.split()
    assert [float(v) for v in out] == pytest.approx(_reference(c, inputs, -1.5, 1.5), abs=1e-9)
