"""What the Monitor plots (embeddyn/mechatronics/gui/traces.py): streaming, thinning, measurements and triggers."""
import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
import pytest

from embeddyn.local.models import TelemetryPoint
from embeddyn.local.store import LocalStore
from embeddyn.mechatronics.gui import traces


@pytest.fixture
def store(tmp_path):
    return LocalStore(tmp_path)


def session(store):
    return store.create_session(target="test", command=["test"])


def add(store, sid, channel, times, values, kind="analog"):
    store.append_telemetry(sid, [TelemetryPoint(timestamp=t, channel=channel, value=v, kind=kind) for t, v in zip(times, values)])


def test_the_channels_with_their_newest_value(store):
    sid, other = session(store), session(store)
    add(store, sid, "temp", [1, 3, 2], [10.0, 30.0, 20.0])
    add(store, sid, "led", [1], [True], "logic")
    add(store, sid, "state", [5], ["IDLE"])
    add(store, other, "alien", [1], [1])
    found = {c["channel"]: c for c in traces.channels(store, sid)["channels"]}
    assert set(found) == {"temp", "led", "state"}
    assert found["temp"]["value"] == 30 and found["temp"]["points"] == 3 and found["temp"]["last"] == 3
    assert found["state"]["text"] and found["state"]["value"] == "IDLE" and found["led"]["kind"] == "logic"


def test_only_what_is_new_comes(store):
    sid, other = session(store), session(store)
    add(store, sid, "a", [1, 2], [1.0, 2.0])
    first = traces.newer(store, sid, 0)
    assert first["traces"]["a"]["v"] == [1, 2] and not first["more"]
    add(store, other, "a", [3], [99.0])
    add(store, sid, "a", range(3, 13), [math.inf, *range(4, 13)])
    second = traces.newer(store, sid, first["last"], limit=4)
    assert second["traces"]["a"]["v"] == [4, 5, 6, 7] and second["more"]           # neither the other session nor infinity
    third = traces.newer(store, sid, second["last"])
    assert third["traces"]["a"]["v"] == [8, 9, 10, 11, 12] and not third["more"]
    assert traces.newer(store, sid, third["last"])["traces"] == {}


def test_no_point_is_lost_or_doubled_between_the_first_picture_and_the_stream(store):
    sid = session(store)
    add(store, sid, "a", [1, 2], [1.0, 2.0])
    start = traces.channels(store, sid)
    add(store, sid, "a", [2.0005, 3], [3.0, 4.0])                                   # comes while the page still loads
    shown = traces.view(store, sid, ["a"], 0, 2.001, upto=start["last"])["traces"]["a"]["v"]
    assert shown + traces.newer(store, sid, start["last"])["traces"]["a"]["v"] == [1, 2, 3, 4]


def test_a_long_record_keeps_its_spikes(store):
    sid = session(store)
    t, v = np.arange(20000) / 1000, np.sin(np.arange(20000) / 50)
    v[12345], v[12346] = 40, -40
    add(store, sid, "a", t.tolist(), v.tolist())
    found = traces.view(store, sid, ["a"], 0, 20, pieces=100)["traces"]["a"]
    assert found["thinned"] and found["points"] == 20000 and len(found["t"]) <= 204
    assert found["t"] == sorted(found["t"])
    assert found["t"][found["v"].index(40)] == pytest.approx(12.345)               # at its own time
    close = traces.view(store, sid, ["a", "none"], 5.0005, 5.0035)["traces"]
    assert close["a"]["t"] == pytest.approx([5.0, 5.001, 5.002, 5.003, 5.004]) and close["a"]["points"] == 3
    assert close["none"]["t"] == []
    with pytest.raises(ValueError):
        traces.view(store, sid, ["a"], 2, 2)


def test_measurements_use_every_point(store):
    sid = session(store)
    add(store, sid, "a", [0, 1, 2, 3, 4], [1.0, -1.0, 3.0, 5.0, 100.0])
    found = traces.measure(store, sid, ["a", "none"], 3.5, 0.5)["channels"]         # the cursors in any order
    a = found["a"]
    assert (a["points"], a["min"], a["max"], a["mean"], a["rate"]) == (3, -1, 5, pytest.approx(7 / 3), 1)
    assert a["rms"] == pytest.approx(math.sqrt(35 / 3)) and (a["a"], a["b"]) == (1, 5)   # the values that hold there
    assert found["none"]["points"] == 0 and found["none"]["a"] is None


def test_crossings():
    t = np.arange(8.0)
    v = np.array([0, 2, 0, 2, 2, 0, 0, 2.0])
    assert traces.crossings(t, v, 1, "rising").tolist() == [0.5, 2.5, 6.5]
    assert traces.crossings(t, v, 1, "falling").tolist() == [1.5, 4.5]
    assert traces.crossings(t, v, 1, "either").tolist() == [0.5, 1.5, 2.5, 4.5, 6.5]
    noisy = np.array([0, 1.1, 0.9, 1.1, 0.9, 1.1, 0, 1.1])
    assert len(traces.crossings(t, noisy, 1, "rising")) == 4
    assert len(traces.crossings(t, noisy, 1, "rising", 0.5)) == 2
    assert len(traces.crossings(t, np.ones(8), 1, "rising")) == 0                   # it never was below
    with pytest.raises(ValueError):
        traces.crossings(t, v, 1, "up")


