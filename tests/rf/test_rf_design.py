"""RF circuit design (embeddyn/rf/design): checked against closed formulas, SciPy's filters and a simulation in time."""
import json
import math

import numpy as np
import pytest

pytest.importorskip("scipy")
from scipy import signal  # noqa: E402

from embeddyn.rf.design import amplifier, layout, lines, nonlinear, service, synth, system, tune  # noqa: E402
from embeddyn.rf.design.circuit import Circuit, DesignError, db, measure, touchstone  # noqa: E402
from embeddyn.rf.design.units import like, value, variables_of  # noqa: E402

ROGERS = lines.Substrate(er=3.66, h=0.508e-3, t=35e-6, tand=0.0037)
BOARD = {"er": 3.66, "h": "0.508mm", "t": "35um", "tand": 0.0037}


def circuit(parts, ports=("in", "out"), **more):
    return Circuit({"parts": parts, "ports": [{"node": p} for p in ports], **more})


def part(kind, *nodes, name=None, **values):
    return {"id": name or f"{kind}_{'_'.join(nodes)}", "type": kind, "nodes": list(nodes), **values}


# -- values ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, expected", [("2.2n", 2.2e-9), ("2p2", 2.2e-12), ("4k7", 4700), ("0R5", 0.5), ("0.8 mm", 8e-4), ("10mil", 2.54e-4), ("2.4 GHz", 2.4e9), ("3.3pF", 3.3e-12), (7, 7), ("1e-3", 1e-3)])
def test_values_as_they_are_written(text, expected):
    assert value(text) == pytest.approx(expected)


def test_expressions_and_what_is_refused():
    names = variables_of({"a": {"value": "2n"}, "b": "a*2 + 1n"})
    assert names["b"] == pytest.approx(5e-9)
    for bad in ("__import__('os')", "a.b", "1/0", "zz", "", "9**9**9", True, "nan"):
        with pytest.raises(ValueError):
            value(bad, names)
    assert like(0.0186, "18mm") == "18.6mm" and like(2.2e-9, "3n") == "2.2n"


# -- lines ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("er, u, z, eeff", [(2.2, 1, 93.4, 1.75), (4.3, 2, 48.2, 3.19), (9.8, 1, 48.7, 6.44)])
def test_microstrip_against_a_field_solution(er, u, z, eeff):       # numbers: finite differences in a wide grounded box
    got = lines._microstrip0(u * 1e-3, 1e-3, 0, er)
    assert got == pytest.approx((z, eeff), rel=0.035)


def test_coupled_lines_stripline_and_synthesis():
    even, odd = lines.coupled_microstrip(1e-3, 1e-3, lines.Substrate(er=4.3, h=1e-3, t=0), 1e6)
    assert float(even.z0[0]) == pytest.approx(79.6, rel=0.04) and float(odd.z0[0]) == pytest.approx(61.2, rel=0.02)
    assert lines._stripline0(0.5e-3, 1e-3, 0) == pytest.approx(100.6, rel=0.01)
    for kind in ("microstrip", "stripline", "cpwg"):
        w = lines.width_for(50, kind, ROGERS, 2e9, 0.2e-3)
        got = {"microstrip": lambda: lines.microstrip(w, ROGERS, 2e9), "stripline": lambda: lines.stripline(w, ROGERS, 2e9), "cpwg": lambda: lines.coplanar(w, 0.2e-3, ROGERS, 2e9)}[kind]()
        assert float(got.z0[0]) == pytest.approx(50, abs=1e-6)
    w, s = lines.coupled_for(70, 38, ROGERS, 2.4e9)
    even, odd = lines.coupled_microstrip(w, s, ROGERS, 2.4e9)
    assert (float(even.z0[0]), float(odd.z0[0])) == pytest.approx((70, 38), rel=1e-3)
    with pytest.raises(ValueError):
        lines.width_for(500, "microstrip", ROGERS, 1e9)


