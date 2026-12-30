"""Load cases of runs (loadcase.py), and the circle of a CT scan and its anode (fieldlink.py)."""
import copy
import json
import math
import threading
import time

import numpy as np
import pytest
import yaml

from embeddyn.mechatronics import loadcase
from embeddyn.mechatronics.gui import fieldlink, machines, machinetools, mechanical, partkinds


def a_run(power, seconds=10.0, step=0.002, name="heat.wiring.hotend_heat"):
    t = np.arange(round(seconds / step) + 1) * step
    return {"id": "abc123", "names": ["x.other", name], "units": {name: "W"}, "rows": np.column_stack([t, 0 * t, [power(v) for v in t]])}


def area(t, v):
    return float(np.sum(np.diff(t) * (v[1:] + v[:-1]) / 2))


HEAT = {"signal": "hotend_heat", "statistic": "energy", "target": {"body": "heater_block"}, "quantity": "power_w"}


@pytest.mark.parametrize("window", [None, 1.0, 0.37, 0.0031])
def test_no_window_loses_energy(window):
    run = a_run(lambda t: 40 * (math.fmod(t, 0.1) < 0.043))                         # a heater switched ten times a second
    t, v = run["rows"][:, 0], run["rows"][:, 2]
    case = loadcase.make(run, {"window": window, "loads": [HEAT]})
    assert float(np.sum(case["table"]["hotend_heat_energy"])) == pytest.approx(area(t, v), rel=1e-9)
    assert case["loads"][0]["total"] == pytest.approx(172, rel=0.03) and case["loads"][0]["signal"] == "heat.wiring.hotend_heat"
    assert case["table"]["end_s"][-1] == pytest.approx(10) and len(case["table"]["start_s"]) == (1 if window is None else math.ceil(10 / window))


def test_the_statistics_of_a_sine():
    run = a_run(lambda t: 3 * math.sin(2 * math.pi * t), name="motor.current")
    loads = [{"signal": "motor.current", "statistic": s, "scale": 0.5 if s == "square" else 1} for s in ("square", "rms", "mean", "min", "max")]
    case = loadcase.make(run, {"window": 1, "span": [2, 9], "loads": loads})
    table = case["table"]
    assert table["current_square"] == pytest.approx([0.5 * 4.5] * 7, rel=1e-4)                # R times the mean square times a second
    assert table["current_rms"] == pytest.approx([3 / math.sqrt(2)] * 7, rel=1e-4)
    assert table["current_mean"] == pytest.approx([0] * 7, abs=1e-6)
    assert table["current_min"] == pytest.approx([-3] * 7, rel=1e-4) and table["current_max"] == pytest.approx([3] * 7, rel=1e-4)
    assert case["loads"][1]["total"] == pytest.approx(3 / math.sqrt(2), rel=1e-4)


def test_the_hash_is_of_the_loads_not_of_the_run(tmp_path):
    design = tmp_path / "hotend.sc"
    design.write_bytes(b"one")
    mapping = {"window": 1, "loads": [HEAT]}
    first = loadcase.make(a_run(lambda t: t), mapping, design)
    again = loadcase.make({**a_run(lambda t: t, name="p2.wiring.hotend_heat"), "id": "another"}, mapping, design)
    assert first["hash"] == again["hash"] and first["run"] != again["run"]
    others = [loadcase.make(a_run(lambda t: t * 1.001), mapping, design), loadcase.make(a_run(lambda t: t), {**mapping, "window": 2}, design),
              loadcase.make(a_run(lambda t: t), {"window": 1, "loads": [{**HEAT, "target": {"body": "nozzle"}}]}, design)]
    design.write_bytes(b"two")
    others.append(loadcase.make(a_run(lambda t: t), mapping, design))
    assert len({first["hash"], *(o["hash"] for o in others)}) == 5
    back = loadcase.read(loadcase.write(first, tmp_path / "out" / "case"))
    assert back["hash"] == first["hash"] and back["table"]["hotend_heat_energy"].tolist() == first["table"]["hotend_heat_energy"].tolist()


