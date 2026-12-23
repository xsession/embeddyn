"""The Lab's Mechanical workspace: finding SolidCraft, the designs folder, the headless CLI and /api/mechanical."""
from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import mechanical

ROOT = Path(__file__).resolve().parents[2]


def _tree(path, built=True):
    (path / "apps" / "solidcraft-cli").mkdir(parents=True)
    (path / "Cargo.toml").write_text('[workspace.package]\nversion = "9.8.7"\n')
    if built:
        (path / "target" / "release").mkdir(parents=True)
        for name in ("solidcraft", "solidcraft-cli"):
            (path / "target" / "release" / f"{name}{mechanical.EXE}").write_text("")
    return path


def test_home_programs_and_data_follow_the_environment(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "sc")
    for name in ("SOLIDCRAFT_APP", "SOLIDCRAFT_CLI", "SOLIDCRAFT_CFD_SOLVE", "EMBEDDYN_MECHANICAL_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SOLIDCRAFT_HOME", str(tree))
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    assert mechanical.home() == tree.resolve()
    assert mechanical.version() == "9.8.7"
    assert mechanical.app() == str(tree.resolve() / "target" / "release" / f"solidcraft{mechanical.EXE}")
    assert mechanical.cli().endswith(f"solidcraft-cli{mechanical.EXE}")
    assert mechanical.solver() is None                       # the companion is a separate build
    monkeypatch.setenv("SOLIDCRAFT_CLI", str(tmp_path / "missing"))
    assert mechanical.cli() is None                          # a named file that is not there is not replaced silently
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    assert mechanical.data_dir() == tmp_path / "designs"
    monkeypatch.delenv("EMBEDDYN_MECHANICAL_HOME")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    assert mechanical.data_dir() == tmp_path / "share" / "embeddyn" / "mechanical"
    monkeypatch.delenv("SOLIDCRAFT_CONTROL_DIR", raising=False)
    monkeypatch.setattr(mechanical.sys, "platform", "linux")
    assert mechanical.control_dir() == tmp_path / "share" / "solidcraft" / "control"
    monkeypatch.setattr(mechanical.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert mechanical.control_dir() == tmp_path / "Local" / "SolidCraft" / "control"
    monkeypatch.setattr(mechanical.sys, "platform", "darwin")
    assert mechanical.control_dir().parts[-4:] == ("Library", "Application Support", "SolidCraft", "control")


def test_status_names_what_is_not_built_and_lists_designs(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "sc", built=False)
    for name in ("SOLIDCRAFT_APP", "SOLIDCRAFT_CLI", "SOLIDCRAFT_CFD_SOLVE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SOLIDCRAFT_HOME", str(tree))
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    (tmp_path / "designs").mkdir()
    for name in ("b.sc", "A.step", "notes.txt", ".a.preview.png"):
        (tmp_path / "designs" / name).write_text("x")
    status = mechanical.Mechanical().status()
    assert status["available"] and status["missing"] == ["app", "cli"] and not status["running"]
    assert [d["name"] for d in status["designs"]] == ["A.step", "b.sc"]
    assert {"step", "glb", "urdf", "mjcf", "sdf", "snapshot"} <= set(status["formats"])


@pytest.mark.parametrize("name", ["../secret.sc", "/etc/passwd", ".hidden.sc", "a/b.sc", "", "x;rm.sc"])
def test_design_names_cannot_leave_the_folder(tmp_path, monkeypatch, name):
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path))
    (tmp_path.parent / "secret.sc").write_text("x")
    studio = mechanical.Mechanical()
    with pytest.raises((ValueError, FileNotFoundError)):
        studio._path(name)


def test_the_build_command_names_only_what_is_missing(tmp_path, monkeypatch):
    tree = _tree(tmp_path / "sc")
    for name in ("SOLIDCRAFT_APP", "SOLIDCRAFT_CLI", "SOLIDCRAFT_CFD_SOLVE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SOLIDCRAFT_HOME", str(tree))
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    assert mechanical.Mechanical().status()["build"] == mechanical.BUILD
    (tree / "target" / "release" / f"solidcraft-cli{mechanical.EXE}").unlink()
    assert mechanical.Mechanical().status()["build"] == "cargo build --release -p solidcraft-cli"


