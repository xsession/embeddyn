"""Several Labs side by side: ports, names and colours of their own, and a list of each other (gui/instances.py)."""
import json
import socket
import threading
import urllib.request

import pytest

from embeddyn.mechatronics.gui import instances
from embeddyn.mechatronics.gui.server import serve


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))


def _get(server, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}{path}", timeout=30) as response:
        return json.loads(response.read())


def _post(server, path, body):
    request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


@pytest.fixture
def labs():
    started = []

    def start(**options):
        server = serve(None, "127.0.0.1", 0, **options)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)
        return server

    yield start
    for server in started:
        server.lab_state.stop_all()
        server.shutdown()
        server.server_close()


def test_each_lab_gets_a_number_a_name_and_a_colour_of_its_own(labs):
    first, second, third = labs(), labs(), labs(name="Servo rig")
    cards = [_get(server, "/api/instance") for server in (first, second, third)]
    assert [card["number"] for card in cards] == [1, 2, 3]
    assert [card["name"] for card in cards] == ["Lab", "Lab 2", "Servo rig"]
    assert len({card["color"] for card in cards}) == 3
    assert [card["port"] for card in cards] == [server.server_address[1] for server in (first, second, third)]


def test_a_lab_lists_the_others_with_their_projects(labs):
    first, second = labs(), labs()
    _post(second, "/api/instance/project", {"project": "/work/arm.yaml"})
    others = _get(first, "/api/instance")["others"]
    assert [(o["name"], o["port"], o["project"]) for o in others] == [("Lab 2", second.server_address[1], "/work/arm.yaml")]
    assert others[0]["url"] == f"http://127.0.0.1:{second.server_address[1]}/"
    assert [o["name"] for o in _get(second, "/api/instance")["others"]] == ["Lab"]


def test_a_stopped_lab_leaves_the_list_and_its_number_is_free_again(labs):
    first, second = labs(), labs()
    second.lab_state.stop_all()
    assert _get(first, "/api/instance")["others"] == []
    assert _get(labs(), "/api/instance")["number"] == 2


def test_the_card_of_a_lab_that_died_is_removed(labs):
    first = labs()
    folder = instances.folder()
    (folder / "999999999-1.json").write_text(json.dumps({"pid": 999999999, "port": 1, "number": 2, "name": "gone"}))
    (folder / "junk.json").write_text("not json")
    assert _get(first, "/api/instance")["others"] == []
    assert sorted(file.name for file in folder.glob("*.json")) == [first.lab_state.instance.file.name]


def test_two_labs_with_the_same_name_are_told_apart(labs):
    labs(name="Bench")
    assert _get(labs(name="Bench"), "/api/instance")["name"] == "Bench (2)"


def test_the_next_free_port_is_taken_when_the_usual_one_is_busy():
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        assert instances.free_port("127.0.0.1", port) not in (port, 0)
    assert instances.free_port("127.0.0.1", port) == port


def test_the_page_has_what_opens_a_workspace_in_its_own_window(labs):
    server = labs()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    page = urllib.request.urlopen(base + "/", timeout=30).read().decode()
    assert '<script type="module" src="/windows.js"></script>' in page
    script = urllib.request.urlopen(base + "/windows.js", timeout=30).read().decode()
    for needed in ("export function detach", "export function collect", "api('instance')", "window of"):
        assert needed in script
    store = urllib.request.urlopen(base + "/store.js", timeout=30).read().decode()
    assert "export const detachedWs" in store and "window.opener?.embeddynLab" in store
