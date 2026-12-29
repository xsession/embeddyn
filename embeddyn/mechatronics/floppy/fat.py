"""The FAT12 file system of floppies, on an image in memory: format, list, read, add, delete. Long names as Windows writes them."""
from __future__ import annotations

import struct
import time
from pathlib import Path
from typing import Any, Iterator

from .media import FloppyError, Medium


def blank(m: Medium, label: str = "") -> bytearray:
    out = bytearray(m.bytes)
    name = "".join(c if c.isascii() and (c.isalnum() or c in " -_") else "_" for c in label.upper())[:11].ljust(11) if label.strip() else "NO NAME    "
    out[0:62] = b"\xEB\x3C\x90" + b"EMBEDDYN" + struct.pack("<HBHBHHBHHHII", 512, m.cluster, 1, 2, m.root, m.total, m.kind, m.fat, m.sectors, 2, 0, 0) + struct.pack("<BBBI", 0, 0, 0x29, int(time.time()) & 0xFFFFFFFF) + name.encode() + b"FAT12   "
    text = b"This floppy holds no system.\r\n"
    out[62:62 + 26] = bytes([0xBE, 0x58, 0x7C, 0xFC, 0x31, 0xC0, 0x8E, 0xD8, 0xAC, 0x08, 0xC0, 0x74, 0x09, 0xB4, 0x0E, 0xBB, 7, 0, 0xCD, 0x10, 0xEB, 0xF2, 0xF4, 0xEB, 0xFD, 0])
    out[0x58:0x58 + len(text)] = text
    out[510:512] = b"\x55\xAA"
    for k in range(2):
        at = (1 + k * m.fat) * 512
        out[at:at + 3] = bytes([m.kind, 0xFF, 0xFF])
    if label.strip():
        at = (1 + 2 * m.fat) * 512
        out[at:at + 32] = name.encode() + bytes([8]) + bytes(10) + _stamp(time.time()) + bytes(6)
    return out


