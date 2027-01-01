"""CT, PET and SPECT with one table: the coordinator and its guards, one log for three images, their DICOM files, the whole project."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import struct
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
import yaml

from embeddyn.mechatronics.imaging import ctfile, dicom, fusion, hybrid, petfile, scanfile, study
from embeddyn.mechatronics.imaging.blocks import BlockWriter
from embeddyn.mechatronics.imaging.ctdetector import Ct, Detector, Pose, pack
from embeddyn.mechatronics.imaging.ctimage import service
from embeddyn.mechatronics.imaging.ctscanner import CtGantry
from embeddyn.mechatronics.imaging.petscanner import PetScanner
from embeddyn.mechatronics.imaging.projector import Camera, expected, measure
from embeddyn.mechatronics.imaging.projector import Pose as Head

PROJECT = Path(__file__).resolve().parents[2] / "examples/mechatronics/projects/whole-scanner"
_spec = importlib.util.spec_from_file_location("whole_bench", PROJECT / "bench.py")
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)
compiler = pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
magick = pytest.mark.skipif(not shutil.which("identify"), reason="needs ImageMagick, a program that has nothing to do with this one")
OFF_PET, OFF_SPECT = bench.OFF
LOAD = 135.0                                                      # kg: the tabletop bends 3.9 mm more at the SPECT than at the CT


# -- the coordinator ---------------------------------------------------------------------------------------------------------------------------------
@compiler
def test_one_order_takes_the_body_through_all_three_planes():
    b = bench.Bench().scan()
    assert b.state == "idle" and not b.faults() and b.fused_wrong() < 0.1
    seen = [bench.STATES[r[1]] for r in b.rows]
    assert [s for n, s in enumerate(seen) if n == 0 or s != seen[n - 1]] == ["idle", "CT", "heads out", "PET", "table on its way", "heads in", "SPECT", "heads back", "images", "idle"]


@compiler
@pytest.mark.parametrize("planes, leaves_out", [(0, {"PET", "SPECT"}), (bench.PET, {"SPECT"}), (bench.SPECT, {"PET"})])
def test_a_plane_can_be_left_out(planes, leaves_out):
    b = bench.Bench(planes=planes).scan()
    seen = {bench.STATES[r[1]] for r in b.rows}
    assert b.state == "idle" and not b.faults() and not seen & leaves_out and {"CT", "PET", "SPECT"} - leaves_out <= seen and b.i.ready == 1


@compiler
def test_the_capsules_give_both_alignments_and_a_plane_without_one_is_refused():
    b = bench.Bench(align=None)
    b.scan()
    assert b.faults() == {"alignment"} and b.state == "idle"
    b.scan(capsules=1)
    assert b.o.aligned == 3 and b.wrong() < 0.1 and not b.faults()


@compiler
@pytest.mark.parametrize("key", bench.GUARDS)
def test_a_guard_catches_its_fault_and_nothing_else_would(key):
    *_, harmless, harm, _ = bench.GUARDS[key]
    (seen, alone), (_, none), (_, together) = (bench.try_guard(key, how) for how in ("alone", "none", "all"))
    assert bench.WORDS.get(key, key) in seen
    assert alone <= harmless and together <= harmless and none >= harm


# -- three scans without controllers, in the files that the project writes ---------------------------------------------------------------------------
def _ct(folder, ct, lift, length=60.0, kv=120.0):
    body, detector, rng = hybrid.make("capsules").body, Detector(ct, 1), np.random.default_rng(1)
    feed = 1.375 * ct.rows * ct.row
    count = int((length + 12) / feed * ct.views) + ct.views // 2 + ct.views // 5
    ctfile.save_table(folder, service(ct, detector, kv, 1))
    detector.glowing = None
    raw, log, step = BlockWriter(folder, "raw"), ctfile.ViewLog(), 0.5 / ct.views
    for k in range(count):
        pose = Pose((k + 0.5) * 360 / ct.views % 360, (k - (count - 1) / 2) * feed / ct.views, kv, 100 * step, step, 360 / ct.views, 0.0, 0.0, lift)
        raw.append(pack(detector.count(*detector.signal(body, pose, (1, 1, 1)), step, rng))[None])
        log.add(scan=1, number=k + 1, view=k % ct.views, time=k * step, marks=1, reference=detector.reference(pose, rng), true_angle=pose.angle, said_angle=pose.angle, true_travel=pose.travel, said_travel=pose.travel,
                true_kv=kv, said_kv=kv, true_mas=pose.mas, said_mas=pose.mas, true_side=0, said_side=0, true_lift=lift, said_lift=0)
    raw.close()
    log.save(folder)
    ctfile.write_json(folder / "scan.json", ctfile.scan_json(ct, name="capsules", kv=kv, complete=True, start_seconds=2.5))


def _pet(root, name, said_lift, sag, moved=0.0, seconds=0.5):
    os.environ["EMBEDDYN_SCANS_DIR"] = str(root)
    ring = PetScanner("capsules", place_ct=800.0, off_x=OFF_PET[0], off_y=OFF_PET[1], off_z=OFF_PET[2], model="python", workers=2, name=name)
    values = {**dict.fromkeys(ring.inputs, 0.0), "chain": 1, "table_ok": 1, "arm": 1, "use": 0xFFFFFF, "bed": 1, "top": 1910.0, "height": 800.0, "sag": sag, "said_travel": 1910.0, "said_lift": said_lift, "water": 18, "flow": 1,
              "bias": 28, "moved": moved}
    try:
        ring.start(values)
        steps = round(seconds / 1e-3)
        for k in range(steps + 2):
            if k == steps:
                values |= {"arm": 0, "images": 1}
            ring.step(8.0 + k * 1e-3, 8.001 + k * 1e-3, values)
    finally:
        ring.stop()
    return Path(next(e[2]["folder"] for e in ring.pop_events() if e[1] == "scan"))


def _spect(folder, said_lift, sag, moved=0.0, views=20, seconds=25.0, radius=200.0):
    camera, place = Camera(), (OFF_SPECT[0], OFF_SPECT[1] + moved, OFF_SPECT[2] - sag)
    body, even = hybrid.moved(hybrid.make("capsules").phantom, *place), np.ones((camera.along, camera.across))
    jobs = [(view, head, (view + 0.5) * 180 / views) for view in range(views) for head in (0, 1)]
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda j: measure(*expected(body, camera, Head(j[1], j[2], radius)), camera, even, seconds, np.random.default_rng(j[:2])), jobs))
    raw, log, flood = BlockWriter(folder, "raw"), hybrid.TableLog(), BlockWriter(folder, "uniformity")
    flood.append(np.stack([even, even]).astype("<f4"))
    flood.close()
    for (view, head, angle), (counts, live) in zip(jobs, got):
        raw.append(counts)
        log.add(scan=1, view=view, head=head, start=view * seconds, end=(view + 1) * seconds, exposure=seconds, live=live, counts=float(counts[0].sum()), status=0, true_angle=angle, said_angle=angle, true_sweep=0, said_sweep=0,
                true_radius=radius, said_radius=radius, true_centre=0, said_centre=0, true_travel=place[0], said_travel=0.0, true_side=place[1], said_side=0, true_lift=place[2], said_lift=said_lift)
    raw.close()
    log.save(folder)
    scanfile.write_json(folder / "scan.json", scanfile.scan_json(camera, name="capsules", phantom={"name": "capsules", "settings": {}, "mounted_off_mm": OFF_SPECT}, complete=True, time_factor=100.0, start_s=2000.0))


@pytest.fixture(scope="module")
def scans(tmp_path_factory):
    """135 kg on the table: it hangs lower in every plane, and the controllers reckon that, with a small error of their own."""
    root, before = tmp_path_factory.mktemp("whole"), os.environ.get("EMBEDDYN_SCANS_DIR")
    hang = [bench.sag(LOAD, at) for at in (bench.ZERO_CT, bench.ZERO_PET, bench.ZERO)]
    (root / "ct").mkdir()
    (root / "spect").mkdir()
    _ct(root / "ct", Ct(channels=448, field=250.0, views=492), -hang[0])
    _spect(root / "spect", hang[0] - hang[2], hang[2])
    pet = _pet(root, "pet", hang[0] - hang[1], hang[1])
    if before is None:
        os.environ.pop("EMBEDDYN_SCANS_DIR", None)
    else:
        os.environ["EMBEDDYN_SCANS_DIR"] = before
    return {"CT": root / "ct", "PET": pet, "SPECT": root / "spect"}


@pytest.fixture(scope="module")
def made(scans, tmp_path_factory):
    """The study after an alignment scan: its tables are what the three capsules gave."""
    folder = tmp_path_factory.mktemp("study")
    first = study.make(folder / "capsules", scans["CT"], scans["PET"], scans["SPECT"], points=True, day="20270101", seconds=36000)
    points = {plane: np.array(at) for plane, at in first["points_mm"].items()}
    align = {plane: (points[plane] - points["CT"]).mean(0) for plane in ("PET", "SPECT")}
    second = study.make(folder / "body", scans["CT"], scans["PET"], scans["SPECT"], align["PET"], align["SPECT"], day="20270101", seconds=36000, time_of_flight=False, iterations=1)
    return {"first": first, "points": points, "align": align, "facts": second, "folder": folder / "body"}


def test_one_scan_of_the_capsules_finds_both_alignments(made):
    for plane, off in (("PET", OFF_PET), ("SPECT", OFF_SPECT)):
        away = made["points"][plane] - made["points"]["CT"]
        assert np.abs(away.mean(0) - off).max() < 0.45 and np.abs(away - away.mean(0)).max() < 0.5, (plane, away)


def test_three_images_from_the_dicom_files_fit_within_four_millimetres(made):
    """The places come from nothing but the files. 4 mm was asked for with a loaded table."""
    found = {}
    for kind in ("CT", "PT", "NM"):
        values, places = dicom.volume(made["folder"] / "dicom" / kind)
        values[:, -60:, -12:] = values.min() if kind != "CT" else -1000                                   # not the letters in the corner
        found[kind] = fusion.spots(np.maximum(values + 940, 0) if kind == "CT" else values, places, 3, around=6.0 if kind == "CT" else 14.0)
    for kind in ("PT", "NM"):
        away = np.linalg.norm(fusion.matched(found["CT"], found[kind]) - found["CT"], axis=1)
        assert away.max() < 1.5, (kind, away)
    assert all(abs(v) < 0.6 for off in study.truth(made["folder"]).values() for v in off)


def test_the_images_need_nothing_but_the_one_log(made, scans, tmp_path):
    """Each scanner's own log is away: the same images to the last bit."""
    copies = {plane: shutil.copytree(folder, tmp_path / plane) for plane, folder in scans.items()}
    log = study.StudyLog.load(made["folder"])
    assert np.all(np.diff(log.rows["clock"]) >= 0) and [int(log.rows["plane"][k]) for k in (0, -1)] == [0, 2]
    for plane, folder in copies.items():
        assert log.part(plane).rows.tobytes() == study.LOGS[plane].load(folder).rows.tobytes(), plane
        for file in folder.glob("machine-log.*"):
            file.unlink()
    before = {plane: (scans[plane] / "image.bin").read_bytes() for plane in scans}
    ctfile.make_image(copies["CT"], **fusion.CT_PICTURE, log=log.part("CT"))
    ct = ctfile.load_image(copies["CT"])
    petfile.make_image(copies["PET"], study.ct_map(ct, 120.0), made["align"]["PET"], log=log.part("PET"), iterations=1, smooth=5.0)
    fusion.make(copies["CT"], copies["SPECT"], made["align"]["SPECT"], log=log.part("SPECT"))
    assert {plane: (copies[plane] / "image.bin").read_bytes() for plane in copies} == before


