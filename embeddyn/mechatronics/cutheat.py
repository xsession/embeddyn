"""What cutting does to the block, the tool and the coolant, by material: force, bending, heat, and where the heat goes.

A block that is milled (solidwork.py) has it when its row names a ``material``::

    material: aluminium | 2            a name of MATERIALS, or its number from 1, which may be a formula
    room: 22                           degC
    power: 500                         W that the spindle can give (for the optimizer, gcodeopt.py)
    coolant: {kind: none | air | mist | suction | emulsion | oil, flow: l/min, nozzle: mm, at: [x, y, z], tank: l}
                                       ``at``: the nozzle's mouth, seen from the joint of the tool's link; it points at the tip

and each of its tools may say how many ``teeth`` it has. The pump runs while the pin ``<name>_coolant`` is above 0.5.

**Force.** Kienzle: kc = kc1.1 h^-mc with the mean chip thickness h, which comes from the feed of a tooth and how far round the tool is in the
material. Power is kc times what is removed in a second. The tool bends as a beam of carbide held at the holder.

**Heat.** All of the power becomes heat, three quarters where the chip is sheared, one quarter where it rubs on the tool
(a twentieth with POM). Weiner's solution for a moving inclined plane (Trans. ASME 77, 1955) says how much of the first goes into the part; the
chip takes the rest away. Chip and tool share the second as two bodies of the same mean temperature at their contact.

**The block** conducts it on a grid of about 2 mm, each cell as full as the block fills it, and gives it to what holds it, to the air and to the
coolant. What is cut off takes its heat along.

**The coolant** is a few thousand parcels of liquid that fly from the nozzle, hit the block as it is at that moment, run over it as a laminar
film (3 nu v / depth^2 of drag), drip off and return to the tank. Where they are they cool: under the jet as a boundary layer on a disc does
(0.332 sqrt(3) sqrt(Re) Pr^(1/3) sqrt(d/r)), elsewhere as a film does (1.885 k / depth). They get as warm as they cool, and the tank with them.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

# kg/m3, J/(kg K), W/(m K), N/mm2, -, degC, degC the part should stay below, 1e-6/K, m/min of carbide for 45 min, feed of a tooth / diameter,
# share of the power that rubs on the tool.
# kc and mc: steel, stainless steel, brass and cast iron as ISCAR's table of material groups has them. POM is a fit to the 16 forces that
# Hakmi et al. measured (Archive of Mechanical Engineering 71, 2024, doi 10.24425/ame.2024.149184, table 3), within 9 %. Aluminium: 800 and
# 0.25 are published for AlMgSi1 with a rake of 0 degrees; the usual correction, 1 - 0.0153 a degree, makes it 600 for the 16 degrees of a
# cutter for aluminium. Speed of POM: 200 to 400 m/min and 0.05 to 0.10 mm a tooth in guides for milling it. An alloy, its temper and the
# tool's rake change kc by a fifth and more. What rubs with POM is set so that it does not smear at the speeds of those guides. The foam's kc and mc are ESTIMATES: nothing measured was found for polystyrene foam.
THINNEST = {"pom": 0.05}                                          # mm: thinner chips were not measured, and kc is not made greater for them
_COLUMNS = ("title", "density", "heat", "conducts", "kc", "mc", "melts", "keep", "grows", "speed", "chip", "rubs", "color")
MATERIALS = {name: {**dict(zip(_COLUMNS, row)), "thinnest": THINNEST.get(name, 0.002)} for name, *row in (
    ("foam", "Polystyrene foam (XPS)", 35, 1300, 0.033, 1.5, 0.10, 100, 60, 70, 600, 0.030, 0.10, (150, 196, 226)),
    ("pom", "POM (acetal)", 1410, 1470, 0.31, 112, 0.23, 165, 90, 110, 400, 0.015, 0.05, (226, 224, 214)),
    ("aluminium", "Aluminium 6061-T6", 2700, 896, 167, 600, 0.25, 582, 120, 23.6, 400, 0.012, 0.25, (196, 202, 208)),
    ("brass", "Brass CuZn39Pb3", 8470, 377, 123, 700, 0.27, 875, 150, 20.9, 250, 0.010, 0.25, (212, 178, 92)),
    ("iron", "Grey cast iron", 7200, 460, 50, 1150, 0.20, 1150, 200, 11.0, 130, 0.008, 0.25, (112, 114, 118)),
    ("steel", "Steel C45", 7850, 486, 50, 1500, 0.22, 1430, 200, 11.5, 140, 0.007, 0.25, (150, 154, 160)),
    ("stainless", "Stainless steel 304", 8000, 500, 16.2, 2150, 0.20, 1400, 200, 17.3, 90, 0.006, 0.25, (176, 180, 182)),
    ("titanium", "Titanium Ti-6Al-4V", 4430, 526, 6.7, 1650, 0.23, 1604, 200, 8.6, 55, 0.006, 0.25, (160, 156, 150)),
)}
# what comes out of the nozzle: kg/m3, J/(kg K), W/(m K), Pa s
FLUIDS = {"none": None, "air": (1.2, 1006, 0.026, 1.8e-5), "mist": (1.2, 1006, 0.026, 1.8e-5), "suction": (1.2, 1006, 0.026, 1.8e-5), "emulsion": (995, 4060, 0.60, 1.1e-3), "oil": (860, 1950, 0.14, 15e-3)}
USUAL = {"none": (0, 4), "air": (100, 3), "mist": (100, 3), "suction": (3000, 40), "emulsion": (4, 4), "oil": (4, 4)}                # l/min and mm of nozzle
TELLS = (("force", "N"), ("bend", "mm"), ("edge", "degC"), ("heat", "W"), ("warm", "degC"), ("hottest", "degC"), ("grown", "um"), ("wear", "%"), ("tank", "degC"))
CARBIDE, TOOL_CONDUCTS = 6.0e5, 80.0                              # N/mm2, W/(m K)
SLANT, CONTACT = 0.5, 3.0                                         # tan of the shear angle; the chip lies on the tool for so many times its thickness
STILL_AIR, SEAT, COARSE = 12.0, 2000.0, 2.0                       # W/(m2 K), W/(m2 K) into what holds it, mm of a cell
PARCELS, TICK = 1000, 0.002                                       # how many leave the nozzle in half a second, s
FLOWS = 0.02                                                     # s: the liquid is moved on in such steps
THIN = 0.3                                                       # mm: what runs from a jet is not thinner than this at first
WET = 0.05                                                        # mm: a film does not get thinner, it breaks up into streaks
LIFE, TAYLOR = 45 * 60.0, 4.0                                     # s a tool lasts at the speed of the table; how fast that falls with speed: 1/n


def material_of(value: Any, evaluate: Any = None) -> str:
    """The name in MATERIALS of a name or a number from 1."""
    text = str(value).strip().lower()
    if text in MATERIALS:
        return text
    try:
        at = float(evaluate(value) if evaluate else value)
    except (TypeError, ValueError):
        raise ValueError(f"no material {value!r}: one of {', '.join(MATERIALS)}, or its number from 1") from None
    names = list(MATERIALS)
    if at != int(at) or not 1 <= at <= len(names):
        raise ValueError(f"no material {at:g}: they are 1 to {len(names)}: " + ", ".join(f"{k + 1} {n}" for k, n in enumerate(names)))
    return names[int(at) - 1]


# -- one cut -------------------------------------------------------------------------------------------------------------------------
def into_part(number: float) -> float:
    """Weiner: the share of the heat of the shear plane that the part keeps. ``number``: speed x thickness / diffusivity x tan(shear angle)."""
    y = max(number, 1e-9) / 4
    r = math.sqrt(y)
    if y > 40:                                                     # there the terms below cancel each other to the last digit
        return 1 / (4 * y)
    return min(1.0, max(0.0, math.erf(r) / (4 * y) + (1 + y) * math.erfc(r) - math.exp(-y) / math.sqrt(math.pi) * (1 / (2 * r) + r)))


def cut_of(material: dict[str, Any], tool: dict[str, Any], removed: float, feed: float, deep: float, spin: float, straight_in: bool = False, warm: float = 22.0) -> dict[str, float]:
    """A cut that takes ``removed`` mm3/s with ``feed`` mm/s, ``deep`` mm along the tool, at ``spin`` rpm. ``straight_in``: it plunges.

    {power W, force N, bend mm, chip mm (mean), tooth mm (feed of a tooth), edge degC, part W, tool W, speed m/min, across mm}"""
    across, teeth = tool["across"], tool.get("teeth") or 2
    bite = max(feed, 1e-6) * 60 / (spin * teeth)
    deep = max(deep, 1e-3)
    wide = min(across, max(1e-3, removed / max(feed, 1e-6) / deep))
    round_ = across
    if tool["shape"] == "ball" and deep < across / 2:
        round_ = max(0.3 * across, 2 * math.sqrt(deep * (across - deep)))
    speed = math.pi * round_ * spin / 60 / 1000                    # m/s
    if straight_in:
        chip, inside, holds = bite, 2 * math.pi, 1.0
    else:
        wide = min(wide, round_)
        inside = math.acos(1 - 2 * wide / round_)
        chip, holds = bite * 2 * wide / (round_ * max(inside, 1e-3)), min(1.0, teeth * inside / (2 * math.pi))
    kc = material["kc"] * max(chip, material["thinnest"]) ** -material["mc"]       # N/mm2
    power = kc * removed / 1000
    force = power / max(speed, 1e-3) / max(holds, 0.05)            # while a tooth is in it
    stands, core = max(1.0, tool["long"] - (0 if straight_in else deep / 2)), 0.8 * across
    bend = 0.0 if straight_in else 1.08 * force * stands ** 3 / (3 * CARBIDE * math.pi * core ** 4 / 64)       # 1.08: with the force across the cut
    k, stored = material["conducts"], material["density"] * material["heat"]
    h, away = max(chip, 0.002) / 1000, k / stored
    share = into_part(speed * h / away * SLANT)
    sheared = (1 - material["rubs"]) * kc * 1e6 * (1 - share) / stored
    # chip and tool at their contact: a slab that is heated while it passes, and a square that is heated on a big body
    contact, slides = CONTACT * h, speed * SLANT
    flux = material["rubs"] * kc * 1e6 * h * speed / contact
    chip_takes = 1 / (4 / 3 / k * math.sqrt(away * contact / max(slides, 1e-6) / math.pi))
    tool_takes = TOOL_CONDUCTS / (0.473 * contact)
    rubbed = flux / (chip_takes + tool_takes)
    return {"power": power, "force": force, "bend": bend, "chip": chip, "tooth": bite, "edge": min(material["melts"], warm + sheared + rubbed),
            "part": (1 - material["rubs"]) * power * share, "tool": material["rubs"] * power * tool_takes / (chip_takes + tool_takes), "speed": speed * 60, "across": wide}


def lasts(material: dict[str, Any], speed: float) -> float:
    """Seconds of cutting that an edge lasts at ``speed`` m/min (Taylor)."""
    return LIFE * (material["speed"] / max(speed, 1e-3)) ** TAYLOR


def under_jet(fluid: tuple[float, ...], quick: float, nozzle: float, away: Any) -> Any:
    """W/(m2 K) at ``away`` mm from where a jet of ``nozzle`` mm and ``quick`` m/s hits."""
    density, heat, conducts, sticky = fluid
    r = np.maximum(away, 0.787 * nozzle)
    return 0.332 * math.sqrt(3) * math.sqrt(density * quick * nozzle / 1000 / sticky) * (heat * sticky / conducts) ** (1 / 3) * np.sqrt(nozzle / r) * conducts / (nozzle / 1000)


def written_out(row: dict[str, Any], number: Any, what: str, names: dict[str, float]) -> dict[str, Any]:
    """The part of a block's row that this module reads, checked; {} without a material."""
    from .gui import partmath
    from .gui.builder import BuilderError
    if row.get("material") in (None, ""):
        return {}
    try:
        material = material_of(row["material"], lambda v: partmath.evaluate(v, names, f"{what}, the material"))
    except ValueError as error:
        raise BuilderError(f"{what}: {error}") from None
    given = row.get("coolant") or {}
    kind = str(given.get("kind") or "none")
    if kind not in FLUIDS:
        raise BuilderError(f"{what}: no coolant {kind!r}: one of {', '.join(FLUIDS)}")

    def of(key: str, usual: float, low: float, high: float, words: str) -> float:
        value = usual if given.get(key) in (None, "") else partmath.evaluate(given[key], names, f"{what}, {words}")
        if not low <= value <= high:
            raise BuilderError(f"{what}, {words}: {value:g} is not between {low:g} and {high:g}")
        return value
    at = [float(v or 0) for v in given.get("at") or [40, 20, 30]]
    if len(at) != 3:
        raise BuilderError(f"{what}: the nozzle's place needs three numbers")
    flow, nozzle = USUAL[kind]
    return {"material": material, "room": number("room", 22.0, -30, 60, "temperature of the room"), "power": number("power", 500, 1, 1e5, "power of the spindle"),
            "coolant": {"kind": kind, "at": at, "flow": of("flow", flow, 0, 20000, "flow of the coolant"), "nozzle": of("nozzle", nozzle, 0.3, 100, "the nozzle"), "tank": of("tank", 10, 0.5, 2000, "the tank")}}