def test_pulses_are_the_times_it_is_on():
    run = a_run(lambda t: 30000.0 if 1 <= t <= 3 or 5 <= t <= 5.5 else 0.0, name="protocol.tube_power")
    load = loadcase.make(run, {"loads": [{"signal": "tube_power", "statistic": "pulses"}]})["loads"][0]
    assert [round(p["start_s"], 3) for p in load["pulses"]] == [1, 5] and [p["mean"] for p in load["pulses"]] == [30000, 30000]
    assert [p["seconds"] for p in load["pulses"]] == pytest.approx([2.002, 0.502])                  # the flanks take a step
    assert load["total"] == pytest.approx(area(run["rows"][:, 0], run["rows"][:, 2]))
    whole = loadcase.make(a_run(lambda t: 5.0), {"loads": [{"signal": "hotend_heat", "statistic": "pulses"}]})["loads"][0]["pulses"]
    assert len(whole) == 1 and whole[0]["seconds"] == pytest.approx(10)
    assert loadcase.make(a_run(lambda t: 0.0), {"loads": [{"signal": "hotend_heat", "statistic": "pulses"}]})["loads"][0]["pulses"] == []


@pytest.mark.parametrize("mapping, said", [
    ({"loads": []}, "no loads"), ({"loads": [HEAT], "windows": 1}, "has no windows"), ({"loads": [{**HEAT, "signal": "nothing"}]}, "no signal nothing"),
    ({"loads": [{**HEAT, "statistic": "sum"}]}, "no statistic sum"), ({"loads": [HEAT], "span": [0, 20]}, "no values for all"),
    ({"loads": [HEAT], "span": [3, 3]}, "ends after"), ({"loads": [HEAT], "window": 0}, "longer than 0"), ({"loads": [HEAT, HEAT]}, "two loads"),
])
def test_what_is_wrong_is_said(mapping, said):
    with pytest.raises(loadcase.LoadCaseError, match=said):
        loadcase.make(a_run(lambda t: t), mapping)


def test_a_gap_is_no_load_of_nothing():
    run = a_run(lambda t: math.nan if 4 < t < 5 else 1.0)
    with pytest.raises(loadcase.LoadCaseError, match="gap"):
        loadcase.make(run, {"loads": [HEAT]})
    assert loadcase.make(run, {"span": [5.1, 9.1], "loads": [HEAT]})["loads"][0]["total"] == pytest.approx(4)
    two = {**a_run(lambda t: 1.0), "names": ["a.hotend_heat", "b.hotend_heat"]}
    with pytest.raises(loadcase.LoadCaseError, match="can be a.hotend_heat, b.hotend_heat"):
        loadcase.make(two, {"loads": [HEAT]})


# -- the printer's true heat ----------------------------------------------------------------------------------------------------
def cooling(seconds, quick=1, **fans):
    """The hotend of the printer, from 200 degC with its heater off."""
    doc = {**copy.deepcopy(machinetools.printer_heat()), "id": "heat"}
    next(v for v in doc["values"] if v["name"] == "quick")["value"] = quick
    doc["bodies"][0]["initial"] = 200
    return partkinds.test(doc, {"hotend_heat": 0, "plate_heat": 0, "part_fan": 0, "hotend_fan": 0, **fans}, seconds)["outputs"]["hotend_temp"][-1]


def test_the_hotend_cools_as_slowly_as_the_real_one():
    left = 25 + 175 / math.e
    assert cooling(14 * 12) == pytest.approx(left, abs=0.5) and cooling(14 * 12 / 8, quick=8) == pytest.approx(left, abs=0.5)
    assert cooling(14 * 12, hotend_fan=1, part_fan=1) < cooling(14 * 12, hotend_fan=1) < left - 5
    assert cooling(14 * 12, part_fan=0.5) == pytest.approx(25 + 175 * math.exp(-12 * (1 / 12 + 0.5 ** 0.78 / 21)), abs=0.5)


def test_a_path_follows_a_power_of_its_pin():
    """Air from a fan: at a quarter of its speed half the heat, when the power is 0.5."""
    doc = {"kind": "thermal", "name": "Blown", "id": "blown", "ambient": 25, "bodies": [{"name": "block", "capacity": 10, "initial": 125, "output": True}],
           "paths": [{"a": "block", "b": "surroundings", "resistance": 10, "pin": "fan", "power": 0.5}]}
    left = lambda fan: (partkinds.test(copy.deepcopy(doc), {"fan": fan}, 100)["outputs"]["block_temp"][-1] - 25) / 100                          # noqa: E731
    assert left(1) == pytest.approx(math.exp(-1), abs=0.005) and left(0.25) == pytest.approx(math.exp(-0.5), abs=0.005) and left(0) == pytest.approx(1)
    doc["paths"][0]["power"] = -1
    with pytest.raises(partkinds.BuilderError, match="power"):
        partkinds.to_spec(partkinds.normal(doc))


