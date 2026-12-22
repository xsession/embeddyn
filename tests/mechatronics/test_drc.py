"""The design rule check (embeddyn/mechatronics/drc): every fault put in is found, and a clean design stays quiet."""
from __future__ import annotations

import copy
import json
import math
import threading
import urllib.request

import pytest
import yaml
from typer.testing import CliRunner

from embeddyn.mechatronics import drc
from embeddyn.mechatronics.boardkit import chips, library
from embeddyn.mechatronics.drc.solids import box, cylinder, depth, distance, rotation
from embeddyn.mechatronics.gui.document import load_graph, wiring_issues

CHIP = """nvic: IRQControllers.NVIC @ sysbus 0xE000E000
cpu: CPU.CortexM @ sysbus
    nvic: nvic
gpioPortA: GPIOPort.STM32_GPIOPort @ sysbus <0x40020000, +0x400>
gpioPortB: GPIOPort.STM32_GPIOPort @ sysbus <0x40020400, +0x400>
gpioPortC: GPIOPort.STM32_GPIOPort @ sysbus <0x40020800, +0x400>
i2c1: I2C.STM32F4_I2C @ sysbus 0x40005400
usart2: UART.STM32_UART @ sysbus 0x40004400
"""
GOOD = {"id": "demo", "name": "Demo", "mcu": "STM32F405RGT6", "platform": "cpus/st/stm32f405", "size": [80, 50], "parts": [
    {"id": "run", "kind": "led", "pin": "PC13", "at": [20, 20], "size": [4, 4]},
    {"id": "alarm", "kind": "led", "pin": "PC14", "at": [50, 10], "size": [4, 4]},
    {"id": "fan", "kind": "relay", "pin": "PA7", "at": [30, 36], "size": [15, 18]},
    {"id": "start", "kind": "button", "pin": "PA0", "at": [70, 25], "size": [9, 9]}],
    "connectors": [{"id": "J1", "label": "Start", "mpn": "X", "manufacturer": "Y", "pins": {1: "start", 2: "GND"}}]}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A project folder with one own board, a small platform tree and an empty data folder."""
    root = tmp_path / "platforms"
    (root / "cpus/st").mkdir(parents=True)
    (root / "cpus/st/stm32f405.repl").write_text(CHIP, encoding="utf-8")
    monkeypatch.setattr(chips, "platforms_root", lambda: root)
    monkeypatch.setenv("EMBEDDYN_BOARDS_DIR", str(tmp_path / "boards"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(library, "_projects", [])
    library._cache.clear()

    def make(change=None, drc_settings=None, physical=None, nodes=("panel",), **project):
        board = copy.deepcopy(GOOD)
        if change:
            change(board, {p["id"]: p for p in board["parts"]})
        folder = tmp_path / "boards" / "demo"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "board.yaml").write_text(yaml.safe_dump(board), encoding="utf-8")
        library._cache.clear()
        raw = {"name": "t", "step_seconds": 0.001, "duration_seconds": 1,
               "instances": {n: {"domain": "firmware", "options": {"backend": "renode", "board": "demo", "port": "auto", "inline_bindings": [
                   {"signal": f"{n}.fan", "object": "sysbus.gpioPortA", "property": "gpio_state", "pin": 7, "direction": "output"},
                   {"signal": f"{n}.start", "object": "sysbus.gpioPortA", "property": "gpio", "pin": 0, "direction": "input"}]}} for n in nodes},
               "signals": {f"{n}.{s}": {"domain": "firmware", "initial": 0.0} for n in nodes for s in ("fan", "start")},
               "metadata": {**({"drc": drc_settings} if drc_settings else {}), **({"physical": physical} if physical else {})}, **project}
        path = tmp_path / "project.yaml"
        path.write_text(yaml.safe_dump(raw), encoding="utf-8")
        return load_graph(path)
    yield make
    library._cache.clear()


def rules(result):
    return {f["rule"] for f in result["findings"] if f["severity"] in ("error", "warning") and "waived" not in f}


def only(graph, rule):
    return [f for f in drc.run(graph)["findings"] if f["rule"] == rule]


# -- solids -----------------------------------------------------------------------------------------------------------

def test_solids_know_how_deep_and_how_far():
    a = box("a", (10, 10, 10))
    assert depth(a, box("b", (10, 10, 10), (9, 0, 0))) == pytest.approx(1)
    assert distance(a, box("b", (10, 10, 10), (12, 0, 0))) == pytest.approx(2)
    assert distance(a, box("b", (10, 10, 10), (13, 14, 0))) == pytest.approx(5)
    turned = box("b", (10, 10, 10)).moved(rotation((0, 0, 45)), (5 + math.sqrt(50) + 1, 0, 0))      # a corner towards the face
    assert distance(a, turned) == pytest.approx(1)
    assert depth(cylinder("c", (10, 10, 5)), cylinder("d", (10, 10, 5), (8, 0, 0))) == pytest.approx(2, abs=0.1)


# -- the built-in rules -----------------------------------------------------------------------------------------------

def test_a_clean_board_has_nothing_to_report(lab):
    result = drc.run(lab())
    assert result["ok"] and not rules(result), result["findings"]


@pytest.mark.parametrize("rule, change", [
    ("board.overlap", lambda b, p: p["fan"].update(at=[22, 24])),
    ("board.clearance", lambda b, p: p["alarm"].update(at=[58, 10]) or b["parts"].append({"id": "near", "kind": "led", "pin": "PC15", "at": [62.2, 10], "size": [4, 4]})),
    ("board.edge", lambda b, p: p["start"].update(at=[78, 25])),
    ("board.pin", lambda b, p: p["alarm"].update(pin="PC13")),
    ("board.screw", lambda b, p: b.update(drawing=[{"type": "hole", "x": 53, "y": 10, "r": 1.6}])),
    ("board.connector", lambda b, p: b["connectors"][0].update(pins={1: "start"})),
    ("board.file", lambda b, p: p["alarm"].update(pin="PZ9")),
    ("board.i2c", lambda b, p: b["parts"].extend({"id": n, "kind": "sensor", "chip": "LM75B", "pins": {"bus": "i2c1"}, "address": "0x48", "at": [x, 45], "size": [5, 4]} for n, x in (("s1", 50), ("s2", 60)))),
])
def test_each_fault_of_a_board_is_found_by_its_rule_alone(lab, rule, change):
    assert rules(drc.run(lab(change))) == {rule}


def test_nets_without_test_access_are_named(lab):
    assert any("Test access was not checked" in note for note in drc.run(lab())["notes"])
    board = lambda b, p: b.update(test_access=[{"net": "SWDIO", "kind": "debug", "by": []}, {"net": "GND", "kind": "supply", "by": ["TP1"]}],  # noqa: E731
                                  test_points=[{"id": "TP1", "net": "GND", "at": [1, 1], "size": 0.6}])
    found = only(lab(board), "board.access")
    assert {(f["severity"], f["text"].split(": ")[1].split(" (")[0]) for f in found} == {("info", "SWDIO"), ("warning", "test point TP1")}
    assert len(only(lab(board, drc_settings={"rules": {"board.access": {"kinds": "supply", "size_mm": 0.5}}}), "board.access")) == 0


def test_the_measured_numbers_are_right(lab):
    found = only(lab(lambda b, p: p["start"].update(at=[78, 25])), "board.edge")[0]
    assert found["measured"] == pytest.approx(-2.5) and found["severity"] == "error" and found["node"] == "panel"


def test_height_is_off_until_a_limit_is_wanted(lab):
    assert not only(lab(), "board.height")
    found = only(lab(drc_settings={"rules": {"board.height": {"severity": "error", "maximum_mm": 10}}}), "board.height")
    assert [f["part"] for f in found] == ["fan"]


def test_boards_and_bodies_collide_in_the_assembly(lab):
    apart = {"enclosure": {"size": [184, 64, 40], "wall": 2}, "bodies": {"one": {"at": [45, 30, 0]}, "two": {"at": [130, 30, 0]}}}
    assert not rules(drc.run(lab(nodes=("one", "two"), physical=apart)))
    together = copy.deepcopy(apart)
    together["bodies"]["two"]["at"][0] = 100
    assert rules(drc.run(lab(nodes=("one", "two"), physical=together))) == {"assembly.overlap"}
    lifted = copy.deepcopy(together)
    lifted["bodies"]["two"]["at"][2] = 19                    # over the tallest part
    assert rules(drc.run(lab(nodes=("one", "two"), physical=lifted))) == set()
    lifted["bodies"]["two"]["at"][2] = 25                    # and now into the lid
    assert rules(drc.run(lab(nodes=("one", "two"), physical=lifted))) == {"assembly.enclosure"}
    battery = copy.deepcopy(apart)
    battery["bodies"]["battery"] = {"shape": "box", "size": [20, 20, 10], "at": [87.6, 30, 0]}
    assert "assembly.overlap" in rules(drc.run(lab(nodes=("one", "two"), physical=battery)))
    del apart["bodies"]["two"]
    assert [f["node"] for f in only(lab(nodes=("one", "two"), physical=apart), "assembly.unplaced")] == ["two"]


def test_two_outputs_on_one_signal_and_what_a_fleet_really_writes(lab):
    twice = lab(nodes=("a", "b"), couplings=[{"source": "a.fan", "target": "b.start"}, {"source": "b.fan", "target": "b.start"}])
    assert rules(drc.run(twice)) == {"logic.drivers"}

    def fleet(signal):
        return {"nodes": [{"id": "f", "kind": "instance", "ports": [{"name": "x", "direction": "out", "signal": "guessed"}], "spec": {"options": {"backend": "gpu-ensemble", "outputs": {signal: {}}}}},
                          {"id": "m", "kind": "instance", "ports": [{"name": "y", "direction": "out", "signal": "guessed"}], "spec": {}}], "wires": [], "signals": {}}
    for graph, clash in ((fleet("mean"), False), (fleet("guessed"), True)):
        assert bool([i for i in wiring_issues(graph) if i["kind"] == "drivers"]) is clash
        assert bool(only(graph, "logic.drivers")) is clash


def test_a_value_beyond_the_range_of_an_input(lab):
    signals = {"a.fan": {"domain": "firmware", "initial": 0.0, "minimum": 0, "maximum": 5}, "b.start": {"domain": "firmware", "initial": 0.0, "minimum": 0, "maximum": 3.3},
               "a.start": {"domain": "firmware", "initial": 0.0}, "b.fan": {"domain": "firmware", "initial": 0.0}}
    wire = {"source": "a.fan", "target": "b.start"}
    assert rules(drc.run(lab(nodes=("a", "b"), signals=signals, couplings=[wire]))) == {"logic.range"}
    for fitted in ({"transform": {"type": "affine", "gain": 0.6}}, {"gain": 0.6}, {"gain": "@divider"}, {"maximum": 3.3}):
        assert not rules(drc.run(lab(nodes=("a", "b"), signals=signals, parameters={"divider": 0.6}, couplings=[{**wire, **fitted}])))


def test_a_parameter_of_the_project_may_feed_a_firmware_input():
    """examples/mechatronics/mujoco-arm-firmware.yaml writes its gains into the firmware: the Lab called them unknown signals."""
    from pathlib import Path
    graph = load_graph(Path(__file__).parents[2] / "examples/mechatronics/mujoco-arm-firmware.yaml")
    assert not only(graph, "logic.project") and not any("firmware.k" in f["text"] for f in only(graph, "logic.undriven"))


def test_a_light_curtain_writes_its_signals():
    from pathlib import Path
    texts = [f["text"] for f in only(load_graph(Path(__file__).parents[2] / "examples/mechatronics/spect-body-contour.yaml"), "logic.undriven")]
    assert len(texts) == 1 and "gantry.orbit_speed" in texts[0]              # set by hand in the Lab; the curtain's own are written by MuJoCo


def test_the_check_runs_without_the_photo_packages():
    import subprocess, sys
    code = ("import sys; sys.modules['PIL'] = sys.modules['scipy'] = None\n"
            "from embeddyn.mechatronics import drc\n"
            "print(sorted(drc.run({'nodes': [], 'edges': []})))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-600:]


def test_a_mechanism_that_starts_inside_itself(lab, tmp_path):
    pytest.importorskip("mujoco")
    (tmp_path / "m.xml").write_text('<mujoco><worldbody><geom name="post" type="box" size=".01 .01 .1"/><body name="arm" pos=".015 0 0"><freejoint/>'
                                    '<geom name="bar" type="box" size=".01 .01 .1"/></body></worldbody></mujoco>', encoding="utf-8")
    graph = lab()
    graph["nodes"].append({"id": "mech", "kind": "instance", "ports": [], "spec": {"model": "m.xml", "options": {"backend": "mujoco"}}})
    found = only(graph, "mechanism.overlap")
    assert len(found) == 1 and found[0]["measured"] == pytest.approx(5, abs=0.01)


def test_a_mechanism_is_checked_where_the_project_starts_it(lab, tmp_path):
    """The SPECT example's heads are in the patient at joint position 0, but the project starts them 0.35 m out."""
    pytest.importorskip("mujoco")
    (tmp_path / "m.xml").write_text('<mujoco><worldbody><geom name="post" type="box" size=".01 .01 .1"/><body name="arm"><joint name="out" type="slide" axis="1 0 0"/>'
                                    '<geom name="bar" type="box" size=".01 .01 .1"/></body></worldbody></mujoco>', encoding="utf-8")

    def measured(at):
        graph = lab()
        graph["nodes"].append({"id": "mech", "kind": "instance", "ports": [], "spec": {"model": "m.xml", "options": {"backend": "mujoco", "initial": {"qpos:out": at}}}})
        return [f["measured"] for f in only(graph, "mechanism.overlap")]
    assert measured(0.05) == [] and measured(0.015) == [pytest.approx(5, abs=0.01)]


