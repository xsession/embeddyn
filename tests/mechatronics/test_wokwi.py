"""Wokwi projects in the Lab: pin maps, import (nets -> bindings and parts), HEX -> ELF, export and round trip."""
from __future__ import annotations

import json
import struct
import threading
import urllib.error
import urllib.request

import pytest

from embeddyn.mechatronics.gui import wokwi
from embeddyn.mechatronics.gui.document import graph_from_raw, project_from_graph, raw_from_graph

DIAGRAM = {
    "version": 1, "author": "test", "editor": "wokwi",
    "parts": [
        {"type": "wokwi-arduino-uno", "id": "uno", "top": 0, "left": 0, "attrs": {}},
        {"type": "wokwi-led", "id": "led1", "top": -90, "left": 120, "attrs": {"color": "green"}},
        {"type": "wokwi-resistor", "id": "r1", "top": -40, "left": 100, "attrs": {"value": "220"}},
        {"type": "wokwi-pushbutton", "id": "btn1", "top": -100, "left": 260, "attrs": {}},
        {"type": "wokwi-led", "id": "led2", "top": -90, "left": 200, "attrs": {"color": "red"}},
        {"type": "wokwi-slide-switch", "id": "sw1", "top": -90, "left": 300, "attrs": {}},
        {"type": "wokwi-dht22", "id": "dht1", "top": -150, "left": 330, "attrs": {}},
    ],
    "connections": [
        ["uno:7", "r1:1", "green", ["v0"]], ["r1:2", "led1:A", "green", []], ["led1:C", "uno:GND.1", "black", []],
        ["btn1:1.l", "uno:2", "blue", []], ["btn1:2.r", "uno:GND.2", "black", []],
        ["led2:A", "uno:5V", "red", []], ["led2:C", "uno:8", "orange", []],
        ["sw1:2", "uno:A0", "green", []], ["sw1:3", "uno:5V", "red", []],
        ["dht1:SDA", "uno:4", "green", []], ["dht1:VCC", "uno:5V", "red", []], ["dht1:GND", "uno:GND.3", "black", []],
    ],
}


@pytest.mark.parametrize("board, pin, location", [
    ("arduino_uno", "13", ("portb", 5)), ("arduino_uno", "0", ("portd", 0)), ("arduino_uno", "A0", ("portc", 0)),
    ("arduino_nano", "D12", ("portb", 4)), ("arduino_mega_2560", "2", ("porte", 4)),
    ("arduino_mega_2560", "13", ("portb", 7)), ("arduino_mega_2560", "A8", ("portk", 0)),
    ("arduino_mega_2560", "37", ("portc", 0)), ("raspberry_pi_pico", "GP25", ("io_bank0", 25)),
    ("ttgo_t_beam", "D4", ("gpio", 4)), ("ttgo_t_beam", "VP", ("gpio", 36)),
    ("arduino_uno", "GND.1", None), ("arduino_uno", "5V", None), ("raspberry_pi_pico", "3V3", None),
])
def test_pin_maps(board, pin, location):
    assert wokwi.pin_location(board, pin) == location
    if location:
        assert wokwi.pin_location(board, wokwi.pin_name(board, *location)) == location


def test_every_mapped_board_exists_and_its_builtin_led_has_its_pin_name():
    from embeddyn.mechatronics.devboards import board
    for board_id in set(wokwi.BOARDS.values()):
        b = board(board_id)
        for led in b.leds:
            assert wokwi.pin_name(board_id, led.gpio, led.pin), (board_id, led)


def test_import_traces_nets_into_bindings_and_parts(tmp_path):
    result = wokwi.import_project(DIAGRAM, "", tmp_path, "demo")
    raw, report = result["raw"], result["report"]
    bindings = {b["signal"]: b for b in raw["instances"]["uno"]["options"]["inline_bindings"]}
    assert bindings["uno.d7"] == {"signal": "uno.d7", "object": "sysbus.portd", "property": "gpio_state", "pin": 7,
                                  "invert": False, "direction": "output", "label": "7 (led1)"}
    assert bindings["uno.d2"]["property"] == "gpio" and bindings["uno.d2"]["invert"] is True       # to GND: pulls low
    assert bindings["uno.d8"]["object"] == "sysbus.portb" and bindings["uno.d8"]["invert"] is True  # LED from 5V
    assert bindings["uno.a0"]["object"] == "sysbus.portc" and bindings["uno.a0"]["invert"] is False  # to 5V
    nodes = {n["id"]: n for n in raw["metadata"]["gui"]["nodes"]}
    assert nodes["led1"]["settings"]["color"] == "#34c759" and nodes["led1"]["channels"] == {"A": "uno.d7"}
    assert nodes["btn1"]["settings"]["momentary"] is True and nodes["sw1"]["settings"]["momentary"] is False
    assert {"uno_l", "uno_console"} <= set(nodes)                    # the board's own LED and console monitor
    assert raw["metadata"]["gui"]["layout"]["led1"] == [300.0, -225.0]           # Wokwi units x 2.5
    assert any("dht1" in line for line in report["kept"]) and any("r1" in line for line in report["kept"])
    graph = graph_from_raw(raw, tmp_path)
    project_from_graph(graph)                                         # a valid project
    assert {w["kind"] for w in graph["wires"]} <= {"probe", "net"} and len(graph["wires"]) >= 5