def test_coax_and_waveguide():
    assert float(lines.coax(0.9e-3, 2.95e-3, 2.1, 1e9).z0[0]) == pytest.approx(59.96 / math.sqrt(2.1) * math.log(2.95 / 0.9), rel=1e-3)
    guide = lines.waveguide(22.86e-3, 10.16e-3, 10e9)
    assert guide["cutoff_hz"] == pytest.approx(6.557e9, rel=1e-3) and guide["guide_wavelength"] == pytest.approx(39.7e-3, rel=1e-2)
    assert lines.waveguide(22.86e-3, 10.16e-3, 5e9)["guide_wavelength"] is None


# -- the linear simulator -----------------------------------------------------------------------------------------------------
def test_simple_circuits_have_their_textbook_answers():
    r = circuit([part("R", "in", "out", r=100)]).solve([1e9])
    assert r.s[0] == pytest.approx(np.array([[0.5, 0.5], [0.5, 0.5]]), abs=1e-6)
    quarter = circuit([part("TLIN", "in", "out", z=math.sqrt(5000), deg=90, f0="1G")])
    quarter.ports[1] = (quarter.ports[1][0], 100.0)
    s = quarter.solve([1e9, 2e9])
    assert measure(s, "s11_db")[0] < -90 and abs(s.s[1, 0, 0]) == pytest.approx(1 / 3, rel=1e-4)
    line = circuit([part("TLIN", "in", "out", z=50, deg=360, f0="1G")]).solve(np.linspace(0.9e9, 1.1e9, 21))
    assert measure(line, "gd21_ns")[10] == pytest.approx(1.0, rel=1e-6)


def test_noise_follows_friis_and_the_loss_of_a_pad():
    at290 = {"temperature": 16.85}
    pad = circuit([part("ATT", "in", "out", db=6)], **at290).solve([1e9])
    assert measure(pad, "nf_db")[0] == pytest.approx(6, abs=1e-6)
    chain = circuit([part("ATT", "in", "x", db=3), part("AMP", "x", "y", gain=15, nf=2), part("AMP", "y", "out", gain=10, nf=10)], **at290).solve([1e9])
    loss = 10 ** 0.3
    assert measure(chain, "nf_db")[0] == pytest.approx(10 * math.log10(loss + (10 ** 0.2 - 1) * loss + 9 * loss / 10 ** 1.5), abs=1e-3)


S2P = "! a transistor\n# GHz S MA R 50\n1.9 0.6 -165 3.1 62 0.05 40 0.4 -58\n2.1 0.6 -175 2.9 58 0.05 40 0.4 -62\n! noise\n1 1.2 0.5 140 0.2\n3 1.6 0.4 160 0.22\n"


def transistor(text=S2P):
    return circuit([part("SNP", "in", "out", file="q.s2p")], files={"q.s2p": text})


def test_a_file_comes_back_as_it_went_in_with_its_noise():
    r = transistor().solve([1.9e9, 2.0e9, 2.1e9])
    assert abs(r.s[0, 1, 0]) == pytest.approx(3.1) and np.degrees(np.angle(r.s[1, 0, 0])) == pytest.approx(-170)
    noise = r.noise()
    assert noise["fmin_db"][1] == pytest.approx(10 * math.log10((10 ** 0.12 + 10 ** 0.16) / 2), abs=1e-6) and noise["rn"][1] == pytest.approx(10.5)
    assert abs(noise["gopt"][1]) == pytest.approx(0.45, abs=1e-6)
    again = transistor(touchstone(r)).solve([2.0e9])
    assert again.s[0] == pytest.approx(r.s[1], abs=1e-6)
    assert any("no noise data" in w for w in again.warnings)


def test_three_port_files_are_read_row_by_row():
    amp = circuit([part("AMP", "a", "b", gain=6, iso=60), part("R", "b", "c", r=30)], ports=("a", "b", "c"))
    r = amp.solve([1e9])
    back = circuit([part("SNP", "a", "b", "c", file="x.s3p")], ports=("a", "b", "c"), files={"x.s3p": touchstone(r)}).solve([1e9])
    assert back.s[0] == pytest.approx(r.s[0], abs=1e-6) and abs(back.s[0, 1, 0]) > 10 * abs(back.s[0, 0, 1])


