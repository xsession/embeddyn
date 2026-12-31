"""The fast traces of a board: the way from pad to pad, its impedance piece by piece, delay and matching, coupling, and the waveform.

Each trace is cut where something under or beside it changes; every piece goes through the cross-section solver. Two-pin resistors
and capacitors in line join two nets to one signal, as the signal sees it.
"""
from __future__ import annotations

import heapq
import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

import numpy as np
from scipy.spatial import cKDTree

from ..design.lines import C0, MU0
from ..kicad import _part
from . import cross
from .model import Board, BoardError, Point, Raster, inside, is_ground, is_supply

STEP = 0.4                                                                    # mm between the places looked at along a trace
CELLS = 3_000_000                                                             # per layer, for the planes
EPS0 = 1 / (MU0 * C0 ** 2)
KINDS: list[dict[str, Any]] = [                                               # usual design values; the chip's own guide comes first
    {"id": "usb3", "name": "USB 3 SuperSpeed", "find": r"SS(TX|RX)|USB3|(^|[/_])(TX|RX)[12][+\-_PN]", "pair": True, "z": 90, "tol": 10, "skew": 0.13, "rate": 5e9, "rise": 5e-11},
    {"id": "usb2", "name": "USB 2.0", "find": r"USB|(^|[/_])D[+\-]$|(^|[/_])D[PMN]$", "pair": True, "z": 90, "tol": 15, "skew": 3.8, "rate": 480e6, "rise": 5e-10},
    {"id": "pcie", "name": "PCI Express", "find": r"PCI|PE[TR][XPN]?\d", "pair": True, "z": 85, "tol": 15, "skew": 0.13, "rate": 8e9, "rise": 3.5e-11},
    {"id": "hdmi", "name": "HDMI / DisplayPort", "find": r"HDMI|TMDS|(^|[/_])DP\d|DP_ML", "pair": True, "z": 100, "tol": 15, "skew": 0.25, "rate": 3.4e9, "rise": 7.5e-11},
    {"id": "ethernet", "name": "Ethernet", "find": r"ETH|MDI|(^|[/_])(TD|RD)[+\-_PN]|TRX?[DP]?\d", "pair": True, "z": 100, "tol": 10, "skew": 1.3, "rate": 125e6, "rise": 5e-10},
    {"id": "mipi", "name": "MIPI D-PHY", "find": r"MIPI|CSI|DSI", "pair": True, "z": 100, "tol": 10, "skew": 0.25, "rate": 1.5e9, "rise": 1.5e-10},
    {"id": "lvds", "name": "LVDS", "find": r"LVDS", "pair": True, "z": 100, "tol": 10, "skew": 0.6, "rate": 800e6, "rise": 3e-10},
    {"id": "pair", "name": "Other pair", "find": r"", "pair": True, "z": 100, "tol": 10, "skew": 1.0, "rate": 200e6, "rise": 5e-10},
    {"id": "ddr", "name": "DDR memory", "find": r"DDR|(^|[/_])DQ|(^|[/_])DM\d|SDRAM", "z": 50, "tol": 10, "spread": 2.5, "rate": 800e6, "rise": 2e-10},
    {"id": "rf", "name": "Radio, 50 Ω", "find": r"(^|[/_])(RF|ANT)([/_\d]|$)|ANTENNA", "z": 50, "tol": 10, "rate": 200e6, "rise": 1e-10},
    {"id": "sd", "name": "SD card / eMMC", "find": r"SDIO|SDMMC|EMMC|(^|[/_])SD\d?_", "z": 50, "tol": 15, "spread": 10, "rate": 100e6, "rise": 1e-9},
    {"id": "qspi", "name": "QSPI / Octal SPI", "find": r"QSPI|OSPI|QUADSPI|OCTOSPI", "z": 50, "tol": 15, "spread": 10, "rate": 200e6, "rise": 1e-9},
    {"id": "rgmii", "name": "RMII / RGMII", "find": r"R?G?MII", "z": 50, "tol": 15, "spread": 10, "rate": 250e6, "rise": 7.5e-10},
    {"id": "clock", "name": "Clock", "find": r"CLK|CLOCK|MCO", "z": 50, "tol": 15, "rate": 100e6, "rise": 1e-9},
]
_BY = {k["id"]: k for k in KINDS}
_POLAR = [(re.compile(a), b) for a, b in ((r"^(.*)\+$", r"-"), (r"^(.*[_\-.])P$", "N"), (r"^(.*D)P$", "M"), (r"^(.*D)P$", "N"), (r"^(.*\d)P$", "N"), (r"^(.*[TR]X)P$", "N"), (r"^(.*[_\-.])P(\d+)$", "N"), (r"^(.*D)P(\d+)$", "M"), (r"^(.*)_P_(.*)$", "_N_"),
                                                  (r"^(.*)\+(_.*)$", "-"), (r"^(.*D)P(_.*)$", "M"), (r"^(.*D)P(_.*)$", "N"))]


