"""One's own instruments: the front panel that the editor and the card share (gui/static/panelmodel.js), run alone in node, and
the server's side of it (gui/panelmodel.py): the same limits, the pins, what is refused, and what a project keeps."""
import copy
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import document, panelmodel, partkinds, parts

MODULE = Path(__file__).resolve().parents[2] / "embeddyn/mechatronics/gui/static/panelmodel.js"
NODE = shutil.which("node") or shutil.which("node", path=os.path.expanduser("~/tools/node/bin"))
needs_node = pytest.mark.skipif(NODE is None, reason="no node")
SAMPLES = "const time = Array.from({ length: 2001 }, (_, i) => i / 1000), col = (f) => time.map(f);"


def js(code):
    """The value `code` returns, with everything of the module as m."""
    text = f"import * as m from {json.dumps(MODULE.as_uri())}; const f = () => {{ {code} }}; console.log(JSON.stringify(f()));"
    done = subprocess.run([NODE, "--input-type=module", "-e", text], capture_output=True, text=True)
    assert not done.returncode, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_formulas_with_and_without_a_memory():
    assert js("const at = { A: 3, B: 4 }; return ['A+B*2', '-A^2', '(A+B)/2', 'A > 2', 'if(A < B, 10, 20)', 'max(A, B, 9)', 'sin(pi/2)', '2^-1', '10-4-3'].map((t) => m.compile(t).begin()((n) => at[n], 0));") \
        == pytest.approx([11, -9, 3.5, 1, 10, 9, 1, 0.5, 3])
    # a ramp of 2 per second, a row each tenth of a second
    assert js("const run = (t) => { const f = m.compile(t).begin(); let v; for (let i = 0; i <= 10; i++) v = f(() => i * 0.2, i ? 0.1 : 0); return v; };"
              "return [run('ddt(A)'), run('integral(A)'), run('peak(3-A)'), run('lowpass(5, 0.1)'), run('ddt(integral(A))')];") == pytest.approx([2, 1, 3, 5, 1.9])
    said = js("return ['A+', '(A', 'A B', 'nope(1)', '', 'constructor(1)', 'min()', 'atan2(1)', 'A;B'].map((t) => { try { m.compile(t); return ''; } catch (e) { return e.message; } });")
    assert all(said) and "no function nope" in said[3] and "no function constructor" in said[5]


@needs_node
def test_calculated_channels_wait_for_each_other_and_a_circle_is_told():
    code = "const p = m.TEMPLATES.power[2](); p.math = %s; const s = m.solve(p); return { order: s.order.map((f) => f.name), said: s.findings.map((f) => f.text) };"
    found = js(code % "[{ name: 'E', formula: 'integral(P)' }, { name: 'P', formula: 'U*I' }]")
    assert found["order"] == ["P", "E"] and found["said"] == []
    found = js(code % "[{ name: 'P', formula: 'E+1' }, { name: 'E', formula: 'P*2' }]")
    assert found["order"] == [] and any("depends on itself" in t for t in found["said"])
    found = js(code % "[{ name: 'P', formula: 'U*X' }, { name: 'E', formula: 'P' }]")
    assert found["order"] == [] and any("no channel X" in t for t in found["said"])


@needs_node
def test_columns_grow_with_the_run_and_begin_again_with_the_next():
    out = js("""const p = m.TEMPLATES.power[2](); p.channels[1].gain = 10; p.channels[1].offset = 1; const s = m.series(p), run = (n, by) => ({ time: Array.from({ length: n }, (_, i) => i), get length() { return this.time.length; }, column: (k) => (k === 'u' ? Array(n).fill(2) : Array.from({ length: n }, (_, i) => i * by)) });
      const a = run(3, 1); s.update(a, { U: 'u', I: 'i' }); const first = [...s.column('E')];
      for (const t of [3, 4]) a.time.push(t); a.column = (k) => (k === 'u' ? Array(5).fill(2) : [0, 1, 2, 3, 4]); s.update(a, { U: 'u', I: 'i' }); const more = [...s.column('E')];
      s.update(run(2, 5), { U: 'u', I: 'i' }); const next = [...s.column('E')], raw = s.column('I');
      s.update(run(2, 5), { U: 'u' }); return { first, more, next, raw, loose: s.column('P'), rest: s.atRest({ U: 'u', I: 'i' }, (n) => (n === 'u' ? 5 : 2)) };""")
    assert out["first"] == [0, 12, 44] and out["more"] == [0, 12, 44, 96, 168]
    assert out["raw"] == [1, 51] and out["next"] == [0, 52]
    assert out["loose"] == [None, None] and out["rest"]["P"] == 105      # I is not wired: no power


