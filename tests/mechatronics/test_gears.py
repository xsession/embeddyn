"""Gears and pulleys: teeth that fit into each other, closed bodies, speeds, belts, the searches, files, and what the Lab and the command do with them."""
import io
import json
import math
import zipfile

import numpy as np
import pytest

shapely = pytest.importorskip("shapely")
pytest.importorskip("scipy")
from typer.testing import CliRunner  # noqa: E402

from embeddyn.mechatronics.gears import belts, drive, files, parts, solids, teeth, wizard  # noqa: E402
from embeddyn.mechatronics.gui import gears as lab  # noqa: E402


def gear(name="1", **more):
    return {"id": name, "kind": "gear", "backlash": 0, **more}


def sections(rows):
    return [(p["id"] + p["name"], shapely.Polygon(p["rings"][0], p["rings"][1:])) for p in files.front(drive.solved({"parts": rows}))["parts"]]


def mesh_ok(rows, most=0.0005):
    """In several positions no tooth cuts into another, and the flanks are close to each other."""
    for turn in (0, 3.3, 7.1, 11.9):
        found = sections([{**rows[0], "angle": turn}, *rows[1:]])
        for i, (a, one) in enumerate(found):
            for b, two in found[i + 1:]:
                assert one.intersection(two).area < most, (a, b, turn)
        if len(found) == 2 and not any(one.contains(shapely.Point(two.centroid)) for (_, one), (_, two) in (found, found[::-1])):
            assert found[0][1].distance(found[1][1]) < 0.01


@pytest.mark.parametrize("rows", [
    [gear(teeth=17), gear("2", teeth=31, parent="1", angle=40)], [gear(teeth=12, x=0.3), gear("2", teeth=12, x=0.2, parent="1", angle=100)], [gear(teeth=8, bore_d=2), gear("2", teeth=40, parent="1")],
    [gear(teeth=17, shape="helical"), gear("2", teeth=31, parent="1", angle=40)], [gear(teeth=15), {"id": "2", "kind": "internal", "teeth": 40, "parent": "1", "angle": 77}],
    [{"id": "1", "kind": "internal", "teeth": 40, "backlash": 0}, gear("2", teeth=15, parent="1", angle=30)], [gear(teeth=17, x=0.3), {"id": "2", "kind": "rack", "teeth": 10, "parent": "1", "angle": -70}]])
def test_teeth_fit_without_cutting_into_each_other(rows):
    mesh_ok(rows)


@pytest.mark.parametrize("sun,planet,ring,count", [(12, 9, 30, 3), (15, 15, 45, 4), (13, 11, 36, 1), (20, 10, 40, 5)])
def test_planets_fit_between_sun_and_ring(sun, planet, ring, count):
    mesh_ok([{"id": "1", "kind": "planetary", "sun": sun, "planet": planet, "ring": ring, "planets": count, "backlash": 0, "bore_d": 3, "planet_bore": 2}])


def test_the_involute_and_the_sizes_of_a_known_gear():
    s = teeth.Size(20, 1.0)
    assert [round(2 * v, 3) for v in (s.r, s.rb, s.ra, s.rf)] == [20, 18.794, 22, 17.5]
    assert teeth.uninv(teeth.inv(0.3)) == pytest.approx(0.3)
    facts = {row[0]: row[1] for group in drive.facts(*(lambda f: (f["rows"][0], f))(drive.solved({"parts": [gear()]}))) for row in group["rows"]}
    assert facts["Measured over 3 teeth"] == pytest.approx(7.660, abs=0.001)            # the table value of span measurement for 20 teeth, module 1