def partner(net: str, nets: set[str]) -> str | None:
    """The minus side of a pair's plus side, by the names KiCad and people use."""
    for pattern, other in _POLAR:
        m = pattern.match(net)
        if m and (mate := m[1] + other + (m[2] if m.lastindex == 2 else "")) in nets and mate != net:
            return mate
    return None


# -- planes ------------------------------------------------------------------------------------------------------------------------------
class Planes:
    """Which net's plane or pour lies at a place, for each copper layer."""

    def __init__(self, board: Board) -> None:
        box = board.box()
        cell = max(0.05, math.sqrt((box[2] - box[0] + 1) * (box[3] - box[1] + 1) / CELLS))
        self.board, self.grid, self.names = board, Raster(box, cell), [""]
        self.at: dict[str, np.ndarray] = {}
        for a in board.areas:
            if a["net"] not in self.names:
                self.names.append(a["net"])
            map_ = self.at.setdefault(a["layer"], np.zeros((self.grid.ny, self.grid.nx), np.int16))
            map_[self.grid.fill([a["points"], *a["holes"]])] = self.names.index(a["net"])

    def look(self, layer: str, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        map_ = self.at.get(layer)
        return np.zeros(len(x), np.int16) if map_ is None else map_[self.grid.index(x, y)]


@dataclass
class Piece:
    """A stretch of trace over which nothing changes."""
    net: str
    layer: str
    w: float
    points: list[Point]
    length: float
    up: str | None = None                                                     # the planes it refers to, and their nets
    down: str | None = None
    refs: tuple[str, ...] = ()
    sides: tuple[float, float] = (0.0, 0.0)
    gap: float = 0.0                                                           # to the pair's other trace; 0: alone
    line: dict[str, Any] = field(default_factory=dict)

    @property
    def delay(self) -> float:
        return self.length * 1e-3 * math.sqrt(self.line.get("eeff") or 4.0) / C0


def _measure(points: list[Point]) -> np.ndarray:
    q = np.array(points)
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])


def _cut(points: list[Point], s: np.ndarray, a: float, b: float) -> list[Point]:
    q = np.array(points)
    at = lambda v: (float(np.interp(v, s, q[:, 0])), float(np.interp(v, s, q[:, 1])))                  # noqa: E731
    return [at(a), *(tuple(map(float, q[i])) for i in range(len(s)) if a + 1e-6 < s[i] < b - 1e-6), at(b)]