def test_the_printer_counts_the_time_its_heaters_and_fans_are_on():
    from embeddyn.mechatronics.boardkit import emulations
    spec = yaml.safe_load((emulations.EXAMPLES / "emulations" / "klipper_f407.emulation.yaml").read_text(encoding="utf-8"))
    what = {s["name"]: s["what"] for s in spec["signals"]}
    assert {what[n] for n in ("hotend_heater", "bed_heater", "hotend_fan", "part_fan")} == {"pwm_duty"}
    wires = {(w["a"], w["b"]) for w in machinetools.printer()["wires"]}
    assert {("controller.part_fan", "heat.part_fan"), ("controller.hotend_fan", "heat.hotend_fan")} <= wires


# -- the anode --------------------------------------------------------------------------------------------------------------------
def a_scan(milliamp=250, seconds=6.0):
    run = a_run(lambda t: 120.0 * milliamp if 2 <= t < 2 + seconds else 0.0, name="ct_protocol.tube_power")
    return loadcase.make(run, {"loads": [{"signal": "tube_power", "statistic": "pulses"}]})


def test_a_scan_becomes_an_exposure_with_its_energy():
    setup = fieldlink.scan_setup(a_scan())
    assert [(e["kv"], e["ma"], round(e["seconds"], 3)) for e in setup["exposures"]] == [(120, 250, 6)]
    assert fieldlink.electric_energy(setup) == pytest.approx(180e3, rel=1e-3)
    with pytest.raises(ValueError, match="never on"):
        fieldlink.scan_setup(loadcase.make(a_run(lambda t: 0.0), {"loads": [{"signal": "hotend_heat", "statistic": "pulses"}]}))


def test_the_fit_finds_the_values_that_made_the_curve():
    setup = fieldlink.fit_setup(fieldlink.scan_setup(a_scan()), repeats=12)
    t = np.linspace(0, 12 * 26 + 3600, 8000)
    truth = {"anode": 1500.0, "glow_area": 0.05, "bearing": 8.0}
    housing = np.full(len(t), 300.0)
    x = fieldlink.follow(np.array([1500, 0.05 * fieldlink.EMISSIVITY, 1 / 8]), setup, t, housing, 297.15)
    result = {"times_s": t.tolist(), "anode_c": (x - 273.15).tolist(), "housing_c": (housing - 273.15).tolist(), "heat_capacity_j_per_k": 1900.0}
    found = fieldlink.fit(setup, result)
    assert found == pytest.approx(truth, rel=0.02)
    assert fieldlink.compare(found, setup, result)["worst"] < 0.005


@pytest.mark.skipif(not (mechanical.cli() and mechanical.solver()), reason="needs SolidCraft and its solver")
def test_the_circle_of_a_ct_scan(tmp_path, monkeypatch):
    """Scan, field study, fitted values; and they follow a scan with another current that they were not made from."""
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path))
    cad = mechanical.Mechanical()
    found = fieldlink.anode_circle(cad, a_scan(), "ct")
    assert found["electric_energy_j"] == pytest.approx(180e3, rel=1e-3)
    assert found["error"]["Fit"]["worst"] < 0.02 and found["scan"]["hottest_focal_c"] > 500
    other = fieldlink.fit_setup(fieldlink.scan_setup(a_scan(milliamp=200)), pause_s=60, repeats=10)
    solved = fieldlink.solve(cad, "other", {"Day": other})["Day"]
    assert fieldlink.compare(found["values"], other, solved)["worst"] < 0.05
    monkeypatch.setattr(cad, "session", lambda *_: pytest.fail("the same loads are not solved twice"))
    assert fieldlink.solve(cad, "other", {"Day": other})["Day"] == json.loads(json.dumps(solved))
    with pytest.raises(FileExistsError):
        fieldlink.solve(cad, "other", {"Day": fieldlink.scan_setup(a_scan())})


