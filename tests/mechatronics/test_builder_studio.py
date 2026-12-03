"""The Lab's component builder and the Studio workspaces' API (moved from the Local Studio into the Lab)."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
import uuid

import pytest

from embeddyn.mechatronics.gui import builder


@pytest.fixture
def folders(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    return tmp_path


def test_every_template_simulates():
    for spec in builder.TEMPLATES:
        result = builder.simulate(spec, {p["name"]: 1.0 for p in spec["inputs"]}, 0.2)
        assert set(result["outputs"]) == {p["name"] for p in spec["outputs"]}
        assert len(result["time"]) > 10


def test_first_order_lag_settles_to_its_input():
    lag = next(t for t in builder.TEMPLATES if t["id"] == "first_order_lag")
    result = builder.simulate(lag, {"u": 2.0}, duration=0.5)     # tau = 50 ms: 10 time constants
    assert result["outputs"]["y"][-1] == pytest.approx(2.0, rel=1e-3)


def test_dc_motor_reaches_the_steady_state_speed():
    motor = next(t for t in builder.TEMPLATES if t["id"] == "dc_motor")
    result = builder.simulate(motor, {"voltage": 12.0, "load_torque": 0.0}, duration=0.5)
    kt, r, b = 0.01, 2.0, 1e-6
    assert result["outputs"]["speed"][-1] == pytest.approx(kt * 12.0 / (kt * kt + r * b), rel=1e-3)


@pytest.mark.parametrize("expression", ["__import__('os')", "open('x')", "x.__class__", "[1, 2]", "'text'",
                                        "lambda: 1", "unknown + 1", "f(x=1)"])
def test_unsafe_or_unknown_expressions_are_refused(expression):
    with pytest.raises(builder.BuilderError):
        builder.check_expression(expression, {"x"}, "test")


def test_spec_errors_name_the_problem():
    spec = json.loads(json.dumps(builder.TEMPLATES[1]))
    spec["outputs"].append({"name": "y", "unit": ""})
    with pytest.raises(builder.BuilderError, match="used twice"):
        builder.normalize(spec)
    spec = json.loads(json.dumps(builder.TEMPLATES[1]))
    spec["equations"] = {}
    with pytest.raises(builder.BuilderError, match="needs an equation"):
        builder.normalize(spec)


def test_saved_parts_join_the_library_and_instantiate(folders):
    from embeddyn.mechatronics.gui.parts import instantiate_part, part_library
    builder.save(builder.TEMPLATES[3])
    parts = {p["id"]: p for p in part_library()}
    part = parts["user_dc_motor"]
    assert part["category"] == "My parts" and part["kind"] == "instance"
    assert {p["name"]: p["unit"] for p in part["ports"]}["speed"] == "rad/s"
    node = instantiate_part("user_dc_motor", "m1", folders, {})
    assert {"m1.speed", "m1.current", "m1.angle"} <= set(node["signals"])
    assert builder.delete("dc_motor") and "user_dc_motor" not in {p["id"] for p in part_library()}


def test_catalog_components_seed_a_part():
    spec = builder.from_catalog({"id": "c1", "model": "BME280", "vendor": "Bosch", "kind": "sensor", "bus": "i2c+spi"})
    assert spec["bus_pins"] == ["SDA", "SCL", "SCK", "MOSI", "MISO", "CS"]
    del spec["bus_pins"]
    assert builder.simulate(spec, {"quantity": 3.0}, 0.01)["outputs"]["reading"][-1] == pytest.approx(3.0)


@pytest.fixture
def lab(folders):
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _call(base, path, data=None, method=None, content_type="application/json", headers=None):
    request = urllib.request.Request(base + path, data=data, method=method,
                                     headers={**({"Content-Type": content_type} if data is not None else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def test_studio_api_in_the_lab(lab):
    status, health = _call(lab, "/api/studio/health")
    assert status == 200 and health["catalog"]["total"] > 0
    status, components = _call(lab, "/api/studio/components?query=BME280&limit=5")
    assert status == 200 and any(c["model"] == "BME280" for c in components)
    boundary = "----" + uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fw.bin"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + bytes(range(256)) + f"\r\n--{boundary}--\r\n".encode()
    status, asset = _call(lab, "/api/studio/assets", body, "POST", f"multipart/form-data; boundary={boundary}")
    assert status == 200 and asset["size"] == 256 and asset["name"] == "fw.bin"
    status, analysis = _call(lab, "/api/studio/firmware/analyze", json.dumps({"asset_id": asset["id"]}).encode(), "POST")
    assert status == 200 and analysis["report"]["size"] == 256
    status, seed = _call(lab, "/api/studio/rf/patch/seed", json.dumps(
        {"target_frequency_hz": 2.4e9, "dielectric_constant": 4.4, "substrate_thickness_m": 0.0016}).encode(), "POST")
    assert status == 200 and seed["patch_length_m"] > 0
    status, error = _call(lab, "/api/studio/rf/patch/seed", json.dumps({"target_frequency_hz": -1}).encode(), "POST")
    assert status == 422 and "target_frequency_hz" in error["detail"]
    assert _call(lab, "/api/studio/nothing")[0] == 404
    status, _ = _call(lab, "/api/studio/projects", json.dumps({"name": "x", "graph": {}}).encode(), "POST",
                      headers={"Origin": "http://evil.example"})
    assert status == 403


def test_builder_api_in_the_lab(lab):
    status, info = _call(lab, "/api/builder")
    assert status == 200 and len(info["templates"]) >= 5
    bad = json.loads(json.dumps(builder.TEMPLATES[1]))
    bad["equations"] = {"y": "open('/etc/passwd')"}
    status, error = _call(lab, "/api/builder/test", json.dumps({"spec": bad}).encode(), "POST")
    assert status == 400 and "unknown function" in error["error"]
    status, saved = _call(lab, "/api/builder/save", json.dumps({"spec": builder.TEMPLATES[4]}).encode(), "POST")
    assert status == 200 and "user_thermal_mass" in {p["id"] for p in saved["parts"]}