def test_a_patient_that_moved_after_the_ct_shows_in_the_truth_only(scans, made, tmp_path):
    hang = [bench.sag(LOAD, at) for at in (bench.ZERO_CT, bench.ZERO)]
    (tmp_path / "s").mkdir()
    _spect(tmp_path / "s", hang[0] - hang[1], hang[1], moved=8.0, views=4)
    study.make(tmp_path / "study", scans["CT"], None, tmp_path / "s", align_spect=made["align"]["SPECT"])
    assert study.truth(tmp_path / "study")["SPECT"] == pytest.approx([0, -8, 0], abs=0.6)


# -- DICOM -------------------------------------------------------------------------------------------------------------------------------------------
def test_the_places_in_the_files_are_those_of_the_reported_log(made):
    log, root = study.StudyLog.load(made["folder"]), made["folder"] / "dicom"
    image = json.loads((Path(made["facts"]["scans"]["CT"]) / "image.json").read_text())
    first = [dicom.read(p) for p in sorted((root / "CT").glob("*.dcm"))]
    assert [e[0x20, 0x32][2] for e in first] == pytest.approx(image["x_mm"])
    said = log.part("PET").reported()
    shift = float(np.average(said.travel, weights=said.seconds)) + made["align"]["PET"][0]
    along = np.array([dicom.read(p)[0x20, 0x32][2] for p in sorted((root / "PT").glob("*.dcm"))])
    assert np.abs(along[[0, -1]] + shift).max() < 76 + 4 and np.diff(along) == pytest.approx(4.0)
    said, whole = log.part("SPECT").reported(), dicom.read(root / "NM/NM.dcm")
    way = np.array([said.travel.mean(), 0.0, said.lift.mean()]) + made["align"]["SPECT"]
    camera = scanfile.camera_of(scanfile.about(Path(made["facts"]["scans"]["SPECT"])))
    along, across = camera.places
    corner = whole[0x54, 0x22][0][0x20, 0x32]
    assert corner == pytest.approx([-(across[-1] - way[1]), -(across[-1] - way[2]), along[0] - way[0]], abs=1e-6)


