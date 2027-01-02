"""Mechanical watches: the escapement, the swing of the balance, closed bodies that do not touch, trains, the timing machine, files, and what the Lab and the command do with them."""
import io
import json
import math
import zipfile

import numpy as np
import pytest

shapely = pytest.importorskip("shapely")
pytest.importorskip("scipy")
from shapely import affinity  # noqa: E402
from typer.testing import CliRunner  # noqa: E402

from embeddyn.mechatronics.gears import solids  # noqa: E402
from embeddyn.mechatronics.gui import watch as lab  # noqa: E402
from embeddyn.mechatronics.watch import bodies, design, files, physics, teeth, timing, wizard  # noqa: E402
from embeddyn.mechatronics.watch.escapement import RAD, Lever  # noqa: E402


def modern(**settings):
    doc = design.new()
    return design.Watch({**doc, "settings": {**doc["settings"], **settings}})


@pytest.mark.parametrize("count", [15, 20, 21])
def test_two_beats_of_the_escapement_turn_the_wheel_by_one_tooth(count):
    beats = Lever(teeth=count).table()
    assert sum(q["whole"] for q in beats) == pytest.approx(2 * math.pi / count, abs=1e-4)
    for q in beats:
        assert q["recoil"] > 0 and q["drop"] > 0 and q["impulse"] > 0                    # the draw holds the lever, and the teeth have room


@pytest.mark.parametrize("z,leaves", [(80, 12), (75, 10), (84, 7), (60, 6), (120, 15)])
def test_watch_teeth_touch_and_do_not_cut(z, leaves):
    m, line = 0.1, 0.7
    wheel, pinion, apart = shapely.Polygon(teeth.wheel(z, leaves, m)), shapely.Polygon(teeth.pinion(leaves, z, m)), m * (z + leaves) / 2
    for way in (1, -1):
        for k in range(8):
            a = way * k / 8 * 2 * math.pi / z
            one = affinity.rotate(wheel, a, origin=(0, 0), use_radians=True)
            two = affinity.translate(affinity.rotate(pinion, teeth.follow(z, leaves, line, a, way), origin=(0, 0), use_radians=True), apart * math.cos(line), apart * math.sin(line))
            assert one.intersection(two).area < 1e-7 and one.distance(two) < 0.003


INERTIA = 8.4e-10
SWING = dict(inertia=INERTIA, stiffness=INERTIA * (2 * math.pi * 4) ** 2, air=INERTIA * 2 * math.pi * 4 / 300, rub=1e-9, lift=52 * RAD,
             beats=((10 * RAD, 2.5e-8, 11 * RAD, 42 * RAD, 1.2e-7), (9 * RAD, 2.5e-8, 10 * RAD, 43 * RAD, 1.15e-7)))


@pytest.mark.parametrize("more", [{}, {"kick": 0.0008}, {"off": 2 * RAD}, {"poise": 2e-10, "poise_at": 1.2}, {"play": 15 * RAD, "softer": 0.02}])
def test_the_averages_agree_with_the_motion_step_by_step(more):
    b = physics.Balance(**{**SWING, **more})
    quick, slow = physics.steady(b, 4.0), physics.exact(b, 4.0)
    assert quick["amplitude"] / RAD == pytest.approx(slow["amplitude"] / RAD, abs=0.3)
    assert quick["rate"] == pytest.approx(slow["rate"], abs=0.3)


def test_an_unbalance_does_nothing_near_220_degrees():
    b = physics.Balance(**{**SWING, "poise": 2e-10})
    below, at, above = (physics.shift(b, a * RAD)["poise"] for a in (180, 219.6, 260))
    assert below * above < 0 and abs(at) < 0.01 * abs(below)


def test_driven_too_hard_is_not_standing_still():
    assert physics.amplitude(physics.Balance(**{**SWING, "air": 0, "rub": 0})) > 2 * math.pi
    assert physics.amplitude(physics.Balance(**{**SWING, "rub": 1e-6})) is None


def test_a_steel_hairspring_loses_when_it_is_warm():
    steel = modern(h_metal="steel", b_metal="brass")
    assert -13 < (steel.at(warm=32)["rate"] - steel.at(warm=22)["rate"]) / 10 < -9       # the known 11 s a day for each degree
    assert abs(modern().at(warm=32)["rate"] - modern().at(warm=22)["rate"]) < 10


