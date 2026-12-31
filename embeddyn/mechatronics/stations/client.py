"""The stations this computer knows, and the ways to what is plugged in there.

A station is reached in one of two ways: ``ssh`` (user@computer: the Lab sends agent.py there and starts it, nothing stays), or an address and a
key (``embeddyn station serve`` runs there). ``station://<name>/<device>`` is then an address like any other: ``station://lab/usb:066AFF53``,
``station://lab//dev/ttyUSB0``, ``station://lab/can0``, ``station://lab/net:scope``.

They are kept in ``stations.json`` in embeddyn's data folder, readable for this user alone, because of the keys.
"""
from __future__ import annotations

import atexit
import errno
import hashlib
import hmac
import json
import os
import random
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import agent
from .agent import PORT, end, join, lively, mac

SCHEME = "station://"
PAIRING = "embeddyn-station"
_NAME = re.compile(r"^[A-Za-z0-9][\w.-]{0,39}$")
_SSH = re.compile(r"^[A-Za-z0-9_][\w.@-]*(:\d{1,5})?$")
_HOST = re.compile(r"^[A-Za-z0-9][\w.-]*$|^[0-9a-fA-F:]+$")
_LONGEST_ANSWER = 64 << 20

PLUG = Path(__file__).with_name("plug.py")


class StationError(RuntimeError):
    """The station or its device cannot be used: the reason in words."""


# -- what this computer knows ----------------------------------------------------------------------------------------------------------
_lock = threading.RLock()


def store() -> Path:
    from ...services import data_dir
    return data_dir() / "stations.json"


def _load() -> dict[str, Any]:
    try:
        found = json.loads(store().read_text(encoding="utf-8"))
    except FileNotFoundError:
        found = {}
    except (OSError, ValueError) as error:
        raise StationError(f"{store()} cannot be read: {error}") from error
    return {"stations": dict(found.get("stations") or {}), "bench": str(found.get("bench") or ""), "serve": dict(found.get("serve") or {})}


def _keep(data: dict[str, Any]) -> None:
    path = store()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".stations-")         # mkstemp: for this user alone
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def known() -> list[dict[str, Any]]:
    """Without the keys."""
    return [{"name": name, "ssh": s.get("ssh", ""), "host": s.get("host", ""), "port": s.get("port", 0), "python": s.get("python", "")} for name, s in sorted(_load()["stations"].items())]


def pairing(host: str, port: int, key: str) -> str:
    return f"{PAIRING}:{f'[{host}]' if ':' in host else host}:{port}:{key}"


def add(name: str, where: str, python: str = "") -> dict[str, Any]:
    """``where`` is the pairing line that the station shows, or user@computer for SSH."""
    name, where, python = name.strip(), where.strip(), python.strip()
    if where.startswith(PAIRING + ":"):
        m = re.match(rf"^{PAIRING}:(\[[0-9a-fA-F:]+\]|[^:\s]+):(\d+):([\w-]{{16,}})$", where)
        if not m or not _HOST.match(m[1].strip("[]")) or not 0 < int(m[2]) < 65536:
            raise StationError("this pairing line is not complete: copy all of what the station shows")
        one = {"host": m[1].strip("[]"), "port": int(m[2]), "key": m[3]}
    elif _SSH.match(where):
        if python and not re.match(r"^[\w./~\\:-]+$", python):
            raise StationError("the Python there is one path without blanks, such as /opt/embeddyn/bin/python")
        one = {"ssh": where, **({"python": python} if python else {})}
    else:
        raise StationError("write user@computer for SSH, or paste the pairing line that `embeddyn station serve` shows")
    name = name or re.sub(r"[^\w.-]", "", (one.get("ssh") or one["host"]).split("@")[-1].split(":")[0]) or "station"
    if not _NAME.match(name):
        raise StationError("the name of a station has letters, digits, - and _, as in lab-pi")
    with _lock:
        data = _load()
        if name in data["stations"]:
            raise StationError(f"there is a station {name} already: take another name, or remove it first")
        data["stations"][name] = one
        _keep(data)
    return {"name": name}


