"""The Bench workspace: pyontrust as a child process of the Lab, and its measurements in the run history."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

import numpy as np
import pytest

from embeddyn.mechatronics.gui import testbench
from embeddyn.mechatronics.gui.server import serve

GRAPH = {"name": "board", "nodes": [], "root": ".", "signals": {"supply_ma": {}}}


@pytest.fixture
def place(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_BENCH_DIR", str(tmp_path / "bench"))
    monkeypatch.setenv("EMBEDDYN_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("PYONTRUST_DATA_DIR", str(tmp_path / "station"))      # the bench writes an audit trail and run records: not into the user's
    return tmp_path / "bench"


def result(place, name="sleep_20260101T000000Z", **meta):
    folder = place / "artifacts" / name
    folder.mkdir(parents=True)
    (folder / "power_trace.csv").write_text("t_s,current_a,voltage_v,power_w\n" + "".join(f"{i / 10},{0.002 * i},3.3,{0.0066 * i}\n" for i in range(11)))
    (folder / "meta.json").write_text(json.dumps({"test": {"name": "sleep"}, **meta}))
    (folder / "summary.json").write_text(json.dumps({"duration_s": 1.0, "samples": 11, "avg_current_a": 0.01}))
    (folder / "verdict.json").write_text(json.dumps({"verdict": "PASS"}))
    return name


@pytest.mark.parametrize("text, names, units, last", [
    ("t_s,current_a\n0,1\n0.5,2\n", ["current_a"], {"current_a": "A"}, [0.5, 2]),
    ("Model;SDS1104\nZeit;Kanal 1 (V);Kanal 2 [mA]\n0;1,5;2\n0,25;2,5;3\n", ["Kanal 1 (V)", "Kanal 2 [mA]"], {"Kanal 1 (V)": "V", "Kanal 2 [mA]": "mA"}, [0.25, 2.5, 3]),
    ("0\t1\n1\t2\n", ["column 2"], {"column 2": ""}, [1, 2]),
])
def test_tables_of_other_instruments(text, names, units, last):
    table = testbench.read_table(text)
    assert (table["names"], table["units"], table["rows"][-1].tolist()) == (names, units, last)


@pytest.mark.parametrize("text", ["", "hello\nworld", "t,v\n1,2\n0,3\n"])
def test_what_is_no_measurement_is_refused(text):
    with pytest.raises(ValueError):
        testbench.read_table(text)


def test_columns_get_the_names_of_the_project():
    table = testbench.read_table("t_s,current_a,voltage_v\n0,1,3\n1,2,3\n2,3,3\n")
    out = testbench.arrange(table, {"current_a": {"as": "supply_ma", "factor": 1000, "unit": "mA"}, "voltage_v": {"as": ""}}, start=1)
    assert out["names"] == ["supply_ma"] and out["units"] == {"supply_ma": "mA"}
    assert out["rows"].tolist() == [[0, 2000], [1, 3000]]
    with pytest.raises(ValueError, match="two columns"):
        testbench.arrange(table, {"current_a": {"as": "x"}, "voltage_v": {"as": "x"}})


def test_measurements_are_listed_and_only_those(place):
    name = result(place, simulated=["power_meter"])
    (place / "artifacts" / "empty").mkdir()
    (listed,) = testbench.measurements()
    assert (listed["id"], listed["name"], listed["verdict"], listed["simulated"]) == (name, "sleep", "PASS", True)
    assert "not measured" in testbench.measurement(name)["note"]
    for bad in ("..", "../runs", "", "none", f"{name}/.."):
        with pytest.raises(LookupError):
            testbench.measurement(bad)


def test_a_bench_that_does_not_answer_yet_is_starting(monkeypatch):
    bench = testbench.TestBench()
    monkeypatch.setattr(testbench, "modules", lambda: ([], []))
    monkeypatch.setattr(bench, "_alive", lambda: True)
    assert (bench.status()["running"], bench.status()["starting"], bench.status()["url"]) == (False, True, None)


@pytest.fixture
def lab(place):
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.lab_state.stop_all()
    server.server_close()


def call(url, body=None, **headers):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.loads(response.read())


def test_a_measurement_becomes_a_run_of_the_project(lab, place):
    name = result(place)
    found = call(f"{lab}/api/bench/measured", {"id": name})
    assert found["names"] == ["current_a", "voltage_v", "power_w"] and found["rows"] == 11 and "PASS" in found["note"]
    signals = {"current_a": {"as": "supply_ma", "factor": 1000, "unit": "mA"}, "voltage_v": {"as": ""}, "power_w": {"as": ""}}
    kept = call(f"{lab}/api/bench/measured", {"id": name, "graph": GRAPH, "signals": signals})
    (run,) = [r for r in kept["runs"] if r["id"] == kept["run"]]
    assert run["status"] == "measured" and run["measured"] == f"bench: {name}" and run["seconds"] == 1
    again = call(f"{lab}/api/bench/measured", {"csv": "t,supply_ma\n0,0\n1,20\n", "name": "scope.csv", "graph": GRAPH, "signals": {}})
    assert again["run"] != kept["run"] and len(again["runs"]) == 2
    with pytest.raises(urllib.error.HTTPError) as refused:
        call(f"{lab}/api/bench/measured", {"csv": "nothing"})
    assert refused.value.code == 400


@pytest.mark.skipif(testbench.home() is None, reason="externals/pyontrust is not checked out")
def test_the_bench_runs_a_profile_and_the_lab_takes_its_result(lab, place):
    pytest.importorskip("flask")
    status = call(f"{lab}/api/bench/start", {})
    try:
        assert status["running"] and status["missing"] == []
        bench = status["url"].rstrip("/")
        with urllib.request.urlopen(f"{bench}/hil/", timeout=10) as page:
            assert lab in page.headers["Content-Security-Policy"]
        for headers in ({"Origin": "https://example.com"}, {"Host": "example.com"}, {"Sec-Fetch-Site": "cross-site"}):
            with pytest.raises(urllib.error.HTTPError) as refused:
                call(f"{bench}/hil/api/start", {"profile": "x"}, **headers)
            assert refused.value.code == 403
        profile = place / "data" / "profiles" / "short.json"
        profile.write_text(json.dumps({"name": "short", "instruments": {"power_meter": {"type": "simulated"}},
                                       "limits": {"steps": {"a": {"max_current_a": {"max": 10}}}}, "steps": [{"name": "a", "duration_s": 0.3}]}))
        assert "data/profiles/short.json" in json.dumps(call(f"{bench}/hil/api/profiles"))
        call(f"{bench}/hil/api/start", {"profile": "data/profiles/short.json"})
        until = time.monotonic() + 30
        while (state := call(f"{bench}/hil/api/status"))["state"] == "running" and time.monotonic() < until:
            time.sleep(0.05)
        assert state["state"] == "finished", state
        (listed,) = call(f"{lab}/api/bench")["measurements"]
        assert (listed["name"], listed["verdict"], listed["simulated"]) == ("short", "PASS", True)
        assert np.isfinite(testbench.measurement(listed["id"])["rows"]).all()
    finally:
        assert call(f"{lab}/api/bench/stop", {})["stopped"]
    assert not call(f"{lab}/api/bench")["running"]
