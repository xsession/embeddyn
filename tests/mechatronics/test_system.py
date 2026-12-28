"""System files (blocks, repeat, connect) compiled to flat projects, and the P0 pieces of the system workbench:
the part registry, problem details errors and the tool manifests (docs/SYSTEM_WORKBENCH.md)."""
from __future__ import annotations

import inspect
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics.system import SystemError_, flatten, load_flat, tree

ROOT = Path(__file__).resolve().parents[2]
CT = ROOT / "examples" / "mechatronics" / "ct-scanner"

SENSOR = {
    "block": "sensor",
    "params": {"limit": 50.0, "unit": "degC"},
    "ports": {"value": "value", "alarm": "alarm"},
    "signals": {"value": {"unit": "${unit}", "initial": 0.0}, "alarm": {"initial": 0.0}},
    "instances": {"probe": {"domain": "firmware", "model": "pkg.mod:Probe",
                            "options": {"parameters": {"limit": "${limit}"},
                                        "outputs": {"value": "value", "alarm": "alarm"},
                                        "events": {"tx": "/bus.tx"}}}},
    "metrics": {"peak": {"type": "stats", "signal": "value"}},
}


def _write(folder: Path, name: str, data: dict) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_blocks_get_local_names_prefixed_and_globals_kept(tmp_path):
    _write(tmp_path, "blocks/sensor.yaml", SENSOR)
    flat = flatten({"system": "demo", "params": {"n": 3},
                    "contains": {"ring": {"use": "blocks/sensor.yaml", "repeat": "${n}", "with": {"limit": "${40 + i}"}}},
                    "signals": {"bus.tx": {"initial": 0.0}}}, tmp_path / "demo.yaml")
    assert list(flat["instances"]) == ["ring0_probe", "ring1_probe", "ring2_probe"]
    probe = flat["instances"]["ring2_probe"]
    assert probe["options"]["parameters"] == {"limit": 42}                        # typed, not "42"
    assert probe["options"]["outputs"] == {"value": "ring2.value", "alarm": "ring2.alarm"}
    assert probe["options"]["events"] == {"tx": "bus.tx"}                         # "/bus.tx" is global
    assert flat["signals"]["ring1.value"] == {"unit": "degC", "initial": 0.0}
    assert flat["metrics"]["ring0_peak"] == {"type": "stats", "signal": "ring0.value"}
    assert flat["metadata"]["system"]["instances"]["ring1_probe"] == "ring1"
    assert flat["schema_version"] == 2


def test_connect_makes_ports_one_signal(tmp_path):
    _write(tmp_path, "sensor.yaml", SENSOR)
    flat = flatten({"system": "demo", "use": {"a": "sensor.yaml", "b": "sensor.yaml"},
                    "signals": {"alarm_any": {"initial": 0.0}},
                    "connect": [["a.alarm", "b.alarm", "alarm_any"]],
                    "couplings": [{"source": "a.value", "target": "b.value"}]}, tmp_path / "demo.yaml")
    assert flat["instances"]["a_probe"]["options"]["outputs"]["alarm"] == "alarm_any"
    assert flat["instances"]["b_probe"]["options"]["outputs"]["alarm"] == "alarm_any"
    assert "a.alarm" not in flat["signals"] and "alarm_any" in flat["signals"]
    assert flat["couplings"] == [{"source": "a.value", "target": "b.value"}]
    assert flat["metadata"]["system"]["connected"] == {"a.alarm": "alarm_any", "b.alarm": "alarm_any"}


def test_inline_blocks_formats_and_repeated_instances(tmp_path):
    flat = flatten({"system": "demo", "contains": {"axis": {"block": {
        "block": "axis", "params": {"count": 2},
        "instances": {"node${k + 3:03d}": {"repeat": {"count": "${count}", "var": "k"}, "domain": "firmware",
                                           "model": "m:N", "options": {"parameters": {"ids": "${list(range(k, k + 2))}"}}}}}}}},
        tmp_path / "demo.yaml")
    assert flat["instances"]["axis_node004"]["options"]["parameters"]["ids"] == [1, 2]
    assert list(flat["instances"]) == ["axis_node003", "axis_node004"]