def remove(name: str) -> None:
    with _lock:
        data = _load()
        if name not in data["stations"]:
            raise StationError(f"there is no station {name}")
        del data["stations"][name]
        if data["bench"] == name:
            data["bench"] = ""
        _keep(data)
    for f in [f for f in forwards.values() if f.station == name]:
        f.close()
    with _tunnels_lock:
        tunnel = _tunnels.pop(name, None)
    if tunnel:
        tunnel.close()


def bench_place(name: str | None = None) -> str:
    """Where the test bench runs: a station, or "" for this computer. With a name: from now on there."""
    with _lock:
        data = _load()
        if name is not None:
            if name and name not in data["stations"]:
                raise StationError(f"there is no station {name}")
            data["bench"] = name
            _keep(data)
        return data["bench"]


def split(address: str) -> tuple[str, str]:
    """station://lab/usb:1234 -> (lab, usb:1234)"""
    name, _, device = address[len(SCHEME):].partition("/")
    if not address.lower().startswith(SCHEME) or not name or not device:
        raise StationError(f"{address}: write it as station://name/device, such as station://lab/usb:066AFF53")
    return name, "/" + device if device.startswith("dev/") else device


# -- SSH ---------------------------------------------------------------------------------------------------------------------------------
def ssh_program() -> list[str]:
    program = agent.program("ssh", r"%SystemRoot%\System32\OpenSSH\ssh.exe")
    if not program:
        raise StationError("the program ssh is not installed on this computer" + (": Settings, Optional features, OpenSSH Client" if agent.WINDOWS else ""))
    return [program]


def _pyserial() -> str:
    """pyserial (pure Python) as a zip in base64, for a Windows or macOS computer that has none; "" when its files are not here."""
    import base64
    import io
    import zipfile
    folder = Path(__file__).with_name("serial")          # the desktop app has them there (packaging/build_desktop.py)
    if not folder.is_dir():
        import serial
        folder = Path(serial.__file__).parent
    files = sorted(folder.rglob("*.py"))
    if not files:
        return ""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, "serial/" + f.relative_to(folder).as_posix())
    return base64.b64encode(out.getvalue()).decode()


class Tunnel:
    """The agent on another computer, started through SSH, and its port here. It ends with this process."""

    def __init__(self, ssh: str, python: str = "") -> None:
        # Windows has python or py; its python3 is often only a pointer to the Store
        for name in [python] if python else ["python3", "python", "py -3"]:
            try:
                self._start(ssh, name)
                return
            except StationError:
                if python or name == "py -3" or not self.reached:
                    raise

    def _start(self, ssh: str, python: str) -> None:
        source = Path(__file__).with_name("agent.py").read_text(encoding="ascii")
        self.key, self.port, self.reached = secrets.token_urlsafe(24), agent.free_port(), False
        there = random.randint(20000, 48000)             # below the ports that Linux and Windows give out by themselves
        target, _, port = ssh.partition(":")
        # no $, % or double quote inside: sh, cmd and PowerShell read this alike
        start = "import sys;exec(compile(sys.stdin.read(int(sys.stdin.readline())),'station','exec'))"
        command = [*ssh_program(), "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=5",
                   "-o", "ServerAliveCountMax=3", "-L", f"127.0.0.1:{self.port}:127.0.0.1:{there}", *(["-p", port] if port else []), "--", target, f'{python} -u -c "{start}"']
        self.log = tempfile.TemporaryFile()
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, start_new_session=not agent.WINDOWS, **agent.quiet())
        try:
            self._write(f"{len(source)}\n{source}" + json.dumps({"key": self.key, "port": there}) + "\n")
            said = self._answer()
            if said.get("needs") == "pyserial":
                self._write(json.dumps({"pyserial": _pyserial()}) + "\n")
                said = self._answer()
            if not said.get("port"):
                raise ValueError
        except (OSError, ValueError, AttributeError) as error:
            why = self.why()
            self.reached = self.process.poll() not in (None, 255)              # 255: ssh itself failed, else what it ran
            self.close()
            raise StationError(f"{ssh}: {why}") from error

    def _write(self, text: str) -> None:
        self.process.stdin.write(text.encode("ascii"))
        self.process.stdin.flush()

    def _answer(self) -> dict[str, Any]:
        told: list[bytes] = []
        reader = threading.Thread(target=lambda: told.append(self.process.stdout.readline()), daemon=True)
        reader.start()
        reader.join(30)
        return json.loads(told[0] if told else b"")

    def why(self) -> str:
        try:
            self.process.wait(1)
        except subprocess.TimeoutExpired:
            pass
        self.log.seek(0)
        text = self.log.read().decode("utf-8", "replace").strip()
        if "Host key verification failed" in text:
            return "this computer has never been there, or its key has changed. Run ssh to it once in a terminal and compare the key"
        if "Permission denied" in text:
            return "SSH does not let you in without a password. Set up a key once: ssh-copy-id"
        if self.process.poll() in (126, 127, 9009) or "not found" in text or "not recognized" in text:       # as sh and cmd say it
            return "there is no Python 3 on that computer, or SSH does not find it: name it under 'another Python there'"
        return text.splitlines()[-1] if text else "it does not answer"

    def alive(self) -> bool:
        return self.process.poll() is None

    def close(self) -> None:
        for pipe in (self.process.stdin, self.process.stdout):
            try:
                pipe.close()                             # the agent there ends with its input
            except (OSError, ValueError):
                pass
        try:
            self.process.wait(3)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.log.close()


