"""Floppies (floppy/): tracks there and back, a drive out of adjustment, damage, the file system, the drive as programs and machines meet it, the page's API."""
from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics.floppy import disk, drive, fat, mfm, serve, show
from embeddyn.mechatronics.floppy.media import MEDIA, FloppyError
from embeddyn.mechatronics.gui import floppies as lab

LINUX = pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("gcc"), reason="programs get the drive on Linux, with a compiler")


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_FLOPPIES_DIR", str(tmp_path / "floppies"))
    yield
    lab.do({"do": "disconnect", "force": True})
    lab._drives.clear()
    lab._works.clear()
    lab._set.update(speed=0.0, align=0.0, paced=False)


@pytest.fixture
def folder(tmp_path):
    to = tmp_path / "files"
    (to / "a folder with a long name").mkdir(parents=True)
    (to / "Read me (árvíz).txt").write_text("hello floppy\n" * 300, encoding="utf-8")
    (to / "a folder with a long name" / "NOISE.BIN").write_bytes(np.random.default_rng(1).bytes(100_000))
    return to


def good(one, c, h, **settings):
    return sum(f["ok"] for f in drive.Drive(one, **settings).turn(c, h).values())


# -- tracks ----------------------------------------------------------------------------------------------------------------------------
def test_the_code_keeps_its_rules():
    assert mfm.crc(b"\xA1\xA1\xA1\xFE\x00\x00\x01\x02") == 0xCA6F                # as in every PC's first sector
    data = np.random.default_rng(3).bytes(4000)
    cells = mfm.encode(data)
    gaps = np.diff(np.flatnonzero(cells))
    assert gaps.min() == 2 and gaps.max() == 4
    assert np.packbits(cells[1::2]).tobytes() == data
    assert mfm.MARK not in cells.tobytes()                                          # data never look like an address mark


@pytest.mark.parametrize("kind", list(MEDIA))
def test_every_kind_reads_back_through_the_head(kind):
    one, m = disk.create("k", kind), MEDIA[kind]
    noise = np.random.default_rng(4).bytes(m.sectors * 512)
    drive.Drive(one).write((m.tracks * 2 - 1) * m.sectors, noise)                 # the innermost track, where it is tightest
    found = drive.Drive(one).turn(m.tracks - 1, 1)
    assert b"".join(found[r]["data"] for r in range(1, m.sectors + 1)) == noise and all(f["ok"] for f in found.values())
    assert good(one, 0, 0) == m.sectors


def test_the_quick_way_finds_what_the_loop_finds():
    one = disk.create("q", "3.5-hd")
    one.damage([{"kind": "magnet", "x": 30, "y": 0, "size": 8}])
    for c, speed in ((0, 0), (50, 0), (75, 3)):
        _, seen, high = drive.pulses(one, c, 0, 0, np.random.default_rng(1))
        times = seen[high > drive.FAINT] / (1 + speed / 100)
        places = drive.follow(times, 1.0, 1.0)[0]
        loop = np.zeros(places[-1] + 1, np.uint8)
        loop[places] = 1
        ok = [{f["r"]: f["data"] for f in mfm.fields(cells) if f["ok"]} for cells in (loop, drive.separate(times, 1.0)[0])]
        assert ok[0] == ok[1] and len(ok[0]) > 14


def test_a_drive_out_of_adjustment():
    one = disk.create("s", "3.5-hd")
    assert good(one, 40, 0, speed=3) == good(one, 40, 0, speed=-3) == 18
    assert good(one, 40, 0, speed=14) == 0
    assert good(one, 40, 0, align=40) == 18 and good(one, 40, 0, align=110) == 0
    other = drive.Drive(one, align=90)                                             # it writes beside the track: it reads that, a good drive does not
    for h in (0, 1):
        other.format_track(20, h)
    assert good(one, 20, 0, align=90) == 18 and good(one, 20, 0) == 0


