"""The Lab's Debug probe and FPGA loader workspaces: finding the two GUIs, starting them, /api/probe and /api/loader."""
from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import programmers

ROOT = Path(__file__).resolve().parents[2]


def _tree(path, tool, built=True):
    path.mkdir(parents=True)
    (path / "package.json").write_text('{"version": "9.9.9"}')
    if built:
        for name in (tool.server, tool.page):
            (path / name).parent.mkdir(parents=True, exist_ok=True)
            (path / name).write_text("")
    return path


@pytest.mark.parametrize("tool", list(programmers.TOOLS.values()))
def test_home_and_missing_follow_the_environment(tool, tmp_path, monkeypatch):
    tree = _tree(tmp_path / "gui", tool, built=False)
    monkeypatch.setenv(tool.home_variable, str(tree))
    monkeypatch.setattr(programmers, "node_version", lambda: "")
    assert tool().home() == tree.resolve()
    assert tool().missing(tree) == ["node", "server build", "page build"]
    monkeypatch.setattr(programmers, "node_version", lambda: "v18.2.0")
    assert tool().missing(tree)[0] == "node 20 or newer (found v18.2.0)"
    monkeypatch.setattr(programmers, "node_version", lambda: "v24.1.0")
    assert tool().missing(_tree(tmp_path / "built", tool)) == []


def test_links_carry_only_the_known_choices():
    probe = programmers.OpenOcdStudio()
    assert probe.url is None and probe.link(target="stm32f4x.cfg") is None
    probe.port = 4711
    assert probe.url == "http://127.0.0.1:4711/?ws=ws%3A%2F%2F127.0.0.1%3A4711&embed=1"
    assert probe.link(target="stm32f4x.cfg", part="x", interface="") == probe.url + "&target=stm32f4x.cfg"
    loader = programmers.FpgaLoaderCenter()
    loader.port = 4712
    assert loader.link(part="xc7a35", cable="digilent", target="x") == "http://127.0.0.1:4712/?embed=1&part=xc7a35&cable=digilent"


@pytest.mark.skipif(os.name == "nt", reason="the stand-in program is a shell script")
def test_the_tools_are_looked_up(tmp_path, monkeypatch):
    fake = tmp_path / "openFPGALoader"
    fake.write_text("#!/bin/sh\necho openFPGALoader v9.9\n")
    fake.chmod(0o755)
    monkeypatch.setenv("OPENFPGALOADER_EXECUTABLE", str(fake))
    assert programmers.FpgaLoaderCenter().executable() == {"path": str(fake), "version": "openFPGALoader v9.9"}
    monkeypatch.setenv("OPENOCD_BIN", str(fake))
    assert programmers.OpenOcdStudio().executable()["path"] == str(fake)
    monkeypatch.setenv("OPENOCD_SCRIPTS", str(tmp_path / "tcl"))
    studio = programmers.OpenOcdStudio()
    studio.port, studio.embedders = 4711, ["http://127.0.0.1:1"]
    env = studio.environment(tmp_path)
    assert env["OPENOCD_GUI_TCL_ROOT"] == str(tmp_path / "tcl") and env["OPENOCD_GUI_EMBED_ORIGINS"] == "http://127.0.0.1:1"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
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


@pytest.mark.parametrize("key", ["probe", "loader"])
def test_api_in_the_lab_without_a_build(key, lab, tmp_path, monkeypatch):
    tool = programmers.TOOLS[key]
    monkeypatch.setenv(tool.home_variable, str(_tree(tmp_path / "gui", tool, built=False)))
    monkeypatch.setattr(programmers, "node_version", lambda: "v24.0.0")
    status, info = _call(lab, f"/api/{key}?refresh=1")
    assert status == 200 and info["available"] and not info["running"] and info["key"] == key
    assert info["missing"] == ["server build", "page build"]
    status, error = _call(lab, f"/api/{key}/start", {})
    assert status == 400 and "npm ci && npm run build" in error["error"]
    status, stopped = _call(lab, f"/api/{key}/stop", {})
    assert status == 200 and stopped["stopped"] is False


def _built(tool):
    home = tool().home()
    return home is not None and not tool().missing(home)


@pytest.mark.parametrize("key,choice,expected", [
    ("probe", {"target": "stm32f4x.cfg", "nonsense": "1"}, "&target=stm32f4x.cfg"),
    ("loader", {"part": "xc7a35", "nonsense": "1"}, "&part=xc7a35"),
])
def test_the_real_gui_starts_and_allows_only_the_lab_to_frame_it(key, choice, expected, lab):
    if not _built(programmers.TOOLS[key]):
        pytest.skip(f"needs a built GUI ({programmers.TOOLS[key].home_variable}) and node")
    try:
        status, result = _call(lab, f"/api/{key}/start", {"choice": choice})
        assert status == 200, result
        assert result["running"] and result["link"] == result["url"] + expected
        with urllib.request.urlopen(result["link"], timeout=10) as response:
            policy = response.headers["Content-Security-Policy"]
            assert response.headers.get("X-Frame-Options") is None
            assert b'<div id="root">' in response.read()
        port = lab.rsplit(":", 1)[1]
        assert f"frame-ancestors http://127.0.0.1:{port} http://localhost:{port}" in policy
        with urllib.request.urlopen(result["url"].split("?")[0] + "api/health", timeout=10) as response:
            assert response.status == 200
    finally:
        status, stopped = _call(lab, f"/api/{key}/stop", {})
        assert stopped["running"] is False


def test_the_page_has_the_workspaces():
    from embeddyn.mechatronics.gui.server import STATIC
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for key in ("probe", "loader"):
        assert f'data-ws="{key}"' in page and f'id="ws-{key}"' in page and f'id="{key}-frame"' in page
        assert f"'{key}'" in (STATIC / "studio.js").read_text(encoding="utf-8")
    assert "/programmers.js" in page
