"""Files and folders as the image that is written on a disc: ISO 9660 with the Joliet names, which every computer reads."""
from __future__ import annotations

import calendar
import os
import re
import struct
import time
from pathlib import Path
from typing import BinaryIO, Iterator

from .media import DiscError

SECTOR = 2048
MOST = 0xFFFFF800                              # bytes in one extent; larger files get several


def _both(v: int, size: int) -> bytes:
    return v.to_bytes(size, "little") + v.to_bytes(size, "big")


def _sectors(size: int) -> int:
    return (size + SECTOR - 1) // SECTOR


class _Item:
    def __init__(self, path: Path | None, name: str, size: int, when: float) -> None:
        self.path, self.name, self.size, self.when = path, name, size, when
        self.children: list[_Item] | None = None
        self.at = 0
        self.places = {False: (0, 0), True: (0, 0)}       # of a folder: its sector and size, for each of the two trees
        self.names = {False: b"", True: b""}


def _collect(path: Path, count: list[int]) -> _Item:
    count[0] += 1
    if count[0] > 100000:
        raise DiscError("that is more than 100000 files")
    stat = path.stat()
    if path.is_dir():
        item = _Item(path, path.name, 0, stat.st_mtime)
        item.children = [_collect(p, count) for p in sorted(path.iterdir()) if not p.is_symlink() and (p.is_dir() or p.is_file())]
        return item
    with path.open("rb"):                                     # better to hear it now than in the middle of a disc
        pass
    return _Item(path, path.name, stat.st_size, stat.st_mtime)


def _name_all(folder: _Item) -> None:
    taken: set[bytes] = set()
    wide: set[bytes] = set()
    for item in folder.children or []:
        stem, dot, tail = item.name.rpartition(".") if item.children is None else (item.name, "", "")
        if not dot:
            stem, tail = item.name, ""
        clean = lambda t, n: re.sub(r"[^A-Z0-9_]", "_", t.upper())[:n]                    # noqa: E731
        ends = "" if item.children is not None else "." + clean(tail, 3) + ";1"
        for k in range(100000):
            mark = f"_{k}" if k else ""
            short = (clean(stem, 27 - len(mark)) or "_") + mark + ends
            if short.encode() not in taken:
                break
        taken.add(short.encode())
        for k in range(100000):
            mark = f"~{k}" if k else ""
            suffix = dot + tail if len(tail) < 20 else ""
            body = re.sub(r'[\x00-\x1f*/:;?\\]', "_", item.name[:len(item.name) - len(suffix)] if suffix else item.name)
            long = (body[:64 - len(mark) - len(suffix)] + mark + re.sub(r'[*/:;?\\]', "_", suffix)).encode("utf-16-be", "replace")
            if long not in wide:
                break
        wide.add(long)
        item.names = {False: short.encode(), True: long}
        if item.children is not None:
            _name_all(item)


def _record(name: bytes, at: int, size: int, when: float, folder: bool, more: bool = False) -> bytes:
    t = time.gmtime(max(when, 0))
    body = _both(at, 4) + _both(size, 4) + bytes([max(0, min(255, t.tm_year - 1900)), t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, min(t.tm_sec, 59), 0, (2 if folder else 0) | (0x80 if more else 0), 0, 0]) + _both(1, 2) + bytes([len(name)]) + name
    body += b"" if len(name) % 2 else b"\0"
    return bytes([len(body) + 2, 0]) + body