_tunnels: dict[str, Tunnel] = {}
_tunnels_lock = threading.Lock()                         # one after the other: two asking at once start one agent


@atexit.register
def close_all() -> None:
    for plug in list(plugs.values()):
        plug.close()
    for f in list(forwards.values()):
        f.close()
    with _tunnels_lock:
        for tunnel in _tunnels.values():
            tunnel.close()
        _tunnels.clear()


def _place(name: str) -> tuple[str, int, str]:
    one = _load()["stations"].get(name)
    if one is None:
        raise StationError(f"this computer knows no station {name}: add it in the Hardware workspace, or with embeddyn station add")
    if not one.get("ssh"):
        return one["host"], int(one["port"]), one["key"]
    with _tunnels_lock:
        tunnel = _tunnels.get(name)
        if tunnel is None or not tunnel.alive():
            if tunnel is not None:
                tunnel.close()
            tunnel = _tunnels[name] = Tunnel(one["ssh"], one.get("python", ""))
        return "127.0.0.1", tunnel.port, tunnel.key


# -- asking ------------------------------------------------------------------------------------------------------------------------------
def _ask(host: str, port: int, key: str, body: dict[str, Any], more: bytes, timeout: float) -> tuple[socket.socket, Any, dict[str, Any]]:
    sock = socket.create_connection((host, port), timeout=min(timeout, 8))
    try:
        sock.settimeout(timeout)
        lively(sock)
        file = sock.makefile("rb")
        hello = agent.line_of(file, agent.LONGEST)
        if not isinstance(hello, dict) or "station" not in hello:
            raise ValueError
        s, c, text = str(hello["nonce"]), secrets.token_hex(16), json.dumps({"as": socket.gethostname(), **body})
        sock.sendall(json.dumps({"nonce": c, "mac": mac(key, "client", s, c, text), "body": text}).encode() + b"\n")
        for k in range(0, len(more), 1 << 16):
            sock.sendall(more[k:k + (1 << 16)])
        said = agent.line_of(file, _LONGEST_ANSWER)
        if "mac" not in said:
            raise StationError(str(said.get("error") or "the station refuses"))
        if not hmac.compare_digest(mac(key, "station", s, c, str(said["body"])), str(said["mac"])):
            raise StationError("what answers there is not the station this computer was paired with")
        answer = json.loads(said["body"])
        if not answer.get("ok"):
            raise StationError(str(answer.get("error") or "the station refuses"))
        return sock, file, answer
    except BaseException:
        end(sock)
        raise


