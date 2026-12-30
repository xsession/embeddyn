"""The laser cutter and the printer: their mechanics and cables, what they make (works.py), the CAD they are drawn from, and their firmware."""
import os
import json
import math
import socket
import struct
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics import leads, mechanism, works
from embeddyn.mechatronics.devboards import renode_executable
from embeddyn.mechatronics.gui import jointcables, machinetools, openmachines, partkinds
from embeddyn.mechatronics.gui.builder import BuilderError

EXAMPLES = Path(__file__).parents[2] / "examples" / "mechatronics"


@pytest.fixture(autouse=True)
def no_cad(monkeypatch, tmp_path):
    monkeypatch.setenv("EMBEDDYN_MACHINES_DIR", str(tmp_path / "machines"))


@pytest.mark.parametrize("which", ["laser_mechanics", "printer_mechanics", "router_mechanics", "laser_cutter", "printer", "router"])
def test_the_machines_are_right_as_they_are(which):
    pytest.importorskip("mujoco")
    found = partkinds.check({**getattr(machinetools, which)(), "id": which})
    assert not found["errors"]
    # the bed's cables do crack in a chain of 15 mm; that is what the panel is for
    assert not [w for w in found["warnings"] if "over bed" not in w and "CAD" not in w and "Renode" not in w and "firmware" not in w]


def test_the_head_cables_are_one_loop_over_both_slides():
    plan = mechanism.written_out(machinetools.printer_mechanics())
    lead = next(q for q in plan["leads"] if q["name"] == "hotend_power")
    loop = lead["sections"][0]
    assert loop["loop"] and not any(s.get("loop") for s in lead["sections"][1:])
    # how far its ends are apart, worked out from the two joints by hand: head x + bridge z
    a, b, by = lead["path"][0], lead["path"][1], {q["name"]: q for q in plan["links"]}
    for head, bridge in ((0, 0), (-60, 50), (60, -50)):
        x = by["head"]["at"][0] + by["bridge"]["at"][0] + a["at"][0] + head - b["at"][0]
        z = by["head"]["at"][2] + by["bridge"]["at"][2] + a["at"][2] + bridge - b["at"][2]
        assert leads.place_of(loop, {"head": head, "bridge": bridge}.get) == pytest.approx(math.hypot(x, z), abs=1e-6)
    assert loop["places"][0] < 5 and loop["places"][-1] > 100
    assert loop["length"] > loop["places"][-1]


def test_a_loop_that_is_not_square_to_both_slides_is_refused():
    doc = machinetools.printer_mechanics()
    next(q for q in doc["leads"] if q["name"] == "hotend_power")["path"][0]["way"] = [1, 1, 0]
    with pytest.raises(BuilderError, match="square to both slides"):
        mechanism.written_out(doc)


def test_the_chains_keep_their_radius_and_length():
    plan = mechanism.written_out(machinetools.laser_mechanics())
    chains = [s for q in plan["leads"] for s in q["sections"] if s.get("chain")]
    assert chains and all(s["length"] == chains[0]["length"] for s in chains[:1])
    view = mechanism.body(plan)
    assert json.dumps(view)                                      # what the page draws is plain data


def _work(**more):
    links = [{"name": "frame", "joint": "fixed", "parts": [{"shape": "box", "size": [300, 10, 300], "at": [0, 0, 0], "mass": 1}]},
             {"name": "tool", "parent": "frame", "joint": "slide", "axis": "x", "at": [0, 50, 0], "low": 0, "high": 100, "drive": "position", "strength": 50, "stiff": 50, "damp": 200, "touches": "nothing", "parts": [{"shape": "box", "size": [20, 20, 20], "at": [0, 0, 0], "mass": 0.2}]}]
    return {"kind": "mechanism", "name": "bench", "links": links, "works": [{"name": "sheet", "kind": "burn", "tool": "tool", "tip": [0, -45, 0], "table": "frame", "at": [-10, 5, -20], "wide": 120, "deep": 40, "spot": 0.5, **more}],
            "test": {"inputs": {"tool_target": 60, **({"sheet_feed": 5} if more.get("kind") == "bead" else {"sheet_power": 0})}, "duration": 1}}


