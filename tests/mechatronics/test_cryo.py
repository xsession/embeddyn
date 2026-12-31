"""Cryogenics (cryo/): materials against published numbers, the ready designs, magnet and quench, the simulated parts, and the Lab's side."""
from __future__ import annotations

import base64
import csv
import importlib
import io
import json
import math
import os
import zipfile
from xml.etree import ElementTree

import numpy as np
import pytest
import yaml
from typer.testing import CliRunner

from embeddyn.mechatronics.cryo import build, coolers, drawings, lines, magnet, materials, plant, ready, study, thermal
from embeddyn.mechatronics.cryo.catalog import CATEGORY, PARTS, sets
from embeddyn.mechatronics.gui import bodymodel, cryo as lab, partkinds, partlooks, parts, systemparts
from embeddyn.mechatronics.cli import mechatronics_app
from embeddyn.mechatronics.devboards import EXAMPLES, renode_executable
from embeddyn.mechatronics.factory import build_adapters
from embeddyn.mechatronics.gui.document import load_graph, project_from_graph, wiring_issues
from embeddyn.mechatronics.model import MechatronicProject
from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("EMBEDDYN_CRYO_DIR", str(tmp_path / "cryo"))
    return tmp_path


def play(plants, wires, seconds, h=0.02, **knobs):
    """Runs plants as the orchestrator does: each sees the signals of the step before. A knob may be a function of time."""
    values, record = {}, {}
    for k in range(round(seconds / h)):
        t = k * h
        values.update({n: v(t) if callable(v) else v for n, v in knobs.items()})
        new = {}
        for n, p in plants.items():
            u = {pin: values[source] for pin, source in wires.get(n, {}).items() if source in values}
            if hasattr(p, "advance"):
                p.advance(t, t + h, u)
            new.update({f"{n}.{pin}": v for pin, v in p.output(t + h, [], u).items()})
        values.update(new)
        for pin, v in new.items():
            record.setdefault(pin, []).append(v)
    return {pin: np.array(v) for pin, v in record.items()}


# -- what things are made of ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name, t, k, off", [("ss304", 300, 15.3, 0.03), ("ss304", 4, 0.272, 0.03), ("ss304", 77, 7.9, 0.03), ("al6061", 4, 5.35, 0.03), ("cu", 300, 397, 0.03), ("cu", 4, 642, 0.05), ("g10", 300, 0.61, 0.05), ("g10", 4, 0.072, 0.02), ("kapton", 300, 0.192, 0.03)])
def test_conductivity_is_that_of_the_published_fits(name, t, k, off):
    assert materials.conductivity(name, t) == pytest.approx(k, rel=off)


def test_the_integral_of_steel_and_the_heat_of_copper_are_the_ones_in_the_tables():
    assert materials.integral("ss304", 4, 300) == pytest.approx(3060, rel=0.03)          # 30.6 W/cm
    assert materials.heat("cu", 4, 293) == pytest.approx(78e3, rel=0.03)
    for name in materials.MATERIALS:                     # no jumps, and nothing below zero, down to where a mixing chamber is
        grid = np.geomspace(0.006, 320, 400)
        k = np.array([materials.conductivity(name, t) for t in grid])
        c = np.array([materials.capacity(name, t) for t in grid])
        assert k.min() > 0 and c.min() > 0 and np.abs(np.diff(np.log(k))).max() < 0.15 and np.abs(np.diff(np.log(c))).max() < 0.2, name


def test_insulation_lets_through_what_was_measured_at_cern():
    assert thermal.radiation(300, 50, 1, 30, "clean") == pytest.approx(1.0, rel=0.25)          # W/m2, 30 layers
    assert thermal.radiation(50, 4, 1, 10, "clean") == pytest.approx(0.050, rel=0.25)
    assert thermal.radiation(300, 77, 1, 0, "black") > 200 * thermal.radiation(300, 77, 1, 30, "clean")


def test_coolers_do_what_their_data_sheets_say():
    for model, c in coolers.COOLERS.items():
        (w1, t1), (w2, t2) = c["rated"]
        assert coolers.capacity(model, 1, t1) == pytest.approx(w1) and coolers.capacity(model, 2, t2, t1) == pytest.approx(w2)
        assert coolers.capacity(model, 2, c["lowest"][1]) == pytest.approx(0, abs=1e-9)
        rising = [coolers.capacity(model, 1, t) for t in range(25, 300, 5)]
        assert all(b >= a for a, b in zip(rising, rising[1:]))
    assert coolers.boils("helium", 1.0) == pytest.approx(1.39, rel=0.02)                      # litres an hour for a watt
    assert coolers.mixing(476e-6, 0.1, 0.008) == pytest.approx(400e-6, rel=0.02)              # 400 µW at 100 mK


