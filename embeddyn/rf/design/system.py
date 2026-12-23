"""Radio systems: cascade budget, mixing products, link and radar budget, modulated signals (EVM, ACPR, BER) and phased arrays."""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from .circuit import DesignError, T0
from .lines import C0
from .units import value

KT_DBM = 10 * math.log10(1.380649e-23 * T0 * 1e3)


def _lin(x: float) -> float:
    return 10 ** (x / 10)


def _db(x: float) -> float:
    return 10 * math.log10(max(x, 1e-300))


def _num(d: Mapping[str, Any], key: str, default: float | None = None) -> float | None:
    raw = d.get(key)
    if raw in (None, ""):
        return default
    try:
        return value(raw)
    except ValueError as error:
        raise DesignError(f"{d.get('name') or 'budget'}, {key}: {error}") from error


def budget(chain: Mapping[str, Any]) -> dict[str, Any]:
    """Gain, noise, compression and intercept point through a chain of stages.

    A stage: ``name``, ``gain`` (dB), ``nf`` (dB; a loss's own when empty), ``oip3`` and ``op1db`` (dBm at its output; empty: ideal),
    ``bw`` (Hz: noise bandwidth from here on). Intercept points add in phase, the worst case. All stages matched."""
    stages = chain.get("stages") or []
    if not 1 <= len(stages) <= 60:
        raise DesignError("a budget has 1 to 60 stages")
    pin, bw, snr_need = _num(chain, "pin", -100.0), _num(chain, "bw", 1e6), _num(chain, "snr", 10.0)
    t_ant = _num(chain, "antenna_temperature", T0)
    if bw <= 0 or t_ant < 0:
        raise DesignError("the bandwidth must be above 0 Hz, the antenna's temperature not below 0 K")
    gain, f_total, inv_ip3, inv_p1 = 1.0, 1.0, 0.0, 0.0                                               # inverse input-referred points, 1/mW
    rows, band = [], bw
    for i, stage in enumerate(stages):
        g_db = _num(stage, "gain", 0.0)
        nf = _num(stage, "nf", max(-g_db, 0.0))
        if nf < 0:
            raise DesignError(f"{stage.get('name') or i + 1}: a noise figure is not negative")
        band = min(band, _num(stage, "bw", band))
        f_total += (_lin(nf) - 1) / gain
        for key, target in (("oip3", "ip3"), ("op1db", "p1")):
            point = _num(stage, key)
            if point is not None:
                into = _lin(point - g_db + (1 if key == "op1db" else 0)) / gain                          # at the chain's input
                if target == "ip3":
                    inv_ip3 += 1 / into
                else:
                    inv_p1 += 1 / into
        gain *= _lin(g_db)
        noise_in = KT_DBM + _db(t_ant / T0 + f_total - 1) + _db(band)
        rows.append({"name": str(stage.get("name") or f"stage {i + 1}"), "gain": _db(gain), "nf": _db(f_total), "pout": pin + _db(gain),
                     "noise": noise_in + _db(gain), "snr": pin - noise_in, "iip3": -_db(inv_ip3) if inv_ip3 else None,
                     "oip3": _db(gain) - _db(inv_ip3) if inv_ip3 else None, "ip1db": -_db(inv_p1) if inv_p1 else None,
                     "backoff": -_db(inv_p1) - pin if inv_p1 else None, "bw": band})
    last = rows[-1]
    floor = KT_DBM + _db(t_ant / T0 + f_total - 1) + _db(band)
    out = {"rows": rows, "gain": last["gain"], "nf": last["nf"], "iip3": last["iip3"], "oip3": last["oip3"], "ip1db": last["ip1db"], "noise_floor": floor,
           "sensitivity": floor + snr_need, "snr": pin - floor, "warnings": []}
    if last["iip3"] is not None:
        out["sfdr"] = 2 / 3 * (last["iip3"] - floor)
        out["im3_out"] = 3 * (pin + last["gain"]) - 2 * last["oip3"]
    if last["ip1db"] is not None and pin > last["ip1db"]:
        out["warnings"].append(f"The input of {pin:g} dBm lies above the 1 dB compression point of {last['ip1db']:.1f} dBm: these linear sums no longer hold.")
    return out