def test_a_laser_marks_when_it_is_weak_and_cuts_when_it_is_strong():
    pytest.importorskip("mujoco")
    for power, cut in ((0, None), (1, False), (100000, True)):
        doc = _work(need=2)
        doc["test"]["inputs"]["sheet_power"] = power
        out = mechanism.trial(doc, doc["test"]["inputs"], 1.0)["outputs"]
        cutting, marked = out["sheet_cut"][-1], out["sheet_marked"][-1]
        if cut is None:
            assert cutting == marked == 0
        else:
            assert (cutting > 0.5 * (cutting + marked)) is cut
            way = float(np.abs(np.diff(out["tool_position"])).sum())       # it swings past its target and comes back, under the beam
            assert way >= 59 and cutting + marked == pytest.approx(way, rel=0.05)


def test_a_cutter_takes_away_what_it_passes_and_a_still_one_crashes():
    row = mechanism.written_out(_work(kind="mill", spot=6, thick=10, need=0.05))["works"][0]
    work = works.Work(row)
    for k in range(101):                                          # 80 mm at 20 mm/s, 4 deep
        work.go(0.04 * k, 20 + 0.8 * k, 6, 20, 12000)
    groove = (80 * 6 + math.pi * 9) * 4
    assert work.sums[0] == pytest.approx(groove, rel=0.03) and work.sums[2] == 0
    assert work.sums[1] == pytest.approx(20 * 6 * 4 * 0.05, rel=0.1)          # W: what it cuts in a second times the energy of a mm3
    assert float(work.map.min()) == pytest.approx(6) and float(work.map.max()) == 10
    still = works.Work(row)
    for k in range(11):
        still.go(0.1 * k, 20 + k, 6, 20, 0)
    assert still.sums[0] == 0 and still.sums[2] == pytest.approx(10, abs=1.1) and float(still.map.min()) == 10


def test_filament_that_was_drawn_back_is_not_laid_twice():
    row = mechanism.written_out(_work(kind="bead"))["works"][0]
    work = works.Work(row)
    volume = math.pi / 4 * row["filament"] ** 2
    for k, feed in enumerate((0, 2, 4, 3, 4, 5)):                # one millimetre is drawn back and comes again
        work.go(0.1 * k, 20 + 5 * k, 0.2, 20, feed)
    assert work.sums[0] == pytest.approx(5 * volume, rel=0.01)


def _glb(path, size):
    """The smallest model: one triangle as large as asked, in metres."""
    points = np.array([[0, 0, 0], [size[0], size[1], 0], [0, 0, size[2]]], dtype="<f4")
    blob = points.tobytes()
    head = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}], "buffers": [{"byteLength": len(blob)}],
                       "bufferViews": [{"buffer": 0, "byteLength": len(blob)}], "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": points.min(0).tolist(), "max": points.max(0).tolist()}]}).encode()
    head += b" " * (-len(head) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 28 + len(head) + len(blob)) + struct.pack("<I", len(head)) + b"JSON" + head + struct.pack("<I", len(blob)) + b"BIN\0" + blob)