# -- designs ------------------------------------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def studies():
    return {k: study.study(ready.design(k)) for k in ready.READY}


@pytest.mark.parametrize("key", list(ready.READY))
def test_every_ready_design_works_and_its_checks_pass(studies, key):
    found = studies[key]
    json.dumps(found, allow_nan=False)                   # the page gets it as JSON
    stages = found["balance"]["stages"]
    assert all(a["t"] > b["t"] for a, b in zip(stages, stages[1:]))
    assert not [c for c in found["checks"] if c["level"] == "bad" and c["what"] != "The air in the room"], found["checks"]
    assert found["parts"] and found["price"] > 1000 and len(found["steps"]) >= 7 and study.report(found)


def test_heat_that_comes_in_goes_out_again(studies):
    for key, found in studies.items():
        d = thermal.checked(ready.design(key))
        t, n3 = [s["t"] for s in found["balance"]["stages"]], found["balance"]["flow"] * 1e-6
        for n, s in enumerate(d["stages"]):
            if n and (s.get("cooler") and not s.get("bath") or s.get("by") in ("plate", "mix")):
                assert thermal.cooling(d, n, t, n3) == pytest.approx(found["balance"]["stages"][n]["watts"], rel=0.02), (key, s["name"])


def test_the_scanner_boils_nothing_off_until_its_cooler_stops():
    doc = ready.mri()
    assert thermal.balance(doc)["stages"][2]["boils"] == 0
    doc["cooler"]["health"] = 0
    stopped = thermal.balance(doc)["stages"][2]
    assert stopped["boils"] > 1 and stopped["spare"] < 0


def test_the_refrigerator_gets_colder_than_a_qubit_needs(studies):
    stages = {s["name"]: s["t"] for s in studies["dilution"]["balance"]["stages"]}
    assert stages["four"] < 4.2 and 0.6 < stages["still"] < 0.95 and 0.05 < stages["plate"] < 0.15 and 0.007 < stages["mix"] < 0.02
    drive = next(r for r in studies["dilution"]["lines"] if r["name"] == "Drive lines")
    assert drive["db"] == 60 and drive["photons"] < 2e-3
    warm = ready.dilution()
    warm["wires"][0]["db"] = warm["wires"][2]["db"] = {"four": 60}          # as much attenuation, all of it at 4 K
    other = study.study(warm, False)
    assert other["lines"][0]["photons"] > 100 * drive["photons"] and other["qubit"]["t2"] < 0.2 * studies["dilution"]["qubit"]["t2"]


def test_changes_make_it_warmer_or_colder_as_one_expects(studies):
    rows = {c["what"]: c["stages"] for c in studies["mri"]["changes"]}
    assert rows["No insulation, bare metal"][0]["t"] > 2 * rows["No insulation, bare metal"][0]["was"] and rows["No insulation, bare metal"][1]["boils"] > 50
    assert rows["One cooler more"][0]["t"] < rows["One cooler more"][0]["was"]


def test_cool_down_takes_about_a_day(studies):
    c = studies["dilution"]["cooldown"]
    assert c["reached"] and 10 < c["seconds"] / 3600 < 60 and c["condensed"]
    assert all(r[1] <= 294 for r in c["rows"]) and c["rows"][-1][-1] < 0.012
    f = studies["mri"]["cooldown"]["fluids"][0]
    assert f["helium_best"] < f["helium_worst"] and f["nitrogen"] > 500 and f["helium_only"] > 5 * f["helium_best"]


@pytest.mark.parametrize("change, says", [
    (lambda d: d["stages"].pop(), "there is no stage"), (lambda d: d.update(stages=d["stages"][:1]), "2 to 12 stages"), (lambda d: d["links"][0].update(material="wood"), "unknown material"),
    (lambda d: d["links"][0].update({"from": "helium", "to": "shield"}), "warmer to a colder"), (lambda d: d["wires"][0].update(type="string"), "unknown wire"), (lambda d: d["stages"][1]["shell"].update(wall="thin"), "is a number"),
    (lambda d: d["cooler"].update(model="fridge"), "cooler is one of"), (lambda d: d["stages"][1].update(name="vessel"), "two stages"), (lambda d: d["stages"][1].update(by="mix"), "dilution needs")])