@pytest.mark.parametrize("design, says", [
    ({"parts": [{"id": "X", "type": "Q", "nodes": ["a"]}]}, "no part of type"),
    ({"parts": [{"id": "R1", "type": "R", "nodes": ["a"]}]}, "needs 2 nodes"),
    ({"parts": [{"id": "C1", "type": "C", "nodes": ["a", "0"], "c": "0"}]}, "above 0"),
    ({"parts": [{"id": "C1", "type": "C", "nodes": ["a", "0"], "c": "zz"}]}, "C1, Capacitance"),
    ({"parts": [{"id": "R1", "type": "R", "nodes": ["a", "0"]}, {"id": "R1", "type": "R", "nodes": ["a", "0"]}]}, "two parts"),
    ({"parts": [{"id": "R1", "type": "R", "nodes": ["a", "0"]}], "ports": [{"node": "b"}]}, "port 1"),
])
def test_what_is_wrong_is_said(design, says):
    with pytest.raises(DesignError, match=says):
        Circuit(design)


# -- synthesis -----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("band", synth.BANDS)
@pytest.mark.parametrize("shape", ["butterworth", "chebyshev", "bessel"])
@pytest.mark.parametrize("first", ["shunt", "series"])
def test_lumped_filters_have_the_response_of_their_polynomials(band, shape, first):
    for n in (2, 5):
        made = synth.lumped_filter(band, shape, n, 1e9, 2e9, ripple=0.5, first=first)
        f = np.array([0.5e9, 0.9e9, 1.2e9, 1.45e9, 1.9e9, 3e9])
        s21 = np.abs(Circuit(made).solve(f, noise=False).s[:, 1, 0])
        edge = 2 * np.pi * (np.array([1e9, 2e9]) if band.startswith("band") else 1e9)
        kind = {"lowpass": "low", "highpass": "high"}.get(band, band)
        b, a = {"butterworth": lambda: signal.butter(n, edge, kind, analog=True), "chebyshev": lambda: signal.cheby1(n, 0.5, edge, kind, analog=True),
                "bessel": lambda: signal.bessel(n, edge, kind, analog=True, norm="mag")}[shape]()
        assert s21 == pytest.approx(np.abs(signal.freqs(b, a, 2 * np.pi * f)[1]), abs=2e-4), n


@pytest.mark.parametrize("n", [3, 5, 7])
def test_elliptic_ladders(n):
    made = synth.lumped_filter("lowpass", "elliptic", n, 1e9, ripple=0.5, stop=40)
    f = np.array([0.3e9, 0.9e9, 1e9, 1.5e9, 2e9, 5e9])
    b, a = signal.ellip(n, 0.5, 40, 2 * np.pi * 1e9, analog=True)
    assert np.abs(Circuit(made).solve(f, noise=False).s[:, 1, 0]) == pytest.approx(np.abs(signal.freqs(b, a, 2 * np.pi * f)[1]), abs=2e-4)


def test_line_filters():
    ideal = Circuit(synth.coupled_bandpass("chebyshev", 3, 2.3e9, 2.5e9, None)).solve([2.1e9, 2.3e9, 2.4e9, 2.5e9, 2.7e9], noise=False)
    assert measure(ideal, "s21_db") == pytest.approx([-23.8, -0.1, 0, -0.1, -23.8], abs=0.2)
    real = Circuit({**synth.coupled_bandpass("chebyshev", 3, 2.3e9, 2.5e9, ROGERS), "substrate": BOARD}).solve([2.1e9, 2.4e9, 2.7e9], noise=False)
    a, b, c = measure(real, "s21_db")
    assert a < -20 and b > -2 and c < -18
    steps = Circuit({**synth.stepped_lowpass("butterworth", 5, 2.5e9, ROGERS), "substrate": BOARD}).solve([1e9, 2.5e9, 4e9], noise=False)
    assert measure(steps, "s21_db") == pytest.approx([0, -3, -17], abs=1.2)


