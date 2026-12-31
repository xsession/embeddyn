"""The page *Board* of the RF workspace: opens a board, keeps its analysis, and answers in plain JSON."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import power, report
from .model import Board, BoardError, from_plugin, is_ground, read
from .signals import KINDS, Analysis

KEEP = 4
EXAMPLE = Path(__file__).parent / "examples" / "usb_sensor.kicad_pcb"
_lock = threading.RLock()
_open: dict[str, dict[str, Any]] = {}


def folder() -> Path:
    from ...mechatronics.gui import rfdesign
    return rfdesign.folder() / "boards"


def _rules_file(board: Board) -> Path:
    what = board.path or board.name
    return folder() / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', board.name) or 'board'}-{hashlib.sha256(what.encode()).hexdigest()[:8]}.json"


def _rules(board: Board) -> dict[str, Any]:
    try:
        got = json.loads(_rules_file(board).read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(f".{os.getpid()}.tmp")
    fresh.write_text(json.dumps(value), encoding="utf-8")
    fresh.replace(path)


def _keep(key: str, board: Board, source: str) -> dict[str, Any]:
    entry = {"key": key, "analysis": Analysis(board, _rules(board)), "source": source, "at": time.time()}
    _open[key] = entry
    for old in sorted(_open, key=lambda k: _open[k]["at"])[:-KEEP]:
        del _open[old]
    return entry


def status() -> dict[str, Any]:
    """The board that KiCad sent last, and what was open."""
    live = folder() / "live.json"
    try:
        recent = json.loads((folder() / "recent.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        recent = []
    return {"live": live.stat().st_mtime if live.is_file() else None, "recent": [p for p in recent if Path(p).is_file()], "example": str(EXAMPLE),
            "kinds": [{k: v for k, v in q.items() if k != "find"} for q in KINDS]}


def receive(body: dict[str, Any]) -> dict[str, Any]:
    """The whole board from KiCad's plugin; the page opens it."""
    board = from_plugin(body)
    with _lock:
        _write(folder() / "live.json", body)
        _open.pop("live", None)
    return {"name": board.name, "nets": len(board.nets()), "notes": board.notes}


def _stamp(path: str) -> int | None:
    """Changes when the board was saved or sent again."""
    try:
        return (folder() / "live.json" if path == "live" else Path(path).expanduser()).stat().st_mtime_ns // 1_000_000
    except OSError:
        return None


def _get(body: dict[str, Any], fresh: bool = False) -> dict[str, Any]:
    path = str(body.get("path") or "")
    with _lock:
        if path == "live":
            entry = _open.get("live")
            if entry is None or fresh:
                try:
                    got = json.loads((folder() / "live.json").read_text(encoding="utf-8"))
                except (OSError, ValueError) as error:
                    raise BoardError("KiCad has not sent a board yet: press “Check signals and power” in its PCB editor") from error
                entry = _keep("live", from_plugin(got), "KiCad")
            return entry
        if not path:
            raise BoardError("choose a board")
        file = Path(path).expanduser()
        try:
            stamp = file.stat().st_mtime_ns
        except OSError as error:
            raise BoardError(f"no file {file}") from error
        entry = _open.get(str(file))
        if entry is None or entry.get("stamp") != stamp:                             # saved again in KiCad: read again
            entry = _keep(str(file), read(file), str(file))
            entry["stamp"] = stamp
        entry["at"] = time.time()
        return entry


def _thin(points: list[tuple[float, float]], size: float) -> list[list[float]]:
    """Drops corners that nobody can see."""
    out = [points[0]]
    for p in points[1:]:
        if abs(p[0] - out[-1][0]) + abs(p[1] - out[-1][1]) > size:
            out.append(p)
    return [[round(x, 3), round(y, 3)] for x, y in out]


def open_board(body: dict[str, Any]) -> dict[str, Any]:
    entry = _get(body, True)
    a: Analysis = entry["analysis"]
    b, box = a.board, a.board.box()
    size = max(box[2] - box[0], box[3] - box[1]) / 2000
    if entry["key"] != "live" and Path(entry["key"]) != EXAMPLE:
        with _lock:
            _write(folder() / "recent.json", [entry["key"], *(p for p in status()["recent"] if p != entry["key"])][:8])
    with _lock:
        rows = report.table(a)
    return {"path": entry["key"], "name": b.name, "source": entry["source"], "box": box, "copper": b.copper, "stack": b.stack, "thickness": b.thickness, "notes": b.notes, "classes": sorted(set(b.net_class.values())),
            "edges": [_thin(e, size) for e in b.edges], "tracks": [{"net": t["net"], "layer": t["layer"], "w": t["w"], "points": _thin(t["points"], size)} for t in b.tracks],
            "vias": [[round(v["x"], 3), round(v["y"], 3), v["d"], v.get("drill") or v["d"] / 2] for v in b.vias], "pads": [{"net": p["net"], "ref": p["ref"], "number": p["number"], "layers": p["layers"], "points": _thin(p["points"], 0)} for p in b.pads],
            "areas": [{"net": q["net"], "ground": is_ground(q["net"]), "layer": q["layer"], "points": _thin(q["points"], size), "holes": [_thin(o, size) for o in q["holes"]]} for q in b.areas],
            "supplies": power.supplies(b), **rows}


def _signal(a: Analysis, name: str) -> dict[str, Any]:
    found = next((s for s in a.signals() if s["id"] == name), None)
    if not found:
        raise BoardError(f"no signal {name} on this board")
    return found


def act(what: str, body: dict[str, Any]) -> dict[str, Any]:
    if what == "open":
        return open_board(body)
    if what == "receive":
        return receive(body)
    if what == "stamp":
        return {"stamp": _stamp(str(body.get("path") or ""))}
    entry = _get(body)
    a: Analysis = entry["analysis"]
    with _lock:
        if what == "signal":
            s = _signal(a, str(body.get("signal") or ""))
            out = report.signal(a, s, True, str(body.get("from") or ""), str(body.get("to") or ""))
            if out["routed"]:
                out["waves"] = report.waves(a, s, body.get("drive") or {}, out["from"], out["to"])
            return out
        if what == "rule":
            name, rules = str(body.get("signal") or ""), _rules(a.board)
            _signal(a, name)
            given = {k: v for k, v in (body.get("rule") or {}).items() if k in ("kind", "z", "tol", "skew", "spread", "rate", "rise", "group") and v not in (None, "")}
            rules.setdefault("signals", {})[name] = given
            if not given:
                del rules["signals"][name]
            a.rules, before = rules, a.rules
            try:
                table = report.table(a)
            except (BoardError, TypeError, ValueError) as error:
                a.rules = before
                raise BoardError(str(error)) from error
            _write(_rules_file(a.board), rules)
            return table
        if what == "drop":
            return power.dc(a, body)
        if what == "impedance":
            return power.ac(a, body)
        if what == "rules_file":
            return {"file": f"{a.board.name}.kicad_dru", "text": report.rules_file(a, report.table(a)["signals"])}
    raise BoardError(f"no action {what}")


def plain(value: Any) -> Any:
    """NumPy's numbers and NaN as JSON knows them."""
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and value != value or value in (float("inf"), float("-inf")):
        return None
    return value
