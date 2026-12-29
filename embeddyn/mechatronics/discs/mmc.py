"""The drive as a computer sees it: the commands of the MMC set (SCSI) that burning programs and systems use, on a disc of this program.

:meth:`Unit.execute` takes a command block and the data that go with it, and answers with a status, data and, if it went wrong, the
sense that says why. Writes are paced to the drive's real speed when ``paced`` is on, so that a burning program shows real times."""
from __future__ import annotations

import struct
import threading
import time
from typing import Any, Callable

from . import channel, drive, iso
from .disc import Disc
from .media import BD, CD, DiscError

GOOD, CHECK = 0x00, 0x02
NOT_READY, MEDIUM, HARDWARE, ILLEGAL, ATTENTION, PROTECT = 2, 3, 4, 5, 6, 7
NO_DISC, NO_ADDRESS, BAD_FIELD, BAD_COMMAND = (NOT_READY, 0x3A, 0), (ILLEGAL, 0x21, 0), (ILLEGAL, 0x24, 0), (ILLEGAL, 0x20, 0)
PROFILES = (0x43, 0x41, 0x40, 0x2B, 0x1B, 0x1A, 0x14, 0x11, 0x10, 0x0A, 0x09, 0x08)
BLOCK = 2048


class Fault(Exception):
    def __init__(self, sense: tuple[int, int, int]) -> None:
        super().__init__(sense)
        self.sense = sense


def be(data: bytes) -> int:
    return int.from_bytes(data, "big")


