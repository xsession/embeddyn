"""Harmonic balance: operating point, one or two tones, compression, efficiency, intermodulation, mixers and load pull.

The linear parts are solved in the frequency domain, the transistors and diodes in time, and Newton's method makes their
currents agree at every mixing product (Kundert and Sangiovanni-Vincentelli). The Jacobian is exact: the devices'
derivatives come from complex steps. The operating point is the same problem with DC alone.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from .circuit import GROUND, K_B, Q_E, Circuit, DesignError


# -- devices: currents and charges of the terminals from their voltages; analytic, so that a complex step differentiates them -----
def _exp(x: np.ndarray) -> np.ndarray:
    big = x.real > 40
    return np.where(big, math.exp(40) * (1 + x - 40), np.exp(np.where(big, 0, x)))


def _soft(x: np.ndarray) -> np.ndarray:
    big = x.real > 30
    return np.where(big, x, np.log1p(np.exp(np.where(big, 0, np.where(x.real < -700, -700, x)))))


def _depletion(v: np.ndarray, c0: float, vj: float, m: float) -> np.ndarray:
    if not c0:
        return 0 * v
    low = v.real < vj / 2
    u = np.where(low, v, 0)
    below = c0 * vj / (1 - m) * (1 - (1 - u / vj) ** (1 - m))
    q0, f2, f3 = c0 * vj / (1 - m) * (1 - 0.5 ** (1 - m)), 0.5 ** (1 + m), 1 - 0.5 * (1 + m)
    return np.where(low, below, q0 + c0 / f2 * (f3 * (v - vj / 2) + m / (2 * vj) * (v * v - vj * vj / 4)))


def _device(part: Mapping[str, Any], v: np.ndarray, vt: float) -> tuple[np.ndarray, np.ndarray]:
    if part["type"] == "D":
        x = v[0] - v[1]
        i = part["is"] * (_exp(x / (part["n"] * vt)) - 1)
        q = part["tt"] * i + _depletion(x, part["cj"], part["vj"], part["m"])
        return np.array([i, -i]), np.array([q, -q])
    if part["type"] == "NPN":
        sign = -1 if part["pnp"] else 1
        be, bc = sign * (v[1] - v[2]), sign * (v[1] - v[0])
        fwd, rev = part["is"] * (_exp(be / vt) - 1), part["is"] * (_exp(bc / vt) - 1)
        ic = (fwd - rev) * (1 - bc / part["vaf"]) - rev / part["br"]
        ib = fwd / part["bf"] + rev / part["br"]
        qbe = part["tf"] * fwd + _depletion(be, part["cje"], 0.75, 0.33)
        qbc = _depletion(bc, part["cjc"], 0.75, 0.33)
        return sign * np.array([ic, ib, -ic - ib]), sign * np.array([-qbc, qbe + qbc, -qbe])
    sign = -1 if part["p"] else 1
    gs, ds, gd = sign * (v[1] - v[2]), sign * (v[0] - v[2]), sign * (v[1] - v[0])
    veff = 0.05 * _soft((gs - part["vto"]) / 0.05)
    sat = np.tanh(part["alpha"] * ds)
    i = part["beta"] * veff ** 2 / (1 + part["theta"] * veff) * (1 + part["lam"] * ds * sat) * sat
    qgs, qgd, qds = part["cgs"] * gs, part["cgd"] * gd, part["cds"] * ds
    return sign * np.array([i, 0 * i, -i]), sign * np.array([qds - qgd, qgs + qgd, -qgs - qds])


def _derive(part: Mapping[str, Any], v: np.ndarray, vt: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    i, q = _device(part, v.astype(complex), vt)
    n = len(v)
    g, c = np.empty((n, *v.shape)), np.empty((n, *v.shape))
    for k in range(n):
        x = v.astype(complex)
        x[k] += 1e-30j
        di, dq = _device(part, x, vt)
        g[:, k], c[:, k] = di.imag / 1e-30, dq.imag / 1e-30
    return i.real, q.real, g, c


# -- the balance --------------------------------------------------------------------------------------------------------------------
class Balance:
    """One circuit with one set of frequencies; solved again and again with other powers and loads."""

    def __init__(self, circuit: Circuit, tones: list[float], order: int = 7) -> None:
        if len(tones) > 2 or any(t <= 0 for t in tones):
            raise DesignError("harmonic balance takes one or two tones above 0 Hz")
        if tones and not 1 <= order <= (24 if len(tones) == 1 else 9):
            raise DesignError("harmonics: 1 to 24 with one tone, order 1 to 9 with two")
        if not circuit.nodes:
            raise DesignError("the design has no parts")
        self.c = circuit
        if not tones:
            self.mix = [(0, 0)]
        elif len(tones) == 1:
            self.mix = [(k, 0) for k in range(order + 1)]
        else:
            self.mix = [(0, 0)] + [(a, b) for a in range(order + 1) for b in range(-order, order + 1)
                                   if abs(a) + abs(b) <= order and (a > 0 or b > 0)]
        f1, f2 = (list(tones) + [0.0, 0.0])[:2]
        raw = np.array([a * f1 + b * f2 for a, b in self.mix])
        self.flip = raw < 0                                                         # a mixing product below 0 Hz: its conjugate
        self.f = np.abs(raw)
        if len(tones) == 2 and np.any(self.f[1:] < 1e-9 * max(tones)):
            raise DesignError("the two tones share a multiple; move one a little")
        n1 = 1 if not tones else 4 * order + 2
        n2 = n1 if len(tones) == 2 else 1
        p1, p2 = (g.ravel() for g in np.meshgrid(2 * math.pi * np.arange(n1) / n1, 2 * math.pi * np.arange(n2) / n2, indexing="ij"))
        self.phase = (p1, p2)
        cols = [np.ones(n1 * n2)]
        for (a, b), flip in zip(self.mix[1:], self.flip[1:], strict=True):
            angle = (-1 if flip else 1) * (a * p1 + b * p2)
            cols += [np.cos(angle), -np.sin(angle)]
        self.to_time = np.array(cols).T
        self.to_freq = self.to_time.T * 2 / (n1 * n2)
        self.to_freq[0] /= 2
        self.m = len(cols)
        self.y0, _ = circuit.matrix(self.f, devices=False)
        self.active = sorted({circuit.index[n] for part in circuit.nonlinear for n in part["nodes"] if n not in GROUND})
        self.rest = [i for i in range(len(circuit.nodes)) if i not in self.active]
        self.vt = K_B * circuit.temperature / Q_E
        self.last: np.ndarray | None = None

    def _real(self, y: np.ndarray) -> np.ndarray:
        """Admittances per frequency as one real matrix over [node, coefficient]."""
        n = y.shape[1]
        out = np.zeros((n, self.m, n, self.m))
        out[:, 0, :, 0] = y[0].real
        k = np.arange(1, len(self.f))
        a, b = 2 * k - 1, 2 * k
        for i in range(n):
            for j in range(n):
                v = y[1:, i, j]
                out[i, a, j, a], out[i, a, j, b], out[i, b, j, a], out[i, b, j, b] = v.real, -v.imag, v.imag, v.real
        return out.reshape(n * self.m, n * self.m)

    def _vector(self, x: np.ndarray) -> np.ndarray:
        """Phasors [frequency, node] as real coefficients [node, m]."""
        out = np.empty((x.shape[1], self.m))
        out[:, 0] = x[0].real
        out[:, 1::2], out[:, 2::2] = x[1:].real.T, x[1:].imag.T
        return out

    def _phasor(self, x: np.ndarray) -> np.ndarray:
        out = np.empty((len(self.f), x.shape[0]), complex)
        out[0] = x[:, 0]
        out[1:] = (x[:, 1::2] + 1j * x[:, 2::2]).T
        return out

    def solve(self, drive: list[dict[str, Any]] = (), loads: Mapping[int, Mapping[int, complex]] | None = None) -> "Waves":
        """``drive``: port, tone (0 or 1), dbm. ``loads``: port → harmonic of tone 1 (0 for every other) → impedance."""
        c = self.c
        n = len(c.nodes)
        y, source = self.y0.copy(), np.zeros((len(self.f), n), complex)
        z = np.array([[zp] * len(self.f) for _, zp in c.ports], complex).reshape(len(c.ports), len(self.f))
        for port, table in (loads or {}).items():
            for k, (a, b) in enumerate(self.mix):
                harmonic = a + b                                                     # two tones: f1, f2 and products near them are "1"
                if k and harmonic in table:
                    z[port, k] = table[harmonic]
                elif k and 0 in table:
                    z[port, k] = table[0]
        for p, (node, _) in enumerate(c.ports):
            y[:, node, node] += 1 / z[p]
        for part in c.parts:
            if part["type"] == "VDC" and part["nodes"][0] not in GROUND:
                source[0, c.index[part["nodes"][0]]] += part["v"] / part["r"]
        rf = np.zeros_like(source)
        for item in drive:
            k = self.mix.index((1, 0) if item["tone"] == 0 else (0, 1))
            zs = z[item["port"], k]
            rf[k, c.ports[item["port"]][0]] += math.sqrt(8 * 1e-3 * 10 ** (item["dbm"] / 10) * zs.real) / zs
        act, rest = self.active, self.rest
        try:
            if rest:
                yr = np.linalg.solve(y[:, rest][:, :, rest], np.concatenate([y[:, rest][:, :, act], source[:, rest, None], rf[:, rest, None]], axis=2))
                link, s0, r0 = yr[:, :, :len(act)], yr[:, :, -2], yr[:, :, -1]
                cut = y[:, act][:, :, rest]
                red = y[:, act][:, :, act] - cut @ link
                isrc = source[:, act] - (cut @ s0[:, :, None])[:, :, 0]
                irf = rf[:, act] - (cut @ r0[:, :, None])[:, :, 0]
            else:
                red, isrc, irf = y, source[:, act], rf[:, act]
        except np.linalg.LinAlgError as error:
            raise DesignError("the circuit has no solution: a node is not connected") from error
        x = np.zeros((len(act), self.m))
        if act:
            lin, bias, tone = self._real(red), self._vector(isrc).ravel(), self._vector(irf).ravel()
            start = self.last if self.last is not None and self.last.shape == x.shape else None
            x = self._newton(lin, bias + tone, start)
            if x is None:                                                            # turn the supplies up, then the signal
                x = np.zeros((len(act), self.m))
                for base, level, count in ((0 * bias, bias, 10), (bias, tone, 16)):
                    if not np.any(level):
                        continue
                    done, step = 0.0, 1 / count
                    while done < 1:
                        to = min(1.0, done + step)
                        nxt = self._newton(lin, base + level * to, x)
                        if nxt is None:
                            step /= 3
                            if step < 1e-4:
                                raise DesignError("harmonic balance did not converge: lower the drive, or check the bias")
                        else:
                            x, done, step = nxt, to, step * 1.5
            self.last = x
        v = np.zeros((len(self.f), n), complex)
        va = self._phasor(x) if act else np.zeros((len(self.f), 0), complex)
        v[:, act] = va
        if rest:
            v[:, rest] = s0 + r0 - (link @ va[:, :, None])[:, :, 0]
        return Waves(self, v, z, list(drive))

    def _newton(self, lin: np.ndarray, source: np.ndarray, start: np.ndarray | None) -> np.ndarray | None:
        c, act, m = self.c, self.active, self.m
        where = {node: i for i, node in enumerate(act)}
        x = np.zeros((len(act), m)) if start is None else start.copy()
        w = np.zeros((m, m))
        for k in range(1, len(self.f)):
            w[2 * k - 1, 2 * k], w[2 * k, 2 * k - 1] = -2 * math.pi * self.f[k], 2 * math.pi * self.f[k]
        # current from charge: d/dt of each coefficient
        scale = max(np.abs(source).max(initial=0), 1e-6)
        for _ in range(60):
            t = x @ self.to_time.T
            res = (lin @ x.ravel() - source).reshape(len(act), m)
            jac = lin.reshape(len(act), m, len(act), m).copy()
            for part in c.nonlinear:
                pins = [where[c.index[p]] if p not in GROUND else -1 for p in part["nodes"]]
                v = np.array([t[p] if p >= 0 else np.zeros(t.shape[1]) for p in pins])
                with np.errstate(over="ignore", invalid="ignore"):
                    i, q, g, cap = _derive(part, v, self.vt)
                if not (np.isfinite(i).all() and np.isfinite(g).all() and np.isfinite(q).all() and np.isfinite(cap).all()):
                    return None
                for a, pa in enumerate(pins):
                    if pa < 0:
                        continue
                    res[pa] += self.to_freq @ i[a] + w @ (self.to_freq @ q[a])
                    for b, pb in enumerate(pins):
                        if pb >= 0 and (g[a, b].any() or cap[a, b].any()):
                            jac[pa, :, pb, :] += (self.to_freq * g[a, b]) @ self.to_time + w @ ((self.to_freq * cap[a, b]) @ self.to_time)
            try:
                dx = np.linalg.solve(jac.reshape(len(act) * m, -1), -res.ravel()).reshape(len(act), m)
            except np.linalg.LinAlgError:
                return None
            if not np.isfinite(dx).all():
                return None
            swing = np.abs(dx @ self.to_time.T).max(initial=0)
            x = x + dx * min(1.0, 0.5 / swing if swing > 0.5 else 1.0)
            if swing < 1e-9 or (swing < 1e-6 and np.abs(res).max() < 1e-9 * scale):
                return x
        return None


class Waves:
    """A solution: voltages of every node at every mixing product (peak phasors)."""

    def __init__(self, balance: Balance, v: np.ndarray, z: np.ndarray, drive: list[dict[str, Any]]) -> None:
        self.b, self.v, self.z, self.drive = balance, v, z, drive

    def power(self, port: int) -> np.ndarray:
        """Watts into the termination of a port at each mixing product; nothing meaningful at a driven tone."""
        v = self.v[:, self.b.c.ports[port][0]]
        p = np.abs(v) ** 2 * (1 / self.z[port]).real / 2
        p[0] *= 2
        return p

    def delivered(self, port: int, tone: int = 0) -> float:
        """Watts the source of a driven port puts into the circuit."""
        k = self.b.mix.index((1, 0) if tone == 0 else (0, 1))
        zs = self.z[port, k]
        level = next(d["dbm"] for d in self.drive if d["port"] == port and d["tone"] == tone)
        i = math.sqrt(8 * 1e-3 * 10 ** (level / 10) * zs.real) / zs
        v = self.v[k, self.b.c.ports[port][0]]
        return float((v * np.conj(i - v / zs)).real / 2)

    def supply(self) -> dict[str, dict[str, float]]:
        out = {}
        for part in self.b.c.parts:
            if part["type"] == "VDC" and part["nodes"][0] not in GROUND:
                v = float(self.v[0, self.b.c.index[part["nodes"][0]]].real)
                current = (part["v"] - v) / part["r"]
                out[part["id"]] = {"v": part["v"], "i": current, "w": part["v"] * current}
        return out

    def spectrum(self, port: int) -> list[dict[str, Any]]:
        p = self.power(port)
        rows = [{"f": float(f), "mix": list(m), "dbm": float(10 * np.log10(max(w, 1e-30) * 1e3))}
                for f, m, w in zip(self.b.f, self.b.mix, p, strict=True) if f > 0]
        return sorted(rows, key=lambda r: r["f"])

    def level(self, port: int, mix: tuple[int, int]) -> float:
        for k, m in enumerate(self.b.mix):
            if m == mix or m == (-mix[0], -mix[1]):
                return float(10 * np.log10(max(self.power(port)[k], 1e-30) * 1e3))
        raise DesignError(f"the mixing product {mix} is not among those computed: raise the order")

    def wave(self, node: str, points: int = 200) -> dict[str, list[float]]:
        """The node's voltage over one period of the first tone (the second tone at phase 0)."""
        a = np.linspace(0, 2 * math.pi, points)
        v = np.full(points, self.v[0, self.b.c.index[node]].real)
        for k, (m, _) in enumerate(self.b.mix[1:], 1):
            v = v + (self.v[k, self.b.c.index[node]] * np.exp((-1j if self.b.flip[k] else 1j) * m * a)).real
        return {"phase_deg": np.degrees(a).tolist(), "v": v.tolist()}


