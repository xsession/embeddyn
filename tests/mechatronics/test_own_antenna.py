"""An antenna of one's own as a part: saved, placed with its body, heard by the others, and before a radar."""
from __future__ import annotations

import math

import pytest

from embeddyn.mechatronics.gui import antennabody, bodymodel, builder, machines, partkinds, parts
from embeddyn.mechatronics.radar.antenna import ReadyAntenna, _ready
from embeddyn.mechatronics.radar.plant import Radar
from embeddyn.rf.design import ownantenna


def talk(a, b, ua, ub, seconds=1.0, step=5e-3):
    """Two antennas on the same air."""
    t = 0.0
    while t < seconds:
        for one, u, other in ((a, ua, b), (b, ub, a)):
            one.advance(t, t + step, u)
            for at, port, payload in one.pop_events():
                if port == "air":
                    other.receive(at, "hears", payload)
        t += step
    return a.output(t, [], ua), b.output(t, [], ub)


def test_a_radio_link_is_what_friis_says():
    a, b = ReadyAntenna(), ReadyAntenna(north=1000.0, turn_rate=1e4)
    heard = talk(a, b, {"power": 1.0}, {"turn": 180.0})[1]
    k = a.kept
    mismatch = 1 - k["back"][k["f"].index(433.0)]
    expected = 30 + 2 * k["gain"] + 20 * math.log10(299.792458 / 433 / (4 * math.pi * 1000) * mismatch)
    assert heard["received"] == pytest.approx(expected, abs=0.1)
    assert abs(heard["heard_from"]) == pytest.approx(180, abs=0.1)


def test_turned_away_detuned_or_swinging_the_other_way_it_hears_less():
    def level(turn=0.0, f=0.0, shape="yagi"):
        return talk(ReadyAntenna(turn_rate=1e4), ReadyAntenna(shape, north=1000.0, turn_rate=1e4), {"power": 1.0, "turn": turn, "frequency": f}, {"turn": 180.0})[1]["received"]
    best = level()
    assert level(turn=90) < best - 25 and level(turn=180) < best - 15 and level(f=470) < best - 6 and level(f=900) == -174
    assert level(shape="ground_plane") < best - 30       # upright against level


def test_every_shape_has_a_body_and_a_start():
    starts = machines.starts()["antenna"]
    assert {s["doc"]["antenna"]["shape"] for s in starts} == {*ownantenna.SHAPES, "free"}
    for s in starts:
        model = antennabody.body(s["doc"]["antenna"])
        assert not bodymodel.check(model) and {j["id"] for j in model["joints"]} == {"angle", "elevation"} and model["beam"]["rides"] == "elevation"
        assert not partkinds.check({**s["doc"], "id": "x"})["errors"]


def test_a_rod_lies_as_its_wire_does():
    import numpy as np

    from embeddyn.mechatronics.mechanism import rotation
    for way in ((1, 0, 0), (0, 0, 1), (0.3, -0.5, 0.7), (-0.2, 0.9, -0.1), (0, -1, 0)):
        n = np.array(way) / np.linalg.norm(way)
        assert abs(rotation(antennabody._turned(n)) @ [0, 1, 0] @ n) == pytest.approx(1, abs=1e-6)


def test_it_is_saved_and_placed_with_its_body(tmp_path, monkeypatch):
    monkeypatch.setattr(builder, "parts_dir", lambda: tmp_path)
    made = partkinds.save({"kind": "antenna", "id": "mine", "name": "Mine", "antenna": ownantenna.start("moxon", 868)})
    assert made["part"] == "made_mine"
    part = next(p for p in partkinds.library_parts() if p["id"] == "made_mine")
    assert part["body"]["beam"] and {p["name"] for p in part["ports"]} >= {"turn", "received", "uart:pattern", "event:beam"}
    done = parts.instantiate_part("made_mine", "a1", tmp_path)
    options = done["node"]["spec"]["options"]
    assert options["events"] == {"air": "air", "pattern": "a1.pattern"} and options["subscribe"] == {"hears": "air"}      # not on a radar's beam bus by itself
    assert [c["id"] for c in done["companions"]] == ["a1_body"]
    assert partkinds.delete("mine") and not list(tmp_path.iterdir())
    assert partkinds.check({"kind": "antenna", "id": "b", "name": "B", "antenna": {"shape": "dipole", "frequency": 433}})["errors"]


def test_a_radar_sees_with_it():
    radar = Radar()
    radar.receive(0.0, "beam", {"kind": "antenna", "gain": _ready("yagi", 433.0)["gain"], "width": 50.0, "step": 5, "db": _ready("yagi", 433.0)["db"], "at": [0, 0]})
    frame = radar._frame(0.0, 0.0)
    ahead, side, behind = (radar._gain(d, frame) for d in ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0)))
    assert ahead == pytest.approx(9.7, abs=0.2) and side < ahead - 25 and behind < ahead - 15
