"""Display modules described by hand (boardkit/displays.py, gui/displaymods.py): the file, its checks, the part kind a board
uses, touch panels, model files and the editor's API."""
from __future__ import annotations

import base64
import json
import struct
from pathlib import Path

import pytest

from embeddyn.mechatronics.boardkit import displays, kinds, spec
from embeddyn.mechatronics.gui import displaymods

from test_boardkit import tree  # noqa: F401  (the small Renode platform tree)

EXAMPLES = Path(__file__).resolve().parents[2] / "examples/mechatronics/displays"


@pytest.fixture
def mine(tmp_path, monkeypatch, tree):  # noqa: F811
    folder = tmp_path / "displays"
    monkeypatch.setenv("EMBEDDYN_DISPLAYS_DIR", str(folder))
    displays._registered = ()
    yield folder
    displays._registered = ()
    displays.register()


def module(**more):
    doc = {"id": "lcd35", "name": "3.5 in test panel", "controller": {"kind": "tft_ili9341"},
           "peripherals": [{"id": "touch", "kind": "touch_ft6206", "options": {"width": 240, "height": 320}}],
           "module": {"size": [56, 90]}, "glass": {"at": [4, 6], "size": [48, 64]},
           "pins": [{"name": "VCC", "to": "power"}, {"name": "GND", "to": "ground"}, {"name": "CS", "to": "screen.cs"},
                    {"name": "DC", "to": "screen.dc"}, {"name": "SCK", "to": "screen.bus"}, {"name": "MOSI", "to": "screen.bus"},
                    {"name": "T_SCL", "to": "touch.bus"}, {"name": "T_SDA", "to": "touch.bus"}, {"name": "T_INT", "to": "touch.int"}]}
    doc.update(more)
    return doc


def test_the_examples_are_clean_and_their_roles_follow_the_connector():
    for path in sorted(EXAMPLES.glob(f"*{displays.SUFFIX}")):
        doc = displays.read(path)
        assert [f for f in displays.check(doc, path.parent) if f["level"] != "info"] == [], path.name
    tft = displays.read(EXAMPLES / "tft28_ctp.display.yaml")
    signals = {s.name: s for s in displays.signals(tft)}
    assert signals["bus"].pins == ["SDI(MOSI)", "SCK", "SDO(MISO)"] and signals["bus"].what == "spi"
    assert signals["touch_bus"].what == "i2c" and not signals["touch_int"].required and signals["dc"].required


def test_pins_shared_by_two_parts_are_one_role():
    doc = displays.normal(module(controller={"kind": "oled", "options": {"address": "0x3C"}}, peripherals=[{"id": "touch", "kind": "touch_cst816s"}],
                                 pins=[{"name": "SCL", "to": ["screen.bus", "touch.bus"]}, {"name": "SDA", "to": "screen.bus, touch.bus"}]))
    assert [(s.name, s.targets) for s in displays.signals(doc)] == [("bus", [("screen", "bus"), ("touch", "bus")])]


def test_check_finds_what_is_wrong():
    doc = displays.normal(module(controller={"kind": "led"}, peripherals=[{"id": "screen", "kind": "tft_st7789"}],
                                 pins=[{"name": "X", "to": "touch.wake"}], glass={"at": [50, 0], "size": [20, 20]}))
    said = " | ".join(f["message"] for f in displays.check(doc))
    assert "choose the controller chip" in said and "a module has one display" in said and "no part 'touch'" in said
    assert "reaches past the module's edge" in said


def test_a_saved_module_is_a_part_kind_and_builds_on_a_board(mine, tmp_path):
    path = displays.save(module())
    assert path == mine / f"lcd35{displays.SUFFIX}" and "display:lcd35" in kinds.KINDS
    kind = kinds.KINDS["display:lcd35"]
    assert [r.name for r in kind.roles] == ["cs", "dc", "bus", "touch_bus", "touch_int"] and kind.group == "Displays"
    built = spec.build({"id": "demo", "name": "Demo", "mcu": "STM32F405RGT6", "parts": [
        {"id": "lcd", "kind": "display:lcd35", "label": "LCD", "at": [40, 60], "turn": 90,
         "pins": {"bus": "spi1", "CS": "PA4", "DC": "PA3", "touch_bus": "i2c1", "T_INT": "PB1"}}]}, tmp_path)
    assert built.errors == [], built.findings
    board = built.board
    assert [d.source for d in board.displays] == ["lcd"]
    assert "lcd: Video.ILI9341 @ spi1Select 0" in board.models and "lcd_touch: Parts.FT6206 @ i2c1 0x38" in board.models
    assert "Interrupt -> gpioPortB@1" in board.models
    assert [k.target for k in board.knobs] == ["touch sysbus.i2c1.lcd_touch 239 319"]
    shapes = {s["type"]: s for s in board.picture["shapes"]}
    assert shapes["display"]["touch"] == "lcd_touch_finger" and shapes["module"]["turn"] == 90.0
    # the glass sits where the module says, turned with it: 4 + 24 mm across, 6 + 32 mm down from the corner of 56 x 90
    assert shapes["display"]["x"] == pytest.approx(40 - (38 - 45)) and shapes["display"]["y"] == pytest.approx(60 + (28 - 28))


