"""A load case: what a run put on the machine, in the form that a field solver takes.

A run has every sample; a study of heat, stress or flow wants a few numbers for each stretch of time and to know which body
they act on. A **mapping** says that::

    window: 1.0                      # seconds of one row; left out: the whole time is one row
    span: [0, 300]                   # left out: the whole run
    design: voron.sc                 # the model it is for; its contents go into the hash
    loads:
    - {signal: wiring.hotend_heat, statistic: energy, target: {body: heater_block}, quantity: power_w}
    - {signal: motor.current, statistic: square, target: {body: winding}, quantity: loss_w, scale: 0.8}      # R
    - {signal: protocol.tube_power, statistic: pulses, quantity: electron_power_w}

The end of a signal's name is enough while it is the only one. Between two samples a signal is a straight line, and every
statistic is worked out of that line exactly, so the windows of any length add up to the same energy.

Each is multiplied with ``scale``. ``energy`` is the integral (J of W), ``square`` that of the square (with the resistance as
scale: the heat of a current), ``mean``, ``rms``,
``min``, ``max`` are what they say. ``pulses`` are the times in which the signal is on: start, seconds, mean and energy each.

Written are ``<name>.json`` and, with the rows, ``<name>.csv``. The hash is made of the numbers, the mapping and the design,
not of the run's name or date: the same loads have the same hash, and a study that was solved need not be solved again.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np

SCHEMA = "embeddyn/loadcase/1"
STATISTICS = ("energy", "square", "mean", "rms", "min", "max", "pulses")
MAX_WINDOWS = 1_000_000
ON = 0.5                             # of its largest value: from there on a pulse is on


class LoadCaseError(ValueError):
    pass


# -- runs --------------------------------------------------------------------------------------------------------------------
def read_run(run: str | Path) -> dict[str, Any]:
    """A run of the Lab by its id, its name or ``latest``, or a telemetry file: {id, names, units, rows}, the time first in each row."""
    path = Path(run).expanduser()
    if path.is_file() and path.suffix in (".csv", ".jsonl", ".parquet"):
        from .storage.telemetry import read_telemetry_rows
        found = read_telemetry_rows(path)
        if not found:
            raise LoadCaseError(f"{path.name} is empty")
        time = next((k for k in ("time", "time_seconds") if k in found[0]), None)
        if time is None:
            raise LoadCaseError(f"{path.name} has no column time")
        names = [k for k in found[0] if k != time]
        return {"id": path.stem, "names": names, "units": {}, "rows": np.array([[r[time], *(r.get(n, math.nan) for n in names)] for r in found], dtype=float)}
    from .gui.runs import RunHistory
    history = RunHistory()
    kept = history.listing()["runs"]                                         # the newest first
    return kept_run(history, next((r["id"] for r in kept if run == "latest" or run in (r["id"], r["name"])), str(run)))


def kept_run(history: Any, run: str) -> dict[str, Any]:
    """A run of a history (gui/runs.py) by its id."""
    record = history.get(run)
    return {"id": record["id"], "names": record["names"], "units": record["units"], "rows": history.rows(run), "title": record.get("title") or ""}


def _signal(names: list[str], wanted: str) -> str:
    if wanted in names:
        return wanted
    ends = [n for n in names if n.endswith(wanted) and n[-len(wanted) - 1] in "._"]
    if len(ends) == 1:
        return ends[0]
    raise LoadCaseError(f"the run has no signal {wanted}" if not ends else f"{wanted} can be {', '.join(ends[:6])}: write more of its name")


# -- numbers -----------------------------------------------------------------------------------------------------------------
def _line(t: np.ndarray, v: np.ndarray, start: float, end: float, name: str) -> tuple[np.ndarray, np.ndarray]:
    """The signal's samples in the span. A part of the span without samples is an error, not a load of nothing."""
    good = np.isfinite(v)
    step = float(np.median(np.diff(t))) if len(t) > 1 else 0.0
    t, v = t[good], v[good]
    slack = 2.5 * step + 1e-9
    if len(t) < 2 or t[0] > start + slack or t[-1] < end - slack:
        raise LoadCaseError(f"{name} has no values for all of {start:g} to {end:g} s")
    inside = (t >= start - slack) & (t <= end + slack)
    if len(t[inside]) > 1 and float(np.max(np.diff(t[inside]))) > slack:
        raise LoadCaseError(f"{name} has a gap between {start:g} and {end:g} s")
    return t, v