@pytest.mark.parametrize("name", ["mujoco-arm", "mujoco-arm-firmware", "spect-body-contour"])
def test_the_mujoco_examples_start_clear(name):
    pytest.importorskip("mujoco")
    from pathlib import Path
    assert only(load_graph(Path(__file__).parents[2] / f"examples/mechatronics/{name}.yaml"), "mechanism.overlap") == []


# -- settings ---------------------------------------------------------------------------------------------------------

def test_the_layers_go_over_each_other(lab, tmp_path):
    drc.save_defaults({"rules": {"board.clearance": {"clearance_mm": 1, "severity": "error"}, "board.screw": {"severity": "off"}}, "before_run": "warn"})
    (tmp_path / "company.yaml").write_text("rules: {board.clearance: {clearance_mm: 2}}\nwaivers: {some.key: agreed}\n", encoding="utf-8")
    now = drc.settings(lab(drc_settings={"extends": "company.yaml", "rules": {"board.edge": "off"}, "before_run": "block"}))
    assert now["rules"]["board.clearance"] == {"severity": "error", "clearance_mm": 2, "except": "", "from": "company.yaml"}
    assert now["rules"]["board.screw"]["severity"] == now["rules"]["board.edge"]["severity"] == "off"
    assert now["before_run"] == "block" and now["waivers"] == {"some.key": "agreed"}


