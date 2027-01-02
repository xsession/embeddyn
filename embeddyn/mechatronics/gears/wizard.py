"""Searches for gears and pulleys that turn one speed into another within a given room. Each plan is a drive that can be opened as it is."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from . import belts, drive, teeth

MODULES = (0.5, 0.8, 1.0, 1.25, 1.5, 2.0, 2.5)


def _numbers(ask: dict[str, Any], **first: float) -> dict[str, float]:
    made = {}
    for key, usual in first.items():
        try:
            made[key] = float(ask[key]) if ask.get(key) not in (None, "") else usual
        except (TypeError, ValueError):
            raise ValueError(f"{key} is no number") from None
        if not math.isfinite(made[key]) or made[key] < 0:
            raise ValueError(f"{key} must not be below 0")
    return made


def _ratio(ask: dict[str, Any], q: dict[str, float]) -> float:
    """How many turns go in for one that comes out."""
    if ask.get("ratio"):
        r = float(ask["ratio"])
    else:
        if not q["rpm"] or not q["out"]:
            raise ValueError("say the speed that goes in and the one that comes out")
        r = q["rpm"] / q["out"]
    if not 1 / 2000 <= r <= 2000:
        raise ValueError("this ratio is out of reach")
    return r


def _doc(parts: list[dict[str, Any]], q: dict[str, float]) -> dict[str, Any]:
    return {**drive.new(), "parts": parts, "driver": "1", "rpm": q["rpm"]}


def gearbox(ask: dict[str, Any]) -> list[dict[str, Any]]:
    """Spur gears in one to three stages, two gears on each shaft between."""
    q = _numbers(ask, rpm=120, out=10, tolerance=2, long=0, wide=0, high=0, distance=0, module=0, face=6, least=12, most=100)
    ratio, tol = _ratio(ask, q), q["tolerance"] / 100
    up = ratio < 1
    want = 1 / ratio if up else ratio
    least, most, gap = max(6, int(q["least"])), min(200, int(q["most"])), 0.8
    fixed = q["distance"] if ask.get("room") == "distance" else 0
    small, large = (v.ravel() for v in np.meshgrid(np.arange(least, min(least + 19, most)), np.arange(least, most + 1)))
    keep = large >= small
    small, large = small[keep], large[keep]
    rates = large / small
    order = np.argsort(rates)
    small, large, rates = small[order], large[order], rates[order]
    stages: list[tuple[list[tuple[int, int]], float]] = []
    for k in np.flatnonzero(np.abs(rates / want - 1) <= tol + 1e-9):
        stages.append(([(int(small[k]), int(large[k]))], float(rates[k])))
    for n in (2, 3):
        even = want ** (1 / n)
        if even < 1.3 or even > 8:
            continue
        first = [(int(a), int(b), float(r)) for a, b, r in zip(small, large, rates) if a <= least + 6 and 0.7 * even <= r <= 1.45 * even]
        first = first[:: max(1, len(first) // (160 if n == 2 else 40))]
        for head in first if n == 2 else ((a, b) for a in first for b in first if a[2] >= b[2]):
            head = (head,) if n == 2 else head
            rest = want / math.prod(h[2] for h in head)
            low, high = np.searchsorted(rates, [rest * (1 - tol), rest * (1 + tol) + 1e-12])
            best = [k for k in range(low, high) if small[k] <= least + 6 and rates[k] <= head[-1][2] + 0.5]
            if best:
                k = min(best, key=lambda i: (small[i] + large[i]) + 400 * abs(rates[i] / rest - 1))
                stages.append(([*((h[0], h[1]) for h in head), (int(small[k]), int(large[k]))], math.prod(h[2] for h in head) * float(rates[k])))
    plans = []
    for m in (q["module"],) if q["module"] else MODULES[1:]:
        for pairs, got in stages:
            n = len(pairs)
            away = [m * (a + b) / 2 for a, b in pairs]
            high = n * q["face"] + (n - 1) * gap
            shifts, turns = None, None
            if fixed:
                if n == 1:
                    if abs(away[0] - fixed) > 0.6 * m:
                        continue
                    try:
                        total = teeth.shift_for(sum(pairs[0]), fixed, m, math.radians(20), 20)
                    except ValueError:
                        continue
                    if not -0.3 <= total <= 1.0:
                        continue
                    shifts, away = total, [fixed]
                    turns = [0.0]
                else:
                    a, b = sum(away[:-1]), away[-1]
                    if not abs(a - b) <= fixed <= a + b:
                        continue
                    bend = math.pi - math.acos(max(-1, min(1, (a * a + b * b - fixed * fixed) / (2 * a * b))))
                    turns = [0.0] * (n - 1) + [bend]
            for angles in ([turns] if turns else [[0.0] * n] if n == 1 else [[0.0] * n, [0.0, math.pi / 2] + [math.pi] * (n - 2), [0.0, math.pi] + [0.0] * (n - 2), [0.0, math.pi * 2 / 3] + [math.pi * 4 / 3] * (n - 2)]):
                at, boxes, where = np.zeros(2), [], np.zeros(2)
                shafts = [at]
                for (a, b), far, t in zip(pairs, away, angles):
                    where = shafts[-1] + far * np.array([math.cos(t), math.sin(t)])
                    boxes += [(shafts[-1], m * (a + 2) / 2), (where, m * (b + 2) / 2)]
                    shafts.append(where)
                if any(0.01 < np.hypot(*(shafts[i] - shafts[j])) < 10 for i in range(n + 1) for j in range(i)):             # no room for two shafts
                    continue
                low, top = (np.array([f(c[k] + s * r for c, r in boxes) for k in (0, 1)]) for f, s in ((min, -1), (max, 1)))
                size = [*sorted((float(v) for v in top - low), reverse=True), high]
                room = [*sorted((q["long"] or 1e9, q["wide"] or 1e9), reverse=True), q["high"] or 1e9]
                if not fixed and ask.get("room") == "box" and any(s > r + 1e-6 for s, r in zip(size, room)):
                    continue
                plans.append({"pairs": pairs, "ratio": got, "error": got / want - 1, "module": m, "size": size, "angles": angles, "shift": shifts, "stages": n})
    def cost(p: dict[str, Any]) -> float:
        worst = max(b / a for a, b in p["pairs"])
        return 30 * abs(p["error"]) + p["size"][0] * p["size"][1] / 2500 * (0.3 if not fixed else 0.1) + 1.5 * p["stages"] + max(0.0, worst - 5) + (0.5 if min(a for a, _ in p["pairs"]) < 14 else 0) + abs(p["module"] - 1) * 0.5
    plans.sort(key=cost)
    made, seen = [], set()
    for p in plans:
        mark = (tuple(p["pairs"]), p["module"])
        if mark in seen or sum(1 for s in seen if s[0] == mark[0]) > 1:
            continue
        seen.add(mark)
        rows: list[dict[str, Any]] = []
        for k, ((a, b), t) in enumerate(zip(p["pairs"], p["angles"])):
            a, b = (b, a) if up else (a, b)
            x1 = min(0.5, max(0.0, (17 - a) / 17)) if p["shift"] is None and a < 17 else 0.0
            if p["shift"] is not None:
                x1 = p["shift"] * b / (a + b)
            x2 = -x1 if p["shift"] is None and a + b >= 34 else 0.0 if p["shift"] is None else p["shift"] - x1
            common = {"kind": "gear", "module": p["module"], "face": q["face"]}
            rows.append({"id": str(len(rows) + 1), **common, "teeth": a, "x": round(x1, 4), **({"parent": str(len(rows)), "mount": "coax", "gap": gap} if k else {})})
            rows.append({"id": str(len(rows) + 1), **common, "teeth": b, "x": round(x2, 4), "parent": str(len(rows)), "mount": "mesh", "angle": math.degrees(t)})
        doc = _doc(rows, q)
        try:
            drive.ordered(doc)
            last = drive.solved(doc)
        except ValueError:
            continue
        if any("run into" in n["text"] for n in last["notes"]):
            continue
        end = last["rows"][-1]
        made.append({"title": " · ".join(f"{b}:{a}" if up else f"{a}:{b}" for a, b in p["pairs"]), "module": p["module"], "stages": p["stages"], "ratio": abs(1 / end["speed"]), "out": end["rpm"], "error": 100 * p["error"] * (-1 if up else 1), "size": p["size"], "distance": float(np.hypot(*(end["at"] - last["rows"][0]["at"])[:2])), "contact": min(c["contact"] for c in last["pairs"]), "design": doc})
        if len(made) >= 8:
            break
    return made


def planetary(ask: dict[str, Any]) -> list[dict[str, Any]]:
    """Planetary sets by ratio, outer size and number of planets."""
    q = _numbers(ask, rpm=120, out=30, tolerance=2, outer=80, distance=0, rim=5, face=8, module=0, alpha=20, backlash=0.1, planets=0)
    ratio, tol = _ratio(ask, q), q["tolerance"] / 100
    held = {"ring": ("ring",), "carrier": ("carrier",), "sun": ("sun",)}.get(str(ask.get("held")), ("ring", "carrier", "sun"))
    sun, planet = (v.ravel() for v in np.meshgrid(np.arange(9, 80), np.arange(9, 80)))
    found = []
    for hold in held:
        for driven in (m for m in drive.MEMBERS if m != hold):
            out = next(m for m in drive.MEMBERS if m not in (hold, driven))
            for extra in (0, 1, -1):
                ring = sun + 2 * planet + extra
                table = {"sun": sun, "planet": planet, "ring": ring}
                got = 1 / _willis(table, hold, driven)[out]
                for k in np.flatnonzero(np.abs(np.abs(got) / ratio - 1) <= tol + 1e-9):
                    found.append((int(sun[k]), int(planet[k]), int(ring[k]), float(got[k]), hold, driven, extra))
    plans = []
    fixed = q["distance"] if ask.get("room") == "distance" else 0
    for m in (q["module"],) if q["module"] else MODULES:
        for s, p, r, got, hold, driven, extra in found:
            outer = m * (r + 2.5) + 2 * q["rim"]
            far = m * (s + r - p) / 4 if extra else m * (s + p) / 2
            if fixed and abs(far - fixed) > 0.02 * fixed or not fixed and outer > q["outer"]:
                continue
            for n in (int(q["planets"]),) if q["planets"] else (3, 4, 5, 6):
                if (s + r) % n or 2 * far * math.sin(math.pi / n) < m * (p + 2.6) + 0.2:
                    continue
                cost = 20 * abs(abs(got) / ratio - 1) + (abs(extra) * 0.6) + (0.4 if s < 12 or p < 12 else 0) + 0.15 * (6 - n) + (30 * abs(far - fixed) / fixed if fixed else 1.5 * (1 - outer / q["outer"])) + {"ring": 0, "carrier": 0.5, "sun": 0.5}[hold] + 3 * max(0, 0.8 - m)
                plans.append((cost, m, s, p, r, got, hold, driven, n, outer))
    plans.sort(key=lambda v: v[0])
    made, seen = [], set()
    for _, m, s, p, r, got, hold, driven, n, outer in plans[:400]:
        if (s, p, r, hold, driven) in seen:
            continue
        one = {"id": "1", "kind": "planetary", "module": m, "sun": s, "planet": p, "ring": r, "planets": n, "rim": q["rim"], "face": q["face"], "alpha": q["alpha"], "backlash": q["backlash"], "held": hold, "input": driven, "bore_d": min(5.0, max(1.0, round(m * (s - 2.5) * 0.5, 1))), "planet_bore": min(3.0, max(1.0, round(m * (p - 2.5) * 0.5, 1)))}
        doc = _doc([one], q)
        try:
            last = drive.solved(doc)["rows"][0]
        except ValueError:
            continue
        seen.add((s, p, r, hold, driven))
        t = last["set"]
        made.append({"title": f"{s} · {p} · {r}", "planets": n, "module": m, "held": hold, "input": driven, "output": last["output"], "ratio": got, "out": q["rpm"] / got, "error": 100 * (abs(got) / ratio - 1), "outer": 2 * last["made"]["tip"], "distance": t["distance"], "contact": min(t["inner"]["contact"], t["outer"]["contact"]), "design": doc})
        if len(made) >= 8:
            break
    return made


def _willis(t: dict[str, Any], held: str, driven: str) -> dict[str, Any]:
    with np.errstate(divide="ignore", invalid="ignore"):
        return drive.willis(t, held, driven)


def timing(ask: dict[str, Any]) -> list[dict[str, Any]]:
    """Two pulleys and a toothed belt with a whole number of teeth."""
    q = _numbers(ask, rpm=120, out=40, tolerance=2, long=140, high=60, distance=70, width=6, load=0, least=14)
    ratio, tol = _ratio(ask, q), q["tolerance"] / 100
    given = str(ask.get("profile") or "auto")
    names = [given] if given in belts.PROFILES else ["GT2", "GT3", "HTD3M", "HTD5M"]
    torque = 0.0
    if ask.get("by") == "load":
        torque = q["load"] / (q["rpm"] * 2 * math.pi / 60) if ask.get("load_kind") == "power" and q["rpm"] else q["load"]
        names = [n for n in names if belts.PROFILES[n]["pull"]]
        if not names:
            raise ValueError("there is no rule of thumb here for the load of this belt: choose the belt by the tables of its maker")
    fixed = ask.get("room") == "distance"
    plans = []
    for name in names:
        pitch, pull = belts.PROFILES[name]["pitch"], belts.PROFILES[name]["pull"]
        for a in range(int(q["least"]), 121):
            for b in sorted({math.floor(a * ratio), math.ceil(a * ratio)}):
                if b < q["least"] or b > 200 or abs(b / a / ratio - 1) > tol + 1e-9:
                    continue
                one, two = belts.sizes(name, a), belts.sizes(name, b)
                thick = max(2 * one["back"], 6.0)                           # the flanges, 3 mm on each side
                tall = max(one["od"], two["od"]) + thick
                width = q["width"]
                if torque:
                    need = 1000 * torque / (one["pd"] / 2) / pull
                    width = next((w for w in (6, 9, 10, 15, 20, 25) if w >= need), 0)
                    if not width:
                        continue
                r1, r2 = one["pd"] / 2, two["pd"] / 2
                if fixed:
                    want = q["distance"]
                else:
                    want = q["long"] - (one["od"] + two["od"]) / 2 - thick
                    if tall > q["high"]:
                        continue
                if want <= r1 + r2 + 2:
                    continue
                n = belts.length(r1, r2, want) / pitch
                n = round(n) if fixed else math.floor(n)
                far = belts.distance(r1, r2, n * pitch)
                if not far or far <= r1 + r2 + 2 or fixed and abs(far - want) > max(0.5, 0.01 * want):
                    continue
                mesh = belts.loop(r1, r2, far, {"kind": "timing", "profile": name})["meshing"]
                if mesh < 6:
                    continue
                cost = 25 * abs(b / a / ratio - 1) + width / 30 + (0 if fixed else tall / 200) + (abs(far - want) if fixed else 0) + max(0, 20 - min(a, b)) * 0.05
                plans.append((cost, name, a, b, n, far, width, tall, one, two, mesh))
    plans.sort(key=lambda v: v[0])
    made = []
    for _, name, a, b, n, far, width, tall, one, two, mesh in plans:
        if sum(1 for p in made if p["profile"] == name) >= (8 if len(names) == 1 else 3):
            continue
        room = {"kind": "timing", "profile": name, "belt_width": width, "flange": "both"}
        rows = [{"id": "1", **room, "teeth": a}, {"id": "2", **room, "teeth": b, "parent": "1", "mount": "belt", "distance": far}]
        rows[0]["bore_d"], rows[1]["bore_d"] = (min(5.0, round(s["foot"] * 0.5, 1)) for s in (one, two))
        made.append({"title": f"{a} : {b}", "profile": name, "belt": n, "belt_length": n * belts.PROFILES[name]["pitch"], "width": width, "ratio": b / a, "out": q["rpm"] * a / b, "error": 100 * (b / a / ratio - 1), "distance": far, "size": [far + (one["od"] + two["od"]) / 2 + max(2 * one["back"], 6.0), tall], "meshing": mesh, "design": _doc(rows, q)})
        if len(made) >= 8:
            break
    return made


def belt(ask: dict[str, Any]) -> list[dict[str, Any]]:
    """Two pulleys without teeth, by room, distance, or a belt you have."""
    q = _numbers(ask, rpm=120, out=60, tolerance=3, long=130, high=60, distance=65, length=220, least=14, most=60, grooves=1, cord=3)
    ratio, tol = _ratio(ask, q), q["tolerance"] / 100
    kind = str(ask.get("belt_type") or "round")
    if kind not in belts.TYPES:
        raise ValueError(f"unknown belt {kind!r}")
    from . import parts
    common = {"kind": "belt", "belt_type": kind, "cord": q["cord"], "grooves": max(1, int(q["grooves"])), **({"vee": ask["vee"]} if ask.get("vee") else {})}
    room, plans = ask.get("room") or "box", []

    def size(od: float) -> tuple[float, float] | None:
        try:
            s = belts.pulley(parts.checked({**common, "od": od}))[1]
        except ValueError:
            return None
        return s["pd"], s["back"]
    table = {od: s for od in np.arange(math.ceil(q["least"] * 2) / 2, q["most"] + 0.01, 0.5) if (s := size(float(od)))}
    for a, (pa, back) in table.items():
        drop = a - pa
        want = pa * ratio + drop
        for b in {math.floor(want * 2) / 2, math.ceil(want * 2) / 2}:
            if b not in table:
                continue
            pb = table[b][0]
            if abs(pb / pa / ratio - 1) > tol + 1e-9:
                continue
            tall = max(a, b, pa + 2 * back, pb + 2 * back)
            if room == "length":
                far = belts.distance(pa / 2, pb / 2, q["length"])
            elif room == "distance":
                far = q["distance"]
            else:
                far = math.floor((q["long"] - (max(a, pa + 2 * back) + max(b, pb + 2 * back)) / 2) * 2) / 2
                if tall > q["high"]:
                    continue
            if not far or far <= (a + b) / 2 + 1:
                continue
            turn = belts.loop(pa / 2, pb / 2, far, {"kind": "belt"})
            wrap = min(turn["wrap"])
            if wrap < 120:
                continue
            plans.append((25 * abs(pb / pa / ratio - 1) + (180 - wrap) / 60 - min(a, b) / 60, a, b, pb / pa, far, turn["length"], wrap, tall))
    plans.sort(key=lambda v: v[0])
    made: list[dict[str, Any]] = []
    for _, a, b, got, far, long, wrap, tall in plans:
        if any(abs(p["od"][0] - a) < 2 for p in made):
            continue
        rows = [{"id": "1", **common, "od": float(a)}, {"id": "2", **common, "od": float(b), "parent": "1", "mount": "belt", "distance": far}]
        made.append({"title": f"Ø {a:g} : Ø {b:g}", "od": [float(a), float(b)], "ratio": got, "out": q["rpm"] / got, "error": 100 * (got / ratio - 1), "distance": far, "belt_length": long, "wrap": wrap, "size": [far + (a + b) / 2, tall], "design": _doc(rows, q)})
        if len(made) >= 8:
            break
    return made


WIZARDS = {"gearbox": gearbox, "planetary": planetary, "timing": timing, "belt": belt}


def plans(kind: str, ask: dict[str, Any]) -> list[dict[str, Any]]:
    if kind not in WIZARDS:
        raise ValueError(f"unknown search {kind!r}")
    return WIZARDS[kind](ask)
