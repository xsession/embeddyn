"""The station: what is plugged into this computer, for paired computers of the same private network.

This file stands alone (Python 3.8 or later, no other package needed on Linux), because it is also sent over SSH to a computer that has
no embeddyn. It opens nothing before somebody asks for it, and one device has one user at a time.

A connection begins with a proof on both sides that they know the key; the key itself is never sent:

    station:  {"station": 1, "nonce": S}
    client:   {"nonce": C, "mac": HMAC(key, "client" S C body), "body": "{\\"do\\": ...}"}
    station:  {"mac": HMAC(key, "station" S C body), "body": "{\\"ok\\": true, ...}"}

What follows depends on ``do``: nothing, or bytes in both directions. The bytes are not encrypted here: the VPN or SSH does that. Who has
the key can flash and debug boards, and OpenOCD runs commands on this computer: give it only to whom you would give a login.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import selectors
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

VERSION = 1
WINDOWS = os.name == "nt"
PORT = 48620
LONGEST = 1 << 20                                        # of a request; an answer may be longer
LARGEST = 256 << 20                                      # of a firmware
USERS = 64                                               # connections at a time
STLINK = {"3744": "ST-LINK/V1", "3748": "ST-LINK/V2", "374b": "ST-LINK/V2-1", "374a": "ST-LINK/V2-1", "3752": "ST-LINK/V2-1", "374d": "STLINK-V3", "374e": "STLINK-V3E",
          "374f": "STLINK-V3S", "3753": "STLINK-V3", "3754": "STLINK-V3", "3757": "STLINK-V3PWR"}
MAKERS = {"2341": "Arduino", "2a03": "Arduino", "1a86": "CH340 USB serial (many Arduino and ESP boards)", "10c4": "CP210x USB serial (many ESP32 boards)",
          "0403": "FTDI USB serial", "303a": "Espressif board", "2e8a": "Raspberry Pi Pico", "16c0": "Teensy", "239a": "Adafruit board", "1366": "SEGGER J-Link", "1915": "Nordic board"}


class Refused(Exception):
    """The reason in words, for the person at the other end."""


# -- what is plugged in ------------------------------------------------------------------------------------------------------------
def _read(path):
    try:
        with open(path, errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def run(command, timeout=8):
    """What a program says; "" when it is not there or fails. No console window flashes up on Windows."""
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, **quiet()).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def quiet():
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}


def program(name, *places):
    """Where a program is: on the path, else where its installer for Windows or macOS puts it."""
    return shutil.which(name) or next((p for p in (os.path.expandvars(p) for p in places) if os.path.isfile(p)), None)


def tailscale():
    return program("tailscale", r"%ProgramFiles%\Tailscale\tailscale.exe", "/Applications/Tailscale.app/Contents/MacOS/Tailscale")


def usbipd():
    return program("usbipd", r"%ProgramFiles%\usbipd-win\usbipd.exe") if WINDOWS else None


# DEVPROPKEYs of devpkey.h
REPORTED = ("540b947e-8b40-45bc-a8a2-6a0b894cbda2", 4)          # what the device calls itself
DESCRIBED, SERVICE = ("a45c254e-df1c-4efd-8020-67d146a850e0", 2), ("a45c254e-df1c-4efd-8020-67d146a850e0", 6)


def present_windows(enumerator="USB"):
    """[(instance id, {REPORTED: text, ...})] of the devices that are plugged into a Windows computer. Needs no rights, opens none."""
    import ctypes
    import uuid

    class Key(ctypes.Structure):
        _fields_ = [("guid", ctypes.c_ubyte * 16), ("pid", ctypes.c_ulong)]
    api = ctypes.WinDLL("cfgmgr32")
    flags, size = 0x1 | 0x100, ctypes.c_ulong()                 # CM_GETIDLIST_FILTER_ENUMERATOR | _PRESENT
    if api.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), ctypes.c_wchar_p(enumerator), flags):
        return []
    text = ctypes.create_unicode_buffer(size.value + 1)
    if api.CM_Get_Device_ID_ListW(ctypes.c_wchar_p(enumerator), text, size, flags):
        return []
    out = []
    for ident in filter(None, text[:].split("\0")):
        node, told = ctypes.c_ulong(), {}
        if api.CM_Locate_DevNodeW(ctypes.byref(node), ctypes.c_wchar_p(ident), 0):
            continue
        for what in (REPORTED, DESCRIBED, SERVICE):
            key = Key((ctypes.c_ubyte * 16)(*uuid.UUID(what[0]).bytes_le), what[1])
            kind, room, data = ctypes.c_ulong(), ctypes.c_ulong(1024), ctypes.create_string_buffer(1024)
            if not api.CM_Get_DevNode_PropertyW(node, ctypes.byref(key), ctypes.byref(kind), data, ctypes.byref(room), 0):
                told[what] = data.raw[:room.value].decode("utf-16-le", "replace").rstrip("\0")
        out.append((ident, told))
    return out


def usb_windows(present, state=""):
    """The USB devices of a Windows computer, with what ``usbipd state`` of usbipd-win tells, if it is installed:
    {"Devices": [{"BusId", "Description", "InstanceId", "PersistedGuid", "ClientIPAddress"}]}."""
    try:
        listed = [d for d in json.loads(state or "{}").get("Devices") or [] if d.get("BusId")]        # the others were shared once and are not plugged in
    except (ValueError, AttributeError):
        listed = []
    told, known, out = dict((i.upper(), t) for i, t in present), {}, []
    for d in listed:
        known[str(d.get("InstanceId") or "").upper()] = d
    for ident in list(known) + [i for i in told if i not in known]:
        m = re.match(r"^USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})\\(.*)$", ident)        # with &MI_ it is a part of a device
        if not m:
            continue
        d, t = known.get(ident, {}), told.get(ident, {})
        out.append({"bus": str(d.get("BusId") or ""), "vendor": m[1].lower(), "product": m[2].lower(), "maker": "", "name": t.get(REPORTED) or str(d.get("Description") or "") or t.get(DESCRIBED, ""),
                    "serial": "" if "&" in m[3] else m[3], "hub": "HUB" in t.get(SERVICE, "").upper(), "path": ident, "shared": bool(d.get("PersistedGuid")), "away": bool(d.get("ClientIPAddress"))})
    return out


def usb(base="/sys/bus/usb/devices"):
    out = []
    if WINDOWS:
        return usb_windows(present_windows(), run([usbipd(), "state"]) if usbipd() else "")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        at = os.path.join(base, name)
        if ":" in name or name.startswith("usb") or not _read(at + "/idVendor"):
            continue
        out.append({"bus": name, "vendor": _read(at + "/idVendor"), "product": _read(at + "/idProduct"), "maker": _read(at + "/manufacturer"),
                    "name": _read(at + "/product"), "serial": _read(at + "/serial"), "hub": _read(at + "/bDeviceClass") == "09", "path": os.path.realpath(at),
                    "shared": os.path.exists("/sys/bus/usb/drivers/usbip-host/" + name), "away": False})
    return out


def _adapter(d):
    """The interface file OpenOCD has for a debug probe; "" when the device is none."""
    if d["vendor"] == "0483" and d["product"] in STLINK:
        return "interface/stlink.cfg"
    if d["vendor"] == "1366":
        return "interface/jlink.cfg"
    if d["vendor"] == "303a" and d["product"] == "1001":
        return "interface/esp_usb_jtag.cfg"
    return "interface/cmsis-dap.cfg" if "cmsis-dap" in d["name"].lower() or d["vendor"] + d["product"] in ("0d280204", "2e8a000c") else ""


def serial_ports():
    out = []
    if sys.platform.startswith("linux"):
        known = usb()
        for name in sorted(os.listdir("/sys/class/tty")) if os.path.isdir("/sys/class/tty") else []:
            place = os.path.realpath("/sys/class/tty/%s/device" % name)
            if not name.startswith(("ttyUSB", "ttyACM", "ttyAMA", "rfcomm")) or not os.path.exists("/dev/" + name):
                continue
            d = next((d for d in known if place.startswith(d["path"] + "/")), None)
            out.append({"port": "/dev/" + name, "serial": d["serial"] if d else "", "usb": d["vendor"] + ":" + d["product"] if d else "", "bus": d["bus"] if d else "",
                        "name": (d and (d["name"] or MAKERS.get(d["vendor"]))) or name, "maker": (d and (MAKERS.get(d["vendor"]) or d["maker"])) or ""})
    else:
        try:
            from serial.tools import list_ports
        except ImportError:
            return []
        known = usb()
        for p in sorted(list_ports.comports(), key=lambda p: p.device):
            fits = [d["bus"] for d in known if p.vid is not None and (d["vendor"], d["product"]) == ("%04x" % p.vid, "%04x" % p.pid) and d["serial"] in ("", p.serial_number)]
            out.append({"port": p.device, "serial": p.serial_number or "", "usb": "%04x:%04x" % (p.vid, p.pid) if p.vid is not None else "", "bus": fits[0] if len(fits) == 1 else "",
                        "name": p.product or p.description or p.device, "maker": p.manufacturer or ""})
    for p in out:
        alone = p["serial"] and re.match(r"^[\w.-]+$", p["serial"]) and sum(q["serial"] == p["serial"] for q in out) == 1
        p.update(kind="serial", address="usb:" + p["serial"] if alone else p["port"],
                 note="it has a protocol of its own, not lines of text" if p["usb"] == "1915:c00a" else "")
    return out


def can_adapters(base="/sys/class/net"):
    out = []
    if not sys.platform.startswith("linux"):             # no SocketCAN: what the makers' drivers tell python-can
        try:
            import can
            found = can.detect_available_configs(interfaces=["pcan", "kvaser", "vector", "ixxat", "gs_usb"])
        except Exception:                                # noqa: BLE001 - not installed, or a driver that fails
            return []
        for c in found:
            if "virtual" not in str(c).lower():
                out.append({"kind": "can", "address": "%s:%s" % (c["interface"], c["channel"]), "name": "CAN adapter %s %s" % (c["interface"], c["channel"]), "up": True, "note": "", "config": dict(c)})
        return out
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        if _read("%s/%s/type" % (base, name)) == "280":              # ARPHRD_CAN
            up = bool(int(_read("%s/%s/flags" % (base, name)) or "0", 16) & 1)
            out.append({"kind": "can", "address": name, "name": "CAN adapter " + name, "up": up,
                        "note": "" if up else "it is off. On that computer: sudo ip link set %s up type can bitrate 500000" % name})
    return out


def can_socket(name):
    bus = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
    try:
        bus.setsockopt(socket.SOL_CAN_RAW, socket.CAN_RAW_FD_FRAMES, 1)
        bus.bind((name,))
    except OSError:
        bus.close()
        raise
    return bus


class SocketCan:
    """Frames as (identifier with SocketCAN's flag bits, flags, data); 0x80 in the flags: CAN FD."""

    def __init__(self, name):
        self.bus = can_socket(name)
        self.bus.settimeout(0.2)

    def recv(self):
        try:
            frame = self.bus.recv(72)
        except socket.timeout:
            return None
        ident, size, flags = struct.unpack("=IBB", frame[:6])
        return ident, flags | (0x80 if len(frame) == 72 else 0), frame[8:8 + size]

    def send(self, ident, flags, data):
        self.bus.send(struct.pack("=IBBxx", ident, len(data), flags & 0x7F) + data.ljust(64 if flags & 0x80 else 8, b"\0"))

    def close(self):
        self.bus.close()


class DriverCan:
    """The same through python-can, for Windows and macOS."""

    def __init__(self, config, bitrate):
        import can
        self.can = can
        self.bus = can.Bus(**{**config, "bitrate": bitrate})

    def recv(self):
        try:
            m = self.bus.recv(0.2)
        except self.can.CanError as error:
            raise OSError(str(error))
        if m is None:
            return None
        ident = m.arbitration_id | (0x80000000 if m.is_extended_id else 0) | (0x40000000 if m.is_remote_frame else 0) | (0x20000000 if m.is_error_frame else 0)
        return ident, 0x80 if m.is_fd else 0, bytes(m.data)

    def send(self, ident, flags, data):
        extended = bool(ident & 0x80000000)
        try:
            self.bus.send(self.can.Message(arbitration_id=ident & (0x1FFFFFFF if extended else 0x7FF), is_extended_id=extended, is_remote_frame=bool(ident & 0x40000000), is_fd=bool(flags & 0x80), data=data), timeout=0.2)
        except (self.can.CanError, ValueError) as error:
            raise OSError(str(error))

    def close(self):
        self.bus.shutdown()


# -- a serial port without pyserial (Linux, macOS) ----------------------------------------------------------------------------------
class Port:
    def __init__(self, path, baud):
        try:
            import serial
        except ImportError:
            serial = None
        self.py = None
        if serial is not None:
            try:
                self.py = serial.Serial(path, baud, timeout=0.05, exclusive=None if WINDOWS else True)
            except (serial.SerialException, ValueError, OSError) as error:
                raise Refused(self._why(path, str(error)))
            return
        if WINDOWS:
            raise Refused("serial ports of a Windows computer need pyserial there: pip install pyserial")
        import fcntl
        import termios
        import tty
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError as error:
            raise Refused(self._why(path, str(error)))
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            tty.setraw(self.fd)
            a = termios.tcgetattr(self.fd)
            a[2] = (a[2] | termios.CLOCAL | termios.CREAD) & ~(termios.CSTOPB | termios.PARENB | getattr(termios, "CRTSCTS", 0))
            termios.tcsetattr(self.fd, termios.TCSANOW, a)
            self.line({"baudrate": baud})
        except (OSError, termios.error) as error:
            os.close(self.fd)
            raise Refused(self._why(path, str(error)))
        except Refused:
            os.close(self.fd)
            raise

    @staticmethod
    def _why(path, text):
        if WINDOWS and ("ermission" in text or "denied" in text):         # Windows says so when somebody has the port already
            return "%s is in use by another program there" % path
        if "ermission" in text:
            return "the user of the station may not open %s. On that computer: sudo usermod -aG dialout $USER, then log in again" % path
        if "xclusively lock" in text or "unavailable" in text or "busy" in text.lower():
            return "%s is in use by another program there" % path
        return "%s cannot be opened: %s" % (path, text)

    def line(self, given):
        """Speed, form of the bytes and the lines DTR and RTS, by pyserial's names."""
        allowed = {"baudrate": int, "bytesize": int, "parity": str, "stopbits": float, "dtr": bool, "rts": bool, "break_condition": bool}
        given = {k: allowed[k](v) for k, v in given.items() if k in allowed}
        if self.py is not None:
            for key, value in given.items():
                setattr(self.py, key, value)
            return
        import fcntl
        import termios
        if "baudrate" in given:
            speed = getattr(termios, "B%d" % given["baudrate"], None)
            if speed is None:
                raise Refused("%d baud needs pyserial on that computer: pip install pyserial" % given["baudrate"])
            a = termios.tcgetattr(self.fd)
            a[4] = a[5] = speed
            termios.tcsetattr(self.fd, termios.TCSANOW, a)
        for key, bit in (("dtr", termios.TIOCM_DTR), ("rts", termios.TIOCM_RTS)):
            if key in given:
                fcntl.ioctl(self.fd, termios.TIOCMBIS if given[key] else termios.TIOCMBIC, struct.pack("I", bit))
        if given.get("bytesize", 8) != 8 or given.get("parity", "N") != "N" or given.get("stopbits", 1) != 1:
            raise Refused("other forms than 8N1 need pyserial on that computer: pip install pyserial")

    def read(self):
        if self.py is not None:
            return self.py.read(max(1, self.py.in_waiting))
        import select
        if not select.select([self.fd], [], [], 0.05)[0]:
            return b""
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return b""
        if not data:
            raise OSError("the device was unplugged")
        return data

    def write(self, data):
        if self.py is not None:
            self.py.write(data)
            return
        import select
        while data:
            select.select([], [self.fd], [], 1)
            try:
                data = data[os.write(self.fd, data):]
            except BlockingIOError:
                pass

    def close(self):
        if self.py is not None:
            self.py.close()
        else:
            os.close(self.fd)


# -- helpers for connections ----------------------------------------------------------------------------------------------------------
def lively(sock):
    """A computer that left the network is noticed in some 15 s, and lets go of what it had."""
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for name, value in (("TCP_KEEPIDLE", 5), ("TCP_KEEPINTVL", 3), ("TCP_KEEPCNT", 3), ("TCP_USER_TIMEOUT", 15000)):
        if hasattr(socket, name):
            try:
                sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), value)
            except OSError:
                pass