def spurs(rf_low: float, rf_high: float, lo_low: float, lo_high: float, if_low: float, if_high: float, order: int = 7) -> dict[str, Any]:
    """Every product m·RF ± n·LO that falls into the IF band while RF and LO sweep their ranges, the image and its distance."""
    if not (0 < rf_low <= rf_high and 0 < lo_low <= lo_high and 0 < if_low <= if_high and 1 <= order <= 15):
        raise DesignError("bands above 0 Hz with the lower edge first, order 1 to 15")
    out = []
    for m in range(order + 1):
        for n in range(-order, order + 1):
            if not 0 < m + abs(n) <= order or (m == 0 and n < 0):
                continue
            a = m * rf_low + min(n * lo_low, n * lo_high)
            b = m * rf_high + max(n * lo_low, n * lo_high)
            hits = [(max(a, s * if_low if s > 0 else -if_high), min(b, if_high if s > 0 else -if_low)) for s in (1, -1)]
            hits = [h for h in hits if h[0] <= h[1]]
            if hits:
                span = sorted((abs(hits[0][0]), abs(hits[0][1])))
                out.append({"m": m, "n": n, "order": m + abs(n), "low": span[0], "high": span[1], "wanted": m == 1 and abs(n) == 1})
    mid_rf, mid_lo = (rf_low + rf_high) / 2, (lo_low + lo_high) / 2
    image = 2 * mid_lo - mid_rf
    return {"products": sorted(out, key=lambda r: (not r["wanted"], r["order"], r["m"])), "image": image if image > 0 else None, "if": abs(mid_rf - mid_lo)}


def link(d: Mapping[str, Any]) -> dict[str, Any]:
    """Free space, or a path-loss exponent beyond ``d0``: received power, margin and the range at which the margin ends."""
    f, dist, exponent, d0 = _num(d, "f", 2.4e9), _num(d, "distance", 100.0), _num(d, "exponent", 2.0), _num(d, "d0", 1.0)
    if f <= 0 or dist <= 0 or d0 <= 0 or exponent <= 0:
        raise DesignError("link: frequency, distance, reference distance and exponent above 0")
    fixed = _num(d, "ptx", 0.0) + _num(d, "gtx", 0.0) + _num(d, "grx", 0.0) - _num(d, "losses", 0.0)
    fspl = lambda x: 20 * math.log10(4 * math.pi * x * f / C0)                                              # noqa: E731
    loss = fspl(min(dist, d0)) + 10 * exponent * math.log10(max(dist / d0, 1)) if dist > d0 else fspl(dist)
    prx = fixed - loss
    need = _num(d, "sensitivity", -90.0) + _num(d, "fade", 0.0)
    reach = d0 * 10 ** ((fixed - need - fspl(d0)) / (10 * exponent))
    if reach < d0:
        reach = C0 / (4 * math.pi * f) * 10 ** ((fixed - need) / 20)
    return {"path_loss": loss, "prx": prx, "margin": prx - need, "range": reach, "eirp": _num(d, "ptx", 0.0) + _num(d, "gtx", 0.0), "wavelength": C0 / f}


