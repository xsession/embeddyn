"""One schematic group used many times (gui/groups.py)."""
from __future__ import annotations

import copy
import time
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import groups
from embeddyn.mechatronics.gui.document import graph_from_raw, load_graph, project_from_graph, raw_from_graph

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "mechatronics"


def servo(members=("servo", "scope")):
    graph = load_graph(EXAMPLES / "rc-servo-lab.yaml")
    graph["view"]["groups"] = [{"id": "g1", "label": "Axis", "members": list(members)}]
    return graph


def node(graph, name):
    return next(n for n in graph["nodes"] if n["id"] == name)


def group(graph, n):
    return next(g for g in graph["view"]["groups"] if g.get("reuse", {}).get("n") == n)


def again(graph):
    """Saved and opened."""
    path = Path(graph["path"])
    fresh = graph_from_raw(raw_from_graph(graph), path.parent, path)
    fresh["path"] = str(path)
    return fresh


def test_copies_have_their_own_signals_and_the_same_feed():
    before = servo()
    out = groups.copies(before, "hand:g1", 3)["graph"]
    assert [g["label"] for g in out["view"]["groups"]] == ["Axis 1", "Axis 2", "Axis 3"]
    first, third = node(out, "servo")["spec"]["options"], node(out, "servo_3")["spec"]["options"]
    assert first["outputs"]["angle_deg"] == "servo.angle_deg" and third["outputs"]["angle_deg"] == "servo_3.angle_deg"
    assert third["inputs"] == first["inputs"]                 # fed by the same outside parts
    assert out["signals"]["servo_3.angle_deg"] == out["signals"]["servo.angle_deg"]
    made = [p["signal"] for n in out["nodes"] for p in n["ports"] if p["direction"] == "out" and p.get("signal")]
    assert len(made) == len(set(made))                        # nothing has two drivers
    probe = lambda name: sorted(w["source"]["node"] for w in out["wires"] if w["target"]["node"] == name)      # noqa: E731
    assert probe("scope_2") == [n + "_2" if n == "servo" else n for n in probe("scope")]
    project_from_graph(out)                                  # a valid project
    assert groups.sync(again(out)) == {"changed": 0}          # and nothing to do after saving and opening it
    more = groups.copies(again(out), "g1", 5)["graph"]
    assert len(more["view"]["groups"]) == 5 and len(more["view"]["blocks"]) == 1
    alone = groups.copies(before, "g1", 2, outside="open")["graph"]
    assert "inputs" not in node(alone, "servo_2")["spec"]["options"]


def test_an_edit_of_one_copy_is_in_all_but_connections_and_own_edits_stay():
    out = groups.copies(servo(), "g1", 4)["graph"]
    # copy 4 keeps its own edits; copy 2 is fed by something else; copy 3 is edited
    group(out, 4)["reuse"]["only"] = True
    node(out, "servo_4")["spec"]["options"].setdefault("parameters", {})["own_value"] = 7
    feed = next(iter(node(out, "servo_2")["spec"]["options"]["inputs"]))
    node(out, "servo_2")["spec"]["options"]["inputs"][feed] = "elsewhere"
    out["signals"]["elsewhere"] = {"domain": "environment", "unit": "", "initial": 0}
    node(out, "servo_3")["spec"]["options"].setdefault("parameters", {})["stall_torque"] = 0.77
    node(out, "scope_3")["settings"]["window"] = 9
    done = groups.sync(out, group(out, 3)["id"])
    out = done["graph"]
    assert done["changed"] == 3 and "4 copies" in done["said"]
    for name in ("servo", "servo_2", "servo_3", "servo_4"):
        assert node(out, name)["spec"]["options"]["parameters"]["stall_torque"] == 0.77
    assert [node(out, n)["settings"]["window"] for n in ("scope", "scope_2", "scope_4")] == [9, 9, 9]
    assert node(out, "servo_4")["spec"]["options"]["parameters"]["own_value"] == 7
    assert "own_value" not in node(out, "servo")["spec"]["options"]["parameters"]
    assert node(out, "servo_2")["spec"]["options"]["inputs"][feed] == "elsewhere" != node(out, "servo")["spec"]["options"]["inputs"][feed]
    assert groups.sync(out) == {"changed": 0}


