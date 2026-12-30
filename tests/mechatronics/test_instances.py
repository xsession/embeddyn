"""Several Labs side by side: ports, names and colours of their own, and a list of each other (gui/instances.py)."""
import json
import socket
import threading
import urllib.error
import urllib.request
from pathlib import Path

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


def test_labs_started_at_the_same_instant_get_different_numbers(tmp_path):
    made, gate = [], threading.Barrier(8)

    def start(port):
        gate.wait()
        made.append(instances.Instance(port).register())

    threads = [threading.Thread(target=start, args=(40000 + n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    try:
        assert sorted(lab.number for lab in made) == list(range(1, 9))
        assert len({lab.name for lab in made}) == 8 and len({lab.color for lab in made}) == 8
        assert not (instances.folder() / ".taking-a-number").exists()
    finally:
        for lab in made:
            lab.close()


def test_a_lock_left_by_a_lab_that_died_does_not_stop_the_next(tmp_path):
    import os
    import time
    instances.folder().mkdir(parents=True)
    lock = instances.folder() / ".taking-a-number"
    lock.write_text("")
    os.utime(lock, (time.time() - 60, time.time() - 60))
    lab = instances.Instance(40100).register()
    assert lab.file is not None and lab.file.is_file() and not lock.exists()
    lab.close()


def test_saving_over_a_file_another_lab_wrote_is_asked_first(labs, tmp_path):
    import os
    import shutil
    from pathlib import Path
    project = tmp_path / "motor.yaml"
    shutil.copy(Path(__file__).parents[2] / "examples" / "mechatronics" / "rc-servo-lab.yaml", project)
    for folder in ("bindings", "controllers", "actuators", "models", "firmware"):
        source = Path(__file__).parents[2] / "examples" / "mechatronics" / folder
        if source.is_dir():
            shutil.copytree(source, tmp_path / folder)
    first, second = labs(), labs()
    mine, theirs = _post(first, "/api/open", {"path": str(project)}), _post(second, "/api/open", {"path": str(project)})
    assert _post(second, "/api/save", {"graph": theirs, "path": str(project)})["path"] == str(project)
    os.utime(project, ns=(project.stat().st_atime_ns, project.stat().st_mtime_ns + 5_000_000))     # coarse clocks
    with pytest.raises(urllib.error.HTTPError) as refused:
        _post(first, "/api/save", {"graph": mine, "path": str(project)})
    assert "changed on disk" in json.loads(refused.value.read())["error"]
    assert _post(first, "/api/save", {"graph": mine, "path": str(project), "overwrite": True})["path"] == str(project)
    assert _post(first, "/api/save", {"graph": mine, "path": str(project)})["path"] == str(project)      # its own writing is known


def test_a_lab_notices_that_its_program_was_changed(monkeypatch):
    monkeypatch.setattr(instances, "_seen", [0.0, False])
    monkeypatch.setattr(instances, "LOADED", 4e9)         # unpacked from a ZIP whose dates lie in the future
    monkeypatch.setattr(instances, "_newest", lambda: 4e9)
    assert instances.outdated() is False
    monkeypatch.setattr(instances, "_seen", [0.0, False])
    monkeypatch.setattr(instances, "_newest", lambda: 1.8e9)
    assert instances.outdated() is True


def test_a_window_can_tell_that_its_page_is_old(monkeypatch):
    monkeypatch.setattr(instances, "_pages", [0.0, 0.0])
    page = Path(instances.__file__).with_name("static") / "discs.js"
    assert instances.pages() >= page.stat().st_mtime > 0


def test_it_starts_again_as_it_was_on_the_same_port(monkeypatch):
    import sys
    ran = []
    monkeypatch.setattr(instances.os, "execv", lambda program, words: ran.append(words[1:]))
    for given in (["-m", "embeddyn", "lab", "a.yaml", "--open"], ["-m", "embeddyn", "lab", "a.yaml", "--port", "1"], ["-m", "embeddyn", "lab", "a.yaml", "--port=1"]):
        monkeypatch.setattr(sys, "orig_argv", ["python", *given])
        instances.start_again(8715, {})
    assert ran == [["-m", "embeddyn", "lab", "a.yaml", "--port", "8715"]] * 3
    monkeypatch.setattr(sys, "orig_argv", ["python", "-m", "embeddyn.local.desktop"])
    instances.start_again(5, {})
    assert ran[-1] == ["-m", "embeddyn.local.desktop"]


def test_only_a_lab_that_can_is_asked_to_start_again(labs):
    lab = labs()
    assert _get(lab, "/api/instance")["can_restart"] is False
    with pytest.raises(urllib.error.HTTPError):
        _post(lab, "/api/restart", {})
