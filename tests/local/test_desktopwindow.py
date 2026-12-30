"""The Lab's window: Electron from its makers with the program of packaging/electron, without Node.js."""
from __future__ import annotations

import hashlib
import json
import zipfile

import pytest

from embeddyn import desktopwindow, services


@pytest.fixture
def electron(tmp_path, monkeypatch):
    """A release with an Electron of a few bytes; ``electron["sum"]`` is the SHA-256 that its list gives."""
    made = tmp_path / "electron.zip"
    with zipfile.ZipFile(made, "w") as z:
        z.writestr("electron.exe" if desktopwindow.WINDOWS else "electron", "MZ")
        z.writestr("resources/default_app.asar", "x")
    release = {"sum": hashlib.sha256(made.read_bytes()).hexdigest(), "fetched": 0}

    def fetch(url, target, progress):
        if url.endswith("SHASUMS256.txt"):
            target.write_text(f"{'0' * 64} *other.zip\n{release['sum']} *{desktopwindow.archive_name()}\n")
        else:
            release["fetched"] += 1
            target.write_bytes(made.read_bytes())
    monkeypatch.setattr(services, "_fetch", fetch)
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    return release


def test_the_window_beside_a_finished_program(electron, tmp_path):
    (tmp_path / "embeddyn" / "desktop" / "old").mkdir(parents=True)
    program = desktopwindow.place(tmp_path / "embeddyn" / "desktop", lambda _: None)
    app = program.parent / "resources" / "app"
    assert program.name == desktopwindow.START and program.is_file() and (program.parent / desktopwindow.PROGRAM).is_file()
    assert sorted(p.name for p in app.iterdir()) == sorted([*desktopwindow.FILES, desktopwindow.ICON.name])
    assert not (program.parent / "old").exists() and not (program.parent / "resources" / "default_app.asar").exists()
    assert [p.name for p in (tmp_path / "embeddyn").iterdir()] == ["desktop"]


def test_an_archive_that_is_not_the_published_one_is_refused(electron, tmp_path):
    electron["sum"] = "1" * 64
    with pytest.raises(desktopwindow.WindowProblem, match="not the published one"):
        desktopwindow.place(tmp_path / "desktop", lambda _: None)
    assert not (tmp_path / "desktop").exists()


def test_a_checkouts_window_knows_its_python_and_is_fetched_once(electron, tmp_path):
    import sys
    program = desktopwindow.for_checkout(lambda _: None)
    app = program.parent / "resources" / "app"
    (app / "main.cjs").write_text("old")
    assert desktopwindow.for_checkout(lambda _: None) == program and electron["fetched"] == 1
    assert (app / "main.cjs").read_text(encoding="utf-8") == (desktopwindow.APP / "main.cjs").read_text(encoding="utf-8")
    assert json.loads((app / "python.json").read_text())["python"] == sys.executable
    assert "python.json" in (desktopwindow.APP / "main.cjs").read_text(encoding="utf-8")


def test_the_lab_lets_a_whole_page_of_requests_wait():
    """Windows refuses connections beyond the queue: the page then lacked its styles and scripts."""
    import socket
    from embeddyn.mechatronics.gui.server import STATIC, LabServer
    assert LabServer.request_queue_size > len(list(STATIC.glob("*.js"))) + len(list(STATIC.glob("*.css")))
    from http.server import BaseHTTPRequestHandler
    server = LabServer(("127.0.0.1", 0), BaseHTTPRequestHandler)          # nobody accepts: all of them have to wait
    waiting = []
    try:
        for _ in range(120):
            one = socket.create_connection(server.server_address[:2], timeout=5)
            waiting.append(one)
    finally:
        for one in waiting:
            one.close()
        server.server_close()


@pytest.mark.skipif(desktopwindow.WINDOWS, reason="the launcher of Linux")
def test_without_a_screen_the_lab_opens_in_the_browser(electron, tmp_path):
    import os
    import subprocess
    start = desktopwindow.place(tmp_path / "desktop", lambda _: None)
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")} | {"XDG_CONFIG_HOME": str(tmp_path)}
    done = subprocess.run([start, "echo", "browser"], env=env, capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout == "browser\n" and "no screen" in done.stderr


@pytest.mark.skipif(desktopwindow.WINDOWS, reason="packages of Linux")
@pytest.mark.parametrize("system, said", [("ID=arch", "sudo pacman -S --needed ngspice"), ("ID=manjaro\nID_LIKE=arch", "sudo pacman -S --needed ngspice"),
                                          ('ID=linuxmint\nID_LIKE="ubuntu debian"', "sudo apt install libngspice0"), ("ID=fedora", "sudo dnf install libngspice"),
                                          ("ID=void", "with your distribution's packages: ngspice with its shared library")])
def test_a_missing_package_is_named_as_this_linux_calls_it(tmp_path, system, said):
    import subprocess
    (tmp_path / "os-release").write_text(system + "\n")
    done = subprocess.run(["sh", "-c", '. "$0"; how_to_get ngspice', str(desktopwindow.APP.parent / "linux-packages.sh")],
                          env={"EMBEDDYN_OS_RELEASE": str(tmp_path / "os-release"), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
    assert done.stdout.strip() == said


def test_the_backend_sees_its_window_close_and_can_load_libraries_meanwhile():
    """On Windows a waiting read on stdin stopped every library that looks at stdin when it starts, and with it the Lab."""
    import subprocess
    import sys
    import time
    code = ("import threading; from embeddyn.local.desktop import wait_for_the_end; t = threading.Thread(target=wait_for_the_end, args=(0,), daemon=True); "
            "t.start(); import numpy.linalg; print('loaded', flush=True); t.join(); print('closed', flush=True)")
    lab = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert lab.stdout.readline() == "loaded\n"
        time.sleep(0.5)
        assert lab.poll() is None                                      # the window is there: it goes on
        assert lab.communicate(timeout=10)[0] == "closed\n" and lab.returncode == 0
    finally:
        lab.kill()


def test_an_installed_lab_does_not_speak_of_git(monkeypatch):
    import sys

    from embeddyn.mechatronics.gui import provision
    assert "git submodule" in provision.not_there("RouteCore", "externals/route_core", "ROUTECORE_STUDIO_HOME")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    said = provision.not_there("RouteCore", "externals/route_core", "ROUTECORE_STUDIO_HOME")
    assert "git" not in said and "Modules" in said
