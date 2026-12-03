from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "bootstrap.py"


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(cwd), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return result.stdout.strip()


def _fixture_manifest(tmp_path: Path) -> tuple[Path, str]:
    seed = tmp_path / "seed"
    seed.mkdir()
    subprocess.run(["git", "init", str(seed)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    _git(seed, "config", "user.email", "bootstrap-tests@example.invalid")
    _git(seed, "config", "user.name", "Bootstrap tests")
    _git(seed, "checkout", "-b", "main")
    (seed / "hello.txt").write_text("hello\n", encoding="utf-8")
    _git(seed, "add", "hello.txt")
    _git(seed, "commit", "-m", "initial")
    commit = _git(seed, "rev-parse", "HEAD")

    remote = tmp_path / "remote.git"
    subprocess.run(["git", "clone", "--bare", str(seed), str(remote)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

    root = tmp_path / "workspace"
    root.mkdir()
    manifest = {
        "manifest": {
            "version": 1,
            "profiles": {"full": {"groups": ["core"], "python_extras": []}},
            "projects": [
                {
                    "name": "fixture",
                    "path": "deps/fixture",
                    "url": str(remote),
                    "revision": "main",
                    "groups": ["core"],
                }
            ],
        }
    }
    path = root / "embeddyn.yml"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path, commit


def test_cli_sync_then_status_uses_generated_lock(tmp_path: Path) -> None:
    manifest, commit = _fixture_manifest(tmp_path)
    sync = subprocess.run(
        [sys.executable, str(BOOTSTRAP), "sync", "--manifest", str(manifest), "--profile", "full"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert sync.returncode == 0, sync.stderr
    assert commit[:12] in sync.stdout
    assert (manifest.parent / "embeddyn.lock.json").is_file()

    status = subprocess.run(
        [sys.executable, str(BOOTSTRAP), "status", "--manifest", str(manifest), "--profile", "full"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert status.returncode == 0, status.stderr
    assert "locked" in status.stdout


def test_cli_bootstrap_options_imply_bootstrap_command(tmp_path: Path) -> None:
    manifest, _ = _fixture_manifest(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            str(BOOTSTRAP),
            "--manifest",
            str(manifest),
            "--profile",
            "full",
            "--no-python",
            "--no-sync",
            "--skip-doctor",
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Bootstrap complete" in result.stdout


def test_cli_help_exposes_west_style_commands() -> None:
    result = subprocess.run(
        [sys.executable, str(BOOTSTRAP), "--help"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert result.returncode == 0
    for command in ("sync", "update", "status", "lock", "freeze", "doctor"):
        assert command in result.stdout


def _bootstrap_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("bootstrap_under_test", BOOTSTRAP)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _archive(entries):
    import io
    import tarfile
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, link, kind in entries:
            info = tarfile.TarInfo(name)
            info.type = kind
            info.linkname = link
            archive.addfile(info, io.BytesIO(b"") if kind == tarfile.REGTYPE else None)
    buffer.seek(0)
    return tarfile.open(fileobj=buffer)


def test_python_archive_links_inside_the_archive_are_accepted(tmp_path):
    """python-build-standalone ships terminfo symlinks like 1/1178 -> ../a/adm1178."""
    import tarfile
    import pytest
    bootstrap = _bootstrap_module()
    safe = _archive([("python/share/terminfo/a/adm1178", "", tarfile.REGTYPE),
                     ("python/share/terminfo/1/1178", "../a/adm1178", tarfile.SYMTYPE),
                     ("python/lib/hard", "python/share/terminfo/a/adm1178", tarfile.LNKTYPE)])
    assert len(list(bootstrap.safe_tar_members(safe, tmp_path))) == 3
    for unsafe in [("python/x", "../../etc/passwd", tarfile.SYMTYPE), ("python/x", "/etc/passwd", tarfile.SYMTYPE),
                   ("x", "../y", tarfile.SYMTYPE), ("python/x", "../outside", tarfile.LNKTYPE)]:
        with pytest.raises(bootstrap.DependencyError, match="Unsafe archive link target"):
            list(bootstrap.safe_tar_members(_archive([unsafe]), tmp_path))
