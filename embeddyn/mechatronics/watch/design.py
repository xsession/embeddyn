"""A watch as a design: its settings, the train, where each part stands, how power and rate follow, and what is wrong or worth a note.

The dial lies below (towards -z), the bridges above. The centre wheel stands at (0, 0) and turns once an hour, so the beat follows from the teeth alone;
the hairspring is made as long as that beat needs, unless its length is given."""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import numpy as np
import shapely

from . import physics, teeth
from .escapement import RAD, Lever

SCHEMA = "embeddyn.watch/1"

#: name: (shown as, density g/cm³, growth with warmth 1e-6/K)
METALS = {"glucydur": ("Beryllium bronze (Glucydur kind)", 8.3, 17.0), "brass": ("Brass", 8.5, 19.0), "nickel": ("Nickel silver", 8.7, 17.0), "titanium": ("Titanium", 4.5, 8.6), "gold": ("Gold 18 ct", 15.5, 14.5), "steel": ("Steel", 7.85, 11.5)}
#: name: (shown as, stiffness GPa, change of stiffness with warmth 1e-6/K, growth 1e-6/K)
SPRINGS = {"alloy": ("Compensating alloy (Nivarox kind)", 200.0, 12.0, 8.0), "steel": ("Blued steel", 210.0, -240.0, 11.5), "silicon": ("Silicon with oxide, compensating", 165.0, 26.0, 2.6)}
STEEL = 7.85

GROUPS = {"state": "State of the watch", "train": "Train", "sizes": "Sizes of the teeth", "spring": "Mainspring", "escapement": "Escapement", "balance": "Balance", "hairspring": "Hairspring and regulator", "losses": "Losses", "motion": "Hands", "strength": "Strength and knocks", "layout": "Where the parts stand"}


def _n(name: str, group: str, title: str, first: float, low: float, high: float, unit: str = "", hint: str = "", whole: bool = False) -> dict[str, Any]:
    return {"name": name, "group": group, "title": title, "type": "number", "first": first, "low": low, "high": high, "unit": unit, "hint": hint, "whole": whole}


def _c(name: str, group: str, title: str, first: str, options: list[tuple[str, str]], hint: str = "") -> dict[str, Any]:
    return {"name": name, "group": group, "title": title, "type": "choice", "first": first, "options": options, "hint": hint}


