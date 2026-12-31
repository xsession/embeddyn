"""Radar on the schematic (radar/): what its antennas give, what it finds, tracks and loses, and the ready-wired sets in a real project."""
from __future__ import annotations

import importlib
import math
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics.gui import bodymodel, partkinds, partlooks, parts, systemparts
from embeddyn.mechatronics.gui.document import load_graph, project_from_graph, wiring_issues
from embeddyn.mechatronics.radar import plant as radar
from embeddyn.mechatronics.radar.catalog import CATEGORY, PARTS, sets
from embeddyn.rf.design import beams

EXAMPLES = Path(__file__).parents[2] / "examples" / "mechatronics"


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


def play(plants, wires, seconds, h=0.002, **knobs):
    """Runs plants as the orchestrator does: signals of the step before, events to all that listen. {pin: values}, events by port."""
    state = {n: list(p.initial_state()) for n, p in plants.items()}
    values, record, events = dict(knobs), {}, {}
    for k in range(round(seconds / h)):
        t, new = k * h, []
        for n, p in plants.items():
            u = {pin: values[source] for pin, source in wires.get(n, {}).items() if source in values}
            if hasattr(p, "advance"):
                p.advance(t, t + h, u)
            if state[n]:
                rate = p.derivatives(t, state[n], u)
                state[n] = [a + h * b for a, b in zip(state[n], rate)]
            new += [(f"{n}.{pin}", v) for pin, v in p.output(t + h, state[n], u).items()]
            for at, port, payload in p.pop_events():
                events.setdefault(port, []).append((at, payload))
                for other in plants.values():
                    if port in getattr(other, "event_inputs", ()):
                        other.receive(at, port, payload)
        for pin, value in new:
            values[pin] = value
            record.setdefault(pin, []).append(value)
    return {pin: np.array(v) for pin, v in record.items()}, events


# -- antennas ----------------------------------------------------------------------------------------------------------------------------
def test_the_dish_turns_as_told_and_the_wind_pulls_at_it():
    out, _ = play({"dish": radar.DishAntenna()}, {"dish": {"rpm": "rpm", "tilt": "tilt"}}, 3, rpm=20.0, tilt=5.0)
    assert out["dish.speed"][-1] == pytest.approx(20, abs=0.05) and out["dish.elevation"][-1] == pytest.approx(5, abs=0.05)
    turned = np.diff(out["dish.angle"])[-100:].sum() / (100 * 0.002)
    assert turned == pytest.approx(120, rel=0.01) and 0 <= out["dish.azimuth"].min() and out["dish.azimuth"].max() < 360
    windy, _ = play({"dish": radar.DishAntenna()}, {"dish": {"rpm": "rpm", "wind": "wind"}}, 6, rpm=20.0, wind=30.0)
    assert np.ptp(windy["dish.torque"][-1500:]) > 10 * np.ptp(out["dish.torque"][-100:])


def test_a_motor_turns_the_dish_through_its_gear():
    dish = radar.DishAntenna(drive="shaft", gear=20.0)
    x, h = list(dish.initial_state()), 1e-3
    for k in range(4000):
        u = {"shaft": 360.0 * k * h}
        dish.advance(k * h, (k + 1) * h, u)
        x = [a + h * b for a, b in zip(x, dish.derivatives(k * h, x, u))]
    out = dish.output(4.0, x, u)
    assert out["speed"] == pytest.approx(60 / 20, rel=0.01) and out["angle"] == pytest.approx(4 * 360 / 20, abs=0.5) and out["load"] == pytest.approx(out["torque"] / 20)


def test_the_beam_of_the_array_is_that_of_the_design():
    out, events = play({"array": radar.PhasedArray(bits=0)}, {"array": {"azimuth": "az", "elevation": "el"}}, 0.02, az=30.0, el=10.0)
    lam = beams.C0 / 9.4e9
    a = beams.Array(16, 8, 0.015, frequency=9.4e9).shade("taylor", 25).steer(30, 10)
    top = float(a.field(*beams.direction(30, 10)))
    assert out["array.gain"][-1] == pytest.approx(float(beams.db(4 * math.pi * top ** 2 / a.radiated())) - 1.0, abs=0.35) and 0.45 < 0.015 / lam < 0.5
    assert out["array.beam_azimuth"][-1] == pytest.approx(30, abs=0.4) and out["array.beam_elevation"][-1] == pytest.approx(10, abs=0.8)
    shape, u = events["pattern"][-1][1], beams.direction(-20, 10)
    sent = np.interp(u[0], radar.LINE, shape["u"]) + np.interp(u[1], radar.LINE, shape["v"])
    assert sent == pytest.approx(20 * math.log10(float(a.field(*u)) / top), abs=1.5)


