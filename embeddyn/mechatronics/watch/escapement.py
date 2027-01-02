"""The Swiss lever escapement in the plane: escape wheel, pallet stones and lever, and what they do to each other.

The escape wheel stands at (0, 0) and turns clockwise, the lever turns about (0, far), the balance stands beyond it on the same line. ``Lever.table`` finds the
wheel's angle at every angle of the lever from the shapes themselves: the wheel turns until a tooth touches a stone. Lock, recoil, impulse and drop follow from that."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon

RAD = math.pi / 180


@dataclass(frozen=True)
class Lever:
    """Angles in degrees: ``lift`` of the balance; of the lever: ``impulse``, ``lock`` (the first one) and ``run`` to the banking."""
    teeth: int = 20
    r: float = 2.2                                             # of the locking corners
    lift: float = 52.0
    impulse: float = 8.5
    lock: float = 1.5
    run: float = 0.5
    draw: float = 13.0
    drop: float = 1.2                                          # of the wheel, after each impulse
    tooth: float = 0.36                                        # of half a tooth pitch: how wide the tip of a tooth is
    share: float = 0.35                                        # of the impulse: given by the tip of the tooth
    pin: float = 0.55                                          # radius of the impulse pin's circle
    made: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)

    def __post_init__(self) -> None:
        half = 180 / self.teeth
        if half * (1 - self.tooth) - self.drop < 0.25 * half:
            raise ValueError("the drop and the tips of the teeth leave no width for the pallet stones")
        over = 2.5 if self.teeth <= 17 else 3.5
        h = over * 180 / self.teeth * RAD                      # half the angle that the two stones span
        swing = (self.impulse + self.lock + 2 * self.run) * RAD / 2
        beta = self.lift * RAD / 2
        long = self.pin * math.sin(beta) / math.sin(swing)
        self.made.update(h=h, over=over, far=self.r / math.cos(h), arm=self.r * math.tan(h), swing=swing, beta=beta, long=long, to_balance=long * math.cos(swing) + self.pin * math.cos(beta),
                         stone=(half * (1 - self.tooth) - self.drop) * RAD * self.r, tip=half * self.tooth * RAD)

    # -- shapes ------------------------------------------------------------------------------------------------------------------------------
    def wheel(self) -> np.ndarray:
        """The escape wheel with club teeth. The locking corner of one tooth is at the angle 0; the teeth lean clockwise, the way they turn."""
        m = self.made
        rise = self.share * self.impulse * RAD * m["arm"]
        pitch, rows = 2 * math.pi / self.teeth, []
        deep = self.r * (1 - min(0.3, 4.2 / self.teeth))
        under = 24 * RAD                                        # the front is cut back, so that only its corner touches the stone
        for k in range(self.teeth):
            a = -k * pitch
            front = np.array([self.r, 0]) + 0.3 * (self.r - deep) * np.array([-1, math.tan(under)])
            neck = np.array([deep, 0]) + np.array([0, (self.r - deep) * math.tan(under) * 0.8])
            heel = (self.r + rise) * np.array([math.cos(m["tip"]), math.sin(m["tip"])])
            back = (self.r - 0.28 * (self.r - deep)) * np.array([math.cos(m["tip"] * 1.05), math.sin(m["tip"] * 1.05)])
            foot = deep * np.array([math.cos(pitch * 0.62), math.sin(pitch * 0.62)])
            end = deep * np.array([math.cos(pitch * 0.85), math.sin(pitch * 0.85)])
            c, s = math.cos(a), math.sin(a)
            rows.append(np.array([neck, front, [self.r, 0], heel, back, foot, end]) @ np.array([[c, s], [-s, c]]))
        return np.concatenate(rows[::-1])

    def stones(self) -> tuple[Polygon, Polygon]:
        """(entry, exit) where they are when the lever stands in its middle."""
        m, out = self.made, []
        for side in (-1, 1):                                    # the entry stone at the left, the exit stone at the right
            # the stone is drawn where its locking corner leaves the wheel's circle: the lever has still the impulse before it
            to = np.array([side * math.sin(m["h"]), math.cos(m["h"])]) * self.r                       # where arm and circle touch
            p = np.array([0, m["far"]])
            along = (to - p) / np.linalg.norm(to - p)           # away from the lever's axis
            up = to / self.r                                    # out of the wheel
            outer, inner = m["arm"] + m["stone"] / 2, m["arm"] - m["stone"] / 2
            lock, let = (outer, inner) if side < 0 else (inner, outer)
            # a corner at this distance from the axis lies on the wheel's circle when it is turned by this much
            low = lambda d: (m["far"] * m["far"] + d * d - self.r ** 2) / (2 * m["far"] * d)                # noqa: E731
            at = lambda d, turn: p + d * np.array([side * math.sin(math.acos(low(d)) - turn), -math.cos(math.acos(low(d)) - turn)])     # noqa: E731
            a = at(lock, 0)
            b = at(let, (1 - self.share) * self.impulse * RAD)        # deeper in the wheel, by what the stone gives of the impulse
            tilt = self.draw * RAD * (1 if side < 0 else 1)
            way = up * math.cos(tilt) - (along if side < 0 else -along) * -math.sin(tilt) * (-1)
            tall = 0.62 * m["arm"]
            body = Polygon([a, b, b + way * tall, a + way * tall])
            turn = (m["swing"] - (self.lock + self.run) * RAD)        # from here to the middle
            out.append(affinity.rotate(body, side * turn, origin=tuple(p), use_radians=True))
        return out[0], out[1]

    def lever(self) -> Any:
        """The body of the lever between the stones and the fork, in its middle position, without the stones."""
        m, p = self.made, np.array([0, self.made["far"]])
        entry, exit_ = self.stones()
        thick = 0.16 * m["arm"] + 0.12
        ends = [np.array(s.exterior.coords)[2:4].mean(0) for s in (entry, exit_)]
        arms = LineString([ends[0], p + [0, 0.05], ends[1]]).buffer(thick, join_style="round")
        arms = arms.union(shapely.union_all([s.buffer(0.1, join_style="mitre") for s in (self._upper(entry), self._upper(exit_))]))
        root = m["long"] - 0.55 * self.pin - 0.18
        bar = Polygon([(-0.16, p[1]), (0.16, p[1]), (0.1, p[1] + root), (-0.1, p[1] + root)])
        wide = self.slot / 2
        horn = m["long"] + 0.12 * self.pin
        fork = Polygon([(-0.1, root - 0.15), (0.1, root - 0.15), (wide + 0.28, m["long"] - 0.35 * self.pin), (wide + 0.3, horn), (-wide - 0.3, horn), (-wide - 0.28, m["long"] - 0.35 * self.pin)])
        notch = Polygon([(-wide, root + 0.02), (wide, root + 0.02), (wide, horn + 1), (-wide, horn + 1)])
        swept = Point(0, m["to_balance"]).buffer(m["to_balance"] - m["long"] * math.cos(m["swing"]) + 0.0, 64)
        fork = shapely.difference(fork, shapely.union_all([notch, swept.intersection(Point(0, m["to_balance"]).buffer(self.pin * 1.0 - 0.02, 64))]))
        shape = shapely.union_all([arms, Point(*p).buffer(0.36, 32), bar, affinity.translate(fork, 0, p[1])])
        # the stones sit in the lever; below them it keeps clear of the wheel
        keep = Point(0, 0).buffer(self.r * 1.10 + self.share * self.impulse * RAD * m["arm"], 64)
        shape = shapely.difference(shape, shapely.union_all([keep, entry, exit_]))
        return max(shapely.get_parts(shape), key=lambda g: g.area)

    @staticmethod
    def _upper(stone: Polygon) -> Any:
        q = np.array(stone.exterior.coords)[:4]
        return Polygon([q[0] * 0.55 + q[3] * 0.45, q[1] * 0.55 + q[2] * 0.45, q[2], q[3]])

    @property
    def slot(self) -> float:
        return 0.36 * self.pin

    def jewel(self) -> Polygon:
        """The impulse pin, for a balance at (0, 0) in its middle position, with the lever below: a D that fits into the fork."""
        d = self.slot * 0.94
        round_ = Point(0, -self.pin).buffer(d / 2, 24)
        return round_.intersection(Polygon([(-1, -self.pin - d * 0.26), (1, -self.pin - d * 0.26), (1, 1), (-1, 1)]))

    # -- what they do ------------------------------------------------------------------------------------------------------------------------
    def table(self) -> list[dict[str, Any]]:
        """The two beats: the exit stone gives the first impulse (the lever's angle grows), the entry stone the second."""
        return _table(self)

    def of_balance(self, theta: Any) -> Any:
        """The lever's angle while the balance stands at ``theta`` from its middle, within the lift: it turns the other way."""
        m = self.made
        t = np.clip(theta, -m["beta"], m["beta"])
        return -np.arctan2(self.pin * np.sin(t), m["to_balance"] - self.pin * np.cos(t))


@lru_cache(maxsize=64)
def _table(lever: Lever) -> list[dict[str, Any]]:
    """For each beat ``lever`` and ``wheel``: angles; the wheel's is how far it has turned on its way since the beat before it ended.
    ``unlocked``, ``off``: where the impulse begins and ends."""
    m = lever.made
    far, a = m["far"], m["swing"]
    pitch = 2 * math.pi / lever.teeth
    near = lever.stones()
    points = np.r_[w := lever.wheel(), w[:1]]
    spots = np.linspace(-a, a, 89)

    def free(phi: float, turn: float) -> bool:
        c, s = math.cos(-turn), math.sin(-turn)
        here = shapely.polygons(points @ np.array([[c, s], [-s, c]]))
        return not any(here.intersection(stone).area > 1e-7 for stone in turned[phi])

    turned = {phi: [affinity.rotate(s, phi, origin=(0, far), use_radians=True) for s in near] for phi in spots}
    fine = pitch / 360
    at = next((v for v in np.arange(0, pitch, fine) if free(spots[0], v)), None)
    if at is None:
        raise ValueError("the pallet stones do not go between the teeth of the escape wheel")

    def follow(phi: float, at: float) -> float:
        """The wheel turns on from ``at`` until it is held; where a stone presses it back (recoil), it gives way."""
        if not free(phi, at):
            back = next((d for d in np.arange(fine / 8, pitch / 8, fine / 8) if free(phi, at - d)), None)
            if back is None:
                raise ValueError("the pallet stones and the teeth of the escape wheel jam: change impulse, lock or drop")
            low, high = at - back, at - back + fine / 8
        else:
            n = next((n for n in range(400) if not free(phi, at + fine * (n + 1))), None)
            if n is None:
                raise ValueError("no stone holds the escape wheel: give it more lock")
            low, high = at + fine * n, at + fine * (n + 1)
        for _ in range(9):
            mid = (low + high) / 2
            low, high = (mid, high) if free(phi, mid) else (low, mid)
        return low
    at, made = follow(spots[0], at), []
    for way in (spots, spots[::-1]):
        start, turn = at, []
        for phi in way:
            at = follow(phi, at)
            turn.append(at - start)
        turn = np.array(turn)
        jump = int(np.argmax(np.diff(turn)))                     # the drop: the wheel falls on the other stone
        low = int(np.argmin(turn[:jump + 1]))
        made.append({"lever": way, "wheel": turn, "start": start, "recoil": float(-turn.min()), "unlocked": float(way[low]), "off": float(way[jump]), "impulse": float(turn[jump] - turn[low]),
                     "drop": float(turn[jump + 1] - turn[jump]), "whole": float(turn[-1]), "jump": jump})
        if made[-1]["impulse"] < 0.3 * pitch / 2:
            raise ValueError("the stones give almost no impulse: the teeth fall from one stone to the other. Change impulse, lock or drop")
    return made


__all__ = ["Lever", "RAD"]