def test_a_magnet_can_be_written_over_and_a_scratch_not():
    one = disk.create("m", "3.5-hd")
    m = one.medium
    disk.fill(one, np.random.default_rng(6).bytes(m.bytes))                        # zeros survive more: they are all clock and no data
    turn = 2 * np.pi * one.fields(10, 0)[4]["at"] / m.cells                          # over the address of sector 5
    one.damage([{"kind": "magnet", "x": m.radius(10, 0) * np.cos(turn), "y": m.radius(10, 0) * np.sin(turn), "size": 6}])
    d = drive.Drive(one)
    assert good(one, 10, 0) < 18 and not one.touched(79, 0) and good(one, 79, 0) == 18
    old, lost = drive.image(one)
    new = bytearray(old)
    new[360 * 512:380 * 512] = b"z" * 10240                                     # over the harmed place: what has lost its address is told, the rest is written
    with pytest.raises(drive.Unreadable) as told:
        drive.update(d, old, new)
    assert set(told.value.sectors) <= set(lost) and d.read(360, 20)[0].count(b"z") >= 512 * (20 - len(told.value.sectors))
    d.format_track(10, 0)
    assert good(one, 10, 0) == 18
    one.damage([{"kind": "scratch", "x": 12, "y": 16, "x2": 24, "y2": 32, "width": 0.3}])
    d.write(360, np.random.default_rng(7).bytes(18 * 512))
    assert good(one, 10, 0) < 18
    data, lost = drive.image(one)
    assert 80 <= len(lost) <= 400 and len(data) == m.bytes


def test_protection_and_what_was_never_formatted():
    one = disk.create("e", "3.5-dd", formatted=False)
    d = drive.Drive(one)
    assert d.read(0, 2)[1] == [0, 1]
    with pytest.raises(drive.Unreadable):
        d.write(0, bytes(512))
    d.format_track(0, 0)
    d.write(3, b"x" * 512)
    assert d.read(3, 1) == (b"x" * 512, [])
    one.protect = True
    with pytest.raises(FloppyError, match="protected"):
        d.write(3, bytes(512))


# -- files -------------------------------------------------------------------------------------------------------------------------------
def test_files_go_on_and_off(folder, tmp_path):
    one = disk.create("f", "3.5-hd", label="My label")
    old, _ = drive.image(one)
    v = fat.Volume(new := bytearray(old))
    v.add(folder)
    drive.update(drive.Drive(one), old, new)
    one.save()
    disk._open.clear()                                                                # from the file again
    v = fat.Volume(drive.image(disk.find("f"))[0])
    names = [f["name"] for f in v.files()]
    assert "files/Read me (árvíz).txt" in names and "files/a folder with a long name/NOISE.BIN" in names
    assert v.read(v.find("files/a folder with a long name/noise.bin")) == (folder / "a folder with a long name" / "NOISE.BIN").read_bytes()
    free = v.free
    v.add(folder)                                                                       # the same again replaces
    assert v.free == free
    if checker := shutil.which("fsck.fat") or shutil.which("fsck.fat", path="/sbin:/usr/sbin"):
        (tmp_path / "x.img").write_bytes(v.image)
        assert subprocess.run([checker, "-n", str(tmp_path / "x.img")], capture_output=True).returncode == 0
    v.delete(v.find("files"))
    assert v.free == 1457664 and not v.files()
    big = tmp_path / "big"
    big.write_bytes(bytes(1457665))
    with pytest.raises(FloppyError, match="full"):
        v.add(big)


