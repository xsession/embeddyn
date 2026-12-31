"""Boards and tools at another computer (mechatronics/stations/), against a station in this process, with a board made of a pseudo terminal, an OpenOCD
that is none, a CAN bus made of a socket pair and an ssh that stays here. Nothing that is plugged into this computer is opened."""
from __future__ import annotations

import base64
import io
import json
import os
import re
import socket
import stat
import struct
import subprocess
import sys
import textwrap
import threading
import time
import zipfile
from pathlib import Path

import pytest

from embeddyn.mechatronics.adapters.engine import EngineAdapter
from embeddyn.mechatronics.hil import found, names
from embeddyn.mechatronics.hil.probe import RealChip
from embeddyn.mechatronics.hil.real import RealBoard, RealCan
from embeddyn.mechatronics.hil.wires import WireError, connect
from embeddyn.mechatronics.stations import agent, client

try:
    if os.environ.get("EMBEDDYN_TEST_NO_PTY"):           # what the tests do on Windows, tried elsewhere
        raise pytest.skip.Exception
    from test_real_hardware import Board
except pytest.skip.Exception:
    Board = None
PRIVATE = 0o666 if os.name == "nt" else 0o600            # Windows has no such bits: there the folder of the user is private

KEY = "a-key-that-only-tests-have"
PROBE = {"bus": "1-1", "vendor": "0483", "product": "374b", "maker": "", "name": "STLINK", "serial": "TESTPROBE", "hub": False, "path": "/none", "shared": False, "away": False}


def until(true, seconds=5.0):
    latest = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < latest, "it did not happen in time"
        time.sleep(0.01)


class NetBoard:
    """The board of test_real_hardware where there are no pseudo terminals: its serial port is a connection."""

    def __init__(self):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.address, self.got, self.on = f"socket://127.0.0.1:{self.listener.getsockname()[1]}", {}, True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while self.on:
            s, _ = self.listener.accept()
            s.settimeout(0.005)
            rest = b""
            try:
                while self.on:
                    s.sendall(f"speed={self.got.get('duty', 0) * 2} temp=21.5 pong=0\n".encode())
                    try:
                        if not (data := s.recv(4096)):
                            break
                    except TimeoutError:
                        continue
                    *whole, rest = (rest + data).split(b"\n")
                    for line in whole:
                        numbers = names.heard(line.decode())
                        if "ping" in numbers:
                            s.sendall(f"pong={int(numbers.pop('ping'))}\n".encode())
                        self.got.update(numbers)
            except OSError:
                pass
            s.close()


class NetPort(agent.Port):
    def __init__(self, path, baud):
        import serial
        self.py = serial.serial_for_url(path, baud, timeout=0.05)


@pytest.fixture
def board(monkeypatch):
    b = Board() if Board else NetBoard()
    if not Board:
        monkeypatch.setattr(agent, "Port", NetPort)
    monkeypatch.setattr(agent, "serial_ports", lambda: [{"kind": "serial", "port": b.address, "address": "usb:TESTBOARD", "serial": "TESTBOARD", "usb": "2341:0043", "name": "Uno", "maker": "", "note": ""}])
    yield b
    b.on = False


@pytest.fixture
def lab(monkeypatch, tmp_path, board):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(agent, "usb", lambda: [PROBE])
    monkeypatch.setattr(agent, "can_adapters", lambda: [{"kind": "can", "address": "can7", "name": "CAN", "up": True, "note": ""}, {"kind": "can", "address": "can8", "name": "CAN", "up": False, "note": "it is off"}])
    station = agent.Station(KEY, "far")
    client.add("lab", client.pairing("127.0.0.1", station.listen("127.0.0.1", 0), KEY))
    yield station
    client.close_all()
    station.close()
    until(lambda: not station.users and not station.sessions)


# -- pairing --------------------------------------------------------------------------------------------------------------------------------
def test_the_list_is_private_and_shows_no_key(lab):
    assert stat.S_IMODE(client.store().stat().st_mode) == PRIVATE
    assert KEY in client.store().read_text() and KEY not in json.dumps(client.known())
    with pytest.raises(client.StationError, match="already"):
        client.add("lab", "me@there")
    client.add("", "me@pi.local:2222")
    assert [s["name"] for s in client.known()] == ["lab", "pi.local"]
    client.remove("pi.local")
    for wrong in ("-oProxyCommand=x", "a b", "me@-x;ls", "embeddyn-station:host:1", "embeddyn-station:host:99999:" + KEY, ""):
        with pytest.raises(client.StationError):
            client.add("other", wrong)
    with pytest.raises(client.StationError, match="one path"):
        client.add("other", "me@there", "python3; ls")