@pytest.mark.parametrize("settings, says", [
    ({"rules": {"board.clearence": "off"}}, "no rule 'board.clearence'"),
    ({"rules": {"board.clearance": {"clearance": 1}}}, "no setting 'clearance'"),
    ({"rules": {"board.clearance": {"clearance_mm": "wide"}}}, "is a number"),
    ({"rules": {"board.clearance": {"clearance_mm": float("nan")}}}, "0 or more"),
    ({"rules": {"board.clearance": "fatal"}}, "severity is one of"),
    ({"waivers": {"k": " "}}, "needs a reason"), ({"rule": {}}, "unknown setting rule"), ({"extends": "gone.yaml"}, "not there"),
    ({"custom": [{"id": "x", "type": "forbid"}]}, "from is missing"), ({"custom": [{"id": "board.edge", "type": "name", "pattern": "a"}]}, "built-in rule"),
    ({"custom": [{"id": "x", "type": "name", "pattern": "("}]}, "pattern"), ({"custom": [{"id": "x", "type": "range", "signal": "a"}]}, "minimum, a maximum or both"),
])
def test_a_mistyped_setting_is_an_error_and_never_ignored(lab, settings, says):
    with pytest.raises(ValueError, match=says):
        drc.run(lab(drc_settings=settings))


