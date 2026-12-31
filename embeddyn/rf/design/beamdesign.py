"""The tools of the RF workspace's page Arrays and radar (static/rfarrays.js): a beam-forming array, finding directions with it, a dish, and
a radar whose antenna turns. Every function takes the fields of a form and gives numbers and curves; the maths is in :mod:`.beams`."""
from __future__ import annotations

import math
import re
from typing import Any, Mapping

import numpy as np

from . import beams
from .system import DesignError, _num

C0 = beams.C0


def _whole(d: Mapping[str, Any], key: str, default: float) -> int:
    raw = _num(d, key, default)
    if raw != int(raw):
        raise DesignError(f"{key}: a whole number")
    return int(raw)


def places(text: Any, what: str) -> list[tuple[float, float]]:
    """``-20; 35/10``: directions as azimuth or azimuth/elevation, degrees."""
    out = []
    for piece in re.split(r"[;,\s]+", str(text or "").strip()):
        if not piece:
            continue
        try:
            az, _, el = piece.partition("/")
            at = float(az), float(el or 0)
        except ValueError as error:
            raise DesignError(f"{what}: directions like -20; 35/10 (azimuth/elevation), not {piece!r}") from error
        if not (abs(at[0]) < 90 and abs(at[1]) < 90):
            raise DesignError(f"{what}: directions in front of the panel, below 90°")
        out.append(at)
    if len(out) > 24:
        raise DesignError(f"{what}: at most 24")
    return out


def _made(d: Mapping[str, Any]) -> beams.Array:
    f = _num(d, "f", 10e9)
    if not f > 0:
        raise DesignError("a frequency above 0")
    lam = C0 / f
    dx = _num(d, "dx", 0.5)
    return beams.Array(_whole(d, "nx", 8), _whole(d, "ny", 8), dx * lam, (_num(d, "dy") or dx) * lam, f, str(d.get("layout") or "grid"), _num(d, "element", 1.3))


def _curve(x: np.ndarray, top: float) -> list[float]:
    return np.round(20 * np.log10(np.maximum(x / top, 1e-4)), 2).tolist()


def array(d: Mapping[str, Any]) -> dict[str, Any]:
    a = _made(d)
    az, el, bits, failed = _num(d, "az", 0.0), _num(d, "el", 0.0), _whole(d, "bits", 0), _num(d, "failed", 0.0)
    nulls, step = places(d.get("nulls"), "Nulls"), _num(d, "step", 0.0)
    kind, side = str(d.get("taper") or "uniform"), _num(d, "sidelobe", 25.0)
    a.shade(kind, side).steer(az, el)
    ideal = {k: a.cut(az, el, k)[1] for k in ("az", "el")}
    a.steer(az, el, nulls, bits, step, failed, _whole(d, "seed", 1))
    f2 = _num(d, "f2", 0.0)
    top = float(a.field(*beams.direction(az, el)))
    out: dict[str, Any] = {"cuts": {}, "az": az, "el": el}
    peak = top
    for k in ("az", "el"):
        x, y = a.cut(az, el, k)
        peak = max(peak, float(y.max()))
    for k in ("az", "el"):
        x, y = a.cut(az, el, k)
        found = beams.lobes(x, y, az if k == "az" else el)
        out["cuts"][k] = {"angle": x.tolist(), "db": _curve(y, peak), "ideal": _curve(ideal[k], ideal[k].max()), "at": found["at"], "width": found["width"], "sidelobe": found["sidelobe"]}
        if f2:
            z = a.cut(az, el, k, frequency=f2)[1]
            out["cuts"][k]["other"], out["cuts"][k]["moved"] = _curve(z, z.max()), float(x[int(np.argmax(z))])
    line = np.linspace(-1, 1, 141)
    u, v = np.meshgrid(line, line)
    whole = a.field(u, v)
    out["map"] = {"n": 141, "db": [None if q < -900 else round(q, 1) for q in np.where(u * u + v * v <= 1, 20 * np.log10(np.maximum(whole / peak, 1e-3)), -999).ravel().tolist()]}
    gain = float(beams.db(4 * math.pi * top ** 2 / a.radiated()))
    w, lam = a.weights, a.wavelength
    each, loss = _num(d, "power", 20.0), _num(d, "loss", 1.0)
    working = int(np.count_nonzero(np.abs(w)))
    total = each + float(beams.db(float((np.abs(w) ** 2).sum())))
    warm = _num(d, "sky", 100.0) + 290 * (10 ** ((_num(d, "nf", 3.0) + loss) / 10) - 1)
    gratings = a.grating(az, el)
    phase = np.degrees(a.phase) % 360
    code = np.round(phase / 360 * 2 ** bits).astype(int) % 2 ** bits if bits else None
    wide = beams.widest_spacing(_num(d, "scan", 60.0)) * lam
    out.update({
        "elements": a.count, "working": working, "wavelength": lam, "dx": a.dx, "dy": a.dy, "size": [float(np.ptp(a.x)) + a.dx, float(np.ptp(a.y)) + (a.dy if a.layout != "ring" else a.dx)],
        "directivity": gain, "gain": gain - loss, "power": total, "eirp": total + gain - loss, "g_over_t": gain - loss - float(beams.db(warm)),
        "taper_efficiency": float(np.abs(a.amplitude.sum()) ** 2 / (a.count * (a.amplitude ** 2).sum())),
        "grating": gratings, "widest": wide, "widest_waves": wide / lam, "scan": _num(d, "scan", 60.0), "nulls": [{"az": x, "el": y, "db": float(20 * math.log10(max(float(a.field(*beams.direction(x, y))) / top, 1e-9)))} for x, y in nulls],
        "table": [{"column": int(a.column[i]) + 1, "row": int(a.row[i]) + 1, "x": float(a.x[i]), "y": float(a.y[i]), "db": None if a.broken[i] else round(float(20 * math.log10(max(abs(w[i]), 1e-6))), 2), "phase": round(float(phase[i]), 2),
                   "code": None if code is None else int(code[i]), "delay": round(float(phase[i]) / 360 / a.frequency * 1e12, 3)} for i in range(a.count)],
        "part": {"columns": a.nx, "rows": a.ny, "spacing": a.dx * 1e3, "spacing_up": a.dy * 1e3, "frequency": a.frequency / 1e9, "taper": kind, "side_lobes": side, "bits": bits, "failed": failed, "element": a.q, "element_power": 10 ** ((each - 30) / 10), "loss": loss} if a.layout == "grid" else None})
    return out