@pytest.mark.parametrize("raw, message", [
    ({"system": "x", "use": {"a": "missing.yaml"}}, "not found"),
    ({"system": "x", "use": {"a": "sensor.yaml"}, "connect": [["a.nothing", "b"]]}, "has no port"),
    ({"system": "x", "use": {"a": "sensor.yaml"}, "connect": [["z.value", "b"]]}, "names no element"),
    ({"system": "x", "contains": {"a": {"use": "sensor.yaml", "with": {"colour": 1}}}}, "does not declare"),
    ({"system": "x", "contains": {"a": {"use": "sensor.yaml", "with": {"limit": "${__import__('os')}"}}}}, "not allowed"),
    ({"system": "x", "contains": {"a": {"use": "sensor.yaml", "with": {"limit": "${nope}"}}}}, "not a param"),
    ({"system": "x", "instances": {"a_probe": {"domain": "firmware", "model": "m:N"}}, "use": {"a": "sensor.yaml"}},
     "also made by"),
    ({"system": "x", "use": {"a": "self.yaml"}}, "cannot contain itself"),
])
def test_mistakes_are_named(tmp_path, raw, message):
    _write(tmp_path, "sensor.yaml", SENSOR)
    _write(tmp_path, "self.yaml", {"block": "loop", "use": {"again": "self.yaml"}})
    with pytest.raises(SystemError_, match=message):
        flatten(raw, tmp_path / "demo.yaml")


def test_ct_scanner_system_is_the_generated_project_with_hierarchical_names():
    sys.path.insert(0, str(CT))
    try:
        import generate
    finally:
        sys.path.remove(str(CT))
    flat = load_flat(CT / "ct-scanner.yaml")
    old = generate.project(len(generate.AXES), 6, 2.0, 5.0e-4)

    def rename(text):
        for axis, *_ in generate.AXES:
            text = text.replace(f'"{axis}_can', f'"{axis}.can').replace(f'"{axis}_sensor', f'"{axis}.sensor')
        return text

    def normal(value):
        return json.loads(json.dumps(value, sort_keys=True))

    expected = normal(json.loads(rename(json.dumps(old))))
    # instance names stay flat (rotation_sensor003), only signal and topic names become hierarchical
    expected["instances"] = {k.replace(".", "_"): v for k, v in expected["instances"].items()}
    expected["metrics"] = {k.replace(".", "_"): v for k, v in expected["metrics"].items()}
    for key in ("instances", "signals", "metrics", "step_seconds", "duration_seconds"):
        assert normal(flat[key]) == expected[key], key
    shape = tree(flat)
    assert [c["name"] for c in shape["children"]] == [a[0] for a in generate.AXES]      # file order
    assert shape["total"] == 70 and shape["children"][0]["total"] == 10


def test_system_files_load_as_projects_and_as_lab_graphs():
    from embeddyn.mechatronics.gui.document import load_graph
    from embeddyn.mechatronics.model import MechatronicProject
    project = MechatronicProject.load(CT / "ct-scanner.yaml")
    project.validate()
    assert len(project.instances) == 70 and "rotation.can.frames" in project.signals
    graph = load_graph(CT / "ct-scanner.yaml")
    assert graph["system"]["instances"] == 70 and graph["system"]["tree"]["children"][0]["name"] == "rotation"