def line_of(file, longest):
    text = file.readline(longest + 1)
    if not text.endswith(b"\n"):
        raise Refused("the connection ended" if len(text) <= longest else "too long")
    return json.loads(text.decode("utf-8"))


def mac(key, side, s, c, body):
    return hmac.new(key.encode(), "\n".join((side, s, c, body)).encode("utf-8"), hashlib.sha256).hexdigest()


def end(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    sock.close()


def join(a, b):
    """Bytes in both directions until both sides have ended."""
    def one(source, sink):
        try:
            while True:
                data = source.recv(65536)
                if not data:
                    break
                sink.sendall(data)
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            for s in (a, b):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
    other = threading.Thread(target=one, args=(b, a), daemon=True)
    other.start()
    one(a, b)
    other.join()
    a.close()
    b.close()


def answers(port):
    try:
        socket.create_connection(("127.0.0.1", port), 0.3).close()
        return True
    except OSError:
        return False


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def vpn_addresses():
    """The addresses of this computer in private networks: Tailscale, WireGuard, OpenVPN, ZeroTier, NetBird."""
    out = []
    if WINDOWS:
        out = vpn_windows(run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ADDRESSES], 30))
    elif sys.platform == "darwin":
        for part in re.split(r"(?m)^(?=\S)", run(["ifconfig"])):
            if re.match(r"^(utun|tun|ppp|feth|zt)\d", part):
                out += re.findall(r"\binet (\d+\.\d+\.\d+\.\d+)", part)
    else:
        try:
            for link in json.loads(run(["ip", "-j", "addr"]) or "[]"):
                if re.match(r"^(tailscale|ts|wg|tun|utun|zt|nordlynx|wt|netbird|ppp)", link.get("ifname", "")):
                    out += [a["local"] for a in link.get("addr_info", []) if a.get("family") == "inet"]
        except ValueError:
            pass
    if not out and tailscale():
        out = [a for a in run([tailscale(), "ip", "-4"]).split() if re.match(r"^\d+\.\d+\.\d+\.\d+$", a)]
    return out