def test_a_null_keeps_the_beam_and_shuts_out_one_direction():
    wires = {"array": {"azimuth": "az", "null_on": "on", "null_azimuth": "at"}}
    plain, before = play({"array": radar.PhasedArray(bits=0)}, wires, 0.02, az=0.0, on=0.0, at=40.0)
    deaf, after = play({"array": radar.PhasedArray(bits=0)}, wires, 0.02, az=0.0, on=1.0, at=40.0)
    level = [float(np.interp(math.sin(math.radians(40)), radar.LINE, e["pattern"][-1][1]["u"])) for e in (before, after)]
    assert level[1] < -40 < level[0] and deaf["array.gain"][-1] == pytest.approx(plain["array.gain"][-1], abs=0.3)


# -- the radar -----------------------------------------------------------------------------------------------------------------------------
LOOK = {"radar": {"azimuth": "dish.azimuth", "elevation": "dish.elevation"}, "dish": {"rpm": "rpm", "tilt": "tilt"}}


def test_it_finds_what_flies_and_the_tracker_tells_its_speed_and_course():
    out, events = play({"dish": radar.DishAntenna(), "one": radar.Target(east=-8000, north=5000, course=80, speed=200, rcs=40), "radar": radar.Radar(), "tracker": radar.Tracker()}, LOOK, 14, rpm=24.0, tilt=3.0)
    plots = [p for _, e in events["plots"] for p in e["plots"]]
    false = [p for p in plots if p["hits"] == 1 and p["snr"] < 8]      # 1750 lines of 393 cells with one in a million: 0.7 are expected
    assert len(false) <= 3 and len(plots) - len(false) == 5            # one for each turn
    for p in (p for p in plots if p not in false):
        east, north = -8000 + 200 * math.sin(math.radians(80)) * p["t"], 5000 + 200 * math.cos(math.radians(80)) * p["t"]
        assert p["range"] == pytest.approx(math.hypot(east, north, 600), abs=80) and radar.wrap(p["az"] - radar.compass(east, north)) == pytest.approx(0, abs=0.9)
    assert out["tracker.count"][-1] == 1 and out["tracker.speed"][-1] == pytest.approx(200, rel=0.05) and out["tracker.course"][-1] == pytest.approx(80, abs=4)


def test_an_echo_is_as_strong_as_the_radar_equation_says():
    found = []
    for beside in (0.5, 1.0):                            # in the middle of a cell, and between two: there the matched filter gives half the voltage
        r, dish = radar.Radar(moving_only=0, clutter=0, pulses=16), radar.DishAntenna()
        far = (160 + beside) * r.cell
        _, events = play({"dish": dish, "one": radar.Target(east=0, north=far, height=15, speed=0, rcs=5, steady=1), "radar": r}, LOOK, 1.5, rpm=0.0, tilt=0.0)
        found.append(np.mean([p["snr"] for _, e in events["plots"] for p in e["plots"]]))
    assert found[0] == pytest.approx(float(beams.echo_snr(10000, dish.dish.gain, 9.4e9, 5, far, 0.5e-6, 4, 4)), abs=1.0) and found[0] - found[1] == pytest.approx(6.0, abs=1.0)


def test_nothing_there_is_seldom_something():
    _, events = play({"dish": radar.DishAntenna(), "radar": radar.Radar(clutter=0, false_alarm=1e-4)}, LOOK, 6, rpm=24.0, tilt=0.0)
    cells = len(events["video"]) * 392                   # those that are looked at
    false = sum(len(e["plots"]) for _, e in events.get("plots", []))
    assert 0.2 < false / (cells * 1e-4) < 2.5


