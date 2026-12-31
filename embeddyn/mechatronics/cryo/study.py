"""Everything about a design at once: temperatures, magnet, signal lines, cool-down, material list, checks, and what one change would do."""
from __future__ import annotations

import copy
import json
from typing import Any

from . import build, coolers, lines, magnet, thermal

_kept: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}


def _magnet(doc: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if not doc:
        return None
    key = json.dumps(doc, sort_keys=True)
    if key not in _kept:
        found = magnet.solve(doc)
        _kept[key] = (found, magnet.quench(doc, found))
        while len(_kept) > 12:
            _kept.pop(next(iter(_kept)))
    return _kept[key]


def _qubit(d: dict[str, Any], found: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, float] | None:
    s = d.get("signal")
    if not s or not rows:
        return None
    drive = next((r for r in rows if "drive" in r["name"].lower()), rows[0])
    read = next((r for r in rows if "readout" in r["name"].lower()), rows[-1])
    return {**lines.qubit(drive["photons"], read["photons"], found["stages"][-1]["t"], float(s.get("ghz", 6.0)) - 1.0, float(s.get("t1", 100)), float(s.get("chi", 0.5)), float(s.get("kappa", 1.0))), "ghz": float(s.get("ghz", 6.0)) - 1.0}


def study(doc: dict[str, Any], deep: bool = True) -> dict[str, Any]:
    """``deep``: with cool-down and what one change would do."""
    d = thermal.checked(doc)
    if d.get("magnet"):                                  # the coils are as warm as the stage that holds them
        d["magnet"] = {**d["magnet"], "temperature": 4.22}
    found = thermal.balance(d)
    if d.get("magnet"):
        d["magnet"]["temperature"] = round(max(1.5, min(20.0, found["stages"][-1]["t"])), 3)
    both = _magnet(d.get("magnet"))
    coils, bad = both if both else (None, None)
    t = [s["t"] for s in found["stages"]]
    ghz = float((d.get("signal") or {}).get("ghz", 6.0))
    rows = thermal.signal_lines(d, t, ghz)
    cooled = thermal.cooldown(d, found) if deep else None
    bom = build.parts(d, found, coils)
    return {"name": d["name"], "balance": found, "magnet": coils, "quench": bad, "lines": rows, "qubit": _qubit(d, found, rows), "cooldown": cooled, "parts": bom,
            "kg": sum(r["kg"] for r in bom), "price": sum(r["price"] for r in bom), "checks": build.checks(d, coils, bad), "steps": build.steps(d, cooled), "changes": changes(d, found) if deep else []}


def changes(d: dict[str, Any], now: dict[str, Any]) -> list[dict[str, Any]]:
    """One change at a time and the temperatures after it."""
    tries: list[tuple[str, dict[str, Any]]] = []

    def one(what: str, work: Any) -> None:
        new = copy.deepcopy(d)
        if work(new) is not False:
            tries.append((what, new))

    def layers(new: dict[str, Any]) -> Any:
        some = [s for s in new["stages"] if s["layers"]]
        for s in some:
            s["layers"] = 0
        return bool(some)

    def half(new: dict[str, Any]) -> Any:
        for s in new["stages"]:
            s["layers"] //= 2
        return any(s["layers"] for s in new["stages"])

    def steel(new: dict[str, Any]) -> Any:
        some = [r for r in new["links"] if r["material"] in ("g10", "cfrp")]
        for r in some:
            r["material"] = "ss304"
        return bool(some)

    def wires(new: dict[str, Any]) -> None:
        for r in new["wires"]:
            r["count"] *= 2

    def shorter(new: dict[str, Any]) -> None:
        for r in new["links"] + new["wires"]:
            r["length"] /= 2
    one("No insulation, bare metal", layers)
    one("Half of the insulation layers", half)
    one("Supports of steel instead of glass or carbon fibre", steel)
    one("Twice as many wires", wires)
    one("Supports and wires half as long", shorter)
    one("Vacuum of 1e-4 mbar (a small leak)", lambda new: new.update(vacuum={"pressure": 1e-4}))
    if d.get("cooler"):
        one("A worn cooler: 70 % of its power", lambda new: new["cooler"].update(health=0.7 * new["cooler"]["health"]))
        one("One cooler more", lambda new: new["cooler"].update(count=new["cooler"]["count"] + 1))
    if d.get("dilution"):
        def still(new: dict[str, Any]) -> None:
            for s in new["stages"]:
                if s.get("by") == "still":
                    s["load"] /= 2
        one("Half the heat into the still", still)
    out = []
    for what, new in tries:
        found = thermal.balance(new)
        out.append({"what": what, "stages": [{"title": s["title"], "t": s["t"], "was": w["t"], "boils": s.get("boils"), "boiled": w.get("boils"), "watts": s["watts"], "watted": w["watts"]} for s, w in zip(found["stages"][1:], now["stages"][1:])]})
    return out


def kelvin(t: float) -> str:
    return f"{t * 1000:.3g} mK" if t < 1 else f"{t:.3g} K"


def watts(w: float) -> str:
    a = abs(w)
    return f"{w:.3g} W" if a >= 1 else f"{w * 1e3:.3g} mW" if a >= 1e-3 else f"{w * 1e6:.3g} µW" if a >= 1e-6 else f"{w * 1e9:.3g} nW"


def report(found: dict[str, Any]) -> list[str]:
    """In words, for the command and the assistants."""
    out = [found["name"]]
    for s in found["balance"]["stages"][1:]:
        big = ", ".join(f"{q['what'].lower()} {watts(q['watts'])}" for q in s["heats"][:3] if q["watts"] > 0)
        tail = f"; boils {s['boils']:.3g} l/h" if s.get("boils") else f"; {watts(s['spare'])} to spare" + (f" at {kelvin(s['goal'])}" if s.get("goal") else "") if s.get("spare") is not None else ""
        out.append(f"  {s['title']}: {kelvin(s['t'])}, {watts(s['watts'])} ({big}){tail}")
    m = found["magnet"]
    if m:
        out.append(f"  Magnet: {m['field']:.3f} T, {m['ppm']:.0f} ppm before shimming, {m['peak']:.2f} T on the wire, {m['energy'] / 1e6:.3g} MJ, {m['km']:.1f} km of wire, {m['margin']['kelvin']:.2f} K margin")
    if found["qubit"]:
        q = found["qubit"]
        out.append(f"  Qubit of {q['ghz']:g} GHz: T1 {q['t1']:.0f} µs, T2 {q['t2']:.0f} µs, excited by noise {100 * q['excited']:.2g} %")
    c = found["cooldown"]
    if c and c.get("seconds"):
        out.append(f"  Cool-down: {c['seconds'] / 3600:.0f} h" + (" for the shield, with the vessel inside filled" if c.get("fluids") else "") + ("" if c["reached"] else ", and not there yet"))
    for f in (c or {}).get("fluids", []):
        out.append(f"  Cooling {f['stage']}: {f['nitrogen']:.0f} l of nitrogen" + (f", then {f['helium_best']:.0f} to {f['helium_worst']:.0f} l of helium" if "helium_best" in f else ""))
    out.append(f"  Material: {found['kg']:.0f} kg, about {found['price']:,.0f} EUR without work")
    out += [f"  {'!' if r['level'] in ('warn', 'bad') else '-'} {r['text']}" for r in found["balance"]["remarks"]]
    out += [f"  {'!' if r['level'] in ('warn', 'bad') else '-'} {r['what']}: {r['text']}" for r in found["checks"]]
    return out


__all__ = ["study", "changes", "report", "kelvin", "watts", "coolers"]