def test_another_key_opens_nothing_and_a_false_station_is_noticed(lab):
    client.add("wrong", client.pairing("127.0.0.1", lab.listeners[0].getsockname()[1], "another-key-altogether"))
    with pytest.raises(client.StationError, match="does not know this key"):
        client.ask("wrong", "info")

    def pretend(listener):
        s, _ = listener.accept()
        s.sendall(b'{"station": 1, "nonce": "00"}\n')
        s.recv(4096)
        s.sendall(json.dumps({"mac": "0" * 64, "body": '{"ok": true}'}).encode() + b"\n")
    with socket.create_server(("127.0.0.1", 0)) as listener:
        threading.Thread(target=pretend, args=(listener,), daemon=True).start()
        client.add("false", client.pairing("127.0.0.1", listener.getsockname()[1], KEY))
        with pytest.raises(client.StationError, match="not the station"):
            client.ask("false", "info")


def test_an_answer_that_was_heard_cannot_be_used_again(lab):
    port, first = lab.listeners[0].getsockname()[1], None
    for again in (False, True):
        with socket.create_connection(("127.0.0.1", port), 5) as s:
            file = s.makefile("rb")
            nonce = json.loads(file.readline())["nonce"]
            body = '{"do": "info"}'
            first = first or json.dumps({"nonce": "11", "mac": agent.mac(KEY, "client", nonce, "11", body), "body": body}).encode() + b"\n"
            s.sendall(first)
            assert ("error" in json.loads(file.readline())) is again


def test_it_listens_only_where_it_is_told(monkeypatch, tmp_path):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "vpn_addresses", lambda: [])
    with pytest.raises(client.StationError, match="no VPN"):
        client.serve()
    for all_of_them in ("0.0.0.0", "::"):
        with pytest.raises(client.StationError, match="every network"):
            client.serve([all_of_them])
    station, lines = client.serve(["127.0.0.1"], port=agent.free_port())
    station.close()
    assert lines[0].endswith(client.own_key()) and stat.S_IMODE((tmp_path / "station.key").stat().st_mode) == PRIVATE
    assert client.own_key(fresh=True) not in lines[0]


# -- serial ports -----------------------------------------------------------------------------------------------------------------------------
def test_the_devices_there_have_addresses_for_here(lab, board):
    got = {d["kind"]: d for d in client.devices("lab")["devices"]}
    assert got["serial"]["address"] == "station://lab/usb:TESTBOARD" and got["probe"]["address"] == "station://lab/TESTPROBE"
    said = found.listen(got["serial"]["address"], seconds=0.3)
    assert said["numbers"]["temp"] == 21.5
    until(lambda: not lab.users)


def test_one_user_at_a_time_and_only_serial_ports(lab):
    wire = connect("station://lab/usb:TESTBOARD")
    with pytest.raises(WireError, match="in use by"):
        connect("station://lab/usb:TESTBOARD")
    assert "in use by" in client.devices("lab")["devices"][1]["note"]
    wire.close()
    for address, why in (("station://lab//etc/passwd", "no serial port"), ("station://lab//dev/tty/../mem", "no serial port"), ("station://lab/usb:NOTHERE", "not plugged in"), ("station://nobody/usb:1", "knows no station")):
        with pytest.raises(WireError, match=why):
            connect(address)


def test_a_run_drives_a_board_there(lab, board):
    a = EngineAdapter("embeddyn.mechatronics.hil.real:RealBoard", parameters={"address": "station://lab/usb:TESTBOARD", "gives": "speed, temp", "takes": "duty 0..100 safe 5"},
                      inputs={"duty": "u"}, outputs={"speed": "w", "temp": "t"})
    a.start({"u": 5.0})
    a.plant.arm()
    for k in range(1, 200):
        out = a.step(k * 0.01, 0.01, {"u": 40.0}).outputs
        if out["w"] == 80:
            break
    assert out["w"] == 80 and out["t"] == 21.5
    a.stop()
    until(lambda: board.got["duty"] == 5)
    until(lambda: not lab.users)


@pytest.mark.parametrize("how", ["gone", "silent"])
def test_the_station_makes_the_board_safe_when_this_computer_is_gone(lab, board, how):
    wire = connect("station://lab/usb:TESTBOARD")
    wire.last_words(b"duty=0\n", 0.3)
    wire.send(b"duty=70\n")
    until(lambda: board.got.get("duty") == 70)
    if how == "gone":
        wire.port._sock.shutdown(socket.SHUT_RDWR)
    until(lambda: board.got.get("duty") == 0, 3)
    until(lambda: not lab.users)
    until(lambda: wire.error)
    wire.close()


def test_other_programs_get_the_port_as_rfc2217(lab, board, monkeypatch):
    import serial
    told = []
    monkeypatch.setattr(agent.Port, "line", lambda self, given: told.append(given))
    f, = client.forward("lab", "usb:TESTBOARD", "Uno")
    with serial.serial_for_url(f.as_dict()["address"], 115200, timeout=2) as port:
        port.readline()
        assert b"speed=" in port.readline()
        port.write(b"duty=30\n")
        until(lambda: board.got.get("duty") == 30)
        port.dtr = False
        port.rts = True
        port.baudrate = 9600
        until(lambda: any(t.get("baudrate") == 9600 for t in told))
    assert {"dtr": False} in told and {"rts": True} in told
    until(lambda: not lab.users)
    f.close()
    assert not client.forwards


