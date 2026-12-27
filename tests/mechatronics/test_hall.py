"""The production hall (hall/): its events against sums that can be done by hand, tool life against Taylor and Weibull, and its programs against the milling simulation."""
from __future__ import annotations

import math
import statistics
from pathlib import Path

import pytest

from embeddyn.mechatronics.hall import life, plan as plans, programs, ready, study
from embeddyn.mechatronics.hall.run import Hall, there

DAY = 86400.0
ROUND = {"always": {"days": list(plans.DAYS), "from": "0:00", "to": "24:00"}}


def hall(**more):
    doc = {"shifts": ROUND, "days": 1000, "repeats": 1, "machines": [{"name": "m"}], "programs": [{"name": "p", "seconds": 100}],
           "products": [{"name": "a", "pieces": 10, "route": [{"machine": "m", "program": "p"}]}]}
    return {**doc, **more}


def go(doc, seed=1, trace=False):
    r = study.prepared(doc, Path("."))
    h = Hall(r["plan"], r["works"], seed, trace)
    return h.go(), h


def test_one_machine_takes_the_sum_of_its_times():
    out, _ = go(hall(machines=[{"name": "m", "setup": 600, "load": 20, "hold": 4, "people": "p"}], people=[{"name": "p"}]))
    assert out["finished"] and out["end"] == pytest.approx(600 + 3 * 20 + 10 * 100)
    spent = out["spent"]["m"]
    assert (spent["works"], spent["setup"], spent["load"]) == pytest.approx((1000, 600, 60)) and sum(spent.values()) == pytest.approx(out["end"])
    together, _ = go(hall(machines=[{"name": "m", "hold": 4, "together": True}]))
    assert together["end"] == pytest.approx(300)


def test_machines_in_a_row_share_the_lots_and_a_line_overlaps():
    two = hall(machines=[{"name": "m", "count": 2}, {"name": "n", "at": [30, 40]}], products=[{"name": "a", "pieces": 40, "lot": 10, "route": [{"machine": "m", "program": "p"}, {"machine": "n", "seconds": 40}]}])
    out, h = go(two, trace=True)
    # two lots come every 1000 s, and n needs 400 s for each: 2000 + 800
    assert out["end"] == pytest.approx(2800)
    assert out["products"]["a"]["good"] == 40 and len(h.moves) == 4
    carts, _ = go({**two, "carts": {"count": 1, "speed": 0.5, "handling": 30}})
    # 70 m at 0.5 m/s and two times 30 s: 200 s there, 140 s back, and 4 m less from the second machine. The lots are at n in time
    assert carts["end"] == pytest.approx(3000) and carts["carts"] == pytest.approx(2 * 340 + 2 * 324)


def test_people_work_in_their_shifts_and_the_machine_goes_on_alone():
    doc = hall(shifts={"day": {"days": ["mon", "tue"], "from": "6:00", "to": "14:00"}}, people=[{"name": "p"}], machines=[{"name": "m", "load": 60, "people": "p"}],
               programs=[{"name": "p", "seconds": 7 * 3600}], products=[{"name": "a", "pieces": 3, "route": [{"machine": "m", "program": "p"}]}])
    out, h = go(doc, trace=True)
    # Monday 6:01, 13:02 (just before the shift ends; it runs on alone), and Tuesday 6:01 only after the second is done
    assert [round(t[1] / 3600, 2) for t in h.trace if t[3] == "works"] == [6.02, 13.03, 30.02]
    assert out["spent"]["m"]["closed"] == pytest.approx(6 * 3600 + (30 - 20) * 3600 - 120, abs=1)
    manned, _ = go({**doc, "machines": [{**doc["machines"][0], "attended": True}]})
    assert manned["people"]["p"] == pytest.approx(3 * (7 * 3600 + 60))
    night = there({"shifts": {"n": {"days": ["sun"], "from": 22 * 3600.0, "to": 30 * 3600.0}}}, ["n"])
    assert [night(h_ * 3600.0) for h_ in (0, 5.9, 6.1, 6 * 24 + 21.9, 6 * 24 + 22.1, 7 * 24 + 1)] == [1, 1, 0, 0, 1, 1]


