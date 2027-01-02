"""Raw data of real scanners: the format, the jumping focal spot, and the measurements on the accreditation phantom."""
from __future__ import annotations

import json
import math
import os
import struct
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import pytest
import yaml
from scipy import ndimage

from embeddyn.mechatronics.imaging import acr, ctbody, ctfile, dicom, phantomtest, realct
from embeddyn.mechatronics.imaging.ctbody import Body, Solid
from embeddyn.mechatronics.imaging.ctdetector import Ct
from embeddyn.mechatronics.imaging.ctimage import CtImage, Spot, reconstruct
from embeddyn.mechatronics.imaging.xray import attenuation

WATER = float(attenuation("water", 70.0))
# left and right, up and down, head and feet are all different
THINGS = Body("things", (Solid("cylinder", (0, 0, 0), (200, 60, 60), "water"), Solid("cylinder", (0, 30, 12), (200, 10, 10), "plastic"), Solid("cylinder", (-99, -25, -20), (100, 8, 8), "air")))
PHOTONS = 2e4
SPOTS = {"FFSNONE": [(0.0, 0.0, 0.0)], "FFSZ": [(3.4e-4, 0.0, 0.0), (3.3e-4, 5.45, -0.66)]}


def _view(jumps, number, phi, z, spot, body, rows=12, channels=180, turn=576):
    """One view as the format's manual describes it: seen from the table, angles against the clock from the top, z away from the table."""
    radius, long, wide, tall, middle = 595.0, 1085.6, 1.6, 1.1, (91.25, 6.5)
    delta, out, along = spot
    flat = lambda angle, far: np.array([-far * math.sin(angle), far * math.cos(angle)])      # noqa: E731        right, up
    fan, high = (np.arange(1, channels + 1) - middle[0]) * wide / long, -(np.arange(1, rows + 1) - middle[1]) * tall
    c, s = math.cos(phi), math.sin(phi)
    x0, y0 = long * np.sin(fan), radius - long * np.cos(fan)
    source = np.array([*flat(phi + delta, radius + out), z + along])
    cells = np.stack(np.broadcast_arrays((x0 * c - y0 * s)[:, None], (x0 * s + y0 * c)[:, None], z + high[None]), -1).reshape(-1, 3)
    ours = lambda p: np.stack([p[..., 2], -p[..., 0], p[..., 1]], -1)                        # noqa: E731        our x, y, z
    ray = ours(cells) - ours(source)
    ray /= np.linalg.norm(ray, axis=1, keepdims=True)
    mu = np.array([float(attenuation(m, 70.0)) for m in body.materials]) / WATER * 0.0192
    p = (body.paths(ours(source), ray) @ mu).reshape(channels, rows)
    f = lambda *v: struct.pack(f"<{len(v)}f", *v)                # noqa: E731
    u = lambda v: struct.pack("<H", v)                           # noqa: E731
    elements = {(8, 0x70): b"MAKER ", (0x10, 0x10): b"Things", (0x18, 0x60): b"120 ", (0x18, 0x1150): b"500 ", (0x18, 0x1151): b"300 ", (0x20, 0x13): str(number).encode().ljust(6),
                (0x28, 0x1052): b"-0.1", (0x28, 0x1053): b"0.0001", (0x7029, 0x1002): f(wide), (0x7029, 0x1006): f(tall), (0x7029, 0x100B): b"CYLINDRICAL ", (0x7029, 0x1010): u(rows), (0x7029, 0x1011): u(channels),
                (0x7031, 0x1001): f(phi % (2 * math.pi)), (0x7031, 0x1002): f(z), (0x7031, 0x1003): f(radius), (0x7031, 0x1031): f(long), (0x7031, 0x1033): f(*middle), (0x7033, 0x100B): f(delta), (0x7033, 0x100C): f(along),
                (0x7033, 0x100D): f(out), (0x7033, 0x100E): jumps.encode().ljust(8), (0x7033, 0x1013): u(turn), (0x7033, 0x1065): f(*[PHOTONS] * channels), (0x7041, 0x1001): b"0.0192", (0x7FE0, 0x10): np.rint((p + 0.1) / 0.0001).astype("<u2").tobytes()}
    nested = struct.pack("<HHI", 0x12, 0x64, 0xFFFFFFFF) + struct.pack("<HHI", 0xFFFE, 0xE000, 0xFFFFFFFF) + struct.pack("<HHI", 0x20, 0x13, 2) + b"77" + struct.pack("<HHIHHI", 0xFFFE, 0xE00D, 0, 0xFFFE, 0xE0DD, 0)
    meta = struct.pack("<HH2sH", 2, 0x10, b"UI", 18) + b"1.2.840.10008.1.2\0"
    body_ = b"".join((nested if tag == (0x18, 0x60) else b"") + struct.pack("<HHI", *tag, len(v)) + v for tag, v in sorted(elements.items()))
    return b"\0" * 128 + b"DICM" + struct.pack("<HH2sHI", 2, 0, b"UL", 4, len(meta)) + meta + body_


