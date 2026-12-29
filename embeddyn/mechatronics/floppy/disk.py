"""One floppy disk: the cells of every track as they lie on it, who wrote them and how, and what was done to it."""
from __future__ import annotations

import itertools
import json
import math
import os
import re
import threading
from pathlib import Path
from typing import Any

import numpy as np

from . import fat, mfm
from .media import FloppyError, Medium, medium

DEFECTS = {"dirt": "Dirt", "scratch": "Scratch", "magnet": "Magnet"}
_open: dict[Path, "Disk"] = {}
_lock = threading.RLock()
_count = itertools.count(1)


def folder() -> Path:
    own = os.environ.get("EMBEDDYN_FLOPPIES_DIR")
    base = os.environ.get("EMBEDDYN_LOCAL_DATA_DIR") or Path.home() / ".local" / "share" / "embeddyn"
    return Path(own) if own else Path(base) / "floppies"


def number(value: Any, what: str, low: float, high: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FloppyError(f"{what} is a number") from None
    if not low <= v <= high:
        raise FloppyError(f"{what} lies between {low:g} and {high:g}")
    return v


def _defect(d: Any) -> dict[str, Any]:
    if not isinstance(d, dict) or d.get("kind") not in DEFECTS:
        raise FloppyError(f"a floppy can have: {', '.join(DEFECTS)}")
    out = {"kind": d["kind"], **{k: round(number(d.get(k), k, -70, 70), 3) for k in ("x", "y")}}
    if d["kind"] == "scratch":
        out.update({k: round(number(d.get(k), k, -70, 70), 3) for k in ("x2", "y2")}, width=round(number(d.get("width", 0.1), "the width", 0.01, 5), 3))
    else:
        out["size"] = round(number(d.get("size", 1), "the size", 0.05, 60), 3)
    if d["kind"] == "magnet":
        out["tick"] = int(number(d.get("tick", 0), "tick", 0, 1e12))
    return out


class Disk:
    """``info[(c, h)]``: how many cells the track has, and its pieces [from, to, off centre um, precompensation ns, tick]; later ones lie over
    earlier ones. ``tick`` counts writing, so that a magnet harms only what was there before it."""

    def __init__(self, doc: dict[str, Any], path: Path | None = None) -> None:
        self.medium: Medium = medium(str(doc.get("medium")))
        self.name, self.path = str(doc.get("name", "")), path
        self.protect, self.tick, self.seed = bool(doc.get("protect")), int(doc.get("tick", 1)), int(doc.get("seed", 1))
        self.defects = [_defect(d) for d in doc.get("defects") or []]
        self.info: dict[tuple[int, int], dict[str, Any]] = {tuple(int(v) for v in k.split(".")): t for k, t in (doc.get("tracks") or {}).items()}      # type: ignore[misc]
        self.slot = self.medium.cells // 8 * 11 // 10
        self.mark = next(_count)                                       # this object's own number
        self.version = 0                                             # of the whole disk, in this program
        self._memory: dict[tuple[int, int], np.ndarray] = {}
        self._fields: dict[tuple[int, int], list[dict[str, Any]]] = {}

    def doc(self) -> dict[str, Any]:
        return {"name": self.name, "medium": self.medium.key, "protect": self.protect, "tick": self.tick, "seed": self.seed, "defects": self.defects, "tracks": {f"{c}.{h}": t for (c, h), t in sorted(self.info.items())}}

    def save(self) -> None:
        if self.path is None:
            return
        with _lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_name(self.path.name + ".new")
            new.write_text(json.dumps(self.doc(), ensure_ascii=False), encoding="utf-8")
            os.replace(new, self.path)

    # -- its tracks
    def cells(self, c: int, h: int) -> np.ndarray:
        """The cells of a track, or none if it was never written."""
        info = self.info.get((c, h))
        if info is None:
            return np.zeros(0, np.uint8)
        with _lock:
            if (c, h) not in self._memory:
                assert self.path is not None
                with self.path.with_suffix(".trk").open("rb") as file:
                    file.seek((c * 2 + h) * self.slot)
                    self._memory[c, h] = np.frombuffer(file.read((info["cells"] + 7) // 8), np.uint8)
            return np.unpackbits(self._memory[c, h])[:info["cells"]]

    def fields(self, c: int, h: int) -> list[dict[str, Any]]:
        """What was written on a track, whatever was done to it since (:func:`mfm.fields`)."""
        found = self._fields.get((c, h))
        if found is None:
            found = self._fields[c, h] = mfm.fields(self.cells(c, h)) if (c, h) in self.info else []
        return found

    def _keep(self, c: int, h: int, cells: np.ndarray) -> None:
        self._fields.pop((c, h), None)
        packed = np.packbits(cells)
        self._memory[c, h] = packed
        if self.path is not None:
            with _lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                file_ = self.path.with_suffix(".trk")
                file_.touch()
                with file_.open("r+b") as file:
                    file.seek((c * 2 + h) * self.slot)
                    file.write(packed.tobytes())
        self.version += 1

    def lay(self, c: int, h: int, cells: np.ndarray, off: float = 0.0, pre: float = 0.0) -> None:
        """Write a whole track."""
        self.tick += 1
        cells = cells[:self.slot * 8]
        self.info[c, h] = {"cells": len(cells), "pieces": [[0, len(cells), round(off, 1), pre, self.tick]]}
        self._keep(c, h, cells)

    def patch(self, c: int, h: int, at: int, cells: np.ndarray, off: float = 0.0, pre: float = 0.0) -> None:
        """Write over a part of a track; it may run over its end into its beginning."""
        self.tick += 1
        old, info = self.cells(c, h).copy(), self.info[c, h]
        many = len(old)
        at %= many
        old[(at + np.arange(len(cells))) % many] = cells
        new = [[at, min(many, at + len(cells)), round(off, 1), pre, self.tick]] + ([[0, at + len(cells) - many, round(off, 1), pre, self.tick]] if at + len(cells) > many else [])
        kept = [p for p in info["pieces"] if not any(n[0] <= p[0] and p[1] <= n[1] for n in new)]
        info["pieces"] = kept + new
        self._keep(c, h, old)

    def damage(self, defects: list[Any]) -> None:
        new = []
        for d in defects:
            one = _defect(d)
            if one["kind"] == "magnet" and not one["tick"]:
                one["tick"] = self.tick
            new.append(one)
        self.defects = new[-200:]
        self.version += 1

    def touched(self, c: int, h: int) -> bool:
        """Whether some damage reaches this track."""
        r, oldest = self.medium.radius(c, h), min(p[4] for p in self.info[c, h]["pieces"])
        for d in self.defects:
            if d["kind"] == "scratch":
                dx, dy = d["x2"] - d["x"], d["y2"] - d["y"]
                part = min(1.0, max(0.0, -(d["x"] * dx + d["y"] * dy) / max(1e-9, dx * dx + dy * dy)))
                near, far, half = math.hypot(d["x"] + part * dx, d["y"] + part * dy), max(math.hypot(d["x"], d["y"]), math.hypot(d["x2"], d["y2"])), d["width"] / 2
            else:
                near = far = math.hypot(d["x"], d["y"])
                half = d["size"] / 2
            if near - half - 0.05 <= r <= far + half + 0.05 and (d["kind"] != "magnet" or oldest <= d["tick"]):
                return True
        return False

    def strength(self, c: int, h: int, at: np.ndarray, off: float) -> np.ndarray:
        """How strong the field of the track is under the head at these cells, 1 being a clean track in its middle."""
        info, m = self.info[c, h], self.medium
        out, tick = np.zeros(len(at)), np.zeros(len(at))
        for a, b, o, _, t in info["pieces"]:
            here = (at >= a) & (at < b)
            out[here], tick[here] = max(0.0, 1 - abs(o - off) * 1e-3 / m.head), t
        if self.defects:
            r, angle = m.radius(c, h), 2 * math.pi * at / info["cells"]
            # the other side is seen from below: both sides are drawn as looked at from above
            x, y = r * np.cos(angle), r * np.sin(angle)
            for d in self.defects:
                if d["kind"] == "scratch":
                    dx, dy = d["x2"] - d["x"], d["y2"] - d["y"]
                    part = np.clip(((x - d["x"]) * dx + (y - d["y"]) * dy) / max(1e-9, dx * dx + dy * dy), 0, 1)
                    away, half = np.hypot(x - d["x"] - part * dx, y - d["y"] - part * dy), d["width"] / 2
                else:
                    away, half = np.hypot(x - d["x"], y - d["y"]), d["size"] / 2
                if d["kind"] == "magnet":
                    out *= np.where(tick <= d["tick"], np.clip((away / half) ** 2, 0.02, 1), 1)
                else:
                    out *= np.clip((away - half) / 0.05 + 0.1, 0.1, 1)            # lifts the head off the layer
        return out


# -- the collection ----------------------------------------------------------------------------------------------------------------------------------
def _path(name: str) -> Path:
    if not re.fullmatch(r"[^\x00-\x1f/\\:*?\"<>|.][^\x00-\x1f/\\:*?\"<>|]{0,63}", name or ""):
        raise FloppyError("a name has 1 to 64 letters, digits, spaces and signs such as - and _")
    return folder() / f"{name}.json"


def names() -> list[str]:
    return sorted((p.stem for p in folder().glob("*.json")), key=str.lower) if folder().is_dir() else []


def find(name: str) -> Disk:
    path = _path(name)
    with _lock:
        if path in _open and path.is_file():
            return _open[path]
        try:
            _open[path] = Disk({**json.loads(path.read_text(encoding="utf-8")), "name": name}, path)
        except FileNotFoundError:
            _open.pop(path, None)
            raise FloppyError(f"there is no floppy called {name!r}") from None
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise FloppyError(f"{path.name} cannot be read: {error}") from None
        return _open[path]


def create(name: str, kind: str, formatted: bool = True, label: str = "") -> Disk:
    path = _path(name)
    with _lock:
        if path.exists():
            raise FloppyError(f"there is a floppy called {name!r} already")
        made = Disk({"name": name, "medium": kind, "seed": int.from_bytes(os.urandom(4), "big")}, path)
        path.with_suffix(".trk").unlink(missing_ok=True)
        if formatted:
            fill(made, bytes(fat.blank(made.medium, label)))
        made.save()
        _open[path] = made
        return made


def fill(one: Disk, image: bytes) -> None:
    """Every track as a factory would write it, with the sectors of ``image``."""
    m = one.medium
    if len(image) != m.bytes:
        raise FloppyError(f"an image for a {m.name} floppy has {m.bytes:,} bytes, and this one has {len(image):,}")
    for c in range(m.tracks):
        for h in range(2):
            first = (c * 2 + h) * m.sectors * 512
            one.lay(c, h, mfm.track(m, c, h, [image[first + k * 512:first + k * 512 + 512] for k in range(m.sectors)]), pre=m.pre)


def remove(name: str) -> None:
    path = _path(name)
    with _lock:
        if not path.is_file():
            raise FloppyError(f"there is no floppy called {name!r}")
        _open.pop(path, None)
        for end in (".trk", ".img"):
            path.with_suffix(end).unlink(missing_ok=True)
        path.unlink()
