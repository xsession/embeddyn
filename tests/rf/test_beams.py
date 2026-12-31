"""Beam-forming arrays, dishes and rotating radars (embeddyn/rf/design/beams.py, beamdesign.py) against numbers from the books."""
from __future__ import annotations

import math

import numpy as np
import pytest

from embeddyn.rf.design import beams
from embeddyn.rf.design.beamdesign import TOOLS, places
from embeddyn.rf.design.system import DesignError

F = 10e9
LAM = beams.C0 / F


def row(n=8, spacing=0.5, q=0.0):
    return beams.Array(n, 1, spacing * LAM, spacing * LAM, F, "grid", q)


@pytest.mark.parametrize("kind, scipy_name, extra", [("chebyshev", "chebwin", {"at": 30}), ("taylor", "taylor", {"nbar": 4, "sll": 30, "norm": False})])
def test_tapers_are_those_of_scipy(kind, scipy_name, extra):
    windows = pytest.importorskip("scipy.signal.windows")
    theirs = getattr(windows, scipy_name)(16, **extra)
    assert beams.taper(16, kind, 30) == pytest.approx(theirs / theirs.max(), abs=1e-9)


def test_a_row_of_eight_half_waves_apart():
    x, y = row().steer(0, 0).cut(0, 0, "az", 7201)
    found = beams.lobes(x, y, 0)
    assert found["width"] == pytest.approx(12.8, abs=0.05) and found["sidelobe"] == pytest.approx(-12.8, abs=0.05)      # sin(8x)/(8 sin x)


def test_side_lobes_come_out_as_low_as_asked():
    for kind in ("chebyshev", "taylor"):
        a = row(24)
        a.shade(kind, 30).steer(0, 0)
        assert beams.lobes(*a.cut(0, 0, "az", 7201), 0)["sidelobe"] == pytest.approx(-30, abs=0.6)


def test_a_beam_that_is_steered_gets_wider_and_a_wide_grid_has_a_second_one():
    a = row(32)
    straight, aside = (beams.lobes(*a.steer(az, 0).cut(az, 0, "az", 14401), az)["width"] for az in (0, 60))
    assert aside / straight == pytest.approx(2.0, abs=0.06)                                       # one over the cosine
    assert not row(16, 0.5).grating(60, 0) and row(16, 0.7).grating(60, 0)[0]["az"] == pytest.approx(math.degrees(math.asin(math.sin(math.radians(60)) - 1 / 0.7)), abs=0.01)
    assert beams.widest_spacing(60) == pytest.approx(1 / (1 + math.sin(math.radians(60))))


def test_nulls_are_deep_and_leave_the_beam():
    a = row(16)
    a.steer(10, 0, [(-25, 0), (40, 0)])
    top = float(a.field(*beams.direction(10, 0)))
    for az in (-25, 40):
        assert float(a.field(*beams.direction(az, 0))) / top < 1e-9
    assert beams.lobes(*a.cut(10, 0, "az", 7201), 10)["at"] == pytest.approx(10, abs=0.5)


def test_few_bits_raise_the_side_lobes():
    def worst(bits):
        a = row(32)
        a.shade("chebyshev", 40).steer(17, 0, bits=bits)
        return beams.lobes(*a.cut(17, 0, "az", 7201), 17)["sidelobe"]
    assert worst(0) == pytest.approx(-40, abs=0.7) and worst(3) > worst(6) > -40.5 and worst(3) > -27


def test_only_the_sharp_methods_tell_near_directions_apart():
    a = row(10, q=1.0)
    waves = [{"az": z, "el": 0.0, "snr": 10.0} for z in (-10, -3, 30)]
    found = beams.find(a, waves, "music", 200, 1)["found"]
    assert found == pytest.approx([-10, -3, 30], abs=1.0) 
    assert min(abs(q + 3) for q in beams.find(a, waves, "sum", 200, 1)["found"]) > 3             # the beam of all elements melts the two into one