FIELDS: list[dict[str, Any]] = [
    _n("wound", "state", "Wound", 100, 0, 100, "%", "How much of its turns the mainspring still has"),
    _c("position", "state", "Position", "du", [(k, v[0]) for k, v in physics.POSITIONS.items()], "The crown is at 3 o'clock. Hanging, the balance rubs on the sides of its pivots"),
    _n("warm", "state", "Temperature", 22, -20, 60, "°C"),
    _n("beat_error", "state", "Hairspring off its middle", 0.0, -20, 20, "°", "The pin does not rest in the line of the lever: the watch ticks unevenly"),
    _n("unbalance", "state", "Unbalance", 0.0, 0, 200, "µg·cm", "A heavy spot of the balance: the rate depends on how the watch hangs"),
    _n("unbalance_at", "state", "Where it is", 0, 0, 360, "°", "From the crown, to the left seen from above, with the balance at rest"),
    _n("stuck", "state", "Hairspring stuck together", 0.0, 0, 60, "%", "Share of its length lost because coils touch, by oil or magnetism"),
    _n("dry", "state", "Friction by old oil", 1.0, 0.5, 6, "×", "Multiplies the friction of pivots and stones. 1 is freshly oiled"),

    _n("z_barrel", "train", "Barrel", 80, 30, 200, "teeth", whole=True), _n("z_center_p", "train", "Centre pinion", 12, 6, 30, "leaves", whole=True),
    _n("z_center", "train", "Centre wheel", 80, 30, 200, "teeth", whole=True), _n("z_third_p", "train", "Third pinion", 10, 6, 30, "leaves", whole=True),
    _n("z_third", "train", "Third wheel", 75, 30, 200, "teeth", whole=True), _n("z_fourth_p", "train", "Fourth pinion", 10, 6, 30, "leaves", whole=True),
    _n("z_fourth", "train", "Fourth wheel", 96, 30, 200, "teeth", "Carries the small seconds hand", whole=True), _n("z_escape_p", "train", "Escape pinion", 8, 6, 30, "leaves", whole=True),
    _n("z_escape", "train", "Escape wheel", 20, 12, 30, "teeth", whole=True),

    _n("m_barrel", "sizes", "Module at the barrel", 0.14, 0.05, 1, "mm"), _n("m_center", "sizes", "Module at the centre wheel", 0.115, 0.04, 1, "mm"),
    _n("m_third", "sizes", "Module at the third wheel", 0.1, 0.04, 1, "mm"), _n("m_fourth", "sizes", "Module at the fourth wheel", 0.07, 0.03, 1, "mm"),

    _n("s_wide", "spring", "Width", 1.3, 0.3, 20, "mm"), _n("s_thick", "spring", "Thickness", 0.11, 0.02, 1, "mm"), _n("s_long", "spring", "Length", 320, 30, 5000, "mm"),
    _n("s_arbor", "spring", "Radius of the arbor", 1.25, 0.3, 20, "mm", "Too thin an arbor bends the inner coils too far: 10 to 12 thicknesses are usual"),
    _n("s_stiff", "spring", "Stiffness of the steel", 215, 50, 250, "GPa"), _n("s_strong", "spring", "Strength of the steel", 2800, 300, 3500, "MPa", "Where it is bent beyond this at the first winding, it sets. Modern spring alloys reach 2500 to 3000"),
    _n("s_loss", "spring", "Lost between the coils", 10, 0, 60, "%"),

    _n("e_r", "escapement", "Radius of the escape wheel", 2.1, 0.5, 10, "mm"), _n("lift", "escapement", "Lift angle of the balance", 52, 30, 70, "°", "From where the pin meets the fork to where it leaves it. What a timing machine has to be told is a little less: see the table at the right"),
    _n("impulse", "escapement", "Impulse of the lever", 8.5, 4, 14, "°"), _n("lock", "escapement", "Lock", 1.5, 0.5, 4, "°"), _n("run", "escapement", "Run to the banking", 0.5, 0, 2, "°"),
    _n("draw", "escapement", "Draw", 13, 0, 25, "°", "The tilt of the stones' locking faces. It holds the lever at its banking; without it shocks set it free"),
    _n("drop", "escapement", "Drop of the wheel", 1.2, 0.3, 4, "°"), _n("tooth", "escapement", "Tip of a tooth", 36, 15, 60, "%", "Its width, of half a tooth pitch"),
    _n("share", "escapement", "Impulse from the tooth", 35, 5, 70, "%", "The rest comes from the face of the stone"), _n("pin", "escapement", "Circle of the impulse pin", 0.55, 0.2, 3, "mm", "Its radius"),

    _n("b_r", "balance", "Radius of the balance", 4.3, 1, 20, "mm"), _n("b_wide", "balance", "Width of the rim", 0.5, 0.1, 4, "mm"), _n("b_high", "balance", "Height of the rim", 0.42, 0.1, 4, "mm"),
    _c("b_metal", "balance", "Material", "glucydur", [(k, v[0]) for k, v in METALS.items()]), _n("b_arms", "balance", "Arms", 3, 2, 6, "", whole=True), _n("b_pivot", "balance", "Diameter of the pivots", 0.1, 0.05, 1, "mm"),

    _c("h_metal", "hairspring", "Material", "alloy", [(k, v[0]) for k, v in SPRINGS.items()]), _n("h_wide", "hairspring", "Width", 0.13, 0.03, 2, "mm"), _n("h_thick", "hairspring", "Thickness", 0.032, 0.008, 0.3, "mm"),
    _n("h_long", "hairspring", "Length (0: as the beat needs)", 0, 0, 2000, "mm"), _n("h_in", "hairspring", "Inner radius", 0.6, 0.2, 5, "mm"), _n("h_out", "hairspring", "Outer radius", 2.7, 0.8, 15, "mm"),
    _n("index", "hairspring", "Regulator", 0.0, -5, 5, "mm", "Above 0 the pins shorten the spring: the watch runs faster"),
    _n("h_pins", "hairspring", "From the pins to the stud", 2.5, 0, 20, "mm", "0: no regulator pins, the balance swings free (free sprung)"), _n("h_play", "hairspring", "Play between the pins", 0, 0, 90, "°", "The spring touches neither pin for this turn of the balance to each side: slow at small amplitudes"),

    _n("train_loss", "losses", "Lost at each pair of wheels", 4, 0, 30, "%"), _n("rub", "losses", "Friction of the pivots", 0.13, 0, 0.6, "", "Coefficient, steel on ruby with oil"), _n("rub_stone", "losses", "Friction of the stones", 0.1, 0, 0.6),
    _n("end", "losses", "Rubbing radius lying flat", 35, 0, 100, "%", "Lying, the balance turns on the rounded end of one pivot: this share of its radius"), _n("escape_loss", "losses", "Lost in the impulse", 35, 0, 80, "%", "Sliding on the stones, and the escape wheel that has to catch up. An estimate; 30 to 40 gives usual amplitudes"),
    _n("q", "losses", "Quality in the air", 320, 50, 2000, "", "Of the balance and hairspring alone, without pivots and lever"),

    _n("z_cannon", "motion", "Cannon pinion", 12, 8, 40, "teeth", whole=True), _n("z_minute", "motion", "Minute wheel", 36, 12, 120, "teeth", whole=True), _n("z_minute_p", "motion", "Minute pinion", 10, 8, 40, "teeth", whole=True),
    _n("z_hour", "motion", "Hour wheel", 40, 12, 120, "teeth", whole=True), _n("m_motion", "motion", "Module at the cannon pinion", 0.1, 0.04, 1, "mm"),

    _n("shock", "strength", "Knock", 3000, 0, 20000, "g", "How many times its weight each part feels. A fall of 1 m on wood is about 3000, an estimate"),
    _c("shock_proof", "strength", "Jewels of the balance", "spring", [("spring", "In springs (shock protection)"), ("none", "Fixed")], "In springs they give way in a knock until the thick part of the staff meets its stop"),
    _n("shock_give", "strength", "A pivot carries then", 0.4, 0.01, 20, "N", "The force of the jewel's spring when the staff meets its stop: an estimate"), _n("fillet", "strength", "Rounding at the pivots", 0.03, 0, 0.5, "mm", "The hollow where a pivot meets its arbor. A sharp corner breaks sooner. 0: not counted"),

    _n("a_barrel", "layout", "Barrel", 90, -360, 360, "°", "Direction from the centre, seen from above"), _n("a_third", "layout", "Third wheel, from the centre", 0, -360, 360, "°"), _n("a_fourth", "layout", "Fourth wheel, from the third", 0, -360, 360, "°"),
    _n("a_escape", "layout", "Escape wheel, from the fourth", 0, -360, 360, "°"), _n("a_lever", "layout", "Lever and balance, from the escape wheel", 0, -360, 360, "°"), _n("plate", "layout", "Radius of the plate (0: as needed)", 0, 0, 200, "mm"),
]
BY = {f["name"]: f for f in FIELDS}
ANGLES = ("a_barrel", "a_third", "a_fourth", "a_escape", "a_lever")


