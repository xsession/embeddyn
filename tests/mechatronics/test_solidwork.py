"""A block milled from several sides (solidwork.py), its programs (millpaths.py) and the 3-, 4- and 5-axis mills (gui/millmachines.py)."""
import math
import re

import numpy as np
import pytest

from embeddyn.mechatronics import mechanism, millpaths
from embeddyn.mechatronics.devboards import EXAMPLES, renode_executable
from embeddyn.mechatronics.gui import millmachines, partkinds
from embeddyn.mechatronics.gui.builder import BuilderError
from embeddyn.mechatronics.solidwork import Solid

REMOVED, LOAD, CRASH, LEFT, GOUGE = range(5)
TOP = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]                         # the part's z is the Lab's y


def block(**more):
    link = {"name": "ram", "joint": "slide", "axis": "y", "at": [0, 100, 0], "drive": "position", "strength": 100, "touches": "nothing", "parts": [{"shape": "box", "size": [10, 10, 10], "mass": 1}]}
    doc = {"kind": "mechanism", "name": "Mill", "links": [{"name": "table", "parts": [{"shape": "box", "size": [100, 10, 100], "at": [0, -5, 0], "mass": 5}]}, link],
           "works": [{"name": "part", "kind": "solid", "tool": "ram", "tip": [0, 0, 0], "table": "table", "stock": [[-20, -20, 0], [20, 20, 20]], "cell": 0.5, "clampings": [{"at": [0, 0, 0], "turn": TOP}],
                      "tools": [{"name": "flat 6", "shape": "flat", "across": 6, "long": 30, "holder": 24}, {"name": "ball 8", "shape": "ball", "across": 8, "long": 30, "holder": 24}], **more}]}
    return Solid(mechanism.written_out(doc)["works"][0]["shape"] if "shape" in mechanism.written_out(doc)["works"][0] else mechanism.written_out(doc)["works"][0])


def cut(solid, points, tool=1, clamping=1, spin=10000, start=0.0):
    """Along points of the Lab (y is up), 10 mm a second."""
    t = start
    solid.go(t, np.array(points[0], float), np.array([0, 1.0, 0]), [spin, tool, clamping])
    for a, b in zip(points, points[1:]):
        t += max(math.dist(a, b) / 10, 1e-3)
        solid.go(t, np.array(b, float), np.array([0, 1.0, 0]), [spin, tool, clamping])
    solid.measure()
    return t


def test_a_groove_takes_away_its_width_times_its_depth():
    solid = block()
    cut(solid, [[-30, 16, 0], [30, 16, 0]])
    assert solid.sums[REMOVED] == pytest.approx(40 * 6 * 4, rel=0.03) and solid.sums[CRASH] == 0


def test_a_ball_cutter_leaves_a_round_groove():
    solid = block()
    cut(solid, [[-30, 16, 0], [30, 16, 0]], tool=2)
    assert solid.sums[REMOVED] == pytest.approx(40 * math.pi * 4 ** 2 / 2, rel=0.04)


def test_a_tool_that_does_not_turn_and_a_holder_that_is_too_low_are_collisions():
    still, deep = block(), block(tools=[{"name": "short", "shape": "flat", "across": 6, "long": 8, "holder": 24}])
    cut(still, [[-30, 16, 0], [30, 16, 0]], spin=0)
    cut(deep, [[-40, 8, 0], [40, 8, 0]])
    assert still.sums[CRASH] > 0 and deep.sums[CRASH] > 0


def test_what_is_too_much_and_what_is_cut_wrongly_are_told_apart():
    wanted = [{"shape": "box", "low": [-20, -20, 0], "high": [20, 20, 16]}]
    solid = block(wanted=wanted)
    solid.measure()
    assert solid.sums[LEFT] == pytest.approx(40 * 40 * 4, rel=0.05) and solid.sums[GOUGE] == 0
    cut(solid, [[-30, 14, 0], [30, 14, 0]])                      # 2 mm too deep
    assert solid.sums[LEFT] == pytest.approx(40 * 34 * 4, rel=0.05) and solid.sums[GOUGE] == pytest.approx(40 * 6 * 2, rel=0.1)


def test_clamped_on_its_other_side_it_is_milled_from_there():
    under = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]                   # its z looks down now
    solid = block(clampings=[{"at": [0, 0, 0], "turn": TOP}, {"at": [0, 20, 0], "turn": under}])
    end = cut(solid, [[-30, 16, 0], [30, 16, 0]])
    cut(solid, [[-30, 16, 0], [30, 16, 0]], clamping=2, start=end + 1)
    middle = [int(round((0 - low) / solid.p)) for low in solid.low[:2]]
    column = solid.field[middle[0], middle[1]] > 0
    assert solid.sums[REMOVED] == pytest.approx(2 * 40 * 6 * 4, rel=0.03)
    assert column.sum() * solid.p == pytest.approx(12, abs=0.6)       # 4 mm from above, 4 mm from below