def test_a_dish_lit_evenly_is_the_airy_disc():
    d = beams.Dish(1.2, 9.4e9, 2.0, 0.2, 0.0, 0.0, 0.0)
    lam = beams.C0 / 9.4e9
    assert d.width() == pytest.approx(math.degrees(1.029 * lam / 1.2), rel=0.02)
    usual = beams.Dish(1.2, 9.4e9)
    assert 0.55 < usual.efficiency < 0.83 and usual.gain == pytest.approx(10 * math.log10(usual.efficiency * (math.pi * 1.2 / lam) ** 2), abs=0.02)


def test_a_low_dish_has_a_high_beam():
    low, whole = beams.Dish(1.2, 9.4e9, tall=0.3), beams.Dish(1.2, 9.4e9)
    assert low.width() == pytest.approx(whole.width(), rel=1e-3) and low.height() == pytest.approx(4 * whole.height(), rel=0.02) and whole.gain - low.gain == pytest.approx(6.02, abs=0.1)


def test_what_a_radar_needs_and_sees():
    assert beams.needed(0.9, 1, 1e-6, True) == pytest.approx(13.2, abs=0.2)                       # Skolnik's figure
    assert beams.needed(0.9, 1, 1e-6, False) == pytest.approx(21.1, abs=0.3)                      # Swerling 1: ln(Pfa)/ln(Pd) - 1
    by_hand = 10 * math.log10(1e4 * 10 ** 6.8 * (beams.C0 / 9.4e9) ** 2 * 2 * 5e-7 / ((4 * math.pi) ** 3 * 2e4 ** 4 * 1.380649e-23 * 290 * 10 ** 0.8))
    assert float(beams.echo_snr(1e4, 34, 9.4e9, 2, 2e4, 5e-7, 4, 4)) == pytest.approx(by_hand, abs=0.001)
    assert beams.horizon(15, 600) == pytest.approx(4124 * (math.sqrt(15) + math.sqrt(600)), rel=0.003)      # the 4/3 earth


def test_directions_there_and_back():
    for az, el in ((0, 0), (35, 10), (-60, -20)):
        assert [float(q) for q in beams.angles(*beams.direction(az, el))] == pytest.approx([az, el], abs=1e-9)
    assert places("-20; 35/10", "x") == [(-20, 0), (35, 10)]


# -- the page ------------------------------------------------------------------------------------------------------------------------------
def test_the_tools_are_offered_and_give_what_a_part_takes():
    from embeddyn.mechatronics.radar import plant
    from embeddyn.rf.design import service
    assert set(TOOLS) <= set(service.TOOLS)
    made = TOOLS["beams"]({"nx": "16", "ny": "8", "f": "9.4G", "taper": "taylor", "nulls": "35", "az": "20", "bits": "6"})
    assert plant.PhasedArray(**made["part"]) is not None and len(made["table"]) == 128 and made["nulls"][0]["db"] < -35 and made["eirp"] == pytest.approx(made["power"] + made["gain"])
    assert made["cuts"]["az"]["at"] == pytest.approx(20, abs=0.5) and TOOLS["beams"]({"layout": "ring", "nx": 12, "ny": 1})["part"] is None
    dish = TOOLS["dish"]({"diameter": 1.2, "tall": 0.3})
    assert plant.DishAntenna(**dish["part"]).dish.gain == pytest.approx(dish["gain"] + 0.0, abs=0.35)
    far = TOOLS["locator"]({"diameter": 1.2, "tall": 0.3, "power": "10k", "height": 600, "chance": 0.8})
    assert plant.DishAntenna(**far["dish"]).dish.gain == pytest.approx(far["gain"], abs=0.35) and TOOLS["locator"]({"gain": 30})["dish"] is None
    assert plant.Radar(**far["part"]).power == 10000 and far["range"] == min(far["limits"].values()) and np.interp(far["limits"]["signal"], far["x"], far["chance"]) == pytest.approx(80, abs=2)


@pytest.mark.parametrize("name, args, says", [("beams", {"nulls": "left"}, "directions like"), ("beams", {"nx": 2.5}, "whole number"), ("locator", {"rpm": 0}, "above 0"), ("locator", {"pulse": "1m", "prf": 900}, "half of the time"), ("locator", {"rpm": 6000}, "less than one pulse")])
def test_the_tools_say_what_is_wrong(name, args, says):
    with pytest.raises(DesignError, match=says):
        TOOLS[name](args)