# -- operating point and small signals -------------------------------------------------------------------------------------------------
def operating_point(c: Circuit) -> dict[str, Any]:
    waves = Balance(c, []).solve()
    vt = K_B * c.temperature / Q_E
    volts = {node: float(waves.v[0, i].real) for node, i in c.index.items()}
    small, devices = [], {}
    for part in c.nonlinear:
        v = np.array([[volts.get(n, 0.0)] for n in part["nodes"]])
        i, _, g, cap = _derive(part, v, vt)
        i, g, cap = i[:, 0], g[:, :, 0], cap[:, :, 0]
        if part["type"] == "D":
            white = 2 * Q_E * (abs(i[0]) + 2 * part["is"]) * np.array([[1, -1], [-1, 1]])
            devices[part["id"]] = {"i": float(i[0]), "v": float(v[0, 0] - v[1, 0])}
        elif part["type"] == "NPN":                                                   # shot noise of base and collector
            cb, bb = 2 * Q_E * abs(i[0]), 2 * Q_E * abs(i[1])
            white = np.array([[cb, 0, -cb], [0, bb, -bb], [-cb, -bb, cb + bb]])
            devices[part["id"]] = {"ic": float(i[0]), "ib": float(i[1]), "vce": float(v[0, 0] - v[2, 0]), "gm": float(abs(g[0, 1]))}
        else:                                                                          # channel noise, long-channel factor 2/3
            ch = 4 * K_B * c.temperature * (2 / 3 * abs(g[0, 1]) + max(g[0, 0], 0) / 3)
            white = ch * np.array([[1, 0, -1], [0, 0, 0], [-1, 0, 1]])
            devices[part["id"]] = {"id": float(i[0]), "vds": float(v[0, 0] - v[2, 0]), "vgs": float(v[1, 0] - v[2, 0]), "gm": float(abs(g[0, 1]))}
        small.append((part, g, cap, white))
    return {"small": small, "devices": devices, "nodes": volts, "supply": waves.supply()}