def test_a_part_added_to_or_taken_from_one_copy_is_so_in_all():
    out = groups.copies(servo(), "g1", 3)["graph"]
    fresh = copy.deepcopy(node(out, "scope_2"))
    fresh.update(id="meter", label="meter", x=fresh["x"] + 50)
    for port in fresh["ports"]:
        port["signal"] = "servo_2.speed" if port is fresh["ports"][0] else None
    out["nodes"].append(fresh)
    group(out, 2)["members"].append("meter")
    out = groups.sync(out, group(out, 2)["id"])["graph"]
    ids = {n["id"] for n in out["nodes"]}
    assert {"meter", "meter_1", "meter_3"} <= ids
    assert [node(out, n)["ports"][0]["signal"] for n in ("meter_1", "meter", "meter_3")] == ["servo.speed", "servo_2.speed", "servo_3.speed"]
    out["nodes"] = [n for n in out["nodes"] if n["id"] != "scope_3"]
    out = groups.sync(out, group(out, 3)["id"])["graph"]
    assert not {"scope", "scope_2", "scope_3"} & {n["id"] for n in out["nodes"]}
    # a whole copy deleted is only that copy gone
    out["nodes"] = [n for n in out["nodes"] if n["id"] not in ("servo_3", "meter_3")]
    out = groups.sync(out)["graph"]
    assert len(out["view"]["groups"]) == 2 and {"servo", "servo_2", "meter", "meter_1"} <= {n["id"] for n in out["nodes"]}


def test_connection_points_are_the_same_on_every_copy():
    graph = servo()
    graph["view"]["groups"][0]["ports"] = [{"name": "angle", "node": "servo", "port": "angle_deg"}]
    out = groups.copies(graph, "g1", 2)["graph"]
    assert group(out, 2)["ports"] == [{"name": "angle", "node": "servo_2", "port": "angle_deg"}]
    group(out, 2)["ports"].append({"name": "speed", "node": "servo_2", "port": "speed"})
    out = groups.sync(out, group(out, 2)["id"])["graph"]
    assert group(out, 1)["ports"][1] == {"name": "speed", "node": "servo", "port": "speed"}


def test_a_group_with_a_renode_board_and_a_bindings_file(tmp_path):
    (tmp_path / "b.yaml").write_text("bindings:\n  - {signal: mcu.led, direction: output, object: sysbus.gpioA, property: gpio_state, pin: 5}\n"
                                     "  - {signal: mcu.key, direction: input, object: sysbus.gpioA, property: gpio, pin: 6}\n", encoding="utf-8")
    raw = {"name": "x", "instances": {"mcu": {"domain": "firmware", "options": {"backend": "renode", "board": "mcu", "port": 1234, "bindings": "b.yaml",
           "can": {"publish": "can1", "subscribe": "can1"}, "uarts": [{"name": "u", "peripheral": "sysbus.uart1", "signal": "mcu.console"}]}}},
           "signals": {"mcu.led": {"domain": "firmware"}, "mcu.key": {"domain": "firmware"}},
           "metadata": {"gui": {"nodes": [{"id": "key", "kind": "source", "part": "switch", "settings": {}, "ports": [{"name": "value", "direction": "out"}],
                                           "channels": {"value": "mcu.key"}}],
                                "view": {"groups": [{"id": "g1", "label": "Node", "members": ["mcu", "key", "bus_can1"]}]}}}}
    graph = graph_from_raw(raw, tmp_path, tmp_path / "x.yaml")
    out = groups.copies(graph, "g1", 2)["graph"]
    options = node(out, "mcu_2")["spec"]["options"]
    assert "port" not in options and options["board"] == "mcu" and "bindings" not in options
    assert [b["signal"] for b in options["inline_bindings"]] == ["mcu_2.led", "mcu_2.key"]
    assert options["uarts"][0]["signal"] == "mcu_2.console" and options["can"] == {"publish": "can1_2", "subscribe": "can1_2"}
    assert node(out, "key_2")["ports"][0]["signal"] == "mcu_2.key" and "bus_can1_2" in group(out, 2)["members"]
    assert node(out, "mcu")["spec"]["options"]["port"] == 1234 and groups.sync(out) == {"changed": 0}
    # a bus that others are on too stays one bus
    raw["instances"]["other"] = {"domain": "firmware", "options": {"backend": "renode", "can": {"publish": "can1"}}}
    out = groups.copies(graph_from_raw(raw, tmp_path, tmp_path / "x.yaml"), "g1", 3)["graph"]
    assert node(out, "mcu_3")["spec"]["options"]["can"]["publish"] == "can1"


