"""The emulated drives as USB drives (discs/usb.py): the transfers as the kernel's vhci-hcd sends them, and plugging in and out."""
from __future__ import annotations

import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics.discs import attach, connect, disc, drive, iso, mmc, show, usb
from embeddyn.mechatronics.discs.media import DiscError
from embeddyn.mechatronics.floppy import disk, serve
from embeddyn.mechatronics.floppy import drive as floppy
from embeddyn.mechatronics.gui import discs as lab
from embeddyn.mechatronics.gui import floppies as flab


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_DISCS_DIR", str(tmp_path / "discs"))
    monkeypatch.setenv("EMBEDDYN_FLOPPIES_DIR", str(tmp_path / "floppies"))
    yield
    lab.do({"do": "unshare", "force": True})
    flab.do({"do": "disconnect", "force": True})


class Kernel:
    """What vhci-hcd and usb-storage do."""

    def __init__(self, port):
        self.link = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.link.sendall(struct.pack(">HHI", 0x0111, 0x8003, 0) + b"1-1".ljust(32, b"\0"))
        self.come, self.number, self.tag = self.link.makefile("rb"), 0, 0
        assert struct.unpack(">HHI", self.come.read(8)) == (0x0111, 3, 0)
        self.about = self.come.read(312)

    def send(self, end, way, size=0, data=b"", setup=bytes(8), flags=0):
        self.number += 1
        self.link.sendall(struct.pack(">5IIIIII", 1, self.number, 0x10002, way, end, flags, size or len(data), 0, 0, 0) + setup + data)
        return self.number

    def answer(self):
        head = struct.unpack(">5IiIIII", self.come.read(40))
        self.come.read(8)
        return head[1], head[5], head[6]

    def transfer(self, *a, **k):
        number, way = self.send(*a, **k), a[1]
        got, status, size = self.answer()
        assert got == number
        return status, self.come.read(size) if way else size

    def control(self, *setup):
        return self.transfer(0, 1, setup[-1], setup=struct.pack("<BBHHH", *setup))

    def command(self, block, size=0, data=b"", flags=0):
        self.tag += 1
        want = size or len(data)
        assert self.transfer(2, 0, data=struct.pack("<4sIIBBB", b"USBC", self.tag, want, 0 if data else 0x80, 0, len(block)) + bytes(block).ljust(16, b"\0")) == (0, 31)
        back = b""
        if data:
            for k in range(0, len(data), 65536):
                assert self.transfer(2, 0, data=data[k:k + 65536])[0] == 0
        elif size:
            back = self.transfer(1, 1, size, flags=flags)[1]
        status, row = self.transfer(1, 1, 13)
        sign, tag, rest, how = struct.unpack("<4sIIB", row)
        assert (sign, tag, status) == (b"USBS", self.tag, 0) and rest == (0 if data and not how else want - len(back))
        return how, back


@pytest.fixture
def burnt(tmp_path):
    (tmp_path / "x.bin").write_bytes(np.random.default_rng(1).bytes(300_000))
    one = disc.create("a", "dvd-r")
    drive.Burn(one, iso.Image([tmp_path / "x.bin"], "X"), {"speed": 8.0}).run()
    return one


