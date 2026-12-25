"""The cables between boards that share a CAN bus or a serial line (gui/boardcables.py), and how RouteCore gets them."""
from __future__ import annotations

from pathlib import Path

import pytest

from embeddyn.mechatronics import partsbom
from embeddyn.mechatronics.gui import boardcables, harness

ROOT = Path(__file__).resolve().parents[2]
PAIR = {"id": "PAIR", "name": "Pair 120", "partNumber": "P-1", "manufacturer": "Maker", "definition": {"impedanceOhm": 120, "cores": [
    {"id": "core-1", "label": "white", "color": "#f8fafc", "stripe": "#2563eb", "gaugeAwg": 24}, {"id": "core-2", "label": "blue", "color": "#2563eb", "gaugeAwg": 24}]}}
POWER = {"id": "POWER", "name": "Power 3G", "partNumber": "P-2", "definition": {"cores": [{"id": f"core-{k}", "label": label, "color": "#111111", "crossSectionMm2": 1.5}
                                                                                      for k, label in enumerate(("1", "2", "PE"), 1)]}}
FLAT = {"id": "FLAT", "name": "Flat 4", "partNumber": "P-3", "definition": {"cores": [{"id": f"core-{k}", "label": str(k), "color": "#9ca3af", "gaugeAwg": 28} for k in range(1, 5)]}}


def board(name, x=0, **options):
    return {"id": name, "kind": "instance", "x": x, "y": 0, "ports": [], "spec": {"options": {"backend": "renode", **options}}}


def can(topic="can", bus="can1Bridge"):
    return {"bus": bus, "publish": topic, "subscribe": topic}


def serial(out="serial", into=None, port="usart1"):
    return {"port": port, "publish": out, "subscribe": into or out}


def graph(*nodes, cables=None):
    return {"name": "g", "nodes": list(nodes), "wires": [], "extra": {"metadata": {"harness": {"cables": cables or {}}}}}


def test_a_can_bus_runs_from_board_to_the_nearest_board():
    g = graph(board("far", 900, can=can()), board("near", 0, can=can()), board("mid", 400, can=can()), board("other", 100, can=can("can2")))
    made = boardcables.cables(g, [FLAT, POWER, PAIR])
    assert [[e["node"] for e in c["ends"]] for c in made] == [["near", "mid"], ["mid", "far"]]        # "other" is alone on its bus
    assert [c["tag"] for c in made] == ["C1", "C2"] and {c["type"] for c in made} == {"PAIR"}
    assert "near and far" in made[0]["notes"][0] and len(made[0]["notes"]) == 1                       # the board's own bus has a driver


def test_a_controller_of_the_chip_needs_a_transceiver():
    attached = [{"kind": "can", "controller": "can1", "name": "can1Bridge"}]
    made = boardcables.cables(graph(board("a", can=can(), attached=attached), board("b", 300, can=can())))
    assert made[0]["ends"][0]["port"] == "can1" and "transceiver is needed at a (can1)." in made[0]["notes"][1]


def test_two_boards_on_a_serial_line_are_crossed_and_three_become_a_pair():
    two = boardcables.cables(graph(board("a", serial=[serial()]), board("b", 300, serial=[serial(port="usart3")])))[0]
    assert two["conductors"] == [{"from": "TX", "to": "RX"}, {"from": "RX", "to": "TX"}, {"from": "GND", "to": "GND"}] and two["type"] == "none"
    one_way = boardcables.cables(graph(board("a", serial=[serial("x", "y")]), board("b", 300, serial=[serial("z", "x")])))[0]
    assert one_way["conductors"] == [{"from": "TX", "to": "RX"}, {"from": "GND", "to": "GND"}]
    three = boardcables.cables(graph(*(board(n, 300 * k, serial=[serial()]) for k, n in enumerate("abc"))))
    assert len(three) == 2 and three[0]["kind"] == "rs485" and [c["from"] for c in three[0]["conductors"]] == ["A", "B", "GND"]


def test_nothing_to_cable():
    simulated = {**board("p", can=can()), "spec": {"options": {"can": can()}}}
    assert boardcables.cables(graph(board("a", can=can()), simulated, board("b", serial=[serial()]))) == []