@pytest.mark.skipif(not Board, reason="needs a pseudo terminal")
def test_a_serial_port_without_pyserial(board, monkeypatch):
    monkeypatch.setitem(sys.modules, "serial", None)
    port = agent.Port(board.address, 115200)
    assert port.py is None
    said = b""
    for _ in range(50):
        said += port.read()
    assert b"temp=21.5" in said
    port.write(b"duty=12\n")
    until(lambda: board.got.get("duty") == 12)
    with pytest.raises(agent.Refused, match="another program"):
        agent.Port(board.address, 115200)
    with pytest.raises(agent.Refused, match="pyserial"):
        port.line({"baudrate": 12345})
    port.close()


# -- CAN ----------------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="SocketCAN is part of Linux")
def test_a_can_bus_there(lab, monkeypatch):
    pytest.importorskip("can")
    ours, bus = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    monkeypatch.setattr(agent, "can_socket", lambda name: ours)
    a = RealCan(channel="station://lab/can7", pace="off")
    a.start({})
    a.arm()
    a.receive(0, "rx", {"proto": "can", "id": 0x123, "data": "0102"})
    a.receive(0, "rx", {"proto": "can", "id": 0x18FF0001, "data": "aa", "ext": True})
    bus.settimeout(3)
    assert struct.unpack("=IB3x", (one := bus.recv(100))[:8]) == (0x123, 2) and one[8:] == b"\1\2" + bytes(6)
    assert struct.unpack("=IB3x", bus.recv(100)[:8]) == (0x98FF0001, 1)
    bus.send(struct.pack("=IB3x8s", 0x7FF, 3, b"abc"))
    until(lambda: a.counts["received"] == 1)
    a.step(0, 0.01, {})
    assert a.pop_events()[0][2]["data"] == b"abc".hex()
    a.stop()
    with pytest.raises(WireError, match="it is off"):
        RealCan(channel="station://lab/can8")._open()


def test_a_can_adapter_there_with_the_driver_of_its_maker(lab, monkeypatch):
    """Windows and macOS: through python-can."""
    can = pytest.importorskip("can")
    config = {"interface": "virtual", "channel": "embeddyn-station-test"}
    monkeypatch.setattr(agent, "can_adapters", lambda: [{"kind": "can", "address": "pcan:PCAN_USBBUS1", "name": "PCAN", "up": True, "note": "", "config": config}])
    assert "config" not in next(d for d in client.devices("lab")["devices"] if d["kind"] == "can")
    a = RealCan(channel="station://lab/pcan:PCAN_USBBUS1", pace="off")
    a.start({})
    a.arm()
    with can.Bus(**config) as node:
        a.receive(0, "rx", {"proto": "can", "id": 0x18FF0001, "data": "aabb", "ext": True})
        said = node.recv(3)
        assert (said.arbitration_id, said.is_extended_id, bytes(said.data)) == (0x18FF0001, True, b"\xaa\xbb")
        node.send(can.Message(arbitration_id=0x7FF, data=b"abc", is_extended_id=False))
        until(lambda: a.counts["received"] == 1)
        a.step(0, 0.01, {})
        assert a.pop_events()[0][2]["data"] == b"abc".hex()
        with pytest.raises(WireError, match="in use by"):
            RealCan(channel="station://lab/pcan:PCAN_USBBUS1")._open()
    a.stop()
    until(lambda: not lab.users)


# -- probes -------------------------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def openocd(monkeypatch, tmp_path):
    """Serves the Tcl port with some memory, or "flashes"; keeps what it was asked."""
    path = tmp_path / "openocd.py"
    path.write_text(textwrap.dedent('''\
        import os, re, socket, sys
        folder = os.path.dirname(__file__)
        args, text = sys.argv, open(sys.argv[sys.argv.index("-f") + 1]).read()
        open(folder + "/asked", "a").write(text + "\\n" + " ".join(args) + "\\n")
        what = args[-1]
        if what.startswith("program"):
            data = open(re.search(r"{(.*)}", what)[1], "rb").read()
            print("** Verified OK **" if data != b"bad" else "Error: flash is locked")
            sys.exit(data == b"bad")
        if "stm32f0x" in text:
            print("Error: no device found"); sys.exit(1)
        s = socket.create_server(("127.0.0.1", int(re.search(r"tcl_port (\\d+)", text)[1])))
        memory = 7
        while True:
            c, _ = s.accept()
            while (got := c.recv(4096)):
                ask = got.decode()
                m = re.search(r"write_memory \\S+ \\d+ {?\\s*(\\w+)", ask)
                if m: memory = int(m[1], 0)
                c.sendall(("0 " + (hex(memory) if "read_memory" in ask else "chip.cpu" if "target" in ask else "")).encode() + b"\\x1a")
        '''))
    started = agent.Station._openocd                     # through Python, as Windows starts no script by itself
    monkeypatch.setattr(agent.Station, "openocd", lambda self: str(path))
    monkeypatch.setattr(agent.Station, "_openocd", lambda self, *a: [sys.executable, *started(self, *a)])
    monkeypatch.delenv("OPENOCD_SCRIPTS", raising=False)
    return tmp_path / "asked"


