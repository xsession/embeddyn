"""Quieter blowers (embeddyn/mechatronics/fans/): the study, its search, the process that runs it. The flow solver is played here."""
from __future__ import annotations

import json
import math
import stat
import sys
import time

import numpy as np
import pytest

from embeddyn.mechatronics import fans
from embeddyn.mechatronics.fans import search
from embeddyn.mechatronics.gui import fan as gui

needs_tool = pytest.mark.skipif(fans.tool() is None, reason="SolidCraft's fan model is not built")

# Plays `cfd-solve batch`: a wider tongue gap is quieter, down to 4 mm.
SOLVER = r'''#!%s
import json, pathlib, sys, time
if sys.argv[1] == "cards":
    print(json.dumps([{"name": "Slow", "kind": "integrated", "speeds": {"a": 3.0}}, {"name": "Fast", "kind": "discrete", "speeds": {"a": 900.0}}])); sys.exit()
here = pathlib.Path(sys.argv[2])
plan = json.loads((here / "plan.json").read_text())
design = {v["id"]: v["design"] for v in plan["variants"]}
(here / "stop").unlink(missing_ok=True)
for r in plan["runs"]:
    out, d = here / "runs" / r["name"], design[r["variant"]]
    if (out / "manifest.json").exists() or (here / "runs" / (r["name"] + ".failed")).exists():
        continue
    out.mkdir(parents=True, exist_ok=True)
    if d["blades"] == 65:
        out.rmdir(); (here / "runs" / (r["name"] + ".failed")).write_text("it blew up"); continue
    if d["blades"] == 64:
        (out / "progress.json").write_text(json.dumps({"step": 25, "steps": 100, "wall_s": 10.0}))
        for _ in range(600):
            if (here / "stop").exists():
                (here / "stop").unlink(); sys.exit()
            time.sleep(0.05)
    dba, q = 40.0 + (d["tongue_gap"] - 4.0) ** 2 - 4.0, 1.3e-3 * r["settings"]["rpm"] / 4000
    mics = ["above the inlet", "user"]
    (out / "fan_report.json").write_text(json.dumps({"true_sound_speed": r["settings"]["noise"], "valid_up_to_hz": 6700.0, "mass_balance": {"relative": 0.001},
        "planes": [{"name": n, "flow_m3_per_s": f, "flow_first_half_m3_per_s": f, "flow_second_half_m3_per_s": f, "static_pressure_pa": 5.0} for n, f in (("outlet", q / 2), ("side outlet", q / 2), ("upper inlet", q))],
        "rotor": {"shaft_power_w": 0.45, "torque_n_m": 1e-3, "blade_tones": [{"microphone": m, "harmonics": [{"frequency_hz": 4400.0, "level_db": 20.0}]} for m in mics]},
        "a_weighted_halves_db": [[dba - 0.2, dba + 0.2] for _ in mics],
        "microphones": [{"name": m, "a_weighted_db": dba, "spectrum": {"frequency_hz": [100.0, 4400.0], "level_db": [10.0, 20.0]}, "bands": []} for m in mics]}))
    (out / "manifest.json").write_text(json.dumps({"execution_completed": True}))
''' % sys.executable


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_FANS_DIR", str(tmp_path / "fans"))
    program = tmp_path / "cfd-solve"
    program.write_text(SOLVER)
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("SOLIDCRAFT_CFD_SOLVE", str(program))
    yield tmp_path / "fans"
    for name in fans.names():
        fans.stop(fans.path_of(name))


