"""The scanner's imaging chain (embeddyn/mechatronics/imaging): raw data, machine log, reconstruction, gamma camera."""
import json
import math
import os
from pathlib import Path

import numpy as np
import pytest
import yaml

from embeddyn.mechatronics.imaging import phantoms, projector, quality, reconstruct, scanfile
from embeddyn.mechatronics.imaging.blocks import BlockError, BlockReader, BlockWriter
from embeddyn.mechatronics.imaging.gammacamera import GammaCamera
from embeddyn.mechatronics.imaging.machinelog import MachineLog

CAMERA = projector.Camera()
MIDDLE = slice(40, 56)


def _scan(phantom, views=60, radius=100.0, seconds=20.0, off=(0.0, 0.0), said=(0.0, 0.0), said_angle=0.0, seed=1):
    log, raw = MachineLog(), []
    for k in range(views):
        view, head, angle = k // 2, k % 2, (k // 2) * 360 / views
        primary, scattered = projector.expected(phantom, CAMERA, projector.Pose(head, angle, radius, off[head]))
        counts, live = projector.measure(primary, scattered, CAMERA, np.ones_like(primary), seconds, np.random.default_rng([seed, view, head]))
        raw.append(counts)
        log.add(scan=1, view=view, head=head, start=0, end=seconds, exposure=seconds, live=live, counts=float(counts[0].sum()), status=0, true_angle=angle, true_sweep=0, true_radius=radius,
                true_centre=off[head], said_angle=angle + said_angle, said_sweep=0, said_radius=radius, said_centre=said[head])
    return np.stack(raw), log


def _image(raw, log, **more):
    return reconstruct.reconstruct(raw, log, CAMERA, slices=MIDDLE, scatter=False, iterations=2, **more)


# -- files ----------------------------------------------------------------------------------------------------------------------
def test_blocks_come_back_and_a_changed_byte_is_found(tmp_path):
    writer = BlockWriter(tmp_path, "raw")
    pictures = [np.arange(12, dtype="<u2").reshape(3, 4) * n for n in range(3)]
    for n, picture in enumerate(pictures):
        writer.append(picture, view=n)
    writer.close()
    reader = BlockReader(tmp_path, "raw")
    assert [row["view"] for row in reader.rows] == [0, 1, 2]
    assert all((a == b).all() for a, b in zip(reader, pictures))
    data = bytearray((tmp_path / "raw.bin").read_bytes())
    data[30] ^= 1
    (tmp_path / "raw.bin").write_bytes(data)
    with pytest.raises(BlockError):
        BlockReader(tmp_path, "raw").read(1)


def test_the_reconstruction_cannot_get_a_true_position(tmp_path):
    _, log = _scan(phantoms.point_source(), views=4, off=(5.0, -3.0))
    log.save(tmp_path)
    said = MachineLog.load(tmp_path).reported()
    assert said.centre.tolist() == [0, 0, 0, 0]
    for name in ("true_angle", "true_centre", "true_radius"):
        with pytest.raises(AttributeError):
            getattr(said, name)


# -- raw data ---------------------------------------------------------------------------------------------------------------------
def test_a_point_at_10_cm_has_the_published_width_and_sensitivity():
    seconds = 20.0
    primary, scattered = projector.expected(phantoms.point_source(37e6, 0, 0), CAMERA, projector.Pose(0, 0.0, 100.0))
    counts, live = projector.measure(primary, scattered, CAMERA, np.ones_like(primary), seconds, np.random.default_rng(1))
    seen = quality.planar_point(counts[0], CAMERA.places, CAMERA.pixel)
    assert seen["fwhm_across"] == pytest.approx(7.4, abs=0.5) and seen["fwhm_along"] == pytest.approx(7.4, abs=0.5)
    assert counts[0].sum() / seconds / live * 60 / 1000 == pytest.approx(170, rel=0.10)               # 1 mCi: cpm / uCi


def test_a_point_is_where_the_geometry_says_for_both_heads():
    phantom, along, across = phantoms.point_source(1e6, 40, -25), *CAMERA.places
    for angle in (0, 35, 90, 200):
        for head in (0, 1):
            primary, _ = projector.expected(phantom, CAMERA, projector.Pose(head, angle, 150, 4.0))
            assert (primary.sum(0) * across).sum() / primary.sum() == pytest.approx(40 * math.cos(math.radians(angle)) - 25 * math.sin(math.radians(angle)) + 4, abs=0.05)
    near, far = (projector.expected(phantoms.point_source(1e6, 0, 60), CAMERA, projector.Pose(head, 0, 150))[0].max() for head in (0, 1))
    assert near > 1.5 * far                                       # head A is above the patient at angle 0