BODIES = [gear(hub="high", hub_d=20, screws="90", nut=True, key=True, chamfer=0.3, teeth=30), gear(teeth=60, web="ribs", web_side="both", hub="high"), gear(teeth=50, holes=6, holes_pcd=30, holes_kind="sink"), gear(teeth=40, bore="608", face=20, double=True), gear(shape="herringbone", bore="dshaft"),
          {"id": "1", "kind": "internal", "teeth": 40, "ring_holes": 6}, {"id": "1", "kind": "rack", "teeth": 6, "rack_holes": 2, "rack_kind": "sink", "rack_hole_d": 2, "rack_head_d": 4}, {"id": "1", "kind": "bevel", "module": 2, "hub": "low"}, {"id": "1", "kind": "planetary", "shape": "helical"},
          {"id": "1", "kind": "timing", "flange": "both", "hub": "high", "hub_d": 16}, {"id": "1", "kind": "belt", "belt_type": "vee", "grooves": 2, "od": 40}, {"id": "1", "kind": "belt", "belt_type": "flat", "flat_face": "crown", "od": 40}, {"id": "1", "kind": "belt", "split": True}]


@pytest.mark.parametrize("part", BODIES, ids=lambda p: p["kind"] + "-" + "-".join(k for k in p if k not in ("id", "kind", "backlash", "teeth")))
def test_bodies_are_closed_and_step_has_the_same_edges(part):
    found = drive.solved({"parts": [part]})
    for row in files.solids_of(found):                                # says itself when one is open
        assert solids.volume(row["mesh"]) > 0
        points, faces = files._faces(np.asarray(row["mesh"], float))
        edges = [(a, b) for _, loops in faces for loop in loops for a, b in zip(loop, [*loop[1:], loop[0]])]
        assert sorted(edges) == sorted((b, a) for a, b in edges)      # each edge once in each direction: a closed shell
        for normal, loops in faces:
            assert all(np.abs((points[loop] - points[loops[0][0]]) @ normal).max() < 3e-4 for loop in loops)


@pytest.mark.parametrize("profile", belts.PROFILES)
def test_every_belt_profile_gives_a_pulley(profile):
    size = belts.sizes(profile, 24)
    assert size["pd"] == pytest.approx(24 * size["pitch"] / math.pi) and size["od"] == pytest.approx(size["pd"] - 2 * size["u"])
    ring = shapely.Polygon(belts.outline(profile, 24))
    r = np.hypot(*np.array(ring.exterior.coords).T)
    assert ring.is_valid and r.max() == pytest.approx(size["od"] / 2, abs=0.02) and r.min() == pytest.approx(size["foot"] / 2, abs=0.06)
    assert size["note"]


def test_belt_length_and_whole_belts():
    assert belts.length(10, 10, 50) == pytest.approx(100 + 20 * math.pi)
    assert belts.length(20, 10, belts.distance(20, 10, 300)) == pytest.approx(300)
    assert belts.distance(20, 10, 60) is None
    rows = [{"id": "1", "kind": "timing"}, {"id": "2", "kind": "timing", "teeth": 40, "parent": "1", "mount": "belt"}]
    loop = drive.solved({"parts": rows, "rpm": 100})
    assert loop["belts"][0]["belt_teeth"] == pytest.approx(round(loop["belts"][0]["belt_teeth"])) and loop["rows"][1]["rpm"] == pytest.approx(50)


def test_speeds_torque_and_shared_settings():
    rows = [gear(teeth=12), gear("2", teeth=36, parent="1"), gear("3", teeth=12, parent="2", mount="coax"), gear("4", teeth=48, parent="3", module=3), {"id": "5", "kind": "rack", "parent": "3", "angle": 90}]
    found = drive.solved({"parts": rows, "driver": "1", "rpm": 120, "load": {"kind": "torque", "value": 1}})
    assert [round(o["rpm"], 6) for o in found["rows"][:4]] == [120, -40, -40, 10]
    assert found["rows"][3]["torque"] == pytest.approx(12) and found["rows"][3]["p"]["module"] == 1           # two that run together share the module
    assert abs(found["rows"][4]["v"]) == pytest.approx(40 / 60 * math.pi * 12)
    assert drive.solved({"parts": rows, "driver": "4", "rpm": 10})["rows"][0]["rpm"] == pytest.approx(120)
    w = drive.willis({"sun": 12, "planet": 9, "ring": 30}, "ring", "sun")
    assert w["carrier"] == pytest.approx(12 / 42)
    assert drive.willis({"sun": 12, "planet": 9, "ring": 30}, "carrier", "sun")["ring"] == pytest.approx(-12 / 30)


