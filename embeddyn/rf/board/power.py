"""The supplies of a board: the voltage lost in the real copper, currents in traces and vias, and the impedance a chip sees over frequency.

DC: zones, pads and wide traces are a grid of squares, narrow traces are wires in it, vias join the layers; the ground's way back is
solved the same way. AC: the overlap of the supply's and the ground's planes is a rectangular cavity of the same area, so its
capacitance, the inductance between any two places and its resonances are there; capacitors hang on it through their mounting.
"""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu

from ..design.lines import C0, MU0
from ..kicad import _part
from .model import Board, BoardError, Raster, is_ground, is_supply
from .report import _between
from .signals import Analysis

EPS0 = 1 / (MU0 * C0 ** 2)
PLATING = 0.02                                                                 # mm of copper in a hole
MAX_NODES = 220_000
SIZES = re.compile(r"(?<!\d)(0201|0402|0603|0805|1206|1210|1812|2220)(?!\d)")
#          part's own inductance (H) and resistance (ohm): usual values of ceramic capacitors
CHIP = {"0201": (0.3e-9, 0.020), "0402": (0.4e-9, 0.015), "0603": (0.5e-9, 0.010), "0805": (0.6e-9, 0.007), "1206": (0.9e-9, 0.005), "1210": (0.9e-9, 0.004), "1812": (1.2e-9, 0.004), "2220": (1.5e-9, 0.004)}


def supplies(b: Board) -> list[dict[str, Any]]:
    """The supply nets, with who may feed them and who takes from them, by the parts' letters."""
    out = []
    for n in b.nets():
        own = b.of(n)
        refs: dict[str, int] = {}
        for p in own["pads"]:
            if p["ref"]:
                refs[p["ref"]] = refs.get(p["ref"], 0) + 1
        if not is_supply(n) and not (own["areas"] and not is_ground(n) and len(refs) > 1):
            continue
        kind = lambda r: re.match(r"[A-Za-z]*", r)[0].upper()                          # noqa: E731
        feeds = [r for r in refs if kind(r) in ("L", "FB")] or [r for r in refs if kind(r) in ("J", "P", "CN", "USB", "BT", "X", "F", "D", "SW", "TP")]
        chips = [r for r in refs if kind(r) in ("U", "IC", "Q", "M", "MOD")]
        if not feeds and len(chips) > 1:                                                 # a regulator has few pins
            pins = {r: sum(1 for p in b.pads if p["ref"] == r) for r in chips}
            feeds = [min(chips, key=lambda r: pins[r])]
        volts = _volts(n)
        out.append({"net": n, "volts": volts, "source": feeds[0] if feeds else "", "loads": [r for r in chips if r not in feeds[:1]] or [r for r in refs if r not in feeds[:1] and kind(r) in ("J", "P", "CN")][:4],
                    "refs": sorted(refs), "layers": sorted({q["layer"] for q in own["areas"]}, key=b.copper.index), "caps": len(capacitors(b, n))})
    return sorted(out, key=lambda r: (-len(r["layers"]), -len(r["refs"])))


def _volts(net: str) -> float:
    m = re.search(r"(\d+)V(\d+)", net, re.I) or re.search(r"(\d+)[.,](\d+)", net)
    if m:
        return float(f"{m[1]}.{m[2]}")
    m = re.search(r"(\d+)V", net, re.I) or re.search(r"\+(\d+)$", net)
    return float(m[1]) if m else 5.0 if "BUS" in net.upper() else 3.3


def ground_of(b: Board, net: str) -> str:
    """The ground that the parts of this supply share."""
    refs = {p["ref"] for p in b.of(net)["pads"]}
    count: dict[str, int] = {}
    for p in b.pads:
        if p["ref"] in refs and is_ground(p["net"]):
            count[p["net"]] = count.get(p["net"], 0) + 1
    return max(count, key=lambda n: count[n]) if count else next((n for n in b.nets() if is_ground(n)), "")