class Wrong(ValueError):
    """What cannot be built, and the setting it is about."""

    def __init__(self, field: str, text: str) -> None:
        super().__init__(text)
        self.field = field


def checked(doc: dict[str, Any]) -> dict[str, Any]:
    """All settings of a design, those that are not given at their first value."""
    given = doc.get("settings") or {}
    if not isinstance(given, dict):
        raise Wrong("", "the settings of this watch cannot be read")
    strange = set(given) - set(BY)
    if strange:
        raise Wrong(sorted(strange)[0], f"there is no setting {sorted(strange)[0]!r}")
    p = {}
    for f in FIELDS:
        v = given.get(f["name"], f["first"])
        if f["type"] == "choice":
            if v not in [o[0] for o in f["options"]]:
                raise Wrong(f["name"], f"{f['title']}: {v!r} is not one of the choices")
        else:
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise Wrong(f["name"], f"{f['title']}: this is no number") from None
            if not (f["low"] <= v <= f["high"]):                 # also catches what is not a number
                raise Wrong(f["name"], f"{f['title']}: between {f['low']:g} and {f['high']:g} {f['unit']}".rstrip())
            if f["whole"]:
                if v != int(v):
                    raise Wrong(f["name"], f"{f['title']}: a whole number")
                v = int(v)
        p[f["name"]] = v
    return p


def second_moment(shape: Any) -> float:
    """Of a flat shape about (0, 0), mm⁴."""
    from ..gears.solids import flat
    t = flat(shape)
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    area = ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])) / 2
    dot = lambda u, v: (u * v).sum(1)                                            # noqa: E731
    return float((area / 6 * (dot(a, a) + dot(b, b) + dot(c, c) + dot(a, b) + dot(b, c) + dot(c, a))).sum())


def balance_shape(p: dict[str, Any]) -> Any:
    r, w = p["b_r"], p["b_wide"]
    if r - w < 0.45 * r:
        raise Wrong("b_wide", "the rim leaves no room for the arms of the balance")
    ring = shapely.difference(shapely.Point(0, 0).buffer(r, 96), shapely.Point(0, 0).buffer(r - w, 96))
    arms = [shapely.LineString([(0, 0), ((r - w / 2) * math.cos(a), (r - w / 2) * math.sin(a))]).buffer(0.055 * r, cap_style="flat") for a in (math.pi / 2 + 2 * math.pi * k / p["b_arms"] for k in range(p["b_arms"]))]
    return shapely.difference(shapely.union_all([ring, *arms, shapely.Point(0, 0).buffer(0.13 * r, 48)]), shapely.Point(0, 0).buffer(staff(p), 32))


def staff(p: dict[str, Any]) -> float:
    return max(0.16, 1.6 * p["b_pivot"])


ARM = 0.16                                                   # mm: how thick the arms of the balance are


