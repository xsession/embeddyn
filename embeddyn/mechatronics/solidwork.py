"""A block that a cutter takes material from, whatever way either of them is turned: for parts that are milled from several sides.

A mechanism lists it among its works (works.py) with ``kind: solid``::

    {name, kind: solid, tool: link, tip: [x, y, z], table: link, stock: [[x, y, z], [x, y, z]], cell,
     clampings: [{name, at: [x, y, z], turn: 3 x 3, hold: [[low, high], …]}], tools: [{name, shape: flat | ball, across, long, holder}],
     around: [[low, high], …], wanted: [{op: add | cut, shape: box | cylinder | ball | groove, …}], tolerance, need, rate}

Millimetres. The part has axes of its own, z up as on its drawing: ``stock`` is the block's lowest and highest corner in them, and a
clamping says where the part's zero is, seen from the joint of ``table``, and how the part is turned there. ``hold`` are the boxes that hold
it, in the part's axes: a cutter must not meet them, nor those of ``around``, which stay with the table and are seen from its joint. The tool's axis is the y axis of the link that has it; ``tip`` is the end of the tool.

The block is a field of distances to its surface on a grid of ``cell`` mm, above 0 inside. A cutter takes away what it passes; the surface
lies between the points of the grid, so that it is finer than the grid.

Pins in: ``<name>_spin`` (rpm), ``<name>_tool`` and ``<name>_clamping``, numbers that begin at 1. Out: ``_removed`` (mm3), ``_load`` (W),
``_crash`` (mm that something went through what it must not: a tool that stands still, its shank or holder, what holds the part),
``_left`` (mm3 that still have to go) and ``_gouge`` (mm3 of the wanted part that are gone), both beyond ``tolerance``.

With a ``material`` it also gets warm, and the tool bends: see cutheat.py, and its chips fly: see chips.py. Then there is a pin more in, ``_coolant`` (the pump runs above 0.5),
and out ``_force``, ``_bend``, ``_edge``, ``_heat``, ``_warm``, ``_hottest``, ``_grown``, ``_wear``, ``_tank``, ``_flute``, ``_piled`` and ``_recut``; ``need`` is not used.
"""
from __future__ import annotations

import math
import threading
from functools import reduce
from typing import Any

import numpy as np

from . import chips, cutheat

BANDS = 14                                                       # of temperature in the 3-D view
TELLS = (("removed", "mm3"), ("load", "W"), ("crash", "mm"), ("left", "mm3"), ("gouge", "mm3"))
INPUTS = (("spin", "rpm"), ("tool", ""), ("clamping", ""))
TURNS = 500.0                                                    # rpm below which a cutter does not cut
STEP = 0.3                                                       # mm between two places where the cutter is stamped into the block
RAW, DONE, GOUGED = (222, 178, 112), (150, 176, 196), (226, 62, 48)          # still too much, as wanted, too much gone