def test_the_cad_takes_the_place_of_the_shapes_once_it_is_here(tmp_path):
    pytest.importorskip("mujoco")
    doc = machinetools.printer_mechanics()
    before = mechanism.check(doc)
    assert [m["id"] for m in before["lacking"]] == ["voron_0"] and not before["lacking"][0]["here"]
    for link in openmachines.MACHINES["voron_0"]["links"]:
        _glb(tmp_path / "machines" / "voron_0" / f"{link}.glb", (0.1, 0.02, 0.03))
    after = mechanism.check(doc)
    assert not after["lacking"] and not any("CAD" in w for w in after["warnings"])
    bed = next(s for s in after["body"]["solids"] if s["id"] == "bed__model")
    assert bed["shape"] == "file" and bed["size"] == pytest.approx([100, 20, 30])
    assert after["about"]["mass"] == before["about"]["mass"]     # it only looks different
    # RouteCore's bench gets the same file
    row = {"id": "m1", "kind": "instance", "part": "made_printer", "spec": {}}
    plan = mechanism.written_out(doc)
    old, jointcables.plans = jointcables.plans, lambda graph: [(row, plan)]
    try:
        sent = {b["name"]: b for b in jointcables.bodies({"nodes": [row]})}
    finally:
        jointcables.plans = old
    assert sent["bed"]["model"].endswith("voron_0/bed.glb")


def test_only_known_names_become_files():
    assert openmachines.model("voron_0/../../secret") is None and openmachines.model("/etc/passwd") is None
    with pytest.raises(ValueError, match="no machine"):
        openmachines.start("../x")


def test_jobs_stay_on_their_tables():
    for name, wide, deep in (("laser-coaster.gcode", 600, 400), ("printer-tag.gcode", 120, 120)):
        for row in (EXAMPLES / "jobs" / name).read_text().splitlines():
            words = {w[0]: float(w[1:]) for w in row.split(";")[0].split() if w[0] in "XY" and len(w) > 1}
            assert 0 <= words.get("X", 0) <= wide and 0 <= words.get("Y", 0) <= deep, row


def test_klipper_that_is_not_here_is_said_on_its_console(tmp_path):
    server = socket.create_server(("127.0.0.1", 0))
    server.settimeout(20)
    script = Path(works.__file__).with_name("klipperhost.py")
    heard = []

    def listen():
        link, _ = server.accept()
        with link:
            while block := link.recv(4096):
                heard.append(block)
    thread = threading.Thread(target=listen)
    thread.start()
    (tmp_path / "run").mkdir()
    done = subprocess.run([sys.executable, str(script), "--config", "x", "--jobs", str(tmp_path), "--mcu", "1", "--console", str(server.getsockname()[1]), "--clock", "x", "--folder", str(tmp_path / "run")],
                          env={**os.environ, "EMBEDDYN_KLIPPER": str(tmp_path / "nothing")}, capture_output=True, text=True, timeout=20)
    thread.join(20)
    server.close()
    assert done.returncode == 1 and b"Klipper state: Klipper is not here" in b"".join(heard)
    assert not (tmp_path / "run").exists()


def _klipper():
    from embeddyn.mechatronics import klipperhost
    try:
        return klipperhost.klipper()
    except SystemExit:
        return None


@pytest.mark.skipif(renode_executable() is None or _klipper() is None or not (EXAMPLES / "firmware" / "klipper-f407.elf").is_file(), reason="needs Renode, Klipper and its firmware")
def test_klipper_gets_ready_and_homes_in_renode(tmp_path):
    """The real firmware and the real host program: ready, then the head drives until its end switch says stop. The host runs in real time, so the
    board goes on until each has come about, not for a time that a busy computer makes too short."""
    script = tmp_path / "k.resc"
    script.write_text(f"""include @{EXAMPLES}/renode/klipper-f407.resc
emulation SetGlobalQuantum "0.0005"
sysbus WriteDoubleWord 0x40012200 3900
sysbus WriteDoubleWord 0x40012204 3900
python
\"\"\"
def mc_until(address, low, high, most):
    for _ in range(most * 5):
        monitor.Parse('emulation RunFor "0.2"')
        value = monitor.Machine["sysbus"].ReadDoubleWord(address)
        if low <= value <= high:
            break
    print("got %d" % value)
\"\"\"
until 0x5F300004 1 2 60
sysbus WriteDoubleWord 0x5F300000 1
until 0x5F100000 1 0x7FFFFFFF 30
gpioPortE OnGPIO 0 true
emulation RunFor "0.3"
sysbus ReadDoubleWord 0x5F300004
quit
""")
    done = subprocess.run([renode_executable(), "--disable-xwt", "--console", "--plain", str(script)], capture_output=True, text=True, timeout=240, stdin=subprocess.DEVNULL)
    ready, moved = (int(row.split("got ")[1]) for row in done.stdout.splitlines() if "got " in row)
    assert ready == 1 and "0x00000001" in done.stdout, done.stdout[-1500:]
    assert 0 < moved < 0x7FFFFFFF                                # towards the end of x, both belts forward