def _file(path, jumps="FFSZ", way=-1, views=1300, turn=576, leave=None, body=THINGS):
    spots = SPOTS[jumps]
    with zipfile.ZipFile(path, "w") as file:
        file.writestr("LICENSE", "words")
        for n in np.random.default_rng(1).permutation(views):    # in no order, as they come
            if n != leave:
                file.writestr(f"{n:05d}.dcm", _view(jumps, n + 1, 1.0 + way * n * 2 * math.pi / turn, 6.0 - n * 12 / views, spots[n % len(spots)], body, turn=turn))
    return path


@pytest.mark.parametrize("jumps, way", [("FFSZ", -1), ("FFSZ", 1), ("FFSNONE", -1)])
def test_a_scan_in_the_open_format_becomes_an_image_with_everything_in_its_place(tmp_path, jumps, way):
    scan = realct.open_scan(_file(tmp_path / "scan.zip", jumps, way))
    assert len(scan.spots) == len(SPOTS[jumps]) and scan.about["phantom"] == "Things" and scan.about["kv"] == 120
    image = realct.calculate(scan, np.array([-2.0, 4.0]), 150, 150, workers=1)
    gy, gz = np.meshgrid(image.y, image.z, indexing="ij")
    at = lambda n, y, z, r=5: float(image.values[n][np.hypot(gy - y, gz - z) < r].mean())    # noqa: E731
    plastic = 1000 * (float(attenuation("plastic", 70.0)) / WATER - 1)
    for n in (0, 1):
        assert at(n, 0, 0) == pytest.approx(0, abs=3) and at(n, 30, 12) == pytest.approx(plastic, abs=4)
        here = np.where(np.hypot(gy - 30, gz - 12) < 14, np.clip(image.values[n] / plastic, 0, 1), 0)
        assert (here * gy).sum() / here.sum() == pytest.approx(30, abs=0.15) and (here * gz).sum() / here.sum() == pytest.approx(12, abs=0.15)
    assert at(0, -25, -20) < -985 and at(1, -25, -20) == pytest.approx(0, abs=4)              # the hole is towards the feet: it ends at x = 1
    facts = realct.save(tmp_path / "image", image, scan)
    assert facts["note"] == realct.NOTE and np.abs(ctfile.load_image(tmp_path / "image").values - np.clip(image.values, -1024, 3071)).max() <= 0.51


def test_a_wrong_idea_of_the_focal_spot_is_seen(tmp_path):
    """The pair of the test above: who ignores the jump gets a worse image."""
    scan = realct.open_scan(_file(tmp_path / "scan.zip"))
    good = realct.calculate(scan, np.array([4.0]), 150, 150, workers=1)
    scan.spots = (realct.Spot(), realct.Spot())
    bad = realct.calculate(scan, np.array([4.0]), 150, 150, workers=1)
    gy, gz = np.meshgrid(good.y, good.z, indexing="ij")
    far = np.hypot(gy, gz)
    edge = (far > 57) & (far < 63)
    true = np.where(far < 60, 0, -1000)
    assert np.abs(bad.values[0] - true)[edge].mean() > 1.15 * np.abs(good.values[0] - true)[edge].mean()


def test_a_scan_with_a_missing_view_is_refused(tmp_path):
    with pytest.raises(ValueError, match="missing"):
        realct.open_scan(_file(tmp_path / "scan.zip", views=30, leave=12))


def test_a_folder_without_views_and_another_kind_of_file_are_refused(tmp_path):
    with pytest.raises(ValueError, match="no views"):
        realct.open_scan(tmp_path)
    (tmp_path / "a.dcm").write_bytes(b"\0" * 400)
    with pytest.raises(ValueError, match="not a DICOM file"):
        realct.open_scan(tmp_path)
    dicom.write(tmp_path / "a.dcm", {(8, 0x16): ("UI", dicom.CLASSES["CT"]), (8, 0x18): ("UI", "1.2")})
    with pytest.raises(ValueError, match="another way"):
        realct.open_scan(tmp_path)