def test_a_wrong_design_is_told(change, says):
    doc = ready.mri()
    change(doc)
    with pytest.raises(ValueError, match=says):
        thermal.checked(doc)


# -- magnets ------------------------------------------------------------------------------------------------------------------------------------
def test_the_field_is_that_of_the_formulas():
    loop = {"a": np.array([0.5]), "z": np.array([0.0]), "turns": np.array([1.0])}
    assert magnet.field(loop, [0.0], [0.3])[1][0] == pytest.approx(magnet.MU0 * 0.25 / (2 * (0.25 + 0.09) ** 1.5), rel=1e-6)
    long = [{"z": 0, "r": 50, "wide": 2, "long": 2000, "turns": 10000, "sign": 1}]          # a long coil: µ0 n I
    ring = magnet.rings(long)
    assert magnet.field(ring, [0.0], [0.0])[1][0] == pytest.approx(magnet.MU0 * 5000, rel=0.005)
    assert magnet.inductance(ring) == pytest.approx(magnet.MU0 * 5000 ** 2 * math.pi * 0.051 ** 2 * 2.0 * 0.979, rel=0.02)       # with Nagaoka's factor


def test_the_scanner_magnet(studies):
    m, q = studies["mri"]["magnet"], studies["mri"]["quench"]
    assert m["field"] == pytest.approx(1.5, abs=0.005) and m["ppm"] < 400 and 3e6 < m["energy"] < 6e6 and m["margin"]["kelvin"] > 1 and 2 < m["stray_axis"] < 4.5
    assert q["hot"] < 150 and q["joule"] == pytest.approx(m["energy"], rel=0.05)
    alone = magnet.quench({**ready.MRI, "protection": "none"}, m)
    assert alone["hot"] > 1.5 * q["hot"]                 # without heaters all of it goes into one place


def test_the_wire_has_its_limits():
    assert magnet.critical("nbti", 5, 4.22) == pytest.approx(3000) and magnet.critical("nb3sn", 12, 4.22) == pytest.approx(1500)
    assert magnet.critical("nbti", 5, 9.5) == 0 and magnet.critical("nbti", 12, 4.22) == 0 < magnet.critical("nb3sn", 12, 8)
    with pytest.raises(ValueError, match="needs a coil"):
        magnet.solve({"coils": []})


# -- strength, gas, noise -----------------------------------------------------------------------------------------------------------------------
def test_checks_find_a_thin_wall_and_a_shell_that_does_not_fit():
    doc = ready.dry()
    doc["stages"][0]["shell"]["wall"] = 0.5
    doc["stages"][1]["shell"]["diameter"] = 315
    bad = [c["what"] for c in build.checks(doc) if c["level"] == "bad"]
    assert "The vacuum vessel does not collapse" in bad and "Shield fits into Vacuum vessel" in bad
    shell = thermal.checked(ready.dry())["stages"][0]["shell"]
    assert build.buckles({**shell, "wall": build.wall_for_vacuum(shell)}) == pytest.approx(3 * build.AIR, rel=1e-3)


def test_helium_takes_the_air_out_of_a_room():
    assert build.oxygen(0, 100) == pytest.approx(20.9) and build.oxygen(100, 100) == pytest.approx(20.9 * math.exp(-0.751), rel=0.01)


def test_noise_of_a_line():
    assert lines.photons(300, 6) == pytest.approx(300 / (0.04799 * 6), rel=0.001)
    assert lines.noise([(0.01, 200)], 6)[-1] == pytest.approx(lines.photons(0.01, 6), rel=1e-6)
    assert lines.temperature_of(lines.photons(0.05, 6), 6) == pytest.approx(0.05)
    assert lines.heat("lead", 300, 50, 0.5, 1000) == pytest.approx(46.2, rel=0.02)            # W for a kiloampere
    assert lines.qubit(0, 0, 0.01, 5)["t2"] == pytest.approx(200, rel=0.01)


def test_the_material_list_as_a_table(studies):
    rows = list(csv.reader(io.StringIO(build.as_csv(studies["dry"]["parts"]))))
    assert rows[0][0] == "group" and rows[-1][1] == "sum" and float(rows[-1][7]) == pytest.approx(studies["dry"]["price"], abs=1)
    assert any("Pulse tube" in r[1] for r in rows)