class Analysis:
    """A board that is being looked at: the planes and the solved traces are kept."""

    def __init__(self, board: Board, rules: dict[str, Any] | None = None) -> None:
        self.board, self.rules = board, rules or {}
        self.planes = Planes(board)
        self.nets = set(board.nets())
        self.mate: dict[str, str] = {}
        for n in sorted(self.nets):
            other = partner(n, self.nets)
            if other and n not in self.mate and other not in self.mate:
                self.mate[n], self.mate[other] = other, n
        self._pieces: dict[str, list[tuple[int, list[Piece]]]] = {}
        self._trees: dict[str, tuple[cKDTree, np.ndarray]] = {}
        self._parts: dict[str, list[dict[str, Any]]] = {}
        for p in board.pads:
            self._parts.setdefault(p["ref"], []).append(p)

    # .. one trace ........................................................................................................................
    def _samples(self, net: str) -> dict[str, tuple[cKDTree, np.ndarray]]:
        """The net's traces as points on each layer: x, y, width, direction."""
        out: dict[str, list[tuple[float, ...]]] = {}
        for t in self.board.of(net)["tracks"]:
            s = _measure(t["points"])
            if s[-1] <= 0:
                continue
            n = max(2, math.ceil(s[-1] / (STEP / 4)) + 1)
            q, v = np.array(t["points"]), np.linspace(0, s[-1], n)
            x, y = np.interp(v, s, q[:, 0]), np.interp(v, s, q[:, 1])
            d = np.gradient(np.stack([x, y], 1), axis=0)
            d /= np.maximum(np.hypot(*d.T), 1e-9)[:, None]
            out.setdefault(t["layer"], []).extend(zip(x, y, [t["w"]] * n, *d.T))
        return {k: (cKDTree(np.array(v)[:, :2]), np.array(v)) for k, v in out.items()}

    def _split(self, t: dict[str, Any], mate: dict[str, tuple[cKDTree, np.ndarray]]) -> list[Piece]:
        b, s, layer = self.board, _measure(t["points"]), t["layer"]
        if s[-1] <= 1e-6 or layer not in b.copper:
            return []
        n = max(1, math.ceil(s[-1] / STEP))
        v = (np.arange(n) + 0.5) * s[-1] / n
        q = np.array(t["points"])
        x, y = np.interp(v, s, q[:, 0]), np.interp(v, s, q[:, 1])
        step = 1e-3 * s[-1]
        dx, dy = np.interp(v + step, s, q[:, 0]) - np.interp(v - step, s, q[:, 0]), np.interp(v + step, s, q[:, 1]) - np.interp(v - step, s, q[:, 1])
        size = np.maximum(np.hypot(dx, dy), 1e-12)
        nx, ny = -dy / size, dx / size
        at = b.copper.index(layer)
        mine = self.planes.names.index(t["net"]) if t["net"] in self.planes.names else -1

        def plane(order: Iterable[str]) -> tuple[np.ndarray, np.ndarray]:
            who, what = np.full(n, "", object), np.zeros(n, int)
            for name in order:
                seen = self.planes.look(name, x, y).astype(int)
                hit = (what == 0) & (seen > 0) & (seen != mine)
                who[hit], what[hit] = name, seen[hit]
            return who, what

        (up, nup), (down, ndown) = plane(reversed(b.copper[:at])), plane(b.copper[at + 1:])
        gaps = np.zeros((2, n))
        near = np.array([cross.height(b, layer, u or None, d or None) if u or d else 0.2 for u, d in zip(up, down)])
        reach = float(near.max()) * cross.FAR
        cell = self.planes.grid.cell
        for k in range(1, int(min(reach, 5) / cell) + 1):                         # look sideways for copper of another net on the same layer
            for side, sign in ((0, 1), (1, -1)):
                off = sign * (t["w"] / 2 + (k - 0.5) * cell)
                seen = self.planes.look(layer, x + nx * off, y + ny * off)
                hit = (gaps[side] == 0) & (seen > 0) & (seen != mine) & (k * cell <= near * cross.FAR)
                gaps[side][hit] = k * cell
        pair = np.zeros(n)
        if layer in mate:
            tree, rows = mate[layer]
            d, i = tree.query(np.stack([x, y], 1))
            across = np.abs((rows[i, 0] - x) * nx + (rows[i, 1] - y) * ny)                     # not to the nearest sample: to the line through it
            gap = across - t["w"] / 2 - rows[i, 2] / 2
            along = np.abs(rows[i, 3] * -ny + rows[i, 4] * nx) > 0.8
            pair = np.where((gap > 0) & (d < across + 0.2) & (gap < np.maximum(near * cross.FAR, 3 * t["w"])) & along, np.round(gap / 0.005) * 0.005, 0)
            side = (rows[i, 0] - x) * nx + (rows[i, 1] - y) * ny > 0
            gaps[0][(pair > 0) & side] = 0                                        # the partner stands there
            gaps[1][(pair > 0) & ~side] = 0
        keys = list(zip(up, down, nup, ndown, np.round(gaps[0], 2), np.round(gaps[1], 2), np.round(pair, 3)))
        out, start = [], 0
        for i in range(1, n + 1):
            if i < n and keys[i] == keys[start]:
                continue
            u, d, a, c, left, right, gap = keys[start]
            lo, hi = start * s[-1] / n, i * s[-1] / n
            out.append(Piece(t["net"], layer, t["w"], _cut(t["points"], s, lo, hi), hi - lo, u or None, d or None, tuple(dict.fromkeys(self.planes.names[k] for k in (c, a) if k)), (float(left), float(right)), float(gap)))
            start = i
        for p in out:
            self._line(p)
        return out

    def _line(self, p: Piece) -> None:
        if not (p.up or p.down):
            return
        if p.gap:
            sides = (max(p.sides), max(p.sides)) if any(p.sides) else (0.0, 0.0)
            p.line = cross.solve(self.board, p.layer, (p.w, p.w), (p.gap,), p.up, p.down, sides)
        else:
            p.line = cross.solve(self.board, p.layer, (p.w,), (), p.up, p.down, p.sides)

    def pieces(self, net: str) -> list[tuple[int, list[Piece]]]:
        if net not in self._pieces:
            mate = self._samples(self.mate[net]) if net in self.mate else {}
            self._pieces[net] = [(i, self._split(t, mate)) for i, t in enumerate(self.board.of(net)["tracks"])]
        return self._pieces[net]

    # .. nets that are one signal ...........................................................................................................
    def series(self, net: str) -> list[tuple[str, str, dict[str, float]]]:
        """Parts in line: their name, the net behind them and their value."""
        out = []
        for p in self.board.of(net)["pads"]:
            two = self._parts.get(p["ref"]) or []
            if not p["ref"] or len(two) != 2:
                continue
            other = two[1] if two[0] is p else two[0]
            n = other["net"]
            value = _part(p["ref"], str(p["value"]))
            if n and n != net and not is_ground(n) and not is_supply(n) and value and (value.get("resistance_ohm", 0) <= 150) and "inductance_h" not in value:
                out.append((p["ref"], n, value))
        return out

    def chain(self, net: str) -> list[str]:
        nets, todo = [net], [net]
        while todo and len(nets) < 6:
            for _, n, _ in self.series(todo.pop(0)):
                if n not in nets and n != self.mate.get(net):
                    nets.append(n)
                    todo.append(n)
        return nets

    def signals(self) -> list[dict[str, Any]]:
        """Every signal with copper, pairs together, and what is asked of it."""
        done: set[str] = set()
        out = []
        for net in sorted(self.nets, key=lambda n: -sum(_measure(t["points"])[-1] for t in self.board.of(n)["tracks"])):
            if net in done or is_ground(net) or is_supply(net) or not self.board.of(net)["tracks"]:
                continue
            nets = self.chain(net)
            other = self.chain(self.mate[net]) if net in self.mate else []
            if set(nets) & set(other):
                other = []
            done |= {*nets, *other}
            name = min(nets, key=lambda n: (len(n), n))
            if other and (partner(net, self.nets) is None):
                nets, other = other, nets
                name = min(nets, key=lambda n: (len(n), n))
            out.append({"id": name, "nets": nets, "mates": other, "rule": self.rule(name, bool(other))})
        self._group(out)
        return sorted(out, key=lambda s: (not s["rule"].get("fast"), s["rule"]["name"], s["id"]))

    def rule(self, name: str, pair: bool) -> dict[str, Any]:
        own = (self.rules.get("signals") or {}).get(name) or {}
        kind = own.get("kind")
        if not kind:
            of_class = (self.rules.get("classes") or {}).get(self.board.net_class.get(name, ""))
            kind = of_class or next((k["id"] for k in KINDS if k["find"] and bool(k.get("pair")) == pair and re.search(k["find"], name, re.I)), "pair" if pair else "")
        base = dict(_BY.get(kind) or {"id": "", "name": "Slow", "tol": 15, "rate": 20e6, "rise": 3e-9})
        base.pop("find", None)
        given = {k: float(own[k]) for k in ("z", "tol", "skew", "spread", "rate", "rise") if own.get(k) not in (None, "")}
        for k, v in given.items():
            if not (math.isfinite(v) and v > 0):
                raise BoardError(f"{name}: {k} must be above 0")
        return {**base, **given, "fast": bool(kind) and kind != "slow", "group": str(own.get("group") or "")}

    def _group(self, rows: list[dict[str, Any]]) -> None:
        """Buses: signals of one kind whose names differ in their number belong together."""
        for r in rows:
            if r["rule"]["group"] or not r["rule"].get("spread"):
                continue
            m = re.match(r"^(.*?)(DQS?|DM|D|A|DAT|IO|TXD|RXD)?[_\[]?\d+[\]_]?\w?$", r["id"].upper()) or re.match(r"^(.*[_/])(CLK|CMD|CS|SCK|NCS)\w*$", r["id"].upper())
            if m:
                lane = re.search(r"(\d+)\D*$", r["id"])
                byte = f" byte {int(lane[1]) // 8}" if r["rule"]["id"] == "ddr" and lane and (m[2] or "").startswith("DQ") and m[2] != "DQS" else ""
                r["rule"]["group"] = f"{m[1].strip('/_')}{byte}".strip() or r["rule"]["name"]

    # .. the way through the copper ..........................................................................................................
    def route(self, nets: list[str], start: str = "", stop: str = "") -> "Route":
        return Route(self, nets, start, stop)

    # .. neighbours ..........................................................................................................................
    def neighbours(self, nets: list[str], rise: float, own: Iterable[str] = ()) -> list[dict[str, Any]]:
        """Traces that run beside this one: how far, how close, and the noise they give at this rise time (parts of their swing)."""
        if not hasattr(self, "_all"):
            self._all: dict[str, tuple[cKDTree, np.ndarray, list[str]]] = {}
            by: dict[str, tuple[list[np.ndarray], list[str]]] = {}
            for n in self.nets:
                if is_ground(n) or is_supply(n):
                    continue
                for layer, (_, rows) in self._samples(n).items():
                    a, b = by.setdefault(layer, ([], []))
                    a.append(rows)
                    b += [n] * len(rows)
            for layer, (a, b) in by.items():
                rows = np.concatenate(a)
                self._all[layer] = (cKDTree(rows[:, :2]), rows, b)
        skip, found = {*nets, *own}, {}
        for net in nets:
            for _, pieces in self.pieces(net):
                for p in pieces:
                    if not (p.up or p.down) or p.layer not in self._all:
                        continue
                    tree, rows, names = self._all[p.layer]
                    s = _measure(p.points)
                    n = max(1, math.ceil(p.length / STEP))
                    v, q = (np.arange(n) + 0.5) * p.length / n, np.array(p.points)
                    at = np.stack([np.interp(v, s, q[:, 0]), np.interp(v, s, q[:, 1])], 1)
                    h = cross.height(self.board, p.layer, p.up, p.down)
                    e = np.array(p.points[-1]) - np.array(p.points[0])
                    e = e / max(np.hypot(*e), 1e-9)
                    for k, close in enumerate(tree.query_ball_point(at, 5 * h + p.w)):
                        best: dict[str, float] = {}
                        for i in close:
                            if names[i] in skip or abs(rows[i, 3] * e[0] + rows[i, 4] * e[1]) < 0.9:
                                continue
                            gap = math.dist(at[k], rows[i, :2]) - p.w / 2 - rows[i, 2] / 2
                            if 0 < gap < best.get(names[i], 5 * h):
                                best[names[i]] = gap
                        for other, gap in best.items():
                            row = found.setdefault((other, p.layer, p.up, p.down, p.w), {"gaps": [], "length": 0.0})
                            row["gaps"].append(gap)
                            row["length"] += p.length / n
        out: dict[str, dict[str, Any]] = {}
        for (other, layer, up, down, w), row in found.items():
            if row["length"] < 1.0:
                continue
            gap = max(float(np.mean(row["gaps"])), 0.02)
            q = cross.solve(self.board, layer, (w, w), (gap,), up, down)
            time = row["length"] * 1e-3 * math.sqrt(q["eeff"]) / C0
            r = out.setdefault(other, {"net": other, "length": 0.0, "gap": 1e9, "near": 0.0, "far": 0.0, "layer": layer})
            r["length"] += row["length"]
            r["gap"] = min(r["gap"], min(row["gaps"]))
            r["near"] = max(r["near"], q["next"] * min(1.0, 2 * time / rise))
            r["far"] += abs(q["fext"]) * row["length"] * 1e-3 / rise
        return sorted(out.values(), key=lambda r: -(r["near"] + r["far"]))[:12]


