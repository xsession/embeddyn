"""The wire solver against antennas whose numbers are known, and the designer on top of it."""
from __future__ import annotations

import math

import numpy as np
import pytest

from embeddyn.rf.design import ownantenna, service, wires
from embeddyn.rf.design.circuit import DesignError
from embeddyn.rf.design.wires import C0, Mesh, Port, Wire

F = 300e6
LAM = C0 / F


def rod(long, y=0.0, z=0.0, radius=1e-3):
    return Wire((-long / 2 * LAM, y * LAM, z * LAM), (long / 2 * LAM, y * LAM, z * LAM), radius * LAM)


def solve(made, ports=(Port(0),), ground=False, per=40, sigma=0.0):
    return Mesh(made, ports, F, ground, per, sigma).solve(F)


def dbi(s, az=0.0, el=0.0):
    return 10 * math.log10(float(wires.gain(s, az, el)))


def test_a_half_wave_dipole():
    s = solve([rod(0.5)])
    assert s.z[0].real == pytest.approx(85, abs=4) and s.z[0].imag == pytest.approx(45, abs=4)      # NEC2 at this radius
    assert dbi(s) == pytest.approx(2.16, abs=0.05)
    assert float(wires.gain(s, 90, 0)) < 1e-6            # nothing along the wire
    assert wires.radiated(s) == pytest.approx(s.power, rel=1e-3)


def test_a_thin_dipole_is_the_classic_73_ohms():
    assert solve([rod(0.5, radius=1e-6)]).z[0] == pytest.approx(73.1 + 42.5j, abs=4.5)


def test_a_monopole_on_ground_is_half_a_dipole_with_twice_the_gain():
    whip = solve([Wire((0, 0, 0), (0, 0, LAM / 4), 1e-3 * LAM)], [Port(0, 0.0)], ground=True)
    whole = solve([rod(0.5)])
    assert whip.z[0] == pytest.approx(whole.z[0] / 2, abs=0.6)
    assert dbi(whip) == pytest.approx(dbi(whole) + 3.01, abs=0.03)
    assert float(wires.gain(whip, 0, -10)) == 0
    assert wires.radiated(whip) == pytest.approx(whip.power, rel=1e-3)


def test_a_folded_dipole_has_four_times_the_resistance():
    r = ownantenna.evaluate({**ownantenna.start("folded", 300), "metal": "ideal"})
    straight = ownantenna.evaluate({**ownantenna.start("dipole", 300), "metal": "ideal"})
    at = lambda q: float(np.interp(q["resonances"][0], q["sweep"]["f"], q["sweep"]["r"]))      # noqa: E731
    assert at(r) / at(straight) == pytest.approx(4, abs=0.4)


@pytest.mark.parametrize(("rods", "gain"), [
    ([(0.45, 0.0), (0.482, -0.2), (0.442, 0.2)], 9.2),
    ([(0.45, 0.0), (0.482, -0.2), (0.428, 0.2), (0.424, 0.4), (0.428, 0.6)], 11.3)])
def test_yagis_measured_by_the_national_bureau_of_standards(rods, gain):
    assert dbi(solve([rod(long, y, radius=0.00425) for long, y in rods], per=20)) == pytest.approx(gain, abs=0.5)      # Technical Note 688


def test_what_is_put_together_from_pieces_is_the_same_antenna():
    whole = solve([rod(0.5)]).z[0]
    a, m, b = (-LAM / 4, 0, 0), (0, 0, 0), (LAM / 4, 0, 0)
    pieces = [Wire(a, m, 1e-3 * LAM), Wire(m, b, 1e-3 * LAM)]
    assert solve(pieces, [Port(1, 0.0)]).z[0] == pytest.approx(whole, rel=1e-6)
    assert solve(pieces, [Port(0, 1.0)]).z[0] == pytest.approx(whole, rel=1e-6)
    stub = solve([*pieces, Wire(m, (0, 0.05 * LAM, 0), 1e-3 * LAM)], [Port(1, 0.0)])
    assert stub.z[0].real == pytest.approx(whole.real, abs=5)      # an open stub in the middle of it carries little


def test_reciprocity_and_loads():
    """What one feed gives the other is the same both ways; a load in a wire is seen in series."""
    two = [rod(0.47), rod(0.3, 0.2, 0.1)]
    there, back = (Mesh(two, [Port(k, volts=v) for k, v in enumerate(volts)], F, per_wave=30, sigma=0).solve(F) for volts in ((1, 0), (0, 1)))
    m = there.mesh
    current = lambda s, k: complex(m.e[k] @ np.linalg.lstsq(m.t, s.currents.ravel(), rcond=None)[0])      # noqa: E731
    assert current(there, 1) == pytest.approx(current(back, 0), rel=1e-6)
    plain, loaded = solve([rod(0.5)]), solve([rod(0.5)], [Port(0), Port(0, load=(50.0, 0.0, 0.0))])
    assert loaded.z[0] == pytest.approx(plain.z[0] + 50, rel=1e-6)
    assert loaded.efficiency == pytest.approx(plain.z[0].real / (plain.z[0].real + 50), rel=1e-3)


def test_between_the_solved_frequencies_nothing_is_lost():
    made, ports, _, _ = ownantenna.lay(ownantenna.start("yagi", 433))
    exact, quick = Mesh(made, ports, 500e6), Mesh(made, ports, 500e6)
    quick.prepare(368e6, 498e6)
    for f in (368e6, 401.7e6, 433e6, 455.1e6, 498e6):
        assert quick.solve(f).z[0] == pytest.approx(exact.solve(f).z[0], rel=2e-3)


