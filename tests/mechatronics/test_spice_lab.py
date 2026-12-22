"""The LTspice-like analyses against what can be worked out by hand."""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics.adapters.ngspice_shared import NgspiceError, find_library
from embeddyn.mechatronics.importer import spice_lab as lab

try:
    find_library()
    HAVE = True
except (NgspiceError, OSError):
    HAVE = False
needs_ngspice = pytest.mark.skipif(not HAVE, reason="libngspice is not installed")

RC = """* low pass
.param c=100n
V1 in 0 dc 1 ac 1 pulse(0 1 0 1n 1n 5m 10m)
R1 in out 1k
C1 out 0 {c}
.end
"""


def test_numbers():
    assert [lab.number(t) for t in ("4.7k", "10meg", "4k7", "1e-3", "2n2", "3mil")] == pytest.approx([4700, 1e7, 4700, 1e-3, 2.2e-9, 76.2e-6])
    assert lab.number("100nF") == pytest.approx(1e-7)
    with pytest.raises(lab.LabError):
        lab.number("abc")


def test_steps_are_read():
    assert lab.sweeps([".step param r list 1k 2k", ".step temp -40 85 125", ".step dec param c 1n 100n 1", ".step V1 0 1 0.5", ".step NPN 2N2222(BF) 50 150 50", ".step oct param x 1 8 1"]) == [
        ("param", "r", [1000, 2000]), ("temp", "temp", [-40, 85]), ("param", "c", pytest.approx([1e-9, 1e-8, 1e-7])), ("part", "V1", [0, 0.5, 1]), ("model", "2N2222(BF)", [50, 100, 150]), ("param", "x", pytest.approx([1, 2, 4, 8]))]
    with pytest.raises(lab.LabError, match="does not lead"):
        lab.sweeps([".step param r 1 10 -1"])


def test_a_step_changes_only_its_value():
    cards = [".param a=1 r=2k b=3", "R1 a b {r}", "V1 a 0 5 ac 1", "Q1 c b 0 T1", ".model T1 NPN(Bf=100 Is=1f)", "R10 b 0 1k tc=0.1"]
    new = lab.apply(cards, {("param", "r"): 5.0, ("part", "V1"): 2.0, ("model", "T1(BF)"): 50.0, ("part", "R10"): 7.0})
    assert new == [".param r=5.0", ".param a=1 b=3", "R1 a b {r}", "V1 a 0 dc 2.0 ac 1", "Q1 c b 0 T1", ".model T1 NPN(BF=50.0 Is=1f)", "R10 b 0 7.0 tc=0.1"]


def test_what_cannot_work_says_so():
    for analysis, words in ((".tran", "length"), (".ac dec 10 0 1k", "start"), (".dc V1 0 5 1 V2 0 1 1", "step"), (".foo", "not an analysis")):
        with pytest.raises(lab.LabError, match=words):
            lab.run(RC, analysis)
    with pytest.raises(lab.LabError, match="AC value"):
        lab.run(RC.replace("ac 1", ""), ".ac dec 10 1 1k")
    with pytest.raises(lab.LabError, match="AMP, which is not defined"):
        lab.run("*\nX1 a 0 AMP\n.end", ".op")


@needs_ngspice
def test_low_pass_in_ac_steps_and_measures():
    result = lab.run(RC, ".ac dec 100 1 1meg", [".step param c list 100n 10n", ".meas bw WHEN mag(V(out))=0.70710678", ".meas twice PARAM 2*bw", ".meas ph1k FIND ph(V(out)) AT=1k"])
    for step, c in enumerate((100e-9, 10e-9)):
        x, y = result.trace("V(out)/V(in)", step)
        assert np.allclose(y, 1 / (1 + 2j * math.pi * x * 1000 * c), atol=1e-6)
        corner = 1 / (2 * math.pi * 1000 * c)
        assert result.measures[0]["values"][step] == pytest.approx(corner, rel=1e-3)
        assert result.measures[1]["values"][step] == pytest.approx(2 * corner, rel=1e-3)
        assert lab.figures(x, y)["high_3db"] == pytest.approx(corner, rel=1e-3)
        assert result.measures[2]["values"][step] == pytest.approx(-math.degrees(math.atan(1000 / corner)), rel=1e-3)
        # currents in AC: the capacitor's leads its voltage, the parts in series carry the same
        assert np.allclose(result.trace("I(C1)", step)[1], result.trace("V(out)*s*c", step)[1], atol=1e-9)
        assert np.allclose(result.trace("I(R1)", step)[1], -result.trace("I(V1)", step)[1], atol=1e-9)