def test_a_logic_signal_changes_at_its_point(store):
    sid = session(store)
    add(store, sid, "led", [1, 2, 3], [False, True, False], "logic")
    assert traces.triggers(store, sid, "led", 0.5)["times"] == [2]
    assert traces.triggers(store, sid, "led", 0.5, "either")["times"] == [2, 3]


def test_triggers_found_in_pieces_are_those_of_the_whole_record(store):
    sid = session(store)
    rng = np.random.default_rng(4)
    t = np.arange(3000) / 100
    v = np.sin(2 * np.pi * 1.3 * t) + rng.normal(0, 0.15, len(t))
    after, previous, pieces = 0, None, []
    for start in range(0, 3000, 37):
        add(store, sid, "a", t[start:start + 37].tolist(), v[start:start + 37].tolist())
        found = traces.triggers(store, sid, "a", 0.3, "rising", 0.5, 0.1, after, previous)
        pieces += found["times"]
        after, previous = found["last"], pieces[-1] if pieces else None
    whole = traces.triggers(store, sid, "a", 0.3, "rising", 0.5, 0.1)
    assert pieces == pytest.approx(whole["times"]) and whole["count"] == 38
    few = traces.triggers(store, sid, "a", 0.3, "rising", 0.5, 0.1, limit=5)
    assert few["count"] == 38 and few["times"] == whole["times"][-5:]
    assert traces.triggers(store, sid, "a", 0.3, "rising", 0.5, hold=5)["count"] == 6
    assert traces.triggers(store, sid, "none", 0)["times"] == []


def test_csv_has_every_point_and_quotes(store):
    sid = session(store)
    add(store, sid, "a,b", [1.5], [2.0])
    add(store, sid, "text", [1.0], ['say "x"'])
    assert list(traces.csv_lines(store, sid, ["a,b", "text"], 0, 9)) == ["time,channel,value", '1.0,text,"say ""x"""', '1.5,"a,b",2.0']


def test_following_a_long_record_stays_quick(store):
    sid = session(store)
    n = 200_000
    add(store, sid, "a", (np.arange(n) / 1000).tolist(), np.sin(np.arange(n) / 100).tolist())
    last = traces.newer(store, sid, n - 1)["last"]
    start = time.perf_counter()
    for _ in range(20):
        traces.newer(store, sid, last)
    assert (time.perf_counter() - start) / 20 < 0.05


def test_the_lab_serves_them(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path))
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/api/studio/sessions/"
    try:
        def get(path, **query):
            with urllib.request.urlopen(f"{base}{path}?{urllib.parse.urlencode(query, doseq=True)}", timeout=60) as response:
                return response.read()
        get_json = lambda *a, **k: json.loads(get(*a, **k))
        with urllib.request.urlopen(base.rstrip("/"), timeout=60):
            pass
        store = LocalStore(tmp_path)
        sid = session(store)
        add(store, sid, "a", [1, 2, 3], [0.0, 2.0, 0.0])
        assert get_json(f"{sid}/telemetry/channels")["channels"][0]["channel"] == "a"
        assert get_json(f"{sid}/telemetry/newer", after=0)["traces"]["a"]["v"] == [0, 2, 0]
        assert get_json(f"{sid}/telemetry/view", channel="a", since=0, until=9)["traces"]["a"]["t"] == [1, 2, 3]
        assert get_json(f"{sid}/telemetry/measure", channel="a", since=0, until=9)["channels"]["a"]["max"] == 2
        assert get_json(f"{sid}/telemetry/triggers", channel="a", level=1)["times"] == [1.5]
        assert get(f"{sid}/telemetry/csv", channel="a", since=0, until=1) == b"time,channel,value\n1.0,a,0.0\n"
        for path, query, code in ((f"{sid}/telemetry/view", {"channel": "a", "since": 3, "until": 1}, 400),
                                  (f"{sid}/telemetry/triggers", {"channel": "a", "level": 1, "slope": "up"}, 400),
                                  (f"{sid}/telemetry/none", {"since": 0, "until": 1}, 404), ("nobody/telemetry/channels", {}, 404)):
            with pytest.raises(urllib.error.HTTPError) as error:
                get(path, **query)
            assert error.value.code == code
    finally:
        server.shutdown()


def test_the_page_has_what_the_module_uses():
    import re
    from pathlib import Path
    static = Path(traces.__file__).parent / "static"
    html, code = (static / "index.html").read_text(encoding="utf-8"), (static / "monitor.js").read_text(encoding="utf-8")
    used = set(re.findall(r"\$\('([\w-]+)'\)", code)) | {"trigMode", "trigLevel", "trigSlope", "trigHyst", "trigPre", "filterExpression", "filterPipeline"}
    assert not {name for name in used if f'id="{name}"' not in html}
