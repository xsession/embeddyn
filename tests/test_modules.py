"""The choice of modules (embeddyn/modules.py), its command and the installer's page. Nothing is installed or downloaded here."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from embeddyn import modules, modules_menu, services, winruntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import installer  # noqa: E402

STATIC = ROOT / "embeddyn" / "mechatronics" / "gui" / "static"


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


# -- the list ---------------------------------------------------------------------------------------------------------
def test_the_list_fits_the_rest_of_embeddyn():
    tomllib = pytest.importorskip("tomllib")
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    bar = set(re.findall(r'<button data-ws="([\w-]+)"', page))
    listed = [ws for m in modules.MODULES for ws in m.workspaces]
    assert set(listed) == bar and len(listed) == len(set(listed))     # every workspace belongs to one module
    extras = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    paths = set(re.findall(r"path = (\S+)", (ROOT / ".gitmodules").read_text(encoding="utf-8")))
    for m in modules.MODULES:
        assert set(m.extras) <= set(extras) and set(m.extras) <= set(modules.PROBES), m.id
        assert set(m.services) <= set(services.BY_NAME) and set(m.submodules) <= paths and set(m.needs) <= set(modules.BY_ID), m.id
        assert m.group in modules.GROUPS
    offered = {n for m in modules.MODULES if m.services for n in services.resolve(m.services)}
    assert offered == set(services.BY_NAME)                           # every outside tool can be had
    for _, members in modules.PRESETS.values():
        assert set(members) <= set(modules.BY_ID)


def test_nothing_chosen_means_everything():
    assert modules.chosen() is None and modules.absent_workspaces() == [] and modules.starts("bench")
    assert all(row["chosen"] for row in modules.status()["modules"])


def test_a_choice_is_kept_and_decides_what_the_lab_shows(data):
    assert modules.choose(["harness", "firmware"])[0] == "lab"
    assert json.loads((data / "modules.json").read_text())["modules"] == modules.chosen()
    away = modules.absent_workspaces()
    assert "bench" in away and "harness" not in away and "design" not in away
    assert modules.starts("harness") and not modules.starts("bench") and modules.starts("something else")
    modules.choose(None)
    assert modules.chosen() is None


def test_a_recommended_module_of_a_newer_version_joins(data):
    modules.choose(["harness"])
    held = json.loads((data / "modules.json").read_text())
    held["known"].remove("power")
    held["known"].remove("hall")
    (data / "modules.json").write_text(json.dumps(held))
    assert modules.chosen() == ["lab", "harness", "power"]            # hall is new too, but not recommended


@pytest.mark.parametrize("text", ["", "[]", '{"modules": 3}', "{"])
def test_a_damaged_choice_counts_as_none(data, text):
    data.mkdir()
    (data / "modules.json").write_text(text)
    assert modules.chosen() is None


def test_an_unknown_name_is_refused():
    with pytest.raises(modules.ModuleError, match="nope"):
        modules.resolve(["nope"])


def test_one_failure_does_not_stop_the_rest(monkeypatch):
    tried = []

    def install(names, source=None, progress=None):
        tried.extend(names)
        if names == ["renode"]:
            raise services.ServiceError("no network")
    monkeypatch.setattr(modules, "plan", lambda ids: [("tools", ["renode", "openocd"])])
    monkeypatch.setattr(services, "install", install)
    said = []
    wrong = modules.apply(["emulation"], said.append)
    assert tried == ["renode", "openocd"] and len(wrong) == 1 and "no network" in wrong[0] and wrong[0] in said
    assert modules.chosen() == ["lab", "emulation"]


def test_the_finished_program_says_what_it_cannot_have(monkeypatch):
    monkeypatch.setattr(modules, "frozen", lambda: True)
    monkeypatch.setattr(modules, "_have", lambda extra: False)
    rows = {row["id"]: row for row in modules.status()["modules"]}
    assert rows["fmi"]["problem"] and not rows["rf"]["problem"]
    assert not any("Python packages" in part for row in rows.values() for part in row["missing"])
    assert modules.status()["ask"]
    modules.choose(["small"])
    assert not modules.status()["ask"]


def test_the_terminal_list():
    status, said = modules.status(), []
    number = next(i for i, row in enumerate(status["modules"], 1) if row["id"] == "drone")
    answers = iter(["small", f"{number} harness", "what", ""])
    assert modules_menu.ask(status, lambda _: next(answers), said.append) == ["lab", "harness", "drone"]
    assert any("'what' is no number" in line for line in said)
    assert modules_menu.ask(status, lambda _: "q", said.append) is None


# -- the command ------------------------------------------------------------------------------------------------------
def test_the_command(data):
    env = {**os.environ, "EMBEDDYN_LOCAL_DATA_DIR": str(data), "PYTHONPATH": str(ROOT)}
    run = lambda *a: subprocess.run([sys.executable, "-m", "embeddyn", "modules", *a], capture_output=True, text=True, env=env, cwd=ROOT)  # noqa: E731
    tried = run("install", "harness", "--dry-run")
    assert tried.returncode == 0 and "modules: lab, harness" in tried.stdout and not (data / "modules.json").exists()
    assert run("install", "nope", "--dry-run").returncode == 2
    now = json.loads(run("list", "--json").stdout)
    assert len(now["modules"]) == len(modules.MODULES)


# -- the installer ----------------------------------------------------------------------------------------------------
def test_the_installer_needs_only_the_standard_library():
    code = "import sys; sys.path.insert(0, sys.argv[1]); import installer; print(len(installer.modules.status(bare=True)['modules']))"
    done = subprocess.run([sys.executable, "-I", "-S", "-c", code, str(ROOT)], capture_output=True, text=True)
    assert done.stdout.strip() == str(len(modules.MODULES)), done.stderr


@pytest.fixture
def page():
    server = installer.Chooser(dry=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def ask(server, path, body=None, key=None, host=None):
    request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}", data=None if body is None else json.dumps(body).encode())
    request.add_header("X-Installer-Key", server.key if key is None else key)
    if host:
        request.add_header("Host", host)
    try:
        with urllib.request.urlopen(request, timeout=5) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_the_page_answers_only_its_own_browser(page):
    assert ask(page, "/modules")[0] == 200
    assert ask(page, "/modules", key="wrong")[0] == 403
    assert ask(page, "/modules", host="example.com")[0] == 403
    assert ask(page, "/install", {"modules": ["harness"]}, key="wrong")[0] == 403
    assert not page.running and not page.done
    assert ask(page, "/../pyproject.toml")[0] == 404


def test_a_trial_run_of_the_page(page):
    code, said = ask(page, "/install", {"modules": ["nope"]})
    assert code == 400 and "nope" in said["error"]
    assert ask(page, "/install", {})[0] == 400
    assert ask(page, "/install", {"modules": ["harness"]})[0] == 200
    until = time.time() + 10
    while not (now := ask(page, "/state")[1])["done"] and time.time() < until:
        time.sleep(.05)
    assert now["lines"][0] == "modules: lab, harness" and not now["wrong"] and modules.chosen() is None
    ask(page, "/leave", {"open": False})
    assert page.over.wait(2) and not page.open_lab


def test_every_system_has_a_file_to_start():
    for name in ("install.sh", "Install embeddyn.command", "installer.py", "install-macos.sh"):
        assert os.name == "nt" or os.access(ROOT / name, os.X_OK), name
        assert b"\r" not in (ROOT / name).read_bytes(), name
    assert "installer.py %*" in (ROOT / "install.cmd").read_text(encoding="utf-8")
    script = (ROOT / "install-windows.ps1").read_text(encoding="utf-8")
    assert "embeddyn.modules" in script and "modules install $chosen --only" in script
    for name in ("install-linux.sh", "install-macos.sh"):
        script = (ROOT / name).read_text(encoding="utf-8")
        assert "-m embeddyn.modules" in script and 'modules install "$modules" --only' in script


def test_windows_scripts_find_python_in_one_place():
    """`python` on PATH can be the Microsoft Store alias, and Windows PowerShell 5.1 ends a script under 'Stop' when a
    program writes to a redirected stderr."""
    for name in ("run.ps1", "install-windows.ps1", "bootstrap.ps1", "install.cmd"):
        assert "find-python-windows.ps1" in (ROOT / name).read_text(encoding="utf-8"), name
    scripts = [*ROOT.glob("*.ps1"), *(ROOT / "packaging").glob("*.ps1"), *(ROOT / "installers" / "server").glob("*.ps1")]
    for path in scripts:
        script = path.read_text(encoding="utf-8")
        assert "2>" not in script or "$ErrorActionPreference = 'Continue'" in script, path.name


def test_the_windows_installer_offers_the_same_modules():
    sys.path.insert(0, str(ROOT / "tools"))
    import deploy
    iss = deploy.ISS.read_text(encoding="utf-8")
    assert deploy.components(iss) == iss                              # else: python tools/deploy.py components
    assert r'Name: "firmware\emulation"' in iss and r'Name: "simulation\mechanisms"' in iss and "simulation\\fmi" not in iss


def test_the_lab_brings_every_package_its_own_modules_need():
    """What a fresh installation showed: ports, CAN and the Help window needed packages that no chosen module named."""
    tomllib = pytest.importorskip("tomllib")              # Python 3.11
    listed = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]["studio"]
    assert {"pyserial", "python-can", "markdown"} <= {re.split(r"[<>=\[]", p)[0] for p in listed}
    assert {"serial", "can", "markdown"} <= set(modules.PROBES["studio"])


def test_the_installer_finds_the_choice_without_packages(monkeypatch):
    """The installer runs before platformdirs is there; on Windows it looked in another folder and forgot the choice."""
    monkeypatch.delenv("EMBEDDYN_LOCAL_DATA_DIR")
    with_it = services.data_dir()
    monkeypatch.setitem(sys.modules, "platformdirs", None)
    assert services.data_dir() == with_it


def test_the_runtime_a_new_windows_lacks_is_installed(monkeypatch):
    """A new Windows has no msvcp140.dll; MuJoCo is installed there but does not load."""
    row = lambda: next(r for r in modules.status()["modules"] if r["id"] == "mechanisms")      # noqa: E731
    lacking = [True]
    monkeypatch.setattr(winruntime, "missing", lambda: lacking[0])
    assert not row()["ready"] and winruntime.TITLE in row()["missing"] and "licence" in row()["note"] and "administrator" in row()["note"]
    assert not modules.needs_runtime(modules.BY_ID["lab"])
    assert ("system", [winruntime.TITLE]) in modules.plan(["mechanisms"]) and ("system", [winruntime.TITLE]) not in modules.plan(["lab"])
    assert any("whole computer" in line for line in installer.described(modules.resolve(["mechanisms"])))
    lacking[0] = False
    assert winruntime.TITLE not in row()["missing"] and all(what != "system" for what, _ in modules.plan(["mechanisms"]))


@pytest.mark.parametrize("code, said", [(0, ""), (1638, ""), (3010, ""), (1602, "not allowed"), (9001, "not signed by Microsoft"), (1603, "code 1603")])
def test_the_setup_of_the_runtime(monkeypatch, code, said):
    ran, lines = [], []
    monkeypatch.setattr(services, "_fetch", lambda url, target, note: target.write_bytes(b"setup"))
    monkeypatch.setattr(winruntime.subprocess, "run", lambda argv, **more: (ran.append((argv, more["env"]["EMBEDDYN_RUNTIME_SETUP"])), subprocess.CompletedProcess(argv, code))[1])
    if said:
        with pytest.raises(winruntime.RuntimeProblem, match=said):
            winruntime.install(lines.append)
    else:
        winruntime.install(lines.append)
        assert "licence" in lines[0] and ("Restart Windows" in lines[-1]) == (code == 3010)
    assert len(ran) == 1 and not Path(ran[0][1]).parent.exists()          # the download is gone again


def test_the_finished_windows_program_carries_the_runtime(tmp_path, monkeypatch):
    """Beside MuJoCo, so that a new Windows needs no download and no administrator."""
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import build_desktop
    with pytest.raises(FileNotFoundError, match="msvcp140.dll"):          # a build that would not start there is not made
        build_desktop.runtime_files(tmp_path)
    for name in ("msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll", "msvcp140_clr0400.dll", "kernel32.dll"):
        (tmp_path / name).write_bytes(b"")
    found = build_desktop.runtime_files(tmp_path)
    assert {f.name for f, _ in found} == {"msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"} and {where for _, where in found} == {"mujoco"}
    assert "mujoco" in (ROOT / "packaging" / "requirements-studio.txt").read_text(encoding="utf-8")
    monkeypatch.setattr(modules, "frozen", lambda: True)
    monkeypatch.setattr(winruntime, "missing", lambda: True)
    assert not modules.needs_runtime(modules.BY_ID["mechanisms"])