def open_stream(name: str, body: dict[str, Any], more: bytes = b"", timeout: float = 30.0) -> tuple[socket.socket, Any, dict[str, Any]]:
    """(socket, its buffered reader, the answer): the bytes that follow go both ways until one side closes."""
    host, port, key = _place(name)
    try:
        return _ask(host, port, key, body, more, timeout)
    except StationError as error:
        raise StationError(f"{name}: {error}") from error
    except (ValueError, KeyError, agent.Refused) as error:
        raise StationError(f"{name}: what answers at {host}:{port} is no station") from error
    except OSError as error:
        raise StationError(f"{name} does not answer. Is that computer on, in the VPN, and does its station run? ({error})") from error


def ask(name: str, do: str, /, more: bytes = b"", timeout: float = 30.0, **values: Any) -> dict[str, Any]:
    sock, _, answer = open_stream(name, {**values, "do": do}, more, timeout)
    end(sock)
    return answer


def devices(name: str) -> dict[str, Any]:
    """What is plugged in there, with addresses that can be used here."""
    started = time.monotonic()
    info = ask(name, "info")
    trip = time.monotonic() - started
    found = ask(name, "devices")["devices"]
    for d in found:
        d["there"], d["address"] = d["address"], f"{SCHEME}{name}/{d['address']}"
        d["station"] = name
        if d.get("away"):
            d["note"] = "another computer has it over USB/IP"
        if d.get("user"):
            d["note"] = "; ".join(filter(None, [d.get("note"), f"in use by {d['user']}"]))
    return {"info": {**info, "seconds": round(trip, 3)}, "devices": found}


def flash(name: str, file: Path | str, data: bytes | None = None, chip: str = "", probe: str = "", board: str = "", offset: str = "", keep: bool = False) -> dict[str, Any]:
    """A firmware into the chip on a probe there (``chip``, as in STM32L476RG or target/rp2040.cfg), or into an FPGA ``board`` of openFPGALoader."""
    file = Path(file)
    data = file.read_bytes() if data is None else data
    body: dict[str, Any] = {"name": file.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if board:
        body.update(how="fpga", board=board, keep=keep)
    else:
        if file.suffix.lower() not in (".elf", ".hex", ".bin", ".axf"):
            raise StationError("a firmware for a chip is an .elf, .axf, .hex or .bin file")
        body.update(address=probe, target=target_of(chip), offset=offset)
    return ask(name, "flash", data, timeout=360.0, **body)


def target_of(chip: str) -> str:
    chip = chip.strip()
    if chip.startswith("target/"):
        return chip
    from ..stm32debug import family
    found = family(chip) if chip else None
    if found is None or not found.target:
        raise StationError(f"{chip or 'the chip'}: name an STM32 such as STM32L476RG, or a target file of OpenOCD such as target/rp2040.cfg")
    return found.target


# -- a port here for something there -------------------------------------------------------------------------------------------------------
class Forward:
    """A port of this computer (this computer alone) that leads to something at a station. ``body`` is asked for every connection."""

    def __init__(self, station: str, what: str, title: str, body: dict[str, Any] | None = None, held: Any = None, port: int = 0) -> None:
        self.id, self.station, self.what, self.title, self.body, self.held = secrets.token_hex(4), station, what, title, body, held
        self.error, self.closed = "", False
        self.listener = socket.create_server(("127.0.0.1", port))
        self.port = self.listener.getsockname()[1]
        forwards[self.id] = self
        threading.Thread(target=self._accept, name=f"station-{what}", daemon=True).start()
        if held is not None:
            threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self) -> None:
        """The session there is held by a connection: when that ends, the ports are gone."""
        try:
            while self.held.recv(1024):
                pass
        except OSError:
            pass
        if not self.closed:
            self.error = f"{self.station}: the connection ended"
            self.close()

    def _accept(self) -> None:
        while not self.closed:
            try:
                sock, _ = self.listener.accept()
            except OSError:
                return
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self._one, args=(sock,), daemon=True).start()

    def _one(self, sock: socket.socket) -> None:
        try:
            other, file, _ = open_stream(self.station, dict(self.body or {}))
            other.settimeout(None)
            early = file.peek() if _waiting(file, other) else b""     # what came right behind the answer is in the reader already
            if early:
                sock.sendall(file.read1(len(early)))
        except (StationError, OSError) as error:
            self.error = str(error)
            end(sock)
            return
        self.error = ""
        join(sock, other)

    def close(self) -> None:
        self.closed = True
        forwards.pop(self.id, None)
        end(self.listener)
        if self.held is not None:
            end(self.held)

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "station": self.station, "what": self.what, "title": self.title, "port": self.port, "error": self.error,
                "address": f"rfc2217://127.0.0.1:{self.port}" if self.what == "serial" else f"127.0.0.1:{self.port}"}


