"""Real parts instead of ideal ones: typical parasitics of chip parts by size, and the limits radio standards set.

The chip values are typical for the size, not any maker's; for a maker's part use its S-parameter file (part "S-parameter file")."""
from __future__ import annotations

import math
from typing import Any, Mapping

from .circuit import Circuit, DesignError
from .units import engineering
from .synth import nearest

#: Size → series inductance of a capacitor (H), its series resistance (Ω), parallel capacitance of a wire-wound and of a multilayer coil (F), and their Q near 1 GHz
CHIPS = {
    "0201": (0.25e-9, 0.15, 0.045e-12, 0.07e-12, 35, 18),
    "0402": (0.40e-9, 0.12, 0.060e-12, 0.10e-12, 55, 25),
    "0603": (0.60e-9, 0.10, 0.090e-12, 0.14e-12, 65, 30),
    "0805": (0.75e-9, 0.09, 0.130e-12, 0.20e-12, 65, 30),
    "1206": (1.10e-9, 0.09, 0.180e-12, 0.28e-12, 60, 28),
}


def realise(design: Mapping[str, Any], size: str = "0402", coils: str = "wound", series: str = "E24", f: float = 1e9) -> dict[str, Any]:
    """Every ideal coil and capacitor of the design as a chip that can be bought: a standard value, Q and self-resonance."""
    if size not in CHIPS:
        raise DesignError(f"a size is one of {', '.join(CHIPS)}")
    if f <= 0:
        raise DesignError("the frequency must be above 0")
    esl, esr, cw, cm, qw, qm = CHIPS[size]
    c = Circuit(design)
    number = {p["id"]: p for p in c.parts}
    parts, rows = [], []
    variables = design.get("variables") or {}
    for p in design.get("parts") or []:
        p = dict(p)
        kind = p.get("type")
        have = number.get(p.get("id"))
        if have and kind in ("L", "C") and not have.get("q") and not have.get("srf"):
            key = kind.lower()
            old = have[key]
            swept = str(p.get(key) or "").strip() in variables                              # a tuned value stays a variable
            v = old if swept or not series else nearest(old, series)
            if kind == "C":
                q, srf = 1 / (2 * math.pi * f * v * esr), 1 / (2 * math.pi * math.sqrt(v * esl))
            else:
                q, srf = (qw if coils == "wound" else qm) * min(math.sqrt(f / 1e9), 1.4), 1 / (2 * math.pi * math.sqrt(v * (cw if coils == "wound" else cm)))
            if not swept:
                p[key] = engineering(v)
            p["q"], p["srf"] = f"{q:.3g}", engineering(srf, 3)
            rows.append({"part": p["id"], "was": old, "now": v, "q": q, "srf": srf, "low": srf < 1.5 * f})
        parts.append(p)
    if not rows:
        raise DesignError("the design has no ideal coil or capacitor left")
    return {"parts": parts, "rows": rows, "notes": [f"{r['part']} resonates by itself at {r['srf'] / 1e9:.3g} GHz: too near, or below, the signal" for r in rows if r["low"]]}


def _s(name: str, low: float, high: float, bw: float, rate: float, scheme: str, evm: float | None, power: float | None, sens: float | None, acpr: float | None, spacing: float, source: str) -> dict[str, Any]:
    return {"name": name, "low": low, "high": high, "bw": bw, "rate": rate, "scheme": scheme, "evm_percent": evm, "power_dbm": power, "sensitivity_dbm": sens, "acpr_dbc": acpr, "spacing": spacing, "source": source}


_WIFI = "IEEE 802.11-2020, OFDM transmit constellation error and minimum sensitivity, 20 MHz"
_LTE = "3GPP TS 36.101, user equipment: EVM, ACLR for E-UTRA, reference sensitivity of band 1"
#: What a transmitter and a receiver must reach. ``rate`` is the rate of the modulation used for the check.
STANDARDS = {
    "wifi-qpsk": _s("Wi-Fi 20 MHz, QPSK 3/4", 2.402e9, 2.482e9, 20e6, 20e6, "ofdm-qpsk", 22.4, 20, -77, None, 20e6, _WIFI),
    "wifi-16qam": _s("Wi-Fi 20 MHz, 16-QAM 3/4", 2.402e9, 2.482e9, 20e6, 20e6, "ofdm-16qam", 11.2, 20, -70, None, 20e6, _WIFI),
    "wifi-64qam": _s("Wi-Fi 20 MHz, 64-QAM 5/6", 2.402e9, 2.482e9, 20e6, 20e6, "ofdm-64qam", 4.47, 20, -64, None, 20e6, _WIFI),
    "lte-qpsk": _s("LTE uplink 10 MHz, QPSK", 1.920e9, 1.980e9, 9e6, 11.08e6, "ofdm-qpsk", 17.5, 23, -97, -30, 10e6, _LTE),
    "lte-16qam": _s("LTE uplink 10 MHz, 16-QAM", 1.920e9, 1.980e9, 9e6, 11.08e6, "ofdm-16qam", 12.5, 23, -97, -30, 10e6, _LTE),
    "lte-64qam": _s("LTE uplink 10 MHz, 64-QAM", 1.920e9, 1.980e9, 9e6, 11.08e6, "ofdm-64qam", 8.0, 23, -97, -30, 10e6, _LTE),
    "zigbee": _s("IEEE 802.15.4, 2.4 GHz, 250 kbit/s", 2.405e9, 2.480e9, 2e6, 1e6, "qpsk", 35.0, 20, -85, None, 5e6, "IEEE 802.15.4, O-QPSK PHY; checked here with QPSK at 1 Msymbol/s"),
}


def check(design: Mapping[str, Any], a: Mapping[str, Any], modulated: Any) -> dict[str, Any]:
    """A transmitter (this design or a model) against a standard's EVM and neighbour-channel limits."""
    s = STANDARDS.get(str(a.get("standard")))
    if s is None:
        raise DesignError(f"a standard is one of {', '.join(STANDARDS)}")
    out = modulated(design, {**a, "scheme": s["scheme"], "rate": s["rate"], "spacing": s["spacing"], "f": a.get("f") or (s["low"] + s["high"]) / 2, "snr": ""})
    rows = [{"what": "EVM", "value": out["evm_percent"], "limit": s["evm_percent"], "unit": "%", "met": out["evm_percent"] <= s["evm_percent"]}]
    if s["acpr_dbc"] is not None and out["acpr"]:
        worst = max(out["acpr"]["low"], out["acpr"]["high"])
        rows.append({"what": "Next channel", "value": worst, "limit": s["acpr_dbc"], "unit": "dBc", "met": worst <= s["acpr_dbc"]})
    rows.append({"what": "Mean output", "value": out["pout"], "limit": s["power_dbm"], "unit": "dBm", "met": out["pout"] <= s["power_dbm"] + 1e-9})
    return {**out, "standard": s, "checks": rows}


__all__ = ["CHIPS", "STANDARDS", "check", "realise"]
