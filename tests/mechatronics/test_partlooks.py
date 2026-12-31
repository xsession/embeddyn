"""What parts look like (gui/partlooks.py): every shape can be edited, actuators bring theirs along, versions can have their own."""
import copy
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import bodymodel, partkinds, partlooks
from embeddyn.mechatronics.gui.parts import instantiate_part, part_library


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))


def library():
    return {p["id"]: p for p in part_library()}


def body_of(made):
    return next((c for c in made.get("companions", []) if c["id"].endswith("_body")), None)


def test_every_shape_is_a_model_the_editor_takes():
    assert {key: bodymodel.check(partlooks.model(key)) for key in partlooks.LOOKS if bodymodel.check(partlooks.model(key))} == {}


def test_every_part_of_the_library_has_a_shape():
    assert [p["id"] for p in part_library() if p.get("look") not in partlooks.LOOKS] == []


def test_an_edited_copy_leaves_the_ready_shape_alone():
    partlooks.model("mover_servo_sg90")["solids"].clear()
    assert partlooks.model("mover_servo_sg90")["solids"]


def test_an_actuator_brings_a_body_that_moves_with_it(tmp_path):
    part = next(p for p in library().values() if p.get("look") == "mover_linear_12v")
    made = instantiate_part(part, "push", tmp_path)
    body = body_of(made)
    assert body["id"] == "push_body" and [j["id"] for j in body["settings"]["model"]["joints"]] == ["position"]
    assert [p.get("signal") for p in body["ports"]] == ["push.position"]


def test_a_version_with_its_own_shape(tmp_path):
    part = next(p for p in library().values() if p.get("look") == "mover_linear_12v")
    model = copy.deepcopy(partlooks.model("mover_linear_12v"))
    motor = next(s for s in model["solids"] if s["id"] == "motor")
    motor["size"][0] = 44
    doc = {"kind": "version", "id": "thick", "name": "Thick", "base": part["id"], "values": {}, "body": model}
    assert "nothing is different from the ready part yet" not in partkinds.check(doc)["warnings"]
    saved = partkinds.save(doc)["part"]
    made = library()[saved]
    placed = body_of(instantiate_part(made, "a", tmp_path))["settings"]["model"]
    assert next(s for s in placed["solids"] if s["id"] == "motor")["size"][0] == 44


def test_a_shape_that_cannot_be_is_refused():
    model = partlooks.model("box")
    model["solids"].append(copy.deepcopy(model["solids"][0]))                   # two things with one name
    part = next(p["id"] for p in part_library() if p.get("look") == "mover_linear_12v")
    with pytest.raises(Exception, match="3-D shape"):
        partkinds.normal({"kind": "version", "id": "x", "name": "X", "base": part, "values": {}, "body": model})


STATIC = Path(partlooks.__file__).parent / "static"
NODE = shutil.which("node") or shutil.which("node", path=os.path.expanduser("~/tools/node/bin"))
SAME_PLANE = """
import { readFileSync } from 'node:fs';
const { frames, placed, solve } = await import(process.argv[1]), looks = JSON.parse(readFileSync(0)), out = {};
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], steps = [...Array(21).keys()].map((q) => (q - 10) / 10.2);
const inside = (g, p) => { const w = p.map((v, k) => v - g.m[k]), x = dot(w, g.u), y = dot(w, g.v), r = Math.hypot(x, y); return g.boxy ? Math.abs(x) < g.a * 0.98 && Math.abs(y) < g.b * 0.98 : r < g.a * 0.98 && r > g.hole; };
for (const [name, model] of Object.entries(looks)) {
  const solved = solve(model), at = frames(solved, {}), faces = [];
  for (const s of solved.solids) {
    if (!['box', 'cylinder', 'tube', 'prism', 'cone'].includes(s.shape)) continue;
    const { rot, at: mid } = placed(s, at[s.rides] || at['']), axis = (c) => rot.map((row) => row[c]), h = s.dims.map((v) => v / 2), boxy = s.shape === 'box';
    for (const c of boxy ? [0, 1, 2] : [1]) for (const way of [-1, 1]) {
      const n = axis(c).map((v) => v * way), [i, j] = [0, 1, 2].filter((k) => k !== c);
      faces.push({ id: s.id, color: s.color, n, m: mid.map((v, k) => v + n[k] * h[c]), u: axis(i), v: axis(j), a: h[i], b: h[j], boxy, hole: s.shape === 'tube' ? h[0] - s.wall : 0 });
    }
  }
  faces.forEach((a, i) => faces.slice(i + 1).forEach((b) => {
    if (a.id === b.id || a.color === b.color || dot(a.n, b.n) < 0.9999 || Math.abs(dot(a.n, b.m.map((v, k) => v - a.m[k]))) > 0.02) return;
    let both = 0;
    for (const q of steps) for (const r of steps) { const p = a.m.map((v, k) => v + a.u[k] * a.a * q + a.v[k] * a.b * r); if (inside(a, p) && inside(b, p)) both += 1; }
    if (both > 2) (out[name] ||= []).push(`${a.id} and ${b.id}`);
  }));
}
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="no node")
def test_no_two_faces_lie_in_one_plane():
    """They would flicker through each other while one turns the part."""
    done = subprocess.run([NODE, "--input-type=module", "-e", SAME_PLANE, (STATIC / "bodymodel.js").as_uri()], input=json.dumps({key: partlooks.model(key) for key in partlooks.LOOKS}), capture_output=True, text=True)
    assert not done.returncode, done.stderr
    assert json.loads(done.stdout) == {}


def _drawn(file, table):
    return set(re.findall(r"\w+", re.search(rf"export const {table} = \{{(.*?)\}};", (STATIC / file).read_text()).group(1)))


def test_every_detail_that_a_shape_names_can_be_drawn():
    known = _drawn("detail3d.js", "DETAILS") | _drawn("radar3d.js", "RADAR") | {"servo"}
    assert {s["looks"].split(":")[0] for key in partlooks.LOOKS for s in partlooks.model(key)["solids"] if s.get("looks")} - known == set()


def test_robots_are_drawn_as_robots():
    """The covers are only looks: what a machine names is there, and a ready humanoid, cat and arm have no plain shapes left."""
    known = _drawn("detail3d.js", "DETAILS") | _drawn("robot3d.js", "ROBOT") | {"servo", "horn", "battery", "controller", "camera", "lidar", "tof", "arduino"}
    bodies = partlooks.everything()["mechanisms"]
    assert {s["looks"].split(":")[0] for body in bodies.values() for s in body["solids"] if s.get("looks")} <= known
    for name in ("Humanoid body", "Cat body", "Robot arm"):
        assert all(s.get("looks") for s in bodies[name]["solids"]), name
