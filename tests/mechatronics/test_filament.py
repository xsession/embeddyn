"""Filament that is damp, has bubbles, is too thick or stuck (filament.py), against what was measured."""
import math

import pytest

from embeddyn.mechatronics import filament, works
from embeddyn.mechatronics.gui.builder import BuilderError


def spool(**row):
    return filament.written_out(row, lambda raw, key, usual, low, high, words: float(raw.get(key, usual)), float, 1.75)


def fed(row, way=200.0, speed=2.5, hot=0.0, step=0.01):
    """A spool after ``way`` mm at ``speed`` mm/s, and the plastic that came out against what it should be."""
    s, out = filament.Spool(spool(**row), 1.75, 0.4), 0.0
    for _ in range(round(way / step)):
        out += sum(s.push(step, step / speed, hot, 1))
    return s, out / (math.pi / 4 * 1.75 ** 2 * way), dict(zip((k for k, _ in filament.TELLS), s.tells()))


@pytest.mark.parametrize("hot, flow, newton", [(200, 4.0, 7.5), (200, 7.2, 13.6), (200, 10.4, 67.7), (250, 4.0, 2.5), (250, 7.2, 4.7), (250, 10.4, 9.1), (250, 12.0, 16.4), (250, 16.0, 81.0)])
def test_the_force_is_the_one_that_was_measured(hot, flow, newton):
    """Serdeczny et al., euspen 2019, table 1."""
    assert filament.Spool(spool(), 1.75, 0.4).melt(flow, hot) == pytest.approx(newton, rel=0.3)


@pytest.mark.parametrize("name, hours", [("pla", 27), ("petg", 125), ("abs", 101), ("nylon", 360), ("pc", 92)])
def test_water_takes_the_hours_that_were_measured(name, hours):
    """Aniskevich et al. 2023: 80 % of the balance; the filament of 2.85 mm is what fits their numbers."""
    assert filament.taken_up(name, hours, 23, 1.425) == pytest.approx(0.8, abs=0.06)
    assert filament.taken_up(name, 0, 23, 1.425) == 0 and filament.taken_up(name, 1e5, 23, 1.425) == pytest.approx(1)


def test_damp_filament_has_the_voids_that_were_measured_and_drying_helps():
    dry, damp = (filament.Spool(spool(humidity=h, days=60), 1.75, 0.4) for h in (10, 90))
    assert 100 * (damp.share - dry.share) == pytest.approx(4.42 - 0.84, abs=0.8)                      # Lendvai et al. 2024
    assert dry.melt(5, 190) / damp.melt(5, 190) == pytest.approx(19.2 / 10.9, rel=0.1)                    # and how much thinner it is
    assert 100 * filament.Spool(spool(material="pc", humidity=70, days=60), 1.75, 0.4).share == pytest.approx(11.7, abs=2.5)          # Fang et al. 2020
    assert 2.4 < filament.balance("nylon", 50) < 3.1
    wet = filament.water(spool(material="petg", humidity=80, days=30))
    warm, hot = (filament.water(spool(material="petg", humidity=80, days=30, dry_hours=8, dry_at=t)) for t in (30, 65))
    assert hot < 0.4 * wet and hot < warm < wet


def test_good_filament_comes_out_as_the_controller_believes():
    s, share, now = fed({})
    assert share == pytest.approx(1, abs=0.01) and now["gaps"] == now["stuck"] == now["water"] == 0 and now["flow"] == pytest.approx(100, abs=1)


def test_bubbles_leave_gaps_and_take_plastic_away():
    s, share, now = fed({"voids": 12, "bubble": 0.8})
    assert share == pytest.approx(0.88, abs=0.03) and now["gaps"] > 100 and now["voids"] == pytest.approx(12)
    damp, share, now = fed({"humidity": 90, "days": 30})
    assert share == pytest.approx(1, abs=0.03) and now["gaps"] > 100, "steam takes no plastic away, it only tears the line"
    assert fed({"voids": 12, "seed": 1})[1] == fed({"voids": 12, "seed": 1})[1] != fed({"voids": 12, "seed": 2})[1]