def test_an_led_on_the_builtin_pin_reuses_the_board_signal(tmp_path):
    diagram = {"parts": [{"type": "wokwi-arduino-uno", "id": "uno"}, {"type": "wokwi-led", "id": "l2"}],
               "connections": [["uno:13", "l2:A", "green", []], ["l2:C", "uno:GND.1", "black", []]]}
    raw = wokwi.import_project(diagram, "", tmp_path)["raw"]
    assert len(raw["instances"]["uno"]["options"]["inline_bindings"]) == 1
    assert next(n for n in raw["metadata"]["gui"]["nodes"] if n["id"] == "l2")["channels"]["A"] == "uno.l"


def test_unknown_boards_and_parts_are_reported_and_kept(tmp_path):
    diagram = {"parts": [{"type": "board-esp32-s3-devkitc-1", "id": "esp"}, {"type": "wokwi-led", "id": "led1"}],
               "connections": [["esp:4", "led1:A", "green", []]]}
    result = wokwi.import_project(diagram, "", tmp_path)
    assert result["raw"]["instances"] == {}
    assert any("no board the Lab knows" in w for w in result["report"]["warnings"])
    assert result["raw"]["metadata"]["wokwi"]["diagram"] == diagram
    with pytest.raises(ValueError, match="not a Wokwi diagram"):
        wokwi.import_project({"nodes": []}, "", tmp_path)


def _hex(records: list[tuple[int, int, bytes]]) -> str:
    lines = []
    for kind, address, data in records:
        record = bytes([len(data), address >> 8, address & 0xFF, kind]) + data
        lines.append(":" + (record + bytes([(-sum(record)) & 0xFF])).hex().upper())
    return "\n".join(lines) + "\n"


def test_hex_becomes_a_loadable_elf(tmp_path):
    text = _hex([(0, 0x0000, bytes(range(16))), (0, 0x0010, b"\xAA\xBB"), (0, 0x0100, b"\x01\x02"),
                 (4, 0, b"\x00\x01"), (0, 0x0000, b"\xCC"), (1, 0, b"")])
    assert wokwi.read_hex(text) == [(0, bytes(range(16)) + b"\xAA\xBB"), (0x100, b"\x01\x02"), (0x10000, b"\xCC")]
    source = tmp_path / "fw.hex"
    source.write_text(text)
    elf = wokwi.hex_to_elf(source, tmp_path / "out" / "fw.elf", 83, 5).read_bytes()
    assert elf[:4] == b"\x7fELF" and elf[4] == 1 and elf[5] == 1                 # ELF32, little endian
    e_type, machine, _version, entry, phoff, _shoff, flags, _ehsize, phentsize, phnum = struct.unpack(
        "<HHIIIIIHHH", elf[16:46])
    assert (e_type, machine, flags, phnum, phoff) == (2, 83, 5, 3, 52)
    ptype, offset, vaddr, paddr, filesz, memsz, pflags, align = struct.unpack("<IIIIIIII", elf[52 + 32:52 + 64])
    assert (ptype, vaddr, paddr, filesz) == (1, 0x100, 0x100, 2) and elf[offset:offset + 2] == b"\x01\x02"
    with pytest.raises(ValueError, match="checksum"):
        wokwi.read_hex(":0100000000FE\n")


def test_toml_firmware_hex_is_converted_for_avr(tmp_path):
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "app.hex").write_text(_hex([(0, 0, b"\x0c\x94\x34\x00"), (1, 0, b"")]))
    result = wokwi.import_project(DIAGRAM, "[wokwi]\nversion = 1\nfirmware = 'build/app.hex'\n", tmp_path)
    options = result["raw"]["instances"]["uno"]["options"]
    assert options["firmware"] == ".embeddyn/wokwi/app.elf" and (tmp_path / ".embeddyn/wokwi/app.elf").is_file()
    missing = wokwi.import_project(DIAGRAM, "[wokwi]\nelf = 'nope.elf'\n", tmp_path)["report"]["warnings"]
    assert any("nope.elf" in w for w in missing)


