"""Real connectors, cables and the BOM: board connectors (board.yaml), the project's BOM lines (partsbom.py), plugs in
the harness netlist, and RouteCore's parts store and BOM through the Lab (/api/harness/plan, bom, parts, bom.csv)."""
from __future__ import annotations

import json
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from embeddyn.mechatronics import devboards, partsbom
from embeddyn.mechatronics.gui import harness

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "externals" / "route_core"

BOARD_YAML = """id: fake_panel
name: Fake panel
mcu: STM32F411CEU6
size: [60, 40]
parts:
  - {id: screen, kind: oled, label: OLED, pins: {bus: i2c1}}
  - {id: air, kind: sensor, chip: LM75B, pins: {bus: i2c1}}
  - {id: start, kind: button, pin: PA0}
  - {id: logo, kind: picture, label: Logo}
connectors:
  - {id: J1, label: Remote, mpn: B4B-PH-K-S, manufacturer: JST, pins: {1: start, 2: stop, 3: GND, 4: 3V3}}
  - {id: J2, label: Motor, mpn: 43650-0200, manufacturer: Molex, pins: [motor, GND]}
"""


@pytest.fixture
def board(tmp_path, monkeypatch):
    folder = tmp_path / "boards" / "fake_panel"
    folder.mkdir(parents=True)
    (folder / "board.yaml").write_text(BOARD_YAML, encoding="utf-8")
    fake = SimpleNamespace(id="fake_panel", name="Fake panel", mcu="STM32F411CEU6", folder=folder, fpga=None,
                           platform="cpus/st/stm32f411")
    real = devboards.board
    monkeypatch.setattr(devboards, "board", lambda board_id: fake if board_id.removeprefix("devboard_") == "fake_panel" else real(board_id))
    return fake


def _graph(tmp_path, picks=None):
    return {
        "name": "fake-project", "path": str(tmp_path / "fake-project.yaml"),
        "nodes": [
            {"id": "b1", "kind": "instance", "part": "renode_mcu", "label": "b1",
             "spec": {"domain": "firmware", "options": {"backend": "renode", "board": "fake_panel"}},
             "ports": [{"name": "b1.start", "direction": "in"}, {"name": "b1.stop", "direction": "in"},
                       {"name": "b1.motor", "direction": "out"}, {"name": "b1.run", "direction": "out"}]},
            {"id": "go", "kind": "source", "part": "switch", "ports": [{"name": "value", "direction": "out"}]},
            {"id": "halt", "kind": "source", "part": "switch", "ports": [{"name": "value", "direction": "out"}]},
            {"id": "lamp", "kind": "instrument", "part": "led", "ports": [{"name": "A", "direction": "in"}]},
        ],
        "wires": [
            {"id": "w0", "source": {"node": "go", "port": "value"}, "target": {"node": "b1", "port": "b1.start"}},
            {"id": "w1", "source": {"node": "halt", "port": "value"}, "target": {"node": "b1", "port": "b1.stop"}},
            {"id": "w2", "source": {"node": "b1", "port": "b1.run"}, "target": {"node": "lamp", "port": "A"}},
        ],
        "extra": {"metadata": {"harness": {"connectors": picks or {}}}},
    }


def test_board_connectors_map_pins_to_the_schematic_ports(board, tmp_path):
    assert [c["id"] for c in partsbom.connectors(board)] == ["J1", "J2"]
    assert partsbom.connectors(board)[1]["pins"] == [("1", "motor"), ("2", "GND")]       # a list counts from 1
    rows = partsbom.board_connectors(_graph(tmp_path, {"b1/J1": {"mate": "PHR-4"}}))
    j1 = rows[0]
    assert j1["key"] == "b1/J1" and j1["mpn"] == "B4B-PH-K-S" and j1["pick"] == {"mate": "PHR-4"}
    assert [(p["pin"], p["port"]) for p in j1["pins"]] == [("1", "b1.start"), ("2", "b1.stop"), ("3", ""), ("4", "")]


def test_the_project_bom_lines(board, tmp_path):
    bom = partsbom.collect(_graph(tmp_path))
    assert bom["assembly"] == "fake-project"
    by_ref = {line["ref"]: line for line in bom["lines"]}
    assert by_ref["b1"]["part"]["kind"] == "board" and by_ref["b1"]["part"]["mpn"] == "fake_panel PCB"
    assert by_ref["b1/U1"]["part"]["manufacturer"] == "STMicroelectronics" and by_ref["b1/U1"]["mpn"] == "STM32F411CEU6"
    assert by_ref["b1/screen"]["part"]["mpn"] == "SSD1306"                       # the controller the part kind names
    assert by_ref["b1/air"]["part"]["manufacturer"] == "NXP"
    assert by_ref["b1/start"]["part"]["description"] == "Push button" and "mpn" not in by_ref["b1/start"]
    assert "b1/logo" not in by_ref                                                # only drawn
    assert by_ref["b1/J1"]["mpn"] == "B4B-PH-K-S" and by_ref["b1/J1"]["part"]["kind"] == "connector"
    assert {"label": "Harness", "app": "embeddyn", "ws": "harness", "node": "b1", "connector": "J1"} in by_ref["b1/J1"]["links"]
    assert any(link.get("board") == "fake_panel" and "ws" not in link for link in by_ref["b1"]["links"])   # board editor
    assert all(not ref.startswith(("go", "halt", "lamp")) for ref in by_ref)    # simulation-only nodes are not parts
    assert partsbom.maker("ATmega328P") == "Microchip" and partsbom.maker("nRF52840") == "Nordic Semiconductor"