def test_the_netlist_has_the_cores_and_the_wire_beside_the_pair():
    g = graph(board("a", can=can()), board("b", 300, can=can()), cables={"can:a-b": {"length_mm": 750}})
    made = harness.netlist(g, library=[PAIR])
    pins = {(c["id"], p["id"]): p["class"] for c in made["components"] for p in c["pins"]}
    assert all((w[e]["component"], w[e]["pin"]) in pins for w in made["wires"] for e in ("from", "to"))
    high, low, ground = made["wires"]
    assert high["cable"]["tag"] == low["cable"]["tag"] == "C1" and high["cable"]["mpn"] == "P-1" and "cable" not in ground
    assert high["cable"]["core"] == {"id": "core-1", "label": "white", "color": "#f8fafc", "stripe": "#2563eb", "gauge_awg": 24}
    assert {w["length_mm"] for w in made["wires"]} == {750} and {w["bundle"] for w in made["wires"]} == {"C1"} and ground["signal"] == "GND"


def test_a_chosen_type_is_kept_and_the_earth_core_is_not_used():
    ends = (board("a", serial=[serial()]), board("b", 300, serial=[serial()]))
    chosen = harness.netlist(graph(*ends, cables={"serial:a-b": {"type": "POWER"}}), library=[POWER, FLAT])["wires"]
    assert [w.get("cable", {}).get("core", {}).get("label") for w in chosen] == ["1", "2", None]
    assert [c["id"] for c in boardcables.types_for("serial", [PAIR, POWER, FLAT])] == ["FLAT", "PAIR", "POWER"]
    gone = boardcables.cables(graph(*ends, cables={"serial:a-b": {"type": "OLD"}}), [FLAT])[0]
    assert gone["missing"] == "OLD" and gone["type"] == "none"
    loose = graph(board("a", can=can()), board("b", 300, can=can()), cables={"can:a-b": {"type": "none"}})
    assert boardcables.cables(loose, [PAIR])[0]["type"] == "none"


def test_a_connector_with_all_signals_takes_the_cable(monkeypatch):
    connector = {"key": "a/J1", "node": "a", "id": "J1", "label": "CAN", "mpn": "B4B-PH-K-S", "manufacturer": "JST", "board": "mine", "pick": {},
                 "pins": [{"pin": str(k), "signal": s, "port": ""} for k, s in enumerate(("3V3", "CANH", "CAN_L", "GND"), 1)]}
    monkeypatch.setattr(partsbom, "board_connectors", lambda g: [connector])
    made = harness.netlist(graph(board("a", can=can()), board("b", 300, can=can())), library=[PAIR])
    assert [w["from"] for w in made["wires"]] == [{"component": "P_a_J1", "pin": p} for p in ("2", "3", "4")]
    assert {w["to"]["component"] for w in made["wires"]} == {"b"} and "a" not in {c["id"] for c in made["components"]}
    connector["pins"][2]["signal"] = "nothing"             # not all of it: the board's own pins
    assert harness.netlist(graph(board("a", can=can()), board("b", 300, can=can())))["wires"][0]["from"] == {"component": "a", "pin": "link.can_CANH"}


def test_names_stay_apart_pins_face_the_other_board_and_nothing_overlaps():
    long = "boards_on_a_serial_line_"
    under = {"id": f"{long}monitor", "kind": "instrument", "x": 300, "y": 40, "ports": [{"name": "A", "direction": "in"}]}
    made = harness.netlist(graph(board(f"{long}left", serial=[serial()]), board(f"{long}right", 300, serial=[serial()]), under))
    names = [c["designator"] for c in made["components"]]
    assert len(set(names)) == 3 and all(len(n) <= 24 for n in names) and names[0].endswith("_left")
    left, right, monitor = made["components"]
    assert {p["side"] for p in left["pins"]} == {"east"} and {p["side"] for p in right["pins"]} == {"west"}
    assert monitor["y"] >= right["y"] + 60 + 24 * 3


