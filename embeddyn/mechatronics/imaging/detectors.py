"""Detectors built of modules (deetee.py): how many, how they stand, whether it can work, and what they see.

A design is a small document::

    {"module": "x-tile-hs", "across": 30, "along": 1, "distance": 1040, "object": 570, "kv": 120, "ma": 400, "time": 508, "body": "accreditation"}

``across``: modules side by side; ``along``: in the direction of the table or belt; ``distance``: mm from the focal spot to the detector; ``object``: mm from it to the
middle of what is looked at; ``time``: integration, us; ``belt``: m/s; ``pitch``, ``length``: choices of a line camera; ``given``: what the page does not state and the user has
from the data sheet. Tiles stand on an arc about the focal spot, everything else in a straight line.

Every number comes with its origin: ``page`` (stated by the maker), ``follows`` (from stated ones and the design), ``chosen`` (by embeddyn: then the picture shows a plausible
detector, not this one), ``given`` (by the user). Images need the tube's spectrum and the cross sections, which end at 200 keV: above 200 kV there are numbers, but no image.
Scattered rays are not in them.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from typing import Any, Mapping

import numpy as np

from . import ctbody, deetee
from .ctdetector import Ct
from .xray import OUTPUT, attenuation, _bare, leaving

GRID = np.arange(18.0, 198.1, 4.0)                               # keV
TOP_KV = 200.0
START: dict[str, Any] = {"module": "x-tile-hs", "across": 30, "along": 1, "distance": 1040.0, "object": 570.0, "kv": 120.0, "ma": 400.0, "time": 508.0, "spot": 0.9, "filter": 7.0, "body": "accreditation", "given": {}}
LINE = {"across": 1, "along": 1, "distance": 1000.0, "object": 850.0, "kv": 90.0, "ma": 5.0, "belt": 0.5, "spot": 0.8, "filter": 1.5, "body": "suitcase", "given": {}}
PANEL = {"across": 1, "along": 1, "distance": 1000.0, "object": 850.0, "kv": 60.0, "ma": 2.0, "time": 25000.0, "spot": 0.4, "filter": 1.5, "body": "food", "given": {}}
# chosen: mm of the scintillator for each kind of detector, electrons for 1 keV in it
THICK = {"tile": {"gos": 1.4, "csi": 2.0, "cdwo4": 2.0}, "line": {"gos": 0.4, "csi": 0.6, "cdwo4": 3.0}, "panel": {"gos": 0.3, "csi": 0.6, "cdwo4": 1.0}}
BACK = {"gos": 1.0, "csi": 3.0, "cdwo4": 3.0}                    # mm of the second layer of a detector with two energies
ELECTRONS = {"gos": 17.0, "csi": 22.0, "cdwo4": 6.0}
COPPER = 0.6                                                     # mm between the two layers
LACKS = {"pitch_across": "Pixel across (mm)", "pitch_along": "Pixel along (mm)", "columns": "Pixels across in a module", "rows": "Pixels along in a module", "length": "Length of a module (mm)"}
LIMITS = {"across": (1, 120), "along": (1, 16), "distance": (50.0, 20000.0), "object": (10.0, 20000.0), "kv": (20.0, 16000.0), "ma": (0.001, 2000.0), "time": (1.0, 1e7), "belt": (0.001, 30.0), "spot": (0.001, 10.0), "filter": (0.0, 50.0)}


class DetectorError(ValueError):
    """The design cannot be built as it is."""


def start(module: str) -> dict[str, Any]:
    """A design to begin with."""
    kind = _module(module)["kind"]
    out = {**(START if kind == "tile" else PANEL if kind == "panel" else LINE), "module": module, "given": {}}
    m = deetee.MODULES[module]
    if "pitches" in m:
        out["pitch"] = m["pitches"][min(1, len(m["pitches"]) - 1)]
    if "length" not in m.get("lacks", ()) and kind == "line":
        out["length"] = m["lengths"][0] if "lengths" in m else _range(m, out["pitch"])[0]
    if kind == "line" and m.get("belt"):
        out["belt"] = min(out["belt"], m["belt"])
    low, high = m.get("kv") or (None, None)
    if "fps" in m:
        out["time"] = max(out["time"], 1e6 / m["fps"])
    out["kv"] = float(max(low or 0, min(high or 1e9, out["kv"])))
    return out


def _module(ident: Any) -> dict[str, Any]:
    if ident not in deetee.MODULES:
        raise DetectorError(f"no module {ident!r}")
    return deetee.MODULES[ident]


def _range(m: Mapping[str, Any], pitch: float) -> list[float]:
    return m["range"][f"{pitch:g}"] if isinstance(m["range"], dict) else m["range"]


@dataclass(frozen=True)
class Built:
    """A design worked out."""
    design: dict[str, Any]
    module: dict[str, Any]
    columns: int                                                 # of one module, across
    rows: int
    px: float                                                    # mm, a pixel across and along
    pz: float
    origin: dict[str, str] = field(default_factory=dict)

    # -- what it is -------------------------------------------------------------------------------------------------------------
    @property
    def kind(self) -> str:
        return self.module["kind"]

    @cached_property
    def wide(self) -> float:
        """mm of one module, across"""
        return self.module["size"][0] if self.kind == "tile" and "size" in self.module else self.columns * self.px

    @property
    def across(self) -> int:
        return self.columns * self.design["across"]

    @property
    def along(self) -> int:
        return self.rows * self.design["along"]

    @cached_property
    def scintillator(self) -> str:
        return self.module.get("scintillator", "gos")

    @cached_property
    def seconds(self) -> float:
        """Of one reading. A line camera on a belt reads once for each pixel that passes, so that pixels are square."""
        d = self.design
        return self.pz / 1000 / (d["belt"] * d["distance"] / d["object"]) if self.kind == "line" else d["time"] * 1e-6

    @cached_property
    def turned(self) -> np.ndarray:
        """Tiles: degrees of each one's middle on the arc. They stand side by side, flat, the middle of each facing the focal spot."""
        n = self.design["across"]
        each = 2 * math.degrees(math.atan(self.columns * self.px / 2 / self.design["distance"]))
        return (np.arange(n) - (n - 1) / 2) * each

    @cached_property
    def places(self) -> np.ndarray:
        """mm of each column [column, (across, towards the detector)] from the focal spot"""
        d, here = self.design["distance"], (np.arange(self.columns) - (self.columns - 1) / 2) * self.px
        if self.kind != "tile":
            x = (np.arange(self.across) - (self.across - 1) / 2) * self.px
            return np.stack([x, np.full_like(x, d)], 1)
        a = np.radians(self.turned)[:, None]
        return np.stack([d * np.sin(a) + here * np.cos(a), d * np.cos(a) - here * np.sin(a)], -1).reshape(-1, 2)

    @cached_property
    def heights(self) -> np.ndarray:
        """mm of each row along the table, at the detector"""
        return (np.arange(self.along) - (self.along - 1) / 2) * self.pz

    @cached_property
    def fan(self) -> float:
        x, y = self.places[-1]
        return 2 * math.degrees(math.atan2(x, y))

    @cached_property
    def field(self) -> float:
        """mm: what every view sees whole. Tiles turn about the object: a circle; a line or panel: a width."""
        half = math.radians(self.fan / 2)
        return 2 * self.design["object"] * (math.sin(half) if self.kind == "tile" else math.tan(half))

    @cached_property
    def covers(self) -> float:
        """mm along the table, at the object"""
        return self.along * self.pz * self.design["object"] / self.design["distance"]

    # -- what it counts ---------------------------------------------------------------------------------------------------------
    @cached_property
    def energies(self) -> np.ndarray:
        """Photons that reach a pixel in one reading without an object, in each bin of GRID"""
        d = self.design
        kv = min(d["kv"], TOP_KV)
        scale = OUTPUT / float((_bare(120.0, 7.0) * np.exp(-attenuation("aluminium") * 7.0)).sum())
        photons = leaving(round(float(kv), 2), 7.0, GRID) * np.exp(-attenuation("aluminium", GRID) * d["filter"]) * scale
        # a TDI camera sees every place of the belt with all its rows; how many, no page says: 128 are chosen
        return photons * d["ma"] * self.seconds * (1000 / d["distance"]) ** 2 * self.px * self.pz * 0.81 * (128 if self.module.get("tdi") else 1)

    @cached_property
    def layers(self) -> list[np.ndarray]:
        """keV that count of a photon of each energy; two lines for a detector with two energies"""
        thick = THICK[self.kind][self.scintillator]
        stops = lambda mm: 1 - np.exp(-attenuation(self.scintillator, GRID) * mm)      # noqa: E731
        front = stops(thick)
        return [front] if not self.module.get("dual") else [front, (1 - front) * np.exp(-attenuation("copper", GRID) * COPPER) * stops(BACK[self.scintillator])]

    @cached_property
    def open(self) -> list[float]:
        """Electrons in a pixel without an object"""
        return [float((self.energies * part * GRID).sum()) * ELECTRONS[self.scintillator] for part in self.layers]

    @cached_property
    def full(self) -> float:
        """Electrons of the full scale: the open beam takes 80 % of it, as far as the module can be set so. Less than 0.5 pC is not to be had: chosen."""
        want = max(self.open) * 1.25
        low, high = self.module.get("charge", (0.5, math.inf))
        return min(max(want, low * 1e-12 / 1.602e-19), high * 1e-12 / 1.602e-19)

    @cached_property
    def noise(self) -> float:
        """Electrons of the electronics, in one reading"""
        m = self.module
        steps = 10 ** (m["range_db"] / 20) if "range_db" in m else m.get("range_steps", 16000)
        return self.full / steps

    def ct(self) -> Ct:
        """The same detector for the CT scanner (ctscanner.py)."""
        if self.kind != "tile":
            raise DetectorError(f"{self.module['name']} is no detector for the turning scanner: choose a CT tile")
        d, full = self.design, 320e-12 / 1.602e-19
        pitch = self.px / d["distance"]
        steps = 10 ** (self.module["range_db"] / 20) if "range_db" in self.module else 1e5
        return Ct(focus=d["object"], detector=d["distance"], channels=self.across, rows=self.along, row=self.pz * d["object"] / d["distance"], field=2 * d["object"] * math.sin(pitch * self.across / 2), spot=d["spot"],
                  noise=full / steps, crosstalk=self.module.get("crosstalk_most", 0.05) / 4, step=full / 2 ** min(24, self.module.get("bits", 24)), thick=THICK["tile"][self.scintillator])