def wait(path, until, seconds=40.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if until():
            return
        time.sleep(0.1)
    raise AssertionError((path / "worker.log").read_text()[-800:] + (path / "worker.json").read_text())


# -- the search ---------------------------------------------------------------------------------------------------------------------------
def test_the_process_learns_a_curve_and_what_it_does_not_know():
    rng = np.random.default_rng(2)
    x = rng.random((24, 2))
    y = 3.0 * (x[:, 0] - 0.6) ** 2 * 4 + 40.0
    p = search.Process(x, y, 0.05, rng)
    mean, sigma = p.at(np.array([[0.6, 0.5], [0.1, 0.5]]))
    assert abs(mean[0] - 40.0) < 0.2 and abs(mean[1] - 43.0) < 0.5
    assert p.lengths[1] > p.lengths[0]                              # the second one does nothing
    far = search.Process(np.full((3, 2), 0.1) + 0.01 * np.arange(6).reshape(3, 2), y[:3], 0.05, rng).at(np.array([[1.0, 1.0], [0.1, 0.1]]))[1]
    assert far[0] > 3 * far[1]


def test_improvement_wants_the_low_and_the_unknown():
    a, b, c = search.improvement(np.array([39.0, 40.0, 40.0]), np.array([0.1, 0.1, 2.0]), 40.0)
    assert a > c > b > 0 and math.isclose(a, 1.0, rel_tol=1e-3)


def test_a_texture_is_deep_enough_to_be_seen_or_not_there():
    assert search.settle("wall_cut", -0.1, 0.25) == 0.0 and search.settle("wall_cut", -0.3, 0.25) == -0.5
    assert search.settle("notch_depth", 0.9, 0.25) == 0.9 and search.settle("tongue_gap", 0.1, 0.25) == 0.1


def test_little_flow_and_much_power_count_as_noise():
    rules = {"least_flow": 0.95, "most_power": 1.1}
    assert search.cost({"louder": -1.0, "flow_share": 0.96, "more_power": 1.0}, rules) == -1.0
    assert math.isclose(search.cost({"louder": -1.0, "flow_share": 0.93, "more_power": 1.2}, rules), -1.0 + 1.0 + 1.0)


# -- a study ------------------------------------------------------------------------------------------------------------------------------
@needs_tool
def test_equal_flow_is_what_counts():
    row = lambda key, dba, flow: {"name": key, "noise": True, "row": {"variant": key, "blockage": {"inlet": 0, "outlet": 0}, "rpm": 4000.0, "fin_loss": 2.0, "cell_mm": 0.25, "noise_dba": [["user", dba, 0.4]],  # noqa: E731
                                                                      "flow_m3_per_h": flow, "shaft_power_w": 0.4, "static_pressure_pa": 1.0, "blade_tones_db": [], "imbalance_percent": 0.0, "drift_percent": 0.0}}
    doc = {"fans": [{"id": "a"}, {"id": "b"}], "run": dict(fans.RUN), "search": {"goal": "user"}}
    b = fans.compare(doc, [row("a", 40.0, 5.0), row("b", 39.0, 4.5)])["fans"]["b"]
    assert math.isclose(b["louder"], -1.0 + 50.0 * math.log10(5.0 / 4.5)) and math.isclose(b["more_power"], (5.0 / 4.5) ** 3)


@needs_tool
def test_every_field_of_the_model_has_a_place_in_the_form():
    design = fans.ask(do="start")["design"]
    assert set(design) == set(fans.FIELDS) and {f[0] for f in fans.FIELDS.values()} == set(fans.GROUPS)


@needs_tool
def test_a_study_is_made_changed_and_kept_apart(home):
    made = gui.do({"do": "create", "name": "one", "start": "legion"})
    assert made["study"]["fans"][0]["id"] == "baseline" and gui.do({"do": "list"})["studies"] == ["one"]
    with pytest.raises(ValueError, match="already"):
        gui.do({"do": "create", "name": "one", "start": "legion"})
    for bad in ("../x", ".x", ""):
        with pytest.raises(ValueError):
            gui.do({"do": "create", "name": bad, "start": "legion"})
    assert gui.do({"do": "change", "name": "one", "fan": "baseline", "changes": {"blades": 60}})["fan"] == "baseline"       # nothing ran yet
    with pytest.raises(ValueError, match="99 blades"):
        gui.do({"do": "change", "name": "one", "fan": "baseline", "changes": {"blades": 200}})
    assert len(gui.do({"do": "singles", "name": "one"})["study"]["fans"]) == len(gui.do({"do": "singles", "name": "one"})["study"]["fans"]) > 10
    queued = gui.do({"do": "queue", "name": "one", "fans": ["baseline", "dents"]})
    assert [r["state"] for r in queued["progress"]["runs"]] == ["waits", "waits"]
    copy = gui.do({"do": "change", "name": "one", "fan": "dents", "changes": {"dent_depth": 0.6}})                         # what waits is not changed either
    assert copy["fan"] == "texture_depth_0_6" and next(f for f in copy["study"]["fans"] if f["id"] == "dents")["design"]["dent_depth"] == 0.4
    assert [r["fan"] for r in gui.do({"do": "unqueue", "name": "one", "fans": ["dents"]})["progress"]["runs"]] == ["baseline"]
    assert not list((home / "one" / "cases").glob("dents*"))
    with pytest.raises(ValueError, match="first fan"):
        gui.do({"do": "remove", "name": "one", "fan": "baseline"})
    files = gui.do({"do": "export", "name": "one", "fan": "grooves"})
    assert (home / "one" / "export" / "grooves.stl").stat().st_size > 10000 and files["script"].endswith(".json")
    with pytest.raises(ValueError):
        gui.do({"do": "settings", "name": "one", "run": {"cell_mm": 5.0}})                                                   # no case, so it is not kept
    assert gui.do({"do": "open", "name": "one"})["study"]["run"]["cell_mm"] == 0.25


@needs_tool
def test_the_search_finds_the_quieter_fan_by_itself(home, tmp_path):
    gui.do({"do": "create", "name": "s", "start": "legion"})
    vary = {"tongue_gap": [2.0, 5.0], "blade_skew": [0.0, 8.0]}
    gui.do({"do": "settings", "name": "s", "search": {"on": True, "runs": 6, "vary": vary}})
    path = home / "s"
    gui.do({"do": "start", "name": "s"})
    wait(path, lambda: not fans.working(path))
    got = gui.do({"do": "results", "name": "s"})
    doc = fans.load(path)
    assert json.loads((path / "worker.json").read_text())["card"] == "Fast" and not json.loads((path / "worker.json").read_text())["error"]
    assert len(doc["fans"]) == 7 and len(got["compare"]["fans"]) == 7
    best = min(doc["fans"], key=lambda f: got["compare"]["fans"][f["id"]]["louder"])
    assert abs(best["design"]["tongue_gap"] - 4.0) < 0.45 and got["compare"]["fans"][best["id"]]["louder"] < -3.6
    sizes = [fans.ask(do="look", design=f["design"])["outer_mm"] for f in doc["fans"]]
    assert all(a <= b + 0.03 for s in sizes for a, b in zip(s, sizes[0]))
    gap = next(e for e in got["effects"] if e["field"] == "tongue_gap")
    assert min(gap["db"]) < -3.0
    page = gui.do({"do": "report", "name": "s"})["text"]
    assert best["name"] in page
    laptop = tmp_path / "laptop.json"
    laptop.write_text(json.dumps({"fans": {}, "left": "x", "right": "x", "numbers": {}}))
    with pytest.raises(ValueError, match="flow"):
        gui.do({"do": "laptop", "name": "s", "fan": best["id"], "file": str(laptop)})
    gui.do({"do": "queue", "name": "s", "fans": [best["id"]], "kind": "flow"})
    gui.do({"do": "start", "name": "s"})
    wait(path, lambda: not fans.working(path))
    gui.do({"do": "laptop", "name": "s", "fan": best["id"], "file": str(laptop)})
    from embeddyn.mechatronics.cooling import read_fans
    fan = read_fans(laptop)[best["id"]]
    assert math.isclose(fan.at(2.0)[0], 1.3e-3) and fan.dba and json.loads(laptop.read_text())["left"] == best["id"]


@needs_tool
def test_a_run_is_stopped_and_a_failure_is_told(home):
    for name, blades in (("halt", 64), ("bad", 65)):
        gui.do({"do": "create", "name": name, "start": "legion"})
        gui.do({"do": "change", "name": name, "fan": "baseline", "changes": {"blades": blades}})
        gui.do({"do": "queue", "name": name, "fans": ["baseline"]})
    path = home / "halt"
    gui.do({"do": "start", "name": "halt"})
    wait(path, lambda: any(r["state"] == "running" for r in fans.progress(path)["runs"]))
    now = gui.do({"do": "status", "name": "halt"})["progress"]
    assert now["working"] and now["runs"][0]["share"] == 0.25 and now["runs"][0]["left_s"] == 30.0
    gui.do({"do": "start", "name": "halt"})                                                                             # a second one does not begin
    gui.do({"do": "stop", "name": "halt"})
    wait(path, lambda: not fans.working(path))
    assert gui.do({"do": "status", "name": "halt"})["progress"]["runs"][0]["state"] == "waits" and not (path / "halt").exists()
    path = home / "bad"
    gui.do({"do": "start", "name": "bad"})
    wait(path, lambda: not fans.working(path))
    run = gui.do({"do": "status", "name": "bad"})["progress"]["runs"][0]
    assert run["state"] == "failed" and run["error"] == "it blew up"
    assert gui.do({"do": "retry", "name": "bad"})["progress"]["runs"][0]["state"] == "waits"
