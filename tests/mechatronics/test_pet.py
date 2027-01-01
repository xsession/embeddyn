"""PET: the coincidence logic, the ring, the image, the scan controller's guards, and three emulated chips."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import yaml

from embeddyn.mechatronics.imaging import petbody, petfile, petquality
from embeddyn.mechatronics.imaging.ctcore import missing
from embeddyn.mechatronics.imaging.petcore import PHOTON, HdlCore, PythonCore, Settings, photons
from embeddyn.mechatronics.imaging.petring import PAIR, Counter, Detector, Ring, Volume

PROJECT = Path(__file__).resolve().parents[2] / "examples/mechatronics/projects/pet-scan"
_spec = importlib.util.spec_from_file_location("pet_bench", PROJECT / "bench.py")
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)
RING = Ring()
needs_verilator = pytest.mark.skipif(bool(missing()), reason="needs Verilator and a C++ compiler")


# -- the coincidence logic ---------------------------------------------------------------------------------------------------------------------
def _crowd(count, rate, seed, start=0):
    """Photons that have nothing to do with each other."""
    rng = np.random.default_rng(seed)
    out = np.zeros(count, PHOTON)
    out["time"] = (np.cumsum(rng.exponential(1e11 / rate, count)).astype(np.int64) + rng.integers(-60, 60, count) + start) % 2 ** 32
    out["module"], out["crystal"], out["energy"] = rng.integers(0, 24, count), rng.integers(0, 1026, count), rng.integers(300, 700, count)
    return out


@needs_verilator
@pytest.mark.parametrize("settings", [{}, {"use_module": 0xFFFF0F}, {"clocks": tuple(range(-120, 120, 10))}, {"low": 400, "high": 700, "window": 600, "apart": 3}, {"table_ok": 0}, {"arm": 0}, {"chain": 0}])
def test_the_verilog_and_the_python_rules_find_the_same_pairs(settings):
    crowd = _crowd(12000, 4e7, 1, 2 ** 32 - 2 ** 24)                                                      # crowded, and the clock runs over
    hdl, python = HdlCore(PROJECT / "fpga"), PythonCore()
    try:
        for part in (crowd[:5000], crowd[5000:]):
            (a, told_a), (b, told_b) = (core.run(part, Settings(**settings)) for core in (hdl, python))
            assert np.array_equal(a, b)
            for name in ("gate", "prompts", "delayeds", "misses"):
                assert getattr(told_a, name) == getattr(told_b, name), name
            for name in ("singles", "lead", "led"):
                assert np.array_equal(getattr(told_a, name), getattr(told_b, name)), name
        closed = {"table_ok", "arm", "chain"} & set(settings)
        assert (told_a.prompts == 0) == bool(closed)
    finally:
        hdl.close()


@pytest.mark.parametrize("model", ["python", pytest.param("hdl", marks=needs_verilator)])
def test_the_logic_finds_the_pairs_of_the_fast_model_again(model):
    """The pairs of the image are drawn without the logic. Given to it photon by photon, with the modules' clocks wrong and its table right, it finds the same ones."""
    detector = Detector.make(RING)
    volume = Volume.of(petbody.make("point").phantom)
    drawn = Counter(Detector(RING, detector.gain, np.zeros(24, np.float32)), volume).straight(np.random.default_rng(5), volume.near(-10, 10), 0.03, np.ones(24), np.zeros(24, np.float32), detector.gain)
    assert len(drawn) > 1500
    stream = photons(drawn, np.zeros(RING.count), 0.03, detector.offset, np.random.default_rng(6))
    core = HdlCore(PROJECT / "fpga") if model == "hdl" else PythonCore()
    found, told = core.run(stream, Settings(clocks=tuple(int(v) for v in np.rint(detector.offset * 100)), window=260))
    core.close()

    def lines(module_a, crystal_a, module_b, crystal_b):
        one, two = module_a.astype(int) * 1026 + crystal_a, module_b.astype(int) * 1026 + crystal_b
        return sorted(zip(np.minimum(one, two).tolist(), np.maximum(one, two).tolist()))
    inside = lambda c: c.astype(int) // RING.around * RING.wide + c.astype(int) % RING.wide      # noqa: E731
    prompt = found[found["delayed"] == 0]
    got = lines(prompt["first_module"], prompt["first"], prompt["second_module"], prompt["second"])
    wanted = lines(RING.module(drawn["a"]), inside(drawn["a"]), RING.module(drawn["b"]), inside(drawn["b"]))
    extra = len(set(got) - set(wanted))
    assert not set(wanted) - set(got) and extra <= 5             # a few of these photons meet by chance
    assert told.misses == 0


def test_delayed_pairs_are_as_many_as_those_by_chance():
    rate, count = 1.2e7, 60_000
    stream = _crowd(count, rate, 3)
    stream["energy"] = 511
    found, told = PythonCore().run(stream, Settings())
    seconds = count / rate
    expected = rate ** 2 * RING.window * 1e-9 / 2 * RING.partners / 24 * seconds
    assert told.prompts == pytest.approx(expected, abs=4 * expected ** 0.5) and told.delayeds == pytest.approx(expected, abs=4 * expected ** 0.5)


