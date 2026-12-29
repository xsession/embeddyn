"""Drones and their training ground: build one, fly it, learn it, race it, and let firmware or a learning program fly it.

=============  ==========================================================================================
``parts``      frames, motors, propellers, batteries, and what a build of them can do
``craft``      the flying machine: battery, motors, propellers in moving air, one rigid body
``control``    the flight controller: rates, PID, mixer, counted as in Betaflight
``world``      tracks: gates, flags, obstacles, and what happens on touching them
``tracks``     tracks to begin with
``lessons``    the flying school
``tricks``     sees flips, rolls, loops, and counts points
``pilot``      an autopilot that flies tracks through the sticks
``flight``     a flight with its rules: free, race, freestyle, lesson
``links``      telemetry in Liftoff's format; Betaflight's own firmware as the flight controller
``env``        the environment for learning programs
``plant``      the drone and its radio as plants of a project, for firmware in Renode
=============  ==========================================================================================

What a user makes is kept in one folder: ``drones/*.json``, ``tracks/*.json`` and ``records.json`` (:func:`folder`).
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

from . import parts, tracks, world
from .parts import DroneError

_lock = threading.Lock()
KEPT = {"drones": (parts.READY, parts.ready, parts.checked), "tracks": (tracks.READY, tracks.ready, world.checked)}


def folder() -> Path:
    given = os.environ.get("EMBEDDYN_DRONES_DIR")
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return Path(given).expanduser() if given else base / "embeddyn" / "drones"


def _path(what: str, name: str) -> Path:
    if not re.fullmatch(r"[^\W_][\w .+-]{0,59}", name) or name.endswith("."):
        raise DroneError("a name has letters, digits, spaces and . + - _")
    return folder() / what / f"{name}.json"


def _write(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(path.name + ".new")
    new.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(new, path)


def own(what: str) -> list[dict[str, Any]]:
    """The user's drones or tracks. A file that cannot be read is left out, and said by its ``problem``."""
    out = []
    for path in sorted((folder() / what).glob("*.json")):
        try:
            out.append({**KEPT[what][2](json.loads(path.read_text(encoding="utf-8"))), "id": path.stem, "own": True})
        except (OSError, ValueError) as error:
            out.append({"id": path.stem, "name": path.stem, "own": True, "problem": str(error)})
    return out


def find(what: str, key: str) -> dict[str, Any]:
    ready, make, check = KEPT[what]
    if key in ready:
        return make(key)
    path = _path(what, key)
    if not path.is_file():
        raise DroneError(f"there is no {what[:-1]} called {key!r}")
    return {**check(json.loads(path.read_text(encoding="utf-8"))), "id": key, "own": True}


def save(what: str, doc: dict[str, Any]) -> dict[str, Any]:
    made = KEPT[what][2](doc)
    key = made["name"]
    if key in KEPT[what][0]:
        raise DroneError(f"{key!r} is the name of one that comes with the Lab: choose another")
    made["id"] = key
    _write(_path(what, key), made)
    return {**made, "own": True}


def remove(what: str, key: str) -> None:
    if key in KEPT[what][0]:
        raise DroneError("those that come with the Lab stay")
    path = _path(what, key)
    if not path.is_file():
        raise DroneError(f"there is no {what[:-1]} called {key!r}")
    path.unlink()


def records() -> dict[str, Any]:
    try:
        found = json.loads((folder() / "records.json").read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def record(key: str, value: dict[str, Any], better: str, low: bool = True) -> bool:
    """Keep a result if it is the best so far under ``key``; ``better`` names the number that counts."""
    with _lock:
        all_ = records()
        old = all_.get(key)
        if old and (old[better] <= value[better] if low else old[better] >= value[better]):
            return False
        all_[key] = value
        _write(folder() / "records.json", all_)
        return True