def test_what_lies_beyond_the_pulse_rate_shows_at_the_wrong_place():
    target = radar.Target(east=0, north=20000, height=15, speed=0, rcs=2000, steady=1)
    _, events = play({"dish": radar.DishAntenna(), "one": target, "radar": radar.Radar(prf=10000, moving_only=0, clutter=0, pulses=32)}, LOOK, 0.5, rpm=0.0, tilt=0.0)
    p = events["plots"][0][1]["plots"][0]
    assert p["range"] == pytest.approx(20000 - beams.C0 / 20000, abs=80)


def test_what_stands_still_is_taken_out_and_the_ground_comes_back_without_that():
    seen = {}
    for moving in (0, 1):
        _, events = play({"dish": radar.DishAntenna(), "one": radar.Target(east=0, north=6000, height=15, speed=0, rcs=20, steady=1), "radar": radar.Radar(moving_only=moving)}, LOOK, 2.5, rpm=24.0, tilt=0.0)
        seen[moving] = [p for _, e in events.get("plots", []) for p in e["plots"]]
    assert any(abs(p["range"] - 6000) < 100 for p in seen[0]) and len(seen[0]) > 10 and not any(abs(p["range"] - 6000) < 100 for p in seen[1]) and len(seen[1]) < 3


def test_a_jammer_blinds_the_array_and_a_null_opens_its_eyes():
    found = {}
    for on in (0.0, 1.0):
        plants = {"array": radar.PhasedArray(bits=0), "one": radar.Target(east=0, north=9000, speed=100, course=180, rcs=20, steady=1), "jammer": radar.Target(east=5000, north=6500, speed=0, rcs=0, jam=200),
                  "radar": radar.Radar(power=40000, pulse=2, pulses=15)}
        out, _ = play(plants, {"array": {"azimuth": "az", "elevation": "el", "null_on": "on", "null_azimuth": "jammer.bearing"}, "radar": {"azimuth": "array.panel_azimuth"}}, 1.0, az=0.0, el=4.0, on=on)
        found[on] = out["radar.count"][-1], out["radar.noise"][-1]
    assert found[0.0][0] == 0 and found[1.0][0] >= 3 and found[0.0][1] > found[1.0][1] + 15


# -- programs ----------------------------------------------------------------------------------------------------------------------------
def test_the_program_sweeps_a_sector_and_follows_a_target():
    wires = {**LOOK, "dish": {"rpm": "program.speed", "tilt": "tilt"}, "program": {"mode": "mode", "azimuth": "dish.azimuth", "found": "tracker.found", "bearing": "tracker.bearing"}}
    out, _ = play({"program": radar.TurnProgram(rpm=10, low=-20, high=40), "dish": radar.DishAntenna()}, wires, 12, mode=1.0, tilt=0.0)
    late = [radar.wrap(a) for a in out["dish.azimuth"][2000:]]
    assert -26 < min(late) < -19 and 39 < max(late) < 46
    plants = {"program": radar.TurnProgram(), "dish": radar.DishAntenna(tall=0.0), "one": radar.Target(east=3000, north=3000, height=100, speed=150, course=330, rcs=30, steady=1), "radar": radar.Radar(measure="monopulse"), "tracker": radar.Tracker()}
    out, _ = play(plants, wires, 16, mode=2.0, tilt=1.0)
    off = [abs(radar.wrap(a - b)) for a, b in zip(out["dish.azimuth"][-1500:], out["one.bearing"][-1500:])]
    assert max(off) < 0.9 and out["program.state"][-1] == 2


def test_the_beam_goes_row_by_row_and_looks_back_at_its_track():
    p = radar.BeamProgram(low=-10, high=10, step=10, rows=2, dwell=0.01, revisit=0.05)
    out, _ = play({"p": p}, {"p": {"mode": "mode"}}, 0.06, h=0.01, mode=0.0)
    assert list(zip(out["p.azimuth"], out["p.elevation"])) == [(-10, 4), (0, 4), (10, 4), (-10, 14), (0, 14), (10, 14)]
    out, _ = play({"p": p}, {"p": {"mode": "mode", "found": "found", "bearing": "bearing", "panel": "panel"}}, 1.0, h=0.01, mode=1.0, found=1.0, bearing=350.0, panel=340.0)
    assert set(out["p.azimuth"][out["p.state"] == 1]) == {10.0} and 0.1 < np.mean(out["p.state"]) < 0.25


