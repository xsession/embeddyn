"""VS Code editor backend and extension packaging regression checks."""
from __future__ import annotations

import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import urllib.request

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_vscode_backend_readiness_health_and_stdin_shutdown():
    process = subprocess.Popen(
        [sys.executable, "-m", "embeddyn.local.vscode", "--host", "127.0.0.1", "--port", "0"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    lines: queue.Queue[str] = queue.Queue()
    assert process.stdout is not None
    threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True).start()
    try:
        line = lines.get(timeout=10).strip()
        assert line.startswith("EMBEDDYN_READY ")
        port = int(line.removeprefix("EMBEDDYN_READY "))
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as reply:
            assert json.loads(reply.read())["ok"] is True
    finally:
        if process.stdin:
            process.stdin.close()
    assert process.wait(timeout=10) == 0


def test_vscode_extension_manifest_and_project_open_hook():
    manifest = json.loads((ROOT / "packaging" / "vscode" / "package.json").read_text(encoding="utf-8"))
    commands = {item["command"] for item in manifest["contributes"]["commands"]}
    assert {"embeddyn.openLab", "embeddyn.openProject", "embeddyn.stopBackend"} <= commands
    explorer = manifest["contributes"]["menus"]["explorer/context"]
    assert any(item["command"] == "embeddyn.openProject" and ".yaml" in item["when"] for item in explorer)

    app = (ROOT / "embeddyn" / "mechatronics" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "embeddyn-open-project" in app
    assert "openPath(data.path)" in app


def test_vscode_builder_scripts_and_release_workflow():
    for name in ("build-vscode-extension.sh", "build-vscode-extension.bat", "build-vscode-extension.ps1"):
        assert (ROOT / name).is_file(), name

    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "vscode-extension.yml").read_text(encoding="utf-8"))
    assert workflow["jobs"]["build"]["steps"][-2]["run"] == "bash build-vscode-extension.sh"
    assert workflow["jobs"]["build"]["steps"][-1]["with"]["path"] == "packaging/vscode/dist/*.vsix"

    release = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
    assert release["jobs"]["vscode"]["uses"] == "./.github/workflows/vscode-extension.yml"
    assert "vscode" in release["jobs"]["publish"]["needs"]
    publish_script = release["jobs"]["publish"]["steps"][-1]["run"]
    assert "-name '*.vsix'" in publish_script and "'.vsix'" in publish_script
