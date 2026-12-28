"""The advanced identifier: a model of the library made to do what a recording shows.

The model that the Lab simulates is run with the recorded inputs, and its values are changed until its outputs fall on the recorded ones (least squares,
Levenberg-Marquardt, in the logarithm of values that must be above 0). Values found on the first part of the recording are tried on the rest, which
they have not seen. What the recording cannot tell is said: a value that changes nothing, and values that only their product or ratio is known of.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any, Callable

import numpy as np

SPINS = ("angle", "position", "motor_angle", "load_angle")          # what is counted from where it was at the start
MOST_STEPS = 60_000                                                  # of one run of the model


class FitError(ValueError):
    pass


class Stopped(Exception):
    pass


class Trace:
    """A recording on an even grid: {pin: values} of the inputs and the outputs."""

    def __init__(self, t: np.ndarray, inputs: dict[str, np.ndarray], outputs: dict[str, np.ndarray], held: dict[str, float]) -> None:
        self.t, self.inputs, self.outputs, self.held = t, inputs, outputs, held


def prepare(columns: dict[str, np.ndarray], at: dict[str, Any], inputs: dict[str, dict[str, Any]], outputs: dict[str, dict[str, Any]], held: dict[str, float], start: float | None = None, end: float | None = None,
            points: int = 3000) -> Trace:
    """``at``: {column, factor} of the time; ``inputs``/``outputs``: {pin: {column, factor, offset}}."""
    if at.get("column") not in columns:
        raise FitError("say which column is the time")
    if not outputs:
        raise FitError("say which column is an output of the model: speed, angle or current")
    t = columns[at["column"]] * float(at.get("factor") or 1)
    used = {**inputs, **outputs}
    for pin, row in used.items():
        if row.get("column") not in columns:
            raise FitError(f"{pin}: there is no column {row.get('column')!r}")
    good = np.isfinite(t)
    t = t - t[good][0] if good.any() else t
    order = np.argsort(t[good], kind="stable")
    t = t[good][order]
    keep = np.concatenate([[True], np.diff(t) > 0])
    t = t[keep]
    low, high = max(float(start or 0.0), 0.0), min(float(end) if end else t[-1], t[-1])
    if len(t) < 10 or high - low <= 0:
        raise FitError("the recording has too few lines, or the time does not go on")
    step = max(float(np.median(np.diff(t))), (high - low) / points)
    grid = np.arange(low, high + step * 0.5, step)

    def series(row: dict[str, Any], hold: bool) -> np.ndarray:
        v = (columns[row["column"]][good][order][keep]) * float(row.get("factor") or 1) + float(row.get("offset") or 0)
        ok = np.isfinite(v)
        if ok.sum() < 5:
            raise FitError(f"the column {row['column']!r} has hardly any numbers")
        if hold:                                                              # an input stays until the next line changes it
            return v[ok][np.clip(np.searchsorted(t[ok], grid + 1e-12, side="right") - 1, 0, None)]
        if step > 1.5 * float(np.median(np.diff(t))):                         # thinned: the mean of what falls together, so that noise goes
            edges = np.searchsorted(t[ok], np.concatenate([grid - step / 2, [grid[-1] + step / 2]]))
            total = np.concatenate([[0.0], np.cumsum(v[ok])])
            n = np.diff(edges)
            return np.where(n > 0, (total[edges[1:]] - total[edges[:-1]]) / np.maximum(n, 1), np.interp(grid, t[ok], v[ok]))
        return np.interp(grid, t[ok], v[ok])
    return Trace(grid - low, {p: series(r, True) for p, r in inputs.items()}, {p: series(r, False) for p, r in outputs.items()}, held)


def run(make: Callable[[dict[str, Any]], Any], values: dict[str, Any], trace: Trace, max_step: float, stop: threading.Event | None = None) -> dict[str, np.ndarray]:
    """The outputs of the model on the grid of the recording, from standstill (or from the speed it had)."""
    from ..motors import rk4
    plant = make(values)
    x = [float(v) for v in plant.initial_state()]
    names, t, dt = list(trace.outputs), trace.t, float(trace.t[1] - trace.t[0])
    n = max(1, math.ceil(dt / min(max_step, float(getattr(plant, "step_limit", None) or max_step)) - 1e-9))
    n = min(n, max(1, MOST_STEPS // len(t)))
    own, advance, h = getattr(plant, "integrate", None), getattr(plant, "advance", None), dt / n
    out = {name: np.empty(len(t)) for name in names}
    pins, columns = list(trace.inputs), [trace.inputs[p].tolist() for p in trace.inputs]
    u = dict(trace.held)
    for k in range(len(t)):
        if stop is not None and stop.is_set():
            raise Stopped
        for p, c in zip(pins, columns):
            u[p] = c[k]
        now = plant.output(float(t[k]), x, u)
        for name in names:
            out[name][k] = now[name]
        if k + 1 == len(t):
            break
        if advance is not None:
            advance(float(t[k]), float(t[k + 1]), u)
        for j in range(n):
            at = float(t[k]) + j * h
            x = list(own(at, x, h, u)) if callable(own) else rk4(plant.derivatives, at, x, h, u)
        if not all(map(math.isfinite, x)):
            raise FitError("the model runs away with these values")
    return out


def pace(make: Callable[[dict[str, Any]], Any], values: dict[str, Any], trace: Trace, finest: float) -> float:
    """The longest step of the model that shows the same as its own: a fit runs it hundreds of times."""
    short = Trace(trace.t[:400], {p: v[:400] for p, v in trace.inputs.items()}, {p: v[:400] for p, v in trace.outputs.items()}, trace.held)
    try:
        exact = run(make, values, short, finest)
    except (FitError, ArithmeticError, ValueError):
        return finest
    for share in (16, 8, 4, 2):
        try:
            coarse = run(make, values, short, finest * share)
        except (FitError, ArithmeticError, ValueError):
            continue
        if all(float(np.max(np.abs(coarse[n] - exact[n]))) <= 3e-3 * max(float(np.ptp(exact[n])), 1e-12) for n in exact):
            return finest * share
    return finest


def _level(name: str, measured: np.ndarray, model: np.ndarray) -> np.ndarray:
    """An angle is counted from where it stood."""
    return model - model[0] + measured[0] if name in SPINS else model


class Fit:
    """One identification; ``now()`` tells how far it is."""

    def __init__(self, make: Callable[[dict[str, Any]], Any], start: dict[str, Any], free: dict[str, tuple[float, float]], trace: Trace, max_step: float, share: float = 0.7, tries: int = 4) -> None:
        if not free:
            raise FitError("choose at least one value to find")
        for name, (low, high) in free.items():
            if not isinstance(start.get(name), (int, float)) or isinstance(start.get(name), bool):
                raise FitError(f"{name} is not a number")
            if not low < high:
                raise FitError(f"{name}: the lower limit must be below the upper one. Say how large it can be at most")
        self.make, self.start, self.trace, self.max_step, self.tries = make, dict(start), trace, max_step, tries
        self.names = list(free)
        self.low, self.high = (np.array([free[n][k] for n in self.names], dtype=float) for k in (0, 1))
        self.log = self.low > 0                                               # its size is not known: by factors
        self.seen = max(10, int(len(trace.t) * share)) if share < 1 else len(trace.t)
        self.size = {n: max(float(np.std(v[: self.seen])), 1e-9 + 1e-6 * float(np.max(np.abs(v)))) for n, v in trace.outputs.items()}
        self.ends, self.runs = threading.Event(), 0
        self.state, self.said, self.result, self.error, self.begun = "", "", None, None, time.monotonic()

    # z: 0..1 between the limits, in the logarithm where the lower one is above 0
    def _values(self, z: np.ndarray) -> dict[str, Any]:
        z = np.clip(z, 0.0, 1.0)
        low, high = np.where(self.log, np.log(np.where(self.log, self.low, 1.0)), self.low), np.where(self.log, np.log(np.where(self.log, self.high, 1.0)), self.high)
        v = low + z * (high - low)
        return {**self.start, **{n: float(math.exp(x) if log else x) for n, x, log in zip(self.names, v, self.log)}}

    def _z(self, values: dict[str, Any]) -> np.ndarray:
        out = []
        for n, low, high, log in zip(self.names, self.low, self.high, self.log):
            v = min(max(float(values[n]), low), high)
            out.append(math.log(v / low) / math.log(high / low) if log else (v - low) / (high - low))
        return np.array(out)

    def _miss(self, z: np.ndarray, until: int | None = None) -> np.ndarray:
        self.runs += 1
        try:
            model = run(self.make, self._values(z), self._cut(until), self.max_step, self.ends)
        except (FitError, OverflowError, ValueError, ZeroDivisionError):
            return np.full((until or self.seen) * len(self.trace.outputs), 10.0)
        parts = [(_level(n, v[: until or self.seen], model[n]) - v[: until or self.seen]) / self.size[n] for n, v in self.trace.outputs.items()]
        return np.clip(np.nan_to_num(np.concatenate(parts), nan=10.0), -50, 50)

    def _cut(self, until: int | None) -> Trace:
        k = until or self.seen
        tr = self.trace
        return Trace(tr.t[:k], {p: v[:k] for p, v in tr.inputs.items()}, {p: v[:k] for p, v in tr.outputs.items()}, tr.held)

    def _slopes(self, z: np.ndarray, r: np.ndarray, step: float = 2e-3) -> np.ndarray:
        cols = []
        for k in range(len(z)):
            d = step if z[k] + step <= 1 else -step
            moved = z.copy()
            moved[k] += d
            cols.append((self._miss(moved) - r) / d)
        return np.stack(cols, axis=1)

    def _descend(self, z: np.ndarray, rounds: int) -> tuple[np.ndarray, np.ndarray]:
        r, damp = self._miss(z), 1e-2
        for _ in range(rounds):
            jac = self._slopes(z, r)
            a, g, before = jac.T @ jac, jac.T @ r, float(r @ r)
            for _ in range(8):
                step = np.linalg.lstsq(a + damp * np.diag(np.maximum(np.diag(a), 1e-9 * max(float(np.trace(a)), 1e-30))), -g, rcond=None)[0]
                new = np.clip(z + np.clip(step, -0.25, 0.25), 0.0, 1.0)
                r2 = self._miss(new)
                if float(r2 @ r2) < before:
                    z, r, damp = new, r2, max(damp / 5, 1e-9)
                    break
                damp *= 6
            else:
                break
            self.error = math.sqrt(float(r @ r) / len(r))
            if before - float(r @ r) < 1e-7 * before + 1e-14 * len(r):
                break
        return z, r

    def solve(self) -> dict[str, Any]:
        z0 = self._z(self.start)
        self.said = "from the values given"
        best = self._descend(z0, 6 if self.tries > 1 else 40)
        rng = np.random.default_rng(1)                                        # the same recording gives the same result
        for k in range(self.tries - 1):
            if math.sqrt(float(best[1] @ best[1]) / len(best[1])) < 0.03:
                break
            self.said = f"from another start, {k + 2} of {self.tries}"
            tried = [rng.uniform(0.1, 0.9, len(z0)) for _ in range(6)]
            z = min(tried, key=lambda q: float(np.sum(self._miss(q) ** 2)))
            found = self._descend(z, 6)
            if float(found[1] @ found[1]) < float(best[1] @ best[1]):
                best = found
        self.said = "to the end"
        z, r = self._descend(best[0], 40)
        return self._told(z, r)

    def _told(self, z: np.ndarray, r: np.ndarray) -> dict[str, Any]:
        self.said = "how sure it is"
        values, jac = self._values(z), self._slopes(z, r, 1e-3)
        n, outputs = len(r), len(self.trace.outputs)
        strength = np.sqrt(np.sum(jac ** 2, axis=0) / n)                      # how far the curves go when it goes from limit to limit
        u, s, vt = np.linalg.svd(jac / math.sqrt(n), full_matrices=False)
        s = np.maximum(s, 1e-12)
        # each signal has a noise of its own, and neighbours in a recording err together, so it counts for fewer points than it has
        spread = np.zeros((len(z), len(z)))
        for p, j in zip(np.split(r, outputs), np.split(jac, outputs)):
            alike = min(max(float(p[1:] @ p[:-1]) / max(float(p @ p), 1e-30), 0.0), 0.995)
            spread += j.T @ j * float(p @ p) / max(len(p) - len(z), 1) * (1 + alike) / (1 - alike)
        inverse = (vt.T / s ** 2) @ vt / n
        cov = inverse @ spread @ inverse
        deviation = 2 * np.sqrt(np.diag(cov))                                 # the true value is within it 19 times out of 20
        rows, blind, pairs = [], [], []
        for k, name in enumerate(self.names):
            wide = math.log(self.high[k] / self.low[k]) if self.log[k] else self.high[k] - self.low[k]
            err = deviation[k] * wide                                         # relative for one by factors
            off = float(math.expm1(min(err, 50.0)) * values[name]) if self.log[k] else float(err)
            unseen = strength[k] < 1e-3 or deviation[k] > 0.3
            edge = z[k] < 1e-3 or z[k] > 1 - 1e-3
            blind += [name] if unseen else []
            rows.append({"name": name, "value": values[name], "error": off, "start": float(self.start[name]), "unseen": bool(unseen), "edge": bool(edge and not unseen)})
        for a in range(len(z)):
            for b in range(a):
                rho = cov[a, b] / max(math.sqrt(cov[a, a] * cov[b, b]), 1e-300)
                if abs(rho) > 0.98 and self.names[a] not in blind and self.names[b] not in blind:
                    pairs.append({"a": self.names[b], "b": self.names[a], "rho": float(rho)})
        model = run(self.make, values, self.trace, self.max_step, self.ends)
        before = run(self.make, self.start, self.trace, self.max_step, self.ends)
        curves, fits = {}, []
        thin = max(1, len(self.trace.t) // 700)
        for name, v in self.trace.outputs.items():
            y, y0 = _level(name, v, model[name]), _level(name, v, before[name])
            curves[name] = {"measured": v[::thin].tolist(), "model": y[::thin].tolist(), "before": y0[::thin].tolist()}

            def match(a: int, b: int | None) -> float | None:
                m, q = v[a:b], y[a:b]
                spread = float(np.sum((m - m.mean()) ** 2)) if len(m) > 5 else 0.0
                return 1 - math.sqrt(float(np.sum((m - q) ** 2)) / spread) if spread > 1e-18 else None
            rest = match(self.seen, None) if self.seen < len(v) - 5 else None
            fits.append({"name": name, "seen": match(0, self.seen), "unseen": rest, "rms": float(np.sqrt(np.mean((v - y) ** 2)))})
        notes = []
        for row in rows:
            if row["unseen"]:
                notes.append({"level": "warning", "text": f"{row['name']}: this recording cannot tell it. Fix it to a value you know, or record a movement in which it matters."})
            elif row["edge"]:
                notes.append({"level": "warning", "text": f"{row['name']} went to its limit: widen it, or another value is wrong."})
        for p in pairs[:4]:
            notes.append({"level": "warning", "text": f"{p['a']} and {p['b']} cannot be told apart here, only {'their ratio' if p['rho'] > 0 else 'their product'}: fix one of them, or record one more thing (the current, for a motor)."})
        worst = min((f["seen"] for f in fits if f["seen"] is not None), default=0.0)
        late = min((f["unseen"] for f in fits if f["unseen"] is not None), default=None)
        if worst < 0.7:
            notes.append({"level": "warning", "text": "The model does not follow the recording well. Look at units and signs of the columns first, then set more values free."})
        elif late is not None and late < worst - 0.15:
            notes.append({"level": "warning", "text": "It is clearly worse on the part of the recording that it had not seen: do not trust the values beyond this movement."})
        return {"values": {n: values[n] for n in self.names}, "table": rows, "fits": fits, "time": self.trace.t[::thin].tolist(), "curves": curves, "split": float(self.trace.t[min(self.seen, len(self.trace.t) - 1)]) if self.seen < len(self.trace.t) else None,
                "inputs": {p: v[::thin].tolist() for p, v in self.trace.inputs.items()}, "notes": notes, "runs": self.runs, "seconds": time.monotonic() - self.begun}

    def work(self) -> None:
        self.state = "working"
        try:
            self.result = self.solve()
            self.state = "done"
        except Stopped:
            self.state, self.said = "stopped", "stopped"
        except Exception as error:                                            # noqa: BLE001 - told in the window
            self.state, self.said = "failed", str(error)

    def now(self) -> dict[str, Any]:
        return {"state": self.state, "said": self.said, "runs": self.runs, "error": self.error, "seconds": time.monotonic() - self.begun, "result": self.result}


def telling(make: Callable[[dict[str, Any]], Any], start: dict[str, Any], limits: dict[str, tuple[float, float]], trace: Trace, max_step: float, most: int = 8) -> list[str]:
    """The values that this recording can tell, the clearest first: each must change the curves in a way that those before it do not."""
    fit = Fit(make, start, limits, trace, max_step, 1.0, 1)
    z = fit._z(start)
    r = fit._miss(z)
    left = (fit._slopes(z, r, 5e-3) + fit._slopes(z, r, -5e-3)) / 2 / math.sqrt(len(r))      # both ways: a bend must not look like news
    first, out = None, []
    while len(out) < min(most, len(fit.names)):
        size = np.linalg.norm(left, axis=0)
        k = int(np.argmax(size))
        first = first or float(size[k])
        if size[k] < 0.004 * first or size[k] < 1e-3:
            break
        out.append(fit.names[k])
        q = left[:, k] / size[k]
        left = left - np.outer(q, q @ left)
        left[:, k] = 0.0
    return out