class Unit:
    """One drive with a disc in it, or with none."""

    def __init__(self, loaded: Disc | None = None, paced: bool = False) -> None:
        self.disc, self.paced = loaded, paced
        self.reader = drive.Reader(loaded) if loaded else None
        self.sense = (0, 0, 0)
        self.attention: tuple[int, int, int] | None = (ATTENTION, 0x28, 0) if loaded else None
        self.event = 2 if loaded else 0
        self.locked, self.open = False, False
        self.speed = 0.0
        self.write_page = bytearray(bytes([0x05, 0x32, 0x40, 0x05, 0x08, 0x10, 0, 0]) + bytes(44))      # track at once, track mode 5, 2048 bytes, buffer protection
        self.power: float | None = None                              # by calibration, against the disc's kind
        self.session: list[int] | None = None                        # first and next sector of the track that is being written
        self.lock = threading.RLock()
        self.due = 0.0
        self.log: list[str] = []
        self.counted = {"read": 0, "written": 0}
        self.last = ""
        self.release: Callable[[Disc], None] | None = None           # asked before a disc is changed that can be rewritten: it may be mounted
        self.changing = False

    def _change(self, one: Disc) -> None:
        if not self.changing and self.release and one.medium.rewritable:
            self.release(one)
        self.changing = True

    # -- the tray
    def load(self, one: Disc | None) -> None:
        with self.lock:
            self._end_track()
            self.disc, self.reader, self.power, self.open = one, drive.Reader(one) if one else None, None, False
            self.attention, self.event = (ATTENTION, 0x28, 0) if one else (NOT_READY, 0x3A, 1), 2 if one else 3

    def say(self, text: str) -> None:
        self.log = [*self.log[-199:], f"{time.strftime('%H:%M:%S')} {text}"]

    # -- a command
    def execute(self, cdb: bytes, data: bytes = b"") -> tuple[int, bytes, bytes]:
        """Status, data for the computer, sense."""
        with self.lock:
            op = cdb[0]
            try:
                if self.attention and op not in (0x12, 0x03, 0xA0, 0x4A, 0x46):
                    held, self.attention = self.attention, None
                    if held[0] == ATTENTION:
                        raise Fault(held)
                work = COMMANDS.get(op)
                if work is None:
                    raise Fault(BAD_COMMAND)
                answer = work(self, bytes(cdb).ljust(16, b"\0"), data) or b""
                self.sense = (0, 0, 0)
                return GOOD, answer, b""
            except Fault as fault:
                self.sense = fault.sense
            except DiscError as error:
                self.say(str(error))
                self.sense = (MEDIUM, 0x0C, 0)
            except OSError as error:                                 # the computer's own disk is full, for example
                self.say(str(error))
                self.sense = (HARDWARE, 0x44, 0)
            return CHECK, b"", self._sense()

    def _sense(self) -> bytes:
        key, code, more = self.sense
        return bytes([0x70, 0, key, 0, 0, 0, 0, 10, 0, 0, 0, 0, code, more, 0, 0, 0, 0])

    def _need(self) -> Disc:
        if self.disc is None or self.open:
            raise Fault((NOT_READY, 0x3A, 2 if self.open else 1))
        return self.disc

    # -- who it is
    def inquiry(self, c: bytes, _: bytes) -> bytes:
        if c[1] & 1:
            pages = {0x00: bytes([0, 0x80, 0x83]), 0x80: b"EMBEDDYN0001", 0x83: bytes([2, 1, 0, 16]) + b"EMBEDDYNDISC0001"}
            if c[2] not in pages:
                raise Fault(BAD_FIELD)
            body = pages[c[2]]
            return (bytes([5, c[2], 0, len(body)]) + body)[:be(c[3:5])]
        return (bytes([5, 0x80, 5, 2, 91, 0, 0, 0]) + b"EMBEDDYN" + b"CD DVD BD WRITER" + b"1.00" + bytes(20) + struct.pack(">3H", 0x0060, 0x0960, 0x04C0) + bytes(32))[:be(c[3:5])]

    def request_sense(self, c: bytes, _: bytes) -> bytes:
        out, self.sense = self._sense(), (0, 0, 0)
        return out[:c[4]]

    def ready(self, c: bytes, _: bytes) -> None:
        self._need()

    def prevent(self, c: bytes, _: bytes) -> None:
        self.locked = bool(c[4] & 1)

    def start_stop(self, c: bytes, _: bytes) -> None:
        if c[4] & 2:
            if not c[4] & 1:
                if self.locked:
                    raise Fault((ILLEGAL, 0x53, 2))
                self._end_track()
                self.open, self.event = True, 3
                self.say("Tray opened")
            else:
                self.open, self.event = False, 2
                self.attention = (ATTENTION, 0x28, 0) if self.disc else None

    # -- modes
    def _pages(self) -> dict[int, bytes]:
        top = self._top()
        kb = lambda x: min(0xFFFF, int(x * 176.4))                         # noqa: E731
        cd = top * (1 if not self.disc or self.disc.medium.family is CD else self.disc.medium.family.rate / 176400)
        reads = {"cd": 48, "dvd": 16 * 9, "bd": 8 * 29.3}[self.disc.medium.family.key] if self.disc else 48
        now = cd if not self.speed else self.speed
        speeds = [kb(s * (1 if self.disc.medium.family is CD else self.disc.medium.family.rate / 176400)) for s in reversed(self.disc.medium.speeds)] if self.disc else []
        caps = bytes([0x1F, 0x13, 0xC0, 0, 0x29 | (2 if self.locked else 0), 0]) + struct.pack(">H", kb(reads)) + b"\x01\x00" + struct.pack(">HH", 4096, kb(reads)) + bytes(2) + struct.pack(">HH", kb(cd), kb(now)) + struct.pack(">H", 1) + bytes(3) + b"\x01"
        caps += struct.pack(">HH", kb(now), len(speeds)) + b"".join(struct.pack(">HH", 0, s) for s in speeds)
        return {0x01: bytes([0x01, 0x0A, 0xC0, 32]) + bytes(8), 0x05: bytes(self.write_page), 0x0D: bytes([0x0D, 6, 0, 0, 0, 60, 0, 75]), 0x1A: bytes([0x1A, 0x0A]) + bytes(10), 0x2A: bytes([0x2A, len(caps)]) + caps}

    def _top(self) -> float:
        return float(self.disc.medium.speeds[-1]) if self.disc else 52.0

    def mode_sense(self, c: bytes, _: bytes) -> bytes:
        page, pages, long = c[2] & 0x3F, self._pages(), c[0] == 0x5A
        if page != 0x3F and page not in pages:
            raise Fault(BAD_FIELD)
        body = b"".join(pages.values()) if page == 0x3F else pages[page]
        if c[2] >> 6 == 1:                                               # what may be changed
            body = bytes([page, len(body) - 2]) + (bytes([0x7F, 0xFF, 0xFF, 0xFF, 0, 0x3F, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]) if page == 5 else b"").ljust(len(body) - 2, b"\0")
        if long:
            return (struct.pack(">H", len(body) + 6) + bytes(6) + body)[:be(c[7:9])]
        return (bytes([len(body) + 3, 0, 0, 0]) + body)[:c[4]]

    def mode_select(self, c: bytes, data: bytes) -> None:
        skip = 8 + be(data[6:8]) if c[0] == 0x55 else 4 + data[3] if data else 0
        while skip + 2 <= len(data):
            page, size = data[skip] & 0x3F, data[skip + 1] + 2
            body = data[skip:skip + size]
            if page == 5:
                if self.disc and self.disc.medium.family is CD and body[2] & 0x0F not in (0, 1):                     # no disc-at-once: that needs a cue sheet
                    raise Fault((ILLEGAL, 0x26, 0))
                if len(body) > 4 and self.disc and self.disc.medium.family is CD and body[4] & 0x0F not in (8, 10):      # sectors of 2048 bytes only: no music, no raw writing
                    raise Fault((ILLEGAL, 0x26, 0))
                self.write_page[:len(body)] = bytes([5]) + body[1:]
            skip += size

    # -- what it can do
    def configuration(self, c: bytes, _: bytes) -> bytes:
        now = self.disc.medium.profile if self.disc and not self.open else 0
        cd, dvd, bd = now in (8, 9, 0x0A), 0x10 <= now < 0x40, now >= 0x40
        feature = lambda code, on, body=b"", version=0, always=False: (code, on or always, struct.pack(">HBB", code, version << 2 | (2 if always else 0) | (1 if on or always else 0), len(body)) + body)      # noqa: E731
        profiles = b"".join(struct.pack(">HBB", p, int(p == now), 0) for p in PROFILES)
        unit = self.disc.medium.family.block if self.disc else 1
        rows = [
            feature(0x0000, True, profiles, always=True), feature(0x0001, True, struct.pack(">IB3x", 1, 1), 2, True), feature(0x0002, True, b"\x02\0\0\0", 1, True), feature(0x0003, True, b"\x29\0\0\0", 0, True),
            feature(0x0010, bool(now), struct.pack(">IHBB", BLOCK, unit, 1, 0)), feature(0x001D, True, always=True), feature(0x001E, cd, b"\0\0\0\0", 2), feature(0x001F, dvd, b"\1\0\1\0", 1),
            feature(0x0020, now in (0x1A, 0x43), struct.pack(">IIHBB", self.disc.medium.sectors - 1 if self.disc else 0, BLOCK, unit, 1, 0), 1),
            feature(0x0021, now in (0x09, 0x0A, 0x11, 0x1B, 0x2B, 0x14, 0x41), struct.pack(">HBB", 1, 1, 1) + bytes([unit]) + bytes(3), 1), feature(0x0023, now == 0x43, bytes(8)),
            feature(0x002A, now == 0x1A, b"\1\0\0\0", 1), feature(0x002B, now == 0x1B, b"\1\0\0\0", 1), feature(0x003B, now == 0x2B, b"\1\0\0\0", 1),
            feature(0x002D, cd, b"\x46\0\0\0", 2), feature(0x002E, cd, bytes([0x60 if cd else 0, 0, 0, 0])), feature(0x002F, now in (0x11, 0x14), bytes([0x42, 0, 0, 0]), 2),
            feature(0x0037, now == 0x0A, bytes([0, 0xFF, 0, 0])), feature(0x0040, bd, bytes(28), 1), feature(0x0041, now in (0x41, 0x43), bytes(20), 1),
            feature(0x0100, True, always=True), feature(0x0105, True, b"\0\0\0\x0a", 0, True), feature(0x0107, bool(now), b"\x1f\0\0\0", 1), feature(0x0108, True, b"EMBEDDYN0001", 0, True)]

        first, kind = be(c[2:4]), c[1] & 3
        body = b"".join(raw for code, on, raw in rows if (code == first if kind == 2 else code >= first and (kind == 0 or on)))
        return (struct.pack(">IHH", len(body) + 4, 0, now) + body)[:be(c[7:9])]

    def events(self, c: bytes, _: bytes) -> bytes:
        if not c[1] & 1:
            raise Fault(BAD_FIELD)                                        # it does not wait: a computer asks again
        if not c[4] & 0x10:
            return struct.pack(">HBB", 2, 0x80, 0x10)[:be(c[7:9])]
        event, self.event = self.event, 0
        return (struct.pack(">HBB", 6, 4, 0x10) + bytes([event, (2 if self.disc and not self.open else 0) | int(self.open), 0, 0]))[:be(c[7:9])]

    # -- what is on the disc
    def _tracks(self, one: Disc) -> list[dict[str, Any]]:
        """Finished tracks, then the one that is being written or could be."""
        out = [{**t, "open": False, "blank": False, "session": k + 1} for k, t in enumerate(one.tracks)]
        if self.session:
            out.append({"from": self.session[0], "to": self.session[1], "open": True, "blank": False, "session": len(out) + 1})
        elif not one.closed and not one.formatted and one.next < one.medium.sectors:
            out.append({"from": self._start(one), "to": self._start(one), "open": True, "blank": True, "session": len(out) + 1})
        return out

    def _start(self, one: Disc) -> int:
        f, at = one.medium.family, one.next
        return 0 if not at else -(-at // f.block) * f.block + (11400 if f is CD else 0)

    def disc_information(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        if c[1] & 7:
            raise Fault(BAD_FIELD)
        rows = self._tracks(one)
        blank = not one.tracks and not self.session and not one.formatted
        state = 3 if one.formatted and one.medium.key != "dvd-rw" else 0 if blank else 2 if one.closed else 1
        last = 0 if blank else 3 if state in (2, 3) else 1 if self.session else 0
        sessions = max(1, len(one.tracks) + (0 if one.closed or one.formatted or not one.tracks else 1))
        tracks = max(1, len(rows))
        out = bytearray(34)
        out[0:2] = struct.pack(">H", 32)
        out[2] = (0x10 if one.medium.rewritable else 0) | last << 2 | min(state, 3)
        out[3], out[4], out[5], out[6], out[7], out[8] = 1, sessions, tracks, tracks, 0x20, 0
        out[16:24] = b"\xff" * 8
        if one.medium.family is CD and not one.closed:
            out[17:20] = bytes(channel.cd.msf(self._start(one)))
            out[21:24] = bytes(channel.cd.msf(one.medium.sectors))
        return bytes(out)[:be(c[7:9])]

    def track_information(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        rows, kind, number = self._tracks(one), c[1] & 3, be(c[2:6])
        if one.formatted:
            rows = [{"from": 0, "to": one.medium.sectors, "open": False, "blank": not one.written, "session": 1}]
        if kind == 1:
            index = len(rows) - 1 if number == 0xFF else number - 1
        elif kind == 0:
            index = max((k for k, t in enumerate(rows) if t["from"] <= number), default=-1)
        else:
            index = next((k for k, t in enumerate(rows) if t["session"] == number), -1)
        if not 0 <= index < len(rows):
            raise Fault(BAD_FIELD)
        t = rows[index]
        end = one.medium.sectors if t["open"] or one.formatted else t["to"]
        free = one.medium.sectors - t["to"] if t["open"] else 0
        out = bytearray(48)
        out[0:2] = struct.pack(">H", 46)
        out[2], out[3], out[5] = index + 1, t["session"], 4 if one.medium.family is CD else 7
        out[6] = (0x40 if t["blank"] else 0) | 1
        out[7] = (1 if t["open"] else 0) | (2 if t["to"] > t["from"] else 0)
        out[8:32] = struct.pack(">6I", t["from"], t["to"] if t["open"] else 0, free, one.medium.family.block if one.medium.family is not CD else 0, end - t["from"], max(0, t["to"] - 1))
        return bytes(out)[:be(c[7:9])]

    def toc(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        msf, form = bool(c[1] & 2), c[2] & 0x0F or c[9] >> 6
        if form == 4 and one.medium.family is CD and one.medium.profile != 0x08:                    # ATIP: what the groove of an empty disc tells
            tells = bytes([0xC0, 0x00, 0xC0 if one.medium.rewritable else 0x80, 0, 97, 0, 0, 0, *channel.cd.msf(one.medium.sectors), 0]) + bytes(16)
            return (struct.pack(">HH", len(tells) + 2, 0) + tells)[:be(c[7:9])]
        if not one.tracks and not one.formatted:
            raise Fault((ILLEGAL, 0x24, 0))
        where = lambda s: bytes([0, *channel.cd.msf(s)]) if msf else struct.pack(">I", s)            # noqa: E731
        rows = [(t["from"], t["to"]) for t in one.tracks] or [(0, one.medium.sectors)]
        if one.formatted:
            rows = [(0, one.medium.sectors)]
        if form == 0:
            first = c[6]
            body = b"".join(bytes([0, 0x14, k + 1, 0]) + where(a) for k, (a, _b) in enumerate(rows) if k + 1 >= first and first != 0xAA) + bytes([0, 0x14, 0xAA, 0]) + where(rows[-1][1])
            out = bytes([1, len(rows)]) + body
        elif form == 1:
            out = bytes([1, len(rows), 0, 0x14, len(rows), 0]) + where(rows[-1][0])
        elif form == 2:
            out = bytes([1, len(rows)])
            for k, (a, b) in enumerate(rows):
                for point, value in ((0xA0, bytes([k + 1, 0, 0])), (0xA1, bytes([k + 1, 0, 0])), (0xA2, bytes(channel.cd.msf(b))), (k + 1, bytes(channel.cd.msf(a)))):
                    out += bytes([k + 1, 0x14, 0, point, 0, 0, 0, 0]) + value
        else:
            raise Fault(BAD_FIELD)
        return (struct.pack(">H", len(out)) + out)[:be(c[7:9])]

    def capacity(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        size = one.medium.sectors if one.formatted else max((t["to"] for t in one.tracks), default=0)
        return struct.pack(">II", max(0, size - 1), BLOCK)

    def capacities(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        f = one.medium
        kinds = [struct.pack(">I", f.sectors) + (0x26 << 2 if f.key == "dvd+rw" else 0x30 << 2 if f.key == "bd-re" else 0).to_bytes(1, "big") + BLOCK.to_bytes(3, "big")] if f.rewritable else [struct.pack(">I", f.sectors) + bytes([kind << 2]) + bytes(3) for kind in (0x00, 0x32)] if f.family is BD and not one.tracks else []
        body = struct.pack(">I", f.sectors) + bytes([2 if one.formatted or one.tracks else 1]) + BLOCK.to_bytes(3, "big") + b"".join(kinds)
        return (bytes([0, 0, 0, len(body)]) + body)[:be(c[7:9])]

    def structure(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        m, form = one.medium, c[7]
        if m.family is CD:
            raise Fault((ILLEGAL, 0x30, 2))
        if m.family is BD:
            if form != 0:
                raise Fault(BAD_FIELD)
            unit = bytearray(112)
            unit[0:2], unit[2], unit[5], unit[6], unit[8:11], unit[11], unit[12] = b"DI", 1, 0x20, 112, b"BDR" if not m.rewritable else b"BDW", 0x42, m.layers << 4 | 2
            unit[16:24] = struct.pack(">II", 0x20000, 0x20000 + m.sectors - 1)
            unit[100:106], unit[106:109] = b"EMBEDD", b"001"
            body = bytes(unit)
        elif form in (0, 0x10):
            book = {"dvd-r": 0x25, "dvd-rw": 0x32, "dvd+r": 0xA1, "dvd+rw": 0x92, "dvd+r-dl": 0xE1}[m.key]
            body = bytearray(2048)
            body[0], body[1], body[2], body[3] = book, 0x0F if m.speeds[-1] > 2 else 2, (m.layers - 1) << 5 | (0x10 if m.layers > 1 else 0) | (4 if m.rewritable else 2), 0
            body[4:16] = struct.pack(">III", 0x30000, 0x30000 + m.sectors - 1, 0x30000 + m.sectors // m.layers - 1 if m.layers > 1 else 0)
            body[19:27], body[27:30] = b"EMBEDDYN", b"001"
            body = bytes(body)
        elif form == 0x0E:
            body = bytes(4) + b"EMBEDDYN" + bytes(28)
        elif form == 0x01:
            body = bytes(4)
        else:
            raise Fault(BAD_FIELD)
        return (struct.pack(">HH", len(body) + 2, 0) + body)[:be(c[8:10])]

    # -- speed
    def set_cd_speed(self, c: bytes, _: bytes) -> None:
        kb = be(c[4:6])
        self.speed = 0.0 if kb in (0, 0xFFFF) else kb / 176.4

    def set_streaming(self, c: bytes, data: bytes) -> None:
        if len(data) >= 28:
            size, ms = struct.unpack(">II", data[20:28])
            self.speed = 0.0 if not ms or data[0] & 4 else size * 1000 / ms / 176.4

    def performance(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        m, kind, most = one.medium, c[10], be(c[8:10])
        if kind == 3:                                                      # the speeds of writing
            rows = [struct.pack(">B3xIII", 0, m.sectors - 1, int(s * m.family.rate / 1000), int(s * m.family.rate / 1000)) for s in reversed(m.speeds)][:max(most, 1)]
        elif kind == 0:
            s = float(m.speeds[-1])
            rows = [struct.pack(">IIII", 0, int(drive.speed_at(m, 1, s) * m.family.rate / 1000), m.sectors - 1, int(drive.speed_at(m, m.sectors // m.layers, s) * m.family.rate / 1000))]
        else:
            raise Fault(BAD_FIELD)
        body = b"".join(rows)
        return struct.pack(">IB3x", len(body) + 4, 0 if kind else (c[1] & 4) >> 1) + body

    def asked_speed(self) -> float:
        """The speed that is set, as one of the disc's."""
        one = self._need()
        m = one.medium
        if not self.speed:
            return float(m.speeds[-1])
        x = self.speed * 176400 / (176400 if m.family is CD else m.family.rate)
        return float(max([s for s in m.speeds if s <= x * 1.03] or [m.speeds[0]]))

    # -- writing
    def opc(self, c: bytes, _: bytes) -> None:
        one = self._need()
        if c[1] & 1:
            found = drive.calibrate(one, self.asked_speed())
            self.power = found["best"]
            self.say(f"Laser power by calibration: {found['mw']} mW")

    def _writable(self, one: Disc) -> None:
        if one.ruined or one.closed:
            raise Fault((PROTECT, 0x27, 0))

    def write(self, c: bytes, data: bytes) -> None:
        one = self._need()
        self._writable(one)
        at, count = be(c[2:6]), be(c[7:9]) if c[0] == 0x2A else be(c[6:10])
        if at >= 1 << 31:                                                   # the two seconds before the first sector of a CD: only a gap
            return
        if len(data) != count * BLOCK:
            raise Fault(BAD_FIELD)
        if not count:
            return
        m, f = one.medium, one.medium.family
        if at + count > m.sectors:
            raise Fault(NO_ADDRESS)
        self._change(one)
        if one.medium.key in ("dvd+rw", "bd-re") and not one.formatted:
            self.format(c, b"")
        if not one.formatted:
            if self.session is None:
                first = self._start(one)
                self.session = [first, first]
                self.say(f"A track begins at sector {first}")
            if at != self.session[1]:
                raise Fault((ILLEGAL, 0x21, 2))                             # not the next one to be written
        if self.power is None:
            self.opc(bytes([0x54, 1]) + bytes(14), b"")
        speed = drive.speed_at(m, max(at, 1), self.asked_speed())
        wants = drive.needs(one, at)
        power = (self.power or 1.0) * (1 + 0.8 * (wants / drive.needs(one, 0) - 1)) / wants
        speed = round(speed, 1) if speed > 8 else round(speed * 2) / 2 or 0.5
        one.put(at, data)
        one.add({"from": at, "to": at + count, "speed": speed, "power": round(round(power / 0.02) * 0.02, 2), "known": 0 if one.known else drive.strategy_speed(one, speed), "wobble": 0.0, "cycle": one.cycles})
        if self.session:
            self.session[1] = at + count
        if self.reader:
            self.reader.kept.clear()
        self.counted["written"] += count
        if self.paced:
            now = time.monotonic()
            self.due = max(self.due, now - 0.3) + count * BLOCK / (speed * f.rate)
            if self.due > now:
                time.sleep(min(30.0, self.due - now))

    def _end_track(self) -> None:
        if self.session and self.disc:
            f = self.disc.medium.family
            first, end = self.session
            full = -(-end // f.block) * f.block                              # the last block is filled up
            if full > end:
                self.disc.add({**(self.disc.how(end - 1) or {}), "from": end, "to": full})
            if end > first:
                self.disc.tracks.append({"from": first, "to": full, "title": self._label(first), "when": time.strftime("%Y-%m-%d %H:%M"), "pattern": False, "size": end - first})
                self.say(f"The track ends: {(end - first) * BLOCK / 1e6:,.1f} MB")
            self.session = None
        if self.disc:
            self.disc.save()
        self.changing = False

    def _label(self, first: int) -> str:
        assert self.disc is not None
        head = self.disc.raw(first + 16, 1)
        return head[40:72].decode("ascii", "replace").strip() or "Data" if head[1:6] == b"CD001" else "Data"

    def flush(self, c: bytes, _: bytes) -> None:
        one = self._need()
        if one.formatted:
            one.tracks = [{"from": 0, "to": one.next, "title": self._label(0), "when": time.strftime("%Y-%m-%d %H:%M"), "pattern": False, "size": one.next}] if one.written else []
        elif self.session and one.medium.family is CD:                       # track at once: this is its end
            self._end_track()
        one.save()
        if one.formatted:
            self.changing = False

    def close(self, c: bytes, _: bytes) -> None:
        one = self._need()
        self._end_track()
        if c[2] & 7 in (2, 3, 5, 6) and not one.formatted:
            ends = self.write_page[3] >> 6 == 0 and one.medium.family is not BD or c[2] & 7 in (5, 6) or one.medium.family is BD and c[2] & 7 == 6
            if ends and one.tracks:
                one.closed = True
                self.say("The disc is closed")
        one.save()

    def reserve(self, c: bytes, _: bytes) -> None:
        self._need()

    def blank(self, c: bytes, _: bytes) -> None:
        one = self._need()
        if not one.medium.rewritable or one.medium.key in ("dvd+rw", "bd-re"):
            raise Fault((ILLEGAL, 0x30, 0x11))
        self._change(one)
        self.session = None
        one.blank()
        one.save()
        self.changing = False
        self.reader = drive.Reader(one)
        self.say("The disc was blanked")

    def format(self, c: bytes, _: bytes) -> None:
        one = self._need()
        if one.medium.family is BD and not one.medium.rewritable and not one.tracks:      # room for spare blocks, which this program does not model
            return
        if one.medium.key not in ("dvd+rw", "bd-re"):
            raise Fault((ILLEGAL, 0x30, 6))
        one.formatted = True
        one.save()
        self.say("The disc was formatted")

    def buffer(self, c: bytes, _: bytes) -> bytes:
        self._need()
        size, held = 4 * 1024 * 1024, 0
        if self.session:                                                       # what is not on the disc yet
            held = min(size - 65536, int(max(0.0, self.due - time.monotonic()) * self.asked_speed() * self._need().medium.family.rate)) if self.paced else size - 65536
        return struct.pack(">HBBII", 10, 0, 0, size, size - held)[:be(c[7:9])]

    # -- reading
    def read(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        at, count = be(c[2:6]), be(c[7:9]) if c[0] == 0x28 else be(c[6:10])
        return self._sectors(one, at, count)

    def _sectors(self, one: Disc, at: int, count: int) -> bytes:
        if at + count > (one.medium.sectors if one.formatted else max(one.next, self.session[1] if self.session else 0)):
            raise Fault(NO_ADDRESS)
        if not count:
            return b""
        assert self.reader is not None
        data, good = self.reader.read(at, count)
        if one.formatted:                                                     # what was never written on a formatted disc is empty, not broken
            for k in range(count):
                if not good[k] and one.how(at + k) is None:
                    good[k] = True
        if not good.all():
            self.say(f"Sector {at + int((~good).argmax())} cannot be read")
            raise Fault((MEDIUM, 0x11, 0))
        self.counted["read"] += count
        return data

    def read_cd(self, c: bytes, _: bytes) -> bytes:
        one = self._need()
        if one.medium.family is not CD:
            raise Fault((ILLEGAL, 0x30, 2))
        at, count, what = be(c[2:6]), be(c[6:9]), c[9]
        import numpy as np
        user = np.frombuffer(self._sectors(one, at, count), np.uint8).reshape(-1, BLOCK)
        if what & 0xF8 == 0x10:
            return user.tobytes()
        if what & 0xF8 == 0xF8:
            return channel.cd.sectors(user, at).tobytes()
        if what & 0xF8 == 0:
            return b""
        raise Fault(BAD_FIELD)

    def seek(self, c: bytes, _: bytes) -> None:
        self._need()

    def luns(self, c: bytes, _: bytes) -> bytes:
        return (struct.pack(">I", 8) + bytes(12))[:be(c[6:10])]

    def state(self) -> dict[str, Any]:
        """For a page: what is in it and what it has done."""
        return {"disc": self.disc.name if self.disc else "", "open": self.open, "writing": bool(self.session), "changed": [len(self.disc.tracks), self.disc.next, self.disc.cycles, self.disc.closed, self.counted["written"]] if self.disc else [], "at": self.session[1] if self.session else 0, "read_mb": round(self.counted["read"] * BLOCK / 1e6, 1), "written_mb": round(self.counted["written"] * BLOCK / 1e6, 1), "log": self.log[-60:]}


COMMANDS = {0x00: Unit.ready, 0x03: Unit.request_sense, 0x12: Unit.inquiry, 0x1A: Unit.mode_sense, 0x15: Unit.mode_select, 0x1B: Unit.start_stop, 0x1E: Unit.prevent, 0x23: Unit.capacities, 0x25: Unit.capacity,
            0x28: Unit.read, 0x2A: Unit.write, 0x2B: Unit.seek, 0x2F: Unit.seek, 0x35: Unit.flush, 0x43: Unit.toc, 0x46: Unit.configuration, 0x4A: Unit.events, 0x51: Unit.disc_information, 0x52: Unit.track_information,
            0x53: Unit.reserve, 0x54: Unit.opc, 0x55: Unit.mode_select, 0x5A: Unit.mode_sense, 0x5B: Unit.close, 0x5C: Unit.buffer, 0xA0: Unit.luns, 0xA1: Unit.blank, 0x04: Unit.format, 0xA8: Unit.read, 0xAA: Unit.write,
            0xAC: Unit.performance, 0xAD: Unit.structure, 0xB6: Unit.set_streaming, 0xBB: Unit.set_cd_speed, 0xBE: Unit.read_cd}


def files(unit: Unit) -> list[dict[str, Any]]:
    """The files on the disc that is in the drive."""
    if unit.disc is None or unit.reader is None or not unit.disc.tracks:
        return []
    start = unit.disc.tracks[-1]["from"]
    return iso.listing(lambda a, n: unit.reader.read(start + a, n)[0])                 # type: ignore[union-attr]


__all__ = ["CHECK", "GOOD", "Fault", "Unit", "files"]