# -- what designers ask for ---------------------------------------------------------------------------------------------------------------
def power_sweep(c: Circuit, f: float, levels: list[float], order: int = 7, source: int = 0, load: int = 1,
                loads: Mapping[int, Mapping[int, complex]] | None = None) -> dict[str, Any]:
    """Output power, gain, phase and efficiency over the source's available power, and where the gain has fallen by 1 dB."""
    _two(c, source, load)
    if not 1 <= len(levels) <= 200:
        raise DesignError("1 to 200 power levels")
    b, rows = Balance(c, [f], order), []
    for level in sorted(levels):
        w = b.solve([{"port": source, "tone": 0, "dbm": level}], loads)
        pout, dc = w.level(load, (1, 0)), sum(s["w"] for s in w.supply().values())
        phase = math.degrees(np.angle(w.v[1, c.ports[load][0]]))
        out_w, in_w = 1e-3 * 10 ** (pout / 10), w.delivered(source)
        rows.append({"pin": level, "pout": pout, "gain": pout - level, "phase": phase, "dc_w": dc,
                     "pae": 100 * (out_w - in_w) / dc if dc > 1e-9 else None, "de": 100 * out_w / dc if dc > 1e-9 else None,
                     "h2": w.level(load, (2, 0)) if order >= 2 else None, "h3": w.level(load, (3, 0)) if order >= 3 else None})
    unwrapped = np.degrees(np.unwrap(np.radians([r["phase"] for r in rows])))
    for r, p in zip(rows, unwrapped, strict=True):
        r["phase"] = float(p)
    p1 = None
    small = rows[0]["gain"]
    for a, d in zip(rows, rows[1:], strict=False):
        if d["gain"] <= small - 1 < a["gain"]:
            t = (a["gain"] - small + 1) / (a["gain"] - d["gain"])
            p1 = {"pin": a["pin"] + t * (d["pin"] - a["pin"]), "pout": a["pout"] + t * (d["pout"] - a["pout"])}
            break
    return {"f": f, "rows": rows, "gain": small, "p1db": p1, "waves": w}