@pytest.mark.parametrize("rows,part,text", [
    ([gear(teeth=10, bore_d=9)], "1", "wall"), ([gear(), gear("2", parent="9")], "2", "not there"), ([gear(parent="2"), gear("2", parent="1")], "1", "circle"), ([{"id": "1", "kind": "rack"}, gear("2", parent="1")], "2", "rack"),
    ([{"id": "1", "kind": "planetary", "sun": 12, "planet": 9, "ring": 31}], "1", "multiple of 3"), ([gear(module="x")], "1", "number"), ([gear(module=float("nan"))], "1", "")])
def test_what_cannot_be_is_said_with_its_part(rows, part, text):
    with pytest.raises(drive.Wrong) as error:
        drive.solved({"parts": rows})
    assert error.value.part == part and text in str(error.value)
    assert lab.scene({"parts": rows}, [])["part"] == part


def test_searches_keep_to_ratio_and_room():
    for p in wizard.plans("gearbox", {"rpm": 120, "out": 10, "room": "box", "long": 90, "wide": 60, "high": 30}):
        last = drive.solved(p["design"])["rows"][-1]
        assert abs(last["rpm"]) == pytest.approx(10, rel=0.021) and max(p["size"][:2]) <= 90 and min(p["size"][:2]) <= 60
    plans = wizard.plans("gearbox", {"out": 10, "room": "distance", "distance": 50})
    assert plans and all(p["distance"] == pytest.approx(50, abs=1e-6) for p in plans)
    for p in wizard.plans("planetary", {"rpm": 120, "out": 30, "outer": 80}):
        assert p["outer"] <= 80 + 1e-6 and abs(p["ratio"]) == pytest.approx(4, rel=0.021) and drive.solved(p["design"])
    for p in wizard.plans("timing", {"rpm": 120, "out": 40, "long": 140, "high": 60}):
        box = lab.scene(p["design"], [])
        tips = [box["parts"][i]["tip"] for i in "12"]
        assert p["distance"] + sum(tips) <= 140.01 and p["belt"] == int(p["belt"])
    for p in wizard.plans("belt", {"room": "length", "length": 220}):
        assert drive.solved(p["design"])["belts"][0]["length"] == pytest.approx(220, abs=0.01)
    with pytest.raises(ValueError):
        wizard.plans("nothing", {})


def test_files(tmp_path):
    doc = {"name": "two gears", "parts": [gear(teeth=20), gear("2", teeth=30, parent="1")]}
    data, name = files.write(doc, "stl")
    assert name == "two-gears-stl.zip" and len(zipfile.ZipFile(io.BytesIO(data)).namelist()) == 2
    assert files.write(doc, "stl", ["2"])[1].endswith("30t.stl")
    planets, _ = files.write({"parts": [{"id": "1", "kind": "planetary"}]}, "stl")
    listed = zipfile.ZipFile(io.BytesIO(planets)).namelist()
    assert len(listed) == 3 and any(n.endswith("planet-x3.stl") for n in listed)
    step, _ = files.write(doc, "step")
    assert step.count(b"MANIFOLD_SOLID_BREP") == 2 and step.endswith(b"END-ISO-10303-21;\n")
    assert files.write(doc, "dxf")[0].count(b"\nCIRCLE\n") == 2 and b"CIRCLE" not in files.write(doc, "dxf", None, True)[0]
    assert files.write(doc, "svg")[0].count(b"<circle") == 2
    with pytest.raises(ValueError):
        files.write(doc, "obj")


def test_step_is_read_back_by_solidcraft():
    from embeddyn.mechatronics.gui import mechanical
    from embeddyn.mechatronics.slicing import meshes
    if not mechanical.cli():
        pytest.skip("SolidCraft is not built here")
    doc = {"parts": [{"id": "1", "kind": "rack", "teeth": 5, "rack_holes": 2, "rack_kind": "sink", "rack_hole_d": 2, "rack_head_d": 4}]}
    want = sum(solids.volume(r["mesh"]) for r in files.solids_of(drive.solved(doc)))
    got = [meshes.facts(body) for _, body in meshes.read("a.step", files.write(doc, "step")[0])]
    assert len(got) == 1 and got[0]["open_edges"] == 0 and got[0]["volume"] * 1000 == pytest.approx(want, rel=1e-4)


