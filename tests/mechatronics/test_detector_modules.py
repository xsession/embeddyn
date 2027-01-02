"""X-ray detectors built of real modules: the catalogue, the builder, its checks, its pictures, and its way into the Lab and the CT scanner."""
import ast
import math

import numpy as np
import pytest

from embeddyn.mechatronics.imaging import deetee, detectors as D
from embeddyn.mechatronics.imaging.ctscanner import CtGantry
from embeddyn.mechatronics.imaging.detectorpart import DetectorPart, body, written


def _wrong(b):
    return " ".join(c["text"] for c in D.checks(b) if c["level"] == "wrong")


READY = [k for k, m in deetee.MODULES.items() if not m.get("lacks")]
DATA = {"pitch_across": 1.0, "pitch_along": 1.0, "columns": 32, "rows": 16, "length": 300}


def test_thirty_tiles_make_the_arc_of_a_ct():
    b = D.build(D.START)
    assert b.design["across"] == 30 and (b.across, b.along) == (480, 32)
    assert math.hypot(*b.places[0]) == pytest.approx(1040, abs=0.1) and b.places[0][0] == pytest.approx(-b.places[-1][0])
    # the tiles join: the gap between two pixels is the same inside a tile and between two
    gaps = np.hypot(*np.diff(b.places, axis=0).T)
    assert gaps.max() - gaps.min() < 0.02 and gaps.mean() == pytest.approx(1.06, abs=0.002)
    assert b.field == pytest.approx(276, abs=1) and b.covers == pytest.approx(19.6, abs=0.1)
    assert D.readers(b) == 15 and D.rate(b) == pytest.approx(480 * 32 * 24 / 508e-6 / 1e9)
    assert not _wrong(b)


@pytest.mark.parametrize("name", READY)
def test_every_module_with_all_its_numbers_can_be_built_and_has_a_body(name):
    b = D.build(D.start(name))
    assert b.across > 0 and D.facts(b) and len(body(b.design)["solids"]) > 3
    assert {f["origin"] for f in D.facts(b)} <= {"page", "follows", "chosen", "given", "design"} and "chosen" in {f["origin"] for f in D.facts(b)}


@pytest.mark.parametrize("name", [k for k in deetee.MODULES if k not in READY])
def test_what_a_page_does_not_state_is_asked_for_and_not_invented(name):
    with pytest.raises(D.DetectorError, match="does not state.*data sheet"):
        D.build(D.start(name))
    assert D.build({**D.start(name), "given": DATA}).across > 0


def test_each_check_notices_its_own_mistake():
    tile, cam, panel = D.start("x-tile-hs"), D.start("x-scan-c"), D.start("x-panel-3030z")
    assert not _wrong(D.build(tile)) and not _wrong(D.build(cam)) and not _wrong(D.build(panel))
    assert "one reading takes 20 us" in _wrong(D.build({**tile, "time": 20}))
    assert "made for 40 to 160 kV" in _wrong(D.build({**cam, "kv": 30}))
    assert "up to 6 m/s" in _wrong(D.build({**cam, "belt": 7})) and not _wrong(D.build({**cam, "belt": 5.9}))
    assert "over the full scale" in _wrong(D.build({**D.start("x-ace-32"), "given": DATA, "time": 2000, "ma": 800}))
    assert "up to 80" in _wrong(D.build({**D.start("aurora-ct"), "given": {**DATA, "columns": 16}, "across": 90}))
    mind = " ".join(c["text"] for c in D.checks(D.build({**tile, "body": "chest"})))
    assert "cut off" in mind and "cut off" not in " ".join(c["text"] for c in D.checks(D.build({**tile, "body": "chest", "across": 54})))
    for bad in ({"object": 1100}, {"across": 0}, {"across": "many"}, {"module": "x"}, {"body": "cat"}, {"across": 120, "distance": 600, "object": 300}):
        with pytest.raises(D.DetectorError):
            D.build({**tile, **bad})
    with pytest.raises(D.DetectorError, match="307 to 512"):
        D.build({**cam, "length": 900})