# -- direct current ----------------------------------------------------------------------------------------------------------------------
class Mesh:
    """One net's copper as resistors."""

    def __init__(self, b: Board, net: str, rho: float) -> None:
        own = b.of(net)
        if not (own["areas"] or own["tracks"]):
            raise BoardError(f"{net} has no copper: route it, or fill its zones (B) and save")
        self.b, self.net, self.rho = b, net, rho
        q = np.array([p for x in (*own["areas"], *own["tracks"], *own["pads"]) for p in x["points"]])
        box = (*map(float, q.min(0)), *map(float, q.max(0)))
        layers = max(1, len({x["layer"] for x in (*own["areas"], *own["tracks"])}))
        cell = max(0.08, math.sqrt((box[2] - box[0] + 0.5) * (box[3] - box[1] + 0.5) * layers / MAX_NODES))
        self.grid = g = Raster(box, cell)
        self.sheet = {name: np.zeros((g.ny, g.nx), bool) for name in b.copper}
        wires = []
        for a in own["areas"]:
            self.sheet[a["layer"]] |= g.fill([a["points"], *a["holes"]])
        for t in own["tracks"]:
            for p, r in zip(t["points"], t["points"][1:]):
                size = math.dist(p, r)
                if size < 1e-6:
                    continue
                if t["w"] >= 8 * cell:
                    nx, ny = -(r[1] - p[1]) / size * t["w"] / 2, (r[0] - p[0]) / size * t["w"] / 2
                    self.sheet[t["layer"]] |= g.fill([[(p[0] + nx, p[1] + ny), (r[0] + nx, r[1] + ny), (r[0] - nx, r[1] - ny), (p[0] - nx, p[1] - ny)]])
                else:
                    wires.append((t["layer"], p, r, t["w"], size))
        self.ids: dict[str, np.ndarray] = {}
        self.count = 0
        ties: list[tuple[int, int]] = []
        links: list[tuple[int, int, float]] = []
        for name, on in self.sheet.items():
            here = np.full(on.shape, -1, int)
            here[on] = np.arange(self.count, self.count + int(on.sum()))
            self.count += int(on.sum())
            self.ids[name] = here
        self.wires: list[dict[str, Any]] = []
        for name, p, r, w, size in wires:
            n = max(1, math.ceil(size / cell))
            k = np.linspace(0, 1, n + 1)
            j, i = g.index(p[0] + k * (r[0] - p[0]), p[1] + k * (r[1] - p[1]))
            nodes = [self._cell(name, int(a), int(c)) for a, c in zip(j, i)]
            each = rho * 1e3 * (size / n) / (w * self._t(name))
            first = len(links)
            for u, v, a, c, a2, c2 in zip(nodes, nodes[1:], j, i, j[1:], i[1:]):
                if u != v and not (self.sheet[name][a, c] and self.sheet[name][a2, c2]):
                    links.append((u, v, each))
            if len(links) > first:
                self.wires.append({"layer": name, "w": w, "a": p, "b": r, "links": (first, len(links))})
        # pads and via lands: the metal on them is thick, so each is one node
        self.pads: dict[str, list[int]] = {}
        for p in own["pads"]:
            before = None
            for name in p["layers"]:
                cells = self._spot(name, p["points"], (p["x"], p["y"]))
                ties += [(cells[0], c) for c in cells[1:]]
                self.pads.setdefault(p["ref"], []).append(cells[0]) if before is None else None
                if before is not None:
                    links.append((before[0], cells[0], self._barrel(before[1], name, max(p["drill"], 0.3))))
                before = (cells[0], name)
        self.holes: list[dict[str, Any]] = []
        for v in own["vias"]:
            before = None
            for name in b.copper[b.copper.index(v["top"]):b.copper.index(v["bottom"]) + 1]:
                r = v["d"] / 2
                j, i = g.index(v["x"], v["y"])
                if self.ids[name][j, i] < 0 and not self._near(name, v["x"], v["y"], r):
                    continue                                                             # it passes this layer without touching
                ring = [(v["x"] + r * math.cos(a), v["y"] + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 13)[:-1]]
                cells = self._spot(name, ring, (v["x"], v["y"]))
                ties += [(cells[0], c) for c in cells[1:]]
                if before is not None:
                    links.append((before[0], cells[0], self._barrel(before[1], name, max(v.get("drill") or v["d"] / 2, 0.1))))
                    self.holes.append({"x": v["x"], "y": v["y"], "drill": v.get("drill") or v["d"] / 2, "from": before[1], "to": name, "link": len(links) - 1})
                before = (cells[0], name)
        self._assemble(links, ties)

    def _t(self, layer: str) -> float:
        return next(r["t"] for r in self.b.stack if r.get("copper") == layer)

    def _barrel(self, a: str, c: str, drill: float) -> float:
        return self.rho * 1e3 * abs(self.b.depth[a] - self.b.depth[c]) / (math.pi * (drill + PLATING) * PLATING)

    def _cell(self, layer: str, j: int, i: int) -> int:
        if self.ids[layer][j, i] < 0:
            self.ids[layer][j, i] = self.count
            self.count += 1
        return int(self.ids[layer][j, i])

    def _near(self, layer: str, x: float, y: float, r: float) -> bool:
        (j0, j1), (i0, i1) = self.grid.index([x - r, x + r], [y - r, y + r])
        return bool((self.ids[layer][j0:j1 + 1, i0:i1 + 1] >= 0).any())

    def _spot(self, layer: str, ring: list[tuple[float, float]], centre: tuple[float, float]) -> list[int]:
        q = np.array(ring)
        lo, hi = q.min(0), q.max(0)
        (j0, j1), (i0, i1) = self.grid.index([lo[0], hi[0]], [lo[1], hi[1]])
        small = Raster((0, 0, 1, 1), self.grid.cell)
        small.x0, small.y0, small.nx, small.ny = self.grid.x0 + i0 * self.grid.cell, self.grid.y0 + j0 * self.grid.cell, int(i1 - i0 + 1), int(j1 - j0 + 1)
        on = np.argwhere(small.fill([ring]))
        j, i = self.grid.index(*centre)
        return [self._cell(layer, int(j), int(i)), *(self._cell(layer, int(j0 + a), int(i0 + c)) for a, c in on)]

    def _assemble(self, links: list[tuple[int, int, float]], ties: list[tuple[int, int]]) -> None:
        n = self.count
        if ties:
            a = np.array(ties)
            _, self.of = connected_components(coo_matrix((np.ones(len(a)), a.T), shape=(n, n)), directed=False)
        else:
            self.of = np.arange(n)
        u, v, c = [np.array([q[0] for q in links], int)], [np.array([q[1] for q in links], int)], [1 / np.maximum(np.array([q[2] for q in links], float), 1e-9)]
        self.n_links = len(links)
        self.sides: list[tuple[str, int, slice]] = []
        at = len(links)
        for name, on in self.sheet.items():
            g = self._t(name) * 1e-3 / self.rho
            here = self.ids[name]
            solid = here >= 0
            solid &= on | self._padded(name)
            for axis, (p, q, m) in enumerate(((here[:, :-1], here[:, 1:], solid[:, :-1] & solid[:, 1:]), (here[:-1], here[1:], solid[:-1] & solid[1:]))):
                u.append(p[m])
                v.append(q[m])
                c.append(np.full(int(m.sum()), g))
                self.sides.append((name, axis, slice(at, at + int(m.sum()))))
                at += int(m.sum())
        self.u, self.v, self.c = np.concatenate(u), np.concatenate(v), np.concatenate(c)
        a, d = self.of[self.u], self.of[self.v]
        m = int(self.of.max()) + 1
        self.g = coo_matrix((np.concatenate([self.c, self.c, -self.c, -self.c]), (np.concatenate([a, d, a, d]), np.concatenate([a, d, d, a]))), shape=(m, m)).tocsc()
        _, self.island = connected_components(self.g, directed=False)

    def _padded(self, name: str) -> np.ndarray:
        """Cells of pads and lands: they touch the sheet beside them."""
        if not hasattr(self, "_lands"):
            size = np.bincount(self.of)
            self._lands = size[self.of] > 1
        here = self.ids[name]
        return np.where(here >= 0, self._lands[np.maximum(here, 0)], False)

    def solve(self, source: list[int], loads: list[tuple[list[int], float]]) -> tuple[np.ndarray, list[bool]]:
        """The drop at every node (V, above 0) when the loads draw their amperes through the source's pads."""
        fixed = np.unique(self.of[source])
        there = np.isin(self.island, np.unique(self.island[fixed]))
        i = np.zeros(self.g.shape[0])
        reached = []
        for pads, amps in loads:
            nodes = [n for n in np.unique(self.of[pads]) if there[n]]
            reached.append(bool(nodes))
            for n in nodes:
                i[n] += amps / len(nodes)
        free = there.copy()
        free[fixed] = False
        at = np.flatnonzero(free)
        x = np.full(self.g.shape[0], np.nan)
        x[there] = 0.0
        if len(at):
            x[at] = splu(self.g[at][:, at]).solve(i[at])
        self.x = x
        self.flow = np.nan_to_num((x[self.of[self.v]] - x[self.of[self.u]]) * self.c)
        return x, reached

    # .. what to look at .................................................................................................................
    def picture(self) -> list[dict[str, Any]]:
        """Each layer's drop and current density, small enough to send."""
        out = []
        cell = self.grid.cell
        for name, here in self.ids.items():
            if not (here >= 0).any():
                continue
            drop = np.where(here >= 0, self.x[self.of[np.maximum(here, 0)]], np.nan)
            sums = [np.zeros(here.shape), np.zeros(here.shape)]
            solid = (here >= 0) & (self.sheet[name] | self._padded(name))
            for layer, axis, part in self.sides:
                if layer == name:
                    m = (solid[:, :-1] & solid[:, 1:]) if axis == 0 else (solid[:-1] & solid[1:])
                    full = np.zeros(m.shape)
                    full[m] = self.flow[part]
                    pad = ((0, 0), (0, 1)) if axis == 0 else ((0, 1), (0, 0))
                    q = np.pad(full, pad)
                    sums[axis] = (q + np.roll(q, 1, 1 - axis)) / 2
            dense = np.hypot(*sums) / (cell * self._t(name))                             # A per mm²
            dense[here < 0] = np.nan
            for w in self.wires:
                if w["layer"] == name:
                    amps = float(np.abs(self.flow[w["links"][0]:w["links"][1]]).max())
                    k = np.linspace(0, 1, max(2, int(math.dist(w["a"], w["b"]) / cell) + 1))
                    j, i = self.grid.index(w["a"][0] + k * (w["b"][0] - w["a"][0]), w["a"][1] + k * (w["b"][1] - w["a"][1]))
                    dense[j, i] = np.fmax(dense[j, i], amps / (w["w"] * self._t(name)))
            f = max(1, math.ceil(max(here.shape) / 260))
            ny, nx = here.shape[0] // f * f, here.shape[1] // f * f
            shrink = lambda a, how: how(np.where(np.isnan(a), -1.0, a)[:ny, :nx].reshape(ny // f, f, nx // f, f).swapaxes(1, 2).reshape(ny // f, nx // f, -1), 2)          # noqa: E731
            d, j = shrink(drop, np.max), shrink(dense, np.max)
            out.append({"layer": name, "x": self.grid.x0, "y": self.grid.y0, "cell": cell * f, "nx": nx // f, "ny": ny // f, "drop_mv": np.round(np.where(d < 0, -1, d * 1e3), 3).ravel().tolist(), "density": np.round(j, 2).ravel().tolist()})
        return out

    def hot(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        holes: dict[tuple[float, float], dict[str, Any]] = {}
        for h in self.holes:
            amps = abs(float(self.flow[h["link"]]))
            if amps > holes.get((h["x"], h["y"]), {"amps": -1})["amps"]:
                area = math.pi * (h["drill"] + PLATING) * PLATING
                holes[h["x"], h["y"]] = {"x": h["x"], "y": h["y"], "drill": h["drill"], "amps": amps, "rise_c": warmer(amps, area, False)}
        tracks = []
        for w in self.wires:
            amps = float(np.abs(self.flow[w["links"][0]:w["links"][1]]).max())
            outer = w["layer"] in (self.b.copper[0], self.b.copper[-1])
            tracks.append({"layer": w["layer"], "w": w["w"], "at": list(w["a"]), "amps": amps, "rise_c": warmer(amps, w["w"] * self._t(w["layer"]), outer)})
        return sorted(holes.values(), key=lambda r: -r["amps"])[:12], sorted(tracks, key=lambda r: -r["rise_c"])[:12]


def warmer(amps: float, area_mm2: float, outer: bool) -> float:
    """Kelvin above the board around it, by the curves of IPC-2221: on the careful side for wide copper."""
    mil2 = max(area_mm2, 1e-9) / 0.0254 ** 2
    return float((abs(amps) / ((0.048 if outer else 0.024) * mil2 ** 0.725)) ** (1 / 0.44))


def dc(a: Analysis, given: dict[str, Any]) -> dict[str, Any]:
    """The voltage at each load, the way there and back."""
    b, net = a.board, str(given.get("net") or "")
    if net not in a.nets:
        raise BoardError("choose a supply net")
    volts = _between(given.get("volts"), _volts(net), 0.01, 1e4, "voltage")
    temp = _between(given.get("temperature"), 25, -60, 250, "temperature")
    limit = _between(given.get("limit"), 3, 0.01, 50, "allowed drop")
    rho = 1.724e-8 * (1 + 0.00393 * (temp - 20))
    source = str(given.get("source") or "")
    loads = [(str(q.get("ref")), _between(q.get("amps"), 0.1, 0, 1000, f"current of {q.get('ref')}")) for q in given.get("loads") or [] if q.get("ref")]
    if not source:
        raise BoardError("say which part feeds the supply")
    if not loads or not any(i for _, i in loads):
        raise BoardError("say which parts take how much current")
    if any(r == source for r, _ in loads):
        raise BoardError(f"{source} cannot feed the supply and take from it")
    ground = str(given.get("ground") or ground_of(b, net))
    out: dict[str, Any] = {"net": net, "ground": ground, "volts": volts, "limit": limit, "source": source, "notes": [], "rows": [{"ref": r, "amps": i, "supply_mv": None, "ground_mv": 0.0} for r, i in loads]}
    for name, key in ((net, "supply_mv"), (ground, "ground_mv")):
        if not name:
            out["notes"].append("There is no ground net: only the way there is worked out.")
            continue
        try:
            m = Mesh(b, name, rho)
        except BoardError as error:
            if key == "supply_mv":
                raise
            out["notes"].append(f"{error}. The way back is left out.")
            continue
        if source not in m.pads:
            if key == "supply_mv":
                raise BoardError(f"{source} has no pad on {net}")
            out["notes"].append(f"{source} has no pad on {ground}: the way back is left out, so the real drop is larger.")
            continue
        usable = [(m.pads.get(r) or [], i) for r, i in loads]
        if key == "supply_mv" and (lost := [r for (r, _), (p, _) in zip(loads, usable) if not p]):
            raise BoardError(f"{', '.join(lost)} has no pad on {net}")
        if key == "ground_mv" and (lost := [r for (r, _), (p, _) in zip(loads, usable) if not p]):
            out["notes"].append(f"{', '.join(lost)} has no pad on {ground}: its way back is left out.")
        x, reached = m.solve(m.pads[source], [(p or m.pads[source], i) for p, i in usable])
        for row, (pads, _), ok in zip(out["rows"], usable, reached):
            if pads and not ok:
                if key == "supply_mv":
                    raise BoardError(f"{row['ref']} is not connected to {source} on {name}: a trace or a zone is missing, or the zones are not filled")
                out["notes"].append(f"{row['ref']} is not connected to {source} on {name}.")
            elif pads:
                row[key] = float(np.nanmax(x[m.of[pads]])) * 1e3
        holes, tracks = m.hot()
        out["supply" if key == "supply_mv" else "return"] = {"net": name, "layers": m.picture(), "vias": holes, "tracks": tracks, "cell": m.grid.cell, "watts": float((m.flow ** 2 / m.c).sum())}
    for r in out["rows"]:
        r["volts"] = volts - (r["supply_mv"] + r["ground_mv"]) / 1e3
        r["percent"] = (r["supply_mv"] + r["ground_mv"]) / 10 / volts
        r["ok"] = r["percent"] <= limit
    out["ok"] = all(r["ok"] for r in out["rows"])
    return out


# -- over frequency ------------------------------------------------------------------------------------------------------------------------
def capacitors(b: Board, net: str) -> list[dict[str, Any]]:
    """The capacitors between this supply and a ground."""
    by: dict[str, list[dict[str, Any]]] = {}
    for p in b.pads:
        by.setdefault(p["ref"], []).append(p)
    out = []
    for ref, two in by.items():
        if len(two) != 2 or not ref.upper().startswith("C"):
            continue
        hot = next((p for p in two if p["net"] == net), None)
        cold = next((p for p in two if is_ground(p["net"])), None)
        value = _part(ref, str(two[0]["value"]))
        if hot is None or cold is None or not value or "capacitance_f" not in value:
            continue
        size = SIZES.search(two[0]["footprint"])
        big = bool(re.search(r"CP_|Elec|Tantal|Radial", two[0]["footprint"], re.I))
        esl, esr = (3e-9, 0.15) if big else CHIP[size[1] if size else "0402"]
        out.append({"ref": ref, "farad": value["capacitance_f"], "size": "can" if big else size[1] if size else "?", "esl": esl, "esr": esr, "x": (hot["x"] + cold["x"]) / 2, "y": (hot["y"] + cold["y"]) / 2, "pads": (hot, cold)})
    return out


def _pair(b: Board, net: str, ground: str) -> dict[str, Any] | None:
    """The planes that face each other over the most area for their distance."""
    box = b.box()
    grid = Raster(box, max(0.1, math.sqrt((box[2] - box[0] + 1) * (box[3] - box[1] + 1) / 400_000)))
    masks: dict[tuple[str, str], np.ndarray] = {}
    for a in b.areas:
        if a["net"] in (net, ground):
            m = masks.setdefault((a["net"], a["layer"]), np.zeros((grid.ny, grid.nx), bool))
            m |= grid.fill([a["points"], *a["holes"]])
    best = None
    for (n, up), one in masks.items():
        for (k, low), two in masks.items():
            if n != net or k != ground or up == low:
                continue
            i, j = sorted((b.copper.index(up), b.copper.index(low)))
            both = one & two
            for between in b.copper[i + 1:j]:                                      # a plane in between shields them
                for other in (net, ground):
                    if (other, between) in masks:
                        both &= ~masks[other, between]
            area = float(both.sum()) * grid.cell ** 2
            if area < 25:
                continue
            names = [r.get("copper") for r in b.stack]
            rows = [r for r in b.stack[min(names.index(up), names.index(low)) + 1:max(names.index(up), names.index(low))] if "h" in r]
            h = sum(r["h"] for r in rows)
            er = h / sum(r["h"] / r["er"] for r in rows)
            farad = EPS0 * er * area / h * 1e-3
            if best is None or farad > best["farad"]:
                jj, ii = np.nonzero(both)
                best = {"layers": [up, low], "h": h, "er": er, "tand": sum(r["h"] * (r.get("tand") or 0) for r in rows) / h, "area": area, "farad": farad,
                        "box": (grid.x0 + ii.min() * grid.cell, grid.y0 + jj.min() * grid.cell, grid.x0 + (ii.max() + 1) * grid.cell, grid.y0 + (jj.max() + 1) * grid.cell)}
    return best


def _cavity(p: dict[str, Any], f: np.ndarray, spots: np.ndarray, port: float = 0.8) -> np.ndarray:
    """Impedances between places on two facing plates (the sum over their modes); ``spots`` in mm on the board."""
    x0, y0, x1, y1 = p["box"]
    shape = (x1 - x0) / (y1 - y0)
    a, b = math.sqrt(p["area"] * shape) * 1e-3, math.sqrt(p["area"] / shape) * 1e-3
    x = np.clip((spots[:, 0] - x0) / (x1 - x0), 0, 1)
    y = np.clip((spots[:, 1] - y0) / (y1 - y0), 0, 1)
    m, n = (np.arange(min(90, max(8, int(q * 1e3 / port)))) for q in (a, b))
    part = lambda k, at, size: np.where(k > 0, math.sqrt(2), 1.0)[:, None] * np.cos(math.pi * k[:, None] * at[None]) * np.sinc(k * port * 1e-3 / 2 / size)[:, None]             # noqa: E731
    shapes = (part(m, x, a)[:, None] * part(n, y, b)[None]).reshape(-1, len(spots))
    k2 = ((math.pi * m / a) ** 2)[:, None] + ((math.pi * n / b) ** 2)[None]
    k2 = k2.ravel()
    h = p["h"] * 1e-3
    out = np.empty((len(f), len(spots), len(spots)), complex)
    for i, q in enumerate(f):
        w = 2 * math.pi * q
        skin = math.sqrt(2 / (w * MU0 * 5.8e7))
        k = w * w * MU0 * EPS0 * p["er"] * (1 - 1j * (p["tand"] + min(skin / h, 1.0)))
        out[i] = (shapes * (1j * w * MU0 * h / (a * b) / (k2 - k))[:, None]).T @ shapes
    return out


def _mounting(b: Board, c: dict[str, Any], plane: dict[str, Any] | None) -> float:
    """The loop from a part's pads down to the planes."""
    if plane is None:
        return 0.5e-9
    side = c["pads"][0]["layers"][0]
    deep = min(abs(b.depth[side] - b.depth[q]) for q in plane["layers"]) or 0.05
    far, lead, r = math.dist((c["pads"][0]["x"], c["pads"][0]["y"]), (c["pads"][1]["x"], c["pads"][1]["y"])), 0.0, 0.15
    for p in c["pads"]:
        near = min(((math.hypot(v["x"] - p["x"], v["y"] - p["y"]), v) for v in b.of(p["net"])["vias"]), key=lambda q: q[0], default=None)
        if any(q["layer"] == side and q["net"] == p["net"] for q in b.areas) and side in plane["layers"]:
            continue
        lead += min(near[0], 10.0) if near else 10.0
        r = max(near[1].get("drill") or 0.3, 0.1) / 2 if near else r
    pads = [p["points"] for p in c["pads"]]
    wide = max(0.25, min(float(min(np.ptp(np.array(q), 0))) for q in pads) * 0.5)
    down = MU0 / math.pi * deep * 1e-3 * math.acosh(max(max(far, 0.5) / (2 * r), 1.05))
    return down + MU0 * deep * 1e-3 * lead / wide / (1 + deep / wide)


TRY = [("1 nF 0201", 1e-9, "0201"), ("10 nF 0402", 10e-9, "0402"), ("100 nF 0402", 100e-9, "0402"), ("1 µF 0402", 1e-6, "0402"), ("10 µF 0805", 10e-6, "0805")]          # of equals the first


def ac(a: Analysis, given: dict[str, Any]) -> dict[str, Any]:
    """The impedance that a chip sees between its supply and ground pins, against what its current steps allow."""
    b, net, load = a.board, str(given.get("net") or ""), str(given.get("load") or "")
    if net not in a.nets:
        raise BoardError("choose a supply net")
    pins = [p for p in b.of(net)["pads"] if p["ref"] == load]
    if not pins:
        raise BoardError(f"{load or 'The chip'} has no pad on {net}")
    volts = _between(given.get("volts"), _volts(net), 0.01, 1e4, "voltage")
    ripple = _between(given.get("ripple"), 3, 0.01, 50, "ripple")
    step = _between(given.get("step"), 0.5, 1e-6, 1e4, "current step")
    top = _between(given.get("top"), 50e6, 1e5, 5e9, "highest frequency")
    left = _between(given.get("left"), 70, 5, 100, "capacitance left at voltage") / 100
    vrm_r, vrm_f = _between(given.get("vrm_r"), 5, 0.01, 1e4, "regulator resistance") * 1e-3, _between(given.get("vrm_f"), 100e3, 100, 1e8, "regulator bandwidth")
    target = volts * ripple / 100 / step
    f = np.unique(np.concatenate([np.geomspace(1e4, 1e9, 240), [top]]))
    w = 2 * math.pi * f
    caps, ground = capacitors(b, net), ground_of(b, net)
    off = {str(r) for r in given.get("off") or []}
    plane = _pair(b, net, ground)
    centre = np.mean([(p["x"], p["y"]) for p in pins], 0)
    feed = [p for p in b.of(net)["pads"] if p["ref"] == str(given.get("source") or "")]
    home = np.mean([(p["x"], p["y"]) for p in feed], 0) if feed else centre
    notes = []
    branch = []
    for c in caps:
        c["mount"] = _mounting(b, c, plane)
        farad = c["farad"] * (left if c["farad"] >= 0.47e-6 and c["size"] != "can" else 1.0)
        c["used"] = farad
        branch.append(1 / (c["esr"] + 1j * w * (c["esl"] + c["mount"]) + 1 / (1j * w * farad)))
    on = [i for i, c in enumerate(caps) if c["ref"] not in off]
    source = 1 / (vrm_r + 1j * w * vrm_r / (2 * math.pi * vrm_f))
    if plane:
        spots = np.array([centre, home, *[(caps[i]["x"], caps[i]["y"]) for i in on]])
        z = _cavity(plane, f, spots)
        # each branch in turn on the plane's impedance matrix, so that places that lie on each other do no harm
        for k, y in enumerate([source, *[branch[i] for i in on]], 1):
            z = z - (y / (1 + y * z[:, k, k]))[:, None, None] * (z[:, :, k:k + 1] @ z[:, k:k + 1, :])
        seen = z[:, 0, 0]
        side = pins[0]["layers"][0]
        deep = min(abs(b.depth[side] - b.depth[q]) for q in plane["layers"])
        own = MU0 / math.pi * deep * 1e-3 * math.acosh(4.0) / max(1, len(pins))
        long = max(plane["box"][2] - plane["box"][0], plane["box"][3] - plane["box"][1]) * 1e-3
        plane_out = {**plane, "box": [float(v) for v in plane["box"]], "resonance": C0 / (2 * long * math.sqrt(plane["er"]))}
    else:
        notes.append(f"{net} has no plane that faces {ground or 'ground'}: each capacitor counts through the inductance of the trace to the chip, about 0.6 nH per mm.")
        y = np.zeros(len(f), complex)
        for at, q in [(home, source), *[((caps[i]["x"], caps[i]["y"]), branch[i]) for i in on]]:
            y = y + 1 / (1 / q + 1j * w * 0.6e-9 * max(math.dist(at, centre) * 1.3, 0.5))
        seen, own, plane_out = 1 / y, 0.3e-9 / max(1, len(pins)), None
    size = np.abs(seen + 1j * w * own)
    band = f <= top * 1.0001
    bad = band & (size > target)
    worst = int(np.argmax(np.where(band, size, 0)))
    spans, start = [], None
    for i, v in enumerate([*bad, False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            spans.append([float(f[start]), float(f[i - 1])])
            start = None
    out = {"net": net, "ground": ground, "load": load, "target": target, "top": top, "volts": volts, "ripple": ripple, "step": step, "f": f.tolist(), "z": np.round(size, 7).tolist(), "ok": not bad.any(),
           "worst": {"f": float(f[worst]), "z": float(size[worst])}, "bad": spans, "plane": plane_out, "pins": len(pins), "pin_l": own, "notes": notes,
           "caps": [{"ref": c["ref"], "farad": c["farad"], "used": c["used"], "size": c["size"], "mount": c["mount"], "esl": c["esl"], "esr": c["esr"], "own": 1 / (2 * math.pi * math.sqrt(c["used"] * (c["esl"] + c["mount"]))),
                     "far": math.dist((c["x"], c["y"]), centre), "x": c["x"], "y": c["y"], "on": c["ref"] not in off} for c in caps]}
    if bad.any():
        out["add"] = _suggest(f, seen, own, target, band, plane, b, pins)
        if (floor := 2 * math.pi * top * own) > target:
            notes.append(f"The {len(pins)} supply pin{'s' if len(pins) > 1 else ''} of {load} alone reach{'es' if len(pins) == 1 else ''} {floor * 1e3:.3g} mΩ at {top / 1e6:g} MHz: capacitors on the board cannot meet the target there. That is the chip's package's work; lower the highest frequency.")
    if any(c["size"] == "?" for c in caps):
        notes.append("For some capacitors the footprint does not say the size: 0402 is taken.")
    return out


def _suggest(f: np.ndarray, seen: np.ndarray, own: float, target: float, band: np.ndarray, plane: dict[str, Any] | None, b: Board, pins: list[dict[str, Any]]) -> dict[str, Any]:
    """Capacitors beside the chip that bring the impedance under the target, the most useful one first."""
    w = 2 * math.pi * f
    deep = min(abs(b.depth[pins[0]["layers"][0]] - b.depth[q]) for q in plane["layers"]) if plane else 0.2
    mount = 0.2e-9 + MU0 * deep * 1e-3 * 1.2
    worst = lambda z: float(np.max(np.abs(z + 1j * w * own)[band]) / target)                                   # noqa: E731
    excess = lambda z: float(np.sum(np.maximum(np.log(np.abs(z + 1j * w * own)[band] / target), 0)))              # noqa: E731
    added: dict[str, int] = {}
    before, z = excess(seen), seen
    for _ in range(24):
        if worst(z) <= 1:
            break
        best = None
        for name, farad, size in TRY:
            esl, esr = CHIP[size]
            new = 1 / (1 / z + 1 / (esr + 1j * w * (esl + mount) + 1 / (1j * w * farad * (0.7 if farad >= 0.47e-6 else 1))))
            left = excess(new)
            if best is None or left < best[0] - 1e-9:
                best = (left, name, new)
        if best is None or best[0] > before * 0.985:
            break
        before, z = best[0], best[2]
        added[best[1]] = added.get(best[1], 0) + 1
    return {"parts": [{"name": k, "count": v} for k, v in added.items()], "ok": worst(z) <= 1.0, "z": np.round(np.abs(z + 1j * w * own), 7).tolist()}