# -- simulated parts ----------------------------------------------------------------------------------------------------------------------------
def test_a_cryostat_must_be_pumped_before_it_gets_cold_and_holds_a_temperature():
    def make():
        return {"vac": plant.VacuumChamber(), "cool": plant.Cryocooler(mass1=6, mass2=4, area1=0.6, area2=0.3), "s": plant.ColdPlate(mass=0.5), "th": plant.CryoSensor(), "c": plant.TemperatureController()}
    wires = {"vac": {"pump": "pump", "coldest": "cool.second"}, "cool": {"on": "on", "pressure": "vac.pressure", "heat2": "s.heat", "water": "water"}, "s": {"cold": "cool.second", "heater": "c.heater"}, "th": {"temperature": "s.temperature"},
             "c": {"measured": "th.reading", "target": "target"}}
    out = play(make(), wires, 40, pump=1, on=1, target=10, water=20)
    assert out["vac.pressure"][-1] < 1e-6 and out["cool.second"][-1] < 5 and out["cool.first"][-1] < 45
    assert np.abs(out["s.temperature"][-400:] - 10).max() < 0.05 and np.ptp(out["c.heater"][-400:]) < 0.05
    air = play(make(), wires, 40, pump=0, on=1, target=0, water=20)
    assert air["cool.second"][-1] > 60                    # gas brings the heat of the room
    hot = play(make(), wires, 40, pump=1, on=1, target=0, water=lambda t: 40 if t > 20 else 20)
    assert hot["cool.fault"][-1] == 1 and hot["cool.power"][-1] == 0 and hot["cool.second"][-1] > 1.5 * hot["cool.second"][990]


def test_dilution_begins_at_4_k_and_ends_without_heat_in_the_still():
    wires = {"cool": {"heat2": "d.four_heat"}, "d": {"four": "cool.second", "still_heat": "still", "mix_heat": "mix"}, "l": {"four": "cool.second", "plate": "d.plate", "mixing": "d.mixing"}, "q": {"mixing": "d.mixing", "photons": "l.photons", "pulse": "pulse"}}
    make = lambda: {"cool": plant.Cryocooler(mass1=20, mass2=18), "d": plant.DilutionUnit(mass=5), "l": plant.QubitLine(), "q": plant.Transmon()}          # noqa: E731
    out = play(make(), wires, 80, still=15, mix=0, pulse=50)
    assert out["d.mixing"][-1] < 12 and 0.6 < out["d.still"][-1] < 0.95 and out["q.excited"][-1] > 0.95 and out["q.works"][100] == 0
    warm = play(make(), wires, 80, still=15, mix=lambda t: 400 if t > 55 else 0, pulse=0)
    assert 80 < warm["d.mixing"][-1] < 130 and warm["q.t2"][-1] < 0.3 * warm["q.t2"][2700] and warm["q.idle"][-1] > 0.03
    off = play(make(), wires, 80, still=lambda t: 0 if t > 55 else 15, mix=100, pulse=0)
    assert off["d.mixing"][-1] > 1.5 * off["d.mixing"][2700] and off["d.flow"][-1] < 0.05 * off["d.flow"][2700]


def test_a_magnet_is_ramped_made_persistent_and_quenches():
    parts_ = {"m": plant.SuperconductingMagnet(), "h": plant.HeliumVessel(), "r": plant.RoomAir(), "e": plant.SpinEcho()}
    wires = {"m": {"target": "target", "switch_heater": "switch", "kick": "kick", "temperature": "h.temperature"}, "h": {"heat": "m.heat", "cooler": "power"}, "r": {"gas": "h.gas"}, "e": {"field": "m.field"}}
    out = play(parts_, wires, 66, h=0.005, power=1.5, target=lambda t: 400 if t < 50 else 0, switch=lambda t: 1 if t < 45 else 0, kick=lambda t: 1 if 60 < t < 60.5 else 0)
    at = lambda pin, t: out[pin][int(t / 0.005)]         # noqa: E731
    assert at("m.field", 44) == pytest.approx(1.5) and at("m.leads", 59) == pytest.approx(0, abs=1e-6) and at("m.current", 59) == pytest.approx(400, rel=1e-6) and at("m.persistent", 59) == 1
    assert abs(at("e.offset", 44)) < 1 and at("h.level", 59) > 93
    assert at("m.quenched", 61) == 1 and 60 < out["m.hottest"].max() < 150 and out["h.burst"][-1] == 1 and out["h.level"][-1] < 5 and out["r.oxygen"].min() < 5
    heat = out["m.heat"].sum() * 0.005 * 20
    assert heat == pytest.approx(56.1 * 400 ** 2 / 2, rel=0.1)          # what was stored came out
    over = play({"m": plant.SuperconductingMagnet(ramp=5.0)}, {"m": {"target": "target"}}, 8, h=0.005, target=700)
    assert over["m.quenched"][-1] == 1 and 420 < over["m.current"].max() < 700          # beyond its limit it quenches by itself


