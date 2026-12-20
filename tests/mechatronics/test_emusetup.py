"""The emulation environment builder (emusetup): env, scripts, VS Code entries, the Lab project from a pinout."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics import devboards, emusetup
from embeddyn.mechatronics.gui.document import graph_from_raw, project_from_graph
from embeddyn.mechatronics.gui.pins import home as configurator_home

BASH = shutil.which("bash") or "bash"                # by its path: Windows finds WSL's first
ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "examples" / "mechatronics" / "firmware" / "mspm0c1104-app"
PINOUT = APP / "lp_mspm0c1104.zpinproj"


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "app"
    folder.mkdir()
    (folder / "CMakeLists.txt").write_text("project(app C)\n")
    (folder / "build").mkdir()
    (folder / "build" / "app.elf").write_bytes(b"\x7fELF")
    return folder


def test_detect_names_this_python():
    found = emusetup.detect()
    assert Path(found["EMBEDDYN_PYTHON"]).name.startswith("python")
    text = emusetup.env_text({"RENODE_ENV": "/opt/r/env.sh", "RENODE_BIN": "/opt/r/renode", "EMBEDDYN_PYTHON": "py"})
    assert '[ -f "/opt/r/env.sh" ] && . "/opt/r/env.sh"' in text and "export RENODE_BIN=/opt/r/renode" in text
    assert "export ARM_GCC_PATH" in emusetup.env_text({}, example=True)


def test_setup_writes_the_debug_environment(project):
    vscode = project / ".vscode"
    vscode.mkdir()
    (vscode / "tasks.json").write_text(json.dumps({"version": "2.0.0", "tasks": [{"label": "mine", "type": "shell",
                                                                                   "command": "true"}]}))
    report = emusetup.setup("lp_mspm0c1104", project, "build/app.elf")
    assert {"env.sh", "env.sh.example", "debug.sh", "gdb.sh", "build.sh", "lab.yaml"} <= set(report["written"])
    for script in ("debug.sh", "gdb.sh", "build.sh"):
        subprocess.run([BASH, "-n", str(project / script)], check=True)
        assert os.access(project / script, os.X_OK)
    debug = (project / "debug.sh").read_text()
    assert "devboards debug lp_mspm0c1104" in debug and '--port "${GDB_PORT:-3333}"' in debug
    tasks = json.loads((vscode / "tasks.json").read_text())
    assert [t["label"] for t in tasks["tasks"]] == ["mine", "build", "renode: gdb server", "renode: build and run",
                                                   "renode: stop"]
    assert tasks["inputs"][0]["args"] == "renode: gdb server"
    # continuous emulation: F5 builds every time, the emulator starts only when it is not running yet
    by_label = {t["label"]: t for t in tasks["tasks"]}
    assert by_label["renode: build and run"]["dependsOn"] == ["build", "renode: gdb server"]
    assert by_label["renode: build and run"]["dependsOrder"] == "sequence"
    assert "dependsOn" not in by_label["renode: gdb server"] and by_label["renode: gdb server"]["isBackground"]
    (launch,) = json.loads((vscode / "launch.json").read_text())["configurations"]
    assert launch["type"] == "cortex-debug" and launch["servertype"] == "external"
    assert launch["request"] == "launch" and launch["overrideLaunchCommands"][0] == "monitor reset init"
    assert launch["executable"] == "${workspaceFolder}/build/app.elf" and launch["gdbPath"] == "${workspaceFolder}/gdb.sh"
    # Renode keeps running after the session; the next launch's reset loads the rebuilt ELF
    assert launch["preLaunchTask"] == "renode: build and run" and "postDebugTask" not in launch
    assert set((project / ".gitignore").read_text().split()) >= {"build/", "env.sh", "renode/lab.resc"}
    (project / "env.sh").write_text("export ARM_GCC_PATH=/mine\n")
    again = emusetup.setup("lp_mspm0c1104", project, "build/app.elf")
    assert "env.sh" in again["kept"] and (project / "env.sh").read_text() == "export ARM_GCC_PATH=/mine\n"
    assert len(json.loads((vscode / "launch.json").read_text())["configurations"]) == 1   # replaced, not doubled


def test_lab_project_without_a_pinout_is_the_board(project):
    emusetup.setup("lp_mspm0c1104", project, "build/app.elf")
    raw = yaml.safe_load((project / "lab.yaml").read_text())
    (name, spec), = raw["instances"].items()
    assert spec["options"]["firmware"] == "build/app.elf" and spec["options"]["board"] == "lp_mspm0c1104"
    nodes = {n["id"]: n for n in raw["metadata"]["gui"]["nodes"]}
    assert nodes[f"{name}_s1"]["channels"] == {"value": f"{name}.s1"}               # the board's button is wired
    project_from_graph(graph_from_raw(raw, project))


@pytest.mark.skipif(configurator_home() is None, reason="externals/pin_configurator is not checked out")
def test_pinout_becomes_lab_parts(project):
    board, assignments = emusetup.read_pinout(PINOUT)
    assert board == "lp_mspm0c1104"
    assert {a["pin_name"] for a in assignments} >= {"PA22", "PA16", "PA2", "PA25", "PA0", "PA11"}
    report = emusetup.setup("lp_mspm0c1104", project, "build/app.elf", pinout=PINOUT)
    assert any("I2C0 has no Lab part" in n for n in report["notes"])
    assert any("the board's own LED" in n for n in report["notes"])
    raw = yaml.safe_load((project / "lab.yaml").read_text())
    (name, spec), = raw["instances"].items()
    bindings = {b["signal"]: b for b in spec["options"]["inline_bindings"]}
    pwm = bindings[f"{name}.pwm"]
    assert pwm["property"] == "register_ratio" and pwm["address"] == 0x40860000 + 0x1810
    assert pwm["denominator_address"] == 0x40860000 + 0x1808 and (pwm["scale"], pwm["offset"]) == (-1.0, 1.0)
    pot = bindings[f"{name}.pot"]
    assert pot["property"] == "sysbus" and pot["address"] == devboards.FEED_BASE and pot["float32"] is True
    assert spec["options"]["script"] == "renode/lab.resc"
    feeds = (project / "renode" / "lab-feeds.repl").read_text()
    assert 'targets: "sysbus.adc0.SetChannelVoltage(2)"' in feeds and "PropertyFeed @ sysbus 0xF0800000" in feeds
    assert f"include @{devboards.board('lp_mspm0c1104').script.resolve()}" in (project / "renode" / "lab.resc").read_text()
    nodes = {n["id"]: n for n in raw["metadata"]["gui"]["nodes"]}
    assert nodes[f"{name}_pot"]["part"] == "slider" and nodes[f"{name}_pwm"]["part"] == "gauge"
    project_from_graph(graph_from_raw(raw, project))


def test_generate_request_is_a_pinout_too(tmp_path):
    request = {"board": "lp_mspm0c1104", "assignments": [
        {"pin_name": "PA6", "af_name": "GPIOA6", "peripheral": "gpioa", "signal": "6", "direction": "in",
         "custom_name": "LIMIT", "bias_pull_up": True}]}
    path = tmp_path / "pins.json"
    path.write_text(json.dumps(request))
    board, assignments = emusetup.read_pinout(path)
    b = devboards.board(board)
    bindings, signals, nodes, notes = emusetup.pinout_parts(b, "mcu", assignments, {})
    assert bindings == [{"signal": "mcu.limit", "object": "sysbus.iomux", "pin": 6, "property": "gpio", "invert": True,
                         "direction": "input", "label": "LIMIT (PA6)"}]
    assert nodes[0]["part"] == "switch" and signals["mcu.limit"]["domain"] == "environment"


def test_cli_setup(project, capsys):
    assert devboards.main(["setup", "lp_mspm0c1104", str(project), "--elf", "build/app.elf", "--port", "3334"]) == 0
    assert "wrote debug.sh" in capsys.readouterr().out
    assert "localhost:3334" in (project / ".vscode" / "launch.json").read_text()
    if configurator_home() is not None:                   # --pinout relative to the project, like --elf
        shutil.copy(PINOUT, project / "pins.zpinproj")
        assert devboards.main(["setup", "lp_mspm0c1104", str(project), "--elf", "build/app.elf",
                               "--pinout", "pins.zpinproj", "--force"]) == 0
        assert "pot" in (project / "lab.yaml").read_text()


@pytest.mark.skipif(not devboards.renode_executable() or not (APP / "build" / "lp_mspm0c1104.elf").is_file(),
                    reason="needs Renode and the built mspm0c1104-app")
def test_the_app_runs_in_the_lab_with_its_pinout(tmp_path):
    """The built example firmware in the generated Lab project: LED1 blinks, PWM ramps, the ADC reads the slider."""
    if os.environ.get("EMBEDDYN_SKIP_RENODE"):
        pytest.skip("EMBEDDYN_SKIP_RENODE")
    project = tmp_path / "app"
    shutil.copytree(APP, project, ignore=shutil.ignore_patterns(".vscode", "env.sh"))
    emusetup.setup("lp_mspm0c1104", project, "build/lp_mspm0c1104.elf", pinout=project / "lp_mspm0c1104.zpinproj",
                   force=True)
    from embeddyn.mechatronics.gui.document import load_graph
    from embeddyn.mechatronics.gui.session import RunSession
    raw = yaml.safe_load((project / "lab.yaml").read_text())
    raw["duration_seconds"] = 1.2
    (project / "short.yaml").write_text(yaml.safe_dump(raw))
    graph = load_graph(project / "short.yaml")
    session = RunSession(graph, mock=False)
    session.start()
    session.join(240)
    assert session.status == "done", session.error
    console = [e["payload"] for e in session.events_since(0)[0] if e.get("topic", "").endswith("console")]
    assert any("adc=511" in line for line in console), console[-3:]
    names = session.names
    led = [row[names.index("mspm0c1104.led1") + 1] for row in session.rows]
    assert len(set(led)) == 2


def test_user_env_is_written_and_loaded_by_run_sh(tmp_path, monkeypatch):
    renode_dir = tmp_path / "renode-build" / "renode"
    (renode_dir / "platforms" / "boards").mkdir(parents=True)
    exe = renode_dir / "renode"
    exe.write_text("#!/bin/sh\n")
    (tmp_path / "renode-build" / "env.sh").write_text("export DOTNET_ROOT=/x\n")
    monkeypatch.delenv("RENODE_BIN", raising=False)
    path, values = emusetup.write_user_env(str(exe), tmp_path / "cfg" / "embeddyn" / "env.sh")
    assert values["RENODE_BIN"] == str(exe.resolve())
    assert values["RENODE_ENV"] == str(tmp_path / "renode-build" / "env.sh")
    text = path.read_text()
    assert text.startswith("# Generated by `python -m embeddyn.mechatronics.devboards user-env`.")
    assert "EMBEDDYN_PYTHON" not in text
    shell = subprocess.run([BASH, "-c", f'set -euo pipefail; . "{path}"; echo "$RENODE_BIN $DOTNET_ROOT"'],
                           capture_output=True, text=True, check=True)
    assert shell.stdout.split() == [str(exe.resolve()), "/x"]
    run_sh = (ROOT / "run.sh").read_text()
    assert '. "$user_env"' in run_sh and "embeddyn/env.sh" in run_sh


@pytest.mark.skipif(configurator_home() is None, reason="externals/pin_configurator is not checked out")
def test_parts_right_of_a_wide_board_clear_it(project):
    """Long pin labels widen the board node (gui/static/schematic.js): the LED, console and gauge move right."""
    emusetup.setup("lp_mspm0c1104", project, "build/app.elf", pinout=PINOUT)
    raw = yaml.safe_load((project / "lab.yaml").read_text())
    (name, spec), = raw["instances"].items()
    width = emusetup._board_width(spec["options"]["inline_bindings"], True)
    assert width > 250
    labels = [b["label"] for b in spec["options"]["inline_bindings"]]
    assert "POT (PA25, ADC0 ch2, V)" in labels and "PWM (PA2, TIMA0 CCP0)" in labels
    layout = raw["metadata"]["gui"]["layout"]
    right = [xy[0] for node, xy in layout.items() if node != name and xy[0] > 0]
    assert right and min(right) >= width + 40


def test_setup_writes_windows_helpers(project):
    report = emusetup.setup("lp_mspm0c1104", project, "build/app.elf")
    for name in ("env.cmd", "env.cmd.example", "debug.cmd", "gdb.cmd", "build.cmd"):
        assert name in report["written"], name
    debug = (project / "debug.cmd").read_bytes().decode("utf-8")
    assert "\r\n" in debug and "build\\app.elf" in debug and "--port %GDB_PORT% --run" in debug
    env = (project / "env.cmd").read_text(encoding="utf-8")
    assert "RENODE_ENV" not in env and '@set "EMBEDDYN_PYTHON=' in env
    tasks = json.loads((project / ".vscode" / "tasks.json").read_text(encoding="utf-8"))["tasks"]
    by_label = {t["label"]: t for t in tasks}
    assert by_label[emusetup.TASK_BUILD]["windows"]["command"] == ".\\build.cmd"
    assert by_label[emusetup.TASK_SERVER]["windows"]["command"] == ".\\debug.cmd"
    launch = json.loads((project / ".vscode" / "launch.json").read_text(encoding="utf-8"))["configurations"][0]
    assert launch["windows"]["gdbPath"].endswith("arm-none-eabi-gdb.exe")
    assert "env.cmd" in (project / ".gitignore").read_text(encoding="utf-8").splitlines()
