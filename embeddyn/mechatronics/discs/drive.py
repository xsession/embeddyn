"""The drive: its motor and servos, how it finds the laser's power, how a disc is burnt with a buffer that may run dry, and how it reads.

The rates, positions and speeds follow from the disc's geometry. What a block looks like after writing and reading is computed on
samples of it, bit by bit (:mod:`channel`); nothing about errors is estimated in another way."""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from . import channel
from .disc import Disc, number
from .media import BD, CD, DVD, DiscError, Medium

RPM = 10500.0                                                # what the motor is let to do
BAND = {"cd": 2500.0, "dvd": 3500.0, "bd": 5500.0}           # Hz: how fast the focus and tracking servos are
SPECKS = {"cd": 12.0, "dvd": 14.0, "bd": 25.0}               # pinholes and dust in a metre of track of a good disc
LIMITS = {"cd": ("C1 errors a second", 220.0), "dvd": ("PI errors in 8 blocks", 280.0), "bd": ("LDC errors a block", 13.0)}


# -- mechanics --------------------------------------------------------------------------------------------------------------------------------
def rpm_at(m: Medium, sector: float, speed: float) -> float:
    return speed * m.speed / (2 * math.pi * m.radius(sector) * 1e-3) * 60


def speed_at(m: Medium, sector: float, asked: float, limit: float = RPM) -> float:
    """The speed that the motor allows there: constant along the track until it would turn too fast."""
    return min(asked, limit / rpm_at(m, sector, 1.0))


def servo(disc: Disc, sector: float, speed: float, worn: float = 0.0) -> dict[str, float]:
    """What the focus and tracking servos leave of the disc's wobble at this speed, and the tilt of the disc."""
    m, r = disc.medium, disc.medium.radius(sector)
    turn = rpm_at(m, sector, speed) / 60
    left = 0.3 * (turn / BAND[m.family.key]) ** 2 * (1 + 3 * worn)            # of a disturbance once a turn: a loop of second order with an integrator
    warp = disc.warp * (r / 58) ** 2
    shake = disc.sticker * 1e-6 * (2 * math.pi * turn) ** 2 / 0.7 / (2 * math.pi * 90) ** 2 * 1e6 * 0.05        # um: an unbalanced disc rocks the whole sled
    return {"defocus": warp * 1000 * left + 0.02, "detrack": (disc.off + shake) * left + 0.005 + shake * 0.0004, "tilt": math.degrees(2 * warp / r) * 0.5, "rpm": turn * 60}


def written(disc: Disc, piece: dict[str, Any]) -> channel.Written:
    m = disc.medium
    old = min(1.0, max(0, int(piece.get("cycle", 0))) / m.cycles) if m.rewritable else 0.0
    return channel.Written(speed=float(piece["speed"]), power=float(piece["power"]), known=float(piece.get("known") or 0), noise=m.noise * (1 + 1.6 * old * old), wobble=float(piece.get("wobble", 0)) + 0.02 * old)


# -- reading ----------------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Block:
    """How one block came back."""
    sector: int
    jitter: float
    asymmetry: float
    count: float                     # in the unit of LIMITS
    second: int                      # errors that needed the second code; what no code could mend is in ``lost``
    lost: int
    stats: dict[str, int]
    read: channel.Read = field(repr=False)
    wrong: np.ndarray = field(repr=False)
    bad: np.ndarray = field(repr=False)


def measure(disc: Disc, sector: int, read_speed: float = 1.0, seed: int = 0, count: bool = True) -> Block:
    """Read the block at a sector with an ordinary pattern on it, and count its errors as a test drive does."""
    m, f = disc.medium, disc.medium.family
    piece = disc.how(sector)
    if piece is None:
        raise DiscError("nothing is written there")
    v = speed_at(m, sector, read_speed)
    s = servo(disc, sector, v)
    user, _, bits = channel.sample(f.key)
    rng = np.random.default_rng([disc.seed, sector, seed])
    start = sector // f.block * f.block
    dirt = channel.specks(m, bits.size, SPECKS[f.key] * disc.dust, rng)
    clean = disc.light(start, bits.size)
    if clean.min() < 1:
        dirt = dirt * np.interp(np.linspace(0, 1, bits.size), np.linspace(0, 1, len(clean)), clean).astype(np.float32)
    how = written(disc, piece)
    if piece.get("link"):
        how = replace(how, wobble=how.wobble + 0.06)
    seen = channel.Seen(speed=v, defocus=s["defocus"], detrack=s["detrack"], tilt=s["tilt"], light=0.82 if m.layers > 1 else 1.0)
    read, wrong, bad = channel.try_out(m, how, seen, int(rng.integers(1 << 30)), dirt)
    if not count:
        return Block(start, read.jitter, read.asymmetry, 0.0, 0, 0, {}, read, wrong, bad)
    _, good, stats = channel.correct(f, user, wrong, bad, 0)
    if f is CD:
        count, second = stats["c1"] * 7350 / stats["frames"], stats["c2"]
    elif f is DVD:
        count, second = stats["pi"] * 8, stats["pif"]
    else:
        count, second = stats["ldc"] / stats["words"], stats["bis"]
    return Block(start, read.jitter, read.asymmetry, float(count), int(second), int((~good).sum()), stats, read, wrong, bad)