def _waiting(file: Any, sock: socket.socket) -> bool:
    """Whether the buffered reader holds bytes already; looking never waits for the network."""
    sock.setblocking(False)
    try:
        return bool(file.peek(1))
    except (BlockingIOError, OSError, ValueError):
        return False
    finally:
        sock.setblocking(True)


forwards: dict[str, Forward] = {}
plugs: dict[str, Plug] = {}


def debug(name: str, probe: str, chip: str, reset: str = "none", ports: tuple[str, ...] = ("gdb", "tcl")) -> dict[str, Forward]:
    """OpenOCD there, its ports here: {"gdb": Forward, ...}. Closing one of them ends all."""
    sock, _, answer = open_stream(name, {"do": "probe", "address": probe, "target": target_of(chip), "reset": reset})
    sock.settimeout(None)
    made: dict[str, Forward] = {}
    title = f"{chip} on {name}"
    try:
        for what in ports:
            made[what] = Forward(name, what, title, {"do": "join", "session": answer["session"], "port": what}, sock)
    except BaseException:
        end(sock)
        for f in made.values():
            f.close()
        raise
    return made


class SerialForward(Forward):
    """A serial port there as RFC 2217 here (speed, DTR and RTS too): esptool, PlatformIO and every pyserial program take the address."""

    def __init__(self, station: str, device: str, title: str, baud: int = 115200) -> None:
        self.device, self.baud, self.busy = device, baud, threading.Lock()
        super().__init__(station, "serial", title)

    def _one(self, sock: socket.socket) -> None:
        import serial
        from serial.rfc2217 import PortManager

        from .protocol_station import Serial
        if not self.busy.acquire(blocking=False):
            end(sock)
            return
        port = None
        try:
            port = Serial(f"{SCHEME}{self.station}/{self.device}", self.baud, timeout=0.05)
            self.error, sending = "", threading.Lock()

            class Out:
                @staticmethod
                def write(data: bytes) -> None:
                    with sending:
                        sock.sendall(data)
            manager, over = PortManager(port, Out), threading.Event()

            def out() -> None:
                try:
                    while not over.is_set():
                        data = port.read(max(1, port.in_waiting))
                        if data:
                            Out.write(b"".join(manager.escape(data)))
                except (OSError, serial.SerialException):
                    end(sock)
            reader = threading.Thread(target=out, daemon=True)
            reader.start()
            try:
                while data := sock.recv(4096):
                    port.write(b"".join(manager.filter(data)))
            finally:
                over.set()
                reader.join(2)
        except (OSError, ValueError, StationError, serial.SerialException) as error:
            if port is None:
                self.error = str(error)
        finally:
            if port is not None:
                port.close()
            end(sock)
            self.busy.release()


def _usb_way(name: str) -> Forward:
    return next((f for f in forwards.values() if f.station == name and f.what == "usbip"), None) or Forward(name, "usbip", "Whole USB devices", {"do": "usbip"})


def lend(name: str, device: str, on: bool = True) -> str:
    """The station shares a USB device, after it has installed what that needs. The person there has to agree, so it can take minutes.
    Returns the place of the device on the USB bus there."""
    try:
        return str(ask(name, "lend", timeout=agent.LEND_WAITS + 30, address=device, on=on)["bus"])
    except StationError as error:
        if "does not know 'lend'" in str(error):
            raise StationError(f"{name} has an older embeddyn, which cannot do this by itself. Update it there and share that computer again") from error
        raise


