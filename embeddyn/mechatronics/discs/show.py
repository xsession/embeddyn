"""The files of a disc in the file browser of this computer.

On Linux the disk service of the desktop (udisks) attaches the stored contents of the disc as a read-only device and mounts it. It lets
the user who sits at the computer do so without a password. What is seen are the contents as they were sent to the drive: scratches and
bad burns do not show here, because this way does not go through the drive.

Nothing is remembered: what is shown is read from the system, so it can be taken away after a restart of the Lab as well."""
from __future__ import annotations

import atexit
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import iso
from .disc import Disc
from .media import DiscError

SECTOR = 2048
COPY = 2 << 30                                                   # the largest disc with several sessions that is copied to show it


class InUse(DiscError):
    """A program has files of the disc open. ``by``: the names of those that can be seen."""

    def __init__(self, by: list[str]) -> None:
        self.by = by
        super().__init__(f"{' and '.join(by) or 'a program'} still uses its files: close it first")


def users(folder: str) -> list[str]:
    """Programs of this user that stand in a folder or have a file of it open."""
    found = set()
    for process in Path("/proc").glob("[0-9]*"):
        try:
            for link in (process / "cwd", *(process / "fd").iterdir()):
                if (to := os.readlink(link)) == folder or to.startswith(folder + "/"):
                    found.add((process / "comm").read_text().strip())
                    break
        except OSError:                                                 # another user's, or it has ended
            continue
    return sorted(found)


def possible() -> str:
    """Why discs cannot be shown on this computer, or nothing."""
    if not sys.platform.startswith("linux"):
        return "Showing a disc in the file browser works on Linux only. Save the disc as an image and open that instead."
    return "" if shutil.which("udisksctl") else "This needs the disk service of the desktop: install udisks2."


def absolute(one: Disc, track: dict[str, Any]) -> bool:
    """Whether the addresses in a track count from the start of the disc, as in sessions that growisofs or wodim add."""
    start = track["from"]
    if not start:
        return False
    head = one.raw(start + 16, 1)
    if head[1:6] != b"CD001":
        return False
    root = int.from_bytes(head[158:162], "little")

    def is_root(sector: int) -> bool:
        data = one.raw(sector, 1)
        return data[0] >= 34 and int.from_bytes(data[2:6], "little") == root and data[32:34] == b"\1\0"
    return start <= root < track["to"] and is_root(root)


def files(one: Disc, track: dict[str, Any], raw: Any = None, most: int = 2000) -> tuple[list[dict[str, Any]], Any]:
    """The files that a track lists, and how to read at the addresses it gives them, through ``raw(sector, count)`` of the disc."""
    raw, start, whole = raw or one.raw, track["from"], absolute(one, track)

    def read(sector: int, count: int) -> Any:
        return raw(sector + (0 if whole else start), count)
    heads = [True]                                                  # the listing reads the session's own descriptors first, up to their end

    def plain(sector: int, count: int) -> bytes:
        got = raw(start + sector, count) if heads[0] and sector < 32 else read(sector, count)
        data: bytes = got[0] if isinstance(got, tuple) else got
        heads[0] = heads[0] and data[1:6] == b"CD001" and data[0] != 255
        return data
    return iso.listing(plain, most), read


def added(one: Disc, paths: list[str | Path], label: str = "") -> iso.Image:
    """The image of some files as it must be to go on this disc next: with the files that are there already, if there are some."""
    begin, before = one.begins, None
    if begin:
        for track in one.tracks:
            there = iso.tree(files(one, track, most=100000)[0], 0 if absolute(one, track) else track["from"])
            before = there if before is None else iso._over(before, there)
    return iso.Image(paths, label, begin, before)


def _files(one: Disc) -> tuple[Path, Path]:
    assert one.path is not None
    return one.path.with_suffix(".img"), one.path.with_suffix(".view")


def shown(one: Disc) -> list[tuple[str, str]]:
    """The devices that show this disc, each with its folder, or with nothing if it is not mounted."""
    return [] if one.path is None else attached(*_files(one))