@needs_node
def test_measurements():
    got = js(SAMPLES + "const s = col((t) => 1 + 2 * Math.sin(2 * Math.PI * 5 * t)), q = col((t) => Number((t * 10) % 1 < 0.25)), r = (c, w) => m.measure(c, time, 0, 2001, w);"
             "return [r(s, 'mean'), r(s, 'min'), r(s, 'max'), r(s, 'pp'), r(s, 'freq'), r(q, 'freq'), r(q, 'duty'), r(col((t) => 3 * t), 'slope'), r(s, 'rms'), r(col(() => 4), 'freq')];")
    assert got == pytest.approx([1, -1, 3, 4, 5, 10, 25, 3, 3 ** 0.5, 0], abs=0.6) and got[4:6] == pytest.approx([5, 10], rel=0.01)
    assert js("return [m.measure([null, null], [0, 1], 0, 2, 'mean'), m.measure(null, [], 0, 0, 'value')];") == [None, None]
    step, bins = js(SAMPLES + "const s = m.spectrum(col((t) => 7 + 3 * Math.sin(2 * Math.PI * 40 * t)), time, 0, 2001); return [s.step, s.bins];")
    best = max(range(len(bins)), key=bins.__getitem__)
    assert best * step == pytest.approx(40, abs=0.6) and bins[best] == pytest.approx(3, rel=0.05)


@needs_node
def test_the_trigger_holds_the_picture_at_an_edge():
    code = SAMPLES + "const s = col((t) => Math.sin(2 * Math.PI * 5 * t)); const at = (level, edge, cursor) => { const v = m.triggered(s, time, cursor, 0.2, level, edge); return v && v.t0 + 0.02; };"
    up, down, later, never = js(code + "return [at(0, 'rise', 1990), at(0, 'fall', 1990), at(0, 'rise', 2000), at(5, 'rise', 1990)];")
    assert up % 0.2 == pytest.approx(0, abs=0.002) or up % 0.2 == pytest.approx(0.2, abs=0.002)
    assert down % 0.2 == pytest.approx(0.1, abs=0.002) and never is None and later >= up


@needs_node
def test_displays_find_a_place_and_names_are_followed():
    out = js("""const p = m.TEMPLATES.blank[2](); const boxes = Object.keys(m.WIDGETS).map((t) => m.add(p, t)); const said = m.solve(p).findings.map((f) => f.text);
      const w = p.widgets[1], fits = [m.fits(p, w.id, { ...p.widgets[0] }), m.fits(p, w.id, { ...w, x: 99 }), m.fits(p, w.id, w)];
      p.math.push({ name: 'M1', formula: 'A*2 + abs(A)', color: '#fff' }); p.widgets[1].trigger = 'A'; m.rename(p, p.channels[0], 'volt');
      return { said, fits, rows: p.rows, formula: p.math[0].formula, of: p.widgets[1].of, trigger: p.widgets[1].trigger, apart: !p.widgets.some((a) => p.widgets.some((b) => m.overlap(a, b))), model: p };""")
    assert out["said"] == ["X-Y needs two signals"] and out["fits"] == [False, False, True] and out["apart"] and out["rows"] > 8
    assert out["formula"] == "volt*2 + abs(volt)" and out["of"] == ["volt"] and out["trigger"] == "volt"
    assert panelmodel.check(out["model"]) == []


