"""What parts look like (gui/partlooks.py): every shape can be edited, actuators bring theirs along, versions can have their own."""
import copy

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
