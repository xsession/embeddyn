"""Where the chips of a cut fly, where they stay, and what they clog: from foam to iron.

It belongs to a block with a ``material`` (solidwork.py, cutheat.py). A cut makes chips as thick, long and wide as its feed, its way round the
tool and its depth make them, or as short as the material breaks. Some ten thousand parcels stand for all of them; each has the volume of many.

* **They leave** with the speed of the cutting edge, along its way where it comes out, and a little up the flute.
* **They fly** with their weight and the drag of the air on a tumbling flake: iron goes for metres, foam stops after some centimetres and floats.
  A jet of air blows them, a suction hose draws them, liquid that runs over the part washes them along.
* **They hit** the part as it is at that moment, what holds it, the table and the pan; bounce, slide, and stay where it is not steep. Static
  electricity holds light plastic dust on any wall, liquid holds small chips of anything. Loose chips take more room than the solid did: a pocket
  fills up, and what does not fit any more rolls down at 45 degrees or lies on top.
* **The tool** that comes to them cuts them again and throws them on.

Five things can clog, and ``report`` looks at each: the flutes of the tool, pockets and bores of the part, the edge (what melts or welds on it),
the sieve, pump and nozzle of the coolant, and the air and the guides of the machine.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

# How it breaks: name; mm that a chip is long at most; loose volume / solid volume; Pa that hold it on a wall when dry; share of the melting point from
# which it smears on the edge. Loose volumes: iron and aluminium from tables of loose chips, the others are estimates.
FORMS = {
    "foam": ("dust and beads", 0.6, 3.0, 2.0, 0.85), "pom": ("ribbons", 25.0, 12.0, 0.5, 0.90), "aluminium": ("curls", 8.0, 8.0, 0.0, 0.75),
    "brass": ("needles", 2.0, 3.0, 0.0, 1.0), "iron": ("crumbs and dust", 1.0, 2.8, 0.0, 1.0), "steel": ("curls", 10.0, 8.0, 0.0, 0.80),
    "stainless": ("long curls", 15.0, 12.0, 0.0, 0.65), "titanium": ("saw-toothed curls", 6.0, 8.0, 0.0, 0.60)}
TELLS = (("flute", "%"), ("piled", "mm3"), ("recut", "mm3"))
PARCELS, SHOWN = 120000, 6000                                    # at most for the whole block, and at most in the 3-D view
AIR, AIR_STICKY, DRAG = 1.2, 1.8e-5, 1.2                          # kg/m3, Pa s, of a tumbling flake
SPRING, RUBS, REPOSE = 0.3, 0.4, 45.0                            # part of the speed after a hit, friction, degrees
WETS = 30.0                                                      # Pa: how a film of liquid holds a chip
CORE, LIFT = 0.6, 0.10                                           # of a cutter's diameter; how much of the helix's rise the chips in it follow
FLOOR, REACH = 150.0, 500.0                                     # mm: the pan below the table's joint; farther than this is off the machine
TICK = 0.005                                                     # s


def shape_of(material: str, chip: float, inside: float, across: float, deep: float, straight_in: bool = False) -> dict[str, float]:
    """The chips of a cut: mm thick, long, wide, and ``size``, that of a sieve they still get through."""
    breaks = FORMS[material][1]
    long = breaks if straight_in else min(breaks, max(0.05, inside * across / 2))
    wide = min(breaks, max(0.05, across / 2 if straight_in else deep))
    thick = max(chip, 0.002) * (1.0 if material == "foam" else 2.0)        # the shear plane makes it twice as thick
    long, wide, thick = (max(v, 0.1) for v in (long, wide, thick)) if material == "foam" else (long, wide, thick)          # a cell of the foam
    return {"thick": thick, "long": long, "wide": wide, "size": max(min(long, wide), thick)}


def flutes(material: str, tool: dict[str, Any], removed: float, deep: float, spin: float, straight_in: bool = False) -> float:
    """How full the flutes are, 1 = packed. ``removed`` mm3/s. Beside a cut a flute empties once a turn; in a hole all has to climb out."""
    across, teeth, loose = tool["across"], tool.get("teeth") or 2, FORMS[material][2]
    room = math.pi / 4 * across ** 2 * (1 - CORE ** 2)                 # mm2 of all flutes
    turns = max(spin, 1.0) / 60
    if straight_in:
        rises = math.pi * across / math.tan(math.radians(30)) * turns * LIFT          # mm/s
        return removed * loose / (room * rises)
    return removed * loose / (turns * teeth) / (room / teeth * max(deep, 0.1))


def sinks(density: float, thick: float) -> float:
    """m/s at which a flake falls in still air."""
    a = AIR * DRAG / (4 * density * thick / 1000)
    b = 24 * AIR_STICKY / (4 * density * thick / 1000 * max(thick, 0.02) / 1000 * 5)
    return (-b + math.sqrt(b * b + 4 * a * 9.81)) / (2 * a)


def _box(points: np.ndarray, low: np.ndarray, high: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """mm outside of each box (below 0: inside) and the way out: [points, boxes], [points, boxes, 3]."""
    middle, half = (low + high) / 2, (high - low) / 2
    off = points[:, None] - middle
    q = np.abs(off) - half
    far = np.linalg.norm(np.maximum(q, 0), axis=2) + np.minimum(q.max(axis=2), 0)
    way = np.zeros_like(q)
    k = q.argmax(axis=2)[..., None]
    np.put_along_axis(way, k, np.where(np.take_along_axis(off, k, 2) < 0, -1.0, 1.0), 2)
    return far, way


class Chips:
    """All chips of a block of solidwork.py, which has a ``heat``. Places: mm; the room has y up."""

    def __init__(self, solid: Any) -> None:
        self.solid, self.heat = solid, solid.heat
        row = solid.row
        self.name = row["material"]
        self.density = self.heat.material["density"]
        self.form, self.breaks, self.loose, self.clings, self.smears = FORMS[self.name]
        block = float(np.prod(np.array(row["stock"][1]) - np.array(row["stock"][0])))
        self.each = max(block / PARCELS, 0.9 * self.heat.h ** 3 / self.loose)                                 # solid mm3 of a parcel: loose it fits in a cell
        self.boxes = np.array(row["around"], dtype=float).reshape(-1, 2, 3)
        self.clear()

    def clear(self) -> None:
        self.dice = np.random.default_rng(2)
        self.at, self.v = np.zeros((0, 3)), np.zeros((0, 3))         # in the room: mm, mm/s
        self.seat = np.zeros((0, 3))                                 # of those that lie: seen from the part, or from the table
        self.state = np.zeros(0, dtype=np.int8)                    # 0 flies, 1 lies on the part, 2 on what holds it or the table
        self.mass, self.size = np.zeros(0), np.zeros(0)            # kg/m2 of a flake, mm
        self.pile = np.zeros(self.heat.size)                         # loose mm3 in each cell of the heat's grid
        self.worst = np.zeros(self.heat.size)                       # the fullest that each was, as a share
        self.during, self.names = np.zeros(self.heat.size, dtype=np.int32), [""]                 # the operation in which that was, by its place in names
        self.cell = np.zeros(0, dtype=int)
        self.gone = {"pan": 0.0, "off the machine": 0.0, "sucked": 0.0}      # solid mm3
        self.made, self.again, self.due, self.wait, self.full = 0.0, 0.0, 0.0, 0.0, 0.0
        self.packed: dict[str, dict[str, Any]] = {}                 # by operation or tool: the fullest flutes, the hottest edge
        self.kinds = {"small": 0.0, "long": 0.0, "floats": 0.0}         # solid mm3 that go through a sieve of 1 mm, are longer than 5 mm, fall slower than 0.5 m/s
        self.shape: dict[str, float] = {"thick": 0.1, "long": 1.0, "wide": 1.0, "size": 1.0}
        self.thrown: list[Any] = []
        self.t: float | None = None
        self.held: tuple[int, np.ndarray] | None = None
        self.looked = 0.0

    # -- made
    def cut(self, removed: float, seconds: float, made: dict[str, float], deep: float, spin: float, number: int, middle: np.ndarray, straight_in: bool, name: str = "") -> None:
        """What cutheat.cut_of said of a cut of ``removed`` mm3 round ``middle`` (the part's axes)."""
        tool = self.solid.row["tools"][number]
        across = tool["across"]
        inside = 2 * math.pi if straight_in else math.acos(1 - 2 * min(made["across"], across) / across)
        heat = self.solid.heat
        self.shape = shape_of(self.name, made["chip"], inside, across, deep, straight_in)
        self.full = flutes(self.name, tool, removed / seconds, deep, spin, straight_in)
        for key, is_ in (("small", self.shape["size"] < 1), ("long", self.shape["long"] > 5), ("floats", sinks(self.density, self.shape["thick"]) < 0.5 and not (heat.wets and heat.pumps))):       # wet ones fall with the liquid
            self.kinds[key] += removed if is_ else 0.0
        key = name or tool["name"]
        was = self.packed.setdefault(key, {"flute": 0.0, "edge": 0.0, "at": [0.0] * 3, "hole": False, "sum": 0.0, "seconds": 0.0})
        was["sum"], was["seconds"] = was["sum"] + self.full * seconds, was["seconds"] + seconds
        if self.full > was["flute"]:
            was.update(flute=self.full, at=[round(float(v), 1) for v in middle], hole=straight_in)
        was["edge"] = max(was["edge"], made["edge"])
        self.made += removed
        self.due += removed / self.each
        many, self.due = int(self.due), self.due % 1
        if many:
            self.thrown.append((many, middle, inside, across, deep, made["speed"] * 1000 / 60, dict(self.shape)))

    def rests(self) -> None:
        self.full = 0.0

    def _throw(self, tip: np.ndarray, axis: np.ndarray) -> None:
        """New parcels at the edge, on the way that it goes there."""
        side = np.cross(axis, [1.0, 0, 0] if abs(axis[0]) < 0.9 else [0, 0, 1.0])
        side /= np.linalg.norm(side)
        other = np.cross(axis, side)
        for many, middle, _, across, deep, quick, shape in self.thrown:
            centre = self.turn @ middle + self.place - tip
            centre -= (centre @ axis) * axis
            lean = math.atan2(centre @ other, centre @ side) if np.linalg.norm(centre) > 0.05 * across else self.dice.random() * 2 * math.pi
            # somewhere on the side where it cuts; it turns clockwise, seen from above
            angle = lean - self.dice.random(many) * math.pi / 2
            out = np.cos(angle)[:, None] * side + np.sin(angle)[:, None] * other
            along = np.cross(out, axis)
            v = quick * (along + 0.25 * out + 0.3 * axis) * (0.6 + 0.4 * self.dice.random((many, 1))) + 0.1 * quick * self.dice.normal(size=(many, 3))
            spot = tip + out * (across / 2 + 0.3) + axis * (deep * self.dice.random((many, 1)))
            self._add(spot, v, shape)
        self.thrown.clear()

    def _add(self, at: np.ndarray, v: np.ndarray, shape: dict[str, float]) -> None:
        n = len(at)
        self.at, self.v, self.seat = np.concatenate([self.at, at]), np.concatenate([self.v, v]), np.concatenate([self.seat, np.zeros((n, 3))])
        self.state, self.cell = np.concatenate([self.state, np.zeros(n, dtype=np.int8)]), np.concatenate([self.cell, np.full(n, -1)])
        self.mass = np.concatenate([self.mass, np.full(n, self.density * shape["thick"] / 1000)])
        self.size = np.concatenate([self.size, np.full(n, shape["size"])])

    # -- time
    def go(self, t: float, clamping: int, turn: np.ndarray, at: np.ndarray, room: tuple[np.ndarray, np.ndarray], nozzle: np.ndarray, tip: np.ndarray, axis: np.ndarray, spin: float, number: int) -> None:
        """Up to ``t``; as Heat.go, with the table (``room``), the tool's axis away from its tip, and what it does."""
        if self.t is None:
            self.t = t
        if t - self.t < TICK - 1e-9:
            return
        step, self.t = min(t - self.t, 1.0), t
        self.turn, self.place, self.room, self.nozzle, self.tip = turn, at, room, nozzle, tip
        down = turn.T @ np.array([0, -1.0, 0])
        moved = self.held is None or self.held[0] != clamping or float(self.held[1] @ down) < 0.985
        if moved:
            self.held = (clamping, down)
        if self.thrown:
            self._throw(tip, axis)
        lies = self.state > 0
        if lies.any():
            on = self.state == 1
            self.at[on] = self.seat[on] @ turn.T + at
            on = self.state == 2
            self.at[on] = self.seat[on] @ room[0].T + room[1]
            if number >= 0 and spin > 0:
                self._again(self.solid.row["tools"][number], tip, axis, spin)
            self.looked += step
            if moved or self.looked > 0.1:
                self.looked = 0.0
                self._loosen(moved)
        if (self.state == 0).any():
            self._fly(step, clamping)
        if self.pile.any():
            free = np.maximum(1 - self.heat.full, 0.1) * self.heat.h ** 3
            share = self.pile / free
            more = share > self.worst
            if self.solid.name not in self.names:
                self.names.append(self.solid.name)
            self.during[more] = self.names.index(self.solid.name)
            self.worst[more] = share[more]

    def _again(self, tool: dict[str, Any], tip: np.ndarray, axis: np.ndarray, spin: float) -> None:
        off = self.at - tip
        up = off @ axis
        beside = off - up[:, None] * axis
        far = np.linalg.norm(beside, axis=1)
        hit = (self.state > 0) & (up > -0.5) & (up < tool["long"]) & (far < tool["across"] / 2 + 0.5)
        if not hit.any():
            return
        self.again += self.each * int(hit.sum())
        out = beside[hit] / np.maximum(far[hit], 1e-3)[:, None]
        quick = math.pi * tool["across"] * spin / 60
        self._free(hit)
        self.at[hit] = tip + up[hit][:, None] * axis + out * (tool["across"] / 2 + 0.6)
        self.v[hit] = quick * (np.cross(out, axis) + 0.3 * out + 0.4 * axis) * self.dice.uniform(0.4, 1.0, (int(hit.sum()), 1))

    def _free(self, which: np.ndarray) -> None:
        """They lie no longer."""
        on = which & (self.cell >= 0)
        np.subtract.at(self.pile.reshape(-1), self.cell[on], self.each * self.loose)
        self.pile = np.maximum(self.pile, 0)
        self.cell[which], self.state[which] = -1, 0

    def _wind(self, at: np.ndarray) -> np.ndarray:
        """mm/s of the air at places in the room."""
        out, heat = np.zeros_like(at), self.heat
        if not heat.pumps or heat.wets:
            return out
        if heat.coolant["kind"] == "suction":
            off = self.nozzle - at
            far = np.linalg.norm(off, axis=1)
            wide = heat.coolant["nozzle"] / 2
            speed = np.minimum(heat.quick * 1000, heat.coolant["flow"] / 60 * 1e6 / (4 * math.pi * np.maximum(far, wide / 2) ** 2))
            return off / np.maximum(far, 1e-6)[:, None] * speed[:, None]
        way = (self.tip - self.nozzle) / max(float(np.linalg.norm(self.tip - self.nozzle)), 1e-6)
        off = at - self.nozzle
        along = off @ way
        beside = np.linalg.norm(off - along[:, None] * way, axis=1)
        d, x = heat.coolant["nozzle"], np.maximum(along, 0.1)
        speed = min(heat.quick, 330.0) * 1000 * np.minimum(1, 6.2 * d / x) * np.exp(-(beside / (d / 2 + 0.1 * x)) ** 2) * (along > 0)        # a round free jet
        return way * speed[:, None]

    def _wash(self, at: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """mm/s of the liquid there, and whether there is any."""
        heat = self.heat
        if not heat.wets:
            return np.zeros_like(at), np.zeros(len(at), dtype=bool)
        i = np.floor(((at - self.place) @ self.turn - heat.low) / heat.h).astype(int)
        there = ((i >= 0) & (i < np.array(heat.size))).all(axis=1)
        i = tuple(np.where(there[:, None], i, 0).T)
        wet = there & (heat.lies[i] > 0.05 * np.maximum(heat.bare[i], 1.0))
        return heat.stream[i] * wet[:, None], wet

    def _holds(self, wet: np.ndarray) -> np.ndarray:
        return np.where(wet, WETS, self.clings if not self.heat.wets else 0.0)

    def _loosen(self, turned: bool) -> None:
        """What lies too steep now, or in the wind, or in a stream, goes on."""
        lies = np.flatnonzero(self.state > 0)
        at, weight = self.at[lies], self.mass[lies] * 9.81
        stream, wet = self._wash(at)
        wind = self._wind(at)
        holds = self._holds(wet)
        drag = 0.5 * AIR * DRAG * (np.linalg.norm(wind, axis=1) / 1000) ** 2 + 0.5 * 1000 * (np.linalg.norm(stream, axis=1) / 1000) ** 2
        off = drag > RUBS * (weight + holds)
        if turned:
            _, way, _ = self._near(at)
            off |= (way[:, 1] < math.cos(math.radians(REPOSE))) & (holds < weight)
        if off.any():
            which = np.zeros(len(self.state), dtype=bool)
            which[lies[off]] = True
            self._free(which)
            self.v[which] = 0.3 * (wind + stream)[off]

    def _near(self, at: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """mm to the nearest thing (below 0: in it), the way out of it, and what: 1 the part, 2 what stands on the table, 3 nothing near."""
        solid, p = self.solid, self.solid.p
        x = (at - self.place) @ self.turn
        low, high = np.array(solid.row["stock"][0], dtype=float)[None], np.array(solid.row["stock"][1], dtype=float)[None]
        far, _ = _box(x, low, high)
        far = far[:, 0] + 0.5
        way, what = np.tile([0.0, 1.0, 0.0], (len(at), 1)), np.full(len(at), 1)
        i = np.round((x - solid.low) / p).astype(int)
        on = np.flatnonzero(((i > 0) & (i < np.array(solid.size) - 1)).all(axis=1))
        if len(on):
            a, b, c = i[on].T
            f = solid.field
            out = -np.stack([f[a + 1, b, c] - f[a - 1, b, c], f[a, b + 1, c] - f[a, b - 1, c], f[a, b, c + 1] - f[a, b, c - 1]], 1).astype(float)
            long = np.linalg.norm(out, axis=1)
            far[on] = -f[a, b, c]
            way[on] = np.where(long[:, None] > 1e-3, out / np.maximum(long, 1e-3)[:, None], 0) @ self.turn.T
        for boxes, turn, place in ((np.array(solid.row["clampings"][self.held[0]]["hold"], dtype=float).reshape(-1, 2, 3), self.turn, self.place), (self.boxes, *self.room)):
            if len(boxes):
                d, w = _box((at - place) @ turn, boxes[:, 0], boxes[:, 1])
                k = d.argmin(axis=1)
                d, w = d[np.arange(len(at)), k], w[np.arange(len(at)), k] @ turn.T
                near = d < far
                far, way, what = np.where(near, d, far), np.where(near[:, None], w, way), np.where(near, 2, what)
        return far, way, what

    def _fly(self, step: float, clamping: int) -> None:
        who = np.flatnonzero(self.state == 0)
        left = np.full(len(self.state), step)
        steep = math.cos(math.radians(REPOSE))
        off = np.zeros(len(self.state), dtype=bool)
        heat = self.heat
        hose = heat.pumps and heat.coolant["kind"] == "suction"
        for _ in range(150):
            if not len(who):
                break
            at, v, mass = self.at[who], self.v[who], self.mass[who]
            far, way, what = self._near(at)
            quick = np.linalg.norm(v, axis=1)
            free = np.maximum(far - 0.3, 0.8)
            dt = np.minimum(left[who], np.maximum(2 * free / (quick + np.sqrt(quick ** 2 + 4 * 9810 * free)), 1e-4))
            left[who] -= dt
            # the air: a tumbling flake shows half of its face; the small ones crawl
            rel = v - self._wind(at)
            fast = np.linalg.norm(rel, axis=1) / 1000
            drag = DRAG * fast + 24 * AIR_STICKY / (AIR * np.maximum(self.size[who], 0.02) / 1000)
            v = v - rel * (1 - 1 / (1 + AIR * drag / (4 * mass) * dt))[:, None]
            v[:, 1] -= 9810 * dt
            touch = far < 0.6
            if touch.any():
                k = np.flatnonzero(touch)
                n, u = way[k], v[k]
                into = -(u * n).sum(1)
                hits = into > 0
                along = u + into[:, None] * n
                slides = np.linalg.norm(along, axis=1)
                keeps = np.maximum(0, 1 - RUBS * (1 + SPRING) * np.where(hits, into, 0) / np.maximum(slides, 1e-6))
                back = np.where(into > 150, SPRING * into, 0.0)
                u = np.where(hits[:, None], along * keeps[:, None] + back[:, None] * n, u)
                stream, wet = self._wash(at[k])
                u = np.where(wet[:, None], stream + 0.3 * (u - stream), u)
                holds = self._holds(wet)
                weight = mass[k] * 9.81
                slow = np.linalg.norm(u, axis=1) < 120
                pushed = 0.5 * 1000 * (np.linalg.norm(stream, axis=1) / 1000) ** 2 + 0.5 * AIR * DRAG * (np.linalg.norm(self._wind(at[k]), axis=1) / 1000) ** 2
                stays = slow & ((n[:, 1] > steep) | (holds > weight)) & (pushed <= RUBS * (weight + holds))
                v[k] = u
                at[k] += n * np.clip(0.5 - far[k], 0, 4)[:, None]
                if stays.any():
                    self._settle(who[k[stays]], at[k[stays]], what[k[stays]])
                    v[k[stays]] = 0
            moves = self.state[who] == 0
            at[moves] += v[moves] * dt[moves][:, None]
            self.at[who[moves]], self.v[who[moves]] = at[moves], v[moves]
            pan = moves & (at[:, 1] < self.room[1][1] - FLOOR)
            lost = moves & ~pan & (np.abs(at - self.room[1]).max(axis=1) > REACH)
            drawn = moves & (np.linalg.norm(at - self.nozzle, axis=1) < heat.coolant["nozzle"] / 2 + 4) if hose else np.zeros(len(who), dtype=bool)
            for name, some in (("pan", pan), ("off the machine", lost), ("sucked", drawn & ~pan & ~lost)):
                if some.any():
                    self.gone[name] += self.each * int(some.sum())
                    off[who[some]] = True
            who = who[(self.state[who] == 0) & ~off[who] & (left[who] > 1e-9)]
        if off.any():
            for key in ("at", "v", "seat", "state", "mass", "size", "cell"):
                setattr(self, key, getattr(self, key)[~off])

    def _settle(self, who: np.ndarray, at: np.ndarray, what: np.ndarray) -> None:
        """They stay: in the first cell that has room, going down at 45 degrees where there is some beside, else on top."""
        heat, room, bulk = self.heat, self.room, self.each * self.loose
        up = self.turn.T @ np.array([0, 1.0, 0])
        k = int(np.abs(up).argmax())
        rise = np.zeros(3, dtype=int)
        rise[k] = 1 if up[k] > 0 else -1
        sides = [np.eye(3, dtype=int)[q] * s for q in range(3) if q != k for s in (1, -1)]
        size, volume = np.array(heat.size), heat.h ** 3

        def space(c: np.ndarray) -> float:
            return volume * (1 - heat.full[tuple(c)]) - self.pile[tuple(c)] if ((c >= 0) & (c < size)).all() else 0.0
        for n, spot, on in zip(who, at, what):
            self.state[n] = on
            if on != 1:
                self.seat[n] = (spot - room[1]) @ room[0]
                continue
            x = (spot - self.place) @ self.turn
            c = np.floor((x - heat.low) / heat.h).astype(int)
            moved = False
            for _ in range(60):
                if space(c) >= min(bulk, 0.3 * volume):
                    break
                moved = True
                lower = [c + s - rise for s in sides]
                rooms = [space(q) for q in lower]
                beside = [space(c + s) > 0.5 * volume for s in sides]
                rooms = [r if b else 0.0 for r, b in zip(rooms, beside)]
                best = int(np.argmax(rooms))
                c = lower[best] if rooms[best] >= min(bulk, 0.3 * volume) else c + rise
            if ((c >= 0) & (c < size)).all():
                self.cell[n] = int(np.ravel_multi_index(tuple(c), heat.size))
                self.pile[tuple(c)] += bulk
                if moved:
                    x = heat.low + heat.h * (c + self.dice.uniform(0.2, 0.8, 3))
            elif moved:
                x = heat.low + heat.h * (c + 0.5)
            self.seat[n] = x

    # -- what it is like
    def tells(self) -> list[float]:
        return [100 * self.full, float((self.state == 1).sum()) * self.each * self.loose, self.again]

    def places(self) -> dict[str, float]:
        """Solid mm3, where they are now."""
        return {"on the part": float((self.state == 1).sum()) * self.each, "on the table": float((self.state == 2).sum()) * self.each, "in the air": float((self.state == 0).sum()) * self.each, **self.gone}

    def heaps(self, share: float = 0.5) -> list[dict[str, Any]]:
        """Where cells were at least so full: [{at, loose mm3 (at the fullest), now, size, closed}], the largest first. ``closed``: how much of
        what is round a heap is the part itself, 1 for the end of a hole."""
        heat, full = self.heat, self.worst >= share
        left, out = {tuple(c) for c in np.argwhere(full)}, []
        ways = [w for q in range(3) for s in (1, -1) for w in [tuple(s if r == q else 0 for r in range(3))]]
        solid = heat.full > 0.5
        while left:
            todo, group = [left.pop()], []
            while todo:
                c = todo.pop()
                group.append(c)
                for w in ways:
                    n = tuple(a + b for a, b in zip(c, w))
                    if n in left:
                        left.remove(n)
                        todo.append(n)
            here = set(group)
            round_ = [n for c in group for w in ways if (n := tuple(a + b for a, b in zip(c, w))) not in here and all(0 <= n[q] < heat.size[q] for q in range(3))]
            cells = tuple(np.array(group).T)
            free = np.maximum(1 - heat.full[cells], 0.1) * heat.h ** 3
            most = np.minimum(self.worst[cells], 1.5) * free
            middle = heat.low + heat.h * ((np.array(group) + 0.5) * most[:, None]).sum(axis=0) / most.sum()
            out.append({"at": [round(float(v), 1) for v in middle], "during": self.names[int(np.bincount(self.during[cells], weights=most).argmax())], "loose": round(float(most.sum()), 1), "now": round(float(self.pile[cells].sum()), 1), "size": (np.ptp(np.array(group), axis=0) + 1).astype(float) * heat.h,
                        "closed": round(sum(bool(solid[n]) for n in round_) / max(1, len(round_)), 2)})
        for o in out:
            o["size"] = [float(v) for v in o["size"]]
        return sorted(out, key=lambda o: -o["loose"] * (0.2 + o["closed"]))

    def report(self) -> list[dict[str, Any]]:
        """What can clog, the worst first: [{what, where, risk: 0 to 1 and above, says, do}]."""
        out, kind, heat = [], self.heat.coolant["kind"], self.heat
        def add(what: str, where: str, risk: float, says: str, do: str, at: Any = None) -> None:
            out.append({"what": what, "where": where, "risk": round(min(risk, 9.99), 2), "says": says, "do": do, **({"at": at} if at is not None else {})})
        for key, was in self.packed.items():
            if was["flute"] > 0.3:
                add("flutes", key, was["flute"], f"loose {self.form} fill {100 * was['flute']:.0f} % of the flutes" + (" on the way out of the hole" if was["hole"] else ""),
                    "drill in short steps and lift the tool out" if was["hole"] else "less feed or depth, or a cutter with fewer teeth", was["at"])
            hot = was["edge"] / (self.smears * heat.material["melts"])
            if hot > 0.9:
                add("edge", key, hot, f"{was['edge']:.0f} degC at the edge; from about {self.smears * heat.material['melts']:.0f} degC it smears and welds on", "less speed, or more coolant" if heat.wets else "less speed, or coolant")
        for heap in self.heaps()[:6]:
            if heap["loose"] < 20 and heap["closed"] < 0.5:
                continue
            kind_ = "a hole or pocket" if heap["closed"] > 0.55 else "a corner or slot" if heap["closed"] > 0.3 else "an open face"
            add("part", heap["during"] or kind_, heap["closed"] * min(1.5, heap["loose"] / 60) + 0.1, f"{heap['loose']:.0f} mm3 of loose chips lay in {kind_}" + (f", {heap['now']:.0f} mm3 stay" if heap["now"] > 1 else ""),
                "bring the hose nearer" if kind == "suction" else "a hose with suction" if self.name == "foam" else "blow it out before the tool comes back" if kind == "none" else "turn the nozzle to it", heap["at"])
        if self.made and self.again / self.made > 0.02:
            add("tool", "chips that lie in its way", 2 * self.again / self.made, f"{100 * self.again / self.made:.0f} % of the chips are cut a second time", "air or coolant that clears the way")
        if heat.wets and self.gone["pan"] > 0:
            small, long = (self.kinds[k] / self.made for k in ("small", "long"))
            if small > 0.02:
                add("pump", "sieve, pump and nozzle", small if self.name != "foam" else 1.0, f"{100 * small:.0f} % of the chips go through a sieve of 1 mm" + (", and foam floats on the coolant" if self.name == "foam" else ""), "suction, not coolant" if self.name == "foam" else "a finer filter; let the tank settle")
            if long > 0.02:
                add("drain", "drain of the pan", min(1.5, 3 * long * self.gone["pan"] * self.loose / 1e5), f"{self.gone['pan'] * self.loose / 1000:.0f} cm3 of {self.form} come together over it, {100 * long:.0f} % of them longer than 5 mm", "empty the pan, a chip breaker or more feed")
        floats, off = self.kinds["floats"] / max(self.made, 1e-9), self.gone["off the machine"]
        if floats > 0.02 and self.gone["sucked"] < 0.9 * self.made:
            add("air", "guides, fan and lungs", min(1.0, 0.3 + floats), f"{100 * floats:.0f} % of the chips fall slower than 0.5 m/s and stay in the air", "suction at the tool, covers on the guides")
        if self.made and self.name == "iron":
            add("guides", "guides and screws", 0.5, "crumbs with graphite make a grinding paste with oil", "covers and wipers; cut it dry with suction")
        if self.made and off / self.made > 0.05:
            add("guides", "beyond the table", off / self.made, f"{100 * off / self.made:.0f} % of the chips fly off the machine", "a cover round the table")
        kept: dict[Any, dict[str, Any]] = {}
        for r in sorted(out, key=lambda r: -r["risk"]):                  # one line for what is the same in several operations
            first = kept.setdefault((r["what"], r["do"]) if r["what"] in ("flutes", "edge") else (r["what"], r["where"], len(kept)), r)
            if first is not r:
                first["more"] = first.get("more", 0) + 1
        for r in kept.values():
            if more := r.pop("more", 0):
                r["where"] += f", and {more} other operation{'s' if more > 1 else ''}"
        return list(kept.values())

    def drawn(self) -> bytes:
        """For the 3-D view: how many, then x, y, z in the room, size and state of each as 32-bit floats."""
        at, size, state = self.at, self.size, self.state             # the run goes on meanwhile
        n = min(len(at), len(size), len(state))
        if n > SHOWN:
            some = np.linspace(0, n - 1, SHOWN).astype(int)
            at, size, state, n = at[some], size[some], state[some], SHOWN
        return np.array([n], dtype="<u4").tobytes() + np.concatenate([at[:n], size[:n, None], state[:n, None]], 1).astype("<f4").tobytes()
