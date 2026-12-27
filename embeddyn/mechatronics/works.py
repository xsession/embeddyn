"""What a machine tool makes: the plate that a laser burns, the layers that a printer lays down, the block that a cutter mills, as a picture that grows.

A mechanism (mechanism.py) lists them beside its links::

    works: [{name, kind: burn | bead | mill | cells, tool: link, tip: [x, y, z], table: link, at: [x, y, z], wide, deep, spot, need, filament, thick, rate}]

``tip`` (mm) is the lens or the nozzle, seen from the joint of ``tool``; ``at`` the back left corner of the work, seen from the joint of
``table``; it lies flat, ``wide`` along x and ``deep`` along z. The picture shows it from above, its front below.

* ``burn``: the pin ``<name>_power`` is the light on the work in W. What a place gets is power / speed, in J for every mm of the way;
  with ``need`` it is cut through. ``<name>_cut`` is the length that was cut, ``<name>_marked`` what was only marked (mm).
* ``bead``: the pin ``<name>_feed`` is how much filament was pushed so far (mm). It becomes a bead between the places where the tip was; the
  picture shows how high it is. ``<name>_volume`` (mm3) is what was laid down, ``<name>_height`` (mm) the highest place. With a ``spool`` the
  filament can be damp, full of bubbles, too thick or stuck, and there are more pins: filament.py.
* ``mill``: a block ``thick`` high whose underside is at ``at``; ``spot`` is the diameter of a flat cutter, ``tip`` the middle of its end. The pin
  ``<name>_spin`` is the speed of the spindle in rpm. Where the cutter passes, what stands higher than its end goes. ``<name>_removed`` (mm3) is
  what it cut away, ``<name>_load`` (W) what that takes at the cutter with ``need`` J for every mm3, smoothed over 50 ms, and ``<name>_crash``
  (mm) the way that it went through material while it stood still, or deeper than 1 mm into the table.

* ``solid``: a block that is cut from any direction and turned over between the cuts; what it is described with is in solidwork.py.
* ``cells``: not made but moved: a panel of ``columns`` x ``rows`` electroosmotic cells that rise under a finger (haptics.py).

``need`` is a round number for one material and one tool: try it on your machine. No heat that spreads, no plastic that flows, no cutter
that bends or chatters.
The picture is an event ``{"frame", "width", "height"}`` as those of cameras are, a new one when there is something new.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from . import cutheat, filament, haptics, solidwork

from .gui import partmath
from .gui.builder import BuilderError, _identifier
from .senses import reader

WOOD, BURNT, TABLE = np.array([222, 190, 142.0]), np.array([74, 44, 26.0]), np.array([16, 14, 13.0])
WALNUT = np.array([172, 122, 78.0])
# of a kind: its pins, and what it tells
PINS = {"burn": ("power", "W"), "bead": ("feed", "mm"), "mill": ("spin", "rpm")}
TELLS = {"burn": (("cut", "mm"), ("marked", "mm")), "bead": (("volume", "mm3"), ("height", "mm")), "mill": (("removed", "mm3"), ("load", "W"), ("crash", "mm")), "cells": haptics.TELLS, "solid": solidwork.TELLS}
TURNS = 500.0                                                    # rpm below which a cutter does not cut
MOST = 640                                                       # pixels along the longer side


def written_out(doc: dict[str, Any], names: dict[str, float], by: dict[str, dict[str, Any]], taken: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in doc.get("works") or []:
        name = _identifier(row.get("name"), "a work's name")
        if name in {*taken, *(w["name"] for w in out)}:
            raise BuilderError(f"two pictures are called {name}")
        for key, word in (("tool", "which link has the tool"), ("table", "on which link does it lie")):
            if row.get(key) not in by:
                raise BuilderError(f"the work {name}: {word}?" + (f" There is no {row[key]}" if row.get(key) else ""))
        kind = str(row.get("kind") or "burn")
        if kind not in TELLS:
            raise BuilderError(f"the work {name}: is it burnt, laid down, milled, cut from all sides or made of cells?")
        number, three = reader(row, names, f"the work {name}")
        if kind == "solid":
            out.append({"name": name, "kind": kind, "tool": row["tool"], "table": row["table"], "tip": three("tip", "tip"), "at": [0.0, 0.0, 0.0], **solidwork.written_out(row, number, f"the work {name}", names)})
            continue
        out.append({"name": name, "kind": kind, "tool": row["tool"], "table": row["table"], "tip": three("tip", "tip"), "at": three("at", "place"), "wide": number("wide", 300, 1, 3000, "width"), "deep": number("deep", 200, 1, 3000, "depth"),
                    "spot": number("spot", 0.4, 0.02, 20, "spot or nozzle"), "need": number("need", 0.05 if kind == "mill" else 4, 1e-3, 1e4, "J/mm3 that cut it" if kind == "mill" else "J/mm that cut it"), "thick": number("thick", 12, 0.1, 1000, "thickness"), "filament": number("filament", 1.75, 0.5, 5, "filament"), "rate": number("rate", 5 if kind != "cells" else 20, 0.1, 60, "pictures a second")})
        if kind == "bead" and row.get("spool"):
            what = f"the spool of {name}"
            try:
                out[-1]["spool"] = filament.written_out(row["spool"], lambda raw, *how: reader(raw, names, what)[0](*how), lambda v: partmath.evaluate(v, names, f"{what}, material"), out[-1]["filament"])
            except BuilderError:
                raise
            except ValueError as error:
                raise BuilderError(f"{what}: {error}") from None
        if kind == "cells":
            out[-1].update({key: round(number(key, usual, 1, 8 if key == "columns" else 32, key)) for key, usual in (("columns", 8), ("rows", 8))}, spot=number("spot", 5, 0.5, 20, "cell"), film=number("film", 0.15, 0.01, 2, "film"),
                           soft=number("soft", 0.5, 0.01, 100, "film's E (MPa)"), pressure=number("pressure", 50, 1, 1000, "pressure (kPa)"), fill=number("fill", 1, 0.01, 100, "time to fill (s)"),
                           volts=number("volts", 300, 1, 5000, "voltage"), watts=number("watts", 0.01, 0, 10, "power of a cell (W)"))
    return out


def inputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    return [{"name": f"{w['name']}_{name}", "unit": unit} for w in plan.get("works") or [] for name, unit in _pins(w)]


def _pins(row: dict[str, Any]) -> list[tuple[str, str]]:
    return haptics.inputs(row) if row["kind"] == "cells" else solidwork.inputs(row) if row["kind"] == "solid" else [PINS[row["kind"]], *([("hot", "degC")] if row.get("spool") else [])]


def outputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    return [{"name": f"{w['name']}_{key}", "unit": unit} for w in plan.get("works") or [] for key, unit in _tells(w)]


def _tells(row: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    return solidwork.tells(row) if row["kind"] == "solid" else (*TELLS[row["kind"]], *(filament.TELLS if row.get("spool") else ()))


def pictures(plan: dict[str, Any]) -> list[str]:
    return [w["name"] for w in plan.get("works") or []]


def view(plan: dict[str, Any], rest: dict[str, tuple[str, np.ndarray, np.ndarray]]) -> dict[str, Any]:
    """The works for the 3-D body (static/scene3d.js), which lays their picture on the table: ``{works: [{name, kind, rides, corners, tool, tip}]}``.
    In its millimetres at rest: the corners back left, back right, front right, front left, and the tip, which rides ``tool``. ``rest`` as in
    ``leads.view``."""
    out = []
    for w in plan.get("works") or []:
        rides, turned, at = rest[w["table"]]
        if w["kind"] == "solid":                                 # where the part's zero is in each clamping, and its axes: rows of a matrix
            held = [{"at": [round(float(v), 3) for v in at + turned @ np.array(c["at"])], "turn": [[round(float(v), 6) for v in r] for r in turned @ np.array(c["turn"])], "hold": c["hold"]} for c in w["clampings"]]
            out.append({"name": w["name"], "kind": "solid", "rides": rides, "clampings": held, "stock": w["stock"], "tools": w["tools"], "corners": [], "tool": rest[w["tool"]][0],
                        "tip": [round(float(v), 3) for v in rest[w["tool"]][2] + rest[w["tool"]][1] @ np.array(w["tip"])], "up": [round(float(v), 6) for v in rest[w["tool"]][1][:, 1]],
                        **({"material": w["material"], "color": cutheat.MATERIALS[w["material"]]["color"], "coolant": {**w["coolant"], "at": [round(float(v), 3) for v in rest[w["tool"]][2] + rest[w["tool"]][1] @ np.array(w["coolant"]["at"])]}} if w.get("material") else {})})
            continue
        corners = [at + turned @ (np.array(w["at"]) + np.array([x, w["thick"] if w["kind"] == "mill" else 0.0, z])) for x, z in ((0, 0), (w["wide"], 0), (w["wide"], w["deep"]), (0, w["deep"]))]
        out.append({"name": w["name"], "kind": w["kind"], **({"grid": [w["columns"], w["rows"], w["spot"], haptics.HIGH, haptics.DOTS]} if w["kind"] == "cells" else {}), "rides": rides, "corners": [[round(float(v), 3) for v in c] for c in corners],
                    "tool": rest[w["tool"]][0], "tip": [round(float(v), 3) for v in rest[w["tool"]][2] + rest[w["tool"]][1] @ np.array(w["tip"])]})
    return {"works": out} if out else {}


class Work:
    def __init__(self, row: dict[str, Any]) -> None:
        self.row = row
        self.pixel = max(row["wide"], row["deep"]) / MOST          # mm
        self.width, self.height = (max(4, 4 * round(row[k] / self.pixel / 4)) for k in ("wide", "deep"))
        self.spool = filament.Spool(row["spool"], row["filament"], row["spot"]) if row.get("spool") else None
        self.clear()

    def clear(self) -> None:
        if self.spool:
            self.spool.clear()
        self.map = np.full((self.height, self.width), self.row["thick"] if self.row["kind"] == "mill" else 0, dtype=np.float32)       # J/mm, or mm of height
        self.most = 0.0
        self.last: tuple[float, float, float, float, float] | None = None      # t, x, y (above the table), z, the pin
        self.sums, self.dirty, self.taken, self.frame = [0.0] * len(TELLS[self.row["kind"]]), True, 0, 0
        self.rgb: np.ndarray | None = None

    def go(self, t: float, x: float, y: float, z: float, pin: float, hot: float = 0.0) -> None:
        """The tip is at (x, z) on the work, y above it."""
        before, self.last = self.last, (t, x, y, z, pin)
        if before is None:
            self.most = pin
            return
        far = math.hypot(x - before[1], z - before[3])
        if self.row["kind"] == "mill":
            return self._mill(before, t, x, y, z, pin, far)
        if self.row["kind"] == "burn":
            energy = (pin + before[4]) / 2 * (t - before[0])
            if energy <= 1e-6:
                return
            dose = energy / max(far, self.row["spot"])
            self._stamp(before, x, z, far, self.row["spot"], lambda here, soft: here + dose * soft)
            self.sums[0 if energy >= self.row["need"] * max(far, 0.01) else 1] += far
            return
        pushed, self.most = pin - self.most, max(self.most, pin)     # what was drawn back comes again before anything flows
        if self.spool:
            return self._lay(before, t, x, y, z, max(0.0, pushed), far, hot)
        if pushed <= 1e-6:
            return
        volume = pushed * math.pi / 4 * self.row["filament"] ** 2
        self.sums[0] += volume
        wide = max(self.row["spot"], volume / max(far, 0.05) / max(0.05, min(y, self.row["spot"]))) if 0 < y < 400 else self.row["spot"]
        self.sums[1] = max(self.sums[1], y)
        self._stamp(before, x, z, far, min(wide, 4 * self.row["spot"]), lambda here, soft: np.where(soft > 0.3, np.maximum(here, y), here))

    def _lay(self, before: tuple[float, ...], t: float, x: float, y: float, z: float, pushed: float, far: float, hot: float) -> None:
        """The line with what came out of the nozzle, piece by piece: thin where little came, none where a bubble burst."""
        pieces = min(40, max(1, math.ceil(far / 0.2)))
        high = max(0.05, min(y, self.row["spot"])) if 0 < y < 400 else self.row["spot"]
        for k, volume in enumerate(self.spool.push(pushed, t - before[0], hot, pieces)):
            if volume <= 0:
                continue
            self.sums[0] += volume
            wide = min(volume / max(far / pieces, 0.05) / high, 4 * self.row["spot"])
            if wide < 0.1 * self.row["spot"] and far > 0.05:
                continue                                         # a thread that tears
            self.sums[1] = max(self.sums[1], y)
            a, b = (tuple(p + (q - p) * j / pieces for p, q in ((before[1], x), (before[3], z))) for j in (k, k + 1))
            self._stamp((0, a[0], y, a[1]), b[0], b[1], far / pieces, wide, lambda here, soft: np.where(soft > 0.3, np.maximum(here, y), here))

    def _mill(self, before: tuple[float, ...], t: float, x: float, y: float, z: float, spin: float, far: float) -> None:
        gone, end = [0.0], max(0.0, y)

        def cut(here: np.ndarray, soft: np.ndarray) -> np.ndarray:
            left = np.where(soft > 0.5, np.minimum(here, end), here)
            gone[0] = float((here - left).sum()) * self.pixel ** 2
            return left if spin >= TURNS else here
        was = self.dirty
        if y < self.row["thick"]:
            self._stamp(before, x, z, far, self.row["spot"], cut)
        moved = math.hypot(far, y - before[2])
        self.dirty = was or (gone[0] > 0 and spin >= TURNS)
        inside = -self.row["spot"] / 2 < x < self.row["wide"] + self.row["spot"] / 2 and -self.row["spot"] / 2 < z < self.row["deep"] + self.row["spot"] / 2
        if (gone[0] > 0 and spin < TURNS) or (y < -1 and inside):
            self.sums[2] += moved
        if spin < TURNS:
            gone[0] = 0.0
        self.sums[0] += gone[0]
        step = max(t - before[0], 1e-6)
        self.sums[1] += (gone[0] * self.row["need"] / step - self.sums[1]) * (1 - math.exp(-step / 0.05))

    def _stamp(self, before: tuple[float, ...], x: float, z: float, far: float, wide: float, change: Any) -> None:
        p = self.pixel
        half = max(wide / 2, 0.55 * p)
        low = [max(0, int((min(a, b) - half) / p) - 1) for a, b in ((before[3], z), (before[1], x))]
        high = [min(most, int((max(a, b) + half) / p) + 2) for a, b, most in ((before[3], z, self.height), (before[1], x, self.width))]
        if low[0] >= high[0] or low[1] >= high[1]:
            return
        rows, columns = np.mgrid[low[0]:high[0], low[1]:high[1]]
        dx, dz, px, pz = x - before[1], z - before[3], (columns + 0.5) * p - before[1], (rows + 0.5) * p - before[3]
        along = np.clip((px * dx + pz * dz) / far ** 2, 0, 1) if far > 1e-9 else 0.0
        away = np.hypot(px - along * dx, pz - along * dz)
        soft = np.clip((half - away) / p + 0.5, 0, 1).astype(np.float32)
        here = self.map[low[0]:high[0], low[1]:high[1]]
        here[...] = change(here, soft)
        self.dirty = True

    def drawn(self) -> np.ndarray:
        if self.row["kind"] == "burn":
            part = np.clip(self.map / self.row["need"], 0, 1)[..., None]
            grain = (1 + 0.025 * np.sin(np.arange(self.height) * 0.9 + 2 * np.sin(np.arange(self.height) * 0.11)))[:, None, None]
            rgb = (WOOD + (BURNT - WOOD) * np.sqrt(part)) * grain
            rgb = np.where(part >= 1, TABLE, rgb)
        elif self.row["kind"] == "mill":
            part = np.clip(1 - self.map / self.row["thick"], 0, 1)[..., None]
            grain = (1 + 0.03 * np.sin(np.arange(self.height) * 0.7 + 2 * np.sin(np.arange(self.height) * 0.09)))[:, None, None]
            lit = np.zeros_like(self.map)                        # light from the back left: a wall towards it is dark, one away from it bright
            lit[1:, 1:] = np.clip((self.map[1:, 1:] - self.map[:-1, :-1]) / self.pixel * 0.35, -0.55, 0.45)
            rgb = np.where(self.map[..., None] <= 0.05, TABLE, (WOOD + (WALNUT - WOOD) * np.sqrt(part)) * grain * (1 + lit[..., None]))
        else:
            top = max(float(self.map.max()), 0.2)
            part = (self.map / top)[..., None]
            slope = np.zeros_like(self.map)
            slope[1:, 1:] = np.clip((self.map[1:, 1:] - self.map[:-1, :-1]) * 2.5, -0.5, 0.5)
            rgb = np.where(part > 0, np.array([235, 92, 30.0]) * (0.45 + 0.45 * part) * (1 + 0.5 * slope[..., None]), np.array([34, 32, 30.0]))
        return np.clip(rgb, 0, 255).astype(np.uint8)


class Works:
    def __init__(self, plan: dict[str, Any], model: Any) -> None:
        self.model = model
        self.rows: list[Any] = [haptics.Cells(w) if w["kind"] == "cells" else solidwork.Solid(w) if w["kind"] == "solid" else Work(w) for w in plan.get("works") or []]
        self.events: list[tuple[float, str, dict[str, Any]]] = []

    def look(self, t: float, data: Any, given: Mapping[str, float]) -> None:
        for w in self.rows:
            row = w.row
            tool, table = (self.model.body(row[k]).id for k in ("tool", "table"))
            tip = data.xpos[tool] * 1000 + data.xmat[tool].reshape(3, 3) @ np.array(row["tip"])
            here = data.xmat[table].reshape(3, 3).T @ (tip - data.xpos[table] * 1000) - np.array(row["at"])
            if w.last is not None and t < w.last[0] - 1e-9:      # the run was set back in time: it cannot be unburnt
                w.clear()
            if w.last is None or t > w.last[0]:
                pins = [float(given.get(f"{row['name']}_{name}", 0.0)) for name, _ in _pins(row)]
                if row["kind"] == "solid":
                    back = data.xmat[table].reshape(3, 3).T
                    nozzle = back @ (data.xpos[tool] * 1000 + data.xmat[tool].reshape(3, 3) @ np.array(row["coolant"]["at"]) - data.xpos[table] * 1000) if row.get("material") else None
                    w.go(t, here, back @ data.xmat[tool].reshape(3, 3)[:, 1], pins, (back.T.copy(), data.xpos[table] * 1000), nozzle)
                else:
                    w.go(t, float(here[0]), float(here[1]), float(here[2]), pins if row["kind"] == "cells" else pins[0], *pins[1:] if row.get("spool") else ())
            if row.get("material"):                              # it gets warm and cools without being cut
                w.dirty = w.dirty or w.heat.lively()
            if w.dirty and t + 1e-9 >= w.taken / row["rate"]:
                w.taken, w.dirty, w.frame = math.floor(t * row["rate"] + 1e-6) + 1, False, w.frame + 1
                w.rgb = w.drawn()
                self.events.append((t, row["name"], {"frame": w.frame, "width": w.width, "height": w.height, "camera": row["name"], **({"clamping": w.held + 1, "tool": w.tool + 1, **({"color": cutheat.MATERIALS[row["material"]]["color"]} if row.get("material") else {})} if row["kind"] == "solid" else {})}))

    def pins(self) -> dict[str, float]:
        return {f"{w.row['name']}_{key}": value for w in self.rows for key, value in zip((k for k, _ in _tells(w.row)), [*w.sums, *([*w.heat.tells(), *w.chips.tells()] if getattr(w, "heat", None) else w.spool.tells() if getattr(w, "spool", None) else [])])}

    def pop(self) -> list[tuple[float, str, dict[str, Any]]]:
        events, self.events = self.events, []
        return events

    def shape(self, name: str, view: str = "") -> bytes | None:
        """The surface of a solid as it is now, for the 3-D view (solidwork.py, ``packed``), or its heat, or its liquid and chips."""
        return next((w.packed(view) for w in self.rows if w.row["name"] == name and w.row["kind"] == "solid"), None)

    def picture(self, name: str) -> np.ndarray | None:
        return next((w.rgb for w in self.rows if w.row["name"] == name), None)
