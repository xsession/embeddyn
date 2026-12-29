"""Optical discs (discs/): each format there and back, damage against its error correction, the drive as programs meet it, the marks of the close-up, the page's API."""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics.discs import channel, closeup, connect, disc, drive, iscsi, iso, mmc, rs, show
from embeddyn.mechatronics.discs.media import BD, CD, DVD, MEDIA, DiscError
from embeddyn.mechatronics.gui import discs as lab

ROOT = Path(__file__).parents[2]
LINUX = pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("gcc"), reason="programs get the drive on Linux, with a compiler")


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_DISCS_DIR", str(tmp_path / "discs"))
    yield
    lab.do({"do": "unshare", "force": True})
    lab._works.clear()


@pytest.fixture
def folder(tmp_path):
    to = tmp_path / "files"
    (to / "sub").mkdir(parents=True)
    (to / "Read me (árvíz).txt").write_text("hello disc\n" * 500, encoding="utf-8")
    (to / "sub" / "noise.bin").write_bytes(np.random.default_rng(1).bytes(400_000))
    return to


def burnt(kind, folder, name="d", **settings):
    one = disc.create(name, kind)
    drive.Burn(one, iso.Image([folder], "TEST"), {"speed": float(MEDIA[kind].speeds[1]), **settings}).run()
    return one


# -- the formats ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("family", [CD, DVD, BD], ids=lambda f: f.key)
def test_a_sector_comes_back_through_the_channel_code(family):
    code, count = channel.CODES[family.key], 4 if family is CD else family.block
    user = np.random.default_rng(2).integers(0, 256, (count, 2048), dtype=np.uint8)
    rows = code.pack(user, 0)
    bits = code.modulate(rows)
    runs = np.diff(np.flatnonzero(bits.reshape(-1)[4096:200000]))
    assert runs.min() >= {"cd": 3, "dvd": 3, "bd": 2}[family.key] and runs.max() <= {"cd": 11, "dvd": 14, "bd": 9}[family.key]
    back, bad = code.demodulate(bits)
    got, good, _ = code.unpack(back, bad) if family is CD else code.unpack(back, bad, 0)
    many = 2 if family is CD else count                                         # the last CD sectors wait for frames that follow
    assert (np.asarray(got)[:many] == user[:many]).all()


def test_reed_solomon_mends_half_as_many_errors_as_it_has_roots():
    rng = np.random.default_rng(3)
    data = rng.integers(0, 256, (50, 100), dtype=np.uint8)
    words = np.concatenate([data, rs.parity(data, 16)], axis=1)
    hurt = words.copy()
    for row in hurt:
        row[rng.choice(116, 8, replace=False)] ^= rng.integers(1, 256, 8, dtype=np.uint8)
    mended, _ = rs.decode(hurt, 16)
    assert (mended == words).all()


def test_the_groove_holds_what_the_box_says():
    for m in MEDIA.values():
        turns = (m.outer ** 2 - m.inner ** 2) * math.pi / (m.pitch * 1e-3)                              # mm of track
        assert turns / (m.cell * 1e-6) == pytest.approx(m.sectors / m.layers * m.family.block_bits / m.family.block, rel=0.01)
        assert 57 < m.outer < 58.7


# -- burning and reading ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind", ["cd-r", "dvd-r", "bd-r"])
def test_what_is_burnt_can_be_read(kind, folder):
    one = burnt(kind, folder)
    reader = drive.Reader(one)
    found = {f["name"]: f for f in iso.listing(lambda a, n: reader.read(a, n)[0])}
    assert found["Read me (árvíz).txt"]["size"] == 5500
    rows = drive.scan(one, 2)
    assert rows and all(r["lost"] == 0 and r["jitter"] < 12 for r in rows)


@pytest.mark.parametrize("kind", ["cd-r", "dvd-r", "bd-r"])
def test_the_marks_are_as_good_at_the_next_speed(kind):
    """The drive's search for the right pulses must settle, not swing: then a little more speed changes the edges little."""
    m = MEDIA[kind]
    speeds = [channel.near(m.speeds[-1] * 1.08 ** -k) for k in range(5)]
    edges = [np.concatenate([e.ravel() for e in channel.marks(m.key, v, 1.0, v)[:2]]) for v in speeds]
    assert max(np.abs(a - b).max() for a, b in zip(edges, edges[1:])) < 0.1                              # channel bits