def test_a_vessel_loses_what_its_heat_boils():
    out = play({"h": plant.HeliumVessel(volume=100, litres=80, loss=1.0, open=1, hurry=3600)}, {}, 10, h=0.01)
    assert 80 - out["h.litres"][-1] == pytest.approx(13.9, rel=0.05) and out["h.vented"][-1] == pytest.approx(13.9 * 0.751, rel=0.05)
    closed = play({"h": plant.HeliumVessel(volume=100, litres=80, loss=1.0, hurry=3600)}, {}, 100, h=0.01)
    assert closed["h.pressure"].max() < 260 and closed["h.valve"].max() == 1 and closed["h.litres"][-1] < 80


@pytest.mark.parametrize("kind, temperatures", [("diode", (4.2, 20, 77, 290)), ("resistor", (1.5, 4.2, 20, 77)), ("ruo2", (0.02, 0.1, 1, 4)), ("pt100", (40, 77, 200, 293))])
def test_sensors_read_back_what_is_there(kind, temperatures):
    current = {"diode": 10, "resistor": 1, "ruo2": 0.01, "pt100": 100}[kind]
    one = plant.CryoSensor(kind, current=current, gain={"ruo2": 1000}.get(kind, 1))
    for t in temperatures:
        out = one.output(0.0, [], {"temperature": t})
        assert out["reading"] == pytest.approx(t, rel=0.02) and 0 < out["volts"] < 3.3, (kind, t)
    if kind == "ruo2":                                   # too much current warms the sensor above what it should measure
        assert plant.CryoSensor(kind, current=1, contact=1e6).output(0.0, [], {"temperature": 0.02})["own_heat"] > 1e-9
        assert plant.CryoSensor(kind, current=0.1, gain=100, contact=1e9).output(0.0, [], {"temperature": 0.02})["reading"] > 0.03


@pytest.mark.parametrize("make, says", [(lambda: plant.Cryocooler("fridge"), "cooler is one of"), (lambda: plant.ColdPlate(material="wood"), "unknown material"), (lambda: plant.CryoSensor("glass"), "sensor is one of"), (lambda: plant.SuperconductingMagnet(wire="iron"), "nbti or nb3sn"),
                                        (lambda: plant.HeliumVessel(volume=-1), "volume"), (lambda: plant.DilutionUnit(rated=0), "rated")])
def test_wrong_numbers_are_told(make, says):
    with pytest.raises(ValueError, match=says):
        make()


# -- in the Lab ----------------------------------------------------------------------------------------------------------------------------------
def test_every_part_is_in_the_library(tmp_path):
    library = {p["id"]: p for p in parts.part_library(made=False)}
    for ident in PARTS:
        part = library[ident]
        module, name = part["template"]["model"].split(":")
        cls = getattr(importlib.import_module(module), name)
        assert part["category"] == CATEGORY and part["description"].endswith(".") and set(cls.units) == {*cls.inputs, *cls.outputs}, ident
        assert "hot" not in cls.outputs, ident           # the Lab rings for a pin of that name (static/systree.js)
        assert part["ports"] and part["look"] in partlooks.LOOKS and part["look"] != "box", ident
        assert not bodymodel.check(partlooks.model(part["look"])), ident
    node = parts.instantiate_part("cryo_link", "n", tmp_path)["node"]          # the sets below place the others
    assert [p["name"] for p in node["ports"]] == ["warm", "cold", "heat"]


