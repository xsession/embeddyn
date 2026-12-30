"""Cables of a machine changed by hand on RouteCore's bench, and taken back into its mechanism (gui/cablehand.py)."""
import copy
import json
import shutil

import pytest

from embeddyn.mechatronics import mechanism
from embeddyn.mechatronics.gui import cablehand, harness, jointcables, machines, partkinds, systemparts
from embeddyn.mechatronics.gui.builder import BuilderError

pytest.importorskip("mujoco")                              # the machines are checked by it


@pytest.fixture(scope="module")
def cat(tmp_path_factory):
    """(the project, how RouteCore's document would hold it). The document is made here, by the rules of its bench.mjs."""
    patch = pytest.MonkeyPatch()
    home = tmp_path_factory.mktemp("cat")
    patch.setenv("EMBEDDYN_PARTS_DIR", str(home / "parts"))
    patch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(home / "data"))
    part = partkinds.save({**machines.servo_cat(), "id": "cat"})["part"]
    blank = {"name": "cat", "duration_seconds": 1, "step_seconds": 0.01, "root": str(home), "path": None, "nodes": [], "wires": [], "signals": {}, "extra": {}}
    graph = systemparts.place(blank, part)["graph"]
    yield graph, bench(graph)
    patch.undo()


def bench(graph):
    vec = lambda v: dict(zip("xyz", map(float, v)))                          # noqa: E731
    made = harness.netlist(graph)
    doc = {"wires": {w["id"]: {"metadata": {"bundle": w.get("bundle"), "lengthMm": w.get("length_mm")}} for w in made["wires"]}, "metadata": {}}
    out = doc["metadata"]["workbench"] = {"bodies": [], "mounts": {}, "cables": {}}
    for body in made["bodies"]:
        if body.get("place"):
            out["bodies"].append({"id": f"body:{body['id']}", "position": vec(body["place"]["at"]), "rotationDeg": vec(body["place"]["turn"])})
    for part in made["components"]:
        if part.get("mount"):
            out["mounts"][part["id"]] = {"bodyId": f"body:{part['mount']['body']}", "position": vec(part["mount"]["at"]), "axis": vec(part["mount"]["axis"]), "plugMm": 0}
    for cable in made["cables"]:
        node, name = cable["bundle"].split(".")
        first, last, key = cablehand._names(node, name)
        clips = [{"id": c["id"], "bodyId": f"body:{c['body']}", "position": vec(c["at"])} for c in cable["clips"]]
        out["cables"][key] = {"clips": clips[::-1] if sorted((first, last))[0] == last else clips}
    return doc


def clips_of(doc, name):
    return next(c["clips"] for k, c in doc["metadata"]["workbench"]["cables"].items() if k.startswith(f"cat_body.{name}|"))


def moved(cat, name="knee_lead_1", number=6, by=(-6, 10, 0)):
    doc = copy.deepcopy(cat[1])
    clip = next(c for c in clips_of(doc, name) if c["id"].endswith(f".{number}"))
    for axis, d in zip("xyz", by):
        clip["position"][axis] += d
    return doc


def of(found, name):
    return next(c for c in found if c["name"] == name)


def test_an_untouched_bench_is_the_machine(cat):
    found = cablehand.compare(*cat)
    assert len(found) == 20 and not [c for c in found if c["changes"] or c["error"] or c["notes"] or c["then"]]
    assert of(found, "knee_lead_1")["now"]["state"] == "good" and of(found, "side_lead_1")["now"]["state"] == "still"


def test_a_moved_clip_says_what_it_does_to_the_cable(cat):
    knee = of(cablehand.compare(cat[0], moved(cat)), "knee_lead_1")
    assert knee["changes"] == ["clip 6 moved 11.7 mm"] and knee["then"]["length"] == pytest.approx(knee["length"], abs=1.5) and knee["others"] == 3


def test_a_shorter_cable_is_too_short(cat):
    doc = copy.deepcopy(cat[1])
    for wire in cablehand._wires(doc, "cat_body", "hip_lead_2"):
        wire["metadata"]["lengthMm"] -= 20
    hip = of(cablehand.compare(cat[0], doc), "hip_lead_2")
    assert hip["then"]["state"] == "short" and "185 mm long instead of 205 mm" in hip["changes"] and hip["then"]["good"] > 185


def test_a_clip_in_the_air_is_held_by_the_part_next_to_it(cat):
    doc = copy.deepcopy(cat[1])
    clips_of(doc, "knee_lead_1").insert(1, {"id": "new", "bodyId": None, "position": {"x": 130, "y": 95, "z": -88}})
    knee = of(cablehand.compare(cat[0], doc), "knee_lead_1")
    assert knee["changes"][0] == "1 clip more" and "hangs in the air" in knee["notes"][0] and knee["then"]


def saved_body():
    return next(d for d in partkinds.saved() if d["kind"] == "mechanism")


