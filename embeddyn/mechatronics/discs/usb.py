"""The emulated drives as USB drives of this system (Linux).

A USB/IP server offers one USB mass storage device (bulk-only transport). The kernel's own ``vhci-hcd`` plugs it in, as it does with
devices of other computers, and from then on every program sees a drive: ``/dev/sr…`` for discs, ``/dev/sd…`` for floppies, which is what
USB floppy drives are called too. Plugging in takes the administrator's password (``attach.py``); pulling out does not: the server closes
the connection. It waits on this computer only."""
from __future__ import annotations

import atexit
import queue
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .media import DiscError

BUS = b"1-1"
IDS = {"disc": (0x1209, 0x0001), "floppy": (0x1209, 0x0002)}              # numbers that are free for tests (pid.codes)
NAMES = {"disc": "CD DVD BD WRITER", "floppy": "FLOPPY DRIVE"}
STALL, GONE, SHORT = -32, -104, -121
PACKET = 512
HELPER = Path(__file__).with_name("attach.py")


def serial(kind: str) -> str:
    return "E4BEDD" + {"disc": "0000D15C", "floppy": "0000F10B"}[kind]


def possible() -> str:
    """Why this system cannot take the drive, or nothing."""
    if not sys.platform.startswith("linux"):
        return "Only Linux can take the drive as its own this way."
    modinfo = shutil.which("modinfo", path="/usr/sbin:/sbin:/usr/bin")
    if not Path("/sys/devices/platform/vhci_hcd.0").exists() and modinfo and subprocess.run([modinfo, "vhci-hcd"], capture_output=True, check=False).returncode:
        return "The kernel of this system has no vhci-hcd, which plugs the drive in."
    if not shutil.which("pkexec"):
        return "This needs pkexec, which asks for the administrator's password."
    return "" if Path("/usr/bin/python3").exists() else "This needs /usr/bin/python3."


class Gadget:
    """One USB drive. ``unit`` has ``execute(command, data) -> status, answer, sense``."""

    def __init__(self, unit: Any, kind: str) -> None:
        self.unit, self.kind, self.stopped = unit, kind, False
        self.link: socket.socket | None = None
        self.socket = socket.socket()
        self.socket.bind(("127.0.0.1", 0))
        self.socket.listen(2)
        self.port = self.socket.getsockname()[1]
        threading.Thread(target=self._wait, name="usb drive", daemon=True).start()

    # -- what it says of itself
    def _device(self) -> bytes:
        vendor, product = IDS[self.kind]
        return struct.pack("<BBHBBBBHHHBBBB", 18, 1, 0x0200, 0, 0, 0, 64, vendor, product, 0x0100, 1, 2, 3, 1)

    def _configuration(self) -> bytes:
        ends = b"".join(struct.pack("<BBBBHB", 7, 5, address, 2, PACKET, 0) for address in (0x81, 0x02))
        face = bytes([9, 4, 0, 0, 2, 8, 6, 0x50, 0])                       # mass storage, SCSI, bulk only
        return struct.pack("<BBHBBBBB", 9, 2, 9 + len(face) + len(ends), 1, 1, 0, 0xC0, 0) + face + ends

    def _text(self, n: int) -> bytes | None:
        if n == 0:
            return bytes([4, 3, 9, 4])
        text = {1: "embeddyn", 2: f"Emulated {NAMES[self.kind]}", 3: serial(self.kind)}.get(n)
        return None if text is None else bytes([2 + 2 * len(text), 3]) + text.encode("utf-16-le")

    def _about(self) -> bytes:
        vendor, product = IDS[self.kind]
        return b"/embeddyn/1-1".ljust(256, b"\0") + BUS.ljust(32, b"\0") + struct.pack(">IIIHHHBBBBBB", 1, 2, 3, vendor, product, 0x0100, 0, 0, 0, 1, 1, 1)

    def _control(self, setup: bytes) -> bytes | None:
        """The answer to a request on endpoint 0, or None to refuse it."""
        kind, request, value, _index, _length = struct.unpack("<BBHHH", setup)
        if kind == 0x80 and request == 6:
            return {1: self._device, 2: self._configuration}.get(value >> 8, lambda: self._text(value & 255) if value >> 8 == 3 else None)()
        if request == 0 and kind & 0xE0 == 0x80:
            return bytes(2)
        if kind == 0x80 and request == 8:
            return b"\1"
        if kind == 0x81 and request == 10:
            return b"\0"
        if kind == 0xA1 and request == 0xFE:                                # one drive only
            return b"\0"
        if kind & 0x60 == 0 and request in (1, 3, 5, 9, 11):
            return b""
        if kind == 0x21 and request == 0xFF:
            return b""
        return None

    # -- the connection
    def _wait(self) -> None:
        while not self.stopped:
            try:
                link, _ = self.socket.accept()
            except OSError:
                return
            link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self._talk, args=(link,), daemon=True).start()

    def _talk(self, link: socket.socket) -> None:
        try:
            come = link.makefile("rb")
            link.settimeout(10)
            _version, code, _ = struct.unpack(">HHI", _full(come, 8))
            if code == 0x8005:
                link.sendall(struct.pack(">HHII", 0x0111, 5, 0, 1) + self._about() + bytes([8, 6, 0x50, 0]))
            elif code == 0x8003:
                fits = _full(come, 32).rstrip(b"\0") == BUS and self.link is None
                link.sendall(struct.pack(">HHI", 0x0111, 3, 0 if fits else 1) + (self._about() if fits else b""))
                if fits:
                    link.settimeout(None)
                    self.link = link
                    try:
                        _Session(self, link, come).run()
                    finally:
                        self.link = None
        except (OSError, EOFError, ValueError, struct.error):
            pass
        finally:
            link.close()

    def stop(self) -> None:
        """As if the plug were pulled."""
        self.stopped = True
        for one in (self.socket, self.link):
            try:
                if one:
                    one.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.socket.close()