@pytest.mark.parametrize("number, seconds, pin, low, high", [(0, 3.0, "vacuum.pressure", 0, 5), (1, 3.0, "cooler.first", 100, 290), (2, 1.0, "magnet.margin", 4, 6)])
def test_every_set_runs_in_a_project(number, seconds, pin, low, high, tmp_path):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    made = partkinds.save({**sets()[number], "id": f"cryo_{number}"})
    blank = {"name": "t", "duration_seconds": seconds, "step_seconds": 0.005, "root": str(tmp_path), "path": None, "nodes": [], "wires": [], "signals": {}, "extra": {}}
    graph = systemparts.place(blank, made["part"])["graph"]
    assert not [i for i in wiring_issues(graph) if i.get("severity") in ("error", "warning")]
    project = project_from_graph(graph)
    runtime = CoSimulationOrchestrator(project, build_adapters(project))
    runtime.run()
    assert low < next(v for k, v in runtime.values.items() if k.endswith(pin)) < high


@pytest.mark.parametrize("name", ["cryostat-4k", "dilution-refrigerator", "mri-magnet-quench"])
def test_the_examples_open_without_a_remark(name):
    graph = load_graph(EXAMPLES / f"{name}.yaml")
    assert not wiring_issues(graph) and graph["extra"]["metadata"]["description"].endswith(".") and all(isinstance(n["id"], str) for n in graph["nodes"])


def test_the_page_lists_opens_works_out_and_saves():
    known = lab.do({"do": "list"})
    assert [r["id"] for r in known["ready"]] == list(ready.READY) and known["designs"] == []
    doc = lab.do({"do": "ready", "id": "dry"})["design"]
    assert "exists" not in lab.do({"do": "save", "name": "My first, 4 K", "design": doc}) and lab.do({"do": "save", "name": "My first, 4 K", "design": doc}) == {"exists": True}
    assert lab.do({"do": "list"})["designs"] == ["My first, 4 K"]
    again = lab.do({"do": "open", "name": "My first, 4 K"})["design"]
    assert lab.do({"do": "study", "design": again})["balance"]["stages"][2]["t"] < 4.2 and lab.do({"do": "csv", "design": again})["text"].startswith("group,")
    for name in ("../x", "", "a/b"):
        with pytest.raises(ValueError):
            lab.path_of(name)
    with pytest.raises(ValueError):
        lab.do({"do": "save", "name": "broken", "design": {"stages": []}})


def test_the_command_and_the_assistants_tool(tmp_path):
    from embeddyn.mechatronics.cli import mechatronics_app
    run = CliRunner()
    assert "dilution" in run.invoke(mechatronics_app, ["cryo"]).output
    file, table = tmp_path / "a.cryo.yaml", tmp_path / "parts.csv"
    assert run.invoke(mechatronics_app, ["cryo", "nitrogen", "--example", str(file)]).exit_code == 0 and yaml.safe_load(file.read_text())["schema"] == "embeddyn.cryo/1"
    said = run.invoke(mechatronics_app, ["cryo", str(file), "--steps", "--parts", str(table)])
    assert said.exit_code == 0 and "Inner vessel: 77.3 K" in said.output and "Go on when" in said.output and table.read_text().startswith("group")
    assert run.invoke(mechatronics_app, ["cryo", "nothing like it"]).exit_code != 0
    from embeddyn.agents.workbench import Workbench
    tool = Workbench.cryo
    assert "mri" in {c["id"] for c in tool(None)["ready"]} and tool(None, "dry", document=True)["design"]["kind"] == "dry" and tool(None, "dry", steps=True, parts=True)["steps"]


# -- the 4 K cryostat: drawings, and the firmware that runs it --------------------------------------------------------------------------------
def dxf(text):
    """{layer: [(x, y, d) of each circle]} and the ends of all lines, read from the pairs of a DXF file."""
    rows = text.split("\r\n")
    pairs, circles, ends, now = list(zip(rows[::2], rows[1::2])), {}, [], {}
    assert pairs[0] == ("0", "SECTION") and pairs[-1] == ("0", "EOF")
    for code, value in pairs:
        if code == "0":
            if now.get("0") == "CIRCLE":
                circles.setdefault(now["8"], []).append((float(now["10"]), float(now["20"]), 2 * float(now["40"])))
            elif now.get("0") == "LINE":
                ends.append(tuple(float(now[k]) for k in ("10", "20", "11", "21")))
            now = {}
        now[code] = value
    return circles, ends