def plug_impossible() -> str:
    """Why this computer cannot take a USB device by itself, or nothing."""
    if agent.WINDOWS:
        return "Windows needs a USB/IP client with a driver on this computer, which the Lab does not install"
    if not sys.platform.startswith("linux"):
        return "only Linux and Windows can take a USB device of another computer"
    if not Path("/usr/bin/python3").exists():
        return "this needs /usr/bin/python3"
    return "" if os.geteuid() == 0 or shutil.which("pkexec") else "this needs pkexec, which asks for the administrator's password"


class Plug:
    """A USB device of a station in this computer: plugged in once the password was given, until :meth:`close` or the end of the Lab."""

    def __init__(self, station: str, bus: str, device: str, title: str) -> None:
        if why := plug_impossible():
            raise StationError(why)
        if not re.match(r"^\d+-\d+(\.\d+)*$", bus):
            raise StationError(f"{bus!r} is no place on a USB bus")
        for p in [p for p in plugs.values() if (p.station, p.bus) == (station, bus)]:
            if p.state != "over":
                raise StationError(f"{title} is plugged in here already")
            plugs.pop(p.id, None)                        # that one failed
        self.id, self.station, self.bus, self.device, self.title = secrets.token_hex(4), station, bus, device, title
        self.state, self.error, self.closing = "asks", "", False                # asks, plugged, lost, over
        self.way = _usb_way(station)
        self.process = subprocess.Popen([*([] if os.geteuid() == 0 else ["pkexec"]), "/usr/bin/python3", "-I", str(PLUG), str(self.way.port), bus],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        plugs[self.id] = self
        threading.Thread(target=self._follow, name="usb plug", daemon=True).start()

    def _follow(self) -> None:
        assert self.process.stdout and self.process.stderr
        for line in self.process.stdout:
            self.state = line.strip()
        said, code = self.process.stderr.read().strip().splitlines(), self.process.wait()
        self.state = "over"
        if code and not self.closing:
            self.error = "no password was given, so it was not plugged in" if code in (126, 127) else self.way.error or (said or ["this computer did not take the device"])[-1]
        if not self.error:
            plugs.pop(self.id, None)
        if not any(p.way is self.way and p.state != "over" for p in list(plugs.values())):
            self.way.close()

    def close(self) -> None:
        self.closing = True
        plugs.pop(self.id, None)
        try:
            assert self.process.stdin
            self.process.stdin.close()                   # the helper gives the device back
            self.process.wait(5)
        except (OSError, subprocess.TimeoutExpired):     # it still waits for the password
            try:
                self.process.terminate()
            except OSError:
                pass

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "station": self.station, "device": self.device, "title": self.title, "state": self.state, "error": self.error}


def unplug(ident: str) -> None:
    """Gives a device back. On Linux the kernel there holds it until it is told otherwise."""
    if (plug := plugs.get(ident)) is None:
        return
    given = plug.state in ("plugged", "lost")
    plug.close()
    if given and ask(plug.station, "info")["system"] != "win32":
        lend(plug.station, plug.device, False)


