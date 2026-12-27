"""Heat, coolant, chips and feeds of what a mill cuts (cutheat.py, chips.py, gcodeopt.py), against values worked out by hand."""
from __future__ import annotations

import math

import numpy as np
import pytest

from embeddyn.mechatronics import chips, cutheat, gcodeopt, solidwork
from embeddyn.mechatronics.gui.builder import BuilderError
from embeddyn.mechatronics.senses import reader

TOOL = {"name": "flat 6", "shape": "flat", "across": 6, "long": 30, "teeth": 2}
UP = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)            # the part's z looks up
HERE = np.zeros(3)


def row_of(material, coolant=None, stock=((-20, -20, 0), (20, 20, 20)), **more):
    raw = {"stock": [list(v) for v in stock], "material": material, "coolant": coolant or {}, "tools": [TOOL], "clampings": [{"at": [0, 0, 0], "turn": UP.tolist(), "hold": more.pop("hold", [])}], **more}
    return {"name": "part", "kind": "solid", "tip": [0, -90, 0], **solidwork.written_out(raw, reader(raw, {}, "x")[0], "x", {"n": 3})}


def block(*a, **k):
    return solidwork.Solid(row_of(*a, **k))


def test_materials_by_name_number_and_formula():
    assert row_of("steel")["material"] == "steel" and row_of(1)["material"] == "foam" and row_of("n")["material"] == "aluminium"
    for wrong in ("wood", 0, 99, 2.5):
        with pytest.raises(BuilderError, match="no material"):
            row_of(wrong)
    with pytest.raises(BuilderError, match="no coolant"):
        row_of("pom", {"kind": "beer"})
    assert set(chips.FORMS) == set(cutheat.MATERIALS)


def test_weiner_has_its_limits():
    assert cutheat.into_part(1e-6) == pytest.approx(1, abs=0.01)
    assert cutheat.into_part(400) == pytest.approx(1 / 400, rel=0.02)      # 1 / (4 y), y = number / 4
    assert cutheat.into_part(159.9) == pytest.approx(cutheat.into_part(160.1), rel=0.02)


def test_a_cut_takes_the_power_of_kienzle():
    steel = cutheat.MATERIALS["steel"]
    c = cutheat.cut_of(steel, TOOL, 100, 10, 2, 6000)                    # 5 mm of 6 mm wide, 0.05 mm a tooth
    inside = math.acos(1 - 2 * 5 / 6)
    chip = 0.05 * 2 * 5 / (6 * inside)
    assert c["chip"] == pytest.approx(chip) and c["power"] == pytest.approx(1500 * chip ** -0.22 * 100 / 1000)
    assert c["part"] + c["tool"] < c["power"]
    edges = {}
    for m, q in cutheat.MATERIALS.items():                               # 3 mm of 6 mm wide, with the speed and the chip of the table
        spin = q["speed"] * 1000 / math.pi / 6
        feed = q["chip"] * 6 * 2 * spin / 60
        edges[m] = cutheat.cut_of(q, TOOL, feed * 3 * 2, feed, 2, spin)["edge"]
    assert edges["foam"] < 100 and edges["pom"] < 165 and edges["aluminium"] < edges["steel"] < edges["titanium"]


def test_pom_is_cut_with_the_forces_that_were_measured():
    """Hakmi et al. 2024, table 3: feed mm, depth mm, angle of the edge, N."""
    pom = cutheat.MATERIALS["pom"]
    for f, a, x, force in ((0.08, 0.8, 45, 13.56), (0.14, 1.6, 45, 45.65), (0.20, 2.4, 75, 80.71), (0.24, 3.2, 75, 113.04), (0.08, 3.2, 45, 59.71), (0.24, 0.8, 75, 35.25)):
        assert pom["kc"] * (f * math.sin(math.radians(x))) ** -pom["mc"] * a * f == pytest.approx(force, rel=0.2)


def test_the_bare_surface_and_cooling_in_air():
    s = block("aluminium", stock=((-20, -20, 0), (20, 20, 40)))
    h = s.heat
    assert h.bare.sum() == pytest.approx(9600, rel=0.03)
    h.warm[h.solid_] = 100.0
    began = h.stays()
    for t in np.arange(0, 60.5, 0.5):
        h.go(t, 0, UP, HERE, HERE, HERE, False)
    tau = h.stored * 64000 / (cutheat.STILL_AIR * 1e-6 * 9600)
    assert h.tells()[4] == pytest.approx(22 + 78 * math.exp(-60 / tau), abs=0.5)
    assert h.stays() + h.books["air"] == pytest.approx(began)


