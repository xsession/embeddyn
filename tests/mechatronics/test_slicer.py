"""The slicer: models, the project file for OrcaSlicer, what it gives back, and printers in the network. Slicing itself is tried where OrcaSlicer is set up."""
import re
import time

import numpy as np
import pytest

from embeddyn.mechatronics.slicing import engine, job, meshes, printers, project, toolpaths
from pretended_printer import Printer

slices = pytest.mark.skipif(not engine.status()["ready"], reason="OrcaSlicer is not set up on this computer")


@pytest.fixture
def store(tmp_path):
    return meshes.Store(tmp_path / "models")


@pytest.mark.parametrize("kind,size,normal,far", [("ring", [40, 40, 20], (0, 0, 1), 7), ("ring", [40, 40, 20], (1, 0, 0), 3), ("ball", [30, 30, 30], (1, 2, 1), 8), ("box", [20, 20, 20], (0, 0, 1), 10)])
def test_a_cut_keeps_the_volume_and_closes_both_halves(kind, size, normal, far):
    body, n = meshes.simple(kind, size), np.array(normal) / np.linalg.norm(normal)
    halves = [meshes.facts(h) for h in meshes.cut(body, n, far)]
    assert sum(h["volume"] for h in halves) == pytest.approx(meshes.facts(body)["volume"], rel=1e-4)
    assert all(h["open_edges"] == 0 and not h["inside_out"] for h in halves)


@pytest.mark.parametrize("kind", ["box", "cylinder", "ring"])
def test_smaller_triangles_are_the_same_body(kind):
    body = meshes.simple(kind, [20, 20, 20])
    fine = meshes.finer(body, 2.0)
    a, b = meshes.facts(body), meshes.facts(fine)
    assert len(fine) > len(body) and b["volume"] == pytest.approx(a["volume"], rel=1e-5) and b["open_edges"] == 0


def test_stl_comes_back_the_same_and_bodies_come_apart():
    two = np.concatenate([meshes.simple("box", [10, 10, 10]), meshes.simple("ball", [8, 8, 8]) + [30, 0, 0]]).astype("f4")
    [(_, found)] = meshes.read("two.stl", meshes.stl(two))
    assert np.allclose(found, two) and len(meshes.pieces(found)) == 2


def test_upright_lays_a_slanted_bar_flat():
    bar = meshes.simple("box", [10, 10, 40]) @ np.array([[1, 0, 0], [0, 0.8, 0.6], [0, -0.6, 0.8]], "f4")
    size = meshes.facts((bar @ meshes.upright(bar).T).astype("f4"))["size"]
    assert sorted(size) == pytest.approx([10, 10, 40], abs=0.01)


def test_layers_are_read_from_gcode():
    text = ";LAYER_CHANGE\n;Z:0.2\n;TYPE:Outer wall\n;WIDTH:0.45\n;HEIGHT:0.2\nG90\nM83\nG1 X0 Y0 Z0.2 F6000\nG1 X10 Y0 E0.4 F1800\nG1 X10 Y10 E0.4\n;LAYER_CHANGE\n;Z:0.4\n;TYPE:Inner wall\nG1 X0 Y10 Z0.4 F6000\nG1 X0 Y0 E0.4 F1800\n"
    found = toolpaths.read(text)
    assert [round(float(z), 3) for _, z in found["layers"]] == [0.2, 0.4]


@pytest.mark.parametrize("kind", ["moonraker", "octoprint", "prusalink"])
def test_a_printer_gets_the_file_and_starts_only_when_told(kind, tmp_path):
    with Printer(key="abc") as far:
        import threading
        threading.Thread(target=far.serve_forever, daemon=True).start()
        listed, code = tmp_path / "printers.json", tmp_path / "a.gcode"
        code.write_bytes(b"G28\nG1 X5\n" * 1000)
        printers.keep(listed, {"name": "P", "kind": kind, "address": far.address, "key": "wrong"})
        with pytest.raises(ConnectionError, match="API key"):
            printers.state(printers.one(listed, "P"))
        printers.keep(listed, {"name": "P", "kind": kind, "address": far.address, "key": "abc"})
        assert listed.stat().st_mode & 0o77 == 0 and "key" not in printers.shown(listed)[0]
        me = printers.one(listed, "P")
        assert printers.state(me)["ready"] and printers.state(me)["nozzle"][0] == pytest.approx(24.6)
        assert printers.send(me, code, "a")["started"] is False and far.state == "standby"
        assert list(far.files.values()) == [code.read_bytes()]
        assert printers.send(me, code, "a", start=True)["started"] and far.state == "printing"
        now = printers.state(me)
        assert not now["ready"] and now["share"] == pytest.approx(0.25)
        with pytest.raises(RuntimeError, match="not ready"):
            printers.send(me, code, "b", start=True)
        for what, state in (("pause", "paused"), ("resume", "printing")):
            printers.command(me, what)
            assert far.state == state
        printers.command(me, "cancel")
        assert far.state in ("standby", "cancelled")
        printers.keep(listed, gone="P")
        assert printers.known(listed) == []
        far.shutdown()