@pytest.mark.skipif(os.name == "nt", reason="the stand-in for SolidCraft is a shell script")
@pytest.mark.parametrize("ending, running", [("sleep 30", True), ("exit 0", False), ("exit 3", None)])
def test_a_closed_window_is_not_a_failed_start(tmp_path, monkeypatch, ending, running):
    window = tmp_path / "solidcraft"
    token = 'echo secret > "$SOLIDCRAFT_CONTROL_DIR/$2.token"' if running else ":"
    window.write_text(f"#!/bin/sh\necho ready\n{token}\nsleep 0.5\n{ending}\n")
    window.chmod(0o755)
    monkeypatch.setenv("SOLIDCRAFT_APP", str(window))
    monkeypatch.setenv("SOLIDCRAFT_CONTROL_DIR", str(tmp_path))
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    studio = mechanical.Mechanical()
    try:
        if running is None:
            with pytest.raises(RuntimeError, match="exit code 3.*ready"):
                studio.open(timeout=10)
        else:
            assert studio.open(timeout=10)["running"] is running
    finally:
        studio.stop()


def test_requests_need_an_open_window():
    with pytest.raises(RuntimeError, match="not open"):
        mechanical.Mechanical().request("ui.inspect")


def _real():
    """A built SolidCraft, when this machine has one (SOLIDCRAFT_HOME or the submodule)."""
    return mechanical.home() is not None and mechanical.cli() is not None


@pytest.mark.skipif(not _real(), reason="no built SolidCraft (set SOLIDCRAFT_HOME)")
def test_real_cli_builds_measures_and_exports_a_design(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path))
    studio = mechanical.Mechanical()
    script = mechanical.home() / "examples" / "bracket.json"
    assert studio.create("bracket", script)["name"] == "bracket.sc"
    with pytest.raises(FileExistsError):
        studio.create("bracket", script)
    report = studio.inspect("bracket.sc")
    assert len(report["bodies"]) == 1 and report["total"]["volume_mm3"] > 1000 and report["total"]["mass_g"] > 1
    assert report["studies"] == []
    picture = studio.preview("bracket.sc", 320, 200)
    assert picture.read_bytes()[:4] == b"\x89PNG"
    step = studio.export("bracket.sc", "step")
    assert Path(step["file"]).read_text(encoding="utf-8", errors="replace").startswith("ISO-10303-21")
    mjcf = studio.export("bracket.sc", "mjcf")
    assert "<mujoco" in Path(mjcf["file"]).read_text(encoding="utf-8")
    snapshot = json.loads(Path(studio.export("bracket.sc", "snapshot")["file"]).read_text(encoding="utf-8"))
    assert snapshot.get("bodies")
    with pytest.raises(ValueError):
        studio.export("bracket.sc", "dwg")


@pytest.mark.skipif(not _real(), reason="no built SolidCraft (set SOLIDCRAFT_HOME)")
def test_real_design_with_a_study_lists_it(tmp_path, monkeypatch):
    example = mechanical.home() / "examples" / "electronics-enclosure-airflow.sc"
    if not example.is_file():
        pytest.skip("this SolidCraft has no Multiphysics example")
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path))
    studio = mechanical.Mechanical()
    studio.add(example)
    studies = studio.inspect(example.name)["studies"]
    assert studies and studies[0]["runs"] and studies[0]["runs"][0]["completed"]