def test_plugs_take_the_board_connectors_ports(board, tmp_path):
    catalogue = {"B4B-PH-K-S": {"mpn": "B4B-PH-K-S", "mates": ["PHR-4"]},
                 "PHR-4": {"mpn": "PHR-4", "manufacturer": "JST", "contacts": ["SPH-002T-P0.5S"], "description": "PH housing"},
                 "3050": {"mpn": "3050", "manufacturer": "Alpha Wire", "specs": {"awg": 24}, "description": "24 AWG"}}
    graph = _graph(tmp_path, {"b1/J1": {"wire": "3050", "length_mm": 400}})
    description = harness.netlist(graph, catalogue)
    by_id = {c["id"]: c for c in description["components"]}
    plug = by_id["P_b1_J1"]
    assert plug["mpn"] == "PHR-4" and plug["manufacturer"] == "JST" and plug["contact"] == "SPH-002T-P0.5S"
    assert [p["function"] for p in plug["pins"]] == ["start", "stop", "GND", "3V3"]
    assert plug["source"] == {"app": "embeddyn", "node": "b1", "connector": "J1", "header": "B4B-PH-K-S"}
    assert {p["id"] for p in by_id["b1"]["pins"]} == {"b1.run"}             # start, stop and motor moved onto the plugs
    assert by_id["b1"]["bom"] is False and by_id["b1"]["links"][0]["node"] == "b1"
    wires = {(w["from"]["component"], w["to"]["component"], w["to"]["pin"]): w for w in description["wires"]}
    start = wires[("go", "P_b1_J1", "1")]
    assert start["part"] == {"mpn": "3050", "manufacturer": "Alpha Wire", "description": "24 AWG"} and start["length_mm"] == 400
    assert "current_a" not in start                                            # nothing given: no number made up
    assert ("b1", "lamp", "A") in wires and "part" not in wires[("b1", "lamp", "A")]
    assert by_id["P_b1_J2"]["mpn"] == ""                                       # nothing in the catalogue given: no plug part


def test_loads_reach_the_wires_with_their_origin(board, tmp_path):
    assert partsbom.load("3V3") == {"voltage_v": 3.3, "load_from": {"voltage_v": "name"}}
    assert partsbom.load("+12V")["voltage_v"] == 12 and partsbom.load("1.8V")["voltage_v"] == 1.8 and partsbom.load("CANH") == {}
    both = partsbom.load("5V", {"current_a": 2, "fuse_a": 3}, {"current_a": "0.5", "voltage_v": -1})
    assert both == {"voltage_v": 5.0, "current_a": 0.5, "fuse_a": 3.0,
                    "load_from": {"voltage_v": "name", "current_a": "project", "fuse_a": "board"}}
    graph = _graph(tmp_path, {"b1/J1": {"wire": "18", "loads": {"1": {"current_a": 1.5, "fuse_a": 2, "voltage_v": 24}}}})
    wires = harness.netlist(graph, {"18": {"mpn": "18", "specs": {"crossSectionMm2": 0.75}}})["wires"]
    start = next(w for w in wires if w["to"] == {"component": "P_b1_J1", "pin": "1"})
    assert (start["current_a"], start["fuse_a"], start["voltage_v"], start["size_mm2"]) == (1.5, 2.0, 24.0, 0.75)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _call(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if "json" in response.headers.get("Content-Type", "") else raw.decode())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def test_board_connectors_through_the_lab(lab, board):
    status, connectors = _call(lab, "/api/harness/connectors?board=fake_panel")
    assert status == 200 and [c["mpn"] for c in connectors] == ["B4B-PH-K-S", "43650-0200"]
    status, error = _call(lab, "/api/harness/connectors?board=no_such_board")
    assert status == 404


def _real_node():
    node = harness.node()
    import re
    version = tuple(int(n) for n in re.findall(r"\d+", harness.node_version(node))[:2]) if node else ()
    return node if version >= harness.NODE_MINIMUM else None