def _full(come: Any, count: int) -> bytes:
    data = come.read(count)
    if len(data) != count:
        raise EOFError
    return data


class _Session:
    """The transfers of one connection. One thread takes them in, another works on them in order, so that a command that takes long can be
    called off."""

    def __init__(self, gadget: Gadget, link: socket.socket, come: Any) -> None:
        self.gadget, self.link, self.come = gadget, link, come
        self.write, self.lock = threading.Lock(), threading.Lock()
        self.open: set[int] = set()                                           # transfers without an answer yet
        self.work: queue.Queue[Any] = queue.Queue()
        self.sense = b""
        self._begin()

    def _begin(self) -> None:
        self.phase, self.tag, self.want, self.block = "command", 0, 0, b""
        self.data, self.back, self.status, self.left = bytearray(), memoryview(b""), 0, 0

    def run(self) -> None:
        threading.Thread(target=self._works, daemon=True, name="usb drive works").start()
        try:
            while True:
                command, number, _device, way, end = struct.unpack(">5I", _full(self.come, 20))
                body = _full(self.come, 28)
                if command == 1:
                    flags, size = struct.unpack_from(">II", body)
                    if size > 1 << 24:
                        return
                    data = _full(self.come, size) if way == 0 else b""
                    with self.lock:
                        self.open.add(number)
                    if end == 0:
                        back = self.gadget._control(body[20:28])
                        if body[20:22] == b"\x21\xFF":
                            self.work.put(None)
                        self._answer(number, STALL if back is None else 0, (back or b"")[:size] if way else b"", size if way == 0 else None)
                    else:
                        self.work.put((number, way, size, flags, data))
                elif command == 2:
                    which = struct.unpack_from(">I", body)[0]
                    with self.lock:
                        held = which in self.open
                        self.open.discard(which)
                    with self.write:
                        self.link.sendall(struct.pack(">5Ii", 4, number, 0, 0, 0, GONE if held else 0) + bytes(24))
                else:
                    return
        finally:
            self.work.put(False)

    def _answer(self, number: int, status: int, data: bytes | memoryview = b"", took: int | None = None) -> None:
        with self.write:
            with self.lock:
                if number not in self.open:                                  # called off meanwhile
                    return
                self.open.discard(number)
            self.link.sendall(struct.pack(">5IiIIII", 3, number, 0, 0, 0, status, len(data) if took is None else took, 0, 0, 0) + bytes(8) + bytes(data))

    def _works(self) -> None:
        while (one := self.work.get()) is not False:
            try:
                if one is None:
                    self._begin()
                else:
                    self._transfer(*one)
            except OSError:
                return

    def _transfer(self, number: int, way: int, size: int, flags: int, data: bytes) -> None:
        with self.lock:
            if number not in self.open:
                return
        if way == 0:
            if self.phase == "take":
                self.data += data
                if len(self.data) >= self.want:
                    self._execute(bytes(self.data[:self.want]))
                    self.phase = "status"
                self._answer(number, 0, took=size)
            elif len(data) == 31 and data[:4] == b"USBC":
                self._begin()
                self.tag, self.want, way_, _lun, long = struct.unpack_from("<IIBBB", data, 4)
                self.block = data[15:15 + min(long & 31, 16)].ljust(16, b"\0")
                self._answer(number, 0, took=size)                            # taken; the answer to the command comes when it is asked for
                if way_ & 0x80 or not self.want:
                    self._execute(b"")
                    self.phase = "give" if self.want else "status"
                else:
                    self.phase = "take"
            else:
                self._answer(number, STALL, took=0)
        elif self.phase == "give":
            part, self.back = self.back[:size], self.back[size:]
            self.left -= len(part)
            if self.left <= 0 or len(part) < size:                           # a short packet ends the data
                self.phase = "status"
            self._answer(number, SHORT if len(part) < size and flags & 1 else 0, part)
        elif self.phase == "status" and size == 13:
            self.phase = "command"
            self._answer(number, 0, struct.pack("<4sIIB", b"USBS", self.tag, max(0, self.rest), self.status))
        # else: data were asked for that do not come. The system calls that transfer off

    def _execute(self, data: bytes) -> None:
        if self.block[0] == 0x03 and self.sense:
            status, back, self.sense = 0, self.sense[:self.block[4]], b""
        else:
            status, back, sense = self.gadget.unit.execute(self.block, data)
            self.sense = sense if status else b""
        back = back[:self.want] if not data and not status else b""
        self.back, self.left, self.status = memoryview(back), self.want, 1 if status else 0
        self.rest = self.want - (len(back) if not data else 0 if status else self.want)