def test_the_ready_4_k_cryostat_fits_together():
    g = drawings.geometry(ready.design("dry"))
    assert g["problems"] == [] and all(drawings.clash(p) == "" for p in g["flat"])
    c = g["c"]                                            # from the cooler's flange down to each plate, by the posts and by the cooler
    assert g["neck"] + g["stand1"] == pytest.approx(c["depth1"] + drawings.STRAP)
    assert g["neck"] + g["stand1"] + g["shield_top"] + g["spacer"] + g["stand2"] == pytest.approx(c["depth2"] + drawings.STRAP)
    assert g["lid"] >= 1.4 * build.lid(g["v"]) and g["lid"] > 10 + 3        # the threads for the posts end inside it
    kg = {r["what"]: r["kg"] for r in drawings.cut_list(g)}
    assert kg["4 K plate"] == pytest.approx(0.9 * 3.5, rel=0.1)             # the plate of the drawing weighs what the design says
    area = math.pi / 4 * (g["tubes"][0][0] ** 2 - g["tubes"][0][1] ** 2)
    assert area == pytest.approx(60, rel=0.03)            # the posts carry the heat that was calculated


def test_the_dxf_files_are_the_parts_in_full_size():
    found = drawings.flats(ready.design("dry"))
    assert set(found) == {f"{k}.dxf" for k in ("lid", "flange", "bottom", "shield-top", "shield-ring", "shield-bottom", "plate", "vessel-sheet", "shield-sheet")}
    lid, ring = dxf(found["lid.dxf"])[0], dxf(found["flange.dxf"])[0]
    assert (0.0, 0.0, 380.0) in lid["CUT"] and len(lid["TAP_M6"]) == 3 and len(ring["GROOVE"]) == 2
    screws = sorted((x, y) for x, y, d in lid["CUT"] if d == 9.0)
    assert len(screws) == 12 and screws == sorted((x, y) for x, y, _ in ring["TAP_M8"])         # lid and flange can be screwed together
    top, holder = dxf(found["shield-top.dxf"])[0], dxf(found["shield-ring.dxf"])[0]
    assert sorted((x, y) for x, y, d in top["CUT"] if d == 4.5) == sorted((x, y) for x, y, _ in holder["TAP_M4"])
    assert {(round(x, 3), round(y, 3)) for x, y, _ in lid["TAP_M6"]} <= {(round(x, 3), round(y, 3)) for x, y, d in top["CUT"] if d == 6.6}
    circles, ends = dxf(found["vessel-sheet.dxf"])
    assert not circles and len(ends) == 4 and max(e[2] for e in ends) == pytest.approx(math.pi * 315, abs=0.01)


def test_the_sheets_are_pictures_with_the_names_of_the_design_made_harmless():
    doc = ready.design("dry")
    doc["name"] = 'A <script>alert("1")</script> & more'
    got = drawings.sheets(doc)
    assert len(got["sheets"]) == 8
    for s in got["sheets"]:
        root = ElementTree.fromstring(s["svg"])
        assert root.get("width") == "420mm" and not root.findall(".//{*}script") and doc["name"] in [t.text for t in root.iter("{http://www.w3.org/2000/svg}text")]
    with zipfile.ZipFile(io.BytesIO(drawings.pack(doc))) as box:
        assert box.testzip() is None and len(box.namelist()) == 17


@pytest.mark.parametrize("change, says", [
    (lambda d: d["links"][0].update(length=400), "shorter posts"), (lambda d: d["links"][1].update(length=300), "too long for the distance"), (lambda d: d["stages"][0]["shell"].update(length=570), "longer"),
    (lambda d: d.update(drawing={"pump": 150}), "too near"), (lambda d: d.update(drawing={"stage1": 130}), "does not go through its neck"), (lambda d: d.update(drawing={"stage2": 90}), "second stage needs a hole")])
def test_what_does_not_fit_is_said(change, says):
    doc = ready.design("dry")
    change(doc)
    got = drawings.sheets(doc)
    assert any(says in p for p in got["problems"]) and len(got["sheets"]) == 8


def test_drawings_are_refused_where_they_would_be_wrong():
    for other in ("mri", "dilution", "bath", "nitrogen"):
        assert "closed cryostat" in lab.do({"do": "drawings", "design": ready.design(other)})["none"]
        with pytest.raises(ValueError, match="closed cryostat"):
            drawings.pack(ready.design(other))
    with pytest.raises(ValueError, match="unknown colour"):
        drawings.geometry({**ready.design("dry"), "drawing": {"colour": 3}})
    with pytest.raises(ValueError):
        drawings.geometry({**ready.design("dry"), "drawing": {"hole": "wide"}})