def levels(p: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """From where to where each part reaches in height. The top of the main plate is 0."""
    tall = 0.5 + p["s_wide"]
    top = 0.2 + tall
    rim = 1.42
    made = {"barrel": (0.2, top), "barrel_teeth": (0.2, 0.55), "center_p": (0.12, 0.7), "center": (top + 0.15, top + 0.35), "third_p": (top + 0.02, top + 0.5), "third": (0.25, 0.43), "fourth_p": (0.15, 0.62),
            "fourth": (1.05, 1.2), "escape_p": (0.95, 1.32), "escape": (0.3, 0.45), "lever": (0.28, 0.47), "roller": (0.6, 0.72), "pallet_bridge": (0.66, 0.92),
            "balance": (rim, rim + p["b_high"]), "hairspring": (rim + p["b_high"] + 0.22, rim + p["b_high"] + 0.22 + p["h_wide"])}
    made["bridge"] = (b := max(top + 0.6, made["hairspring"][1] + 0.3), b + 0.7)
    return made


PLATE = 1.2                                                  # mm: how thick the main plate is


@lru_cache(maxsize=256)
def _inertia(r: float, wide: float, high: float, arms: int, metal: str, pivot: float) -> tuple[float, float]:
    p = {"b_r": r, "b_wide": wide, "b_arms": arms, "b_pivot": pivot}
    shape, rho = balance_shape(p), METALS[metal][1]
    ring = shapely.difference(shapely.Point(0, 0).buffer(r, 96), shapely.Point(0, 0).buffer(r - wide, 96))
    thin = min(ARM, high)
    inner = shapely.difference(shape, ring)
    mass = rho * 1e-6 * (ring.area * high + inner.area * thin) + STEEL * 1e-6 * math.pi * staff(p) ** 2 * 2.6                 # kg
    return rho * 1e-12 * (second_moment(ring) * high + second_moment(inner) * thin), mass                                     # mm⁵ · g/cm³ = 1e-12 kg·m²


@lru_cache(maxsize=64)
def _lever_inertia(lever: Lever) -> float:
    shape = shapely.affinity.translate(shapely.union_all([lever.lever()]), 0, -lever.made["far"])
    return STEEL * 1e-12 * second_moment(shape) * 0.19


def lever_of(p: dict[str, Any]) -> Lever:
    try:
        return Lever(p["z_escape"], p["e_r"], p["lift"], p["impulse"], p["lock"], p["run"], p["draw"], p["drop"], p["tooth"] / 100, p["share"] / 100, p["pin"])
    except ValueError as error:
        raise Wrong("drop", str(error)) from None


def trained(p: dict[str, Any]) -> dict[str, Any]:
    """Ratios and beat. Speeds in turns an hour."""
    to_fourth = p["z_center"] / p["z_third_p"] * p["z_third"] / p["z_fourth_p"]
    escape = to_fourth * p["z_fourth"] / p["z_escape_p"]
    return {"barrel": p["z_center_p"] / p["z_barrel"], "fourth": to_fourth, "escape": escape, "beats": 2 * p["z_escape"] * escape, "hz": p["z_escape"] * escape / 3600, "ratio": p["z_barrel"] / p["z_center_p"] * escape,
            "hour": p["z_minute"] / p["z_cannon"] * p["z_hour"] / p["z_minute_p"]}


def beat_of(p: dict[str, Any], lever: Lever, torque: float) -> tuple[tuple[float, float, float, float, float], ...]:
    """What the lever does to the balance in each beat with this torque (N·m) at the escape wheel."""
    m, rows = lever.made, []
    spots = np.linspace(-m["beta"], m["beta"], 400)
    at = -lever.of_balance(spots)
    for way, t in zip((-1, 1), lever.table()):
        # the lever's angle grows while the balance turns back, and the other way round
        x = lambda phi, s=-way: float(np.interp(s * phi, at, spots)) + m["beta"]                          # noqa: E731
        u, off = x(t["unlocked"]), x(t["off"])
        slide = m["arm"] * (m["swing"] - abs(t["unlocked"]))
        rows.append((u, torque * (t["recoil"] + p["rub_stone"] * p["dry"] * slide / lever.r), u, off, torque * t["impulse"] * (1 - p["escape_loss"] / 100)))
    return tuple(rows)


class Watch:
    """A design, worked out. ``at(...)``: how it goes in another state."""

    def __init__(self, doc: dict[str, Any]) -> None:
        self.doc, self.p = doc, checked(doc)
        p = self.p
        self.train = trained(p)
        for a, b in (("z_center_p", "z_barrel"), ("z_third_p", "z_center"), ("z_fourth_p", "z_third"), ("z_escape_p", "z_fourth")):
            try:
                teeth.pinion(p[a], p[b], 1.0)
            except ValueError as error:
                raise Wrong(a, str(error)) from None
        self.lever = lever_of(p)
        try:
            self.table = self.lever.table()
        except ValueError as error:
            raise Wrong("lock", str(error)) from None
        self.inertia, self.mass = _inertia(p["b_r"], p["b_wide"], p["b_high"], p["b_arms"], p["b_metal"], p["b_pivot"])
        self.barrel_r = p["m_barrel"] * (p["z_barrel"] / 2 - teeth.leaf(p["z_center_p"]) / 2 - teeth.CLEAR) - 0.1       # outside, above the teeth
        self.room = self.barrel_r - max(0.2, 0.05 * self.barrel_r)
        if p["s_arbor"] + 1 > self.room:
            raise Wrong("s_arbor", "the arbor leaves no room for the spring in the barrel")
        try:
            self.spring = physics.mainspring(p["s_wide"], p["s_thick"], p["s_long"], p["s_arbor"], self.room, p["s_stiff"], p["s_strong"], p["s_loss"] / 100)
        except ValueError as error:
            raise Wrong("s_long", str(error)) from None
        if p["h_out"] <= p["h_in"] + 0.3:
            raise Wrong("h_out", "the hairspring needs more room between its inner and outer radius")
        self.fresh = {"wound": 100.0, "position": "du", "warm": 22.0, "beat_error": 0.0, "unbalance": 0.0, "unbalance_at": 0.0, "stuck": 0.0, "dry": 1.0, "index": 0.0}
        self.length = p["h_long"] or self._length()
        coils = self.length / math.pi / (p["h_in"] + p["h_out"])
        self.coils, gap = coils, (p["h_out"] - p["h_in"]) / coils
        if gap < 1.6 * p["h_thick"]:
            raise Wrong("h_thick" if not p["h_long"] else "h_long", f"the hairspring needs {self.length:.0f} mm and its coils would touch: make it thinner or give it a larger outer radius")
        if coils < 2:
            raise Wrong("h_thick", f"the hairspring would have only {coils:.1f} coils: make it thicker")

    # -- balance and springs ---------------------------------------------------------------------------------------------------------------
    def _stiffness(self, length: float, warm: float) -> float:
        _, e, soft, grow = SPRINGS[self.p["h_metal"]]
        p = self.p
        return e * 1e9 * p["h_wide"] * 1e-3 * (p["h_thick"] * 1e-3) ** 3 / 12 / (length * 1e-3) * (1 + (soft + 3 * grow) * 1e-6 * (warm - 22))

    def _length(self) -> float:
        """The length that makes the watch run right when it lies dial up, fully wound, clean, at 22 °C."""
        long = self._stiffness(1.0, 22) / (self.inertia * (2 * math.pi * self.train["hz"]) ** 2)
        for _ in range(4):
            self.length = long
            found = self.at(**self.fresh)
            if found["rate"] is None:
                break
            long *= (1 + found["rate"] / physics.DAY) ** 2
        return long

    def heard(self) -> float:
        """The lift angle from the first sound of a beat (the pin meets the fork) to the last one (a tooth drops on a stone), degrees."""
        return float(np.mean([q[3] for q in beat_of(self.p, self.lever, 1.0)])) / RAD

    def torque(self, wound: float) -> tuple[float, float]:
        """N·mm at the barrel and N·m at the escape wheel, with so much (0 to 1) of the turns left."""
        m = self.spring["torque"](wound * self.spring["turns"])
        return m, m * 1e-3 * (1 - self.p["train_loss"] / 100) ** 4 / self.train["ratio"]

    def balance(self, **state: Any) -> physics.Balance:
        p = {**self.p, **state}
        _, torque = self.torque(p["wound"] / 100)
        grow = METALS[p["b_metal"]][2] * 1e-6
        inertia = self.inertia * (1 + 2 * grow * (p["warm"] - 22))
        pins = p["h_pins"]
        active = self.length * (1 - p["stuck"] / 100) - (p["index"] if pins else 0.0)
        if active <= 1:
            raise Wrong("index", "the regulator leaves nothing of the hairspring")
        k = self._stiffness(active, p["warm"])
        m, upright, down = self.lever.made, physics.POSITIONS[p["position"]][1], physics.POSITIONS[p["position"]][2]
        radius = p["b_pivot"] / 2 * 1e-3 * (p["end"] / 100 if upright else 1.0)
        geared = self.lever.pin * (m["to_balance"] * math.cos(m["beta"]) - self.lever.pin) / (m["to_balance"] ** 2 + self.lever.pin ** 2 - 2 * m["to_balance"] * self.lever.pin * math.cos(m["beta"]))
        heavy = 0.0 if upright else p["unbalance"] * 1e-9 * 1e-2 * physics.G
        return physics.Balance(inertia=inertia, stiffness=k, air=inertia * math.sqrt(k / inertia) / p["q"], rub=p["rub"] * p["dry"] * self.mass * physics.G * radius, beats=beat_of(p, self.lever, torque), lift=p["lift"] * RAD,
                               kick=_lever_inertia(self.lever) * geared ** 2 / inertia, off=p["beat_error"] * RAD, poise=heavy, poise_at=(p["unbalance_at"] - down) * RAD,
                               play=p["h_play"] * RAD if pins else 0.0, softer=pins / (active + pins) if pins and p["h_play"] else 0.0)

    def at(self, **state: Any) -> dict[str, Any]:
        b = self.balance(**state)
        return {**physics.steady(b, self.train["hz"]), "balance": b}

    def reserve(self, points: int = 0) -> dict[str, Any]:
        """Hours until the watch stops, lying dial up, from fully wound on; and the course meanwhile."""
        whole = self.spring["turns"] / self.train["barrel"]
        goes = lambda w: self.at(wound=100 * w, position="du")["amplitude"] is not None                        # noqa: E731
        if not goes(1.0):
            return {"hours": 0.0, "whole": whole, "rows": []}
        low, high = 0.0, 1.0
        if goes(0.0):
            high = 0.0
        else:
            for _ in range(14):
                mid = (low + high) / 2
                low, high = (low, mid) if goes(mid) else (mid, high)
        rows = []
        for w in np.linspace(1, high, points) if points else ():
            lie, hang = self.at(wound=100 * w, position="du"), self.at(wound=100 * w, position="cd")
            rows.append({"hour": (1 - w) * whole, "torque": self.torque(w)[0], "du": _deg(lie["amplitude"]), "cd": _deg(hang["amplitude"]), "rate_du": lie["rate"], "rate_cd": hang["rate"]})
        return {"hours": (1 - high) * whole, "whole": whole, "rows": rows}

    def regulated(self) -> float:
        """Where the regulator has to stand so that the mean of the six positions is right, mm."""
        if not self.p["h_pins"]:
            raise Wrong("h_pins", "this watch has no regulator: change the length of its hairspring")
        index = self.p["index"]
        for _ in range(4):
            rates = [self.at(position=k, index=index)["rate"] for k in physics.POSITIONS]
            if None in rates:
                raise Wrong("wound", "the watch stops in one of the positions: it cannot be regulated like this")
            index -= float(np.mean(rates)) / physics.DAY * 2 * (self.length * (1 - self.p["stuck"] / 100) - index)
        if abs(index) > BY["index"]["high"]:
            raise Wrong("index", f"the regulator would have to move by {index:.1f} mm, which is more than it can: look for the fault first")
        return round(index, 5)

    def day(self, plan: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """What the watch gains (+) or loses in a day: wound fully in the morning, then hour by hour as ``plan`` says."""
        plan = plan or PLAN
        whole, hour, sum_, rows = self.spring["turns"] / self.train["barrel"], 0.0, 0.0, []
        for step in plan:
            n = max(1, round(step["hours"]))
            for _ in range(n):
                wound = 100 * max(0.0, 1 - (hour + step["hours"] / n / 2) / whole)
                rate = self.at(wound=wound, position=step["position"], warm=step["warm"])["rate"]
                if rate is None:
                    return {"gain": None, "stops": hour, "rows": rows}
                hour += step["hours"] / n
                sum_ += rate * step["hours"] / n / 24
                rows.append({"hour": hour, "gain": sum_, "position": step["position"]})
        return {"gain": sum_, "stops": None, "rows": rows}

    # -- where the parts stand ---------------------------------------------------------------------------------------------------------------
    def distances(self) -> dict[str, float]:
        p = self.p
        return {"barrel": p["m_barrel"] * (p["z_barrel"] + p["z_center_p"]) / 2, "third": p["m_center"] * (p["z_center"] + p["z_third_p"]) / 2, "fourth": p["m_third"] * (p["z_third"] + p["z_fourth_p"]) / 2,
                "escape": p["m_fourth"] * (p["z_fourth"] + p["z_escape_p"]) / 2, "pallets": self.lever.made["far"], "balance": self.lever.made["far"] + self.lever.made["to_balance"]}

    def places(self, angles: Any = None) -> dict[str, np.ndarray]:
        a = np.asarray([self.p[k] for k in ANGLES] if angles is None else angles, float) * RAD
        d, way = self.distances(), [np.stack([np.cos(a[..., k]), np.sin(a[..., k])], -1) for k in range(5)]
        side, out = np.stack([-way[4][..., 1], way[4][..., 0]], -1), self.lever.made["arm"] + 1.25                 # the lever's bridge stands beside it
        third = d["third"] * way[1]
        fourth = third + d["fourth"] * way[2]
        escape = fourth + d["escape"] * way[3]
        return {"center": np.zeros_like(third), "barrel": d["barrel"] * way[0], "third": third, "fourth": fourth, "escape": escape, "pallets": (pallets := escape + d["pallets"] * way[4]), "balance": escape + d["balance"] * way[4],
                **{f"{k}_{s}": pallets + 0.55 * u * way[4] + (1 if s == "b" else -1) * v * side for k, u, v in (("foot", 1, out), ("strap", 0.5, out / 2)) for s in "ab"}}

    def arbor(self, name: str) -> float:
        """The radius of an arbor beside its pinion: never thicker than the ground between the leaves, where the wheel's tips go."""
        p = self.p
        if name in ("barrel", "balance"):
            return p["s_arbor"] if name == "barrel" else staff(p)
        leaves, wheel, m = {"center": ("z_center_p", "z_barrel", "m_barrel"), "third": ("z_third_p", "z_center", "m_center"), "fourth": ("z_fourth_p", "z_third", "m_third"), "escape": ("z_escape_p", "z_fourth", "m_fourth")}[name]
        ground = p[m] * (p[leaves] / 2 - teeth.high(p[wheel], p[leaves]) - teeth.CLEAR)
        if ground < (0.3 if name == "center" else 0.09):
            raise Wrong(m, f"the {name} pinion is too thin for its arbor ({2 * ground:.2f} mm): give it more leaves or a larger module")
        return min(ground, 0.45 if name == "center" else 0.24)

    def discs(self) -> list[tuple[str, str, float, float, float]]:
        """(part, where it stands, radius, from, to): the room that each part takes while it moves."""
        p, z, r = self.p, levels(self.p), {}
        for name, (w, q, m) in {"barrel_teeth": ("z_barrel", "z_center_p", "m_barrel"), "center": ("z_center", "z_third_p", "m_center"), "third": ("z_third", "z_fourth_p", "m_third"), "fourth": ("z_fourth", "z_escape_p", "m_fourth")}.items():
            r[name], r[{"barrel_teeth": "center_p", "center": "third_p", "third": "fourth_p", "fourth": "escape_p"}[name]] = teeth.radius(p[w], p[q], p[m])
        far = self.lever.r + self.lever.share * self.lever.impulse * RAD * self.lever.made["arm"]
        top = z["bridge"][0]
        rows = [("barrel", "barrel", self.barrel_r, *z["barrel"]), ("barrel_teeth", "barrel", r["barrel_teeth"], *z["barrel_teeth"]), ("center_p", "center", r["center_p"], *z["center_p"]), ("center", "center", r["center"], *z["center"]),
                ("third_p", "third", r["third_p"], *z["third_p"]), ("third", "third", r["third"], *z["third"]), ("fourth_p", "fourth", r["fourth_p"], *z["fourth_p"]), ("fourth", "fourth", r["fourth"], *z["fourth"]),
                ("escape_p", "escape", r["escape_p"], *z["escape_p"]), ("escape", "escape", far, *z["escape"]), ("lever", "pallets", self.lever.made["arm"] + 0.55, *z["lever"]), ("pallet_bridge", "pallets", 0.6, *z["pallet_bridge"]),
                ("balance", "balance", p["b_r"], *z["balance"]), ("roller", "balance", self.lever.pin + 0.25, 0.2, z["roller"][1]), ("hairspring", "balance", p["h_out"] + 0.35, z["hairspring"][0] - 0.1, top)]
        rows += [(f"{k}_staff", k, self.arbor(k), 0.0, top) for k in ("barrel", "center", "third", "fourth", "escape", "balance")]
        rows += [(f"bridge_{k}_{s}", f"{k}_{s}", 0.56 if k == "foot" else 0.42, 0.0 if k == "foot" else z["pallet_bridge"][0], z["pallet_bridge"][1] + 0.1) for k in ("foot", "strap") for s in "ab"]
        return rows


_TOUCH = {frozenset(q) for q in (("barrel_teeth", "center_p"), ("center", "third_p"), ("third", "fourth_p"), ("fourth", "escape_p"), ("escape", "lever"), ("lever", "roller"), ("lever", "balance_staff"), ("barrel_teeth", "center_staff"), ("center", "third_staff"), ("third", "fourth_staff"), ("fourth", "escape_staff"))}
PLAN = [{"hours": 4, "position": "cd", "warm": 32}, {"hours": 3, "position": "du", "warm": 32}, {"hours": 4, "position": "cl", "warm": 32}, {"hours": 3, "position": "cu", "warm": 32}, {"hours": 2, "position": "dd", "warm": 32}, {"hours": 8, "position": "du", "warm": 20}]
NAMES = {"barrel": "the barrel", "barrel_teeth": "the barrel", "center_p": "the centre pinion", "center": "the centre wheel", "third_p": "the third pinion", "third": "the third wheel", "fourth_p": "the fourth pinion", "fourth": "the fourth wheel", "escape_p": "the escape pinion",
         "escape": "the escape wheel", "lever": "the lever", "pallet_bridge": "the lever's bridge", "balance": "the balance", "roller": "the roller", "hairspring": "the hairspring", "barrel_staff": "the barrel's arbor", "center_staff": "the centre arbor", "third_staff": "the third arbor",
         "fourth_staff": "the fourth arbor", "escape_staff": "the escape arbor", "balance_staff": "the balance staff", **{f"bridge_{k}_{s}": "the lever's bridge" for k in ("foot", "strap") for s in "ab"}}


def _deg(v: float | None) -> float | None:
    return None if v is None else v / RAD


def pairs(watch: Watch, gap: float = 0.12) -> list[tuple[str, str, str, str, float]]:
    """Which parts could run into each other: those at the same height on different arbors."""
    rows, made = watch.discs(), []
    for i, (a, pa, ra, a0, a1) in enumerate(rows):
        for b, pb, rb, b0, b1 in rows[i + 1:]:
            if pa != pb and not (a.startswith("bridge_") and b.startswith("bridge_")) and not {a, b} & {"lever", "pallet_bridge"} & {a if b.startswith("bridge_") else b} and min(a1, b1) - max(a0, b0) > -0.04 and frozenset((a, b)) not in _TOUCH:
                made.append((a, b, pa, pb, ra + rb + gap))
    return made


def crowded(watch: Watch) -> list[tuple[str, str, float]]:
    """(part, part, by how much too near in mm)."""
    at = watch.places()
    rows = [(a, b, need - 0.12 - float(np.hypot(*(at[pa] - at[pb])))) for a, b, pa, pb, need in pairs(watch)]
    return [q for q in rows if q[2] > 1e-6]


def arranged(watch: Watch, tries: int = 60000) -> dict[str, float]:
    """Directions with which nothing touches and the watch is small. The barrel stays where it is."""
    from scipy.optimize import minimize
    rows, near = watch.discs(), pairs(watch)
    first = watch.p["a_barrel"]
    reach: dict[str, float] = {}
    for _, at, r, _, _ in rows:
        reach[at] = max(reach.get(at, 0.0), r)

    def cost(a: np.ndarray) -> np.ndarray:
        at = watch.places(np.concatenate([np.full((*a.shape[:-1], 1), first), a], -1))
        far = np.max([np.hypot(*np.moveaxis(at[k], -1, 0)) + r for k, r in reach.items()], axis=0)
        over = sum(np.maximum(0, need - np.hypot(*np.moveaxis(at[pa] - at[pb], -1, 0))) for _, _, pa, pb, need in near)
        small = np.maximum(0, 4.2 - np.hypot(*np.moveaxis(at["fourth"], -1, 0)))                       # the seconds need a dial of their own
        return far + 12 * over + 2 * small
    a = np.random.default_rng(7).uniform(0, 360, (tries, 4))
    worth = cost(a)
    best = min((minimize(lambda v: float(cost(v)), a[k], method="Nelder-Mead", options={"xatol": 0.02, "fatol": 1e-4, "maxiter": 900}) for k in np.argsort(worth)[:10]), key=lambda q: q.fun)
    return dict(zip(ANGLES, [first, *(round(float(v) % 360, 2) for v in best.x)]))


def notes(watch: Watch, now: dict[str, Any]) -> list[dict[str, str]]:
    p, t, rows = watch.p, watch.train, []
    say = lambda field, text, level="warning": rows.append({"field": field, "text": text, "level": level})          # noqa: E731
    if now["amplitude"] is None:
        say("wound", "the watch stands still: the escape wheel gives the balance less energy than it loses")
    else:
        a = now["amplitude"] / RAD
        if a > 360 - p["lift"] / 2 - 8:
            say("s_thick", f"at {a:.0f}° the impulse pin knocks against the outside of the fork: the watch gallops. It needs a weaker mainspring or a heavier balance")
        elif a < 200:
            say("wound", f"{a:.0f}° is a small amplitude: shocks and unbalance disturb the rate more")
        if now["error"] > 0.8:
            say("beat_error", f"the beat error is {now['error']:.1f} ms; below 0.6 ms is usual")
    for a, b, by in crowded(watch)[:4]:
        say("a_third", f"{NAMES[a]} and {NAMES[b]} run into each other by {by:.2f} mm: press Arrange")
    if abs(t["fourth"] - 60) > 1e-9:
        say("z_third", f"the fourth wheel turns {t['fourth']:.2f} times an hour, so its hand shows no seconds: that takes 60")
    if abs(t["hour"] - 12) > 1e-9:
        say("z_hour", f"the hour hand goes round once in {t['hour']:.2f} hours instead of 12")
    if not 0.42 <= watch.spring["fill"] <= 0.6:
        say("s_long", f"the mainspring fills {100 * watch.spring['fill']:.0f} % of the barrel; about half gives the most turns", "info")
    if p["s_arbor"] < 8 * p["s_thick"]:
        say("s_arbor", "the arbor is thin for this spring: the inner coils may break")
    for a, b in (("z_center_p", "z_barrel"), ("z_third_p", "z_center"), ("z_fourth_p", "z_third"), ("z_escape_p", "z_fourth")):
        if teeth.holds(p[b], p[a]) < 0.8:
            say(a, f"{p[a]} leaves: a tooth lets go early and the next one takes over with a small jump. 8 leaves or more run more evenly", "info")
    return rows


def facts(watch: Watch, now: dict[str, Any], reserve: dict[str, Any]) -> list[dict[str, Any]]:
    p, t, s = watch.p, watch.train, watch.spring
    pull, at_escape = watch.torque(p["wound"] / 100)
    a, d, table = now["amplitude"], watch.distances(), watch.table
    parts = now["parts"]
    both = lambda k: float(np.mean([q[k] for q in table])) / RAD                                                 # noqa: E731
    return [{"title": "Now", "rows": [["Amplitude", a and a / RAD, "°"], ["Rate", now["rate"], "s/day"], ["Beat error", now["error"], "ms"], ["Power at the balance", now["power"] * 1e6, "µW"], ["Quality of the balance", now["q"], ""]]},
            {"title": "What moves the rate", "rows": [["Lever", parts.get("lever"), "s/day"], ["Unbalance", parts.get("poise"), "s/day"], ["Play at the pins", parts.get("pins"), "s/day"], ["Air", parts.get("air"), "s/day"]]},
            {"title": "Train", "rows": [["Beats an hour", t["beats"], ""], ["Frequency", t["hz"], "Hz"], ["Barrel: one turn in", 1 / t["barrel"], "h"], ["Fourth wheel: one turn in", 3600 / t["fourth"], "s"], ["Escape wheel: one turn in", 3600 / t["escape"], "s"], ["Barrel to escape wheel", t["ratio"], ": 1"]]},
            {"title": "Mainspring", "rows": [["Power reserve", reserve["hours"], "h"], ["Turns of the barrel", s["turns"], ""], ["Torque now", pull, "N·mm"], ["Torque, wound and run down", [s["torque"](s["turns"]), s["torque"](0)], "N·mm"], ["Torque at the escape wheel", at_escape * 1e6, "µN·m"], ["Energy", s["energy"], "J"], ["Fills the barrel by", 100 * s["fill"], "%"], ["Stress, fully wound", s["stress"], "MPa"]]},
            {"title": "Escapement, from its shapes", "rows": [["Impulse of the wheel", both("impulse"), "°"], ["Drop", both("drop"), "°"], ["Recoil when unlocking", both("recoil"), "°"], ["Swing of the lever", 2 * watch.lever.made["swing"] / RAD, "°"], ["Stones span", watch.lever.made["over"], "teeth"], ["Lift angle for a timing machine", watch.heard(), "°"]]},
            {"title": "Balance and hairspring", "rows": [["Inertia", watch.inertia * 1e10, "mg·cm²"], ["Mass", watch.mass * 1e6, "mg"], ["Length of the hairspring", watch.length, "mm"], ["Coils", watch.coils, ""], ["1 mm at the regulator", physics.DAY / 2 / watch.length, "s/day"]]},
            {"title": "Distances", "rows": [["Centre to barrel", d["barrel"], "mm"], ["Centre to third", d["third"], "mm"], ["Third to fourth", d["fourth"], "mm"], ["Fourth to escape wheel", d["escape"], "mm"], ["Escape wheel to lever", d["pallets"], "mm"], ["Lever to balance", watch.lever.made["to_balance"], "mm"]]}]


def fitted(settings: dict[str, Any], degrees: float = 300.0) -> dict[str, float]:
    """The balance's rim and the hairspring that go with the power of the train: this amplitude lying flat and fully wound, and about 13 coils."""
    def tried(high: float) -> tuple[Watch, float]:
        s = {**settings, "b_high": high, "h_long": 0}
        p = checked({"settings": s})
        k = _inertia(p["b_r"], p["b_wide"], high, p["b_arms"], p["b_metal"], p["b_pivot"])[0] * (2 * math.pi * trained(p)["hz"]) ** 2
        long = 13 * math.pi * (p["h_in"] + p["h_out"])
        s["h_thick"] = round(1e3 * (k * 12 * long * 1e-3 / (SPRINGS[p["h_metal"]][1] * 1e9 * p["h_wide"] * 1e-3)) ** (1 / 3), 4)
        return (w := Watch({"settings": s})), (w.at(**w.fresh)["amplitude"] or 0.0) / RAD
    low, high = BY["b_high"]["low"], 1.2
    if tried(low)[1] < degrees:
        raise Wrong("b_r", f"the train is too weak for {degrees:.0f}°: make the balance smaller or the mainspring stronger")
    if tried(high)[1] > degrees:
        raise Wrong("b_r", f"the train is too strong for {degrees:.0f}°: make the balance larger or the mainspring weaker")
    for _ in range(14):
        mid = (low + high) / 2
        low, high = (mid, high) if tried(mid)[1] > degrees else (low, mid)
    p = tried(round(low, 3))[0].p
    return {"b_high": p["b_high"], "h_thick": p["h_thick"], "h_long": 0}


#: made for this program, not copies of any maker's movement
EXAMPLES: dict[str, dict[str, Any]] = {
    "Modern, 28 800": {},
    "Classic, 18 000": {"z_fourth": 80, "z_escape": 15, "b_r": 5.0, "pin": 0.65, "h_out": 3.0, "m_fourth": 0.08, "s_thick": 0.085, "s_wide": 1.1, "s_long": 360, "s_arbor": 1.1},
    "Quick, 36 000": {"z_fourth": 120, "b_r": 3.7, "m_fourth": 0.06}}


@lru_cache(maxsize=8)
def example(name: str) -> dict[str, Any]:
    """An example with a balance that fits its train and with its parts arranged."""
    s = EXAMPLES[name]
    s = {**s, **fitted(s)}
    return {"schema": SCHEMA, "name": name, "settings": {**s, **arranged(Watch({"settings": s}))}}


def new() -> dict[str, Any]:
    return {**example("Modern, 28 800"), "name": ""}


__all__ = ["ANGLES", "BY", "EXAMPLES", "FIELDS", "GROUPS", "METALS", "PLATE", "PLAN", "SCHEMA", "SPRINGS", "Watch", "Wrong", "arranged", "balance_shape", "checked", "crowded", "example", "facts", "fitted", "levels", "new", "notes", "staff"]