def whole_usb(name: str, bus: str) -> dict[str, Any]:
    """A USB device there as one that is plugged in here (USB/IP): any program and driver can use it. Both ends need administrator rights,
    so these are commands for the person; the way between the computers is a Forward."""
    info = ask(name, "info")
    if not bus and info["system"] == "win32":
        return {"windows": True, "there": ["winget install usbipd"], "away": False, "undo": "", "here": [], "again": "", "here_windows": agent.WINDOWS}
    if not re.match(r"^\d+-\d+(\.\d+)*$", bus):          # it goes into a command of the administrator
        raise StationError(f"{bus!r} is no place on a USB bus")
    one = next((d for d in ask(name, "devices")["devices"] if d.get("bus") == bus), None)
    if one is None:
        raise StationError(f"{name}: nothing is plugged in at {bus} any more")
    windows, there = info["system"] == "win32", []
    if not info["usbip"]:
        there.append("winget install usbipd" if windows else "sudo modprobe usbip-host && sudo usbipd -D")
    if not one.get("shared"):
        there.append(f"usbipd bind --busid {bus}" if windows else f"sudo usbip bind -b {bus}")
    f = _usb_way(name) if info["usbip"] else None
    attach = f and f"{'usbip.exe' if agent.WINDOWS else 'usbip'} --tcp-port {f.port} attach -r 127.0.0.1 -b {bus}"
    return {"windows": windows, "there": there, "away": bool(one.get("away")), "undo": f"usbipd unbind --busid {bus}" if windows else f"sudo usbip unbind -b {bus}",
            "here_windows": agent.WINDOWS, "here": [attach if agent.WINDOWS else f"sudo modprobe vhci-hcd && sudo {attach}"] if f else [],
            # a board that restarts into its bootloader is unplugged and plugged in for USB: fetch it again
            "again": f"sudo sh -c 'modprobe vhci-hcd; while :; do {attach} 2>/dev/null; sleep 2; done'" if f and not agent.WINDOWS else ""}


def forward(name: str, device: str, title: str = "", chip: str = "") -> list[Forward]:
    """The device there for other programs here: a serial port, a probe (GDB and Tcl), an instrument in the network."""
    kind = "net" if device.startswith("net:") else "probe" if chip else "serial"
    if kind == "probe":
        return list(debug(name, device, chip, reset="").values())
    if kind == "serial":
        ask(name, "info")                                # says now that nobody is there, not when a program comes
        return [SerialForward(name, device, title or device)]
    body = {"do": kind, "address": device}
    end(open_stream(name, body)[0])                      # and that nothing answers behind it
    return [Forward(name, kind, title or device, body)]


# -- CAN ---------------------------------------------------------------------------------------------------------------------------------
class CanBus:
    """A CAN adapter there, with what hil/real.py uses of python-can's Bus."""

    def __init__(self, address: str, bitrate: int = 500000) -> None:
        import struct
        name, device = split(address)
        self.sock, self.file, _ = open_stream(name, {"do": "can", "address": device, "bitrate": bitrate})
        self.sock.settimeout(None)
        self.frames: deque[Any] = deque(maxlen=20000)
        self.error, self._struct = "", struct.Struct("<IBB")
        threading.Thread(target=self._listen, name="station-can", daemon=True).start()

    def _listen(self) -> None:
        import can
        try:
            while len(head := self.file.read(6)) == 6:
                ident, size, flags = self._struct.unpack(head)
                data = self.file.read(size)
                self.frames.append(can.Message(timestamp=time.time(), arbitration_id=ident & (0x1FFFFFFF if ident & 0x80000000 else 0x7FF), data=data, is_extended_id=bool(ident & 0x80000000),
                                               is_remote_frame=bool(ident & 0x40000000), is_error_frame=bool(ident & 0x20000000), is_fd=bool(flags & 0x80), check=False))
        except (OSError, ValueError):
            pass
        self.error = self.error or "the connection to the station ended"

    def recv(self, timeout: float | None = 0) -> Any:
        import can
        if self.frames:
            return self.frames.popleft()
        if self.error:
            raise can.CanOperationError(self.error)
        if timeout:
            time.sleep(min(timeout, 0.01))
        return self.frames.popleft() if self.frames else None

    def send(self, frame: Any, timeout: float | None = None) -> None:
        import can
        ident = frame.arbitration_id | (0x80000000 if frame.is_extended_id else 0) | (0x40000000 if frame.is_remote_frame else 0)
        data = b"" if frame.is_remote_frame else bytes(frame.data)
        try:
            self.sock.sendall(self._struct.pack(ident, len(data), 0x80 if frame.is_fd else 0) + data)
        except OSError as error:
            raise can.CanOperationError(f"the connection to the station ended: {error}") from error

    def shutdown(self) -> None:
        self.error = "closed"
        end(self.sock)


