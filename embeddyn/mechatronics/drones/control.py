"""The flight controller: sticks to rates, rates to motors, the way Betaflight does it and with its numbers.

Sticks are -1 to 1: roll to the right, pitch forward, yaw to the right; the throttle is 0 to 1. The gains, the two kinds of
rates and the mixer count as in Betaflight, so that a tune can be carried over; the filters are simpler (one low pass each).
"""
from __future__ import annotations

import math
from typing import Any, Sequence

from .craft import matrix

MODES = ("acro", "angle", "horizon")
P, I, D, F = 0.032029e-3, 0.244381e-3, 0.000529e-3, 0.013754e-3 * 0.01            # Betaflight's scales, for a mixer of 0 to 1; F for deg/s^2 of the stick
I_MOST, PID_MOST, YAW_MOST = 0.4, 0.5, 0.4
MIX = ((-1, 1, -1), (-1, -1, 1), (1, 1, 1), (1, -1, -1))                          # roll right, nose down, yaw right; motors 1 to 4


def rate(stick: float, axis: int, rates: dict[str, Any]) -> float:
    """deg/s that a stick asks for."""
    size, expo, centre, most = abs(stick), rates["expo"][axis], rates["centre"][axis], rates["most"][axis]
    if rates["kind"] == "actual":
        bent = size * (stick ** 5 * expo + stick * (1 - expo))
        return stick * centre + max(0.0, most - centre) * bent
    stick = stick * size ** 3 * expo + stick * (1 - expo)
    if centre > 2.0:
        centre += 14.54 * (centre - 2.0)
    return 200.0 * centre * stick / min(1.0, max(0.01, 1.0 - size * most))


def stick_for(wanted: float, axis: int, rates: dict[str, Any]) -> float:
    """The stick that asks for a rate: :func:`rate` the other way round, for an autopilot."""
    low, high = 0.0, 1.0
    for _ in range(18):
        mid = (low + high) / 2
        low, high = (mid, high) if rate(mid, axis, rates) < abs(wanted) else (low, mid)
    return math.copysign((low + high) / 2, wanted)


def throttle_curve(stick: float, rates: dict[str, Any]) -> float:
    mid, expo = rates["throttle_mid"], rates["throttle_expo"]
    span = (1 - mid if stick > mid else mid) or 1.0
    off = (stick - mid) / span
    return mid + (stick - mid) * (1 - expo + expo * off * off)


class Controller:
    def __init__(self, build: dict[str, Any]) -> None:
        self.tune, self.rates = build["tune"], build["rates"]
        self.reset()

    def reset(self) -> None:
        self.i, self.seen, self.slope, self.before, self.asked, self.push = [0.0] * 3, [0.0] * 3, [0.0] * 3, [0.0] * 3, [0.0] * 3, [0.0] * 3
        self.flying, self.fresh = False, True

    def step(self, sticks: Sequence[float], mode: str, armed: bool, gyro: Sequence[float], q: Sequence[float], h: float) -> list[float]:
        """The four duties. ``gyro`` in deg/s about the body's axes x, y, z; ``q`` how it stands (the levelled modes read it)."""
        if not armed:
            self.reset()
            return [0.0] * 4
        tune, rates = self.tune, self.rates
        roll, pitch, yaw, throttle = sticks
        dead = rates["deadband"]
        if dead:
            roll, pitch, yaw = ((0.0 if abs(s) <= dead else math.copysign((abs(s) - dead) / (1 - dead), s)) for s in (roll, pitch, yaw))
        throttle = min(1.0, max(0.0, throttle_curve(throttle, rates)))
        asked = [rate(roll, 0, rates), rate(pitch, 1, rates), rate(yaw, 2, rates)]
        if mode != "acro":
            m = matrix(q)
            level = [math.degrees(math.atan2(-m[5], m[4])), -math.degrees(math.asin(max(-1.0, min(1.0, m[3]))))]        # to the right, nose down
            share = 1.0 if mode == "angle" else max(0.0, 1.0 - 1.6 * max(abs(roll), abs(pitch)))
            if mode == "horizon" and m[4] < 0:
                share *= 0.5
            for k, stick in enumerate((roll, pitch)):
                hold = (stick * tune["angle_limit"] - level[k]) * tune["angle"] / 10
                asked[k] = hold if mode == "angle" else asked[k] * (1 - share) + hold * share
        now = (gyro[0], -gyro[2], -gyro[1])
        soft, softer = min(1.0, h * 2 * math.pi * tune["gyro_filter"]), min(1.0, h * 2 * math.pi * tune["d_filter"])
        if self.fresh:
            self.seen, self.before, self.asked, self.fresh = list(now), list(now), list(asked), False
        if throttle > 0.12:
            self.flying = True
        out = []
        for k in range(3):
            self.seen[k] += soft * (now[k] - self.seen[k])
            slope = (self.seen[k] - self.before[k]) / h
            self.before[k] = self.seen[k]
            self.slope[k] += softer * (slope - self.slope[k])
            self.push[k] += min(1.0, h / 0.008) * ((asked[k] - self.asked[k]) / h - self.push[k])
            self.asked[k] = asked[k]
            off = asked[k] - self.seen[k]
            if self.flying:                                                       # on the ground it would only wind up
                calm = max(0.0, 1.0 - abs(self.push[k]) / 6000)                    # nor while the stick is thrown about
                self.i[k] = max(-I_MOST, min(I_MOST, self.i[k] + I * tune["i"][k] * off * calm * h))
            most = YAW_MOST if k == 2 else PID_MOST
            out.append(max(-most, min(most, P * tune["p"][k] * off + self.i[k] - D * tune["d"][k] * self.slope[k] + F * tune["f"][k] * self.push[k])))
        mix = [r * out[0] + p * out[1] + y * out[2] for r, p, y in MIX]
        low, high = min(mix), max(mix)
        span = high - low
        if span > 1.0:
            mix, low, high = [v / span for v in mix], low / span, high / span
        if tune["airmode"] and self.flying or throttle > 0.5:
            throttle = min(1.0 - high, max(-low, throttle))
        elif throttle < 0.5:                                                      # without airmode the throttle bounds what the axes get
            scale = min(1.0, throttle / max(1e-6, -low)) if low < 0 else 1.0
            mix = [v * scale for v in mix]
        idle = tune["idle"] / 100
        return [idle + (1 - idle) * min(1.0, max(0.0, throttle + v)) for v in mix]
