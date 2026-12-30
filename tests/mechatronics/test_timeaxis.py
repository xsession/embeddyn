"""The Analyzer's time axis (gui/static/timeaxis.js): round ticks, times that tell them apart, a window that stays inside."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[2] / "embeddyn/mechatronics/gui/static/timeaxis.js"
NODE = shutil.which("node") or shutil.which("node", path=os.path.expanduser("~/tools/node/bin"))
pytestmark = pytest.mark.skipif(NODE is None, reason="no node")


def js(expression):
    code = f"import * as a from {json.dumps(MODULE.as_uri())}; console.log(JSON.stringify({expression}));"
    return json.loads(subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)


def test_ticks_are_round_and_have_room():
    for span in (20, 2.58, 0.013, 4.2e-5, 1e-6):
        step = js(f"a.tickStep({span}, 800)")
        assert f"{step:e}"[0] in "125" and 800 * step / span >= 90 * (1 - 1e-9) and len(js(f"a.ticks(0, {span}, {step})")) >= 3
    assert js("a.ticks(1.13, 1.47, 0.1)") == pytest.approx([1.2, 1.3, 1.4])


def test_neighbouring_ticks_never_read_the_same():
    for t0, t1 in ((0, 3), (1.2345, 1.2346), (0, 0.004), (0.00012, 0.00013), (1.7e9, 1.7e9 + 2)):
        names = js(f"a.ticks({t0}, {t1}, a.tickStep({t1 - t0}, 700)).map(t => a.stamp(t, a.tickStep({t1 - t0}, 700), a.unitOf({t1}, a.tickStep({t1 - t0}, 700))))")
        assert len(names) == len(set(names)) > 1, names
    assert js("[a.stamp(0, 0.5), a.stamp(0.0125, 0.0005), a.lasting(0.0000125), a.lasting(1.45)]") == ["0.0 s", "12.5 ms", "12.5 µs", "1.45 s"]


def test_zooming_keeps_the_time_under_the_pointer_and_stays_inside():
    a, b = js("a.zoomed([0, 10], 0.5, 8)")
    assert (a, b) == (4, 9)
    assert js("a.bounded([-3, 2], [0, 10])") == [0, 5] and js("a.bounded([8, 12], [0, 10])") == [6, 10]
    assert js("a.bounded([0, 30], [0, 10])") is None
    a, b = js("a.bounded([5, 5 + 1e-9], [0, 10])")
    assert b - a == pytest.approx(1e-6)
