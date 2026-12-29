"""The drive: motor, head, read amplifier and data separator.

A head sees each change of the field as a pulse, up and down in turn. Pulses that lie close push each other's peaks apart (peak shift), which
the drive counters a little when it writes. Peaks become pulses in time; the data separator, a loop that follows the speed of the disk, puts
them back into cells. Everything that is read here goes this way, with every check sum."""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from functools import lru_cache
from typing import Any, Callable

import numpy as np

from . import mfm
from .disk import Disk
from .media import FloppyError, Medium

STEP, SETTLE, SPIN = 0.003, 0.015, 0.4                         # seconds: a step, coming to rest, starting the motor
NOISE = 0.011                                                    # of the pulse width, at full strength
FAINT = 0.2                                                      # peaks below this part of a clean one are not seen
SETTINGS = {"speed": 0.0, "align": 0.0}                          # motor error in %, head beside the track in um


class Unreadable(Exception):
    def __init__(self, sectors: list[int]) -> None:
        super().__init__(f"the drive does not find sector {sectors[0]}" if len(sectors) == 1 else f"the drive does not find {len(sectors)} sectors")
        self.sectors = sectors


_kept: OrderedDict[Any, tuple[Any, ...]] = OrderedDict()


def pulses(one: Disk, c: int, h: int, align: float, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Changes of the field in a turn: the cell of each, where its peak is seen (in cells), and how high it is."""
    key = (one.mark, one.version, c, h, align)
    found = _kept.get(key)
    if found is None:
        found = _kept[key] = _peaks(one, c, h, align)
        while len(_kept) > 6:
            _kept.popitem(last=False)
    at, peak, high, noise = found
    return at, peak + rng.normal(0, 1, len(at)) * noise, high


def _peaks(one: Disk, c: int, h: int, align: float) -> tuple[Any, ...]:
    cells, m = one.cells(c, h), one.medium
    at = np.flatnonzero(cells)
    if len(at) < 8:
        return at, at.astype(float), np.zeros(len(at)), 0.0
    long, many = m.cell(c, h) * m.cells / len(cells), len(cells)
    pre = np.zeros(len(at))
    for a, b, _, p, _ in one.info[c, h]["pieces"]:
        pre[(at >= a) & (at < b)] = p
    gap = np.diff(np.concatenate([[at[-1] - many], at, [at[0] + many]]))
    left, right = gap[:-1], gap[1:]
    ns = 1e9 / (2 * m.rate)                                       # a cell
    lies = at + np.sign(left - right) * -pre / ns * ((np.minimum(left, right) == 2) & (left != right))      # toward the near neighbour, which will push it away
    wave = np.concatenate([lies[-4:] - many, lies, lies[:4] + many]) * long
    half, strength = m.pulse / 2, one.strength(c, h, at, align)
    peak = lies * long
    for _ in range(2):                                             # Newton's steps to the top of the sum of the pulses
        first, second = np.zeros(len(at)), np.zeros(len(at))
        for k in range(-3, 4):
            u = (peak - wave[4 + k:4 + k + len(at)]) / half
            q = 1 / (1 + u * u)
            s = -1.0 if k % 2 else 1.0
            first += s * -2 * u * q * q
            second += s * (8 * u * u * q - 2) * q * q
        peak = peak - np.clip(first / np.where(second < -0.2, second, -2), -0.5, 0.5) * half
    high = np.zeros(len(at))
    for k in range(-3, 4):
        u = (peak - wave[4 + k:4 + k + len(at)]) / half
        high += (-1.0 if k % 2 else 1.0) / (1 + u * u)
    high *= strength
    return at, peak / long, high, NOISE * m.pulse / np.maximum(high, 0.05) / long


PULL, FOLLOW, RANGE = 0.2, 0.012, 0.05                          # of a miss: into the clock, into its period; how far the period may go


@lru_cache(maxsize=1)
def _answer() -> np.ndarray:
    """How the miss of the loop dies away after one pulse that came late by 1, for pulses 2.7 cells apart."""
    clock = pace = 0.0
    out = []
    for k in range(100):
        miss = (k == 0) - clock - pace
        clock, pace = clock + pace + PULL * miss, pace + FOLLOW * 2.7 * miss
        out.append(miss)
    return np.array(out)


def _quick(times: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray, float]:
    """What the loop finds, in one go, as far as every pulse is well inside its cell: places and misses of those pulses, and
    the period."""
    none = np.zeros(1, np.int64), np.zeros(1), cell
    gaps = np.diff(times)
    n = np.rint(gaps / cell)
    if len(n) < 8:
        return none
    usual = n <= 8
    long = float(gaps[usual].sum() / max(1.0, n[usual].sum()))
    if abs(long / cell - 1) > RANGE * 0.8:
        return none
    n = np.rint(gaps / long).astype(np.int64)
    places = np.concatenate([[0], np.cumsum(n)])
    away = np.convolve((times - times[0]) / cell - places, _answer())[:len(times)]
    wrong = np.abs(away) > 0.4
    wrong[1:] |= (n < 1) | (n > 8)
    good = int(np.argmax(wrong)) if wrong.any() else len(times)
    return places[:good], away[:good], long


def separate(times: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    """The data separator: cells from the times of pulses, and how far each pulse lay from the middle of its cell, in cells. The loop goes
    pulse by pulse where the signal is disturbed; elsewhere its answer is found at once."""
    at, base, places, away, pace, span = 0, 0, [], [], cell, 1500
    while at < len(times) - 1:
        p, a, long = _quick(times[at:at + (len(times) if span == 1500 else 6000)], cell)
        if len(p) > 300 or at + len(p) >= len(times):
            used, pace, span = len(p) - 1, long, 1500
            if at + len(p) < len(times):                             # the loop takes over a little before the trouble
                used -= 100
                p, a = p[:used + 1], a[:used + 1]
        else:
            p, a, used, pace = follow(times[at:at + span], cell, pace)
            span *= 2
            if not used:                                               # nothing but pulses that come too soon
                at += span
                continue
        places.append(p[:-1] + base)                                 # the last one begins the next stretch
        away.append(a[:-1])
        base += int(p[-1])
        at += used
    if not places:
        return np.zeros(1, np.uint8), np.zeros(1)
    where = np.concatenate(places)
    cells = np.zeros(int(where[-1]) + 1, np.uint8)
    cells[where] = 1
    return cells, np.concatenate(away)


def follow(times: np.ndarray, cell: float, pace: float) -> tuple[np.ndarray, np.ndarray, int, float]:
    """The loop itself, pulse by pulse: places, misses, the number of the last pulse that it took, and its
    period then, which is ``pace`` at first."""
    many, taken = len(times), 0
    places, away = [0] * many, [0.0] * many
    clock, long, place, k, low, high = float(times[0]), pace, 0, 0, cell * (1 - RANGE), cell * (1 + RANGE)
    for i, t in enumerate(times.tolist()):
        miss = t - clock
        n = int(miss / long + 0.5)
        if n < 1:
            continue
        miss -= n * long
        place += n
        k += 1
        taken = i
        places[k] = place
        away[k] = miss
        clock = t - (1 - PULL) * miss
        long += FOLLOW * miss
        if long > high:
            long = high
        elif long < low:
            long = low
    return np.array(places[:k + 1]), np.array(away[:k + 1]) / cell, taken, long


class Drive:
    """A drive with a disk in it, or none. ``paced``: as slow as a real one."""

    def __init__(self, one: Disk | None = None, paced: bool = False, **settings: float) -> None:
        self.disk, self.paced = one, paced
        self.speed, self.align = float(settings.get("speed", 0)), float(settings.get("align", 0))
        self.c, self.h, self.used, self.turns = 0, 0, 0.0, 0
        self.kept: OrderedDict[tuple[int, int], tuple[Any, dict[int, dict[str, Any]]]] = OrderedDict()
        self.lock, self.log = threading.RLock(), []
        self.counted = {"read": 0, "written": 0, "retries": 0, "failed": 0}
        self.stamp = 0                                             # grows with each writing

    def say(self, text: str) -> None:
        self.log = [*self.log[-99:], f"{time.strftime('%H:%M:%S')} {text}"]

    def load(self, one: Disk | None) -> None:
        with self.lock:
            if self.disk:
                self.disk.save()
            self.disk = one
            self.kept.clear()

    def need(self) -> Disk:
        if self.disk is None:
            raise FloppyError("there is no floppy in the drive")
        return self.disk

    # -- time
    def _wait(self, seconds: float) -> None:
        if self.paced:
            time.sleep(seconds)

    def _go(self, c: int, h: int) -> None:
        now = time.monotonic()
        if now - self.used > 3:
            self._wait(SPIN)
        if c != self.c:
            self._wait(abs(c - self.c) * STEP + SETTLE)
        self.c, self.h, self.used = c, h, now

    # -- a turn
    def turn(self, c: int, h: int) -> dict[int, dict[str, Any]]:
        """One turn of the disk under the head: the sectors that were found, by their number."""
        one = self.need()
        m = one.medium
        self.turns += 1
        if not (0 <= c < m.tracks) or (c, h) not in one.info:
            return {}
        rng = np.random.default_rng([one.seed, c, h, self.turns])
        _, seen, high = pulses(one, c, h, self.align, rng)
        seen = seen[high > FAINT * (1 + 0.15 * rng.normal(0, 1, len(high)))]
        if len(seen) < 100:
            return {}
        many = one.info[c, h]["cells"]
        out: dict[int, dict[str, Any]] = {}
        # the time of a cell: the turn takes 60 / rpm seconds, whatever number of cells the writing drive put into it
        long = m.cells / many / (1 + self.speed / 100)
        times = np.concatenate([seen, seen[:len(seen) // 12] + many]) * long
        cells, _ = separate(times, 1.0)
        for f in mfm.fields(cells):
            if f["id_ok"] and f["c"] == c and f["h"] == h and f["n"] == 2 and (f["r"] not in out or not out[f["r"]]["ok"]):
                out[f["r"]] = f
        return out

    def _sound(self, c: int, h: int) -> bool:
        one = self.need()
        info = one.info.get((c, h))
        return not (self.speed or self.align) and (info is None or not one.touched(c, h) and abs(info["cells"] / one.medium.cells - 1) < 0.01 and all(abs(p[2]) < 5 for p in info["pieces"]))

    def _track(self, c: int, h: int, fresh: bool = False) -> dict[int, dict[str, Any]]:
        one = self.need()
        key = (one.mark, one.version, self.speed, self.align)
        held = self.kept.get((c, h))
        if held and held[0] == key and not fresh:
            return held[1]
        if not fresh and self._sound(c, h):                      # a clean track in a sound drive reads as it was written
            found = {f["r"]: f for f in one.fields(c, h) if f["id_ok"] and f["c"] == c and f["h"] == h and f["n"] == 2}
        else:
            found = self.turn(c, h)
        if held and held[0] == key:
            found = {**found, **{r: f for r, f in held[1].items() if f["ok"]}}
        self.kept[c, h] = (key, found)
        while len(self.kept) > 170:
            self.kept.popitem(last=False)
        return found

    # -- sectors
    def _split(self, first: int, count: int) -> list[tuple[int, int, list[int]]]:
        m = self.need().medium
        if first < 0 or count < 0 or first + count > m.total:
            raise FloppyError("that is beyond the end of the floppy")
        out: list[tuple[int, int, list[int]]] = []
        for n in range(first, first + count):
            track, r = divmod(n, m.sectors)
            if not out or out[-1][0] * 2 + out[-1][1] != track:
                out.append((track // 2, track % 2, []))
            out[-1][2].append(r + 1)
        return out

    def read(self, first: int, count: int, tries: int = 4) -> tuple[bytes, list[int]]:
        """Sectors, and the numbers of those that could not be read; these come as zeros."""
        with self.lock:
            m, out, lost = self.need().medium, [], []
            for c, h, wanted in self._split(first, count):
                self._go(c, h)
                found = self._track(c, h)
                self._wait(60 / m.rpm * min(1.0, (len(wanted) + 1) / m.sectors))
                for _ in range(tries - 1):
                    if all(r in found and found[r]["ok"] for r in wanted):
                        break
                    self.counted["retries"] += 1
                    self._wait(60 / m.rpm)
                    found = self._track(c, h, True)
                for r in wanted:
                    good = r in found and found[r]["ok"]
                    out.append(found[r]["data"] if good else bytes(512))
                    if not good:
                        lost.append((c * 2 + h) * m.sectors + r - 1)
            self.counted["read"] += count
            if lost:
                self.counted["failed"] += len(lost)
                self.say(f"Not readable: sector{'s' if len(lost) > 1 else ''} {', '.join(map(str, lost[:8]))}{' …' if len(lost) > 8 else ''}")
            return b"".join(out), lost

    def write(self, first: int, data: bytes) -> None:
        with self.lock:
            one = self.need()
            m = one.medium
            if one.protect:
                raise FloppyError("the floppy is write-protected")
            if len(data) % 512:
                raise FloppyError("a floppy is written in whole sectors")
            n = 0
            for c, h, wanted in self._split(first, len(data) // 512):
                self._go(c, h)
                found = self._track(c, h)
                self._wait(60 / m.rpm * min(1.0, (len(wanted) + 1) / m.sectors))
                missing = [r for r in wanted if r not in found]
                if missing:                                      # without its address no sector can be written
                    found = {**self._track(c, h, True), **found}
                    missing = [r for r in wanted if r not in found]
                if missing:
                    bad = [(c * 2 + h) * m.sectors + r - 1 for r in missing]
                    self.counted["failed"] += len(bad)
                    self.say(f"No address found for sector {bad[0]}")
                    raise Unreadable(bad)
                there = {f["r"]: f for f in one.fields(c, h) if f["id_ok"]}
                for r in wanted:
                    body, marks = mfm.data_field(data[n * 512:n * 512 + 512])
                    n += 1
                    f = there.get(r)
                    if f is None:
                        raise Unreadable([(c * 2 + h) * m.sectors + r - 1])
                    at = f["mark_at"] - 12 * 16 if f["data_at"] is not None else f["end"] + m.gap2 * 16
                    one.patch(c, h, at, mfm.encode(body, 0, marks), self.align, m.pre)
                self.kept.pop((c, h), None)
            self.counted["written"] += len(data) // 512
            # the other tracks are as they were: only the disk's version has moved on
            for k, (key, tracks) in list(self.kept.items()):
                if key[0] == one.mark:
                    self.kept[k] = ((one.mark, one.version, *key[2:]), tracks)
            self.stamp += 1

    def format_track(self, c: int, h: int, fill: int = 0xF6, ids: list[bytes] | None = None, gap: int = 0) -> None:
        with self.lock:
            one = self.need()
            if one.protect:
                raise FloppyError("the floppy is write-protected")
            m = one.medium
            if not (0 <= c < m.tracks and h in (0, 1)):
                raise FloppyError("there is no such track")
            self._go(c, h)
            self._wait(60 / m.rpm)
            one.lay(c, h, mfm.track(m, c, h, [bytes([fill]) * 512] * (len(ids) if ids else m.sectors), int(m.cells / (1 + self.speed / 100)), ids, gap), self.align, m.pre)
            self.kept.pop((c, h), None)
            self.stamp += 1

    def state(self) -> dict[str, Any]:
        return {"disk": self.disk.name if self.disk else None, "track": self.c, "side": self.h, "motor": time.monotonic() - self.used < 3, "read_kb": round(self.counted["read"] / 2, 1), "written_kb": round(self.counted["written"] / 2, 1),
                "retries": self.counted["retries"], "failed": self.counted["failed"], "log": self.log[-60:]}


# -- a look at the disk ------------------------------------------------------------------------------------------------------------------------------
def layout(one: Disk) -> list[dict[str, Any]]:
    """For each track that was written: where its sectors lie, in parts of a turn, for the picture."""
    out = []
    for (c, h), info in sorted(one.info.items()):
        many = info["cells"]
        out.append({"c": c, "h": h, "sectors": [[f["r"], round(f["at"] / many, 5), round((f["data_at"] - 64 if f["data_at"] is not None else f["end"]) / many, 5), round(((f["data_at"] or f["end"]) + 514 * 16) / many, 5)] for f in one.fields(c, h)]})
    return out


def look(one: Disk, x: float, y: float, wide: float, tall: float, side: int, most: int = 60000) -> dict[str, Any]:
    """The changes of the field in a window of ``wide`` by ``tall`` mm round (x, y) mm. Of each track: the first and the last cell in the window,
    and the cells between them that hold a change, as steps from one to the next."""
    m, out, sum_ = one.medium, [], 0
    r, reach = math.hypot(x, y), math.hypot(wide, tall) / 2
    angle = math.atan2(y, x)
    rows = [c for c in range(m.tracks) if abs(m.radius(c, side) - r) <= reach + m.head and (c, side) in one.info]
    for c in sorted(rows, key=lambda c: abs(m.radius(c, side) - r)):
        info, radius = one.info[c, side], m.radius(c, side)
        many = info["cells"]
        half = math.pi if reach >= radius else min(math.pi, math.asin(min(1.0, reach / radius)) * 1.1 + 1e-6)
        a, b = int((angle - half) / (2 * math.pi) * many), int((angle + half) / (2 * math.pi) * many) + 1
        sum_ += (b - a) * 0.36
        if sum_ > most and out:
            return {"tracks": out, "cut": True, "angle": angle}
        at = np.arange(a, b)
        cells = one.cells(c, side)[at % many]
        hit = np.flatnonzero(cells)
        odd = int(one.cells(c, side)[:a % many].sum()) % 2              # which way the field points at the edge
        pieces = [[p[0], p[1], p[2]] for p in info["pieces"]]
        out.append({"c": c, "radius": round(radius, 4), "cells": many, "from": a, "to": b, "odd": odd, "steps": np.diff(hit, prepend=0).tolist(), "pieces": pieces})
    return {"tracks": out, "cut": False, "angle": angle}


def signal(one: Disk, c: int, h: int, speed: float = 0.0, align: float = 0.0, at: float = 0.0) -> dict[str, Any]:
    """What the head sees on a track: a stretch of the wave, the times between pulses, and how near they come to the wrong cell."""
    m = one.medium
    if (c, h) not in one.info:
        raise FloppyError("nothing was written on this track")
    rng = np.random.default_rng([one.seed, c, h, 0])
    cell, seen, high = pulses(one, c, h, align, rng)
    good = high > FAINT
    if good.sum() < 100:
        raise FloppyError("the head sees no signal on this track")
    many = one.info[c, h]["cells"]
    ns = 1e9 / (2 * m.rate) * m.cells / many / (1 + speed / 100)
    _, away = separate(seen[good] * ns, 1e9 / (2 * m.rate))
    gaps = np.diff(seen[good]) * ns / 1000
    top = 10 * 1e6 / (2 * m.rate) / 2 * 2 * 0.5
    count, edges = np.histogram(gaps, 160, (0, top))
    # the wave over about 60 cells
    first = int(at * many) % many
    grid = np.linspace(first, first + 60, 720)
    long = m.cell(c, h) * m.cells / many
    near = (cell > first - 12) & (cell < first + 72)
    order = np.flatnonzero(near)
    wave = np.zeros(len(grid))
    for k in order:
        wave += (-1.0 if k % 2 else 1.0) * one.strength(c, h, cell[k:k + 1], align)[0] / (1 + ((grid - cell[k]) * long / (m.pulse / 2)) ** 2)
    wave += np.convolve(rng.normal(0, 0.05, len(grid) + 8), np.ones(9) / 9, "valid")
    return {"c": c, "h": h, "histogram": count.tolist(), "step": edges[1], "cell_us": 1e6 / (2 * m.rate), "wave": [round(float(v), 3) for v in wave], "wave_us": 60 * ns / 1000, "pulses": [round(float(v - first), 2) for v in seen[near & good] if first <= v <= first + 60],
            "margin": round(float(100 * (1 - 2 * np.quantile(np.abs(away), 0.9999))), 1), "shift_ns": round(float(np.sqrt(np.mean(away ** 2)) * 1e9 / (2 * m.rate)), 1), "level": round(float(np.median(high)), 2), "faint": int((~good).sum())}


def scan(one: Disk, speed: float = 0.0, align: float = 0.0, step: Callable[[float, dict[str, Any]], None] | None = None, stop: Callable[[], bool] = lambda: False) -> list[dict[str, Any]]:
    """Read every track once, and again where something was missing."""
    drive, m, out = Drive(one, speed=speed, align=align), one.medium, []
    for c in range(m.tracks):
        for h in range(2):
            if stop():
                return out
            found = drive.turn(c, h)
            first = sum(f["ok"] for f in found.values())
            for _ in range(3):
                if sum(f["ok"] for f in found.values()) == m.sectors:
                    break
                again = drive.turn(c, h)
                found = {**again, **{r: f for r, f in found.items() if f["ok"]}}
            bad = [r for r in range(1, m.sectors + 1) if r not in found or not found[r]["ok"]]
            out.append({"c": c, "h": h, "bad": bad, "weak": m.sectors - first - len(bad) if first + len(bad) < m.sectors else 0})
            if step:
                step(len(out) / (m.tracks * 2), out[-1])
    return out


def image(one: Disk, drive: Drive | None = None) -> tuple[bytearray, list[int]]:
    """All sectors read by a drive, and the numbers of those that could not be."""
    data, lost = (drive or Drive(one)).read(0, one.medium.total)
    return bytearray(data), lost


def update(drive: Drive, old: bytes, new: bytes) -> int:
    """Write the sectors that differ, and return how many. Where one cannot be written, the others still are; then :class:`Unreadable` names
    those that were not."""
    many, k, total, lost = 0, 0, len(new) // 512, []
    while k < total:
        if old[k * 512:k * 512 + 512] == new[k * 512:k * 512 + 512]:
            k += 1
            continue
        end = k + 1
        while end < total and end % drive.need().medium.sectors and old[end * 512:end * 512 + 512] != new[end * 512:end * 512 + 512]:
            end += 1
        try:
            drive.write(k, bytes(new[k * 512:end * 512]))
            many += end - k
        except Unreadable as error:
            bad = set(error.sectors)
            lost += sorted(bad)
            for n in range(k, end):
                if n not in bad:
                    drive.write(n, bytes(new[n * 512:n * 512 + 512]))
                    many += 1
        k = end
    if lost:
        raise Unreadable(lost)
    return many


__all__ = ["Drive", "Medium", "SETTINGS", "Unreadable", "image", "layout", "look", "scan", "signal", "update"]