@pytest.mark.parametrize("material", ["foam", "aluminium"])
def test_what_holds_it_draws_heat_and_never_makes_it(material):
    h = block(material, hold=[[[-25, -25, -10], [25, 25, 0]]]).heat
    h.warm[h.solid_] = 60.0
    began = h.stays()
    for t in np.arange(0, 20, 0.7):
        h.go(t, 0, UP, HERE, HERE, HERE, False)
        assert 21.99 < h.warm.min() and h.warm.max() <= 60.001
    assert h.books["seat"] > 0 and h.stays() + h.books["air"] + h.books["seat"] == pytest.approx(began, rel=1e-6)


@pytest.mark.parametrize("kind", ["emulsion", "oil", "air"])
def test_coolant_carries_the_heat_to_its_tank(kind):
    def after(kind):
        h = block("aluminium", {"kind": kind}).heat
        h.warm[h.solid_] = 100.0
        began = h.stays()
        for t in np.arange(0, 1.2, 0.02):
            h.go(t, 0, UP, HERE, np.array([30.0, 50, 20]), np.array([0, 20.0, 0]), True)
        return h, began
    h, began = after(kind)
    assert h.tells()[4] < after("none")[0].tells()[4] - (0.5 if kind != "emulsion" else 3)
    assert h.stays() + sum(h.books[k] for k in ("air", "seat", "liquid")) == pytest.approx(began, rel=1e-6)
    if h.wets:
        capacity = h.fluid[0] * h.fluid[1] * 1e-9                          # J/(mm3 K)
        each = h.coolant["flow"] / 60 * 1e6 / (cutheat.PARCELS / 0.5)
        tank = (h.tank - 22) * h.coolant["tank"] * 1e6 * capacity
        flies = float((h.hot - 22).sum()) * each * capacity
        assert tank + flies + h.film.sum() == pytest.approx(h.books["liquid"] + h.books["pump"] - h.books["tank_air"], rel=0.02)


def test_foam_floats_and_iron_falls():
    foam, iron = chips.sinks(35, 0.1), chips.sinks(7200, 0.1)
    assert foam < 0.25 and iron > 3
    assert chips.flutes("pom", TOOL, 30, 2, 24000) == pytest.approx(12 / 2.8 * chips.flutes("iron", TOOL, 30, 2, 24000))
    assert chips.flutes("pom", TOOL, 200, 30, 24000, True) > 0


def drive(s, lines, speed=30.0, spin=20000, cool=0.0, after=0.6):
    t, at = 0.0, np.array(lines[0], float)
    for goal in lines[1:]:
        goal = np.array(goal, float)
        many = max(1, round(np.linalg.norm(goal - at) / speed / 0.01))
        for k in range(1, many + 1):
            p = at + (goal - at) * k / many
            t += 0.01
            s.go(t, UP @ p, np.array([0, 1.0, 0]), [spin, 1, 1, cool])
        at = goal
    for _ in range(round(after / 0.01)):
        t += 0.01
        s.go(t, UP @ at, np.array([0, 1.0, 0]), [spin, 1, 1, cool])
    return t


def test_chips_are_neither_lost_nor_made():
    far = {}
    for material in ("foam", "iron"):
        s = block(material, around=[[[-100, -12, -100], [100, 0, 100]]])
        drive(s, [(-28, 0, 14), (28, 0, 14), (28, 0, 40)])
        c = s.chips
        assert s.sums[0] == pytest.approx(56 / 56 * 40 * 6 * 6, rel=0.1)
        assert sum(c.places().values()) == pytest.approx(s.sums[0], abs=2 * c.each)
        assert c.made == pytest.approx(s.sums[0]) and c.pile.sum() == pytest.approx((c.cell >= 0).sum() * c.each * c.loose)
        far[material] = (c.gone["pan"] + c.gone["off the machine"]) / c.made
        assert np.isfinite(c.at).all()
    assert far["foam"] < 0.1 < 0.5 < far["iron"]