def test_the_ports_of_an_openocd_there(lab, openocd):
    made = client.debug("lab", "TESTPROBE", "STM32L476RG", ports=("tcl",))
    from embeddyn.local.watch import OpenOcdLink
    link = OpenOcdLink(made["tcl"].port)
    assert link.machine == "chip.cpu"
    link.close()
    asked = openocd.read_text()
    assert "interface/stlink.cfg" in asked and "adapter serial TESTPROBE" in asked and "target/stm32l4x.cfg" in asked and "bindto 127.0.0.1" in asked
    with pytest.raises(client.StationError, match="in use"):
        client.debug("lab", "", "STM32L476RG")
    made["tcl"].close()
    until(lambda: not lab.users)
    with pytest.raises(client.StationError, match="no device found"):
        client.debug("lab", "", "STM32F030C8")
    with pytest.raises(client.StationError, match="name an STM32"):
        client.debug("lab", "", "")
    with pytest.raises(client.StationError, match="no target file"):
        client.debug("lab", "", "target/x.cfg; exec ls")


def test_a_chip_there_in_a_run(lab, openocd):
    chip = RealChip("STM32L476RG", probe="station://lab/TESTPROBE", gives="x = 0x20000010:u32", pace="off")
    chip.start({})
    assert chip.state()["gives"]["x"] == 7
    chip.stop()
    until(lambda: not lab.users)


def test_flashing_there(lab, openocd):
    done = client.flash("lab", "blinky v2.elf", b"\x7fELF" + bytes(300_000), chip="STM32L476RG", probe="TESTPROBE")
    assert done["flashed"] and "Verified" in done["log"] and "blinky_v2.elf} verify reset exit" in openocd.read_text()
    assert not client.flash("lab", "a.bin", b"bad", chip="STM32L476RG")["flashed"]
    assert "a.bin} 0x8000000 verify" in openocd.read_text()
    with pytest.raises(client.StationError, match=".elf"):
        client.flash("lab", "a.txt", b"x", chip="STM32L476RG")
    with pytest.raises(client.StationError, match="did not arrive"):
        client.ask("lab", "flash", b"abc", size=3, sha256="0", target="target/stm32l4x.cfg", name="a.elf")


# -- instruments in the network there, and the test bench ----------------------------------------------------------------------------------------
def test_an_instrument_in_the_network_there(lab):
    with socket.create_server(("127.0.0.1", 0)) as scope:
        lab.shared = client.parse_shared([f"scope=127.0.0.1:{scope.getsockname()[1]}"])
        assert "station://lab/net:scope" in [d["address"] for d in client.devices("lab")["devices"]]

        def answer():
            while True:
                try:
                    c, _ = scope.accept()
                except OSError:
                    return
                if c.recv(100):
                    c.sendall(b"ACME,MSO5\n")
                c.close()
        threading.Thread(target=answer, daemon=True).start()
        f, = client.forward("lab", "net:scope")
        with socket.create_connection(("127.0.0.1", f.port), 5) as s:
            s.sendall(b"*IDN?\n")
            assert s.recv(100) == b"ACME,MSO5\n"
        with pytest.raises(client.StationError, match="does not share"):
            client.forward("lab", "net:router")
    with pytest.raises(client.StationError, match="name=address:port"):
        client.parse_shared(["scope=nowhere"])


def test_the_test_bench_there(lab, monkeypatch):
    import http.server
    import urllib.request

    from embeddyn.mechatronics.gui import testbench

    class There:
        place, port, embedders = "x", None, []

        def start(self):
            self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("H", (http.server.BaseHTTPRequestHandler,), {
                "do_GET": lambda h: (h.send_response(200), h.end_headers(), h.wfile.write(b"bench of " + h.headers["Host"].split(":")[0].encode())), "log_message": lambda *a: None}))
            self.port = self.server.server_address[1]
            threading.Thread(target=self.server.serve_forever, daemon=True).start()

        def stop(self):
            self.server.shutdown()

        def status(self):
            return {"version": "9"}
    bench = testbench.TestBench()
    bench.move("lab")
    assert testbench.TestBench().place == "lab"          # it is remembered
    with pytest.raises(RuntimeError, match="needs embeddyn"):
        bench.start()
    lab.bench = There
    assert bench.start()["version"] == "9" and bench.running()
    assert urllib.request.urlopen(bench.status()["url"], timeout=5).read() == b"bench of 127.0.0.1"
    bench.stop()
    until(lambda: not lab.users)
    assert not bench.running() and bench.status()["url"] is None
    client.remove("lab")
    assert client.bench_place() == ""


