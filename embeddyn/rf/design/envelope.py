"""Circuit envelope and Volterra analysis: what harmonic balance with one or two tones does not show.

*Envelope*: a carrier whose amplitude and phase follow a signal, a pulse say, or random symbols. The signal repeats, so its slow
time is an axis like the carrier's phase, and the balance is solved on the grid of both; every line, choke and bias capacitor has its
exact admittance at each side frequency. Hence memory shows: the bias that sags behind a pulse, a match that is narrower than the signal.
Newton's method with GMRES; its preconditioner is the circuit with the devices' slopes averaged over the slow time.

*Volterra*: small signals, two tones, up to the third order at the operating point (nonlinear currents method). Quick, exact in the limit of
small signals, and it tells which device, and which part of it, makes the intermodulation.
"""
from __future__ import annotations

import inspect
import math
from typing import Any

import numpy as np
from scipy.sparse.linalg import LinearOperator, gmres

from .circuit import GROUND, K_B, Q_E, Circuit, DesignError
from .nonlinear import Balance, _derive, _device, _two, operating_point

_TOL = "rtol" if "rtol" in inspect.signature(gmres).parameters else "tol"                         # its name before and after SciPy 1.12


class Envelope:
    """``k`` harmonics of ``f``, a signal of ``slow`` samples (odd) that repeats every ``period`` seconds."""

    def __init__(self, c: Circuit, f: float, period: float, slow: int, k: int = 5) -> None:
        if f <= 0 or period <= 0 or not 3 <= slow <= 801 or slow % 2 == 0 or not 1 <= k <= 11:
            raise DesignError("envelope: a carrier above 0, 1 to 11 harmonics, an odd number of 3 to 801 samples")
        if slow // 2 / period >= f / 2:
            raise DesignError("the signal is as fast as the carrier: take a lower rate or fewer samples")
        self.c, self.f, self.slow, self.fast = c, f, slow, 2 * k + 1
        self.act = sorted({c.index[n] for p in c.nonlinear for n in p["nodes"] if n not in GROUND})
        self.rest = [i for i in range(len(c.nodes)) if i not in self.act]
        self.kf, self.ks = np.fft.fftfreq(self.fast, 1 / self.fast).astype(int), np.fft.fftfreq(slow, 1 / slow).astype(int)
        self.freq = self.kf[:, None] * f + self.ks[None, :] / period
        flat = np.abs(self.freq).ravel()
        only, back = np.unique(np.round(flat, 3), return_inverse=True)
        y, _ = c.matrix(only)
        for node, z in c.ports:
            y[:, node, node] += 1 / z
        self.dc = int(np.flatnonzero(only == 0)[0])
        y = y[back.ravel()].reshape(self.fast, slow, len(c.nodes), len(c.nodes))
        self.y = np.where((self.freq < 0)[..., None, None], np.conj(y), y)
        self.vt = K_B * c.temperature / Q_E

    def _forward(self, v: np.ndarray) -> np.ndarray:
        return np.fft.fft2(v, axes=(0, 1), norm="forward")

    def _back(self, x: np.ndarray) -> np.ndarray:
        return np.fft.ifft2(x, axes=(0, 1), norm="forward").real

    def _devices(self, v: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Currents, charges and their slopes at every sample; ``v`` is [fast, slow, active node]."""
        n, where = len(self.act), {node: i for i, node in enumerate(self.act)}
        i, q = np.zeros_like(v), np.zeros_like(v)
        g, cap = np.zeros((*v.shape, n)), np.zeros((*v.shape, n))
        for part in self.c.nonlinear:
            pins = [where[self.c.index[p]] if p not in GROUND else -1 for p in part["nodes"]]
            u = np.array([v[..., p].ravel() if p >= 0 else np.zeros(v[..., 0].size) for p in pins])
            with np.errstate(over="ignore", invalid="ignore"):
                di, dq, dg, dc = _derive(part, u, self.vt)
            shape = v.shape[:2]
            for a, pa in enumerate(pins):
                if pa < 0:
                    continue
                i[..., pa] += di[a].reshape(shape)
                q[..., pa] += dq[a].reshape(shape)
                for b, pb in enumerate(pins):
                    if pb >= 0:
                        g[..., pa, pb] += dg[a, b].reshape(shape)
                        cap[..., pa, pb] += dc[a, b].reshape(shape)
        return i, q, g, cap

    def solve(self, port: int, wave: np.ndarray) -> np.ndarray:
        """``wave``: complex envelope of the source's available power, √mW; returns the voltages' spectrum [fast, slow, node]."""
        c, act, rest = self.c, self.act, self.rest
        n = len(c.nodes)
        bias = np.zeros((self.fast, self.slow, n), complex)
        for part in c.parts:
            if part["type"] == "VDC" and part["nodes"][0] not in GROUND:
                bias[0, 0, c.index[part["nodes"][0]]] += part["v"] / part["r"]
        node, z = c.ports[port]
        tone = np.zeros_like(bias)
        side = np.fft.fft(wave, norm="forward") * math.sqrt(8e-3 / z)                                    # peak current of the source
        tone[1, :, node] = side / 2
        tone[-1, :, node] = np.conj(side[(-np.arange(self.slow)) % self.slow]) / 2
        w = 2j * math.pi * self.freq[..., None]
        try:
            if rest:
                inner = np.linalg.solve(self.y[:, :, rest][:, :, :, rest], np.concatenate([self.y[:, :, rest][:, :, :, act], bias[:, :, rest, None], tone[:, :, rest, None]], axis=3))
                link, s0, r0 = inner[..., :len(act)], inner[..., -2], inner[..., -1]
                cut = self.y[:, :, act][:, :, :, rest]
                y = self.y[:, :, act][:, :, :, act] - cut @ link
                b0, t0 = bias[:, :, act] - (cut @ s0[..., None])[..., 0], tone[:, :, act] - (cut @ r0[..., None])[..., 0]
            else:
                y, b0, t0 = self.y, bias, tone
        except np.linalg.LinAlgError as error:
            raise DesignError("the circuit has no solution: a node is not connected") from error
        x = np.zeros((self.fast, self.slow, len(act)), complex)
        if act:
            op = operating_point(c)["nodes"]
            v = np.broadcast_to(np.array([op[c.nodes[i]] for i in act]), (self.fast, self.slow, len(act))).copy()
            done, step = 0.0, 0.5
            while done < 1:
                to = min(1.0, done + step)
                got = self._newton(y, w, b0 + t0 * to, v)
                if got is None:
                    step /= 2
                    if step < 1 / 64:
                        raise DesignError("the envelope did not converge: lower the drive, or take more harmonics")
                else:
                    v, done, step = got, to, step * 1.6
            x = self._forward(v)
        out = np.zeros((self.fast, self.slow, n), complex)
        out[:, :, act] = x
        if rest:
            out[:, :, rest] = s0 + r0 - (link @ x[..., None])[..., 0]
        return out

    def _newton(self, y: np.ndarray, w: np.ndarray, source: np.ndarray, v: np.ndarray) -> np.ndarray | None:
        fast, slow, n = v.shape
        scale = max(np.abs(source).max(), 1e-6)
        pick = (self.kf[:, None] - self.kf[None, :]) % fast                                                 # harmonic a from harmonic b
        for _ in range(40):
            i, q, g, cap = self._devices(v)
            if not (np.isfinite(i).all() and np.isfinite(g).all() and np.isfinite(q).all() and np.isfinite(cap).all()):
                return None
            res = (y @ self._forward(v)[..., None])[..., 0] + self._forward(i) + w * self._forward(q) - source
            gk, ck = (np.fft.fft(m.mean(1), axis=0, norm="forward") for m in (g, cap))                            # slopes averaged over the slow time
            block = np.zeros((slow, fast, n, fast, n), complex)
            for m in range(slow):
                block[m] = np.transpose(gk[pick] + w[:, m, 0][:, None, None, None] * ck[pick], (0, 2, 1, 3))
            a = np.arange(fast)
            block[:, a, :, a, :] += y
            try:
                inverse = np.linalg.inv(block.reshape(slow, fast * n, fast * n))
            except np.linalg.LinAlgError:
                return None

            def smooth(r: np.ndarray) -> np.ndarray:
                r = np.transpose(r.reshape(fast, slow, n), (1, 0, 2)).reshape(slow, -1, 1)
                return np.transpose((inverse @ r).reshape(slow, fast, n), (1, 0, 2))

            def apply(u: np.ndarray) -> np.ndarray:
                dv = u.reshape(fast, slow, n)
                spec = self._forward(dv)
                r = (y @ spec[..., None])[..., 0] + self._forward((g @ dv[..., None])[..., 0]) + w * self._forward((cap @ dv[..., None])[..., 0])
                return self._back(smooth(r)).ravel()

            size = fast * slow * n
            dv, _ = gmres(LinearOperator((size, size), matvec=apply, dtype=float), self._back(smooth(-res)).ravel(), atol=0, restart=60, maxiter=4, **{_TOL: 1e-6})
            if not np.isfinite(dv).all():
                return None
            swing = np.abs(dv).max()
            v = v + dv.reshape(v.shape) * min(1.0, 0.5 / swing if swing > 0.5 else 1.0)
            if swing < 1e-7 or (swing < 1e-5 and np.abs(res).max() < 1e-7 * scale):
                return v
        return None


SIGNALS = ("pulse", "two tones", "qpsk", "16qam", "64qam")


def envelope(c: Circuit, f: float, dbm: float, signal: str = "pulse", rate: float = 1e6, symbols: int = 32, duty: float = 0.5, order: int = 5, source: int = 0, load: int = 1, seed: int = 1) -> dict[str, Any]:
    """``dbm``: a pulse's top, a modulated signal's mean, each of two tones. ``rate``: pulses, beats or symbols per second."""
    from .system import _map, _root_raised_cosine
    _two(c, source, load)
    if signal not in SIGNALS or rate <= 0:
        raise DesignError(f"a signal is one of {', '.join(SIGNALS)}, at a rate above 0")
    points = None
    if signal == "pulse":
        if not 0.02 <= duty <= 0.98:
            raise DesignError("a pulse lasts 2 to 98 % of its period")
        slow, period = 257, 1 / rate
        x = (np.arange(slow) + 0.5) / slow
        edge = 0.02 * min(duty, 1 - duty) / 0.5
        wave = 0.5 * (np.tanh((x - 0.1 * (1 - duty)) / edge) - np.tanh((x - 0.1 * (1 - duty) - duty) / edge)) + 0j
    elif signal == "two tones":
        slow, period = 41, 1 / rate
        wave = 2 * np.cos(math.pi * 2 * np.arange(slow) / slow) + 0j                                              # f ± rate
    else:
        if not 8 <= symbols <= 96:
            raise DesignError("8 to 96 symbols")
        per, over = {"qpsk": 2, "16qam": 4, "64qam": 6}[signal], 8
        points = _map(np.random.default_rng(seed).integers(0, 2, symbols * per), per)
        raised = np.zeros(symbols * over, complex)
        raised[::over] = points
        pulse = np.zeros(symbols * over)
        for i, h in enumerate(_root_raised_cosine(0.25, over)):
            pulse[(i - 12 * over) % (symbols * over)] += h
        shape = np.fft.fft(pulse)
        spec = np.fft.fft(raised) * shape
        slow, period = symbols * over - 1, symbols / rate
        cut = slow // 2
        spec = np.concatenate([spec[:cut + 1], spec[-cut:]])                                                       # an odd number of samples of the same wave
        wave = np.fft.ifft(spec) * slow / (symbols * over)
        wave /= math.sqrt(np.mean(np.abs(wave) ** 2))
    wave = wave * 10 ** (dbm / 20)
    e = Envelope(c, f, period, slow, order)
    v = e.solve(source, wave)
    node, z = c.ports[load]
    out = np.fft.ifft(v[1, :, node], norm="forward") * 2 / math.sqrt(2 * z) * math.sqrt(1e3)                       # √mW into the load
    t = np.arange(slow) * period / slow
    level = lambda a: 10 * np.log10(np.maximum(np.abs(a) ** 2, 1e-12))                                             # noqa: E731
    strong = np.abs(wave) > 0.1 * np.abs(wave).max()
    ratio = np.where(strong, out / np.where(strong, wave, 1), np.nan)
    phase = np.degrees(np.angle(ratio * np.exp(-1j * np.angle(np.nansum(ratio)))))
    rows = {"t": t, "pin_dbm": level(wave), "pout_dbm": level(out), "gain_db": np.where(strong, level(out) - level(wave), np.nan), "phase_deg": phase, "f": f, "signal": signal, "period": period}
    supplies = {}
    for part in c.parts:
        if part["type"] == "VDC" and part["nodes"][0] not in GROUND:
            s = np.fft.ifft(v[0, :, c.index[part["nodes"][0]]], norm="forward").real
            supplies[part["id"]] = (part["v"] - s) / part["r"]
    rows["supply_a"] = supplies
    mean = {k: float(np.mean(i)) for k, i in supplies.items()}
    dc = sum(part["v"] * mean[part["id"]] for part in c.parts if part["id"] in mean)
    rows["mean"] = {"pin_dbm": float(10 * np.log10(np.mean(np.abs(wave) ** 2))), "pout_dbm": float(10 * np.log10(np.mean(np.abs(out) ** 2))), "dc_w": dc, "efficiency": 100 * float(np.mean(np.abs(out) ** 2)) * 1e-3 / dc if dc > 1e-9 else None}
    slow_v = {}
    for part in c.nonlinear:
        for n in part["nodes"]:
            if n not in GROUND and "#" not in n:
                slow_v[n] = np.fft.ifft(v[0, :, c.index[n]], norm="forward").real
    rows["bias_v"] = slow_v
    # memory: how far the gain differs at the same input level
    x, y = np.abs(wave[strong]), ratio[strong]
    # a curve of the gain over the level: what is left over is memory
    fit = np.polynomial.polynomial.polyfit(x ** 2 / (x ** 2).max(), y, min(4, max(len(x) // 8, 1)), w=x)
    static = np.polynomial.polynomial.polyval(x ** 2 / (x ** 2).max(), fit)
    rows["memory_percent"] = 100 * float(np.sqrt(np.sum(np.abs((y - static) * x) ** 2) / np.sum(np.abs(y * x) ** 2)))
    if signal == "pulse":
        on = np.abs(wave) > 0.9 * np.abs(wave).max()
        g = rows["gain_db"][on]
        rows["droop_db"] = float(g[-1] - g[0]) if len(g) > 1 else 0.0
    if signal == "two tones":
        s = np.fft.fft(out, norm="forward")
        db = lambda k: float(level(np.array([s[k]]))[0])                                                            # noqa: E731
        tone = (db(1) + db(-1)) / 2
        rows["two_tone"] = {"tone_dbm": tone, "im3_low_dbc": db(-3) - tone, "im3_high_dbc": db(3) - tone}
    if points is not None:
        spec = np.fft.fft(out)
        full = np.zeros(symbols * over, complex)
        full[:cut + 1], full[-cut:] = spec[:cut + 1], spec[-cut:]
        got = np.fft.ifft(full * np.conj(shape))[::over]
        got = got * (np.vdot(got, points) / np.vdot(got, got).real)
        rows["evm_percent"] = 100 * float(np.sqrt(np.mean(np.abs(got - points) ** 2) / np.mean(np.abs(points) ** 2)))
        rows["points"] = np.stack([got.real, got.imag], 1)
        freq, p = np.fft.fftfreq(slow, period / slow), np.abs(np.fft.fft(out, norm="forward")) ** 2
        o = np.argsort(freq)
        rows["spectrum"] = {"f": freq[o], "dbm": 10 * np.log10(np.maximum(p[o], 1e-15))}
    return rows


# -- Volterra --------------------------------------------------------------------------------------------------------------------------
def volterra(c: Circuit, f1: float, f2: float, dbm: float, source: int = 0, load: int = 1) -> dict[str, Any]:
    """Two equal tones of ``dbm`` each: products of the second and third order, and what each device adds to the one at 2·f2 − f1."""
    _two(c, source, load)
    if not c.nonlinear:
        raise DesignError("the design has no transistor or diode: nothing in it distorts")
    if f1 == f2:
        raise DesignError("the two tones need two frequencies")
    b = Balance(c, [f1, f2], 3)
    op, n = operating_point(c), len(c.nodes)
    y = b.y0.copy()
    for node, z in c.ports:
        y[:, node, node] += 1 / z
    for part, g, cap, _ in op["small"]:
        c.stamp(y, part["nodes"], g + 2j * math.pi * b.f[:, None, None] * cap)
    inverse = np.linalg.inv(y)
    node, z = c.ports[source]
    out_node, z_out = c.ports[load]
    drive = np.zeros((len(b.f), n), complex)
    amp = math.sqrt(8e-3 * 10 ** (dbm / 10) / z)
    for m in ((1, 0), (0, 1)):
        drive[b.mix.index(m), node] = amp
    x1 = (inverse @ drive[..., None])[..., 0]
    wave = lambda x: np.array(b._vector(x) @ b.to_time.T)                                                       # noqa: E731
    v1 = wave(x1)
    bias = np.array([op["nodes"][name] for name in c.nodes])
    turn = np.exp(2j * math.pi * np.arange(24) / 24)

    def terms(v2: np.ndarray, order: int) -> list[tuple[dict[str, Any], np.ndarray, np.ndarray]]:
        """The devices' currents of one order: a Taylor coefficient, by Cauchy's integral over a small circle."""
        out = []
        for part in c.nonlinear:
            at = lambda v: np.array([v[c.index[p]] if p not in GROUND else np.zeros(v.shape[1]) for p in part["nodes"]])     # noqa: E731
            a, d, v0 = at(v1), at(v2), at(np.repeat(bias[:, None], v1.shape[1], 1))
            r = 0.008 / max(np.abs(a).max(), math.sqrt(np.abs(d).max()), 1e-15)
            i, q = np.zeros(a.shape), np.zeros(a.shape)
            for w in turn:
                s = r * w
                di, dq = _device(part, v0 + s * a + s * s * d, b.vt)
                i, q = i + (di / w ** order).real / len(turn) / r ** order, q + (dq / w ** order).real / len(turn) / r ** order
            out.append((part, i, q))
        return out

    def currents(list_: list[tuple[dict[str, Any], np.ndarray, np.ndarray]]) -> list[tuple[str, str, np.ndarray]]:
        out = []
        for part, i, q in list_:
            for kind, wave_ in (("current", i), ("charge", q)):
                ph = b._phasor(wave_ @ b.to_freq.T)
                if kind == "charge":
                    ph = ph * 2j * math.pi * b.f[:, None]
                full = np.zeros((len(b.f), n), complex)
                for k, p in enumerate(part["nodes"]):
                    if p not in GROUND:
                        full[:, c.index[p]] += ph[:, k]
                out.append((part["id"], kind, full))
        return out

    none = np.zeros_like(v1)
    second = currents(terms(none, 2))
    x2 = -(inverse @ sum(q for _, _, q in second)[..., None])[..., 0]
    third = currents(terms(wave(x2), 3))
    x3 = -(inverse @ sum(q for _, _, q in third)[..., None])[..., 0]
    dbm_of = lambda v: float(10 * np.log10(max(abs(v) ** 2 / (2 * z_out) * 1e3, 1e-30)))                          # noqa: E731
    k = {m: i for i, m in enumerate(b.mix)}
    find = lambda m: k.get(m, k.get((-m[0], -m[1])))                                                              # noqa: E731
    tone, high, low = x1[find((1, 0)), out_node], x3[find((-1, 2)), out_node], x3[find((2, -1)), out_node]
    t, worst = dbm_of(tone), max(dbm_of(high), dbm_of(low))
    im3 = find((-1, 2))
    shares = []
    for name, kind, q in third:
        part = -(inverse[im3, out_node] @ q[im3])
        if abs(part) > 1e-6 * abs(high):
            shares.append({"device": name, "kind": kind, "percent": 100 * float((part * np.conj(high)).real / abs(high) ** 2), "dbm": dbm_of(part)})
    shares.sort(key=lambda s: -abs(s["percent"]))
    d2 = {"sum": dbm_of(x2[find((1, 1)), out_node]), "difference": dbm_of(x2[find((-1, 1)), out_node]), "double": dbm_of(x2[find((2, 0)), out_node])}
    gain = t - dbm
    change = x3[find((1, 0)), out_node] / tone                                                                    # of a tone's gain while both are on
    return {"f1": f1, "f2": f2, "dbm": dbm, "gain": gain, "tone_dbm": t, "im3_low_dbm": dbm_of(low), "im3_high_dbm": dbm_of(high), "im3_dbc": worst - t, "oip3": t + (t - worst) / 2, "iip3": dbm + (t - worst) / 2,
            "oip2": 2 * t - max(d2["sum"], d2["difference"]), "second": d2, "triple": dbm_of(x3[find((3, 0)), out_node]), "shares": shares, "expansion_db": 20 * math.log10(max(abs(1 + change), 1e-9)), "small": abs(change) < 0.02 and worst - t < -45}


__all__ = ["SIGNALS", "Envelope", "envelope", "volterra"]