def test_a_disc_over_usb(burnt):
    gadget = usb.Gadget(mmc.Unit(burnt, paced=False), "disc")
    try:
        k = Kernel(gadget.port)
        assert struct.unpack(">H", k.about[300:302])[0] == 0x1209 and k.about[-2:] == b"\1\1"
        assert k.control(0x80, 6, 0x100, 0, 18)[1][:2] == b"\x12\1"
        whole = k.control(0x80, 6, 0x200, 0, 255)[1]
        assert len(whole) == 32 == struct.unpack_from("<H", whole, 2)[0] and whole[14:17] == b"\x08\x06\x50"
        assert k.control(0x80, 6, 0x303, 0x409, 255)[1][2:].decode("utf-16-le") == usb.serial("disc")
        assert k.control(0x80, 6, 0x600, 0, 10)[0] == usb.STALL and k.control(0xA1, 0xFE, 0, 0, 1) == (0, b"\0")
        assert k.command([0x12, 0, 0, 0, 36], 36)[1][8:16] == b"EMBEDDYN"
        assert k.command([0] * 6)[0] == 1                                                           # a new disc is told once
        assert k.command([3, 0, 0, 0, 18], 18)[1][12] == 0x28
        assert k.command([0] * 6) == (0, b"")
        assert k.command([0x28, 0, 0, 0, 0, 16, 0, 0, 4, 0], 8192) == (0, burnt.raw(16, 4))
        assert k.command([0x28, 0, 0x7F, 0, 0, 0, 0, 0, 1, 0], 2048) == (1, b"")                      # beyond the end: no data, but an answer
        assert k.command([3, 0, 0, 0, 96], 96)[1][2] == 5
    finally:
        gadget.stop()
    assert k.come.read(1) == b""                                                                     # the plug is pulled


def test_what_is_called_off_is_not_answered_twice(burnt):
    unit, go = mmc.Unit(burnt, paced=False), threading.Event()
    slow = type("Slow", (), {"execute": staticmethod(lambda block, data: (go.wait(5), unit.execute(block, data))[1])})
    gadget = usb.Gadget(slow, "disc")
    try:
        k = Kernel(gadget.port)
        k.transfer(2, 0, data=struct.pack("<4sIIBBB", b"USBC", 9, 36, 0x80, 0, 6) + bytes([0x12, 0, 0, 0, 36]).ljust(16, b"\0"))
        waits = k.send(1, 1, 36)
        k.link.sendall(struct.pack(">5II", 2, 99, 0x10002, 0, 0, waits) + bytes(24))
        assert k.answer()[:2] == (99, usb.GONE)
        go.set()
        k.transfer(0, 1, 0, setup=struct.pack("<BBHHH", 0x21, 0xFF, 0, 0, 0))                          # the system resets the drive, and goes on
        time.sleep(0.1)
        assert k.command([0x12, 0, 0, 0, 36], 36)[1][8:16] == b"EMBEDDYN"
        # a transfer in several parts of which the first already comes short: the others wait to be called off
        k.transfer(2, 0, data=struct.pack("<4sIIBBB", b"USBC", 10, 2048, 0x80, 0, 6) + bytes([0x12, 0, 0, 0, 96]).ljust(16, b"\0"))
        first, second = k.send(1, 1, 1024, flags=1), k.send(1, 1, 1024, flags=1)
        assert k.answer() == (first, usb.SHORT, 94) and len(k.come.read(94)) == 94
        k.link.sendall(struct.pack(">5II", 2, 100, 0x10002, 0, 0, second) + bytes(24))
        assert k.answer()[:2] == (100, usb.GONE)
        assert k.transfer(1, 1, 13)[1][:8] == struct.pack("<4sI", b"USBS", 10)
    finally:
        gadget.stop()


def test_a_floppy_over_usb():
    one = disk.create("f", "3.5-hd")
    gadget = usb.Gadget(serve.Unit(floppy.Drive(one)), "floppy")
    try:
        k, data = Kernel(gadget.port), np.random.default_rng(2).bytes(40 * 512)
        assert k.command([0x25] + [0] * 9, 8) == (0, struct.pack(">II", 2879, 512))
        assert k.command([0x2A, 0, 0, 0, 1, 0, 0, 0, 40, 0], data=data)[0] == 0
        assert k.command([0x28, 0, 0, 0, 1, 0, 0, 0, 40, 0], len(data)) == (0, data)
        one.protect = True
        assert k.command([0x2A, 0, 0, 0, 1, 0, 0, 0, 1, 0], data=data[:512])[0] == 1
        assert k.command([3, 0, 0, 0, 18], 18)[1][12] == 0x27                                          # and it says why
    finally:
        gadget.stop()


