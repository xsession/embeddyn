"""The arrangement of the Instruments page (gui/static/instrumentlayout.js): everything in view, nothing on top of another."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "embeddyn/mechatronics/gui/static/instrumentlayout.js"
NODE = shutil.which("node") or shutil.which("node", path=os.path.expanduser("~/tools/node/bin"))
pytestmark = pytest.mark.skipif(not NODE, reason="node is not installed")


def control(name, order):
    return {"id": name, "order": order, "control": True, "min": [150, 52], "ideal": [260, 52], "keep": False, "grow": 0, "weight": 1, "pin": None}


def view(name, order, least, usual, weight, keep=False):
    return {"id": name, "order": order, "control": False, "min": least, "ideal": usual, "keep": keep, "grow": 1, "weight": weight, "pin": None}


TRACKER = [view("map", 0, [200, 140], [750, 420], 3), view("base", 1, [150, 110], [400, 260], 2, True), view("tracker", 2, [150, 110], [400, 260], 2, True),
           *(control(name, k + 3) for k, name in enumerate(("meter", "east", "north", "satellites", "loss"))),
           view("console 1", 8, [220, 96], [600, 230], 2.5), view("console 2", 9, [220, 96], [600, 230], 2.5), control("reset", 10)]


def arrange(calls):
    program = f"import {{ layout }} from {json.dumps(SCRIPT.as_uri())};\nlet before = null; const out = [];\n" \
              f"for (const [items, w, h, how] of {json.dumps(calls)}) {{ const r = layout(items, w, h, {{ before, ...how }}); before = r.plan; out.push(r); }}\n" \
              "console.log(JSON.stringify(out));"
    done = subprocess.run([NODE, "--input-type=module", "-e", program], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def in_order(rects, width):
    """Inside the page and none over another."""
    boxes = list(rects.values())
    for k, a in enumerate(boxes):
        assert a["x"] >= 0 and a["y"] >= 0 and a["x"] + a["w"] <= width + 0.01
        for b in boxes[:k]:
            assert a["x"] + a["w"] <= b["x"] + 0.01 or b["x"] + b["w"] <= a["x"] + 0.01 or a["y"] + a["h"] <= b["y"] + 0.01 or b["y"] + b["h"] <= a["y"] + 0.01


@pytest.mark.parametrize("size", [(1326, 262), (1000, 300), (1240, 570), (1900, 400)])
def test_all_of_a_project_is_to_be_seen_at_once(size):
    made, = arrange([[TRACKER, *size, {}]])
    assert len(made["rects"]) == len(TRACKER) and made["height"] <= size[1] + 0.01
    in_order(made["rects"], size[0])
    for item in TRACKER:
        assert made["rects"][item["id"]]["h"] >= item["min"][1] - 0.01


def test_a_narrow_page_scrolls_instead_of_squeezing():
    made, = arrange([[TRACKER, 360, 300, {}]])
    assert made["height"] > 300
    in_order(made["rects"], 360)
    assert all(made["rects"][item["id"]]["w"] >= item["min"][0] for item in TRACKER)


def test_a_dragged_card_has_its_size_and_the_others_stay_in_their_columns():
    dragged = [{**item, "pin": {"w": 500, "h": 180}} if item["id"] == "map" else item for item in TRACKER]
    first, second = arrange([[TRACKER, 1326, 262, {}], [dragged, 1326, 262, {"hold": True}]])
    assert (second["rects"]["map"]["w"], second["rects"]["map"]["h"]) == (500, 180)
    assert first["plan"]["columns"] == second["plan"]["columns"]
    in_order(second["rects"], 1326)


def test_a_little_wider_page_does_not_shuffle_the_cards():
    first, second = arrange([[TRACKER, 1326, 262, {}], [TRACKER, 1340, 270, {}]])
    assert first["plan"]["columns"] == second["plan"]["columns"]


def test_one_or_none():
    alone, nothing = arrange([[TRACKER[:1], 800, 300, {}], [[], 800, 300, {}]])
    assert alone["rects"]["map"] == {"x": 0, "y": 0, "w": 800, "h": 300}
    assert nothing["rects"] == {}


def test_what_all_names_begin_with_is_left_out():
    cases = [["cat_ball_motion", "cat_ball_says", "cat_ball_tof"], ["Car: signal", "Gate: signal", "Car: button"], ["tracker_a", "tracker_b"], ["cat_ball", "cat_ball_a", "cat_ball_b"]]
    done = subprocess.run([NODE, "--input-type=module", "-e", f"import {{ shared }} from {json.dumps(SCRIPT.as_uri())}; console.log(JSON.stringify({json.dumps(cases)}.map(shared)));"],
                          capture_output=True, text=True, timeout=60)
    assert json.loads(done.stdout) == ["cat_ball_", "", "", ""], done.stderr
