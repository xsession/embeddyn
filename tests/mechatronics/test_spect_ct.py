"""SPECT and CT together: one body for both, absorption from the CT, the alignment table, the coordinator with and without each guard, the whole project."""
import importlib.util
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import yaml

from embeddyn.mechatronics.imaging import ctfile, fusion, hybrid, phantoms, scanfile
from embeddyn.mechatronics.imaging.blocks import BlockWriter
from embeddyn.mechatronics.imaging.ctdetector import Ct, Detector, Pose, pack
from embeddyn.mechatronics.imaging.ctimage import service
from embeddyn.mechatronics.imaging.ctscanner import CtGantry
from embeddyn.mechatronics.imaging.projector import Camera, expected, measure
from embeddyn.mechatronics.imaging.projector import Pose as Head

PROJECT = Path(__file__).parents[2] / "examples/mechatronics/projects/spect-ct"
spec = importlib.util.spec_from_file_location("spect_ct_bench", PROJECT / "bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
compiler = pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
OFF = (1.8, -1.2, 0.9)                                            # mm: how the SPECT gantry is mounted off the CT's axis
FALLS = 1.0                                                       # mm that the tabletop hangs lower at the SPECT, known to the controllers


# -- both scans without controllers, in the files that the project writes ------------------------------------------------------------------
def _ct(folder, name, length, ct, kv=120.0, true_kv=None):
    body, detector, rng = hybrid.make(name).body, Detector(ct, 1), np.random.default_rng(1)
    feed = 1.375 * ct.rows * ct.row
    count = int((length + 12) / feed * ct.views) + ct.views // 2 + ct.views // 5
    ctfile.save_table(folder, service(ct, detector, kv, 1))
    detector.glowing = None
    raw, log, step = BlockWriter(folder, "raw"), ctfile.ViewLog(), 0.5 / ct.views
    for k in range(count):
        pose = Pose((k + 0.5) * 360 / ct.views % 360, (k - (count - 1) / 2) * feed / ct.views, true_kv or kv, 100 * step, step, 360 / ct.views)
        raw.append(pack(detector.count(*detector.signal(body, pose, (1, 1, 1)), step, rng))[None])
        log.add(scan=1, number=k + 1, view=k % ct.views, time=k * step, marks=1, reference=detector.reference(pose, rng), true_angle=pose.angle, said_angle=pose.angle, true_travel=pose.travel, said_travel=pose.travel,
                true_kv=true_kv or kv, said_kv=kv, true_mas=pose.mas, said_mas=pose.mas, true_side=0, said_side=0, true_lift=0, said_lift=0)
    raw.close()
    log.save(folder)
    ctfile.write_json(folder / "scan.json", ctfile.scan_json(ct, name=name, kv=kv, complete=True))
    return folder


def _spect(folder, name, views=30, seconds=25.0, radius=200.0, hangs=0.0, moved=0.0, slip=0.0, said_travel=0.0):
    """The SPECT gantry is off by OFF, the tabletop is FALLS lower, and the controllers know the second."""
    body, camera = hybrid.make(name).phantom, Camera()
    if slip:
        (at, activity), *others = body.points
        body = replace(body, points=(((at[0] + slip, *at[1:]), activity), *others))
    place = OFF[0], OFF[1] + moved, OFF[2] - FALLS - hangs
    body = hybrid.moved(body, *place)
    jobs = [(view, head, (view + 0.5) * 180 / views) for view in range(views) for head in (0, 1)]
    even = np.ones((camera.along, camera.across))
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda j: measure(*expected(body, camera, Head(j[1], j[2], radius)), camera, even, seconds, np.random.default_rng(j[:2])), jobs))
    raw, log, flood = BlockWriter(folder, "raw"), hybrid.TableLog(), BlockWriter(folder, "uniformity")
    flood.append(np.stack([even, even]).astype("<f4"))
    flood.close()
    for (view, head, angle), (counts, live) in zip(jobs, got):
        raw.append(counts)
        log.add(scan=1, view=view, head=head, start=view * seconds, end=(view + 1) * seconds, exposure=seconds, live=live, counts=float(counts[0].sum()), status=0, true_angle=angle, said_angle=angle, true_sweep=0, said_sweep=0,
                true_radius=radius, said_radius=radius, true_centre=0, said_centre=0, true_travel=place[0], said_travel=said_travel, true_side=place[1], said_side=0, true_lift=place[2], said_lift=-FALLS)
    raw.close()
    log.save(folder)
    scanfile.write_json(folder / "scan.json", scanfile.scan_json(camera, name=name, phantom={"name": name, "settings": {}, "mounted_off_mm": OFF}, complete=True))
    return folder