def radar(d: Mapping[str, Any]) -> dict[str, Any]:
    f, r, rcs, bw = _num(d, "f", 10e9), _num(d, "distance", 1000.0), _num(d, "rcs", 1.0), _num(d, "bw", 1e6)
    pulses, need = _num(d, "pulses", 1.0), _num(d, "snr", 13.0)
    if min(f, r, rcs, bw, pulses) <= 0:
        raise DesignError("radar: frequency, distance, target, bandwidth and pulses above 0")
    base = _num(d, "ptx", 30.0) + 2 * _num(d, "gain", 30.0) - _num(d, "losses", 0.0) + 20 * math.log10(C0 / f) + _db(rcs) - 30 * math.log10(4 * math.pi)
    noise = KT_DBM + _db(bw) + _num(d, "nf", 5.0) - _db(pulses)
    return {"prx": base - 40 * math.log10(r), "noise": noise, "snr": base - 40 * math.log10(r) - noise, "range": 10 ** ((base - noise - need) / 40),
            "resolution": C0 / (2 * bw), "single_echo_unambiguous": None if not _num(d, "prf") else C0 / (2 * _num(d, "prf"))}


# -- modulated signals through a nonlinear block ----------------------------------------------------------------------------------------------------
CONSTELLATIONS = {"bpsk": 1, "qpsk": 2, "16qam": 4, "64qam": 6, "256qam": 8, "ofdm-qpsk": 2, "ofdm-16qam": 4, "ofdm-64qam": 6}


def _map(bits: np.ndarray, per: int) -> np.ndarray:
    """Gray-coded points with mean power 1."""
    if per == 1:
        return 1.0 - 2 * bits.astype(float) + 0j
    half = per // 2
    b = bits.reshape(-1, 2, half)
    level = np.zeros(b.shape[:2])
    gray = np.zeros(b.shape[:2], int)
    for k in range(half):
        gray = gray ^ b[:, :, k] if k else b[:, :, 0].copy()
        level = level * 2 + gray
    x = 2 * level - (2 ** half - 1)
    return (x[:, 0] + 1j * x[:, 1]) / math.sqrt(2 * (4 ** half - 1) / 3)


def _unmap(points: np.ndarray, per: int) -> np.ndarray:
    if per == 1:
        return (points.real < 0).astype(int)
    half, side = per // 2, 2 ** (per // 2)
    x = np.stack([points.real, points.imag], 1) * math.sqrt(2 * (4 ** half - 1) / 3)
    level = np.clip(np.round((x + side - 1) / 2), 0, side - 1).astype(int)
    gray = level ^ (level >> 1)
    return np.stack([(gray >> (half - 1 - k)) & 1 for k in range(half)], 2).reshape(-1)


def _root_raised_cosine(roll: float, over: int, span: int = 12) -> np.ndarray:
    t = np.arange(-span * over, span * over + 1) / over
    with np.errstate(divide="ignore", invalid="ignore"):
        h = (np.sin(math.pi * t * (1 - roll)) + 4 * roll * t * np.cos(math.pi * t * (1 + roll))) / (math.pi * t * (1 - (4 * roll * t) ** 2))
    h[t == 0] = 1 - roll + 4 * roll / math.pi
    edge = np.abs(np.abs(4 * roll * t) - 1) < 1e-9
    h[edge] = roll / math.sqrt(2) * ((1 + 2 / math.pi) * math.sin(math.pi / (4 * roll)) + (1 - 2 / math.pi) * math.cos(math.pi / (4 * roll)))
    return h / np.sqrt((h ** 2).sum())