# -- the drive for others -----------------------------------------------------------------------------------------------------------------
def test_the_controller(folder):
    one = disk.create("c", "3.5-hd")
    u = serve.Unit(drive.Drive(one))
    u.controller(bytes([0x0F, 0, 5]), b"")                                            # seek
    noise = np.random.default_rng(5).bytes(1024)
    assert u.controller(bytes([0x45, 4, 5, 1, 17, 2, 18, 0x1B, 0xFF]), noise)[1][:3] == b"\x04\x00\x00"
    back, reply = u.controller(bytes([0x46, 4, 5, 1, 17, 2, 18, 0x1B, 0xFF]), b"")
    assert back == noise and reply[0] & 0xC0 == 0
    assert u.controller(bytes([0x46, 4, 6, 1, 17, 2, 18, 0x1B, 0xFF]), b"")[1][:3] == b"\x44\x04\x10"      # another cylinder in the command
    assert u.controller(bytes([0x46, 0, 5, 0, 19, 2, 19, 0x1B, 0xFF]), b"")[1][1] == 0x04                  # no such sector
    assert u.controller(b"\x4A\x00", b"")[1][3:5] == b"\x05\x00"
    assert len(u.controller(bytes([0xC6, 0, 5, 0, 1, 2, 18, 0x1B, 0xFF]), b"")[0]) == 36 * 512               # both sides
    ids = b"".join(bytes([5, 0, r, 2]) for r in range(1, 19))
    assert u.controller(bytes([0x4D, 0, 2, 18, 0x6C, 0xAA]), ids)[1][0] == 0
    assert one.fields(5, 0)[0]["data"] == b"\xAA" * 512
    one.protect = True
    assert u.controller(bytes([0x45, 0, 5, 0, 1, 2, 18, 0x1B, 0xFF]), noise)[1][1] == 0x02


@LINUX
def test_programs_find_it_at_dev_fd0():
    one = disk.create("p", "3.5-hd")
    server = serve.Server(drive.Drive(one), 0, 0)
    try:
        def run(*words):
            return subprocess.run([str(serve.starter(server.programs.port)), *words], capture_output=True, text=True, timeout=30)
        write = "import os; f=os.open('/dev/fd0',os.O_RDWR); os.pwrite(f,b'from a program',100000); print(os.pread(f,14,100000), os.lseek(f,0,2)); os.fsync(f)"
        assert run(sys.executable, "-c", write).stdout == "b'from a program' 1474560\n"
        assert drive.Drive(one).read(195, 1)[0][160:174] == b"from a program"
        one.protect = True
        assert "Read-only" in run(sys.executable, "-c", write).stderr
        server.unit.drive.load(None)
        assert "No medium" in run(sys.executable, "-c", write).stderr
    finally:
        server.stop()


@pytest.mark.skipif(not shutil.which("qemu-img"), reason="needs QEMU")
def test_a_virtual_machine_reads_it(tmp_path):
    one = disk.create("v", "3.5-dd")
    drive.Drive(one).write(700, b"n" * 512)
    server = serve.Server(drive.Drive(one), 0, 0)
    try:
        subprocess.run(["qemu-img", "convert", "-O", "raw", f"nbd://127.0.0.1:{server.machines.port}/", str(tmp_path / "v.img")], check=True, timeout=30)
        assert (tmp_path / "v.img").read_bytes() == bytes(drive.image(one)[0])
    finally:
        server.stop()


def test_the_desktop_brings_changes_back(monkeypatch, folder, tmp_path):
    mounted = set()
    monkeypatch.setattr(show, "possible", lambda: "")
    monkeypatch.setattr(show, "attach", lambda image, first, size, writable: mounted.add(image) or str(tmp_path / "mnt"))
    monkeypatch.setattr(show, "detach", lambda *files, force=False: mounted.difference_update(files))
    one = disk.create("desk", "3.5-hd")
    d = drive.Drive(one)
    desk = show.Desktop(d, opened=False)
    try:
        desk.look()
        file = one.path.with_suffix(".img")
        assert file in mounted and desk.folder
        new = bytearray(file.read_bytes())
        fat.Volume(new).add(folder / "Read me (árvíz).txt")
        time.sleep(0.02)
        file.write_bytes(new)
        desk.look()
        assert [f["name"] for f in fat.Volume(drive.image(one)[0]).files()] == ["Read me (árvíz).txt"]
        d.load(None)
        desk.look()
        assert not mounted and not file.exists()
    finally:
        desk.stop()