def test_a_changed_module_builds_its_boards_again(mine, tmp_path):
    from embeddyn.mechatronics.boardkit import library
    displays.save(module())
    folder = tmp_path / "boards" / "demo"
    folder.mkdir(parents=True)
    (folder / spec.FILE).write_text(spec.dump({"id": "demo", "name": "Demo", "mcu": "STM32F405RGT6", "parts": [
        {"id": "lcd", "kind": "display:lcd35", "pins": {"bus": "spi1", "dc": "PA3", "cs": "PA4", "touch_bus": "i2c1"}}]}), encoding="utf-8")
    first = library.load(folder, write=False)
    assert "Parts.FT6206" in first.board.models
    displays.save(module(peripherals=[{"id": "touch", "kind": "touch_gt911", "options": {"width": 480, "height": 272}}]))
    again = library.load(folder, write=False)
    assert again is not first and "lcd_touch: Parts.GT911 @ i2c1 0x5D" in again.board.models and "width: 480" in again.board.models


def test_touch_panels_scale_the_finger_to_what_the_chip_reports(tree, tmp_path):  # noqa: F811
    built = spec.build({"id": "demo", "name": "Demo", "mcu": "STM32F405RGT6", "parts": [
        {"id": "oled", "kind": "oled", "pins": {"bus": "i2c1"}, "at": [20, 20]},
        {"id": "res", "kind": "touch_tsc2007", "pins": {"bus": "i2c1"}, "invert_y": True},
        {"id": "raw", "kind": "touch_stmpe610", "pins": {"bus": "i2c1"}, "screen": "nothing"},
        {"id": "cap", "kind": "touch_cst816s", "pins": {"bus": "i2c1"}, "width": 240, "height": 240, "swap_xy": True}]}, tmp_path)
    assert [k.target for k in built.board.knobs] == ["touch sysbus.i2c1.res 100 -100", "touch sysbus.i2c1.raw 4095 4095",
                                                     "touch sysbus.i2c1.cap 239 239 swap"]
    assert any("there is no display 'nothing'" in f["message"] for f in built.findings)
    screen = next(s for s in built.board.picture["shapes"] if s["type"] == "display")
    assert screen["touch"] in ("res_finger", "cap_finger")


def _stl(triangles):
    out = bytearray(80) + struct.pack("<I", len(triangles))
    for tri in triangles:
        out += struct.pack("<3f", 0, 0, 1) + b"".join(struct.pack("<3f", *v) for v in tri) + b"\0\0"
    return bytes(out)


def test_model_files_are_centred_on_the_module_with_their_foot_at_zero():
    box = [((0, 0, 0), (40, 0, 0), (40, 20, 0)), ((0, 0, 5), (40, 0, 5), (40, 20, 5))]
    scene = displays.mesh_scene(displays.read_model("panel.stl", _stl(box)), 1.0, [0, 0, 0], [0, 0, 0])
    assert scene["box"] == [40.0, 5.0, 20.0] and scene["triangles"] == 2
    points = scene["meshes"][0]["mesh"]["box"]
    assert points == [-20.0, 0.0, -10.0, 20.0, 5.0, 10.0]
    turned = displays.mesh_scene(displays.read_model("panel.stl", _stl(box)), 2.0, [0, 0, 90], [1, 0, 0])
    assert turned["box"] == [40.0, 10.0, 80.0] and turned["meshes"][0]["mesh"]["box"][0] == pytest.approx(-19.0)
    obj = b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nusemtl red\nf 1 2 3 4\n"
    assert displays.read_model("q.obj", obj)[0]["positions"].shape == (6, 3)
    with pytest.raises(displays.DisplayError, match="STEP"):
        displays.read_model("panel.step", b"ISO-10303-21;")


