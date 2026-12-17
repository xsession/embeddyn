"""CHSM's CANopen module as firmware on two emulated STM32L476 that share a CAN bus.

The master (node 1) boots the pump (node 5) the CiA 302 way, sends its speed set point by PDO and SYNC, and reads
speed, temperature and pressure back by PDO; the pump reports an over-temperature emergency and takes it back.
Opt-in: set RENODE_BIN and build the firmware (`make -C examples/mechatronics/firmware/canopen-chsm-l476`).
"""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "examples/mechatronics/renode/canopen-chsm-l476.resc"
FIRMWARE = [ROOT / "examples/mechatronics/firmware/canopen-master-l476.elf",
            ROOT / "examples/mechatronics/firmware/canopen-pump-l476.elf"]
RENODE = os.environ.get("RENODE_BIN")

pytestmark = pytest.mark.skipif(not RENODE or not all(f.exists() for f in FIRMWARE),
                                reason="set RENODE_BIN and build the CANopen example firmware")


def _speeds(text: str) -> list[int]:
    return [int(line.split()[2]) for line in text.splitlines() if line.startswith("master: speed")]


def test_master_runs_the_pump(tmp_path):
    master, pump = tmp_path / "master.txt", tmp_path / "pump.txt"
    (tmp_path / "run.resc").write_text("\n".join([
        f"include @{SCRIPT}",
        'mach set "master"', f"sysbus.usart2 CreateFileBackend @{master} true",
        'mach set "pump"', f"sysbus.usart2 CreateFileBackend @{pump} true",
        'emulation RunFor "11"', "quit", ""]), encoding="utf-8")
    subprocess.run([RENODE, "--disable-gui", "--plain", "--console", "-e", f"include @{tmp_path / 'run.resc'}"],
                   timeout=900, capture_output=True, stdin=subprocess.DEVNULL, check=False)
    told = master.read_text(encoding="utf-8").replace("\r", "")
    done = pump.read_text(encoding="utf-8").replace("\r", "")

    assert "master: node 5 identifying\nmaster: node 5 configuring\nmaster: node 5 running" in told
    assert "lost" not in told and "wrong" not in told and "refused" not in told
    assert "pump: state 05" in done                          # operational
    assert "pump: set 1500" in done and "pump: set -800" in done
    speeds = _speeds(told)
    assert max(speeds) == 1500                               # 500 rpm/s up to the set point, by PDO both ways
    assert speeds[-1] == 0
    assert "master: emcy from 5 code 4210 register 09" in told   # temperature, generic error bits
    assert "master: emcy from 5 code 0000 register 00" in told   # and back again
    assert "pressure 150" in told                            # 3.0 bar written by SDO at configuration, times full speed
