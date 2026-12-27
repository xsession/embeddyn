"""Gears, racks, belts, screws, ropes, rods, springs and the forces at the joints (couplings.py), against what can be worked out by hand."""
import copy
import math

import pytest

pytest.importorskip("mujoco")
from embeddyn.mechatronics import mechanism  # noqa: E402
from embeddyn.mechatronics.gui import gearmachines, partkinds  # noqa: E402
from embeddyn.mechatronics.gui.builder import BuilderError  # noqa: E402

G, TAN20 = 9.81, math.tan(math.radians(20))
BASE = {"name": "base", "touches": "nothing", "parts": [{"shape": "box", "size": [200, 10, 100], "at": [0, -100, 0], "mass": 5}]}


def gear(teeth, module=2, wide=12, mass=0.1, **more):
    return {"shape": "gear", "teeth": teeth, "module": module, "wide": wide, "turn": [90, 0, 0], "mass": mass, **more}


def hinge(name, at, parts, parent="base", axis="z", **more):
    return {"name": name, "parent": parent, "joint": "hinge", "axis": axis, "at": at, "touches": "nothing", "damping": 0, "parts": parts, **more}


def doc(links, ties, **more):
    return {"kind": "mechanism", "name": "Test", "links": [copy.deepcopy(BASE), *links], "ties": ties, "floor": False, **more}


def end(links, ties, pins, seconds=1.0, **more):
    return {k: v[-1] for k, v in mechanism.trial(doc(links, ties, **more), pins, seconds)["outputs"].items()}


DRIVEN = {"drive": "speed", "strength": 5}
HELD = {"drive": "position", "strength": 50, "load": True, "forces": True}
LOADED = {"drive": "torque", "strength": 10, "forces": True}


def test_two_gears_turn_against_each_other_by_their_teeth():
    now = end([hinge("a", [0, 0, 0], [gear(20)], **DRIVEN), hinge("b", [60, 0, 0], [gear(40)])], [{"kind": "mesh", "name": "m", "a": "a", "b": "b"}], {"a_speed_target": 180})
    assert now["a_angle"] == pytest.approx(180, abs=2) and now["b_angle"] == pytest.approx(-now["a_angle"] / 2, abs=0.1)


def test_the_force_at_the_teeth_and_what_the_bearings_give():
    now = end([hinge("a", [0, 0, 0], [gear(20)], **HELD), hinge("b", [60, 0, 0], [gear(40)], **LOADED)], [{"kind": "mesh", "name": "m", "a": "a", "b": "b"}], {"a_target": 0, "b_torque": 4}, gravity=0)
    assert abs(now["m_force"]) == pytest.approx(4 / 0.04, rel=0.01) and now["a_load"] == pytest.approx(2, rel=0.01)
    assert abs(now["a_fy"]) == pytest.approx(100, rel=0.01) and abs(now["a_fx"]) == pytest.approx(100 * TAN20, rel=0.01)       # teeth push gears apart too
    assert now["a_fx"] == pytest.approx(-now["b_fx"], abs=0.1) and now["a_fx"] > 0                    # b is on the +x side: a is held from being pushed away


def test_play_lets_a_gear_go_before_it_bears():
    ties = [{"kind": "mesh", "name": "m", "a": "a", "b": "b"}]
    links = [hinge("a", [0, 0, 0], [gear(20)], **HELD), hinge("b", [60, 0, 0], [gear(40)], **LOADED)]
    stiff, loose = (end(links, [{**ties[0], "play": p}], {"a_target": 0, "b_torque": 4}, gravity=0) for p in (0, 0.5))
    assert loose["b_angle"] - stiff["b_angle"] == pytest.approx(math.degrees(0.25 / 40), rel=0.2)     # half of it, from the middle


def planets(count=3):
    round_ = [(f"planet_{k}", 2 * math.pi * k / count) for k in range(count)]
    links = [{"name": "ring", "parent": "base", "touches": "nothing", "parts": [gear(60, inside=True, mass=1)]}, hinge("sun", [0, 0, 0], [gear(20)], **DRIVEN),
             hinge("carrier", [0, 0, 0], [{"shape": "cylinder", "size": [60, 4], "turn": [90, 0, 0], "at": [0, 0, 12], "mass": 0.3}]), *(hinge(n, [40 * math.cos(a), 40 * math.sin(a), 0], [gear(20)], "carrier") for n, a in round_)]
    return links, [t for n, _ in round_ for t in ({"kind": "mesh", "name": f"{n}_sun", "a": "sun", "b": n}, {"kind": "mesh", "name": f"{n}_ring", "a": n, "b": "ring"})]


