"""The cooling of a laptop: fan laws, fins, heat, the quietest speeds, and the simulator in steps."""
from __future__ import annotations

import json
import math

import pytest

from embeddyn.mechatronics import cooling
from embeddyn.mechatronics.cooling import Cooling, Fan, Fins, Laptop

FAN = Fan(rpm=4000.0, points=((0.0, 1.4e-3, 0.5), (2.0, 1.2e-3, 0.45), (100.0, 4.0e-4, 0.3)), dba=37.0, dba_m=0.67, blades=66)


def laptop(**more: float) -> Laptop:
    return Laptop(left=FAN, right=FAN, **more)


def test_a_fan_between_its_runs() -> None:
    assert FAN.at(0.0) == (1.4e-3, 0.5) and FAN.at(2.0) == pytest.approx((1.2e-3, 0.45)) and FAN.at(1e6) == (4.0e-4, 0.3)
    flows = [FAN.at(loss)[0] for loss in (0.0, 1.0, 2.0, 5.0, 50.0, 100.0)]
    assert flows == sorted(flows, reverse=True) and len(set(flows)) == len(flows)


def test_fan_laws() -> None:
    m = laptop(grille_loss=0.4)
    (q1, p1), (q2, p2) = m.air(2000.0, FAN), m.air(4000.0, FAN)
    assert q2 == pytest.approx(2 * q1) and p2 == pytest.approx(8 * p1)
    assert FAN.noise(2000.0) == pytest.approx(37.0 - 50.0 * math.log10(2.0))
    assert FAN.noise(4000.0, 0.335) == pytest.approx(37.0 + 20.0 * math.log10(2.0))
    assert m.noise(4000.0, 4000.0) == pytest.approx(37.0 + 10.0 * math.log10(2.0))
    assert m.noise(4000.0, 0.0) == pytest.approx(37.0)


def test_a_fan_without_noise_or_order_is_refused() -> None:
    with pytest.raises(ValueError, match="no noise"):
        Fan(rpm=4000.0, points=FAN.points).noise(4000.0)
    with pytest.raises(ValueError, match="least loss"):
        Fan(rpm=4000.0, points=tuple(reversed(FAN.points)))


def test_fins_give_less_and_less_for_more_air() -> None:
    fins = Fins()
    a, b, c = (fins.conductance(q) for q in (3e-4, 6e-4, 9e-4))
    assert a < b < c and b - a > c - b
    assert c < 0.05 + cooling.AIR_DENSITY * cooling.AIR_HEAT * 9e-4       # never warmer air than the fins


def test_steady_is_where_the_run_settles_and_the_heat_balances() -> None:
    m = laptop(grille_loss=0.4)
    s = cooling.steady(m, 30.0, 40.0, 22.0, 3000.0, 2500.0)
    t = [60.0] * 5
    for _ in range(40000):
        rates, out = cooling.heat_flows(m, t, 30.0, 40.0, 22.0, (3000.0, 2500.0))
        t = [x + 0.2 * r for x, r in zip(t, rates)]
    left, right = t[3], t[4]
    assert t[:3] == pytest.approx([s["cpu"], s["gpu"], s["pipes"]], abs=0.05) and out == pytest.approx(70.0, abs=0.05)
    assert left < right                                                     # its fan is faster


def test_quietest_is_as_warm_as_allowed_and_uses_both_fans_alike() -> None:
    m = laptop(grille_loss=0.4)
    limit = cooling.steady(m, 30.0, 40.0, 22.0, 2500.0, 2500.0)["cpu"]
    q = cooling.quietest(m, 30.0, 40.0, 22.0, limit, 200.0)
    assert q is not None and q["cpu"] <= limit + 1e-6
    assert q["left"] == pytest.approx(2500.0, abs=60.0) and q["right"] == pytest.approx(2500.0, abs=60.0)
    apart = cooling.quietest(m, 30.0, 40.0, 22.0, limit, 200.0, apart=200.0)
    assert apart is not None and abs(apart["left"] - apart["right"]) >= 199.0 and 0.0 <= apart["noise"] - q["noise"] < 0.3
    assert cooling.quietest(m, 300.0, 40.0, 22.0, limit, 200.0) is None