def test_the_files_belong_together_and_say_what_they_are(made):
    files = [dicom.read(p) for p in sorted((made["folder"] / "dicom").rglob("*.dcm"))]
    assert len(files) == made["facts"]["dicom_files"] and {e[8, 0x60] for e in files} == {"CT", "PT", "NM"}
    assert len({e[0x20, 0xD] for e in files}) == len({e[0x20, 0x52] for e in files}) == 1 and len({e[0x20, 0xE] for e in files}) == 3      # one study, one frame, three series
    assert len({e[8, 0x18] for e in files}) == len(files)
    for e in files:
        assert e[8, 0x16] == dicom.CLASSES[e[8, 0x60]] and len(e[8, 0x18]) <= 64
        assert e[0x10, 0x10].startswith("SIMULATED^") and e[0x28, 0x301] == e[0x28, 0x300] == e[0x10, 0x200] == "YES" and "NOT FOR DIAGNOSIS" in e[0x20, 0x4000]


def test_an_uneven_body_keeps_its_sides(tmp_path):
    """One block up, to the right hand and to the head. Right must be at smaller X, up at smaller Y, the head at larger Z."""
    places = [np.arange(n) * step - first for n, step, first in ((7, 4.25, 12.75), (80, 4.0, 158.0), (70, 4.0, 138.0))]
    grid = np.stack(np.meshgrid(*places, indexing="ij"), -1)
    values = 9000.0 * (np.abs(grid - (8.5, 42, 22)) < (3, 9, 13)).all(-1)
    for kind in ("PT", "NM"):
        dicom.save(tmp_path, dicom.Study("k", "block", "test", "20270101", 0), [dicom.Series(kind, values, places, "test")])
        again, there = dicom.volume(tmp_path / kind)
        assert all(a == pytest.approx(b) for a, b in zip(there, places)) and np.abs(again - values)[:, :60, :50].max() < 0.2
    one = dicom.read(tmp_path / "PT/PT-0006.dcm")
    pixels = np.frombuffer(one[0x7FE0, 0x10], "<u2").reshape(70, 80)
    rows, columns = np.nonzero(pixels[20:] > 30000)
    x0, y0, z0 = one[0x20, 0x32]
    assert x0 + 4 * columns.mean() == pytest.approx(-42, abs=2) and y0 + 4 * (rows.mean() + 20) == pytest.approx(-22, abs=2) and z0 == pytest.approx(8.5)