@needs_ngspice
def test_transient_measures_and_power():
    result = lab.run(RC, ".tran 5m", [".meas tau WHEN V(out)=0.6321206 RISE=1", ".meas rise TRIG V(out)=0.1 RISE=1 TARG V(out)=0.9 RISE=1", ".meas q INTEG I(C1)", ".meas e INTEG P(R1)",
                                      ".meas top MAX V(out)", ".meas late FIND V(out) AT=4m", ".meas never WHEN V(out)=3"])
    by = {m["name"]: m for m in result.measures}
    value = lambda name: by[name]["values"][0]
    assert value("tau") == pytest.approx(1e-4, rel=0.01)
    assert value("rise") == pytest.approx(1e-4 * math.log(9), rel=0.01)
    assert value("q") == pytest.approx(1e-7, rel=0.01)                  # C·V
    assert value("e") == pytest.approx(0.5e-7, rel=0.02)                # as much as the capacitor stores
    assert value("top") == pytest.approx(1, rel=1e-3) and value("late") == pytest.approx(1, rel=1e-3)
    assert value("never") is None and by["never"]["error"] == "never"
    x, _ = result.trace("V(out)")
    assert x[-1] == pytest.approx(5e-3)


@needs_ngspice
def test_operating_point_currents_of_every_pin():
    result = lab.run("""* amplifier
Vcc vcc 0 12
R1 vcc b 100k
R2 b 0 20k
Rc vcc c 4.7k
Re e 0 1k
Q1 c b e T1
X1 c 0 half
.subckt half a k
R1 a m 1meg
R2 m 0 1meg
R3 m k 1meg
.ends
.model T1 NPN(Bf=200 Is=1e-14)
.end""", ".op")
    q = result.summary()["op"]["parts"]["Q1"]["currents"]
    assert q["c"] / q["b"] == pytest.approx(200, rel=0.01)
    assert sum(q.values()) == pytest.approx(0, abs=1e-12)
    assert result.current(0, "Q1", "e")[0] == pytest.approx(-result.current(0, "Re")[0], rel=1e-6)
    # current that leaves a subcircuit through ground inside it is not put on another pin
    v = result.voltage(0, "c")[0]
    assert result.current(0, "X1", "1")[0] == pytest.approx(v / 1.5e6, rel=1e-5)
    assert result.current(0, "X1", "2")[0] == pytest.approx(-v / 3e6, rel=1e-5)
    # what the supply gives is what the parts take
    assert sum(result.power(0, ref)[0] for ref in result.parts) == pytest.approx(0, abs=1e-5)


@needs_ngspice
def test_dc_sweep_temperature_and_transfer():
    diode = "*\nV1 a 0 1\nR1 a k 1k\nD1 k 0 dd\n.model dd D(Is=1n)\n.end"
    result = lab.run(diode, ".dc V1 0 5 0.5", [".step temp list 0 50"])
    assert len(result.x(0)) == 11 and result.x(0)[-1] == pytest.approx(5)
    assert result.trace("V(k)", 0)[1][-1] > result.trace("V(k)", 1)[1][-1] + 0.03, "a diode drops less when warm"
    values = lab.run("*\nV1 a 0 1\nR1 a b 1k\nR2 b 0 3k\n.end", ".tf V(b) V1").summary()["values"][0]
    assert values["transfer_function"] == pytest.approx(0.75, rel=1e-6)
    assert values["v1#input_impedance"] == pytest.approx(4000, rel=1e-6)


@needs_ngspice
def test_noise_of_a_resistor():
    result = lab.run("*\nV1 a 0 0 ac 1\nR1 a b 10k\nR2 b 0 10k\n.end", ".noise V(b) V1 dec 10 1 100k")
    density = math.sqrt(4 * 1.380649e-23 * 300.15 * 5000)
    assert result.trace("V(onoise)")[1] == pytest.approx(density, rel=1e-3)
    shares = dict(result.summary()["noise"][0]["parts"])
    assert shares["R1"] == pytest.approx(density / math.sqrt(2) * math.sqrt(1e5 - 1), rel=1e-2)