@pytest.mark.parametrize("name", list(design.EXAMPLES))
def test_examples_run_and_nothing_touches(name):
    doc = design.example(name)
    watch = design.Watch(doc)
    now = watch.at()
    assert now["amplitude"] / RAD == pytest.approx(300, abs=1) and watch.reserve()["hours"] > 36
    assert design.crowded(watch) == [] and not [n for n in design.notes(watch, now) if n["level"] != "info"]
    made = [(q, q["shape"]()) for q in bodies.made(watch)["parts"]]
    assert [q["name"] for q, _ in made if not solids.closed(bodies.mesh(q))] == []
    for share in (0.003, 0.3, 0.55, 0.8, 1.2, 1.7):
        here = [(q["name"], low + z, high + z, affinity.translate(affinity.rotate(shape, a + bodies.angle(q, *bodies.moment(watch, share)), origin=(0, 0), use_radians=True), x, y))
                for q, layers in made if isinstance(layers, list) for x, y, z, a in q["places"] for low, high, shape in layers]
        shapes = [q[3] for q in here]
        for i, j in shapely.STRtree(shapes).query(shapes, predicate="intersects").T:
            a, b = here[i], here[j]
            deep = min(a[2], b[2]) - max(a[1], b[1])
            if i < j and a[0] != b[0] and deep > 1e-4:
                assert a[3].intersection(b[3]).area * deep < 1e-5, (a[0], b[0], share)


def test_the_train_gives_hours_minutes_and_the_beat():
    watch = modern()
    assert watch.train["beats"] == pytest.approx(28800) and watch.train["hz"] == pytest.approx(4)
    assert modern(z_escape=21).train["beats"] == pytest.approx(28800 * 21 / 20)


@pytest.mark.parametrize("beats", [18000, 28800, 36000])
def test_trains_that_are_found_work(beats):
    found = wizard.plans({"beats": beats, "reserve": 40, "leaves": 8}, design.new()["settings"])
    assert found
    for plan in found[:3]:
        watch = design.Watch({"settings": plan["settings"]})
        assert watch.train["beats"] == pytest.approx(beats) and watch.reserve()["hours"] >= 40
        assert watch.at()["amplitude"] / RAD == pytest.approx(300, abs=3) and plan["leaves"] >= 8


def test_what_cannot_be_found_is_said():
    with pytest.raises(ValueError, match="too few for 900 hours"):
        wizard.plans({"beats": 28800, "reserve": 900})
    with pytest.raises(ValueError, match="no whole teeth"):
        wizard.plans({"beats": 28801, "reserve": 40})


def test_the_regulator_takes_the_mean_of_the_positions_to_zero():
    watch = modern(index=2)
    right = modern(index=watch.regulated())
    rates = [right.at(position=k)["rate"] for k in physics.POSITIONS]
    assert abs(sum(rates) / len(rates)) < 0.5


def test_the_timing_machine_finds_what_was_put_in():
    watch = modern(beat_error=2, index=0.5)
    now = watch.at()
    found = timing.listen(timing.sound(timing.times(watch, 20, 0.00003), 20), watch.heard())
    assert found["beats"] == 28800 and found["rate"] == pytest.approx(now["rate"], abs=0.5)
    assert found["amplitude"] == pytest.approx(now["amplitude"] / RAD, abs=6) and found["error"] == pytest.approx(now["error"], abs=0.15)
    noise = np.random.default_rng(3).normal(0, 2000, 48000 * 8).astype("<i2").tobytes()
    out = io.BytesIO()
    import wave
    with wave.open(out, "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(48000), f.writeframes(noise)
    with pytest.raises(ValueError):
        timing.listen(out.getvalue())
    with pytest.raises(ValueError, match="no WAV"):
        timing.listen(b"ID3 something else")


def test_tick_and_tock_lie_on_one_line_when_the_beat_is_even():
    def apart(watch):
        rows = [v for _, v in timing.strip(watch, 10, 0)]
        return abs(np.mean(rows[::2]) - np.mean(rows[1::2]))
    assert apart(modern()) < 0.01 and apart(modern(beat_error=2)) > 0.3


def test_files():
    doc = {**design.new(), "name": "my watch"}
    data, called = files.write(doc, "stl")
    assert called == "my-watch-stl.zip"
    inside = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert len(inside) > 30 and not any("spring" in n for n in inside)
    one, _ = files.write(doc, "stl", ["balance"])
    ten, called = files.write(doc, "stl", ["balance"], 10)
    wide = [np.ptp(np.frombuffer(q[84:], np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))["v"].reshape(-1, 3), axis=0) for q in (one, ten)]
    assert called == "my-watch-10x-balance.stl" and wide[1] == pytest.approx(wide[0] * 10, rel=1e-3)
    assert files.write(doc, "step", ["lever"])[0].startswith(b"ISO-10303-21") and b"<svg" in files.write(doc, "svg", ["escape-wheel"])[0] and b"POLYLINE" in files.write(doc, "dxf", ["escape-wheel"])[0]
    table = files.write(doc, "csv")[0].decode("utf-8-sig")
    assert "Hairspring" in table and "Mainspring" in table
    with pytest.raises(ValueError, match="springs are bought"):
        files.write(doc, "stl", ["mainspring"])
    with pytest.raises(ValueError, match="scale"):
        files.write(doc, "stl", None, 0)