def test_123_copies():
    start = time.perf_counter()
    out = groups.copies(servo(), "g1", 123)["graph"]
    assert len(out["view"]["groups"]) == 123 and len({n["id"] for n in out["nodes"]}) == len(out["nodes"])
    node(out, "servo_77")["spec"]["options"].setdefault("parameters", {})["stall_torque"] = 1.5
    out = groups.sync(out, group(out, 77)["id"])["graph"]
    assert all(node(out, f"servo_{n}")["spec"]["options"]["parameters"]["stall_torque"] == 1.5 for n in range(2, 124))
    assert time.perf_counter() - start < 20
    for count in (0, 201):
        with pytest.raises(groups.GroupError):
            groups.copies(servo(), "g1", count)


def test_a_copy_with_edits_of_its_own_can_follow_the_others_again():
    out = groups.copies(servo(), "g1", 3)["graph"]
    group(out, 2)["reuse"]["only"] = True
    node(out, "servo_2")["spec"]["options"]["parameters"]["supply"] = 9.0
    out["nodes"] = [n for n in out["nodes"] if n["id"] != "scope_2"]
    assert groups.sync(out) == {"changed": 0}
    out = groups.follow(out, group(out, 2)["id"])["graph"]
    assert node(out, "servo_2")["spec"]["options"]["parameters"] == node(out, "servo")["spec"]["options"]["parameters"]
    assert next(p for p in node(out, "scope_2")["ports"] if p["name"] == "B")["signal"] == "servo_2.angle_deg"
    assert "only" not in group(out, 2)["reuse"] and groups.sync(out) == {"changed": 0}


def test_a_duplicate_is_on_its_own():
    before = servo()
    ids = before["view"]["groups"][0]["members"]
    out = groups.duplicate(before, ids)
    graph, made = out["graph"], out["made"]
    assert len(made) == len([i for i in ids if node(before, i)["kind"] not in ("bus", "terminal")])
    assert [g["id"] for g in graph["view"]["groups"]] == ["g1"] and not graph["view"].get("blocks")      # no linked copies
    twin = next(m for m in made if m.startswith("servo"))
    assert node(graph, twin)["spec"]["options"]["inputs"] == node(before, "servo")["spec"]["options"]["inputs"]
    assert (node(graph, twin)["x"], node(graph, twin)["y"]) == (node(before, "servo")["x"] + 40, node(before, "servo")["y"] + 40)
    made_by = [p["signal"] for n in graph["nodes"] for p in n["ports"] if p["direction"] == "out" and p.get("signal")]
    assert len(made_by) == len(set(made_by))
    project_from_graph(graph)
    again_ = groups.duplicate(graph, [twin])
    assert len(again_["made"]) == 1 and again_["made"][0] not in made
    try:
        groups.duplicate(before, ["nothing"])
        raise AssertionError("an unknown part was duplicated")
    except groups.GroupError:
        pass