def test_a_picture_has_the_noise_of_its_photons_and_is_repeatable():
    b = D.build({**D.START, "body": "water"})
    clean, noisy = (D.reading(b, np.arange(32.0), np.arange(480.0), rng=r) for r in (None, np.random.default_rng(1)))
    middle = clean[0, :, 235:245]
    mu = -math.log(middle.mean()) / 200
    assert 0.017 < mu < 0.022                                    # 200 mm of water and the wall
    # electrons: what the photons leave, and of each photon energy squared
    k = D.ELECTRONS["gos"]
    weight = b.energies * b.layers[0] * D.GRID * k
    through = np.exp(-D.attenuation("water", D.GRID) * 200 - D.attenuation("plastic", D.GRID) * 10)      # its wall is 5 mm
    want = math.sqrt((through * weight * D.GRID * k).sum() + b.noise ** 2) / b.open[0]
    assert (noisy - clean)[0, :, 220:260].std() == pytest.approx(want, rel=0.06)
    assert np.array_equal(D.picture(b, seed=4), D.picture(b, seed=4)) and not np.array_equal(D.picture(b, seed=4), D.picture(b, seed=5))


def test_two_energies_tell_light_elements_from_metal():
    b = D.build(D.start("x-scan-p"))
    ratio = {}
    for material, mm in (("water", 60), ("polyethylene", 60), ("aluminium", 20), ("steel", 3), ("copper", 2)):
        left = np.exp(-D.attenuation(material, D.GRID) * mm) * b.energies * D.GRID
        low, high = (-math.log((left * part).sum() / (b.energies * D.GRID * part).sum()) for part in b.layers)
        ratio[material] = low / high
    light, aluminium, metal = D.KINDS_AT
    assert max(ratio["water"], ratio["polyethylene"]) < (light + aluminium) / 2 < ratio["aluminium"] < (aluminium + metal) / 2 < min(ratio["steel"], ratio["copper"])
    colours = D.picture(b)
    assert (np.ptp(colours.astype(int), axis=2) > 60).mean() > 0.1
    assert np.ptp(D.picture(D.build(D.start("x-scan-c"))).astype(int), axis=2).max() == 0


def test_a_belt_read_in_one_go_is_the_same_as_line_by_line():
    b = D.build(D.start("x-scan-p"))
    at, columns = np.array([-150.0, 60.0, 110.0]), np.arange(0, b.across, 7.0)
    whole = D.reading(b, at, columns, travel=at)
    for n, x in enumerate(at):
        assert np.allclose(whole[:, n], D.reading(b, np.zeros(1), columns, travel=float(x))[:, 0], atol=2e-3)


def test_above_200_kv_there_are_numbers_and_no_picture():
    b = D.build({**D.start("x-scan-h"), "given": {"length": 300}})
    assert b.design["kv"] == 225 and D.facts(b)
    with pytest.raises(D.DetectorError, match="200 kV"):
        D.picture(b)


def test_the_gantry_takes_the_detector_of_modules():
    gantry = CtGantry(modules="x-tile-hs 30x1", tube=0.65, body="water")
    ct = gantry.ct
    assert (ct.channels, ct.rows, ct.tube) == (480, 32, 0.65) and ct.field == pytest.approx(276, abs=1) and ct.row == pytest.approx(0.614, abs=0.001)
    assert np.allclose(np.degrees(ct.fan[1:] - ct.fan[:-1]), D.build(D.START).fan / 479, rtol=2e-3)
    assert CtGantry().ct.channels == 896
    with pytest.raises(ValueError, match="30x1"):
        CtGantry(modules="thirty tiles")


@pytest.mark.parametrize("wide, right", [(70, True), (215, False)])
def test_thirty_tiles_need_a_holder_that_fits_into_the_field(wide, right):
    from dataclasses import replace
    from embeddyn.mechatronics.imaging import ctbody
    from test_ct import _scan, reconstruct
    ct = replace(D.build(D.START).ct(), views=492)
    phantom = ctbody.accreditation(False)
    body = ctbody.Body("x", (ctbody.Solid("box", (0, 0, -109 if right else -132), (900, wide, 7), "carbon"), *phantom.solids))
    image = reconstruct(_scan(body, 120, 400, noise=False, ct=ct, travel=(20.0,)), 0, np.zeros(ct.views), ct, np.array([0.0]), 230, 96)
    y, z = np.meshgrid(image.y, image.z, indexing="ij")
    below = float(image.values[0][np.hypot(y, z + 80) < 10].mean())
    assert (abs(below) < 3) == right


def test_the_builder_warns_of_a_table_that_reaches_out_of_the_field():
    warns = lambda body, across: [c["level"] for c in D.checks(D.build({**D.START, "body": body, "across": across})) if "the table under" in c["text"]]      # noqa: E731
    assert warns("barrel", 30) == ["mind"] and not warns("barrel", 60)
    assert not warns("accreditation", 30) and not warns("water", 30)     # a narrow holder, and none
    assert warns("chest", 54) == ["mind"] and not warns("chest", 30)     # with 30 the chest itself is cut off, which is said instead


