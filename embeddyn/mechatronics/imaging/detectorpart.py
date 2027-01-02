"""A detector built of modules (detectors.py) as a part of the schematic: with its focal spot, and something between them on a belt, a table or a turning frame."""
from __future__ import annotations

import json
import math
from typing import Any, Mapping

import numpy as np

from ..adapters.engine import Engine
from . import detectors, pictures

EVERY = 0.25                                                     # s between two pictures
LINES = 360                                                      # of the belt in a picture


class DetectorPart(Engine):
    """An X-ray detector built of modules. ``on``: the beam, on while not connected; ``kv``, ``ma``, ``belt``: 0 or not connected is the design's own; ``angle``: how far source and detector are turned."""
    inputs = ("on", "kv", "ma", "belt", "angle")
    outputs = ("signal", "through", "over", "readings", "place", "turned", "data", "power")
    units = {"kv": "kV", "ma": "mA", "belt": "m/s", "angle": "deg", "signal": "%", "through": "%", "over": "%", "place": "mm", "turned": "deg", "data": "Gbit/s", "power": "W"}
    event_outputs = text_outputs = ("image",)                   # a picture, for the camera view
    kept: dict[str, Any] = {}

    def __init__(self, seed: int = 1) -> None:
        """``seed``: of the noise."""
        if not self.kept:
            raise ValueError("this detector has no design")
        self.built = detectors.build(self.kept)
        self.rng = np.random.default_rng(int(seed))
        self.columns = detectors.spread(self.built.across, 480)
        self.long = detectors.length(self.built) + 60.0          # mm of belt from one object to the next
        self.given = dict.fromkeys(self.outputs, 0.0)
        watts, boards = self.built.module.get("watts", 0.0), detectors.readers(self.built)
        self.given["power"] = watts * self.built.design["across"] * self.built.design["along"] + (boards * self.built.module["board"]["watts"] if boards else 0.0)
        self.way = self.drawn = self.due = 0.0
        self.strip = np.ones((len(self.built.layers), LINES, len(self.columns)), np.float32)
        self.frames, self.shown = 0, None
        self.events: list[tuple[float, str, Any]] = []
        self.set: dict[tuple[float, float, float], detectors.Built] = {}

    def _with(self, kv: float, ma: float, belt: float) -> detectors.Built:
        """The same detector with another beam; its full scale stays what it was set to."""
        d = self.built.design
        want = (round(kv, 1) or d["kv"], round(ma, 3) or d["ma"], round(belt, 4) or d.get("belt", 0.0))
        if want not in self.set:
            new = detectors.build({**d, "kv": want[0], "ma": want[1], **({"belt": want[2]} if want[2] else {})})
            new.__dict__["full"] = self.built.full
            self.set = {**dict(list(self.set.items())[-20:]), want: new}
        return self.set[want]

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        on, line, angle = values.get("on", 1.0) > 0.5, self.built.kind == "line", values.get("angle", 0.0)      # only what is connected is given
        b = self._with(*(max(values.get(k, 0.0), 0.0) for k in ("kv", "ma")), max(values.get("belt", 0.0), 0.0) if line else 0.0)
        g = self.given
        if line:
            self.way += b.design["belt"] * 1000 * (until - now)
            g["place"] = (self.way % self.long) - self.long / 2
        g["turned"] = angle
        g["data"] = detectors.rate(b) if on else 0.0
        if on:
            g["readings"] += (until - now) / b.seconds
        if until + 1e-9 >= self.due:
            self.due = until + EVERY
            self._look(until, b, on, angle)
        return g

    def _look(self, now: float, b: detectors.Built, on: bool, angle: float) -> None:
        if b.design["kv"] > detectors.TOP_KV:
            return
        # what the computer takes for the open beam is that of the design: it was calibrated so
        as_set = np.array([a / c for a, c in zip(b.open, self.built.open)], np.float32)[:, None, None]
        if b.kind == "line":
            step = self.long / LINES
            fresh = min(int((self.way - self.drawn) / step), LINES)
            if not fresh:
                return
            self.drawn = self.way - ((self.way - self.drawn) % step)
            at = (self.drawn - step * np.arange(fresh)[::-1]) % self.long - self.long / 2
            got = detectors.reading(b, at, self.columns, angle, at, self.rng) * as_set if on else np.full((len(b.layers), fresh, len(self.columns)), 1e-4, np.float32)
            self.strip = np.concatenate([self.strip[:, fresh:], got], 1)
            whole = self.strip
        else:
            rows = detectors.spread(b.along, 360 if b.kind == "panel" else 256)
            got = detectors.reading(b, rows, self.columns, angle, 0.0, self.rng) * as_set if on else np.full((1, len(rows), len(self.columns)), 1e-4, np.float32)
            whole = got
        share = got * np.array(self.built.open, np.float32)[:, None, None] / self.built.full
        self.given |= {"signal": 100 * float(share[0].max()), "through": 100 * float(got[0].min()), "over": 100 * float((share >= 0.999).mean())}
        rgb = detectors.shade(whole, b.kind != "tile")
        if b.kind == "tile":                                      # a few rows: drawn higher than they are
            rgb = np.repeat(rgb, max(1, 120 // len(rgb)), 0)
        d = b.design
        many = f"{d['across']} x " if d["across"] > 1 else ""
        words = f"{many}{b.module['name']}, {d['kv']:g} kV, {d['ma']:g} mA" + (f", belt {d['belt']:g} m/s" if b.kind == "line" else f", turned {angle:.0f} degrees")
        self.shown = pictures.sheet([("the beam is off" if not on else "", rgb)], 640, words)
        self.frames += 1
        self.events.append((now, "image", {"frame": self.frames, "width": self.shown.shape[1], "height": self.shown.shape[0]}))

    def close(self) -> None:
        """The adapter's word for a part with pictures; there is nothing to end."""

    def picture(self, port: str) -> np.ndarray | None:
        return self.shown

    def depth(self, port: str) -> None:
        return None

    track = shape = depth

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.events = self.events, []
        return out


def written(name: str, design: Mapping[str, Any]) -> str:
    """The part as a file: its class, with its design."""
    return ('"""An X-ray detector made in the Lab. Written by its editor; change it there."""\nimport json\n\nfrom embeddyn.mechatronics.imaging.detectorpart import DetectorPart\n\n\n'
            f"class {name}(DetectorPart):\n    kept = json.loads({json.dumps(dict(design), separators=(',', ':'))!r})\n")


def body(design: Mapping[str, Any]) -> dict[str, Any]:
    """Its 3-D body: focal spot above, the modules below where they really stand, and the belt or the object between. x: across; z: along."""
    from ..gui.partlooks import DARK, STEEL, Body
    b = detectors.build(design)
    d, out = b.design, Body()
    low = 60.0
    axis = low + max(d["distance"] - d["object"], detectors.reach(d["body"]) / 2 if b.kind == "tile" else 0.0) + 40
    up = lambda down: round(axis + d["object"] - down, 2)        # noqa: E731       height of what is so far below the focal spot
    out.joint("turned", "turn", "z", [0, axis, 0])
    size = b.module.get("size", [b.columns * b.px, max(b.rows * b.pz, 40.0), 30.0])
    long = round(max(size[1] * d["along"], b.along * b.pz), 2)
    if b.kind == "tile":
        for n, a in enumerate(b.turned):
            r, t = math.radians(float(a)), d["distance"] + size[2] / 2
            at = [round(t * math.sin(r), 2), up(t * math.cos(r)), 0]
            out.box(f"module_{n + 1}", [round(size[0] * 0.97, 2), size[2], long], at, "#3f9b6c" if n % 2 else "#2f7d57", "gloss", "turned", [0, 0, round(float(a), 3)])
            t += size[2] / 2 + 12
            out.box(f"bracket_{n + 1}", [round(size[0] * 1.03, 2), 20, long + 40], [round(t * math.sin(r), 2), up(t * math.cos(r)), 0], DARK, "metal", "turned", [0, 0, round(float(a), 3)])
    else:
        for n in range(d["across"]):
            x = (n - (d["across"] - 1) / 2) * b.columns * b.px
            out.box(f"module_{n + 1}", [round(b.columns * b.px * 0.995, 2), size[2], long + (30 if b.kind == "panel" else 0)], [round(x, 2), up(d["distance"] + size[2] / 2), 0], "#39424c", "metal", "turned")
            out.box(f"window_{n + 1}", [round(b.columns * b.px * 0.99, 2), 1.5, round(b.along * b.pz if b.kind == "panel" else 6.0, 2)], [round(x, 2), up(d["distance"]), 0], "#20262c", "gloss", "turned")
    k = max(0.4, min(1.0, d["distance"] / 1000))
    out.box("tube", [round(180 * k, 1), round(140 * k, 1), round(260 * k, 1)], [0, up(-50 * k), 0], "#d9dee3", "gloss", "turned").box("collimator", [round(110 * k, 1), round(30 * k, 1), round(110 * k, 1)], [0, up(35 * k), 0], DARK, "metal", "turned")
    if b.kind == "line":
        wide, run = round(detectors.reach(d["body"]) + 120, 1), round(2 * detectors.length(b), 1)
        out.joint("place", "slide", "z", [0, 0, 0])
        out.box("belt", [wide, 12, run], [0, round(axis - 110, 2), 0], "#2a2f35", "")
        for side in (-1, 1):
            out.box(f"rail_{'l' if side < 0 else 'r'}", [20, 60, run], [side * (wide / 2 + 10), round(axis - 110, 2), 0], STEEL, "metal")
    for n, s in enumerate(list(detectors._body(d["body"]).solids)[:40]):
        if s.size[0] >= 800 or s.material in ("foam", "air"):
            continue
        ride = "place" if b.kind == "line" else ""
        # the object's x runs along z here, its y across
        at = [round(s.center[1], 2), round(axis + s.center[2], 2), round(s.center[0], 2)]
        look = {"steel": "#9aa4ae", "aluminium": "#c9d0d6", "water": "#7fb2dd", "glass": "#a9d3c9", "copper": "#c98a4b", "tissue": "#c9716a"}.get(s.material, "#c9a36b")
        if s.kind == "cylinder":
            out.rod(f"object_{n}", round(2 * s.size[1], 2), round(2 * s.size[0], 2), at, look, "gloss", ride, "z")
        else:
            out.box(f"object_{n}", [round(2 * s.size[1], 2), round(2 * s.size[2], 2), round(2 * s.size[0], 2)], at, look, "gloss", ride)
    return out.model