def test_a_planetary_gear_needs_nothing_but_its_gears():
    now = end(*planets(), {"sun_speed_target": 360})
    assert now["sun_angle"] == pytest.approx(4 * now["carrier_angle"], rel=0.002) and now["sun_angle"] > 330       # 1 + 60/20


def test_rack_worm_belt_and_screw_keep_their_ratios():
    turn = lambda **m: hinge("a", [0, 0, 0], [gear(20)], **DRIVEN, **m)        # noqa: E731
    slide = {"name": "bar", "parent": "base", "joint": "slide", "touches": "nothing"}
    rack = end([turn(), {**slide, "axis": "x", "at": [0, -20, 0], "parts": [{"shape": "rack", "teeth": 30, "module": 2, "wide": 10, "mass": 0.2}]}], [{"kind": "rack", "name": "m", "a": "a", "b": "bar"}], {"a_speed_target": 90})
    assert abs(rack["bar_position"]) == pytest.approx(math.radians(rack["a_angle"]) * 20, rel=0.002)
    worm = end([hinge("w", [0, 30, 0], [{"shape": "cylinder", "size": [20, 40], "mass": 0.1}], axis="x", **DRIVEN), hinge("b", [0, 0, 0], [gear(20)])], [{"kind": "worm", "name": "m", "a": "w", "b": "b", "starts": 2}], {"w_speed_target": 360})
    assert abs(worm["b_angle"]) == pytest.approx(worm["w_angle"] / 10, rel=0.002)
    belt = end([turn(), hinge("b", [100, 0, 0], [gear(40)])], [{"kind": "belt", "name": "m", "a": "a", "b": "b", "across_a": 20, "across_b": 60}], {"a_speed_target": 180})
    assert belt["b_angle"] == pytest.approx(belt["a_angle"] / 3, rel=0.002)
    screw = end([turn(), {**slide, "axis": "z", "at": [0, 0, 50], "parts": [{"shape": "box", "size": [20, 20, 20], "mass": 1}]}], [{"kind": "screw", "name": "m", "a": "a", "b": "bar", "lead": 5}], {"a_speed_target": 720})
    assert screw["bar_position"] == pytest.approx(screw["a_angle"] / 360 * 5, rel=0.002)


def test_a_bevel_differential_shares_the_torque_and_adds_the_turns():
    made = mechanism.trial(gearmachines.differential(), gearmachines.differential()["test"]["inputs"], 1.0)["outputs"]
    now = {k: v[-1] for k, v in made.items()}
    assert now["engine_speed"] == pytest.approx(4 * now["cage_speed"], rel=0.005)
    assert now["left_speed"] + now["right_speed"] == pytest.approx(2 * now["cage_speed"], rel=0.005) and now["left_speed"] > 3 * now["right_speed"]
    assert now["left_tz"] == pytest.approx(now["right_tz"], rel=0.05)


WEIGHT = {"name": "load", "joint": "free", "at": [0, -300, 0], "touches": "nothing", "parts": [{"shape": "ball", "size": [50], "mass": 2}]}


def test_a_rope_and_a_spring_bear_the_weight():
    rope = end([WEIGHT], [{"kind": "rope", "name": "r", "a": "base", "b": "load", "winch": True}], {"r_long": 250}, 2.0)
    assert rope["r_force"] == pytest.approx(2 * G, rel=0.01) and rope["load_y"] == pytest.approx(-250, abs=0.5)
    spring = end([WEIGHT], [{"kind": "spring", "name": "s", "a": "base", "b": "load", "stiff": 1, "damp": 20, "long": 300}], {}, 3.0)
    assert spring["load_y"] == pytest.approx(-300 - 2 * G, abs=0.3) and spring["s_force"] == pytest.approx(2 * G, rel=0.02)