# address|name of the connection|its driver: the driver tells the kind, a WireGuard connection has the name of its file
ADDRESSES = ("Get-NetIPAddress -AddressFamily IPv4 | ForEach-Object { '{0}|{1}|{2}' -f $_.IPAddress, $_.InterfaceAlias, "
             "(Get-NetAdapter -InterfaceIndex $_.InterfaceIndex -IncludeHidden -ErrorAction SilentlyContinue).InterfaceDescription }")


def vpn_windows(text):
    out = []
    for line in text.splitlines():
        address, _, names = line.strip().partition("|")
        if re.match(r"^\d+\.\d+\.\d+\.\d+$", address) and not address.startswith(("169.254.", "127.")) and re.search(r"tailscale|wireguard|wintun|openvpn|tap-windows|zerotier|netbird|nordlynx", names, re.I):
            out.append(address)
    return out


def firewall(hosts, port):
    """The command that lets the VPN in on Windows, whose firewall refuses it otherwise. For an administrator, once."""
    return ("New-NetFirewallRule -DisplayName 'embeddyn station' -Direction Inbound -Action Allow -Protocol TCP -LocalAddress %s -LocalPort %d" % (",".join(hosts), port)) if WINDOWS else ""


# -- a whole USB device for another computer (USB/IP) ----------------------------------------------------------------------------------
LEND_WAITS = 900                                         # s: somebody has to agree, and the program is fetched
LEND_FAILS = {10: "usbipd-win could not be installed there (winget install usbipd says why)", 11: "the device is not plugged in there any more, or usbipd-win does not see it",
              12: "usbipd-win does not share this device", 13: "winget is missing there: install usbipd-win from https://github.com/dorssel/usbipd-win/releases",
              20: "USB/IP could not be installed there: its package is called usbip or linux-tools", 21: "the kernel there has no usbip-host",
              22: "usbipd does not start there", 23: "the kernel there does not share this device", 24: "the kernel there does not take the device back"}