def attached(*files: Path) -> list[tuple[str, str]]:
    if not sys.platform.startswith("linux"):
        return []
    ours, found = {os.path.realpath(p) for p in files}, []
    for link in Path("/sys/block").glob("loop*/loop/backing_file"):
        try:
            file = link.read_text().rstrip("\n")
        except OSError:
            continue
        if file in ours:
            found.append("/dev/" + link.parts[3])
    if not found:
        return []
    folders = {}
    for row in Path("/proc/self/mounts").read_text().splitlines():
        device, folder = row.split(" ")[:2]
        folders[device] = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), folder)
    return [(d, folders.get(d, "")) for d in sorted(found)]


def _service(*words: str) -> str:
    try:
        done = subprocess.run(["udisksctl", *words, "--no-user-interaction"], capture_output=True, text=True, timeout=30, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiscError(f"the disk service does not answer: {error}") from None
    if done.returncode:
        said = done.stderr.strip().splitlines()[-1:] or ["no reason given"]
        if "NotAuthorized" in said[0]:
            raise DiscError("this system asks for the administrator's password to show discs. It lets only the user who sits at the computer do so")
        raise DiscError(f"the disk service refuses: {re.sub('^.*?Error[.][A-Za-z.]*: ', '', said[0])}")
    return done.stdout


def show(one: Disc, track: int = -1) -> str:
    """Mount a track and return its folder."""
    if why := possible():
        raise DiscError(why)
    if one.path is None or not one.tracks:
        raise DiscError("no track is finished on this disc: burn files first")
    t = one.tracks[track if 0 <= track < len(one.tracks) else -1]
    if one.raw(t["from"] + 16, 1)[1:6] != b"CD001":
        raise DiscError("there is no file system on this track: a file browser has nothing to show")
    hide(one)
    image, view = _files(one)
    with image.open("r+b") as file:                                 # empty sectors at the end are not stored
        file.seek(0, 2)
        if file.tell() < t["to"] * SECTOR:
            file.truncate(t["to"] * SECTOR)
    first, size = t["from"], (t["to"] - t["from"]) * SECTOR
    if absolute(one, t):                                              # the system looks for the first session only: a copy that begins with this one
        if t["to"] * SECTOR > COPY:
            raise DiscError("this disc has several sessions and is too large to be shown")
        view.unlink(missing_ok=True)
        subprocess.run(["cp", "--sparse=always", "--reflink=auto", str(image), str(view)], check=True, timeout=300)
        with view.open("r+b") as file:
            file.seek(16 * SECTOR)
            for k in range(16, 32):
                head = one.raw(first + k, 1)
                file.write(head)
                if head[0] == 255 or head[1:6] != b"CD001":
                    break
        image, first, size = view, 0, t["to"] * SECTOR
    return attach(image, first * SECTOR, size)


def attach(image: Path, first: int, size: int, writable: bool = False) -> str:
    """Make a part of a file a device, mount it, and return its folder."""
    said = _service("loop-setup", *([] if writable else ["-r"]), "-f", str(image), "-o", str(first), "-s", str(size))
    device = re.search(r"/dev/loop\d+", said)
    if not device:
        raise DiscError("the disk service did not say where the disc is")
    try:
        _service("mount", "-b", device[0])
    except DiscError:
        if not any(folder for _, folder in attached(image)):          # some desktops mount what appears by themselves
            detach(image)
            raise
    return next(folder for _, folder in attached(image) if folder)


def hide(one: Disc, force: bool = False) -> None:
    """Take the disc out of the file browser."""
    if one.path is not None:
        detach(*_files(one), force=force)
        _files(one)[1].unlink(missing_ok=True)


def _going(device: str) -> bool:
    """Whether the device ends by itself when the last program lets go of it."""
    try:
        return (Path("/sys/block") / device.rsplit("/", 1)[-1] / "loop/autoclear").read_text().strip() == "1"
    except OSError:
        return True


def mounted(device: str) -> str:
    """The folder of a device, or nothing."""
    for row in Path("/proc/self/mounts").read_text().splitlines():
        if row.split(" ")[0] == device:
            return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), row.split(" ")[1])
    return ""


