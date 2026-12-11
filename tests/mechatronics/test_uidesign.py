"""The Lab's UI workspace: finding the designer, starting it with the Lab's token and /api/uidesign."""
from __future__ import annotations

import http.client
import json
import shutil
import threading
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import uidesign

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "externals" / "astro_ui_designer"


def _tree(path, frameable=True):
    (path / "standalone").mkdir(parents=True)
    (path / "standalone" / "index.html").write_text("")
    (path / "launch-designer.mjs").write_text("// ASTRO_UI_DESIGNER_EMBED_ORIGINS\n" if frameable else "")
    (path / "VERSION").write_text("9.9.9\n")
    return path


def test_home_node_and_data_follow_the_environment(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "ui")
    monkeypatch.setenv("ASTRO_UI_DESIGNER_HOME", str(tree))
    monkeypatch.setenv("ASTRO_UI_DESIGNER_NODE", "/opt/node/bin/node")
    monkeypatch.setenv("EMBEDDYN_UI_HOME", str(tmp_path / "data"))
    assert uidesign.home() == tree.resolve()
    assert uidesign.node() == "/opt/node/bin/node"
    assert uidesign.data_dir() == tmp_path / "data"
    assert uidesign.frameable() and not uidesign.frameable(_tree(tmp_path / "old", frameable=False))


def test_missing_names_node(monkeypatch):
    monkeypatch.setattr(uidesign, "node_version", lambda executable=None: "")
    assert uidesign.missing() == ["node"]
    monkeypatch.setattr(uidesign, "node_version", lambda executable=None: "v20.11.0")
    assert uidesign.missing() == ["node 22 or newer (found v20.11.0)"]
    monkeypatch.setattr(uidesign, "node_version", lambda executable=None: "v24.1.0")
    assert uidesign.missing() == []


def test_status_without_a_process(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTRO_UI_DESIGNER_HOME", str(_tree(tmp_path / "ui")))
    status = uidesign.UiDesigner().status(refresh=True)
    assert status["available"] and status["version"] == "9.9.9" and not status["running"] and status["url"] is None
    with pytest.raises(RuntimeError, match="not running"):
        uidesign.UiDesigner().open(tmp_path)


def _real():
    return (REAL / "launch-designer.mjs").is_file() and shutil.which("node") and not uidesign.missing()


@pytest.mark.skipif(not _real(), reason="needs externals/astro_ui_designer and Node 22")
def test_real_designer_starts_locked_and_opens_for_the_lab(tmp_path, monkeypatch):
    monkeypatch.delenv("ASTRO_UI_DESIGNER_HOME", raising=False)
    monkeypatch.setenv("EMBEDDYN_UI_HOME", str(tmp_path / "ui"))
    designer = uidesign.UiDesigner()
    designer.embedders = ["http://127.0.0.1:8765"]
    try:
        status = designer.start()
        assert status["running"] and status["workspace"] == str((tmp_path / "ui").resolve())
        assert designer.token not in " ".join(status["log"])          # the launch link stays out of the log panel

        def get(path):
            connection = http.client.HTTPConnection("127.0.0.1", designer.port, timeout=10)
            connection.request("GET", path)
            return connection.getresponse()

        assert get("/").status == 401                                 # the bare address is locked
        opened = get(f"/?token={designer.token}")
        assert opened.status == 302 and "aud_session_" in opened.getheader("Set-Cookie")
        policy = opened.getheader("Content-Security-Policy")
        if status["frameable"]:
            assert "frame-ancestors 'self' http://127.0.0.1:8765" in policy
            assert opened.getheader("X-Frame-Options") is None
        (tmp_path / "panel").mkdir()
        (tmp_path / "panel" / "index.html").write_text("<h1>Panel</h1>")
        assert designer.open(tmp_path / "panel")["workspace"] == str((tmp_path / "panel").resolve())
        with pytest.raises(FileNotFoundError):
            designer.open(tmp_path / "nothing")
    finally:
        assert designer.stop()
    assert not designer.running()


def test_api_reports_status(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui.server import serve
    monkeypatch.setenv("ASTRO_UI_DESIGNER_HOME", str(_tree(tmp_path / "ui")))
    server = serve(None, "127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/uidesign?refresh=1", timeout=10) as response:
            status = json.loads(response.read())
        assert status["available"] and status["version"] == "9.9.9" and not status["running"]
    finally:
        server.shutdown()
        server.server_close()