def build(design: Mapping[str, Any]) -> Built:
    """Checks that a design can be worked out, and does it."""
    m = _module(design.get("module"))
    d = {**start(design["module"]), **{k: v for k, v in design.items() if v not in (None, "")}}
    for key, (low, high) in LIMITS.items():
        if key not in d:
            continue
        try:
            v = float(d[key])
        except (TypeError, ValueError):
            raise DetectorError(f"{key}: {d[key]!r} is no number") from None
        if not low <= v <= high:
            raise DetectorError(f"{key}: {v:g} is outside {low:g} to {high:g}")
        d[key] = int(v) if key in ("across", "along") else v
    if d["object"] >= d["distance"]:
        raise DetectorError("the object must be nearer to the focal spot than the detector")
    if d["body"] not in ctbody.KINDS:
        raise DetectorError(f"no object {d['body']!r}")
    given, origin = {}, {}
    for key in m.get("lacks", ()):
        try:
            given[key] = float((design.get("given") or {})[key])
        except (KeyError, TypeError, ValueError):
            raise DetectorError(f"the page of {m['name']} does not state: {', '.join(LACKS[k].lower() for k in m['lacks'])}. Fill it in from the data sheet") from None
        if not 0 < given[key] <= 10000:
            raise DetectorError(f"{LACKS[key].lower()}: {given[key]:g} cannot be")
        origin[key] = "given"
    d["given"] = given
    if m["kind"] == "line":
        px = pz = given.get("pitch_across") or float(d["pitch"])
        if "pitches" in m and px not in m["pitches"]:
            raise DetectorError(f"{m['name']} has pixels of {', '.join(f'{p:g}' for p in m['pitches'])} mm")
        long = given.get("length") or float(d["length"])
        if "length" not in given and ("lengths" in m and long not in m["lengths"] or "range" in m and not _range(m, px)[0] <= long <= _range(m, px)[1]):
            raise DetectorError(f"{m['name']} is made with " + (", ".join(f"{v:g}" for v in m["lengths"]) if "lengths" in m else "{:g} to {:g}".format(*_range(m, px))) + " mm")
        columns, rows = round(long / px), 1
    else:
        px, pz = (given.get("pitch_across"), given.get("pitch_along")) if "pitch_across" in given else m["pitch"]
        columns, rows = int(given.get("columns") or m["columns"]), int(given.get("rows") or m["rows"])
    if m["kind"] == "panel" and (d["across"], d["along"]) != (1, 1):
        raise DetectorError("a flat panel stands alone: its frame leaves a gap to the next one")
    if m["kind"] == "line" and d["along"] != 1:
        raise DetectorError("a line camera has nothing beside it along the belt")
    if columns * rows * d["across"] * d["along"] > 5e7 or columns < 1 or rows < 1:
        raise DetectorError("so many pixels cannot be")
    out = Built(d, m, columns, rows, px, pz, origin)
    if m["kind"] == "tile" and abs(out.turned[0]) + abs(out.turned[-1]) > 170:
        raise DetectorError("the arc goes more than half around the focal spot: fewer modules, or farther away")
    return out