def test_a_glb_is_read_with_its_node_transform_and_colour():
    positions = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 0, -1)
    gltf = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "translation": [0, 2, 0]}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}], "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, 1]}}],
            "buffers": [{"byteLength": len(positions)}], "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(positions)}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}]}
    text = json.dumps(gltf).encode()
    text += b" " * (-len(text) % 4)
    data = b"glTF" + struct.pack("<II", 2, 12 + 8 + len(text) + 8 + len(positions)) + struct.pack("<II", len(text), 0x4E4F534A) + text \
        + struct.pack("<II", len(positions), 0x004E4942) + positions
    meshes = displays.read_model("m.glb", data)
    assert meshes[0]["color"] == (1, 0, 0)
    assert meshes[0]["positions"].tolist() == [[0, 0, 2], [1, 0, 2], [0, 1, 2]]          # y up -> z up, -z -> +y


def test_the_editor_api_previews_uploads_and_saves(mine):
    data = _stl([((0, 0, 0), (50, 0, 0), (50, 80, 0)), ((0, 0, 3), (50, 0, 3), (50, 80, 3))])
    made = displaymods.upload({"name": "panel.stl", "data": base64.b64encode(data).decode()})
    assert made["upload"] == "panel.stl" and made["box"] == [50.0, 3.0, 80.0]
    doc = module(model={"file": "panel.stl", "scale": 1})
    shown = displaymods.preview({"doc": doc, "upload": "panel.stl"})
    shapes = {s["type"]: s for s in shown["panel"]["shapes"]}
    assert shapes["module"]["model"].startswith("/api/display-model?upload=panel.stl") and shapes["display"]["top"] == pytest.approx(3.0 - 1.6)
    assert any(p["t"] == "model" for p in shown["solid"]["shape"]) and "id: lcd35" in shown["yaml"]
    saved = displaymods.save({"doc": doc, "upload": "panel.stl"})
    assert (mine / "panel.stl").is_file() and saved["id"] == "lcd35" and any(r["id"] == "lcd35" and r["mine"] for r in saved["displays"])
    opened = displaymods.open_module("lcd35")
    assert opened["doc"]["model"]["file"] == "panel.stl" and "/api/display-model?id=lcd35" in opened["panel"]["shapes"][0]["model"]
    assert displaymods.model({"id": "lcd35"})["box"] == [50.0, 3.0, 80.0]
    assert {k["id"] for k in displaymods.status()["parts"]} >= {"touch_ft6206", "touch_gt911", "led"}
    displaymods.delete({"id": "lcd35"})
    assert "display:lcd35" not in kinds.KINDS
    with pytest.raises(displays.DisplayError, match="comes with embeddyn"):
        displays.delete("tft28_ctp")


def test_a_saved_module_is_a_schematic_part_that_keeps_its_event_pin(mine, tmp_path):
    from embeddyn.mechatronics.gui.document import graph_from_raw, raw_from_graph
    from embeddyn.mechatronics.gui.parts import display_module_parts, instantiate_part
    displaymods.save({"doc": module()})
    part = next(p for p in display_module_parts() if p["id"] == "displaymod_lcd35")
    assert part["category"] == "Displays" and part["kind"] == "instrument" and part["module"] == "lcd35"
    made = instantiate_part(part, "lcd35_1", tmp_path)["node"]
    assert made["settings"]["module"] == "lcd35" and made["ports"] == [{"name": "A", "direction": "in", "unit": "", "kind": "event", "signal": None}]
    made["ports"][0]["signal"] = "board1.display1_screen"               # what "Put on a board…" sets (boardbuilder.js)
    raw = raw_from_graph({"name": "t", "root": str(tmp_path), "nodes": [made], "wires": [], "signals": {}, "step_seconds": 0.01, "duration_seconds": 1})
    again = next(n for n in graph_from_raw(raw, tmp_path)["nodes"] if n["id"] == "lcd35_1")
    assert again["part"] == "displaymod_lcd35" and again["ports"][0]["signal"] == "board1.display1_screen" and again["ports"][0]["kind"] == "event"
    displaymods.delete({"id": "lcd35"})
    assert not any(p["id"] == "displaymod_lcd35" for p in display_module_parts())
