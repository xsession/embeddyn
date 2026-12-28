"""The actuator identifier of Add component, as the Lab asks for it (identify/): the steps, what follows from the readings, recordings and fits.

Nothing here touches hardware by itself: a port is opened only by ``listen``, which the window calls when its button is pressed.
"""
from __future__ import annotations

import itertools
import threading
from collections import OrderedDict
from typing import Any, Callable

import numpy as np

from ..identify import fit, guided, record
from . import partkinds

FIXED = ("pole_pairs", "steps_per_turn", "cells", "encoder_cpr", "angle", "motor_angle", "motor_speed", "load_angle", "load_speed", "speed", "start")      # counted, or where it stands at first
KNOWN = ("gear_ratio", "ratio", "efficiency", "room", "hottest", "supply", "rated_current", "max_current", "rated_voltage")      # one counts or reads these; in a recording they hide behind others
RECORDS: OrderedDict[str, dict[str, Any]] = OrderedDict()
_next, _lock = itertools.count(1), threading.Lock()
LISTENER = record.Listener()
_job: dict[str, Any] = {"fit": None}
_fitting: dict[str, Any] = {}
_bases: dict[str, dict[str, Any]] = {}


def _part(ident: str) -> dict[str, Any]:
    part = partkinds._library().get(ident)
    if part is None:
        raise ValueError("this part is not in the library")
    return part


def _values(part: dict[str, Any], given: dict[str, Any] | None = None) -> dict[str, Any]:
    return {**(part.get("parameters") or {}), **{k: v for k, v in (given or {}).items() if v not in (None, "")}}


def _free(part: dict[str, Any]) -> list[str]:
    return [k for k, v in (part.get("parameters") or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool) and k not in FIXED]


def limits(name: str, value: float) -> tuple[float, float]:
    """Where to look for a value, as long as nobody says better."""
    if "efficiency" in name:
        return 0.02, 1.0
    if value > 0:
        return value / 30, value * 30
    return (value * 3, -value * 3) if value < 0 else (0.0, 0.0)                # 0: nobody knows how large it might be, so it is asked


def parts() -> list[str]:
    """The parts whose model can be fitted to a recording: each is tried once, which takes a moment after the start."""
    library = partkinds._library()
    key = tuple(sorted(library))
    if _fitting.get("key") != key:
        found = []
        for part in library.values():
            try:
                if _free(part) and partkinds._plant(part, {"values": {}}) is not None:
                    found.append(part["id"])
            except Exception:                                                 # noqa: BLE001 - one part less to choose
                continue
        _fitting.update(key=key, parts=found)
    return _fitting["parts"]


def work(kind: str, answers: dict[str, Any]) -> dict[str, Any]:
    """What follows from the readings so far; ``missing`` says in words what is missing or cannot be."""
    if kind not in guided.KINDS:
        raise ValueError(f"no kind {kind!r}")
    try:
        done = sorted(guided._numbers(kind, answers))
    except guided.IdentifyError as error:
        return {"missing": str(error), "done": []}
    try:
        base = guided.base_of(kind, answers)
        if base not in _bases:                                                # they come with embeddyn: read once, as this runs at each key pressed
            _bases[base] = dict(_part(base)["parameters"])
        return guided.work_out(kind, answers, _bases[base])
    except guided.IdentifyError as error:
        return {"missing": str(error), "done": done}


def part(ident: str) -> dict[str, Any]:
    """What can be looked for in this part, and what a recording may hold."""
    row = _part(ident)
    values = _values(row)
    plant = partkinds._plant(row, {"values": {}})
    if plant is None:
        raise ValueError("this part does not run alone, so it cannot be compared with a recording")
    ports = {p["name"]: p for p in row.get("ports") or []}
    pin = lambda name: {"name": name, "unit": (ports.get(name) or {}).get("unit", "")}                               # noqa: E731
    shown = [n for n in plant.inputs if n in ports] or list(plant.inputs)
    return {"id": ident, "name": row["name"], "inputs": [pin(n) for n in shown], "outputs": [pin(n) for n in plant.outputs if n in ports],
            "values": [{"name": n, "value": values[n], "low": limits(n, values[n])[0], "high": limits(n, values[n])[1]} for n in _free(row)]}


