"""Watch teeth: a wheel that drives a pinion with few leaves. The wheel's tips are epicycloids that roll on radial flanks of the pinion, so the speed stays even while they touch.

Outlines run to the left and have the middle of a tooth at the angle 0. The widths of teeth and leaves are those usual in watches: pi/2 modules for the wheel,
1.05 modules for leaves of pinions up to ten, 1.25 above."""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

CLEAR = 0.4                                                   # modules between a tip and the ground of the other


def leaf(z: int) -> float:
    """The width of a pinion's leaf on the pitch circle, in modules."""
    return 1.05 if z <= 10 else 1.25


@lru_cache(maxsize=256)
def _tip(z: int, leaves: int) -> tuple[np.ndarray, np.ndarray]:
    """One side of a wheel's tip for module 1, from the pitch circle to the point: (radius, angle from the side's foot)."""
    r, roll = z / 2, leaves / 4
    t = np.linspace(0, 1.2, 400) * 2 * math.sqrt(1 / z) * 2
    x = (r + roll) * np.cos(t) - roll * np.cos((r + roll) / roll * t)
    y = (r + roll) * np.sin(t) - roll * np.sin((r + roll) / roll * t)
    far, angle = np.hypot(x, y), np.arctan2(y, x)
    half = math.pi / (2 * z)
    end = int(np.argmax(angle > half * 0.93))                  # the point itself is blunt
    if end == 0:
        raise ValueError(f"no tip for a wheel of {z} teeth on a pinion of {leaves}")
    pick = np.unique(np.linspace(0, end, 9).astype(int))
    return far[pick], angle[pick]


def high(z: int, leaves: int) -> float:
    """How far a wheel's teeth stand out of the pitch circle, in modules."""
    return float(_tip(z, leaves)[0][-1] - z / 2)


def wheel(z: int, leaves: int, m: float) -> np.ndarray:
    far, angle = _tip(z, leaves)
    half, foot = math.pi / (2 * z), z / 2 - leaf(leaves) / 2 - CLEAR
    one = [(foot, -half), *zip(far, angle - half), *zip(far[::-1], half - angle[::-1]), (foot, half)]
    return _round(one, z, m)


def pinion(z: int, teeth: int, m: float) -> np.ndarray:
    r, wide = z / 2, leaf(z)
    half = wide / 2 / r
    foot = r - high(teeth, z) - CLEAR
    if foot < 0.35:
        raise ValueError(f"a pinion of {z} leaves is too thin for a wheel of {teeth} teeth")
    turn = np.linspace(-math.pi / 2, math.pi / 2, 9)
    cap = [(math.hypot(x, y), math.atan2(y, x)) for x, y in zip(r * math.cos(half) + wide / 2 * np.cos(turn), r * math.sin(half) * np.sin(turn))]
    return _round([(foot, -half), *cap, (foot, half)], z, m)


def _round(one: list[tuple[float, float]], z: int, m: float) -> np.ndarray:
    far, angle = np.array(one).T
    all_ = (angle + 2 * math.pi * np.arange(z)[:, None] / z).ravel()
    return (np.tile(far, z) * m)[:, None] * np.c_[np.cos(all_), np.sin(all_)]


def radius(z: int, leaves: int, m: float) -> tuple[float, float]:
    """The outer radii of a wheel and of its pinion, mm."""
    return m * (z / 2 + high(z, leaves)), m * (leaves / 2 * math.cos(leaf(leaves) / leaves) + leaf(leaves) / 2)


def holds(z: int, leaves: int) -> float:
    """For how much of a pitch one tooth drives beyond the line between the shafts. Below 1 the next tooth has to take over a little before that line."""
    # contact lies on the rolling circle; its angle there is the pinion's turn
    r, roll, tip = z / 2, leaves / 4, z / 2 + high(z, leaves)
    c = (r + roll)
    return math.acos(max(-1.0, min(1.0, (c * c + roll * roll - tip * tip) / (2 * c * roll)))) / 2 / (2 * math.pi / leaves)


def follow(z: int, leaves: int, line: float, angle: float, way: int) -> float:
    """The angle of the pinion whose leaves touch the wheel's teeth. ``line``: direction from wheel to pinion; ``way``: +1 when the wheel turns to the left."""
    return line + math.pi - way * leaf(leaves) / leaves - z / leaves * (angle - (line - way * math.pi / (2 * z)))


__all__ = ["CLEAR", "follow", "high", "holds", "leaf", "pinion", "radius", "wheel"]