def _records(folder: _Item, parent: _Item, wide: bool) -> bytes:
    out = bytearray(_record(b"\0", *folder.places[wide], folder.when, True) + _record(b"\1", *parent.places[wide], parent.when, True))
    for item in sorted(folder.children or [], key=lambda i: i.names[wide]):
        parts = [(item.places[wide][0], item.places[wide][1], False)] if item.children is not None else [
            (item.at + k // SECTOR, min(MOST, item.size - k), item.size - k > MOST) for k in range(0, max(item.size, 1), MOST)]
        for at, size, more in parts:
            one = _record(item.names[wide], at, size, item.when, item.children is not None, more)
            if len(out) % SECTOR + len(one) > SECTOR:
                out += bytes(-len(out) % SECTOR)
            out += one
    return bytes(out) + bytes(-len(out) % SECTOR)


class Image:
    """The image of some files; it is made while it is read, so nothing is written to the computer's own disk.

    A session that is added to a disc starts at the sector ``begin``: its addresses count from the start of the disc, as systems expect
    it, and it lists the files of ``before`` too, because a system shows the last session only."""

    def __init__(self, paths: list[str | Path], label: str = "", begin: int = 0, before: _Item | None = None) -> None:
        given = [Path(p).expanduser() for p in paths]
        for p in given:
            if not p.exists():
                raise DiscError(f"there is no {p}")
        if not given:
            raise DiscError("choose the files first")
        count = [0]
        root = _Item(None, "", 0, time.time())
        root.children = _collect(given[0], count).children if len(given) == 1 and given[0].is_dir() else [_collect(p, count) for p in given]
        self.label = label or (given[0].stem if len(given) == 1 else "FILES")
        if before is not None:
            root = _over(before, root)
        _name_all(root)
        folders: list[tuple[_Item, _Item]] = [(root, root)]
        for folder, _ in folders:                              # grows while it is walked: level by level, as the path table wants it
            folders.extend((c, folder) for c in sorted(folder.children or [], key=lambda i: i.names[False]) if c.children is not None)
        at = begin + 19
        tables = {}
        for wide in (False, True):
            size = sum(8 + max(1, len(f.names[wide])) + max(1, len(f.names[wide])) % 2 for f, _ in folders)
            tables[wide] = (at, at + _sectors(size), size)
            at += 2 * _sectors(size)
        for wide in (False, True):
            for folder, parent in folders:
                size = len(_records(folder, parent, wide))
                folder.places[wide] = (at, size)
                at += _sectors(size)
        self.files: list[_Item] = []
        for folder, _ in folders:
            for item in folder.children or []:
                if item.children is None and item.path is not None:
                    item.at = at
                    at += _sectors(item.size)
                    self.files.append(item)
        self.files = [f for f in self.files if f.size]
        self.sectors = at - begin + 16                                  # a few empty ones at the end: some drives read ahead
        head = bytearray(16 * SECTOR)
        for wide in (False, True):
            head += self._descriptor(root, tables[wide], wide)
        head += b"\xffCD001\x01" + bytes(SECTOR - 7)
        for wide in (False, True):
            order = {id(f): n + 1 for n, (f, _) in enumerate(folders)}
            for end in ("<", ">"):
                table = b"".join(struct.pack(end + "BBIH", len(f.names[wide] or b"\0"), 0, f.places[wide][0], order[id(p)]) + (f.names[wide] or b"\0") + (b"" if len(f.names[wide] or b"\0") % 2 == 0 else b"\0") for f, p in folders)
                head += table + bytes(-len(table) % SECTOR)
        for wide in (False, True):
            for folder, parent in folders:
                head += _records(folder, parent, wide)
        self.head = bytes(head)
        self.starts = [f.at - begin for f in self.files]
        self._open: tuple[Path, BinaryIO] | None = None

    def _descriptor(self, root: _Item, table: tuple[int, int, int], wide: bool) -> bytes:
        text = lambda v, n: re.sub(r"[^A-Z0-9_ ]", "_", v.upper()).encode()[:n].ljust(n)            # noqa: E731
        fill = lambda n: self._wide("", n - n % 2).ljust(n, b"\0") if wide else b" " * n                  # noqa: E731
        now = time.strftime("%Y%m%d%H%M%S00", time.gmtime()).encode() + b"\0"
        out = bytes([2 if wide else 1]) + b"CD001\x01\0" + fill(32) + (self._wide(self.label, 32) if wide else text(self.label, 32)) + bytes(8) + _both(self.sectors, 4)
        out += (b"%/E" if wide else b"").ljust(32, b"\0") + _both(1, 2) * 2 + _both(SECTOR, 2) + _both(table[2], 4)
        out += table[0].to_bytes(4, "little") + bytes(4) + table[1].to_bytes(4, "big") + bytes(4) + _record(b"\0", *root.places[wide], root.when, True)
        out += fill(128) * 3 + (self._wide("EMBEDDYN", 128) if wide else text("EMBEDDYN", 128)) + fill(37) * 3 + now * 2 + b"0" * 16 + b"\0" + b"0" * 16 + b"\0" + b"\x01\0"
        return out.ljust(SECTOR, b"\0")

    @staticmethod
    def _wide(text: str, size: int) -> bytes:
        return (text.encode("utf-16-be", "replace")[:size] + b"\0 " * size)[:size]

    def read(self, sector: int, count: int) -> bytes:
        import bisect
        out = bytearray(self.head[sector * SECTOR:(sector + count) * SECTOR])
        while len(out) < count * SECTOR:
            here = sector + len(out) // SECTOR
            k = bisect.bisect_right(self.starts, here) - 1
            want = count * SECTOR - len(out)
            if k < 0 or here >= self.starts[k] + _sectors(self.files[k].size):
                following = self.starts[k + 1] if k + 1 < len(self.starts) else sector + count
                out += bytes(max(SECTOR, min(want, (following - here) * SECTOR)))
                continue
            item, skip = self.files[k], (here - self.starts[k]) * SECTOR
            if self._open is None or self._open[0] != item.path:
                self.close()
                assert item.path is not None
                self._open = (item.path, item.path.open("rb"))
            size = min(want, _sectors(item.size) * SECTOR - skip)
            self._open[1].seek(skip)
            got = self._open[1].read(min(size, max(0, item.size - skip)))
            out += got + bytes(size - len(got))
        return bytes(out[:count * SECTOR])

    def close(self) -> None:
        if self._open is not None:
            self._open[1].close()
            self._open = None


def _when(t: bytes) -> int:
    try:
        return calendar.timegm((1900 + t[0], *t[1:6])) - int.from_bytes(t[6:7], "big", signed=True) * 900
    except (ValueError, OverflowError):
        return 0


def _over(old: _Item, new: _Item) -> _Item:
    """The files of both; where a name is in both, the new one."""
    mine = {c.name: c for c in new.children or []}
    for c in old.children or []:
        same = mine.get(c.name)
        if same is None:
            mine[c.name] = c
        elif c.children is not None and same.children is not None:
            mine[c.name] = _over(c, same)
    new.children = [mine[n] for n in sorted(mine)]
    return new


def tree(files: list[dict[str, object]], shift: int = 0) -> _Item:
    """A listing as folders and files that are on the disc already."""
    root = _Item(None, "", 0, time.time())
    root.children = []
    folders = {"": root}
    for f in files:
        above, _, name = str(f["name"]).rstrip("/").rpartition("/")
        item = _Item(None, name, int(f.get("size", 0)), float(f.get("when", 0) or time.time()))       # type: ignore[call-overload,arg-type]
        if f.get("folder"):
            item.children = []
            folders[f"{above}/{name}" if above else name] = item
        else:
            item.at = int(f["at"]) + shift                               # type: ignore[call-overload]
        folders[above].children.append(item)                             # type: ignore[union-attr]
    return root


def listing(read, most: int = 2000) -> list[dict[str, object]]:                 # noqa: ANN001
    """The files of an image, read through ``read(sector, count)``: the names of Joliet if it has them."""
    root, wide = None, False
    for k in range(16, 32):
        d = read(k, 1)
        if d[1:6] != b"CD001" or d[0] == 255:
            break
        if d[0] == 1 and root is None or d[0] == 2 and d[88:91] in (b"%/@", b"%/C", b"%/E"):
            root, wide = d[156:190], d[0] == 2
    if root is None:
        return []
    out: list[dict[str, object]] = []

    def walk(at: int, size: int, before: str, depth: int) -> Iterator[None]:
        data = read(at, min(_sectors(size), 4096))
        p, joined = 0, None
        while p < len(data) and len(out) < most:
            n = data[p]
            if n < 34:
                p = (p // SECTOR + 1) * SECTOR
                continue
            r = data[p:p + n]
            p += n
            name = r[33:33 + r[32]]
            if name in (b"\0", b"\1"):
                continue
            text = name.decode("utf-16-be", "replace") if wide else name.decode("latin-1").split(";")[0].rstrip(".")
            here, long = int.from_bytes(r[2:6], "little"), int.from_bytes(r[10:14], "little")
            if r[25] & 2:
                out.append({"name": before + text + "/", "folder": True})
                if depth < 16:
                    yield from walk(here, long, before + text + "/", depth + 1)
            elif joined is not None:
                joined["size"] = int(joined["size"]) + long           # type: ignore[call-overload]
            else:
                out.append({"name": before + text, "at": here, "size": long, "when": _when(r[18:25])})
            joined = out[-1] if r[25] & 0x80 else None
        yield
    for _ in walk(int.from_bytes(root[2:6], "little"), int.from_bytes(root[10:14], "little"), "", 0):
        pass
    return out


def save_file(read, item: dict[str, object], to: Path) -> tuple[int, int]:       # noqa: ANN001
    """Copy a file off a disc: its bytes, and how many sectors could not be read (they come as zeros)."""
    at, size, lost = int(item["at"]), int(item["size"]), 0                        # type: ignore[call-overload]
    new = to.with_name(to.name + ".part")
    with new.open("wb") as out:
        for k in range(0, _sectors(size), 512):
            many = min(512, _sectors(size) - k)
            data, missing = read(at + k, many)
            lost += missing
            out.write(data[:min(len(data), size - k * SECTOR)])
    os.replace(new, to)
    return size, lost
