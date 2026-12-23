"""What the Monitor plots: the telemetry of a session, read from the store (embeddyn/local/store.py) in the pieces a plot
needs. Points are followed by their row id, so a page asks only for what is new; a long record comes thinned, with the
smallest and the largest value of every piece; measurements and triggers use every point.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterator, Sequence

import numpy as np

# a number that a page can draw: no text, and no infinity (JSON has none)
NUMBER = "value_num IS NOT NULL AND ABS(value_num) <= 1.7e308"
ONE = f"FROM telemetry WHERE session_id = ? AND channel = ? AND {NUMBER}"


def _newest(db) -> int:
    return int(db.execute("SELECT COALESCE(MAX(id), 0) FROM telemetry").fetchone()[0])


def channels(store, session: str) -> dict[str, Any]:
    """The channels up to row ``last``: with it, ``view`` and ``newer`` go on without a gap and without a point twice."""
    with store.connect() as db:
        last = _newest(db)
        rows = db.execute("SELECT channel, COUNT(*) AS n, MIN(ts) AS first, MAX(ts) AS last FROM telemetry "
                          "WHERE session_id = ? AND id <= ? GROUP BY channel ORDER BY channel", (session, last)).fetchall()
        found = []
        for row in rows:
            newest = db.execute("SELECT value_num, value_text, kind FROM telemetry WHERE session_id = ? AND channel = ? "
                                "AND id <= ? ORDER BY ts DESC, id DESC LIMIT 1", (session, row["channel"], last)).fetchone()
            text = newest["value_num"] is None
            found.append({"channel": row["channel"], "kind": newest["kind"], "points": row["n"], "first": row["first"],
                          "last": row["last"], "value": newest["value_text"] if text else newest["value_num"], "text": text})
    return {"last": last, "channels": found}


def newer(store, session: str, after: int, limit: int = 20000) -> dict[str, Any]:
    """The points that came after row ``after``; ``more`` says that there are others behind the limit."""
    with store.connect() as db:
        last = _newest(db)
        # the + keeps SQLite on the row ids: only the new rows are read, however long the record is
        rows = db.execute(f"SELECT id, ts, channel, value_num, kind FROM telemetry WHERE id > ? AND id <= ? "
                          f"AND +session_id = ? AND {NUMBER} ORDER BY id LIMIT ?", (after, last, session, limit)).fetchall()
    found: dict[str, dict[str, Any]] = defaultdict(lambda: {"t": [], "v": []})
    for row in rows:
        one = found[row["channel"]]
        one["t"].append(row["ts"])
        one["v"].append(row["value_num"])
        one["kind"] = row["kind"]
    more = len(rows) == limit
    return {"last": rows[-1]["id"] if more else last, "more": more, "traces": dict(found)}


def view(store, session: str, names: Sequence[str], since: float, until: float, pieces: int = 2000,
         upto: int | None = None) -> dict[str, Any]:
    """The channels between two times (only rows up to ``upto``), with the point before and the point after, so that a line reaches the edges."""
    if not until > since:
        raise ValueError("the end of the view must be after its start")
    found = {}
    with store.connect() as db:
        last = _newest(db) if upto is None else upto
        for name in names:
            who, inside = (session, name), (session, name, since, until, last)
            count = db.execute(f"SELECT COUNT(*) {ONE} AND ts >= ? AND ts <= ? AND id <= ?", inside).fetchone()[0]
            if count <= 2 * pieces:
                rows = db.execute(f"SELECT ts, value_num {ONE} AND ts >= ? AND ts <= ? AND id <= ? ORDER BY ts, id", inside).fetchall()
            else:
                # SQLite gives the time of the row that has the smallest (or largest) value of the group
                width, rows = (until - since) / pieces, set()
                for extreme in ("MIN", "MAX"):
                    rows |= {tuple(r) for r in db.execute(
                        f"SELECT ts, {extreme}(value_num) {ONE} AND ts >= ? AND ts <= ? AND id <= ? "
                        "GROUP BY CAST((ts - ?) / ? AS INTEGER)", (*inside, since, width))}
                rows = sorted(rows)
            before = db.execute(f"SELECT ts, value_num {ONE} AND ts < ? AND id <= ? ORDER BY ts DESC, id DESC LIMIT 1", (*who, since, last)).fetchall()
            behind = db.execute(f"SELECT ts, value_num {ONE} AND ts > ? AND id <= ? ORDER BY ts, id LIMIT 1", (*who, until, last)).fetchall()
            rows = [*before, *rows, *behind]
            found[name] = {"t": [r[0] for r in rows], "v": [r[1] for r in rows], "points": count, "thinned": count > 2 * pieces}
    return {"last": last, "since": since, "until": until, "traces": found}


def measure(store, session: str, names: Sequence[str], since: float, until: float) -> dict[str, Any]:
    """Every point between the two times counts the same. ``a`` and ``b`` are the values that hold at the two times."""
    since, until = min(since, until), max(since, until)
    found = {}
    with store.connect() as db:
        for name in names:
            row = db.execute("SELECT COUNT(*) AS n, MIN(value_num) AS low, MAX(value_num) AS high, AVG(value_num) AS mean, "
                             f"AVG(value_num * value_num) AS square, MIN(ts) AS first, MAX(ts) AS last {ONE} AND ts >= ? AND ts <= ?",
                             (session, name, since, until)).fetchone()
            held = [db.execute(f"SELECT value_num {ONE} AND ts <= ? ORDER BY ts DESC, id DESC LIMIT 1", (session, name, t)).fetchone()
                    for t in (since, until)]
            span = (row["last"] - row["first"]) if row["n"] > 1 else 0
            square = row["square"]
            found[name] = {"points": row["n"], "min": row["low"], "max": row["high"], "mean": row["mean"],
                           "rms": None if square is None or not np.isfinite(square) else float(square) ** 0.5,
                           "rate": (row["n"] - 1) / span if span > 0 else None,
                           "a": held[0][0] if held[0] else None, "b": held[1][0] if held[1] else None}
    return {"since": since, "until": until, "channels": found}


def crossings(t: np.ndarray, v: np.ndarray, level: float, slope: str, hysteresis: float = 0.0,
              steps: bool = False) -> np.ndarray:
    """When ``v`` passes ``level``, on a straight line between the two points; with ``steps`` (a logic signal) at the point
    that brings the new level. After a crossing the signal must first go
    ``hysteresis`` beyond the level on the other side before the next one counts."""
    if slope == "either":
        return np.sort(np.concatenate([crossings(t, v, level, way, hysteresis, steps) for way in ("rising", "falling")]))
    if slope == "falling":
        v, level = -v, -level
    elif slope != "rising":
        raise ValueError(f"unknown slope {slope!r}: rising, falling or either")
    side = np.where(v >= level, 1, np.where(v < level - hysteresis, -1, 0))
    clear = np.flatnonzero(side)
    at = clear[1:][(side[clear[1:]] == 1) & (side[clear[:-1]] == -1)]
    if not len(at):
        return np.array([])
    if steps:
        return t[at]
    rise = v[at] - v[at - 1]
    share = np.where(rise > 0, (level - v[at - 1]) / np.where(rise > 0, rise, 1), 1.0)
    return t[at - 1] + (t[at] - t[at - 1]) * np.clip(share, 0, 1)


def triggers(store, session: str, channel: str, level: float, slope: str = "rising", hysteresis: float = 0.0,
             hold: float = 0.0, after: int = 0, previous: float | None = None, limit: int = 200) -> dict[str, Any]:
    """The crossings among the points after row ``after`` (0: the whole record), each at least ``hold`` seconds behind the
    one before; ``previous`` is the last one already known. The newest ``limit`` are returned, ``count`` counts them all."""
    if hysteresis < 0 or hold < 0:
        raise ValueError("hysteresis and hold-off cannot be negative")
    with store.connect() as db:
        last = _newest(db)
        who = (session, channel)
        rows = db.execute(f"SELECT ts, value_num, kind {ONE} AND id > ? AND id <= ? ORDER BY ts, id", (*who, after, last)).fetchall()
        if after and rows:
            # what was known before: the last point, and the last one clearly on a side of the level
            earlier = f"{ONE} AND id <= ? AND ts <= ?"
            bound = (*who, after, rows[0]["ts"])
            known = db.execute(f"SELECT ts, value_num, kind {earlier} AND (value_num < ? OR value_num > ?) ORDER BY ts DESC, id DESC LIMIT 1",
                               (*bound, level - hysteresis, level + hysteresis)).fetchall()
            known += db.execute(f"SELECT ts, value_num, kind {earlier} ORDER BY ts DESC, id DESC LIMIT 1", bound).fetchall()
            rows = [*known, *rows]
    t = np.array([r["ts"] for r in rows], dtype=float)
    v = np.array([r["value_num"] for r in rows], dtype=float)
    kept: list[float] = []
    edge = previous
    steps = bool(rows) and rows[-1]["kind"] in ("logic", "digital")
    for time in crossings(t, v, level, slope, hysteresis, steps).tolist() if len(t) > 1 else []:
        if edge is None or (time > edge and time - edge >= hold):
            kept.append(time)
            edge = time
    return {"last": last, "count": len(kept), "times": kept[-limit:]}


def csv_lines(store, session: str, names: Sequence[str], since: float, until: float) -> Iterator[str]:
    """Every point as it was recorded, one a line: the channels have times of their own."""
    yield "time,channel,value"
    marks = ",".join("?" for _ in names)
    with store.connect() as db:
        for row in db.execute(f"SELECT ts, channel, value_num, value_text FROM telemetry WHERE session_id = ? AND channel IN ({marks}) "
                              "AND ts >= ? AND ts <= ? ORDER BY ts, id", (session, *names, since, until)):
            cells = [str(row["channel"]), row["value_text"] or "" if row["value_num"] is None else repr(row["value_num"])]
            yield ",".join([repr(row["ts"]), *('"' + c.replace('"', '""') + '"' if any(x in c for x in ',"\r\n') else c for c in cells)])