def directions(d: Mapping[str, Any]) -> dict[str, Any]:
    """An array whose elements have receivers of their own finds where waves come from."""
    a = _made({**d, "ny": 1, "layout": "grid"})
    at, snr = places(d.get("sources") or "-20; 15", "Sources"), _num(d, "snr", 0.0)
    rows = [{"az": x, "el": 0.0, "snr": snr} for x, _ in at]
    shots, seed = _whole(d, "snapshots", 200), _whole(d, "seed", 1)
    found = {m: beams.find(a, rows, m, shots, seed) for m in ("sum", "capon", "music")}
    truth = sorted(x for x, _ in at)
    return {"az": found["sum"]["az"].tolist(), "sources": truth, "methods": {m: {"db": np.round(np.maximum(r["db"], -60), 2).tolist(), "found": r["found"],
            "error": max((abs(p - q) for p, q in zip(r["found"], truth)), default=None) if len(r["found"]) == len(truth) else None} for m, r in found.items()},
            "width": math.degrees(0.886 * a.wavelength / (a.nx * a.dx))}


def _dish(d: Mapping[str, Any]) -> beams.Dish:
    return beams.Dish(_num(d, "diameter", 1.2), _num(d, "f", 9.4e9), _num(d, "focus", 0.4), _num(d, "edge", 11.0), _num(d, "blockage", 0.0), _num(d, "roughness", 0.0), _num(d, "loss", 0.3), _num(d, "tall", 0.0))


def dish(d: Mapping[str, Any]) -> dict[str, Any]:
    a = _dish(d)
    width = a.width()
    reach = min(90.0, 12 * width)
    x = np.linspace(-reach, reach, 801)
    half = a.pattern(x[400:])
    y = np.concatenate([half[:0:-1], half])
    side = beams.lobes(x, 10 ** (y / 20))["sidelobe"]
    warm = _num(d, "sky", 50.0) + 290 * (10 ** (_num(d, "nf", 1.0) / 10) - 1)
    wind, area = _num(d, "wind", 25.0), math.pi * a.diameter ** 2 / 4 * a.squeeze
    push = 0.5 * 1.225 * wind ** 2
    return {"angle": x.tolist(), "db": np.round(y, 2).tolist(), "gain": a.gain, "efficiency": a.efficiency, "parts": a.parts, "width": width, "height": a.height(), "sidelobe": side, "far": a.far(), "wavelength": a.wavelength,
            "feed": {"n": a.n, "angle": 2 * math.degrees(a.rim), "focus": a.focus * a.diameter, "depth": a.diameter / (16 * a.focus)}, "g_over_t": a.gain - float(beams.db(warm)),
            "pointing": width * math.sqrt(0.5 / 12), "force": 1.4 * push * area, "torque": 0.12 * push * area * a.diameter, "rough": a.wavelength / 16,
            "part": {"diameter": a.diameter, "tall": a.squeeze * a.diameter if a.squeeze < 1 else 0.0, "frequency": a.frequency / 1e9, "focus": a.focus, "edge": a.edge, "blockage": a.blockage, "roughness": a.roughness * 1e3}}


