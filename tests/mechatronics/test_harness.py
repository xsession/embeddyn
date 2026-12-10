"""The Lab's Harness workspace: finding RouteCore, starting it, the schematic as a netlist and /api/harness."""
from __future__ import annotations

import json
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import harness
from embeddyn.mechatronics.gui.document import graph_from_raw

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "externals" / "route_core"


def _tree(path, built=True):
    (path / "apps" / "studio" / "server").mkdir(parents=True)
    (path / "apps" / "studio" / "server" / "main.mjs").write_text("")
    (path / "package.json").write_text('{"version": "9.9.9"}')
    if built:
        (path / "packages" / "harness-editor-core" / "dist").mkdir(parents=True)
        (path / "packages" / "harness-editor-core" / "dist" / "index.js").write_text("")
        (path / "apps" / "studio" / "public" / "js").mkdir(parents=True)
        (path / "apps" / "studio" / "public" / "js" / "main.js").write_text("")
    return path


def _graph():
    import yaml
    folder = ROOT / "examples" / "mechatronics"
    raw = yaml.safe_load((folder / "dc-motor.yaml").read_text(encoding="utf-8"))
    return graph_from_raw(raw, folder)


def test_home_node_and_data_follow_the_environment(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "rc")
    monkeypatch.setenv("ROUTECORE_STUDIO_HOME", str(tree))
    monkeypatch.setenv("ROUTECORE_NODE", "/opt/node/bin/node")
    monkeypatch.setenv("ROUTECORE_HOME", str(tmp_path / "data"))
    assert harness.home() == tree.resolve()
    assert harness.node() == "/opt/node/bin/node"
    assert harness.data_dir() == tmp_path / "data"
    monkeypatch.delenv("ROUTECORE_HOME")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    assert harness.data_dir() == tmp_path / "share" / "embeddyn" / "routecore"


def test_missing_names_node_and_the_compiled_files(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "rc", built=False)
    monkeypatch.setattr(harness, "node_version", lambda executable=None: "")
    assert harness.missing(tree) == ["node", "editor core build", "page build"]
    monkeypatch.setattr(harness, "node_version", lambda executable=None: "v22.4.1")
    assert harness.missing(tree)[0] == "node 22.5 or newer (found v22.4.1)"
    monkeypatch.setattr(harness, "node_version", lambda executable=None: "v24.1.0")
    assert harness.missing(_tree(tmp_path / "built")) == []


def test_the_schematic_becomes_a_netlist():
    graph = _graph()
    description = harness.netlist(graph)
    assert description["name"] == "dc-motor-speed-control"
    by_id = {c["id"]: c for c in description["components"]}
    assert set(by_id) == {"firmware", "electrical", "mechanical"} and by_id["firmware"]["kind"] == "device"
    pins = {p["function"]: p for p in by_id["firmware"]["pins"]}
    assert pins["firmware.pwm_duty"]["side"] == "east" and pins["firmware.pwm_duty"]["class"] == "signal-output"
    assert pins["firmware.measured_velocity"]["side"] == "west"
    assert pins["firmware.measured_velocity"]["class"] == "signal-input"
    known = {(c["id"], p["id"]) for c in description["components"] for p in c["pins"]}
    wires = description["wires"]
    assert len(wires) == 4 == len(graph["wires"])
    assert all((w["from"]["component"], w["from"]["pin"]) in known and (w["to"]["component"], w["to"]["pin"]) in known
               for w in wires)
    assert ("firmware", "electrical") in {(w["from"]["component"], w["to"]["component"]) for w in wires}


def test_an_empty_schematic_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTECORE_STUDIO_HOME", str(_tree(tmp_path / "rc")))
    (tmp_path / "rc" / "scripts").mkdir()
    (tmp_path / "rc" / "scripts" / "import-netlist.mjs").write_text("")
    with pytest.raises(ValueError, match="no parts"):
        harness.HarnessStudio().export({"name": "empty", "nodes": [], "wires": []})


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


def test_harness_api_in_the_lab(lab, tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTECORE_STUDIO_HOME", str(_tree(tmp_path / "rc", built=False)))
    monkeypatch.setattr(harness, "node_version", lambda executable=None: "v24.0.0")
    status, info = _call(lab, "/api/harness?refresh=1")
    assert status == 200 and info["available"] and not info["running"]
    assert info["missing"] == ["editor core build", "page build"]
    status, error = _call(lab, "/api/harness/start", {})
    assert status == 400 and "npm run build" in error["error"]
    status, stopped = _call(lab, "/api/harness/stop", {})
    assert status == 200 and stopped["stopped"] is False


def _real_node():
    node = harness.node()
    version = tuple(int(n) for n in __import__("re").findall(r"\d+", harness.node_version(node))[:2]) if node else ()
    return node if version >= harness.NODE_MINIMUM else None


@pytest.mark.skipif(not (REAL / harness.IMPORTER).is_file() or not shutil.which("node"),
                    reason="needs the route_core submodule and node")
def test_the_real_studio_opens_the_schematic_and_allows_only_the_lab_to_frame_it(lab, tmp_path, monkeypatch):
    if _real_node() is None:
        pytest.skip("node 22.5 or newer is needed")
    monkeypatch.delenv("ROUTECORE_STUDIO_HOME", raising=False)
    monkeypatch.setenv("ROUTECORE_HOME", str(tmp_path / "data"))
    graph = _graph()
    try:
        status, result = _call(lab, "/api/harness/export", {"graph": graph})
        assert status == 200, result
        assert result["components"] == 3 and result["wires"] == 4 and result["running"]
        assert result["file"].endswith("dc-motor-speed-control.routecore") and result["project"] == "dc-motor-speed-control" and result["warnings"] == []
        with urllib.request.urlopen(result["url"], timeout=10) as response:
            policy = response.headers["Content-Security-Policy"]
            assert response.headers.get("X-Frame-Options") is None
        port = lab.rsplit(":", 1)[1]
        assert f"frame-ancestors http://127.0.0.1:{port} http://localhost:{port};" in policy
        with urllib.request.urlopen(result["url"] + "api/project/document", timeout=10) as response:
            document = json.loads(response.read())["document"]
        assert set(document["componentOrder"]) == {"firmware", "electrical", "mechanical"} and len(document["wireOrder"]) == 4
        status, again = _call(lab, "/api/harness/export", {"graph": graph})      # the harness work is not overwritten
        assert status == 200 and again["exists"] is True
        status, again = _call(lab, "/api/harness/export", {"graph": graph, "replace": True})
        assert status == 200 and again["running"] and again["components"] == 3
    finally:
        _call(lab, "/api/harness/stop", {})


def test_the_page_has_the_workspace():
    from embeddyn.mechatronics.gui.server import STATIC
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'data-ws="harness"' in page and 'id="ws-harness"' in page and "/harness.js" in page
    assert "'harness'" in (STATIC / "studio.js").read_text(encoding="utf-8")