def test_the_key_does_not_follow_a_redirect(tmp_path):
    with Printer() as far:
        import threading
        threading.Thread(target=far.serve_forever, daemon=True).start()
        with pytest.raises(ConnectionError):
            printers.state({"name": "P", "kind": "octoprint", "address": far.address + "/away", "key": "secret"})
        assert [path for _, path, _ in far.asked] == ["/away/api/job"]
        far.shutdown()


def _plate(store, **more):
    from embeddyn.mechatronics.slicing import profiles
    printer = next(p for p in profiles.printers() if "Voron 0.1" in p["name"])
    first = profiles.choices(printer["maker"], printer["name"])["first"]
    return {"printer": {"maker": printer["maker"], "name": printer["name"]}, "process": {"name": first["process"]}, "filaments": [{"name": first["filament"], "color": "#ff0000"}],
            "objects": [{"id": "a", "name": "box", "mesh": store.put(meshes.simple("box", [20, 20, 20])), "at": [60, 60, 0], **more.pop("object", {})}], **more}


@slices
def test_orca_slices_with_heights_pauses_and_gcode_of_ones_own(store, tmp_path):
    plate = _plate(store, object={"ranges": [{"low": 5, "high": 10, "settings": {"layer_height": "0.1"}}]}, events=[{"z": 15, "kind": "code", "text": "M104 S222 ; hello"}, {"z": 18, "kind": "pause"}])
    work = job.Job(tmp_path / "work", store)
    work.start(plate)
    end = time.time() + 50
    while work.status()["state"] == "running" and time.time() < end:
        time.sleep(0.1)
    now = work.status()
    assert now["state"] == "done", now
    text = (tmp_path / "work" / "last" / "plate.gcode").read_text()
    z = [float(v) for v in re.findall(r"^;Z:([\d.]+)", text, re.M)]
    assert min(b - a for a, b in zip(z, z[1:]) if 5.3 < a < 9.5) == pytest.approx(0.1, abs=1e-6)
    at = text[:text.index("M104 S222 ; hello")]
    assert float(re.findall(r"^;Z:([\d.]+)", at, re.M)[-1]) == pytest.approx(15, abs=0.21)
    assert now["summary"]["layer_count"] == len(z) and now["summary"]["time"] > 60


@slices
def test_a_plate_is_saved_and_opened_with_all_it_has(store):
    plate = _plate(store, object={"settings": {"wall_loops": "4"}, "paint": {"supports": {"1": 1, "3": 2}}}, events=[{"z": 8, "kind": "pause"}])
    found = project.opened(project.saved(plate, store), store)
    assert found["objects"][0]["mesh"] == plate["objects"][0]["mesh"] and found["objects"][0]["settings"] == {"wall_loops": "4"}
    assert found["objects"][0]["paint"]["supports"] == {"1": 1, "3": 2} and found["events"] == plate["events"]


@slices
@pytest.mark.parametrize("key", project.RUNS)
def test_a_plate_cannot_name_a_program_to_run(key, store, tmp_path):
    for where in ("process", "object", "range"):
        plate = _plate(store)
        row = {key: "/bin/true"}
        if where == "process":
            plate["process"]["changes"] = row
        elif where == "object":
            plate["objects"][0]["settings"] = row
        else:
            plate["objects"][0]["ranges"] = [{"low": 1, "high": 2, "settings": row}]
        with pytest.raises(ValueError, match="run a program|no setting"):
            job.written(plate, store, tmp_path)