# -- shapes as distances: above 0 inside -------------------------------------------------------------------------------------------
def tells(row: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    return TELLS + ((*cutheat.TELLS, *chips.TELLS) if row.get("material") else ())


def inputs(row: dict[str, Any]) -> list[tuple[str, str]]:
    return [*INPUTS, *([("coolant", "")] if row.get("material") else [])]


def _frame(along: Any) -> np.ndarray:
    """Three rows: two directions across ``along``, and itself."""
    w = np.array(along, dtype=float) / np.linalg.norm(along)
    u = np.cross([0, 1, 0] if abs(w[1]) < 0.9 else [1, 0, 0], w)
    u /= np.linalg.norm(u)
    return np.array([u, np.cross(w, u), w])


def _inside(shape: dict[str, Any], x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    kind = shape["shape"]
    if kind == "box":
        low, high = shape["low"], shape["high"]
        return reduce(np.minimum, [x - low[0], high[0] - x, y - low[1], high[1] - y, z - low[2], high[2] - z])
    at = shape["at"]
    x, y, z = x - at[0], y - at[1], z - at[2]
    if kind == "ball":
        return shape["radius"] - np.sqrt(x * x + y * y + z * z)
    if kind == "cylinder":                                       # from ``at`` along ``along``, ``tall`` long
        u, v, w = _frame(shape["along"])
        up = x * w[0] + y * w[1] + z * w[2]
        away = np.hypot(x * u[0] + y * u[1] + z * u[2], x * v[0] + y * v[1] + z * v[2])
        return reduce(np.minimum, [shape["radius"] - away, up, shape["tall"] - up])
    if kind == "slot":                                           # a cylinder that is moved from ``at`` by ``way``
        u, v, w = _frame(shape["along"])
        way = np.array(shape["way"], dtype=float)
        on = np.clip((x * way[0] + y * way[1] + z * way[2]) / float(way @ way), 0, 1)
        x, y, z = x - on * way[0], y - on * way[1], z - on * way[2]
        up = x * w[0] + y * w[1] + z * w[2]
        return reduce(np.minimum, [shape["radius"] - np.hypot(x * u[0] + y * u[1] + z * u[2], x * v[0] + y * v[1] + z * v[2]), up, shape["tall"] - up])
    if kind == "groove":                                         # a ball led ``turns`` times round the z axis at ``far`` from it, rising ``rise`` a turn
        around, best = np.arctan2(y, x), np.full(x.shape, -1e9)
        away, pitch = np.hypot(x, y), shape["rise"] / (2 * math.pi)
        lean = math.hypot(shape["far"], pitch) / shape["far"]     # the helix is slanted: the nearest place on it is not at the same angle
        first, last = math.radians(shape.get("first", 0)), math.radians(shape.get("first", 0)) + shape["turns"] * 2 * math.pi
        for k in range(math.floor(first / (2 * math.pi)) - 1, math.ceil(last / (2 * math.pi)) + 1):
            on = around + 2 * math.pi * k
            on = np.clip(on + (z - pitch * (on - first)) * pitch / (shape["far"] ** 2 * lean ** 2), first, last)
            best = np.maximum(best, shape["radius"] - np.sqrt((x - shape["far"] * np.cos(on)) ** 2 + (y - shape["far"] * np.sin(on)) ** 2 + (z - pitch * (on - first)) ** 2))
        return best
    raise ValueError(f"no shape {kind!r}")


def field_of(shapes: list[dict[str, Any]], x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    out = np.full(np.broadcast(x, y, z).shape, -1e3)
    for shape in shapes:
        d = _inside(shape, x, y, z)
        out = np.maximum(out, d) if shape.get("op", "add") == "add" else np.minimum(out, -d) if shape["op"] == "cut" else np.minimum(out, d)
    return out


def written_out(row: dict[str, Any], number: Any, what: str, names: dict[str, float] | None = None) -> dict[str, Any]:
    """The row of a mechanism's description, checked, with what was left out."""
    from .gui.builder import BuilderError

    def three(value: Any, words: str) -> list[float]:
        try:
            out = [float(v) for v in value]
        except (TypeError, ValueError):
            out = []
        if len(out) != 3 or not all(math.isfinite(v) for v in out):
            raise BuilderError(f"{what}, {words}: it needs three numbers")
        return out
    stock = [three(v, "the block") for v in (row.get("stock") or [[-20, -20, 0], [20, 20, 40]])]
    if len(stock) != 2 or any(b - a < 1 for a, b in zip(*stock)):
        raise BuilderError(f"{what}: the block's second corner must be at least 1 mm above the first on each axis")
    cell = number("cell", 0.5, 0.1, 10, "cell")
    if (many := math.prod((b - a) / cell for a, b in zip(*stock))) > 8e6:
        raise BuilderError(f"{what}: {many / 1e6:.0f} million cells are too many; make them larger than {cell:g} mm")
    held = []
    for n, c in enumerate(row.get("clampings") or [{"at": [0, 0, 0], "turn": [[1, 0, 0], [0, 0, 1], [0, -1, 0]]}]):
        turn = np.array([three(r, f"clamping {n + 1}") for r in c.get("turn") or []])
        if turn.shape != (3, 3) or np.abs(turn @ turn.T - np.eye(3)).max() > 1e-3 or np.linalg.det(turn) < 0:
            raise BuilderError(f"{what}, clamping {n + 1}: its turn is not one of a stiff body")
        held.append({"name": str(c.get("name") or f"clamping {n + 1}"), "at": three(c.get("at"), f"clamping {n + 1}"), "turn": turn.tolist(), "hold": [[three(v, "what holds it") for v in b] for b in c.get("hold") or []]})
    tools = []
    for n, tool in enumerate(row.get("tools") or [{}]):
        made = {"name": str(tool.get("name") or f"tool {n + 1}"), "shape": str(tool.get("shape") or "flat"), **{key: float(tool.get(key) or usual) for key, usual in (("across", 6), ("long", 45), ("holder", 24), ("teeth", 2))}}
        if made["shape"] not in ("flat", "ball") or not 0.2 <= made["across"] <= 100 or made["long"] <= made["across"] / 2:
            raise BuilderError(f"{what}, tool {n + 1}: a flat or a ball cutter, 0.2 to 100 mm across and longer than half of that")
        tools.append(made)
    around = [[three(v, "what stands on the table") for v in b] for b in row.get("around") or []]
    wanted = [dict(w) for w in row.get("wanted") or []]
    try:
        field_of(wanted, *(np.zeros((1, 1, 1)),) * 3)
    except (KeyError, TypeError, ValueError) as error:
        raise BuilderError(f"{what}, the wanted part: {error}") from None
    return {"stock": stock, "cell": cell, "clampings": held, "tools": tools, "around": around, "wanted": wanted, "tolerance": number("tolerance", 0.25, 0.01, 10, "tolerance"),
            "need": number("need", 0.05, 1e-3, 1e4, "J/mm3 that cut it"), "rate": number("rate", 2, 0.1, 20, "pictures a second"),
            **({"machine": three(row["machine"], "the machine's place of the table")} if any(row.get("machine") or ()) else {}),
            **cutheat.written_out(row, number, what, names or {})}


class Solid:
    """The block as it is now. ``go`` moves the tool, seen from the link that the part is clamped on."""

    def __init__(self, row: dict[str, Any]) -> None:
        self.row, self.p = row, row["cell"]
        low, high = (np.array(v, dtype=float) for v in row["stock"])
        self.low = low - 2.5 * self.p                              # the outer points of the grid are outside the block
        self.size = tuple(int(math.ceil(v)) + 1 for v in (high - low + 5 * self.p) / self.p)
        self.axes = [self.low[k] + self.p * np.arange(self.size[k]) for k in range(3)]
        grid = np.meshgrid(*self.axes, indexing="ij", sparse=True)
        self.block = np.clip(_inside({"shape": "box", "low": low, "high": high}, *grid), -4, 4).astype(np.float32)
        self.target = np.clip(field_of(row["wanted"], *grid), -4, 4).astype(np.float32) if row["wanted"] else None
        self.turned = [(np.array(c["turn"], dtype=float), np.array(c["at"], dtype=float)) for c in row["clampings"]]
        self.width, self.height = 480, 480
        self.lock = threading.Lock()
        self.heat: cutheat.Heat | None = None
        self.chips: chips.Chips | None = None
        self.name = ""                                               # of the operation, if somebody knows it
        self.looks = False                                           # gcodeopt.py wants to know what is cut where, without the heat
        self.clear()
        if row.get("material"):
            self.heat = cutheat.Heat(self)
            self.chips = chips.Chips(self)

    def clear(self) -> None:
        self.field = self.block.copy()
        self.changed: tuple[np.ndarray, np.ndarray] | None = None   # which part of the grid was cut since cutheat.py looked
        self.last: tuple[Any, ...] | None = None                   # t, tip, axis, tool, clamping, spin: where it was stamped last
        self.sums, self.dirty, self.taken, self.frame = [0.0] * len(TELLS), True, 0, 0
        self.where = [np.zeros(3), 0.0, math.inf, -math.inf, False]         # of what was cut: sum of place x volume, volume, lowest and highest along the tool, whether it makes the wanted surface
        if self.heat is not None:
            self.heat.clear()
        if self.chips is not None:
            self.chips.clear()
        self.rgb: np.ndarray | None = None
        self.before: tuple[float, np.ndarray] | None = None
        self.held, self.tool, self.told = 0, 0, 0.0
        self.measure()

    # -- cutting ---------------------------------------------------------------------------------------------------------------------
    def seen(self, tip: np.ndarray, axis: np.ndarray, clamping: int) -> tuple[np.ndarray, np.ndarray]:
        turn, at = self.turned[clamping]
        return turn.T @ (tip - at), turn.T @ axis

    def go(self, t: float, tip: np.ndarray, axis: np.ndarray, pins: list[float], room: tuple[np.ndarray, np.ndarray] | None = None, nozzle: np.ndarray | None = None) -> None:
        """``tip``, ``axis`` (away from the tip) and the coolant's ``nozzle`` seen from the joint of the table; ``room``: how that is turned and where it is."""
        spin, tool, clamping = pins[0], int(round(pins[1])) - 1, int(round(pins[2])) - 1
        clamping = min(max(clamping, 0), len(self.turned) - 1)
        tool = tool if 0 <= tool < len(self.row["tools"]) else -1
        p, d = self.seen(tip, axis, clamping)
        self.held, self.tool = clamping, tool
        cut = 0.0
        if self.last is None or self.last[3:5] != (tool, clamping):   # a hand changed something: nothing was cut on the way
            if self.last is not None:
                self.dirty = True
            self.last = (t, p, d, tool, clamping)
        elif tool >= 0:
            top = self.row["tools"][tool]["long"]
            far = max(float(np.linalg.norm(p - self.last[1])), float(np.linalg.norm(p + top * d - self.last[1] - top * self.last[2])))
            still = self.before is not None and float(np.abs(p - self.before[1]).max()) < 1e-4
            if far >= STEP or (still and far > 1e-3):
                self.where = [np.zeros(3), 0.0, math.inf, -math.inf, False]
                cut = self.sweep(self.last[1], self.last[2], p, d, tool, clamping, spin, far)
                if self.heat is not None:
                    way = p - self.last[1]
                    if cut > 0.02 * self.p ** 3:
                        spent, deep, middle, down = max(t - self.last[0], 1e-6), max(self.p, self.where[3] - self.where[2] + self.p), self.where[0] / self.where[1], float(way @ d) < -0.7 * float(np.linalg.norm(way))
                        self.heat.cut(cut, spent, max(float(np.linalg.norm(way)), 1e-3), deep, spin, tool, middle, down)
                        self.chips.cut(cut, spent, self.heat.made, deep, spin, tool, middle, down, self.name)
                    else:
                        self.heat.rests()
                        self.chips.rests()
                self.last = (t, p, d, tool, clamping)
        step = max(t - self.before[0], 1e-6) if self.before else 1e-3
        self.before = (t, p)
        need = self.row["need"]
        if self.heat is not None:
            need = self.heat.now["power"] * max(t - self.told, 1e-6) / cut if cut > 0 and self.heat.now.get("power") else 0.0
            turn, at = self.turned[clamping]
            round_, there = room or (np.eye(3), np.zeros(3))
            turn, at, nozzle, tip = round_ @ turn, round_ @ at + there, round_ @ (tip + 40 * axis if nozzle is None else nozzle) + there, round_ @ tip + there
            self.heat.go(t, clamping, turn, at, nozzle, tip, len(pins) > 3 and pins[3] > 0.5)
            self.chips.go(t, clamping, turn, at, (round_, there), nozzle, tip, round_ @ axis, spin, tool)
        self.told = self.last[0]
        self.sums[1] += (cut * need / step - self.sums[1]) * (1 - math.exp(-step / 0.05))

    def sweep(self, p0: np.ndarray, d0: np.ndarray, p1: np.ndarray, d1: np.ndarray, tool: int, clamping: int, spin: float, far: float) -> float:
        """The tool goes from one place to another; what it takes away (mm3)."""
        shape, many, cut, hits = self.row["tools"][tool], max(1, math.ceil(far / STEP - 1e-9)), 0.0, 0
        for k in range(1, many + 1):
            p, d = p0 + (p1 - p0) * k / many, d0 + (d1 - d0) * k / many
            d = d / np.linalg.norm(d)
            took = self._stamp(p, d, shape, spin >= TURNS)
            cut += took if spin >= TURNS else 0.0
            hits += (took > 0 and spin < TURNS) or self._hits(p, d, shape, clamping)
        if hits:
            self.sums[2] += far * hits / many
        if cut > 0:
            self.sums[0] += cut
            self.dirty = True
        return cut

    def _around(self, p: np.ndarray, d: np.ndarray, long: float, radius: float) -> tuple[slice, ...] | None:
        """The part of the grid that a cylinder from ``p`` along ``d`` reaches."""
        side = radius * np.sqrt(np.maximum(0, 1 - d * d)) + 1.01 * self.p
        a, b = np.minimum(p, p + long * d) - side, np.maximum(p, p + long * d) + side
        low = np.maximum(0, np.ceil((a - self.low) / self.p)).astype(int)
        high = np.minimum(self.size, np.floor((b - self.low) / self.p).astype(int) + 1)
        return None if (low >= high).any() else tuple(slice(i, j) for i, j in zip(low, high))

    def _stamp(self, p: np.ndarray, d: np.ndarray, shape: dict[str, Any], turns: bool) -> float:
        radius = shape["across"] / 2
        box = self._around(p, d, shape["long"], radius)
        if box is None:
            return 0.0
        here = self.field[box]
        if float(here.max()) <= -0.5 * self.p:
            return 0.0
        x, y, z = (self.axes[k][box[k]] - p[k] for k in range(3))
        x, y, z = x[:, None, None], y[None, :, None], z[None, None, :]
        up = (x * d[0] + y * d[1] + z * d[2]).astype(np.float32)
        away = np.sqrt(np.maximum(0, (x * x + y * y + z * z).astype(np.float32) - up * up))
        if shape["shape"] == "ball":
            outside = np.where(up < radius, np.hypot(away, up - radius) - radius, away - radius)
        else:
            outside = np.maximum(away - radius, -up)
        outside = np.maximum(outside, up - shape["long"])
        left = np.minimum(here, outside)
        if turns:
            took = float((np.clip(here / self.p + 0.5, 0, 1) - np.clip(left / self.p + 0.5, 0, 1)).sum()) * self.p ** 3
            if (self.heat is not None or self.looks) and took > 0:
                low, high = (np.array([getattr(s, k) for s in box]) for k in ("start", "stop"))
                self.changed = (low, high) if self.changed is None else (np.minimum(self.changed[0], low), np.maximum(self.changed[1], high))
                part = np.clip(here / self.p + 0.5, 0, 1) - np.clip(left / self.p + 0.5, 0, 1)
                self.where[0] += p * took + np.array([float((part * v).sum()) for v in (x, y, z)]) * self.p ** 3
                self.where[1] += took
                cut = part > 0.1
                on = up[cut]
                if len(on):
                    self.where[2], self.where[3] = min(self.where[2], float(on.min())), max(self.where[3], float(on.max()))
                    if self.looks and self.target is not None and not self.where[4]:          # does it make the wanted surface?
                        self.where[4] = bool((np.abs(left[cut] - self.target[box][cut]) < 0.6 * self.p).mean() > 0.1)
            with self.lock:
                here[...] = left
            return took
        return 1.0 if ((here > 0.5 * self.p) & (outside < -0.5 * self.p)).any() else 0.0

    def _hits(self, p: np.ndarray, d: np.ndarray, shape: dict[str, Any], clamping: int) -> bool:
        """Does the holder meet the block, or any of it what holds the part?"""
        u, v, _ = _frame(d)
        ring = [math.cos(a) * u + math.sin(a) * v for a in np.arange(12) * math.pi / 6]
        body = np.array([p + d * up + r * wide for up, wide in self._outline(shape) for r in ring])
        for low, high in self.row["clampings"][clamping]["hold"]:
            if ((body > np.array(low) + 0.05) & (body < np.array(high) - 0.05)).all(axis=1).any():
                return True
        turn, at = self.turned[clamping]
        there = body @ turn.T + at
        for low, high in self.row.get("around") or []:
            if ((there > np.array(low) + 0.05) & (there < np.array(high) - 0.05)).all(axis=1).any():
                return True
        at = np.round((body[12 * 5:] - self.low) / self.p).astype(int)       # the holder only: the tool may be in the block
        at = at[((at >= 0) & (at < self.size)).all(axis=1)]
        return bool(len(at)) and float(self.field[at[:, 0], at[:, 1], at[:, 2]].max()) > 0.5 * self.p

    @staticmethod
    def _outline(shape: dict[str, Any]) -> list[tuple[float, float]]:
        long, r, holder = shape["long"], shape["across"] / 2, shape["holder"] / 2
        return [(0.0, 0.0 if shape["shape"] == "ball" else r), *((long * k / 4, r) for k in range(1, 5)), *((long + up, wide) for up, wide in ((0.2, holder / 2), (0.2, holder), (12, holder), (24, holder), (36, holder)))]

    # -- what it is like -----------------------------------------------------------------------------------------------------------------
    def measure(self) -> None:
        if self.target is None:
            return
        slack, p = self.row["tolerance"], self.p
        near = np.clip(self.field, -1, 1), np.clip(self.target, -1, 1)
        part = np.clip(near[0] / p + 0.5, 0, 1) - np.clip(near[1] / p + 0.5, 0, 1)
        apart = near[0] - near[1]
        self.sums[3] = float(part[(part > 0) & (apart > slack)].sum()) * p ** 3
        self.sums[4] = float(np.abs(part[(part < 0) & (apart < -slack)]).sum()) * p ** 3

    def mesh(self) -> dict[str, np.ndarray]:
        """The surface (naive surface nets): points in the part's axes, normals, the kind of each point (0 raw, 1 as wanted, 2 gouged), triangles."""
        with self.lock:
            f = self.field.copy()
        inside = f > 0
        corners = [(i, j, k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
        cut = lambda a, c: a[tuple(slice(c[q], a.shape[q] - 1 + c[q]) for q in range(3))]                     # noqa: E731
        many = sum(cut(inside, c).astype(np.int8) for c in corners)
        cells = np.argwhere((many > 0) & (many < 8))
        number = np.full(many.shape, -1, dtype=np.int64)
        number[tuple(cells.T)] = np.arange(len(cells))
        values = {c: f[tuple((cells + c).T)] for c in corners}
        total, hits = np.zeros((len(cells), 3)), np.zeros(len(cells))
        for a in corners:
            for q in range(3):
                if a[q]:
                    continue
                b = tuple(1 if i == q else a[i] for i in range(3))
                crossed = (values[a] > 0) != (values[b] > 0)
                part = np.where(crossed, values[a] / np.where(crossed, values[a] - values[b], 1), 0)
                spot = np.array(a, dtype=float)[None] + part[:, None] * (np.arange(3) == q)
                total += np.where(crossed[:, None], spot, 0)
                hits += crossed
        points = self.low + self.p * (cells + total / hits[:, None])
        normals = -np.stack([sum(values[c] * (1 if c[q] else -1) for c in corners) for q in range(3)], 1)
        normals /= np.maximum(np.linalg.norm(normals, axis=1), 1e-9)[:, None]
        faces = []
        for q in range(3):
            u, v = (q + 1) % 3, (q + 2) % 3
            low, high = [slice(1, s - 1) for s in self.size], [slice(1, s - 1) for s in self.size]
            low[q], high[q] = slice(0, self.size[q] - 1), slice(1, self.size[q])
            a, b = inside[tuple(low)], inside[tuple(high)]
            for way in (True, False):
                at = np.argwhere(a & ~b if way else b & ~a)
                at += [0 if i == q else 1 for i in range(3)]
                four = [number[tuple((at - np.eye(3, dtype=int)[u] * i - np.eye(3, dtype=int)[v] * j).T)] for i, j in ((1, 1), (0, 1), (0, 0), (1, 0))]
                four = four if way else four[::-1]
                faces += [np.stack([four[0], four[1], four[2]], 1), np.stack([four[0], four[2], four[3]], 1)]
        kind = np.ones(len(cells), dtype=np.int64)
        if self.target is not None:
            off = np.mean([self.target[tuple((cells + c).T)] - values[c] for c in corners], axis=0)       # above 0: the wanted part reaches further out
            kind = np.where(off < -self.row["tolerance"], 0, np.where(off > self.row["tolerance"], 2, 1))
        return {"points": points.astype(np.float32), "normals": normals.astype(np.float32), "kind": kind, "faces": np.concatenate(faces).astype(np.uint32)}

    def packed(self, view: str = "") -> bytes:
        """For the 3-D view (static/solidwork.js): four counts, then points, normals (32-bit floats) and the triangles of each kind.
        ``view``: "heat" gives bands of temperature instead: points, bands, the coldest and the hottest (floats), a count for each band, then the
        same; "loose" gives the liquid and the chips: Heat.drops, Chips.drawn."""
        if view == "loose":
            return self.heat.drops() + self.chips.drawn() if self.heat is not None and self.chips is not None else b""
        m = self.mesh()
        if view == "heat" and self.heat is not None:
            warm = self.heat.at_points(m["points"].astype(float))
            low, high = float(warm.min(initial=self.heat.room)), max(float(warm.max(initial=self.heat.room)), self.heat.room + 5)
            band = np.clip((warm[m["faces"]].mean(axis=1) - low) / max(high - low, 1e-6) * BANDS, 0, BANDS - 1).astype(int)
            rows = [m["faces"][band == k] for k in range(BANDS)]
            return (np.array([len(m["points"]), BANDS], dtype="<u4").tobytes() + np.array([low, high], dtype="<f4").tobytes() + np.array([len(r) for r in rows], dtype="<u4").tobytes()
                    + m["points"].astype("<f4").tobytes() + m["normals"].astype("<f4").tobytes() + b"".join(r.astype("<u4").tobytes() for r in rows))
        kinds = m["kind"][m["faces"]]
        of = np.where((kinds == 2).any(axis=1), 2, np.where((kinds == 0).sum(axis=1) >= 2, 0, 1))
        rows = [m["faces"][of == k] for k in range(3)]
        return np.array([len(m["points"]), *(len(r) for r in rows)], dtype="<u4").tobytes() + m["points"].astype("<f4").tobytes() + m["normals"].astype("<f4").tobytes() + b"".join(r.astype("<u4").tobytes() for r in rows)

    def drawn(self) -> np.ndarray:
        """The block from its front right above, as the Camera instrument shows it: straw what still has to go, blue grey what is as wanted, red what was cut away wrongly."""
        self.measure()
        m, n = self.mesh(), self.width
        ahead = np.array([-0.55, 0.62, -0.56])
        ahead /= np.linalg.norm(ahead)
        right = np.cross(ahead, [0, 0, 1])
        right /= np.linalg.norm(right)
        above = np.cross(right, ahead)
        middle = (np.array(self.row["stock"][0]) + np.array(self.row["stock"][1])) / 2
        reach = float(np.linalg.norm(np.array(self.row["stock"][1]) - middle)) * 1.04
        shown = m["normals"] @ ahead < 0.15
        at, turn, kind = m["points"][shown] - middle, m["normals"][shown], m["kind"][shown]
        lit = np.clip(turn @ (np.array([0.35, -0.45, 0.82]) / 1.0), 0, 1) * 0.7 + 0.35
        color = np.array([RAW, DONE, GOUGED], dtype=float)[kind] * lit[:, None]
        px, py, deep = (at @ right / reach + 1) * n / 2, (1 - at @ above / reach) * n / 2, at @ ahead
        out = np.zeros((n, n, 3), dtype=np.uint8) + np.array([30, 33, 38], dtype=np.uint8)
        order = np.argsort(-deep, kind="stable")                    # what is nearer is painted later
        wide = max(1, math.ceil(self.p / reach * n / 2 * 0.95))
        px, py, color = px[order], py[order], np.clip(color[order], 0, 255).astype(np.uint8)
        zone, deepest = np.full((n, n), np.inf), deep[order]
        for i in range(-(wide // 2), wide - wide // 2 + 1):
            for j in range(-(wide // 2), wide - wide // 2 + 1):
                a, b = np.round(py).astype(int) + i, np.round(px).astype(int) + j
                good = (a >= 0) & (a < n) & (b >= 0) & (b < n)
                a, b, c, d = a[good], b[good], color[good], deepest[good]
                mine = np.full((n, n), np.inf)
                mine[a, b] = d                                       # the last one written is the nearest
                paint = np.zeros((n, n, 3), dtype=np.uint8)
                paint[a, b] = c
                closer = mine < zone - (0.0 if i == j == 0 else 0.3 * self.p)
                zone = np.where(closer, mine, zone)
                out[closer] = paint[closer]
        return out
