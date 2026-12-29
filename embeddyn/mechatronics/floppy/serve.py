"""The drive as computers see it: as a small SCSI disk with 512-byte blocks, which USB floppy drives are too, for programs that are started with
discs/shim/drive.c; with the commands of a 765 floppy controller beside; and as a network block device (NBD), which QEMU puts into the floppy
drive of a virtual machine. Both wait on this computer only."""
from __future__ import annotations

import shlex
import socket
import struct
import threading
from pathlib import Path
from typing import Any

from ..discs import connect
from . import disk
from .drive import Drive, Unreadable
from .media import FloppyError, Medium

PORT, NBD_PORT = 10808, 10809
DEVICE = "/dev/fd0"
# as in the kernel's table: gap, rate, step rate, gap for formatting, kind of drive (CMOS), name
TABLE = {"3.5-hd": (0x1B, 0x00, 0xCF, 0x6C, 4, "H1440"), "3.5-dd": (0x2A, 0x02, 0xDF, 0x50, 3, "D720"), "3.5-ed": (0x1B, 0x43, 0xAF, 0x54, 6, "E2880"), "5.25-hd": (0x1B, 0x00, 0xDF, 0x54, 2, "h1200"), "5.25-dd": (0x2A, 0x02, 0xDF, 0x50, 1, "d360")}


def geometry(m: Medium) -> bytes:
    gap, rate, step, fill, kind, name = TABLE[m.key]
    return bytes([m.sectors, 2, m.tracks, gap, rate, step, fill, kind]) + name.encode().ljust(16, b"\0")


class _Refused(Exception):
    def __init__(self, key: int, code: int, more: int = 0) -> None:
        self.sense = bytes([0x70, 0, key, 0, 0, 0, 0, 10, 0, 0, 0, 0, code, more, 0, 0, 0, 0])


