"""Involute teeth in the plane across the axis. A gear gets the shape that a rack-shaped cutter with a rounded tip would cut, with the undercut of few teeth.

A tooth has its middle at the angle 0. Modules, heads and play are given across the tooth (normal module); ``Size`` works out what follows from them."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

TOLERANCE = 0.008                                           # how far a straight piece may leave the true curve, mm


def inv(a: float) -> float:
    return math.tan(a) - a


def uninv(v: float) -> float:
    """The angle whose involute function is v."""
    if v <= 0:
        return 0.0
    a = min(1.4, (3 * v) ** (1 / 3))
    for _ in range(40):
        step = (math.tan(a) - a - v) / max(math.tan(a) ** 2, 1e-12)
        a = min(1.55, max(1e-9, a - step))
        if abs(step) < 1e-14:
            break
    return a


@dataclass
class Size:
    """The circles of a gear: r pitch, rb base, ra tip, rf root, in mm. ``play`` is what this gear's teeth are made thinner by."""
    z: float
    m: float
    alpha: float = 20.0
    beta: float = 0.0
    x: float = 0.0
    ha: float = 1.0
    c: float = 0.25
    fillet: float = 0.3
    play: float = 0.0
    inner: bool = False
    trim: float = 0.0                                         # the teeth of a ring end at this radius at least
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        b, a = math.radians(self.beta), math.radians(self.alpha)
        self.mt, self.at = self.m / math.cos(b), math.atan(math.tan(a) / math.cos(b))
        self.r = self.mt * self.z / 2
        self.rb, self.p = self.r * math.cos(self.at), math.pi * self.mt
        shift = self.x * self.m
        side = 1 if not self.inner else -1
        self.ra = self.r + side * self.ha * self.m + shift
        self.rf = self.r - side * (self.ha + self.c) * self.m + shift
        # half of the tooth (of a ring: half of the gap) on the pitch circle
        self.half = self.p / 4 + shift * math.tan(self.at) - side * self.play / 2 / math.cos(b)
        if self.inner:
            self.ra = max(self.ra, self.trim)
        self.undercut = False
        self.start = self.rb                                # where the involute begins
        self.pointed = self.half / self.r + inv(self.at)     # the involute function at which the two flanks meet
        if not self.inner:
            tip = self.rb / math.cos(uninv(self.pointed)) if self.pointed > 0 else 0
            if tip < self.ra:
                self.notes.append(f"the teeth would end in a point: they are made {self.ra - tip + 0.05 * self.m:.2f} mm shorter")
                self.ra = tip - 0.05 * self.m
            if self.ra <= self.rf + 0.2 * self.m:
                raise ValueError("there is nothing left of the teeth: less profile shift, or more teeth")

    def spread(self, radius: float) -> float:
        """Half the angle of a tooth (of a ring: of a gap) at this radius."""
        return self.half / self.r + inv(self.at) - inv(math.acos(min(1.0, self.rb / radius)))


def _steps(radius: float, sweep: float) -> int:
    """Into how many straight pieces an arc is cut."""
    return max(1, math.ceil(abs(sweep) / (2 * math.acos(max(0.5, 1 - TOLERANCE / max(radius, TOLERANCE * 2))))))


def circle(radius: float, count: int = 0) -> np.ndarray:
    count = count or max(24, 4 * math.ceil(_steps(radius, 2 * math.pi) / 4))
    a = np.arange(count) * 2 * math.pi / count
    return np.c_[radius * np.cos(a), radius * np.sin(a)]


def _flank(s: Size, low: float, high: float) -> list[tuple[float, float]]:
    """The involute as (radius, angle), even in its rolling angle."""
    a, b = (math.sqrt(max(0.0, (q / s.rb) ** 2 - 1)) for q in (low, high))
    count = max(4, min(24, math.ceil((b - a) * math.sqrt(s.rb / (8 * TOLERANCE)))))
    return [(q := s.rb * math.hypot(1, t), s.spread(q)) for t in np.linspace(a, b, count + 1)]