def test_the_free_room_can_be_filled(folder):
    for kind in MEDIA:
        one = disc.create(kind, kind)
        one.add({"from": 0, "to": 1000, "speed": 4.0, "power": 1.0, "known": 0, "wobble": 0.0, "cycle": 0})
        assert drive.Burn(one, drive.Pattern(one.free)).sectors == one.free                                   # the border between sessions is not free


def test_wrong_power_is_worse_than_the_calibrated(folder):
    good, hot = burnt("cd-r", folder, "a"), burnt("cd-r", folder, "b", calibrate=False, power=1.3)
    assert drive.scan(hot, 1)[0]["jitter"] > drive.scan(good, 1)[0]["jitter"] + 1


def test_a_starved_drive_links_or_spoils_the_disc():
    held, lost = disc.create("held", "cd-r"), disc.create("lost", "cd-r")
    slow = {"speed": 16, "host": 0.6, "buffer": 0.5, "follow": False}
    assert drive.Burn(held, drive.Pattern(8000), {**slow, "protect": True}).run().links > 0 and not held.ruined
    drive.Burn(lost, drive.Pattern(8000), {**slow, "protect": False}).run()
    assert lost.ruined
    with pytest.raises(DiscError, match="ruined"):
        drive.Burn(lost, drive.Pattern(10))


def test_a_scratch_across_the_tracks_is_mended(folder):
    one = burnt("cd-r", folder)
    one.damage([{"kind": "scratch", "x": 24.5, "y": 0.0, "x2": 27.0, "y2": 0.05, "width": 0.3}])
    data, good = drive.Reader(one).read(16, 12)
    assert one.touched(16, 12) and good.all() and data == one.raw(16, 12)