# -- P0: the part registry ------------------------------------------------------------------------------------------
def test_identity_registry_resolves_names_boards_and_packages():
    from embeddyn.mechatronics import identity
    assert identity.key("STM32-L476RG") == identity.key("stm32l476rg") == "stm32l476rg"
    assert identity.canonical("nucleo_l476rg") == "stm32l476rg"                 # a dev board id -> its MCU
    assert identity.canonical("devboard_nucleo_l476rg") == "stm32l476rg"
    assert identity.canonical("R5F100LEA (RL78/G13)") == "r5f100lea"
    part = identity.parse("STM32L476RG")
    assert (part.family, part.base, part.pins) == ("stm32", "stm32l476", 64)
    packages = ["stm32l476_lqfp100", "stm32l476_lqfp64", "rpi_pico", "nrf52840_qfn48"]
    assert identity.rank("nucleo_l476rg", packages) == ["stm32l476_lqfp64", "stm32l476_lqfp100"]
    assert identity.rank("RP2040", packages) == ["rpi_pico"]
    identity.add_alias("my-sensor-board", "nRF52840")
    assert identity.rank("my-sensor-board", packages) == ["nrf52840_qfn48"]


def test_smd_decoder_and_pins_share_one_pin_letter_table():
    from embeddyn.mechatronics import identity
    from embeddyn.mechatronics.gui import pins  # noqa: F401 - imports the registry
    import importlib
    decode = importlib.import_module("embeddyn.mechatronics.smd.decode")
    assert decode.STM32_PINS is identity.STM32_PINS


# -- P0: tool manifests and problem details --------------------------------------------------------------------------
def test_tool_manifests_match_their_classes():
    import importlib
    from embeddyn.mechatronics.gui.tools import MANIFESTS
    assert [m.id for m in MANIFESTS] == ["pins", "hdl", "harness", "uidesign", "probe", "loader", "bench", "computer"]
    for manifest in MANIFESTS:
        module, name = manifest.module.split(":")
        cls = getattr(importlib.import_module(module), name)
        assert inspect.signature(cls.start).parameters["timeout"].default == manifest.start_timeout, manifest.id


def test_problem_shapes():
    from embeddyn.problems import as_problem, problem
    assert problem(404, "gone") == {"type": "about:blank", "title": "Not Found", "status": 404, "detail": "gone",
                                    "error": "gone"}
    assert as_problem({"detail": "x", "where": 1}, 400)["where"] == 1
    listed = problem(422, [{"loc": ["body", "rate"], "msg": "too low"}])
    assert listed["detail"] == "rate: too low"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _call(base, path, body=None):
    request = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.headers.get("Content-Type"), json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type"), json.loads(error.read() or b"null")


def test_lab_answers_problems_lists_tools_and_keeps_system_files(lab, tmp_path):
    status, kind, body = _call(lab, "/api/nothing-here")
    assert status == 404 and kind == "application/problem+json"
    assert body["status"] == 404 and body["title"] == "Not Found" and body["detail"] == body["error"]
    status, kind, body = _call(lab, "/api/studio/rf/patch/seed", {"target_frequency_hz": -1})
    assert status == 422 and kind == "application/problem+json" and "target_frequency_hz" in body["detail"]

    status, _, body = _call(lab, "/api/v1/tools")
    assert status == 200 and {t["id"] for t in body["tools"]} >= {"pins", "probe"}
    assert all("status" in t and t["api"]["start"].startswith("POST /api/") for t in body["tools"])
    assert _call(lab, "/api/v1/tools/nothing")[0] == 404

    _write(tmp_path / "sys", "sensor.yaml", SENSOR)
    source = _write(tmp_path / "sys", "demo.yaml", {"system": "demo", "use": {"a": "sensor.yaml"},
                                                   "signals": {"bus.tx": {"initial": 0.0}}})
    status, _, graph = _call(lab, "/api/open", {"path": str(source)})
    assert status == 200 and graph["system"]["tree"]["children"][0]["name"] == "a"
    status, _, body = _call(lab, "/api/save", {"graph": graph, "path": str(source)})
    assert status == 400 and "system file" in body["detail"]
    assert "system" in yaml.safe_load(source.read_text())                     # untouched
    status, _, saved = _call(lab, "/api/save", {"graph": graph, "path": str(tmp_path / "sys" / "flat.yaml")})
    assert status == 200
    flat = yaml.safe_load((tmp_path / "sys" / "flat.yaml").read_text())
    assert "system" not in flat and "a_probe" in flat["instances"]
    assert flat["metadata"]["compiled_from"] == str(source.resolve())
