"""The Hardware workspace (gui/hardware.py): a real part in the place of a simulated one, the table of its names, arming a run."""
from __future__ import annotations

import socket
import threading
import time
from types import SimpleNamespace

import pytest

from embeddyn.mechatronics.gui import hardware
from embeddyn.mechatronics.gui.document import graph_from_raw, raw_from_graph
from embeddyn.mechatronics.gui.parts import instantiate_part, part_library
from embeddyn.mechatronics.gui.session import RunSession
from embeddyn.mechatronics.hil.names import NamesError


def project(tmp_path):
    return graph_from_raw({"name": "m", "step_seconds": 0.005, "duration_seconds": 30,
                           "signals": {"u": {"domain": "electrical", "unit": "V", "initial": 6.0}, "w": {"domain": "mechanical", "unit": "rad/s", "initial": 0.0}},
                           "instances": {"motor": {"domain": "mechanical", "model": "embeddyn.mechatronics.plants:DCMotorRL",
                                                   "options": {"backend": "python", "inputs": {"supply": "u"}, "outputs": {"torque": "w"}}}}}, tmp_path)


def test_the_library_has_the_real_parts(tmp_path):
    parts = {p["id"]: p for p in part_library() if p["category"] == "Real hardware"}
    assert set(parts) == {"real_board", "real_chip", "real_serial", "real_can"}
    made = instantiate_part("real_can", "bus1", tmp_path, {})
    assert {p["name"]: p["signal"] for p in made["node"]["ports"] if p.get("kind") == "event"} == {"event:rx": "can", "event:tx": "can"}
    assert hardware.real(made["node"]) == "can"


def test_a_real_part_takes_the_place_of_a_simulated_one_and_goes_again(tmp_path):
    graph = project(tmp_path)
    before = raw_from_graph(graph)["instances"]
    real, notes = hardware.swap(graph, "motor", "tcp://127.0.0.1:1")
    node = next(n for n in real["nodes"] if n["id"] == "motor")
    settings = node["spec"]["options"]["parameters"]
    assert (settings["gives"], settings["takes"]) == ("w [rad/s]", "u [V]")
    assert {(p["name"], p["direction"], p["signal"]) for p in node["ports"] if p["signal"]} == {("u", "in", "u"), ("w", "out", "w")}
    assert "range u" in notes[0]
    with pytest.raises(ValueError, match="already"):
        hardware.swap(real, "motor")
    assert raw_from_graph(hardware.back(real, "motor"))["instances"] == before
    with pytest.raises(ValueError, match="did not take"):
        hardware.back(graph, "motor")


def test_the_table_and_the_lines_are_the_same():
    gives, takes = "speed [rpm] = tm.speed", "duty [%] 0..100 safe 5 slew 20 = pwm 9, angle"
    table = hardware.rows(gives, takes)
    assert table["takes"][0] == {"name": "duty", "unit": "%", "where": "pwm 9", "low": 0, "high": 100, "safe": 5, "slew": 20} and table["takes"][1]["low"] is None
    assert hardware.text(table) == {"gives": gives, "takes": takes}
    assert "9a" in hardware.rows("9a", "")["wrong"][0]
    for row, says in (({"name": "a", "low": 0}, "both ends"), ({"name": "a", "low": "x", "high": 1}, "no number"), ({"name": ""}, "letter")):
        with pytest.raises(NamesError, match=says):
            hardware.text({"takes": [row]})


def test_only_a_person_lets_a_run_drive_hardware(tmp_path):
    real, _ = hardware.swap(project(tmp_path), "motor")
    real["nodes"][0]["spec"]["options"]["parameters"]["arm"] = "at once"
    assert hardware.by_hand(real)["nodes"][0]["spec"]["options"]["parameters"]["arm"] == "by hand"
    assert real["nodes"][0]["spec"]["options"]["parameters"]["arm"] == "at once"


def test_arming_in_a_run(tmp_path):
    server, got = socket.create_server(("127.0.0.1", 0)), []

    def board() -> None:
        link, _ = server.accept()
        link.settimeout(0.005)
        with link:
            while True:
                try:
                    link.sendall(b"w=3.5\n")
                    if not (piece := link.recv(4096)):
                        return
                    got.append(piece)
                except TimeoutError:
                    pass
                except OSError:
                    return
    threading.Thread(target=board, daemon=True).start()
    real, _ = hardware.swap(project(tmp_path), "motor", f"tcp://127.0.0.1:{server.getsockname()[1]}")
    next(n for n in real["nodes"] if n["id"] == "motor")["spec"]["options"]["parameters"]["takes"] = "u [V] 0..5 safe 0"
    session = RunSession(real)
    state = SimpleNamespace(latest_session=lambda: session)
    with pytest.raises(LookupError, match="press Run"):
        hardware.look(state, {"do": "arm", "part": "motor"})
    session.start()
    try:
        until = time.monotonic() + 10
        while not (session.status == "running" and session.rows) and time.monotonic() < until:
            time.sleep(0.02)
        time.sleep(0.2)
        assert set(b"".join(got).split()) == {b"u=0"}
        told = hardware.look(state, {"do": "arm", "part": "motor"})
        assert told["parts"]["motor"]["state"] == "armed"
        time.sleep(0.2)
        assert got[-1].split()[-1] == b"u=5"                 # 6 V were asked for
        told = hardware.look(state, {"do": "disarm"})
        assert told["parts"]["motor"]["state"] == "disarmed" and told["parts"]["motor"]["gives"] == {"w": 3.5}
    finally:
        session.stop()
        session.join(5)
        server.close()
    assert session.error is None and hardware.look(state, {"do": "state"})["parts"] == {}
    assert session.rows[-1][1 + session.names.index("w")] == 3.5
