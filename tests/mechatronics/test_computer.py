"""The Lab's Computer workspace: finding, building, starting or joining System Monitor, and its page under the Lab's address."""
from __future__ import annotations

import http.client
import json
import os
import sys
import threading
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import computer, provision

# Stands in for the Rust program: answers what the Lab asks, and tells what it was given.
FAKE = '''#!{python}
import http.server, json, socketserver, sys
if sys.argv[1] == "sensors":
    print(json.dumps({{"sensors": [{{"id": "once", "device": "CPU", "name": "Package", "kind": "temperature", "category": "cpu", "value": 50.0, "unit": "C"}}]}})); sys.exit()
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        n = int(self.headers.get("Content-Length") or 0)
        told = {{"method": self.command, "path": self.path, "headers": {{k.lower(): v for k, v in self.headers.items()}}, "body": self.rfile.read(n).decode()}}
        body = json.dumps({{"sensors": [], "version": "9.9.9"}} if self.path == "/api/snapshot" else told).encode()
        self.send_response(418 if self.path == "/teapot" else 200)
        for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(body))), ("X-Frame-Options", "DENY"),
                     ("Content-Security-Policy", "default-src 'self'"), ("Set-Cookie", "a=b"), ("Content-Disposition", "attachment; filename=x")): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    do_POST = do_PUT = do_DELETE = do_GET
class Server(http.server.ThreadingHTTPServer):
    server_bind = socketserver.TCPServer.server_bind      # http.server's own looks up a host name, which can take macOS half a minute
print("fake monitor", flush=True)
Server(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
'''


@pytest.fixture
def fake(tmp_path, monkeypatch):
    path = tmp_path / "fake-monitor"
    path.write_text(FAKE.format(python=sys.executable))
    path.chmod(0o755)
    monkeypatch.setenv("SYSTEM_MONITOR_BIN", str(path))
    monkeypatch.setattr(computer, "running_here", lambda: None)            # not the monitor of whoever runs the tests
    monkeypatch.setattr(computer, "_port", lambda: computer._free_port("127.0.0.1"))
    return path


@pytest.fixture
def lab():
    from http.server import ThreadingHTTPServer
    from embeddyn.mechatronics.gui.server import LabState, make_handler
    state = LabState()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
        connection.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
        answer = connection.getresponse()
        return answer.status, {k.lower(): v for k, v in answer.getheaders()}, answer.read()
    call.state, call.port = state, server.server_address[1]
    yield call
    if state.computer is not None:
        state.computer.stop()
    server.shutdown()
    server.server_close()


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a script")
def test_the_page_comes_from_the_lab_and_only_what_belongs_there_is_handed_on(fake, lab):
    assert lab("GET", "/computer/")[0] == 502                                  # nothing runs yet
    status = json.loads(lab("POST", "/api/computer/start", "{}")[2])
    assert status["running"] and status["mine"] and status["version"] == "9.9.9" and status["url"] == "/computer/"
    assert lab("GET", "/computer")[1]["location"] == "/computer/"

    code, headers, body = lab("PUT", "/computer/api/alerts?a=1", '{"x": 1}', X_System_Monitor="1", Content_Type="application/json",
                              Cookie="embeddyn_lab=secret", Authorization="Bearer secret")
    told = json.loads(body)
    assert code == 200 and (told["method"], told["path"], told["body"]) == ("PUT", "/api/alerts?a=1", '{"x": 1}')
    assert told["headers"]["x-system-monitor"] == "1" and "secret" not in body.decode()
    assert "x-frame-options" not in headers and headers["content-security-policy"] == "default-src 'self'; frame-ancestors 'self'"
    assert "set-cookie" not in headers and headers["content-disposition"].startswith("attachment")
    assert json.loads(lab("GET", "/computer/x")[2])["headers"].get("x-system-monitor") is None      # its own guard stays: the Lab adds nothing
    assert lab("GET", "/computer/teapot")[0] == 418 and json.loads(lab("DELETE", "/computer/api/ai")[2])["method"] == "DELETE"

    for method in ("POST", "PUT", "DELETE"):                                   # another web page
        assert lab(method, "/computer/api/tests/start", "{}", Origin="http://evil.example")[0] == 403
    lab.state.token = "t0ken-of-the-lab"
    assert lab("GET", "/computer/api/snapshot")[0] == 401 and lab("PUT", "/computer/api/alerts", "{}")[0] == 401
    lab.state.token = None

    process = lab.state.computer.process
    assert json.loads(lab("POST", "/api/computer/stop", "{}")[2])["stopped"] and process.poll() is not None
    assert lab("GET", "/computer/")[0] == 502 and lab("PUT", "/api/graph", "{}")[0] == 404


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a script")
def test_one_that_runs_is_joined_and_left_running(fake, monkeypatch):
    first, second = computer.Computer(), computer.Computer()
    try:
        port = first.start() and first.port
        monkeypatch.setattr(computer, "running_here", lambda: port)
        status = second.start()
        assert status["running"] and not status["mine"] and second.port == port and second.process is None
        assert second.stop() is False and first.running() and not second.running()
    finally:
        first.stop()