def test_the_twin_of_a_scan_shows_the_same_things_with_the_noise_of_its_photons(tmp_path):
    """The file's own things are drawn without noise; the twin draws the same body with 20 000 photons for each cell."""
    scan = realct.open_scan(_file(tmp_path / "scan.zip"))
    twin = realct.Twin.of(scan, THINGS, (0.0, 0.0, 0.0))
    real, made = (realct.calculate(s, np.array([4.0]), 150, 150, workers=1).values[0] for s in (scan, twin))
    grid = np.hypot(*np.meshgrid(np.arange(150) - 74.5, np.arange(150) - 74.5, indexing="ij"))
    assert made[grid < 20].mean() == pytest.approx(real[grid < 20].mean(), abs=4)
    assert real[grid < 20].std() < 4 < 8 < made[grid < 20].std()
    shift = [float((v * np.arange(150)[:, None]).sum() / v.sum()) for v in (real + 1000, made + 1000)]
    assert shift[0] == pytest.approx(shift[1], abs=0.1)
    assert twin.about["scanner"].startswith("simulated") and realct.calculate(twin, np.array([4.0]), 150, 16, workers=1).about["note"].startswith("SIMULATED")


def test_the_widths_of_the_focal_spot_and_of_a_cell_add_up():
    """A wire on the axis, moved in small steps across a channel: how wide is it drawn? Both widths must be in it; moved against each other they would cancel."""
    ct = Ct(focus=595, detector=1085.6, channels=64, rows=1, row=0.6, field=43, views=576, shift=0.25)
    wire = Body("wire", (Solid("cylinder", (0, 0, 0), (50, 0.6, 0.6), "water"),))
    at, found = ct.focus * np.sin(ct.fan), []
    pitch = float(np.diff(at).mean())
    for off in np.arange(40) * pitch / 40:
        lines = realct._rays(ct, Spot(), wire, (0.0, float(off), 0.0, 5.0), 0.0, 0.0, 120.0, np.array([[1.0]]), np.full(64, 1e30), (1,))[0]
        found.append(np.stack([at - off, lines]))
    x, p = np.concatenate(found, 1)
    spread = math.sqrt((p * x ** 2).sum() / p.sum() - ((p * x).sum() / p.sum()) ** 2)
    spot, cell = realct.SPOT * (1 - 595 / 1085.6), realct.CELL * pitch
    assert spread == pytest.approx(math.sqrt((spot ** 2 + cell ** 2) / 12 + 0.6 ** 2 / 4), rel=0.03)              # cancelling: 16 % less


def test_the_calculation_itself_does_not_change_a_number():
    """Exact rays of one energy on the real scanner's path: then no scatter and no spectrum can excuse a deviation."""
    at = lambda a: (0.0, 62.5 * math.cos(math.radians(a)), 62.5 * math.sin(math.radians(a)))                   # noqa: E731
    numbers = {"water": 0.0, "air": -1000.0, "polyethylene": -95.0, "plastic": 120.0, "bone": 955.0}
    body = Body("rods", (Solid("cylinder", (0, 0, 0), (500, 100, 100), "water"), *(Solid("cylinder", at(a), (500, 12.5, 12.5), m) for a, m in zip((225, 45, 315, 135), list(numbers)[1:]))))
    ct = Ct(focus=595, detector=1085.6, channels=368, rows=1, row=0.6, field=251.2, views=576, shift=1.125)
    spots, step, mu = (Spot(-3.4e-4), Spot(-3.3e-4, 5.45)), 2 * math.pi / 1152, np.array([1 + numbers[m] / 1000 for m in body.materials])
    p = np.zeros((1152, 1, 368), np.float32)
    for n in range(len(p)):
        c, s, spot = math.cos(n * step), math.sin(n * step), spots[n % 2]
        y, z = 1085.6 * np.sin(ct.fan), 595 - 1085.6 * np.cos(ct.fan)
        v, w = -(595 + spot.out) * math.sin(spot.turn), (595 + spot.out) * math.cos(spot.turn)
        source = np.array([0, v * c - w * s, v * s + w * c])
        ray = np.stack([0 * y, y * c - z * s, y * s + z * c], 1) - source
        p[n, 0] = body.paths(source, ray / np.linalg.norm(ray, axis=1, keepdims=True)) @ mu
    image = reconstruct(p, 0, np.zeros(len(p)), ct, np.array([0.0]), 220, 220, spots=spots)
    for name, a in (("air", 225), ("polyethylene", 45), ("plastic", 315), ("bone", 135)):
        assert image.values[0][acr.disc(image, *at(a)[1:], 200)].mean() == pytest.approx(numbers[name], abs=2)
    assert image.values[0][acr.disc(image, 0, 0, 400)].mean() == pytest.approx(0, abs=0.5)