def waited(study, seconds=60):
    for _ in range(int(seconds * 50)):
        if study.status()["state"] != "running":
            break
        time.sleep(0.02)
    return study.status()


def test_the_study_of_the_runs_page(tmp_path, monkeypatch):
    """In the background, one at a time; it can be stopped, and says when a design of its name is there."""
    begun, answer = threading.Event(), {"values": {"anode": 1.0}}

    def circle(_cad, case, design, kilovolt, tube, replace, stopped, progress):
        assert (design, kilovolt, tube) == ("scan 1.sc", 120.0, None)
        if replace is None:
            raise FileExistsError("there is already a design")
        progress({"study": "Scan"})
        begun.set()
        while case["title"] == "slow" and not stopped():
            time.sleep(0.01)
        if stopped():
            raise RuntimeError("cancelled")
        return answer
    monkeypatch.setattr(fieldlink, "anode_circle", circle)
    study, scan = fieldlink.TubeStudy(None), a_scan()
    study.start(scan, "scan 1", 120.0)
    assert waited(study)["found"] == answer and study.status()["design"] == "scan 1.sc"
    begun.clear()
    study.start({**scan, "title": "slow"}, "scan 1", 120.0)
    begun.wait(5)
    with pytest.raises(ValueError, match="is running"):
        study.start(scan, "scan 1", 120.0)
    assert study.status()["progress"] == {"study": "Scan"}
    study.cancel()
    assert waited(study)["state"] == "cancelled"
    study.start(scan, "scan 1", 120.0, None)
    end = waited(study)
    assert end["state"] == "failed" and end["exists"] and "error" not in end                # the page takes an "error" for a request that failed
    for wrong in ({"kilovolt": 5.0}, {"design": " "}, {"design": "../../x/.y"}, {"case": loadcase.make(a_run(lambda t: 0.0), {"loads": [{"signal": "hotend_heat", "statistic": "pulses"}]})}):
        with pytest.raises(ValueError):
            study.start(**{"case": scan, "design": "scan 1", "kilovolt": 120.0, **wrong})


def test_the_values_go_into_the_tubes_of_a_project(tmp_path, monkeypatch):
    pytest.importorskip("mujoco")
    from embeddyn.mechatronics.gui import document
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    from embeddyn.mechatronics.cli import mechatronics_app
    from typer.testing import CliRunner
    made = CliRunner().invoke(mechatronics_app, ["machine", "new", "CT scanner twin", str(tmp_path / "ct.yaml")])
    assert made.exit_code == 0, made.output
    graph = document.load_graph(tmp_path / "ct.yaml")
    before, values = copy.deepcopy(graph), {"anode": 4148.13, "glow_area": 0.070944, "bearing": 5.8167}
    done = fieldlink.use_values(graph, values)
    assert graph == before and len(done["changed"]) == 2                                   # undo needs the old one whole
    for node in done["graph"]["nodes"]:
        if node["id"] in done["changed"]:
            old = next(n for n in graph["nodes"] if n["id"] == node["id"])["spec"]["options"].get("values") or {}
            assert node["spec"]["options"]["values"] == {**old, **values}
            assert "4148.13" in (tmp_path / node["spec"]["model"].partition(":")[0]).read_text()
    with pytest.raises(ValueError, match="no tube"):
        fieldlink.use_values({**graph, "nodes": []}, values)
    with pytest.raises(ValueError, match="above 0"):
        fieldlink.use_values(graph, {**values, "bearing": 0})