# -- plugging in ----------------------------------------------------------------------------------------------------------------------------
def devices(kind: str) -> list[str]:
    """The names this system gave the drive: /dev/sr2, for example."""
    found = []
    for block in Path("/sys/block").glob("s[rd]*"):
        try:
            for folder in list(block.resolve().parents)[:12]:
                if (folder / "idVendor").is_file():
                    if (folder / "serial").read_text().strip() == serial(kind):
                        found.append("/dev/" + block.name)
                    break
        except OSError:
            continue
    return sorted(found)


class Plug:
    """The drive as one of this system: plugged in once the administrator's password was given, and its disc on the desktop."""

    def __init__(self, unit: Any, kind: str, inside: Any, opened: bool = True, fails: Any = None) -> None:
        if why := possible():
            raise DiscError(why)
        if devices(kind):
            raise DiscError(f"this system has such a drive already, at {devices(kind)[0]}: disconnect it there first")
        self.kind, self.inside, self.opens, self.fails = kind, inside, opened, fails            # inside(): what is in the drive now, or None
        self.gadget, self.note, self.device, self.folder = Gadget(unit, kind), "", "", ""
        self._met, self._tries = None, 0
        self._lock, self._ends = threading.RLock(), threading.Event()
        atexit.register(self.stop, True)
        self.asking = subprocess.Popen(["pkexec", "/usr/bin/python3", "-I", str(HELPER), str(self.gadget.port)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        threading.Thread(target=self._follow, daemon=True, name="drive of the system").start()

    def state(self) -> dict[str, Any]:
        waits = self.asking.poll() is None
        return {"device": self.device, "folder": self.folder, "waits": waits, "failed": not waits and self.asking.returncode != 0, "note": self.note}

    def _follow(self) -> None:
        said = self.asking.communicate()[1]
        if self.asking.returncode:
            self.note = "No password was given: the drive was not connected." if self.asking.returncode in (126, 127) else (said.strip().splitlines() or ["The system did not take the drive."])[-1]
            self.gadget.stop()
            if self.fails and not self._ends.is_set():
                self.fails()
            return
        while not self._ends.wait(0.5):
            with self._lock:
                if not self._ends.is_set():
                    self.look()

    def look(self) -> None:
        from . import show
        found = devices(self.kind)
        self.device = found[0] if found else ""
        if not self.device:
            self.folder = ""
            return
        self.folder = show.mounted(self.device)
        one = self.inside()
        if one is None or one == self._met:
            self._met, self._tries = one, 0
            return
        if self.folder:                                                       # a desktop that mounts by itself
            self.note = ""
        else:
            self._tries += 1
            try:
                self.folder = show.mount(self.device)
                self.note = ""
            except DiscError:                                               # the system takes a moment to see a new disc; or it is empty
                if self._tries < 8:
                    return
                self.note = "There is no file system on it, so nothing comes up in the file browser"
        self._met, self._tries = one, 0
        if not self.folder:
            return
        if self.opens:
            show.browse(self.folder)

    def release(self, force: bool = False) -> None:
        """Unmount what is in it. :class:`show.InUse` while a program uses its files."""
        from . import show
        with self._lock:
            if self.device and show.mounted(self.device):
                show.unmount(self.device, force)
            self.folder, self._met = "", self.inside()

    def again(self) -> None:
        """What is in it comes to the desktop once more, though it has the same name."""
        with self._lock:
            self._met, self._tries, self.note = None, 0, ""

    def stop(self, force: bool = False) -> None:
        with self._lock:
            self.release(force)
            self._ends.set()
        atexit.unregister(self.stop)
        if self.asking.poll() is None:
            self.asking.terminate() if self._may_end() else None
        self.gadget.stop()
        until = time.monotonic() + 5
        while devices(self.kind) and time.monotonic() < until:
            time.sleep(0.1)

    def _may_end(self) -> bool:
        """The password window belongs to the administrator's side once it was answered; then closing the connection ends it."""
        try:
            return Path(f"/proc/{self.asking.pid}").stat().st_uid != 0
        except OSError:
            return False


__all__ = ["Gadget", "Plug", "devices", "possible", "serial"]