def _windows(t: np.ndarray, v: np.ndarray, edges: np.ndarray, statistic: str) -> np.ndarray:
    at = np.union1d(t[(t > edges[0]) & (t < edges[-1])], edges)
    y = np.interp(at, t, v)
    first = np.searchsorted(at, edges)
    if statistic in ("min", "max"):
        pick = np.minimum if statistic == "min" else np.maximum
        return pick(pick.reduceat(y, first[:-1]), y[first[1:]])              # the edge belongs to both its windows
    a, b, dt = y[:-1], y[1:], np.diff(at)
    piece = dt * (a * a + a * b + b * b) / 3 if statistic in ("square", "rms") else dt * (a + b) / 2
    whole = np.add.reduceat(piece, first[:-1])
    if statistic in ("energy", "square"):
        return whole
    mean = whole / np.diff(edges)
    return np.sqrt(mean) if statistic == "rms" else mean


def pulses(t: np.ndarray, v: np.ndarray, start: float, end: float) -> list[dict[str, float]]:
    """The times in which a signal is on. Its power is that of the plateau and its time what gives its energy with it: a
    flank that takes one step of the run is then not lost."""
    keep = (t >= start) & (t <= end)
    t, v = t[keep], v[keep]
    top = float(np.max(np.abs(v))) if len(v) else 0.0
    if top <= 0:
        return []
    on = np.abs(v) >= ON * top
    turns = np.flatnonzero(np.diff(on.astype(int)))
    begins = [0, *(turns + 1)] if on[0] else list(turns + 1)
    out = []
    for first, last in zip(begins[::2], [*(begins[1::2]), len(t)]):          # last: the first sample that is off again
        low, high = max(first - 1, 0), min(last, len(t) - 1)
        energy = float(np.sum(np.diff(t[low:high + 1]) * (v[low:high] + v[low + 1:high + 1]) / 2))
        mean = float(np.median(v[first:last]))
        seconds = energy / mean if mean else 0.0
        if seconds > 0:
            out.append({"start_s": float(t[first]), "seconds": seconds, "mean": mean, "energy": energy})
    return out


def _edges(t: np.ndarray, mapping: Mapping[str, Any]) -> np.ndarray:
    start, end = mapping.get("span") or (float(t[0]), float(t[-1]))
    start, end = float(start), float(end)
    if not (math.isfinite(start) and math.isfinite(end) and end > start):
        raise LoadCaseError("the span ends after it starts")
    window = mapping.get("window")
    if window is None:
        return np.array([start, end])
    window = float(window)
    if not window > 0:
        raise LoadCaseError("a window is longer than 0 s")
    count = math.ceil((end - start) / window - 1e-9)
    if count > MAX_WINDOWS:
        raise LoadCaseError(f"{count} windows are too many: at most {MAX_WINDOWS}")
    return np.append(start + window * np.arange(count), end)


