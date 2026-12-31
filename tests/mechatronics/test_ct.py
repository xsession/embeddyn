"""The CT scanner: X-rays through known bodies, the image, the FPGA's logic, both controllers with and without each guard, and the whole project."""
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import yaml

from embeddyn.mechatronics.imaging import ctbody, ctcore, ctfile, ctquality, xray
from embeddyn.mechatronics.imaging.ctcore import CLOCK, TRIPS, HdlCore, Settings
from embeddyn.mechatronics.imaging.ctdetector import Ct, Detector, Pose, pack, unpack
from embeddyn.mechatronics.imaging.ctimage import lengths, reconstruct, service
from embeddyn.mechatronics.imaging.ctrules import PythonCore
from embeddyn.mechatronics.imaging.ctscanner import CtGantry
from embeddyn.mechatronics.imaging.cttube import current_of

PROJECT = Path(__file__).parents[2] / "examples/mechatronics/projects/ct-scan"
TABLE = PROJECT.parent / "patient-table"
spec = importlib.util.spec_from_file_location("ct_bench", PROJECT / "bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
compiler = pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
CT = Ct(rows=1, channels=448, field=250.0)                                          # half as wide: enough for 125 mm around the middle
HALF = Ct(rows=1, channels=448, field=250.0, views=492)                             # enough for even bodies
ROWS = Ct(rows=4, channels=448, field=250.0, views=492)


# -- X-rays through bodies ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("material, value", [("water", 0.2059), ("bone", 0.3148 * 1.92), ("tissue", 0.2048 * 1.06)])
def test_the_attenuation_is_that_of_the_tables(material, value):
    """NIST: mass attenuation at 60 keV times the density, 1/cm; the module has 1/mm."""
    assert 10 * float(xray.attenuation(material, 60.0)) == pytest.approx(value, rel=0.02)


@pytest.mark.parametrize("name", ctbody.KINDS)
def test_paths_agree_with_small_steps(name):
    body, rng = ctbody.make(name), np.random.default_rng(3)
    along = np.linspace(0, 1140, 57001)
    for _ in range(4):
        angle, fan = rng.uniform(0, 2 * np.pi), rng.uniform(-0.12, 0.12)
        source = np.array([rng.uniform(-60, 60), -570 * np.sin(angle), 570 * np.cos(angle)])
        ray = np.array([0.0, np.sin(angle + fan), -np.cos(angle + fan)])
        paths = np.ravel(body.paths(source, ray[None]))
        exact = sum(float(p) * float(xray.attenuation(m, 70.0)) for m, p in zip(body.materials, paths, strict=True)) / float(xray.attenuation("water", 70.0))
        values = body.hounsfield(*(source[:, None] + ray[:, None] * along))
        assert exact == pytest.approx((values[values > -999] / 1000 + 1).sum() * 0.02, abs=0.4)            # mm of water


def _scan(body, kv=120.0, ma=200.0, fine=(1, 1, 1), noise=True, dead=None, true_kv=None, ct=HALF, travel=(0.0,)):
    """`travel`: mm of the table at each view; one place is one turn there."""
    detector, rng = Detector(ct, 1), np.random.default_rng(1) if noise else None
    table, raw, reference = service(ct, detector, kv), [], []
    for k, x in enumerate(travel if len(travel) > 1 else travel * ct.views):
        pose = Pose(k * 360 / ct.views, x, true_kv or kv, ma * 0.5 / ct.views, 0.5 / ct.views, 360 / ct.views)
        mean, var = detector.signal(body, pose, fine)
        raw.append(unpack(pack(detector.count(mean, var, pose.seconds, rng, dead))))
        reference.append(detector.reference(pose, rng))
    return lengths(np.stack(raw), np.array(reference), table)


def _image(p, size=230.0, pixels=256, **options):
    return reconstruct(p, 0, np.zeros(len(p)), CT if len(p) == CT.views else HALF, np.array([0.0]), size, pixels, **options)


@pytest.mark.parametrize("kv", [80, 140])
def test_water_is_zero_at_every_voltage(kv):
    seen = ctquality.water(_image(_scan(ctbody.water(), kv, 300)))
    assert abs(seen["middle"]) < 3 and abs(seen["edge"]) < 3 and seen["uneven"] < 3        # allowed: 7


def test_noise_falls_with_the_root_of_the_dose():
    noise = [ctquality.water(_image(_scan(ctbody.water(), ma=ma)))["noise"] * (ma / 2) ** 0.5 for ma in (50, 400)]
    assert noise[0] == pytest.approx(noise[1], rel=0.05)


def test_a_dead_channel_makes_a_ring_where_it_is_reckoned():
    for channel, left in ((296, 0.97), (76, 0.0)):
        found = ctquality.ring(_image(_scan(ctbody.water(), dead={channel: left}), pixels=460), 95)[0]
        assert found == pytest.approx(HALF.ring(channel), abs=1.0)


@pytest.mark.parametrize("y, z", [(20, 10), (100, 0)])
def test_the_sharp_filter_resolves_what_the_product_does(y, z):
    """15.9 line pairs per cm at 2 % within 10 %; the filter's edge was chosen for that."""
    image = _image(_scan(ctbody.wire(y, z), fine=(3, 3, 2), noise=False, ct=CT), 16, middle=(y, z), kernel="sharp")
    assert ctquality.resolution(ctquality.mtf(image, y, z), 0.02) == pytest.approx(15.9, rel=0.10)


def test_water_is_zero_in_a_helix_too():
    travel = (np.arange(2 * ROWS.views) - ROWS.views) * 3.0 / ROWS.views                    # 3 mm a turn, as wide as the four rows
    image = reconstruct(_scan(ctbody.water(), ct=ROWS, travel=travel), 0, travel, ROWS, np.array([0.0]), 230, 160)
    seen = ctquality.water(image)
    assert abs(seen["middle"]) < 3 and abs(seen["edge"]) < 3 and seen["uneven"] < 3


def test_a_wrong_voltage_changes_the_numbers():
    assert ctquality.water(_image(_scan(ctbody.water(), true_kv=126)))["middle"] < -4


# -- the logic of the FPGA -----------------------------------------------------------------------------------------------------------------
def _story(core, change=None, views=984, guards=ctcore.ALL, lose_at=None, longest=1.1):
    """1.4 s at 2 turns/s: arm at once, start after 0.6 s."""
    s = Settings(chain=1, table_ok=1, generator_ready=1, arm=1, views=views, guards=guards, longest=round(longest * views / 1968 * CLOCK)).turns(2.0)
    turns, heads, end = 0.3, [], None
    for k in range(1400 * 4):
        s.start = int(k >= 2400)
        if change:
            change(k / 4, s)
        state = core.run(turns, turns + 0.0005, 0.00025, s, 108 if lose_at == k / 4 else 0)
        if state.edge >= 0:
            end = k / 4 + state.edge * 1000
        heads += [((turns + 2 * h.at) * 984 - h.view, h.number, h.marks) for h in state.heads]
        turns += 0.0005
    core.close()
    slip = max((abs((off - 1 + 492) % 984 - 492) for off, *_ in heads), default=0)
    return {"trip": {n for i, n in enumerate(TRIPS) if state.trip >> i & 1}, "views": len(heads), "done": state.done, "end": end, "slip": slip, "marks": sorted({m for *_, m in heads})}


def _at(ms, **values):
    return lambda t, s: [setattr(s, k, v) for k, v in values.items()] if t >= ms else None


STORIES = {
    "plain": ({}, set()), "door": ({"change": _at(800, chain=0)}, {"safety chain"}), "table": ({"change": _at(800, table_ok=0)}, {"table"}),
    "wrong number of views": ({"change": lambda t, s: setattr(s, "views", 300 if t < 640 else 60000), "views": 300}, {"backup timer"}),
    "arc": ({"change": lambda t, s: setattr(s, "kv_ok", int(not 800 <= t < 801))}, set()),
    "lost counts": ({"lose_at": 800}, {"encoder"}), "lost counts, no lock": ({"lose_at": 800, "guards": ctcore.ALL & ~3}, {"miscounted turn"}),
}


@pytest.fixture(scope="session")
def hdl():
    if ctcore.missing():
        pytest.skip(f"needs {', '.join(ctcore.missing())}")
    return PROJECT / "fpga"


@pytest.mark.parametrize("name", STORIES)
def test_the_rules_in_python_trip_as_they_should(name):
    options, trips = STORIES[name]
    assert _story(PythonCore(), **options)["trip"] == trips


@pytest.mark.parametrize("name", STORIES)
def test_the_verilog_and_the_python_rules_are_alike(name, hdl):
    options, trips = STORIES[name]
    chip, rules = _story(HdlCore(hdl), **options), _story(PythonCore(), **options)
    assert chip["trip"] == rules["trip"] == trips and chip["marks"] == rules["marks"] and chip["done"] == rules["done"]
    assert abs(chip["views"] - rules["views"]) <= 1 and chip["end"] == pytest.approx(rules["end"], abs=0.5)
    if name == "plain":
        assert chip["views"] == 984 and chip["slip"] < 0.01


# -- both controllers, compiled for this computer --------------------------------------------------------------------------------------------
@compiler
@pytest.mark.parametrize("key", bench.GUARDS, ids=" ".join)
def test_a_guard_catches_its_fault_and_nothing_else_would(key):
    harmless, harm = bench.GUARDS[key][6:8]
    seen, alone = bench.try_guard(key, "alone")
    assert (key[1] in seen[key[0]] or key in bench.SILENT) and alone <= harmless
    assert bench.try_guard(key, "none")[1] >= harm                     # without it, the harm is real: the trial can fail
    assert bench.try_guard(key, "all")[1] <= harmless


def test_every_guard_has_its_trial():
    names = {("scan", n) for n in bench.SCAN} | {("fpga", n) for n in bench.FPGA} | {("tube", n) for n in bench.TUBE}
    assert set(bench.GUARDS) == names


@compiler
def test_a_scan_exposes_as_long_as_planned():
    """40 mm and half the detector at both ends, 16.5 mm a turn, 2 turns/s."""
    b = bench.Bench()
    b.go()
    b.run(12, until=lambda b: b.time > 1 and b.state in ("idle", "fault"))
    planned = 52 / 16.5 / 2
    assert b.state == "idle" and planned < b.lit < planned * 1.1       # 21 CFR 1020.33: not over 110 %
    assert max(abs(r[7]) for r in b.rows if r[4]) <= 1.0               # and the table within 1 mm


@compiler
def test_after_a_stop_it_waits_for_reset_and_a_new_order():
    b = bench.Bench()
    b.go()
    b.run(8, until=bench._expose)
    b.scan_in.stop = 1
    b.run(0.01)
    b.scan_in.stop = 0
    b.run(1)
    assert b.state == "fault" and not b.out["xray"] and abs(b.table.speed) < 1
    b.scan_in.reset = 1
    b.run(0.1)
    b.scan_in.reset = 0
    lit = b.lit
    b.run(2)
    assert b.state == "idle" and b.lit == lit
    b.go(start=760, length=10)
    b.run(10, until=lambda b: b.state == "run-down")
    assert b.lit > lit + 0.4 and not any(b.faults().values())


@compiler
def test_a_second_order_during_a_scan_is_refused():
    b = bench.Bench()
    b.go()
    b.run(8, until=bench._expose)
    b.go(ma=100)
    b.run(0.05)
    assert b.faults()["scan"] == {"busy"} and b.state == "expose" and b.scan.ma == 200


def test_the_generators_table_of_the_filament_fits_the_tube():
    text = (PROJECT / "firmware/generator-l476/generator.c").read_text()
    row = next(line for line in text.splitlines() if "MA[] =" in line)
    ma, heat = ([float(v.rstrip("f")) for v in part.split("}")[0].split(", ")] for part in row.split("{")[1:])
    assert [current_of(h) for h in heat] == pytest.approx(ma, rel=0.02)


# -- the files, the project ---------------------------------------------------------------------------------------------------------------------
@compiler
def test_a_turn_becomes_an_image_from_what_the_machine_said(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_SCANS_DIR", str(tmp_path))
    b = bench.Bench(body="water", name="turn", record=1, rows=1, travel=760.0, speed=1.98)
    b.go(pitch=0, start=760)
    b.run(9, until=lambda b: b.time > 1 and b.state in ("idle", "fault"))
    b.gantry.stop()
    folder = next(tmp_path.glob("turn*/scan-1"))
    said = ctfile.ViewLog.load(folder).reported()
    assert b.state == "idle" and len(said.angle) >= 984 and np.ptp(said.travel) == 0
    made = ctfile.make_image(folder, "standard", 230, 128, 2.0, 0, 0, True, "", 0)
    seen = ctquality.water(made[0] if isinstance(made, tuple) else made)
    assert abs(seen["middle"]) < 7 and abs(seen["edge"]) < 7


def _raw():
    return yaml.safe_load((PROJECT / "ct-scan.yaml").read_text(encoding="utf-8"))


def test_the_project_joins_every_pin_and_shows_the_true_machine():
    from embeddyn.mechatronics.gui import bodymodel
    raw = _raw()
    gantry = raw["instances"]["gantry"]["options"]
    assert set(gantry["inputs"]) == set(CtGantry.inputs) and set(gantry["outputs"]) == set(CtGantry.outputs) and set(gantry["events"]) == set(CtGantry.event_outputs)
    body = next(node for node in raw["metadata"]["gui"]["nodes"] if node["part"] == "scene_model")
    assert not bodymodel.check(body["settings"]["model"])
    assert body["channels"] == {"lift": "table.lifted", "out": "table.out", "lean_a": "table.lean", "turn": "gantry.angle"}
    assert all(channel in raw["signals"] for node in raw["metadata"]["gui"]["nodes"] for channel in node["channels"].values())


def test_the_table_and_its_safety_node_are_those_of_the_other_example():
    for name in ("table-l476/table.c", "table-l476/table.h", "table-l476/main.c", "safety-l476/safety.c", "safety-l476/safety.h", "safety-l476/main.c", "common/chip.h", "table-l476.elf", "safety-l476.elf"):
        assert (PROJECT / "firmware" / name).read_bytes() == (TABLE / "firmware" / name).read_bytes(), name


def test_the_chips_have_the_logic_of_the_bench(tmp_path):
    """The .elf files are not older than their sources: built again, they are the same code."""
    if not shutil.which("arm-none-eabi-gcc"):
        pytest.skip("needs arm-none-eabi-gcc")
    shutil.copytree(PROJECT / "firmware", tmp_path / "firmware", ignore=shutil.ignore_patterns("build", "*.elf"))
    subprocess.run(["sh", tmp_path / "firmware/build.sh"], check=True, capture_output=True)

    def code(elf):
        out = tmp_path / "code.bin"
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", elf, out], check=True)
        return out.read_bytes()
    for name in ("scan", "generator", "table", "safety"):
        assert code(PROJECT / f"firmware/{name}-l476.elf") == code(tmp_path / f"firmware/{name}-l476.elf"), name


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode")
def test_four_emulated_chips_begin_a_scan_and_the_door_ends_it(tmp_path, monkeypatch):
    """Two minutes."""
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    monkeypatch.setenv("EMBEDDYN_SCANS_DIR", str(tmp_path / "scans"))
    raw = _raw()
    raw["duration_seconds"] = 4.4
    raw["instances"]["gantry"]["options"]["parameters"].update(record=0, image=0)
    raw["faults"] = [{"signal": "panel.door", "type": "stuck", "value": 0.0, "start": 4.3}]
    raw = json.loads(json.dumps(raw).replace('"renode/', f'"{PROJECT}/renode/').replace('"firmware/', f'"{PROJECT}/firmware/').replace('"parts/', f'"{PROJECT}/parts/').replace('"hdl": "fpga"', f'"hdl": "{PROJECT}/fpga"'))
    (tmp_path / "short.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    project = MechatronicProject.load(tmp_path / "short.yaml")
    rows = CoSimulationOrchestrator(project, build_adapters(project)).run()
    last = rows[-1]
    lit = [k for k, row in enumerate(rows) if row["gantry.kv"] > 100]
    assert lit and max(abs(rows[k]["scan_mcu.off"]) for k in lit) < 1 and lit[-1] * 1e-3 < 4.31
    assert int(last["gantry.trip"]) & bench.FPGA["safety chain"] and bench.STATES[int(last["scan_mcu.state"])] == "fault" and not last["gantry.xray"]


def test_a_filter_finer_than_the_channels_is_refused():
    """It would draw false values around the middle, 400 HU in plain water."""
    from embeddyn.mechatronics.imaging.ctimage import _plan
    with pytest.raises(ValueError, match="see only 8.7"):
        _plan(Ct(channels=448), 200.0, 16, (0.0, 0.0), "standard", None)
    assert _plan(Ct(), 200.0, 16, (0.0, 0.0), "sharp", None)["used"].any()