def facts(b: Built) -> list[dict[str, str]]:
    """What the designer shows: name, value, where the number comes from."""
    d, m, out = b.design, b.module, []
    say = lambda name, value, origin: out.append({"name": name, "value": value, "origin": origin})      # noqa: E731
    page = lambda *keys: "given" if any(k in b.origin for k in keys) else "page"                           # noqa: E731
    say("Modules", f"{d['across']}" + (f" x {d['along']}" if d["along"] > 1 else ""), "design")
    say("Pixels", f"{b.across} x {b.along} = {b.across * b.along:,}".replace(",", " ") if b.along > 1 else f"{b.across}", "follows")
    say("Pixel", f"{b.px:g} x {b.pz:g} mm", page("pitch_across", "pitch_along"))
    if b.kind == "tile":
        say("Arc", f"{d['across'] * b.wide:.0f} mm, {b.fan:.1f} degrees", "follows")
        say("Seen whole when it turns", f"{b.field:.0f} mm across", "follows")
        say("Along the table, at the object", f"{b.covers:.1f} mm, rows of {b.covers / b.along:.3f} mm", "follows")
    else:
        say("Length" if b.kind == "line" else "Area", f"{b.across * b.px:.0f} mm" if b.kind == "line" else f"{b.across * b.px:.0f} x {b.along * b.pz:.0f} mm", "follows")
        say("Width of the object that fits", f"{b.field:.0f} mm", "follows")
    say("Blur of the focal spot", f"{d['spot'] * (1 - d['object'] / d['distance']):.2f} mm at the object; a pixel is {b.px * d['object'] / d['distance']:.2f} mm there", "follows")
    say("Scintillator", {"gos": "gadolinium oxysulfide", "csi": "caesium iodide", "cdwo4": "cadmium tungstate"}[b.scintillator], "page" if "scintillator" in m else "chosen")
    say("Its thickness", f"{THICK[b.kind][b.scintillator]:g} mm" + (f", {COPPER:g} mm of copper, {BACK[b.scintillator]:g} mm" if m.get("dual") else ""), "chosen")
    say("One reading", f"{b.seconds * 1e6:.0f} us" if b.seconds < 0.01 else f"{b.seconds * 1e3:.0f} ms", "follows" if b.kind == "line" else "design")
    say("Full scale", f"{b.full * 1.602e-7:.3g} pC", "follows" if "charge" in m else "chosen")
    say("Noise of the electronics", f"{b.noise:,.0f} electrons".replace(",", " "), "follows" if "range_db" in m or "range_steps" in m else "chosen")
    say("Data", f"{rate(b):.2f} Gbit/s", "follows")
    if "watts" in m:
        boards = readers(b)
        say("Power", f"{d['across'] * d['along'] * m['watts'] + (boards * m['board']['watts'] if boards else 0):.1f} W" + (" with its boards" if boards else ""), "follows")
        if boards:
            say("Boards behind them", f"{boards} x {m['board']['name']}", "follows")
    return out