def test_metal_costs_power():
    small = [Wire((-0.02 * LAM, 0, 0), (0.02 * LAM, 0, 0), 1e-5 * LAM)]
    assert solve(small, sigma=1.4e6).efficiency < solve(small, sigma=5.8e7).efficiency < 0.98
    s = solve(small, sigma=1.4e6)
    assert wires.radiated(s) == pytest.approx(s.power - s.lost, rel=2e-3)


@pytest.mark.parametrize("shape", list(ownantenna.SHAPES))
def test_every_shape_works_as_it_is_offered(shape):
    f = {"patch": 2450, "horn": 10000}.get(shape, 433)
    r = service.plain(ownantenna.evaluate(ownantenna.start(shape, f)))
    if shape != "horn":
        assert r["swr"] < 2.05
    if "check" in r:
        assert r["check"] == pytest.approx(1, abs=0.01)
    assert len(r["grid"]["db"]) == (180 // r["grid"]["step"] + 1) * (360 // r["grid"]["step"]) and max(r["grid"]["db"]) == 0
    least = {"yagi": 9.5, "helix": 11, "horn": 16, "quad": 7, "moxon": 6}.get(shape, 1.5)
    assert r["gain"] > least


def test_a_right_hand_coil_sends_right_hand_waves_and_crossed_dipoles_round_ones():
    assert ownantenna.evaluate(ownantenna.start("helix", 1000))["polar"]["name"] == "round, right-hand"
    assert ownantenna.evaluate(ownantenna.start("crossed", 137))["polar"]["ratio"] < 1
    assert ownantenna.evaluate(ownantenna.start("whip", 100))["polar"]["name"] == "upright"
    assert ownantenna.evaluate(ownantenna.start("yagi", 100))["polar"]["name"] == "level"


def test_a_horn_has_the_gain_of_its_mouth():
    d = ownantenna.start("horn", 10000)
    d["sizes"].update(wide=61.0, high=45.0, length=400.0, a=22.86, b=10.16)      # so long that its mouth is lit evenly
    ideal = 10 * math.log10(4 * math.pi * 0.061 * 0.045 / (C0 / 10e9) ** 2 * 8 / math.pi ** 2)
    assert ownantenna.evaluate(d)["gain"] == pytest.approx(ideal, abs=0.35)


def test_tuning_makes_it_better_and_keeps_what_is_held():
    d = ownantenna.start("yagi", 433)
    d["sizes"].update(driven=300.0, director=280.0)
    r = ownantenna.tune(d, "match", ["reflector"])
    assert r["before"]["swr"] > 3 and r["after"]["swr"] < 1.1 and r["doc"]["sizes"]["reflector"] == d["sizes"]["reflector"]
    assert ownantenna.evaluate(r["doc"])["swr"] < 1.15
    best = ownantenna.tune(ownantenna.start("yagi", 433), "gain")["after"]
    assert best["gain"] > 10.8 and best["swr"] < 1.6


def test_one_goes_on_with_its_wires_by_hand():
    d = ownantenna.start("moxon", 433)
    free = ownantenna.as_wires(d)
    assert free["shape"] == "free" and "sizes" not in free and len(free["wires"]) == 6
    assert ownantenna.evaluate(free)["gain"] == pytest.approx(ownantenna.evaluate(d)["gain"], abs=0.02)
    free["wires"] = [{**w, "a": [1.1 * v for v in w["a"]], "b": [1.1 * v for v in w["b"]]} for w in free["wires"]]
    assert ownantenna.tune(free)["after"]["swr"] < 1.2    # its scale is found again


def test_a_match_does_not_cost_the_beam():
    """Rods that stand free are cut one by one: with the scale alone the match would come from the wrong resonance."""
    d = ownantenna.as_wires(ownantenna.start("yagi", 433))
    d["wires"][0].update(b=[270.0, -56.0, 0.0])           # an end dragged away
    r = ownantenna.tune(d)
    assert r["before"]["swr"] > 10 and r["after"]["swr"] < 1.3 and r["after"]["gain"] > r["before"]["gain"] - 0.6


@pytest.mark.parametrize(("change", "says"), [
    ({"frequency": 0}, "frequency"), ({"shape": "blob"}, "no antenna shape"), ({"sizes": {}}, "missing"), ({"z0": 0.1}, "impedance"), ({"sizes": {"length": 300, "d": 100}}, "too thick")])
def test_it_says_what_is_wrong(change, says):
    with pytest.raises(DesignError, match=says):
        ownantenna.evaluate({**ownantenna.start("dipole", 433), **change})
    with pytest.raises(DesignError, match="fed"):
        ownantenna.evaluate({"shape": "free", "frequency": 100, "wires": [{"name": "a", "a": [0, 0, 0], "b": [100, 0, 0], "d": 1}], "feed": {"wire": "b"}})
    with pytest.raises(DesignError, match="open end"):
        ownantenna.evaluate({"shape": "free", "frequency": 100, "wires": [{"name": "a", "a": [0, 0, 0], "b": [100, 0, 0], "d": 1}], "feed": {"wire": "a", "at": 0}})


def test_files_for_other_programs():
    deck = service.ACTIONS and ownantenna.nec(ownantenna.start("whip", 100))
    assert "GN 1" in deck and deck.count("GW ") == 1 and "EX 0 1 1 0" in deck and deck.endswith("EN\n")
    text = ownantenna.touchstone(ownantenna.start("dipole", 433)).splitlines()
    assert text[1] == "# MHz S RI R 50" and len(text) == 2 + 121
