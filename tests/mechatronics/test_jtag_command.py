"""The command that starts an emulated JTAG chain, and the generated part tables."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from embeddyn.mechatronics import jtag

ROOT = Path(__file__).resolve().parents[2]


def test_a_part_number_finds_its_entry():
    assert jtag.known("XC7A100T-2FGG484C") == "xc7a100" and jtag.known("xc7s50csga324") == "xc7s50"
    assert jtag.known("GW2A-18C") and jtag.known("74HC00") is None


def test_the_chain_becomes_a_platform():
    text = jtag.platform(["xc7a100tfgg484+MT25QL256ABA", "xcf04s"])
    assert "jtag_0: Parts.Jtag.JtagDevice @ jtag 0" in text and "jtag_0_flash: Parts.SerialNorFlash @ jtag_0" in text
    assert "jtag_1: Parts.Jtag.JtagDevice @ jtag 1" in text and "jtag_1_flash" not in text
    for wrong in ("ne555", 'xc7a100t"\n', "xc7a100t+x y"):
        with pytest.raises(ValueError):
            jtag.platform([wrong])


def test_the_list(capsys):
    assert jtag.main(["--list", "W25Q"]) == 0 and "W25Q128" in capsys.readouterr().out


@pytest.mark.parametrize("tool", ["jtag_parts.py", "serial_flash_chips.py"])
def test_the_tables_are_those_of_the_loader(tool):
    if not (ROOT / "externals/openFPGALoader/src/utils/part.hpp").is_file() \
            or not (ROOT / "externals/renode/src/Infrastructure/src/Emulator/Peripherals/Peripherals/Parts/Jtag").is_dir():
        pytest.skip("needs the openFPGALoader and Renode submodules")
    done = subprocess.run([sys.executable, str(ROOT / "tools" / tool), "--check"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