def test_the_change_goes_into_the_machine_and_back_to_the_bench(cat):
    before = saved_body()
    graph, doc = cat[0], moved(cat)
    pins = {o["name"] for o in mechanism.outputs(jointcables.plans(graph)[0][1])}
    try:
        done = cablehand.take(graph, doc, ["cat_body/knee_lead_1"], ["cat_body/knee_lead_1"])
        assert done["taken"] == [f"cat_body/knee_lead_{k}" for k in (1, 2, 3, 4)] and not done["notes"]
        plan = jointcables.plans(done["graph"])[0][1]
        assert {o["name"] for o in mechanism.outputs(plan)} == pins                 # still wired as it was
        rows = {r["name"]: r for r in saved_body()["leads"]}
        assert "knee_lead" not in rows and rows["hip_lead"]["count"] == 4         # only what was changed is written out
        old = {c["name"]: c for c in mechanism.written_out(before, jointcables.given(next(n for n in graph["nodes"] if n["id"] == "cat_body")))["leads"]}
        new = {c["name"]: c for c in plan["leads"]}
        shift = {k: [round(b - a, 1) for a, b in zip(old[f"knee_lead_{k}"]["path"][5]["at"], new[f"knee_lead_{k}"]["path"][5]["at"])] for k in (1, 2, 3, 4)}
        assert shift[1] == [-6, 10, 0] and all(s[1] == 10 and abs(s[0]) == 6 for s in shift.values())
        model = [next(n for n in g["nodes"] if n["id"] == "cat_body_body")["settings"]["model"] for g in (graph, done["graph"])]
        assert json.dumps(model[0]) != json.dumps(model[1])                      # the 3-D picture has it too
        assert cablehand.put(done["graph"], doc, done["taken"])
        assert not [c for c in cablehand.compare(done["graph"], doc) if c["changes"] or c["error"]]
    finally:
        partkinds.save(before)


def test_an_unknown_cable_is_refused(cat):
    with pytest.raises(BuilderError, match="no cable"):
        cablehand._own(copy.deepcopy(saved_body()), "tail_lead")


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_routecore_holds_it_the_same_way(cat, tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTECORE_HOME", str(tmp_path / "r"))
    studio = harness.HarnessStudio()
    if harness.missing():
        pytest.skip("RouteCore is not built")
    try:
        assert studio.export(cat[0])["warnings"] == []
        found = studio.joints(cat[0])
        assert found["open"] and len(found["cables"]) == 20 and not [c for c in found["cables"] if c["changes"] or c["error"]]
        assert studio.joints(cat[0], found["stamp"])["same"]
        assert studio.joints({**cat[0], "name": "another"})["open"] is False
    finally:
        studio.stop()


@pytest.fixture(scope="module")
def printer(tmp_path_factory):
    from embeddyn.mechatronics.gui import machinetools
    patch = pytest.MonkeyPatch()
    home = tmp_path_factory.mktemp("printer")
    patch.setenv("EMBEDDYN_PARTS_DIR", str(home / "parts"))
    patch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(home / "data"))
    patch.setenv("EMBEDDYN_MACHINES_DIR", str(home / "machines"))
    body = partkinds.save({**machinetools.printer_mechanics(), "id": "cat_body"})["part"]           # the name that clips_of() looks for
    graph = {"name": "printer", "duration_seconds": 1, "step_seconds": 0.002, "root": str(home), "path": None, "signals": {}, "extra": {}, "wires": [],
             "nodes": [{"id": "cat_body", "kind": "instance", "part": body, "spec": {"options": {}}, "ports": [], "x": 0, "y": 0}]}
    yield graph, bench(graph)
    patch.undo()


def test_a_free_loop_lies_on_the_bench_as_it_hangs(printer):
    clips = clips_of(printer[1], "hotend_power")
    assert len([c for c in clips if "~" in c["id"]]) == 5 and len(clips) == 7
    found = cablehand.compare(*printer)
    assert len(found) == 16 and not [c for c in found if c["changes"] or c["error"] or c["notes"] or c["then"]]      # its guides are no clips of the machine


def test_a_dragged_guide_is_said_and_not_kept(printer):
    doc = copy.deepcopy(printer[1])
    next(c for c in clips_of(doc, "hotend_power") if "~" in c["id"])["position"]["y"] += 15
    cable = of(cablehand.compare(printer[0], doc), "hotend_power")
    assert not cable["changes"] and "not kept" in cable["notes"][0]


def test_a_still_cable_may_lie_straighter_but_no_shorter_than_its_way(printer):
    graph, doc = printer[0], copy.deepcopy(printer[1])
    was = of(cablehand.compare(graph, doc), "display_link")["length"]
    for by, right in ((-12, True), (-150, False)):
        for wire in cablehand._wires(doc, "cat_body", "display_link"):
            wire["metadata"]["lengthMm"] = was + by
        cable = of(cablehand.compare(graph, doc), "display_link")
        assert (cable["error"] == "") is right
        if right:
            assert cable["then"]["length"] == pytest.approx(was + by, abs=1)