@magick
def test_another_program_opens_the_files_and_sees_the_same(made):
    def ask(path, form):
        return subprocess.run(["identify", "-format", form, str(path)], capture_output=True, text=True, check=True).stdout
    for kind in ("CT", "PT"):
        for path in sorted((made["folder"] / "dicom" / kind).glob("*.dcm"))[::9]:
            mine = dicom.read(path)
            size, place, step, frame = ask(path, "%wx%h|%[dcm:ImagePosition(Patient)]|%[dcm:PixelSpacing]|%[dcm:FrameofReferenceUID]").split("|")
            assert size == f"{mine[0x28, 0x11]}x{mine[0x28, 0x10]}" and frame.strip(" \0") == mine[0x20, 0x52]
            assert [float(v) for v in place.split("\\")] == pytest.approx(mine[0x20, 0x32]) and [float(v) for v in step.split("\\")] == pytest.approx(mine[0x28, 0x30])
    whole = made["folder"] / "dicom/NM/NM.dcm"
    assert ask(whole, "%w ").split() == [str(dicom.read(whole)[0x28, 0x11])] * dicom.read(whole)[0x28, 8]


# -- for the viewer ------------------------------------------------------------------------------------------------------------------------------------
def test_the_viewer_gets_the_volumes_and_all_files(made):
    computer = study.StudyComputer()
    assert computer.shape("study") is None
    computer.last = made["folder"]
    data = computer.shape("study")
    size = struct.unpack_from("<I", data)[0]
    head = json.loads(data[4:4 + size])
    assert [s["kind"] for s in head["series"]] == ["CT", "NM", "PT"] and "NOT FOR DIAGNOSIS" in head["note"]
    assert len(data) == 4 + size + sum(2 * int(np.prod(s["shape"])) for s in head["series"])
    with zipfile.ZipFile(BytesIO(computer.shape("study", "dicom"))) as file:
        assert len(file.namelist()) == made["facts"]["dicom_files"]