def test_a_board_with_two_links_gets_a_connector_for_each():
    made = harness.netlist(graph(board("a", can=can(), serial=[serial()]), board("b", 300, can=can()), board("c", 600, serial=[serial()])))
    by_id = {c["id"]: c for c in made["components"]}
    assert set(by_id) == {"L_a_can", "L_a_usart1", "b", "c"} and by_id["L_a_can"]["kind"] == "connector" and by_id["L_a_can"]["designator"] == "a.can"
    bodies = {b["id"]: b for b in made["bodies"]}
    assert bodies["a"]["components"] == ["L_a_can", "L_a_usart1"] and bodies["b"]["components"] == ["b"]
    assert "size assumed" in bodies["a"]["name"] and (bodies["a"]["width_mm"], bodies["a"]["height_mm"]) == (80, 60)
    assert all(w[e]["component"] in by_id for w in made["wires"] for e in ("from", "to"))


def test_parts_with_many_pins_do_not_lie_on_each_other():
    def part(ident, y, count):
        return {"id": ident, "x": 0, "y": y, "pins": [{"side": "east"}] * count}
    parts = [part("few", 0, 3), part("many", 190, 7), part("last", 400, 1)]      # as RouteCore draws them: 185, 325 and 115 high, around y
    harness._make_room(parts)
    few, many, last = (p["y"] for p in parts)
    assert few == 0 and many - 325 / 2 >= 185 / 2 + 60 and last - 115 / 2 >= many + 325 / 2 + 60


def test_what_is_soldered_on_a_board_is_no_wire_of_the_harness():
    def port(name, signal, direction="in"):
        return {"name": name, "signal": signal, "direction": direction}
    nodes = [{**board("a", board="ek_lm3s2965"), "ports": [port("a.up", "a.up"), port("a.led", "a.led", "out"), port("a.pwm", "a.pwm", "out")]},
             {"id": "picture", "kind": "instrument", "part": "board_panel", "ports": [port("up", "a.up"), port("led", "a.led"), port("pwm", "a.pwm")]},
             {"id": "up", "kind": "source", "ports": [port("value", "a.up", "out")]}, {"id": "motor", "kind": "component", "ports": [port("in", "a.pwm")]}]
    wires = [{"source": {"node": a, "port": p}, "target": {"node": b, "port": q}} for a, p, b, q in
             (("up", "value", "a", "a.up"), ("up", "value", "picture", "up"), ("a", "a.led", "picture", "led"), ("a", "a.pwm", "motor", "in"), ("a", "a.pwm", "picture", "pwm"))]
    made = harness.netlist({"name": "g", "nodes": nodes, "wires": wires})
    assert {c["id"]: [p["id"] for p in c["pins"]] for c in made["components"]} == {"a": ["a.pwm"], "motor": ["in"]} and len(made["wires"]) == 1
    assert boardcables.on_board({"nodes": nodes, "wires": wires}, {"a.up"})[0] == {"picture"}        # on a connector: it leaves the board


@pytest.mark.skipif(not (ROOT / "externals/route_core" / harness.IMPORTER).is_file() or not harness.node() or harness.missing(), reason="needs the route_core submodule and node")
def test_routecore_makes_a_cable_and_counts_it_once(tmp_path, monkeypatch):
    monkeypatch.delenv("ROUTECORE_STUDIO_HOME", raising=False)
    monkeypatch.setenv("ROUTECORE_HOME", str(tmp_path / "data"))
    g = graph(board("a", can=can()), board("b", 400, can=can()), cables={"can:a-b": {"type": "CABLE-BELDEN-9841", "length_mm": 750}})
    studio = harness.HarnessStudio()
    try:
        result = studio.export(g)
        assert (result["cables"], result["wires"], result["warnings"]) == (1, 3, [])
        wires = studio._call("project/document")["document"]["wires"]
        if "cableTag" not in wires["C1_1"]["metadata"]:
            pytest.skip("this RouteCore does not read cables from a netlist yet: update externals/route_core")
        assert [wires[f"C1_{k}"]["kind"] for k in (1, 2, 3)] == ["cable-core", "cable-core", "discrete"]
        assert wires["C1_1"]["signal"] == "can CANH" and wires["C1_1"]["style"]["pattern"]["kind"] == "stripe"
        rows = {r["part"]["mpn"]: r for r in studio.get_bom("g")["rows"]}
        assert rows["9841"]["refs"] == ["C1"] and 0.75 <= rows["9841"]["quantity"] < 1
        plan = studio.plan(g)
        assert plan["cables"][0]["harness"] == {"length_mm": 750, "estimated": False}
        g["extra"] = {}
        assert studio.export(g, replace=True)["estimated"] == 1
        found = studio.plan(g)["cables"][0]["harness"]
        assert found["estimated"] and 400 <= found["length_mm"] < 750      # the boards stay where the 750 mm put them
        bench = studio._call("project/document")["document"]["metadata"]["workbench"]
        assert [b["id"] for b in bench["bodies"]] == ["table", "body:a", "body:b"] and set(bench["mounts"]) == {"a", "b"}
        assert plan["cables"][0]["type"] == "CABLE-BELDEN-9841" and plan["types"]["CABLE-BELDEN-9841"]["cores"] == 2
    finally:
        studio.stop()


