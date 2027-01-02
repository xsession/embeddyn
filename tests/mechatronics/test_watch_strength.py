"""The strength of a watch's parts (mechatronics/watch/strength.py). What needs SolidCraft's solvers is left out where they are not built."""
from __future__ import annotations

import json
import math
import subprocess

import numpy as np
import pytest

from embeddyn.mechatronics.gui import watch as lab
from embeddyn.mechatronics.watch import design, strength

needs_solver = pytest.mark.skipif(strength.solver() is None, reason="SolidCraft's strength solvers are not built")


def modern(**settings):
    doc = design.example(next(iter(design.EXAMPLES)))
    return design.Watch({**doc, "settings": {**doc["settings"], **settings}})


def by(rows):
    return {q["name"]: q for q in rows}


@pytest.fixture(scope="module")
def found():
    return by(strength.study(modern()))


# -- the loads ---------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", list(design.EXAMPLES))
def test_every_part_has_a_load_and_a_setting(name):
    rows = strength.cases(design.Watch(design.example(name)))
    assert len({q["name"] for q in rows}) == len(rows) >= 25
    fields = {f["name"] for f in design.FIELDS}
    assert all(q["setting"] in fields and q["load"] and q["case"]["solver"] in strength.NEEDS for q in rows)
    json.dumps([q["case"] for q in rows], allow_nan=False)


def test_the_train_passes_its_torque_on():
    watch = modern()
    p, now = watch.p, strength.torques(watch)
    assert now["center"] == pytest.approx(now["barrel"] * p["z_center_p"] / p["z_barrel"] * (1 - p["train_loss"] / 100))
    assert now["escape"] * 1e-3 == pytest.approx(watch.torque(1.0)[1], rel=0.01)


def test_shafts_turn_evenly():
    for row in strength.cases(modern()):
        if row["case"]["solver"] == "stepped_shaft":
            assert sum(q.get("torque_nm", 0) for q in row["case"]["shaft"]["loads"]) == pytest.approx(0, abs=1e-15)


def test_safety_against_fatigue():
    row = {"bears": (400, 100), "turns": 1e9, "kind": "turning"}
    assert strength._safety(row, 50) == (pytest.approx(2), "fatigue")                  # back and forth at half of what it bears for ever
    few = strength._safety({**row, "turns": 10}, 50)[0]
    assert few > 4                                                                     # a few loads only: nearly the whole strength
    assert strength._safety({**row, "kind": "once"}, 200) == (pytest.approx(2), "yield")
    assert strength._safety({**row, "kind": "pulse"}, 50)[0] > 2                       # from nothing and back is milder than both ways


def test_a_solver_that_is_too_old_is_not_used(tmp_path, monkeypatch):
    old = tmp_path / "cfd-solve"
    old.write_text("#!/bin/sh\necho '[\"poisson\"]'\n")
    old.chmod(0o755)
    monkeypatch.setenv("SOLIDCRAFT_CFD_SOLVE", str(old))
    monkeypatch.setenv("SOLIDCRAFT_HOME", str(tmp_path))
    monkeypatch.setattr("embeddyn.mechatronics.gui.mechanical.home", lambda: None)
    assert strength.solver() is None
    with pytest.raises(strength.NoSolver):
        strength.study(modern())
    said = lab.do({"do": "strength", "design": {"settings": {}}})
    assert said["ready"] is False and "state" in said["build"]


# -- what comes of them --------------------------------------------------------------------------------------------------------------------
@needs_solver
def test_all_parts_are_worked_out(found):
    assert not [q["error"] for q in found.values() if "error" in q]
    assert all(q["safety"] > 0 and q["state"] in ("good", "near", "bad") for q in found.values())
    assert min(q["safety"] for q in found.values()) > 1                                # the ready watch holds


@needs_solver
def test_a_tooth_is_near_the_gear_formula(found):
    """Lewis: the force on the tip of a beam as thick as the foot of the tooth, with a hollow corner that raises it less than threefold."""
    watch = modern()
    row = by(strength.cases(watch))["barrel-tooth"]
    force = -row["case"]["forces"][0]["force_n"][1]
    foot, _, r = row["probe"]
    half = r - 1.6 * strength.ROUND * watch.p["m_barrel"]
    arm = row["case"]["forces"][0]["region"]["at_m"][0] * 1e3 - foot
    plain = 6 * force * arm / (row["case"]["thickness_m"] * 1e3 * (2 * half) ** 2)
    assert 0.8 * plain < found["barrel-tooth"]["stress"] < 3 * plain


@needs_solver
def test_the_hairspring_is_as_stiff_as_the_watch_counts_on(found):
    watch = modern()
    held = {a: v for a, v, _ in found["hairspring"]["more"]}
    p = watch.p
    plain = design.SPRINGS[p["h_metal"]][1] * 1e9 * p["h_wide"] * p["h_thick"] ** 3 * 1e-12 / 12 / (watch.length * 1e-3)
    assert held["Stiffness"] * 1e-9 == pytest.approx(plain, rel=0.01)
    bend = design.SPRINGS[p["h_metal"]][1] * 1e3 * p["h_thick"] / 2 * 300 * math.pi / 180 / watch.length
    assert bend < found["hairspring"]["stress"] < 1.3 * bend                           # its coils do not bend quite evenly


