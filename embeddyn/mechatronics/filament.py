"""Filament that is not as it should be: damp, with bubbles in it, too thick or too thin, and a nozzle that is partly closed.

What a nozzle lays (works.py, ``bead``) has it when its row names a ``spool``::

    spool: {material: pla,                                      a name of MATERIALS, or its number from 1, which may be a formula
            humidity: 40, room: 23, days: 0,                    how it was stored: % and degC of the air, for so long; it was dry before
            dry_hours: 0, dry_at: 50,                           then it was dried
            voids: 0, bubble: 0.6,                              % of the filament that is air from its making, mm across a bubble
            across: 1.75, wave: 0, every: 1000, rough: 0,       mm: its mean diameter, +- a wave of that length, +- without order
            lump: 0, lumps_every: 300, lump_long: 8,            mm: a thick place is so much thicker, one in so many mm, so long
            bore: 2.0, grip: 80, drag: 2, clog: 0,              mm of the narrowest hole before it melts, N, N of a spool that turns hard, % of the nozzle closed
            seed: 1}                                            another number: other places of the bubbles

All may be formulas. The controller knows nothing of this: it pushes as if every mm were 1.75 mm thick. The pin ``<name>_hot`` is the nozzle's
temperature; without a wire it is the usual one of the material.

**Water** gets in by diffusion into a long cylinder (Crank) until it is in balance with the air. In the nozzle it makes the plastic thinner, and
turns to steam: bubbles that burst at the mouth and leave gaps in the line.

**The force** that pushes the plastic through follows what Serdeczny et al. measured (euspen 2019, PLA, 0.4 mm): it grows with the flow, less when it
is hot, and steeply when the plastic has no time to melt. A thick place that has to go through a narrower hole is drawn like a wire.
The feed wheel gives no more than ``grip``. It slips a little more with every newton (Nienhaus et al., J. Manuf. Mater. Process. 5, 2021: 0.2 to 0.6 %; a printer
is set right at the force of good filament); at the grip it grinds, and what it has ground away it cannot hold any more. When nothing moves for 2 mm it is stuck.

``_flow`` is what comes out in % of what the controller believes, ``_moved`` the filament that truly went in, ``_wheel`` the signal of a sensor that the
filament turns: it changes every 2 mm.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

_COLUMNS = ("title", "density", "usual", "soft", "resist", "limit", "full", "bends", "goes", "steam", "thins", "strong", "grips")
# kg/m3; degC of the nozzle, degC below which it does not come out; N for each mm3/s through 0.4 mm at the usual temperature, mm3/s that it still melts;
# % of water at 100 % humidity and the power of the humidity; mm2/h that water diffuses at 23 degC; % of voids for each % of water; how much
# more easily it flows with each % of water; N/mm2 at which it yields; how well a wheel holds it, against PLA.
#   Measured: resist and limit of PLA (Serdeczny et al. 2019). goes: Aniskevich et al., Polymers 15, 2600 (2023); PET-G and ABS from the hours that
#   they give to 80 %. full: PLA 0.47 % in water; PC 0.15 % at 70 % (Fang et al., Materials 13, 4414, 2020); nylon 6 2.5 to 3 % at 50 %. steam and
#   thins of PLA: voids 0.84 to 4.42 % and melt flow 10.9 to 19.2 g/10 min from 10 to 90 % humidity (Lendvai et al., Results Eng. 24, 103013,
#   2024); steam of PC: 11.7 % of voids with 0.15 % of water (Fang et al.).
#   ESTIMATED: everything else, above all resist, limit, steam and thins of the others, and all of TPU.
MATERIALS = {name: dict(zip(_COLUMNS, row)) for name, *row in (
    ("pla", "PLA", 1240, 210, 165, 1.51, 9.5, 0.47, 1.0, 0.0151, 9.5, 2.0, 60, 1.0),
    ("petg", "PETG", 1270, 240, 200, 1.7, 9.0, 0.50, 1.0, 0.0032, 20, 1.0, 50, 1.0),
    ("abs", "ABS", 1040, 245, 200, 1.9, 9.5, 0.85, 1.0, 0.0039, 15, 0.3, 40, 1.0),
    ("nylon", "Nylon 6", 1140, 260, 222, 1.1, 9.0, 9.0, 1.7, 0.0010, 8, 0.5, 50, 0.9),
    ("pc", "Polycarbonate", 1200, 280, 235, 2.4, 9.0, 0.215, 1.0, 0.00472, 77, 1.0, 62, 1.0),
    ("tpu", "TPU 95A", 1210, 225, 185, 2.2, 5.0, 1.4, 1.0, 0.0100, 20, 0.5, 9, 0.4),
)}
TELLS = (("flow", "%"), ("force", "N"), ("slip", "mm"), ("across", "mm"), ("water", "%"), ("voids", "%"), ("gaps", ""), ("moved", "mm"), ("wheel", ""), ("stuck", ""))
KNOWN = 1.75                                                     # mm of the filament that the measured numbers belong to
HOTTER, STEEP = math.log(3) / 50, 6.2                            # 1/K that it gets easier; how steeply the force grows where it does not melt
MELTS_MORE = 0.0057                                              # 1/K: more flow is melted when it is hotter
SLIPS, SET_AT = 0.003, 10.0                                      # of the way, for each N; N at which the way of the wheel was set right
DRAWN = 3.0                                                      # force to draw a thick place through a hole, against yield stress x area: ESTIMATED
DIFFUSES = 50e3                                                  # J/mol: water in plastic, from PLA at 25 and 50 degC
GROUND = 6.0                                                     # mm of grinding after which a third of the grip is left: ESTIMATED
STUCK = 2.0                                                      # mm that the wheel turns in vain
MOST_VOIDS = 40.0                                                # %
SMOOTH = 0.05                                                    # s: the pressure in the nozzle follows the flow
_ZEROS = np.array([math.pi * (n - 0.25) + 1 / (8 * math.pi * (n - 0.25)) - 31 / (384 * (math.pi * (n - 0.25)) ** 3) * 4 for n in range(1, 61)])     # of J0


def material_of(value: Any, evaluate: Any = None) -> str:
    """The name in MATERIALS of a name or a number from 1."""
    text = str(value).strip().lower()
    if text in MATERIALS:
        return text
    try:
        at = float(evaluate(value) if evaluate else value)
    except (TypeError, ValueError):
        raise ValueError(f"no filament of {value!r}: one of {', '.join(MATERIALS)}, or its number from 1") from None
    names = list(MATERIALS)
    if at != int(at) or not 1 <= at <= len(names):
        raise ValueError(f"no filament {at:g}: they are 1 to {len(names)}: " + ", ".join(f"{k + 1} {n}" for k, n in enumerate(names)))
    return names[int(at) - 1]


def taken_up(material: str, hours: float, degrees: float, radius: float) -> float:
    """The share of the way to balance with the air, 0 to 1, of a round filament of ``radius`` mm that lies free in it."""
    goes = MATERIALS[material]["goes"] * math.exp(-DIFFUSES / 8.314 * (1 / (degrees + 273.15) - 1 / 296.15))
    return float(np.clip(1 - (4 / _ZEROS ** 2 * np.exp(-_ZEROS ** 2 * goes * max(hours, 0) / radius ** 2)).sum(), 0, 1)) if hours > 0 else 0.0


def balance(material: str, humidity: float) -> float:
    """% of water that the plastic has in the end in air of ``humidity`` %."""
    q = MATERIALS[material]
    return q["full"] * (max(humidity, 0) / 100) ** q["bends"]


def _wet_air(degrees: float) -> float:
    return 611.2 * math.exp(17.62 * degrees / (243.12 + degrees))       # Pa of steam that air can hold (Magnus)


def water(spool: dict[str, Any]) -> float:
    """% of water in the filament, after it was stored and dried."""
    name, radius = spool["material"], spool["across"] / 2
    has = balance(name, spool["humidity"]) * taken_up(name, 24 * spool["days"], spool["room"], radius)
    if spool["dry_hours"] > 0:
        left = balance(name, min(100, spool["humidity"] * _wet_air(spool["room"]) / _wet_air(spool["dry_at"])))    # the same air, only warm
        has += (left - has) * taken_up(name, spool["dry_hours"], spool["dry_at"], radius)
    return has


def written_out(raw: Any, number_of: Any, evaluate: Any, nominal: float) -> dict[str, Any]:
    """A spool with all its numbers. ``number_of(row, key, usual, low, high, words)``."""
    if not isinstance(raw, dict):
        raise ValueError("the spool is a list of its values: {material: pla, humidity: 80, days: 30}")
    out: dict[str, Any] = {"material": material_of(raw.get("material") or "pla", evaluate)}
    for key, usual, low, high, words in (("humidity", 40, 0, 100, "humidity of the store (%)"), ("room", 23, -20, 60, "temperature of the store"), ("days", 0, 0, 3650, "days in the store"),
                                         ("dry_hours", 0, 0, 1000, "hours of drying"), ("dry_at", 50, 0, 120, "temperature of drying"), ("voids", 0, 0, 40, "bubbles in the filament (%)"), ("bubble", 0.6, 0.05, 1.7, "bubble (mm)"),
                                         ("across", nominal, 0.5, 5, "filament's true diameter"), ("wave", 0, 0, 1, "wave of the diameter"), ("every", 1000, 1, 1e6, "length of the wave"), ("rough", 0, 0, 0.5, "scatter of the diameter"),
                                         ("lump", 0, 0, 3, "thick place"), ("lumps_every", 300, 1, 1e6, "way between thick places"), ("lump_long", 8, 0.5, 1000, "length of a thick place"), ("bore", 2.0 / KNOWN * nominal, 0.5, 6, "narrowest hole"),
                                         ("grip", 80, 1, 500, "force of the feed wheel (N)"), ("drag", 2, 0, 500, "force to turn the spool (N)"), ("clog", 0, 0, 99, "closed part of the nozzle (%)"), ("seed", 1, 0, 1e9, "seed")):
        out[key] = number_of(raw, key, usual, low, high, words)
    unknown = sorted(set(raw) - set(out))
    if unknown:
        raise ValueError(f"a spool has no {', '.join(unknown)}")
    return out


class Spool:
    def __init__(self, spool: dict[str, Any], nominal: float, nozzle: float) -> None:
        self.spool, self.nominal, self.nozzle = spool, nominal, nozzle
        self.kind = MATERIALS[spool["material"]]
        self.wet = water(spool)
        self.steam = MOST_VOIDS * (1 - math.exp(-self.kind["steam"] * self.wet / MOST_VOIDS)) / 100
        self.own = spool["voids"] / 100
        self.share = self.steam + self.own * (1 - self.steam)     # of what comes out
        self.open = nozzle * math.sqrt(1 - spool["clog"] / 100)
        self.clear()

    def clear(self) -> None:
        self.luck = np.random.default_rng(int(self.spool["seed"]))
        self.knots: dict[int, float] = {}
        self.moved = self.lost = self.vain = self.ground = self.quick = self.force = 0.0
        self.flow, self.gaps, self.empty, self.left = 100.0, 0, False, 0.0
        self.thick = self.across(0.0)
        if self.share > 0:
            self.left = self._solid(self._bubble())

    def across(self, x: float) -> float:
        """mm of diameter, ``x`` mm from its beginning."""
        s = self.spool
        d = s["across"] + s["wave"] * math.sin(2 * math.pi * x / s["every"])
        if s["rough"]:
            k = math.floor(x / 20)
            a, b = (self.knots.setdefault(n, float(np.random.default_rng([int(s["seed"]), n + 1]).uniform(-1, 1))) for n in (k, k + 1))
            d += s["rough"] * (a + (b - a) * (x / 20 - k))
        if s["lump"]:
            off = x - s["lumps_every"] * max(1, round(x / s["lumps_every"]))
            if abs(off) < s["lump_long"] / 2:
                d += s["lump"] * math.cos(math.pi * off / s["lump_long"]) ** 2
        return max(0.1, d)

    # bubbles, one after the other --------------------------------------------------------------------------------------------
    def _bubble(self) -> float:
        """mm3 of the next one: of steam as wide as the nozzle, or one that was in the filament."""
        size = self.spool["bubble"] if self.luck.random() * self.share < self.own * (1 - self.steam) else self.nozzle
        return math.pi / 6 * size ** 3 * self.luck.uniform(0.5, 1.5)

    def _solid(self, bubble: float) -> float:
        self.next = bubble
        return float(self.luck.exponential(bubble * (1 - self.share) / self.share))

    def _plastic(self, volume: float) -> float:
        """What of the next ``volume`` mm3 of the stream is plastic."""
        if self.share <= 0:
            return volume
        out = 0.0
        while volume > 0:
            take = min(volume, self.left)
            out, volume, self.left = out + (0 if self.empty else take), volume - take, self.left - take
            if self.left <= 1e-12:
                self.empty = not self.empty
                if self.empty:
                    self.gaps, self.left = self.gaps + 1, self.next
                else:
                    self.left = self._solid(self._bubble())
        return out

    # force -------------------------------------------------------------------------------------------------------------------
    def melt(self, flow: float, hot: float) -> float:
        """N to push ``flow`` mm3/s through the nozzle at ``hot`` degC."""
        q = self.kind
        if hot < q["soft"]:
            return math.inf
        easier = math.exp(-HOTTER * (hot - q["usual"])) / (1 + q["thins"] * self.wet)
        most = q["limit"] * max(0.05, 1 + MELTS_MORE * (hot - q["usual"])) * (self.open / 0.4) ** 0.5
        return q["resist"] * easier * (0.4 / self.open) ** 3 * flow * (1 + (flow / most) ** STEEP) * (self.thick / KNOWN) ** 2

    def held(self) -> float:
        """N before anything moves: the spool, and a thick place in a narrow hole."""
        d, bore = self.thick, self.spool["bore"]
        return self.spool["drag"] + (DRAWN * self.kind["strong"] * math.pi / 4 * (d * d - bore * bore) if d > bore else 0.0)

    def grip(self) -> float:
        """N that the wheel can give: less for thin filament, for soft one, and where it has ground."""
        thin = min(1.1, max(0.0, (self.thick / self.nominal - 0.74) / 0.26))
        return self.spool["grip"] * self.kind["grips"] * thin * math.exp(-self.ground / GROUND)

    def push(self, way: float, spent: float, hot: float, pieces: int) -> list[float]:
        """The wheel turns by ``way`` mm in ``spent`` s: mm3 of plastic that come out, in so many equal parts of the time."""
        keep = math.exp(-spent / SMOOTH)
        self.quick = self.quick * keep + (1 - keep) * way / max(spent, 1e-9)
        if way <= 1e-9:
            self.force = min(self.force, self.held() + self.melt(0, max(hot, self.kind["soft"]))) if self.quick < 1e-3 else self.force
            return []
        hot = hot if hot > 0 else self.kind["usual"]
        self.thick = self.across(self.moved)
        area, held, grip = math.pi / 4 * self.thick ** 2, self.held(), self.grip()
        needs = lambda share: held + self.melt(area * self.quick * share, hot)                      # noqa: E731
        share = 1.0
        if needs(1.0) > grip:                                    # so much of the way as the grip can do
            low, high = 0.0, 1.0
            if needs(0.0) >= grip:
                high = 0.0
            for _ in range(24 if high else 0):
                middle = (low + high) / 2
                low, high = (middle, high) if needs(middle) < grip else (low, middle)
            share = low
        self.force = min(grip, needs(share))
        true = way * share * (1 - min(0.9, SLIPS * (self.force - SET_AT)))
        self.ground += way * (1 - share)
        self.vain = self.vain + way if share < 0.05 else 0.0
        self.ground = max(0.0, self.ground - true / 2)           # fresh filament comes to the wheel
        self.moved += true
        self.lost += max(0.0, way - true)
        stream = area * true / (1 - self.steam) / pieces
        out = [self._plastic(stream) for _ in range(pieces)]
        fades = math.exp(-way / 2.0)
        self.flow = self.flow * fades + (1 - fades) * 100 * sum(out) / (math.pi / 4 * self.nominal ** 2 * way)
        return out

    def tells(self) -> list[float]:
        return [self.flow, self.force, self.lost, self.thick, self.wet, 100 * self.share, float(self.gaps), self.moved, float(int(self.moved / 2) % 2), float(self.vain > STUCK)]