def two_tone(c: Circuit, f1: float, f2: float, dbm: float, order: int = 5, source: int = 0, load: int = 1) -> dict[str, Any]:
    """Intermodulation of two equal tones, ``dbm`` each."""
    _two(c, source, load)
    if order < 3:
        raise DesignError("intermodulation needs an order of 3 or more")
    w = Balance(c, [f1, f2], order).solve([{"port": source, "tone": 0, "dbm": dbm}, {"port": source, "tone": 1, "dbm": dbm}])
    a, d, low, high = w.level(load, (1, 0)), w.level(load, (0, 1)), w.level(load, (2, -1)), w.level(load, (-1, 2))
    tone, im3 = (a + d) / 2, max(low, high)
    oip3 = tone + (tone - im3) / 2
    out = {"tone_dbm": tone, "im3_low_dbm": low, "im3_high_dbm": high, "im3_dbc": im3 - tone, "oip3": oip3, "iip3": oip3 - (tone - dbm), "spectrum": w.spectrum(load)}
    if order >= 5:
        out["im5_dbc"] = max(w.level(load, (3, -2)), w.level(load, (-2, 3))) - tone
    return out


def mixer(c: Circuit, lo: float, rf: float, lo_dbm: float, rf_dbm: float, order: int = 7, ports: tuple[int, int, int] = (0, 1, 2)) -> dict[str, Any]:
    """Conversion gain of a mixer: ``ports`` are those of LO, RF and IF."""
    if len(set(ports)) != 3 or not all(0 <= p < len(c.ports) for p in ports):
        raise DesignError("a mixer needs three ports: LO, RF and IF")
    p_lo, p_rf, p_if = ports
    w = Balance(c, [lo, rf], order).solve([{"port": p_lo, "tone": 0, "dbm": lo_dbm}, {"port": p_rf, "tone": 1, "dbm": rf_dbm}])
    down, up = w.level(p_if, (-1, 1)), w.level(p_if, (1, 1))
    return {"if_down": abs(rf - lo), "if_up": rf + lo, "gain_down": down - rf_dbm, "gain_up": up - rf_dbm, "lo_to_if": w.level(p_if, (1, 0)) - lo_dbm,
            "rf_to_if": w.level(p_if, (0, 1)) - rf_dbm, "lo_to_rf": w.level(p_rf, (1, 0)) - lo_dbm, "spectrum": w.spectrum(p_if)}


