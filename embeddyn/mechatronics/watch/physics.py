"""How a watch goes: the mainspring's torque, the energy of each beat, and amplitude and rate of the balance.

The balance turns to and fro under its hairspring, and everything else is small beside that spring. So amplitude and rate follow from averages over one turn to and fro
(``steady``). ``motion`` solves the same equation step by step without that shortcut; the tests hold one against the other. SI units inside (N·m, kg·m², rad)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.optimize import brentq
from scipy.special import j1

G = 9.80665
DAY = 86400.0
#: how the watch lies: (shown as, the staff stands upright, where down is, seen from above, in degrees: the crown is at 0°)
POSITIONS = {"du": ("Dial up", True, 0), "dd": ("Dial down", True, 0), "cu": ("Crown up", False, 180), "cd": ("Crown down", False, 0), "cl": ("Crown left", False, 270), "cr": ("Crown right", False, 90)}


@dataclass(frozen=True)
class Balance:
    """All that acts on the balance in one state of the watch. ``beats``: for each of the two beats (angle of unlocking, energy it takes, angles of the impulse, its energy),
    the angles from where the lift begins, in the direction of travel."""
    inertia: float
    stiffness: float
    air: float                                                 # torque for 1 rad/s
    rub: float                                                 # torque of the pivots
    beats: tuple[tuple[float, float, float, float, float], ...]
    lift: float
    kick: float = 0.0                                         # share of the balance's inertia that the lever adds when it is set in motion
    off: float = 0.0                                          # the middle of the lift from where the balance rests (beat error)
    poise: float = 0.0                                        # torque of an unbalance that lies to the side
    poise_at: float = 0.0                                     # its angle from straight below, with the balance at rest
    play: float = 0.0                                         # the hairspring is free between the regulator's pins for this angle to each side
    softer: float = 0.0                                       # and its stiffness is less by this share meanwhile

    @property
    def w0(self) -> float:
        return math.sqrt(self.stiffness / self.inertia)

    def stages(self) -> list[tuple[int, float, float, float]]:
        """(direction, from, to, torque in this direction), angles in the direction of travel."""
        rows = []
        for way, (u, eu, i0, i1, ei) in zip((-1, 1), self.beats):
            x0 = -self.lift / 2 + way * self.off
            rows += [(way, x0, x0 + u, -eu / u if u > 0 else 0.0), (way, x0 + i0, x0 + i1, ei / (i1 - i0))]
        return rows


def _reach(b: Balance) -> float:
    """The least amplitude at which the pin leaves the fork on both sides."""
    return b.lift / 2 + abs(b.off) + 1e-9


def surplus(b: Balance, a: float) -> float:
    """Energy won in one turn to and fro at the amplitude ``a`` (rad), J."""
    won = sum(ei - eu for _, eu, _, _, ei in b.beats) - math.pi * b.air * b.w0 * a * a - 4 * b.rub * a
    for way in (-1, 1):
        x0 = -b.lift / 2 + way * b.off
        won -= b.kick * b.inertia * b.w0 ** 2 * max(0.0, a * a - x0 * x0)          # a push on the slow lever takes twice what the lever then has
    return won


def amplitude(b: Balance) -> float | None:
    """The amplitude at which the watch goes on by itself, rad. None: it stops."""
    low, high = _reach(b), 4 * math.pi
    spots = np.linspace(low, high, 60)
    rest = [surplus(b, a) for a in spots]
    if rest[-1] > 0:
        return float(high)                                         # driven far too hard: it would swing over two turns, and really knocks long before
    for k in range(len(spots) - 1, 0, -1):
        if rest[k] <= 0 < rest[k - 1]:
            return float(brentq(lambda a: surplus(b, a), spots[k - 1], spots[k], xtol=1e-12))
    return None


def shift(b: Balance, a: float) -> dict[str, float]:
    """What each thing does to the rate at the amplitude ``a``, s/day."""
    k = -DAY / (2 * math.pi * a * b.stiffness)
    cos = lambda x: math.sqrt(max(0.0, 1 - (x / a) ** 2))                          # noqa: E731
    lever = k * sum(torque * (cos(x0) - cos(x1)) for _, x0, x1, torque in b.stages())
    for way in (-1, 1):
        x0 = -b.lift / 2 + way * b.off
        lever += k * -b.kick * b.inertia * b.w0 ** 2 * a * cos(x0) * x0 / a
    poise = k * -b.poise * math.cos(b.poise_at) * 2 * math.pi * float(j1(a))
    pins = 0.0
    if b.play and b.softer:
        g, s = min(b.play, a), b.softer * b.stiffness
        p = math.asin(g / a)
        pins = k * s * 4 * (a * (p / 2 - math.sin(2 * p) / 4) + g * math.cos(p))
    damped = -DAY * (b.air / (2 * b.inertia * b.w0)) ** 2 / 2
    return {"lever": lever, "poise": poise, "pins": pins, "air": damped}


def steady(b: Balance, nominal: float) -> dict[str, Any]:
    """Amplitude (rad), rate (s/day against the beat ``nominal``, Hz) and beat error (ms: half the difference of the two beats)."""
    a = amplitude(b)
    if a is None:
        return {"amplitude": None, "rate": None, "error": None, "parts": {}, "power": 0.0, "q": 0.0}
    rows = shift(b, a)
    w = b.w0 * (1 + sum(rows.values()) / DAY)
    lost = sum(ei - eu for _, eu, _, _, ei in b.beats)
    return {"amplitude": a, "rate": (w / (2 * math.pi * nominal) - 1) * DAY, "error": 2e3 * math.asin(min(1.0, abs(b.off) / a)) / w, "parts": rows,
            "power": lost * w / (2 * math.pi), "q": math.pi * b.stiffness * a * a / lost if lost > 0 else 0.0}


def settle(b: Balance, a0: float, seconds: float, steps: int = 240) -> list[tuple[float, float]]:
    """(time, amplitude) after the watch was set going with the amplitude ``a0``."""
    rows, a, dt = [(0.0, a0)], a0, seconds / steps
    for k in range(steps):
        for _ in range(4):
            if a > 0:
                won = surplus(b, a) if a > _reach(b) else -math.pi * b.air * b.w0 * a * a - 4 * b.rub * a
                a = max(0.0, a + dt / 4 * won * b.w0 / (2 * math.pi) / (b.stiffness * max(a, 0.05)))
        rows.append(((k + 1) * dt, a))
    return rows


def motion(b: Balance, a0: float, turns: int = 1, points: int = 0) -> dict[str, Any]:
    """Solves the balance's equation from its left end on, piece by piece between the angles where a torque changes.

    {"ends": [(time, amplitude)] at each left end, "rows": [(time, angle)], "marks": times at which the pin meets the fork and at which the impulse ends}"""
    from scipy.integrate import solve_ivp
    t, x, ends, rows, marks = 0.0, -a0, [(0.0, a0)], [], []
    stages = b.stages()
    for beat in range(2 * turns):
        way = 1 if beat % 2 == 0 else -1
        here = [(x0, x1, q) for w, x0, x1, q in stages if w == way]
        enters, leaves = round(here[0][0], 10), round(here[-1][1], 10)
        cuts = sorted({round(v, 10) for v in (*(v for s in here for v in s[:2]), *((-b.play, b.play) if b.play else ()))})
        v = 0.0
        x *= way                                               # all in the direction of travel
        for stop in [*[c for c in cuts if c > x + 1e-12], None]:
            mid = (x + (stop if stop is not None else max(x, 0) + 9)) / 2
            push = sum(q for x0, x1, q in here if x0 < mid < x1) if stop is not None else 0.0
            inside = abs(mid) < b.play and stop is not None

            def f(_: float, s: np.ndarray) -> list[float]:
                spring = b.stiffness * s[0] - (b.softer * b.stiffness * (s[0] if inside else math.copysign(b.play, s[0])) if b.play else 0.0)
                return [s[1], (push - spring - b.air * s[1] - b.rub - b.poise * way * math.sin(way * s[0] + b.poise_at) + b.poise * way * math.sin(b.poise_at)) / b.inertia]
            reach = (lambda _, s: s[1]) if stop is None else (lambda _, s, stop=stop: s[0] - stop)          # noqa: E731
            reach.terminal, reach.direction = True, -1 if stop is None else 1
            found = solve_ivp(f, (t, t + 4 * math.pi / b.w0), [x, v], method="DOP853", rtol=1e-11, atol=1e-13, events=reach, first_step=1e-3 / b.w0 if v == 0 else None, dense_output=bool(points))
            if not found.t_events[0].size:
                raise ValueError("the balance stops within the lift")
            if points:
                span = np.linspace(t, found.t[-1], max(2, int(points * (found.t[-1] - t) * b.w0 / math.pi)))
                rows += [(float(q), float(way * y)) for q, y in zip(span, found.sol(span)[0])]
            t, x, v = float(found.t[-1]), float(found.y[0, -1]), float(found.y[1, -1])
            if stop == enters:
                v *= 1 - b.kick
                marks.append((t, "pin"))
            elif stop == leaves:
                marks.append((t, "drop"))
        x *= way
        if way < 0:
            ends.append((t, -x))
    return {"ends": ends, "rows": rows, "marks": marks}


def exact(b: Balance, nominal: float) -> dict[str, float]:
    """Amplitude and rate without the shortcut of averages: looks for the swing that comes back to where it began."""
    a = amplitude(b)
    if a is None:
        raise ValueError("the watch stops")
    step = lambda q: motion(b, q)["ends"][1]                                          # noqa: E731
    p, q = a, a * 1.002
    fp = step(p)[1] - p
    for _ in range(7):
        fq = step(q)[1] - q
        if abs(fq) < 1e-12 or fq == fp:
            break
        p, q, fp = q, q - fq * (q - p) / (fq - fp), fq
    return {"amplitude": q, "rate": (1 / (step(q)[0] * nominal) - 1) * DAY}


# -- the mainspring ----------------------------------------------------------------------------------------------------------------------------

def mainspring(wide: float, thick: float, long: float, arbor: float, barrel: float, stiff: float, strong: float, loss: float) -> dict[str, Any]:
    """A flat spring in its barrel (mm, GPa, MPa). ``turns`` it gives from fully wound on, ``torque(left)`` in N·mm with so many turns left.

    At the first winding the steel sets where it is bent beyond its strength; afterwards it is strained up to that strength when it is fully wound, and straight beyond it."""
    area = long * thick / math.pi
    if barrel ** 2 - area <= (arbor + thick) ** 2:
        raise ValueError("the mainspring is too long or too thick for this barrel")
    down = (barrel - math.sqrt(barrel ** 2 - area)) / thick
    wound = (math.sqrt(arbor ** 2 + area) - arbor) / thick
    turns = wound - down
    if turns < 0.5:
        raise ValueError("the mainspring has no room to unwind in this barrel")
    rate = stiff * 1e3 * wide * thick ** 3 / 12 / long * 2 * math.pi                     # N·mm for each turn
    most = strong * wide * thick ** 2 / 6
    free = max(0.0, wound - most / rate)
    return {"turns": turns, "wound": wound, "down": down, "rate": rate, "free": free, "fill": area / (barrel ** 2 - arbor ** 2), "stress": min(strong, 6 * rate * wound / (wide * thick ** 2)),
            "torque": lambda left: max(0.0, (1 - loss) * rate * (down + left - free)), "energy": (1 - loss) * rate * turns * ((down + wound) / 2 - free) * 2 * math.pi * 1e-3}


__all__ = ["Balance", "DAY", "G", "POSITIONS", "amplitude", "exact", "mainspring", "motion", "settle", "shift", "steady", "surplus"]
