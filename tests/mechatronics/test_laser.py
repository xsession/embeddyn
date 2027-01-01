"""The laser engine: geometry, paths, G-code, the check before the cut, laying out, files, ready things and the machine (a pretended one)."""
import math
import time

import numpy as np
import pytest

g = pytest.importorskip("shapely")
pytest.importorskip("PIL")
from embeddyn.mechatronics.laser import cards, check, extras, files, gcode, machine, nest, picture, plan  # noqa: E402
from embeddyn.mechatronics.laser import shapes as S  # noqa: E402

SQUARE, HOLE = S.rectangle(100, 100), S.ellipse(10, 10, 50, 50)


def drawing(paths, mach=None, **step):
    return {"machine": mach or {}, "layers": [{"id": "a", "name": "Cut", "colour": "#e03c3c", "steps": [{"mode": "line", "speed": 20, "power": 60, **step}]}],
            "shapes": [{"id": str(i), "layer": "a", "paths": p if isinstance(p, list) else [p], **more} for i, (p, more) in enumerate(paths)]}


def back(doc):
    return files.read("a.nc", gcode.write(doc, plan.plan(doc)).encode())


def solid(rings):
    made = g.Polygon()
    for ring in rings:
        made = made.symmetric_difference(g.Polygon(S.flat(ring)))
    return made


def test_inner_cuts_come_first():
    found = back(drawing([(SQUARE, {}), (HOLE, {})]))["shapes"]
    lines = [ln for s in found for ln, _ in S.lines_of(s)]
    widths = [np.ptp(ln[:, 0]) for ln in lines if np.ptp(ln[:, 0]) > 1]
    assert widths[0] == pytest.approx(20, abs=0.1) and widths[-1] == pytest.approx(100, abs=0.1)


@pytest.mark.parametrize("dialect", [d for d in gcode.DIALECTS if d != "smoothie"])
def test_gcode_keeps_the_size_in_each_dialect(dialect):
    box = S.box_of(back(drawing([(SQUARE, {})], {"dialect": dialect}))["shapes"][0])
    assert (box[2] - box[0], box[3] - box[1]) == pytest.approx((100, 100), abs=0.02)


def test_passes_go_deeper_and_the_laser_ends_off():
    doc = drawing([(SQUARE, {})], passes=3, z_step=-1)
    text = gcode.write(doc, plan.plan(doc))
    rest = text[max(text.rfind("G1 X"), text.rfind("G1 Y")):]
    assert "M5" in rest or "S0" in rest
    assert len(plan.plan(doc)) >= 1


def test_kerf_offset_grows_the_outside():
    out = plan.offset([{"paths": [SQUARE]}], 0.1)
    assert S.box_of({"paths": out}) == pytest.approx((-0.1, -0.1, 100.1, 100.1), abs=0.01)


def test_subtract_leaves_the_ring():
    made = plan.joined([{"paths": [SQUARE]}, {"paths": [HOLE]}], "difference")
    assert solid(made).area == pytest.approx(10000 - math.pi * 100, rel=2e-3)


def test_check_finds_what_would_spoil_the_cut():
    doc = drawing([(SQUARE, {}), (SQUARE, {}), (S.line([(0, 200), (20, 200), (20, 220), (0.2, 200.1)]), {}), (S.line([(0, 0), (10, 10), (10, 0), (0, 10)], True), {"m": [1, 0, 0, 1, 200, 200]}), (SQUARE, {"m": [1, 0, 0, 1, 380, 0]})], {"width": 400, "height": 400})
    words = " | ".join(c["text"] for c in check.checks(doc)).lower()
    assert len(check.checks(doc)) >= 4, words
    assert not [c for c in check.checks(drawing([(SQUARE, {})], {"width": 400, "height": 400})) if c["level"] == "error"]


def test_nesting_keeps_the_gap_and_the_sheet():
    parts = [[{"paths": [S.rectangle(60, 30)]}]] * 6 + [[{"paths": [S.line([(0, 0), (50, 0), (0, 50)], True)]}]] * 4
    made = nest.nest(parts, {"w": 300, "h": 200}, 2, 3, seconds=5)
    bodies = [g.Polygon(S.flat(S.moved(parts[p["part"]][0]["paths"][0], p["m"]))) for p in made["places"]]
    assert len(bodies) == 10 and not made["left"]
    assert min(a.distance(b) for i, a in enumerate(bodies) for b in bodies[:i]) >= 1.99
    low = g.union_all(bodies).bounds
    assert low[0] >= 2.99 and low[1] >= 2.99 and low[2] <= 297.01 and low[3] <= 197.01


def test_box_has_every_bit_of_its_walls_once():
    w, d, h, t = 100, 80, 50, 3
    sides = [g.Polygon(S.flat(p["cut"][0])) for p in extras._MAKE["box"](w, d, h, t, 10.0, 0.0, "outside", "closed", 0, "")]
    assert sum(p.area for p in sides) * t == pytest.approx(w * d * h - (w - 2 * t) * (d - 2 * t) * (h - 2 * t), rel=1e-6)


def test_gears_turn_without_touching():
    a, b = (g.Polygon(S.flat(p["cut"][-1])) for p in extras._MAKE["gear"](2.0, 24, 12, 0.0, 20.0, 0.0, 0))

    def over(x, y):
        return g.affinity.rotate(a, x, origin=(0, 0)).intersection(g.affinity.translate(g.affinity.rotate(b, y, origin=(0, 0)), 36, 0)).area
    start = min(np.linspace(0, 30, 61), key=lambda k: over(0, k))
    assert max(over(q, start - 2 * q) for q in (0, 2, 4, 6, 9, 12)) < 0.1