# -- SSH ----------------------------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def ssh(monkeypatch, tmp_path):
    """An ssh that stays on this computer: it leads the port over and runs the command."""
    path = tmp_path / "ssh.py"
    path.write_text(textwrap.dedent('''\
        import socket, subprocess, sys, threading
        args = sys.argv
        if args[args.index("--") + 1] == "me@locked":
            print("me@locked: Permission denied (publickey).", file=sys.stderr); sys.exit(255)
        here, _, _, there = args[args.index("-L") + 1].split(":")[-4:] if args[args.index("-L") + 1].count(":") == 3 else sys.exit("form")
        here = args[args.index("-L") + 1].split(":")[1]
        def pipe(a, b):
            try:
                while (d := a.recv(65536)): b.sendall(d)
                b.shutdown(socket.SHUT_WR)
            except OSError: pass
        def serve(l):
            while True:
                a, _ = l.accept()
                b = socket.create_connection(("127.0.0.1", int(there)))
                for x, y in ((a, b), (b, a)): threading.Thread(target=pipe, args=(x, y), daemon=True).start()
        l = socket.create_server(("127.0.0.1", int(here)))
        threading.Thread(target=serve, args=(l,), daemon=True).start()
        sys.exit(subprocess.run(args[-1], shell=True).returncode)
        '''))
    monkeypatch.setattr(client, "ssh_program", lambda: [sys.executable, str(path)])
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    yield
    client.close_all()


def test_nothing_has_to_be_installed_for_ssh(ssh):
    client.add("pi", "me@pi")
    assert client.ask("pi", "info")["version"] == agent.VERSION
    tunnel = client._tunnels["pi"]
    client.ask("pi", "info")
    assert client._tunnels["pi"] is tunnel               # one agent for all that is asked
    client.remove("pi")
    assert not tunnel.alive()
    client.add("locked", "me@locked")
    with pytest.raises(client.StationError, match="ssh-copy-id"):
        client.ask("locked", "info")


def test_ssh_finds_python_under_the_names_that_windows_uses(ssh, monkeypatch):
    asked, start = [], client.Tunnel._start

    def without_python3(self, where, python):
        asked.append(python)
        start(self, where, "no-such-program" if python == "python3" else f'"{sys.executable}"')
    monkeypatch.setattr(client.Tunnel, "_start", without_python3)
    client.add("pi", "me@pi")
    assert client.ask("pi", "info")["ok"] and asked == ["python3", "python"]
    client.add("locked", "me@locked")
    with pytest.raises(client.StationError, match="ssh-copy-id"):
        client.ask("locked", "info")
    assert asked == ["python3", "python", "python3"]     # a login that is refused is not tried three times


def test_a_computer_without_pyserial_gets_it_through_ssh():
    """Windows and macOS have serial ports only with pyserial."""
    port = agent.free_port()
    pretend = "import ctypes, shutil, socket, subprocess, sys, tempfile, uuid; sys.platform = 'win32'; sys.modules.pop('serial', None); sys.path = [p for p in sys.path if 'site-packages' not in p]; "
    code = Path(agent.__file__).read_text(encoding="ascii")
    p = subprocess.Popen([sys.executable, "-S", "-u", "-c", pretend + "exec(compile(sys.stdin.read(int(sys.stdin.readline())),'station','exec'))"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
    try:
        p.stdin.write(f"{len(code)}\n{code}" + json.dumps({"key": KEY, "port": port}) + "\n")
        p.stdin.flush()
        assert json.loads(p.stdout.readline()) == {"needs": "pyserial"}
        parcel = client._pyserial()
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(parcel))) as z:
            assert {"serial/__init__.py", "serial/serialwin32.py", "serial/tools/list_ports_windows.py"} <= set(z.namelist())
        p.stdin.write(json.dumps({"pyserial": parcel}) + "\n")
        p.stdin.flush()
        assert json.loads(p.stdout.readline())["port"] == port
    finally:
        p.stdin.close()
        assert p.wait(10) == 0
        p.stdout.close()


def test_the_agent_needs_only_an_old_python():
    import ast
    ast.parse(Path(agent.__file__).read_text(encoding="ascii"), feature_version=(3, 8))