def test_a_plane_is_the_same_as_the_map():
    phantom, x, t = phantoms.torso(), np.linspace(-220, 220, 45), np.linspace(-280, 280, 71)
    fast, slow = phantom.plane(x, 0.8 * t - 20, 0.6 * t + 15, 4.0), phantom.maps(x[:, None], (0.8 * t - 20)[None], (0.6 * t + 15)[None], 4.0)
    assert np.array_equal(fast[0], slow[0]) and np.array_equal(fast[1], slow[1])


def test_the_patients_heart_is_on_the_left():
    """The head is at +x and the patient lies on the back (+z is the front): the left hand is at -y."""
    defect = next(center for name, center, _ in phantoms.torso().spheres if name == "defect")
    assert defect[1] < 0 < defect[2]


# -- reconstruction ------------------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def good_point():
    raw, log = _scan(phantoms.point_source())
    return quality.point(_image(raw, log)), float(_image(raw, log).values.sum() * CAMERA.pixel ** 3 / 1000)


def test_a_point_comes_back_at_its_place_with_its_activity(good_point):
    point, activity = good_point
    assert point["at"] == pytest.approx([0, 20, 10], abs=0.5)
    assert activity == pytest.approx(37e6, rel=0.02)


@pytest.mark.parametrize("pixels", [0.5, 1.0])
def test_an_unknown_centre_of_rotation_spoils_the_image_and_a_known_one_does_not(good_point, pixels):
    off = (pixels * CAMERA.pixel, pixels * CAMERA.pixel)
    raw, log = _scan(phantoms.point_source(), off=off)
    spoiled = quality.point(_image(raw, log))
    assert max(spoiled["fwhm"][1:]) > 1.03 * max(good_point[0]["fwhm"][1:])
    assert math.dist(spoiled["at"], (0, 20, 10)) > 0.2 * off[0]
    raw, log = _scan(phantoms.point_source(), off=off, said=off)
    assert quality.point(_image(raw, log))["fwhm"] == pytest.approx(good_point[0]["fwhm"], rel=0.03)


def test_a_wrong_reported_angle_turns_the_image():
    raw, log = _scan(phantoms.point_source(), said_angle=10.0)
    y, z = quality.point(_image(raw, log))["at"][1:]
    assert math.degrees(math.atan2(z, y) - math.atan2(10, 20)) == pytest.approx(10, abs=2)


def test_forward_and_back_are_each_others_transpose():
    _, log = _scan(phantoms.point_source(), views=4, off=(3.0, -2.0), said=(3.0, -2.0))
    n, slices = CAMERA.across, slice(44, 52)
    model = reconstruct.Model(CAMERA, log.reported(), slices, np.full((CAMERA.along, n, n), 0.01)[slices])
    rng = np.random.default_rng(3)
    image, picture = rng.random((n * n, 8)).astype(np.float32), rng.random((8, n)).astype(np.float32)
    for k in range(4):
        view = model.view(k)
        assert float((model.forward(image, view) * picture).sum()) == pytest.approx(float((image * model.back(picture, view)).sum()), rel=1e-4)


# -- the camera as a part of a project -----------------------------------------------------------------------------------------------
def _run_camera(tmp_path, monkeypatch, name, **settings):
    monkeypatch.setenv("EMBEDDYN_SCANS_DIR", str(tmp_path / name))
    camera = GammaCamera(phantom="point", time_factor=100, name="t", image=0, **settings)
    values = dict.fromkeys(camera.inputs, 0.0) | {"radius_a": 0.1, "radius_b": 0.1, "said_radius_a": 0.1, "said_radius_b": 0.1, "shift_a": 5.0, "scan": 1, "state": 4}
    camera.start(values)
    t, events, outputs = 0.0, [], {}
    for view in range(3):
        for gate in (1, 1, 1, 0):
            outputs = dict(camera.step(t, t + 0.01, values | {"view": view, "gate": gate, "angle": view * 0.1, "said_angle": view * 0.1}))
            events += camera.pop_events()
            t += 0.01
    camera.step(t, t + 0.01, values | {"state": 6, "view": 2})
    events += camera.pop_events()
    camera.stop()
    return next((tmp_path / name).glob("*/scan-1")), events, outputs


def test_the_camera_counts_while_the_gate_is_open_and_repeats_itself(tmp_path, monkeypatch):
    folder, events, outputs = _run_camera(tmp_path, monkeypatch, "one")
    log = MachineLog.load(folder)
    assert len(log) == 6 and outputs["views"] == 3
    assert log.reported().exposure == pytest.approx([3.0] * 6)       # three steps of 10 ms, 100 times
    assert log.errors()["centre"] == pytest.approx([5.0, 0.0] * 3)         # said - true; the head's shift is the other way round
    assert outputs["middle_a"] - outputs["middle_b"] == pytest.approx(-5.0, abs=0.3)
    again, *_ = _run_camera(tmp_path, monkeypatch, "two")
    assert all((folder / name).read_bytes() == (again / name).read_bytes() for name in ("raw.bin", "machine-log.bin", "uniformity.bin"))
    other, *_ = _run_camera(tmp_path, monkeypatch, "three", seed=2)
    assert (folder / "raw.bin").read_bytes() != (other / "raw.bin").read_bytes()


