"""The Lab's run history (embeddyn/mechatronics/gui/runs.py): what is kept of a run, and how two are compared."""
import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics.gui import runs
from embeddyn.mechatronics.gui.document import load_graph
from embeddyn.mechatronics.gui.runs import RunHistory, difference, thin
from embeddyn.mechatronics.gui.server import serve
from embeddyn.mechatronics.gui.session import RunSession

LAB = Path(__file__).resolve().parents[2] / "examples/mechatronics/rc-servo-lab.yaml"


def run(history, change=None, duration=0.05):
    graph = load_graph(LAB)
    if change:
        change(graph)
    session = RunSession(graph, duration=duration)
    session.history = history
    session.start().join(60)
    assert session.status == "done", session.error
    return session


def test_a_run_is_kept_whole(tmp_path):
    history = RunHistory(tmp_path / "runs")
    session = run(history)
    record, = history.listing()["runs"]
    assert record["id"] == session.id and record["status"] == "done" and record["rows"] == len(session.rows)
    kept = history.rows(session.id)
    assert np.array_equal(kept, np.array(session.rows, dtype=float), equal_nan=True)
    assert history.csv(session.id) == session.csv()
    full = history.get(session.id)
    assert full["versions"]["embeddyn"] and "gui" not in full["project"].get("metadata", {})
    table = history.table(session.id)
    assert table["names"] == session.names and table["rows"] == session.rows and table["every"] == 1


def test_two_equal_runs_and_one_with_another_load(tmp_path):
    history = RunHistory(tmp_path)
    first, second = run(history), run(history)
    result = history.compare(first.id, second.id)
    assert all(s["same"] for s in result["signals"]) and not result["project"] and not result["files"] and not result["settings"]

    def heavier(graph):
        graph["step_seconds"] *= 2                         # other times of the samples too
        graph["signals"]["load.value"]["initial"] = 0.05
        load = next(n for n in graph["nodes"] if n["id"] == "load")
        load["settings"]["value"] = 0.05
        load["x"] += 50                                    # only drawn elsewhere
    third = run(history, heavier)
    result = history.compare(first.id, third.id)
    changed = {c["what"] for c in result["project"]}
    assert "step_seconds" in changed and "signals.load.value.initial" in changed and not any("layout" in c for c in changed)
    assert any(c["what"] == "sliders and switches.load.value" for c in result["settings"])
    assert any(s["name"] == "load.value" and not s["same"] for s in result["signals"])
    shares = [s["share"] for s in result["signals"] if s["share"] is not None]
    assert shares == sorted(shares, reverse=True)
    curves = history.curves(first.id, third.id, "load.value")
    assert len(curves["a"]["t"]) == len(first.rows) and curves["b"]["v"]


def test_how_far_two_curves_are_apart():
    t = np.linspace(0, 1, 101)
    found = difference(t, np.zeros(101), t, np.where(t >= 0.5, 2.0, 0.0))
    assert found["max"] == 2 and found["share"] == 1 and found["first"] == pytest.approx(0.5) and not found["same"]
    coarse = np.linspace(0, 1, 11)
    assert difference(t, 3 * t, coarse, 3 * coarse)["same"]                      # a line between the samples
    held = difference(t, np.floor(t * 10 + 1e-9), coarse, np.round(coarse * 10), steps=True)
    assert held["same"]                                                         # a level holds until the next sample
    assert difference(t, t, t + 5, t)["max"] is None                            # never at the same time
    assert difference(t, np.full(101, np.nan), t, t)["max"] is None
    assert difference(t, np.full(101, 5.0), t, np.full(101, 5.5))["share"] == pytest.approx(0.5 / 5.5)
    spike = np.zeros(100_000)
    spike[70_001] = 9
    less = thin(np.arange(100_000.0), spike)
    assert len(less["t"]) <= runs.POINTS and max(less["v"]) == 9


def test_files_are_compared_by_what_is_in_them(tmp_path):
    (tmp_path / "fw.elf").write_bytes(b"one")
    project = {"instances": {"mcu": {"options": {"firmware": "fw.elf", "backend": "renode", "list": [".", "../none"]}}}}
    before = runs.used_files(project, tmp_path)
    assert list(before) == ["fw.elf"]
    (tmp_path / "fw.elf").write_bytes(b"two")
    assert runs.changes(before, runs.used_files(project, tmp_path))[0]["what"] == "fw.elf"


def fake(history, number, **more):
    record = {"id": f"{number:012x}", "started": f"2026-01-01T00:{number // 60:02}:{number % 60:02}+00:00", "title": "p", "path": "", "names": [], **more}
    history.place.mkdir(exist_ok=True)
    history._write(record)
    np.savez_compressed(history.place / f"{record['id']}.npz", rows=np.zeros((1, 1)))
    return record["id"]