@pytest.mark.parametrize("zs, zl", [(50, 200 - 100j), (50, 10 + 5j), (20 + 10j, 75 - 30j), (50, 100), (10, 1000 + 1j)])
def test_every_matching_network_matches(zs, zl):
    found = synth.match(complex(zs), complex(zl), 1e9, q=4)
    assert len(found) >= 2
    for m in found:
        z = synth._input(m["parts"], complex(zl), 1e9)
        assert abs((z - np.conj(zs)) / (z + zs)) < 0.05, m["name"]
    assert len(synth.match(50, 50, 1e9)) == 1


def test_passives_and_transformer():
    s = {k: Circuit(synth.passive(k, value=10)).solve([1e9], noise=False).s[0] for k in ("wilkinson", "branchline", "ratrace", "coupler", "pi_pad", "t_pad")}
    half = -10 * math.log10(2)
    assert db(s["wilkinson"][1, 0]) == pytest.approx(half, abs=1e-3) and db(s["wilkinson"][2, 1]) < -80
    assert db(s["branchline"][2, 0]) == pytest.approx(half, abs=1e-3) and np.degrees(np.angle(s["branchline"][1, 0] / s["branchline"][2, 0])) == pytest.approx(90, abs=0.01)
    assert abs(np.degrees(np.angle(s["ratrace"][1, 3] / s["ratrace"][2, 3]))) == pytest.approx(180, abs=0.01) and db(s["ratrace"][3, 0]) < -80
    assert db(s["coupler"][2, 0]) == pytest.approx(-10, abs=1e-3) and db(s["coupler"][3, 0]) < -80
    assert db(s["pi_pad"][1, 0]) == pytest.approx(-10, abs=1e-3) and db(s["t_pad"][0, 0]) < -80
    wide = Circuit(synth.transformer(50, 100, 1e9, 3, 0.05)).solve(np.linspace(0.5e9, 1.5e9, 101), noise=False)
    assert np.abs(wide.s[:, 0, 0]).max() == pytest.approx(0.05, abs=0.004)


# -- amplifiers -------------------------------------------------------------------------------------------------------------------
def test_circles_hold_what_they_say():
    r = transistor().solve([2.0e9])
    c = amplifier.circles(r, 2e9)
    s = r.s[0]

    def gain(gs):
        out = s[1, 1] + s[0, 1] * s[1, 0] * gs / (1 - s[0, 0] * gs)
        return 10 * math.log10((1 - abs(gs) ** 2) * abs(s[1, 0]) ** 2 / (abs(1 - s[0, 0] * gs) ** 2 * (1 - abs(out) ** 2)))

    assert c["stable"] and gain(complex(*c["match"]["source"])) == pytest.approx(c["gmax_db"], abs=1e-6)
    around = [np.exp(1j * a) for a in (0.0, 1.0, 2.5, 4.0)]
    for circle in c["gain"]:
        assert [gain(complex(*circle["c"]) + circle["r"] * e) for e in around] == pytest.approx([circle["db"]] * 4, abs=0.01)
    fmin, gopt = 10 ** (c["fmin_db"] / 10), complex(*c["gopt"])
    for circle in c["noise"]:
        points = [complex(*circle["c"]) + circle["r"] * e for e in around]
        assert [10 * math.log10(fmin + 4 * c["rn"] / 50 * abs(g - gopt) ** 2 / ((1 - abs(g) ** 2) * abs(1 + gopt) ** 2)) for g in points] == pytest.approx([circle["db"]] * 4, abs=0.01)


