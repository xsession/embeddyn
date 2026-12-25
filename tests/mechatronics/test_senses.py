"""Cameras, lidars and microphones of a machine (cameras.py, senses.py), and its pictures as a file and a stream (gui/pictures.py)."""
import io
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

mujoco = pytest.importorskip("mujoco")

from embeddyn.mechatronics import cameras, senses  # noqa: E402
from embeddyn.mechatronics import mechanism as m  # noqa: E402
from embeddyn.mechatronics.gui import machines, parts, pictures  # noqa: E402
from embeddyn.mechatronics.gui.builder import BuilderError  # noqa: E402

STATIC = Path(pictures.__file__).parent / "static"
RED = {"name": "ball", "at": [1000, 100, 0], "touches": "nothing", "parts": [{"shape": "ball", "size": [200, 200, 200], "mass": 0, "color": "#d01010"}]}
BASE = {"name": "base", "at": [0, 100, 0], "touches": "nothing", "parts": [{"shape": "box", "size": [20, 20, 20], "mass": 1}]}


def room(**more):
    return {"links": [json.loads(json.dumps(BASE)), json.loads(json.dumps(RED))], "floor": False, **more}


def stand(doc):
    plan = m.written_out(doc)
    model = m.compiled(plan)
    model = model[1] if isinstance(model, tuple) else model
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    return plan, model, data


EYE = {"name": "eye", "link": "base", "at": [0, 0, 0], "turn": [0, 0, 0], "fov": 40, "width": 80, "height": 60, "rate": 10}


def red(rgb):
    return rgb[..., 0] > 3.0 * np.maximum(rgb[..., 1], rgb[..., 2]) + 10      # in the shade too


@pytest.mark.parametrize("drawn", [True, False], ids=["drawn", "traced"])
def test_a_camera_sees_the_ball_where_it_is(drawn, monkeypatch):
    if not drawn:                                                # no graphics: the pictures are traced, the same things in the same places
        monkeypatch.setattr(cameras.Drawer, "picture", lambda self, name, data: None)
    doc = room(cameras=[EYE])
    doc["links"][1]["at"] = [1000, 200, 200]                     # up, and to the right: z is to the right of who looks along x
    plan, model, data = stand(doc)
    eyes = cameras.Eyes(plan, mujoco, model, feed=False)
    try:
        eyes.look(0.0, data)
        rows, columns = np.nonzero(red(eyes.picture("eye")))
        focus = 30 / np.tan(np.radians(20))
        assert len(rows) and columns.mean() == pytest.approx(39.5 + 0.2 * focus, abs=1.5) and rows.mean() == pytest.approx(29.5 - 0.1 * focus, abs=1.5)
        assert np.pi * (0.1 * focus) ** 2 == pytest.approx(len(rows), rel=0.25)
        eyes.look(0.05, data)
        assert [e[2]["frame"] for e in eyes.pop()] == [1]        # ten a second, not one a step
        eyes.look(0.1, data)
        assert [e[2]["frame"] for e in eyes.pop()] == [2]
    finally:
        eyes.close()


def test_the_feed_is_what_the_sensor_sends():
    assert cameras.raw565(np.array([[[255, 0, 0], [0, 255, 0], [0, 0, 255]]], np.uint8)) == bytes([0xF8, 0x00, 0x07, 0xE0, 0x00, 0x1F])


def test_a_drawing_process_that_dies_is_replaced_by_tracing():
    plan, model, data = stand(room(cameras=[EYE]))
    eyes = cameras.Eyes(plan, mujoco, model, feed=False)
    try:
        eyes.look(0.0, data)
        if eyes.drawer.process is None:
            pytest.skip("no graphics here: everything is traced already")
        eyes.drawer.process.kill()
        eyes.look(0.1, data)
        assert red(eyes.picture("eye")).any() and eyes.drawer.process is None
    finally:
        eyes.close()


def test_a_tof_camera_gives_the_distance():
    plan, model, data = stand(room(cameras=[{**EYE, "kind": "depth", "range": 2000}]))
    eyes = cameras.Eyes(plan, mujoco, model, feed=False)
    eyes.look(0.0, data)
    mm = eyes.depth("eye")
    assert mm[29:31, 39:41].mean() == pytest.approx(900, abs=5) and mm[0, 0] == 0 and eyes.pins()["eye_near"] == pytest.approx(900, abs=5)


def test_a_lidar_finds_the_ball_and_not_its_own_case():
    doc = room(lidars=[{"name": "lidar", "link": "base", "at": [0, 0, 0], "rays": 360, "span": 360, "range": 3000, "rate": 10}])
    doc["links"][1]["at"] = [0, 100, -1000]                      # to the left
    plan, model, data = stand(doc)
    seen = senses.Senses(plan, mujoco, model)
    seen.look(0.0, data)
    pins, (_, name, scan) = seen.pins(), seen.pop()[0]
    assert name == "lidar" and pins["lidar_near"] == pytest.approx(900, abs=2) and pins["lidar_way"] == pytest.approx(90, abs=1)
    assert 10 <= sum(v > 0 for v in scan["mm"]) <= 13            # 2 * asin(0.1) = 11.5 degrees of it