# -- the case ----------------------------------------------------------------------------------------------------------------
def _round(value: Any) -> Any:
    """Twelve digits: the last bits of a sum depend on the computer."""
    if isinstance(value, float):
        return float(f"{value:.12g}") + 0.0
    if isinstance(value, dict):
        return {k: _round(v) for k, v in value.items()}
    return [_round(v) for v in value] if isinstance(value, (list, tuple)) else value


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(_round(value), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def make(run: Mapping[str, Any], mapping: Mapping[str, Any], design: Path | None = None) -> dict[str, Any]:
    """The load case of a run (:func:`read_run`): loads, their totals, the rows of the windows, the hash."""
    unknown = set(mapping) - {"window", "span", "design", "loads"}
    if unknown:
        raise LoadCaseError(f"the mapping has no {', '.join(sorted(unknown))}: it has window, span, design, loads")
    if not mapping.get("loads"):
        raise LoadCaseError("the mapping names no loads")
    names, rows = list(run["names"]), np.asarray(run["rows"], dtype=float)
    if len(rows) < 2:
        raise LoadCaseError("this run has no samples")
    t = rows[:, 0]
    edges = _edges(t, mapping)
    loads, columns = [], {}
    for number, load in enumerate(mapping["loads"], 1):
        unknown = set(load) - {"signal", "statistic", "target", "quantity", "scale", "name"}
        if unknown:
            raise LoadCaseError(f"load {number} has no {', '.join(sorted(unknown))}")
        statistic = str(load.get("statistic") or "energy")
        if statistic not in STATISTICS:
            raise LoadCaseError(f"load {number}: no statistic {statistic}: {', '.join(STATISTICS)}")
        signal = _signal(names, str(load.get("signal") or ""))
        scale = float(load.get("scale", 1))
        time, value = _line(t, rows[:, 1 + names.index(signal)], edges[0], edges[-1], signal)
        row = {"signal": signal, "statistic": statistic, "unit": str(run.get("units", {}).get(signal, "")), "scale": scale,
               "target": dict(load.get("target") or {}), "quantity": str(load.get("quantity") or "")}
        if statistic == "pulses":
            row["pulses"] = pulses(time, value * scale, edges[0], edges[-1])
            row["total"] = float(sum(p["energy"] for p in row["pulses"]))
        else:
            column = str(load.get("name") or f"{str(load['signal']).split('.')[-1]}_{statistic}")
            if column in columns:
                raise LoadCaseError(f"two loads are named {column}: give one a name")
            if scale < 0 and statistic in ("min", "max", "rms"):
                raise LoadCaseError(f"load {number}: {statistic} takes a scale above 0")
            columns[column] = _windows(time, value, edges, statistic) * scale
            row["column"] = column
            row["total"] = float(np.sum(columns[column])) if statistic in ("energy", "square") else float((_windows(time, value, edges[[0, -1]], statistic) * scale)[0])
        loads.append(row)
    table = {"start_s": edges[:-1], "end_s": edges[1:], **columns}
    geometry = hashlib.sha256(design.read_bytes()).hexdigest() if design is not None else ""
    case = {"schema": SCHEMA, "run": str(run.get("id") or ""), "title": str(run.get("title") or ""), "design": design.name if design is not None else str(mapping.get("design") or ""),
            "design_hash": geometry, "span_s": [float(edges[0]), float(edges[-1])], "window_s": mapping.get("window"), "loads": loads, "table": table}
    # the full names say in which project a part stands, not what acts on it
    acts = [{k: v for k, v in row.items() if k != "signal"} | {"of": str(given["signal"])} for row, given in zip(loads, mapping["loads"])]
    case["hash"] = digest([SCHEMA, case["design"], geometry, acts, {k: v.tolist() for k, v in table.items()} if columns else case["span_s"]])
    return case


def write(case: Mapping[str, Any], path: Path) -> Path:
    """``path`` is the .json; the rows go beside it as .csv."""
    path = path.with_suffix(".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    table = {k: np.asarray(v).tolist() for k, v in case["table"].items()}
    with path.with_suffix(".csv").open("w", newline="", encoding="utf-8") as out:
        sheet = csv.writer(out)
        sheet.writerow(table)
        sheet.writerows([repr(v) for v in row] for row in zip(*table.values()))
    path.write_text(json.dumps({**{k: v for k, v in case.items() if k != "table"}, "table": path.with_suffix(".csv").name}, indent=1) + "\n", encoding="utf-8")
    return path


def read(path: Path) -> dict[str, Any]:
    case = json.loads(Path(path).read_text(encoding="utf-8"))
    if case.get("schema") != SCHEMA:
        raise LoadCaseError(f"{Path(path).name} is no load case")
    with (Path(path).parent / case["table"]).open(newline="", encoding="utf-8") as file:
        head, *rows = csv.reader(file)
    return {**case, "table": {name: np.array([float(r[k]) for r in rows]) for k, name in enumerate(head)}}