def rate(b: Built) -> float:
    """Gbit/s: what CT tiles give goes out with all bits, pictures with 16"""
    bits = b.module.get("bits", 16) if b.kind == "tile" else 16
    pictures = min(1 / b.seconds, b.module.get("fps", math.inf))
    return b.across * b.along * bits * pictures * len(b.layers) / 1e9


def readers(b: Built) -> int:
    """Boards of the maker that read tiles: 2 across and 4 along at most."""
    board = b.module.get("board")
    return math.ceil(b.design["across"] / board["across"]) * math.ceil(b.design["along"] / board["along"]) if board else 0


def checks(b: Built) -> list[dict[str, str]]:
    """[{level: wrong | mind, text}]: why it would not work, and what to mind."""
    d, m, out = b.design, b.module, []
    wrong = lambda text: out.append({"level": "wrong", "text": text})      # noqa: E731
    mind = lambda text: out.append({"level": "mind", "text": text})        # noqa: E731
    low, high = m.get("kv") or (None, None)
    if low and d["kv"] < low or high and d["kv"] > high:
        wrong(f"{d['kv']:g} kV: the module is made for {f'{low:g} to ' if low else 'up to '}{high:g} kV")
    short, long = m.get("time") or (None, None)
    us = b.seconds * 1e6
    if short and us < short * 0.999 or long and us > long * 1.001:
        wrong(f"one reading takes {us:.0f} us: the module does {short:.0f}" + (f" to {long:.0f} us" if long else " us or more"))
    if b.kind == "line":
        most = (m.get("belts") or {}).get(f"{b.px:g}") or m.get("belt")
        if most and d["belt"] > most:
            wrong(f"the belt runs at {d['belt']:g} m/s: the module follows up to {most:g} m/s")
        if m.get("lines") and 1 / b.seconds > m["lines"]:
            wrong(f"{1 / b.seconds:.0f} lines a second: the module gives up to {m['lines']}")
    if "longest" in m and b.across * b.px > m["longest"]:
        wrong(f"{b.across * b.px:.0f} mm: one controller serves up to {m['longest']} mm")
    if "most" in m and d["across"] * d["along"] > m["most"]:
        wrong(f"{d['across'] * d['along']} modules: one control unit serves up to {m['most']}")
    if "fps" in m and 1 / b.seconds > m["fps"] * 1.001:
        mind(f"{1 / b.seconds:.0f} pictures a second are asked for; it gives {m['fps']:g} with all its pixels")
    if max(b.open) > 0.98 * b.full:
        wrong("the beam beside the object goes over the full scale: less current, a shorter reading or more distance")
    gbit = rate(b)
    if "link" in m:
        if gbit > m["link"] * d["across"]:
            wrong(f"{gbit:.1f} Gbit/s do not go through {d['across']} link(s) of {m['link']:g} Gbit/s")
    elif b.kind == "tile":
        fits = [c for c in deetee.COLLECTORS if gbit <= c["link"]]
        if fits:
            mind(f"{gbit:.2f} Gbit/s: one {fits[0]['name']} of the maker carries {fits[0]['link']:g}")
        else:
            mind(f"{gbit:.1f} Gbit/s: needs {math.ceil(gbit / deetee.COLLECTORS[-1]['link'])} x {deetee.COLLECTORS[-1]['name']} ({deetee.COLLECTORS[-1]['link']:g} Gbit/s each)")
    size = reach(d["body"])
    if b.kind == "tile" and size > b.field:
        mind(f"the object is {size:.0f} mm wide and the detector sees {b.field:.0f} mm whole: its edge is cut off, and the image near it is false")
    if b.kind == "tile" and size <= b.field < (under := table(d["body"])):
        mind(f"the table under the object reaches {under:.0f} mm around the axis and the detector sees {b.field:.0f} mm whole: the numbers in the image shift, most near the table. Use a narrow holder, or more modules")
    elif b.kind != "tile" and size > b.field:
        mind(f"the object is {size:.0f} mm wide, {b.field:.0f} mm fit on the detector")
    if d["kv"] > TOP_KV:
        mind("no image above 200 kV: the cross sections end there")
    return out