def test_a_pocket_without_air_keeps_chips_and_a_hose_takes_the_foam():
    ways = [(0, 0, 25), (0, 0, 8), (6, 0, 8), (6, 6, 8), (-6, 6, 8), (-6, -6, 8), (6, -6, 8), (6, 0, 8), (0, 0, 8), (0, 0, 40)]
    kept = {}
    for kind in ("none", "suction"):
        s = block("foam", {"kind": kind, "at": [0, 0, 0]}, around=[[[-100, -12, -100], [100, 0, 100]]])
        drive(s, ways, cool=1.0)
        kept[kind] = s.chips
    assert kept["none"].tells()[1] > 5 * max(1.0, kept["suction"].tells()[1]) and kept["suction"].gone["sucked"] > 0.8 * kept["suction"].made
    assert any(r["what"] == "air" for r in kept["none"].report()) and kept["none"].heaps()


def test_a_thin_shaving_has_a_finite_depth():
    s = block("aluminium")
    drive(s, [(-28, 0, 19.98), (28, 0, 19.98)])
    assert np.isfinite(s.heat.tells()).all() and np.isfinite(s.chips.tells()).all() and np.isfinite(s.chips.at).all()


PROGRAM = """$11=0.02
G21 G90
M3 S9000
; slot
G0 X-28 Y0 Z30
G1 Z16 F600
G1 X28 F6000
G0 Z30
; arc
G0 X-10 Y0
G1 Z17 F300
G2 X10 Y0 I10 J0 F900
G0 Z40
M5
"""


def test_the_reader_knows_arcs_inches_and_what_it_does_not_know():
    row = row_of("aluminium")
    job = gcodeopt.read(PROGRAM, row, HERE)
    arc = [q for q in job["pieces"] if q["arc"]]
    assert sum(q["far"] for q in arc) == pytest.approx(math.pi * 10, rel=0.01) and all(np.hypot(*q["to"][:2]) == pytest.approx(10) for q in arc)
    assert max(q["to"][1] for q in arc) == pytest.approx(10, abs=0.1)                      # clockwise from the left: over the top
    inch = gcodeopt.read("G20\nM3 S5000\nG0 X0 Y0 Z1\nG1 X1 F10\nG91\nG1 X-0.5", row, HERE)
    assert inch["pieces"][-1]["to"][0] == pytest.approx(12.7) and inch["pieces"][-1]["feed"] == pytest.approx(254)
    for wrong in ("G41 X1", "G81 X1 Z-3", "M98 P100"):
        with pytest.raises(gcodeopt.NotRead):
            gcodeopt.read(f"G1 X0 F100\n{wrong}", row, HERE)


def test_the_time_counts_the_ramps():
    job = gcodeopt.read("$110=6000\n$120=500\nG0 X0 Y0 Z100\nG1 X100 F6000", row_of("pom"), HERE)
    # 100 mm/s with 500 mm/s2: 0.2 s and 10 mm up, as much down, 80 mm between
    assert gcodeopt.times(job).sum() == pytest.approx(1.2, abs=0.01)


def test_the_optimizer_keeps_the_way_and_the_limits():
    row = row_of("aluminium", {"kind": "emulsion"})
    made = gcodeopt.optimize(PROGRAM, row, HERE, verify=True)
    a, b = gcodeopt.read(PROGRAM, row, HERE), gcodeopt.read(made["text"], row, HERE)
    ends = lambda job: {(round(q["to"][0], 2), round(q["to"][1], 2), round(q["to"][2], 2)) for q in job["pieces"] if q["part"] == 1.0}      # noqa: E731
    assert ends(a) <= ends(b) and "M8" in made["text"] and "M9" in made["text"]
    assert made["after"]["removed"] == pytest.approx(made["before"]["removed"], rel=0.01)
    assert made["before"]["most"]["load"] > 500 > 400 * 1.1 >= made["after"]["most"]["load"]        # the slot at 6 m/min is too much for 500 W
    assert made["after"]["most"]["bend"] < 0.115 and made["after"]["most"]["edge"] < 0.95 * 582
    again = gcodeopt.optimize(made["text"], row, HERE, verify=False)
    assert again["after"]["seconds"] == pytest.approx(made["after"]["seconds"], rel=0.05)