@pytest.fixture(scope="module")
def capsules(tmp_path_factory):
    folder = _ct(tmp_path_factory.mktemp("ct"), "capsules", 60, Ct(channels=448, field=250.0, views=492))
    ctfile.make_image(folder, size=160.0, pixels=128, thick=2.0)                                      # the fusion takes the image that is there
    return folder


@pytest.fixture(scope="module")
def barrel(tmp_path_factory):
    folder = tmp_path_factory.mktemp("barrel")
    ct = _ct(folder / "ct", "barrel", 30, Ct(views=492))
    ctfile.make_image(ct, size=460.0, pixels=128, thick=2.0)
    return ct, _spect(folder / "spect", "barrel", views=24, radius=235.0)


def _shift(facts):
    return np.array(facts["spect_points_mm"]) - np.array(facts["ct_points_mm"]) - np.array(facts["shift_mm"])


# -- alignment ---------------------------------------------------------------------------------------------------------------------------------
def test_three_capsules_give_the_alignment_within_a_millimetre(capsules, tmp_path):
    away = _shift(fusion.make(capsules, _spect(tmp_path / "s", "capsules", views=20), points=True, iterations=4))
    found = away.mean(0)
    assert np.abs(found - OFF).max() < 0.3 and np.abs(away - found).max() < 0.5          # allowed: 1 mm
    assert max(map(abs, fusion.truth(capsules, tmp_path / "s", found)["off"])) < 0.3


@pytest.mark.parametrize("fault, moves", [({"hangs": 5.0}, (0, 0, -5)), ({"moved": 8.0}, (0, 8, 0))])
def test_a_fault_moves_the_points_by_what_was_put_in(capsules, tmp_path, fault, moves):
    away = _shift(fusion.make(capsules, _spect(tmp_path / "s", "capsules", views=20, **fault), points=True, iterations=4)).mean(0) - OFF
    assert np.abs(away - moves).max() < 0.4


def test_a_capsule_that_slid_does_not_agree_with_the_others(capsules, tmp_path):
    away = _shift(fusion.make(capsules, _spect(tmp_path / "s", "capsules", views=20, slip=6.0), points=True, iterations=4))
    assert np.abs(away - away.mean(0)).max() > 3


def test_two_errors_that_cancel_look_right_and_are_still_found(capsules, tmp_path):
    """The table says 4 mm too little, and an alignment made with that table hides it."""
    folder = _spect(tmp_path / "s", "capsules", views=4, said_travel=-4.0)
    seen = fusion.truth(capsules, folder, (OFF[0] + 4, *OFF[1:]))
    assert seen["off"] == pytest.approx([0, 0, 0], abs=0.01)
    assert seen["table"] == pytest.approx([-4, 0, 0], abs=0.01) and seen["align"] == pytest.approx([4, 0, 0], abs=0.01)


# -- absorption ----------------------------------------------------------------------------------------------------------------------------------
def test_the_table_of_attenuation_is_what_a_service_scan_gives():
    assert fusion.measure_curve(120) == pytest.approx(fusion.CURVES[120], abs=3)
    known = fusion.to_attenuation(np.array([-1000.0, *fusion.CURVES[120]]), 120)
    assert known == pytest.approx([0.0, *(float(fusion.attenuation(m, fusion.KEV)) for m in fusion.MATERIALS)], abs=1e-6)
    with pytest.raises(ValueError, match="70 kV"):
        fusion.to_attenuation(np.zeros(1), 70)


@pytest.mark.parametrize("name", ["barrel", "chest"])
def test_both_scanners_see_the_same_body(name):
    subject, rng = hybrid.make(name), np.random.default_rng(2)
    x, y, z = (rng.uniform(-half, half, 4000) for half in (90, 180, 120))
    weakens = subject.phantom.maps(x, y, z, 0.01)[1]
    numbers = subject.body.hounsfield(x, y, z)
    assert ((weakens > 0.002) == (numbers > -900)).mean() > 0.995


def test_an_even_barrel_comes_out_even_and_with_its_activity(barrel):
    ct, spect = barrel
    facts = fusion.make(ct, spect, OFF, iterations=4)
    image, weakens = scanfile.load_image(spect), fusion.load(spect, "attenuation")
    x, y, z = np.meshgrid(*image.places, indexing="ij")
    far, seen = np.hypot(y - facts["shift_mm"][1], z - facts["shift_mm"][2]), (x > facts["covered_mm"][0] + 4) & (x < facts["covered_mm"][1] - 4)
    rings = [float(image.values[seen & (far >= r) & (far < r + 15)].mean()) / hybrid.BARREL for r in range(0, 90, 15)]
    assert min(rings) > 0.9 and max(rings) < 1.1                                                      # the published limit
    assert float(weakens[seen & (far < 80)].mean()) == pytest.approx(phantoms.ATTENUATION["water"], rel=0.02)