@pytest.mark.parametrize("make, says", [(lambda: radar.DishAntenna(drive="belt"), "own or shaft"), (lambda: radar.DishAntenna(tall=3), "as tall as it is wide"), (lambda: radar.Radar(pulse=400), "half of the time"),
                                        (lambda: radar.Radar(measure="luck"), "monopulse"), (lambda: radar.PhasedArray(columns=80), "1 to 64"), (lambda: radar.BeamProgram(step=0), "step above 0"), (lambda: radar.Tracker(smooth=2), "smooth")])
def test_wrong_numbers_are_told(make, says):
    with pytest.raises(ValueError, match=says):
        make()


# -- on the schematic and in the 3-D view ----------------------------------------------------------------------------------------------------
def test_every_part_is_in_the_library_with_a_body_that_its_pins_move(tmp_path):
    library = {p["id"]: p for p in parts.part_library(made=False)}
    assert {"radar_view", "beam_view", *PARTS} <= set(library)
    for ident in PARTS:
        part, done = library[ident], parts.instantiate_part(ident, "n", tmp_path)
        module, name = part["template"]["model"].split(":")
        cls = getattr(importlib.import_module(module), name)
        assert part["category"] == CATEGORY and part["description"].endswith(".") and set(cls.units) == {*cls.inputs, *cls.outputs}, ident
        assert not {*cls.outputs} & {*getattr(cls, "event_outputs", ())}, ident      # one signal for a number and for events: the number wins
        bodies = done.get("companions") or []
        assert len(bodies) == (part["icon"] in ("dish", "array", "aircraft", "ship", "antenna")), ident
        for body in bodies:
            assert not bodymodel.check(body["settings"]["model"]) and all(p["signal"] == f"n.{p['name']}" for p in body["ports"]), ident


def test_targets_stand_on_the_map_and_not_beside_the_antenna(tmp_path):
    nodes = [{"kind": "scene", "settings": {"x": 0, "model": partlooks.model(key)}} for key in ("dish", "aircraft", "array")]
    for k, node in enumerate(nodes):
        partlooks.beside(node, nodes[:k])
    assert nodes[1]["settings"]["x"] == 0 and nodes[2]["settings"]["x"] > 0.5


def placed(number, tmp_path, seconds):
    made = partkinds.save({**sets()[number], "id": f"set_{number}"})
    blank = {"name": "t", "duration_seconds": seconds, "step_seconds": 0.001, "root": str(tmp_path), "path": None, "nodes": [], "wires": [], "signals": {}, "extra": {}}
    return systemparts.place(blank, made["part"])["graph"]


def run(graph):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    project = project_from_graph(graph)
    runtime = CoSimulationOrchestrator(project, build_adapters(project))
    return runtime.run(), runtime


@pytest.mark.parametrize("number, seconds", [(0, 5.5), (1, 2.0), (2, 0.1), (3, 0.3)])
def test_every_set_runs_in_a_project(number, seconds, tmp_path):
    graph = placed(number, tmp_path, seconds)
    remarks = [i for i in wiring_issues(graph) if i.get("severity") in ("error", "warning")]
    assert [i.get("topic") for i in remarks] == ([] if number < 2 else {2: ["beam"], 3: []}[number]), remarks      # the dish on a motor has no radar behind it
    screens = {n["part"]: [p["signal"] for p in n["ports"]] for n in graph["nodes"] if n["part"] in ("radar_view", "beam_view")}
    assert all(all(signals) for signals in screens.values()) and "beam_view" in screens
    _, runtime = run(graph)
    if number < 2:
        assert max(v for k, v in runtime.values.items() if k.endswith("radar.count")) >= 2
    if number == 3:                                       # the Yagi looks past the sender, 30 degrees beside it
        assert next(v for k, v in runtime.values.items() if k.endswith("yagi.received")) == pytest.approx(-58.4, abs=0.5)


@pytest.mark.parametrize("name", ["rotating-dish-radar", "beam-forming-array", "radio-link"])
def test_the_examples_open_without_a_remark(name):
    graph = load_graph(EXAMPLES / f"{name}.yaml")
    assert not [i for i in wiring_issues(graph) if i.get("severity") in ("error", "warning")] and {"beam_view"} | ({"radar_view"} if name != "radio-link" else set()) <= {n.get("part") for n in graph["nodes"]}
    assert all(isinstance(n["id"], str) for n in graph["nodes"])                                   # a slider called null is nothing at all in YAML