def test_covering_the_grille_costs_flow() -> None:
    assert laptop(grille_loss=0.4, blocked=0.5).air(4000.0, FAN)[0] < laptop(grille_loss=0.4).air(4000.0, FAN)[0]


def test_the_simulator_turns_its_fans_and_goes_on_from_a_checkpoint(tmp_path) -> None:
    fan = {"rpm": 4000, "points": [list(p) for p in FAN.points], "dba": 37.0, "blades": 66}
    (tmp_path / "laptop.json").write_text(json.dumps({"fans": {"a": fan}, "left": "a", "right": "a", "numbers": {"grille_loss": 0.4}}))
    values = {"cpu_power": 45.0, "gpu_power": 40.0, "room": 22.0, "left_duty": 0.8, "right_duty": 0.4, "blocked": 0.0}

    def new() -> Cooling:
        c = Cooling()
        c.folder = tmp_path
        c.start(values)
        return c
    a = new()
    out = {}
    for k in range(500):
        out = a.step(k * 0.02, (k + 1) * 0.02, values)
    assert set(out) == set(Cooling.outputs) == set(Cooling.units) - set(Cooling.inputs)
    assert out["left_rpm"] > 1.5 * out["right_rpm"] > 0.0 and out["cpu_temperature"] > 25.0 and out["power"] > 0.0
    # The pulses are two a turn, also over the counter's end.
    before = out["left_pulses"]
    b = new()
    b.load(json.loads(json.dumps(a.save())))
    first, second = a.step(10.0, 11.0, values), b.step(10.0, 11.0, values)
    assert first == second
    assert (first["left_pulses"] - before) % 65536 == pytest.approx(first["left_rpm"] / 60.0 * 2, abs=1.5)
    assert first["beat"] == pytest.approx((first["left_rpm"] - first["right_rpm"]) / 60.0 * 66)


def test_unknown_numbers_are_told(tmp_path) -> None:
    path = tmp_path / "laptop.json"
    path.write_text(json.dumps({"fans": {"a": {"rpm": 1, "points": [[0, 2, 1], [1, 1, 1]]}}, "left": "a", "right": "a", "numbers": {"gril": 1}}))
    with pytest.raises(ValueError, match="gril"):
        cooling.read_laptop(path)


def test_fan_from_runs_reads_only_finished_runs(tmp_path) -> None:
    def run(name: str, flow: float, sound: bool) -> None:
        folder = tmp_path / "runs" / name
        folder.mkdir(parents=True)
        (folder / "fan_report.json").write_text(json.dumps({
            "planes": [{"name": "outlet", "flow_m3_per_s": flow, "static_pressure_pa": 10.0 / flow * 1e-3}, {"name": "side outlet", "flow_m3_per_s": flow / 2, "static_pressure_pa": 1.0}],
            "true_sound_speed": sound, "microphones": [{"name": "user", "a_weighted_db": 36.5}], "rotor": {"shaft_power_w": 0.3, "rpm": 4000.0}}))
    run("baseline_i0_o0_r4000_k0_h250_flow", 6e-4, False)
    run("baseline_i0_o0_r4000_k100_h250_flow", 2e-4, False)
    run("baseline_i0_o0_r4000_k2_h250_noise", 5e-4, True)
    (tmp_path / "runs" / "baseline_i0_o0_r4000_k15_h250_flow").mkdir()
    fan = cooling.fan_from_dict(cooling.fan_from_runs(tmp_path, "baseline"))
    assert [(p[0], round(p[1], 6)) for p in fan.points] == [(0.0, 9e-4), (100.0, 3e-4)] and fan.dba == 36.5


@pytest.mark.parametrize("celsius", (20.0, 60.0, 95.0))
def test_the_thermistor(celsius: float) -> None:
    volts = cooling.thermistor_volts(celsius)
    ratio = volts / (3.3 - volts)
    assert 1.0 / (1.0 / 298.15 + math.log(ratio) / 3435.0) - 273.15 == pytest.approx(celsius)
