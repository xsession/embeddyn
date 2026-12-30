"""The Lab sets its workspace tools up by itself (gui/provision.py): fetch, install, build; nobody is told to."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import provision
from embeddyn.mechatronics.gui.provision import Step


@pytest.fixture(autouse=True)
def setting_up_is_on(monkeypatch):
    """The suite switches it off for every other test (conftest): here it is the subject."""
    monkeypatch.setenv("EMBEDDYN_AUTO_SETUP", "1")


def test_steps_run_in_order_with_their_output_in_the_log(tmp_path):
    log: list[str] = []
    said: list[str] = []
    steps = [Step("say one", (sys.executable, "-c", "print('one')"), tmp_path),
             Step("say two", (sys.executable, "-c", "print('two')"), tmp_path)]
    provision.run("demo", "Demo", steps, log, note=said.append)
    assert [line for line in log if line in ("one", "two")] == ["one", "two"]
    assert any("1/2 say one" in line for line in log) and said[-1] == "Demo: set up"
    assert provision.state("demo") is None                                  # over: nothing is "setting up" any more


def test_a_failed_step_ends_the_setup_and_says_how(tmp_path):
    log: list[str] = []
    steps = [Step("break", (sys.executable, "-c", "import sys; print('no network'); sys.exit(3)"), tmp_path),
             Step("never", (sys.executable, "-c", "print('reached')"), tmp_path)]
    with pytest.raises(provision.SetupFailed, match="could not break .exit 3.: no network"):
        provision.run("demo", "Demo", steps, log)
    assert "reached" not in log and provision.state("demo") is None


def test_an_optional_step_may_fail(tmp_path):
    log: list[str] = []
    provision.run("demo", "Demo", [Step("try", (sys.executable, "-c", "raise SystemExit(1)"), tmp_path, optional=True),
                                   Step("go on", (sys.executable, "-c", "print('went on')"), tmp_path)], log)
    assert "went on" in log


def test_the_state_is_seen_while_a_step_runs(tmp_path):
    seen = {}

    def note(text: str) -> None:
        seen.update(provision.state("demo") or {})

    provision.run("demo", "Demo", [Step("build it", (sys.executable, "-c", "pass"), tmp_path)], [], note=note)
    assert seen["step"] == "build it" and seen["number"] == 1 and seen["of"] == 1 and seen["waiting"] is False


def fake_npm(folder):
    """An npm that only says what it is asked."""
    for name in ("node", "npm"):
        (folder / name).write_text("#!/bin/sh\necho npm $@\nmkdir -p node_modules\n")
        (folder / name).chmod(0o755)
    (folder / "npm.cmd").write_text("@echo npm %*\n@if not exist node_modules mkdir node_modules\n")       # Windows starts this one


def test_a_tool_is_built_in_a_folder_of_the_labs_own(tmp_path, monkeypatch):
    """The source is copied (without node_modules and old builds), built there, and built again when it changed."""
    monkeypatch.setenv("EMBEDDYN_TOOL_BUILDS", str(tmp_path / "builds"))
    source = tmp_path / "gui"
    (source / "src").mkdir(parents=True)
    (source / "node_modules" / "x").mkdir(parents=True)
    (source / "node_modules" / "x" / "big.js").write_text("big")
    (source / "package.json").write_text("{}")
    (source / "package-lock.json").write_text("{}")
    (source / "src" / "main.ts").write_text("1")
    node = tmp_path / "bin" / "node"
    node.parent.mkdir()
    fake_npm(node.parent)

    assert provision.stale("demo", source)
    dest, steps = provision.build_copy("demo", source, "npm", str(node))
    assert [step.title for step in steps] == ["copy its source", "install the packages", "note the packages", "build it", "note the build"]
    log: list[str] = []
    provision.run("demo", "Demo", steps, log)
    assert (dest / "src" / "main.ts").read_text() == "1" and not (dest / "node_modules" / "x").exists()
    assert "npm ci --no-audit --no-fund" in log and "npm run build" in log
    assert json.loads((dest / provision.STAMP).read_text())["from"] == str(source)
    assert not provision.stale("demo", source)

    # the packages are there and the lock file is the same: only copy and build
    assert [step.title for step in provision.build_copy("demo", source, "npm", str(node))[1]] == ["copy its source", "build it", "note the build"]
    (source / "src" / "more.ts").write_text("2")
    assert provision.stale("demo", source)

    # a file that left the source leaves the copy; what the build made stays
    (dest / "dist").mkdir()
    (dest / "dist" / "out.js").write_text("built")
    (source / "src" / "main.ts").unlink()
    provision.run("demo", "Demo", provision.build_copy("demo", source, "npm", str(node))[1], [])
    assert not (dest / "src" / "main.ts").exists() and (dest / "src" / "more.ts").is_file()
    assert (dest / "dist" / "out.js").is_file() and (dest / provision.STAMP).is_file()

    # an install that was cut off leaves node_modules but no note: the packages are installed again
    (dest / provision.INSTALLED).unlink()
    assert "install the packages" in [step.title for step in provision.build_copy("demo", source, "npm", str(node))[1]]


def test_a_submodules_git_file_is_not_copied_or_counted(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_TOOL_BUILDS", str(tmp_path / "builds"))
    source = tmp_path / "gui"
    source.mkdir()
    (source / "package.json").write_text("{}")
    before = provision.fingerprint(source)
    (source / ".git").write_text("gitdir: ../../.git/modules/x")
    assert provision.fingerprint(source) == before
    node = tmp_path / "bin" / "node"
    node.parent.mkdir()
    fake_npm(node.parent)
    dest, steps = provision.build_copy("demo", source, "npm", str(node))
    provision.run("demo", "Demo", steps, [])
    assert (dest / "package.json").is_file() and not (dest / ".git").exists()


def test_windows_gets_the_launcher_it_can_start(tmp_path, monkeypatch):
    folder = tmp_path / "nodejs"
    folder.mkdir()
    for name in ("node.exe", "npm", "npm.cmd"):
        (folder / name).write_text("")
    monkeypatch.setattr(provision.sys, "platform", "win32")
    assert provision.beside(str(folder / "node.exe"), "npm").endswith("npm.cmd")
    monkeypatch.setattr(provision.sys, "platform", "linux")
    assert provision.beside(str(folder / "node.exe"), "npm").endswith("npm")


def test_a_build_that_failed_is_not_tried_again_at_once(tmp_path):
    source = tmp_path / "gui"
    source.mkdir()
    (source / "a.ts").write_text("1")
    assert not provision.failed_before("demo", source)
    provision.note_failure("demo", source)
    assert provision.failed_before("demo", source)
    (source / "b.ts").write_text("2")                                        # the source changed: worth another try
    assert not provision.failed_before("demo", source)
    provision.note_failure("demo", source)
    provision.forget_failure("demo")                                         # "Check again"
    assert not provision.failed_before("demo", source)


def test_python_packages_are_added_without_moving_what_is_there():
    steps = provision.pip_install(sys.executable, ["pdfplumber>=0.10"])
    assert steps[-1].command[1:4] == ("-m", "pip", "install") and "--constraint" in steps[-1].command
    assert provision.pip_install(sys.executable, []) == []


def test_it_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("EMBEDDYN_AUTO_SETUP", "0")
    assert not provision.enabled()
    monkeypatch.delenv("EMBEDDYN_AUTO_SETUP")
    assert provision.enabled()
    monkeypatch.setenv("EMBEDDYN_AUTOSTART_SERVICES", "0")
    assert not provision.autostart()


def test_a_gui_tool_that_is_not_built_builds_itself_on_start(tmp_path, monkeypatch):
    """Debug probe and FPGA loader: start() used to refuse with "run npm ci && npm run build"; now it does that."""
    from embeddyn.mechatronics.gui import programmers

    monkeypatch.setenv("EMBEDDYN_TOOL_BUILDS", str(tmp_path / "builds"))
    monkeypatch.delenv("OPENOCD_GUI_HOME", raising=False)
    source = tmp_path / "checkout" / "externals" / "openocd" / "gui"
    source.mkdir(parents=True)
    (source / "package.json").write_text('{"version": "1.0.0"}')
    monkeypatch.setattr(programmers, "ROOT", tmp_path / "checkout")
    monkeypatch.setattr(programmers, "node_version", lambda: "v24.0.0")
    tool = programmers.OpenOcdStudio()
    tool._tried_tool = True                                                  # openocd itself is not the subject here
    ran: list[list[str]] = []

    def run(key, title, steps, log, note=None):
        ran.append([step.title for step in steps])
        built = provision.built("probe")                                     # what the build would leave behind
        for part in (tool.server, tool.page):
            (built / part).parent.mkdir(parents=True, exist_ok=True)
            (built / part).write_text("")
        (built / "package.json").write_text("{}")

    monkeypatch.setattr(provision, "run", run)
    monkeypatch.setattr(programmers.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(OSError("no node here")))
    assert tool.status(refresh=True)["missing"] == ["server build", "page build"]
    with pytest.raises(OSError, match="no node here"):                       # it got as far as starting the server
        tool.start()
    assert ran and "build it" in ran[0] and "copy its source" in ran[0]
    assert tool.home() == provision.built("probe").resolve() and tool.missing(tool.home()) == []


def test_a_setup_can_be_called_off_and_takes_its_children_with_it(tmp_path):
    """Stop, or the Lab closing: the step that runs ends (with what it started), the steps after it never begin."""
    import threading
    import time

    log: list[str] = []
    marker = tmp_path / "second-step-ran"
    steps = [Step("wait", (sys.executable, "-c", "import time; print('started', flush=True); time.sleep(60)"), tmp_path),
             Step("never", (sys.executable, "-c", f"open({str(marker)!r}, 'w').close()"), tmp_path)]
    failure: list[BaseException] = []

    def work() -> None:
        try:
            provision.run("demo", "Demo", steps, log)
        except provision.SetupFailed as error:
            failure.append(error)

    thread = threading.Thread(target=work)
    began = time.time()
    thread.start()
    while "started" not in log and time.time() - began < 20:
        time.sleep(0.05)
    assert provision.cancel("demo") == ["demo"]
    thread.join(20)
    assert not thread.is_alive() and time.time() - began < 30
    assert failure and "called off" in str(failure[0]) and not marker.exists()
    assert provision.state("demo") is None and provision.cancel("demo") == []


def test_the_log_is_for_a_person(tmp_path):
    log: list[str] = []
    provision.run("demo", "Demo", [Step("colour", (sys.executable, "-c", "print('\\x1b[32mgreen\\x1b[39m done')\nprint('two')"), tmp_path)], log)
    assert "green done" in log and not any("\x1b" in line for line in log)
    assert any(line.startswith("[setup] 1/1 colour: $ ") and "print(" not in line for line in log)     # no script in the log


def test_a_submodule_that_is_not_there_is_fetched(tmp_path, monkeypatch):
    """With real Git: a checkout whose tool folder is empty gets it by itself."""
    import shutil
    import subprocess

    git = shutil.which("git")
    if not git:
        pytest.skip("no git here")
    for number, (key, value) in enumerate({"protocol.file.allow": "always", "user.name": "t", "user.email": "t@example.org",
                                           "init.defaultBranch": "main"}.items()):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{number}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{number}", value)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "4")

    def run(*command: str, cwd: Path) -> None:
        subprocess.run([git, *command], cwd=cwd, check=True, capture_output=True)

    tool = tmp_path / "tool"
    tool.mkdir()
    run("init", "-q", cwd=tool)
    (tool / "package.json").write_text("{}")
    run("add", ".", cwd=tool)
    run("commit", "-qm", "tool", cwd=tool)
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    run("init", "-q", cwd=upstream)
    run("submodule", "add", "-q", str(tool), "externals/tool", cwd=upstream)
    run("commit", "-qm", "with the tool", cwd=upstream)
    checkout = tmp_path / "checkout"
    run("clone", "-q", str(upstream), str(checkout), cwd=tmp_path)             # as a plain `git clone` leaves it
    assert not (checkout / "externals" / "tool" / "package.json").exists()

    monkeypatch.setattr(provision, "ROOT", checkout)
    steps = provision.fetch_submodule("externals/tool")
    assert [step.title for step in steps] == ["fetch tool"]
    provision.run("demo", "Demo", steps, [])
    assert (checkout / "externals" / "tool" / "package.json").is_file()
    monkeypatch.setattr(provision, "ROOT", tmp_path / "no-checkout")
    assert provision.fetch_submodule("externals/tool") == []                 # not a Git checkout: nothing to fetch with
