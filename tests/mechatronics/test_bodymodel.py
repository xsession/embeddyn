"""One's own 3-D bodies: the model that the editor and the 3-D view share (gui/static/bodymodel.js), run alone in node, and
the server's side of it (gui/bodymodel.py): the same names, the pins, what is refused."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[2] / "embeddyn/mechatronics/gui/static/bodymodel.js"
NODE = shutil.which("node") or shutil.which("node", path=os.path.expanduser("~/tools/node/bin"))
needs_node = pytest.mark.skipif(NODE is None, reason="no node")


def js(code):
    """The value `code` returns, with everything of the module as m."""
    text = f"import * as m from {json.dumps(MODULE.as_uri())}; const f = () => {{ {code} }}; console.log(JSON.stringify(f()));"
    done = subprocess.run([NODE, "--input-type=module", "-e", text], capture_output=True, text=True)
    assert not done.returncode, done.stderr
    return json.loads(done.stdout)


def box(name, size=(10, 10, 10), at=(0, 0, 0), **more):
    return {"id": name, "shape": "box", "size": list(size), "at": list(at), "turn": [0, 0, 0], **more}


def rule(axis, a, af, b, bf, gap=0):
    return {"axis": axis, "a": a, "af": af, "b": b, "bf": bf, "gap": gap}


def solve(model, held=""):
    return js(f"const s = m.solve({json.dumps(model)}, {json.dumps(held)}); return {{ at: Object.fromEntries(s.solids.map((q) => [q.id, q.at])), "
              "free: Object.fromEntries(s.solids.map((q) => [q.id, q.free])), low: s.solids.map((q) => q.low), high: s.solids.map((q) => q.high), "
              "rules: s.rules.map((r) => r.state), findings: s.findings.map((q) => q.text), dims: s.solids.map((q) => q.dims) };")


@needs_node
def test_formulas():
    assert js("const g = (n) => ({ a: 3, 'b.x': 5 })[n]; return ['2+3*4', '(2+3)*4', '-2^2', '2^-1', 'a*b.x', 'min(4, a)', 'sin(30)', '1.5e2/3', '10-4-3']"
              ".map((t) => m.evaluate(t, g));") == pytest.approx([14, 20, -4, 0.5, 15, 3, 0.5, 50, 3])
    said = js("return ['2+', '(2', '2 3', '1/0', 'nope', 'evil(1)', '', 'constructor(1)', 'a;b'].map((t) => { try { m.evaluate(t, (n) => { throw new Error('no ' + n); }); return ''; } catch (e) { return e.message; } });")
    assert all(said) and "divides by zero" in said[3] and "no nope" in said[4] and "no function evil" in said[5]


@needs_node
def test_parameters_reach_sizes_through_each_other_and_a_circle_is_told():
    model = {"params": [{"name": "w", "value": "2*h"}, {"name": "h", "value": 15}], "solids": [box("a", ("w", "h", "a.x/3")), box("b", ("a.z+1", 1, 1))]}
    assert solve(model)["dims"] == [[30, 15, 10], [11, 1, 1]]
    round_ = {"params": [{"name": "p", "value": "q"}, {"name": "q", "value": "p"}], "solids": []}
    assert any("depends on itself" in f for f in solve(round_)["findings"])
    out = {"params": [{"name": "p", "value": 5, "min": 6, "max": 9}], "solids": [box("a", (-1, 2, "p"))]}
    assert [("below its least" in f, "above 0" in f) for f in solve(out)["findings"]] == [(True, False), (False, True)]


@needs_node
def test_constraints_place_shapes_and_leave_the_rest_where_it_was():
    model = {"solids": [box("base", (40, 20, 40), (0, 10, 0), fixed=True), box("top", (10, 30, 10), (7, 99, -3))],
             "rules": [rule("y", "top", "low", "base", "high", 5), rule("x", "top", "mid", "base", "mid")]}
    found = solve(model)
    assert found["at"]["top"] == [0, 40, -3] and found["free"] == {"base": [False] * 3, "top": [False, False, True]}
    assert found["rules"] == ["ok", "ok"] and not found["findings"]
    model["rules"] += [rule("y", "top", "high", "base", "low", 55), rule("y", "top", "mid", "", "mid", 41)]
    found = solve(model)
    assert found["rules"] == ["ok", "ok", "follows", "against"] and "top" in found["findings"][0]
    assert found["at"]["top"] == [0, 40, -3]                 # what contradicts does not move anything


@needs_node
def test_the_shape_one_moves_takes_the_others_along():
    model = {"solids": [box("a", at=(50, 0, 0)), box("b", at=(10, 0, 0)), box("c", at=(20, 0, 0))],
             "rules": [rule("x", "b", "low", "a", "high"), rule("x", "c", "low", "b", "high")]}
    at = solve(model, "a")["at"]
    assert [at[k][0] for k in "abc"] == pytest.approx([50, 60, 70], abs=0.01)

    # nothing moved by hand: what the others are held to stays, exactly
    assert solve(model)["at"] == {"a": [50, 0, 0], "b": [60, 0, 0], "c": [70, 0, 0]}
    at = solve(model, "c")["at"]                              # pulling the last one takes the first along
    assert [at[k][0] for k in "abc"] == [0, 10, 20]


@needs_node
def test_two_clicked_faces_come_together():
    model = {"solids": [box("a", (10, 20, 30), (100, 50, 7)), box("b", (40, 10, 40), (0, 5, 0), fixed=True), {**box("t", (10, 20, 30), (0, 90, 0)), "turn": [0, 0, 90]},
                        {**box("k", at=(0, 200, 0)), "turn": [0, 0, 30]}], "rules": []}
    found = js(f"""const model = {json.dumps(model)}, s = m.solve(model), out = {{}};
        const tried = (a, b, centred) => {{ try {{ return m.snap(model, s, a, b, centred); }} catch (e) {{ return e.message; }} }};
        const place = (rules, id) => m.solve({{ ...model, rules }}).solids.find((q) => q.id === id).at;
        const down = {{ k: 1, side: -1 }}, top = {{ k: 1, side: 1 }}, right = {{ k: 0, side: 1 }};
        const still = {{ rot: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], at: [0, 5, 0] }}, b = s.solids[1];
        out.hits = [m.faceHit(b, still, [0, 100, 0], [0, -1, 0]), m.faceHit(b, still, [100, 5, 0], [-1, 0, 0]), m.faceHit(b, still, [0, 100, 0], [0, 1, 0]), m.faceHit(b, still, [90, 100, 0], [0, -1, 0])];
        out.on = tried({{ id: 'a', ...down }}, {{ id: 'b', ...top }}); out.placed = place(out.on, 'a');
        out.level = place(tried({{ id: 'a', ...top }}, {{ id: 'b', ...top }}), 'a');
        out.centred = place(tried({{ id: 'a', ...down }}, {{ id: 'b', ...top }}, true), 'a');
        out.apart = place(tried({{ id: 'a', ...top }}, {{ id: 'b', ...top }}, true), 'a');
        model.rules = [{{ axis: 'x', a: 'a', af: 'low', b: 'b', bf: 'low', gap: 0 }}]; out.partly = tried({{ id: 'a', ...down }}, {{ id: 'b', ...top }}, true); model.rules = [];
        out.turned = tried({{ id: 't', ...right }}, {{ id: 'b', ...top }});
        out.across = tried({{ id: 'a', ...right }}, {{ id: 'b', ...top }});
        out.askew = tried({{ id: 'k', ...right }}, {{ id: 'b', ...right }});
        model.rules = out.on; out.again = tried({{ id: 'a', ...down }}, {{ id: 'b', ...top }}); out.against = tried({{ id: 'a', ...top }}, {{ id: 'b', ...top }});
        return out;""")
    assert [h and (h["k"], h["side"], h["near"]) for h in found["hits"]] == [(1, 1, 90), (0, 1, 80), None, None]
    assert found["on"] == [rule("y", "a", "low", "b", "high")] and found["placed"] == [100, 20, 7]       # they touch, and nothing else moves
    assert found["level"] == [100, 0, 7] and found["centred"] == [0, 20, 0]
    assert found["apart"] == found["level"] and [r["axis"] for r in found["partly"]] == ["y", "z"]        # level: not into each other; x is held
    assert found["turned"] == [rule("y", "t", "high", "b", "high")]                                       # its right side looks up
    assert "parallel" in found["across"] and "askew" in found["askew"]
    assert "already" in found["again"] and "cannot be" in found["against"]


@needs_node
def test_a_turned_shape_reaches_as_far_as_it_does():
    shapes = [{**box("bar", (100, 10, 10)), "turn": [0, 0, 90]}, {**box("bar45", (100, 10, 10)), "turn": [0, 0, 45]},
              {"id": "c", "shape": "cylinder", "size": [20, 60, ""], "at": [0, 0, 0], "turn": [0, 0, 90]},
              {"id": "k", "shape": "cone", "size": [30, 40, ""], "top": 0, "at": [0, 0, 0], "turn": [180, 0, 0]},
              {"id": "w", "shape": "wedge", "size": [10, 20, 30], "at": [0, 0, 0], "turn": [0, 0, 0]}]
    found = solve({"solids": shapes})
    assert found["high"][0] == pytest.approx([5, 50, 5]) and found["high"][1][1] == pytest.approx(110 / 2 / 2 ** 0.5)
    assert found["high"][2] == pytest.approx([30, 10, 10]) and found["high"][3] == pytest.approx([15, 20, 15])
    assert found["low"][4] == pytest.approx([-5, -10, -15])


@needs_node
def test_joints_carry_each_other_keep_limits_and_follow_formulas():
    model = {"solids": [box("tip", at=(20, 0, 0), rides="elbow"), box("jaw", at=(0, 0, 0), rides="second")],
             "joints": [{"id": "shoulder", "type": "turn", "axis": "z", "at": [0, 0, 0], "max": 90, "drive": "pin"},
                        {"id": "elbow", "type": "turn", "axis": "z", "at": [10, 0, 0], "rides": "shoulder", "drive": "pin"},
                        {"id": "second", "type": "slide", "axis": "x", "at": [0, 0, 0], "drive": "-shoulder/2"}]}
    code = f"const s = m.solve({json.dumps(model)}); const at = (v) => {{ const f = m.frames(s, v); return s.solids.map((q) => m.placed(q, f[q.rides]).at); }};"
    [tip, jaw] = js(code + "return at({ shoulder: 90, elbow: 90 });")
    assert tip == pytest.approx([-10, 10, 0], abs=1e-6) and jaw == pytest.approx([-45, 0, 0])
    assert js(code + "return at({ shoulder: 500, elbow: 0 })[0];") == pytest.approx([0, 20, 0], abs=1e-6)
    model["joints"][0]["drive"] = "second"
    assert any("drives itself" in f for f in solve(model)["findings"])


@needs_node
def test_a_new_name_goes_into_every_formula():
    model = {"params": [{"name": "len", "value": 5}, {"name": "len2", "value": "len*2"}], "solids": [box("a", ("len", "len2", 1)), box("b", ("a.x", 1, 1), rides="j")],
             "rules": [rule("x", "b", "low", "a", "high", "len+a.y")], "joints": [{"id": "j", "type": "slide", "axis": "x", "of": "a", "at": [0, 0, "len"], "drive": "pin"}]}
    new = js(f"const q = {json.dumps(model)}; m.rename(q, 'param', 'len', 'size'); m.rename(q, 'solid', 'a', 'case'); m.rename(q, 'joint', 'j', 'lift'); return q;")
    assert new["params"][1]["value"] == "size*2" and new["solids"][0]["size"][:2] == ["size", "len2"] and new["solids"][1]["size"][0] == "case.x"
    assert new["rules"][0] == rule("x", "b", "low", "case", "high", "size+case.y") and new["joints"][0]["of"] == "case" and new["solids"][1]["rides"] == "lift"
    assert js(f"return m.uses({json.dumps(model)}, 'param', 'len');") == ["len2", "a", "a constraint", "j"]
    assert "already" in js(f"try {{ m.rename({json.dumps(model)}, 'param', 'len', 'a'); return ''; }} catch (e) {{ return e.message; }}")


@needs_node
def test_every_ready_body_is_sound():
    made = js("return Object.entries(m.TEMPLATES).map(([k, t]) => [k, t[2]()]).concat(['servo', 'motor', 'pendulum', 'cart', 'linear'].map((i) => [i, m.fromReady(i, {})]))"
              ".map(([k, q]) => { const before = m.solve(q), at = before.solids.map((s) => s.at); return { k, findings: before.findings, states: before.rules.map((r) => r.state),"
              " moved: Math.max(...q.solids.flatMap((s, i) => s.at.map((v, c) => (m.plain(v) ? Math.abs(v - at[i][c]) : 0)))), pins: m.pins(q).map((p) => p.name), floor: m.extent(before).low[1], model: q }; });")
    assert len(made) == 10
    for one in made:
        assert not one["findings"] and set(one["states"]) <= {"ok"}, one
        assert one["moved"] < 0.6 and one["floor"] > -0.01, one["k"]     # drawn where the constraints want it
    assert {m["k"]: m["pins"] for m in made} == {"empty": [], "arm": ["shoulder", "elbow"], "gripper": ["open"], "lid": ["hinge"], "pantilt": ["pan", "tilt"],
                                                 "servo": ["angle"], "motor": ["angle"], "pendulum": ["angle"], "cart": ["position", "heading"], "linear": ["position"]}


# -- the server ---------------------------------------------------------------------------------------------------------

def doc(model, **more):
    return {"id": "my_body", "kind": "scene", "name": "My body", "base": "scene_model", "settings": {"model": model}, **more}


def test_a_saved_body_has_a_pin_for_every_joint_a_signal_moves(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui import bodymodel, builder, partkinds
    from embeddyn.mechatronics.gui.parts import instantiate_part
    monkeypatch.setattr(builder, "parts_dir", lambda: tmp_path)
    monkeypatch.setattr(partkinds, "_folders", lambda: [("", tmp_path)])
    model = json.loads(json.dumps(bodymodel.STARTER))
    model["joints"] += [{"id": "lift", "type": "slide", "axis": "y", "drive": "pin"}, {"id": "gear", "type": "turn", "axis": "y", "drive": "-angle/2"}]
    assert [(p["name"], p["unit"]) for p in partkinds.check(doc(model))["inputs"]] == [("angle", "rad"), ("lift", "m")]
    partkinds.save(doc(model))
    node = instantiate_part("made_my_body", "b1", tmp_path, {})["node"]
    assert node["part"] == "scene_model" and node["icon"] == "model" and [p["name"] for p in node["ports"]] == ["angle", "lift"]
    assert node["settings"]["model"] == model


def test_a_placed_body_does_not_share_its_model_with_the_library(tmp_path):
    from embeddyn.mechatronics.gui.parts import instantiate_part
    one = instantiate_part("scene_model", "b1", tmp_path, {})["node"]
    one["settings"]["model"]["solids"].clear()
    assert len(instantiate_part("scene_model", "b2", tmp_path, {})["node"]["settings"]["model"]["solids"]) == 2


@pytest.mark.parametrize("change, words", [
    (lambda m: m["solids"].clear(), "no shape"), (lambda m: m["solids"][0].update(id="2nd"), "begins with a letter"),
    (lambda m: m["solids"][0].update(id="length"), "two things"), (lambda m: m["solids"][1].update(rides="gone"), "not there"),
    (lambda m: m["rules"][0].update(b="gone"), "gone"), (lambda m: m["joints"][0].update(axis="q"), "which axis"),
    (lambda m: m["solids"][0].update(shape="file"), "model file"), (lambda m: m.update(joints="x"), "no model")])
def test_a_broken_body_is_refused(change, words):
    from embeddyn.mechatronics.gui import bodymodel, partkinds
    model = json.loads(json.dumps(bodymodel.STARTER))
    change(model)
    assert words in partkinds.check(doc(model))["errors"][0]


def test_a_model_file_comes_with_its_size(tmp_path):
    from embeddyn.mechatronics.gui import bodymodel
    corners = [(0, 0, 0), (40, 0, 0), (0, 20, 0), (0, 0, 10)]
    faces = "".join("facet normal 0 0 0\nouter loop\n" + "".join("vertex {} {} {}\n".format(*corners[k]) for k in f) + "endloop\nendfacet\n"
                    for f in ((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)))
    (tmp_path / "bracket.stl").write_text(f"solid b\n{faces}endsolid b\n")
    got = bodymodel.mesh("bracket.stl", tmp_path)
    assert got["box"] == [40, 10, 20] and got["triangles"] == 4
    for name, words in (("none.stl", "no file"), ("bracket.dwg", "STEP, STL")):
        with pytest.raises(ValueError, match=words):
            bodymodel.mesh(name, tmp_path)


def _tetra(at, size=10):
    p = [tuple(c + d for c, d in zip(at, q)) for q in ((0, 0, 0), (size, 0, 0), (0, size, 0), (0, 0, size))]
    return p, ((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3))


def _stl(name, *shapes):
    return f"solid {name}\n" + "".join("facet normal 0 0 0\nouter loop\n" + "".join("vertex {} {} {}\n".format(*p[k]) for k in f) + "endloop\nendfacet\n"
                                        for p, faces in shapes for f in faces) + "endsolid\n"


def test_an_assembly_comes_as_its_parts_where_they_were(tmp_path):
    from embeddyn.mechatronics.gui import bodymodel
    base, arm = _tetra((0, 0, 0), 40), _tetra((0, 0, 40), 10)
    (tmp_path / "two.stl").write_text(_stl("Base plate", base) + _stl("Arm (left)", arm))
    (tmp_path / "one.stl").write_text(_stl("", arm, base))                       # nothing named: what does not touch is apart
    lines, n = [], 1
    for name, (p, faces) in (("Base", base), ("Arm", arm), ("Arm", _tetra((90, 0, 0)))):
        lines += [f"o {name}", *("v {} {} {}".format(*q) for q in p), *("f " + " ".join(str(k + n) for k in f) for f in faces)]
        n += 4
    (tmp_path / "three.obj").write_text("\n".join(lines))
    two = bodymodel.assembly("two.stl", tmp_path)["parts"]
    assert [(p["name"], p["box"], p["at"]) for p in two] == [("base_plate", [40, 40, 40], [0, 20, 0]), ("arm_left", [10, 10, 10], [-15, 45, 15])]
    # two corners in one place (0, 0, 40): the shapes touch there, so without names they are one piece
    assert len(bodymodel.assembly("one.stl", tmp_path)["parts"]) == 1
    (tmp_path / "one.stl").write_text(_stl("", _tetra((0, 0, 41), 10), base, _tetra((0, 60, 0), 5)))
    assert sorted(p["box"][0] for p in bodymodel.assembly("one.stl", tmp_path)["parts"]) == [5, 10, 40]
    assert [p["name"] for p in bodymodel.assembly("three.obj", tmp_path)["parts"]] == ["base", "arm"]
    assert bodymodel.assembly("two.stl", tmp_path, "in")["parts"][1]["box"] == [254, 254, 254]


def test_a_file_with_y_up_stands_as_one_with_z_up(tmp_path):
    from embeddyn.mechatronics.gui import bodymodel
    def write(name, turn):
        lines, n = [], 1
        for part, move in (("Base", (0, 0, 0)), ("Arm", (5, 20, 90))):
            points, faces = _tetra(move, 40)
            points = [(x, y, z * 2) for x, y, z in points]                       # taller than wide
            lines += [f"o {part}", *("v {} {} {}".format(*turn(*q)) for q in points), *("f " + " ".join(str(k + n) for k in f) for f in faces)]
            n += 4
        (tmp_path / name).write_text("\n".join(lines))
    write("z.obj", lambda x, y, z: (x, y, z))
    write("y.obj", lambda x, y, z: (x, z, -y))
    for say, unit in (("", "y"), ("cm", "cm y")):
        assert bodymodel.assembly("y.obj", tmp_path, unit)["parts"] == bodymodel.assembly("z.obj", tmp_path, say)["parts"]
        assert bodymodel.mesh("y.obj", tmp_path, unit) == bodymodel.mesh("z.obj", tmp_path, say)
    assert bodymodel.mesh("y.obj", tmp_path)["box"] != bodymodel.mesh("z.obj", tmp_path)["box"]


def test_a_step_assembly_is_read_through_solidcraft():
    from embeddyn.mechatronics.gui import bodymodel, mechanical
    home = mechanical.home()
    file = home and home / "tests/step-conformance/cylinder_twice.step"
    if not mechanical.cli() or not file or not file.is_file():
        pytest.skip("SolidCraft is not built here")
    parts = bodymodel.assembly(str(file), Path("."))["parts"]
    assert len(parts) == 2 and parts[0]["name"] != parts[1]["name"] and parts[0]["at"] != parts[1]["at"]


def test_a_shape_goes_to_solidcraft_and_its_design_comes_back(tmp_path, monkeypatch):
    from embeddyn.mechatronics.gui import bodymodel, mechanical
    if not mechanical.cli():
        pytest.skip("SolidCraft is not built here")
    monkeypatch.setenv("EMBEDDYN_MECHANICAL_HOME", str(tmp_path / "designs"))
    cad = mechanical.Mechanical()
    made = bodymodel.design(cad, "", tmp_path, {"shape": "box", "size": [60, 20, 40], "color": "#2f6fdf"}, "case")
    assert made["name"] == "case.sc"
    got = bodymodel.mesh(made["file"], tmp_path)
    assert got["box"] == [60, 20, 40] and got["place"] == [0, 10, 0] and len(got["meshes"]) == 1
    assert bodymodel.design(cad, made["file"], tmp_path) == made                  # it is there already
    tube = bodymodel.design(cad, "", tmp_path, {"shape": "tube", "size": [30, 50, 30], "wall": 3}, "case")
    assert tube["name"] == "case_2.sc" and bodymodel.mesh(tube["file"], tmp_path)["box"] == pytest.approx([30, 50, 30], abs=0.1)
    (tmp_path / "x.stl").write_text(_stl("x", _tetra((0, 0, 0))))
    with pytest.raises(ValueError, match="only triangles"):
        bodymodel.design(cad, "x.stl", tmp_path)


def test_a_slider_and_a_body_run_without_any_simulator(tmp_path):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.gui.document import graph_from_raw, project_from_graph
    from embeddyn.mechatronics.gui.parts import instantiate_part
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    graph = graph_from_raw({"name": "alone"}, tmp_path)
    slider, body = (instantiate_part(part, part, tmp_path, {})["node"] for part in ("slider", "scene_model"))
    graph["nodes"] += [slider, body]
    graph["duration_seconds"] = 0.01
    project = project_from_graph(graph)
    assert project.simulator_instances() == {}
    assert len(list(CoSimulationOrchestrator(project, build_adapters(project)).iterate())) > 5