def _part(design):
    space: dict = {}
    text = written("Detector_x", design)
    ast.parse(text)
    exec(text, space)                                            # noqa: S102 - written by the module under test
    return space["Detector_x"]()


def _run(part, seconds, **values):
    given = {"on": 0.0, **values}                                # as in the Lab: what is not connected is left out
    t, out, seen = getattr(part, "clock", 0.0), {}, []
    end = part.clock = t + seconds
    while t < end - 1e-9:
        out = dict(part.step(t, t + 0.05, given))
        t += 0.05
        seen += part.pop_events()
    return out, seen


def test_the_part_sees_the_belt_go_by_and_turns_dark_without_the_beam():
    part = _part({**D.start("x-scan-p"), "belt": 0.5})
    out, seen = _run(part, 2.0, on=1.0)
    assert len(seen) >= 7 and out["signal"] == pytest.approx(80, abs=6) and out["through"] < 30 and out["over"] == 0
    assert out["readings"] == pytest.approx(2.0 / part.built.seconds, rel=0.01) and abs(out["place"]) <= part.long / 2
    picture = part.picture("image")
    assert picture.shape[:2] == (seen[-1][2]["height"], seen[-1][2]["width"])
    more, _ = _run(part, 0.5, on=1.0, ma=20.0)
    assert more["over"] > 1                                      # four times the current: over the full scale
    dark, _ = _run(part, 1.5)
    assert dark["signal"] < 0.1 and dark["data"] == 0


def test_the_tiles_as_a_part_see_the_phantom_turned():
    part = _part(D.START)
    out, seen = _run(part, 0.3, on=1.0)
    one = part.picture("image").copy()
    turned, _ = _run(part, 0.5, on=1.0, angle=90.0)
    assert out["power"] == pytest.approx(30 * 0.65 + 15 * 4) and turned["turned"] == 90 and np.abs(part.picture("image").astype(int) - one).max() > 30
    assert part.picture("image") is not None and seen


def test_a_detector_that_nothing_is_connected_to_has_its_beam_on():
    part = _part(D.start("x-scan-p"))
    assert dict(part.step(0.0, 0.05, {}))["signal"] > 0


def test_the_lab_saves_a_detector_and_finds_it_in_its_library(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui import parts, bodymodel, detectordesign, machines, partkinds
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path))
    rows = machines.starts()["detector"]
    assert [r["doc"]["detector"]["module"] for r in rows] == READY and rows[0]["name"] == "Detector of 30 x X-Tile HS"
    doc = {**rows[0]["doc"], "id": "arc30"}
    checked = partkinds.check(doc)
    assert not checked["errors"] and {"on", "angle"} <= {p["name"] for p in checked["inputs"]} and "signal" in {p["name"] for p in checked["outputs"]}
    assert partkinds.save(doc, tmp_path)["part"] == "made_arc30"
    part = next(p for p in partkinds.library_parts() if p["id"] == "made_arc30")
    assert part["template"]["model"].endswith("Detector_arc30") and not bodymodel.check(part["body"]) and "uart:image" in {p["name"] for p in part["ports"]}
    assert len([s for s in part["body"]["solids"] if s["id"].startswith("module_")]) == 30
    # placed: with its 3-D body and a screen, and the pictures of two such detectors do not mix
    for name in ("d1", "d2"):
        done = parts.instantiate_part("made_arc30", name, tmp_path)
        assert done["node"]["spec"]["options"]["events"] == {"image": f"{name}.image"} and done["signals"][f"{name}.image"]["kind"] == "event"
        assert {c["id"] for c in done["companions"]} == {f"{name}_body", f"{name}_view"}
        assert next(c for c in done["companions"] if c["id"] == f"{name}_view")["ports"][0]["signal"] == f"{name}.image"
    assert partkinds.check({**doc, "detector": {"module": "x-ace-32"}})["errors"]
    shown = detectordesign.look({"detector": doc["detector"]})
    assert len(shown["modules"]) == 30 and shown["picture"].startswith("data:image/png") and "wrong" in detectordesign.look({"detector": {"module": "nothing"}})
    assert all(m["url"].startswith("https://www.deetee.com/") for m in detectordesign.modules()["modules"])