def locator(d: Mapping[str, Any]) -> dict[str, Any]:
    """A radar on an antenna that turns: how far it sees what, and how well it tells things apart."""
    f, power, width, prf, rpm = _num(d, "f", 9.4e9), _num(d, "power", 4000.0), _num(d, "pulse", 0.5e-6), _num(d, "prf", 1500.0), _num(d, "rpm", 24.0)
    rcs, high, up, figure, losses = _num(d, "rcs", 2.0), _num(d, "height", 1000.0), _num(d, "mast", 15.0), _num(d, "nf", 4.0), _num(d, "losses", 4.0)
    wrong, chance, steady = _num(d, "false_alarm", 1e-6), _num(d, "chance", 0.8), bool(d.get("steady"))
    if min(f, power, width, prf, rpm, rcs) <= 0 or not (1e-15 <= wrong <= 0.1 and 0.05 <= chance <= 0.99):
        raise DesignError("frequency, power, pulse, pulse rate, turns and target above 0; false alarms of 1e-15 to 0.1; a chance of 0.05 to 0.99")
    if width * prf >= 0.5:
        raise DesignError("the pulses take half of the time or more: a shorter pulse or fewer of them")
    diameter = _num(d, "diameter", 0.0)
    if diameter:
        a = beams.Dish(diameter, f, tall=_num(d, "tall", 0.0))
        gain, beam = a.gain, a.width()
        upward = a.height()
    else:
        gain, beam = _num(d, "gain", 38.0), _num(d, "beam", 2.0)
        upward = None
    if not 0 < beam <= 360:
        raise DesignError("a beam above 0°")
    lam, pulses = C0 / f, beam * prf / (6 * rpm)
    if pulses < 1:
        raise DesignError(f"the beam passes a target in less than one pulse ({pulses:.2f}): turn slower, or more pulses a second")
    shape = 1.6                                          # not every pulse meets the middle of the beam
    need = beams.needed(chance, pulses, wrong, steady)
    one = float(beams.echo_snr(power, gain, f, rcs, 1000.0, width, figure, losses + shape))
    reach = 1000 * 10 ** ((one - need) / 40)
    clear, line = C0 / (2 * prf), beams.horizon(up, high)
    x = np.linspace(reach / 60, 1.8 * reach, 240)
    snr = beams.echo_snr(power, gain, f, rcs, x, width, figure, losses + shape)
    limits = {"signal": reach, "horizon": line, "pulse rate": clear}
    v = _num(d, "speed", 200.0)
    return {"gain": gain, "beam": beam, "upward": upward, "pulses": pulses, "need": need, "range": min(limits.values()), "limited_by": min(limits, key=limits.get), "limits": limits, "turn": 60 / rpm, "resolution": C0 * width / 2, "blind": C0 * width / 2, "across": math.radians(beam) * min(limits.values()),
            "blind_speed": lam * prf / 2, "doppler": 2 * v / lam, "moves": v * 60 / rpm, "mean_power": power * width * prf, "x": x.tolist(), "snr": np.round(snr, 2).tolist(), "chance": np.round(100 * beams.seen(snr, pulses, wrong, steady), 2).tolist(),
            "table": [{"rcs": q, "what": name, "range": min(reach * (q / rcs) ** 0.25, clear, line)} for q, name in ((0.01, "small drone"), (0.1, "large drone, bird"), (2.0, "light aircraft"), (10.0, "boat"), (40.0, "airliner"), (1000.0, "ship"))],
            "part": {"power": power, "pulse": width * 1e6, "prf": prf, "frequency": f / 1e9, "noise_figure": figure, "losses": losses, "false_alarm": wrong, "mast": up},
            "dish": {"diameter": diameter, "tall": a.squeeze * diameter if a.squeeze < 1 else 0.0, "frequency": f / 1e9} if diameter else None}


TOOLS = {"beams": array, "directions": directions, "dish": dish, "locator": locator}
__all__ = ["TOOLS", "array", "directions", "dish", "locator", "places"]