def test_without_the_ct_the_middle_of_the_barrel_is_far_too_dark(barrel, tmp_path):
    ct, spect = barrel
    shutil.copytree(spect, tmp_path / "s")
    fusion.make(ct, tmp_path / "s", OFF, corrected=False, iterations=4)
    image = scanfile.load_image(tmp_path / "s")
    x, y, z = np.meshgrid(*image.places, indexing="ij")
    assert float(image.values[(np.abs(x) < 10) & (np.hypot(y, z) < 15)].mean()) < 0.4 * hybrid.BARREL


# -- the coordinator -----------------------------------------------------------------------------------------------------------------------------
@compiler
def test_a_scan_without_a_fault_goes_through_and_knows_the_sag():
    b = bench.Bench(align=None, load=0.0)
    b.scan(capsules=True)
    assert b.state == "idle" and b.wrong() < 0.1
    b.i.load = 120.0
    b.scan()
    assert b.state == "idle" and not b.faults() and b.fused_wrong() < 0.1
    assert b.o.lift == pytest.approx(bench.sag(120, 1300) - bench.sag(120, 2560), abs=0.1) and b.o.lift < -4


@compiler
def test_the_heads_keep_their_gap_all_the_way():
    rows = [r for r in bench.Bench().scan().rows if r[8]]
    assert min(min(r[4] - r[5], r[6] - r[7]) for r in rows) > 10


@compiler
def test_a_second_order_is_refused_and_a_reset_is_needed_after_a_stop():
    b = bench.Bench()
    b.go()
    b.run(1.0)
    b.go()
    b.run(0.01)
    assert b.faults() == {"busy"} and b.state == "CT"
    b.i.chain = 0
    b.run(0.1)
    assert b.state == "fault" and b.o.ct_order == 1 and not b.o.spect_go
    b.i.chain, b.i.ct_state, b.ct_time = 1, 0, -1.0
    b.run(0.1)
    assert b.state == "fault"
    b.i.reset = 1
    b.run(0.1)
    assert b.state == "idle" and not b.faults() - {"busy"}


@compiler
@pytest.mark.parametrize("key", bench.GUARDS)
def test_a_guard_catches_its_fault_and_nothing_else_would(key):
    *_, harmless, harm, _ = bench.GUARDS[key]
    (seen, alone), (_, none), (_, together) = (bench.try_guard(key, how) for how in ("alone", "none", "all"))
    assert bench.WORDS.get(key, key) in seen
    assert alone <= harmless and together <= harmless and none >= harm
    assert {name.split(",")[0] for name in bench.GUARDS} == set(bench.GUARD)


# -- the project ------------------------------------------------------------------------------------------------------------------------------------
def _raw(kind):
    return yaml.safe_load((PROJECT / f"spect-ct-{kind}.yaml").read_text(encoding="utf-8"))


def test_the_patients_project_holds_a_good_alignment():
    know = _raw("patient")["signals"]
    assert [know[f"set.align_{a}"]["initial"] for a in "xyz"] == pytest.approx(OFF, abs=0.2) and know["set.aligned"]["initial"] == 1


def test_workers_need_free_memory(monkeypatch):
    import io
    from embeddyn.mechatronics.imaging import workers
    monkeypatch.setattr(workers.os, "cpu_count", lambda: 12)
    for free, count in ((20e6, 6), (3e6, 3), (0.2e6, 1)):
        monkeypatch.setattr(workers, "open", lambda *_, free=free, **__: io.StringIO(f"MemTotal: 1 kB\nMemAvailable: {free:.0f} kB\n"), raising=False)
        assert workers.spare() == count


@pytest.mark.parametrize("kind, subject", [("alignment", "capsules"), ("patient", "chest")])
def test_the_project_joins_every_pin_and_scans_one_body(kind, subject):
    from embeddyn.mechatronics.gui import bodymodel
    raw = _raw(kind)
    parts = {name: raw["instances"][name]["options"] for name in ("gantry", "camera", "images")}
    for name, cls in (("gantry", CtGantry), ("camera", hybrid.TableCamera), ("images", fusion.ImageComputer)):
        assert set(parts[name]["inputs"]) == set(cls.inputs) and set(parts[name]["outputs"]) == set(cls.outputs), name
    assert parts["gantry"]["parameters"]["body"] == parts["camera"]["parameters"]["subject"] == subject
    said = {signal for pin, signal in parts["camera"]["inputs"].items() if pin.startswith("said_")}
    assert all("_mcu." in signal for signal in said)                                                    # the log hears it from controllers only
    shift, know = raw["instances"]["ring"]["options"]["parameters"], raw["signals"]                     # a head that sits 5 mm off draws the axis at -5
    assert [know[f"spect_set.centre_{h}"]["initial"] for h in "ab"] == [-shift[f"shift_{h}"] for h in "ab"]
    nodes = raw["metadata"]["gui"]["nodes"]
    assert not bodymodel.check(next(node for node in nodes if node["part"] == "scene_model")["settings"]["model"])
    assert all(channel in raw["signals"] for node in nodes for channel in node["channels"].values())