def test_the_stability_circle_is_the_border():
    c = circuit([part("SNP", "in", "out", file="q.s2p")], files={"q.s2p": "# GHz S MA R 50\n1 0.95 -60 6 120 0.12 50 0.7 -40\n2 0.95 -60 6 120 0.12 50 0.7 -40\n"}).solve([1.5e9])
    out, s = amplifier.circles(c, 1.5e9), c.s[0]
    assert not out["stable"] and out["mu"] < 1 and "match" not in out
    load = out["stability"]["load"]
    for a in (0.3, 2.0, 4.4):
        gl = complex(*load["c"]) + load["r"] * np.exp(1j * a)
        assert abs(s[0, 0] + s[0, 1] * s[1, 0] * gl / (1 - s[1, 1] * gl)) == pytest.approx(1, abs=1e-6)
    inside = abs(complex(*load["c"])) < load["r"]
    assert load["stable_inside"] == (inside == (abs(s[0, 0]) < 1))


def test_matching_both_sides_reaches_the_highest_gain():
    """The page's "Match port" on both ports: networks from the circles, put in front of the transistor."""
    best = amplifier.circles(transistor().solve([2e9]), 2e9)
    parts = [part("SNP", "a", "b", file="q.s2p")]
    for side, node, port in (("zs", "a", "in"), ("zl", "b", "out")):
        net = synth.match(50, complex(*best["match"][side]).conjugate(), 2e9)[0]["parts"]
        parts += [{**p, "id": side + p["id"], "nodes": [{"in": port, "out": node}.get(n, n) for n in p["nodes"]]} for p in net]
    r = circuit(parts, files={"q.s2p": S2P}).solve([2e9])
    assert measure(r, "s21_db")[0] == pytest.approx(best["gmax_db"], abs=0.01) and measure(r, "s11_db")[0] < -35 and measure(r, "s22_db")[0] < -35


# -- harmonic balance -------------------------------------------------------------------------------------------------------------------
def example(name):
    import yaml
    from pathlib import Path
    return yaml.safe_load((Path(service.__file__).parent / "examples" / f"{name}.rf.yaml").read_text(encoding="utf-8"))


def test_a_diode_circuit_against_a_simulation_in_time():
    from scipy.integrate import solve_ivp
    d = {"is": 5e-9, "n": 1.05, "cj": 0.18e-12, "vj": 0.35, "m": 0.5, "tt": 0}
    c = circuit([part("D", "a", "out", **d), part("R", "in", "a", r=1), part("C", "out", "0", c="2p")], temperature=26.85)
    w = nonlinear.Balance(c, [1e9], 20).solve([{"port": 0, "tone": 0, "dbm": 10}])
    vt, amp, om = 1.380649e-23 * 300 / 1.602176634e-19, math.sqrt(8 * 50 * 0.01), 2 * math.pi * 1e9

    def rate(t, y):                                                    # nodes a and out
        v = y[0] - y[1]
        i = d["is"] * (math.exp(min(v / (1.05 * vt), 60)) - 1)
        cj = d["cj"] * ((1 - v / 0.35) ** -0.5 if v < 0.175 else 2 ** 1.5 * (0.25 + 0.5 * v / 0.35))
        ia = (amp * math.cos(om * t) - y[0]) / 51
        dv = (ia - i) / cj                                               # current through the junction's capacitance
        dout = (ia - y[1] / 50) / 2e-12
        return [dv + dout, dout]

    t = np.linspace(20e-9, 21e-9, 257)[:-1]
    got = solve_ivp(rate, (0, 21e-9), [0, 0], method="LSODA", t_eval=t, rtol=1e-8, atol=1e-11, max_step=5e-12)
    out = np.fft.rfft(got.y[1]) / len(t)
    k = c.index["out"]
    assert w.v[0, k].real == pytest.approx(out[0].real, rel=3e-3)
    for harmonic in (1, 2, 3):
        assert abs(w.v[harmonic, k]) == pytest.approx(2 * abs(out[harmonic]), rel=0.01)