# -- the ring, close to NEMA NU 2 ----------------------------------------------------------------------------------------------------------------
def test_sensitivity_and_scatter_are_those_of_a_scanner_of_this_kind():
    assert petquality.sensitivity(RING, 3.0) == pytest.approx(5.0, abs=0.15)                               # cps/kBq, as in the 510(k)
    got = petquality.scatter_fraction(RING, 0.7)
    assert 0.25 < got["scatter_fraction"] <= 0.44
    assert got["delayed"] == pytest.approx(got["randoms"], rel=0.06)


@pytest.mark.parametrize("y, limit", [(10.0, 5.2), (100.0, 5.5)])
def test_a_small_source_is_sharp_enough(y, limit):
    volume = Volume.of(petbody.make("point", y=y).phantom)
    detector = Detector.make(RING)
    events, _ = Counter(detector, volume).count(np.random.default_rng(2), volume.near(-10, 10), 4.0, detector.offset)
    got = petquality.resolution(RING, events, y, 0.0)
    assert all(2.0 < v < limit for v in got.values()), got


def test_a_wrong_clock_loses_pairs_and_shows_in_the_counters():
    volume = Volume.of(petbody.make("point").phantom)
    detector = Detector.make(RING)
    counts = []
    for late in (0.0, 2.5):
        clock = detector.offset.copy()
        clock[4] += late
        events, facts = Counter(detector, volume).count(np.random.default_rng(2), volume.near(-10, 10), 0.5, clock)
        real = events[events["kind"] == 0]
        counts.append(int(((RING.module(real["a"]) == 4) | (RING.module(real["b"]) == 4)).sum()))
    assert counts[1] < 0.7 * counts[0]


# -- the scan controller ----------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", bench.TRIALS)
def test_each_guard_is_needed_and_enough(name):
    _, guard, _, _, ends = bench.TRIALS[name]
    assert bench.trial(name, 0)[2], "without any guard there must be harm"
    assert not bench.trial(name, bench.GUARD[guard])[2]
    b, _, harm = bench.trial(name, bench.ALL)
    assert not harm and b.faults() == ends


def test_three_beds_without_a_fault():
    b = bench.Bench().scan()
    assert b.state == "idle" and not b.faults() and not b.missing() and b.i.ready == 1
    for bed, travel in ((1, 1810.0), (2, 1910.0), (3, 2010.0)):
        counted = [r for r in b.rows if r[4] and r[2] == bed]
        assert len(counted) == pytest.approx(2000, abs=3) and all(abs(r[3] - travel) < 0.1 for r in counted)
    assert b.o.lift == pytest.approx(bench.sag(75, 1260) - bench.sag(75, 2010), abs=0.01)


def test_a_body_beside_the_middle_is_not_taken_for_a_wrong_clock():
    b = bench.Bench()
    b.late = [1.0 * np.cos(2 * np.pi * n / 24) for n in range(24)]                                         # 150 mm off the axis
    assert b.scan().state == "idle" and b.o.worst < 0.2


@pytest.mark.skipif(not shutil.which("arm-none-eabi-gcc"), reason="needs arm-none-eabi-gcc")
def test_the_firmware_files_are_built_from_these_sources(tmp_path):
    shutil.copytree(PROJECT / "firmware", tmp_path / "firmware", ignore=shutil.ignore_patterns("build", "*.elf"))
    subprocess.run(["sh", tmp_path / "firmware/build.sh"], check=True, capture_output=True)

    def code(elf):
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", elf, tmp_path / "code.bin"], check=True)
        return (tmp_path / "code.bin").read_bytes()
    for name in ("pet", "table", "safety"):
        assert code(PROJECT / f"firmware/{name}-l476.elf") == code(tmp_path / f"firmware/{name}-l476.elf"), name
    for name in ("table", "safety"):
        assert code(PROJECT / f"firmware/{name}-l476.elf") == code(PROJECT.parent / f"patient-table/firmware/{name}-l476.elf"), name


@pytest.mark.parametrize("kind", ["chest", "quality"])
def test_the_projects_are_sound(kind):
    from embeddyn.mechatronics.gui.bodymodel import check
    from embeddyn.mechatronics.model import MechatronicProject
    project = MechatronicProject.load(PROJECT / f"pet-{kind}.yaml")
    model = next(n for n in yaml.safe_load((PROJECT / f"pet-{kind}.yaml").read_text())["metadata"]["gui"]["nodes"] if n["part"] == "scene_model")["settings"]["model"]
    assert set(project.instances) == {"panel", "pet_mcu", "table_mcu", "safety_mcu", "table", "ring", "images"} and check(model) == []
    assert (PROJECT / f"ct/{kind}.npz").is_file()