def _thin(values: np.ndarray, most: int = 600) -> list[float | None]:
    v = values[:: max(1, len(values) // most)]
    return [float(x) if np.isfinite(x) else None for x in v]


def keep(text: str, name: str) -> dict[str, Any]:
    """Reads a recording and keeps it for the fits."""
    if len(text) > 60_000_000:
        raise ValueError("this file is larger than 60 MB: take a shorter recording")
    columns = record.read(text)
    if len(columns) < 2:
        raise ValueError("a recording needs the time and at least one more column")
    with _lock:
        ident = f"r{next(_next)}"
        RECORDS[ident] = columns
        while len(RECORDS) > 6:
            RECORDS.popitem(last=False)
    column, factor = record.time_of(columns)
    t = columns[column] * factor if column else np.arange(len(next(iter(columns.values()))), dtype=float)
    good = t[np.isfinite(t)]
    return {"id": ident, "name": name, "rows": len(t), "columns": list(columns), "time": {"column": column, "factor": factor}, "seconds": float(good[-1] - good[0]) if len(good) else 0.0,
            "preview": {n: _thin(v) for n, v in columns.items()}}


def assign(ident: str, ident_part: str) -> dict[str, Any]:
    """Which column is which pin, as far as the names say it."""
    columns, about = _record(ident), part(ident_part)
    names = [c for c in columns if c != record.time_of(columns)[0]]
    ins = record.guess(names, about["inputs"])
    outs = record.guess([n for n in names if n not in ins.values()], about["outputs"])
    row = lambda pins, found: {p["name"]: {"column": found[p["name"]], "factor": record.unit_factor(found[p["name"]], p["unit"]), "offset": 0} for p in pins if p["name"] in found}           # noqa: E731
    return {"inputs": row(about["inputs"], ins), "outputs": row(about["outputs"], outs)}


def _record(ident: str) -> dict[str, np.ndarray]:
    if ident not in RECORDS:
        raise ValueError("this recording is no longer kept: load it again")
    return RECORDS[ident]


def _ready(body: dict[str, Any]) -> tuple[Callable[[dict[str, Any]], Any], dict[str, Any], fit.Trace, float]:
    row = _part(str(body["part"]))
    held = {k: float(v) for k, v in (body.get("held") or {}).items() if v not in (None, "")}
    number = lambda v: float(v) if v not in (None, "") else None                                                      # noqa: E731
    trace = fit.prepare(_record(str(body["record"])), dict(body["time"]), dict(body.get("inputs") or {}), dict(body.get("outputs") or {}), held, number(body.get("from")), number(body.get("to")))
    start = _values(row, body.get("values"))
    make = lambda values: partkinds._plant(row, {"values": values})                                                   # noqa: E731
    finest = float((row["template"].get("options") or {}).get("max_step") or 1e-3)
    return make, start, trace, fit.pace(make, start, trace, finest)


def _bounds(rows: dict[str, Any]) -> dict[str, tuple[float, float]]:
    return {k: (float(v[0]), float(v[1])) for k, v in rows.items()}


def choose(body: dict[str, Any]) -> dict[str, Any]:
    """The values that this recording can tell."""
    make, start, trace, step = _ready(body)
    return {"names": fit.telling(make, start, {k: limits(k, start[k]) for k in _free(_part(str(body["part"]))) if isinstance(start.get(k), (int, float)) and start[k] and k not in KNOWN}, trace, step)}


def begin(body: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        now = _job["fit"]
        if now and now.state in ("", "working"):
            raise ValueError("a fit is running: stop it first")
        make, start, trace, step = _ready(body)
        job = fit.Fit(make, start, _bounds(body["free"]), trace, step, float(body.get("share") or 0.7))
        _job["fit"] = job
    threading.Thread(target=job.work, daemon=True).start()
    return job.now()


def now() -> dict[str, Any]:
    return _job["fit"].now() if _job["fit"] else {"state": "", "said": "", "result": None}


def stop() -> dict[str, Any]:
    if _job["fit"]:
        _job["fit"].ends.set()
    return now()


def ports() -> list[dict[str, Any]]:
    """The serial ports of this computer. Looking opens none."""
    from ..hil import found
    return [{"port": p["port"], "name": p["name"], "note": p["note"], "usable": (p["note"] or "").find("protocol of its own") < 0} for p in found.serial_ports()]


def listen(body: dict[str, Any]) -> dict[str, Any]:
    LISTENER.start(str(body["port"]), int(body.get("baud") or 250000), float(body.get("seconds") or 20), "g" if body.get("go") else "")
    return LISTENER.now()
