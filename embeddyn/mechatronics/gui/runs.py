"""The Lab's run history: every run is kept, and two of them can be compared.

A run is two files in ``runs`` of the Lab's data folder (``EMBEDDYN_RUNS_DIR``; ``off`` keeps nothing): ``<id>.json`` with the
project as it was, the versions, the hashes of the files it used, the settings and the metrics, and ``<id>.npz`` with every
sample. The newest ones are kept; a run with a name, and the reference of a project, stay until they are deleted.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np

KEEP = 200                                                # runs without a name
SPACE = 1024 ** 3                                         # bytes that these may take
LARGEST = 128 * 1024 ** 2                                 # a file larger than this is known by size and time, not by its hash
POINTS = 1200                                             # of a curve in a comparison
ROWS = 50_000                                             # that the page gets of one run
SAME = 1e-9
NAME = re.compile(r"[0-9a-f]{6,32}")


def folder() -> Path | None:
    configured = os.environ.get("EMBEDDYN_RUNS_DIR")
    if configured:
        return None if configured.lower() == "off" else Path(configured).expanduser()
    from ...services import data_dir
    return data_dir() / "runs"


def _project(graph: dict[str, Any]) -> dict[str, Any]:
    """The project without where its parts are drawn."""
    from .document import raw_from_graph
    raw = json.loads(json.dumps(raw_from_graph(graph), default=str))
    (raw.get("metadata") or {}).pop("gui", None)
    return raw


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str) and 0 < len(value) < 1024 and "\n" not in value and "\0" not in value:
        yield value


def whereabouts(graph: dict[str, Any]) -> dict[str, Any]:
    """The machine tree as it was: the subsystem of each part, and the parts at each signal, the one that makes it first."""
    from .systemparts import places
    makes: dict[str, list[str]] = {}
    takes: dict[str, list[str]] = {}
    for node in graph.get("nodes") or []:
        for port in node.get("ports") or []:
            if port.get("signal"):
                into = makes if port.get("direction") == "out" else takes
                into.setdefault(str(port["signal"]), []).append(node["id"])
    return {"places": places(graph), "seen": {name: list(dict.fromkeys([*makes.get(name, []), *takes.get(name, [])])) for name in {**makes, **takes}}}


class Where:
    """In which subsystems something of a run is: the later run says it, the earlier one what is only there."""

    def __init__(self, *records: dict[str, Any]) -> None:
        self.known = any("seen" in r for r in records)                 # runs kept by an older Lab do not say
        self.places: dict[str, str] = {}
        self.seen: dict[str, list[str]] = {}
        self.metrics: dict[str, Any] = {}
        self.parts: set[str] = set()
        for record in records:
            project = record.get("project") or {}
            self.places.update(record.get("places") or {})
            self.seen.update(record.get("seen") or {})
            self.metrics.update(project.get("metrics") or {})
            self.parts |= {*(project.get("instances") or {}), *(project.get("simulators") or {})}

    def signal(self, name: str) -> list[str] | None:
        """The first one is where it is made. None: nobody knows."""
        return list(dict.fromkeys(self.places.get(p, "") for p in self.seen.get(name, []))) if self.known else None

    def metric(self, name: str) -> list[str] | None:
        spec = self.metrics.get(name)
        return self.signal(str(spec.get("signal"))) if isinstance(spec, dict) else None

    def change(self, what: str) -> list[str] | None:
        """None: it concerns everything (the step), or cannot be told."""
        section, _, rest = what.partition(".")
        names = {"instances": self.parts, "simulators": self.parts, "signals": self.seen, "metrics": self.metrics}.get(section)
        name = max((n for n in names or () if rest == n or rest.startswith(f"{n}.")), key=len, default=None)
        if name is None or not self.known:
            return None
        return [self.places.get(name, "")] if names is self.parts else self.signal(name) if section == "signals" else self.metric(name)


def used_files(project: dict[str, Any], root: str | Path) -> dict[str, str]:
    """The files that a project names (firmware, netlists, models): {name in the project: hash}."""
    out: dict[str, str] = {}
    for text in _strings({k: project.get(k) for k in ("simulators", "instances", "assets")}):
        if text in out:
            continue
        try:
            path = Path(root or ".") / text
            if not path.is_file():
                continue
            size = path.stat().st_size
            out[text] = (hashlib.sha256(path.read_bytes()).hexdigest() if size <= LARGEST else f"{size} bytes, {path.stat().st_mtime_ns}")
        except OSError:
            continue
    return out


def versions() -> dict[str, str]:
    from ...services import ServiceError, version
    try:
        own = version()
    except (ServiceError, OSError):
        own = "unknown"
    out = {"embeddyn": own, "python": platform.python_version()}
    renode = Path(os.environ.get("RENODE_BIN") or "")
    if renode.name and renode.is_file():
        out["renode"] = f"{renode} ({datetime.fromtimestamp(renode.stat().st_mtime).isoformat(timespec='seconds')})"
    return out


class RunHistory:
    def __init__(self, place: Path | None = None) -> None:
        self.place = place if place is not None else folder()
        self._lock = threading.Lock()

    # keeping ------------------------------------------------------------------------------------------------------
    def begin(self, session: Any) -> dict[str, Any]:
        """What is known at the start; files may change while the run goes on."""
        project = _project(session.graph)
        text = json.dumps(project, sort_keys=True)
        return {"id": session.id, "started": datetime.now(timezone.utc).isoformat(timespec="microseconds"), "project": project,
                "project_hash": hashlib.sha256(text.encode()).hexdigest()[:16], "title": session.graph.get("name") or "untitled",
                "path": session.graph.get("path") or "", "files": used_files(project, session.graph.get("root") or "."),
                "versions": versions(), "mock": session.mock, "controls": dict(session.forced), **whereabouts(session.graph)}

    def keep(self, session: Any, begun: dict[str, Any]) -> None:
        if self.place is None or not (session.rows or session.error):
            return
        rows = np.array(session.rows, dtype=float) if session.rows else np.zeros((0, 1 + len(session.names)))
        signals = begun["project"].get("signals") or {}
        record = {**begun, "status": session.status, "error": session.error, "metrics": session.metrics, "names": session.names,
                  "units": {k: str(v or "") for k, v in session.units.items() if k in session.names},
                  "steps": [n for n in session.names if str((signals.get(n) or {}).get("kind", "")) == "discrete"],
                  "rows": len(rows), "seconds": float(rows[-1, 0]) if len(rows) else 0.0,
                  "wall_seconds": round(session.wall_seconds, 3), "moved": session.forced != begun["controls"],
                  "injected": bool(getattr(session, "_injection_count", 0)), "name": "", "note": "", "reference": False}
        with self._lock:
            self.place.mkdir(parents=True, exist_ok=True)
            data = self.place / f"{session.id}.npz"
            part = self.place / f"{session.id}.part.npz"
            np.savez_compressed(part, rows=rows)
            part.replace(data)
            self._write(record)
            self._tidy()

    def keep_measured(self, graph: dict[str, Any], measured: dict[str, Any]) -> str:
        """A measurement of the real thing (testbench.py) as a run of the open project, so that it can be compared."""
        if self.place is None:
            raise ValueError("the run history is switched off (EMBEDDYN_RUNS_DIR=off)")
        rows = np.asarray(measured["rows"], dtype=float)
        if not len(rows):
            raise ValueError("this measurement has no samples in this time")
        project, run = _project(graph), uuid.uuid4().hex[:12]
        record = {"id": run, "started": datetime.now(timezone.utc).isoformat(timespec="microseconds"), "project": project,
                  "project_hash": hashlib.sha256(json.dumps(project, sort_keys=True).encode()).hexdigest()[:16],
                  "title": graph.get("name") or "untitled", "path": graph.get("path") or "",
                  "files": used_files(project, graph.get("root") or "."), "versions": versions(), "mock": False, "controls": {},
                  "status": "measured", "error": measured.get("error") or "", "metrics": measured.get("metrics") or {},
                  "names": measured["names"], "units": measured["units"], "steps": [], "rows": len(rows),
                  "seconds": float(rows[-1, 0]), "wall_seconds": 0.0, "moved": False, "injected": False,
                  "measured": measured.get("source") or "file", "name": str(measured.get("title") or "Measurement")[:500],
                  "note": str(measured.get("note") or "")[:500], "reference": False, **whereabouts(graph)}
        with self._lock:
            self.place.mkdir(parents=True, exist_ok=True)
            part = self.place / f"{run}.part.npz"
            np.savez_compressed(part, rows=rows)
            part.replace(self.place / f"{run}.npz")
            self._write(record)
        return run

    def _write(self, record: dict[str, Any]) -> None:
        path = self.place / f"{record['id']}.json"
        part = path.with_suffix(".part")
        part.write_text(json.dumps(record, default=str), encoding="utf-8")
        part.replace(path)

    def _tidy(self) -> None:
        """The oldest runs without a name go when there are too many, or when they take too much space."""
        space = 0
        plain = [r for r in self._all() if not r.get("name") and not r.get("reference")]
        for number, record in enumerate(plain):
            data = self.place / f"{record['id']}.npz"
            space += data.stat().st_size if data.exists() else 0
            if number and (number >= KEEP or space > SPACE):
                self._remove(record["id"])

    def _remove(self, run: str) -> None:
        for suffix in (".json", ".npz"):
            (self.place / f"{run}{suffix}").unlink(missing_ok=True)

    # reading ------------------------------------------------------------------------------------------------------
    def _all(self) -> list[dict[str, Any]]:
        """Every record, the newest first."""
        found = []
        for path in self.place.glob("*.json") if self.place and self.place.is_dir() else ():
            if NAME.fullmatch(path.stem):
                try:
                    found.append(json.loads(path.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue                              # half written, or gone meanwhile
        return sorted(found, key=lambda r: r.get("started", ""), reverse=True)

    def get(self, run: str) -> dict[str, Any]:
        path = self.place / f"{run}.json" if self.place and NAME.fullmatch(run or "") else None
        if path is None or not path.is_file():
            raise LookupError("this run is no longer kept")
        return json.loads(path.read_text(encoding="utf-8"))

    def rows(self, run: str) -> np.ndarray:
        self.get(run)
        with np.load(self.place / f"{run}.npz", allow_pickle=False) as data:
            return data["rows"]

    def listing(self) -> dict[str, Any]:
        brief = ("id", "started", "title", "path", "project_hash", "status", "error", "rows", "seconds", "wall_seconds", "metrics", "mock",
                 "moved", "injected", "measured", "name", "note", "reference")
        return {"runs": [{k: r.get(k) for k in brief} for r in self._all()], "folder": str(self.place or ""), "keep": KEEP}

    def table(self, run: str) -> dict[str, Any]:
        """A run for the instruments of the page; of a long one every n-th row."""
        record, rows = self.get(run), self.rows(run)
        every = max(1, -(-len(rows) // ROWS))
        return {"id": run, "names": record["names"], "units": record["units"], "metrics": record["metrics"], "every": every,
                "rows": [[None if v != v else v for v in row] for row in rows[::every].tolist()]}

    def csv(self, run: str) -> str:
        record = self.get(run)
        lines = [",".join(["time", *record["names"]])]
        lines += [",".join("" if v != v else repr(v) for v in row) for row in self.rows(run).tolist()]
        return "\n".join(lines) + "\n"

    def evaluate(self, run: str, specs: dict[str, Any]) -> dict[str, Any]:
        """Metrics worked out afterwards from the samples that were kept."""
        return worked_out(self.get(run), self.rows(run), specs)

    # changing -----------------------------------------------------------------------------------------------------
    def change(self, run: str, **values: Any) -> dict[str, Any]:
        """Name, note, or whether it is the reference of its project."""
        with self._lock:
            record = self.get(run)
            for key in ("name", "note"):
                if key in values:
                    record[key] = str(values[key] or "").strip()[:500]
            if "reference" in values:
                record["reference"] = bool(values["reference"])
                for other in self._all() if record["reference"] else ():
                    if other["id"] != run and other.get("reference") and same_project(other, record):
                        self._write({**other, "reference": False})
            self._write(record)
        return self.listing()

    def delete(self, run: str) -> dict[str, Any]:
        with self._lock:
            self.get(run)
            self._remove(run)
        return self.listing()

    # comparing ----------------------------------------------------------------------------------------------------
    def compare(self, first: str, second: str, specs: dict[str, Any] | None = None) -> dict[str, Any]:
        """With `specs`, the metrics as the project has them now, these are worked out for both in the same way."""
        a, b = self.get(first), self.get(second)
        ra, rb = self.rows(first), self.rows(second)
        ma, mb = ({**(r.get("metrics") or {}), **{f"{n}.{k}": v for n, found in worked_out(r, rows, specs or {}).items() for k, v in found.get("figures", {}).items()}}
                  for r, rows in ((a, ra), (b, rb)))
        steps, where = set(a["steps"]) | set(b["steps"]), Where(a, b)
        where.metrics.update(specs or {})
        signals = []
        for name in (n for n in a["names"] if n in b["names"]):
            found = difference(ra[:, 0], ra[:, 1 + a["names"].index(name)], rb[:, 0], rb[:, 1 + b["names"].index(name)], name in steps)
            signals.append({"name": name, "unit": b["units"].get(name, ""), "where": where.signal(name), **found})
        signals.sort(key=lambda s: (-(s["share"] if s["share"] is not None else -1), s["name"]))
        return {"a": first, "b": second, "signals": signals,
                "metrics": [{**m, "where": where.metric(m["name"].rpartition(".")[0])} for m in metrics(ma, mb)],
                "only_a": [n for n in a["names"] if n not in b["names"]], "only_b": [n for n in b["names"] if n not in a["names"]],
                "project": [{**c, "where": where.change(c["what"])} for c in changes(a["project"], b["project"])[:300]], "files": changes(a["files"], b["files"]),
                "versions": changes(a["versions"], b["versions"]), "settings": changes(*({**{k: r.get(k) for k in ("mock", "status", "seconds")}, "sliders and switches": r["controls"]} for r in (a, b))),
                "notes": [f"{which}: {text}" for which, r in (("first run", a), ("second run", b)) for key, text in (
                    ("moved", "a slider or switch was moved while it ran"), ("injected", "messages were sent into it by hand"), ("measured", "measured on the real thing")) if r.get(key)]}

    def curves(self, first: str, second: str, signal: str) -> dict[str, Any]:
        out = {}
        for key, run in (("a", first), ("b", second)):
            record, rows = self.get(run), self.rows(run)
            out[key] = thin(rows[:, 0], rows[:, 1 + record["names"].index(signal)]) if signal in record["names"] else {"t": [], "v": []}
            out["steps"] = signal in record["steps"]
            out["unit"] = record["units"].get(signal, "")
        return out


def worked_out(record: dict[str, Any], rows: np.ndarray, specs: dict[str, Any]) -> dict[str, dict[str, Any]]:
    from ..metrics import evaluate
    if not specs:
        return {}
    wanted = {str(s.get(k)) for s in specs.values() if isinstance(s, dict) for k in ("signal", "target")}
    some = [(n, 1 + k) for k, n in enumerate(record["names"]) if n in wanted]
    return evaluate([{"time": row[0], **{n: None if row[k] != row[k] else row[k] for n, k in some}} for row in rows.tolist()], specs)


def same_project(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return (a["path"] == b["path"]) if a.get("path") or b.get("path") else a.get("title") == b.get("title")


def flat(value: Any, at: str = "") -> dict[str, Any]:
    """{"instances.motor.spec.r": 2.0}: every value with the way to it."""
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else None
    if items is None or not value:
        return {at: value}
    out: dict[str, Any] = {}
    for key, item in items:
        out.update(flat(item, f"{at}.{key}" if at else str(key)))
    return out


def changes(a: Any, b: Any) -> list[dict[str, Any]]:
    one, two = flat(a or {}), flat(b or {})
    return [{"what": key, "a": one.get(key), "b": two.get(key), "in": "both" if key in one and key in two else "a" if key in one else "b"}
            for key in dict.fromkeys([*one, *two]) if key and (key not in one or key not in two or one[key] != two[key])]


def metrics(a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for key in dict.fromkeys([*a, *b]):
        one, two = a.get(key), b.get(key)
        numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (one, two))
        out.append({"name": key, "a": one, "b": two, "change": two - one if numbers else None,
                    "percent": 100 * (two - one) / abs(one) if numbers and one else None})
    return out


def difference(ta: np.ndarray, va: np.ndarray, tb: np.ndarray, vb: np.ndarray, steps: bool = False) -> dict[str, Any]:
    """How far two curves are apart where both have values: at most (and when), on average, when they first part by 1 % of
    their range, and the largest difference as a share of that range. The second one is read at the times of the first."""
    nothing = {"max": None, "at": None, "rms": None, "first": None, "share": None, "same": None}
    good_a, good_b = np.isfinite(va), np.isfinite(vb)
    ta, va, tb, vb = ta[good_a], va[good_a], tb[good_b], vb[good_b]
    if not len(ta) or not len(tb):
        return nothing
    slack = 1e-9 * max(1.0, abs(float(ta[-1])))
    inside = (ta >= tb[0] - slack) & (ta <= tb[-1] + slack)
    t, one = ta[inside], va[inside]
    if not len(t):
        return nothing
    if steps:
        two = vb[np.clip(np.searchsorted(tb, t + slack, side="right") - 1, 0, None)]
    else:
        two = np.interp(t, tb, vb)
    apart = np.abs(one - two)
    size = max(float(np.max(np.abs(one))), float(np.max(np.abs(two))))
    span = max(float(np.ptp(one)), float(np.ptp(two)))
    if span <= SAME * size:                               # two levels that stay as they are
        span = size
    worst = int(np.argmax(apart))
    most = float(apart[worst])
    same = most <= SAME * max(size, 1e-300)
    beyond = np.flatnonzero(apart > 0.01 * span)
    return {"max": most, "at": float(t[worst]), "rms": float(np.sqrt(np.mean(apart ** 2))), "same": same,
            "first": float(t[beyond[0]]) if len(beyond) and not same else None, "share": 0.0 if same else most / span if span else 0.0}


def thin(t: np.ndarray, v: np.ndarray, points: int = POINTS) -> dict[str, list]:
    """At most ``points`` samples; the least and the greatest of every piece stay."""
    good = np.isfinite(v)
    t, v = t[good], v[good]
    if len(t) > points:
        picked: set[int] = {0, len(t) - 1}
        for piece in np.array_split(np.arange(len(t)), points // 2 - 1):
            picked |= {int(piece[np.argmin(v[piece])]), int(piece[np.argmax(v[piece])])}
        at = np.array(sorted(picked))
        t, v = t[at], v[at]
    return {"t": t.tolist(), "v": v.tolist()}