def test_the_sum_knows_the_calendar():
    plan = plans.written_out(hall(shifts={"d": {"days": ["mon", "fri"], "from": "6:00", "to": "14:00"}}, people=[{"name": "p"}], machines=[{"name": "m", "people": "p"}]))
    m = plan["machines"][0]
    assert [study.after(plan, m, h_) for h_ in (0, 2, 8, 9.1, 16, 17)] == pytest.approx([0, 8 / 24, 14 / 24, 4 + 7.1 / 24, 4 + 14 / 24, 7 + 7 / 24])


def test_a_failing_machine_is_there_as_long_as_the_formula_says():
    out, _ = go(hall(machines=[{"name": "m", "fails_every_h": 10, "repair_h": 2.5}], programs=[{"name": "p", "seconds": 3600}], products=[{"name": "a", "pieces": 20000, "route": [{"machine": "m", "program": "p"}]}]))
    spent = out["spent"]["m"]
    assert spent["works"] / (spent["works"] + spent["broken"]) == pytest.approx(10 / 12.5, abs=0.01)
    assert out["failed"]["m"] == pytest.approx(2000, rel=0.08)


def test_tools_are_changed_in_time_and_break_as_weibull_says():
    doc = hall(tools=[{"name": "t", "change": 60, "change_at": 0.5, "off": 1.0, "price": 3}], programs=[{"name": "p", "seconds": 100, "tools": {"t": 100}}], products=[{"name": "a", "pieces": 1000, "route": [{"machine": "m", "program": "p"}]}])
    out, _ = go(doc)
    assert out["tools"]["t"] == 20 and out["broke"]["t"] == 0 and out["end"] == pytest.approx(1000 * 100 + 20 * 60)
    sisters, _ = go({**doc, "tools": [{**doc["tools"][0], "sisters": 4}]})
    assert sisters["tools"]["t"] == 20 and sisters["end"] == pytest.approx(out["end"])
    # tools of very different lives, changed at 60 %: the share that breaks before is the distribution's
    off, at = 1.6, 0.6
    wide, _ = go({**doc, "tools": [{"name": "t", "change": 0, "change_at": at, "off": off, "breaks_part": 0}], "products": [{**doc["products"][0], "pieces": 100000}]})
    k = life.shape_of(off)
    share = 1 - math.exp(-(at * math.gamma(1 + 1 / k)) ** k)
    assert wide["broke"]["t"] / wide["tools"]["t"] == pytest.approx(share, rel=0.08) and wide["scrap"] == 0


def test_tools_that_run_out_are_waited_for():
    out, _ = go(hall(tools=[{"name": "t", "change": 0, "change_at": 1, "off": 1, "stock": 1, "lead_days": 2}], programs=[{"name": "p", "seconds": 100, "tools": {"t": 1}}], products=[{"name": "a", "pieces": 4, "route": [{"machine": "m", "program": "p"}]}]))
    assert out["tools"]["t"] == 4 and out["dry"]["t"] > 4 * DAY


def test_little_and_places_that_are_full():
    doc = hall(machines=[{"name": "m"}, {"name": "n", "room": 1}], products=[{"name": "a", "pieces": 30, "lot": 1, "route": [{"machine": "m", "program": "p"}, {"machine": "n", "seconds": 150}]}])
    out, _ = go(doc)
    assert out["spent"]["m"]["blocked"] > 1000 and out["end"] == pytest.approx(100 + 30 * 150)
    # lots in the line = how fast they come x how long each waits
    assert out["line"]["m"] == pytest.approx(30 / out["end"] * out["waits"]["m"])
    stuck = hall(days=5, machines=[{"name": "m", "room": 1}, {"name": "n", "room": 1}], products=[{"name": "a", "pieces": 20, "lot": 1, "route": [{"machine": "m", "seconds": 10}, {"machine": "n", "seconds": 10}, {"machine": "m", "seconds": 10}]}])
    told = study.study(stuck, Path("."), compare=False)["runs"]
    assert told["finished"] == 0 and "never get on" in told["holds_up"][0]


