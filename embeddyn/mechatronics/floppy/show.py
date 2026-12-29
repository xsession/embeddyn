"""The floppy on the desktop of this computer (Linux, udisks): it appears when it is put in, files can be copied to it and from it, and what is
changed there is written by the drive, sector by sector."""
from __future__ import annotations

import atexit
import subprocess
import threading
import time
from pathlib import Path

from ..discs.show import InUse, attach, attached, browse, detach, possible
from . import fat
from .disk import Disk
from .drive import Drive, Unreadable, image, update
from .media import FloppyError


def _file(one: Disk) -> Path:
    assert one.path is not None
    return one.path.with_suffix(".img")


def shown(one: Disk) -> str:
    """The folder where a floppy is mounted, or nothing."""
    return "" if one.path is None else next((f for _, f in attached(_file(one)) if f), "")


class Desktop:
    def __init__(self, drive: Drive, opened: bool = True) -> None:
        self.drive, self.opens, self.note, self.folder = drive, opened, possible(), ""
        self._held: Disk | None = None
        self._data, self._stamp, self._protect, self._seen, self._when = b"", -1, False, (0, 0), 0.0
        self._ends, self._lock = threading.Event(), threading.RLock()
        self._thread = threading.Thread(target=self._follow, daemon=True, name="floppy on the desktop")
        self._thread.start()
        atexit.register(self.stop, True)

    def _follow(self) -> None:
        while not self._ends.is_set():
            try:
                if not possible():
                    self.look()
            except (ValueError, OSError, subprocess.SubprocessError, Unreadable) as error:
                self.note = str(error)
            self._ends.wait(0.4)

    def look(self) -> None:
        with self._lock:
            if self._ends.is_set():
                return
            one = self.drive.disk
            if self._held is not None and one is not self._held:
                self.away()
            if one is None:
                self.note = ""
                return
            if self._held is None:
                self._come(one, True)
                return
            if self.folder:
                self._bring()
            if self.drive.stamp != self._stamp or one.protect != self._protect:      # a program or a machine wrote on it: show that, once it is quiet
                if time.monotonic() - self.drive.used > 1.5 or one.protect != self._protect:
                    self.away()
                    self._come(one, False)

    def _come(self, one: Disk, first: bool) -> None:
        self._held, self._stamp, self._protect, self.note, self.folder = one, self.drive.stamp, one.protect, "", ""
        data, lost = image(one, self.drive)
        try:
            fat.Volume(data)
        except FloppyError:
            self.note = "The first sector cannot be read: there is nothing to show" if 0 in lost else "The floppy has no file system: format it first"
            return
        self._data = bytes(data)
        file = _file(one)
        detach(file)
        file.write_bytes(self._data)
        self.folder = attach(file, 0, len(self._data), not one.protect)
        self._seen = self._sign()
        self.note = f"{len(lost)} sectors cannot be read: files that lie there are damaged" if lost else ""
        if first and self.opens:
            browse(self.folder)

    def _sign(self) -> tuple[int, int]:
        assert self._held is not None
        s = _file(self._held).stat()
        return s.st_mtime_ns, s.st_size

    def _bring(self, now: bool = False) -> None:
        """What was changed on the desktop goes onto the disk."""
        assert self._held is not None
        sign = self._sign()
        if sign == self._seen and not now:
            return
        new = _file(self._held).read_bytes()
        if len(new) != len(self._data):
            return
        known = self.drive.stamp == self._stamp
        try:
            if new != self._data and not self._held.protect:
                own = self.drive.disk is self._held
                update(self.drive if own else Drive(self._held), self._data, new)
                self._held.save()
                self._data = new
        except Unreadable as error:
            self._data = new                                               # tried once; the program that copied has moved on
            self.note = f"Not everything could be written: {error}"
        self._seen = sign
        if known:
            self._stamp = self.drive.stamp

    def away(self, force: bool = False) -> None:
        """Take it off the desktop, with all that was written there."""
        with self._lock:
            one = self._held
            if one is None:
                return
            if self.folder:
                detach(_file(one), force=force)                          # InUse while a program uses its files: then it stays
                self._bring(True)
                _file(one).unlink(missing_ok=True)
            self._held, self.folder, self._stamp = None, "", -1

    def eject(self, force: bool = False) -> None:
        with self._lock:
            self.away(force)
            self.drive.load(None)

    def stop(self, force: bool = False) -> None:
        with self._lock:
            self.away(force)
            self._ends.set()
        atexit.unregister(self.stop)


__all__ = ["Desktop", "InUse", "possible", "shown"]
