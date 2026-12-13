"""The Lab's HDL workspace: finding OpenHDL Designer, its build, starting it and the /api/hdl endpoints."""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.request

import pytest

from embeddyn.mechatronics.gui import hdl


def _tree(path, built=True):
    (path / "apps" / "server").mkdir(parents=True)
    (path / "apps" / "server" / "package.json").write_text("{}")
    (path / "pnpm-workspace.yaml").write_text("packages: []\n")
    (path / "package.json").write_text('{"version": "9.9.9"}')
    if built:
        (path / "apps" / "server" / "dist").mkdir()
        (path / "apps" / "web" / "dist").mkdir(parents=True)
        (path / "apps" / "web" / "dist" / "index.html").write_text("<p>page</p>")
    return path


def _fake_node(tmp_path):
    """A stand-in for node: answers --version, else serves /api/health on OPENHDL_HOST:OPENHDL_PORT."""
    script = tmp_path / "node"
    script.write_text(
        f"#!{sys.executable}\n"
        "import http.server, os, socketserver, sys\n"
        "if '--version' in sys.argv: print('v22.1.0'); sys.exit(0)\n"
        "class H(http.server.BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        body = b'{\"ok\": true}'\n"
        "        self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers()\n"
        "        self.wfile.write(body)\n"
        "    def log_message(self, *a): pass\n"
        "print('serving', os.environ['OPENHDL_DATA'], flush=True)\n"
        "socketserver.TCPServer((os.environ['OPENHDL_HOST'], int(os.environ['OPENHDL_PORT'])), H).serve_forever()\n")
    script.chmod(0o755)
    return str(script)


def test_home_node_and_data_follow_the_environment(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "designer")
    monkeypatch.setenv("OPENHDL_DESIGNER_HOME", str(tree))
    monkeypatch.setenv("OPENHDL_NODE", "/opt/node/bin/node")
    monkeypatch.setenv("OPENHDL_DATA", str(tmp_path / "projects"))
    assert hdl.home() == tree.resolve()
    assert hdl.node() == "/opt/node/bin/node"
    assert hdl.data_dir() == tmp_path / "projects"
    monkeypatch.delenv("OPENHDL_DATA")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    assert hdl.data_dir() == tmp_path / "share" / "embeddyn" / "openhdl"


def test_missing_names_node_and_the_builds(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "designer", built=False)
    monkeypatch.setenv("OPENHDL_NODE", "/nonexistent/node")
    assert hdl.missing(tree) == ["node", "server build", "page build"]
    monkeypatch.setattr(hdl, "node_version", lambda executable=None: "v18.2.0")
    assert hdl.missing(tree)[0] == "node 20 or newer (found v18.2.0)"
    monkeypatch.setattr(hdl, "node_version", lambda executable=None: "v22.0.0")
    (tree / "apps" / "server" / "dist").mkdir()
    (tree / "apps" / "server" / "dist" / "index.js").write_text("")
    assert hdl.missing(tree) == ["page build"]


def test_start_refuses_an_unbuilt_tree(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "designer", built=False)
    monkeypatch.setenv("OPENHDL_DESIGNER_HOME", str(tree))
    monkeypatch.setattr(hdl, "node_version", lambda executable=None: "v22.0.0")
    designer = hdl.HdlDesigner()
    with pytest.raises(RuntimeError, match="pnpm build"):
        designer.start()
    status = designer.status()
    assert status["available"] and status["version"] == "9.9.9" and not status["running"] and status["url"] is None
    assert status["missing"] == ["server build", "page build"]


@pytest.mark.skipif(os.name == "nt", reason="the stand-in node is a script with a shebang")
def test_start_and_stop_a_server(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "designer")
    (tree / "apps" / "server" / "dist" / "index.js").write_text("")
    monkeypatch.setenv("OPENHDL_DESIGNER_HOME", str(tree))
    monkeypatch.setenv("OPENHDL_NODE", _fake_node(tmp_path))
    monkeypatch.setenv("OPENHDL_DATA", str(tmp_path / "projects"))
    designer = hdl.HdlDesigner()
    try:
        status = designer.start(timeout=20)
        assert status["running"] and status["url"].startswith("http://127.0.0.1:") and status["node"] == "v22.1.0"
        assert (tmp_path / "projects").is_dir()
        assert designer.start()["url"] == status["url"]               # already running: the same process
    finally:
        assert designer.stop()
    assert not designer.running() and designer.status()["url"] is None


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _call(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def test_hdl_api_in_the_lab(lab, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENHDL_DESIGNER_HOME", str(_tree(tmp_path / "designer", built=False)))
    monkeypatch.setattr(hdl, "node_version", lambda executable=None: "v22.0.0")
    status, info = _call(lab, "/api/hdl?refresh=1")
    assert status == 200 and info["available"] and info["missing"] == ["server build", "page build"] and not info["running"]
    status, error = _call(lab, "/api/hdl/start", {})
    assert status == 400 and "pnpm build" in error["error"]
    status, stopped = _call(lab, "/api/hdl/stop", {})
    assert status == 200 and stopped["stopped"] is False


def test_the_page_has_the_workspace():
    from embeddyn.mechatronics.gui.server import STATIC
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'data-ws="hdl"' in page and 'id="ws-hdl"' in page and "/hdl.js" in page
    assert "'hdl'" in (STATIC / "studio.js").read_text(encoding="utf-8")