def test_the_helper_hands_the_connection_over(monkeypatch, tmp_path, burnt):
    (tmp_path / "status").write_text("hub port sta spd dev      sockfd local_busid\nhs  0000 006 003 00010002 000003 1-1\nhs  0001 004 000 00000000 000000 0-0\nss  0008 004 000 00000000 000000 0-0\n")
    monkeypatch.setattr(attach, "HUB", tmp_path)
    gadget = usb.Gadget(mmc.Unit(burnt), "disc")
    try:
        attach.main(gadget.port)
    finally:
        gadget.stop()
    port, _, device, speed = (tmp_path / "attach").read_text().split()
    assert (port, device, speed) == ("1", str(1 << 16 | 2), "3")


@pytest.fixture
def system(monkeypatch, tmp_path):
    """A system that takes the drive, or not, without a password."""
    has = {"drive": False, "folder": "", "code": 0, "busy": False}

    def asks(words, **more):
        if words[0] != "pkexec":
            return real(words, **more)
        assert words[:3] == ["pkexec", "/usr/bin/python3", "-I"] and Path(words[3]).is_file() and int(words[4])
        has["drive"] = has["code"] == 0
        return real([sys.executable, "-c", f"raise SystemExit({has['code']})"], stderr=subprocess.PIPE, text=True)

    def unmount(device, force=False):
        if has["busy"] and not force:
            raise show.InUse(["an editor"])
        has["folder"] = ""
    real = subprocess.Popen
    monkeypatch.setattr(usb.subprocess, "Popen", asks)
    monkeypatch.setattr(usb, "possible", lambda: "")
    monkeypatch.setattr(usb, "devices", lambda kind: ["/dev/sr7"] if has["drive"] and lab._net.get("plug") is not None else [])
    monkeypatch.setattr(usb.Gadget, "stop", lambda self, stop=usb.Gadget.stop: (has.update(drive=False), stop(self)) and None)
    monkeypatch.setattr(show, "mounted", lambda device: has["folder"])
    monkeypatch.setattr(show, "mount", lambda device: has.update(folder="/media/x") or "/media/x")
    monkeypatch.setattr(show, "unmount", unmount)
    monkeypatch.setattr(show, "browse", lambda folder: None)
    monkeypatch.setattr(show, "possible", lambda: "not in a test")                                  # nothing comes to the real desktop
    return has


def waits(what):
    until = time.monotonic() + 10
    while not what():
        assert time.monotonic() < until
        time.sleep(0.05)


def test_the_page_gives_the_drive_to_the_system(burnt, system):
    now = lambda: lab.do({"do": "drive"})["drive"]                                                    # noqa: E731
    lab.do({"do": "share", "name": "a", "port": 0, "desktop": False})
    lab.do({"do": "system"})
    waits(lambda: now()["system"]["folder"] == "/media/x")
    assert now()["system"]["device"] == "/dev/sr7" and now()["desk"]["folder"] == "/media/x"
    system["busy"] = True
    assert "an editor" in lab.do({"do": "eject"})["held"] and now()["name"] == "a"
    system["busy"] = False
    assert not lab.do({"do": "eject"})["drive"]["name"] and not system["folder"] and now()["system"]["device"]
    lab.do({"do": "insert", "name": "a"})
    waits(lambda: now()["system"]["folder"])
    assert not lab.do({"do": "unshare"})["drive"]["on"] and not system["drive"] and not system["folder"]