def test_no_pixels_go_through_the_events(tmp_path, monkeypatch):
    folder, events, _ = _run_camera(tmp_path, monkeypatch, "one")
    assert {port for _, port, _ in events} == {"projections", "blocks"}
    assert max(len(json.dumps(payload)) for *_, payload in events) < 600
    assert (folder / "raw.bin").stat().st_size > 100_000


def test_a_weak_phototube_is_missing_in_the_counts(tmp_path, monkeypatch):
    good, *_ = _run_camera(tmp_path, monkeypatch, "good")
    weak, *_ = _run_camera(tmp_path, monkeypatch, "weak", weak_tube_head=1, weak_tube_across=15.0, weak_tube_left=0.5)
    a, b = (BlockReader(folder, "raw").read(0)[0].sum() for folder in (good, weak))
    assert b < 0.75 * a
    assert BlockReader(good, "uniformity").read(0) == pytest.approx(BlockReader(weak, "uniformity").read(0))   # the service table is older than the fault


def test_the_image_of_a_scan_folder(tmp_path):
    raw, log = _scan(phantoms.point_source(), views=16)
    writer = BlockWriter(tmp_path, "raw")
    for picture in raw:
        writer.append(picture)
    writer.close()
    log.save(tmp_path)
    flood = BlockWriter(tmp_path, "uniformity")
    flood.append(np.ones((2, CAMERA.along, CAMERA.across), "<f4"))
    flood.close()
    scanfile.write_json(tmp_path / "scan.json", scanfile.scan_json(CAMERA, phantom={"name": "point", "settings": {}}))
    image = scanfile.image_of(tmp_path, iterations=1, subsets=2)
    assert quality.point(image)["at"] == pytest.approx([0, 20, 10], abs=1.5)
    assert (tmp_path / "image.png").read_bytes()[:4] == b"\x89PNG" and (tmp_path / "slices.png").is_file()
    assert "NOT FOR DIAGNOSIS" in json.loads((tmp_path / "image.json").read_text())["note"]


# -- the project ------------------------------------------------------------------------------------------------------------------------
PROJECT = Path(__file__).parents[2] / "examples/mechatronics/projects/spect-scanner"


@pytest.mark.parametrize("name", ["spect-calibration", "spect-patient"])
def test_the_3d_scanner_moves_with_the_true_positions(name):
    from embeddyn.mechatronics.gui import bodymodel
    nodes = yaml.safe_load((PROJECT / f"{name}.yaml").read_text(encoding="utf-8"))["metadata"]["gui"]["nodes"]
    body = next(node for node in nodes if node["part"] == "scene_model")
    assert not bodymodel.check(body["settings"]["model"])
    assert body["channels"] == {"orbit": "gantry.angle", "radius_a": "gantry.head_a_radius", "radius_b": "gantry.head_b_radius"}


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode")
def test_the_firmware_finds_the_centre_of_rotation(tmp_path, monkeypatch):
    """The real firmware, 8 views over half a turn, no image: about a minute."""
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    monkeypatch.setenv("EMBEDDYN_SCANS_DIR", str(tmp_path))
    raw = yaml.safe_load((PROJECT / "spect-calibration.yaml").read_text(encoding="utf-8"))
    raw["duration_seconds"] = 9
    raw["signals"]["set.sequence"]["initial"], raw["signals"]["set.views"]["initial"] = 1, 8
    raw["instances"]["camera"]["options"]["parameters"]["image"] = 0
    raw = json.loads(json.dumps(raw).replace('"renode/', f'"{PROJECT}/renode/').replace('"firmware/', f'"{PROJECT}/firmware/').replace('"mujoco/', f'"{PROJECT}/mujoco/').replace('"parts/', f'"{PROJECT}/parts/'))
    (tmp_path / "short.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    project = MechatronicProject.load(tmp_path / "short.yaml")
    last = CoSimulationOrchestrator(project, build_adapters(project)).run()[-1]
    assert last["gantry_mcu.state"] == 6 and last["gantry_mcu.fault"] == 0
    assert last["gantry_mcu.centre_a"] == pytest.approx(-5.0, abs=1.0) and last["gantry_mcu.centre_b"] == pytest.approx(3.0, abs=1.0)
