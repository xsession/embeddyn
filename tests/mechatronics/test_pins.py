"""The Lab's Pins workspace: finding the pin configurator, its modules, board matching and the /api/pins endpoints."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest

from embeddyn.mechatronics.gui import pins

PACKAGES = ["mspm0g3507_48qfp", "nrf52840_qfn48", "rpi_pico", "stm32f103_lqfp48", "stm32l476_lqfp100",
            "stm32l476_lqfp64"]


def test_board_matches_rank_the_package_of_the_part_number_first():
    matches = pins.board_matches(["STM32L476RG", "nRF52840", "RP2040", "MSPM0G3507", "ATmega328P"], PACKAGES)
    assert matches["STM32L476RG"] == ["stm32l476_lqfp64", "stm32l476_lqfp100"]       # R = 64 pins
    assert pins.board_matches(["STM32L476VG"], PACKAGES)["STM32L476VG"][0] == "stm32l476_lqfp100"
    assert matches["nRF52840"] == ["nrf52840_qfn48"]
    assert matches["RP2040"] == ["rpi_pico"]
    assert matches["MSPM0G3507"] == ["mspm0g3507_48qfp"]
    assert matches["ATmega328P"] == []


def test_home_and_python_follow_the_environment(tmp_path, monkeypatch):
    (tmp_path / "server.py").write_text("")
    (tmp_path / "run.py").write_text("")
    monkeypatch.setenv("PIN_CONFIGURATOR_HOME", str(tmp_path))
    monkeypatch.setenv("PIN_CONFIGURATOR_PYTHON", "/opt/py/bin/python3")
    assert pins.home() == tmp_path.resolve()
    assert pins.python() == "/opt/py/bin/python3"


def test_missing_modules_are_reported():
    missing = pins.missing_modules(sys.executable)
    expected = [m for m in pins.REQUIRED_MODULES if importlib.util.find_spec(m) is None]
    assert missing == expected
    assert pins.missing_modules("/nonexistent/python")[0].startswith("python (")


def test_module_check_does_not_inherit_stdin(monkeypatch):
    calls = []

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))

        class Done:
            stdout = ""

        return Done()

    monkeypatch.setattr(pins.subprocess, "run", fake_run)
    assert pins.missing_modules("python") == []
    assert calls[0][1]["stdin"] is subprocess.DEVNULL


def test_start_refuses_without_the_modules(tmp_path, monkeypatch):
    (tmp_path / "server.py").write_text("")
    (tmp_path / "run.py").write_text("")
    monkeypatch.setenv("PIN_CONFIGURATOR_HOME", str(tmp_path))
    monkeypatch.setattr(pins, "missing_modules", lambda interpreter=None: ["flask"])
    configurator = pins.PinConfigurator()
    with pytest.raises(RuntimeError, match="flask"):
        configurator.start()
    status = configurator.status()
    assert status["available"] and status["missing"] == ["flask"] and not status["running"] and status["url"] is None


def test_start_and_stop_a_server(tmp_path, monkeypatch):
    """A stand-in run.py that serves /api/boards: the Lab starts it on a free port, waits for it and stops it."""
    (tmp_path / "server.py").write_text("")
    (tmp_path / "run.py").write_text(
        "import argparse, json, http.server, socketserver\n"
        "a = argparse.ArgumentParser(); a.add_argument('--host'); a.add_argument('--port', type=int)\n"
        "o = a.parse_args()\n"
        "class H(http.server.BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        body = json.dumps([{'id': 'rpi_pico', 'name': 'rp2040'}]).encode()\n"
        "        self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers()\n"
        "        self.wfile.write(body)\n"
        "print('serving', flush=True)\n"
        "socketserver.TCPServer((o.host, o.port), H).serve_forever()\n")
    monkeypatch.setenv("PIN_CONFIGURATOR_HOME", str(tmp_path))
    monkeypatch.setattr(pins, "missing_modules", lambda interpreter=None: [])
    configurator = pins.PinConfigurator()
    try:
        status = configurator.start(timeout=20)
        assert status["running"] and status["url"].startswith("http://127.0.0.1:")
        assert configurator.boards() == [{"id": "rpi_pico", "name": "rp2040"}]
        assert configurator.start()["url"] == status["url"]           # already running: the same process
    finally:
        assert configurator.stop()
    assert not configurator.running() and configurator.status()["url"] is None


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _call(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def test_pins_api_in_the_lab(lab, monkeypatch):
    monkeypatch.setattr(pins, "missing_modules", lambda interpreter=None: ["pdfplumber"])
    status, info = _call(lab, "/api/pins?refresh=1")
    assert status == 200 and info["missing"] == ["pdfplumber"] and not info["running"]
    if info["available"]:
        status, error = _call(lab, "/api/pins/start", {})
        assert status == 400 and "pdfplumber" in error["error"]
    status, match = _call(lab, "/api/pins/match", {"parts": ["devboard_nucleo_l476rg", "led"]})
    assert status == 200 and match["matches"] == {"STM32L476RG": []}           # not running: no packages yet
    status, stopped = _call(lab, "/api/pins/stop", {})
    assert status == 200 and stopped["stopped"] is False


@pytest.mark.skipif(sys.platform == "win32", reason="a shell-script stand-in for openFPGALoader")
def test_fpga_bring_up_gets_the_loader_the_lab_finds(tmp_path, monkeypatch):
    """The FPGA bring-up page runs openFPGALoader from the path: the Lab appends the folder of the one it finds."""
    suite = tmp_path / "suite"
    (suite / "bin").mkdir(parents=True)
    loader = suite / "bin" / "openFPGALoader"
    loader.write_text("#!/bin/sh\necho 'openFPGALoader v0.13.1'\n")
    loader.chmod(0o755)
    monkeypatch.setenv("OSS_CAD_SUITE_ROOT", str(suite))
    monkeypatch.delenv("OPENFPGALOADER_EXECUTABLE", raising=False)
    plain = str(tmp_path / "empty")
    path = pins.tool_path(plain)
    assert path.split(os.pathsep) == [plain, str(suite / "bin")]           # appended: the computer's tools stay first
    (tmp_path / "own").mkdir()
    own = tmp_path / "own" / "openFPGALoader"
    own.write_text("#!/bin/sh\n")
    own.chmod(0o755)
    assert pins.tool_path(str(tmp_path / "own")) == str(tmp_path / "own")  # one on the path already: unchanged