def test_the_surface_is_closed():
    solid = block()
    cut(solid, [[-30, 16, 0], [30, 16, 0]])
    mesh = solid.mesh()
    triangles = np.asarray(next(v for k, v in mesh.items() if np.asarray(v).ndim == 2 and np.asarray(v).dtype.kind in "iu" and np.asarray(v).shape[1] == 3))
    edges = np.sort(np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]]), axis=1)
    assert (np.unique(edges, axis=0, return_counts=True)[1] % 2 == 0).all()


def test_a_part_that_cannot_be_is_said_so():
    for wrong, words in (({"stock": [[0, 0, 0], [10, 10, 0]]}, "corner"), ({"cell": 0.1, "stock": [[0, 0, 0], [300, 300, 300]]}, "cells"), ({"clampings": [{"at": [0, 0, 0], "turn": [[1, 0, 0], [0, 1, 0], [0, 0, 2]]}]}, "stiff"),
                         ({"wanted": [{"shape": "pyramid"}]}, "wanted")):
        with pytest.raises(BuilderError, match=words):
            block(**wrong)


@pytest.mark.parametrize("axes,held", [(3, 7), (4, 2), (5, 1)])
def test_the_more_axes_the_fewer_clampings(axes, held):
    text = millpaths.program(axes)
    assert len(millpaths.clampings(axes)) == held and len(re.findall(r"\(clamping ", text)) in (held, held - 1)
    assert ("A" in re.sub(r"\(.*?\)", "", text)) == (axes > 3) and (re.search(r"\bC-?\d", re.sub(r"\(.*?\)", "", text)) is not None) == (axes > 4)
    kept = EXAMPLES / "milling" / "valve-body" / f"job-{axes}axis.gcode"
    number = re.compile(r"-?\d+\.\d+")                           # what lies there is what the program makes, but for the last digit of another computer
    was = kept.read_text(encoding="utf-8")
    assert number.sub("#", was) == number.sub("#", text)
    assert [float(x) for x in number.findall(was)] == pytest.approx([float(x) for x in number.findall(text)], rel=0, abs=0.0011)


def test_the_five_axis_program_makes_the_part_without_a_gouge():
    done = millpaths.run_dry(5, millpaths.program(5), 2.0)
    assert done["crash"] == 0 and done["gouge"] == 0 and done["removed"] == pytest.approx(33520, rel=0.02)


@pytest.mark.parametrize("axes", [3, 4, 5])
def test_the_mills_are_right_as_they_are(axes):
    pytest.importorskip("mujoco")
    found = partkinds.check({**millmachines.mechanics(axes), "id": f"mill{axes}"})
    assert found["errors"] == [] and found["warnings"] == []
    assert {"part_removed", "part_left", "part_gouge", "part_crash"} <= {p["name"] for p in found["outputs"]}


@pytest.mark.skipif(renode_executable() is None or not (EXAMPLES / "milling" / "grblhal-f446-5axis.elf").is_file(), reason="needs Renode and the 5-axis grblHAL")
def test_five_axis_firmware_homes_takes_the_tool_and_cuts(tmp_path, monkeypatch):
    for key in ("PARTS", "EMULATIONS", "CACHE", "RUNS"):
        monkeypatch.setenv(f"EMBEDDYN_{key}_DIR", str(tmp_path / key.lower()))
    from embeddyn.agents.workbench import Workbench
    part = partkinds.save({**millmachines.machine(5), "id": "mill"})["part"]
    bench = Workbench()
    bench.call("project_new", {"path": str(tmp_path / "mill.yaml"), "duration_seconds": 10.0, "step_seconds": 0.002})
    bench.call("part_add", {"part": part, "name": "m"})
    signals = ["mill_machine.part_removed", "mill_machine.part_gouge", "mill_machine.part_crash", "mill_controller.errors", "mill_controller.lines"]
    assert bench.call("run", {"signals": signals, "wait_seconds": 300})["status"] == "done"
    end = {k: v[-1] for k, v in bench.call("read_run", {"signals": signals, "points": 12})["samples"].items()}
    assert end["mill_machine.part_removed"] > 300 and end["mill_controller.lines"] > 100
    assert end["mill_machine.part_gouge"] == end["mill_machine.part_crash"] == end["mill_controller.errors"] == 0
