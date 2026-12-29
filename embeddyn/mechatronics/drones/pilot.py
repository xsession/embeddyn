"""An autopilot that flies a track through the same sticks a person has: to show that a track can be flown, as the one to race
against, and as an example of how good a policy has to be."""
from __future__ import annotations

import math
from typing import Any

from .control import stick_for
from .craft import Craft, matrix
from .parts import G, summary
from .world import World

HAND = 0.015                                                 # it moves its sticks no faster than this, s
APART = 0.2                                                  # between points of the way, m
EARLY, PULL, CALM = 0.04, 25.0, 9.0                            # s ahead of itself; 1/s^2 and 1/s that bring it back to its way


def _sub(a: Any, b: Any) -> list[float]:
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _size(a: Any) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _cross(a: Any, b: Any) -> list[float]:
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


class Pilot:
    def __init__(self, world: World, build: dict[str, Any], pace: float = 0.6, laps: int | None = None) -> None:
        """``pace`` 0.2 to 1: how much of what the drone can do it uses."""
        track, about = world.track, summary(build)
        self.rates, self.hover = build["rates"], (about["hover"] or 50) / 100
        self.idle = build["tune"]["idle"] / 100
        small = build["frame"] == "whoop65"
        self.accel = pace * min(45.0, (about["ratio"] - 1) * G * 0.55) * (0.3 if small else 1.0)
        self.fastest = pace * about["top_speed"] / 3.6 * (0.2 if small else 0.55)
        self._way(world, laps or track["laps"], small)
        self.at, self.trim, self.more = 0, 0.0, [0.0, 0.0, 0.0]
        self.hand = [0.0] * 4
        self.early, self.pull, self.calm = EARLY, PULL, CALM

    def _way(self, world: World, laps: int, small: bool) -> None:
        near = 0.35 if small else 1.6
        start = world.track["start"]["at"]
        height = 0.9 if small else 1.4
        points: list[list[float]] = [[start[0], 0.1, start[1]], [start[0], height, start[1]]]
        for _ in range(laps):
            for gate, o in zip(world.track["gates"], world.openings):
                middle = list(o["at"])
                if gate["kind"] == "flag":                    # close round it
                    pole = gate["at"]
                    middle = [pole[0] + (middle[0] - pole[0]) * 0.7, 1.6, pole[1] + (middle[2] - pole[1]) * 0.7]
                elif gate["kind"] in ("gate", "double") and middle[1] > 0.6 * height * 2 and gate["raise"] == 0 and gate["kind"] == "gate":
                    middle[1] = height
                for s in ((0,) if gate["kind"] == "flag" else (-1.7 * near, near) if gate["kind"] == "dive" else (-near, near)):
                    points.append([middle[k] + o["along"][k] * s for k in range(3)])
        end = world.openings[-1]
        points.append([end["at"][k] + end["along"][k] * near * 4 for k in range(3)])
        way: list[list[float]] = []
        for k in range(len(points) - 1):                      # Catmull-Rom with centripetal knots: it makes no loops at close points
            p0, p1, p2, p3 = points[max(k - 1, 0)], points[k], points[k + 1], points[min(k + 2, len(points) - 1)]
            if k == 0:
                p0 = [2 * a - b for a, b in zip(p1, p2)]
            if k == len(points) - 2:
                p3 = [2 * a - b for a, b in zip(p2, p1)]
            d1, d2, d3 = (max(1e-3, math.sqrt(_size(_sub(b, a)))) for a, b in ((p0, p1), (p1, p2), (p2, p3)))
            m1 = [d2 * ((p1[i] - p0[i]) / d1 - (p2[i] - p0[i]) / (d1 + d2) + (p2[i] - p1[i]) / d2) for i in range(3)]
            m2 = [d2 * ((p2[i] - p1[i]) / d2 - (p3[i] - p1[i]) / (d2 + d3) + (p3[i] - p2[i]) / d3) for i in range(3)]
            for j in range(20):
                u = j / 20
                a, b, c, d = 2 * u ** 3 - 3 * u * u + 1, u ** 3 - 2 * u * u + u, -2 * u ** 3 + 3 * u * u, u ** 3 - u * u
                way.append([max(0.1, a * p1[i] + b * m1[i] + c * p2[i] + d * m2[i]) if i == 1 else a * p1[i] + b * m1[i] + c * p2[i] + d * m2[i] for i in range(3)])
        way.append(points[-1])
        even, left = [way[0]], APART                          # points at equal distances
        for a, b in zip(way, way[1:]):
            long, done = _size(_sub(b, a)), 0.0
            while long - done >= left:
                done += left
                even.append([a[i] + (b[i] - a[i]) * done / long for i in range(3)])
                left = APART
            left -= long - done
        self.way = even
        many = len(even)
        self.speed, self.bend, self.along = [self.fastest] * many, [[0.0] * 3 for _ in range(many)], [[1.0, 0.0, 0.0] for _ in range(many)]
        reach = max(1, round((0.2 if small else 0.6) / APART))
        for k in range(many):
            a, b, c = even[max(0, k - reach)], even[k], even[min(many - 1, k + reach)]
            chord = _sub(c, a)
            self.along[k] = [v / (_size(chord) or 1) for v in chord]
            if reach <= k < many - reach:
                self.bend[k] = [(a[i] - 2 * b[i] + c[i]) / (reach * APART) ** 2 for i in range(3)]
                self.speed[k] = min(self.fastest, math.sqrt(self.accel / max(1e-6, _size(self.bend[k]))))
        self.speed[0], self.speed[-1] = 0.7, 1.0
        for order in (range(1, many), range(many - 2, -1, -1)):            # it speeds up and brakes with half of it
            step = 1 if order.step < 0 else -1
            for k in order:
                self.speed[k] = min(self.speed[k], math.sqrt(self.speed[k + step] ** 2 + self.accel * APART))

    @property
    def done(self) -> bool:
        return self.at >= len(self.way) - 2

    def sticks(self, craft: Craft, h: float) -> list[float]:
        """roll, pitch, yaw, throttle for the next ``h`` seconds, in acro."""
        ahead = min(range(self.at, min(self.at + 12, len(self.way))), key=lambda k: _size(_sub(self.way[k], craft.x)))
        self.at = ahead
        k = min(len(self.way) - 1, ahead + 1 + int(self.speed[ahead] * self.early / APART))
        speed, along, bend = self.speed[k], self.along[k], self.bend[k]
        off = _sub(self.way[ahead], craft.x)
        slip = sum(o * a for o, a in zip(off, along))
        off = [o - slip * a for o, a in zip(off, along)]
        for i in range(3):
            self.more[i] = max(-3.0, min(3.0, self.more[i] + 2.5 * off[i] * h))
        faster = (self.speed[min(k + 2, len(self.way) - 1)] ** 2 - self.speed[k] ** 2) / (4 * APART)
        want = [self.pull * off[i] + self.calm * (speed * along[i] - craft.v[i]) + speed * speed * bend[i] + faster * along[i] + self.more[i] + 0.12 * craft.v[i] for i in range(3)]
        most = max(6.0, 1.9 * self.accel)
        size = _size(want)
        if size > most:
            want = [v * most / size for v in want]
        want[1] += G
        size = _size(want) or 1.0
        m = matrix(craft.q)
        up = [v / size for v in want]
        lean = _cross([m[1], m[4], m[7]], up)                 # about which axis, in the world, to turn to the wanted thrust
        turn = [m[i] * lean[0] + m[i + 3] * lean[1] + m[i + 6] * lean[2] for i in range(3)]
        facing = up[0] * m[1] + up[1] * m[4] + up[2] * m[7]
        if facing < 0:                                        # more than a quarter turn away: as fast as at a quarter
            long = _size(turn) or 1e-6
            turn = [v / long for v in turn]
        look, flat = self.along[min(len(self.way) - 1, ahead + int(4 + speed * 0.25 / APART))], [m[0], m[3], m[6]]
        yaw = math.atan2(flat[2] * look[0] - flat[0] * look[2], flat[0] * look[0] + flat[2] * look[2]) if math.hypot(look[0], look[2]) > 0.35 and m[4] > 0.2 else 0.0
        w = [math.degrees(13.0 * turn[0]), max(-220.0, min(220.0, math.degrees(4.0 * yaw))), math.degrees(13.0 * turn[2])]
        pull = size * max(0.15, facing)
        self.trim = max(-0.3, min(0.4, self.trim + 0.05 * (pull - craft.accel[1]) * h))
        duty = self.hover * math.sqrt(pull / G) * (1 + self.trim) + self.hover * 0.02 * (pull - craft.accel[1])
        throttle = min(1.0, max(0.0, (duty - self.idle) / (1 - self.idle)))
        asked = [stick_for(w[0], 0, self.rates), stick_for(-w[2], 1, self.rates), stick_for(-w[1], 2, self.rates), throttle]
        share = min(1.0, h / HAND)
        self.hand = [a + share * (b - a) for a, b in zip(self.hand, asked)]
        return list(self.hand)