@needs_ngspice
def test_spectrum_and_distortion():
    result = lab.run("*\nB1 a 0 V=1*sin(6283.185307*time)+0.1*sin(3*6283.185307*time)\nR1 a 0 1k\n.end", ".tran 0 10m 0 1u", [".four 1k V(a)"])
    four = result.harmonics[0]
    assert four["amplitudes"][0] == pytest.approx(1, rel=1e-3) and four["thd"] == pytest.approx(0.1, rel=1e-2)
    for window in ("none", "hann", "blackman", "flattop"):
        f, a = lab.spectrum(result, "V(a)", window=window)
        assert f[int(np.argmax(a))] == pytest.approx(1000) and a.max() == pytest.approx(1, rel=5e-3)
        assert a[np.argmin(abs(f - 3000))] == pytest.approx(0.1, rel=2e-2)


@needs_ngspice
def test_tolerances_stay_within_the_corners():
    divider = "*\nV1 a 0 10\nR1 a b 1k\nR2 b 0 1k\n.end"
    corners = lab.run(divider, ".op", spread=lab.Spread(worst=True, percent={"R": 5}))
    values = [corners.voltage(i, "b")[0] for i in range(5)]
    assert values[0] == pytest.approx(5, rel=1e-6) and min(values) == pytest.approx(10 * 0.95 / 2) and max(values) == pytest.approx(10 * 1.05 / 2)
    draws = lab.run(divider, ".op", spread=lab.Spread(runs=40, percent={"R": 5, "R1": 0}, seed=3))
    values = [draws.voltage(i, "b")[0] for i in range(41)]
    assert 10 * 0.95 / 1.95 <= min(values) < 4.95 and 5.05 < max(values) <= 10 * 1.05 / 2.05
    again = lab.run(divider, ".op", spread=lab.Spread(runs=40, percent={"R": 5, "R1": 0}, seed=3))
    assert [again.voltage(i, "b")[0] for i in range(41)] == values
    own = lab.run("*\n.param n=0\nV1 a 0 10\nR1 a b {mc(1k, 0.1)}\nR2 b 0 1k\n.end", ".op", [".step param n 1 8 1"])
    assert len({own.voltage(i, "b")[0] for i in range(8)}) == 8


@needs_ngspice
def test_ltspice_ideal_diode_and_a_failing_step():
    result = lab.run("*\nV1 a 0 5\nR1 a k 1k\nD1 k 0 di\n.model di D(Ron=0.1 Roff=1G Vfwd=0.6)\n.end", ".op")
    assert result.voltage(0, "k")[0] == pytest.approx(0.6 + 0.0044 * 0.1, abs=1e-3)
    with pytest.raises(lab.LabError):
        lab.run("*\nV1 a 0 5\nV2 a 0 3\n.end", ".op")


@needs_ngspice
def test_an_oscillator_runs_although_it_has_no_resting_point():
    path = Path(__file__).resolve().parents[2] / "examples/mechatronics/circuits/blinker-555.cir"
    text = re.sub(r"\bexternal\b", "", re.sub(r"\{\{.*?\}\}", "1", path.read_text(encoding="utf-8")))
    result = lab.run(text, ".tran 10m")
    assert len(result.x(0)) > 100 and any("no resting point" in note for note in result.notes)


def test_expressions_refuse_what_they_do_not_know():
    result = lab.Result("tran", ".tran 1", ["a", "+5v"], {}, [{}], [{"time": np.array([0.0, 1.0, 2.0]), "a": np.array([1.0, 2.0, 3.0]), "+5v": np.array([5.0, 5.0, 5.0])}], {}, [])
    value = lambda text: result.trace(text)[1].tolist()
    assert value("V(+5V)-V(a)*2") == [3, 1, -1]
    assert value("-V(a)**2") == [-1, -4, -9]
    assert value("V(a)>1.5 ? 1 : 0") == [0, 1, 1]
    assert value("d(V(a))") == [1, 1, 1] and value("idt(V(a))") == [0, 1.5, 4]
    assert value("max(V(a), 2)+1k") == [1002, 1002, 1003]
    for wrong in ("V(b)", "foo", "V(a)+", "I(R1)", "V(a) 3", "__import__('os')", "freq", "V(a"):
        with pytest.raises(lab.LabError):
            result.trace(wrong)


def test_thinning_keeps_peaks():
    x = np.linspace(0, 1, 100_000)
    y = np.zeros_like(x)
    y[54_321] = 9
    small_x, small_y = lab.thin(x, y, 500)
    assert len(small_x) <= 2000 and small_y.max() == 9