def test_only_a_monitor_of_the_same_user_is_joined(monkeypatch):
    class Process:
        def __init__(self, name, user, port):
            self.info, self.user, self.port = {"name": name}, user, port

        def username(self):
            return self.user

        def net_connections(self, kind):
            from types import SimpleNamespace as N
            return [N(status=computer.psutil.CONN_LISTEN, laddr=N(port=self.port))]
    me = computer.psutil.Process().username()
    there = [Process("system-monitor", "somebody else", 1), Process("other", me, 2)]
    monkeypatch.setattr(computer.psutil, "process_iter", lambda fields: iter(there))
    monkeypatch.setattr(computer, "_answers", lambda port: {"sensors": []})
    assert computer.running_here() is None
    there.append(Process("system-monitor", me, 3))
    assert computer.running_here() == 3
    monkeypatch.setattr(computer, "_answers", lambda port: None)               # it wants its token
    assert computer.running_here() is None


def test_built_once_and_again_when_the_source_changes(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "Cargo.toml").write_text("[package]")
    monkeypatch.delenv("SYSTEM_MONITOR_BIN", raising=False)
    monkeypatch.setenv("SYSTEM_MONITOR_HOME", str(source))
    monkeypatch.setenv("EMBEDDYN_TOOL_BUILDS", str(tmp_path / "builds"))
    monkeypatch.setattr(computer.shutil, "which", lambda name: None)
    monkeypatch.setattr(provision, "cargo_build", lambda folder, names: [provision.Step("build it", ("cargo", "build", "--release"), folder)])
    assert computer.program() is None and computer.outdated() and computer.missing() == []
    build, keep = computer.steps(source)
    assert "--locked" in build.command and str(tmp_path / "builds" / "computer" / "target") in build.command
    made = tmp_path / "builds" / "computer" / "target" / "release" / computer.EXE
    made.parent.mkdir(parents=True)
    made.write_text("program")
    provision.run(computer.KEY, "x", [keep], [])
    assert Path(computer.program()).read_text() == "program" and not made.exists() and not computer.outdated()
    (source / "main.rs").write_text("new")
    assert computer.outdated()

    def broken(*a):
        raise provision.SetupFailed("no")
    monkeypatch.setattr(provision, "run", broken)
    monkeypatch.setenv("EMBEDDYN_AUTO_SETUP", "1")
    assert computer.Computer().prepare() == computer.program()                 # the one there is still does
    Path(computer.program()).unlink()
    provision.forget_failure(computer.KEY)
    with pytest.raises(provision.SetupFailed):
        computer.Computer().prepare()


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a script")
def test_readings_in_words_for_the_command_line_and_the_assistant(fake, monkeypatch):
    from typer.testing import CliRunner
    from embeddyn.agents.workbench import Workbench
    from embeddyn.mechatronics.cli import mechatronics_app
    assert "Package" in CliRunner().invoke(mechatronics_app, ["computer"]).output
    found = {"sensors": [{"id": "gpu0/t", "device": "V100", "name": "Core", "category": "gpu", "kind": "temperature", "value": 81.0, "unit": "°C", "limit": 85.0},
                         {"id": "cpu/clock", "device": "CPU", "name": "Core 0", "category": "cpu", "kind": "clock", "value": 4000.0, "unit": "MHz"},
                         {"id": "cpu/3", "device": "CPU", "name": "Thread 3 load", "category": "cpu", "kind": "load", "value": 9.0, "unit": "%"},
                         {"id": "gone", "device": "CPU", "name": "Fan", "category": "cpu", "kind": "fan", "value": None}],
             "processes": [{"name": "renode", "cpu": 99.0, "memory": 1, "secret": "x"}]}
    assert [s["name"] for s in computer.digest(found)] == ["Core"] and [s["name"] for s in computer.digest(found, "cpu clock")] == ["Core 0"]
    assert "(limit 85)" in "\n".join(computer.lines(found, "GPU temperature"))
    monkeypatch.setattr(computer, "readings", lambda: found)
    told = Workbench.computer(None, "gpu")
    assert told["sensors"][0]["value"] == 81.0 and told["busiest_programs"] == [{"name": "renode", "cpu": 99.0, "memory": 1}]


@pytest.mark.skipif(not (computer._built().is_file() and os.name == "posix"), reason="System Monitor is not built (open the Computer workspace once)")
def test_the_real_monitor_behind_the_lab(tmp_path, monkeypatch, lab):
    monkeypatch.setenv("SYSTEM_MONITOR_BIN", str(computer._built()))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))                # not the user's history and settings
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(computer, "running_here", lambda: None)
    monkeypatch.setattr(computer, "_port", lambda: computer._free_port("127.0.0.1"))
    assert json.loads(lab("POST", "/api/computer/start", "{}")[2])["running"]
    code, headers, page = lab("GET", "/computer/")
    assert code == 200 and b"app.js" in page and "x-frame-options" not in headers and "frame-ancestors 'self'" in headers["content-security-policy"]
    assert b'src="/' not in page and b'href="/' not in page                    # it works in a folder only while its addresses are relative
    assert lab("GET", "/computer/app.js")[0] == 200
    assert json.loads(lab("GET", "/computer/api/snapshot")[2])["sensors"]
    assert lab("POST", "/computer/api/stats/reset", "")[0] == 403              # its own guard against other pages still works
    assert lab("POST", "/computer/api/stats/reset", "", X_System_Monitor="1")[0] == 200