def length(b: Built) -> float:
    """mm: how long the object is along the belt, with a little air"""
    return 2 * max(abs(s.center[0]) + s.size[0] for s in _body(b.design["body"]).solids if s.size[0] < 800) + 30


def reach(body: str) -> float:
    """mm: the smallest circle about the axis around the object, without the table under it"""
    solids = [s for s in _body(body).solids if s.size[0] < 800]
    return 2 * max(math.hypot(s.center[1], s.center[2]) + (max(s.size[1:]) if s.kind != "box" else math.hypot(*s.size[1:])) for s in solids)


def table(body: str) -> float:
    """mm: the smallest circle about the axis around the table that is drawn with the object; 0 without one"""
    return 2 * max((math.hypot(abs(s.center[1]) + s.size[1], abs(s.center[2]) + s.size[2]) for s in _body(body).solids if s.size[0] >= 800), default=0.0)


def outline(body: str) -> list[float]:
    """[left, right, above, below] in mm from the middle, as the detector's drawing shows it from the side"""
    solids = [s for s in _body(body).solids if s.size[0] < 800]
    half = [(s.center[1], s.size[1], s.center[2], s.size[2]) for s in solids]
    return [min(y - w for y, w, _, _ in half), max(y + w for y, w, _, _ in half), max(z + h for _, _, z, h in half), min(z - h for _, _, z, h in half)]


