"""What a machine tool makes: the plate that a laser burns, the layers that a printer lays down, as a picture that grows.

A mechanism (mechanism.py) lists them beside its links::

    works: [{name, kind: burn | bead, tool: link, tip: [x, y, z], table: link, at: [x, y, z], wide, deep, spot, need, filament, rate}]

``tip`` (mm) is the lens or the nozzle, seen from the joint of ``tool``; ``at`` the back left corner of the work, seen from the joint of
``table``; it lies flat, ``wide`` along x and ``deep`` along z. The picture shows it from above, its front below.

* ``burn``: the pin ``<name>_power`` is the light on the work in W. What a place gets is power / speed, in J for every mm of the way;
  with ``need`` it is cut through. ``<name>_cut`` is the length that was cut, ``<name>_marked`` what was only marked (mm).
* ``bead``: the pin ``<name>_feed`` is how much filament was pushed so far (mm). It becomes a bead between the places where the tip was; the
  picture shows how high it is. ``<name>_volume`` (mm3) is what was laid down, ``<name>_height`` (mm) the highest place.

``need`` is a round number for one material and one lens: try it on your machine. No heat that spreads, no plastic that flows.
The picture is an event ``{"frame", "width", "height"}`` as those of cameras are, a new one when there is something new.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from .gui.builder import BuilderError, _identifier
from .senses import reader

WOOD, BURNT, TABLE = np.array([222, 190, 142.0]), np.array([74, 44, 26.0]), np.array([16, 14, 13.0])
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
        if kind not in ("burn", "bead"):
            raise BuilderError(f"the work {name}: is it burnt or laid down?")
        number, three = reader(row, names, f"the work {name}")
        out.append({"name": name, "kind": kind, "tool": row["tool"], "table": row["table"], "tip": three("tip", "tip"), "at": three("at", "place"), "wide": number("wide", 300, 1, 3000, "width"), "deep": number("deep", 200, 1, 3000, "depth"),
                    "spot": number("spot", 0.4, 0.02, 20, "spot or nozzle"), "need": number("need", 4, 1e-3, 1e4, "J/mm that cut it"), "filament": number("filament", 1.75, 0.5, 5, "filament"), "rate": number("rate", 5, 0.1, 60, "pictures a second")})
    return out


def inputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    return [{"name": f"{w['name']}_power", "unit": "W"} if w["kind"] == "burn" else {"name": f"{w['name']}_feed", "unit": "mm"} for w in plan.get("works") or []]


def outputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    return [{"name": f"{w['name']}_{key}", "unit": unit} for w in plan.get("works") or [] for key, unit in ((("cut", "mm"), ("marked", "mm")) if w["kind"] == "burn" else (("volume", "mm3"), ("height", "mm")))]


def pictures(plan: dict[str, Any]) -> list[str]:
    return [w["name"] for w in plan.get("works") or []]


def view(plan: dict[str, Any], rest: dict[str, tuple[str, np.ndarray, np.ndarray]]) -> dict[str, Any]:
    """The works for the 3-D body (static/scene3d.js), which lays their picture on the table: ``{works: [{name, kind, rides, corners, tool, tip}]}``.
    In its millimetres at rest: the corners back left, back right, front right, front left, and the tip, which rides ``tool``. ``rest`` as in
    ``leads.view``."""
    out = []
    for w in plan.get("works") or []:
        rides, turned, at = rest[w["table"]]
        corners = [at + turned @ (np.array(w["at"]) + np.array([x, 0.0, z])) for x, z in ((0, 0), (w["wide"], 0), (w["wide"], w["deep"]), (0, w["deep"]))]
        out.append({"name": w["name"], "kind": w["kind"], "rides": rides, "corners": [[round(float(v), 3) for v in c] for c in corners],
                    "tool": rest[w["tool"]][0], "tip": [round(float(v), 3) for v in rest[w["tool"]][2] + rest[w["tool"]][1] @ np.array(w["tip"])]})
    return {"works": out} if out else {}


class Work:
    def __init__(self, row: dict[str, Any]) -> None:
        self.row = row
        self.pixel = max(row["wide"], row["deep"]) / MOST          # mm
        self.width, self.height = (max(4, 4 * round(row[k] / self.pixel / 4)) for k in ("wide", "deep"))
        self.clear()

    def clear(self) -> None:
        self.map = np.zeros((self.height, self.width), dtype=np.float32)       # J/mm, or mm of height
        self.most = 0.0
        self.last: tuple[float, float, float, float, float] | None = None      # t, x, y (above the table), z, the pin
        self.sums, self.dirty, self.taken, self.frame = [0.0, 0.0], True, 0, 0
        self.rgb: np.ndarray | None = None

    def go(self, t: float, x: float, y: float, z: float, pin: float) -> None:
        """The tip is at (x, z) on the work, y above it."""
        before, self.last = self.last, (t, x, y, z, pin)
        if before is None:
            self.most = pin
            return
        far = math.hypot(x - before[1], z - before[3])
        if self.row["kind"] == "burn":
            energy = (pin + before[4]) / 2 * (t - before[0])
            if energy <= 1e-6:
                return
            dose = energy / max(far, self.row["spot"])
            self._stamp(before, x, z, far, self.row["spot"], lambda here, soft: here + dose * soft)
            self.sums[0 if energy >= self.row["need"] * max(far, 0.01) else 1] += far
            return
        pushed, self.most = pin - self.most, max(self.most, pin)     # what was drawn back comes again before anything flows
        if pushed <= 1e-6:
            return
        volume = pushed * math.pi / 4 * self.row["filament"] ** 2
        self.sums[0] += volume
        wide = max(self.row["spot"], volume / max(far, 0.05) / max(0.05, min(y, self.row["spot"]))) if 0 < y < 400 else self.row["spot"]
        self.sums[1] = max(self.sums[1], y)
        self._stamp(before, x, z, far, min(wide, 4 * self.row["spot"]), lambda here, soft: np.where(soft > 0.3, np.maximum(here, y), here))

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
        self.rows = [Work(w) for w in plan.get("works") or []]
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
                w.go(t, float(here[0]), float(here[1]), float(here[2]), float(given.get(f"{row['name']}_{'power' if row['kind'] == 'burn' else 'feed'}", 0.0)))
            if w.dirty and t + 1e-9 >= w.taken / row["rate"]:
                w.taken, w.dirty, w.frame = math.floor(t * row["rate"] + 1e-6) + 1, False, w.frame + 1
                w.rgb = w.drawn()
                self.events.append((t, row["name"], {"frame": w.frame, "width": w.width, "height": w.height, "camera": row["name"]}))

    def pins(self) -> dict[str, float]:
        return {f"{w.row['name']}_{key}": value for w in self.rows for key, value in zip(("cut", "marked") if w.row["kind"] == "burn" else ("volume", "height"), w.sums)}

    def pop(self) -> list[tuple[float, str, dict[str, Any]]]:
        events, self.events = self.events, []
        return events

    def picture(self, name: str) -> np.ndarray | None:
        return next((w.rgb for w in self.rows if w.row["name"] == name), None)