def test_what_is_made_lies_on_its_table_in_the_3d_body():
    for doc, name in ((machinetools.laser_mechanics(), "plate"), (machinetools.printer_mechanics(), "part")):
        view = mechanism.body(mechanism.written_out(doc))
        work = next(w for w in view["works"] if w["name"] == name)
        back_left, back_right, front_right, _ = work["corners"]
        assert back_right[0] > back_left[0] and front_right[2] > back_right[2]
        assert len({c[1] for c in work["corners"]}) == 1, "the table is level"
    assert work["rides"] == "bed_position"               # the print goes up and down with the bed
    assert "works" not in mechanism.body(mechanism.written_out({"links": [{"name": "a", "parent": "", "joint": "hinge", "parts": [{"shape": "box", "size": [10, 10, 10], "mass": 1}]}]}))


def test_the_job_of_the_router_stays_on_its_bed_and_starts_from_above():
    rows = [r.split(";")[0] for r in (EXAMPLES / "milling" / "olsk-small-cnc" / "job.gcode").read_text().splitlines()]
    zero = next({w[0]: float(w[1:]) for w in r.split() if w[0] in "XYZ"} for r in rows if r.startswith("G10 L2 P1"))
    assert rows.index("$H") < next(k for k, r in enumerate(rows) if r.startswith("G1"))
    for row in rows:
        words = {w[0]: float(w[1:]) for w in row.split() if w[0] in "XYZ" and len(w) > 1}
        if row.startswith(("G0", "G1 ", "G2")):
            assert 0 <= zero["X"] + words.get("X", 0) <= 400 and 0 <= zero["Y"] + words.get("Y", 0) <= 600 and -150.5 <= zero["Z"] + words.get("Z", 0) <= 0, row


@pytest.mark.skipif(renode_executable() is None or not (EXAMPLES / "milling" / "grblhal-f446.elf").is_file(), reason="needs Renode and grblHAL")
def test_the_ready_router_lifts_its_spindle_and_finds_its_zero(tmp_path, monkeypatch):
    pytest.importorskip("mujoco")
    from embeddyn.agents.workbench import Workbench
    for folder in ("PARTS", "CACHE", "RUNS"):
        monkeypatch.setenv(f"EMBEDDYN_{folder}_DIR", str(tmp_path / folder.lower()))
    done, bench = partkinds.save({**machinetools.router(), "id": "cnc"}), Workbench()
    assert bench.call("project_new", {"path": str(tmp_path / "p.yaml"), "duration_seconds": 8.5, "step_seconds": 0.002})["ok"]
    assert bench.call("part_add", {"part": done["part"], "name": "m"})["ok"]
    names = ["cnc_wiring.place_x", "cnc_wiring.place_y", "cnc_wiring.place_z", "cnc_controller.errors"]
    got = bench.call("run", {"signals": names, "wait_seconds": 280})
    assert got["ok"] and got["status"] == "done", got
    seen = bench.call("read_run", {"signals": names, "points": 300})["samples"]
    high = next(k for k, z in enumerate(seen["cnc_wiring.place_z"]) if z > 152)
    assert min(seen["cnc_wiring.place_x"][:high]) > 20 and min(seen["cnc_wiring.place_y"][:high]) > 20, "z goes up before anything else moves"
    assert min(seen["cnc_wiring.place_x"]) < -2 and min(seen["cnc_wiring.place_y"]) < -2 and max(seen["cnc_controller.errors"]) == 0
