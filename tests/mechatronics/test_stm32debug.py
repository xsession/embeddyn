"""STM32 hardware debugging: family table, OpenOCD configuration, cortex-debug launch, project setup.

The hardware test is opt-in: EMBEDDYN_STM32_HW="<part>:<ST-LINK serial>[,<part>:<serial>...]" and an openocd on the
path (or OPENOCD_BIN). It only reads: no halt, nothing written.
"""
from __future__ import annotations

import json
import os
import shutil

import pytest

from embeddyn.mechatronics import stm32debug

POPULAR = ["STM32F103C8", "STM32F411CE", "STM32F030F4", "STM32G431KB", "STM32L476RG", "STM32H743ZI", "STM32G071RB",
           "STM32F746NG", "STM32WB55RG", "STM32U585AI", "STM32H723ZG", "STM32H750VB", "STM32H747XI", "STM32L072CZ",
           "STM32WLE5JC", "STM32F205RG", "STM32C031C6", "STM32U083RC", "STM32H7S3L8", "STM32N657X0", "STM32WBA52CG",
           "STM32L152RE", "STM32L151CB", "STM32H563ZI", "STM32L552ZE", "STM32H7A3ZI", "STM32F303K8", "STM32F103RG", "STM32WB5MMG"]


@pytest.mark.parametrize("part, target", [
    ("STM32F103C8", "target/stm32f1x.cfg"), ("STM32F103RG", "target/stm32xl.cfg"),
    ("STM32H743ZI", "target/stm32h7x_dual_bank.cfg"), ("STM32H750VB", "target/stm32h7x.cfg"),
    ("STM32H723ZG", "target/stm32h7x.cfg"), ("STM32H7A3ZI", "target/stm32h7x_dual_bank.cfg"),
    ("STM32H7S3L8", "target/stm32h7rsx.cfg"), ("STM32L073RZ", "target/stm32l0_dual_bank.cfg"),
    ("STM32L053R8", "target/stm32l0.cfg"), ("STM32L152RE", "target/stm32l1x_dual_bank.cfg"),
    ("STM32L151CB", "target/stm32l1.cfg"), ("stm32g071rb", "target/stm32g0x.cfg"), ("L476RG", "target/stm32l4x.cfg"),
    ("STM32WBA55CG", "target/stm32wba5x.cfg"), ("STM32H563ZI", "target/stm32h5x.cfg"), ("STM32H503RB", "target/stm32h5x.cfg"), ("STM32MP157C", "target/st/stm32mp15x.cfg"),
])
def test_family_target(part: str, target: str) -> None:
    assert stm32debug.family(part).target == target


def test_popular_parts_have_a_target_file() -> None:
    tcl = stm32debug.scripts()
    for part in POPULAR:
        f = stm32debug.family(part)
        assert f is not None and f.target, part
        if tcl is not None:
            assert (tcl / f.target).is_file(), (part, f.target)


def test_missing_families_say_so() -> None:
    assert stm32debug.family("STM32WB09KE").target == ""
    with pytest.raises(ValueError, match="no target file"):
        stm32debug.config_text("STM32WB09KE")
    with pytest.raises(ValueError, match="not an STM32"):
        stm32debug.config_text("ATSAMD21G18")


def test_config_and_launch() -> None:
    text = stm32debug.config_text("STM32L476RG", serial="066AFF535550755187052733", speed=4000)
    lines = text.splitlines()
    assert lines.index("source [find interface/stlink.cfg]") < lines.index("transport select swd") \
        < lines.index("source [find target/stm32l4x.cfg]")
    assert "adapter serial 066AFF535550755187052733" in lines and "adapter speed 4000" in lines
    assert "STLINK_SERIAL" in stm32debug.config_text("STM32L476RG")          # chosen later by variable
    entry = stm32debug.launch("STM32L476RG", "${workspaceFolder}/build/app.elf", "openocd-stlink.cfg", serial="ABC")
    assert entry["servertype"] == "openocd" and entry["request"] == "launch"
    assert entry["configFiles"] == ["openocd-stlink.cfg"]
    assert entry["openOCDPreConfigLaunchCommands"] == ["set STLINK_SERIAL ABC"]