def test_export_round_trips_and_follows_lab_edits(tmp_path):
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "app.elf").write_bytes(b"\x7fELF")
    raw = wokwi.import_project(DIAGRAM, "[wokwi]\nversion = 1\nelf = 'build/app.elf'\nfirmware = 'build/app.elf'\n",
                               tmp_path, "demo")["raw"]
    graph = graph_from_raw(raw_from_graph(graph_from_raw(raw, tmp_path)), tmp_path)   # saved and reopened
    untouched = wokwi.export_project(graph, tmp_path)
    assert untouched["diagram"]["parts"] == DIAGRAM["parts"]
    assert untouched["diagram"]["connections"] == DIAGRAM["connections"]
    assert "elf = 'build/app.elf'" in untouched["toml"]
    for node in graph["nodes"]:
        if node["id"] == "led1":
            node["x"] = 1200
    graph["nodes"] = [n for n in graph["nodes"] if n["id"] != "led2"]
    edited = wokwi.export_project(graph, tmp_path / "out")
    parts = {p["id"]: p for p in edited["diagram"]["parts"]}
    assert parts["led1"]["left"] == 480 and "led2" not in parts and "dht1" in parts and "r1" in parts
    assert not any("led2" in end for c in edited["diagram"]["connections"] for end in c[:2])
    assert "firmware = '../build/app.elf'" in edited["toml"]


def test_export_adds_what_was_built_in_the_lab(tmp_path):
    raw = wokwi.import_project({"parts": [], "connections": []}, "", tmp_path)["raw"]
    graph = graph_from_raw(raw, tmp_path)
    from embeddyn.mechatronics.gui.parts import instantiate_part
    board = instantiate_part("devboard_raspberry_pi_pico", "pico", tmp_path, {})
    node = board["node"]
    node["x"], node["y"] = 25, 50
    node["spec"]["options"]["inline_bindings"].append(
        {"signal": "pico.gp15", "object": "sysbus.io_bank0", "property": "gpio_state", "pin": 15, "invert": False,
         "direction": "output", "label": "GP15"})
    builtin = {"id": "pico_led", "kind": "instrument", "part": "led", "settings": {"color": "#34c759"},
               "ports": [{"name": "A", "direction": "in", "signal": "pico.led"}]}
    added = {"id": "status", "kind": "instrument", "part": "led", "x": 500, "y": 100,
             "settings": {"color": "#0a84ff"}, "ports": [{"name": "A", "direction": "in", "signal": "pico.gp15"}]}
    graph["nodes"] += [node, builtin, added]
    result = wokwi.export_project(graph)
    parts = {p["id"]: p for p in result["diagram"]["parts"]}
    assert parts["pico"]["type"] == "wokwi-pi-pico" and (parts["pico"]["left"], parts["pico"]["top"]) == (10, 20)
    assert parts["status"] == {"type": "wokwi-led", "id": "status", "top": 40, "left": 200, "attrs": {"color": "blue"}}
    assert "pico_led" not in parts                                    # the Pico's own LED is part of the board
    assert ["pico:GP15", "status:A", "green", []] in result["diagram"]["connections"]
    assert ["status:C", "pico:GND.1", "black", []] in result["diagram"]["connections"]


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _post(base, path, body):
    request = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_wokwi_api(lab, tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    (folder / "diagram.json").write_text(json.dumps(DIAGRAM))
    status, imported = _post(lab, "/api/wokwi/import", {"path": str(folder)})
    assert status == 200 and imported["graph"]["name"] == "proj" and imported["graph"]["path"] is None
    assert {"uno", "led1", "btn1"} <= {n["id"] for n in imported["graph"]["nodes"]}
    status, uploaded = _post(lab, "/api/wokwi/import", {"diagram": DIAGRAM, "toml": "", "root": str(folder),
                                                        "name": "up"})
    assert status == 200 and uploaded["graph"]["name"] == "up"
    status, exported = _post(lab, "/api/wokwi/export", {"graph": imported["graph"], "folder": str(tmp_path / "out")})
    assert status == 200 and exported["diagram"]["parts"] == DIAGRAM["parts"]
    assert json.loads((tmp_path / "out" / "diagram.json").read_text())["connections"] == DIAGRAM["connections"]
    assert _post(lab, "/api/wokwi/import", {"path": str(tmp_path / "missing")})[0] in {400, 404, 500}