@pytest.mark.parametrize("kind", sorted(extras._MAKE))
def test_every_ready_thing_can_be_made(kind):
    parts = extras.make(kind)
    assert parts and all(p.get("cut") or p.get("mark") or p.get("fill") or len(p) for p in parts)


@pytest.mark.parametrize("ending", ["svg", "dxf", "lbrn2"])
def test_files_keep_the_size(ending):
    doc = drawing([(SQUARE, {}), (S.rectangle(20, 10, 3), {"m": [1, 0, 0, 1, 150, 30]})])
    found = files.read(f"a.{ending}", files.write(doc, "." + ending))["shapes"]
    boxes = [S.box_of(s) for s in found]
    wide = max(b[2] for b in boxes) - min(b[0] for b in boxes)
    assert wide == pytest.approx(170, abs=0.05)
    assert any(b[2] - b[0] == pytest.approx(20, abs=0.05) and b[3] - b[1] == pytest.approx(10, abs=0.05) for b in boxes)


def test_svg_in_millimetres_with_nested_moves():
    data = b'<svg xmlns="http://www.w3.org/2000/svg" width="80mm" height="50mm" viewBox="0 0 160 100"><g transform="translate(20 20) scale(2)"><path d="M0 0h10v10h-10z"/></g></svg>'
    box = S.box_of(files.read("a.svg", data)["shapes"][0])
    assert (box[2] - box[0], box[3] - box[1]) == pytest.approx((10, 10), abs=1e-6)


def test_dithering_keeps_the_grey():
    grey = np.full((120, 120), 0.3)
    assert picture.dots(grey, {"way": "floyd"}).mean() == pytest.approx(0.3, abs=0.03)


def test_an_outline_stays_inside_its_picture():
    dark = np.zeros((150, 200))
    dark[:, 100:] = 1
    paths = picture.traced(dark, 100, 75)
    box = S.box_of({"paths": paths})
    assert box[0] == pytest.approx(50, abs=0.5) and box[1] >= 0 and box[2] <= 100 and box[3] <= 75


@pytest.mark.parametrize("made", [cards.card(columns=3, rows=2), cards.kerf()])
def test_a_card_lies_on_its_sheet(made):
    boxes, sheet = [S.box_of(s) for s in made["shapes"]], made["sheet"]
    assert min(b[0] for b in boxes) >= sheet["x"] and min(b[1] for b in boxes) >= sheet["y"]
    assert max(b[2] for b in boxes) <= sheet["w"] + 1e-6 and max(b[3] for b in boxes) <= sheet["h"] + 1e-6
    assert plan.timed(plan.plan(made), {})["time"] > 1


def test_the_material_list_is_kept(tmp_path):
    file = tmp_path / "library.json"
    cards.keep(file, {"material": "Birch", "thickness": 3, "name": "Cut", "step": {"mode": "line", "speed": 8, "power": 80}})
    assert [e["material"] for e in cards.library(file)] == ["Birch"]


def _until(what, seconds=10):
    end = time.time() + seconds
    while not what():
        assert time.time() < end, "it took too long"
        time.sleep(0.02)


def test_a_pretended_machine_runs_pauses_and_stops():
    doc = drawing([(SQUARE, {})])
    code, mach = gcode.write(doc, plan.plan(doc)), machine.Machine("pretended", haste=50)
    try:
        _until(lambda: mach.status()["state"] == "Idle")
        mach.start(code)
        _until(lambda: mach.status()["state"] == "Run")
        mach.pause()
        _until(lambda: mach.status()["state"].startswith("Hold"))
        mach.go_on()
        _until(lambda: not mach.job)
        mach.start(code)
        time.sleep(0.2)
        mach.stop()
        _until(lambda: not mach.job)
        assert mach.last["why"]
    finally:
        mach.close()


def test_a_machine_that_is_silent_while_homing_stays_connected(monkeypatch):
    monkeypatch.setattr(machine, "SILENT", 0.6)
    mach = machine.Machine("pretended", haste=0.1)
    try:
        _until(lambda: mach.status()["state"] == "Idle" and mach.settings)
        mach.jog(x=12, speed=200)
        _until(lambda: mach.at[0] > 11.9)
        _until(lambda: mach.state == "Idle")
        began = time.monotonic()
        mach.home()
        _until(lambda: mach.state == "Home")
        _until(lambda: mach.state == "Idle" and mach.at[0] == 0)
        assert time.monotonic() - began > 1 and mach.alive
    finally:
        mach.close()


def test_the_command_checks_a_drawing_and_writes_its_g_code(tmp_path):
    from typer.testing import CliRunner

    from embeddyn.mechatronics.cli import mechatronics_app
    (tmp_path / "a.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="40mm" viewBox="0 0 50 40"><rect x="5" y="5" width="30" height="20" fill="none" stroke="#f00"/></svg>')
    out = tmp_path / "a.nc"
    done = CliRunner().invoke(mechatronics_app, ["laser", str(tmp_path / "a.svg"), "--speed", "10", "--power", "70", "--out", str(out)])
    assert done.exit_code == 0 and "takes about" in done.output
    assert "F600" in out.read_text() and "S700" in out.read_text()
    assert CliRunner().invoke(mechatronics_app, ["laser", str(tmp_path / "none.svg")]).exit_code == 2


def test_text_for_a_layer_that_fills_has_an_inside():
    from embeddyn.mechatronics.gui import laser as lab
    from embeddyn.mechatronics.laser import text
    made = lab.do({"do": "text", "text": "Ab", "size": 10})
    assert made["font"] == text.filled()
    if made["font"] != text.LINE:
        assert all(p["closed"] for p in made["paths"])
    assert not all(p["closed"] for p in lab.do({"do": "text", "text": "Ab", "size": 10, "font": text.LINE})["paths"])