@lru_cache(maxsize=1)
def _drawn(turn=7.0, y=3.0, z=-2.0, pixels=440, size=220.0):
    """A slice of each module, and one beside the phantom: true numbers, a little blur."""
    body = ctbody.accreditation()
    fine = (np.arange(2 * pixels) - (2 * pixels - 1) / 2) * size / pixels / 2
    gy, gz = np.meshgrid(fine, fine, indexing="ij")
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    a, b = (gy - y) * c + (gz - z) * s, (gz - z) * c - (gy - y) * s
    out = []
    for x in (-82, -60, -20, 20, 60, 82):
        here = Body("slice", tuple(s for s in body.solids if abs(x - s.center[0]) <= s.size[0]))
        out.append(ndimage.gaussian_filter(here.hounsfield(np.float32(x), a, b, 70.0).reshape(pixels, 2, pixels, 2).mean((1, 3)), 0.5))
    return out, (np.arange(pixels) - (pixels - 1) / 2) * size / pixels


def _phantom(way=1, noise=6.0, part=slice(None)):
    """An image of the phantom without any scanner."""
    x = np.arange(-88.0, 89.0, 4.0)[part]
    drawn, at = _drawn()
    values = np.stack([drawn[int((v + 80) // 40) + 1] for v in x]) + noise * np.random.default_rng(1).standard_normal((len(x), len(at), len(at)), np.float32)
    return CtImage((values if way > 0 else values[::-1]).astype(np.float32), x, at, at, {"mas_effective": 50.0, "slice_mm": 4.0, "kv": 120.0, "kernel": "standard"})


@pytest.mark.parametrize("way", [1, -1])
def test_the_phantom_is_found_wherever_it_lies_and_measured(way):
    image = _phantom(way=way)
    found = acr.measure(image)
    assert found["lies"]["y_mm"] == pytest.approx(3, abs=0.2) and found["lies"]["z_mm"] == pytest.approx(-2, abs=0.2) and found["lies"]["radius_mm"] == pytest.approx(100, abs=0.4)
    first, last = found["modules_mm"]["1"], found["modules_mm"]["4"]
    assert sum(first) / 2 == pytest.approx(-60 * way, abs=3) and sum(last) / 2 == pytest.approx(60 * way, abs=4)
    assert found["hu"]["water"] == pytest.approx(0, abs=1) and found["hu"]["air"] == pytest.approx(-1000, abs=2) and found["hu"]["bone"] == pytest.approx(1000 * (float(attenuation("bone rod", 70.0)) / WATER - 1), abs=4)
    assert found["contrast"] == pytest.approx(6, abs=1) and found["noise"] == pytest.approx(6, abs=0.4) and found["noise_200"] == pytest.approx(3, abs=0.2) and abs(found["uneven"]) < 1
    assert found["bars"]["4"] > found["bars"]["7"] > found["bars"]["12"] and found["bars"]["4"] > 0.6


def test_each_limit_notices_its_own_fault():
    """The pairs: a good image, and one with a wrong scale, too little evenness, too much noise."""
    image = _phantom()
    image.values *= 0.99                                         # the drawn polyethylene and acrylic fit their limits
    bad = lambda image: {line["name"] for line in acr.judge(acr.measure(image)) if not line["holds"]}         # noqa: E731
    clean = bad(image)
    assert not clean & {"water", "air", "edge against middle", "contrast to noise"}
    shifted = CtImage(image.values + 9, image.x, image.y, image.z, image.about)
    assert "water" in bad(shifted) and "edge against middle" not in bad(shifted)
    gy, gz = np.meshgrid(image.y, image.z, indexing="ij")
    cupped = CtImage(image.values + 9 * ((gy - 3) ** 2 + (gz + 2) ** 2) / 66 ** 2, image.x, image.y, image.z, image.about)
    assert "edge against middle" in bad(cupped)
    noisy = CtImage(image.values + 12 * np.random.default_rng(2).standard_normal(image.values.shape).astype(np.float32), image.x, image.y, image.z, image.about)
    assert "contrast to noise" in bad(noisy)


def test_a_part_of_the_phantom_is_measured_as_far_as_it_goes_and_something_else_is_refused():
    only = acr.measure(_phantom(part=slice(3, 11)))
    assert set(only["modules_mm"]) == {"1"} and "bars" not in only and "uneven" not in only
    even = _phantom(part=slice(24, 31))
    with pytest.raises(ValueError, match="neither"):
        acr.measure(even)
    even.values[:] = -1000
    with pytest.raises(ValueError, match="no phantom"):
        acr.measure(even)


def _store(folder, image):
    writer = ctfile.BlockWriter(folder, "image")
    writer.append(np.clip(np.rint(image.values), -1024, 3071).astype("<i2"))
    writer.close()
    ctfile.write_json(folder / "image.json", {**image.about, "x_mm": image.x.tolist(), "y_mm": [image.y[0], image.y[-1]], "z_mm": [image.z[0], image.z[-1]]})


def test_the_labs_test_reports_a_finished_scan_and_says_why_it_cannot(tmp_path, capsys):
    test = phantomtest.PhantomTest()
    assert test.step(0, 1, {})["judged"] == 0 and not test.pop_events()
    _store(tmp_path / "good", _phantom())
    test.receive(1, "scan", {"finished": "good", "folder": str(tmp_path / "good"), "complete": True})
    out = dict(test.step(1, 2, {}))
    (_, port, said), = test.pop_events()
    assert port == "report" and out["judged"] == 7 and out["holds"] == sum(line["holds"] for line in said["judged"]) and out["bone"] > 800 and out["noise"] == pytest.approx(6, abs=0.4)
    assert test.picture("report").shape == (said["height"], said["width"], 3) and json.loads((tmp_path / "good/phantom.json").read_text())["measured"]["hu"]
    (tmp_path / "stopped").mkdir()
    test.receive(2, "scan", {"finished": "stopped", "folder": str(tmp_path / "stopped"), "complete": False})
    assert test.step(2, 3, {})["judged"] == 0 and "stopped" in test.pop_events()[0][2]["why"]
    phantomtest.main([str(tmp_path / "good"), "--picture", str(tmp_path / "report.png")])
    assert "polyethylene" in capsys.readouterr().out and (tmp_path / "report.png").read_bytes()[:4] == b"\x89PNG"


def test_low_contrast_is_judged_in_an_image_with_the_filter_for_soft_tissue(tmp_path):
    image, asked = _phantom(), []
    plain = acr.measure(image)
    quiet = CtImage(np.stack([ndimage.gaussian_filter(v, 1.5) for v in image.values]), image.x, image.y, image.z, image.about)
    both = acr.measure(image, lambda span: asked.append(span) or quiet)
    assert asked == [tuple(pytest.approx(v, abs=0.1) for v in plain["modules_mm"]["2"])]
    assert both["contrast_to_noise_same_filter"] == plain["contrast_to_noise"] and both["contrast_to_noise"] > 1.5 * plain["contrast_to_noise"]
    assert both["contrast"] == pytest.approx(plain["contrast"], abs=0.5) and both["noise"] == plain["noise"]
    _store(tmp_path / "image only", image)                       # without raw data there is nothing to calculate again
    assert phantomtest.soft(tmp_path / "image only") is None


def test_the_stored_values_of_the_real_scanner_name_their_source():
    real = phantomtest.real()
    assert "doi.org/10.7937/9npb-2637" in real["source"] and "CC BY 4.0" in real["licence"] and real["changes"] and real["hu"]["water"] == pytest.approx(0, abs=1)


def test_the_phantom_project_is_the_scanner_with_another_body():
    folder = Path(__file__).parents[2] / "examples/mechatronics/projects/ct-scan"
    scan, test = (yaml.safe_load((folder / f"{name}.yaml").read_text(encoding="utf-8")) for name in ("ct-scan", "ct-phantom"))
    options = test["instances"].pop("test")["options"]
    assert set(options["outputs"]) == set(phantomtest.PhantomTest.outputs) and options["subscribe"] == {"scan": "gantry.blocks"} and options["events"] == {"report": "test.report"}
    assert all(signal in test["signals"] for signal in (*options["outputs"].values(), "test.report"))
    assert test["instances"]["gantry"]["options"]["parameters"]["body"] == "accreditation"
    for project in (scan, test):
        del project["instances"]["gantry"]["options"]["parameters"]
    assert test["instances"] == scan["instances"]
    assert all(channel in test["signals"] for node in test["metadata"]["gui"]["nodes"] for channel in node["channels"].values())


@pytest.mark.skipif(not os.environ.get("EMBEDDYN_REAL_CT"), reason="needs the phantom scan of the Cancer Imaging Archive; its .zip in EMBEDDYN_REAL_CT")
def test_the_real_scan_gives_the_stored_values():
    """Five minutes."""
    scan, real = realct.open_scan(Path(os.environ["EMBEDDYN_REAL_CT"])), phantomtest.real()
    found = acr.measure(realct.calculate(scan, np.arange(-238.0, -221.5, 2.0), 250, 400))
    for name, value in real["hu"].items():
        assert found["hu"][name] == pytest.approx(value, abs=1.5), name
    assert found["mtf50"] == pytest.approx(real["mtf50"], abs=0.15)