@needs_node
def test_templates_ready_instruments_and_both_sides_agree():
    models = js("return Object.fromEntries(Object.entries(m.TEMPLATES).map(([k, t]) => [k, t[2]()]));")
    for name, model in models.items():
        assert panelmodel.check(model) == [], name
    assert models["leds"] == panelmodel.LEDS                             # the library's LED array is the editor's template
    sides = [*models.values(), panelmodel.STARTER]
    assert js(f"return {json.dumps(sides)}.map((p) => m.solve(p).findings.length);") == [0] * len(sides)
    assert js("return Object.fromEntries(Object.entries(m.WIDGETS).map(([k, w]) => [k, w.most]));") == panelmodel.MANY
    assert js("return m.LIMITS;") == {"channels": panelmodel.CHANNELS, "math": panelmodel.MATH, "widgets": panelmodel.WIDGETS, "cells": panelmodel.CELLS}
    ready = [p for p in parts.setup_parts() if p["kind"] == "instrument" and js(f"return m.editable({json.dumps(p['id'])});")]
    assert len(ready) == 7
    for part in ready:
        model = js(f"return m.fromReady({json.dumps(part['id'])}, {json.dumps(part['settings'])}, {json.dumps(part['ports'])}, ['A', 'B']);")
        assert panelmodel.check(model) == [] and model["channels"][0]["name"] == "A", part["id"]
        assert js(f"return m.solve({json.dumps(model)}).findings;") == [], part["id"]


@needs_node
def test_the_trial_signals_keep_to_their_ends():
    low, high, n = js("const p = m.TEMPLATES.machine[2](), r = m.trial(p, 7), c = r.column('speed'); return [Math.min(...c), Math.max(...c), r.length];")
    assert 500 <= low < 600 and 3100 < high <= 3200 and n == 1200


@pytest.mark.parametrize("change, said", [
    (lambda m: m["channels"].append({"name": "A"}), "two channels called A"),
    (lambda m: m["channels"].append({"name": "1x"}), "begins with a letter"),
    (lambda m: m["channels"][0].update(gain="much"), "gain is not a number"),
    (lambda m: m["widgets"][0].update(of=["Z"]), "Z, which is not there"),
    (lambda m: m["widgets"][0].update(type="clock"), "no display 'clock'"),
    (lambda m: m["widgets"][0].update(x=11), "not on the panel"),
    (lambda m: m["widgets"][1].update(of=["A", "B"]), "1 signals at the most"),
    (lambda m: m.update(window=0), "above 0"),
    (lambda m: m.update(cols=500), "1 to 48"),
    (lambda m: m.update(widgets=[]), "empty"),
    (lambda m: m.update(channels=5), "no panel"),
])
def test_the_server_refuses(change, said):
    model = copy.deepcopy(panelmodel.STARTER)
    change(model)
    assert any(said in text for text in panelmodel.check(model)), panelmodel.check(model)


def test_a_panel_is_a_library_part_with_a_pin_for_each_channel(tmp_path):
    model = copy.deepcopy(panelmodel.STARTER)
    model["channels"].append({**model["channels"][0], "name": "temp", "unit": "°C"})
    doc = {"kind": "instrument", "id": "bench", "name": "Bench", "base": panelmodel.PART, "settings": {"model": model}}
    assert [p["name"] for p in partkinds.check(doc)["inputs"]] == ["A", "B", "temp"]
    partkinds.save(doc, tmp_path)
    assert partkinds.saved(tmp_path)[0]["settings"]["model"] == model
    model["channels"][0]["name"] = "B"
    assert "two channels" in partkinds.check(doc)["errors"][0]


def test_the_led_array_is_a_ready_panel_and_a_project_keeps_the_size_of_its_card():
    node = parts.instantiate_part("led_array", "leds", Path("."))["node"]
    assert node["part"] == panelmodel.PART and [p["name"] for p in node["ports"]] == list("ABCDEFGH")
    assert "led_array" not in partkinds._bases()
    node["settings"]["card"] = {"w": 700, "h": 333}
    node["ports"][0]["signal"] = "s"
    graph = {"name": "p", "nodes": [node], "wires": [], "signals": {"s": {"domain": "firmware", "initial": 0.0}}, "step_seconds": 0.001, "duration_seconds": 1.0, "extra": {}}
    again = document.graph_from_raw(json.loads(json.dumps(document.raw_from_graph(graph))), Path("."))
    kept = next(n for n in again["nodes"] if n["id"] == "leds")
    assert kept["settings"]["card"] == {"w": 700, "h": 333} and kept["settings"]["model"] == panelmodel.LEDS and kept["ports"][0]["signal"] == "s"