def test_the_pull_of_a_rope_turns_its_drum():
    drum = hinge("drum", [0, 300, 0], [{"shape": "cylinder", "size": [100, 80], "turn": [90, 0, 0], "mass": 3}], drive="speed", strength=80, load=True, forces=True)
    load = {**WEIGHT, "at": [50, -200, 0], "parts": [{"shape": "ball", "size": [80], "mass": 20}]}
    rope = {"kind": "rope", "name": "r", "a": "drum", "b": "load", "at": [50, 0, 0], "drum": 100}
    up = end([drum, load], [rope], {"drum_speed_target": 90}, 2.0)
    assert up["drum_load"] == pytest.approx(20 * G * 0.05, rel=0.01) and up["r_force"] == pytest.approx(20 * G, rel=0.01)
    assert up["drum_fy"] == pytest.approx(23 * G, rel=0.01)                                            # the drum and what hangs on it
    assert up["r_long"] - 500 == pytest.approx(-math.radians(up["drum_angle"]) * 50, abs=0.1) and up["load_y"] > -100
    loose = end([{**drum, "drive": "none", "load": False}, load], [rope], {}, 0.5)
    assert loose["load_y"] == pytest.approx(-200 - 1000 * G * 20 / (20 + 3 / 2) * 0.5 ** 2 / 2, rel=0.02)
    with pytest.raises(BuilderError, match="where it touches it"):
        mechanism.written_out(doc([drum, load], [{**rope, "at": [20, 0, 0]}]))


def test_a_joint_of_six_ways_sinks_on_its_spring_and_holds_the_rest():
    seat = {"name": "seat", "parent": "base", "joint": "six", "at": [0, 50, 0], "touches": "nothing", "forces": True, "ways": {"y": {"spring": 10, "damping": 200}, "roll": {"low": -10, "high": 10}}, "parts": [{"shape": "box", "size": [100, 20, 100], "mass": 5}]}
    now = end([seat], [], {}, 2.0)
    assert now["seat_y"] == pytest.approx(-5 * G / 10, rel=0.01) and now["seat_fy"] == pytest.approx(5 * G, rel=0.01) and "seat_x" not in now
    for ways, words in (({}, "fixed"), ({"up": {}}, "ways"), ({"x": {"low": 3}}, "highest")):
        with pytest.raises(BuilderError, match=words):
            mechanism.written_out(doc([{**seat, "ways": ways}], []))


def test_gears_that_cannot_mesh_are_said_so():
    a = hinge("a", [0, 0, 0], [gear(20)])
    for b, words in ((hinge("b", [70, 0, 0], [gear(40)]), "60 mm apart"), (hinge("b", [60, 0, 0], [gear(40, module=3)]), "other modules"), (hinge("b", [60, 0, 0], [{"shape": "ball", "size": [10], "mass": 1}]), "no gear")):
        with pytest.raises(BuilderError, match=words):
            mechanism.written_out(doc([a, b], [{"kind": "mesh", "name": "m", "a": "a", "b": "b"}]))


def test_what_is_round_is_drawn_round():
    body = mechanism.body(mechanism.written_out(doc([hinge("a", [0, 0, 0], [{"shape": "cylinder", "size": [30, 8], "mass": 1}, {"shape": "ball", "size": [12], "mass": 1}, gear(20)])], [])))
    assert [s["size"] for s in body["solids"] if s["id"].startswith("a__")] == [[30, 8, 30], [12, 12, 12], [40, 12, 40]]


@pytest.mark.parametrize("make", [gearmachines.crane, gearmachines.excavator, gearmachines.differential, gearmachines.front_axle])
def test_the_examples_are_right_as_they_are(make):
    found = partkinds.check({**make(), "id": "example"})
    assert found["errors"] == [] and found["warnings"] == [] and found["body"]["loads"]


def test_the_crane_bears_what_it_lifts():
    machine = gearmachines.crane()
    now = {k: v[-1] for k, v in mechanism.trial(machine, {"motor_speed_target": 0, "slew_pinion_speed_target": 0}, 2.0)["outputs"].items()}
    pull = 151 * G
    assert now["hoist_force"] == pytest.approx(pull, rel=0.02) and abs(now["second_force"]) == pytest.approx(pull * 60 / 90, rel=0.03) and abs(now["first_force"]) == pytest.approx(pull * 60 / 90 * 27 / 72, rel=0.03)
    assert abs(now["motor_load"]) == pytest.approx(pull * 0.06 / (4 * 60 / 18), rel=0.04)
