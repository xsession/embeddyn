"""Deployment: the Lab's access token, the desktop backend, the release tool, and the launcher/installer scripts."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _get(url, headers=None, method="GET", data=None):
    opener = urllib.request.build_opener(NoRedirect)
    request = urllib.request.Request(url, headers=headers or {}, method=method, data=data)
    try:
        with opener.open(request, timeout=30) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0, token="s3cret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_a_token_guards_every_request(lab):
    assert _get(lab + "/api/health")[0] == 200                         # for health checks (Docker, services)
    assert _get(lab + "/api/state")[0] == 401
    status, headers, body = _get(lab + "/")
    assert status == 401 and b"access token" in body and headers["Content-Type"].startswith("text/html")
    assert _get(lab + "/api/state", {"Authorization": "Bearer wrong"})[0] == 401
    assert _get(lab + "/api/state", {"Authorization": "Bearer s3cret"})[0] == 200
    assert _get(lab + "/api/builder/test", method="POST", data=b"{}", headers={"Content-Type": "application/json"})[0] == 401
    assert _get(lab + "/?token=wrong")[0] == 401


def test_opening_with_the_token_sets_a_cookie(lab):
    status, headers, _ = _get(lab + "/?token=s3cret&x=1")
    assert status == 303 and headers["Location"] == "/?x=1"
    cookie = headers["Set-Cookie"]
    name = "embeddyn_lab_" + lab.rsplit(":", 1)[1]                      # per port: two Labs side by side keep their own
    assert cookie.startswith(f"{name}=s3cret;") and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert _get(lab + "/api/state", {"Cookie": f"other=1; {name}=s3cret"})[0] == 200
    assert _get(lab + "/", {"Cookie": f"{name}=s3cret"})[0] == 200
    assert _get(lab + "/api/state", {"Cookie": "embeddyn_lab_1=s3cret"})[0] == 401      # another Lab's cookie


def test_the_lab_refuses_a_public_bind_without_allow_remote():
    from typer.testing import CliRunner
    from embeddyn.__main__ import app
    result = CliRunner().invoke(app, ["lab", "--host", "0.0.0.0"])
    assert result.exit_code != 0 and "--allow-remote" in re.sub(r"\x1b\[[\d;]*m", "", result.output)     # coloured on CI


def test_the_desktop_backend_serves_the_lab_with_its_token():
    env = {**os.environ, "EMBEDDYN_DESKTOP_TOKEN": "t0ken"}
    process = subprocess.Popen([sys.executable, "-m", "embeddyn.local.desktop"], cwd=ROOT, env=env, text=True,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        line = process.stdout.readline().strip()
        assert line.startswith("EMBEDDYN_READY "), process.stderr.read()
        base = f"http://127.0.0.1:{line.split()[1]}"
        assert _get(base + "/")[0] == 401
        status, _, body = _get(base + "/", {"Authorization": "Bearer t0ken"})
        assert status == 200 and b"embeddyn" in body
        assert json.loads(_get(base + "/api/health")[2])["app"] == "embeddyn-lab"
    finally:
        process.stdin.close()                    # Electron quitting: EOF on stdin stops the backend
        assert process.wait(timeout=15) == 0


def test_versions_are_declared_consistently():
    versions = release.declared()
    assert set(versions) >= {"pyproject.toml", "packaging/electron/package.json"}
    assert len(set(versions.values())) == 1, versions
    assert release.check("v" + release.current()) == release.current()
    with pytest.raises(release.ReleaseError, match="does not match"):
        release.check("v999.0.0")
    with pytest.raises(release.ReleaseError, match="semantic version"):
        release.parse("1.2")
    assert release.parse("v1.2.3-rc.1") == "1.2.3-rc.1"


def test_set_version_rewrites_every_declaration(tmp_path):
    (tmp_path / "packaging").mkdir()
    shutil.copy(ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    shutil.copytree(ROOT / "packaging" / "electron", tmp_path / "packaging" / "electron",
                    ignore=shutil.ignore_patterns("node_modules"))
    shutil.copytree(ROOT / "packaging" / "vscode", tmp_path / "packaging" / "vscode",
                    ignore=shutil.ignore_patterns("node_modules", "out", "dist"))
    release.set_version("2.3.4-rc.1", tmp_path)
    assert set(release.declared(tmp_path).values()) == {"2.3.4-rc.1"}
    assert 'name = "embeddyn"' in (tmp_path / "pyproject.toml").read_text()


def test_the_server_archive_holds_tracked_files_only(tmp_path):
    archive = release.server_archive(output=tmp_path)
    names = tarfile.open(archive).getnames()
    prefix = f"embeddyn-server-{release.current()}/"
    assert all(name.startswith(prefix) for name in names)
    relative = {name[len(prefix):] for name in names}
    assert {"pyproject.toml", "embeddyn/mechatronics/gui/server.py", "embeddyn/__main__.py"} <= relative
    assert not any(part in {"__pycache__", ".git", "node_modules"} for name in relative for part in name.split("/"))
    roots = {item.split("/")[0] for item in release.SERVER_ITEMS} | {"externals"}
    assert {name.split("/")[0] for name in relative} <= roots


BASH = shutil.which("bash") or "bash"               # by its path: Windows has another "bash" (WSL) before the one on PATH
SCRIPTS = ["run.sh", "start.sh", "starter-electron.sh", "build-vscode-extension.sh", "install-linux.sh",
           "installers/server/install-linux-service.sh"]


@pytest.mark.parametrize("script", SCRIPTS)
def test_shell_scripts_parse(script):
    shell = shutil.which("sh") if script.endswith(("start.sh", "install-linux-service.sh")) else BASH
    subprocess.run([shell, "-n", str(ROOT / script)], check=True)


@pytest.mark.parametrize("script", ["run.sh", "starter-electron.sh", "build-vscode-extension.sh", "install-linux.sh",
                                    "installers/server/install-linux-service.sh"])
def test_shell_scripts_explain_themselves(script):
    result = subprocess.run([BASH, str(ROOT / script), "--help"], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "embeddyn" in result.stdout
    assert "set -e" not in result.stdout                # the help is the comment block, not the code


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_electron_files_parse():
    for name in ("main.cjs", "electron-builder.cjs"):
        subprocess.run(["node", "--check", str(ROOT / "packaging" / "electron" / name)], check=True)


def test_the_container_runs_the_lab():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert '"embeddyn", "lab"' in dockerfile and "--allow-remote" in dockerfile and "EXPOSE 8710" in dockerfile
    assert "EMBEDDYN_LAB_TOKEN_FILE=/data/lab.token" in dockerfile
    ignored = (ROOT / ".dockerignore").read_text().splitlines()
    assert "externals/*" in ignored and "!externals/pin_configurator" in ignored
