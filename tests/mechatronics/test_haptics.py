"""Electroosmotic cells that rise under a finger (haptics.py): pump, film and finger against what can be worked out by hand."""
import math

import numpy as np
import pytest

from embeddyn.mechatronics import haptics, mechanism
from embeddyn.mechatronics.devboards import EXAMPLES, renode_executable


def bench(**more):
    return {"kind": "mechanism", "name": "Pad", "links": [{"name": "frame", "joint": "fixed", "parts": [{"shape": "box", "size": [60, 5, 60], "at": [0, 2.5, 0], "mass": 0.05}]},
            {"name": "finger", "parent": "frame", "joint": "slide", "axis": "y", "at": [0, 40, 0], "low": -40, "high": 40, "drive": "position", "strength": 20, "touches": "nothing", "parts": [{"shape": "ball", "size": [16, 16, 16], "at": [0, 8, 0], "mass": 0.02}]}],
            "works": [{"name": "pad", "kind": "cells", "tool": "finger", "tip": [0, 0, 0], "table": "frame", "at": [-24, 5, -24], "wide": 48, "deep": 48, **more}], "test": {"inputs": {}, "duration": 1}}


def cells(**more):
    return haptics.Cells(mechanism.written_out(bench(**more))["works"][0])


def run(panel, seconds, words, volts=300.0, tip=(24, 50, 24), start=0.0):
    for k in range(round(seconds / 0.01) + 1):
        panel.go(start + 0.01 * k, *tip, [*words, volts])
    return start + seconds


def test_a_row_of_cells_goes_through_one_number():
    row = [-7, -1, 0, 1, 2, 3, 6, 7]
    assert haptics.unpacked(haptics.packed(row), 8) * 7 == pytest.approx(row)


def test_a_cell_rises_until_the_film_holds_the_pumps_pressure_and_sinks_without_a_voltage():
    panel = cells()
    end = run(panel, 8, [haptics.packed([7] * 8)] * 8)
    a, t, tall = 2.5, 0.15, panel.sums[0]
    held = 500 * (t / a) ** 4 / 0.75 * (5.33 * tall / t + 2.6 * (tall / t) ** 3)       # kPa
    assert held == pytest.approx(50, rel=0.01) and 1.5 < tall < 2.5
    assert panel.sums[2] == pytest.approx(50, rel=0.01) and panel.sums[3] == pytest.approx(0.64)
    run(panel, 8, [0] * 8, start=end + 0.01)
    assert abs(panel.sums[0]) < 0.35 * tall


def test_a_soft_film_shows_the_open_flow_of_the_pump():
    panel = cells(soft=0.01, film=0.05)                          # almost no pressure: 1.5 mm of liquid in 1 s, and the dome is twice as high
    run(panel, 0.3, [haptics.packed([7] * 8)] * 8)
    assert panel.sums[0] == pytest.approx(2 * 1.5 * 0.3, rel=0.05)


def test_half_the_voltage_gives_half_the_pressure_and_a_quarter_of_the_power():
    panel = cells()
    run(panel, 10, [haptics.packed([7] * 8)] * 8, volts=150)
    assert panel.sums[2] == pytest.approx(25, rel=0.02) and panel.sums[3] == pytest.approx(0.16)


def test_a_finger_feels_less_than_a_newton_from_one_cell_and_nothing_beside_it():
    one = [0] * 8
    one[3] = haptics.packed([0, 0, 0, 7])
    panel = cells()
    run(panel, 10, one, tip=(21, -3, 21))                        # pushed 3 mm below the flat panel
    most = 50 * math.pi / 4 * 5 ** 2 * 1e-3
    assert 0.5 * most < panel.sums[1] and panel.pressed(panel.tall, (21, -3, 21))[3, 3] * panel.area * 1e-3 < 1.0
    panel = cells()
    run(panel, 5, one, tip=(45, 0.2, 45))
    assert panel.sums[1] == 0 and panel.tall[3, 3] > 1.5 and panel.tall[0, 0] == 0


def test_the_mechanism_has_its_pins_and_a_picture():
    pytest.importorskip("mujoco")
    doc = bench()
    known = {p["name"] for p in mechanism.inputs(mechanism.written_out(doc))}
    assert {"pad_row0", "pad_row7", "pad_volts", "finger_target"} <= known
    got = mechanism.trial(doc, {"pad_row3": haptics.packed([0, 0, 7, 7]), "pad_volts": 300}, 1.0)
    assert got["outputs"]["pad_top"][-1] > 1
    red = haptics.Cells(mechanism.written_out(doc)["works"][0])
    red.tall[2, 5] = 1.5
    picture = red.drawn()
    middle = picture[2 * 24 + 12, 5 * 24 + 12, 0]
    assert (int(middle) - 64) / 190 * 3 == pytest.approx(1.5, abs=0.1) and np.abs(picture[12, 12].astype(int) - [64, 68, 74]).max() <= 1
    assert mechanism.check(doc)["body"]["works"][0]["grid"][:2] == [8, 8]


@pytest.mark.skipif(renode_executable() is None or not (EXAMPLES / "haptics" / "haptic-panel-f405.elf").is_file(), reason="needs Renode and the firmware")
def test_the_firmwares_key_gives_way_under_the_finger(tmp_path, monkeypatch):
    pytest.importorskip("mujoco")
    from embeddyn.agents.workbench import Workbench
    from embeddyn.mechatronics.gui import partkinds
    from embeddyn.mechatronics.gui.hapticpanel import panel
    for name in ("PARTS", "EMULATIONS", "CACHE"):
        monkeypatch.setenv(f"EMBEDDYN_{name}_DIR", str(tmp_path / name.lower()))
    part = partkinds.save({**panel(), "id": "haptic_bench"})
    bench = Workbench()
    assert bench.call("project_new", {"path": str(tmp_path / "p.yaml"), "duration_seconds": 8, "step_seconds": 0.002})["ok"]
    added = bench.call("part_add", {"part": part["part"], "name": "m"})
    assert added["ok"], added
    seen = bench.call("run", {"signals": [f"haptic_bench_{q}" for q in ("machine.pad_force", "machine.pad_top", "controller.presses", "machine.finger_position")], "wait_seconds": 90})
    assert seen["ok"] and seen["status"] == "done", seen
    said = {k.split()[0].split(".")[-1]: v for k, v in seen["signals"].items()}
    assert "last 2" in said["presses"], (said, seen["text_output"])              # two rounds of the finger, two presses
    assert any("press 1 at" in line for lines in seen["text_output"].values() for line in lines)