# -- the close-up ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind,least,most", [("cd-r", 2.5, 11.6), ("dvd-r", 2.5, 14.5), ("bd-r", 1.6, 9.6)])
def test_the_marks_are_those_of_the_data(kind, least, most, folder):
    one = burnt(kind, folder)
    m = one.medium
    seen = closeup.look(one, m.inner + 0.01, 0, 20, 12, spend=20)
    assert not seen["more"] and len(seen["tracks"]) == pytest.approx(20 / m.pitch, abs=1.5)
    long = [(b - a) / seen["cell"] for t in seen["tracks"] for a, b in t["marks"]]
    assert len(long) > 20 and min(long) > least and max(long) < most
    sector = next(t["sector"] for t in seen["tracks"] if len(t["marks"]) > 7)
    again = closeup.look(one, m.inner + 0.01, 0.001, 20, 12, spend=20)                                    # 1 um along: the same marks, moved
    a, b = (next(t for t in s["tracks"] if t["sector"] == sector) for s in (seen, again))
    lengths = [[q - p for p, q in t["marks"]][1:-1] for t in (a, b)]
    middle = lengths[0][len(lengths[0]) // 2 - 1:][:3]
    assert any(lengths[1][k:k + 3] == pytest.approx(middle, abs=0.001) for k in range(len(lengths[1]) - 2))


def test_an_empty_disc_has_tracks_without_marks():
    seen = closeup.look(disc.create("e", "dvd-r"), 40, 0, 10, 10)
    assert seen["tracks"] and not any(t["marks"] or t["written"] for t in seen["tracks"]) and not seen["more"]


# -- the drive for programs --------------------------------------------------------------------------------------------------------------
def test_the_commands_of_a_program_burn_and_read():
    one = disc.create("p", "dvd-r")
    unit = mmc.Unit(one)
    assert unit.execute(bytes(6))[0] == 2 and unit.execute(bytes(6))[0] == 0                               # "a new disc" once, then ready
    data = np.random.default_rng(5).bytes(32 * 2048)
    assert unit.execute(bytes([0x2A, 0, 0, 0, 0, 0, 0, 0, 32, 0]), data)[0] == 0
    assert unit.execute(bytes([0x5B, 0, 1, 0, 0, 1, 0, 0, 0, 0]))[0] == 0
    status, back, _ = unit.execute(bytes([0x28, 0, 0, 0, 0, 0, 0, 0, 32, 0]))
    assert status == 0 and back == data and len(one.tracks) == 1
    assert unit.execute(bytes([0xFF] + [0] * 9))[2][2] & 15 == 5                                            # an unknown command: illegal request


def test_a_drive_for_the_network_wants_a_password():
    unit = mmc.Unit(disc.create("n", "cd-r"))
    with pytest.raises(DiscError):
        iscsi.Server(unit, "0.0.0.0", 0)
    with pytest.raises(DiscError):
        iscsi.Server(unit, "10.0.0.5", 0)


@LINUX
def test_a_program_finds_the_drive_and_no_real_one(folder):
    one = burnt("cd-r", folder)
    server = iscsi.Server(mmc.Unit(one), "127.0.0.1", 0)
    code = ("import os,stat,sys,fcntl,array\nst=os.stat('/dev/sr9'); assert stat.S_ISBLK(st.st_mode)\n"
            "f=os.open('/dev/sr9',os.O_RDONLY); size=os.lseek(f,0,2); os.lseek(f,32768,0); assert os.read(f,6)[1:]==b'CD001'\n"
            "assert fcntl.ioctl(f,0x5326,0)==4\n"                                                              # CDROM_DRIVE_STATUS: a disc is in
            "try: os.write(f,b'x'); sys.exit(3)\nexcept OSError: pass\n"
            "try: os.open('/dev/sg0',os.O_RDONLY); sys.exit(4)\nexcept OSError: pass\nprint(size)")
    try:
        done = subprocess.run([sys.executable, "-c", code], env=connect.environment(server.port), capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr
        assert int(done.stdout) >= one.tracks[0]["size"] * 2048
        script = connect.starter(server.port)
        assert subprocess.run([str(script), "head", "-c", "5", "/dev/cdrom"], capture_output=True, timeout=30).returncode == 0
    finally:
        server.stop()
    gone = subprocess.run([sys.executable, "-c", "open('/dev/sr0','rb')"], env=connect.environment(server.port), capture_output=True, text=True, timeout=30)
    assert gone.returncode and "No such device" in gone.stderr                                              # never the computer's own drive


@LINUX
@pytest.mark.skipif(not shutil.which("growisofs") or not shutil.which("genisoimage"), reason="needs growisofs and genisoimage")
@pytest.mark.parametrize("kind", ["dvd-r", "dvd+rw", "bd-r"])
def test_growisofs_burns(kind, folder):
    one = disc.create("g", kind)
    server = iscsi.Server(mmc.Unit(one), "127.0.0.1", 0)
    try:
        done = subprocess.run(["growisofs", "-Z", "/dev/sr9", "-R", "-J", "-quiet", str(folder)], env=connect.environment(server.port), capture_output=True, text=True, timeout=90)
    finally:
        server.stop()
    assert done.returncode == 0, done.stderr
    found = {f["name"]: f for f in iso.listing(lambda a, n: one.raw(a, n))}
    item = found["sub/noise.bin"]
    assert one.raw(item["at"], 196)[:item["size"]] == (folder / "sub" / "noise.bin").read_bytes()


@LINUX
@pytest.mark.skipif(not shutil.which("wodim"), reason="needs wodim")
def test_wodim_burns_as_on_another_computer(folder, tmp_path):
    image = iso.Image([folder], "W")
    (tmp_path / "w.iso").write_bytes(image.read(0, image.sectors))
    one = disc.create("w", "cd-r")
    server = iscsi.Server(mmc.Unit(one), "127.0.0.1", 0)
    try:
        done = subprocess.run(["wodim", "dev=REMOTE:disc@lab:0,0,0", "gracetime=2", str(tmp_path / "w.iso")], env={**os.environ, "RSH": str(connect.remote(server.port))}, capture_output=True, text=True, timeout=90)
    finally:
        server.stop()
    assert done.returncode == 0, done.stderr
    assert one.raw(0, image.sectors) == (tmp_path / "w.iso").read_bytes()


@LINUX
@pytest.mark.skipif(not shutil.which("wodim"), reason="needs wodim")
def test_wodim_finds_a_cd_in_the_drive(folder):
    one = burnt("cd-rw", folder)
    server = iscsi.Server(mmc.Unit(one), "127.0.0.1", 0)
    try:
        run = lambda *words: subprocess.run(["wodim", "dev=/dev/sr9", *words], env=connect.environment(server.port), capture_output=True, text=True, timeout=60)
        tells = run("-atip").stdout
        assert "Is erasable" in tells and "ATIP start of lead out: 359847" in tells
        server.unit.load(disc.create("empty", "cd-r"))
        assert "Is not erasable" in run("-atip").stdout
        server.unit.load(one)
        assert "track:" in run("-toc").stdout
        assert run("gracetime=2", "blank=fast").returncode == 0
    finally:
        server.stop()
    assert not one.tracks


def test_sessions_that_count_from_the_start_of_the_disc_are_known(folder):
    one = burnt("cd-r", folder)
    assert not show.absolute(one, one.tracks[0]) and show.shown(one) == []
    one.tracks.append({**one.tracks[0], "from": 12000, "to": 12400})
    image = iso.Image([folder], "TWO")
    one.put(12000, image.read(0, image.sectors))
    assert not show.absolute(one, one.tracks[1])                                                           # the Lab's own sessions count from their track
    head = bytearray(one.raw(12016, 1))
    root = int.from_bytes(head[158:162], "little")
    at = bytearray(one.raw(12000 + root, 1))
    head[158:162] = at[2:6] = (12000 + root).to_bytes(4, "little")
    one.put(12016, bytes(head))
    one.put(12000 + root, bytes(at))
    assert show.absolute(one, one.tracks[1])


def test_a_second_session_shows_the_files_of_both(folder, tmp_path):
    one = burnt("dvd-r", folder)
    more = tmp_path / "more"
    (more / "sub").mkdir(parents=True)
    (more / "sub" / "new.txt").write_text("new")
    drive.Burn(one, show.added(one, [more], "TWO"), {"speed": 8.0}).run()
    first, last = one.tracks
    assert show.absolute(one, last) and not show.absolute(one, first)
    found, read = show.files(one, last)
    kept = {f["name"]: f for f in found if not f.get("folder")}
    before = [f["name"] for f in show.files(one, first)[0] if not f.get("folder")]
    assert set(kept) == {*before, "sub/new.txt"}
    for name, f in kept.items():
        source = more / name if name == "sub/new.txt" else folder / name
        assert read(f["at"], max(1, -(-f["size"] // 2048)))[:f["size"]] == source.read_bytes()
        assert abs(f["when"] - source.stat().st_mtime) < 2
    (more / "sub" / "new.txt").write_text("newer")                                                          # a third one: what has the same name is replaced
    drive.Burn(one, show.added(one, [more], "THREE"), {"speed": 8.0}).run()
    found, read = show.files(one, one.tracks[-1])
    again = {f["name"]: f for f in found if not f.get("folder")}
    assert set(again) == set(kept) and read(again["sub/new.txt"]["at"], 1)[:5] == b"newer"


def test_a_disc_comes_to_the_desktop_and_goes(folder, monkeypatch):
    seen, there = [], set()
    monkeypatch.setattr(show, "show", lambda one, track=-1: (there.add(one.name), seen.append(one.name), "/media/x")[-1])
    monkeypatch.setattr(show, "hide", lambda one, force=False: there.discard(one.name))
    monkeypatch.setattr(show, "browse", lambda folder: seen.append("window"))
    monkeypatch.setattr(show.Desktop, "_follow", lambda self: None)
    one, rewritten = burnt("dvd-r", folder, "one"), burnt("dvd-rw", folder, "again")
    unit = mmc.Unit(one)
    desk = show.Desktop(unit)
    desk.look(), desk.look()
    assert seen == ["one", "window"]
    unit.attention = None
    assert unit.execute(bytes([0x1B, 0, 0, 0, 2, 0]))[0] == 0                                              # eject
    desk.look()
    assert not there and desk.note == "The tray is open"
    unit.load(rewritten)
    desk.look()
    assert there == {"again"}
    unit.attention = None
    assert unit.execute(bytes([0xA1, 1] + [0] * 10))[0] == 0                                                # blanked: off the desktop first
    assert not there
    desk.look()
    assert "empty" in desk.note and not there
    desk.stop()


@LINUX
def test_the_script_outlives_a_new_library(monkeypatch, tmp_path):
    script = connect.starter(3260)
    source = tmp_path / "drive.c"
    source.write_bytes(connect.SOURCE.read_bytes() + b"\n")
    monkeypatch.setattr(connect, "SOURCE", source)
    connect.library()
    assert not subprocess.run([str(script), "true"], capture_output=True, timeout=30).stderr


# -- the page --------------------------------------------------------------------------------------------------------------------------
def settled(name):
    until = time.monotonic() + 60
    while not (work := lab.do({"do": "frame", "name": name})["work"])["done"]:
        assert time.monotonic() < until
        time.sleep(0.05)
    assert not work["problem"]
    return work


def test_the_page_burns_looks_and_lends(folder, tmp_path):
    lab.do({"do": "new", "name": "a", "medium": "dvd-r"})
    lab.do({"do": "burn", "name": "a", "source": "files", "paths": [str(folder)], "pace": 5000})
    settled("a")
    files = lab.do({"do": "files", "name": "a"})["files"]
    item = next(f for f in files if f["name"].endswith("noise.bin"))
    seen = lab.do({"do": "bytes", "name": "a", "sector": item["at"]})
    assert seen["text"].endswith("noise.bin") and len(seen["lines"]) == 128
    lab.do({"do": "save", "name": "a", "file": item["name"], "to": str(tmp_path / "back.bin")})
    assert (tmp_path / "back.bin").read_bytes() == (folder / "sub" / "noise.bin").read_bytes()
    assert lab.do({"do": "zoom", "name": "a", "x": 24.01, "y": 0, "wide": 10, "tall": 6})["tracks"]
    assert lab.do({"do": "share", "name": "a", "port": 0, "desktop": False})["drive"]["on"]
    with pytest.raises(DiscError, match="shared drive"):
        lab.do({"do": "burn", "name": "a", "source": "pattern"})
    with pytest.raises(DiscError, match="no program"):
        lab.do({"do": "start", "line": "there-is-no-such-program /dev/sr9"})
    state = lab.do({"do": "eject"})["drive"]                                       # the disc is out, the drive is still there
    assert state["on"] and not state["name"]
    assert lab.do({"do": "insert", "name": "a"})["drive"]["name"] == "a"
    lab._net["unit"].session = [0, 0]
    with pytest.raises(DiscError, match="writing"):
        lab.do({"do": "eject"})
    asked = lab.do({"do": "unshare"})
    assert "writing" in asked["held"] and asked["drive"]["on"]
    lab._net["unit"].session = None
    assert not lab.do({"do": "unshare"})["drive"]["on"]
    with pytest.raises(ValueError):
        lab.do({"do": "new", "name": "../a", "medium": "dvd-r"})


@LINUX
def test_the_page_starts_a_program(folder):
    burnt("cd-r", folder, "a")
    lab.do({"do": "share", "name": "a", "port": 0, "desktop": False})
    lab.do({"do": "start", "line": "head -c 32774 /dev/sr9"})
    until = time.monotonic() + 30
    while (now := lab.do({"do": "drive"})["drive"]["program"])["running"] and time.monotonic() < until:
        time.sleep(0.05)
    assert now["code"] == 0 and "CD001" in now["text"]


# -- the firmware -----------------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode (RENODE_BIN)")
def test_the_firmware_burns_a_disc():
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    project = replace(MechatronicProject.load(ROOT / "examples" / "mechatronics" / "disc-writer" / "disc-writer.yaml"), duration_seconds=4.0)
    for now in CoSimulationOrchestrator(project, build_adapters(project)).iterate():
        pass
    assert now["drive.written"] > 0.5 and not now["drive.failed"] and abs(now["drive.asymmetry"]) < 5 and now["drive.jitter"] < 12