def test_dev_ids() -> None:
    assert stm32debug.describe(0x10076415) == "STM32L47x/L48x"
    assert stm32debug.describe(0x20006460) == "STM32G07x/G08x"
    assert stm32debug.describe(0x123).startswith("unknown")


def test_probes_never_fail() -> None:
    assert isinstance(stm32debug.probes(), list)


def test_setup_writes_the_st_link_launch(tmp_path) -> None:
    from embeddyn.mechatronics import emusetup
    result = emusetup.setup("nucleo_l476rg", tmp_path, "build/app.elf")
    assert "openocd-stlink.cfg" in result["written"]
    assert "target/stm32l4x.cfg" in (tmp_path / "openocd-stlink.cfg").read_text(encoding="utf-8")
    names = {c["name"]: c for c in json.loads((tmp_path / ".vscode" / "launch.json").read_text())["configurations"]}
    assert names["NUCLEO-L476RG (ST-LINK)"]["servertype"] == "openocd"
    assert names["NUCLEO-L476RG (Renode)"]["servertype"] == "external"


def test_written_launch_builds_first(tmp_path) -> None:
    (tmp_path / "Debug").mkdir()
    (tmp_path / "Debug" / "makefile").write_text("all:\n", encoding="utf-8")
    vscode = tmp_path / ".vscode"
    vscode.mkdir()
    (vscode / "tasks.json").write_text(json.dumps({"version": "2.0.0", "tasks": [
        {"label": "mine", "type": "shell", "command": "true"},
        {"label": "build", "type": "shell", "command": "old"}]}), encoding="utf-8")
    written = stm32debug.write(tmp_path, "STM32L476RG", "${workspaceFolder}/Debug/app.elf")
    assert vscode / "tasks.json" in written
    tasks = {t["label"]: t for t in json.loads((vscode / "tasks.json").read_text())["tasks"]}
    assert tasks["build"]["command"] == "make -C Debug all" and "mine" in tasks
    (entry,) = json.loads((vscode / "launch.json").read_text())["configurations"]
    assert entry["preLaunchTask"] == "build"


def test_build_command_choice(tmp_path) -> None:
    assert stm32debug.build_command(tmp_path) is None
    (tmp_path / "Makefile").write_text("", encoding="utf-8")
    assert stm32debug.build_command(tmp_path) == "make"
    (tmp_path / "CMakeLists.txt").write_text("", encoding="utf-8")
    assert stm32debug.build_command(tmp_path).startswith("cmake -S . -B build")
    (tmp_path / "build.sh").write_text("", encoding="utf-8")
    assert stm32debug.build_command(tmp_path) == "./build.sh"
    # nothing found and no --build: the launch is written without a build step
    bare = tmp_path / "bare"
    stm32debug.write(bare, "STM32L476RG", "app.elf")
    assert "preLaunchTask" not in json.loads((bare / ".vscode" / "launch.json").read_text())["configurations"][0]
    stm32debug.write(bare, "STM32L476RG", "app.elf", build="ninja -C out")
    assert json.loads((bare / ".vscode" / "tasks.json").read_text())["tasks"][0]["command"] == "ninja -C out"


HW = [item.split(":", 1) for item in os.environ.get("EMBEDDYN_STM32_HW", "").split(",") if ":" in item]


@pytest.mark.skipif(not HW or not (os.environ.get("OPENOCD_BIN") or shutil.which("openocd")),
                    reason="EMBEDDYN_STM32_HW and openocd: opt-in hardware check")
@pytest.mark.parametrize("part, serial", HW)
def test_hardware_read_only(part: str, serial: str) -> None:
    found = stm32debug.identify(serial)
    assert found["ok"], found
    checked = stm32debug.check(part, serial)
    assert checked["ok"], checked.get("output")
    assert checked["idcode"] == found["idcode"]