class Unit:
    """Commands to one drive, one after the other."""

    def __init__(self, drive: Drive) -> None:
        self.drive, self.under = drive, 0                          # which address mark comes next
        self.known: Any = None

    # -- SCSI
    def execute(self, block: bytes, data: bytes) -> tuple[int, bytes, bytes]:
        with self.drive.lock:
            try:
                if block[0] == 0xC0:
                    back, reply = self.controller(block[2:2 + min(14, block[1])], data, block[1])
                    return 0, back, reply
                return 0, self._command(block, data), b""
            except _Refused as no:
                return 2, b"", no.sense
            except Unreadable as no:
                return 2, b"", _Refused(3, 0x12 if block[0] in (0x2A, 0x0A) else 0x11).sense
            except FloppyError as no:
                return 2, b"", (_Refused(7, 0x27) if "protected" in str(no) else _Refused(5, 0x21)).sense

    def _command(self, b: bytes, data: bytes) -> bytes:
        drive, one, code = self.drive, self.drive.disk, b[0]
        if code == 0x12 and b[1] & 1:
            raise _Refused(5, 0x24)
        if code == 0x12:
            return bytes([0, 0x80, 2, 2, 31, 0, 0, 0]) + b"EMBEDDYNFLOPPY DRIVE    1.0 "
        if code == 0x03:
            return _Refused(2 if one is None else 0, 0x3A if one is None else 0).sense
        if one is None:
            raise _Refused(2, 0x3A)
        m = one.medium
        if code == 0x1B:
            if b[4] & 3 == 2:
                drive.load(None)
            return b""
        if self.known is not one:                                    # a new disk is told once
            before, self.known = self.known, one
            if before is not None:
                raise _Refused(6, 0x28)
        if code in (0x00, 0x35, 0x2F, 0x1E):
            return b""
        if code == 0x25:
            return struct.pack(">II", m.total - 1, 512)
        if code == 0x1A:
            return bytes([3, 0, 0x80 if one.protect else 0, 0])
        if code in (0x28, 0x08):
            first, count = struct.unpack_from(">IxH", b, 2) if code == 0x28 else (int.from_bytes(b[1:4], "big") & 0x1FFFFF, b[4] or 256)
            back, lost = drive.read(first, count)
            if lost:
                raise Unreadable(lost)
            return back
        if code == 0x2A:
            first, count = struct.unpack_from(">IxH", b, 2)
            drive.write(first, data[:count * 512])
            return b""
        if code == 0xC1:
            return geometry(m)
        if code == 0xC2:
            drive.format_track(b[1], b[2] & 1)
            return b""
        raise _Refused(5, 0x20)

    # -- the controller
    def controller(self, order: bytes, data: bytes, size: int = 0) -> tuple[bytes, bytes]:
        """One command of a 765: what it reads, and its result bytes."""
        drive, what = self.drive, order[0] & 0x1F if order else 0x1F
        head = order[1] >> 2 & 1 if len(order) > 1 else 0
        one = drive.disk
        if what == 0x10:
            return b"", b"\x90"
        if what == 0x08:
            return b"", bytes([0x20 | head << 2, drive.c])
        if what in (0x07, 0x0F):
            if what == 0x0F and len(order) < 3:
                return b"", b"\x80"
            drive._go(0 if what == 7 else min(order[2], (one.medium.tracks if one else 80) + 2), head)
            return b"", bytes([0x20 | head << 2, drive.c])
        if what == 0x04:
            return b"", bytes([order[1] & 7 | 0x08 | (0x10 if drive.c == 0 else 0) | 0x20 | (0x40 if one is not None and one.protect else 0)])

        def ends(st1: int = 0, st2: int = 0, at: bytes = b"\0\0\0\0", data: bytes = b"") -> tuple[bytes, bytes]:
            return data, bytes([(0x40 if st1 or st2 else 0) | head << 2, st1, st2]) + at
        if one is None:
            return ends(0x01)
        m, c = one.medium, drive.c
        if what == 0x0A:                                             # the next address that comes by
            seen = sorted(drive._track(c, head).values(), key=lambda f: f["at"])
            if not seen:
                return ends(0x01)
            self.under += 1
            f = seen[self.under % len(seen)]
            return ends(at=bytes([f["c"], f["h"], f["r"], f["n"]]))
        if what in (0x05, 0x09, 0x0D) and one.protect:
            return ends(0x02)
        if what == 0x0D:
            count = order[3] if len(order) > 5 else 0
            if len(order) < 6 or order[2] != 2 or not count or len(data) < count * 4 or (count - 1) * (552 + m.gap2 + order[4]) + 720 > m.cells // 16:
                return ends(0x04)
            drive.format_track(c, head, order[5], [data[k * 4:k * 4 + 4] for k in range(count)], order[4])
            return ends()
        if what not in (0x05, 0x06, 0x09, 0x0C, 0x02) or len(order) < 9:
            return b"", b"\x80"
        track, side, r, n, last = order[2:7]
        out, many = bytearray(), len(data) // 512 if what in (0x05, 0x09) else 256
        for k in range(many):
            found = drive._track(c, head)
            if r not in found and what not in (0x05, 0x09):
                found = drive._track(c, head, True)
            here = bytes([track, side, r, n])
            if r not in found or n != 2 or found[r]["c"] != track:
                return ends(0x04 if found else 0x01, 0x10 if track != c and found else 0, here, bytes(out))
            first = (c * 2 + head) * m.sectors + r - 1
            if what in (0x05, 0x09):
                try:
                    drive.write(first, data[k * 512:k * 512 + 512])
                except (Unreadable, FloppyError):
                    return ends(0x04, 0, here)
            else:
                piece, lost = drive.read(first, 1)
                if lost:
                    return ends(0x20, 0x20, here, bytes(out))
                out += piece
            if r >= last:
                if order[0] & 0x80 and not head:
                    head, r = 1, 1
                    side = 1
                    continue
                return ends(at=bytes([track + 1, side, 1, n]), data=bytes(out))
            r += 1
        return ends(at=bytes([track, side, r, n]), data=bytes(out))


class _Listener:
    def __init__(self, port: int, serve: Any) -> None:
        self.links: set[socket.socket] = set()
        self.serve, self.stopped = serve, False
        self.socket = socket.socket()
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.socket.bind(("127.0.0.1", port))
        except OSError as error:
            self.socket.close()
            raise FloppyError(f"port {port} cannot be used: {error.strerror}") from None
        self.socket.listen(8)
        self.port = self.socket.getsockname()[1]
        threading.Thread(target=self._wait, daemon=True, name="floppy drive").start()

    def _wait(self) -> None:
        while not self.stopped:
            try:
                link, _ = self.socket.accept()
            except OSError:
                return
            link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.links.add(link)
            threading.Thread(target=self._talk, args=(link,), daemon=True).start()

    def _talk(self, link: socket.socket) -> None:
        try:
            self.serve(link)
        except (OSError, EOFError, struct.error, ValueError):
            pass
        finally:
            self.links.discard(link)
            link.close()

    def stop(self) -> None:
        self.stopped = True
        for one in (self.socket, *list(self.links)):
            try:
                one.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.socket.close()