def modulated(d: Mapping[str, Any], curve: list[Mapping[str, float]] | None = None) -> dict[str, Any]:
    """A random modulated signal through an amplifier: EVM, adjacent-channel power, bit errors and the spectrum.

    The amplifier is memoryless: ``curve`` (rows with pin, pout, phase of a harmonic-balance power sweep), else Rapp's model with ``gain``,
    ``op1db`` and ``smooth``. ``pin`` is the mean input power (dBm), ``snr`` the receiver's signal-to-noise ratio in the symbol rate."""
    scheme = str(d.get("scheme") or "16qam").lower()
    if scheme not in CONSTELLATIONS:
        raise DesignError(f"a modulation is one of {', '.join(CONSTELLATIONS)}")
    per, over, count = CONSTELLATIONS[scheme], 8, 8192
    rate, roll, pin = _num(d, "rate", 1e6), _num(d, "rolloff", 0.25), _num(d, "pin", -10.0)
    if rate <= 0 or not 0.05 <= roll <= 1:
        raise DesignError("a symbol rate above 0 and a roll-off of 0.05 to 1")
    random = np.random.default_rng(int(_num(d, "seed", 1.0)))
    bits = random.integers(0, 2, count * per)
    points = _map(bits, per)
    ofdm = scheme.startswith("ofdm")
    if ofdm:                                                                                     # 256 carriers, 208 used, guard 1/8
        size, used, guard = 256, 208, 32
        blocks = count // used
        points, bits = points[:blocks * used], bits[:blocks * used * per]
        grid = np.zeros((blocks, size * over), complex)
        bins = np.concatenate([np.arange(1, used // 2 + 1), np.arange(-used // 2, 0)])
        grid[:, bins] = points.reshape(blocks, used)
        body = np.fft.ifft(grid, axis=1)
        x = np.concatenate([body[:, -guard * over:], body], 1).ravel()
        occupied = rate * used / size
    else:
        pulse = _root_raised_cosine(roll, over)
        raised = np.zeros(count * over, complex)
        raised[::over] = points
        spectrum = np.fft.fft(np.roll(np.pad(pulse, (0, count * over - len(pulse))), -(len(pulse) // 2)))
        x = np.fft.ifft(np.fft.fft(raised) * spectrum)                                              # periodic: no edges
        occupied = rate * (1 + roll)
    x *= math.sqrt(_lin(pin) / np.mean(np.abs(x) ** 2))                                              # √mW
    level = 10 * np.log10(np.maximum(np.abs(x) ** 2, 1e-30))
    if curve:
        rows = sorted(curve, key=lambda r: r["pin"])
        if len(rows) < 3:
            raise DesignError("an amplifier's curve needs three power levels or more")
        p = np.array([r["pin"] for r in rows])
        g = np.interp(level, p, [r["pout"] - r["pin"] for r in rows])
        g = np.where(level > p[-1], rows[-1]["pout"] - level, g)                                          # beyond the sweep: saturated
        y = x * 10 ** (g / 20) * np.exp(1j * np.radians(np.interp(level, p, [r.get("phase", 0.0) for r in rows])))
        beyond = float(np.mean(level > p[-1]))
    else:
        gain, smooth, op1 = _num(d, "gain", 15.0), _num(d, "smooth", 2.0), _num(d, "op1db")
        y, beyond = x * 10 ** (gain / 20), 0.0
        if op1 is not None:
            if smooth <= 0:
                raise DesignError("the smoothness must be above 0")
            linear = 10 ** ((op1 + 1) / 20)                                                                 # the output it would have there
            sat = linear / (10 ** (2 * smooth / 20) - 1) ** (1 / (2 * smooth))
            y = y / (1 + (np.abs(y) / sat) ** (2 * smooth)) ** (1 / (2 * smooth))
    pout = _db(float(np.mean(np.abs(y) ** 2)))
    n, fs = len(y), rate * over
    # Welch: spectrum in dBm per bin
    seg = min(4096, n // 4)
    win = np.hanning(seg)
    frames = np.stack([y[i:i + seg] for i in range(0, n - seg + 1, seg // 2)])
    psd = np.fft.fftshift(np.mean(np.abs(np.fft.fft(frames * win, axis=1)) ** 2, 0)) / (win ** 2).sum() / seg
    freq = np.fft.fftshift(np.fft.fftfreq(seg, 1 / fs))
    spacing = _num(d, "spacing", occupied * 1.2) or occupied * 1.2
    channel = lambda c: max(psd[np.abs(freq - c) <= occupied / 2].sum(), 1e-300)                              # noqa: E731
    acpr = None
    if spacing + occupied / 2 <= fs / 2:
        acpr = {"low": _db(channel(-spacing) / channel(0)), "high": _db(channel(spacing) / channel(0)), "spacing": spacing}
    snr = _num(d, "snr")
    if ofdm:
        got = np.fft.fft(y.reshape(blocks, -1)[:, guard * over:], axis=1)[:, bins].ravel()
    else:
        got = np.fft.ifft(np.fft.fft(y) * np.conj(spectrum))[::over]
    got = got * (np.vdot(got, points) / np.vdot(got, got).real)                                                 # the receiver's gain and phase
    clean = float(np.sqrt(np.mean(np.abs(got - points) ** 2) / np.mean(np.abs(points) ** 2)))
    if snr is not None:
        sigma = math.sqrt(np.mean(np.abs(got) ** 2) / _lin(snr) / 2)
        got = got + random.normal(0, sigma, len(got)) + 1j * random.normal(0, sigma, len(got))
    evm = float(np.sqrt(np.mean(np.abs(got - points) ** 2) / np.mean(np.abs(points) ** 2)))
    errors = int((_unmap(got, per) != bits).sum())
    keep = slice(None, None, max(1, len(got) // 2000))
    return {"scheme": scheme, "pout": pout, "gain": pout - pin, "papr": _db(float(np.max(np.abs(x) ** 2) / np.mean(np.abs(x) ** 2))), "evm_percent": 100 * evm,
            "evm_db": 20 * math.log10(max(evm, 1e-12)), "evm_amplifier_percent": 100 * clean, "acpr": acpr, "bits": len(bits), "errors": errors, "ber": errors / len(bits),
            "beyond_curve": beyond, "points": [[float(p.real), float(p.imag)] for p in got[keep]],
            "spectrum": {"f": freq.tolist(), "dbm": (10 * np.log10(np.maximum(psd, 1e-300))).tolist()}}


# -- phased arrays -------------------------------------------------------------------------------------------------------------------------------------
def _taper(n: int, kind: str, side: float) -> np.ndarray:
    if kind == "uniform" or n < 3:
        return np.ones(n)
    if kind == "cosine":
        return np.cos(math.pi * (np.arange(n) - (n - 1) / 2) / (n + 1))
    if kind == "chebyshev":
        from scipy.signal.windows import chebwin
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return chebwin(n, side)
    if kind == "taylor":
        from scipy.signal.windows import taylor
        return taylor(n, nbar=4, sll=side, norm=False)
    raise DesignError("a taper is uniform, cosine, chebyshev or taylor")


def array(d: Mapping[str, Any]) -> dict[str, Any]:
    """A rectangular array of nx by ny elements: pattern, directivity, beam width, side and grating lobes; with phase-shifter bits and failed elements.

    Elements have a cos^q power pattern over the front half space. No coupling between them."""
    nx, ny = int(_num(d, "nx", 8.0)), int(_num(d, "ny", 1.0))
    dx, dy = _num(d, "dx", 0.5), _num(d, "dy", 0.5)
    if not (1 <= nx <= 64 and 1 <= ny <= 64 and 0 < dx <= 5 and 0 < dy <= 5):
        raise DesignError("an array has 1 to 64 elements a side, 0 to 5 wavelengths apart")
    th0, ph0 = math.radians(_num(d, "theta", 0.0)), math.radians(_num(d, "phi", 0.0))
    if abs(th0) >= math.pi / 2:
        raise DesignError("the beam can be steered to less than 90°")
    bits, q, failed, side = int(_num(d, "bits", 0.0)), _num(d, "element", 1.0), _num(d, "failed", 0.0), abs(_num(d, "sidelobe", 25.0))
    if not (0 <= bits <= 10 and 0 <= q <= 20 and 0 <= failed < 100):
        raise DesignError("phase shifters of 0 to 10 bits, an element exponent of 0 to 20, below 100 % failed")
    kind = str(d.get("taper") or "uniform")
    wx, wy = _taper(nx, kind, side), _taper(ny, kind, side)
    x, y = (np.arange(nx) - (nx - 1) / 2) * dx, (np.arange(ny) - (ny - 1) / 2) * dy
    u0, v0 = math.sin(th0) * math.cos(ph0), math.sin(th0) * math.sin(ph0)
    phase = -2 * math.pi * (x[:, None] * u0 + y[None, :] * v0)
    if bits:
        step = 2 * math.pi / 2 ** bits
        phase = np.round(phase / step) * step
    a = wx[:, None] * wy[None, :] * np.exp(1j * phase)
    if failed:
        dead = np.random.default_rng(1).choice(nx * ny, int(round(failed / 100 * nx * ny)), replace=False)
        a.ravel()[dead] = 0

    def field(theta: np.ndarray, phi: np.ndarray) -> np.ndarray:
        u, v = np.sin(theta) * np.cos(phi), np.sin(theta) * np.sin(phi)
        ex, ey = np.exp(2j * math.pi * u[..., None] * x), np.exp(2j * math.pi * v[..., None] * y)
        front = np.maximum(np.cos(theta), 0) ** (q / 2)
        return np.abs(np.einsum("...i,ij,...j->...", ex, a, ey)) * front

    # directivity: the pattern integrated over the front half space
    nodes, weights = np.polynomial.legendre.leggauss(min(24 + int(8 * (nx * dx + ny * dy)), 220))
    ct = (nodes + 1) / 2
    phis = np.linspace(0, 2 * math.pi, min(48 + int(16 * (nx * dx + ny * dy)), 400), endpoint=False)
    th, ph = np.meshgrid(np.arccos(ct), phis, indexing="ij")
    power = field(th, ph) ** 2
    total = float((power * weights[:, None] / 2).sum() * 2 * math.pi / len(phis))
    cut = np.radians(np.linspace(-90, 90, 1801))
    across = field(np.abs(cut), np.where(cut < 0, ph0 + math.pi, ph0))
    peak = float(across.max())
    top = int(np.argmax(across))
    rel = 20 * np.log10(np.maximum(across / peak, 1e-6))
    lo = hi = top
    while lo > 0 and rel[lo - 1] <= rel[lo]:
        lo -= 1
    while hi < len(rel) - 1 and rel[hi + 1] <= rel[hi]:
        hi += 1
    left, right = top, top
    while left > 0 and rel[left] > -3:
        left -= 1
    while right < len(rel) - 1 and rel[right] > -3:
        right += 1
    outside = np.concatenate([rel[:lo], rel[hi + 1:]])
    grating = []
    for m in range(-10, 11):
        for n in range(-10, 11):
            if (m or n) and (nx > 1 or not m) and (ny > 1 or not n):
                u, v = u0 + m / dx, v0 + n / dy
                if u * u + v * v <= 1:
                    grating.append({"theta": math.degrees(math.asin(min(math.hypot(u, v), 1))), "phi": math.degrees(math.atan2(v, u))})
    efficiency = float(np.abs(a.sum()) ** 2 / (np.count_nonzero(a) * (np.abs(a) ** 2).sum())) if not (u0 or v0 or bits) else float((wx.sum() * wy.sum()) ** 2 / (nx * ny * (wx ** 2).sum() * (wy ** 2).sum()))
    return {"theta": np.degrees(cut).tolist(), "db": rel.tolist(), "directivity_db": _db(4 * math.pi * peak ** 2 / total), "beam_width": float(np.degrees(cut[right] - cut[left])),
            "peak_theta": float(np.degrees(cut[top])), "sidelobe_db": float(outside.max()) if len(outside) else None, "grating": grating, "taper_efficiency": efficiency,
            "weights": np.abs(a).tolist(), "phases_deg": np.round(np.degrees(np.angle(a)), 2).tolist()}