def test_the_diameter_counts_twice():
    assert fed({"across": 1.6})[1] == pytest.approx((1.6 / 1.75) ** 2, abs=0.01)
    s = filament.Spool(spool(wave=0.1, every=100, lump=0.3, lumps_every=500, lump_long=10), 1.75, 0.4)
    assert s.across(25) == pytest.approx(1.85) and s.across(75) == pytest.approx(1.65) and s.across(500) == pytest.approx(2.05) and s.across(506) < 1.8


def test_a_thick_place_gets_stuck_and_the_wheel_grinds():
    s, share, now = fed({"lump": 0.45, "lumps_every": 60})
    assert now["stuck"] == 1 and 50 < now["moved"] < 60 and now["flow"] < 1 and now["slip"] > 100 and s.grip() < 1
    assert fed({"lump": 0.2, "lumps_every": 60})[2]["stuck"] == 0, "it goes through the hole of 2 mm"
    assert fed({"lump": 0.45, "lumps_every": 60, "bore": 2.4})[2]["stuck"] == 0


def test_other_ways_to_get_stuck():
    for row, hot in (({"drag": 90}, 0), ({}, 150), ({"clog": 95}, 0)):
        assert fed(row, 60, hot=hot)[2]["flow"] < 25, row
    slow, quick = fed({"clog": 70}, speed=1)[1], fed({"clog": 70}, speed=4)[1]
    assert slow > 0.9 > quick, "a nozzle that is partly closed is noticed when it prints fast"
    assert fed({"material": "tpu"}, speed=6)[1] < 0.9 < fed({"material": "tpu"}, speed=1)[1]
    s = filament.Spool(spool(), 1.75, 0.4)
    for _ in range(300):
        s.push(0.01, 0.004, 150, 1)
    assert s.tells()[-1] == 1
    for _ in range(3000):
        s.push(0.01, 0.004, 210, 1)
    assert s.tells()[-1] == 0 and s.flow > 90, "warm again, it goes on"


ROW = {"name": "part", "kind": "bead", "tool": "head", "table": "bed", "wide": 60, "deep": 20, "spot": 0.4}
BY = {"head": {}, "bed": {}}


def line(**row):
    """A line of 50 mm, 0.4 x 0.2 mm, drawn with this spool."""
    plan = {"works": works.written_out({"works": [{**ROW, **({"spool": row} if row else {})}]}, {}, BY, [])}
    w = works.Work(plan["works"][0])
    for k in range(501):
        w.go(k * 0.002, 5 + k * 0.1, 0.2, 10, k * 0.1 * 0.08 / (math.pi / 4 * 1.75 ** 2))
    return plan, w, (w.map > 0).any(axis=0)[60:580]


def test_the_picture_shows_the_gaps():
    plan, w, drawn = line()
    assert drawn.all() and [p["name"] for p in works.inputs(plan)] == ["part_feed"] and len(works.outputs(plan)) == 2, "without a spool all is as it was"
    plan, w, drawn = line(material="pla")
    assert drawn.all() and [p["name"] for p in works.inputs(plan)] == ["part_feed", "part_hot"] and len(works.outputs(plan)) == 2 + len(filament.TELLS)
    assert w.sums[0] == pytest.approx(4, rel=0.02)
    plan, w, drawn = line(material="nylon", humidity=80, days=30, voids=10)
    assert 0.3 < drawn.mean() < 0.97 and w.sums[0] < 3.9
    before = w.map.copy()
    w.clear()
    assert w.spool.moved == 0 and not w.map.any() and before.any()


@pytest.mark.parametrize("row, says", [({"material": "wood"}, "no filament"), ({"material": "9"}, "they are 1 to 6"), ({"material": "pla", "humidity": 120}, "not between"), ({"material": "pla", "wet": 1}, "has no wet")])
def test_a_wrong_spool_is_refused(row, says):
    with pytest.raises(BuilderError, match=says):
        works.written_out({"works": [{**ROW, "spool": row}]}, {}, BY, [])
