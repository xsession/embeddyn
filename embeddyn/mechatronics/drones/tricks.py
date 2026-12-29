"""Sees the tricks of a freestyle flight in how the drone turned and where it went, and counts points for them."""
from __future__ import annotations

import math
from typing import Any, Sequence

POINTS = {"Roll": 100, "Flip": 110, "Spin": 60, "Power loop": 250, "Split-S": 220, "Near miss": 40}
COMBO_S = 4.0
MANY = {2: "Double ", 3: "Triple "}


class Tricks:
    def __init__(self) -> None:
        self.score, self.combo, self.names, self.last = 0.0, [], [], -99.0
        self.counts: dict[str, int] = {}
        self.turned, self.from_, self.top, self.bottom, self.path = [0.0] * 3, [None] * 3, [0.0] * 3, [0.0] * 3, [0.0] * 3
        self.half_roll, self.missed = (-99.0, 0.0), -99.0

    def step(self, t: float, h: float, w: Sequence[float], x: Sequence[float], speed: float, near: float, touching: bool) -> list[str]:
        """What was finished in this step. ``w`` about the body's axes in rad/s, ``near``: how far away the closest thing is."""
        if touching:
            self.turned, self.from_ = [0.0] * 3, [None] * 3
            return []
        new = []
        fastest = max(abs(v) for v in w)
        for k in range(3):
            least = 1.0 if k == 2 else 2.5                               # a loop is slow, a roll is not
            if abs(w[k]) > least and abs(w[k]) > 0.45 * fastest:
                if self.from_[k] is None or self.turned[k] * w[k] < 0:
                    self.turned[k], self.from_[k], self.top[k], self.bottom[k], self.path[k] = 0.0, x[1], x[1], x[1], 0.0
                self.turned[k] += math.degrees(w[k]) * h
                self.top[k], self.bottom[k], self.path[k] = max(self.top[k], x[1]), min(self.bottom[k], x[1]), self.path[k] + speed * h
            elif self.from_[k] is not None and abs(w[k]) < 0.6 * least:
                new += self._ended(k, t, x[1])
                self.turned[k], self.from_[k] = 0.0, None
        if near < 0.8 and speed > 6 and t - self.missed > 1.5:
            self.missed = t
            new.append("Near miss")
        for name in new:
            self._count(name, t)
        if self.combo and t - self.last > COMBO_S:
            self.bank()
        return new

    def _ended(self, k: int, t: float, y: float) -> list[str]:
        size, rose, fell = abs(self.turned[k]), self.top[k] - self.from_[k], self.from_[k] - y
        whole = int((size + 45) // 360)
        if k == 0:
            if whole:
                return [MANY.get(whole, "" if whole == 1 else f"{whole}x ") + "Roll"]
            if 130 < size < 240:
                self.half_roll = (t, y)
        elif k == 1:
            if whole:
                return [MANY.get(whole, "" if whole == 1 else f"{whole}x ") + "Spin"]
        elif whole:
            if self.turned[k] > 0 and rose > 1.5 and self.path[k] > 5:
                return ["Power loop"]
            return [MANY.get(whole, "" if whole == 1 else f"{whole}x ") + "Flip"]
        elif 120 < size < 250 and self.turned[k] > 0 and fell > 1.2 and t - self.half_roll[0] < 2.5:
            self.half_roll = (-99.0, 0.0)
            return ["Split-S"]
        return []

    def _count(self, name: str, t: float) -> None:
        kind = next((k for k in POINTS if name.endswith(k)), name)
        times = {"Double": 2, "Triple": 3}.get(name.split(" ")[0], int(name.split("x")[0]) if name[0].isdigit() else 1)
        self.counts[kind] = self.counts.get(kind, 0) + times
        fresh = 0.5 ** self.names.count(kind)                             # the same again is worth half
        self.names.append(kind)
        self.combo.append(POINTS.get(kind, 0) * times * fresh)
        self.last = t

    @property
    def running(self) -> tuple[int, int]:
        """(points of the combo that runs, its factor)."""
        factor = min(5, max(1, len(set(self.names))))
        return round(sum(self.combo)), factor

    def bank(self, lost: bool = False) -> None:
        points, factor = self.running
        self.score += 0 if lost else points * factor
        self.combo, self.names = [], []