def mount(device: str) -> str:
    try:
        _service("mount", "-b", device)
    except DiscError:
        if not mounted(device):                                       # some desktops mount what appears by themselves
            raise
    return mounted(device)


def unmount(device: str, force: bool = False) -> None:
    """Unmount it. While a program uses a file, :class:`InUse`; with ``force`` the folder goes all the same."""
    folder = mounted(device)
    for turn in range(6):                                            # the desktop looks into new discs for a moment
        try:
            _service("unmount", "-b", device)
            return
        except DiscError as error:
            if "busy" not in str(error):
                raise
            if turn == 5 and not force:
                raise InUse(users(folder)) from None
            if force and turn >= 2:
                subprocess.run(["sync", "-f", folder], timeout=30, check=False)            # what was copied there is not lost
                _service("unmount", "-f", "-b", device)
                return
            time.sleep(0.4)


def detach(*files: Path, force: bool = False) -> None:
    """Unmount them, as :func:`unmount` does; after ``force`` a program keeps only what it has open."""
    for device, folder in attached(*files):
        if not folder and _going(device):                             # taken away by force before
            continue
        if folder:
            unmount(device, force)
        if any(d == device for d, _ in attached(*files)):             # some systems let the device go with the folder
            try:
                _service("loop-delete", "-b", device)
            except DiscError:
                if any(d == device for d, _ in attached(*files)) and not _going(device):
                    raise


def browse(folder: str) -> None:
    """Open the user's file browser there."""
    opener = shutil.which("xdg-open")
    if opener:
        subprocess.Popen([opener, folder], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


class Desktop:
    """Keeps the disc of a drive on the desktop, as a real one: it comes when it is put in, goes when it is ejected, and comes again
    after a program has written on it."""

    def __init__(self, unit: Any, opened: bool = True) -> None:
        self.unit, self.opens = unit, opened
        self.note, self._held, self._sign, self._met, self._ends = "", None, None, False, threading.Event()
        self._lock = threading.RLock()
        unit.release = self._release
        self._thread = threading.Thread(target=self._follow, daemon=True, name="disc on the desktop")
        self._thread.start()
        atexit.register(self.stop, True)

    def _release(self, one: Disc) -> None:
        with self._lock:
            hide(one)                                                    # fails while a program reads its files: then nothing is changed
            self._sign = None

    def _follow(self) -> None:
        while not self._ends.is_set():
            try:
                self.look()
            except (DiscError, OSError, subprocess.SubprocessError) as error:
                self.note = str(error)
            self._ends.wait(0.4)

    def look(self) -> None:
        with self._lock:
            if self._ends.is_set():
                return
            unit = self.unit
            one = None if unit.open else unit.disc
            if self._held is not None and one is not self._held:
                hide(self._held)
                self._held, self._sign, self._met = None, None, False
            if one is None:
                self.note = "The tray is open" if unit.open else ""
                return
            if unit.changing or unit.session:
                return
            last = one.tracks[-1] if one.tracks else None
            sign = (len(one.tracks), last and (last["from"], last["to"], last["when"]), one.cycles)
            if sign == self._sign:
                return
            self._held, self._sign, self.note = one, sign, ""
            if last is None:
                hide(one)
                self.note = "The disc is empty: there is nothing to show yet"
                return
            folder = show(one)
            if self.opens and not self._met:                             # once for each time it is put in
                browse(folder)
            self._met = True

    def eject(self, force: bool = False) -> None:
        """Off the desktop, and out of the drive. :class:`InUse`, and nothing changes, while a program uses its files."""
        with self._lock:
            if self._held is not None:
                hide(self._held, force)
            self._held, self._sign, self._met, self.note = None, None, False, ""
            self.unit.load(None)

    def stop(self, force: bool = False) -> None:
        """No longer on the desktop. While a program uses its files, :class:`InUse`, and all stays as it was."""
        with self._lock:
            if self._held is not None:
                hide(self._held, force)
                self._held = None
            self.unit.release = None
            self._ends.set()
        atexit.unregister(self.stop)


__all__ = ["Desktop", "InUse", "absolute", "added", "attach", "attached", "browse", "detach", "files", "hide", "mount", "mounted", "possible", "show", "shown", "unmount", "users"]