def test_api_reports_status_and_refuses_bad_names(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui.server import serve
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    server = serve(None, "127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/mechanical", timeout=10) as response:
            status = json.loads(response.read())
        assert status["designs"] == [] and status["data"] == str(tmp_path / "designs") and not status["running"]
        request = urllib.request.Request(f"http://127.0.0.1:{port}/api/mechanical/inspect", method="POST",
                                         data=json.dumps({"name": "../x.sc"}).encode(),
                                         headers={"content-type": "application/json"})
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(request, timeout=10)
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/mechanical/preview?name=nothing.sc", timeout=10)
    finally:
        server.shutdown()
        server.server_close()


# -- SolidCraft in the tab ---------------------------------------------------------------------------------------------
def test_a_design_saved_in_the_tab_never_writes_over_a_newer_one(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    studio = mechanical.Mechanical()
    first = studio.write("Bracket v2.sc", b"one", "")                     # a new design has no version
    assert studio.read("Bracket v2.sc") == (b"one", first)
    second = studio.write("Bracket v2.sc", b"two!", first)
    assert second != first and studio.read("Bracket v2.sc") == (b"two!", second)
    with pytest.raises(mechanical.Changed, match="changed outside"):      # made from the first one
        studio.write("Bracket v2.sc", b"three", first)
    with pytest.raises(mechanical.Changed, match="already a design"):
        studio.write("Bracket v2.sc", b"other", "")
    for name, data in (("../x.sc", b""), ("x.step", b"a"), (".hidden.sc", b"a"), ("", b"a")):
        with pytest.raises(ValueError):
            studio.write(name, data, "")
    assert studio.read("Bracket v2.sc")[0] == b"two!"
    assert [p.name for p in (tmp_path / "designs").iterdir()] == ["Bracket v2.sc"]      # no half-written file left


def test_the_tabs_page_is_solidcrafts_own_with_what_it_asks_for():
    from embeddyn.mechatronics.gui import solidcraft_web
    source = mechanical.home()
    if source is None or not (source / "apps" / "solidcraft-web" / "index.html").is_file():
        pytest.skip("no SolidCraft source")
    text, copies = solidcraft_web.page((source / "apps" / "solidcraft-web" / "index.html").read_text(encoding="utf-8"))
    assert "data-trunk" not in text and '"serviceWorker" in navigator' not in text
    assert "solidcraft-web_bg.wasm" in text and 'rel="stylesheet" href="loading.css"' in text
    assert "compute-worker.js" in {end for _, end in copies}
    assert all((source / "apps" / "solidcraft-web" / start).is_file() for start, _ in copies)
    assert solidcraft_web.bindgen_version(source).count(".") == 2


def test_a_tool_that_is_not_the_published_one_is_not_kept(tmp_path):
    import hashlib
    import io
    import tarfile
    from embeddyn.mechatronics.gui import solidcraft_web
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as archive:
        member = tarfile.TarInfo("wasm-bindgen-1/wasm-bindgen")
        member.size = 4
        archive.addfile(member, io.BytesIO(b"tool"))
    data, target = packed.getvalue(), tmp_path / "bin" / "wasm-bindgen"
    with pytest.raises(RuntimeError, match="not what was published"):
        solidcraft_web.unpack(data, "0" * 64, target)
    assert not target.exists()
    solidcraft_web.unpack(data, hashlib.sha256(data).hexdigest(), target)
    assert target.read_bytes() == b"tool"


def test_the_lab_serves_the_program_and_keeps_its_designs(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui import provision
    from embeddyn.mechatronics.gui.server import serve
    monkeypatch.setenv("EMBEDDYN_AUTO_SETUP", "0")
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    monkeypatch.setenv("SOLIDCRAFT_WEB", str(tmp_path / "web"))
    assert not provision.enabled()
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def ask(path, data=None, **headers):
        request = urllib.request.Request(base + path, data=data, headers={k.replace("_", "-"): v for k, v in headers.items()})
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status, answer.headers, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()

    try:
        assert ask("/cad/")[0] == 404 and json.loads(ask("/api/mechanical")[2])["web"] is False
        (tmp_path / "web").mkdir()
        (tmp_path / "web" / "index.html").write_text("<p>cad")
        (tmp_path / "web" / "a.wasm").write_bytes(b"\0asm")
        (tmp_path / "secret").write_text("no")
        assert ask("/cad/")[2] == b"<p>cad" and json.loads(ask("/api/mechanical")[2])["web"] is True
        status, headers, body = ask("/cad/a.wasm")
        assert (status, headers["Content-Type"], body) == (200, "application/wasm", b"\0asm")
        assert ask("/cad/a.wasm", If_None_Match=headers["ETag"])[0] == 304
        assert ask("/cad/../secret")[0] == 404 and ask("/cad/%2e%2e/secret")[0] == 404

        status, headers, _ = ask("/api/mechanical/file?name=Part+1.sc", b"design", If_Match="")
        assert status == 200
        assert ask("/api/mechanical/file?name=Part+1.sc")[2] == b"design"
        assert ask("/api/mechanical/file?name=Part+1.sc", b"mine", If_Match='"old"')[0] == 409
        assert ask("/api/mechanical/file?name=Part+1.sc", b"design 2", If_Match=headers["ETag"])[0] == 200
        assert ask("/api/mechanical/file?name=Part+1.sc", b"x", Origin="http://evil.example")[0] == 403
        assert ask("/api/mechanical/file?name=nothing.sc")[0] == 404
    finally:
        server.shutdown()
        server.server_close()