class Server:
    """The two doors of a drive: ``port`` for programs, ``nbd`` for virtual machines. 0 lets the system choose."""

    def __init__(self, drive: Drive, port: int = PORT, nbd: int = NBD_PORT) -> None:
        self.unit = Unit(drive)
        self.programs = _Listener(port, self._program)
        try:
            self.machines = _Listener(nbd, self._machine)
        except FloppyError:
            self.programs.stop()
            raise

    def _program(self, link: socket.socket) -> None:
        come = link.makefile("rb")
        while len(head := come.read(23)) == 23 and head[:1] == b"E":
            way, long, size = head[1], head[2], int.from_bytes(head[19:23], "big")
            if long > 16 or size > 1 << 23:
                return
            data = come.read(size) if way == 2 else b""
            if way == 2 and len(data) != size:
                return
            status, back, sense = self.unit.execute(head[3:19], data)
            back = back[:size] if way == 1 else b""
            link.sendall(bytes([status, len(sense)]) + len(back).to_bytes(4, "big") + sense + back)

    def _machine(self, link: socket.socket) -> None:
        come, drive = link.makefile("rb"), self.unit.drive

        def take(form: str) -> tuple[Any, ...]:
            data = come.read(struct.calcsize(form))
            if len(data) < struct.calcsize(form):
                raise EOFError
            return struct.unpack(form, data)
        link.sendall(b"NBDMAGICIHAVEOPT" + struct.pack(">H", 3))
        quiet = take(">I")[0] & 2
        with drive.lock:
            one = drive.need()
            size, flags = one.medium.bytes, 1 | 4 | (2 if one.protect else 0)
        while True:
            magic, option, long = take(">QII")
            if magic != 0x49484156454F5054 or long > 4096:
                return
            come.read(long)
            answer = lambda kind, body=b"": link.sendall(struct.pack(">QIII", 0x3E889045565A9, option, kind, len(body)) + body)      # noqa: B023, E731
            if option == 1:
                link.sendall(struct.pack(">QH", size, flags) + (b"" if quiet else bytes(124)))
                break
            if option in (6, 7):
                answer(3, struct.pack(">HQH", 0, size, flags))
                answer(3, struct.pack(">HIII", 3, 512, 512, 1 << 20))
                answer(1)
                if option == 7:
                    break
            elif option == 3:
                answer(2, struct.pack(">I", 0))
                answer(1)
            elif option == 2:
                answer(1)
                return
            else:
                answer(0x80000001)
        while True:
            magic, _, kind, handle, first, long = take(">IHH8sQI")
            if magic != 0x25609513 or kind == 2 or long > 1 << 22:
                return
            data, back, fault = come.read(long) if kind == 1 else b"", b"", 0
            try:
                with drive.lock:
                    if drive.disk is not one:
                        fault = 5                                          # it was taken out while the machine runs
                    elif first % 512 or long % 512:
                        fault = 22
                    elif kind == 0:
                        back, lost = drive.read(first // 512, long // 512)
                        fault = 5 if lost else 0
                    elif kind == 1:
                        if one.protect:
                            fault = 1
                        else:
                            drive.write(first // 512, data)
                    elif kind == 3:
                        one.save()
                    else:
                        fault = 22
            except (Unreadable, FloppyError):
                fault = 5
            link.sendall(struct.pack(">II8s", 0x67446698, fault, handle) + (b"" if fault else back))

    def about(self) -> dict[str, Any]:
        return {"port": self.programs.port, "nbd": self.machines.port, "programs": len(self.programs.links), "machines": len(self.machines.links)}

    def stop(self) -> None:
        self.programs.stop()
        self.machines.stop()


# -- for programs --------------------------------------------------------------------------------------------------------------------------------------
def library() -> Path:
    return connect.built(disk.folder(), "floppies", "-DFLOPPY")


def starter(port: int) -> Path:
    """``with-floppy.sh program ...``: starts the program with the drive."""
    path = disk.folder() / ("with-floppy" + ("" if port == PORT else f"-{port}") + ".sh")
    text = f"#!/bin/sh\n# Starts a program that finds the emulated floppy drive of embeddyn at {DEVICE} (docs/lab/floppy.md)\nEMBEDDYN_DRIVE_PORT={port} LD_PRELOAD={shlex.quote(str(library().with_name(connect.LASTING)))}${{LD_PRELOAD:+:$LD_PRELOAD}} exec \"$@\"\n"
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
    return path


def ways(about: dict[str, Any]) -> list[dict[str, Any]]:
    """How programs reach the drive: {id, name, text, commands}."""
    program: dict[str, Any] = {"id": "program", "name": "A program", "text": f"The Lab starts it, and it finds the drive at {DEVICE}. No rights are needed.", "commands": []}
    try:
        program["commands"] = [f"{shlex.quote(str(starter(about['port'])))} mkfs.fat -v -I {DEVICE}"]
    except (ValueError, OSError) as error:
        program["problem"] = str(error)
    return [program, {"id": "machine", "name": "A virtual machine", "text": "QEMU puts the floppy into drive A: of the machine, which can start from it. What the machine writes goes onto the floppy.",
                      "commands": [f"qemu-system-x86_64 -m 64 -boot a -drive if=floppy,format=raw,file=nbd://127.0.0.1:{about['nbd']}/"]}]


def program(line: str, port: int, system: str = "") -> connect.Program:
    return connect.Program(line, port, library(), DEVICE, system)
