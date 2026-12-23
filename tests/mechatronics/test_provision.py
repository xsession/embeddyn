"""The Lab sets its workspace tools up by itself (gui/provision.py): fetch, install, build; nobody is told to."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import provision
from embeddyn.mechatronics.gui.provision import Step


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
    for name in ("node", "npm"):                                             # an npm that only says what it is asked
        (node.parent / name).write_text("#!/bin/sh\necho npm $@\nmkdir -p node_modules\n")
        (node.parent / name).chmod(0o755)

    assert provision.stale("demo", source)
    dest, steps = provision.build_copy("demo", source, "npm", str(node))
    assert [step.title for step in steps] == ["copy its source", "install the packages", "build it", "note the build"]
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


def test_python_packages_are_added_without_moving_what_is_there():
    steps = provision.pip_install(sys.executable, ["pdfplumber>=0.10"])
    assert steps[-1].command[1:4] == ("-m", "pip", "install") and "--constraint" in steps[-1].command
    assert provision.pip_install(sys.executable, []) == []


def test_it_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("EMBEDDYN_AUTO_SETUP", "0")
    assert not provision.enabled()
    monkeypatch.delenv("EMBEDDYN_AUTO_SETUP")
    assert provision.enabled()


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
