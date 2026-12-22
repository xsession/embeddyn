"""Chips drawn as parts of their own that one Renode runs (``backend: renode-part``)."""

from pathlib import Path

import pytest

from embeddyn.mechatronics.gui.document import graph_from_raw, raw_from_graph, wiring_issues
from embeddyn.mechatronics.model import MechatronicProject


def binding(signal, address, direction, **more):
    return {"signal": signal, "object": "sysbus", "property": "sysbus", "address": address, "width": 4, "direction": direction, **more}


def project():
    return {"name": "card", "signals": {name: {"domain": "firmware"} for name in ("board.spi", "board.tick", "fpga.led")}, "instances": {
        "fpga": {"domain": "firmware", "options": {"backend": "renode-part", "of": "mcu", "inline_bindings": [
            binding("board.spi", 0, "input", wired=True), binding("board.tick", 8, "output"), binding("fpga.led", 4, "output")]}},
        "mcu": {"domain": "firmware", "options": {"backend": "renode", "launch": True, "script": "card.resc", "inline_bindings": [
            binding("board.spi", 0, "output"), binding("board.tick", 8, "input", wired=True)]}}}}


def test_one_renode_gets_the_bindings_of_all_its_chips():
    raw = project()
    instances = MechatronicProject.from_mapping(raw, Path(".")).simulator_instances()
    assert list(instances) == ["mcu"]
    assert [(b["signal"], b["direction"]) for b in instances["mcu"].options["inline_bindings"]] == \
        [("board.spi", "output"), ("board.tick", "output"), ("fpga.led", "output")]
    assert raw == project()                        # the document is left as it was


def test_the_schematic_draws_both_chips_and_the_wires_between_them():
    graph = graph_from_raw(project(), Path("."))
    assert {(w["source"]["node"], w["target"]["node"], w["signal"]) for w in graph["wires"]} == \
        {("mcu", "fpga", "board.spi"), ("fpga", "mcu", "board.tick")}
    assert wiring_issues(graph) == []
    assert raw_from_graph(graph)["instances"] == project()["instances"]


def test_a_part_of_nothing_is_refused():
    raw = project()
    raw["instances"]["fpga"]["options"]["of"] = "nobody"
    with pytest.raises(ValueError, match="fpga is a part of 'nobody'"):
        MechatronicProject.from_mapping(raw, Path("."))