def _outer(s: Size) -> list[tuple[float, float]]:
    """One side of a tooth from the middle of the gap to the tip: (radius, angle from the middle of the tooth)."""
    sin, cos, tan = math.sin(s.at), math.cos(s.at), math.tan(s.at)
    shift = s.x * s.m
    deep = (s.ha + s.c) * s.m
    edge = s.half - shift * tan                               # the cutter's flank on its own middle line
    room = (s.p / 2 - edge - deep * tan) * cos / (1 - sin)        # the largest rounding that fits on the cutter's tip
    if room <= 0:
        raise ValueError("the gap between the teeth comes to a point: a smaller pressure angle or head")
    round_ = min(s.fillet * s.m, room * 0.999, (deep - shift) * 0.9)
    round_ = max(round_, 0.02 * s.m)
    vc = shift - deep + round_
    uc = edge + (shift - vc) * tan + round_ / cos
    if vc >= 0:
        raise ValueError("too much profile shift")
    foot = []
    for t in np.linspace(0, math.pi / 2 - s.at, 15):
        roll = vc * math.tan(t) - uc
        pu, pv = vc * math.tan(t) - round_ * math.sin(t), vc - round_ * math.cos(t)
        foot.append((math.hypot(pu, s.r + pv), math.atan2(pu, s.r + pv) - roll / s.r))
    contact = -(vc - round_ * sin) / sin                          # along the line of action to the end of the cutter's flank
    if contact <= s.r * sin + 1e-9:
        s.start = foot[-1][0]
    else:                                                       # undercut: the rounding cuts into the involute
        s.undercut = True
        radii, angles = np.array(foot).T
        q = np.linspace(s.rb, max(radii[-1], s.rb * 1.000001), 400)
        over = np.interp(q, radii, angles) - np.array([s.spread(v) for v in q])
        at = int(np.argmax(over >= 0)) if (over >= 0).any() else len(q) - 1
        s.start = min(float(q[at]), s.ra * 0.995)
        foot = [f for f in foot if f[0] < s.start]
        foot.append((s.start, s.spread(s.start)))
    if s.start >= s.ra:
        raise ValueError("there is nothing left of the flanks: more teeth, or profile shift")
    return foot[:-1] + _flank(s, s.start, s.ra)


def gear(s: Size) -> np.ndarray:
    """The outline of an outer gear, a tooth at the angle 0: (n, 2), to the left."""
    side = _outer(s)
    gap = math.pi / s.z
    root = side[0][1]
    rows = []                                               # one tooth from the middle of the gap before it to the next
    if gap - root > 1e-6:
        n = _steps(s.rf, gap - root)
        rows += [(s.rf, -gap + (gap - root) * k / n) for k in range(n)]
    rows += [(r, -a) for r, a in side]
    tip = side[-1][1]
    n = _steps(s.ra, 2 * tip)
    rows += [(s.ra, -tip + 2 * tip * k / n) for k in range(1, n)]
    rows += [(r, a) for r, a in reversed(side)]
    if gap - root > 1e-6:
        n = _steps(s.rf, gap - root)
        rows += [(s.rf, root + (gap - root) * k / n) for k in range(1, n)]
    return _around(rows, s.z)


def _around(rows: list[tuple[float, float]], z: float) -> np.ndarray:
    r, a = np.array(rows).T
    return np.concatenate([np.c_[r * np.cos(a + t), r * np.sin(a + t)] for t in np.arange(round(z)) * 2 * math.pi / z])


def tooth(s: Size) -> np.ndarray:
    """One tooth as (radius, angle), from the middle of one gap to that of the next, also for a number of teeth that is not whole (bevel gears)."""
    side, gap = _outer(s), math.pi / s.z
    root, tip = side[0][1], side[-1][1]
    n, k = _steps(s.rf, max(gap - root, 0)), _steps(s.ra, 2 * tip)
    rows = [(s.rf, -gap + (gap - root) * q / n) for q in range(n)] if gap - root > 1e-6 else []
    rows += [(r, -a) for r, a in side] + [(s.ra, -tip + 2 * tip * q / k) for q in range(1, k)] + [(r, a) for r, a in reversed(side)]
    rows += [(s.rf, root + (gap - root) * q / n) for q in range(1, n)] if gap - root > 1e-6 else []
    return np.array(rows)


def ring(s: Size) -> np.ndarray:
    """The opening of a ring gear, one of its teeth at the angle 0. Its corners at the root are rounded."""
    gap = math.pi / s.z
    low = max(s.ra, s.rb)
    s.start = low
    side = ([(s.ra, s.spread(s.rb))] if s.ra < s.rb - 1e-9 else []) + _flank(s, low, s.rf)
    deep = side[-1][1]
    if deep <= 0.02 * gap:
        raise ValueError("the gaps of the ring come to a point: less profile shift")
    if side[0][1] >= gap * 0.98:
        raise ValueError("the teeth of the ring come to a point: less head or profile shift")
    # the rounding in the corner between the flank and the root circle, tangent to both
    round_ = min(s.fillet * s.m, 0.45 * s.rf * deep)
    corner = _corner(s, side, round_)
    side = corner if corner else side
    deep = side[-1][1]
    n, k = _steps(s.ra, 2 * (gap - side[0][1])), _steps(s.rf, 2 * deep)
    rows = [(r, -a) for r, a in side] + [(s.rf, -deep + 2 * deep * q / k) for q in range(1, k)] + [(r, a) for r, a in reversed(side)]
    last, tip = side[0][1], 2 * (gap - side[0][1])
    rows += [(s.ra, last + tip * q / n) for q in range(1, n)]
    points = _around(rows, s.z)
    c, d = math.cos(gap), math.sin(gap)
    return points @ np.array([[c, d], [-d, c]])


