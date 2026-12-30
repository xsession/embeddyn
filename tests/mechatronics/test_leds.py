"""The LEDs workspace of the Lab: the light engine (static/ledfx.js, run under Node), presets, playlists and the
firmware export (gui/leds.py), its HTTP API and its place in the page; with Renode and arduino-cli, the exported
sketch on an emulated Uno lights the WS2812 model with exactly the frames of the preview."""
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics import arduino_parts as ap
from embeddyn.mechatronics.gui import leds
from embeddyn.mechatronics.gui.server import serve

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "embeddyn/mechatronics/gui/static"
NODE = shutil.which("node")
EXAMPLE = ROOT / "examples/mechatronics/neopixel-ring-uno.yaml"


def _node(code: str, data=None):
    """Runs ESM code with `fx` (ledfx.js), `mc` (ledmech.js) and `input` (data) under Node; what it prints is JSON."""
    script = (f"import * as fx from {json.dumps((STATIC / 'ledfx.js').as_uri())};\n"
              f"import * as mc from {json.dumps((STATIC / 'ledmech.js').as_uri())};\n"
              f"const input = {json.dumps(data)};\n{code}\n")
    out = subprocess.run([NODE, "--input-type=module", "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=120)      # too long for a command line of Windows
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")


@pytest.fixture(autouse=True)
def leds_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("EMBEDDYN_LEDS_DIR", str(tmp_path / "leds"))
    return tmp_path / "leds"


# -- the light engine -----------------------------------------------------------------------------------------------
@needs_node
def test_every_effect_lights_every_layout_in_range_and_repeats():
    got = _node("""
      const layouts = { strip: fx.stripLayout(30), ring: fx.ringLayout(16), matrix: fx.matrixLayout(8, 8, true) };
      const out = {};
      for (const [name, L] of Object.entries(layouts)) for (const e of fx.EFFECTS) {
        const show = fx.newShow(L.n); show.segments[0].effect = e.id; show.segments[0].colors[1] = '#101010';
        const a = fx.renderFrames(show, L, 30, 60), b = fx.renderFrames(show, L, 30, 60);
        const sums = a.map((f) => f.reduce((x, y) => x + y, 0));
        out[`${name}:${e.id}`] = { n: a[0].length, same: a.every((f, i) => f.every((v, j) => v === b[i][j])),
          lit: Math.max(...sums), moves: new Set(sums).size > 1 || e.id === 'solid' || e.id === 'gradient' };
      }
      console.log(JSON.stringify({ out, ids: fx.EFFECTS.map((e) => e.id), pals: fx.PALETTES.map((p) => p.id) }));
    """)
    assert len(got["ids"]) >= 20 and len(set(got["ids"])) == len(got["ids"]) and len(got["pals"]) >= 12
    for key, r in got["out"].items():
        layout = key.split(":")[0]
        assert r["n"] == {"strip": 90, "ring": 48, "matrix": 192}[layout], key
        assert r["same"], f"{key} is not repeatable with the same seed"
        assert r["lit"] > 0, f"{key} never lights"
        assert r["moves"], f"{key} stands still"


@needs_node
def test_layouts_of_the_catalog_chains():
    parts = {item["id"]: item["metadata"] for item in ap.catalog_items() if "chain" in item["metadata"]}
    assert set(parts) == set(ap.CHAINS)
    got = _node("""
      const out = {};
      for (const [id, part] of Object.entries(input)) {
        const L = fx.layoutFromShape(part);
        out[id] = { kind: L.kind, n: L.n, cols: L.cols || 0, rows: L.rows || 0,
          inside: L.leds.every((l) => l.x >= -1e-9 && l.x <= 1 + 1e-9 && l.y >= -1e-9 && l.y <= 1 + 1e-9) };
      }
      console.log(JSON.stringify(out));
    """, parts)
    for part_id, leds_n in ap.CHAINS.items():
        assert got[part_id]["n"] == leds_n and got[part_id]["inside"], part_id
    for ring in ("neopixel-ring-12", "neopixel-ring-16", "neopixel-ring-24", "adafruit-circuit-playground"):
        assert got[ring]["kind"] == "ring", ring
    for strip in ("neopixel-stick-8", "neopixel-strip-30", "dotstar-strip-30"):
        assert got[strip]["kind"] == "strip", strip
    assert got["neopixel-matrix-8x8"] == {"kind": "matrix", "n": 64, "cols": 8, "rows": 8, "inside": True}


@needs_node
def test_segments_mirror_reverse_brightness_and_current_limit():
    got = _node("""
      const L = fx.stripLayout(10);
      const solid = (start, stop, c) => fx.newSegment(start, stop, { effect: 'solid', colors: [c, '#000000', '#000000'] });
      const two = { ...fx.newShow(10), brightness: 255, segments: [solid(0, 4, '#ff0000'), solid(4, 10, '#0000ff')] };
      const f = fx.render(two, L, 0).rgb;
      const half = fx.render({ ...two, brightness: 128 }, L, 0);
      const off = fx.render({ ...two, on: false }, L, 0);
      const white = { ...fx.newShow(10), brightness: 255, segments: [solid(0, 10, '#ffffff')] };
      const full = fx.render(white, L, 0), limited = fx.render({ ...white, limit_mA: 300 }, L, 0);
      const wipe = (over) => fx.render({ ...fx.newShow(10), brightness: 255, segments: [fx.newSegment(0, 10,
        { effect: 'scanner', speed: 0, intensity: 0, colors: ['#ffffff', '#000000', '#000000'], ...over })] }, L, 0).rgb;
      const plain = wipe({}), rev = wipe({ reverse: true }), mir = wipe({ mirror: true });
      console.log(JSON.stringify({ f: Array.from(f), half: half.rgb[0], off: off.mA, offMax: Math.max(...off.rgb),
        full: full.mA, limited: limited.mA, isLimited: limited.limited, plain: Array.from(plain), rev: Array.from(rev), mir: Array.from(mir),
        fit: fx.fitShow({ segments: [{ start: 5, stop: 40 }, { start: 50, stop: 60 }] }, 10).segments.map((s) => [s.start, s.stop]),
        playlist: [0, 4999, 5000, 12000, 16000].map((t) => fx.playlistAt({ repeat: true, items: [{ preset: 'a', seconds: 5 }, { preset: 'b', seconds: 10 }] }, t).item.preset),
        once: fx.playlistAt({ repeat: false, items: [{ preset: 'a', seconds: 1 }] }, 5000).done }));
    """)
    rgb = got["f"]
    assert rgb[:12] == [255, 0, 0] * 4 and rgb[12:] == [0, 0, 255] * 6
    assert 126 <= got["half"] <= 130
    assert got["offMax"] == 0 and got["off"] == 10                  # idle current of 10 LEDs at 1 mA
    assert got["full"] == 10 + 10 * 3 * 20 and got["isLimited"] and got["limited"] <= 300
    lit = lambda frame: [i for i in range(10) if frame[i * 3] > 0]   # noqa: E731
    assert lit(got["plain"]) == [0] and lit(got["rev"]) == [9]
    assert set(lit(got["mir"])) == {0, 9}
    assert got["fit"] == [[5, 10]]
    assert got["playlist"] == ["a", "a", "b", "b", "a"] and got["once"] is True


@needs_node
def test_matrix_wiring_size_data_in_runs_zigzag_and_out():
    matrix = {item["id"]: item["metadata"] for item in ap.catalog_items()}["neopixel-matrix-8x8"]
    got = _node("""
      const w = (over) => ({ cols: 4, rows: 3, data_in: 'top-left', runs: 'rows', zigzag: false, ...over });
      const cases = {
        rows: w({}), zig: w({ zigzag: true }), br_cols: w({ data_in: 'bottom-right', runs: 'columns' }),
        tr_cols_zig: w({ data_in: 'top-right', runs: 'columns', zigzag: true }),
      };
      const out = {};
      for (const [name, wiring] of Object.entries(cases)) out[name] = { cells: fx.matrixCells(wiring), out: fx.wiringOut(wiring),
        to: Object.fromEntries(fx.CORNERS.map((c) => [c, fx.wiringsTo(wiring, c)])) };
      const L = fx.matrixLayout(4, 3, cases.br_cols);
      const part = fx.matrixPart(input, { cols: 16, rows: 4, data_in: 'bottom-right', runs: 'columns', zigzag: true });
      const back = fx.layoutFromShape(part);
      console.log(JSON.stringify({ out, layout: { n: L.n, out: L.out, first: [L.leds[0].col, L.leds[0].row], wiring: L.wiring },
        catalog: fx.layoutFromShape(input).wiring, catalogOut: fx.layoutFromShape(input).out,
        part: { leds: part.chain.leds, size: part.size_mm, px: part.shape.filter((p) => Number.isInteger(p.px)).length },
        back: back.wiring, same: fx.matrixPart(input, { x: 0.1 }) === input,
        of: fx.wiringOf({ zigzag: true }, input), norm: fx.normWiring({ cols: 999, rows: 0, data_in: 'middle', runs: 'x', zigzag: 'true' }),
        old: fx.matrixLayout(3, 2, true).leds.map((l) => [l.col, l.row]) }));
    """, matrix)
    o = got["out"]
    assert o["rows"]["cells"] == [[c, r] for r in range(3) for c in range(4)] and o["rows"]["out"] == "bottom-right"
    assert o["zig"]["cells"][4:8] == [[3, 1], [2, 1], [1, 1], [0, 1]] and o["zig"]["out"] == "bottom-right"
    assert o["br_cols"]["cells"][:4] == [[3, 2], [3, 1], [3, 0], [2, 2]] and o["br_cols"]["out"] == "top-left"
    assert o["tr_cols_zig"]["cells"][:6] == [[3, 0], [3, 1], [3, 2], [2, 2], [2, 1], [2, 0]] and o["tr_cols_zig"]["out"] == "top-left"
    # From the top left, a 4 x 3 matrix can end at the top right (down the columns, zigzag) or the bottom right.
    to = o["rows"]["to"]
    assert to["top-left"] == [] and to["bottom-left"] == []
    assert to["top-right"] == [{"runs": "columns", "zigzag": True}]
    assert {"runs": "rows", "zigzag": False} == to["bottom-right"][0] and len(to["bottom-right"]) == 3
    assert got["layout"]["n"] == 12 and got["layout"]["out"] == "top-left" and got["layout"]["first"] == [3, 2]
    # The catalog's 8 x 8 runs along the rows from the top left, progressive; its wiring is found from its shape.
    one = lambda w: {k: w[k] for k in ("cols", "rows", "data_in", "runs", "zigzag")}     # noqa: E731
    assert one(got["catalog"]) == {"cols": 8, "rows": 8, "data_in": "top-left", "runs": "rows", "zigzag": False}
    assert got["catalogOut"] == "bottom-right"
    # Settings rebuild the part: a 16 x 4 panel, LED n where the chain puts it, read back as the same wiring.
    assert got["part"]["leds"] == 64 and got["part"]["px"] == 64 and got["part"]["size"][0] > got["part"]["size"][2]
    assert one(got["back"]) == {"cols": 16, "rows": 4, "data_in": "bottom-right", "runs": "columns", "zigzag": True}
    assert got["same"] is True and got["of"]["cols"] == 8 and got["of"]["zigzag"] is True
    assert got["norm"] == {"cols": 128, "rows": 1, "data_in": "top-left", "runs": "rows", "zigzag": True, "panels_x": 1, "panels_y": 1,
                           "panel_in": "top-left", "panel_runs": "rows", "panel_zigzag": False, "panel_wiring": {}}
    assert got["old"] == [[0, 0], [1, 0], [2, 0], [2, 1], [1, 1], [0, 1]]


@needs_node
def test_panels_chained_into_a_large_matrix():
    matrix = {item["id"]: item["metadata"] for item in ap.catalog_items()}["neopixel-matrix-8x8"]
    got = _node("""
      const w = { cols: 4, rows: 2, data_in: 'top-left', runs: 'rows', zigzag: true, panels_x: 2, panels_y: 2,
        panel_in: 'top-left', panel_runs: 'rows', panel_zigzag: true, panel_wiring: '1,0=top-right; 1,1=bottom-right; 5,5=top-left' };
      const panels = fx.matrixPanels(w).map((p) => ({ n: p.n, tile: p.tile, first: p.first, in: p.in, out: p.out, own: p.own,
        start: p.cells[0], end: p.cells[p.cells.length - 1] }));
      const L = fx.matrixLayout(4, 2, w), cells = fx.matrixCells(w);
      const part = fx.matrixPart(input, { zigzag: true, panels_x: 3, panels_y: 2, panel_zigzag: true });
      const back = fx.layoutFromShape(part);
      console.log(JSON.stringify({ panels, n: L.n, cols: L.cols, rows: L.rows, out: L.out,
        unique: new Set(cells.map((c) => c.join(','))).size, norm: fx.normWiring(w).panel_wiring,
        text: fx.formatPanelWiring(fx.parsePanelWiring('0,1=columns progressive;1,0=bottom-left zigzag; junk')),
        settings: fx.wiringSettings(w).panel_wiring, to: fx.wiringsTo(w, 'bottom-left', '1,0'), none: fx.wiringsTo(w, 'top-right', '1,0'),
        part: { leds: part.chain.leds, boards: part.shape.filter((p) => !Number.isInteger(p.px)).length, px: part.shape.filter((p) => Number.isInteger(p.px)).length },
        back: { n: back.n, cols: back.cols, rows: back.rows } }));
    """, matrix)
    # Panels in zigzag along the rows of panels: 1 top left, 2 top right, 3 bottom right, 4 bottom left.
    assert [(p["n"], p["tile"], p["first"]) for p in got["panels"]] == [(0, "0,0", 0), (1, "1,0", 8), (2, "1,1", 16), (3, "0,1", 24)]
    p = {x["tile"]: x for x in got["panels"]}
    assert p["0,0"]["in"] == "top-left" and p["0,0"]["out"] == "bottom-left" and not p["0,0"]["own"]
    assert p["1,0"]["in"] == "top-right" and p["1,0"]["own"] and p["1,0"]["start"] == [7, 0] and p["1,0"]["end"] == [7, 1]
    assert p["1,1"]["in"] == "bottom-right" and p["1,1"]["start"] == [7, 3]
    assert p["0,1"]["start"] == [0, 2] and p["0,1"]["end"] == [0, 3]
    assert got["n"] == 32 and got["cols"] == 8 and got["rows"] == 4 and got["unique"] == 32 and got["out"] == "bottom-left"
    assert got["norm"] == {"1,0": {"data_in": "top-right"}, "1,1": {"data_in": "bottom-right"}}         # 5,5 is outside the grid
    assert got["text"] == "0,1=columns progressive; 1,0=bottom-left zigzag"
    assert got["settings"] == "1,0=top-right; 1,1=bottom-right"
    # Panel 1,0 comes in at its top right: it can go out at the bottom left progressive, along the rows or down the columns.
    assert got["to"] == [{"runs": "rows", "zigzag": False}, {"runs": "columns", "zigzag": False}] and got["none"] == []
    # A part with 3 x 2 panels of the catalog's 8 x 8: six boards, 384 LEDs, read back as a 24 x 16 matrix.
    assert got["part"] == {"leds": 384, "boards": 6, "px": 384}
    assert got["back"] == {"n": 384, "cols": 24, "rows": 16}


@needs_node
def test_module_capacitors_notches_and_joints():
    got = _node("""
      const M = (o) => mc.normMech(o, 8), check = (o, c = 8, r = 8) => mc.checkModule(M(o), c, r).map((x) => x.level + ': ' + x.text);
      console.log(JSON.stringify({
        defaults: M({}), notches: mc.wallNotches(M({})), back: mc.wallNotches(M({ cap_side: 'back' })), turned: mc.wallNotches(M({ cap_turn: true })),
        inside: check({ caps: '0402', cap_x: 2.6, cap_y: 0 }), overlap: check({ cap_y: 0 }), posts: check({ joints: 'tabs', boss: 5 }),
        fits: check({ joints: 'screws' }, 16, 16), low: check({ diffuser: true, diffuser_gap: 1 }), tall: check({ caps: '1206', led_package: '2020', cap_y: 2.5 }),
        screws: mc.jointPoints(M({ joints: 'screws' }), 16, 16).map((j) => [j.x, j.y]),
        tabs: mc.jointPoints(M({ joints: 'tabs' }), 8, 8).map((j) => [j.kind, j.edge, j.x, j.y]),
        seams: mc.seams(M({ joints: 'magnets' }), { cols: 8, rows: 8, panels_x: 2, panels_y: 2 }).map((s) => [s.a, s.b, s.x, s.y]),
      }));
    """)
    d = got["defaults"]
    assert (d["pitch"], d["caps"], d["cap_y"], d["grid_wall"], d["boss"]) == (8, "0603", 3.4, 1.2, 3.4)
    # The 0603 below each LED reaches under the wall to the next row: a notch 1.6 + 2 x 0.3 wide, 0.8 + 0.3 high.
    assert got["notches"] == [{"wall": "bottom", "from": 2.9, "to": 5.1, "height": 1.1}]
    assert got["back"] == []                                          # on the back: nothing under the grid
    assert [n["wall"] for n in got["turned"]] == ["bottom"] and got["turned"][0]["to"] - got["turned"][0]["from"] < 1.5
    assert any("inside the cells" in t for t in got["inside"])
    assert any(t.startswith("error: the capacitor overlaps the LED") for t in got["overlap"])
    assert any(t.startswith("error: tabs posts") and "3.64" in t for t in got["posts"])
    assert any(t.startswith("ok: 9 screw posts") for t in got["fits"])
    assert any(t.startswith("error: the diffuser gap") for t in got["low"])
    assert any(t.startswith("warn: the capacitor (1.1 mm) is taller") for t in got["tall"])
    assert got["screws"] == [[32, 32], [64, 32], [96, 32], [32, 64], [64, 64], [96, 64], [32, 96], [64, 96], [96, 96]]
    assert got["tabs"] == [["tab", "right", 64, 32], ["slot", "left", 0, 32], ["tab", "bottom", 32, 64], ["slot", "top", 32, 0]]
    # 2 x 2 modules: two vertical seams and two horizontal ones, one magnet pair each.
    assert sorted(got["seams"]) == [["0,0", "0,1", 32, 64], ["0,0", "1,0", 64, 32], ["0,1", "1,1", 64, 96], ["1,0", "1,1", 96, 64]]


@needs_node
def test_diffuser_light_and_3d_parts():
    matrix = {item["id"]: item["metadata"] for item in ap.catalog_items()}["neopixel-matrix-8x8"]
    got = _node("""
      const M = (o) => mc.normMech({ diffuser: true, ...o }, 8);
      const one = (o) => {           // LED 1 of a 3 x 1 strip lit white: the light over cells 0, 1, 2
        const k = mc.diffusionKernel(M(o), 4), img = mc.diffuse(k, 3, 1, [[0, 0], [1, 0], [2, 0]], new Uint8Array([0, 0, 0, 255, 255, 255, 0, 0, 0]));
        return [0, 1, 2].map((c) => img[(1 * 12 + c * 4 + 1) * 4]);
      };
      const part = mc.mechPart(fx.matrixPart(input, { panels_x: 2 }), { diffuser: true, joints: 'magnets', panels_x: 2 });
      const off = mc.mechPart(input, { grid: true }), plain = mc.mechPart(input, {});
      const lit = part.shape.filter((q) => Number.isInteger(q.px));
      console.log(JSON.stringify({
        grid: mc.optics(M({})), open: mc.optics(M({ grid: false })), near: mc.optics(M({ grid: false, diffuser_gap: 3 })),
        far: mc.optics(M({ grid: false, diffuser_gap: 20 })), clear: mc.optics(M({ diffuser_material: 'clear', grid: false, diffuser_gap: 3 })),
        walled: one({}), spread: one({ grid: false }),
        part: { lit: lit.length, y: lit[0].p[1], size: lit[0].s[0], magnets: part.shape.filter((q) => q.t === 'cyl').length,
                caps: part.shape.filter((q) => q.c === '#b8946a').length },
        offLit: off.shape.filter((q) => Number.isInteger(q.px))[0].p[1], same: plain === input,
      }));
    """, matrix)
    g, o = got["grid"], got["open"]
    assert g["crosstalk"] == 0 and o["crosstalk"] > 0.5 and got["near"]["crosstalk"] < o["crosstalk"]
    assert got["far"]["spot_mm"] > o["spot_mm"] > got["near"]["spot_mm"]
    assert g["through"] < o["through"] == 0.5 and got["clear"]["uniformity"] < got["far"]["uniformity"]
    assert got["walled"][1] > 100 and got["walled"][0] == 0 == got["walled"][2]          # a grid keeps the light in its cell
    assert got["spread"][0] > 20 and got["spread"][2] > 20                                # without one it reaches the neighbours
    # Two modules with a diffuser: the 128 LED primitives become the lit cells on the sheet (8 mm up, 3 mm thick).
    p = got["part"]
    assert p["lit"] == 128 and p["size"] == 6.8 and p["caps"] == 128 and p["magnets"] == 8 and abs(p["y"] - (1.6 + 8 + 1.5)) < 0.2
    assert got["offLit"] < 5 and got["same"]


@needs_node
def test_module_scad_export():
    text = _node("""
      console.log(JSON.stringify(mc.moduleScad(mc.normMech({ diffuser: true, joints: 'magnets' }, 8), 8, 8, 'test')));
    """)
    assert text.startswith("// test: 8 x 8 LEDs at 8 mm")
    for block in ("module grid()", "module diffuser()", "module board()", "grid();", "%diffuser();", "%board();"):
        assert block in text
    assert text.count("magnet-N pocket") == 2 and text.count("magnet-S pocket") == 2
    assert "// bottom wall" in text and "0603 capacitor" in text and "opal acrylic" in text
    assert text.count("{") == text.count("}") and text.count("(") == text.count(")") and text.count("[") == text.count("]")
    screws = _node("""console.log(JSON.stringify(mc.moduleScad(mc.normMech({ joints: 'screws', caps: 'none' }, 10), 16, 16)));""")
    assert screws.count("// screw\n") == 9 and "notches" not in screws and "capacitor" not in screws


def test_matrix_wiring_settings_are_saved_with_the_project():
    from embeddyn.mechatronics.gui.document import graph_from_raw, load_graph, raw_from_graph
    graph = load_graph(EXAMPLE)
    node = next(n for n in graph["nodes"] if n["id"] == "ring")
    node["settings"].update(component="neopixel-matrix-8x8", cols=16, rows=4, data_in="bottom-right", runs="columns", zigzag=True,
                            panels_x=2, panels_y=3, panel_in="bottom-left", panel_runs="columns", panel_zigzag=True,
                            panel_wiring="1,0=top-right columns", pitch=10, caps="0805", cap_side="front", diffuser=True,
                            diffuser_gap=12, grid=True, joints="magnets", boss=5)
    again = graph_from_raw(raw_from_graph(graph), Path(graph["root"]), EXAMPLE)
    settings = next(n for n in again["nodes"] if n["id"] == "ring")["settings"]
    assert {k: settings[k] for k in ("cols", "rows", "data_in", "runs", "zigzag", "panels_x", "panels_y", "panel_in", "panel_runs",
                                     "panel_zigzag", "panel_wiring")} == \
        {"cols": 16, "rows": 4, "data_in": "bottom-right", "runs": "columns", "zigzag": True, "panels_x": 2, "panels_y": 3,
         "panel_in": "bottom-left", "panel_runs": "columns", "panel_zigzag": True, "panel_wiring": "1,0=top-right columns"}
    assert {k: settings[k] for k in ("pitch", "caps", "diffuser", "diffuser_gap", "grid", "joints", "boss")} == \
        {"pitch": 10, "caps": "0805", "diffuser": True, "diffuser_gap": 12, "grid": True, "joints": "magnets", "boss": 5}


# -- presets, playlists, export ---------------------------------------------------------------------------------------
SHOW = {"on": True, "brightness": 100, "segments": [{"start": 0, "stop": 16, "effect": "fire"}]}


def test_presets_and_playlists_are_saved_and_checked(leds_dir):
    assert leds.load()["presets"] == [] and leds.load()["folder"] == str(leds_dir)
    saved = leds.save({"presets": [{"name": "Warm", "show": SHOW}, {"name": "Cold", "show": SHOW}],
                       "playlists": [{"name": "Evening", "items": [{"preset": "Warm", "seconds": 30}, {"preset": "Cold", "seconds": "5"}]}]})
    assert saved["playlists"][0] == {"name": "Evening", "repeat": True,
                                     "items": [{"preset": "Warm", "seconds": 30.0}, {"preset": "Cold", "seconds": 5.0}]}
    assert [p["name"] for p in leds.load()["presets"]] == ["Warm", "Cold"]
    assert json.loads((leds_dir / "leds.json").read_text())["presets"][0]["show"] == SHOW
    for bad, message in [
        ({"presets": [{"name": "", "show": SHOW}]}, "name"),
        ({"presets": [{"name": "A", "show": SHOW}, {"name": "A", "show": SHOW}]}, "two presets"),
        ({"presets": [{"name": "A", "show": {"segments": []}}]}, "no segments"),
        ({"presets": [{"name": "A", "show": SHOW}], "playlists": [{"name": "L", "items": [{"preset": "B", "seconds": 1}]}]}, "not a preset"),
        ({"presets": [{"name": "A", "show": SHOW}], "playlists": [{"name": "L", "items": [{"preset": "A", "seconds": 0}]}]}, "0 to 3600"),
    ]:
        with pytest.raises(ValueError, match=message):
            leds.save(bad)
    assert len(leds.load()["presets"]) == 2                          # a refused save keeps the file


def test_saves_that_overlap_all_land(leds_dir):
    # The workspace saves on every click: adding two presets to a playlist sends two saves at once. With one shared
    # leds.tmp the second rename found its file gone (FileNotFoundError in the Lab).
    errors = []

    def one(k):
        try:
            leds.save({"presets": [{"name": f"P{k}", "show": SHOW}], "playlists": []})
        except Exception as error:                                   # noqa: BLE001 - collected for the assert
            errors.append(error)

    threads = [threading.Thread(target=one, args=(k,)) for k in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert leds.load()["presets"][0]["name"].startswith("P")
    assert [p.name for p in leds_dir.iterdir()] == ["leds.json"]     # no temporary file left behind


def test_export_writes_sketches_and_headers():
    frames = ["ff0000" "00ff00", "0000ff" "ffffff"]
    neo = leds.export({"frames": frames, "leds": 2, "fps": 20, "name": "Ring show!", "pin": 5})
    assert neo["file"] == "ring_show.ino"
    text = neo["text"]
    for piece in ("#include <Adafruit_NeoPixel.h>", "#define LED_PIN 5", "#define LED_COUNT 2", "#define FRAME_COUNT 2",
                  "#define FRAME_MS 50", "{ 0xff, 0x00, 0x00, 0x00, 0xff, 0x00 },", "NEO_GRB + NEO_KHZ800", "chain.show();"):
        assert piece in text, piece
    dot = leds.export({"frames": frames, "leds": 2, "chip": "APA102", "pin": 11, "clock_pin": 13})["text"]
    assert "Adafruit_DotStar chain(LED_COUNT, DATA_PIN, CLOCK_PIN, DOTSTAR_BGR)" in dot and "#define CLOCK_PIN 13" in dot
    fast = leds.export({"frames": frames, "leds": 2, "library": "fastled"})["text"]
    assert "FastLED.addLeds<WS2812B, DATA_PIN, GRB>(leds, LED_COUNT);" in fast and "CLOCK_PIN" not in fast
    fast_sk = leds.export({"frames": frames, "leds": 2, "library": "fastled", "chip": "sk9822"})["text"]
    assert "FastLED.addLeds<SK9822, DATA_PIN, CLOCK_PIN, BGR>" in fast_sk
    header = leds.export({"frames": frames, "leds": 2, "library": "header", "name": "fx"})
    assert header["file"] == "fx.h" and "#ifndef FX_H" in header["text"] and "PROGMEM" not in header["text"]
    for body, message in [({"frames": [], "leds": 2}, "no frames"), ({"frames": ["ff00"], "leds": 2}, "3 per LED"),
                          ({"frames": ["00" * 3000] * 100, "leds": 1000}, "too long"), ({"frames": frames, "leds": 2, "library": "x"}, "library")]:
        with pytest.raises(ValueError, match=message):
            leds.export(body)


# -- the Lab --------------------------------------------------------------------------------------------------------------
@pytest.fixture
def lab():
    server = serve(None, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.lab_state.stop_all()
    server.server_close()


def _post(base, path, body):
    request = urllib.request.Request(f"{base}/api/{path}", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_http_api(lab, leds_dir):
    with urllib.request.urlopen(f"{lab}/api/leds", timeout=10) as response:
        assert json.loads(response.read())["presets"] == []
    status, saved = _post(lab, "leds/save", {"presets": [{"name": "A", "show": SHOW}], "playlists": []})
    assert status == 200 and saved["presets"][0]["name"] == "A" and (leds_dir / "leds.json").is_file()
    status, error = _post(lab, "leds/save", {"presets": [{"name": "A", "show": {}}]})
    assert status == 400 and "no segments" in error["error"]
    status, out = _post(lab, "leds/export", {"frames": ["010203"], "leds": 1, "library": "header"})
    assert status == 200 and "0x01, 0x02, 0x03" in out["text"]
    for name in ("leds.js", "ledfx.js"):
        with urllib.request.urlopen(f"{lab}/{name}", timeout=10) as response:
            assert response.status == 200


def test_the_workspace_is_in_the_page():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'data-ws="leds"' in html and 'id="ws-leds"' in html and '<script type="module" src="/leds.js"></script>' in html
    assert "'leds'" in (STATIC / "studio.js").read_text(encoding="utf-8").split("const WORKSPACES", 1)[1].split("\n", 1)[0]
    script = (STATIC / "leds.js").read_text(encoding="utf-8")
    for element in re.findall(r"\$\('([a-z0-9-]+)'\)", script):
        assert f'id="{element}"' in html, element
    if NODE:
        for name in ("leds.js", "ledfx.js", "scene3d.js"):
            assert subprocess.run([NODE, "--check", str(STATIC / name)], capture_output=True).returncode == 0, name


# -- on the emulated board --------------------------------------------------------------------------------------------------
RENODE = os.environ.get("RENODE_BIN", "")
ARDUINO = shutil.which("arduino-cli")


@needs_node
@pytest.mark.skipif(not (RENODE and Path(RENODE).is_file() and ARDUINO and (Path(RENODE).parent / "platforms/boards/arduino/arduino_uno.repl").is_file()),
                    reason="needs RENODE_BIN (with the AVR boards and Parts.WS2812) and arduino-cli with arduino:avr and Adafruit NeoPixel")
def test_exported_sketch_on_an_emulated_uno_shows_the_preview_frames(tmp_path):
    frames = _node("""
      const show = fx.newShow(16); show.segments[0].effect = 'comet';
      console.log(JSON.stringify(fx.renderFrames(show, fx.ringLayout(16), 20, 40).map((f) => Buffer.from(f).toString('hex'))));
    """)
    sketch = tmp_path / "ring_comet"
    sketch.mkdir()
    (sketch / "ring_comet.ino").write_text(leds.export({"frames": frames, "leds": 16, "fps": 20, "name": "ring_comet", "pin": 6})["text"])
    built = subprocess.run([ARDUINO, "compile", "-b", "arduino:avr:uno", "--output-dir", str(tmp_path / "out"), str(sketch)],
                           capture_output=True, text=True, timeout=600)
    if built.returncode and "No such file or directory" in built.stdout + built.stderr:
        pytest.skip("the Adafruit NeoPixel library is not installed")
    assert built.returncode == 0, built.stdout + built.stderr
    (tmp_path / "ring.repl").write_text("neo: Parts.WS2812 @ portd 6\n    count: 16\n\nportd:\n    6 -> neo@0\n")
    lines = ['mach create "uno"', "machine LoadPlatformDescription @platforms/boards/arduino/arduino_uno.repl",
             f"machine LoadPlatformDescription @{tmp_path / 'ring.repl'}", f"sysbus LoadHEX @{tmp_path / 'out/ring_comet.ino.hex'}"]
    for step in (0.5, 0.03, 0.47):
        lines += [f'emulation RunFor "{step}"', 'echo "SNAP"', "sysbus.portd.neo Frames", "sysbus.portd.neo Colors"]
    (tmp_path / "run.resc").write_text("\n".join(lines + ["quit"]) + "\n")
    run = subprocess.run([RENODE, "--disable-xwt", "--console", "-e", f"include @{tmp_path / 'run.resc'}"], capture_output=True,
                         text=True, cwd=Path(RENODE).parent, timeout=600, stdin=subprocess.DEVNULL)
    log = re.sub(r"\x1b\[[0-9;]*m", "", run.stdout + run.stderr)
    assert "error executing command" not in log, log[-2000:]
    snaps = re.findall(r"SNAP.*?(0x[0-9A-Fa-f]+).*?((?:[0-9A-F]{6} ){15}[0-9A-F]{6})", log, re.S)
    assert len(snaps) == 3, log[-2000:]
    for latches, colors in snaps:
        # The first latch is setup()'s chain.show() with all LEDs off; latch k + 2 shows frame k.
        frame = (int(latches, 16) - 2) % len(frames)
        want = " ".join(frames[frame][i * 6:i * 6 + 6].upper() for i in range(16))
        assert colors.strip() == want, (latches, colors, want)


# -- the example: firmware made in the workspace, its frames back in the Lab -------------------------------------------------
SKETCH = ROOT / "examples/mechatronics/firmware/neopixel-ring-uno/neopixel-ring-uno.ino"


def _sketch_frames() -> list[bytes]:
    text = SKETCH.read_text(encoding="utf-8")
    rows = re.findall(r"\{ ((?:0x[0-9a-f]{2}, )*0x[0-9a-f]{2}) \},", text)
    return [bytes(int(v, 16) for v in row.split(", ")) for row in rows]


def test_example_sketch_is_an_export_of_the_workspace():
    from embeddyn.mechatronics.model import MechatronicProject
    project = MechatronicProject.load(EXAMPLE)
    options = project.instances["mcu"].options
    assert options["displays"][0]["controller"] == "frame" and options["displays"][0]["signal"] == "mcu.ring"
    assert (EXAMPLE.parent / options["firmware"]).is_file() and (EXAMPLE.parent / options["script"]).is_file()
    frames = _sketch_frames()
    text = SKETCH.read_text(encoding="utf-8")
    assert f"#define FRAME_COUNT {len(frames)}" in text and "#define LED_COUNT 16" in text and "#define LED_PIN 6" in text
    assert all(len(f) == 48 for f in frames)
    # The sketch is what export() writes for these frames (only the header comment may differ).
    again = leds.export({"frames": [f.hex() for f in frames], "leds": 16, "fps": 25, "pin": 6, "name": "neopixel_ring_uno"})["text"]
    assert again.split("#include <Arduino.h>", 1)[1] == text.split("#include <Arduino.h>", 1)[1]


@pytest.mark.skipif(not (RENODE and Path(RENODE).is_file() and (Path(RENODE).parent / "platforms/boards/arduino/arduino_uno.repl").is_file()),
                    reason="needs RENODE_BIN with the AVR boards, Parts.WS2812 and Video.DisplayFrame")
def test_example_run_sends_the_sketch_frames_to_the_ring(lab):
    image = pytest.importorskip("PIL.Image")
    import io
    graph = _post(lab, "open", {"path": str(EXAMPLE)})[1]
    info = _post(lab, "run", {"graph": graph, "duration": 1.0})[1]
    events = []
    with urllib.request.urlopen(f"{lab}/api/stream?session={info['session']}", timeout=300) as response:
        name = None
        for raw in response:
            line = raw.decode().rstrip("\n")
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                payload = json.loads(line[6:])
                if name == "events":
                    events += [e for e in payload.get("events", []) if e.get("topic") == "mcu.ring"]
                if name == "end":
                    break
    assert len(events) >= 10 and events[-1]["payload"]["width"] == 16 and events[-1]["payload"]["height"] == 1
    with urllib.request.urlopen(f"{lab}/api/display?session={info['session']}&signal=mcu.ring", timeout=30) as response:
        picture = image.open(io.BytesIO(response.read())).convert("RGB")
    shown = bytes(v for x in range(16) for v in picture.getpixel((x, 0)))
    assert shown in _sketch_frames(), shown.hex()