# -- the block and the liquid ----------------------------------------------------------------------------------------------------------
class Heat:
    """The temperatures of a block of solidwork.py. Its field of distances is read, never changed."""

    def __init__(self, solid: Any) -> None:
        row, self.solid, self.p = solid.row, solid, solid.p
        self.material, self.room, self.coolant = MATERIALS[row["material"]], row["room"], row["coolant"]
        self.stored = self.material["density"] * self.material["heat"] * 1e-9          # J/(mm3 K)
        self.k = self.material["conducts"] * 1e-3                                         # W/(mm K)
        self.many = max(1, round(COARSE / self.p))
        self.h = self.many * self.p
        self.size = tuple(math.ceil(n / self.many) + 2 for n in solid.size)               # one empty cell all round
        self.low = solid.low - self.p / 2 - self.h                                        # the outer corner of the first cell
        self.fluid = FLUIDS[self.coolant["kind"]]
        self.wets = self.coolant["kind"] in ("emulsion", "oil")
        self.quick = self.coolant["flow"] / 60000 / (math.pi / 4 * (self.coolant["nozzle"] / 1000) ** 2) if self.fluid else 0.0          # m/s
        self.limit = 0.8 * self.h ** 2 / (6 * self.k / self.stored)
        self.tick = FLOWS                                            # s between two looks at the liquid
        self.clear()

    def clear(self) -> None:
        self.t: float | None = None
        self.dice, self.wait = np.random.default_rng(1), 0.0
        self.full, self.skin = np.zeros(self.size), np.zeros(self.size)
        self._fill()
        self.warm = np.full(self.size, self.room)
        self.surface()
        self.tank = self.room
        self.owed = np.zeros(self.size)                             # J that were put in since the last step
        self.books = {k: 0.0 for k in ("cut", "part", "chips", "tool", "air", "seat", "liquid", "melt", "steam", "pump", "tank_air")}               # J
        self.lost = 0.0                                             # J that left with what was cut off
        self.wear: dict[int, float] = {}
        self.now = {"force": 0.0, "bend": 0.0, "edge": self.room, "heat": 0.0}
        self.at, self.v, self.hot = np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)       # parcels: mm, mm/s in the room's axes, degC
        self.lies = np.zeros(self.size)                              # mm3 of liquid on each cell, averaged over a tenth of a second
        self.stream = np.zeros((*self.size, 3))                     # mm/s of it in the room, for chips.py
        self.film, self.runs = np.zeros(self.size), np.full(self.size, self.room)          # J that lie in it, degC of what comes along
        self.hits: np.ndarray | None = None
        self.held, self.seat, self.due, self.pumps = -1, None, 0.0, False
        self.stale = False

    def _fill(self, box: tuple[np.ndarray, np.ndarray] | None = None) -> None:
        """How full each cell is and how much bare surface it has (mm2), where the fine grid has changed: ``box``, its lowest and highest index."""
        m, fine = self.many, np.array(self.solid.size)
        low, high = (np.zeros(3, dtype=int), (fine - 1) // m + 1) if box is None else (np.maximum(box[0] - 2, 0) // m, np.minimum((box[1] + 2) // m + 1, (fine - 1) // m + 1))
        first, last = low * m, high * m                               # with one more all round for the slope
        a, b = np.maximum(first - 1, 0), np.minimum(last + 1, fine)
        part = np.clip(self.solid.field[tuple(slice(i, j) for i, j in zip(a, b))] / self.p + 0.5, 0, 1)
        part = np.pad(part, [(int(a[q] - first[q] + 1), int(last[q] + 1 - b[q])) for q in range(3)])
        steep = np.sqrt(sum((np.roll(part, -1, q) - np.roll(part, 1, q)) ** 2 for q in range(3)))[1:-1, 1:-1, 1:-1] / 2
        part = part[1:-1, 1:-1, 1:-1]
        shape = [n for q in range(3) for n in (int(high[q] - low[q]), m)]
        there = tuple(slice(int(i) + 1, int(j) + 1) for i, j in zip(low, high))
        self.full[there] = part.reshape(shape).mean(axis=(1, 3, 5))
        self.skin[there] = 2 * (part * steep).reshape(shape).sum(axis=(1, 3, 5)) * self.p ** 2       # 2 f |df|: the surface is counted where the block is

    def surface(self) -> None:
        """What passes between neighbours (W/K), what each cell holds (J/K)."""
        self.solid_ = self.full > 0.02
        f, self.pass_ = np.where(self.solid_, self.full, 0), []
        for q in range(3):
            a, b = [slice(None)] * 3, [slice(None)] * 3
            a[q], b[q] = slice(0, -1), slice(1, None)
            self.pass_.append((tuple(a), tuple(b), self.k * self.h * np.minimum(f[tuple(a)], f[tuple(b)])))
        self.bare = np.where(self.solid_, self.skin, 0.0)
        self.inward = np.arange(f.size)
        if self.wets:                                                # for an empty cell: its fullest neighbour
            best = np.full(self.size, 0.02)
            for q in range(3):
                for way in (-1, 1):
                    beside = np.roll(f, way, q)
                    better = beside > best
                    best = np.where(better, beside, best)
                    self.inward[better.ravel()] = np.roll(np.arange(f.size).reshape(self.size), way, q)[better]
        self.holds = np.maximum(f, 0.02) * self.h ** 3 * self.stored

    # -- a cut
    def cut(self, removed: float, seconds: float, far: float, deep: float, spin: float, number: int, middle: np.ndarray, straight_in: bool) -> None:
        """``removed`` mm3 were taken in ``seconds`` on a way of ``far`` mm, round ``middle`` (the part's axes)."""
        tool = self.solid.row["tools"][number]
        near = tuple(np.clip(((middle - self.low) / self.h).astype(int), 0, np.array(self.size) - 1))
        made = cut_of(self.material, tool, removed / seconds, far / seconds, deep, spin, straight_in, float(self.warm[near]))
        spot = [slice(max(0, i - 2), i + 3) for i in near]
        away = sum(((self.low[q] + self.h * (np.arange(spot[q].start, min(spot[q].stop, self.size[q])) + 0.5) - middle[q]) ** 2).reshape([-1 if i == q else 1 for i in range(3)]) for q in range(3))
        share = np.exp(-away / (tool["across"] / 2) ** 2) * np.minimum(self.full[tuple(spot)], 1) * self.solid_[tuple(spot)]
        if share.sum() > 0:
            self.owed[tuple(spot)] += made["part"] * seconds * share / share.sum()
        else:
            made["part"] = 0.0
        self.made = made
        self.books["cut"] += made["power"] * seconds
        self.books["part"] += made["part"] * seconds
        self.books["tool"] += made["tool"] * seconds
        self.books["chips"] += (made["power"] - made["part"] - made["tool"]) * seconds
        self.wear[number] = self.wear.get(number, 0.0) + 100 * seconds / lasts(self.material, made["speed"])
        self.now = {k: made[k] for k in ("force", "bend", "edge")} | {"heat": made["part"], "power": made["power"]}
        self.stale = True

    def rests(self) -> None:
        self.now = {"force": 0.0, "bend": 0.0, "edge": self.room, "heat": 0.0, "power": 0.0}

    def _renew(self) -> None:
        before = self.stays()
        self._fill(self.solid.changed)
        self.solid.changed, self.stale = None, False
        self.surface()
        self.warm[~self.solid_] = self.room
        self.lost += before - self.stays()
        self.held = -1

    def _seats(self, clamping: int) -> np.ndarray:
        """W/K of each cell into what holds the block."""
        out = np.zeros(self.size)
        middles = [self.low[q] + self.h * (np.arange(self.size[q]) + 0.5) for q in range(3)]
        for low, high in self.solid.row["clampings"][clamping]["hold"]:
            for q in range(3):
                for way in (-1, 1):
                    on = np.ones(self.size, dtype=bool)
                    for r in range(3):
                        x = middles[r] + (way * self.h if r == q else 0)
                        on &= ((x > low[r] - 0.01) & (x < high[r] + 0.01)).reshape([-1 if i == r else 1 for i in range(3)])
                    # the last cell before it, as wide as the block is one cell further in
                    on &= self.solid_ & ~np.roll(self.solid_, -way, q)
                    out += np.where(on, 1e-6 * self.h ** 2 * np.roll(self.full, way, q) / (1 / SEAT + self.h * 1e-6 / (2 * self.k)), 0)
        return out

    # -- time
    def go(self, t: float, clamping: int, turn: np.ndarray, at: np.ndarray, nozzle: np.ndarray, tip: np.ndarray, pump: bool) -> None:
        """Up to ``t``. ``turn p + at`` is a place of the part in the room (y up, mm); nozzle and tip are places in the room."""
        if self.t is None:
            self.t = t
            return
        left = t - self.t
        if left < TICK - 1e-9:
            return
        self.t, self.pumps = t, bool(pump and self.fluid and self.quick > 0)
        self.turn, self.place = turn, at
        if self.stale:
            self._renew()
        if clamping != self.held:
            self.held, self.seat = clamping, self._seats(clamping)
        while left > 1e-9:
            runs = self._runs()
            step = min(left, self.limit, self.tick if runs else 1.0)
            left -= step
            self.wait = self.wait + step if runs else 0.0
            if self.wait > self.tick - 1e-9:
                self._flow(self.wait, nozzle, tip)
                self.wait = 0.0
            self._conduct(step, tip)

    def _runs(self) -> bool:
        return self.wets and (self.pumps or len(self.at) > 0 or bool(self.lies.max() > 1e-3))

    def _conduct(self, step: float, tip: np.ndarray) -> None:
        over = self.warm - self.room
        gain = self.owed.copy()
        self.owed[:] = 0
        for a, b, passes in self.pass_:
            q = passes * (self.warm[a] - self.warm[b]) * step
            gain[a] -= q
            gain[b] += q
        air = np.full(self.size, STILL_AIR)
        if self.pumps and not self.wets and self.coolant["kind"] != "suction":     # a jet of air
            air = np.maximum(air, under_jet(self.fluid, min(self.quick, 330.0), self.coolant["nozzle"], np.sqrt(self._apart(tip))))
        inner = self.h * 1e-6 / (4 * self.k)                         # m2 K/W from the middle of the cell to its surface
        dry = self.bare if not self.wets else self.bare * (1 - np.minimum(1, self.lies / np.maximum(self.bare * WET, 1e-9)))
        air = dry * 1e-6 / (1 / air + inner)                         # W/K
        both = air + self.seat
        leaves = over * self.holds * (1 - np.exp(-both * step / self.holds)) / np.maximum(both, 1e-30)      # foam holds so little that it follows at once
        lost, seat = leaves * air, leaves * self.seat
        self.books["air"] += float(lost.sum())
        self.books["seat"] += float(seat.sum())
        gain -= lost + seat
        self.lost += float(gain[~self.solid_].sum())
        self.warm += gain / self.holds * self.solid_
        if float(self.warm.max()) > self.material["melts"]:          # it does not get hotter, it melts
            self.books["melt"] += float((np.maximum(self.warm - self.material["melts"], 0) * self.holds).sum())
            self.warm = np.minimum(self.warm, self.material["melts"])

    def _apart(self, spot: np.ndarray) -> np.ndarray:
        """mm2 from each cell to a place in the room."""
        spot = self.turn.T @ (spot - self.place)
        return sum(((self.low[q] + self.h * (np.arange(self.size[q]) + 0.5) - spot[q]) ** 2).reshape([-1 if i == q else 1 for i in range(3)]) for q in range(3))

    # -- the liquid
    def _flow(self, step: float, nozzle: np.ndarray, tip: np.ndarray) -> None:
        density, heat, conducts, sticky = self.fluid
        flow = self.coolant["flow"] / 60 * 1e6                        # mm3/s
        each = flow / (PARCELS / 0.5)                               # mm3 of a parcel: they are on the way for half a second or so
        capacity = each * density * heat * 1e-9                    # J/K
        if self.pumps:
            self.due += flow * step / each
            many = int(self.due)
            self.due -= many
            way = (tip - nozzle) / max(float(np.linalg.norm(tip - nozzle)), 1e-6)
            across = self.coolant["nozzle"] / 2 * np.sqrt(self.dice.random((many, 1))) * (lambda u: u - (u @ way)[:, None] * way)(self.dice.normal(size=(many, 3)) * 0.6)
            speed = self.quick * 1000 * way * (1 + 0.03 * self.dice.normal(size=(many, 1)))
            self.at = np.concatenate([self.at, nozzle + across + speed * step * self.dice.random((many, 1))])
            self.v = np.concatenate([self.v, speed + 0.02 * self.quick * 1000 * self.dice.normal(size=(many, 3))])
            self.hot = np.concatenate([self.hot, np.full(many, self.tank)])
            pressure = density * self.quick ** 2 / 2 / 0.95 ** 2
            gained = pressure * flow * 1e-9 / 0.5 * step             # J: a pump of 50 %; all of it ends as heat
            self.books["pump"] += gained
            self._warm_tank(gained)
        self._warm_tank(0.0, step)
        n = len(self.at)
        depth = self.lies / np.maximum(self.bare, 0.25 * self.h ** 2)                                # mm
        slope = np.stack([(np.roll(depth, -1, q) * np.roll(self.solid_, -1, q) - np.roll(depth, 1, q) * np.roll(self.solid_, 1, q)) / (2 * self.h) for q in range(3)], -1)
        drags = 3 * sticky / density * 1e6 / np.clip(depth, THIN, 3.0) ** 2                       # 1/s
        passed, struck, solid, p, most, most_fine = [], [], self.solid, self.p, np.array(self.size) - 1, np.array(self.solid.size) - 1
        who, left = np.arange(n), np.full(n, step)                       # each goes 1.2 mm at a time, or up to the block, so that none jumps through a wall
        middle, reach = self.turn @ (solid.low + p * most_fine / 2) + self.place, p * float(np.linalg.norm(most_fine)) / 2
        for _ in range(400):
            if not len(who):
                break
            v, spot = self.v[who], self.at[who]
            far = np.linalg.norm(v, axis=1)
            free = np.maximum(np.linalg.norm(spot - middle, axis=1) - reach, 1.2)
            steps = np.minimum(left[who], np.maximum(2 * free / (far + np.sqrt(far ** 2 + 4 * 9810 * free)), 1e-4))        # it falls faster on the way
            left[who] -= steps
            v[:, 1] -= 9810 * steps
            spot += v * steps[:, None]
            x = (spot - self.place) @ self.turn                      # in the part's axes
            i = np.round((x - solid.low) / p).astype(int)
            near = np.flatnonzero(((i > 0) & (i < np.array(solid.size) - 1)).all(axis=1))
            f = solid.field
            d = f[tuple(i[near].T)]
            near, d = near[d > -0.8], d[d > -0.8]
            if len(near):
                a, b, c = i[near].T
                inside = -np.stack([f[a + 1, b, c] - f[a - 1, b, c], f[a, b + 1, c] - f[a, b - 1, c], f[a, b, c + 1] - f[a, b, c - 1]], 1).astype(float)
                inside /= np.maximum(np.linalg.norm(inside, axis=1), 1e-6)[:, None]
                out, u, now = inside @ self.turn.T, v[near], steps[near]                 # in the room
                into = (u * out).sum(1)
                quick = into < -500
                if quick.any():
                    struck.append(spot[near][quick])
                cell = tuple(np.clip(((x[near] - self.low) / self.h).astype(int), 0, most).T)
                along = u - into[:, None] * out
                # it runs from where it lies deep to where it does not, by its weight
                push = (slope[cell] @ self.turn.T)
                push -= (push * out).sum(1)[:, None] * out
                along -= 9810 * np.maximum(out[:, 1], 0.1)[:, None] * push * now[:, None]
                along /= (1 + drags[cell] * now)[:, None]
                # what hits hard turns its way along the surface
                if quick.any():
                    side = self.dice.normal(size=(len(near), 3))
                    side -= (side * out).sum(1)[:, None] * out
                    side /= np.maximum(np.linalg.norm(side, axis=1), 1e-6)[:, None]
                    along += np.where(quick, -0.8 * into, 0)[:, None] * side
                deep = depth[cell]
                leaves = ((out[:, 1] < -0.5) & (deep > 1.5)) | (deep > 6)              # too much of it hangs and drips, or a pocket runs over
                lift = np.where(leaves, np.where(out[:, 1] < 0, 30.0, np.sqrt(2 * 9810 * np.clip(deep, 0, 30))), 0.0)
                v[near] = along + lift[:, None] * out
                spot[near] += out * np.clip(d + 0.25, -0.3, 4)[:, None]
                passed.append((who[near], np.ravel_multi_index(cell, self.size), now / step, v[near]))
            self.v[who], self.at[who] = v, spot
            who = who[left[who] > 1e-9]
        if struck:
            hit = np.concatenate(struck).mean(axis=0)
            self.hits = hit if self.hits is None else self.hits + 0.2 * (hit - self.hits)
        # which parcel was how much of the time on which cell; a corner that the block no longer fills belongs to the next cell inwards
        drop, whose, part = (np.concatenate([q[k] for q in passed]) if passed else np.zeros(0, dtype=int if k < 2 else float) for k in range(3))
        lost = ~self.solid_.ravel()[whose]
        whose[lost] = self.inward[whose[lost]]
        count = np.bincount(whose, part, minlength=self.lies.size).reshape(self.size)
        self.lies += (count * each - self.lies) * (1 - math.exp(-step / 0.1))
        if passed:
            quick = np.concatenate([q[3] for q in passed])
            mean = np.stack([np.bincount(whose, part * quick[:, q], minlength=self.lies.size) for q in range(3)], 1).reshape(*self.size, 3) / np.maximum(count, 1e-9)[..., None]
            self.stream += np.where(count > 0, 1, 0.2)[..., None] * 0.2 * (mean - self.stream)
        # the film on a cell takes heat from it all the time; the parcels that pass carry that off
        came = np.bincount(whose, part * self.hot[drop], minlength=self.lies.size).reshape(self.size) / np.maximum(count, 1e-9)
        self.runs += np.where(count > 0, (came - self.runs) * np.minimum(1, count * each / np.maximum(self.lies, each)), 0)
        wet = self.lies > 0.01 * each
        holds = np.maximum(self.lies, 0.01 * each) * density * heat * 1e-9              # J/K
        depth = np.maximum(self.lies / np.maximum(self.bare, 1e-9), WET)
        h = 1.885 * conducts / (np.minimum(depth, 3.0) / 1000)
        if self.pumps and self.hits is not None:
            h = np.maximum(h, under_jet(self.fluid, self.quick, self.coolant["nozzle"], np.sqrt(self._apart(self.hits))))
        rate = self.bare * np.minimum(1, self.lies / np.maximum(self.bare * WET, 1e-9)) * 1e-6 / (1 / h + self.h * 1e-6 / (4 * self.k)) * step
        over = self.warm - self.runs - self.film / holds
        given = np.where(wet & self.solid_, np.minimum(holds * (1 - np.exp(-rate / holds)), 0.5 * self.holds) * over, 0.0)
        self.owed -= given
        self.film += given
        self.books["liquid"] += float(given.sum())
        takes = self.film * count * capacity / (holds + count * capacity)
        self.film -= takes
        self.hot += np.bincount(drop, part * (takes / np.maximum(count * capacity, 1e-12)).ravel()[whose], minlength=n)
        if not wet.all():                                            # where it has run dry
            self._warm_tank(float(self.film[~wet].sum()))
            self.film[~wet], self.runs[~wet] = 0.0, self.tank
        if n and float(self.hot.max()) > 100:                    # what boils off
            self.books["steam"] += float(np.maximum(self.hot - 100, 0).sum()) * capacity
            self.hot = np.minimum(self.hot, 100)
        gone = (self.at[:, 1] < self.place[1] - 120) | (np.abs(self.at - self.place).max(axis=1) > 400)
        if len(self.at) > 3 * PARCELS:
            gone = gone | (np.arange(len(self.at)) < len(self.at) - 3 * PARCELS)
        if gone.any():
            self._warm_tank(float((self.hot[gone] - self.tank).sum()) * capacity)
            self.at, self.v, self.hot = self.at[~gone], self.v[~gone], self.hot[~gone]

    def _warm_tank(self, joule: float, seconds: float = 0.0) -> None:
        density, heat, *_ = self.fluid
        litres = self.coolant["tank"]
        if seconds:                                                 # five sides of a cube in still air
            joule = -10 * 5 * (litres / 1000) ** (2 / 3) * (self.tank - self.room) * seconds
            self.books["tank_air"] -= joule
        self.tank += joule / (litres / 1000 * density * heat)

    # -- what it is like
    def lively(self) -> bool:
        """Is it warm enough, or the liquid on its way, for another picture?"""
        return float(self.warm.max()) > self.room + 1 or len(self.at) > 0

    def stays(self) -> float:
        """J in the block above the room's temperature."""
        return float((self.holds * (self.warm - self.room) * self.solid_).sum())

    def tells(self) -> list[float]:
        full = np.where(self.solid_, self.full, 0)
        mean = float((self.warm * full).sum() / max(full.sum(), 1e-9))
        long = max(b - a for a, b in zip(*self.solid.row["stock"]))
        return [self.now["force"], self.now["bend"], self.now["edge"], self.now["heat"], mean, float(self.warm[self.solid_].max(initial=self.room)),
                (mean - self.room) * self.material["grows"] * 1e-3 * long, max(self.wear.values(), default=0.0), self.tank]

    def at_points(self, points: np.ndarray) -> np.ndarray:
        """degC at places of the part's surface."""
        i = np.clip((points - self.low) / self.h - 0.5, 0, np.array(self.size) - 1.001)
        first, full = i.astype(int), np.where(self.solid_, self.full, 0)
        part, some, sums = i - first, np.zeros(len(i)), np.zeros(len(i))
        for corner in ((a, b, c) for a in (0, 1) for b in (0, 1) for c in (0, 1)):
            weight = np.prod(np.where(corner, part, 1 - part), axis=1)
            at = tuple((first + corner).T)
            some += weight * full[at]
            sums += weight * full[at] * self.warm[at]
        return np.where(some > 1e-3, sums / np.maximum(some, 1e-3), self.room)

    def drops(self) -> bytes:
        """For the 3-D view: how many, then x, y, z in the room (mm), vx, vy, vz (mm/s) of each as 32-bit floats."""
        at, v = self.at, self.v
        n = min(len(at), len(v))
        at, v = at[:n], v[:n]
        return np.array([len(at)], dtype="<u4").tobytes() + np.concatenate([at, v], 1).astype("<f4").tobytes()