# -- the project ---------------------------------------------------------------------------------------------------------------------------------------
def _raw(kind):
    return yaml.safe_load((PROJECT / f"whole-scanner-{kind}.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("kind, subject", [("alignment", "capsules"), ("patient", "chest")])
def test_the_project_joins_every_pin_and_scans_one_body(kind, subject):
    from embeddyn.mechatronics.gui import bodymodel
    raw = _raw(kind)
    parts = {name: raw["instances"][name]["options"] for name in ("gantry", "pet_ring", "camera", "images")}
    for name, cls in (("gantry", CtGantry), ("pet_ring", PetScanner), ("camera", hybrid.TableCamera), ("images", study.StudyComputer)):
        assert set(parts[name]["inputs"]) == set(cls.inputs) and set(parts[name]["outputs"]) == set(cls.outputs), name
    assert parts["gantry"]["parameters"]["body"] == parts["camera"]["parameters"]["subject"] == parts["pet_ring"]["parameters"]["subject"] == subject
    for name in ("camera", "pet_ring"):
        assert all("_mcu." in signal for pin, signal in parts[name]["inputs"].items() if pin.startswith("said_")), name      # the log hears it from controllers only
    assert parts["pet_ring"]["parameters"]["place_ct"] == parts["pet_ring"]["parameters"]["level"]                              # the study compares with the CT's own log
    assert [parts["pet_ring"]["parameters"][f"off_{a}"] for a in "xyz"] == list(OFF_PET) and [parts["camera"]["parameters"][f"off_{a}"] for a in "xyz"] == list(OFF_SPECT)
    nodes = raw["metadata"]["gui"]["nodes"]
    assert not bodymodel.check(next(node for node in nodes if node["part"] == "scene_model")["settings"]["model"])
    assert all(channel in raw["signals"] for node in nodes for channel in node["channels"].values())
    bound = {b["signal"] for i in raw["instances"].values() for b in i["options"].get("inline_bindings", ())}
    assert bound <= set(raw["signals"])
    assert len([1 for i in raw["instances"].values() if i["options"]["backend"] == "renode"]) == 7


def test_the_patients_project_holds_a_good_alignment():
    know = _raw("patient")["signals"]
    for plane, off in (("pet", OFF_PET), ("spect", OFF_SPECT)):
        assert [know[f"set.{plane}_align_{a}"]["initial"] for a in "xyz"] == pytest.approx(off, abs=0.3)
    assert know["set.aligned"]["initial"] == 3


def test_the_other_controllers_are_those_of_the_other_examples():
    for source, board in (("ct-scan", "scan"), ("ct-scan", "generator"), ("patient-table", "table"), ("patient-table", "safety"), ("spect-scanner", "gantry"), ("pet-scan", "pet")):
        for file in (PROJECT / f"firmware/{board}-l476").glob("*.[ch]"):
            assert file.read_bytes() == (PROJECT.parent / source / f"firmware/{board}-l476" / file.name).read_bytes(), file
    for source, plane in (("ct-scan", "ct"), ("pet-scan", "pet")):
        for file in (PROJECT / "fpga" / plane).rglob("*.*"):
            assert file.read_bytes() == (PROJECT.parent / source / "fpga" / file.relative_to(PROJECT / "fpga" / plane)).read_bytes(), file


def test_the_chips_have_the_logic_of_the_bench(tmp_path):
    """The .elf files are not older than their sources: built again, they are the same code."""
    if not shutil.which("arm-none-eabi-gcc"):
        pytest.skip("needs arm-none-eabi-gcc")
    shutil.copytree(PROJECT / "firmware", tmp_path / "firmware", ignore=shutil.ignore_patterns("build", "*.elf"))
    subprocess.run(["sh", tmp_path / "firmware/build.sh"], check=True, capture_output=True)

    def code(elf):
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", elf, tmp_path / "code.bin"], check=True)
        return (tmp_path / "code.bin").read_bytes()
    for name in ("machine", "scan", "generator", "table", "safety", "gantry", "pet"):
        assert code(PROJECT / f"firmware/{name}-l476.elf") == code(tmp_path / f"firmware/{name}-l476.elf"), name


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode")
def test_seven_emulated_chips_align_all_three_scanners(tmp_path, monkeypatch):
    """About ten minutes, and 5 GB: one table takes the capsules, on a tabletop that 135 kg bend, through all three; the images give back how the planes are mounted."""
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    monkeypatch.setenv("EMBEDDYN_SCANS_DIR", str(tmp_path / "scans"))
    raw = _raw("alignment")
    raw["signals"]["panel.load"]["initial"] = LOAD
    text = json.dumps(raw)
    for home in ("renode", "firmware", "parts"):
        text = text.replace(f'"{home}/', f'"{PROJECT}/{home}/')
    (tmp_path / "align.yaml").write_text(yaml.safe_dump(json.loads(text.replace('"hdl": "fpga/', f'"hdl": "{PROJECT}/fpga/'))), encoding="utf-8")
    project = MechatronicProject.load(tmp_path / "align.yaml")
    run, order, row = CoSimulationOrchestrator(project, build_adapters(project)).iterate(), [], {}
    for row in run:
        state = bench.STATES[int(row["machine_mcu.state"])]
        if not order or state != order[-1]:
            order.append(state)
        if state == "fault" or state == "idle" and len(order) > 2:
            break
    run.close()
    assert order == ["idle", "CT", "heads out", "PET", "table on its way", "heads in", "SPECT", "heads back", "images", "idle"], (order, row["machine_mcu.fault"])
    assert row["machine_mcu.aligned"] == 3
    for plane, true in (("pet", bench.OFF[0]), ("spect", bench.OFF[1])):
        assert [row[f"machine_mcu.{plane}_align_{axis}"] for axis in "xyz"] == pytest.approx(true, abs=0.6), plane