def test_taylors_line_is_found_again():
    line = {"speed": 200.0, "minutes": 30.0, "steep": 3.2}
    found = life.fitted("steel", [{"speed": v, "minutes": life.minutes(line, v)} for v in (150, 200, 260)])
    assert found["steep"] == pytest.approx(3.2) and life.minutes(found, 180) == pytest.approx(life.minutes(line, 180)) and found["off"] == pytest.approx(1)
    one = life.fitted("steel", [{"speed": 140, "minutes": 90}])
    assert one["steep"] == life.book("steel")["steep"] and life.minutes(one, 140) == pytest.approx(90) and one["off"] is None
    with pytest.raises(ValueError, match="do not wear faster"):
        life.fitted("steel", [{"speed": 100, "minutes": 10}, {"speed": 200, "minutes": 20}])
    for off in (1.2, 1.5):                                                    # the shape gives that spread of single lives
        import random
        r, k = random.Random(3), life.shape_of(off)
        assert math.exp(statistics.stdev(math.log(r.weibullvariate(1, k)) for _ in range(20000))) == pytest.approx(off, rel=0.02)


SQUARE = "$110=6000\n$111=6000\n$112=5000\n$120=600\n$121=600\n$122=500\nG21 G90\nM3 S8000\nG0 X-30 Y0 Z5\nG0 Z-2\nG1 X30 F800\nG0 Z20\nM5\n"