# With the rights of the administrator, in one go: there is one question. The new program opens its port to the whole network and knows no
# password; the station needs it on this computer alone, so that rule is switched off when it was installed from here.
LEND_WINDOWS = r"""
$ProgressPreference = 'SilentlyContinue'
$u = Join-Path $env:ProgramFiles 'usbipd-win\usbipd.exe'
if (-not (Test-Path -LiteralPath $u)) {
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { exit 13 }
  winget install --id dorssel.usbipd-win --exact --source winget --silent --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Null
  if (-not (Test-Path -LiteralPath $u)) { exit 10 }
  Get-NetFirewallRule -DisplayName 'usbipd*' -ErrorAction SilentlyContinue | Disable-NetFirewallRule
}
Start-Service usbipd -ErrorAction SilentlyContinue
$d = @((& $u state | Out-String | ConvertFrom-Json).Devices | Where-Object { $_.BusId -and $_.InstanceId -eq '%s' })
if ($d.Count -ne 1) { exit 11 }
if (-not $d[0].PersistedGuid) { & $u bind --busid $d[0].BusId | Out-Null; if ($LASTEXITCODE -ne 0) { exit 12 } }
exit 0
"""
ELEVATE = r"""
try { $p = Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList '-NoProfile', '-NonInteractive', '-EncodedCommand', '%s' } catch { exit 126 }
exit $p.ExitCode
"""
LEND_LINUX = r"""
PATH=/usr/sbin:/usr/bin:/sbin:/bin; export PATH DEBIAN_FRONTEND=noninteractive
if [ "$2" = off ]; then usbip unbind -b "$1" || exit 24; exit 0; fi
if ! usbip version >/dev/null 2>&1; then
  if command -v apt-get >/dev/null; then apt-get install -y usbip || { apt-get update; apt-get install -y "linux-tools-$(uname -r)" || apt-get install -y usbip; }
  elif command -v dnf >/dev/null; then dnf install -y usbip
  elif command -v pacman >/dev/null; then pacman -S --noconfirm --needed usbip
  elif command -v zypper >/dev/null; then zypper --non-interactive install usbip; fi
  usbip version >/dev/null 2>&1 || exit 20
fi
modprobe usbip-host || exit 21
pidof usbipd >/dev/null || usbipd -D || exit 22
[ -e "/sys/bus/usb/drivers/usbip-host/$1" ] || usbip bind -b "$1" || exit 23
"""


def powershell(script):
    import base64
    return base64.b64encode(script.encode("utf-16-le")).decode()


def administrator():
    if WINDOWS:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return os.geteuid() == 0


def lend_command(d, on):
    """What shares the USB device ``d`` of usb(), or takes it back. It asks the person at this computer when it needs to."""
    if WINDOWS:
        if not re.match(r"^USB\\VID_[0-9A-F]{4}&PID_[0-9A-F]{4}\\[ -&(-~]+\Z", d["path"]):       # it goes into a command of the administrator
            raise Refused("this device has a name that cannot be used: %r" % d["path"])
        script = powershell(LEND_WINDOWS % d["path"])
        return ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", script if administrator() else powershell(ELEVATE % script)]
    command = ["/bin/sh", "-c", LEND_LINUX, "lend", d["bus"], "on" if on else "off"]
    if administrator():
        return command
    if shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        return ["sudo", "-n"] + command
    if shutil.which("pkexec") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return ["pkexec"] + command
    raise Refused("that computer has no desktop on which it could ask for the administrator's password")