class Route:
    """The copper of one signal as a graph, and the way between two of its pads."""

    def __init__(self, a: Analysis, nets: list[str], start: str = "", stop: str = "") -> None:
        self.a, self.nets, self.nodes, self.edges = a, nets, [], []
        self.near: dict[int, list[int]] = {}
        self.pads: dict[str, int] = {}
        self._up: list[int] = []
        for net in nets:
            self._net(net)
        for net in nets:
            for ref, other, value in a.series(net):
                if other in nets and net < other:
                    two = [f"{p['ref']}.{p['number']}" for p in a._parts[ref]]
                    self._edge(self.pads[two[0]], self.pads[two[1]], {"kind": "part", "ref": ref, "value": value, "length": 0.0, "delay": 0.0})
        names = list(self.pads)
        joined = {ref for net in nets for ref, other, _ in a.series(net) if other in nets}
        ends = [n for n in names if n.rsplit(".", 1)[0] not in joined] or names
        self.ends, self.path, self.from_, self.to = ends, [], "", ""
        for given in (start, stop):
            if given and given not in self.pads:
                raise BoardError(f"no pad {given} on {nets[0]}")
        starts = [start] if start else ends
        best: tuple[float, str, str, list[tuple[int, bool]]] | None = None
        for s in starts[:24]:
            far, back = self._reach(self._root(self.pads[s]))
            for e in [stop] if stop else ends:
                d = far.get(self._root(self.pads[e]))
                if e != s and d is not None and (best is None or d > best[0] + 1e-9):
                    best = (d, s, e, self._back(back, self._root(self.pads[e])))
        if best:
            _, self.from_, self.to, self.path = best
        self.whole = len({self._island(self._root(self.pads[n])) for n in names}) <= 1

    # .. building .............................................................................................................................
    def _node(self, x: float, y: float, layer: str, what: str = "") -> int:
        self.nodes.append((x, y, layer, what))
        self._up.append(len(self.nodes) - 1)
        return len(self.nodes) - 1

    def _root(self, i: int) -> int:
        while self._up[i] != i:
            self._up[i] = self._up[self._up[i]]
            i = self._up[i]
        return i

    def _join(self, i: int, j: int) -> None:
        self._up[self._root(i)] = self._root(j)

    def _edge(self, i: int, j: int, what: dict[str, Any]) -> None:
        self.edges.append((i, j, what))

    def _net(self, net: str) -> None:
        b, own = self.a.board, self.a.board.of(net)
        first = len(self.nodes)
        spots: list[tuple[int, float, float, str, Any]] = []                       # node, place, layer, and what reaches how far
        for p in own["pads"]:
            i = self._node(p["x"], p["y"], p["layers"][0], f"{p['ref']}.{p['number']}")
            self.pads[f"{p['ref']}.{p['number']}"] = i
            spots += [(i, p["x"], p["y"], layer, p["points"]) for layer in p["layers"]]
        for v in own["vias"]:
            layers = b.copper[b.copper.index(v["top"]):b.copper.index(v["bottom"]) + 1]
            before = None
            for layer in layers:
                i = self._node(v["x"], v["y"], layer, "via")
                spots.append((i, v["x"], v["y"], layer, max(v["d"] / 2, 0.05)))
                if before is not None:
                    long = abs(b.depth[layer] - b.depth[self.nodes[before][2]])
                    self._edge(before, i, {"kind": "via", "length": long, "via": v, "from": self.nodes[before][2], "to": layer, "delay": self.via(v, long)["delay"]})
                before = i
        tracks = [(t, _measure(t["points"])) for t in own["tracks"]]
        ends = [(q[0], q[1], t["layer"], t["w"]) for t, s in tracks if s[-1] > 0 for q in (t["points"][0], t["points"][-1])]
        for (t, s), (_, pieces) in zip(tracks, self.a.pieces(net)):
            if not pieces:
                continue
            cuts = {0.0, float(s[-1])}
            q = np.array(t["points"])
            for x, y, layer, *_ in [*((x, y, layer) for _, x, y, layer, _ in spots), *ends]:
                if layer != t["layer"]:
                    continue
                e = np.diff(q, axis=0)
                k = np.clip(((x - q[:-1, 0]) * e[:, 0] + (y - q[:-1, 1]) * e[:, 1]) / np.maximum((e ** 2).sum(1), 1e-12), 0, 1)
                d = np.hypot(q[:-1, 0] + k * e[:, 0] - x, q[:-1, 1] + k * e[:, 1] - y)
                i = int(np.argmin(d))
                at = float(s[i] + k[i] * (s[i + 1] - s[i]))
                if d[i] <= max(t["w"] / 2, 0.02) and 0.02 < at < s[-1] - 0.02:
                    cuts.add(at)
            marks = sorted(cuts)
            places = [self._node(*_cut(t["points"], s, m, m)[0], t["layer"]) for m in marks]
            for i, x, y, layer, reach in spots:
                if layer != t["layer"]:
                    continue
                for n in places:
                    px, py = self.nodes[n][:2]
                    if math.hypot(px - x, py - y) <= reach + 1e-6 if isinstance(reach, float) else inside((px, py), reach) or math.hypot(px - x, py - y) < 0.02:
                        self._join(n, i)
            done = 0.0
            spans = []
            for p in pieces:
                spans.append((done, done + p.length, p))
                done += p.length
            for m, n, i, j in zip(marks, marks[1:], places, places[1:]):
                part = []
                for lo, hi, p in spans:
                    u, v = max(lo, m), min(hi, n)
                    if v - u > 1e-6:
                        part.append(Piece(p.net, p.layer, p.w, _cut(t["points"], s, u, v), v - u, p.up, p.down, p.refs, p.sides, p.gap, p.line))
                self._edge(i, j, {"kind": "track", "length": n - m, "pieces": part, "delay": sum(p.delay for p in part)})
        mine = [i for i in range(first, len(self.nodes)) if not self.nodes[i][3]]                      # trace ends that touch each other
        for layer in {self.nodes[i][2] for i in mine}:
            here = [i for i in mine if self.nodes[i][2] == layer]
            for a, c in cKDTree(np.array([self.nodes[i][:2] for i in here])).query_pairs(0.03):
                self._join(here[a], here[c])

    def _links(self) -> dict[int, list[tuple[int, int]]]:
        if not self.near:
            for k, (i, j, _) in enumerate(self.edges):
                a, b = self._root(i), self._root(j)
                if a != b:
                    self.near.setdefault(a, []).append((b, k))
                    self.near.setdefault(b, []).append((a, k))
        return self.near

    def _reach(self, start: int) -> tuple[dict[int, float], dict[int, tuple[int, int]]]:
        far, back, heap = {start: 0.0}, {}, [(0.0, start)]
        links = self._links()
        while heap:
            d, i = heapq.heappop(heap)
            if d > far[i]:
                continue
            for j, k in links.get(i, []):
                e = d + self.edges[k][2]["length"] + 1e-6
                if e < far.get(j, math.inf):
                    far[j], back[j] = e, (i, k)
                    heapq.heappush(heap, (e, j))
        return far, back

    def _island(self, i: int) -> int:
        return min(self._reach(i)[0])

    def _back(self, back: dict[int, tuple[int, int]], at: int) -> list[tuple[int, bool]]:
        out = []
        while at in back:
            i, k = back[at]
            out.append((k, self._root(self.edges[k][0]) == i))
            at = i
        return out[::-1]

    def via(self, v: dict[str, Any], length: float) -> dict[str, float]:
        """A plated hole as a coil and a capacitor (Johnson and Graham), the clearance in the planes taken as 0.25 mm."""
        r, er = max(v.get("drill") or v["d"] / 2, 0.1) / 2, next((x["er"] for x in self.a.board.stack if "er" in x and "mask" not in x), 4.4)
        h = length * 1e-3
        l = MU0 / (2 * math.pi) * h * max(math.log(4 * max(length, 0.05) / (2 * r)) + 1, 0.2)
        pad, hole = v["d"], v["d"] + 0.5
        c = 55.5e-12 * er * h * pad / (hole - pad)                                                       # 1.41 εr T D1/(D2-D1) pF, inches
        return {"l": l, "c": c, "delay": math.sqrt(l * c)}

    # .. what the way is like ................................................................................................................
    def steps(self) -> list[dict[str, Any]]:
        out = []
        for k, forward in self.path:
            what = self.edges[k][2]
            if what["kind"] == "track":
                for p in what["pieces"] if forward else reversed(what["pieces"]):
                    out.append({"kind": "track", "piece": p, "length": p.length, "delay": p.delay})
            else:
                out.append(what)
        return out

    @property
    def length(self) -> float:
        return sum(self.edges[k][2]["length"] for k, _ in self.path)

    @property
    def delay(self) -> float:
        return sum(self.edges[k][2]["delay"] for k, _ in self.path)

    def total(self) -> float:
        return sum(e["length"] for _, _, e in self.edges if e["kind"] == "track")

    # .. the electrical model ................................................................................................................
    def _abcd(self, what: dict[str, Any], f: np.ndarray, pair: bool) -> np.ndarray:
        w = 2j * math.pi * f
        m = np.zeros((len(f), 2, 2), complex)
        m[:, 0, 0] = m[:, 1, 1] = 1
        if what["kind"] == "part":
            v = what["value"]
            m[:, 0, 1] = v["resistance_ohm"] if "resistance_ohm" in v else 1 / (np.where(f > 0, w, 1e-3j) * v["capacitance_f"])
            return m
        if what["kind"] == "via":
            q = self.via(what["via"], what["length"])
            z, y = w * q["l"], w * q["c"] / 2
            m[:, 0, 0] = m[:, 1, 1] = 1 + z * y
            m[:, 0, 1], m[:, 1, 0] = z, y * (2 + z * y)
            return m
        for p in what["pieces"]:
            m = m @ _line(p, f, pair)
        return m

    def _load(self, node: int, f: np.ndarray, come: int, pair: bool, c: float, skip: set[int], deep: int = 0) -> np.ndarray:
        """The admittance of everything that hangs on a node beside the way: open branches with the inputs at their ends."""
        y = np.zeros(len(f), complex)
        if deep > 40:
            return y
        if deep and any(self._root(i) == node for n, i in self.pads.items() if n in self.ends):
            y = y + 2j * math.pi * f * c
        for j, k in self._links().get(node, []):
            if k == come or k in skip:
                continue
            skip.add(k)
            m = self._abcd(self.edges[k][2], f, pair)
            beyond = self._load(j, f, k, pair, c, skip, deep + 1)
            y = y + (m[:, 1, 0] + m[:, 1, 1] * beyond) / (m[:, 0, 0] + m[:, 0, 1] * beyond)
        return y

    def network(self, f: np.ndarray, pair: bool = False, c: float = 2e-12) -> np.ndarray:
        """The chain matrix from one end to the other; a pair counts as one of its halves (odd mode)."""
        if not self.path:
            raise BoardError(f"{self.nets[0]} does not go from one pad to another in copper traces")
        m = np.zeros((len(f), 2, 2), complex)
        m[:, 0, 0] = m[:, 1, 1] = 1
        used = {k for k, _ in self.path}
        for n, (k, forward) in enumerate(self.path):
            i, j, what = self.edges[k]
            step = self._abcd(what if forward or what["kind"] != "track" else {**what, "pieces": what["pieces"][::-1]}, f, pair)
            m = m @ step
            side = self._load(self._root(j if forward else i), f, k, pair, c, used)
            if n < len(self.path) - 1 and np.any(side):
                shunt = np.zeros_like(m)
                shunt[:, 0, 0] = shunt[:, 1, 1] = 1
                shunt[:, 1, 0] = side
                m = m @ shunt
        return m


def _line(p: Piece, f: np.ndarray, pair: bool) -> np.ndarray:
    q = p.line or {"z": 120.0, "eeff": 3.0, "copper": 0.5, "plastic": 0.3}                              # nothing to refer to: a guess that shows as a bump
    z = q["z"] / 2 if p.gap else q["z"]
    g = f / cross.F0
    gamma = (q["copper"] * np.sqrt(g) + q["plastic"] * g + 2j * math.pi * f * math.sqrt(q["eeff"]) / C0) * p.length * 1e-3
    m = np.empty((len(f), 2, 2), complex)
    m[:, 0, 0] = m[:, 1, 1] = np.cosh(gamma)
    m[:, 0, 1], m[:, 1, 0] = z * np.sinh(gamma), np.sinh(gamma) / z
    return m