RIBBON = {"id": "RIBBON", "name": "Flat 10", "partNumber": "P-10", "definition": {"kind": "flat-ribbon", "cores": [{"id": f"core-{k}", "label": str(k), "color": "#9ca3af", "gaugeAwg": 28}
                                                                                                             for k in range(1, 11)]}}


def dev(name, board_id, x=0):
    return board(name, x, board=board_id, can=can())


def test_the_kit_boards_get_the_flat_cable_of_their_box_headers():
    g = graph(dev("host", "ek_lm3s2965"), dev("device", "lm3s2110_can_device", 300))
    cable = boardcables.cables(g, [FLAT, POWER, PAIR, RIBBON])[0]
    assert cable["type"] == "RIBBON" and [e["connector"] for e in cable["ends"]] == ["CAN", "P100"]
    assert [(c["from"], c["to"], c["pins"]) for c in cable["conductors"]] == [
        ("GND", "GND", ["1", "1"]), ("CANL", "CANL", ["3", "3"]), ("CANH", "CANH", ["4", "4"]), ("GND", "GND", ["5", "5"]), ("+5V", "+5V", ["8", "8"])]
    made = harness.netlist(g, library=[PAIR, RIBBON])
    assert [(w["from"]["pin"], w["cable"]["core"]["id"]) for w in made["wires"]] == [("1", "core-1"), ("3", "core-3"), ("4", "core-4"), ("5", "core-5"), ("8", "core-8")]
    host, device = made["bodies"]
    assert host["sockets"][0]["plug"] == made["wires"][0]["from"]["component"] and device["sockets"][0]["plug"] in device["components"]
    assert host["sockets"][0]["drawn"] and 0 < host["sockets"][0]["y_mm"] < host["height_mm"]
    pair = boardcables.cables({**g, "extra": {"metadata": {"harness": {"cables": {cable["key"]: {"type": "PAIR"}}}}}}, [PAIR, RIBBON])[0]
    assert pair["type"] == "PAIR" and [c["from"] for c in pair["conductors"]] == ["CANH", "CANL", "GND"]


def test_a_bought_board_without_a_cable_brings_no_plug():
    made = harness.netlist(graph(dev("host", "ek_lm3s2965")), library=[PAIR, RIBBON])
    assert not [c for c in made["components"] if c.get("mpn")] and not made.get("bodies")


def test_where_a_connector_is_on_the_board():
    one = lambda **more: {"id": "J1", "label": "CAN", "mpn": "X", "key": "n/J1", **more}
    assert boardcables.sockets([one(at=[20, 70], faces="bottom", turn=90)], None, 100, 80, {"n/J1": "P"}) == [
        {"id": "J1", "name": "J1 CAN", "mpn": "X", "x_mm": 20.0, "y_mm": 70.0, "faces": "bottom", "turn": 90, "plug": "P"}]
    two = boardcables.sockets([one(), {**one(), "id": "J2"}], None, 90, 80, {})
    assert [(s["x_mm"], s["y_mm"], s["assumed"]) for s in two] == [(30, 75, True), (60, 75, True)]
