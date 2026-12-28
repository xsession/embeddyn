"""Which fan to simulate next: a search that learns from the runs so far.

A run takes the better part of an hour, so few can be made. The runs are fitted with a Gaussian process over what the search may change
(Matérn 5/2, a length for each quantity), and the next fan is the one with the largest expected improvement: likely quieter, or not known
yet. It begins with each change on its own, which also shows what each one does.

What is made small is the noise at equal flow. A fan that gives less air at equal speed than allowed, or takes more power at equal flow,
is held to be louder: 0.5 dB for each percent of flow, 0.1 dB for each percent of power beyond the limit.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from . import FIELDS, LEAST_CELLS, ask, compare, default_vary

SHY_FLOW, SHY_POWER = 0.5, 0.1               # dB for a percent beyond the limit
CUTS = ("channel_depth", "notch_depth", "wall_cut")            # nothing at 0, and too small to be seen just above it


def label(field: str) -> str:
    return "Dents or grooves" if field == "wall_cut" else FIELDS[field][1]


def shape(field: str, value: float) -> dict[str, Any]:
    if field == "wall_cut":
        return {"dent_depth": abs(value), "wall_texture": "grooves" if value < 0 else "dents"}
    return {field: value}


def value_of(field: str, design: Mapping[str, Any]) -> float:
    if field == "wall_cut":
        return -design["dent_depth"] if design["wall_texture"] == "grooves" else design["dent_depth"]
    return float(design[field])


def settle(field: str, value: float, cell: float) -> float:
    """A value that the flow can see: a texture is not there or two cells deep at least. Rounded, so that it can be made."""
    least = LEAST_CELLS * cell
    if field in CUTS and 0.0 < abs(value) < least:
        value = 0.0 if abs(value) < 0.5 * least else math.copysign(least, value)
    return round(value, 2)


class Space:
    def __init__(self, base: Mapping[str, Any], vary: Mapping[str, Sequence[float]], cell: float) -> None:
        known = default_vary(base)
        self.base, self.cell = base, cell
        self.fields = [f for f in known if f in vary and vary[f][1] > vary[f][0]]
        if not self.fields:
            raise ValueError("the search needs something it may change")
        self.low = np.array([float(vary[f][0]) for f in self.fields])
        self.high = np.array([float(vary[f][1]) for f in self.fields])

    def values(self, point: np.ndarray) -> dict[str, float]:
        return {f: settle(f, float(v), self.cell) for f, v in zip(self.fields, self.low + np.clip(point, 0, 1) * (self.high - self.low))}

    def point(self, design: Mapping[str, Any]) -> np.ndarray | None:
        """Where a design lies, or None when it differs in something else too, or lies outside."""
        for f, v in design.items():
            free = f in self.fields or (f in ("dent_depth", "wall_texture") and "wall_cut" in self.fields) or (f in ("tongue_angle", "scroll_start_gap") and {"tongue_gap", "tongue_radius"} & set(self.fields))
            if not free and v != self.base[f] and not (f in ("wall_texture", "dent_pitch") and not design["dent_depth"]):
                return None
        x = (np.array([value_of(f, design) for f in self.fields]) - self.low) / (self.high - self.low)
        return np.clip(x, 0, 1) if np.all(x > -0.01) and np.all(x < 1.01) else None

    def snap(self, points: np.ndarray) -> np.ndarray:
        """The points of what would be made of them."""
        return np.array([[(v - a) / (b - a) for v, a, b in zip(self.values(p).values(), self.low, self.high)] for p in points])


# -- the Gaussian process -----------------------------------------------------------------------------------------------------------------
def _matern(a: np.ndarray, b: np.ndarray, lengths: np.ndarray) -> np.ndarray:
    r = np.sqrt(5.0 * np.maximum((((a[:, None, :] - b[None, :, :]) / lengths) ** 2).sum(-1), 0.0))
    return (1.0 + r + r * r / 3.0) * np.exp(-r)


class Process:
    """y over x in the unit cube, with a constant mean; `noise` is the standard deviation of a y by chance."""

    def __init__(self, x: np.ndarray, y: np.ndarray, noise: float, rng: np.random.Generator) -> None:
        self.x, self.y = np.atleast_2d(x), np.asarray(y, float)
        self.noise = max(float(noise), 0.05)
        d = self.x.shape[1]
        usual = np.log(np.concatenate([[max(float(np.std(self.y)), 0.7)], np.full(d, 0.5 * math.sqrt(d) + 0.3)]))
        wide = np.concatenate([[0.6], np.full(d, 0.7)])
        best, at = -math.inf, usual
        for n in range(500):                 # first anywhere, then closer and closer to the best
            trial = usual + wide * rng.standard_normal(d + 1) if 0 < n < 200 else at + wide * (0.4 if n < 350 else 0.12) * rng.standard_normal(d + 1) if n else usual
            likely = self._fit(np.exp(trial)) - 0.5 * float((((trial - usual) / wide) ** 2).sum())
            if likely > best:
                best, at = likely, trial
        self._fit(np.exp(at))

    def _fit(self, numbers: np.ndarray) -> float:
        self.scale, self.lengths = float(numbers[0]), numbers[1:]
        k = self.scale ** 2 * _matern(self.x, self.x, self.lengths) + (self.noise ** 2 + 1e-9) * np.eye(len(self.y))
        self.root = np.linalg.cholesky(k)
        one = np.linalg.solve(self.root, np.ones(len(self.y)))
        self.one, y = one, np.linalg.solve(self.root, self.y)
        self.weight = float(one @ one)
        self.mean = float(one @ y) / self.weight
        rest = y - one * self.mean
        self.alpha = np.linalg.solve(self.root.T, rest)
        return -0.5 * float(rest @ rest) - float(np.log(np.diag(self.root)).sum())

    def at(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        k = self.scale ** 2 * _matern(np.atleast_2d(points), self.x, self.lengths)
        v = np.linalg.solve(self.root, k.T)
        off = 1.0 - v.T @ self.one                              # the mean is not known exactly either
        return self.mean + k @ self.alpha, np.sqrt(np.maximum(self.scale ** 2 - (v * v).sum(0) + off ** 2 / self.weight, 1e-12))


def improvement(mean: np.ndarray, sigma: np.ndarray, best: float) -> np.ndarray:
    z = (best - mean) / sigma
    tail = 0.5 * np.vectorize(math.erfc)(-z / math.sqrt(2.0))
    return (best - mean) * tail + sigma * np.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)


# -- the study ---------------------------------------------------------------------------------------------------------------------------
def cost(one: Mapping[str, Any], search: Mapping[str, Any]) -> float | None:
    if "louder" not in one:
        return None
    short = max(0.0, 100.0 * (float(search["least_flow"]) - one["flow_share"]))
    hungry = max(0.0, 100.0 * (one["more_power"] - float(search["most_power"])))
    return one["louder"] + SHY_FLOW * short + SHY_POWER * hungry


def model(doc: Mapping[str, Any], found: list[dict[str, Any]], rng: np.random.Generator) -> tuple[Space, Process | None, dict[str, Any]]:
    base = doc["fans"][0]["design"]
    space, answer = Space(base, doc["search"]["vary"], doc["run"]["cell_mm"]), compare(doc, found)
    x, y = [], []
    for f in doc["fans"]:
        c, p = cost(answer["fans"].get(f["id"], {}), doc["search"]), space.point(f["design"])
        if c is not None and p is not None:
            x.append(p)
            y.append(c)
    # What a level is off by chance counts twice, as the first fan's is off too; the cell size adds some.
    noise = math.hypot((answer["spread"] or 0.3) * math.sqrt(2.0), 0.15)
    return space, Process(np.array(x), np.array(y), noise, rng) if len(y) >= 3 else None, answer


def usable(space: Space, points: np.ndarray, run: Mapping[str, Any]) -> list[tuple[np.ndarray, dict[str, Any]]]:
    """Those of the points that make a fan no larger than the first, in balance, whose details the flow can see."""
    changes = []
    for p in points:
        now: dict[str, Any] = {}
        for f, v in space.values(p).items():
            if v != settle(f, value_of(f, space.base), space.cell):
                now.update(shape(f, v))
        changes.append(now)
    looks = ask(do="change", base=space.base, changes=[{}, *changes], run=dict(run))["designs"]
    first, out = looks[0], []
    seen = {d["what"]: d["cells"] for d in first.get("details", [])}
    for p, look in zip(points, looks[1:]):
        if look["problem"] or any(a > b + 0.02 for a, b in zip(look["outer_mm"], first["outer_mm"])) or look["imbalance_g_mm"] > max(0.02 * look["mass_g"], 1.5 * first["imbalance_g_mm"]):
            continue
        if any(d["cells"] < LEAST_CELLS - 1e-6 and d["cells"] < seen.get(d["what"], math.inf) - 1e-6 for d in look["details"]):
            continue
        out.append((p, look["design"]))
    return out


def singles(space: Space) -> list[tuple[str, np.ndarray]]:
    """Each quantity by itself, well away from where it is."""
    start = space.snap(np.array([space.point(space.base) if space.point(space.base) is not None else np.full(len(space.fields), 0.5)]))[0]
    out = []
    for n, f in enumerate(space.fields):
        for end in ((0.1, 0.9) if f in ("wall_cut", "outlet_angle") else (0.75,) if start[n] < 0.5 else (0.25,)):
            p = start.copy()
            p[n] = end
            out.append((f, p))
    return out


def propose(doc: Mapping[str, Any], found: list[dict[str, Any]], seed: int = 1) -> dict[str, Any] | None:
    """The next fan, {name, basis, design}, or None when there is nothing left to try."""
    rng = np.random.default_rng(seed)
    space, process, answer = model(doc, found, rng)
    have = [p for f in doc["fans"] if (p := space.point(f["design"])) is not None]
    new = lambda p: all(np.abs(p - q).max() > 0.04 for q in have)                                                                     # noqa: E731
    for f, p in singles(space):
        n = space.fields.index(f)
        own = space.point(space.base)
        # A fan that changes this alone, and to the same side, has shown it already.
        if own is not None and any(np.abs(np.delete(q - own, n)).max(initial=0.0) < 0.02 and (q[n] - own[n]) * (p[n] - own[n]) > 0.01 for q in have):
            continue
        for _, design in usable(space, np.array([p]), doc["run"]):
            v = space.values(p)[f]
            if new(p):
                return {"name": f"{label(f)} {v:g}", "basis": "The search's first round: this change by itself.", "design": design}
    if process is None:
        return None
    start = space.point(space.base)
    around = process.x[np.argsort(process.at(process.x)[0])[:4]]
    points = np.concatenate([rng.random((1500, len(space.fields))), *(np.clip(a + rng.normal(0, s, (300, len(space.fields))) * (rng.random((300, len(space.fields))) < 0.5), 0, 1) for a in around for s in (0.1, 0.3))])
    if start is not None:                                        # few changes at once are easier to make and to understand
        mask = rng.random((1000, len(space.fields))) < 0.4
        points = np.concatenate([points, np.where(mask, rng.random(mask.shape), start)])
    points = space.snap(points)
    best = float(process.at(process.x)[0].min())
    mean, sigma = process.at(points)
    order = np.argsort(-improvement(mean, sigma, best))
    picked = [k for k in order[:600] if new(points[k])][:60]
    fit = usable(space, points[picked], doc["run"]) if picked else []
    if not fit:
        return None
    p, design = fit[0]
    m, s = (float(v[0]) for v in process.at(p[None]))
    number = 1 + sum(1 for f in doc["fans"] if f.get("by") == "search")
    return {"name": f"Search {number}", "basis": f"The search expected {m:+.1f} ± {s:.1f} dB against the first fan, from {len(process.y)} runs.", "design": design, "expected": [m, s]}


def effects(doc: Mapping[str, Any], found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What each quantity does by itself, after all runs so far: the fitted curve with its uncertainty, dB against the first fan."""
    space, process, _ = model(doc, found, np.random.default_rng(1))
    start = space.point(space.base)
    if process is None or start is None:
        return []
    zero, out = float(process.at(start[None])[0][0]), []
    for n, f in enumerate(space.fields):
        points = np.repeat(start[None], 13, axis=0)
        points[:, n] = np.linspace(0, 1, 13)
        mean, sigma = process.at(points)
        out.append({"field": f, "label": label(f), "unit": "mm" if f == "wall_cut" else FIELDS[f][2], "x": (space.low[n] + points[:, n] * (space.high[n] - space.low[n])).round(3).tolist(), "db": (mean - zero).round(3).tolist(),
                    "sigma": sigma.round(3).tolist(), "tried": int(sum(abs(q[n] - start[n]) > 0.02 for q in process.x))})
    return out
