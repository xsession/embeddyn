"""The rules of the CT's rotating logic without the HDL: for a computer that has no Verilator. See ctcore.py."""
from __future__ import annotations

import math

from .ctcore import BROKE, CLOCK, COUNTS, ON, PARTLY, VIEWS, Head, Settings, State

FOLLOW = 0.0016                                                  # s: how fast the loop takes up lost counts
SETTLE = 0.0005                                                  # s after the beginning in which the voltage may still be low


class PythonCore:
    kind = "rules in Python"

    def __init__(self) -> None:
        self.s = State()
        self.lost = self.lag = 0.0                               # views: what the counter lacks; what the loop has not taken up of it
        self.dark = -math.inf                                    # turns: up to here no counts come
        self.good = self.rate = self.clock = self.elapsed = self.lit = 0.0
        self.last: int | None = None                             # the view, counted on over all turns
        self.began, self.its, self.number = 0.0, 0, 0
        self.on = self.off = self.broke = False

    def _switch(self, on: bool, at: float) -> None:
        if bool(self.s.xray) != on:
            self.s.xray = int(on)
            self.s.edge = at
            self.lit = 0.0
        self.on |= on
        self.off |= not on

    def run(self, begin: float, end: float, seconds: float, settings: Settings, lose: int = 0) -> State:
        s, g = self.s, settings
        s.heads, s.edge = [], -1.0
        miscount = False
        if lose > 0:
            self.dark = begin + lose / COUNTS
            self.lost += lose * VIEWS / COUNTS
            self.lag -= lose * VIEWS / COUNTS
        if math.floor(end) > math.floor(begin):                  # the index
            if not s.homed:
                s.homed, self.lost, self.lag, self.good, self.rate, self.last = 1, 0.0, 0.0, 0.0, (end - begin) / seconds, None
            elif abs(self.lost) > 1.5 * VIEWS / COUNTS and g.guards >> 9 & 1:
                miscount, self.lag, self.lost = True, self.lag - self.lost, 0.0
        speed = (end - begin) / seconds
        self.lag *= math.exp(-seconds / FOLLOW)
        self.rate += (speed - self.rate) * (1 - math.exp(-seconds / FOLLOW))
        steady = s.homed and speed > 0.1 and end > self.dark and abs(self.lag) < 0.01 and abs(speed - self.rate) < 0.02 * abs(speed)
        self.good = self.good + abs(end - begin) * COUNTS if steady else 0.0
        s.locked, s.speed = int(self.good >= 1024), max(0, round(self.rate * VIEWS / CLOCK * 2 ** 38)) if s.homed else 0
        s.speed_ok = int(bool(s.homed and g.speed_wanted and abs(s.speed - g.speed_wanted) < g.speed_window))
        s.position = int((end * COUNTS - self.lost * COUNTS / VIEWS) % COUNTS) if s.homed else 0

        def missing() -> int:
            fine = (s.speed_ok, s.locked, g.table_ok, g.chain, g.link_ok, g.generator_ready)
            return (sum((not ok) << n for n, ok in enumerate(fine)) | (self.elapsed >= g.longest / CLOCK) << 6 | miscount << 7) & g.guards & 0xFF

        if s.xray and missing():
            s.trip = missing()
            self._switch(False, 0.0)
        elif not g.arm:
            if s.xray:
                self._switch(False, 0.0)
            if g.reset:
                s.trip = 0
            s.done = s.taken = 0
            self.elapsed = 0.0
        a, b = (turns * VIEWS - self.lost - self.lag for turns in (begin, end))
        if self.last is None:
            self.last = math.floor(a)
        now = 0.0
        while s.homed and b > a and self.last + 1 <= b:
            at = min(max((self.last + 1 - a) / (b - a) * seconds, now), seconds)
            self._pass(at - now, bool(g.kv_ok))
            now = at
            self.last += 1
            if self.on:
                s.heads.append(Head(at, self.its, self.number, self.began, ON | PARTLY * self.off | BROKE * (self.broke and g.guards >> 8 & 1)))
            s.conv ^= 1
            self.its, self.began, self.number = self.last % VIEWS, self.clock, s.taken + 1 if s.xray else 0
            self.on = self.off = self.broke = False
            if g.arm:
                if s.xray:
                    s.taken += 1
                    if s.taken == g.views:
                        self._switch(False, at)
                        s.done = 1
                elif g.start and not s.done and not s.trip and not missing() & 63 and not s.taken:
                    self._switch(True, at)
            self.on, self.off = bool(s.xray), not s.xray
        self._pass(seconds - now, bool(g.kv_ok))
        return s

    def _pass(self, seconds: float, kv_ok: bool) -> None:
        self.clock += seconds
        if self.s.xray:
            self.elapsed += seconds
            self.lit += seconds
            self.broke |= not kv_ok and self.lit > SETTLE
            self.on = True
        elif seconds > 0:
            self.off = True

    def close(self) -> None:
        pass