def test_small_signals_agree_with_the_linear_simulator_and_im3_rises_three_for_one():
    c = Circuit(example("power_amplifier_1ghz"))
    linear = measure(c.solve([1e9]), "s21_db")[0]
    sweep = nonlinear.power_sweep(c, 1e9, [-50, -40, 0, 5, 10], 7)
    assert sweep["gain"] == pytest.approx(linear, abs=1e-3) and sweep["p1db"] is not None
    a, b = (nonlinear.two_tone(c, 1e9, 1.001e9, p) for p in (-40, -30))
    assert b["im3_high_dbm"] - a["im3_high_dbm"] == pytest.approx(30, abs=0.3) and a["oip3"] == pytest.approx(b["oip3"], abs=0.2)


def test_energy_is_kept():
    """What the supplies and the source put in comes out at the load or stays in the parts as heat."""
    c = Circuit(example("power_amplifier_1ghz"))
    w = nonlinear.Balance(c, [1e9], 9).solve([{"port": 0, "tone": 0, "dbm": 10}])
    dc, rf_in, out = sum(s["w"] for s in w.supply().values()), w.delivered(0), w.power(1).sum()
    assert 0 < out < dc + rf_in


def test_load_pull_finds_the_best_load_of_a_linear_source():
    # a weakly driven amplifier: the best load is the conjugate of its output impedance
    c = Circuit(example("power_amplifier_1ghz"))
    r = nonlinear.load_pull(c, 1e9, -30, 3, rings=25, radius=0.96)
    s22 = c.solve([1e9]).s[0, 1, 1]
    s = c.solve([1e9]).s[0]
    best = complex(*r["best"]["pout"]["gamma"])
    gain = lambda g: (1 - abs(g) ** 2) / abs(1 - s22 * g) ** 2                       # noqa: E731
    assert r["best"]["pout"]["value"] + 30 == pytest.approx(10 * math.log10(gain(best) * abs(s[1, 0]) ** 2), abs=0.01)
    assert abs(best - np.conj(s22)) < 0.12 and r["failed"] == 0 and r["contours"]["pout"][0]["lines"]


def test_mixer_and_its_ports():
    r = service.act("mixer", example("diode_mixer"), {"lo": "2.3G", "rf": "2.4G", "lo_dbm": 10, "rf_dbm": -30})
    weaker = service.act("mixer", example("diode_mixer"), {"lo": "2.3G", "rf": "2.4G", "lo_dbm": 10, "rf_dbm": -50})
    assert -16 < r["gain_down"] < -4 and r["gain_down"] == pytest.approx(weaker["gain_down"], abs=0.02)
    with pytest.raises(DesignError, match="three ports"):
        service.act("mixer", example("power_amplifier_1ghz"), {"lo": "1G", "rf": "1.1G"})


# -- goals ------------------------------------------------------------------------------------------------------------------------------------
def test_the_optimizer_meets_the_goals_with_room_and_the_yield_shows_it():
    design = example("lowpass_1ghz")
    before = service.act("yield", design, {"runs": 100})
    got = service.act("optimise", design)
    after = tune.apply(design, got["variables"])
    assert all(g["met"] for g in got["goals"]) and got["margin"] > 0
    assert service.act("yield", after, {"runs": 100})["yield"] > max(before["yield"], 0.9)
    for name, v in got["variables"].items():
        assert value(design["variables"][name]["min"]) <= value(v) <= value(design["variables"][name]["max"])


def test_yield_and_sensitivity_need_something_to_vary():
    pad = {"parts": synth.passive("pi_pad", value=10)["parts"], "ports": [{"node": "in"}, {"node": "out"}]}
    with pytest.raises(DesignError, match="nothing varies"):
        service.act("yield", pad)
    rows = service.act("sensitivity", pad, {"measure": "s21_db", "f": "1G"})["rows"]
    assert rows[0]["part"] == "R2" and rows[0]["change"] < 0