@needs_solver
def test_what_helps_and_what_harms():
    names = ["balance-staff", "balance-flat", "barrel-tooth"]
    first, hard, fixed, thick = (by(strength.study(modern(**more), only=names)) for more in ({}, {"shock": 6000}, {"shock_proof": "none"}, {"m_barrel": modern().p["m_barrel"] * 1.0, "s_thick": modern().p["s_thick"] * 0.9}))
    assert hard["balance-flat"]["stress"] == pytest.approx(2 * first["balance-flat"]["stress"], rel=1e-6)
    assert hard["balance-staff"]["stress"] == pytest.approx(first["balance-staff"]["stress"])       # the sprung jewels carry it
    assert fixed["balance-staff"]["stress"] > 2 * first["balance-staff"]["stress"] and fixed["balance-staff"]["state"] == "bad"
    assert thick["barrel-tooth"]["stress"] < first["barrel-tooth"]["stress"]                       # a weaker mainspring


@needs_solver
def test_pictures_fit_their_parts(found):
    flat = found["balance-flat"]["picture"]
    assert flat["across"] and np.array(flat["triangles"]).max() < len(flat["points"]) == len(flat["stress"]) == len(flat["moved"])
    line = found["hairspring"]["picture"]
    assert len(line["line"]) == len(line["stress"]) + 1 == len(line["rest"])


@needs_solver
def test_the_lab_keeps_a_study(monkeypatch):
    doc = design.example(next(iter(design.EXAMPLES)))
    first = lab.do({"do": "strength", "design": doc})
    assert first["ready"] and len(first["rows"]) >= 25 and "picture" not in first["rows"][0]
    monkeypatch.setattr(strength, "study", lambda *a, **k: pytest.fail("worked out again"))
    later = {**doc, "settings": {**doc["settings"], "position": "cd", "wound": 40}}                  # how it lies does not change its strength
    assert lab.do({"do": "strength", "design": later})["key"] == first["key"]
    picture = lab.do({"do": "picture", "key": first["key"], "name": "barrel-tooth"})["picture"]
    json.dumps(picture, allow_nan=False)
    with pytest.raises(LookupError):
        lab.do({"do": "picture", "key": "old", "name": "barrel-tooth"})


def test_a_wrong_design_names_its_setting(monkeypatch):
    if strength.solver() is None:
        pytest.skip("SolidCraft's strength solvers are not built")
    said = lab.do({"do": "strength", "design": {"settings": {"b_r": -1}}})
    assert said["wrong"] and said["field"] == "b_r"


@needs_solver
def test_a_study_that_fails_says_why(monkeypatch):
    def broken(program, case, folder):
        raise subprocess.TimeoutExpired("cfd-solve", 1)
    monkeypatch.setattr(strength, "_run", broken)
    row = strength.study(modern(), only=["cock"])[0]
    assert row["state"] == "failed" and row["error"]
    with pytest.raises(ValueError, match="no study 'nothing'"):
        strength.study(modern(), only=["nothing"])


# -- for an assistant (agents/workbench.py) ------------------------------------------------------------------------------------------------------
def ask(**more):
    from embeddyn.agents.workbench import Workbench
    return Workbench().call("watch", more)


def test_an_assistant_designs_a_watch(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_WATCH_DIR", str(tmp_path))
    name = next(iter(design.EXAMPLES))
    assert name in ask()["examples"]
    assert set(ask(fields=True)["fields"]) == {f["name"] for f in design.FIELDS}
    found = ask(name=name, settings={"wound": 50}, save="mine")
    assert found["numbers"]["Now"]["Amplitude"][0] < 300 and ask()["saved"] == ["mine"]
    assert "already" in ask(name=name, save="mine")["error"]
    assert "m_barrel" in ask(name=name, settings={"m_barel": 0.1})["error"]
    assert ask(name=name, files=str(tmp_path / "parts.csv"))["written"] and (tmp_path / "parts.csv").stat().st_size > 500


def test_an_assistant_hears_that_the_solvers_are_being_built(monkeypatch):
    began = []
    monkeypatch.setattr(strength, "solver", lambda: None)
    monkeypatch.setattr(lab, "build", lambda: began.append(1))
    monkeypatch.setitem(lab._build, "state", "")
    assert "built" in ask(name=next(iter(design.EXAMPLES)), strength=True)["strength"] and began


@needs_solver
def test_an_assistant_reads_the_weakest_part_first():
    rows = ask(name=next(iter(design.EXAMPLES)), strength=True)["strength"]
    assert len(rows) >= 25 and [q["safety"] for q in rows] == sorted(q["safety"] for q in rows)