# -- who is there -------------------------------------------------------------------------------------------------------------------------
def peers() -> list[dict[str, Any]]:
    """The computers of the Tailscale network that are on now. Asks the Tailscale of this computer, nobody else."""
    program = agent.tailscale()
    try:
        found = json.loads(agent.run([program, "status", "--json"]) or "{}") if program else {}
    except ValueError:
        return []
    out = []
    for p in (found.get("Peer") or {}).values():
        ips = p.get("TailscaleIPs") or []
        if p.get("Online") and ips and str(p.get("OS", "")).lower() in ("linux", "windows", "macos"):
            out.append({"name": p.get("HostName") or ips[0], "address": ips[0], "system": p.get("OS", "")})
    return sorted(out, key=lambda p: p["name"].lower())


def parse_shared(items: list[str]) -> dict[str, tuple[str, int]]:
    """["scope=192.168.5.20:5025"] -> {"scope": ("192.168.5.20", 5025)}"""
    out = {}
    for item in items:
        name, _, where = item.partition("=")
        parts = urlsplit("//" + where)
        try:
            host, port = parts.hostname, parts.port
        except ValueError:
            host = port = None
        if not _NAME.match(name) or not host or not port:
            raise StationError(f"{item}: write it as name=address:port, such as scope=192.168.5.20:5025")
        out[name] = (host, port)
    return out


# -- this computer as a station -----------------------------------------------------------------------------------------------------------
def own_settings(given: dict[str, Any] | None = None) -> dict[str, Any]:
    """How the Lab shares this computer: the addresses (none: those of the VPN), the port, the instruments as name=address:port. ``given`` is kept."""
    if given is None:
        kept = _load()["serve"]
        return {"listen": [str(a) for a in kept.get("listen") or []], "port": int(kept.get("port") or PORT), "shared": [str(s) for s in kept.get("shared") or []]}
    try:
        port = int(given.get("port") or PORT)
    except (TypeError, ValueError):
        port = 0
    if not 0 < port < 65536:
        raise StationError("a port is a number from 1 to 65535")
    made = {"listen": [a for a in (str(a).strip() for a in given.get("listen") or []) if a], "port": port,
            "shared": [s for s in (str(s).strip() for s in given.get("shared") or []) if s]}
    parse_shared(made["shared"])
    _keep({**_load(), "serve": made})
    return made


def own_key(fresh: bool = False) -> str:
    """The key of this computer's own station: made once, kept for this user alone."""
    from ...services import data_dir
    path = data_dir() / "station.key"
    if path.is_file() and not fresh:
        key = path.read_text(encoding="ascii").strip()
        if len(key) >= 16:
            return key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    key = secrets.token_urlsafe(24)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as f:
        f.write(key + "\n")
    return key


def serve(listen: list[str] | None = None, port: int = PORT, shared: dict[str, tuple[str, int]] | None = None, fresh: bool = False, say: Any = lambda text: None) -> tuple[agent.Station, list[str]]:
    """Starts it, on the addresses of the VPN when none is named. (the station, the pairing lines)"""
    hosts = listen or agent.vpn_addresses()
    if not hosts:
        raise StationError("no VPN is connected on this computer. Connect it, or name the address to listen on (--listen)")
    if any(h in ("0.0.0.0", "::", "*", "") for h in hosts):
        raise StationError("name one address of the private network: on all of them the station would be open to every network this computer is in")
    from ..stm32debug import openocd, scripts
    if openocd() and not os.environ.get("OPENOCD_BIN"):
        os.environ["OPENOCD_BIN"] = str(openocd())
    if scripts() and not os.environ.get("OPENOCD_SCRIPTS"):
        os.environ["OPENOCD_SCRIPTS"] = str(scripts())
    station = agent.Station(own_key(fresh), shared=shared, bench=agent.bench_maker(), say=say)
    lines = []
    try:
        for host in hosts:
            lines.append(pairing(host, station.listen(host, port), station.key))
    except OSError as error:
        station.close()
        if error.errno == errno.EADDRINUSE:
            raise StationError(f"port {port} of {host} is in use: perhaps `embeddyn station serve` or another Lab shares this computer already. End it, or take another port") from error
        raise StationError(f"{host}:{port} cannot be used: {error}") from error
    return station, lines