def load_pull(c: Circuit, f: float, dbm: float, order: int = 5, source: int = 0, load: int = 1, rings: int = 11, radius: float = 0.9,
              harmonics: Mapping[int, complex] | None = None, side: str = "load") -> dict[str, Any]:
    """Output power, gain and efficiency over the reflection coefficient of the load (or of the source), at constant drive."""
    _two(c, source, load)
    if not (3 <= rings <= 25 and 0 < radius < 1):
        raise DesignError("load pull: 3 to 25 rows, radius below 1")
    z0 = c.ports[load if side == "load" else source][1]
    b = Balance(c, [f], order)
    axis = np.linspace(-radius, radius, rings)
    grids = {k: np.full((rings, rings), np.nan) for k in ("pout", "gain", "pae")}
    failed = 0
    for iy in range(rings):
        for ix in (range(rings) if iy % 2 == 0 else range(rings - 1, -1, -1)):            # neighbours one after another converge quickly
            g = complex(axis[ix], axis[iy])
            if abs(g) > radius + 1e-9:
                continue
            z = z0 * (1 + g) / (1 - g)
            loads = {load if side == "load" else source: {0: complex(z0), **(harmonics or {}), 1: z}}
            try:
                w = b.solve([{"port": source, "tone": 0, "dbm": dbm}], loads)
            except DesignError:
                b.last, failed = None, failed + 1
                continue
            pout, dc = w.level(load, (1, 0)), sum(s["w"] for s in w.supply().values())
            grids["pout"][iy, ix], grids["gain"][iy, ix] = pout, pout - dbm
            if dc > 1e-9:
                grids["pae"][iy, ix] = 100 * (1e-3 * 10 ** (pout / 10) - w.delivered(source)) / dc
    out: dict[str, Any] = {"f": f, "pin": dbm, "z0": z0, "side": side, "axis": axis.tolist(), "failed": failed, "best": {}, "contours": {}}
    for name, grid in grids.items():
        if np.isnan(grid).all():
            continue
        iy, ix = np.unravel_index(np.nanargmax(grid), grid.shape)
        g, top = complex(axis[ix], axis[iy]), float(np.nanmax(grid))
        z = z0 * (1 + g) / (1 - g)
        out["best"][name] = {"value": top, "gamma": [g.real, g.imag], "z": [z.real, z.imag]}
        steps = (0.5, 1, 2, 3) if name != "pae" else (2, 5, 10, 20)
        out["contours"][name] = [{"level": top - s, "lines": contour(axis, axis, grid, top - s)} for s in steps]
    if not out["best"]:
        raise DesignError("no load converged: lower the drive, or check the bias")
    return out