def test_what_cannot_be_cut_is_said():
    made = gcodeopt.optimize(PROGRAM.replace("Z16", "Z2"), row_of("titanium"), HERE, {"rough": 0.03}, verify=False)
    assert made["wrong"] and made["wrong"][0]["value"] > made["wrong"][0]["limit"] and made["wrong"][0]["name"] == "slot"
    with pytest.raises(ValueError, match="which material"):
        gcodeopt.optimize(PROGRAM, {**row_of("pom"), "material": None}, HERE)


def test_the_views_can_be_read():
    s = block("aluminium", {"kind": "emulsion"})
    drive(s, [(-28, 0, 14), (0, 0, 14)], cool=1.0, after=0.05)
    raw = s.packed("heat")
    points, bands = np.frombuffer(raw, "<u4", 2)
    low, high = np.frombuffer(raw, "<f4", 2, 8)
    many = np.frombuffer(raw, "<u4", bands, 16)
    assert bands == solidwork.BANDS and high > low >= 21 and len(raw) == 16 + 4 * bands + 24 * points + 12 * many.sum()
    loose = s.packed("loose")
    drops = int(np.frombuffer(loose, "<u4", 1)[0])
    flakes = int(np.frombuffer(loose, "<u4", 1, 4 + 24 * drops)[0])
    assert drops > 0 and flakes > 0 and len(loose) == 8 + 24 * drops + 20 * flakes


def test_wet_chips_do_not_fly_as_dust():
    floats = {}
    for cool in (0.0, 1.0):
        s = block("foam", {"kind": "emulsion"})
        drive(s, [(-28, 0, 14), (0, 0, 14)], cool=cool, after=0.05)
        floats[cool] = any(r["what"] == "air" for r in s.chips.report())
    assert floats == {0.0: True, 1.0: False}


def test_the_window_finds_the_block_and_its_program(tmp_path):
    from embeddyn.mechatronics.gui import millingjobs
    (tmp_path / "a.gcode").write_text(PROGRAM)
    (tmp_path / "board.resc").write_text("$job?=$ORIGIN/a.gcode\n")
    (tmp_path / "all.resc").write_text("include @$ORIGIN/board.resc\n")
    assert millingjobs.job_of({"script": "all.resc"}, tmp_path) == tmp_path / "a.gcode"
    assert millingjobs.job_of({"script": "all.resc", "variables": {"job": f"@{tmp_path}/b.gcode"}}, tmp_path) == tmp_path / "b.gcode"
    raw = {k: v for k, v in row_of("aluminium").items() if k in ("stock", "material", "tools", "clampings", "want")}
    raw["clampings"] = [{"at": [0, 0, 0], "turn": UP.tolist(), "hold": []}]
    doc = {"links": [{"name": "frame", "parts": [{"shape": "box", "size": [50, 10, 50], "at": [0, -5, 0], "mass": 5}]}, {"name": "ram", "parent": "frame", "joint": "slide", "axis": "y", "drive": "position", "strength": 100, "low": -100, "high": 100, "parts": [{"shape": "box", "size": [20, 20, 20], "at": [0, 0, 0], "mass": 1}]}], "works": [{"name": "part", "kind": "solid", "tool": "ram", "tip": [0, -90, 0], "table": "frame", **raw}]}
    (tmp_path / "mill.py").write_text(f"from embeddyn.mechatronics.mechanism import Mechanism\n\n\nclass Mill(Mechanism):\n    doc = {doc!r}\n")
    body = {"root": str(tmp_path), "machine": {"model": "mill.py:Mill"}, "controller": {"options": {"script": "all.resc"}}}
    seen = millingjobs.do({**body, "do": "look"})
    assert seen["material"] == "aluminium" and seen["there"] and len(seen["materials"]) == 8
    name = millingjobs.do({**body, "do": "start", "material": "pom", "verify": False})["id"]
    import time
    for _ in range(300):
        if (now := millingjobs.do({"do": "status", "id": name}))["state"] != "working":
            break
        time.sleep(0.1)
    assert now["state"] == "done", now
    kept = [millingjobs.do({"do": "keep", "id": name, "project": str(tmp_path / "p.yaml")})["path"] for _ in range(2)]
    assert kept[0] == kept[1] == str(tmp_path / "jobs" / "a-pom.gcode")
    with pytest.raises(ValueError, match="mills no block"):
        millingjobs.do({"do": "look", "root": str(tmp_path), "machine": {}})