def test_the_other_controllers_are_those_of_the_other_examples():
    for source, board in (("ct-scan", "scan"), ("ct-scan", "generator"), ("patient-table", "table"), ("patient-table", "safety"), ("spect-scanner", "gantry")):
        for file in (PROJECT / f"firmware/{board}-l476").glob("*.[ch]"):
            assert file.read_bytes() == (PROJECT.parent / source / f"firmware/{board}-l476" / file.name).read_bytes(), file
    for file in ("ct_core.v", "view_trigger.v"):
        assert (PROJECT / "fpga" / file).read_bytes() == (PROJECT.parent / "ct-scan/fpga" / file).read_bytes()


def test_the_chips_have_the_logic_of_the_bench(tmp_path):
    """The .elf files are not older than their sources: built again, they are the same code."""
    if not shutil.which("arm-none-eabi-gcc"):
        pytest.skip("needs arm-none-eabi-gcc")
    shutil.copytree(PROJECT / "firmware", tmp_path / "firmware", ignore=shutil.ignore_patterns("build", "*.elf"))
    subprocess.run(["sh", tmp_path / "firmware/build.sh"], check=True, capture_output=True)

    def code(elf):
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", elf, tmp_path / "code.bin"], check=True)
        return (tmp_path / "code.bin").read_bytes()
    for name in ("hybrid", "scan", "generator", "table", "safety", "gantry"):
        assert code(PROJECT / f"firmware/{name}-l476.elf") == code(tmp_path / f"firmware/{name}-l476.elf"), name
    assert code(PROJECT / "firmware/gantry-l476.elf") == code(PROJECT.parent / "spect-scanner/firmware/gantry-l476.elf")


@pytest.mark.parametrize("speed, ends", [(0.4, "idle"), (0.7, "idle"), (1.0, "fault")])
def test_the_heads_keep_up_with_the_gantry_or_the_scan_stops(speed, ends):
    """The radius of the body changes faster when the gantry turns faster; the drives of the heads have one top speed."""
    b = bench.Bench()
    b.turning = speed
    assert b.scan().state == ends and b.faults() == ({"heads"} if ends == "fault" else set())


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode")
def test_six_emulated_chips_take_one_body_through_both_scanners(tmp_path, monkeypatch):
    """About five minutes. The SPECT is only 340 mm behind the CT, both scans are short, and there are no images."""
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    monkeypatch.setenv("EMBEDDYN_SCANS_DIR", str(tmp_path / "scans"))
    raw = _raw("patient")
    raw["duration_seconds"] = 23.0
    for signal, value in {"protocol.pitch": 0.0, "protocol.from": 1260.0, "protocol.spect_travel": 1600.0, "set.zero": 1600.0, "spect_set.views": 8, "table.travel": 1250.0, "table.top": 1250.0,
                          "table.travel_sensor": 1250.0, "table.out": 1.25}.items():
        raw["signals"][signal]["initial"] = value
    raw["instances"]["table"]["options"]["parameters"]["travel"] = 1250.0
    raw["instances"]["gantry"]["options"]["parameters"].update(record=0)
    raw["instances"]["camera"]["options"]["parameters"].update(zero=1600.0)
    raw = json.loads(json.dumps(raw).replace('"renode/', f'"{PROJECT}/renode/').replace('"firmware/', f'"{PROJECT}/firmware/').replace('"parts/', f'"{PROJECT}/parts/').replace('"hdl": "fpga"', f'"hdl": "{PROJECT}/fpga"'))
    (tmp_path / "short.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    project = MechatronicProject.load(tmp_path / "short.yaml")
    rows = CoSimulationOrchestrator(project, build_adapters(project)).run()
    states = [bench.STATES[int(row["hybrid_mcu.state"])] for row in rows]
    order = [s for n, s in enumerate(states) if n == 0 or s != states[n - 1]]
    assert [s for s in order if s != "idle"][:7] == ["CT", "heads out", "table on its way", "heads in", "SPECT", "heads back", "images"], (order, rows[-1]["hybrid_mcu.fault"])
    counted = [row for row in rows if row["spect_mcu.gate"]]
    assert rows[-1]["camera.views"] == 8 and max(abs(row["table.travel"] - 1600) for row in counted) < 0.25
    assert min(row["ring.radius_a"] for row in counted) < 0.2 and not any(row["ring.clear"] for row in counted)
    assert counted[-1]["hybrid_mcu.lift"] == pytest.approx(bench.sag(75, 1260) - bench.sag(75, 1600), abs=0.1)