@pytest.mark.parametrize("settings,field", [({"z_escape": 5}, "z_escape"), ({"b_r": "wide"}, "b_r"), ({"position": "upside"}, "position")])
def test_what_is_wrong_names_its_setting(settings, field):
    with pytest.raises(design.Wrong) as caught:
        modern(**settings)
    assert caught.value.field == field
    assert lab.scene({**design.new(), "settings": {**design.new()["settings"], **settings}})["field"] == field


def test_every_setting_has_a_group_and_a_valid_first_value():
    assert len({f["name"] for f in design.FIELDS}) == len(design.FIELDS)
    for f in design.FIELDS:
        assert f["group"] in design.GROUPS and f["title"]
        assert f["first"] in [o[0] for o in f["options"]] if f["type"] == "choice" else f["low"] <= f["first"] <= f["high"]


def test_the_lab_draws_keeps_and_answers(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_WATCH_DIR", str(tmp_path))
    doc = lab.do({"do": "list"})["new"]
    found = json.loads(json.dumps(lab.do({"do": "scene", "design": doc}), allow_nan=False))
    assert found["beat"]["hz"] == 4 and len(found["positions"]) == 6 and len(lab.mesh(found["parts"][0]["mesh"])) % 36 == 0
    warm = lab.do({"do": "scene", "design": {**doc, "settings": {**doc["settings"], "warm": 35}}})
    assert [q["mesh"] for q in warm["parts"]] == [q["mesh"] for q in found["parts"]]                 # the page fetches nothing twice
    assert lab.do({"do": "save", "name": "mine", "design": doc})["watches"] == ["mine"]
    assert lab.do({"do": "save", "name": "mine", "design": doc}) == {"exists": True}
    assert lab.do({"do": "open", "name": "mine"})["design"]["settings"] == doc["settings"]
    with pytest.raises(ValueError):
        lab.do({"do": "save", "name": "../out", "design": doc})
    assert lab.do({"do": "forget", "name": "mine"}) == {"watches": []}
    with pytest.raises(LookupError):
        lab.mesh("nothing")


def test_the_command(tmp_path, monkeypatch):
    from embeddyn.mechatronics.cli import mechatronics_app
    monkeypatch.setenv("EMBEDDYN_WATCH_DIR", str(tmp_path))
    run = lambda *a: CliRunner().invoke(mechatronics_app, ["watch", *map(str, a)])                    # noqa: E731
    assert "Classic, 18 000  (example)" in run().output
    made = run("--find", 21600, "--reserve", 40, "-o", tmp_path / "a.watch.json")
    assert made.exit_code == 0, made.output
    said = run(tmp_path / "a.watch.json", "-o", tmp_path / "a.wav", "--json")
    assert said.exit_code == 0 and json.loads(said.output)["facts"]
    heard = json.loads(run("--listen", tmp_path / "a.wav", "--json").output)
    assert heard["beats"] == 21600
    assert run("nothing").exit_code == 2 and run("Modern, 28 800", "-o", tmp_path / "a.stl").exit_code == 2