def _corner(s: Size, side: list[tuple[float, float]], r: float) -> list[tuple[float, float]] | None:
    """The side of a gap with a rounding of radius r at its end, or None if it does not fit."""
    if r < 0.01:
        return None
    a = np.array([[q * math.cos(t), q * math.sin(t)] for q, t in _flank(s, side[0][0] if side[0][0] >= s.rb else s.rb, s.rf)])
    fine = np.array([[q * math.cos(t), q * math.sin(t)] for q in np.linspace(a[0] @ a[0] and math.hypot(*a[0]), s.rf, 400) for t in (s.spread(q),)])
    way = np.gradient(fine, axis=0)
    way /= np.linalg.norm(way, axis=1)[:, None]
    middle = fine + r * np.c_[way[:, 1], -way[:, 0]]                 # into the gap
    far = np.hypot(*middle.T) - (s.rf - r)
    at = np.flatnonzero((far[:-1] < 0) & (far[1:] >= 0))
    if not len(at) or at[0] < 20:
        return None
    k = at[0]
    c = middle[k]
    if c[1] < 0:
        return None
    first, last = math.atan2(*(fine[k] - c)[::-1]), math.atan2(c[1], c[0])
    turn = (last - first + math.pi) % (2 * math.pi) - math.pi
    n = max(3, _steps(r, turn))
    arc = [c + r * np.array([math.cos(first + turn * q / n), math.sin(first + turn * q / n)]) for q in range(n + 1)]
    start = math.hypot(*fine[k])
    head = [q for q in side if q[0] < start - 1e-6]
    return head + [(math.hypot(*q), math.atan2(q[1], q[0])) for q in arc[:-1]] + [(s.rf, last)]


def rack(m: float, count: int, alpha: float, beta: float, ha: float, c: float, fillet: float, play: float) -> tuple[np.ndarray, float]:
    """The toothed edge of a rack from right to left, its pitch line at y = 0, a tooth (or a gap) at x = 0 by the count: (points, pitch)."""
    mt, at = m / math.cos(math.radians(beta)), math.atan(math.tan(math.radians(alpha)) / math.cos(math.radians(beta)))
    p, tan = math.pi * mt, math.tan(at)
    half = p / 4 - play / 2 / math.cos(math.radians(beta))
    top, low = ha * m, -(ha + c) * m
    if half - top * tan <= 0.02 * m:
        raise ValueError("the teeth of the rack come to a point: a smaller pressure angle or head")
    room = p / 2 - (half - low * tan)
    if room <= 0:
        raise ValueError("the gaps of the rack come to a point: a smaller pressure angle or head")
    r = min(fillet * m, room / math.tan((math.pi / 2 - at) / 2) * 0.98)
    cut = r * math.tan((math.pi / 2 - at) / 2)
    foot = half - low * tan
    # the rounding at the root, its middle above the root line
    cx, cy = foot + cut, low + r
    turn = np.linspace(-math.pi / 2, -math.pi + at, 7)
    right = [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in turn] if r > 0.005 else [(foot, low)]
    one = np.array([*right, (half - top * tan, top)])
    one = np.concatenate([one, one[::-1] * [-1, 1]])
    middle = np.arange(count) - (count - 1) / 2
    return np.concatenate([one + [q * p, 0] for q in middle[::-1]]), p


# -- two of them together --------------------------------------------------------------------------------------------------------------

def pair(a: Size, b: Size) -> dict[str, Any]:
    """How two gears run: distance, pressure angle there, contact ratio. ``b`` may be a ring around ``a``."""
    if abs(a.m - b.m) > 1e-9 or abs(a.alpha - b.alpha) > 1e-9 or abs(abs(a.beta) - abs(b.beta)) > 1e-9:
        raise ValueError("gears that run together need the same module, pressure angle and helix angle")
    tan = math.tan(math.radians(a.alpha))
    sign = -1 if b.inner else 1
    teeth = b.z + sign * a.z
    if b.inner and teeth <= 0:
        raise ValueError("the ring needs more teeth than the gear inside it")
    working = inv(a.at) + 2 * (b.x + sign * a.x) / teeth * tan
    if working <= 0:
        raise ValueError("these profile shifts do not go together")
    aw = uninv(working)
    far = a.mt * teeth / 2 * math.cos(a.at) / math.cos(aw)
    base = math.pi * a.mt * math.cos(a.at)
    la, lb = (math.sqrt(max(0.0, q.ra ** 2 - q.rb ** 2)) for q in (a, b))
    path = la + lb - far * math.sin(aw) if not b.inner else la - lb + far * math.sin(aw)
    return {"distance": far, "angle": math.degrees(aw), "contact": path / base, "rw": [a.rb / math.cos(aw), b.rb / math.cos(aw)]}


def trimmed(a: Size, b: Size) -> float:
    """How far the teeth of the ring ``b`` may reach in, so that they never touch the gear ``a`` below its involute."""
    q = pair(a, b)
    return math.sqrt(b.rb ** 2 + (q["distance"] * math.sin(math.radians(q["angle"])) + math.sqrt(max(0.0, a.start ** 2 - a.rb ** 2))) ** 2)


def shift_for(total: float, distance: float, mt: float, at: float, alpha: float) -> float:
    """The sum (for a ring the difference) of the profile shifts that brings gears with this sum (difference) of teeth to a distance."""
    cos = mt * total / 2 * math.cos(at) / distance
    if cos >= 1:
        raise ValueError("these gears cannot come so close together")
    return (inv(math.acos(cos)) - inv(at)) * total / 2 / math.tan(math.radians(alpha))