def test_a_waiver_counts_no_more_but_stays_visible_and_an_old_one_is_named(lab):
    def fault(b, p):
        p["alarm"].update(pin="PC13")
    key = only(lab(fault), "board.pin")[0]["key"]
    result = drc.run(lab(fault, {"waivers": {key: "both show the same", "gone|x": "old"}}))
    assert result["ok"] and result["counts"]["waived"] == 1 and result["unused"] == ["gone|x"]
    assert [f["waived"] for f in result["findings"] if f["key"] == key] == ["both show the same"]


def test_a_rule_that_breaks_says_so_and_cannot_be_waived(lab):
    result = drc.run(lab(physical={"bodies": {"panel": {"at": "here"}}}, drc_settings={"waivers": {"assembly.overlap|could-not-run": "never mind"}}))
    assert not result["ok"] and any("could not run" in f["text"] and f["rule"] == "assembly.overlap" and "waived" not in f for f in result["findings"])


# -- the user's own rules ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rule, texts", [
    ({"type": "forbid", "from": "one.*", "to": "*.start"}, ["one.fan is wired to two.start"]),
    ({"type": "forbid", "from": "*.start", "to": "one.fan"}, ["wired"]),                 # either way round
    ({"type": "forbid", "from": "two.fan"}, []),
    ({"type": "require", "from": "*.fan"}, ["two.fan is not wired"]),
    ({"type": "require", "from": "one.fan", "to": "one.*"}, ["not wired to one.*"]),
    ({"type": "count", "from": "one.fan", "minimum": 2}, ["has 1 wire"]),
    ({"type": "count", "from": "*", "maximum": 1}, []),
    ({"type": "range", "signal": "one.fan", "minimum": 0.5}, ["at least 0.5"]),
    ({"type": "name", "pattern": "(one|two)\\.[a-z]+"}, []),
    ({"type": "name", "of": "node", "pattern": "one"}, ["two does not fit"]),
    ({"type": "clearance", "a": "run", "b": "fan", "minimum_mm": 20}, ["mm apart"]),
    ({"type": "clearance", "a": "run", "b": "fan", "minimum_mm": 0.5}, []),
    ({"type": "keepout", "board": "demo", "x": 60, "y": 15, "width": 20, "height": 20}, ["start is in it"]),
    ({"type": "keepout", "board": "demo", "x": 60, "y": 15, "width": 20, "height": 20, "except": "start"}, []),
    ({"type": "height", "parts": "demo/fan", "maximum_mm": 5}, ["fan is"]),
])
def test_own_rules(lab, rule, texts):
    graph = lab(nodes=("one", "two"), couplings=[{"source": "one.fan", "target": "two.start"}], drc_settings={"custom": [{"id": "mine", "title": "Mine", "severity": "error", **rule}]})
    found = only(graph, "mine")
    assert len(found) == len(texts), found
    assert all(text in f["text"] and f["severity"] == "error" for text, f in zip(texts, found))


