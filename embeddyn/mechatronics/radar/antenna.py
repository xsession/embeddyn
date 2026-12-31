"""An antenna made in the Lab (rf/design/ownantenna.py) as a part of the schematic: match, gain and beam as they were solved, turned as
its mount is, for a radar on the ``beam`` bus, and a radio link to every other such antenna on the ``air`` bus."""
from __future__ import annotations

import functools
import itertools
import math
from typing import Any

import numpy as np

from ...rf.design import beams, ownantenna
from .plant import U, _between, _Quiet, wrap

_number = itertools.count(1)
SILENT = -174.0                                          # dBm: nothing heard
STRAY = 1e-3                                             # of a wave that swings the wrong way: walls and ground turn some of it


class Antenna(_Quiet):
    """An antenna of one's own on a mount. ``power`` goes into its line; ``received`` is what it hears of the others."""
    inputs = ("turn", "tilt", "power", "frequency")
    outputs = ("angle", "elevation", "gain", "swr", "reflected", "radiated", "received", "heard_from")
    event_inputs = ("hears",)
    event_outputs = ("beam", "air", "pattern")
    text_outputs = ("pattern",)                          # for the instrument and the 3-D view
    units = {"turn": "deg", "tilt": "deg", "power": "W", "frequency": "MHz", "angle": "deg", "elevation": "deg", "gain": "dB", "swr": "1", "reflected": "W", "radiated": "W", "received": "dBm", "heard_from": "deg"}
    kept: dict[str, Any] = {}

    def __init__(self, east: float = 0.0, north: float = 0.0, height: float = 10.0, turn_rate: float = 60.0, cable_loss: float = 0.0) -> None:
        """Where it stands, m; ``turn_rate`` of its mount, degrees/s; ``cable_loss`` between radio and antenna, dB."""
        if not self.kept:
            raise ValueError("this antenna has no design")
        k = self.kept
        self.place = (float(east), float(north), _between(height, 0.0, 100e3, "height"))
        self.rate, self.loss = _between(turn_rate, 0.01, 1e5, "turn_rate"), 10 ** (-_between(cable_loss, 0.0, 100.0, "cable_loss") / 10)
        self.step = k["step"]
        shape = (180 // self.step + 1, 360 // self.step)
        self.level = np.array(k["level"][0]).reshape(shape) + 1j * np.array(k["level"][1]).reshape(shape)
        self.upright = np.array(k["upright"][0]).reshape(shape) + 1j * np.array(k["upright"][1]).reshape(shape)
        self.id = f"antenna {next(_number)}"
        self.shape = {"kind": "antenna", "gain": k["gain"], "width": min(k["width"], 90.0), "step": k["step"], "db": k["db"], "at": k["at"]}
        self.turn = self.tilt = 0.0
        self.due = self.told = -1.0
        self.others: dict[str, dict[str, Any]] = {}
        self.queue: list[tuple[float, str, Any]] = []
        self.u: tuple[float, float] = (0.0, k["frequency"])
        self.heard: tuple[float, float] = (SILENT, 0.0)

    def receive(self, t: float, port: str, payload: Any) -> None:
        if port == "hears" and isinstance(payload, dict) and payload.get("id") not in (None, self.id):
            self.others[payload["id"]] = {**payload, "t": t}

    # -- its own numbers
    def _tuned(self, f: float) -> tuple[float, float]:
        """(part that comes back, dB of gain against the design's frequency). Outside what was solved nothing gets in."""
        k = self.kept
        if not k["f"][0] <= f <= k["f"][-1]:
            return 1.0, 0.0
        return float(np.interp(f, k["f"], k["back"])), float(np.interp(f, k["gain_f"], k["gain_db"])) - float(np.interp(k["frequency"], k["gain_f"], k["gain_db"]))

    def _waves(self, east: float, north: float, up: float) -> tuple[complex, complex]:
        """(level, upright) field towards a direction of the world, squares: gain."""
        a, e = math.radians(self.turn), math.radians(self.tilt)
        ahead, right = east * math.sin(a) + north * math.cos(a), east * math.cos(a) - north * math.sin(a)
        ahead, up = ahead * math.cos(e) + up * math.sin(e), -ahead * math.sin(e) + up * math.cos(e)
        az, el = math.degrees(math.atan2(right, ahead)), math.degrees(math.asin(max(-1.0, min(1.0, up))))
        x, y, n = (az + 180) / self.step, (el + 90) / self.step, self.level.shape[1]
        i, j = int(x), min(int(y), self.level.shape[0] - 2)
        p, q = x - i, y - j
        return tuple(complex((1 - q) * ((1 - p) * m[j, i % n] + p * m[j, (i + 1) % n]) + q * ((1 - p) * m[j + 1, i % n] + p * m[j + 1, (i + 1) % n])) for m in (self.level, self.upright))      # type: ignore[return-value]

    def _air(self, t: float) -> None:
        power, f = self.u
        back, more = self._tuned(f)
        total, best, side = 0.0, 0.0, self.heard[1]
        to = {}
        for name, one in list(self.others.items()):
            if t - one["t"] > 1.0:
                del self.others[name]
                continue
            gap = [p - q for p, q in zip(one["at"], self.place)]
            r = math.sqrt(sum(g * g for g in gap))
            if r < 1.0 or r > beams.horizon(self.place[2], one["at"][2]):
                continue
            way = [g / r for g in gap]
            mine = self._waves(*way)
            if power > 0:
                k = math.sqrt(power * self.loss * (1 - back) * 10 ** (more / 10))
                to[name] = [k * w for m in mine for w in (m.real, m.imag)]
            sent = one["to"].get(self.id)
            if sent:                                     # theirs and mine face each other: what is right for one is left for the other
                lost, extra = self._tuned(one["f"])
                meet = -complex(sent[0], sent[1]) * mine[0] + complex(sent[2], sent[3]) * mine[1]
                strong = sum(v * v for v in sent) * sum(abs(m) ** 2 for m in mine)
                got = max(abs(meet) ** 2, STRAY * strong) * (beams.C0 / (one["f"] * 1e6) / (4 * math.pi * r)) ** 2 * (1 - lost) * self.loss * 10 ** (extra / 10)
                total += got
                if got > best:
                    best, side = got, wrap(math.degrees(math.atan2(way[0], way[1])))
        self.heard = (max(SILENT, 10 * math.log10(max(total * 1000, 1e-30))), side)
        self.queue.append((t, "air", {"id": self.id, "at": self.place, "f": f, "to": to}))

    def advance(self, start: float, end: float, u: U) -> None:
        for key in ("turn", "tilt"):
            gap = u.get(key, 0.0) - getattr(self, key)
            setattr(self, key, getattr(self, key) + max(-self.rate * (end - start), min(self.rate * (end - start), gap)))
        self.u = max(0.0, u.get("power", 0.0)), u.get("frequency", 0.0) or self.kept["frequency"]
        if end + 1e-9 >= self.due:
            self.due = end + 0.05
            self._air(end)
        if self.told < 0 or end - self.told > 1.0:
            self.told = end
            self.queue += [(end, port, self.shape) for port in ("beam", "pattern")]

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        power, f = max(0.0, u.get("power", 0.0)), u.get("frequency", 0.0) or self.kept["frequency"]
        back, more = self._tuned(f)
        root, into = min(math.sqrt(back), 0.999), power * self.loss
        return {"angle": self.turn, "elevation": self.tilt, "gain": self.kept["gain"] + more, "swr": (1 + root) / (1 - root), "reflected": into * back, "radiated": into * (1 - back) * self.kept["efficiency"],
                "received": self.heard[0], "heard_from": self.heard[1]}


@functools.lru_cache(maxsize=32)
def _ready(shape: str, frequency: float) -> dict[str, Any]:
    return ownantenna.keep(ownantenna.start(shape, frequency))


class ReadyAntenna(Antenna):
    """One of the usual shapes (rf/design/ownantenna.py) with its usual sizes for the frequency ``made_for``, MHz."""

    def __init__(self, shape: str = "yagi", made_for: float = 433.0, east: float = 0.0, north: float = 0.0, height: float = 10.0, turn_rate: float = 60.0, cable_loss: float = 0.0) -> None:
        self.kept = _ready(shape, float(made_for))
        super().__init__(east, north, height, turn_rate, cable_loss)


def written(name: str, kept: dict[str, Any]) -> str:
    """The part as a file: its class, with what was solved."""
    import json
    return ('"""An antenna made in the Lab: what was solved for it. Written by its editor; change it there."""\nimport json\n\nfrom embeddyn.mechatronics.radar.antenna import Antenna\n\n\n'
            f"class {name}(Antenna):\n    kept = json.loads({json.dumps(kept, separators=(',', ':'))!r})\n")