@pytest.mark.skipif(not (REAL / harness.IMPORTER).is_file() or not shutil.which("node"), reason="needs the route_core submodule and node")
def test_pick_real_parts_make_the_harness_and_read_the_bom(lab, board, tmp_path, monkeypatch):
    if _real_node() is None:
        pytest.skip("node 22.5 or newer is needed")
    monkeypatch.delenv("ROUTECORE_STUDIO_HOME", raising=False)
    monkeypatch.setenv("ROUTECORE_HOME", str(tmp_path / "data"))
    graph = _graph(tmp_path)
    try:
        status, parts = _call(lab, "/api/harness/parts?q=PH&kind=connector&pins=4")
        assert status == 200 and {"PHR-4", "B4B-PH-K-S"} <= {p["mpn"] for p in parts}
        status, part = _call(lab, "/api/harness/part?id=B4B-PH-K-S")
        assert status == 200 and [m["mpn"] for m in part["mateParts"]] == ["PHR-4"]

        status, plan = _call(lab, "/api/harness/plan", {"graph": graph})
        assert status == 200, plan
        j1, j2 = plan["connectors"]
        assert j1["known"] and [m["mpn"] for m in j1["mates"]] == ["PHR-4"]
        assert [c["mpn"] for c in j1["contacts"]] == ["SPH-002T-P0.5S"]
        assert j1["wires"] and all(24 <= w["specs"]["awg"] <= 30 for w in j1["wires"])   # the contact takes AWG 24-30
        assert [m["mpn"] for m in j2["mates"]] == ["43645-0200"]

        # the choices (saved in the project) go into the harness
        graph["extra"]["metadata"]["harness"]["connectors"]["b1/J1"] = {"mate": "PHR-4", "wire": "3050", "length_mm": 300}
        status, result = _call(lab, "/api/harness/export", {"graph": graph})
        assert status == 200, result
        assert result["plugs"] == 2 and result["project"] == "fake-project"
        with urllib.request.urlopen(result["url"] + "api/project/document", timeout=10) as response:
            document = json.loads(response.read())["document"]
        plug = document["components"]["P_b1_J1"]
        assert plug["labels"]["partNumber"] == "PHR-4" and plug["metadata"]["contact"] == "SPH-002T-P0.5S"
        assert any(link.get("node") == "b1" for link in plug["metadata"]["links"])

        status, bom = _call(lab, "/api/harness/bom", {"graph": graph})
        assert status == 200 and bom["harness"] is True and bom["assembly"] == "fake-project"
        rows = {r["part"]["mpn"]: r for r in bom["rows"]}
        assert rows["B4B-PH-K-S"]["origins"] == ["embeddyn"] and rows["B4B-PH-K-S"]["part"]["source"] == "routecore-catalogue"
        assert rows["PHR-4"]["origins"] == ["harness"] and rows["43645-0200"]["quantity"] == 1
        assert rows["SPH-002T-P0.5S"]["quantity"] == 2                              # start and stop are wired
        assert rows["3050"]["quantity"] == 0.6 and rows["3050"]["unit"] == "m"        # two wires of 300 mm
        assert rows["STM32F411CEU6"]["part"]["kind"] == "mcu"
        assert any(link["app"] == "routecore" and link["select"]["id"] == "P_b1_J1" for link in rows["PHR-4"]["links"])

        status, again = _call(lab, "/api/harness/bom?assembly=fake-project&q=sph")
        assert status == 200 and [line["part"]["mpn"] for line in again["lines"]] == ["SPH-002T-P0.5S"]
        status, csv = _call(lab, "/api/harness/bom.csv?assembly=fake-project")
        assert status == 200 and csv.startswith("Item,Quantity,Unit,References,Kind,Manufacturer,MPN")
        assert "SPH-002T-P0.5S" in csv and "STM32F411CEU6" in csv
    finally:
        _call(lab, "/api/harness/stop", {})


def test_the_page_has_the_connectors_and_bom_panels():
    from embeddyn.mechatronics.gui.server import STATIC
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for element in ('id="harness-connectors"', 'id="harness-bom"', 'id="harness-bom-csv"', 'data-tab="connectors"'):
        assert element in page
    script = (STATIC / "harness.js").read_text(encoding="utf-8")
    assert "routecore:link" in script and "embeddyn:select" in script


def test_lab_links_get_an_address_of_the_lab():
    studio = harness.HarnessStudio()
    studio.embedders = ["http://127.0.0.1:8740", "http://localhost:8740"]
    out = studio._with_href({"lines": [{"links": [{"label": "Schematic", "app": "embeddyn", "ws": "design", "node": "b1",
                                                    "project": "/p/x.yaml"},
                                                   {"label": "Harness", "app": "routecore", "select": {"kind": "component", "id": "P1"}}]}]})
    lab_link, rc_link = out["lines"][0]["links"]
    assert lab_link["href"].startswith("http://127.0.0.1:8740/?link=") and lab_link["href"].endswith("#open=/p/x.yaml")
    from urllib.parse import parse_qs, urlparse
    assert json.loads(parse_qs(urlparse(lab_link["href"]).query)["link"][0]) == {"app": "embeddyn", "ws": "design", "node": "b1", "project": "/p/x.yaml"}
    assert "href" not in rc_link


def test_wire_sizes_in_awg_and_in_square_millimetres():
    assert harness.wire_awg({"awg": 24}) == 24
    assert harness.wire_awg({"awg": None, "crossSectionMm2": 0.5}) == 20 and harness.wire_awg({"crossSectionMm2": 1.5}) == 15
    assert harness.wire_awg({"awg": None}) is None and harness.wire_awg({}) is None