@lru_cache(maxsize=8)
def _body(name: str) -> ctbody.Body:
    return ctbody.make(name)


@lru_cache(maxsize=8)
def _takes(name: str) -> np.ndarray:
    return np.stack([attenuation(m, GRID) for m in _body(name).materials])


def reading(b: Built, rows: np.ndarray, columns: np.ndarray, angle: float = 0.0, travel: float | np.ndarray = 0.0, rng: np.random.Generator | None = None, body: str | None = None) -> np.ndarray:
    """One reading: part of the open beam in each pixel, [layer, row, column], for the pixels asked for (numbers with fractions are between two).
    ``angle``: degrees that source and detector are turned; ``travel``: mm, the place of the object that is under the focal spot; for a line
    camera many of them, one for each row; ``rng``: with noise."""
    d, name = b.design, body if body is not None else b.design["body"]
    if d["kv"] > TOP_KV:
        raise DetectorError("no image above 200 kV: the cross sections end there")
    a = math.radians(angle)
    place = np.stack([np.interp(columns, np.arange(b.across), b.places[:, k]) for k in (0, 1)], 1)
    up, side = np.array([-math.sin(a), math.cos(a)]), np.array([math.cos(a), math.sin(a)])
    many = np.ndim(travel) > 0
    if many:
        rows = np.zeros(len(travel))
    source = np.array([0.0 if many else travel, *(d["object"] * up)])
    ray = np.empty((len(rows), len(columns), 3))
    ray[..., 0] = np.interp(rows, np.arange(b.along), b.heights)[:, None] if b.along > 1 else 0.0
    ray[..., 1:] = place[:, :1] * side - place[:, 1:] * up
    ray = ray.reshape(-1, 3)
    ray /= np.linalg.norm(ray, axis=1, keepdims=True)
    through = np.exp(-(_body(name).paths(source, ray, np.repeat(np.asarray(travel, np.float32), len(columns)) if many else 0.0) @ _takes(name)).astype(np.float32)) if name else np.ones((len(ray), len(GRID)), np.float32)
    # the focal spot has a width: what is at the object is that much blurred at the detector (the middle plane stands for all)
    blur = [d["spot"] * (d["distance"] / d["object"] - 1) / (p * max(1.0, float(np.diff(at).mean())) if len(at) > 1 else math.inf) for p, at in ((b.pz, rows if not many else [0]), (b.px, columns))]
    if max(blur) > 1:
        from scipy.ndimage import gaussian_filter
        through = gaussian_filter(through.reshape(len(rows), len(columns), -1), [*(v / math.sqrt(12) if v > 1 else 0 for v in blur), 0]).reshape(len(ray), -1)
    out = []
    for part, clear in zip(b.layers, b.open):
        k = ELECTRONS[b.scintillator]
        weight = b.energies * part * GRID * k
        mean = through @ weight
        if rng is not None:
            mean = mean + np.sqrt(through @ (weight * GRID * k) + b.noise ** 2) * rng.standard_normal(len(mean))
        mean = np.clip(np.rint(mean / b.full * 65535) * b.full / 65535 if b.kind != "tile" else mean, 0, b.full)
        out.append((mean / clear).reshape(len(rows), len(columns)))
    return np.stack(out).astype(np.float32)