def scan(disc: Disc, points: int = 24, read_speed: float = 0.0, step: Callable[[float], None] | None = None, stop: Callable[[], bool] = lambda: False) -> list[dict[str, Any]]:
    """The quality from the middle to the rim. At each place an ordinary block and, if something lies in the light's way in that turn, the block below it."""
    m, f = disc.medium, disc.medium.family
    out, end = [], disc.next
    speed = read_speed or {"cd": 8.0, "dvd": 4.0, "bd": 2.0}[f.key]
    places = sorted({p["from"] + int((p["to"] - p["from"]) * k) for p in disc.written if p.get("link") for k in (0.5,)} | {int(end * (k + 0.5) / points) for k in range(points)})
    for n, sector in enumerate(places[:points + 24]):
        if stop():
            break
        if disc.how(sector) is None:
            continue
        plain = measure(disc, _clear(disc, sector), speed)
        worst = _worst(disc, sector)
        below = measure(disc, worst, speed) if worst is not None else None
        row = {"sector": sector, "radius": round(m.radius(sector), 2), "gb": sector * 2048 / 1e9, "jitter": round(plain.jitter, 2), "asymmetry": round(plain.asymmetry, 1), "count": round(plain.count, 2), "second": plain.second, "lost": plain.lost, "speed": disc.how(sector)["speed"]}      # type: ignore[index]
        if below is not None:
            row["below"] = {"sector": worst, "jitter": round(below.jitter, 2), "count": round(below.count, 2), "second": below.second, "lost": below.lost}
        out.append(row)
        if step:
            step((n + 1) / len(places))
    return out


def _turn(m: Medium, sector: float) -> float:
    """Sectors in one turn there."""
    return 2 * math.pi * m.radius(sector) * 1e6 / m.cell / m.family.block_bits * m.family.block


def _worst(disc: Disc, sector: int) -> int | None:
    """The block in this turn of the track that has the most in its way."""
    if not disc.defects:
        return None
    f, m = disc.medium.family, disc.medium
    around, cells = _turn(m, sector), 0
    cells = int(around / f.block * f.block_bits)
    light = disc.light(sector, cells)
    if light.min() > 0.99:
        return None
    dark = 1 - light
    wide = max(1, int(len(light) * f.block / around))
    share = np.convolve(dark, np.ones(wide), "same")
    at = int(sector + around * int(np.argmax(share)) / len(light) - f.block / 2)
    at = max(0, at)
    return at if disc.how(at) is not None else None