def test_old_runs_go_but_not_those_with_a_name(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "KEEP", 5)
    history = RunHistory(tmp_path / "runs")
    ids = [fake(history, n) for n in range(10)]
    history.change(ids[0], name=" before the filter ")
    history.change(ids[1], reference=True)
    history._tidy()
    left = {r["id"]: r for r in history.listing()["runs"]}
    assert set(left) == {ids[0], ids[1], *ids[5:]} and left[ids[0]]["name"] == "before the filter"
    history.change(ids[9], reference=True)                                       # one reference for a project
    assert [r["id"] for r in history.listing()["runs"] if r["reference"]] == [ids[9]]
    other = fake(history, 20, title="q")
    history.change(other, reference=True)
    assert sum(r["reference"] for r in history.listing()["runs"] if r.get("reference")) == 2
    history.delete(ids[9])
    assert not (tmp_path / "runs" / f"{ids[9]}.npz").exists()
    for wrong in (ids[9], "../secret", "", "x"):
        with pytest.raises(LookupError):
            history.rows(wrong)


def test_a_run_goes_on_when_it_cannot_be_kept(tmp_path):
    (tmp_path / "taken").write_text("a file")
    session = run(RunHistory(tmp_path / "taken"))
    assert any("not kept" in line for line in session.log)


def test_the_lab_keeps_and_compares(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_RUNS_DIR", str(tmp_path / "runs"))
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/api/"

    def ask(path, body=None):
        request = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())
    try:
        ids = []
        for _ in range(2):
            ids.append(ask("run", {"graph": load_graph(LAB), "duration": 0.05})["session"])
            while ask(f"session?session={ids[-1]}")["status"] not in ("done", "error"):
                pass
            assert ask("runs")["runs"][0]["id"] == ids[-1]
        assert all(s["same"] for s in ask("runs", {"do": "compare", "a": ids[0], "b": ids[1]})["signals"])
        assert ask("runs", {"do": "change", "id": ids[0], "reference": True})["runs"][1]["reference"]
        with urllib.request.urlopen(base + f"runs/csv?id={ids[0]}", timeout=30) as response:
            assert response.read().startswith(b"time,")
        assert len(ask("runs", {"do": "delete", "id": ids[0]})["runs"]) == 1
        with pytest.raises(urllib.error.HTTPError):
            ask("runs", {"do": "rows", "id": ids[0]})
    finally:
        server.shutdown()


def test_it_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("EMBEDDYN_RUNS_DIR", "off")
    assert RunHistory().place is None and RunHistory().listing()["runs"] == []
    assert os.environ["EMBEDDYN_RUNS_DIR"] == "off"


def test_a_run_knows_its_subsystems(tmp_path):
    history = RunHistory(tmp_path)

    def in_groups(graph, load=0.02):
        ids = [n["id"] for n in graph["nodes"]]
        graph["view"] = {"groups": [{"id": "g1", "label": "hand", "path": "arm/hand", "members": ["load"]},
                                    {"id": "g2", "label": "rest", "path": "arm", "members": [i for i in ids if i != "load"]}]}
        graph["signals"]["load.value"]["initial"] = load
        graph["extra"]["metrics"] = {"push": {"type": "stats", "signal": "load.value"}}
    first, second = run(history, in_groups), run(history, lambda g: (in_groups(g, 0.05), g.update(step_seconds=g["step_seconds"] * 2)))
    result = history.compare(first.id, second.id)
    signals = {s["name"]: s["where"] for s in result["signals"]}
    assert signals["load.value"][0] == "arm/hand" and "arm" in signals["load.value"]          # made in the hand, taken by the rest
    assert all(at and at[0] in ("arm", "arm/hand") for at in signals.values())
    changed = {c["what"]: c["where"] for c in result["project"]}
    assert changed["signals.load.value.initial"][0] == "arm/hand" and changed["step_seconds"] is None
    assert {m["name"]: m["where"][0] for m in result["metrics"]}["push.peak"] == "arm/hand"
    # a metric written after the runs is worked out for both
    late = {"late": {"type": "stats", "signal": "load.value"}, "broken": {"type": "stats", "signal": "nowhere"}}
    names = {m["name"]: m for m in history.compare(first.id, second.id, late)["metrics"]}
    assert names["late.mean"]["a"] is not None and names["late.mean"]["where"][0] == "arm/hand" and not any(n.startswith("broken") for n in names)
    found = history.evaluate(first.id, late)
    assert found["late"]["figures"]["peak"] == first.metrics["push.peak"] and "nowhere" in found["broken"]["error"]


def test_a_run_of_an_older_lab_says_that_it_does_not_know(tmp_path):
    history = RunHistory(tmp_path)
    ids = [run(history).id for _ in range(2)]
    for one in ids:
        record = history.get(one)
        record.pop("places"), record.pop("seen")
        history._write(record)
    assert all(s["where"] is None for s in history.compare(*ids)["signals"])
