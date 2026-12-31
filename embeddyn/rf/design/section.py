"""Any number of strips in any stack of layers: a finite-element solution of the cross-section.

Rectangles of bilinear elements, fine at the strips' edges, solve Laplace's equation with and without the plastics. That gives the
capacitance and inductance matrices, from them the modes' impedances and speeds, the crosstalk of two lines, and the losses:
in the plastics from each one's share of the field's energy, in the copper from the charge on its surface in air, which is where
the current flows (skin effect). Quasi-static: right while the section is small against the wavelength.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np
from scipy.sparse import coo_matrix, csc_matrix
from scipy.sparse.linalg import splu

from .circuit import DesignError
from .lines import C0, ETA0, MU0, NEPER

EPS0 = 1 / (ETA0 * C0)
MAX_STRIPS = 8


def _graded(marks: list[float], low: float, high: float, fine: float, grow: float) -> np.ndarray:
    """Grid lines through every mark, ``fine`` apart there and wider in between."""
    marks = sorted({low, high, *marks})
    keep = [marks[0]]
    for m in marks[1:]:
        if m - keep[-1] > 1e-12:
            keep.append(m)
    out = [keep[0]]
    edges = set(keep[1:-1])
    for a, b in zip(keep, keep[1:]):
        size, left, right = b - a, a in edges, b in edges
        step = min(fine, size / 4)
        n_side: list[float] = []
        x, s = 0.0, step
        limit = size / 2 if left and right else size
        while x + s < limit * 0.999:
            x += s
            n_side.append(x)
            s *= grow
        if not (left or right):
            inner = list(np.linspace(0, size, 13)[1:-1])
        elif left and right:
            if n_side and limit - n_side[-1] < s / grow * 0.5:
                n_side.pop()
            inner = [*n_side, limit, *(size - v for v in reversed(n_side))]
        else:
            if n_side and limit - n_side[-1] < s / grow * 0.5:
                n_side.pop()
            inner = n_side if left else [size - v for v in reversed(n_side)]
        out += [a + v for v in inner] + [b]
    return np.array(out)


class Section:
    """``layers``: plastics from the ground up (h, er, tand); ``strips``: x (left edge), w, layer (the plastic it lies on top of), t, ground;
    ``cover``: height of a lid above the top plastic, 0 for open air; ``lid``: a ground right on the top plastic (stripline). A strip between two layers is embedded in the upper one."""

    def __init__(self, layers: list[Mapping[str, float]], strips: list[Mapping[str, Any]], cover: float = 0.0, fine: float = 1.0, lid: bool = False) -> None:
        if not layers or len(layers) > 12 or not strips or len(strips) > MAX_STRIPS:
            raise DesignError(f"a section has 1 to 12 layers and 1 to {MAX_STRIPS} strips")
        if any(q["h"] <= 0 or q["er"] < 1 or q.get("tand", 0) < 0 for q in layers) or any(s["w"] <= 0 or s["t"] <= 0 for s in strips) or cover < 0:
            raise DesignError("heights, widths and copper thickness must be above 0, εr at least 1")
        sizes = [*(q["h"] for q in layers), *(s["w"] for s in strips), *([cover] if cover else [])]
        if max(sizes) > 1000 * min(sizes) or max(s["t"] for s in strips) > 10 * max(sizes):
            raise DesignError("one size is over 1000 times another: check the units (mm, u, mil)")
        tops = np.cumsum([q["h"] for q in layers])
        self.layers, self.strips = layers, strips
        self.total = float(tops[-1])
        self.boxes = []
        for s in strips:
            if not 1 <= int(s["layer"]) <= len(layers):
                raise DesignError(f"a strip lies on layer 1 to {len(layers)}")
            y = float(tops[int(s["layer"]) - 1])
            self.boxes.append((s["x"], y, s["x"] + s["w"], y + s["t"]))
        for i, a in enumerate(self.boxes):
            if (cover or lid) and a[3] >= self.total + cover:
                raise DesignError("a strip touches the lid")
            for b in self.boxes[:i]:
                if a[0] < b[2] + 1e-9 and b[0] < a[2] + 1e-9 and a[1] < b[3] and b[1] < a[3]:
                    raise DesignError("two strips touch")
        x0, x1 = min(b[0] for b in self.boxes), max(b[2] for b in self.boxes)
        size = max(self.total, x1 - x0, max(b[3] for b in self.boxes))
        if x1 - x0 > 5000 * min(sizes):
            raise DesignError("the strips lie too far apart for their size: check the units (mm, u, mil)")
        room = 12 * size if not (cover or lid) else 6 * max(self.total + cover, x1 - x0)
        self.top = self.total + cover if cover or lid else self.total + 12 * size
        least = min([*(s["w"] for s in strips), *(q["h"] for q in layers), *(b[0] - a[2] for a in self.boxes for b in self.boxes if b[0] > a[2] and a[1] < b[3] and b[1] < a[3])])
        xs = [v for b in self.boxes for v in (b[0], b[2])]
        ys = [v for b in self.boxes for v in (b[1], b[3])] + [float(v) for v in tops]
        self.x = _graded(xs, x0 - room, x1 + room, least / 24 * fine, 1 + 0.22 * fine)
        self.y = _graded(ys, 0.0, self.top, min(least / 24 * fine, min(s["t"] for s in strips) / 3 * fine), 1 + 0.22 * fine)
        if len(self.x) * len(self.y) > 400_000:
            raise DesignError("the section has too fine details for its size")
        nx, ny = len(self.x), len(self.y)
        cx, cy = (self.x[1:] + self.x[:-1]) / 2, (self.y[1:] + self.y[:-1]) / 2
        self.kind = np.full((nx - 1, ny - 1), len(layers), int)                                          # air
        for k, (low, high) in enumerate(zip([0.0, *tops[:-1]], tops)):
            self.kind[:, (cy > low) & (cy < high)] = k
        self.owner = np.full((nx, ny), -1, int)                                                              # which conductor a node belongs to; 0 is ground
        self.owner[:, 0] = 0
        self.owner[[0, -1], :] = 0
        if cover or lid:
            self.owner[:, -1] = 0
        inside = np.zeros_like(self.kind, bool)
        count = 0
        self.signal = []
        for s, (a, b, c, d) in zip(strips, self.boxes):
            count += 0 if s.get("ground") else 1
            me = 0 if s.get("ground") else count
            if me:
                self.signal.append(s)
            eps = 1e-9 * size
            self.owner[np.ix_((self.x >= a - eps) & (self.x <= c + eps), (self.y >= b - eps) & (self.y <= d + eps))] = me
            inside[np.ix_((cx > a) & (cx < c), (cy > b) & (cy < d))] = True
        self.inside, self.n = inside, count
        if not count:
            raise DesignError("every strip is ground: one must carry a signal")

    def _stiffness(self, er: np.ndarray) -> csc_matrix:
        nx, ny = len(self.x), len(self.y)
        dx, dy = np.diff(self.x)[:, None], np.diff(self.y)[None, :]
        e = np.where(self.inside, 0, er)
        a, b = e * dy / dx / 6, e * dx / dy / 6
        idx = np.arange(nx * ny).reshape(nx, ny)
        corner = [idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]]
        kx = [[2, -2, -1, 1], [-2, 2, 1, -1], [-1, 1, 2, -2], [1, -1, -2, 2]]
        ky = [[2, 1, -1, -2], [1, 2, -2, -1], [-1, -2, 2, 1], [-2, -1, 1, 2]]
        rows, cols, vals = [], [], []
        for i in range(4):
            for j in range(4):
                rows.append(corner[i].ravel())
                cols.append(corner[j].ravel())
                vals.append((a * kx[i][j] + b * ky[i][j]).ravel())
        return coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(nx * ny,) * 2).tocsc()

    def _solve(self, er: np.ndarray) -> tuple[np.ndarray, np.ndarray, csc_matrix]:
        k, own = self._stiffness(er), self.owner.ravel()
        free = np.flatnonzero(own < 0)
        v = np.stack([(own == i + 1).astype(float) for i in range(self.n)], 1)
        v[free] = splu(k[free][:, free]).solve(-(k[free] @ v))
        return EPS0 * (v.T @ (k @ v)), v, k

    def solve(self, f: float, sigma: float = 5.8e7) -> dict[str, np.ndarray]:
        """Matrices per metre: c, l, g, r at the frequency ``f``."""
        er = np.array([*(q["er"] for q in self.layers), 1.0])[self.kind]
        c, v, _ = self._solve(er)
        air, u, k = self._solve(np.ones_like(er))
        low = MU0 * EPS0 * np.linalg.inv(air)
        g = np.zeros_like(c)
        for i, q in enumerate(self.layers):
            if q.get("tand"):
                only = self._stiffness(np.where(self.kind == i, q["er"], 0.0))
                g += 2 * math.pi * f * q["tand"] * EPS0 * (v.T @ (only @ v))
        # copper: the current on the surface goes with the charge in air
        q = (k @ u) * EPS0                                                                                       # charge at each node, for 1 V on each strip
        q = q @ np.linalg.inv(air)                                                                               # and for 1 C/m on each: 1 A gives the same pattern
        own = self.owner
        length = np.zeros(own.shape)
        metal = own >= 0
        half = lambda d: np.concatenate([[0], d / 2]) + np.concatenate([d / 2, [0]])                             # noqa: E731
        hx, hy = half(np.diff(self.x)), half(np.diff(self.y))
        length[:, 0] = hx
        if own[len(self.x) // 2, -1] == 0:
            length[:, -1] = hx
        for a, b, cc, d in self.boxes:
            i = np.flatnonzero((self.x >= a - 1e-12) & (self.x <= cc + 1e-12))
            j = np.flatnonzero((self.y >= b - 1e-12) & (self.y <= d + 1e-12))
            ix, iy = half(np.diff(self.x[i])), half(np.diff(self.y[j]))
            length[i, j[0]] += ix
            length[i, j[-1]] += ix
            length[i[0], j] += iy
            length[i[-1], j] += iy
        length[[0, -1], 1:] = 0                                                                                    # the far walls stand for infinity
        on = (metal & (length > 0)).ravel()
        rs = math.sqrt(math.pi * f * MU0 / sigma)
        r = rs * (q[on].T / length.ravel()[on]) @ q[on]
        dc = np.diag([1 / (sigma * s["w"] * s["t"]) for s in self.signal])
        r = np.sqrt(r ** 2 + dc ** 2) * np.sign(r + (r == 0))
        return {"c": c, "l": low, "g": g, "r": r}


def analyse(layers: list[Mapping[str, float]], strips: list[Mapping[str, Any]], f: float, cover: float = 0.0, length: float = 0.0, sigma: float = 5.8e7) -> dict[str, Any]:
    if f <= 0 or sigma <= 0 or length < 0:
        raise DesignError("the frequency must be above 0")
    s = Section(layers, strips, cover, 0.7)
    m = s.solve(f, sigma)
    coarse = Section(layers, strips, cover, 1.4).solve(f, sigma)
    spread = float(np.max(np.abs(np.diag(m["c"]) / np.diag(coarse["c"]) - 1)))
    lc, cc = m["l"], m["c"]
    speed, shapes = np.linalg.eig(lc @ cc)
    order = np.argsort(-speed.real)
    modes = []
    for i in order:
        v = shapes[:, i].real                                                                     # the modes' voltages; their currents are C v · speed
        v = v / v[np.argmax(np.abs(v))]
        vel = 1 / math.sqrt(speed[i].real)
        cur = cc @ v * vel
        power = float(v @ cur)
        modes.append({"v": v.tolist(), "eeff": (C0 / vel) ** 2, "speed": vel, "loss_copper_db_m": NEPER * float(cur @ m["r"] @ cur) / (2 * power), "loss_dielectric_db_m": NEPER * float(v @ m["g"] @ v) / (2 * power)})
    zc = np.linalg.inv(cc) @ _root(cc @ lc)
    out: dict[str, Any] = {"n": s.n, "c": cc, "l": lc, "r": m["r"], "g": m["g"], "zc": (zc + zc.T) / 2, "modes": modes, "accuracy": spread, "nodes": len(s.x) * len(s.y)}
    if s.n == 1:
        out |= {"z": math.sqrt(lc[0, 0] / cc[0, 0]), "eeff": modes[0]["eeff"], "loss_db_m": modes[0]["loss_copper_db_m"] + modes[0]["loss_dielectric_db_m"]}
    if s.n == 2:
        cs, cm, ls, lm = (cc[0, 0] + cc[1, 1]) / 2, -cc[0, 1], (lc[0, 0] + lc[1, 1]) / 2, lc[0, 1]
        ze, zo = math.sqrt((ls + lm) / (cs - cm)), math.sqrt((ls - lm) / (cs + cm))
        kc, kl = cm / cs, lm / ls
        out |= {"ze": ze, "zo": zo, "zdiff": 2 * zo, "zcommon": ze / 2, "next": (kc + kl) / 4, "fext_s_per_m": math.sqrt(ls * cs) * (kc - kl) / 2}
        if length:
            out["fext_ps"] = out["fext_s_per_m"] * length * 1e12
    return out


def _root(a: np.ndarray) -> np.ndarray:
    w, v = np.linalg.eig(a)
    return (v @ np.diag(np.sqrt(w)) @ np.linalg.inv(v)).real


__all__ = ["Section", "analyse"]
