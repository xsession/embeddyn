"""State machines (externals/chsm): drawings as parts, what a run of the Lab tells the editor, the States workspace."""
from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics import statechart
from embeddyn.mechatronics.gui.document import graph_from_raw
from embeddyn.mechatronics.gui.parts import instantiate_part, state_machine_part
from embeddyn.mechatronics.gui.session import RunSession

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "mechatronics"
OVEN = EXAMPLES / "statecharts" / "oven.html"
pytestmark = pytest.mark.skipif(statechart.home() is None, reason="externals/chsm is not checked out")
MAKE = next((tool for tool in ("make", "mingw32-make", "gmake") if shutil.which(tool)), None)


def _wait(what, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = what()
        if found:
            return found
        time.sleep(0.02)
    raise AssertionError("waited too long")


def _graph(with_firmware=False):
    path = EXAMPLES / "oven-states-l476.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not with_firmware:
        del raw["instances"]["mcu"]
        raw["metadata"].pop("gui")
        raw["signals"] = {k: v for k, v in raw["signals"].items() if not k.startswith("mcu.")}
        raw["metrics"] = {}
    return graph_from_raw(raw, path.parent, path)


def test_missing_says_how_to_get_it(monkeypatch, tmp_path):
    monkeypatch.setattr(statechart, "SUBMODULE", tmp_path)
    monkeypatch.setenv("CHSM_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "path", [])
    for name in [n for n in sys.modules if n == "chsm" or n.startswith("chsm.")]:
        monkeypatch.delitem(sys.modules, name)
    assert statechart.home() is None
    with pytest.raises(statechart.Missing, match="git submodule update --init externals/chsm"):
        statechart.library()


def test_a_drawing_is_a_plant():
    from embeddyn.mechatronics.adapters.python_model import load_plant_class
    oven = load_plant_class("statecharts/oven.html", EXAMPLES)
    assert oven.inputs == ("BAKE", "DOOR_CLOSE", "DOOR_OPEN", "STOP", "TICK", "TOAST")
    assert oven.outputs == ("state", "in_closed", "in_off", "in_heating", "in_toasting", "in_baking", "in_door_open", "left", "heater", "lamp", "beeps")
    with pytest.raises(ValueError, match="has no signal 'TOCK'"):
        oven(tick="TOCK")
    plant = oven(tick="TICK", period=0.01)
    plant.advance(0, 0.005, {})
    out = plant.output(0.005, [], {})
    assert out["state"] == 0 and out["in_off"] == out["in_closed"] == 1 and out["in_heating"] == 0
    plant.advance(0.005, 0.105, {"TOAST": 1.0})
    assert plant.output(0, [], {})["in_heating"] == 1 and plant.output(0, [], {})["left"] == 90       # ten ticks
    plant.advance(0.105, 0.11, {"TOAST": 1.0, "DOOR_OPEN": 1.0})                                      # held: no second TOAST
    assert plant.output(0, [], {})["in_door_open"] == plant.output(0, [], {})["lamp"] == 1
    lines = [text for _, _, text in plant.pop_events()]
    assert lines[:2] == ["@oven - - off", "@oven off TOAST toasting"] and lines[-2:] == ["@oven toasting DOOR_OPEN door_open", "@oven door_open TICK door_open"]


def test_a_guard_and_a_variable_without_c_are_inputs(tmp_path):
    chsm = statechart.library()
    sys.path.insert(0, str(statechart.home() / "tests"))
    try:
        from machines import build
    finally:
        sys.path.pop(0)
    model = build({"a": ("", []), "b": ("", []), "*": ("", [])}, [("*", "a", ""), ("a", "b", "GO [ready()]"), ("b", "a", "GO [hot()]")],
                  {"hot": "return self->degrees > 50;"}, "int degrees = 20;")
    chsm.drawing.write(tmp_path / "m.html", model)
    from embeddyn.mechatronics.statechart.plant import plant_class
    plant = plant_class(tmp_path / "m.html")()
    assert plant.inputs == ("GO", "ready", "degrees")

    def go(**u):
        plant.advance(0, 1, {"GO": 1.0, **u})
        plant.advance(1, 2, {"GO": 0.0, **u})
        return plant.output(2, [], {})["state"]
    assert [go(ready=0), go(ready=1), go(degrees=40), go(degrees=60)] == [0, 1, 1, 0]


def test_the_part_on_the_schematic():
    made = instantiate_part(state_machine_part(OVEN), "oven1", EXAMPLES)
    node = made["node"]
    assert node["spec"]["model"] == "statecharts/oven.html"
    assert node["spec"]["options"]["events"] == {"trace": "oven1.trace"} and made["signals"]["oven1.trace"]["kind"] == "event"
    ports = {p["name"]: p for p in node["ports"]}
    assert ports["heater"]["signal"] == "oven1.heater" and ports["TOAST"]["signal"] is None and "uart:trace" in ports


@pytest.fixture
def service(tmp_path, monkeypatch):
    from embeddyn.mechatronics.statechart.live import make_service
    monkeypatch.setenv("EMBEDDYN_STATES_HOME", str(tmp_path / "states"))
    runs = []
    made = make_service(lambda: runs[-1] if runs else None, [EXAMPLES / "statecharts"])
    heard = []

    def listen():
        for batch in made.events():
            heard.extend(m for m in batch if m["type"] != "status")
            if made.closed:
                return
    made.closed = False
    threading.Thread(target=listen, daemon=True).start()
    yield made, runs, heard
    made.closed = True
    made.close()


def test_the_editor_hears_a_run(service):
    """The trace of a drawing that runs as a part, in the time of the simulation; the next run begins anew."""
    made, runs, heard = service
    made.call("live_start", {"source": "run"})
    for turn in (1, 2):
        runs.append(RunSession(_graph(), mock=False, realtime=False, duration=2.5).start())
        _wait(lambda: runs[-1].finished)
        assert runs[-1].status == "done", runs[-1].log[-3:]
        _wait(lambda: [m["type"] for m in heard].count("reset") == turn and heard[-1].get("t", 0) > 2.4)
    again = heard[max(i for i, m in enumerate(heard) if m["type"] == "reset"):]
    moves = [(int(m["t"] * 20) / 20, m["from"], m["signal"], m["to"]) for m in again if m["type"] == "move" and m["from"] != m["to"]]
    assert moves == [(0.0, "-", "-", "off"), (0.5, "off", "TOAST", "toasting"), (1.5, "toasting", "TICK", "off"), (2.0, "off", "BAKE", "baking")]
    assert made.call("live_send", {"text": "@oven STOP"}) == {"sent": False}                 # no UART in this run


def test_the_states_workspace(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui.server import serve
    monkeypatch.setenv("EMBEDDYN_STATES_HOME", str(tmp_path / "states"))
    monkeypatch.chdir(tmp_path)
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        def ask(method, path, body=None):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            connection.request(method, path, json.dumps(body) if body is not None else None, {"Content-Type": "application/json"})
            answer = connection.getresponse()
            return answer.status, answer.read()
        status, page = ask("GET", "/chsm/")
        assert status == 200 and b"main.js" in page
        assert ask("GET", "/chsm/modules/trail.js")[0] == 200 and ask("GET", "/chsm/../server.py")[0] == 404
        status, found = ask("POST", "/chsm/api/open", {"path": str(OVEN)})
        assert status == 200 and json.loads(found)["name"] == "oven"
        assert ask("POST", "/chsm/api/open", {"path": "/etc/passwd"})[0] == 400                # outside of the folders
        assert list(json.loads(ask("POST", "/chsm/api/live_sources", {})[1])["sources"])[:2] == ["run", "run-memory"]
        status, made = ask("POST", "/api/states/part", {"path": str(OVEN), "id": "oven1", "root": str(EXAMPLES)})
        assert status == 200 and json.loads(made)["node"]["spec"]["model"] == "statecharts/oven.html"
    finally:
        server.shutdown()
        server.server_close()


def test_the_states_editor_browses_the_project_folder_and_home(tmp_path, monkeypatch):
    """Open and Save As reach drawings beside the open project and in the home folder, nothing else."""
    from embeddyn.mechatronics.gui.server import serve
    home, project = tmp_path / "home", tmp_path / "project"
    (home / "drawings").mkdir(parents=True)
    project.mkdir()
    shutil.copy(EXAMPLES / "rc-servo-lab.yaml", project / "lab.yaml")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("EMBEDDYN_STATES_HOME", str(tmp_path / "states"))
    monkeypatch.chdir(home)
    server = serve(project / "lab.yaml", "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        def listing(path):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            connection.request("POST", "/chsm/api/list", json.dumps({"path": path}), {"Content-Type": "application/json"})
            answer = connection.getresponse()
            return answer.status, json.loads(answer.read() or b"{}")
        status, found = listing(str(project))
        assert status == 200 and Path(found["path"]) == project.resolve()
        status, found = listing(str(home))
        assert status == 200 and "drawings" in found["folders"]
        assert listing("/etc")[0] == 400                                         # still only these folders
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not os.environ.get("RENODE_BIN") or not shutil.which("arm-none-eabi-gcc") or MAKE is None,
                    reason="needs RENODE_BIN, arm-none-eabi-gcc and make")
def test_firmware_does_what_the_drawing_says(service):
    """Generated C on an emulated STM32L476 beside its drawing: the same movements; its state read out of its memory;
    and an event that is sent to it."""
    made, runs, heard = service
    # make recipes run under sh: backslashes in paths would be eaten as escapes
    subprocess.run([MAKE, "-C", str(EXAMPLES / "statecharts" / "oven-l476"),
                    f"PYTHON={Path(sys.executable).as_posix()}", f"CHSM_HOME={Path(statechart.home()).as_posix()}"],
                   check=True, capture_output=True)
    made.call("live_start", {"source": "run-memory", "options": {"variable": "oven"}})
    session = RunSession(_graph(with_firmware=True), mock=False, realtime=False, duration=12).start()
    runs.append(session)
    _wait(lambda: session.finished or (session.rows and session.rows[-1][0] > 10.7), 100)
    session.uart_write("mcu.console", "@oven BAKE\n")
    _wait(lambda: session.finished, 100)
    assert session.status == "done", session.log[-3:]

    def moves(topic):
        words = [(e["time_seconds"], *e["payload"].split()[1:4]) for e in session.events if e["topic"] == topic]
        return [(t, *w) for t, *w in words if w[0] != w[2]]
    chip, drawing = moves("mcu.console"), moves("model.trace")
    assert len(drawing) == 13 and [m[1:] for m in chip] == [*(m[1:] for m in drawing), ("off", "BAKE", "baking")]
    assert all(abs(a[0] - b[0]) < 0.02 for a, b in zip(chip, drawing))
    names = ["off", "toasting", "baking", "door_open"]
    assert [names[m["value"]] for m in heard if m["type"] == "value"] == [m[3] for m in chip]