def _stamp(when: float) -> bytes:
    t = time.localtime(max(when, 315532800))
    return struct.pack("<HH", t.tm_hour << 11 | t.tm_min << 5 | t.tm_sec // 2, (t.tm_year - 1980) << 9 | t.tm_mon << 5 | t.tm_mday)


class Volume:
    def __init__(self, image: bytearray) -> None:
        self.image = image
        size, self.cluster, first, fats, self.root, total, _, self.fat = struct.unpack_from("<HBHBHHBH", image, 11)
        if size != 512 or not self.cluster or fats not in (1, 2) or not self.fat or not self.root or not first or total * 512 > len(image) + 511:
            raise FloppyError("there is no FAT file system on this floppy")
        self.fats, self.at = fats, first * 512
        self.folder = self.at + fats * self.fat * 512
        self.data = self.folder + self.root * 32
        self.count = min((total * 512 - self.data) // (self.cluster * 512), self.fat * 512 * 2 // 3 - 2)

    # -- the table
    def next(self, n: int) -> int:
        v = int.from_bytes(self.image[self.at + n * 3 // 2:self.at + n * 3 // 2 + 2], "little")
        return v >> 4 if n & 1 else v & 0xFFF

    def _link(self, n: int, to: int) -> None:
        for k in range(self.fats):
            p = self.at + k * self.fat * 512 + n * 3 // 2
            v = int.from_bytes(self.image[p:p + 2], "little")
            v = v & 0x000F | to << 4 if n & 1 else v & 0xF000 | to
            self.image[p:p + 2] = v.to_bytes(2, "little")

    def chain(self, n: int) -> list[int]:
        out: list[int] = []
        while 2 <= n < self.count + 2 and len(out) <= self.count:
            out.append(n)
            n = self.next(n)
        return out

    @property
    def free(self) -> int:
        return sum(self.next(n) == 0 for n in range(2, self.count + 2)) * self.cluster * 512

    def _place(self, n: int) -> int:
        return self.data + (n - 2) * self.cluster * 512

    # -- folders
    def _entries(self, first: int) -> Iterator[tuple[int, bytes]]:
        size = self.cluster * 512
        spans = [(self.folder, self.root * 32)] if not first else [(self._place(n), size) for n in self.chain(first)]
        for at, long in spans:
            for p in range(at, at + long, 32):
                yield p, bytes(self.image[p:p + 32])

    def _walk(self, first: int, before: str, depth: int) -> Iterator[dict[str, Any]]:
        wide: list[tuple[int, bytes]] = []
        for p, e in self._entries(first):
            if e[0] == 0:
                return
            if e[0] == 0xE5:
                wide = []
                continue
            if e[11] == 0x0F:
                wide.append((p, e))
                continue
            held, wide = wide, []
            if e[11] & 8 or e[0] == 0x2E:
                continue
            short = e[:8].decode("cp437").rstrip() + ("." + e[8:11].decode("cp437").rstrip()).rstrip(".")
            name = short.lower() if e[12] & 0x18 == 0x18 else short
            check = 0
            for b in e[:11]:
                check = ((check & 1) << 7) + (check >> 1) + b & 0xFF
            if held and all(h[13] == check for _, h in held):
                name = b"".join(h[1:11] + h[14:26] + h[28:32] for _, h in reversed(held)).decode("utf-16-le", "replace").split("\0")[0]
            n, size = struct.unpack_from("<HI", e, 26)
            made = struct.unpack_from("<HH", e, 22)
            one = {"name": before + name, "folder": bool(e[11] & 16), "size": size, "first": n, "places": [q for q, _ in held] + [p], "short": e[:11],
                   "when": f"{(made[1] >> 9) + 1980}-{made[1] >> 5 & 15:02}-{made[1] & 31:02} {made[0] >> 11:02}:{made[0] >> 5 & 63:02}"}
            if one["folder"]:
                one["name"] += "/"
            yield one
            if one["folder"] and depth < 16:
                yield from self._walk(n, one["name"], depth + 1)

    def files(self) -> list[dict[str, Any]]:
        return list(self._walk(0, "", 0))

    def find(self, name: str) -> dict[str, Any]:
        one = next((f for f in self.files() if f["name"].rstrip("/").lower() == name.rstrip("/").lower()), None)
        if one is None:
            raise FloppyError(f"there is no {name!r} on the floppy")
        return one

    def read(self, one: dict[str, Any]) -> bytes:
        size = self.cluster * 512
        return b"".join(bytes(self.image[self._place(n):self._place(n) + size]) for n in self.chain(one["first"]))[:one["size"]]

    def sectors(self, one: dict[str, Any]) -> list[int]:
        return [self._place(n) // 512 + k for n in self.chain(one["first"]) for k in range(self.cluster)]

    # -- changes
    def _store(self, data: bytes) -> int:
        size = self.cluster * 512
        want = -(-len(data) // size)
        free = [n for n in range(2, self.count + 2) if self.next(n) == 0][:want]
        if len(free) < want:
            raise FloppyError(f"the floppy is full: {len(data):,} bytes do not fit into {self.free:,}")
        for k, n in enumerate(free):
            self._link(n, free[k + 1] if k + 1 < want else 0xFFF)
            self.image[self._place(n):self._place(n) + size] = data[k * size:k * size + size].ljust(size, b"\0")
        return free[0] if free else 0

    def _enter(self, folder: int, name: str, attributes: int, first: int, size: int, when: float) -> None:
        taken = {e[:11] for _, e in self._entries(folder) if e[0] not in (0, 0xE5) and e[11] != 0x0F}
        stem, _, end = name.rpartition(".") if "." in name[1:] else (name, "", "")
        clean = lambda t: "".join(c if c.isascii() and (c.isalnum() or c in "!#$%&'()-@^_`{}~") else "_" for c in t.upper().replace(" ", ""))      # noqa: E731
        a, b = clean(stem) or "_", clean(end)
        short = (a[:8].ljust(8) + b[:3].ljust(3)).encode()
        plain = len(a) <= 8 and len(b) <= 3 and name == a + ("." + b if b else "")
        k = 0
        while not plain and k == 0 or short in taken:
            k += 1
            tail = f"~{k}"
            short = ((a[:8 - len(tail)] + tail).ljust(8) + b[:3].ljust(3)).encode()
        rows = [short + bytes([attributes, 0, 0]) + _stamp(when) + _stamp(when)[2:] + b"\0\0" + _stamp(when) + struct.pack("<HI", first, size)]
        if not plain:
            check = 0
            for v in short:
                check = ((check & 1) << 7) + (check >> 1) + v & 0xFF
            text = name.encode("utf-16-le")
            parts = -(-len(text) // 26)
            text = (text + b"\0\0").ljust(parts * 26, b"\xFF")[:parts * 26] if len(text) % 26 else text
            for n in range(parts):
                t = text[n * 26:n * 26 + 26]
                rows.insert(0, bytes([n + 1 | (0x40 if n == parts - 1 else 0)]) + t[:10] + bytes([0x0F, 0, check]) + t[10:22] + b"\0\0" + t[22:])
        while True:
            run: list[int] = []
            for p, e in self._entries(folder):
                run = [*run, p] if e[0] in (0, 0xE5) else []
                if len(run) == len(rows):
                    for q, row in zip(run, rows):
                        self.image[q:q + 32] = row
                    return
            if not folder:
                raise FloppyError(f"the first folder of this floppy is full: it holds {self.root} names")
            self._link(self.chain(folder)[-1], self._store(bytes(self.cluster * 512)))

    def _folder(self, inside: int, name: str) -> int:
        now = time.time()
        first = self._store(bytes(self.cluster * 512))
        at = self._place(first)
        for k, (dots, to) in enumerate(((b".", first), (b"..", inside))):
            self.image[at + k * 32:at + k * 32 + 32] = dots.ljust(11) + bytes([16]) + bytes(10) + _stamp(now) + struct.pack("<HI", to, 0)
        self._enter(inside, name, 16, first, 0, now)
        return first

    def add(self, path: Path, inside: int = 0) -> None:
        """Copy a file or a folder with all in it. One of the same name is replaced."""
        old = next((f for f in (self._walk(inside, "", 99)) if f["name"].rstrip("/").lower() == path.name.lower()), None)
        if path.is_dir():
            here = old["first"] if old and old["folder"] else self._folder(inside, path.name)
            for p in sorted(path.iterdir()):
                self.add(p, here)
        elif path.is_file():
            if path.stat().st_size > len(self.image):
                raise FloppyError(f"{path.name} is larger than the floppy")
            if old:
                self.delete(old)
            data = path.read_bytes()
            self._enter(inside, path.name, 32, self._store(data), len(data), path.stat().st_mtime)
        elif not path.exists():
            raise FloppyError(f"there is no file {path}")

    def delete(self, one: dict[str, Any]) -> None:
        if one["folder"]:
            for f in list(self._walk(one["first"], "", 99)):
                self.delete(f)
        for n in self.chain(one["first"]):
            self._link(n, 0)
        for p in one["places"]:
            self.image[p] = 0xE5