def contour(xs: np.ndarray, ys: np.ndarray, grid: np.ndarray, level: float) -> list[list[list[float]]]:
    """Line segments where the grid passes a level (each cell as four triangles around its middle)."""
    out = []
    for i in range(len(ys) - 1):
        for j in range(len(xs) - 1):
            corner = [(xs[j], ys[i], grid[i, j]), (xs[j + 1], ys[i], grid[i, j + 1]), (xs[j + 1], ys[i + 1], grid[i + 1, j + 1]), (xs[j], ys[i + 1], grid[i + 1, j])]
            if any(math.isnan(p[2]) for p in corner):
                continue
            mid = tuple(sum(p[k] for p in corner) / 4 for k in range(3))
            for a in range(4):
                tri, cut = (corner[a], corner[(a + 1) % 4], mid), []
                for p, q in ((0, 1), (1, 2), (2, 0)):
                    u, v = tri[p], tri[q]
                    if (u[2] >= level) != (v[2] >= level):
                        t = (level - u[2]) / (v[2] - u[2])
                        cut.append([float(u[0] + t * (v[0] - u[0])), float(u[1] + t * (v[1] - u[1]))])
                if len(cut) == 2:
                    out.append(cut)
    return out


def _two(c: Circuit, source: int, load: int) -> None:
    if source == load or not all(0 <= p < len(c.ports) for p in (source, load)):
        raise DesignError("a source port and another port for the load are needed")