def test_every_kind_of_own_rule_is_described_for_the_editor():
    described = drc.describe()
    assert {t["id"] for t in described["types"]} == {"forbid", "require", "count", "range", "name", "clearance", "keepout", "height"}
    assert all(r["text"] and r["title"] for r in described["rules"])


# -- command line and Lab ---------------------------------------------------------------------------------------------

def test_the_command_line(lab, tmp_path):
    from embeddyn.mechatronics.cli import mechatronics_app
    run = CliRunner()
    lab()
    assert run.invoke(mechatronics_app, ["drc", str(tmp_path / "project.yaml")]).exit_code == 0
    lab(lambda b, p: b["connectors"][0].update(pins={1: "start"}))
    assert run.invoke(mechatronics_app, ["drc", str(tmp_path / "project.yaml")]).exit_code == 0
    strict = run.invoke(mechatronics_app, ["drc", str(tmp_path / "project.yaml"), "--fail-on", "warning", "--json"])
    assert strict.exit_code == 1 and json.loads(strict.stdout)["counts"]["warning"] == 1
    lab(drc_settings={"rules": {"nope": "off"}})
    assert run.invoke(mechatronics_app, ["drc", str(tmp_path / "project.yaml")]).exit_code == 2


def test_the_lab_routes(lab):
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(name, body):
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/{name}", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(request) as answer:
            return json.load(answer)
    try:
        graph = lab(nodes=("one", "two"), drc_settings={"rules": {"board.clearance": {"clearance_mm": 1}}, "custom": [{"id": "mine", "type": "forbid", "from": "one.*"}], "waivers": {"k": "r"}})
        assert post("drc", {"graph": graph})["counts"]["error"] == 0
        assert post("drc", {"graph": graph, "gate": True}) == {"before_run": "off", "ok": True}
        info = post("drc_settings", {"graph": graph})
        assert info["settings"]["rules"]["board.clearance"]["clearance_mm"] == 1 and info["below"]["rules"]["board.clearance"]["clearance_mm"] == 0.25
        placed = post("drc_placement", {"graph": graph, "arrange": True})
        assert set(placed["added"]) == {"one", "two"}
        graph["extra"]["metadata"]["physical"] = {"bodies": placed["added"]}
        assert not rules(post("drc", {"graph": graph})) and len(post("drc_placement", {"graph": graph})["views"]) == 2
        post("drc_defaults", {"graph": graph})
        kept = yaml.safe_load(drc.defaults_file().read_text(encoding="utf-8"))
        assert kept["rules"] == {"board.clearance": {"clearance_mm": 1.0}} and kept["custom"][0]["from"] == "one.*" and "waivers" not in kept
    finally:
        server.shutdown()
        server.lab_state.stop_all()
        server.server_close()