# -- whole USB devices ----------------------------------------------------------------------------------------------------------------------------
def test_the_commands_for_a_whole_usb_device(lab, monkeypatch):
    monkeypatch.setattr(agent, "WINDOWS", False)
    monkeypatch.setattr(agent.sys, "platform", "linux")
    monkeypatch.setattr(agent, "answers", lambda port: False)
    first = client.whole_usb("lab", "1-1")
    assert first["there"] == ["sudo modprobe usbip-host && sudo usbipd -D", "sudo usbip bind -b 1-1"] and not first["here"]
    monkeypatch.setattr(agent, "answers", lambda port: True)
    monkeypatch.setattr(agent, "usb", lambda: [{**PROBE, "shared": True}])
    then = client.whole_usb("lab", "1-1")
    port = next(iter(client.forwards.values())).port
    assert not then["there"] and then["here"] == [f"sudo modprobe vhci-hcd && sudo usbip --tcp-port {port} attach -r 127.0.0.1 -b 1-1"]
    client.whole_usb("lab", "1-1")
    assert len(client.forwards) == 1
    for bus in ("1-1; rm x", "", "1-9"):
        with pytest.raises(client.StationError):
            client.whole_usb("lab", bus)


def test_a_whole_usb_device_between_two_windows_computers(lab, monkeypatch):
    monkeypatch.setattr(agent, "WINDOWS", True)
    monkeypatch.setattr(agent.sys, "platform", "win32")
    monkeypatch.setattr(agent, "quiet", dict)
    monkeypatch.setattr(agent.shutil, "which", lambda name: None)
    monkeypatch.setattr(agent, "answers", lambda port: True)
    monkeypatch.setattr(agent, "usb", lambda: [{**PROBE, "bus": ""}])
    assert client.whole_usb("lab", "")["there"] == ["winget install usbipd"]          # it gives the bus numbers
    monkeypatch.setattr(agent, "usb", lambda: [PROBE])
    asked = client.whole_usb("lab", "1-1")
    port = next(iter(client.forwards.values())).port
    assert asked["there"] == ["usbipd bind --busid 1-1"] and asked["here"] == [f"usbip.exe --tcp-port {port} attach -r 127.0.0.1 -b 1-1"] and not asked["again"]


def test_the_addresses_of_a_vpn_on_windows():
    told = """
100.64.0.9|Tailscale|Tailscale Tunnel
10.7.0.2|office|WireGuard Tunnel
10.8.0.6|OpenVPN|TAP-Windows Adapter V9
192.168.1.5|Ethernet|Intel(R) Ethernet Connection
172.20.0.1|vEthernet (WSL)|Hyper-V Virtual Ethernet Adapter
169.254.3.4|Tailscale|Tailscale Tunnel
127.0.0.1|Loopback Pseudo-Interface 1|
"""
    assert agent.vpn_windows(told) == ["100.64.0.9", "10.7.0.2", "10.8.0.6"]


@pytest.mark.skipif(os.name != "nt", reason="asks Windows itself")
def test_what_windows_itself_tells():
    present = agent.present_windows()
    assert all(i.upper().startswith("USB\\") for i, _ in present)
    assert any(told for _, told in agent.present_windows("ROOT"))                      # every Windows has some of these
    for d in agent.usb():
        assert re.match(r"^[0-9a-f]{4}$", d["vendor"])
    assert all(re.match(r"^COM\d+$", p["port"]) for p in agent.serial_ports())
    said = agent.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", agent.ADDRESSES], 60)
    assert re.search(r"(?m)^127\.0\.0\.1\|", said)
    assert isinstance(agent.vpn_addresses(), list) and isinstance(agent.can_adapters(), list)


def test_what_usbipd_win_tells():
    told = {"Devices": [{"BusId": "2-3", "ClientIPAddress": None, "Description": "ST-Link Debug", "InstanceId": "USB\\VID_0483&PID_374B\\066AFF53", "IsForced": False, "PersistedGuid": "x", "StubInstanceId": None},
                        {"BusId": "2-4", "ClientIPAddress": "10.9.8.7", "Description": "Uno", "InstanceId": "USB\\VID_2341&PID_0043\\5&1A2B&0&4", "PersistedGuid": None},
                        {"BusId": None, "Description": "Gone", "InstanceId": "USB\\VID_2341&PID_0043\\77", "PersistedGuid": "y"}]}
    present = [("USB\\VID_2341&PID_0043\\5&1a2b&0&4", {agent.DESCRIBED: "USB Composite Device", agent.REPORTED: "Arduino Uno"}), ("USB\\VID_2341&PID_0043&MI_00\\6&1&0&0", {}),
               ("USB\\VID_8087&PID_0024\\5&2", {agent.SERVICE: "usbhub"}), ("USB\\ROOT_HUB30\\4&1", {}), ("USB\\VID_1366&PID_0101\\000123456789", {agent.DESCRIBED: "J-Link"})]
    probe, uno, hub, jlink = agent.usb_windows(present, json.dumps(told))
    assert (probe["bus"], probe["serial"], probe["shared"], probe["away"]) == ("2-3", "066AFF53", True, False) and agent._adapter(probe) == "interface/stlink.cfg"
    assert (uno["vendor"], uno["serial"], uno["shared"], uno["away"]) == ("2341", "", False, True)
    assert uno["name"] == "Arduino Uno" and hub["hub"] and not jlink["hub"] and (jlink["serial"], jlink["bus"]) == ("000123456789", "")
    assert [d["serial"] for d in agent.usb_windows(present, "nonsense")] == ["", "", "000123456789"]        # without usbipd-win