# -- systems ------------------------------------------------------------------------------------------------------------------------------------
def test_the_budget_follows_friis():
    r = system.budget({"pin": -90, "bw": "1M", "snr": 10, "stages": [{"name": "filter", "gain": -2}, {"name": "LNA", "gain": 15, "nf": 1, "oip3": 20, "op1db": 8}, {"name": "mixer", "gain": -7, "nf": 7, "oip3": 10}]})
    f = 10 ** 0.2 + (10 ** 0.1 - 1) * 10 ** 0.2 + (10 ** 0.7 - 1) * 10 ** 0.2 / 10 ** 1.5
    assert r["nf"] == pytest.approx(10 * math.log10(f)) and r["gain"] == pytest.approx(6)
    assert r["noise_floor"] == pytest.approx(-113.975 + r["nf"], abs=0.01) and r["sensitivity"] == pytest.approx(r["noise_floor"] + 10)
    assert r["ip1db"] == pytest.approx(8 - 15 + 1 + 2)
    assert r["iip3"] == pytest.approx(-10 * math.log10(1 / 10 ** 0.7 + 1 / 10 ** 0.4)) and r["oip3"] == pytest.approx(r["iip3"] + 6)


def test_spurs_link_and_radar():
    r = system.spurs(2.4e9, 2.48e9, 2.26e9, 2.34e9, 139e6, 141e6, 5)
    assert r["products"][0]["wanted"] and any(p["m"] == 2 and p["n"] == -2 for p in r["products"]) and r["image"] == pytest.approx(2.16e9)
    a = system.link({"f": "2.4G", "distance": 100})
    assert a["path_loss"] == pytest.approx(80.05, abs=0.01)
    assert system.link({"f": "2.4G", "distance": a["range"]})["margin"] == pytest.approx(0, abs=1e-6)
    b = system.radar({})
    assert system.radar({"distance": b["range"]})["snr"] == pytest.approx(13)


def test_bit_errors_and_a_clean_amplifier():
    q = system.modulated({"scheme": "qpsk", "snr": 7})
    assert q["ber"] == pytest.approx(0.5 * math.erfc(math.sqrt(10 ** 0.7 / 2)), rel=0.15)
    for scheme in system.CONSTELLATIONS:
        clean = system.modulated({"scheme": scheme, "gain": 10})
        assert clean["errors"] == 0 and clean["gain"] == pytest.approx(10) and clean["evm_percent"] < 0.6, scheme
    soft, hard = (system.modulated({"scheme": "64qam", "pin": p, "gain": 10, "op1db": 14}) for p in (-10, 3))
    assert hard["evm_percent"] > 3 * soft["evm_percent"] and hard["acpr"]["low"] > soft["acpr"]["low"] + 10


def test_phased_array():
    r = system.array({"nx": 8, "element": 0})
    assert r["sidelobe_db"] == pytest.approx(-12.8, abs=0.1) and r["beam_width"] == pytest.approx(12.8, abs=0.2) and not r["grating"]
    # isotropic elements half a wave apart: the directivity is their number (the back half is shut off here, so twice that)
    assert r["directivity_db"] == pytest.approx(10 * math.log10(16), abs=0.05)
    steered = system.array({"nx": 16, "theta": 30, "taper": "chebyshev", "sidelobe": 30})
    assert steered["peak_theta"] == pytest.approx(30, abs=0.3) and steered["sidelobe_db"] == pytest.approx(-30, abs=1)
    assert system.array({"dx": 1, "theta": 20})["grating"][0]["theta"] == pytest.approx(41.1, abs=0.1)


# -- layout and files -----------------------------------------------------------------------------------------------------------------------------
def test_the_copper_has_the_sizes_of_the_schematic():
    shape = layout.build(Circuit(example("stub_bandstop")))
    assert shape["notes"] == [] and len(shape["shapes"]) == 7
    assert shape["ports"][1]["x"] == pytest.approx(53.2e-3) and shape["ports"][1]["y"] == pytest.approx(0, abs=1e-9)
    stub = next(s for s in shape["shapes"] if s["part"] == "ST2")["points"]
    assert max(y for _, y in stub) - min(y for _, y in stub) == pytest.approx(18.6e-3) and max(x for x, _ in stub) - min(x for x, _ in stub) == pytest.approx(0.7e-3)