# -- from the controller's orders to the image -----------------------------------------------------------------------------------------------------------
ALIGN = (-1.4, 0.8, 1.1)


def _even(image, activity=5e3):
    """Mean of the barrel in rings about its axis, as a part of what is in it."""
    x, y, z = np.meshgrid(*image.places, indexing="ij")
    far = np.hypot(y, z)
    return np.array([image.values[(abs(x) < 44) & (far >= a) & (far < a + 15)].mean() / activity for a in range(0, 90, 15)])


def _sectors(image):
    """The same in twelve pieces round the axis."""
    x, y, z = np.meshgrid(*image.places, indexing="ij")
    far, turn = np.hypot(y, z), np.degrees(np.arctan2(z, y))
    here = (abs(x) < 44) & (far > 40) & (far < 85)
    return np.array([image.values[here & (abs((turn - a + 180) % 360 - 180) < 15)].mean() for a in range(0, 360, 30)])


def _barrel(tmp_path, monkeypatch, **more):
    monkeypatch.setenv("EMBEDDYN_SCANS_DIR", str(tmp_path / "scans"))
    b = bench.ring_scan("barrel", 1, 1910.0, 80.0, 0.8, model="auto", workers=3, name="barrel", **more)
    return b, Path(b.scan_event["folder"]) if b.scan_event else None


def test_an_even_barrel_gives_an_even_image(tmp_path, monkeypatch):
    """About a minute: the controller, the ring with its logic, the files, the CT map, the image."""
    b, folder = _barrel(tmp_path, monkeypatch)
    assert b.state == "idle" and b.scan_event["complete"]
    off = petfile.truth(folder, ALIGN)["off"]
    assert len(off) == 1 and max(map(abs, off[0])) < 0.1
    (folder / "truth.json").unlink()                                                                      # the image is made without it
    image = petfile.make_image(folder, petbody.CtMap.load(PROJECT / "ct/barrel.npz"), ALIGN, iterations=2, workers=3)
    assert np.all(np.abs(_even(image) - 1) < 0.1), _even(image)
    assert (folder / "image.png").stat().st_size > 5000 and petfile.load_image(folder).values.shape == image.values.shape
    with pytest.raises(AttributeError):
        petfile.PetLog.load(folder).reported().true_travel      # noqa: B018
    bare = petfile.make_image(folder, None, ALIGN, iterations=2, workers=3)
    assert _even(bare)[0] < 0.4


def test_a_dead_module_is_left_out_and_the_image_stays_even(tmp_path, monkeypatch):
    b, folder = _barrel(tmp_path, monkeypatch, broken={"silent": 5.0}, after=(1, 0.05))
    assert b.state == "idle" and b.missing() == [5]
    image = petfile.make_image(folder, petbody.CtMap.load(PROJECT / "ct/barrel.npz"), ALIGN, iterations=2, workers=3)
    assert image.about["beds"][0]["without_modules"] == [5]
    round_ = _sectors(image)
    assert round_.max() / round_.min() < 1.2


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode")
def test_three_emulated_chips_take_the_chest_through_the_ring(tmp_path, monkeypatch):
    """Some minutes. No pairs for an image are drawn; the coincidence logic runs."""
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    monkeypatch.setenv("EMBEDDYN_SCANS_DIR", str(tmp_path / "scans"))
    raw = yaml.safe_load((PROJECT / "pet-chest.yaml").read_text())
    raw.pop("metadata")
    raw["duration_seconds"] = 10.4
    raw["instances"]["ring"]["options"]["parameters"]["record"] = 0
    raw = json.loads(json.dumps(raw).replace('"renode/', f'"{PROJECT}/renode/').replace('"firmware/', f'"{PROJECT}/firmware/').replace('"parts/', f'"{PROJECT}/parts/').replace('"hdl": "fpga"', f'"hdl": "{PROJECT}/fpga"'))
    (tmp_path / "short.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    project = MechatronicProject.load(tmp_path / "short.yaml")
    rows = CoSimulationOrchestrator(project, build_adapters(project)).run()
    states = [bench.STATES[int(row["pet_mcu.state"])] for row in rows]
    order = [s for n, s in enumerate(states) if n == 0 or s != states[n - 1]]
    assert order == ["idle", "table moves", "counts", "table moves", "counts", "image"], (order, rows[-1]["pet_mcu.fault"])
    for bed, travel in ((1, 1870.0), (2, 1950.0)):
        counted = [row for row in rows if row["ring.gate"] and row["pet_mcu.bed"] == bed and row["pet_mcu.state"] == 2]
        assert len(counted) == pytest.approx(2500, abs=5) and max(abs(row["table.travel"] - travel) for row in counted) < 0.25
        assert counted[-1]["pet_mcu.lift"] == pytest.approx(bench.sag(75, 1260) - bench.sag(75, travel), abs=0.1)
        assert 0 < counted[-1]["pet_mcu.worst"] < 0.35
    assert rows[-1]["pet_mcu.use"] == 2 ** 24 - 1