def test_a_microphone_hears_the_level_and_the_delay():
    doc = room(sounds=[{"name": "beeper", "link": "ball", "at": [0, 0, 0], "kind": "tone", "frequency": 1000, "level": 80}], mics=[{"name": "ear", "link": "base", "at": [0, 0, 0], "loudest": 94}])
    doc["links"][1]["at"] = [2000, 100, 0]
    plan, model, data = stand(doc)
    heard = senses.Senses(plan, mujoco, model)
    for k in range(1, 201):
        heard.look(k * 0.005, data)
    assert heard.pins()["ear_level"] == pytest.approx(80 - 20 * np.log10(2), abs=0.3)
    assert heard._made({"kind": "tone", "level": 80, "frequency": 1000}, np.array([-0.001]))[0] == 0      # before it was made there is nothing


def test_mistakes_are_told_in_words():
    for more, words in (({"cameras": [{**EYE, "link": "tail"}]}, "on which link"), ({"cameras": [EYE, EYE]}, "two cameras"), ({"cameras": [{**EYE, "width": 81}]}, "steps of 4")):
        with pytest.raises(BuilderError, match=words):
            m.written_out(room(**more))


def test_the_seeing_cat_has_its_senses_as_pins():
    body = next(p for p in machines.seeing_cat()["members"] if p["name"] == "body")["doc"]
    plan = m.written_out(body)
    assert {"eye_feed", "depth_near", "lidar_near", "lidar_way", "ear_level"} <= {o["name"] for o in m.outputs(plan)}
    assert {"eye", "depth", "lidar", "ear"} <= {t.removeprefix("uart:") for t in m.topics(plan)}


def test_the_trial_run_of_the_editor_reads_them_too():
    out = m.trial(room(cameras=[{**EYE, "kind": "depth"}], lidars=[{"name": "lidar", "link": "base", "at": [0, 0, 0], "rays": 360}]), {}, 0.5, 48)
    assert out["outputs"]["eye_near"][-1] == pytest.approx(900, abs=5) and out["outputs"]["lidar_near"][0] == pytest.approx(900, abs=5)
    assert len(out["pictures"]["eye"]) == 49


# -- a file and a stream ----------------------------------------------------------------------------------------------------------
def png(shade, size=(16, 12)):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", size, (shade, 0, 0)).save(out, "PNG")
    return out.getvalue()


def test_a_recording_lasts_as_long_as_the_simulated_time(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.importorskip("cv2")
    monkeypatch.setattr(pictures, "folder", lambda: tmp_path)
    log, now = [], [0]
    film = pictures.Pictures(lambda signal: png(now[0] * 10), log)
    film.record("cat.eye")
    for k in range(20):                                          # ten pictures a second of the run, however fast it goes
        now[0] = k
        film.step([{"topic": "cat.eye", "time_seconds": k / 10, "payload": {"frame": k + 1, "width": 16, "height": 12}}, {"topic": "cat.eye", "payload": "text"}])
    made = film.finish("cat.eye")
    assert (made["pictures"], made["seconds"]) == (20, 2.0) and Path(made["file"]).stat().st_size > 200
    assert pictures.recorded(made["name"]) == Path(made["file"])
    if shutil.which("ffprobe"):
        told = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=nb_read_frames,width,height", "-of", "csv=p=0", made["file"]], capture_output=True, text=True, check=True).stdout
        assert told.strip().split(",") == ["16", "12", "20"]
    with pytest.raises(LookupError):
        pictures.recorded("../../etc/passwd")


def test_the_stream_sends_each_new_picture_once():
    run = SimpleNamespace(id="a", shade=10)
    run.display_png = lambda signal: png(run.shade)
    parts_of = pictures.stream(lambda: run, "eye", scale=2)
    first = next(parts_of)
    run.shade = 200
    second = next(parts_of)
    assert first != second and all(p.startswith(b"--embeddynframe\r\nContent-Type: image/jpeg") for p in (first, second))
    from PIL import Image
    assert Image.open(io.BytesIO(second.split(b"\r\n\r\n", 1)[1])).size == (32, 24)


def test_every_new_instrument_has_a_card():
    text = (STATIC / "instruments.js").read_text()
    for kind in ("camera_view", "tof_view", "lidar_view", "microphone_view"):
        assert kind in [row[0] for row in parts._INSTRUMENTS] and kind in text


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_scripts_parse_and_know_every_look():
    from embeddyn.mechatronics.gui import bodymodel  # noqa: F401
    for name in ("senses.js", "cables3d.js", "looks3d.js", "machinebuilder.js", "linkglb.mjs", "harness.js", "instruments.js", "scene3d.js"):
        subprocess.run([shutil.which("node"), "--check", str(STATIC / name)], check=True)
    known = set(re.findall(r"\['([a-z0-9:-]+)', '", re.search(r"LOOKS = (\[.*?\]);", (STATIC / "looks3d.js").read_text(), re.S)[1]))
    used = set()
    for doc in (machines.servo_cat_body(), next(p for p in machines.seeing_cat()["members"] if p["name"] == "body")["doc"]):
        used |= {part["looks"] for row in doc["links"] for part in row["parts"] if part.get("looks")}
    assert used and used <= known