def test_disconnecting_asks_while_a_program_uses_the_files(monkeypatch, tmp_path):
    there, busy = set(), [True]

    def detach(*files, force=False):
        if busy[0] and there & set(files) and not force:
            raise show.InUse(["an editor"])
        there.difference_update(files)
    monkeypatch.setattr(show, "possible", lambda: "")
    monkeypatch.setattr(show, "attach", lambda image, first, size, writable: there.add(image) or str(tmp_path / "mnt"))
    monkeypatch.setattr(show, "detach", detach)
    monkeypatch.setattr(show, "browse", lambda folder: None)
    disk.create("u", "3.5-hd")

    def insert():
        lab.do({"do": "insert", "name": "u", "port": 0, "nbd": 0})
        until = time.monotonic() + 10
        while not lab.do({"do": "drive"})["drive"]["desk"]["folder"]:
            assert time.monotonic() < until
            time.sleep(0.02)
    insert()
    for what in ("eject", "disconnect"):
        said = lab.do({"do": what})
        assert "an editor" in said["held"] and said["drive"]["name"] == "u" and there
    assert not lab.do({"do": "eject", "force": True})["drive"]["name"] and not there
    insert()
    assert not lab.do({"do": "disconnect", "force": True})["drive"]["on"] and not there
    time.sleep(0.5)
    assert not there                                                                      # and it does not come again


# -- the page ------------------------------------------------------------------------------------------------------------------------------
def test_the_page(folder, tmp_path):
    lab.do({"do": "new", "name": "A", "medium": "3.5-hd"})
    about = lab.do({"do": "add", "name": "A", "paths": [str(folder)]})["disk"]
    sector = next(f["sector"] for f in about["files"] if f["name"].endswith("txt"))
    assert about["use"][sector] == "2" and about["use"][0] == "1" and not about["lost"]
    seen = lab.do({"do": "bytes", "name": "A", "sector": sector})
    assert seen["good"] and seen["lines"][0][2].startswith("hello floppy") and seen["text"].endswith("txt")
    near = lab.do({"do": "look", "name": "A", "side": seen["side"], "x": seen["x"], "y": seen["y"], "wide": 0.3, "tall": 0.3})["tracks"][0]
    assert near["c"] == seen["track"] and bytes(b for _, b in near["bytes"]) in ("hello floppy\n" * 300).encode()
    assert lab.do({"do": "bytes", "name": "A", "track": seen["track"], "side": seen["side"], "cell": near["bytes"][3][0]})["sector"] == sector
    assert 0 < lab.do({"do": "signal", "name": "A", "track": 79, "side": 1})["margin"] < 100
    lab.do({"do": "save", "name": "A", "path": str(tmp_path / "a.img")})
    assert [f["name"] for f in lab.do({"do": "import", "name": "B", "path": str(tmp_path / "a.img")})["disk"]["files"]] == [f["name"] for f in about["files"]]
    lab.do({"do": "delete", "name": "A", "file": "files"})
    assert not lab.do({"do": "format", "name": "A", "quick": True, "label": "new"})["disk"]["files"]
    lab.do({"do": "settings", "align": 120})
    assert lab.do({"do": "open", "name": "B"})["disk"]["why"]
    lab.do({"do": "settings", "align": 0})
    lab.do({"do": "scan", "name": "B"})
    while not (work := lab.do({"do": "frame", "name": "B"})["work"])["done"]:
        time.sleep(0.05)
    assert len(work["rows"]) == 160 and not work["problem"]
    state = lab.do({"do": "insert", "name": "A", "desktop": False, "port": 0, "nbd": 0})["drive"]
    assert state["name"] == "A" and [w["id"] for w in state["ways"]] == ["program", "machine"]
    with pytest.raises(FloppyError, match="out of the drive"):
        lab.do({"do": "remove", "name": "A"})
    state = lab.do({"do": "eject"})["drive"]                                       # the floppy is out, the drive is still there
    assert state["on"] and not state["name"]
    assert lab.do({"do": "insert", "name": "B"})["drive"]["name"] == "B"
    assert not lab.do({"do": "disconnect"})["drive"]["on"]
    assert [d["name"] for d in lab.do({"do": "remove", "name": "A"})["disks"]] == ["B"]