def test_one_piece_with_a_shoulder():
    rows = [gear(teeth=40), gear("2", teeth=12, parent="1", mount="coax", gap=2, join={"one": True, "fill": "teeth"})]
    found = drive.solved({"parts": [{**rows[0], "bore_d": 4}, rows[1]]})
    made = files.solids_of(found)
    assert len(made) == 1 and np.ptp(made[0]["mesh"][..., 2]) == pytest.approx(18)
    assert "shoulder" in [b["name"] for b in lab.scene({"parts": [{**rows[0], "bore_d": 4}, rows[1]]}, [])["bodies"]]


def test_the_lab_keeps_drives(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_GEARS_DIR", str(tmp_path))
    doc = lab.do({"do": "list"})["new"]
    json.dumps(lab.do({"do": "list"}))
    assert "saved" in lab.do({"do": "save", "name": "a", "design": doc}) and lab.do({"do": "save", "name": "a", "design": doc}) == {"exists": True}
    assert lab.do({"do": "open", "name": "a"})["design"]["parts"] == doc["parts"]
    with pytest.raises(ValueError):
        lab.do({"do": "save", "name": "../a", "design": doc})
    seen = lab.do({"do": "scene", "design": doc})
    json.dumps(seen, allow_nan=False)
    one = seen["bodies"][0]["mesh"]
    assert len(lab.mesh(one)) % 36 == 0 and one in seen["outlines"] and one not in lab.do({"do": "scene", "design": doc, "have": [one]})["outlines"]
    with pytest.raises(LookupError):
        lab.mesh("nothing")
    assert lab.do({"do": "forget", "name": "a"})["drives"] == []


def test_the_command(tmp_path, monkeypatch):
    from embeddyn.mechatronics.cli import mechatronics_app
    monkeypatch.setenv("EMBEDDYN_GEARS_DIR", str(tmp_path))
    run = lambda *a: CliRunner().invoke(mechatronics_app, ["gears", *map(str, a)])            # noqa: E731
    assert "no drives" in run().output
    path = tmp_path / "x.gears.json"
    assert run("--find", "planetary", "--to", 30, "-o", path).exit_code == 0 and path.is_file()
    assert "planetary" in run("x").output and run(path, "-o", tmp_path / "x.svg").exit_code == 0 and (tmp_path / "x.svg").stat().st_size > 1000
    assert run(path, "--part", "7").exit_code == 2 and run(path, "-o", tmp_path / "x.stl").exit_code == 2
    assert json.loads(run(path, "--json").output)["parts"][0]["kind"] == "planetary"


def test_every_setting_belongs_to_a_kind_and_has_a_valid_first_value():
    for field in parts.FIELDS:
        assert set(field["kinds"]) <= set(parts.KINDS)
        if field["type"] == "choice":
            assert field["first"] in [o[0] for o in field["options"]]
        elif field["type"] == "number":
            assert field["low"] <= field["first"] <= field["high"]


@pytest.mark.parametrize("kind", parts.KINDS)
def test_a_new_part_of_each_kind_works_as_it_is(kind):
    assert files.solids_of(drive.solved({"parts": [{"id": "1", "kind": kind, **parts.STARTS.get(kind, {})}]}))


def test_parts_go_to_the_plate_of_the_slicer(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui import slicer
    monkeypatch.setenv("EMBEDDYN_PRINT_DIR", str(tmp_path))
    bodies = lab.do({"do": "print", "design": {"parts": [{"id": "1", "kind": "planetary"}]}})["bodies"]
    assert len(bodies) == 5 and len({b["mesh"] for b in bodies}) == 3 and all(b["name"] for b in bodies)            # sun, ring, three times the same planet
    assert hasattr(slicer, "do")
