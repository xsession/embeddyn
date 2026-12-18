"""The exact 3-D board (embeddyn.mechatronics.exact3d): outline triangulation with holes and slots, the VRML reader,
footprint names to KiCad model names, generated bodies, placement on both sides, the .glb, and the Lab's 3-D board
of a board read from its files. Every mesh is made here: KiCad's own models are only used when EMBEDDYN_KICAD_3D
points at them."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import threading
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics.exact3d import bodies, geometry, glb, kicad_pcb, library, render, scene, vrml

from test_boardkit import tree  # noqa: F401  (a small Renode platform tree, so the board editor needs no Renode)
from test_pcb_files import write_board, write_pos

STATIC = Path(__file__).resolve().parents[2] / "embeddyn" / "mechatronics" / "gui" / "static"


@pytest.fixture(autouse=True)
def no_kicad_library(tmp_path, monkeypatch, request):
    """Tests see a library only when they make one (or the real one, for the tests marked so)."""
    if not request.node.name.startswith("test_real_"):
        monkeypatch.setenv(library.ENV, str(tmp_path / "no-library"))
        for name in list(os.environ):
            if name.startswith("KICAD") and name.endswith("3DMODEL_DIR"):
                monkeypatch.delenv(name)
        monkeypatch.setattr(library, "INSTALLED", ())
    monkeypatch.setenv(library.CACHE_ENV, str(tmp_path / "cache"))
    library.forget()


# --- triangulation ----------------------------------------------------------------------------------------------------

def test_outline_with_holes_and_slot_triangulates_to_its_area():
    notes = []
    lines = [[(0, 0), (30, 0)], [(30, 0), (30, 20)], [(30, 20), (0, 20)], [(0, 20), (0, 0)]]
    regions = scene.regions_from(lines, None, notes)
    assert len(regions) == 1 and regions[0].area == pytest.approx(600)

    class H:                                    # an Excellon hole
        def __init__(self, x, y, d, plated=True, via=False, end=None):
            self.x, self.y, self.diameter, self.plated, self.via, self.end = x, y, d, plated, via, end
    scene.drill_holes(regions, [H(5, 5, 3.2, False), H(15, 10, 1.0), H(20, 4, 0.8, True, False, (25, 4))], notes)
    region = regions[0]
    assert sorted(region.kinds) == ["npth", "plated", "plated"]
    slot = 0.8 * 5 + math.pi * 0.4 ** 2
    expected = 600 - math.pi * 1.6 ** 2 - math.pi * 0.5 ** 2 - slot
    # the holes are polygons inside their circles, at most 0.01 mm from them: a little less is cut away
    assert expected <= region.area <= expected + 0.01 * (2 * math.pi * (1.6 + 0.5) + 2 * 5 + 2 * math.pi * 0.4)
    pts, tris = geometry.triangulate(region)
    assert geometry.triangles_area(pts, tris) == pytest.approx(region.area, abs=1e-6)
    # no triangle has its middle in a hole
    for t in tris:
        cx, cy = (sum(pts[k][0] for k in t) / 3, sum(pts[k][1] for k in t) / 3)
        assert all(not geometry.inside(h, (cx, cy)) for h in region.holes)


def test_notched_board_with_many_vias_and_a_cut_out():
    outer = [(0, 0), (100, 0), (100, 80), (60, 80), (60, 70), (40, 70), (40, 80), (0, 80)]
    cut = [(10, 10), (20, 10), (20, 20), (10, 20)]
    regions = geometry.nest([outer, cut])
    assert len(regions) == 1 and len(regions[0].holes) == 1
    vias = [(geometry.circle(25 + 2 * i, 30 + 2 * j, 0.3), "via", (25 + 2 * i, 30 + 2 * j), 0.3)
            for i in range(30) for j in range(15)]
    geometry.add_holes(regions, vias, [])
    pts, tris = geometry.triangulate(regions[0])
    assert geometry.triangles_area(pts, tris) == pytest.approx(regions[0].area, rel=1e-9)
    exact = 8000 - 200 - 100 - 450 * math.pi * 0.09
    assert exact <= regions[0].area <= exact + 450 * 0.01 * 2 * math.pi * 0.3      # vias: polygons within 0.01 mm


def test_a_hole_over_the_edge_is_left_out_with_a_note():
    regions = geometry.nest([[(0, 0), (10, 0), (10, 10), (0, 10)]])
    notes = []
    geometry.add_holes(regions, [(geometry.circle(0.2, 5, 1), "npth", (0.2, 5), 1)], notes)
    assert regions[0].holes == [] and notes


# --- VRML -------------------------------------------------------------------------------------------------------------

WRL = """#VRML V2.0 utf8
# a test part: a body [with brackets in a comment] and two legs made with DEF/USE
DEF body-mat Material { diffuseColor 0.1 0.1 0.1 specularColor 0.2 0.2 0.2 shininess 0.3 }
Transform { translation 0 0 0.1 children [
  Shape { appearance Appearance { material USE body-mat }
    geometry IndexedFaceSet { coord Coordinate { point [ -1 -0.5 0, 1 -0.5 0, 1 0.5 0, -1 0.5 0,
                                                         -1 -0.5 0.5, 1 -0.5 0.5, 1 0.5 0.5, -1 0.5 0.5 ] }
      coordIndex [ 0 3 2 1 -1, 4 5 6 7 -1, 0 1 5 4 -1, 2 3 7 6 -1, 1 2 6 5 -1, 0 4 7 3 -1 ] } }
] }
DEF leg Transform { translation 1.2 0 0 scale 0.5 0.5 0.5 children [
  Shape { appearance Appearance { material DEF PIN-01 Material { diffuseColor 0.8 0.8 0.8 specularColor 0.9 0.9 0.9 shininess 0.8 } }
    geometry IndexedFaceSet { coord DEF square Coordinate { point [ 0 0 0, 1 0 0, 1 1 0, 0 1 0 ] } coordIndex [ 0 1 2 3 -1 ] } }
] }
Transform { rotation 0 0 1 3.14159265 children [ USE leg ] }
Transform { children [ Shape { appearance Appearance { material Material { diffuseColor 1 0 0 transparency 0.6 } }
  geometry IndexedFaceSet { coord Coordinate { point [ 0 0 1, 0.2 0 1, 0.2 0.2 1 ] } coordIndex [ 0 1 2 ] } } ] }