def test_a_program_is_worked_out_from_its_g_code(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_CACHE_DIR", str(tmp_path / "cache"))
    (tmp_path / "cut.gcode").write_text(SQUARE)
    doc = hall(programs=[{"name": "p", "file": "cut.gcode", "axes": 3, "material": "steel", "stock": [[-20, -15, -20], [20, 15, 0]], "cutters": [{"name": "end mill", "across": 10, "teeth": 4}]}])
    r = study.prepared(doc, tmp_path)
    made = r["made"]["p"]
    assert made["from"] == "milled" and made["seconds"] > made["asked"] > 4 and 1.5 < made["cuts"] < 4.6
    (name, rows), = made["tools"].items()
    assert name == "end mill" and r["plan"]["tools"][0]["name"] == name and sum(s for _, s in rows) == pytest.approx(made["cuts"], abs=0.01)
    wear = sum(s / 60 / life.minutes(life.book("steel"), v) for v, s in rows)
    assert r["works"]["p"]["wear"][name] == pytest.approx(wear)
    # faster: less time, more wear, as Taylor has it: x^(steep - 1)
    quick = study.worked(r["plan"], r["made"], 1.25)["works"]["p"]
    assert quick["seconds"] == pytest.approx(made["seconds"] - made["cuts"] * 0.2) and quick["wear"][name] == pytest.approx(wear * 1.25 ** 3)
    # measured: the sum of the times is moved to it, and the lives too
    told = study.prepared({**doc, "programs": [{**doc["programs"][0], "measured": [10, 11, 12]}], "tools": [{"name": name, "measured": [{"speed": rows[0][0], "minutes": 5}]}]}, tmp_path)
    assert told["works"]["p"]["seconds"] == pytest.approx(11) and told["works"]["p"]["spread"] == pytest.approx(1 / 11)
    monkeypatch.setattr(programs, "milled", lambda *a: pytest.fail("it was worked out already"))
    study.prepared(doc, tmp_path)


def test_a_printer_or_laser_program_has_its_time():
    made = programs.moved("G90\nG1 X100 F6000\nG4 P500\nG1 X0 E5\n", 12000, 1000)
    # each 100 mm at 100 mm/s with ramps of 1000 mm/s2: 1.1 s
    assert made["seconds"] == pytest.approx(2.7, abs=0.02) and made["asked"] == pytest.approx(2.5)
    round_ = programs.moved("G90\nG1 X10 Y0 F600\nG3 X10 Y0 I-10 J0\n", 12000, 1e6)
    assert round_["asked"] == pytest.approx(1 + 2 * math.pi)


def test_what_is_wrong_is_said():
    for change, says in (({"machines": []}, "no machine"), ({"products": []}, "makes nothing"), ({"machines": [{"name": "m", "people": "x"}]}, "no group"), ({"rule": "luck"}, "no rule"), ({"wheels": 4}, "wheels"),
                         ({"machines": [{"name": "m", "count": 1.5}]}, "whole number"), ({"products": [{"name": "a", "pieces": 1e7, "lot": 1, "route": [{"machine": "m", "program": "p"}]}]}, "too many"), ({"programs": [{"name": "p", "seconds": 1, "tools": {"t": 5}}]}, "no tool")):
        with pytest.raises(plans.PlanError, match=says):
            plans.written_out(hall(**change))
    with pytest.raises(FileNotFoundError):
        study.prepared(hall(programs=[{"name": "p", "file": "none.gcode"}]), Path("/tmp"))


def test_the_ready_shop_gives_an_estimate(monkeypatch):
    # the milled programs take a minute to work out: here they are said by hand
    doc = {**ready.shop(), "repeats": 3}
    for p in doc["programs"]:
        if p.pop("ready", None):
            p.pop("material"), p.pop("coolant")
            p.update(seconds=170, tools={"flat 6": 60})
    out = study.study(doc, Path("."))
    runs = out["runs"]
    assert runs["finished"] == 1 and runs["days"]["middle"] > out["estimate"]["days"] and len(out["changes"]) > 6 and out["trace"] and out["moves"]
    assert sum(sum(m["states"].values()) for m in runs["machines"]) == pytest.approx(len(runs["machines"]))
    assert next(t for t in runs["tools"] if t["name"] == "flat 6")["used"]["mean"] > next(t for t in runs["tools"] if t["name"] == "flat 6")["worn"]
    again = study.study(doc, Path("."), compare=False)["runs"]
    assert again == runs
    named = {c["what"]: c for c in out["changes"]}
    assert named["cutting speeds and feeds +25 %"]["tools"] > named["as it is"]["tools"]


def test_the_lab_keeps_halls_and_works_them_out(tmp_path, monkeypatch):
    import time

    from embeddyn.mechatronics.gui import hall as page
    monkeypatch.setenv("EMBEDDYN_HALLS_DIR", str(tmp_path))
    doc = hall(repeats=3)
    assert page.do({"do": "save", "name": "one", "hall": doc})["saved"].endswith("one.hall.yaml") and page.do({"do": "list"})["halls"] == ["one"]
    assert page.do({"do": "save", "name": "one", "hall": doc}) == {"exists": True} and page.do({"do": "open", "name": "one"})["hall"]["machines"] == doc["machines"]
    for name in ("../one", "a/b", "", ".x"):
        with pytest.raises(ValueError):
            page.do({"do": "save", "name": name, "hall": doc})
    with pytest.raises(ValueError):
        page.do({"do": "start", "hall": {**doc, "machines": []}})
    job = page.do({"do": "start", "hall": doc})
    for _ in range(200):
        now = page.do({"do": "status", **job})
        if now["state"] != "working":
            break
        time.sleep(0.05)
    assert now["state"] == "done" and now["result"]["runs"]["days"]["middle"] == pytest.approx(1000 / DAY)
    assert "machine,count" in page.do({"do": "csv", **job})["text"]
    assert any("narrowest" in line for line in study.lines(now["result"]))


def test_the_command_line(tmp_path, monkeypatch):
    import yaml
    from typer.testing import CliRunner

    from embeddyn.mechatronics.cli import mechatronics_app
    monkeypatch.setenv("EMBEDDYN_HALLS_DIR", str(tmp_path / "halls"))
    file, run = tmp_path / "a.hall.yaml", CliRunner().invoke
    assert run(mechatronics_app, ["hall", "--example", str(file)]).exit_code == 0 and len(yaml.safe_load(file.read_text())["machines"]) == 8
    file.write_text(yaml.safe_dump(hall()))
    out = run(mechatronics_app, ["hall", str(file)])
    assert out.exit_code == 0 and "ready after" in out.output
    assert run(mechatronics_app, ["hall", "nothing"]).exit_code != 0