def test_the_lab_and_the_command_give_the_same_drawings(tmp_path):
    doc = ready.design("dry")
    assert lab.do({"do": "drawings", "design": doc})["problems"] == []
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(lab.do({"do": "drawings_zip", "design": doc})["zip"]))) as box:
        packed = {n: box.read(n) for n in box.namelist()}
    result = CliRunner().invoke(mechatronics_app, ["cryo", "dry", "--drawings", str(tmp_path / "out")])
    assert result.exit_code == 0 and {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir()} == packed


def test_heaters_warm_the_stages_of_a_cooler_up():
    p = {"c": plant.Cryocooler("pt10", mass1=4.5, mass2=3.5, area1=0.5, area2=0.15, start=30.0, hurry=300.0)}
    got = play(p, {"c": {"on": "on", "heater": "heater"}}, 20, on=0.0, heater=200.0)
    assert got["c.first"][-1] > 250 and got["c.second"][-1] > 250
    idle = play({"c": plant.Cryocooler("pt10", mass1=4.5, mass2=3.5, area1=0.5, area2=0.15, start=30.0, hurry=300.0)}, {"c": {"on": "on"}}, 20, on=0.0)
    assert idle["c.first"][-1] < 60


FIRMWARE = EXAMPLES / "projects/cryostat-with-firmware/cryostat-with-firmware.yaml"
IDLE, PUMP, COOL, HOLD, WARM, FAULT = range(6)


def cryostat(seconds, knobs):
    """Runs the project on Renode. ``knobs(t)``: values forced at a time. Gives the rows and the log."""
    if not renode_executable() or os.environ.get("EMBEDDYN_SKIP_RENODE"):
        pytest.skip("no Renode (RENODE_BIN)")
    project = MechatronicProject.load(FIRMWARE)
    project.duration_seconds = seconds
    run, rows, log = CoSimulationOrchestrator(project, build_adapters(project)), [], ""
    for row in run.iterate():
        run.forced.update(knobs(run.current_time))
        log += "\n".join(str(e["payload"]) for e in row.get("__events__", []) if e["topic"] == "controller.console")
        rows.append({k: v for k, v in row.items() if isinstance(v, float)} | {"t": run.current_time})
    return rows, log


def at(rows, t):
    return min(rows, key=lambda r: abs(r["t"] - t))


def test_the_firmware_cools_holds_and_stops_at_a_leak():
    rows, log = cryostat(48.0, lambda t: {"target.value": 10.0 if t < 34 else 30.0, "leak.value": 20.0 if t > 42 else 0.0})
    order = [r["controller.state"] for a, r in zip(rows, rows[1:]) if r["controller.state"] != a["controller.state"]]
    assert order == [PUMP, COOL, HOLD, FAULT]
    start = next(r for r in rows if r["controller.compressor"])
    assert start["vacuum.pressure"] < 1e-3                # never the cooler before the vacuum
    assert at(rows, 33)["sample.temperature"] == pytest.approx(10, abs=0.05) and at(rows, 41)["sample.temperature"] == pytest.approx(30, abs=0.3)
    end = rows[-1]
    assert (end["controller.fault_code"], end["controller.compressor"], end["controller.heater"], end["controller.warming"], end["controller.pumps"], end["controller.alarm"]) == (2, 0, 0, 0, 1, 1)
    assert "HOLD" in log and "vacuum lost" in log


def test_the_firmware_warms_up_and_a_broken_thermometer_stops_the_heaters():
    rows, log = cryostat(56.0, lambda t: {"switch.value": 1.0 if t < 28 or t > 53 else 0.0, "controller.sample_diode": 3.3} if t > 54 else {"switch.value": 1.0 if t < 28 or t > 53 else 0.0})
    warm = [r for r in rows if r["controller.state"] == WARM]
    assert warm and not any(r["controller.compressor"] for r in warm) and max(r["cooler.first"] for r in rows) < 300
    ready_again = next(r for r in rows if r["t"] > 30 and r["controller.state"] == IDLE)
    assert min(ready_again["cooler.first"], ready_again["cooler.second"], ready_again["sample.temperature"]) > 280 and not ready_again["controller.pumps"]
    assert rows[-1]["controller.fault_code"] == 1 and rows[-1]["controller.heater"] == 0 and "thermometer broken" in log