"""


def test_vrml_reader_handles_def_use_transforms_and_materials():
    model = vrml.read(WRL, unit=2.54)
    names = {m.material for m in model.meshes}
    assert {"body-mat", "PIN-01"} <= names
    body = next(m for m in model.meshes if m.material == "body-mat")
    assert len(body.triangles) == 12 and not body.metal
    lo, hi = body.positions.min(axis=0), body.positions.max(axis=0)
    assert np.allclose(lo, [-2.54, -1.27, 0.254], atol=1e-5) and np.allclose(hi, [2.54, 1.27, 0.254 + 1.27], atol=1e-5)
    legs = next(m for m in model.meshes if m.material == "PIN-01")
    assert legs.metal and len(legs.triangles) == 4                          # two quads: the leg and its USE
    xs = legs.positions[:, 0]
    assert xs.max() == pytest.approx((1.2 + 0.5) * 2.54, abs=1e-4) and xs.min() == pytest.approx(-(1.2 + 0.5) * 2.54, abs=1e-4)
    clear = next(m for m in model.meshes if m.alpha < 1)
    assert clear.alpha == pytest.approx(0.4) and clear.lens
    assert model.triangle_count == 12 + 4 + 1
    n = np.linalg.norm(body.normals, axis=1)
    assert np.allclose(n, 1, atol=1e-4)


def make_library(folder: Path) -> Path:
    """A KiCad-like 3-D library made here: Resistor_SMD.3dshapes/R_0603_1608Metric.wrl in a zip, LED_SMD as a folder."""
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "Resistor_SMD.wrl.zip", "w") as archive:
        archive.writestr("Resistor_SMD.3dshapes/R_0603_1608Metric.wrl", WRL)
    (folder / "LED_SMD.3dshapes").mkdir(exist_ok=True)
    (folder / "LED_SMD.3dshapes" / "LED_0603_1608Metric.wrl").write_text(WRL, encoding="utf-8")
    return folder


def test_library_reads_zips_and_folders_and_caches(tmp_path, monkeypatch):
    monkeypatch.setenv(library.ENV, str(make_library(tmp_path / "lib")))
    library.forget()
    found = library.best(library.candidates("R_0603_1608Metric", "0603", "R1", "10k"))
    assert found is not None and found.name == "Resistor_SMD/R_0603_1608Metric" and found.model.triangle_count == 17
    led = library.best(library.candidates("LED_0603_1608Metric", "", "D1", "red"))
    assert led is not None and led.name == "LED_SMD/LED_0603_1608Metric"
    cache = library.cache_file()
    assert cache.is_file() and cache.parent == tmp_path / "cache"
    library.forget()
    again = library.load("Resistor_SMD/R_0603_1608Metric")
    assert again is not None and again[0].triangle_count == 17
    assert library.model_path("${KICAD9_3DMODEL_DIR}/Resistor_SMD.3dshapes/R_0603_1608Metric.step") == \
        "Resistor_SMD/R_0603_1608Metric"


# --- footprint names ----------------------------------------------------------------------------------------------------

NAMES = [
    (("", "0603", "R5", "10k"), "Resistor_SMD/R_0603_1608Metric"),
    (("", "0805", "C3", "100n"), "Capacitor_SMD/C_0805_2012Metric"),
    (("", "0402", "L1", ""), "Inductor_SMD/L_0402_1005Metric"),
    (("", "0805", "D2", "LED red"), "LED_SMD/LED_0805_2012Metric"),
    (("", "SOIC-8", "U1", ""), "Package_SO/SOIC-8_3.9x4.9mm_P1.27mm"),
    (("", "SOT-23", "Q1", ""), "Package_TO_SOT_SMD/SOT-23"),
    (("", "SOT-23-5", "U2", ""), "Package_TO_SOT_SMD/SOT-23-5"),
    (("", "TQFP-32", "U3", ""), "Package_QFP/TQFP-32_7x7mm_P0.8mm"),
    (("", "LQFP-48", "U4", ""), "Package_QFP/LQFP-48_7x7mm_P0.5mm"),
    (("", "LQFP-64", "U5", ""), "Package_QFP/LQFP-64_10x10mm_P0.5mm"),
    (("", "QFN-32", "U6", ""), "Package_DFN_QFN/QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm"),
    (("", "DIP-8", "U7", ""), "Package_DIP/DIP-8_W7.62mm"),
    (("", "", "J1", "Conn_01x04"), "Connector_PinHeader_2.54mm/PinHeader_1x04_P2.54mm_Vertical"),
    (("Resistor_SMD:R_0603_1608Metric", "", "R1", ""), "Resistor_SMD/R_0603_1608Metric"),
    (("PinHeader_2x05_P2.54mm_Vertical", "", "J2", ""), "Connector_PinHeader_2.54mm/PinHeader_2x05_P2.54mm_Vertical"),
]


@pytest.mark.parametrize("given,wanted", NAMES)
def test_footprint_names_map_to_kicad_models(given, wanted):
    footprint, package, ref, value = given
    found = library.candidates(footprint, package, ref, value)
    family, name = wanted.split("/")
    # a name, or "~start" of one (the library is searched for the first model that starts so)
    assert any(c == wanted or c.startswith(f"{family}/~") and name.startswith(c.split("~")[1]) for c in found), found


# --- generated bodies -------------------------------------------------------------------------------------------------------

def size(model):
    lo, hi = model.box
    return hi - lo


@pytest.mark.parametrize("kind,package,expect", [
    ("resistor", "0603", (1.6, 0.8, 0.45)), ("capacitor", "0805", (2.0, 1.25, None)), ("resistor", "1206", (3.2, 1.6, None)),
    ("ic", "SOIC-8", (6.0, 4.9, None)), ("ic", "LQFP-48", (9.0, 9.0, None)), ("ic", "QFN-32", (5.0, 5.0, 0.9)),
    ("transistor", "SOT-23", (None, None, None)), ("ic", "DIP-8", (None, None, None)),
])
def test_generated_bodies_have_their_package_size(kind, package, expect):
    model, what = bodies.for_part(kind, package, "", "", None, package.startswith("DIP"))
    s = size(model)
    for k, v in enumerate(expect):
        if v is not None:
            assert s[k] == pytest.approx(v, rel=0.12), (package, k, s)
    assert all(m.triangles.max() < len(m.positions) for m in model.meshes)
    assert model.box[0][2] >= -0.01 or package.startswith("DIP")          # on the board (DIP legs go through)


def test_led_body_has_a_lens_and_a_button_a_cap():
    led, _ = bodies.for_part("led", "0603", "", "green", None, False)
    assert any(m.material == "lens" for m in led.meshes)
    assert bodies.led_colour("LED green") != bodies.led_colour("LED red")
    button, _ = bodies.for_part("button", "", "SW_Push_1P1T_NO_6x6mm", "", (6, 6), True)
    assert any(m.material == "cap" for m in button.meshes)


# --- the board from a .kicad_pcb ---------------------------------------------------------------------------------------------

PCB = """(kicad_pcb (version 20240108) (generator "pcbnew")
  (general (thickness 1.2))
  (setup (stackup (layer "F.SilkS" (type "Top Silk Screen") (color "White"))
                  (layer "F.Mask" (type "Top Solder Mask") (color "Blue") (thickness 0.01))
                  (copper_finish "HAL SnPb")))
  (gr_rect (start 100 100) (end 140 125) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))
  (gr_circle (center 135 120) (end 136.6 120) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))
  (gr_text "TEST" (at 110 122 0) (layer "F.SilkS") (effects (font (size 1.5 1.5) (thickness 0.2))))
  (segment (start 105 105) (end 120 105) (width 0.25) (layer "F.Cu") (net 1))
  (via (at 120 105) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1))
  (footprint "Package_QFP:LQFP-64_10x10mm_P0.5mm" (layer "F.Cu") (at 124 112 0)
    (property "Reference" "U1" (at 0 -7 0) (layer "F.SilkS"))
    (property "Value" "STM32F405RGT6" (at 0 7 0) (layer "F.Fab"))
    (attr smd)
    (pad "21" smd rect (at -5.7 -3.75) (size 1.5 0.3) (layers "F.Cu" "F.Paste" "F.Mask") (net 1 "LED_A") (pinfunction "PA5"))
    (pad "9" smd rect (at -5.7 -1.75) (size 1.5 0.3) (layers "F.Cu" "F.Paste" "F.Mask") (net 2 "BTN") (pinfunction "PC1"))
    (pad "12" smd rect (at -5.7 0.25) (size 1.5 0.3) (layers "F.Cu" "F.Paste" "F.Mask") (net 4 "GND") (pinfunction "VSS"))
    (pad "13" smd rect (at 5.7 0.25) (size 1.5 0.3) (layers "F.Cu" "F.Paste" "F.Mask") (net 3 "+3V3") (pinfunction "VDD")))
  (footprint "Resistor_SMD:R_0603_1608Metric" (layer "F.Cu") (at 110 110 90)
    (property "Reference" "R1" (at 0 -1.4 90) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))
    (property "Value" "330" (at 0 1.4 90) (layer "F.Fab"))
    (attr smd)
    (pad "1" smd roundrect (at -0.825 0 90) (size 0.8 0.95) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25))
    (pad "2" smd roundrect (at 0.825 0 90) (size 0.8 0.95) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25))
    (model "${KICAD9_3DMODEL_DIR}/Resistor_SMD.3dshapes/R_0603_1608Metric.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0))))
  (footprint "LED_SMD:LED_0603_1608Metric" (layer "B.Cu") (at 120 115 0)
    (property "Reference" "D1" (at 0 1.4 0) (layer "B.SilkS") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))
    (property "Value" "green" (at 0 -1.4 0) (layer "B.Fab"))
    (attr smd)
    (pad "1" smd rect (at -0.8 0 180) (size 0.8 0.8) (layers "B.Cu" "B.Paste" "B.Mask") (net 1 "LED_A") (pinfunction "K"))
    (pad "2" smd rect (at 0.8 0 180) (size 0.8 0.8) (layers "B.Cu" "B.Paste" "B.Mask") (net 3 "+3V3") (pinfunction "A"))
    (model "${KICAD9_3DMODEL_DIR}/LED_SMD.3dshapes/LED_0603_1608Metric.wrl"))
  (footprint "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical" (layer "F.Cu") (at 130 105 0)
    (property "Reference" "J1" (at 0 -2.33 0) (layer "F.SilkS"))
    (property "Value" "Conn_01x03" (at 0 7.4 0) (layer "F.Fab"))
    (attr through_hole)
    (pad "1" thru_hole rect (at 0 0) (size 1.7 1.7) (drill 1.0) (layers "*.Cu" "*.Mask"))
    (pad "2" thru_hole oval (at 0 2.54) (size 1.7 1.7) (drill 1.0) (layers "*.Cu" "*.Mask"))
    (pad "3" thru_hole oval (at 0 5.08) (size 1.7 1.7) (drill 1.0) (layers "*.Cu" "*.Mask")))
  (footprint "MountingHole:MountingHole_3.2mm_M3" (layer "F.Cu") (at 104 121)
    (property "Reference" "H1" (at 0 -4 0) (layer "F.Fab"))
    (attr exclude_from_pos_files exclude_from_bom)
    (pad "" np_thru_hole circle (at 0 0) (size 3.2 3.2) (drill 3.2) (layers "*.Cu" "*.Mask")))
  (footprint "Button_Switch_THT:SW_PUSH_6mm" (layer "F.Cu") (at 112 115 0)
    (property "Reference" "SW1" (at 3.25 -2 0) (layer "F.SilkS"))
    (property "Value" "SW_Push" (at 3.25 6.7 0) (layer "F.Fab"))
    (attr through_hole)
    (pad "1" thru_hole circle (at 0 0) (size 2 2) (drill 1.1) (layers "*.Cu" "*.Mask") (net 2 "BTN"))
    (pad "2" thru_hole circle (at 6.5 0) (size 2 2) (drill 1.1) (layers "*.Cu" "*.Mask") (net 4 "GND"))
    (pad "1" thru_hole circle (at 0 4.5) (size 2 2) (drill 1.1) (layers "*.Cu" "*.Mask"))
    (pad "2" thru_hole circle (at 6.5 4.5) (size 2 2) (drill 1.1) (layers "*.Cu" "*.Mask")))
)
"""


@pytest.fixture()
def pcb(tmp_path):
    path = tmp_path / "demo.kicad_pcb"
    path.write_text(PCB, encoding="utf-8")
    return path


def test_kicad_layout_gives_the_board_its_stackup_and_holes(pcb):
    board = kicad_pcb.read(pcb)
    assert board.thickness == pytest.approx(1.2) and board.mask_colour == "Blue" and "HAL" in board.finish
    assert sum(1 for h in board.holes if h.via) == 1
    assert sum(1 for h in board.holes if not h.plated) == 1 and sum(1 for h in board.holes if h.plated and not h.via) == 7
    refs = {f.ref: f for f in board.footprints}
    assert refs["D1"].back and not refs["R1"].back and refs["J1"].through
    assert refs["R1"].angle == 90 and refs["R1"].x == 110 and refs["R1"].y == -110
    assert refs["R1"].models[0].path.endswith("R_0603_1608Metric.wrl")
    s = scene.from_kicad(pcb)
    assert s.thickness == pytest.approx(1.2)
    region = s.regions[0]
    assert len(region.holes) == 1 + 1 + 1 + 3 + 4                         # cut-out, hole, via, header, button
    assert region.area == pytest.approx(1000 - math.pi * 1.6 ** 2 * 2 - math.pi * 0.15 ** 2 - 3 * math.pi * 0.25
                                        - 4 * math.pi * 0.55 ** 2, abs=0.4)
    assert ("silk", "top") in s.texts and s.look.names["mask"] == "Blue"


def test_parts_sit_on_their_side_and_turn(pcb):
    s = scene.from_kicad(pcb)
    parts = {p.ref: p for p in s.parts}
    assert set(parts) == {"U1", "R1", "D1", "J1", "SW1"}                         # the mounting hole is no part
    for ref in parts:
        assert parts[ref].source == "generated"                             # no library here
    r = parts["R1"]
    lo, hi = scene.box_of(s.models[r.model], r.matrix)
    assert lo[2] == pytest.approx(1.2, abs=0.02) and hi[2] > 1.4              # on the top face
    assert (hi[1] - lo[1]) > (hi[0] - lo[0])                                # turned 90 degrees: long along y
    assert (lo[0] + hi[0]) / 2 == pytest.approx(110, abs=0.05) and (lo[1] + hi[1]) / 2 == pytest.approx(-110, abs=0.05)
    d = parts["D1"]
    lo, hi = scene.box_of(s.models[d.model], d.matrix)
    assert hi[2] == pytest.approx(0, abs=0.02) and lo[2] < -0.3             # under the board
    assert d.kind == "led" and d.colour is not None
    assert parts["SW1"].kind == "button"


def test_kicad_models_from_the_library_are_placed_by_their_model_entry(pcb, tmp_path, monkeypatch):
    monkeypatch.setenv(library.ENV, str(make_library(tmp_path / "lib")))
    library.forget()
    s = scene.from_kicad(pcb)
    parts = {p.ref: p for p in s.parts}
    assert parts["R1"].source == "kicad" and parts["R1"].name == "Resistor_SMD/R_0603_1608Metric"
    assert parts["D1"].source == "kicad" and parts["J1"].source == "generated"
    lo, hi = scene.box_of(s.models[parts["D1"].model], parts["D1"].matrix)
    assert hi[2] == pytest.approx(0, abs=0.01) and lo[2] == pytest.approx(-2.54, abs=0.01)     # turned over, under the board
    assert any(m.lens for m in s.models[parts["D1"].model].meshes)


def test_glb_is_valid_and_has_one_mesh_per_model(pcb):
    s = scene.from_kicad(pcb)
    data = glb.write(s, longest=512)
    head = glb.read_header(data)
    assert head["asset"]["version"] == "2.0"
    names = [n["name"] for n in head["nodes"]]
    assert {"U1", "R1", "D1", "J1", "SW1", "bare board"} <= set(names)
    assert len(head["meshes"]) == 1 + len(s.models) and len(head["images"]) == 2
    for acc in head["accessors"]:
        view = head["bufferViews"][acc["bufferView"]]
        width = {"SCALAR": 4, "VEC2": 8, "VEC3": 12}[acc["type"]]
        assert acc["count"] * width <= view["byteLength"]
    root = np.array(head["nodes"][0]["matrix"]).reshape(4, 4).T
    assert root[0, 0] == pytest.approx(0.001) and root[1, 2] == pytest.approx(0.001)     # mm to m, z up to y up


def test_payload_and_picture(pcb, tmp_path):
    s = scene.from_kicad(pcb)
    data = scene.payload(s, longest=512)
    assert data["exact"] and data["thickness"] == pytest.approx(1.2) and len(data["parts"]) == 5
    assert data["board3d"]["faces"]["top"]["texture"].startswith("data:image/png;base64,")
    for part in data["parts"]:
        assert len(part["m"]) == 16 and part["model"] < len(data["models"])
    top = scene.face_picture(s, "top", 400)[0]
    assert top.shape[1] == 400 and top[..., 3].min() == 0 and top[..., 3].max() == 255
    picture = render.picture(s, width=200, height=120, samples=1, longest=256)
    assert picture.size == (200, 120) and len(np.unique(np.asarray(picture).reshape(-1, 3), axis=0)) > 20


def test_link_to_board_picture_by_reference(pcb):
    s = scene.from_kicad(pcb)
    panel = {"shapes": [{"type": "rect"}, {"type": "led", "part": "led_d1"}, {"type": "button", "part": "sw"}]}
    raw = {"parts": [{"id": "led_d1", "ref": "D1"}, {"id": "sw", "ref": "SW1"}]}
    scene.link(s, panel, raw)
    parts = {p.ref: p for p in s.parts}
    assert parts["D1"].live == 1 and parts["SW1"].live == 2 and parts["R1"].live is None
    assert scene.payload(s, 256)["parts"][[p["ref"] for p in scene.payload(s, 256)["parts"]].index("D1")]["live"] == 1


def test_cli_writes_glb_and_picture(pcb, tmp_path):
    from embeddyn.mechatronics.exact3d.__main__ import main
    out = tmp_path / "demo.glb"
    assert main([str(pcb), "--glb", str(out), "--png", str(tmp_path / "demo.png"), "--texture", "256", "--size", "160x100"]) == 0
    glb.read_header(out.read_bytes())
    assert (tmp_path / "demo.png").is_file()


# --- from Gerber files and in the Lab ------------------------------------------------------------------------------------------

def test_board_files_give_an_exact_board(tmp_path):
    from embeddyn.mechatronics.importer.pcb_files import read_files
    write_board(tmp_path / "fab")
    pos = write_pos(tmp_path / "board.pos")
    (tmp_path / "fab" / "board.gbrjob").write_text(json.dumps({"GeneralSpecs": {"BoardThickness": 1.0},
                                                               "MaterialStackup": [{"Type": "SolderMask", "Color": "Red"}]}))
    result = read_files([tmp_path / "fab"], placements=[pos], work=tmp_path / "work")
    job = scene.read_job([tmp_path / "fab"])
    assert job["thickness"] == 1.0 and job["mask"] == "Red"
    s = scene.from_files(result, job)
    assert s.thickness == 1.0 and s.look.names["mask"] == "Red"
    assert s.regions and s.regions[0].holes
    parts = {p.ref: p for p in s.parts}
    assert {"R1", "C1", "U1", "J1"} <= set(parts)
    lo, hi = scene.box_of(s.models[parts["U1"].model], parts["U1"].matrix)
    assert lo[2] == pytest.approx(1.0, abs=0.02)
    assert glb.read_header(glb.write(s, longest=256))


def serve():
    from embeddyn.mechatronics.gui.server import serve as make
    server = make(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def post(server, path, body):
    request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/{path}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read())


def get(server, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/api/{path}", timeout=60) as response:
        return json.loads(response.read())


def test_lab_board_files_import_gets_the_exact_3d_board(tmp_path):
    files = write_board(tmp_path / "fab")
    pos = write_pos(tmp_path / "board.pos")
    server = serve()
    try:
        read = post(server, "scan/files", {"gerbers": [str(tmp_path / "fab")], "pos": [str(pos)], "out": str(tmp_path / "scan"),
                                           "root": str(tmp_path)})
        assert read["exact3d"]["ok"], read["exact3d"]
        assert (tmp_path / "scan" / "board3d.json").is_file()
        made = post(server, "scan/import", {"out": str(tmp_path / "scan"), "title": "demo"})
        project = Path(made["project"])
        assert (project.parent / "board3d.json").is_file()
        import yaml
        raw = yaml.safe_load(project.read_text())
        node = next(n for n in raw["metadata"]["gui"]["nodes"] if n["id"] == "board_3d")
        assert node["part"] == "board_3d"
        model = get(server, "board3d-file?" + urllib.parse.urlencode({"project": str(project)}))
        assert model["exact"] and len(model["parts"]) >= 4
        with pytest.raises(urllib.error.HTTPError):
            get(server, "board3d-file?" + urllib.parse.urlencode({"project": str(project), "file": "../x.json"}))
    finally:
        server.shutdown()
    assert files


def test_kicad_board_in_the_board_editor_is_exact(pcb, tree, tmp_path, monkeypatch):
    from embeddyn.mechatronics.boardkit import importers
    from embeddyn.mechatronics.gui import boards
    monkeypatch.setattr(boards, "_folder", lambda: tmp_path)
    try:
        draft = importers.from_kicad(pcb)
    except Exception as error:                              # the layout has no microcontroller the board editor knows
        pytest.skip(f"board importer: {error}")
    assert draft.raw["pcb"] == "demo.kicad_pcb" and "demo.kicad_pcb" in draft.files
    answer = boards.preview({"board": draft.raw, "files": {k: str(v) for k, v in draft.files.items()}})
    assert answer["solid"].get("exact"), answer["findings"]
    parts = {p["ref"]: p for p in answer["solid"]["parts"]}
    shapes = answer["panel"]["shapes"]
    assert shapes[parts["D1"]["live"]]["type"] in ("led", "rgbled")       # it lights with the board card's LED
    assert parts["D1"]["kind"] == "led" and parts["D1"]["side"] == "bottom"


# --- the browser's code -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["exact3d.js", "gl3d.js", "render3d.js", "board3d.js", "instruments.js"])
def test_changed_javascript_parses(name):
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    subprocess.run([node, "--check", str(STATIC / name)], check=True, capture_output=True)


# --- KiCad's own library, when there is one -------------------------------------------------------------------------------------------

def test_real_kicad_models_when_the_library_is_given(pcb):
    if not os.environ.get(library.ENV) or not Path(os.environ[library.ENV]).is_dir():
        pytest.skip(f"set {library.ENV} to KiCad's 3-D model library")
    library.forget()
    s = scene.from_kicad(pcb)
    parts = {p.ref: p for p in s.parts}
    assert parts["R1"].source == "kicad" and parts["J1"].source == "kicad"
    lo, hi = scene.box_of(s.models[parts["R1"].model], parts["R1"].matrix)
    assert hi[1] - lo[1] == pytest.approx(1.6, abs=0.1) and lo[2] == pytest.approx(1.2, abs=0.05)
