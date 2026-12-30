"""The standalone build (tools/deploy.py, packaging/standalone): its files, its entry point, the Linux installer
script, and, given a built program in EMBEDDYN_STANDALONE_PROGRAM, a smoke test of that program."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packaging"))
import build_desktop  # noqa: E402
import deploy  # noqa: E402

ENTRY = ROOT / "packaging" / "standalone" / "entry.py"


def test_the_deploy_files_are_valid():
    assert deploy.check() == []


def test_the_bundle_carries_the_examples_laid_out_like_the_checkout(tmp_path):
    data = dict((target, source) for source, target in build_desktop.bundle_data(tmp_path))
    assert data["examples/mechatronics"] == ROOT / "examples" / "mechatronics"
    assert "embeddyn" in build_desktop.COLLECT_DATA            # the Lab's static pages come with the package data


def test_a_build_for_another_os_is_refused(tmp_path):
    other = "windows" if deploy.host_target() == "linux" else "linux"
    with pytest.raises(deploy.DeployError, match="builds for the OS it runs on"):
        deploy.build(other, tmp_path / "out", tmp_path / "work", onefile=False, package=False, clean=False)


@pytest.mark.parametrize("args, expected", [
    (["-c", "import sys; print('code', sys.argv[1:])", "x"], "code ['x']"),
    (["-m", "embeddyn", "lab", "--help"], "--allow-remote"),
    (["--help"], "mechatronics"),
])
def test_the_entry_point_runs_like_an_interpreter_and_like_the_cli(args, expected, tmp_path):
    env = {**os.environ, "EMBEDDYN_LOCAL_DATA_DIR": str(tmp_path), "PYTHONPATH": str(ROOT), "NO_COLOR": "1",
           "COLUMNS": "200", "PYTHONIOENCODING": "utf-8"}
    for name in ("GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS"):       # with these typer writes bold text into a pipe too
        env.pop(name, None)
    result = subprocess.run([sys.executable, str(ENTRY), *args], capture_output=True, text=True, encoding="utf-8", env=env, timeout=120,
                            stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr
    assert expected in result.stdout


@pytest.mark.parametrize("entry", [ENTRY, ROOT / "packaging" / "studio_entrypoint.py"])
def test_the_entry_points_serve_the_helper_processes_first(entry):
    """In a built program a helper of a pool is the program itself: without this it takes the helper's arguments for a command."""
    main = entry.read_text(encoding="utf-8").split('if __name__ == "__main__":\n', 1)[1]
    assert main.lstrip().startswith("multiprocessing.freeze_support()")


def test_programs_started_from_a_built_one_use_their_own_libraries(monkeypatch):
    from embeddyn import frozen
    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/embeddyn/_internal")
    frozen.let_others_find_their_libraries()
    assert os.environ["LD_LIBRARY_PATH"] == "/opt/embeddyn/_internal"        # not built: nobody has touched it
    if os.name == "nt":
        return
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    frozen.let_others_find_their_libraries()
    assert "LD_LIBRARY_PATH" not in os.environ
    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/embeddyn/_internal:/mine")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/mine")
    frozen.let_others_find_their_libraries()
    assert os.environ["LD_LIBRARY_PATH"] == "/mine" and "LD_LIBRARY_PATH_ORIG" not in os.environ


def test_the_entry_point_runs_a_script(tmp_path):
    script = tmp_path / "hello.py"
    script.write_text("import sys\nprint('script', sys.argv[1:])\n")
    result = subprocess.run([sys.executable, str(ENTRY), str(script), "a"], capture_output=True, text=True, timeout=60,
                            env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert result.stdout.strip() == "script ['a']"


@pytest.mark.skipif(os.name == "nt" or not shutil.which("sh"), reason="the Linux installer script")
def test_the_linux_install_script_installs_and_uninstalls_for_the_user(tmp_path):
    build = tmp_path / "embeddyn-1.0-linux-x86_64"
    (build / "share").mkdir(parents=True)
    (build / "embeddyn").write_text("#!/bin/sh\necho ok\n")
    (build / "embeddyn").chmod(0o755)
    for name in ("embeddyn.desktop", "install.sh"):
        source = ROOT / "packaging" / "standalone" / "linux" / name
        shutil.copy2(source, build / ("share" if name.endswith(".desktop") else "") / name)
    shutil.copy2(ROOT / "packaging" / "icons" / "512x512.png", build / "share" / "embeddyn.png")
    home = tmp_path / "home"
    env = {"HOME": str(home), "PATH": os.environ["PATH"]}
    subprocess.run(["sh", str(build / "install.sh")], check=True, env=env, capture_output=True)
    target = home / ".local" / "opt" / "embeddyn"
    assert (home / ".local" / "bin" / "embeddyn").resolve() == (target / "embeddyn").resolve()
    entry = (home / ".local" / "share" / "applications" / "embeddyn-standalone.desktop").read_text()
    assert f"Exec={target}/embeddyn\n" in entry
    assert "Terminal=true" in entry                                        # a build without a window: the browser, and a terminal to stop it
    (build / "desktop").mkdir()
    shutil.copy2(ROOT / "packaging" / "electron" / "embeddyn-window", build / "desktop")
    subprocess.run(["sh", str(build / "install.sh")], check=True, env=env, capture_output=True)
    entry = (home / ".local" / "share" / "applications" / "embeddyn-standalone.desktop").read_text()
    assert f"Exec={target}/desktop/embeddyn-window {target}/embeddyn\n" in entry and "Terminal=false" in entry
    assert (home / ".local" / "share" / "icons" / "hicolor" / "512x512" / "apps" / "embeddyn.png").is_file()
    subprocess.run(["sh", str(target / "install.sh"), "--uninstall"], check=True, env=env, capture_output=True)
    assert not target.exists() and not (home / ".local" / "bin" / "embeddyn").exists()


@pytest.mark.skipif(not os.environ.get("EMBEDDYN_STANDALONE_PROGRAM"),
                    reason="set EMBEDDYN_STANDALONE_PROGRAM to a built program (python tools/deploy.py build)")
def test_the_built_program_starts_the_lab(tmp_path):
    report = deploy.smoke(Path(os.environ["EMBEDDYN_STANDALONE_PROGRAM"]), data_dir=tmp_path)
    assert report["health"]["app"] == "embeddyn-lab"
    assert report["examples"]