# -- the station ------------------------------------------------------------------------------------------------------------------------
class Station:
    def __init__(self, key, name="", shared=None, bench=None, say=lambda text: None):
        if len(key) < 16:
            raise ValueError("the key of a station has at least 16 characters")
        self.key, self.name, self.say = key, name or socket.gethostname(), say
        self.shared = dict(shared or {})                 # name -> (host, port): instruments in the network of this computer
        self.bench = bench                               # makes the test bench: only where embeddyn is installed
        self.lock = threading.RLock()
        self.users = {}                                  # device -> who
        self.sessions = {}                               # id -> {"ports": {name: port}, "port": Port, "sock": socket}
        self.listeners, self.closed = [], False
        self.places = threading.BoundedSemaphore(USERS)

    # -- listening
    def listen(self, host, port=PORT):
        info = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0]
        s = socket.socket(info[0], socket.SOCK_STREAM)
        if WINDOWS:                                      # there SO_REUSEADDR would let another program take the port over
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(info[4])
            s.listen(16)
        except OSError:
            s.close()
            raise
        self.listeners.append(s)
        threading.Thread(target=self._accept, args=(s,), daemon=True).start()
        return s.getsockname()[1]

    def _accept(self, listener):
        while not self.closed:
            try:
                sock, where = listener.accept()
            except OSError:
                if self.closed:
                    return
                time.sleep(0.2)
                continue
            if not self.places.acquire(blocking=False):
                sock.close()
                continue
            threading.Thread(target=self._serve, args=(sock, where[0]), daemon=True).start()

    def close(self):
        self.closed = True
        for s in self.listeners:
            end(s)
        with self.lock:
            left = list(self.sessions.values())
        for one in left:
            if one.get("sock"):
                end(one["sock"])
        until = time.time() + 5
        while self.sessions and time.time() < until:
            time.sleep(0.05)

    # -- one connection
    def _serve(self, sock, where):
        try:
            sock.settimeout(10)
            lively(sock)
            file = sock.makefile("rb")
            s = secrets.token_hex(16)
            sock.sendall(json.dumps({"station": VERSION, "nonce": s}).encode() + b"\n")
            try:
                asked = line_of(file, LONGEST)
                c, body = str(asked["nonce"]), str(asked["body"])
                right = hmac.compare_digest(mac(self.key, "client", s, c, body), str(asked["mac"]))
            except (ValueError, KeyError, TypeError, Refused):
                return
            if not right:
                self.say("refused %s: another key" % where)
                time.sleep(1)
                sock.sendall(b'{"error": "the station does not know this key: pair again"}\n')
                return

            def answer(**values):
                text = json.dumps(values)
                sock.sendall(json.dumps({"mac": mac(self.key, "station", s, c, text), "body": text}).encode() + b"\n")
            try:
                body = json.loads(body)
                work = getattr(self, "do_" + str(body.get("do")), None)
                if work is None:
                    raise Refused("this station is older or newer: it does not know %r" % body.get("do"))
                body["who"] = "%s (%s)" % (re.sub(r"[^\w .-]", "", str(body.get("as") or "somebody"))[:40], where)
                sock.settimeout(None)
                work(body, sock, file, answer)
            except Refused as error:
                answer(ok=False, error=str(error))
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
                answer(ok=False, error="%s: %s" % (type(error).__name__, error))
        except OSError:
            pass
        finally:
            end(sock)
            self.places.release()

    def _take(self, device, who):
        with self.lock:
            if device in self.users:
                raise Refused("%s is in use by %s" % (device, self.users[device]))
            self.users[device] = who

    def _leave(self, device):
        with self.lock:
            self.users.pop(device, None)

    def _begin(self, **what):
        key = secrets.token_hex(8)
        with self.lock:
            self.sessions[key] = what
        return key

    def _over(self, key):
        with self.lock:
            return self.sessions.pop(key, None)

    # -- what can be asked
    def openocd(self):
        given = os.environ.get("OPENOCD_BIN")
        return given if given and os.path.isfile(given) else shutil.which("openocd")

    def do_info(self, body, sock, file, answer):
        answer(ok=True, name=self.name, system=sys.platform, version=VERSION, openocd=bool(self.openocd()), fpga=bool(shutil.which("openFPGALoader")),
               bench=self.bench is not None, usbip=answers(3240))

    def devices(self):
        known, ports = usb(), serial_ports()
        out = [{"kind": "probe", "address": d["serial"] or "any", "serial": d["serial"], "interface": _adapter(d), "usb": d["vendor"] + ":" + d["product"],
                "name": STLINK.get(d["product"], "") if d["vendor"] == "0483" else d["name"] or MAKERS.get(d["vendor"], "Debug probe"), "bus": d["bus"], "note": ""} for d in known if _adapter(d)]
        out += ports + can_adapters()
        out += [{"kind": "net", "address": "net:" + name, "name": name, "note": "an instrument in the network of that computer"} for name in sorted(self.shared)]
        have = {(d["usb"], d["serial"]) for d in out if d.get("usb")}
        out += [{"kind": "usb", "address": "bus:" + (d["bus"] or d["vendor"] + ":" + d["product"]), "bus": d["bus"], "name": d["name"] or d["maker"] or "USB device", "usb": d["vendor"] + ":" + d["product"], "note": ""}
                for d in known if not d["hub"] and (d["vendor"] + ":" + d["product"], d["serial"]) not in have]
        shared = {d["bus"]: (d.get("shared"), d.get("away")) for d in known}
        for d in out:
            if d.get("bus"):
                d["shared"], d["away"] = shared.get(d["bus"], (False, False))
            elif WINDOWS and d.get("usb"):
                d["whole"] = "install"                   # usbipd-win would give it a bus number
            d.pop("config", None)
            d["user"] = self.users.get(d.get("port") or ("probe " + d["address"] if d["kind"] == "probe" else d["address"]), "")
        return out

    def do_devices(self, body, sock, file, answer):
        answer(ok=True, devices=self.devices())

    def do_serial(self, body, sock, file, answer):
        address = str(body.get("address") or "")
        ports = serial_ports()
        if address.lower().startswith("usb:"):
            fits = [p["port"] for p in ports if address[4:] and p["serial"].lower().startswith(address[4:].lower())]
            if len(fits) != 1:
                raise Refused("%s: %s" % (address, "more than one device has a serial number that begins so" if fits else "it is not plugged in"))
            address = fits[0]
        elif ".." in address or not re.match(r"^COM\d+$" if WINDOWS else r"^/dev/(tty|cu\.|rfcomm)[\w./-]*$", address):
            raise Refused("%r is no serial port" % address)
        self._take(address, body["who"])
        port = key = None
        try:
            port = Port(address, int(body.get("baud") or 115200))
            key = self._begin(port=port, sock=sock, baud=max(300, int(body.get("baud") or 115200)))
            self.say("%s uses %s" % (body["who"], address))
            answer(ok=True, session=key, port=address)
            over, one = threading.Event(), self.sessions[key]
            one["heard"] = time.monotonic()

            def out():
                try:
                    while not over.is_set():
                        data = port.read()
                        if data:
                            sock.sendall(data)
                        if one.get("silent") and time.monotonic() - one["heard"] > one["silent"]:
                            self.say("%s fell silent" % body["who"])
                            break
                except Exception:                        # noqa: BLE001 - pyserial raises TypeError and others when a port vanishes
                    pass
                over.set()
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            reader = threading.Thread(target=out, daemon=True)
            reader.start()
            try:
                # On Windows a shutdown of our own does not end a read that waits: a user that fell silent would keep the port, and the
                # board would never get its last words. So it reads only when something came. (Nothing is left in file: its user sends
                # the first bytes after our answer.)
                with selectors.DefaultSelector() as came:
                    came.register(sock, selectors.EVENT_READ)
                    while not over.is_set():
                        if not came.select(0.1):
                            continue
                        data = file.read1(65536)
                        if not data:
                            break
                        one["heard"] = time.monotonic()
                        port.write(data)
            except Exception:                            # noqa: BLE001
                pass
            over.set()
            reader.join(3)
            if one.get("last"):                          # the hardware does not go on with what it was told before
                try:
                    port.write(one["last"])
                    time.sleep(0.05 + 10 * len(one["last"]) / one["baud"])
                except Exception:                        # noqa: BLE001
                    pass
        finally:
            if key:
                self._over(key)
                self.say("%s is free again" % address)
            if port:
                port.close()
            self._leave(address)

    def do_line(self, body, sock, file, answer):
        one = self.sessions.get(str(body.get("session"))) or {}
        if not one.get("port"):
            raise Refused("this serial port is not open any more")
        if "last" in body:                               # what the port gets when this user is gone or says nothing for so long
            one.update(last=bytes.fromhex(str(body["last"]))[:4096], heard=time.monotonic(), silent=max(0.2, float(body.get("silent") or 1)))
        try:
            one["port"].line(dict(body.get("set") or {}))
        except Refused:
            raise
        except Exception as error:                       # noqa: BLE001
            raise Refused("the port does not take this: %s" % error)
        answer(ok=True)

    def do_can(self, body, sock, file, answer):
        name = str(body.get("address") or "")
        one = next((c for c in can_adapters() if c["address"] == name), None)
        if one is None:
            raise Refused("there is no CAN adapter %s on that computer" % name)
        if not one["up"]:
            raise Refused(one["note"])
        if one.get("config"):
            self._take(name, body["who"])                # these drivers give an adapter to one program
            try:
                bus = DriverCan(one["config"], int(float(body.get("bitrate") or 500000)))
            except Exception as error:                   # noqa: BLE001 - each driver has its own
                self._leave(name)
                raise Refused("%s cannot be opened: %s" % (name, error))
        else:
            bus = SocketCan(name)                        # a bus is shared: nobody has it alone
        try:
            key = self._begin(sock=sock)
            answer(ok=True, session=key)
            over = threading.Event()

            def out():
                try:
                    while not over.is_set():
                        frame = bus.recv()
                        if frame:
                            sock.sendall(struct.pack("<IBB", frame[0], len(frame[2]), frame[1]) + frame[2])
                except OSError:
                    end(sock)
                over.set()
            reader = threading.Thread(target=out, daemon=True)
            reader.start()
            try:
                while True:
                    head = file.read(6)
                    if len(head) < 6:
                        break
                    ident, size, flags = struct.unpack("<IBB", head)
                    data = file.read(size)
                    if size > 64 or len(data) < size:
                        break
                    try:
                        bus.send(ident, flags, data)
                    except OSError as error:             # nobody acknowledges: the buffer is full
                        self.say("%s: %s" % (name, error))
            finally:
                over.set()
                reader.join(1)                           # a driver may not be closed while somebody reads
                self._over(key)
        finally:
            bus.close()
            self._leave(name)

    # -- OpenOCD
    def _config(self, body):
        probe = str(body.get("address") or "").replace("any", "", 1)
        fits = [d for d in self.devices() if d["kind"] == "probe" and (not probe or d["serial"].lower().startswith(probe.lower()))]
        if len(fits) != 1:
            raise Refused("more than one debug probe is plugged in there: choose one" if fits else "no such debug probe is plugged in there")
        target = str(body.get("target") or "")
        if not re.match(r"^target/[\w./-]+\.cfg$", target) or ".." in target:
            raise Refused("%r is no target file of OpenOCD, such as target/stm32l4x.cfg" % target)
        lines = ["source [find %s]" % fits[0]["interface"]]
        if fits[0]["interface"] not in ("interface/esp_usb_jtag.cfg",):
            lines.append("transport select swd")
        if re.match(r"^[\w.:-]+$", fits[0]["serial"]):
            lines.append("adapter serial " + fits[0]["serial"])
        if body.get("speed"):
            lines.append("adapter speed %d" % int(body["speed"]))
        lines.append("source [find %s]" % target)
        if body.get("reset") in ("none", "srst_only srst_nogate"):
            lines.append("reset_config " + body["reset"])
        return "probe " + fits[0]["address"], "\n".join(lines) + "\n"

    def _openocd(self, folder, config, *more):
        program = self.openocd()
        if not program:
            raise Refused("OpenOCD is not installed on that computer")
        path = os.path.join(folder, "probe.cfg")
        with open(path, "w") as f:
            f.write(config)
        scripts = os.environ.get("OPENOCD_SCRIPTS")
        return [program] + (["-s", scripts] if scripts and os.path.isdir(scripts) else []) + ["-f", path] + list(more)

    def do_probe(self, body, sock, file, answer):
        """OpenOCD on that computer for as long as this connection is there; ``join`` leads to its ports."""
        device, config = self._config(body)
        self._take(device, body["who"])
        try:
            with tempfile.TemporaryDirectory(prefix="station-") as folder:
                ports = {"tcl": free_port(), "gdb": free_port(), "telnet": free_port()}
                head = "bindto 127.0.0.1\n" + "".join("%s_port %d\n" % p for p in ports.items())
                log = os.path.join(folder, "log")
                with open(log, "wb") as out:
                    process = subprocess.Popen(self._openocd(folder, head + config, "-c", "init"), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, **quiet())
                try:
                    self._debug(process, ports, log, device, body, sock, file, answer)
                finally:
                    stop(process)                        # before its files go: Windows deletes none that is open. It lets go of the chip, which runs on
        finally:
            self._leave(device)

    def _debug(self, process, ports, log, device, body, sock, file, answer):
        until = time.time() + 20
        while True:
            if process.poll() is not None or time.time() > until:
                words = [w.strip() for w in _read(log).splitlines() if w.strip()]
                raise Refused("OpenOCD: " + next((w[6:].strip() for w in words if w.startswith("Error:")), words[-1] if words else "it does not start"))
            try:
                socket.create_connection(("127.0.0.1", ports["tcl"]), 1).close()
                break
            except OSError:
                time.sleep(0.1)
        key = self._begin(ports=ports, sock=sock)
        try:
            self.say("%s uses %s" % (body["who"], device))
            answer(ok=True, session=key, ports=sorted(ports))
            threading.Thread(target=lambda: (process.wait(), end(sock)), daemon=True).start()
            try:
                while file.read1(1024):
                    pass
            except (OSError, ValueError):
                pass
        finally:
            self._over(key)
            self.say("%s is free again" % device)

    def do_join(self, body, sock, file, answer):
        port = ((self.sessions.get(str(body.get("session"))) or {}).get("ports") or {}).get(str(body.get("port")))
        if not port:
            raise Refused("this is not running any more")
        self._pipe(("127.0.0.1", port), sock, answer)

    def do_net(self, body, sock, file, answer):
        where = self.shared.get(str(body.get("address") or "").replace("net:", "", 1))
        if where is None:
            raise Refused("that computer does not share this instrument: start its station with --share name=host:port")
        self._pipe(where, sock, answer)

    def do_lend(self, body, sock, file, answer):
        """Shares one USB device with USB/IP, or takes it back. What that needs is installed first; the person at this computer has to agree."""
        address, on = str(body.get("address") or ""), body.get("on") is not False
        if not (WINDOWS or sys.platform.startswith("linux")):
            raise Refused("whole USB devices need Linux or Windows on that computer")
        known = self.devices()
        one = next((d for d in known if d["address"] == address), None)
        if one is None:                                  # on Windows it gets its bus number, and so another address, when it is shared
            alike = [d for d in known if d["kind"] == "usb" and "bus:" + d["usb"] == address]
            one = alike[0] if len(alike) == 1 else None
        if one is None:
            raise Refused("%s is not plugged in there any more" % address)
        if one.get("user"):
            raise Refused("it is in use by %s" % one["user"])
        if one.get("away") and on:
            raise Refused("another computer has it now")
        fits = [d for d in usb() if d["bus"] == one["bus"]] if one.get("bus") else [d for d in usb() if d["vendor"] + ":" + d["product"] == one.get("usb") and d["serial"] in ("", one.get("serial") or d["serial"])]
        if len(fits) != 1:
            raise Refused("there is more than one device like it: unplug the others for a moment" if fits else "it is no USB device")
        d = fits[0]
        if on != bool(d.get("shared")) and (on or not WINDOWS) or on and not answers(3240):
            self._take("sharing of USB devices", body["who"])
            try:
                self.say("%s asks for the USB device %s" % (body["who"], one["name"]))
                try:
                    code = subprocess.run(lend_command(d, on), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=LEND_WAITS, **quiet()).returncode
                except subprocess.TimeoutExpired:
                    raise Refused("nobody agreed at that computer in %d minutes" % (LEND_WAITS // 60))
            finally:
                self._leave("sharing of USB devices")
            if code:
                raise Refused("nobody agreed at that computer: a window there asks for the administrator's permission" if code in (126, 127) else LEND_FAILS.get(code, "it did not work there (code %d)" % code))
        now = next((n for n in usb() if n["path"] == d["path"]), None)
        until = time.time() + 10                          # its service has just been started
        while on and time.time() < until and not answers(3240):
            time.sleep(0.3)
        if on and not (now and now["bus"] and answers(3240)):
            raise Refused("USB sharing does not run on that computer after all")
        answer(ok=True, bus=now["bus"] if now else "")

    def do_usbip(self, body, sock, file, answer):
        self._pipe(("127.0.0.1", 3240), sock, answer, "USB sharing does not run on that computer: " + ("install usbipd-win" if WINDOWS else "sudo modprobe usbip-host && sudo usbipd -D"))

    def _pipe(self, where, sock, answer, hint=""):
        try:
            other = socket.create_connection(where, 5)
        except OSError as error:
            raise Refused(hint or "%s:%s does not answer: %s" % (where[0], where[1], error))
        other.settimeout(None)
        other.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        answer(ok=True)
        join(sock, other)

    def do_flash(self, body, sock, file, answer):
        """A firmware (the bytes follow the question) into a chip behind a probe, or into an FPGA board. Answers when it is done."""
        size, name = int(body.get("size") or 0), re.sub(r"[^\w.-]", "_", os.path.basename(str(body.get("name") or "firmware.elf")))[-80:].lstrip("-.") or "firmware.elf"
        if not 0 < size <= LARGEST:
            raise Refused("a firmware has 1 byte to %d MiB" % (LARGEST >> 20))
        sock.settimeout(60)
        data = file.read(size)
        sock.settimeout(None)
        if hashlib.sha256(data).hexdigest() != body.get("sha256"):
            raise Refused("the file did not arrive as it was sent: nothing was flashed")
        fpga = body.get("how") == "fpga"
        if fpga:
            board = str(body.get("board") or "")
            if not re.match(r"^\w[\w.-]*$", board):
                raise Refused("name the board as openFPGALoader does, such as icebreaker or arty_a7_35t")
            if not shutil.which("openFPGALoader"):
                raise Refused("openFPGALoader is not installed on that computer")
            device = "fpga " + board
        else:
            device, config = self._config(body)
        self._take(device, body["who"])
        self.say("%s flashes %s into %s" % (body["who"], name, device))
        try:
            with tempfile.TemporaryDirectory(prefix="station-") as folder:
                path = os.path.join(folder, name)
                with open(path, "wb") as f:
                    f.write(data)
                if fpga:
                    command = ["openFPGALoader", "-b", board] + (["-f"] if body.get("keep") else []) + [path]
                else:
                    at = ""
                    if name.endswith(".bin"):
                        at = " 0x%x" % int(str(body.get("offset") or "0x08000000"), 0)
                    command = self._openocd(folder, "gdb_port disabled\ntelnet_port disabled\ntcl_port disabled\n" + config, "-c", "program {%s}%s verify reset exit" % (path.replace("\\", "/"), at))
                try:
                    done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300, **quiet())
                    code, text = done.returncode, done.stdout.decode("utf-8", "replace")
                except subprocess.TimeoutExpired as error:
                    code, text = 124, (error.stdout or b"").decode("utf-8", "replace") + "\nIt took longer than 5 minutes and was ended"
                answer(ok=True, flashed=code == 0, log=text[-20000:])
        finally:
            self._leave(device)

    # -- the test bench (pyontrust) of that computer
    def do_bench(self, body, sock, file, answer):
        if self.bench is None:
            raise Refused("the test bench needs embeddyn on that computer: run `embeddyn station serve` there, or name the Python that has it")
        self._take("the test bench", body["who"])
        bench = key = None
        try:
            bench = self.bench()
            bench.place = ""                            # here, wherever this computer's own Lab has its bench
            bench.embedders = [o for o in body.get("origins") or [] if re.match(r"^https?://[\w.:\[\]-]+$", str(o))]
            try:
                bench.start()
            except Exception as error:                   # noqa: BLE001 - what is missing there, in its own words
                raise Refused("the test bench there: %s" % error)
            key = self._begin(ports={"http": bench.port}, sock=sock)
            self.say("%s uses the test bench" % body["who"])
            answer(ok=True, session=key, ports=["http"], version=bench.status().get("version", ""))
            try:
                while file.read1(1024):
                    pass
            except (OSError, ValueError):
                pass
        finally:
            if key:
                self._over(key)
            if bench is not None:
                bench.stop()
            self._leave("the test bench")

    def do_measured(self, body, sock, file, answer):
        """What the test bench of that computer measured: the list, or one of them."""
        try:
            from embeddyn.mechatronics.gui import testbench
        except ImportError:
            raise Refused("the test bench needs embeddyn on that computer")
        if not body.get("id"):
            answer(ok=True, measurements=testbench.measured_here())
            return
        try:
            table = testbench.measurement_here(str(body["id"]))
        except LookupError as error:
            raise Refused(str(error))
        answer(ok=True, table={**table, "rows": table["rows"].tolist()})


def stop(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def bench_maker():
    """Makes test benches where embeddyn is installed; None elsewhere."""
    try:
        from embeddyn.mechatronics.gui.testbench import TestBench
    except Exception:                                    # noqa: BLE001 - whatever is missing there
        return None
    return TestBench


def over_ssh():
    """Started by the Lab through SSH: the key comes on the standard input, and its end is the end of the station."""
    given, parcel = json.loads(sys.stdin.readline()), None
    if not sys.platform.startswith("linux"):             # there are serial ports only with pyserial: the Lab sends its own along
        try:
            import serial                                # noqa: F401
        except ImportError:
            print(json.dumps({"needs": "pyserial"}), flush=True)
            data = json.loads(sys.stdin.readline()).get("pyserial")
            if data:
                import base64
                handle, parcel = tempfile.mkstemp(suffix=".zip", prefix="station-")
                with os.fdopen(handle, "wb") as f:
                    f.write(base64.b64decode(data))
                sys.path.insert(0, parcel)
    station = Station(given["key"], given.get("name", ""), bench=bench_maker())
    try:
        station.listen("127.0.0.1", int(given["port"]))
        print(json.dumps({"station": VERSION, "port": given["port"]}), flush=True)
        while sys.stdin.readline():
            pass
    except OSError as error:
        print(json.dumps({"error": str(error)}), flush=True)
    finally:
        station.close()
        if parcel:
            try:
                os.unlink(parcel)
            except OSError:
                pass


if __name__ == "__main__":
    over_ssh()