@slices
def test_checks_say_what_stands_off_the_plate(store):
    plate = _plate(store)
    assert not [c for c in project.checks(plate, store) if c["level"] == "error"]
    plate["objects"][0]["at"] = [500, 60, 0]
    assert [c for c in project.checks(plate, store) if c["level"] == "error"]


@slices
def test_the_command_slices_a_file(tmp_path, store):
    from typer.testing import CliRunner

    from embeddyn.mechatronics.cli import mechatronics_app
    (tmp_path / "box.stl").write_bytes(meshes.stl(meshes.simple("box", [15, 15, 5])))
    out = tmp_path / "box.gcode"
    done = CliRunner().invoke(mechatronics_app, ["slice", str(tmp_path / "box.stl"), "--printer", "Creality Ender-3 V2 0.4 nozzle", "--set", "sparse_infill_density=35%", "--out", str(out)])
    assert done.exit_code == 0, done.output
    assert "; sparse_infill_density = 35%" in out.read_text()
    assert CliRunner().invoke(mechatronics_app, ["slice", str(tmp_path / "box.stl"), "--printer", "Ender-3"]).exit_code == 2


@slices
def test_a_round_bed_is_sliced(tmp_path, store):
    from embeddyn.mechatronics.slicing import profiles
    printer = next(p for p in profiles.printers() if p["name"].startswith("FLSun Q5"))
    first = profiles.choices(printer["maker"], printer["name"])["first"]
    plate = {"printer": {"maker": printer["maker"], "name": printer["name"]}, "process": {"name": first["process"]}, "filaments": [{"name": first["filament"], "color": "#ff0000"}],
             "objects": [{"id": "a", "name": "box", "mesh": store.put(meshes.simple("box", [15, 15, 5])), "at": [0, 0, 0]}]}
    work = job.Job(tmp_path / "work", store)
    work.start(plate)
    while work.status()["state"] == "running":
        time.sleep(0.05)
    assert work.status()["state"] == "done", work.status()


@slices
def test_the_usual_values_of_unnamed_settings_are_learnt(tmp_path, store):
    from embeddyn.mechatronics.slicing import profiles
    first = profiles.choices("Creality", "Creality Ender-3 V2 0.4 nozzle")["first"]
    plate = {"printer": {"maker": "Creality", "name": "Creality Ender-3 V2 0.4 nozzle"}, "process": {"name": first["process"]}, "filaments": [{"name": first["filament"], "color": "#ff0000"}],
             "objects": [{"id": "a", "name": "box", "mesh": store.put(meshes.simple("box", [15, 15, 5])), "at": [110, 110, 0]}]}
    work = job.Job(tmp_path / "work", store)
    assert work.own() == {}
    work.start(plate)
    while work.status()["state"] == "running":
        time.sleep(0.05)
    assert work.status()["state"] == "done", work.status()
    named = project.config("process", "Creality", plate["process"])
    assert len(work.own()) > 100 and "layer_height" in named and not set(named) & set(work.own())


@slices
@slices
def test_a_pause_where_nothing_is_printed_is_said(store, tmp_path):
    plate = _plate(store, events=[{"z": z, "kind": "pause"} for z in (0.05, 5, 500)])
    work = job.Job(tmp_path / "work", store)
    work.start(plate)
    end = time.time() + 50
    while work.status()["state"] == "running" and time.time() < end:
        time.sleep(0.1)
    said = [w for w in work.status()["warnings"] if "The pause" in w]
    assert len(said) == 2 and "0.05 mm is left out" in said[0] and "500 mm comes at the last layer" in said[1]


@pytest.mark.parametrize("start,word", [("FLSun Q5", "M0"), ("Bambu Lab A1 0.4", "M400 U1"), ("Prusa MK4S 0.4", "M601"), ("Voron 2.4 300 0.4", "PAUSE")])
def test_a_pause_is_a_word_the_printer_knows(start, word):
    from embeddyn.mechatronics.slicing import profiles
    printer = next(p for p in profiles.printers() if p["name"].startswith(start))
    found = project.config("machine", printer["maker"], {"name": printer["name"]})["machine_pause_gcode"]
    assert (found[0] if isinstance(found, list) else found).strip() == word
