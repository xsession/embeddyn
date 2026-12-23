"""Goals, the optimizer, sensitivity and yield."""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from .circuit import Circuit, DesignError, Result, measure
from .units import like, value

MET = 1e-3                                                    # a goal missed by less counts as met
TOLERANCED = {"R": "r", "L": "l", "C": "c"}


def _goals(design: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for i, g in enumerate(design.get("goals") or []):
        try:
            low, high, limit, weight = value(g["from"]), value(g["to"]), value(g["value"]), value(g.get("weight") or 1)
        except (KeyError, ValueError) as error:
            raise DesignError(f"goal {i + 1}: {error}") from error
        if not 0 < low <= high or g.get("op") not in ("<", ">", "=") or weight <= 0:
            raise DesignError(f"goal {i + 1}: a range of frequencies, one of < > =, and a weight above 0")
        out.append({"measure": str(g.get("measure")), "op": g["op"], "from": low, "to": high, "value": limit, "weight": weight})
    return out


def _points(design: Mapping[str, Any], goals: list[dict[str, Any]]) -> np.ndarray:
    """The frequencies the goals need: their edges and points between."""
    return np.unique(np.concatenate([np.linspace(g["from"], g["to"], 1 if g["from"] == g["to"] else 21) for g in goals]))


def _misses(result: Result, goals: list[dict[str, Any]]) -> list[np.ndarray]:
    out = []
    for g in goals:
        inside = (result.f >= g["from"] * (1 - 1e-12)) & (result.f <= g["to"] * (1 + 1e-12))
        v = measure(result, g["measure"])[inside]
        miss = v - g["value"] if g["op"] == "<" else g["value"] - v if g["op"] == ">" else np.abs(v - g["value"])
        out.append(np.where(np.isfinite(miss), miss if g["op"] == "=" else np.maximum(miss, 0), 1e3))
    return out


def check(design: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every goal: the worst value in its range, and whether it is met."""
    goals = _goals(design)
    if not goals:
        return []
    r = Circuit(design).solve(_points(design, goals))
    out = []
    for g, miss in zip(goals, _misses(r, goals), strict=True):
        inside = (r.f >= g["from"] * (1 - 1e-12)) & (r.f <= g["to"] * (1 + 1e-12))
        v = measure(r, g["measure"])[inside]
        worst = v.max() if g["op"] == "<" else v.min() if g["op"] == ">" else v[int(np.argmax(np.abs(v - g["value"])))]
        out.append({**g, "worst": float(worst), "met": bool(miss.max() <= (MET if g["op"] != "=" else 0.1))})
    return out


def _tuned(design: Mapping[str, Any]) -> dict[str, tuple[float, float, float]]:
    out = {}
    base = Circuit(design).variables
    for name, item in (design.get("variables") or {}).items():
        if isinstance(item, Mapping) and item.get("tune", True) and item.get("min") not in (None, "") and item.get("max") not in (None, ""):
            low, high = value(item["min"], base), value(item["max"], base)
            if not low < high:
                raise DesignError(f"{name}: its lowest value must be below its highest")
            out[name] = (min(max(base[name], low), high), low, high)
    return out


def optimise(design: Mapping[str, Any], effort: int = 1) -> dict[str, Any]:
    """Change the variables that have limits until the goals are met: least squares from the present values, then from other starts.

    Once they are met the limits are tightened step by step, so that the parts' tolerances find some room (design centring)."""
    from scipy.optimize import least_squares
    goals, tuned = _goals(design), _tuned(design)
    if not goals:
        raise DesignError("the optimizer needs a goal")
    if not tuned:
        raise DesignError("the optimizer needs a variable with a lowest and a highest value")
    names, fs, runs = list(tuned), _points(design, goals), 0
    log = [tuned[n][1] > 0 for n in names]
    low = np.array([math.log(tuned[n][1]) if g else tuned[n][1] for n, g in zip(names, log, strict=True)])
    high = np.array([math.log(tuned[n][2]) if g else tuned[n][2] for n, g in zip(names, log, strict=True)])
    noisy = any(g["measure"] in ("nf_db", "fmin_db") for g in goals)

    def values(x: np.ndarray) -> dict[str, float]:
        real = low + np.clip(x, 0, 1) * (high - low)
        return {n: math.exp(v) if g else float(v) for n, v, g in zip(names, real, log, strict=True)}

    aim = goals

    def cost(x: np.ndarray) -> np.ndarray:
        nonlocal runs
        runs += 1
        try:
            misses = _misses(Circuit(design, values(x)).solve(fs, noise=noisy), aim)
        except DesignError:
            return np.full(sum(int(((fs >= g["from"] * (1 - 1e-12)) & (fs <= g["to"] * (1 + 1e-12))).sum()) for g in goals), 1e3)
        return np.concatenate([m * math.sqrt(g["weight"] / len(m)) for m, g in zip(misses, goals, strict=True)])

    begin = np.array([((math.log(tuned[n][0]) if g else tuned[n][0]) - lo) / (hi - lo) for n, g, lo, hi in zip(names, log, low, high, strict=True)])
    first = float((cost(begin) ** 2).sum())
    best_x, best = begin, first
    random = np.random.default_rng(1)
    for start in range(1 + 6 * max(1, min(effort, 5))):
        x0 = begin if start == 0 else np.clip(best_x + random.normal(0, 0.15, len(names)), 0, 1) if start % 2 else random.random(len(names))
        got = least_squares(cost, np.clip(x0, 1e-6, 1 - 1e-6), bounds=(0, 1), diff_step=1e-4, max_nfev=60)
        if 2 * got.cost < best:
            best_x, best = got.x, 2 * float(got.cost)
        if best < 1e-12:
            break
    margin = 0.0
    if best < 1e-12 and any(g["op"] != "=" for g in goals):
        for share in (0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.6, 0.8):
            aim = [{**g, "value": g["value"] + {"<": -1, ">": 1, "=": 0}[g["op"]] * share * max(abs(g["value"]), 0.1)} for g in goals]
            got = least_squares(cost, np.clip(best_x, 1e-6, 1 - 1e-6), bounds=(0, 1), diff_step=1e-4, max_nfev=40)
            if 2 * got.cost > 1e-9:
                break
            best_x, margin = got.x, share
        aim = goals
    after = values(best_x) if best < first or margin else {n: tuned[n][0] for n in names}
    written = {n: like(v, design["variables"][n]["value"]) for n, v in after.items()}
    return {"variables": written, "before": first, "after": min(best, first), "runs": runs, "margin": margin,
            "goals": check(apply(design, written)), "at_limit": [n for n in names if min(after[n] / tuned[n][1] - 1 if tuned[n][1] > 0 else 1, tuned[n][2] / after[n] - 1 if after[n] > 0 else 1) < 1e-3]}


def apply(design: Mapping[str, Any], values: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(design)
    out["variables"] = {k: ({**(v if isinstance(v, Mapping) else {"value": v}), "value": values[k]} if k in values else v) for k, v in (design.get("variables") or {}).items()}
    return out


def yield_analysis(design: Mapping[str, Any], runs: int = 200, seed: int = 1, plot: str = "s21_db") -> dict[str, Any]:
    """Monte Carlo over the parts' tolerances (``tol`` in percent; normal: ±tol is three sigma, or ``uniform``) and the board's εr and thickness."""
    if not 10 <= runs <= 5000:
        raise DesignError("10 to 5000 circuits")
    goals = _goals(design)
    base = Circuit(design)
    spread: dict[str, float] = {}
    default = design.get("tolerance") or {}
    for raw in design.get("parts") or []:
        key = TOLERANCED.get(str(raw.get("type")))
        tol = raw.get("tol") if raw.get("tol") not in (None, "") else default.get(raw.get("type"), 0)
        try:
            t = float(tol or 0)
        except (TypeError, ValueError) as error:
            raise DesignError(f"{raw.get('id')}: a tolerance is a number of percent") from error
        if not 0 <= t < 100:
            raise DesignError(f"{raw.get('id')}: a tolerance lies between 0 and 100 percent")
        if key and t:
            spread[f"{raw['id']}.{key}"] = t / 100
    board = {k: float(default.get(k) or 0) / 100 for k in ("er", "h")}
    etch = float(default.get("etch_um") or 0) * 1e-6
    if not spread and not any(board.values()) and not etch:
        raise DesignError("nothing varies: give the parts, or the board, a tolerance")
    random, uniform = np.random.default_rng(seed), design.get("distribution") == "uniform"
    draw = lambda: float(random.uniform(-1, 1) if uniform else np.clip(random.normal(0, 1 / 3), -1, 1))      # noqa: E731
    nominal = {f"{p['id']}.{k}": p[k] for p in base.parts for k in ("r", "l", "c", "w") if k in p}
    lines_ = [p["id"] for p in base.parts if p["type"] in ("MLIN", "MLOC", "MLSC", "MCLIN", "SLIN", "CPWG")]
    sweep = base.sweep()[:: max(1, len(base.sweep()) // 101)]
    passed, met = 0, np.zeros(len(goals), int)
    curves, factors, fails = [], [], []
    fs = _points(design, goals) if goals else sweep
    noisy = any(g["measure"] in ("nf_db", "fmin_db") for g in goals) or plot in ("nf_db", "fmin_db")
    for _ in range(runs):
        moves = {k: draw() for k in spread}
        over = {k: nominal[k] * (1 + spread[k] * d) for k, d in moves.items() if k in nominal}
        shift = draw() * etch if etch else 0.0
        for name in lines_ if etch else ():
            over[f"{name}.w"] = max(nominal[f"{name}.w"] + shift, 1e-6)
        sub = dict(design.get("substrate") or {})
        for key in ("er", "h"):
            if board[key]:
                sub[key] = max(getattr(base.substrate, key) * (1 + board[key] * draw()), 1.0 if key == "er" else 1e-6)
        c = Circuit({**design, "substrate": sub}, over)
        if goals:
            ok = np.array([m.max() <= (MET if g["op"] != "=" else 0.1) for m, g in zip(_misses(c.solve(fs, noise=noisy), goals), goals, strict=True)])
            met += ok
            passed += bool(ok.all())
            fails.append(not ok.all())
        factors.append([moves[k] for k in spread])
        if len(curves) < 60:
            curves.append(measure(c.solve(sweep, noise=noisy), plot))
    out: dict[str, Any] = {"runs": runs, "f": sweep.tolist(), "plot": plot, "curves": np.array(curves).tolist(), "goals": [{**g, "yield": float(m) / runs} for g, m in zip(goals, met, strict=True)]}
    if goals:
        p = passed / runs
        zed, n = 1.96, runs                                                                         # Wilson's interval
        mid, half = (p + zed ** 2 / (2 * n)) / (1 + zed ** 2 / n), zed / (1 + zed ** 2 / n) * math.sqrt(p * (1 - p) / n + zed ** 2 / (4 * n * n))
        out |= {"yield": p, "interval": [max(mid - half, 0), min(mid + half, 1)]}
        if spread and 0 < passed < runs:                                                             # which parts the failures go with
            x, y = np.abs(np.array(factors)) , np.array(fails, float)
            signed = np.array(factors)
            corr = [max(abs(np.corrcoef(x[:, i], y)[0, 1]), abs(np.corrcoef(signed[:, i], y)[0, 1])) for i in range(x.shape[1])]
            out["culprits"] = sorted(({"part": k.split(".")[0], "correlation": float(v)} for k, v in zip(spread, corr, strict=True)), key=lambda d: -d["correlation"])[:6]
    return out


def sensitivity(design: Mapping[str, Any], name: str, f: float) -> list[dict[str, Any]]:
    """How much a quantity at one frequency moves when a part's value rises by 1 %."""
    base = Circuit(design)
    here = float(measure(base.solve([f, f * 1.0001]), name)[0])
    out = []
    for p in base.parts:
        for key in ("r", "l", "c", "w", "s", "z", "deg"):
            if key in p and p["type"] not in ("VDC", "AMP", "SNP") and p[key]:
                moved = float(measure(Circuit(design, {f"{p['id']}.{key}": p[key] * 1.01}).solve([f, f * 1.0001]), name)[0])
                out.append({"part": p["id"], "value": key, "change": moved - here})
    return sorted(out, key=lambda d: -abs(d["change"]))