def spread(count: int, most: int) -> np.ndarray:
    """Places of at most `most` pixels, even over `count`"""
    return np.arange(count, dtype=float) if count <= most else np.linspace(0, count - 1, most)


def picture(b: Built, angle: float = 0.0, seed: int = 1, most: int = 360, long: float | None = None) -> np.ndarray:
    """What the designer shows, RGB: a view of the tiles, the object as it passed the line camera, or the panel's picture."""
    rng, columns = np.random.default_rng(seed), spread(b.across, most)
    if b.kind != "line":
        return shade(reading(b, spread(b.along, most if b.kind == "panel" else 256), columns, angle, 0.0, rng), b.kind == "panel")
    half = (length(b) if long is None else long) / 2
    step = max(2 * half / most, b.pz * b.design["object"] / b.design["distance"])
    at = np.arange(-half, half, step)
    return shade(np.concatenate([reading(b, at, columns, angle, at[k:k + 48], rng) for k in range(0, len(at), 48)], 1), True)


def shade(part: np.ndarray, bright: bool) -> np.ndarray:
    """Light where much came through. Two energies make colours: orange for light elements, green for middle ones, blue for metal."""
    depth = -np.log(np.clip(part[0], 1e-4, None))
    top = max(float(np.percentile(depth, 99.5)), 0.1)
    grey = np.clip(np.exp(-min(1.8 / top, 1.5) * depth) if bright else 1 - depth / top, 0, 1)
    if len(part) == 1:
        return np.repeat((grey * 255).astype(np.uint8)[..., None], 3, 2)
    low, high = depth, -np.log(np.clip(part[1], 1e-4, None))
    from scipy.ndimage import uniform_filter
    # where little was lost, the ratio of the two is mostly noise: it is then taken from a wider neighbourhood
    wide = [uniform_filter(v, 11) for v in (low, high)]
    low, high = uniform_filter(low, 3), uniform_filter(high, 3)
    near, far = (np.where(b > 0.04, a / np.maximum(b, 0.04), 1.0) for a, b in ((low, high), wide))
    trust = np.clip(high / 0.5 - 0.4, 0, 1)
    ratio = trust * near + (1 - trust) * far
    return (255 * paint(ratio, grey, low)).astype(np.uint8)


def paint(ratio: np.ndarray, grey: np.ndarray, depth: np.ndarray) -> np.ndarray:
    tones = np.array([[1.0, 0.62, 0.15], [0.35, 0.78, 0.35], [0.25, 0.45, 1.0]])
    at = np.interp(ratio, KINDS_AT, [0, 1, 2])
    tone = np.stack([np.interp(at, [0, 1, 2], tones[:, c]) for c in range(3)], -1)
    much = np.clip(depth / 0.15, 0, 1)[..., None]
    return np.clip((1 - much) * grey[..., None] + much * (tone * (0.25 + 0.75 * grey[..., None]) + 0.25 * grey[..., None] ** 2), 0, 1)


KINDS_AT = (1.12, 1.27, 1.40)                                    # low over high: water and plastic, aluminium, steel; the test measures them