def test_a_loop_is_reported():
    ring = synth.passive("branchline", 2.4e9)
    design = {**ring, "parts": synth.to_microstrip(ring["parts"], ROGERS), "substrate": BOARD}
    assert any("closes a loop" in n for n in layout.build(Circuit(design))["notes"])


def test_every_file_can_be_written():
    design = {"id": "band_stop", **example("stub_bandstop")}
    files = {k: service.act("export", design, {"format": k}) for k in ("touchstone", "spice", "kicad", "dxf", "gerber", "drill", "openems")}
    assert files["touchstone"]["file"] == "band_stop.s2p" and files["kicad"]["file"] == "band_stop.kicad_mod"
    kicad = files["kicad"]["text"]
    assert kicad.count("(") == kicad.count(")") and kicad.count("fp_poly") == 14 and '(pad "2"' in kicad
    assert files["gerber"]["text"].count("G36*") == 7 and files["gerber"]["text"].rstrip().endswith("M02*")
    assert "ENTITIES" in files["dxf"]["text"] and "TTL1 a 0 b 0" in files["spice"]["text"]
    compile(files["openems"]["text"], "openems.py", "exec")
    with pytest.raises(DesignError, match="copper only"):
        service.act("export", example("lna_2g4") | {"parts": [*example("lna_2g4")["parts"], part("MLIN", "out", "x", w="1mm", l="1mm")]}, {"format": "openems"})


@pytest.mark.parametrize("name", ["lowpass_1ghz", "lna_2g4", "power_amplifier_1ghz", "diode_mixer", "stub_bandstop"])
def test_the_examples_run_and_fit_into_json(name):
    out = service.simulate(example(name), 2.4e9)
    json.dumps(out, allow_nan=False)
    assert not out["warnings"] and len(out["f"]) > 100


def test_the_lab_keeps_designs(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui import rfdesign
    monkeypatch.setenv("EMBEDDYN_RF_DIR", str(tmp_path / "rf"))
    names = {d["id"]: d for d in rfdesign.status()["designs"]}
    assert "lna_2g4" in names and not names["lna_2g4"]["mine"]
    doc = rfdesign.open_design("lna_2g4")["doc"]
    doc["variables"]["Lb"]["value"] = "3n"
    assert rfdesign.save({"doc": doc})["id"] == "lna_2g4" and "exists" in rfdesign.save({"doc": doc})
    assert rfdesign.open_design("lna_2g4")["doc"]["variables"]["Lb"]["value"] == "3n" and rfdesign.open_design("lna_2g4")["mine"]
    rfdesign.delete({"id": "lna_2g4"})
    assert rfdesign.open_design("lna_2g4")["doc"]["variables"]["Lb"]["value"] == "2.7n"
    with pytest.raises(ValueError, match="comes with embeddyn"):
        rfdesign.delete({"id": "lna_2g4"})
    for bad in ("../x", "A b", ""):
        with pytest.raises(ValueError):
            rfdesign.save({"doc": {**doc, "id": bad}})


def test_a_warmer_board_loses_more_in_its_copper():
    import yaml
    from pathlib import Path
    from embeddyn.rf.design import circuit
    text = (Path(circuit.__file__).parent / "examples" / "stub_bandstop.rf.yaml").read_text(encoding="utf-8")
    loss = {}
    for t in (None, 25, 125):
        doc = yaml.safe_load(text) | ({} if t is None else {"temperature": t})
        c = circuit.Circuit(doc)
        loss[t] = -float(circuit.measure(c.solve([1.3e9], noise=False), "s21_db")[0])
    assert loss[None] == loss[25] < loss[125] < 1.5 * loss[25]
    with pytest.raises(circuit.DesignError, match="temperature"):
        circuit.Circuit(yaml.safe_load(text) | {"temperature": -300})