def test_the_load_file_of_the_runs_page(tmp_path, monkeypatch):
    """What the page asks the Lab: the signals, a look, the files, and no file is written over unasked."""
    import urllib.error
    import urllib.request

    from embeddyn.mechatronics.gui.server import serve
    monkeypatch.setenv("EMBEDDYN_RUNS_DIR", str(tmp_path / "runs"))
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "aaaaaa1.json").write_text(json.dumps({"id": "aaaaaa1", "started": "2026-12-01", "names": ["x.p"], "units": {"x.p": "W"}, "seconds": 2.0, "name": ""}))
    np.savez(tmp_path / "runs" / "aaaaaa1.npz", rows=np.array([[0.0, 5.0], [1.0, 5.0], [2.0, 5.0]]))
    server = serve(port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(**body):
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/runs", json.dumps({"id": "aaaaaa1", **body}).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as error:
            return json.load(error)
    try:
        assert ask(do="signals")["names"] == ["x.p"]
        mapping = {"window": 1, "loads": [{"signal": "x.p", "statistic": "energy", "target": {"body": "block"}}]}
        seen = ask(do="loadcase", mapping=mapping)
        assert seen["windows"] == 2 and seen["loads"][0]["total"] == pytest.approx(10)
        path = str(tmp_path / "a.load.json")
        assert len(ask(do="loadcase-save", mapping=mapping, path=path)["saved"]) == 2
        assert ask(do="loadcase-save", mapping=mapping, path=path) == {"exists": ["a.load.json", "a.load.csv"]}
        assert "saved" in ask(do="loadcase-save", mapping=mapping, path=path, replace=True)
        assert loadcase.read(tmp_path / "a.load.json")["hash"] == seen["hash"]
        assert "a .json in a folder" in ask(do="loadcase-save", mapping=mapping, path="a.json")["error"]
        assert "no signal" in ask(do="loadcase", mapping={"loads": [{"signal": "gone"}]})["error"]
        assert ask(do="tube")["state"] == "idle"
        assert "name" in ask(do="tube-start", signal="x.p", design="", kilovolt=120)["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_the_ct_takes_the_values_of_the_fit():
    names = {v["name"] for v in machines.ct()["values"]}
    assert {"anode", "glow_area", "bearing"} <= names


def test_the_solver_with_the_graphics_card_goes_first(tmp_path, monkeypatch):
    monkeypatch.delenv("SOLIDCRAFT_CFD_SOLVE", raising=False)
    monkeypatch.setattr(mechanical, "home", lambda: tmp_path)
    plain, card = (tmp_path / folder / "release" / f"cfd-solve{mechanical.EXE}" for folder in ("companion/cfd-solvers-rs/target", "target-gpu"))
    for path in (plain, card):
        path.parent.mkdir(parents=True)
        path.write_text("")
        assert mechanical.solver() == str(path)


def test_a_run_of_the_lab_is_found_by_name_id_or_as_the_latest(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_RUNS_DIR", str(tmp_path))
    for run, day, name in (("aaaaaa1", "2026-12-01", "good"), ("bbbbbb2", "2026-12-02", "")):
        (tmp_path / f"{run}.json").write_text(json.dumps({"id": run, "started": day, "names": ["p"], "units": {"p": "W"}, "name": name}))
        np.savez(tmp_path / f"{run}.npz", rows=np.array([[0.0, 1.0], [1.0, 1.0]]))
    assert [loadcase.read_run(r)["id"] for r in ("latest", "good", "aaaaaa1")] == ["bbbbbb2", "aaaaaa1", "aaaaaa1"]
    with pytest.raises(LookupError):
        loadcase.read_run("gone")


def test_a_load_case_from_the_command_line(tmp_path):
    pytest.importorskip("mujoco")
    from typer.testing import CliRunner

    from embeddyn.mechatronics.cli import mechatronics_app
    (tmp_path / "run.csv").write_text("time,hotend_heat\n" + "".join(f"{k / 10},40\n" for k in range(101)))
    (tmp_path / "map.yaml").write_text("window: 2\nloads:\n- {signal: hotend_heat, statistic: energy, target: {body: block}, quantity: power_w}\n")
    done = CliRunner().invoke(mechatronics_app, ["loadcase", str(tmp_path / "run.csv"), str(tmp_path / "map.yaml"), str(tmp_path / "case.json")])
    assert done.exit_code == 0 and "energy 400" in done.output and "5 windows" in done.output, done.output
    assert loadcase.read(tmp_path / "case.json")["table"]["hotend_heat_energy"] == pytest.approx([80] * 5)
    made = CliRunner().invoke(mechatronics_app, ["machine", "new", "3-D printer with Klipper", str(tmp_path / "p.yaml"), "--set", "quick=1"], env={"EMBEDDYN_PARTS_DIR": str(tmp_path / "parts")})
    assert made.exit_code == 0, made.output                      # its name begins with a digit