def test_the_page_never_gets_a_key(lab):
    from embeddyn.mechatronics.gui import stations
    assert KEY not in json.dumps(stations.do({"do": "state"}))
    with pytest.raises(ValueError, match="no such thing"):
        stations.do({"do": "key"})
    done = stations.do({"do": "forward", "station": "lab", "device": "usb:TESTBOARD"})
    assert done["made"][0]["address"].startswith("rfc2217://127.0.0.1:")
    assert stations.do({"do": "close", "id": done["made"][0]["id"]})["forwards"] == []


def test_the_lab_shares_this_computer_as_the_command_does(lab):
    from embeddyn.mechatronics.gui import stations
    port, asked = agent.free_port(), {"do": "share", "on": True}
    assert stations.do({"do": "state"})["sharing"]["settings"] == {"listen": [], "port": agent.PORT, "shared": []}
    for wrong, why in (({"port": 70000}, "65535"), ({"port": "x"}, "65535"), ({"shared": ["scope"]}, "name=address:port"), ({"listen": ["0.0.0.0"], "port": port}, "every network")):
        with pytest.raises(ValueError, match=why):
            stations.do({**asked, "settings": wrong})
        assert not stations.do({"do": "state"})["sharing"]["on"]
    how = {"listen": ["127.0.0.1"], "port": port, "shared": ["scope=127.0.0.1:5025"]}
    try:
        on = stations.do({**asked, "settings": {**how, "port": str(port)}})["sharing"]
        assert on["on"] and on["at"] == [f"127.0.0.1:{port}"] and on["settings"] == how and on["pairing"][0].endswith(client.own_key())
        client.add("own", on["pairing"][0])
        assert "station://own/net:scope" in [d["address"] for d in client.devices("own")["devices"]]
        with pytest.raises(client.StationError, match="already"):                       # as when the command runs in a terminal
            client.serve(["127.0.0.1"], port)
        fresh = stations.do({**asked, "fresh": True})["sharing"]                          # the same settings, another key
        assert fresh["at"] == on["at"] and fresh["pairing"] != on["pairing"] and "new key" in fresh["said"][-1]
        with pytest.raises(client.StationError):
            client.devices("own")
    finally:
        off = stations.do({"do": "share", "on": False})["sharing"]
    assert not off["on"] and off["pairing"] == off["at"] == [] and off["settings"] == how
    assert [s["name"] for s in client.known()] == ["lab", "own"]                       # the list of stations is not touched by it


def test_the_toolbar_has_a_menu_for_stations():
    page = (Path(__file__).resolve().parents[2] / "embeddyn/mechatronics/gui/static/index.html").read_text(encoding="utf-8")
    assert 'id="btn-station"' in page and 'id="station-menu"' in page


def test_the_page_is_told_why_a_run_ended():
    from types import SimpleNamespace

    from embeddyn.mechatronics.gui import hardware
    session = SimpleNamespace(id="1", status="error", error="WireError: the connection broke", finished=True)
    told = hardware.look(SimpleNamespace(latest_session=lambda: session), {"do": "state"})
    assert told["ended"] == "the connection broke" and "error" not in told        # the page takes "error" for a question that failed


# -- a whole USB device without typing a command -----------------------------------------------------------------------------------------------
def test_a_station_shares_a_usb_device_by_itself(lab, monkeypatch):
    ran, state = [], {"shared": False, "on": False, "code": 0}
    monkeypatch.setattr(agent, "WINDOWS", False)
    monkeypatch.setattr(agent.sys, "platform", "linux")
    monkeypatch.setattr(agent, "usb", lambda: [{**PROBE, "shared": state["shared"]}])
    monkeypatch.setattr(agent, "answers", lambda port: state["on"])

    def command(d, on):
        ran.append((d["bus"], on))
        if not state["code"]:
            state.update(shared=on, on=True)
        return [sys.executable, "-c", f"raise SystemExit({state['code']})"]
    monkeypatch.setattr(agent, "lend_command", command)
    state["code"] = 126
    with pytest.raises(client.StationError, match="nobody agreed"):
        client.lend("lab", "TESTPROBE")
    state["code"] = 0
    assert client.lend("lab", "TESTPROBE") == "1-1" and client.lend("lab", "TESTPROBE") == "1-1"
    assert ran == [("1-1", True)] * 2                                                   # it is asked for once only
    client.lend("lab", "TESTPROBE", False)
    assert ran[-1] == ("1-1", False) and not lab.users
    with pytest.raises(client.StationError, match="not plugged in"):
        client.lend("lab", "1-1; rm x")
    monkeypatch.delattr(agent.Station, "do_lend")
    with pytest.raises(client.StationError, match="older embeddyn"):
        client.lend("lab", "TESTPROBE")


