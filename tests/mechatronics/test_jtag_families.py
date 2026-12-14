"""Every maker's JTAG parts programmed by the real openFPGALoader: the case scripts in tests/mechatronics/jtag.

Opt-in as test_jtag_chain.py: needs ``RENODE_BIN`` and ``OPENFPGALOADER``. A case takes between seconds and minutes.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent / "jtag"
LOADER = os.environ.get("OPENFPGALOADER") or shutil.which("openFPGALoader")
pytestmark = pytest.mark.skipif(not os.environ.get("RENODE_BIN") or not LOADER, reason="needs RENODE_BIN and openFPGALoader")


def cases() -> list[tuple[str, str]]:
    found = []
    for script in sorted(HERE.glob("*.py")):
        table = re.search(r"^TESTS = dict\((.*?)\)$", script.read_text(encoding="utf-8"), re.M | re.S)
        found += [(script.name, name) for name in re.findall(r"(\w+)=", table[1])] if table else []
    return found


@pytest.mark.parametrize("script,case", cases())
def test_the_tool_programs_the_family(script, case, tmp_path):
    done = subprocess.run([sys.executable, str(HERE / script), str(tmp_path), case], capture_output=True, text=True, timeout=1500,
                          env={**os.environ, "OPENFPGALOADER": str(LOADER)})
    if done.returncode == 77:
        pytest.skip(re.findall(r"^SKIPPED .*", done.stdout, re.M)[-1])
    assert done.returncode == 0 and " passed" in done.stdout, (done.stdout + done.stderr)[-4000:]