def _clear(disc: Disc, sector: int) -> int:
    if not disc.defects:
        return sector
    f = disc.medium.family
    for k in range(0, int(_turn(disc.medium, sector)) + 1, f.block * (4 if f is CD else 1)):
        if disc.how(sector + k) is not None and not disc.touched((sector + k) // f.block * f.block, f.block):
            return sector + k
    return sector


class Reader:
    """Reads a disc as a drive does: blocks with something in the light's way go through the whole chain, others come back as written."""

    def __init__(self, disc: Disc, speed: float = 0.0, tries: int = 2) -> None:
        self.disc, self.tries = disc, tries
        self.unit = 6 if disc.medium.family is CD else disc.medium.family.block       # a CD's codes spread over the sectors that follow
        self.speed = speed or {"cd": 8.0, "dvd": 4.0, "bd": 2.0}[disc.medium.family.key]
        self.kept: OrderedDict[int, tuple[bytes, np.ndarray]] = OrderedDict()
        self.zones: OrderedDict[tuple[int, int, int], bool] = OrderedDict()
        self.mended = 0

    def _healthy(self, start: int) -> bool:
        """Would ordinary blocks written like this one be read? Looked at once for each piece of the disc."""
        piece, m = self.disc.how(start), self.disc.medium
        if piece is None:
            return False
        zone = (id(piece), int(m.radius(start) / 4), len(self.disc.defects))
        if zone not in self.zones:
            self.zones[zone] = measure(self.disc, _clear(self.disc, start), self.speed).lost == 0
            while len(self.zones) > 400:
                self.zones.popitem(last=False)
        return self.zones[zone]

    def _block(self, start: int) -> tuple[bytes, np.ndarray]:
        disc, f, unit = self.disc, self.disc.medium.family, self.unit
        if start in self.kept:
            self.kept.move_to_end(start)
            return self.kept[start]
        data = disc.raw(start, unit)
        there = np.array([disc.how(start + k) is not None for k in range(unit)]) if f is CD else np.full(unit, disc.how(start) is not None)
        if not there.any():
            answer = bytes(len(data)), there
        elif not disc.touched(start, unit) and self._healthy(start + int(np.argmax(there))):
            answer = data, there
        else:
            user, first = np.frombuffer(data, np.uint8).reshape(-1, 2048), start + int(np.argmax(there))
            best = np.zeros_like(user), np.zeros(unit, bool)
            for turn in range(self.tries):                             # again, slower
                b = measure(disc, first, max(1.0, self.speed / (1 + turn)), seed=turn, count=False)
                got, good, _ = channel.correct(f, user, b.wrong, b.bad, start)
                best[0][good], best[1][good] = got[good], True
                if best[1].all():
                    break
            best[1][:] &= there
            self.mended += int(best[1].all())
            best[0][~best[1]] = 0
            answer = best[0].tobytes(), best[1]
        self.kept[start] = answer
        while len(self.kept) > 256:
            self.kept.popitem(last=False)
        return answer

    def read(self, sector: int, count: int) -> tuple[bytes, np.ndarray]:
        """The bytes, and which sectors are right. What could not be read comes as zeros."""
        unit, out, good = self.unit, [], []
        if not self.disc.defects:                                       # the quick way for a clean disc
            piece = self.disc.how(sector)
            if piece is not None and sector + count <= piece["to"] and self._healthy(sector) and self._healthy(sector + count - 1):
                return self.disc.raw(sector, count), np.ones(count, bool)
        at = sector
        while at < sector + count:
            start = at // unit * unit
            data, fine = self._block(start)
            many = min(start + unit, sector + count) - at
            out.append(data[(at - start) * 2048:(at - start + many) * 2048])
            good.append(fine[at - start:at - start + many])
            at += many
        return b"".join(out), np.concatenate(good) if good else np.ones(0, bool)


# -- finding the power -----------------------------------------------------------------------------------------------------------------------------------
def needs(disc: Disc, sector: float) -> float:
    """The power this disc wants there, against its kind."""
    m = disc.medium
    return disc.needs * (1 + disc.drift * (m.radius(sector) - m.inner) / (58 - m.inner))


def strategy_speed(disc: Disc, speed: float) -> float:
    """The speed whose write strategy the drive has at hand. For a disc that it does not know, it makes do with a slower one's."""
    m = disc.medium
    if disc.known:
        return speed
    slower = [s for s in m.speeds if s < speed]
    return float(slower[-1] if slower else m.speeds[0])


def calibrate(disc: Disc, speed: float, step: Callable[[float], None] | None = None) -> dict[str, Any]:
    """Optimum power control: short test marks at rising power; the drive takes the power at which short and long marks have the same middle."""
    m, rows = disc.medium, []
    s = servo(disc, 0, 1.0)
    known, want = strategy_speed(disc, speed), needs(disc, 0)
    for n, p in enumerate((0.8, 0.88, 0.94, 1.0, 1.06, 1.14, 1.24)):
        how = channel.Written(speed=speed, power=p / want, known=known, noise=m.noise)
        read, _, _ = channel.try_out(m, how, channel.Seen(defocus=s["defocus"], detrack=s["detrack"]), seed=n)
        rows.append({"power": p, "mw": round(p * channel.best_power(m, speed), 2), "asymmetry": round(read.asymmetry, 1), "jitter": round(read.jitter, 1), "height": round(read.modulation, 3)})
        if step:
            step((n + 1) / 7)
    level, best = [r["asymmetry"] for r in rows], None
    for a, b in zip(rows, rows[1:]):
        if a["asymmetry"] >= 0 >= b["asymmetry"]:
            best = a["power"] + (b["power"] - a["power"]) * a["asymmetry"] / max(a["asymmetry"] - b["asymmetry"], 1e-6)
    if best is None:
        best = rows[int(np.argmin(np.abs(level)))]["power"]
    return {"rows": rows, "best": round(float(best), 3), "mw": round(float(best) * channel.best_power(m, speed), 2)}


# -- burning ------------------------------------------------------------------------------------------------------------------------------------------------
class Pattern:
    """Something to write that needs no file: bytes that follow from the sector's number."""

    def __init__(self, sectors: int, label: str = "Test pattern") -> None:
        self.sectors, self.label = int(sectors), label

    def read(self, sector: int, count: int) -> bytes:
        return b""

    def close(self) -> None:
        pass


class FileImage:
    """An image file as it is."""

    def __init__(self, path: Any, label: str = "") -> None:
        from pathlib import Path
        self.path = Path(path).expanduser()
        try:
            size, self.file = self.path.stat().st_size, self.path.open("rb")
        except OSError as error:
            raise DiscError(f"{self.path} cannot be read: {error.strerror}") from None
        if not size:
            raise DiscError(f"{self.path.name} is empty")
        self.sectors, self.label = (size + 2047) // 2048, label or self.path.stem

    def read(self, sector: int, count: int) -> bytes:
        self.file.seek(sector * 2048)
        data = self.file.read(count * 2048)
        return data + bytes(count * 2048 - len(data))

    def close(self) -> None:
        self.file.close()


SETTINGS = {"speed": 0.0, "host": 0.0, "stall_at": 0.0, "stall": 0.0, "buffer": 4.0, "protect": True, "calibrate": True, "follow": True, "power": 1.0, "close": False, "rpm": RPM}


class Burn:
    """A disc being written. Its time runs as fast as :meth:`advance` is asked to; a run with the same settings goes the same way."""

    def __init__(self, disc: Disc, source: Any, settings: dict[str, Any] | None = None) -> None:
        given = {**SETTINGS, **(settings or {})}
        m, f = disc.medium, disc.medium.family
        self.disc, self.source = disc, source
        if disc.ruined:
            raise DiscError(f"this disc is ruined: {disc.ruined}")
        if disc.closed:
            raise DiscError("this disc is closed: nothing can be added")
        self.start = disc.begins
        self.sectors = -(-source.sectors // f.block) * f.block
        if self.start + self.sectors > m.sectors:
            have = max(0, m.sectors - self.start) * 2048
            raise DiscError(f"that is {source.sectors * 2048 / 1e6:,.0f} MB, and {have / 1e6:,.0f} MB are free on the disc")
        self.speed = number(given["speed"] or m.speeds[-1], "the speed", 0.5, 60)
        if self.speed not in m.speeds and not given.get("any_speed"):
            raise DiscError(f"a {m.name} is written at {', '.join(f'{s}x' for s in m.speeds)}")
        self.host = number(given["host"], "the computer's data rate", 0, 10000) * 1e6 or 1e12
        self.size = number(given["buffer"], "the buffer", 0.25, 512) * 1e6
        self.stall_at, self.stall = number(given["stall_at"], "the place of the pause", 0, 100) / 100, number(given["stall"], "the pause", 0, 3600)
        self.protect, self.follow, self.close, self.limit = bool(given["protect"]), bool(given["follow"]), bool(given["close"]), number(given["rpm"], "the motor's limit", 500, 16000)
        self.manual, self.does_opc = number(given["power"], "the power", 0.5, 1.6), bool(given["calibrate"])
        self.known = strategy_speed(disc, self.speed)
        self.opc: dict[str, Any] | None = None
        self.phase, self.clock, self.at, self.fill, self.sent, self.links, self.waits = "prepare", 0.0, 0, 0.0, 0.0, 0, False
        self.left, self.trail, self.log = 0.0, [], []
        self.setting, self.power, self.rpm, self.now = 1.0, 0.0, 0.0, 0.0
        self.stalled, self.done, self.failed, self._ahead, self.kept = 0.0, False, "", -1, 0
        self.lock = threading.Lock()
        self._say(f"{m.name}, {self.sectors * 2048 / 1e6:,.0f} MB at {self.speed:g}x" + ("" if disc.known else ". The drive does not know this disc"))
        self._enter("prepare", 3.0)

    def _say(self, text: str) -> None:
        self.log.append({"t": round(self.clock, 1), "text": text})

    def _enter(self, phase: str, lasts: float) -> None:
        self.phase, self.left = phase, lasts

    # -- one step
    def advance(self, dt: float) -> None:
        """Let ``dt`` seconds of the drive's time go by."""
        with self.lock:
            until = self.clock + dt
            while self.clock < until - 1e-9 and not self.done:
                h = min(until - self.clock, 0.25 if self.phase == "write" else 1.0)
                if self.phase == "write":
                    self._write(h)
                else:
                    self._wait(h)
                self.clock += h
                if not self.trail or self.clock - self.trail[-1]["t"] >= self._every():
                    self.trail.append({"t": round(self.clock, 2), "at": self.at, "speed": round(self.now, 2), "rpm": round(self.rpm), "mw": round(self.power, 2), "fill": round(min(1.0, self.fill / self.size), 3), "phase": self.phase})

    def _every(self) -> float:
        return max(0.25, self.clock / 400)

    def _wait(self, h: float) -> None:
        self.left -= h
        m, f = self.disc.medium, self.disc.medium.family
        inner = max(self.start, 1)
        first = speed_at(m, inner, self.speed, self.limit)
        if self.phase == "prepare":
            self.rpm = rpm_at(m, inner, first) * (1 - max(0, self.left) / 3)
            self.sent = self.fill = min(self.size, self.fill + self.host * h, self.sectors * 2048)
        if self.left > 0:
            return
        if self.phase == "prepare":
            if self.does_opc:
                self._enter("calibrate", 4.0)
                self.opc = calibrate(self.disc, self.speed)
                self.setting = self.opc["best"]
                self._say(f"Laser power by calibration: {self.opc['mw']} mW")
            else:
                self._enter("lead-in", f.lead_in_s / 2 / first)
                self.setting = self.manual
                self._say(f"No calibration: {self.manual * channel.best_power(m, self.speed):.1f} mW as set")
        elif self.phase == "calibrate":
            self._enter("lead-in", f.lead_in_s / 2 / first)
        elif self.phase == "lead-in":
            self._enter("write", math.inf)
            self._say("Writing")
        elif self.phase == "close":
            self._finish()

    def _write(self, h: float) -> None:
        m, f, disc = self.disc.medium, self.disc.medium.family, self.disc
        total = self.sectors * 2048
        rate = 0.0 if self.sent >= total else self.host
        if self.stall and self.sent >= self.stall_at * total and self.stalled < self.stall and self.sent < total:
            if not self.stalled:
                self._say(f"The computer sends nothing for {self.stall:g} s")
            self.stalled += h
            rate = 0.0
        came = min(rate * h, self.size - self.fill + (0 if self.waits else 1e12 if self.host >= 1e12 else self.speed * f.rate * h), total - self.sent)
        came = max(0.0, came)
        self.fill += came
        self.sent += came
        here = self.start + self.at
        v = speed_at(m, here, self.speed, self.limit)
        self.rpm = rpm_at(m, here, v)
        if self.waits:                                              # stopped over the end of what was written, until there is enough again
            self.now = 0.0
            self.power = 0.0
            if self.fill >= min(0.8 * self.size, total - self.at * 2048) - 1:
                self.waits = False
                self._say("Goes on where it stopped")
            return
        want = v * f.rate * h
        got = min(want, self.fill, total - self.at * 2048)
        if self.protect and self.sent < total and self.fill - got < 0.08 * self.size:
            self.waits = True
            self.links += 1
            self._ahead = here
            self._say(f"Buffer nearly empty at {here * 2048 / 1e6:,.0f} MB: it stops and will link")
        blocks = int((self.at * 2048 + got) // (f.block * 2048)) * f.block
        blocks = min(self.sectors, blocks if got < want or total - self.at * 2048 > want else self.sectors)
        if not self.protect and got < want - 1 and self.sent < total:
            self._store(blocks, v)
            self.failed = "the buffer ran dry while the laser wrote"
            disc.ruined = self.failed
            self._say("The buffer ran dry. Without protection the disc is ruined")
            self._finish()
            return
        self.now = v
        self._store(blocks, v)
        if self.at >= self.sectors:
            self._enter("close", f.lead_in_s / 2 / max(1.0, v) if self.close or f is CD else 4.0)
            self._say("Written. Lead-out" if self.close or f is CD else "Written")

    def _store(self, to: int, v: float) -> None:
        if to <= self.at:
            return
        m, disc = self.disc.medium, self.disc
        first, last = self.start + self.at, self.start + to
        wants = needs(disc, (first + last) / 2)
        set_to = self.setting
        if self.follow and self.does_opc:                            # the light that comes back while it writes tells most of the change
            set_to *= 1 + 0.8 * (wants / needs(disc, 0) - 1)
        self.power = set_to * channel.best_power(m, v)
        block = m.family.block
        linked = self._ahead >= 0 and first <= self._ahead + block and not self.waits
        speed = round(v, 1) if v > 8 else round(v * 2) / 2 or 0.5
        piece = {"speed": speed, "power": round(set_to / wants / 0.02) * 0.02, "known": strategy_speed(disc, speed) if not disc.known else 0, "wobble": 0.0, "cycle": disc.cycles}
        piece["power"] = round(piece["power"], 2)
        size = to - self.at
        self.fill = max(0.0, self.fill - size * 2048)
        for at in range(self.at, to, 4096):
            many = min(4096, to - at)
            data = self.source.read(at, min(many, max(0, self.source.sectors - at)))
            if data:
                disc.put(self.start + at, data)
                self.kept += len(data)
        if linked:
            edge = min(first + block, last)
            disc.add({**piece, "from": first, "to": edge, "link": True})
            if edge < last:
                disc.add({**piece, "from": edge, "to": last})
            self._ahead = -1
        else:
            disc.add({**piece, "from": first, "to": last})
        self.at += size

    def _finish(self) -> None:
        disc = self.disc
        self.done, self.now, self.power, self.rpm = True, 0.0, 0.0, 0.0
        if self.at:
            track = {"from": self.start, "to": self.start + self.at, "title": self.source.label, "when": time.strftime("%Y-%m-%d %H:%M"), "pattern": isinstance(self.source, Pattern), "size": min(self.at, self.source.sectors)}
            if disc.formatted:
                disc.tracks = []
            disc.tracks.append(track)
        if self.close and not self.failed:
            disc.closed = not disc.medium.rewritable or disc.closed
        self.phase = "failed" if self.failed else "done"
        self.source.close()
        disc.save()
        if not self.failed:
            self._say(f"Finished in {int(self.clock // 60)}:{int(self.clock % 60):02d}" + (f", with {self.links} links" if self.links > 1 else ", with one link" if self.links else ""))

    def stop(self) -> None:
        """The user takes the disc out of the drive's hands."""
        with self.lock:
            if self.done:
                return
            if self.phase == "write" and self.at and not self.disc.medium.rewritable:
                self.failed = "it was stopped while it was being written"
                self.disc.ruined = self.failed
            elif self.phase in ("prepare", "calibrate", "lead-in"):
                self.failed = "stopped before anything was written"
            else:
                self.failed = "it was stopped while it was being written"
            self._say("Stopped")
            self._finish()

    def run(self, step: float = 5.0) -> "Burn":
        while not self.done:
            self.advance(step)
        return self

    def frame(self) -> dict[str, Any]:
        """What a page shows of it."""
        m, here = self.disc.medium, self.start + self.at
        left, v = self.sectors - self.at, self.now or speed_at(m, max(here, 1), self.speed, self.limit)
        return {"phase": self.phase, "t": round(self.clock, 1), "at": self.at, "start": self.start, "sectors": self.sectors, "speed": round(self.now, 2), "rate": round(self.now * m.family.rate / 1e6, 2), "rpm": round(self.rpm), "mw": round(self.power, 1), "fill": round(min(1.0, self.fill / self.size), 3),
                "radius": round(m.radius(here), 2), "layer": m.layer(here), "left": round(left * 2048 / (m.family.rate * v)) if self.phase == "write" else None, "links": self.links, "waits": self.waits, "done": self.done, "failed": self.failed, "log": self.log[-60:], "opc": self.opc}


__all__ = ["BD", "Burn", "FileImage", "Pattern", "Reader", "calibrate", "measure", "scan", "servo"]