def test_a_device_that_was_shared_keeps_its_old_address_too(lab, monkeypatch):
    monkeypatch.setattr(agent, "WINDOWS", True)
    monkeypatch.setattr(agent, "answers", lambda port: True)
    stick = {**PROBE, "vendor": "1234", "product": "5678", "name": "Stick", "serial": "", "path": "USB\\VID_1234&PID_5678\\1:0", "bus": "1-8", "shared": True}
    monkeypatch.setattr(agent, "usb", lambda: [stick])
    monkeypatch.setattr(agent, "serial_ports", list)
    assert client.lend("lab", "bus:1234:5678") == client.lend("lab", "bus:1-8") == "1-8"


def test_what_the_administrator_of_a_windows_station_is_asked_for(monkeypatch):
    def script(command):
        return base64.b64decode(command[-1]).decode("utf-16-le")
    monkeypatch.setattr(agent, "WINDOWS", True)
    monkeypatch.setattr(agent, "administrator", lambda: True)
    device = {**PROBE, "path": "USB\\VID_1A86&PID_7523\\5&1A2B&0&4"}
    inner = script(agent.lend_command(device, True))
    assert "dorssel.usbipd-win" in inner and "-eq 'USB\\VID_1A86&PID_7523\\5&1A2B&0&4'" in inner
    monkeypatch.setattr(agent, "administrator", lambda: False)
    outer = script(agent.lend_command(device, True))
    assert "-Verb RunAs" in outer and agent.powershell(inner) in outer
    with pytest.raises(agent.Refused):
        agent.lend_command({**device, "path": "USB\\VID_1A86&PID_7523\\5'; calc; '"}, True)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the kernel of Linux")
def test_a_device_is_fetched_again_and_given_back(tmp_path, monkeypatch):
    from embeddyn.mechatronics.stations import plug
    (tmp_path / "status").write_text("hub port sta spd dev      sockfd local_busid\nhs  0000 006 003 00010002 000005 1-1\nhs  0001 004 000 00000000 000000 0-0\nss  0008 004 000 00000000 000000 0-0\n")
    monkeypatch.setattr(plug, "HUB", tmp_path)
    server = socket.create_server(("127.0.0.1", 0))

    def give():
        for status in (0, 1):
            s, _ = server.accept()
            assert s.recv(40)[8:].rstrip(b"\0") == b"2-3"
            s.sendall(struct.pack(">HHI", 0x0111, 3, status) + (b"" if status else b"\0" * 288 + struct.pack(">III", 2, 5, 3) + b"\0" * 12))
            s.close()
    threading.Thread(target=give, daemon=True).start()
    port = server.getsockname()[1]
    assert plug.attach(port, "2-3") == 1                                                # the first port is taken, the third is for faster ones
    number, _, device, speed = (tmp_path / "attach").read_text().split()
    assert (number, int(device), speed) == ("1", 2 << 16 | 5, "3")
    with pytest.raises(OSError, match="does not give"):
        plug.attach(port, "2-3")
    server.close()


def test_a_device_there_is_plugged_in_here(lab, monkeypatch, tmp_path):
    from embeddyn.mechatronics.gui import stations
    helper = tmp_path / "plug.py"
    helper.write_text("import sys\nprint('plugged', flush=True)\nsys.stdin.read()\n")
    monkeypatch.setattr(client, "PLUG", helper)
    monkeypatch.setattr(client, "plug_impossible", lambda: "")
    monkeypatch.setattr(client.os, "geteuid", lambda: 0, raising=False)
    lent = []
    monkeypatch.setattr(client, "lend", lambda *a: lent.append(a) or "1-1")
    made = stations.do({"do": "plug", "station": "lab", "device": "TESTPROBE", "bus": "1-1", "title": "Probe"})["plug"]
    until(lambda: stations.do({"do": "state"})["plugs"][0]["state"] == "plugged")
    assert stations.do({"do": "state"})["forwards"] == []                               # the way below it is not a thing of its own
    with pytest.raises(ValueError, match="already"):
        stations.do({"do": "plug", "station": "lab", "device": "TESTPROBE", "bus": "1-1"})
    assert stations.do({"do": "unplug", "id": made["id"]})["plugs"] == []
    until(lambda: not client.forwards)
    assert lent == ([("lab", "TESTPROBE", False)] if sys.platform != "win32" else [])
    helper.write_text("import sys\nsys.exit('no such device')\n")
    stations.do({"do": "plug", "station": "lab", "device": "TESTPROBE", "bus": "1-1"})
    until(lambda: stations.do({"do": "state"})["plugs"][0]["error"] == "no such device")