def test_without_the_password_nothing_changes(burnt, system):
    system["code"] = 126
    lab.do({"do": "share", "name": "a", "port": 0, "desktop": False})
    lab.do({"do": "system"})
    waits(lambda: lab.do({"do": "drive"})["drive"]["system"]["failed"])
    state = lab.do({"do": "drive"})["drive"]
    assert state["on"] and "password" in state["system"]["note"]


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("gcc"), reason="programs get the drive on Linux, with a compiler")
def test_a_program_that_names_another_drive_is_told_which_it_is():
    with pytest.raises(DiscError, match="/dev/sr3 is not the emulated drive.*finds it at /dev/sr9.*Connect to this system"):
        connect.Program("wodim dev=/dev/sr3 -atip", 1)
    with pytest.raises(DiscError, match="/dev/sda is not"):
        serve.program("mkfs.fat -I /dev/sda", 1)


def test_the_files_of_a_floppy_belong_to_the_system_while_it_has_it(system, tmp_path):
    flab.do({"do": "new", "name": "f", "medium": "3.5-hd"})
    flab.do({"do": "insert", "name": "f", "port": 0, "nbd": 0, "desktop": False})
    flab.do({"do": "system"})
    with pytest.raises(ValueError, match="this system uses the floppy"):
        flab.do({"do": "format", "name": "f"})
    flab.do({"do": "eject"})
    flab.do({"do": "format", "name": "f", "quick": True})


@pytest.mark.parametrize("what", ["erase", "reset"])
def test_a_disc_is_emptied_in_the_drive(burnt, system, what):
    burnt.damage([{"kind": "scratch", "x": 30, "y": 0, "x2": 40, "y2": 5, "width": 0.1}])
    burnt.save()
    lab.do({"do": "share", "name": "a", "port": 0, "desktop": False})
    lab.do({"do": "system"})
    now = lambda: lab.do({"do": "drive"})["drive"]                                                    # noqa: E731
    waits(lambda: now()["system"]["folder"])
    system["busy"] = True
    assert "an editor" in lab.do({"do": what, "name": "a"})["held"] and burnt.tracks                 # asked first: nothing is gone
    system["busy"] = False
    unit = lab._net["unit"]
    unit.execute(bytes(6)), unit.execute(bytes(6))
    after = lab.do({"do": what, "name": "a"})
    assert not after["disc"]["tracks"] and not after["disc"]["used"] and not burnt.raw(16, 1).strip(b"\0")
    assert bool(after["disc"]["defects"]) == (what == "erase")
    assert now()["name"] == "a" and "empty" in now()["desk"]["note"]
    assert unit.execute(bytes(6))[0] == 2                                                             # the system hears of another disc
    lab.do({"do": "unshare"})
    drive.Burn(burnt, iso.Image([Path(__file__)], "AGAIN"), {"speed": 8.0}).run()                      # though a real dvd-r could not
    assert disc.find("a").tracks


@pytest.mark.parametrize("what", ["erase", "reset"])
def test_a_floppy_is_emptied_in_the_drive(system, tmp_path, what):
    (tmp_path / "a.txt").write_text("a")
    flab.do({"do": "new", "name": "f", "medium": "3.5-hd"})
    flab.do({"do": "add", "name": "f", "paths": [str(tmp_path / "a.txt")]})
    flab.do({"do": "defects", "name": "f", "defects": [{"kind": "magnet", "x": 30, "y": 0, "size": 2}]})
    flab.do({"do": "insert", "name": "f", "port": 0, "nbd": 0, "desktop": False})
    unit = flab._net["server"].unit
    assert unit.execute(bytes(6), b"")[0] == 0
    after = flab.do({"do": what, "name": "f"})
    assert not after["disk"]["files"] and bool(after["disk"]["defects"]) == (what == "erase") and after["drive"]["name"] == "f"
    assert unit.execute(bytes(6), b"")[0] == 2 and unit.execute(bytes(6), b"")[0] == 0
    flab.do({"do": "protect", "name": "f", "on": True})
    if what == "erase":
        with pytest.raises(ValueError, match="write-protected"):
            flab.do({"do": what, "name": "f"})
    else:
        assert not flab.do({"do": what, "name": "f"})["disk"]["protect"]
