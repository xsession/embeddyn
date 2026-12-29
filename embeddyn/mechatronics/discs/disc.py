"""One disc: what is on it, how each part was written, and what happened to its surface."""
from __future__ import annotations

import json
import math
import os
import re
import threading
from pathlib import Path
from typing import Any

import numpy as np

from .media import MEDIA, DiscError, Medium, medium

SECTOR = 2048
DEFECTS = ("scratch", "print", "spot")
_lock = threading.RLock()


def folder() -> Path:
    given = os.environ.get("EMBEDDYN_DISCS_DIR")
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return Path(given).expanduser() if given else base / "embeddyn" / "discs"


def number(value: Any, what: str, low: float, high: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise DiscError(f"{what} has to be a number") from None
    if not (math.isfinite(v) and low <= v <= high):
        raise DiscError(f"{what} has to be between {low:g} and {high:g}")
    return v


def _defect(d: dict[str, Any]) -> dict[str, Any]:
    """A scratch from (x, y) to (x2, y2), a fingerprint or a spot round (x, y); mm from the axis."""
    kind = str(d.get("kind"))
    if kind not in DEFECTS:
        raise DiscError(f"a defect is one of {', '.join(DEFECTS)}")
    out = {"kind": kind, "x": number(d.get("x"), "x", -60, 60), "y": number(d.get("y"), "y", -60, 60)}
    if kind == "scratch":
        out.update(x2=number(d.get("x2"), "x2", -60, 60), y2=number(d.get("y2"), "y2", -60, 60), width=number(d.get("width", 0.15), "the width", 0.005, 3))
    else:
        out["size"] = number(d.get("size", 14 if kind == "print" else 1), "the size", 0.05, 40)
    out["loss"] = number(d.get("loss", {"scratch": 0.95, "print": 0.35, "spot": 1.0}[kind]), "the loss", 0.01, 1)
    return out


class Disc:
    """``written`` holds pieces {from, to, speed, power, known, wobble, cycle}, in the order in which they were written."""

    def __init__(self, doc: dict[str, Any], path: Path | None = None) -> None:
        self.medium: Medium = medium(str(doc.get("medium")))
        self.name = str(doc.get("name") or self.medium.name)
        self.path = path
        self.needs = number(doc.get("needs", 1.0), "the power it needs", 0.6, 1.6)          # against its kind
        self.drift = number(doc.get("drift", 0.03), "the change to the rim", -0.4, 0.4)      # of that need, from the middle to the rim
        self.known = bool(doc.get("known", True))                                            # does the drive have its write strategy?
        self.warp = number(doc.get("warp", 0.1), "the warp", 0, 2)                           # mm up and down at the rim
        self.off = number(doc.get("off_centre", 25), "the run-out", 0, 300)                  # um
        self.sticker = number(doc.get("imbalance", 0), "the imbalance", 0, 50)               # g mm
        self.dust = number(doc.get("dust", 1.0), "the dust", 0, 100)
        self.defects = [_defect(d) for d in doc.get("defects", [])]
        self.written: list[dict[str, Any]] = [dict(p) for p in doc.get("written", [])]
        self.tracks: list[dict[str, Any]] = [dict(t) for t in doc.get("tracks", [])]         # {from, to, title, when, session}
        self.closed = bool(doc.get("closed", False))
        self.ruined = str(doc.get("ruined") or "")
        self.cycles = int(doc.get("cycles", 0))
        self.seed = int(doc.get("seed", 1))
        self.formatted = bool(doc.get("formatted", False))
        self._memory: dict[int, bytes] = {}
        self._file: Any = None
        self.saved = 0

    # -- keeping it
    def doc(self) -> dict[str, Any]:
        return {"schema": "embeddyn.disc/1", "name": self.name, "medium": self.medium.key, "needs": self.needs, "drift": self.drift, "known": self.known, "warp": self.warp, "off_centre": self.off,
                "imbalance": self.sticker, "dust": self.dust, "defects": self.defects, "written": self.written, "tracks": self.tracks, "closed": self.closed, "ruined": self.ruined, "cycles": self.cycles,
                "seed": self.seed, "formatted": self.formatted}

    def save(self) -> None:
        if self.path is None:
            return
        with _lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_name(self.path.name + ".new")
            new.write_text(json.dumps(self.doc(), ensure_ascii=False), encoding="utf-8")
            os.replace(new, self.path)
            self.saved = self.path.stat().st_mtime_ns
            if self._file is not None:
                self._file.flush()

    # -- its data
    def _data(self, make: bool) -> Any:
        if self._file is None and self.path is not None:
            image = self.path.with_suffix(".img")
            if not image.exists():
                if not make:
                    return None
                image.parent.mkdir(parents=True, exist_ok=True)
                image.touch()
            self._file = image.open("r+b")
        return self._file

    def put(self, sector: int, data: bytes) -> None:
        """Store what a writer wrote; empty stretches take no room."""
        with _lock:
            file = self._data(True)
            for k in range(0, len(data), 65536):
                piece = data[k:k + 65536]
                if file is None:
                    for n in range(0, len(piece), SECTOR):
                        self._memory[sector + (k + n) // SECTOR] = bytes(piece[n:n + SECTOR])
                elif any(piece) or self.medium.rewritable:
                    file.seek(sector * SECTOR + k)
                    file.write(piece)

    def raw(self, sector: int, count: int) -> bytes:
        with _lock:
            file = self._data(False)
            if file is None:
                return b"".join(self._memory.get(sector + k, bytes(SECTOR)) for k in range(count))
            file.seek(sector * SECTOR)
            data = file.read(count * SECTOR)
        return data + bytes(count * SECTOR - len(data))

    def close_file(self) -> None:
        with _lock:
            if self._file is not None:
                self._file.close()
                self._file = None

    # -- what is on it
    @property
    def next(self) -> int:
        """The first sector that nothing was written to yet."""
        return max((p["to"] for p in self.written), default=0)

    @property
    def begins(self) -> int:
        """Where the next session of the Lab's writer begins: between two of them is a border."""
        f = self.medium.family
        if self.formatted or not self.next:
            return 0
        return -(-self.next // f.block) * f.block + (32 * f.block if f.key != "cd" else 11400)

    @property
    def free(self) -> int:
        room, block = self.medium.sectors - self.begins, self.medium.family.block
        return 0 if self.closed else max(0, room // block * block)

    def add(self, piece: dict[str, Any]) -> None:
        """Note how a stretch was written; one like the last before it makes that one longer."""
        last = self.written[-1] if self.written else None
        if last and last["to"] == piece["from"] and all(last.get(k) == piece.get(k) for k in ("speed", "power", "known", "wobble", "cycle", "link")):
            last["to"] = piece["to"]
        else:
            self.written.append(piece)
        if len(self.written) > 5000:
            self.written = self.written[-5000:]

    def how(self, sector: int) -> dict[str, Any] | None:
        for piece in reversed(self.written):
            if piece["from"] <= sector < piece["to"]:
                return piece
        return None

    def blank(self) -> None:
        if not self.medium.rewritable:
            raise DiscError(f"a {self.medium.name} can be written only once")
        self.clear()

    def clear(self, new: bool = False) -> None:
        """Nothing is on it any more. The Lab can do so with every disc, also with one that is written only once. ``new``: its damage
        and its wear go too."""
        self.written, self.tracks, self.closed, self.formatted, self.ruined = [], [], False, False, ""
        self.cycles += 1
        if new:
            self.defects, self.cycles, self.seed = [], 0, int(np.random.default_rng().integers(1, 1 << 30))
        with _lock:
            self._memory.clear()
            file = self._data(False)
            if file is not None:
                file.truncate(0)

    # -- its surface
    def damage(self, defects: list[dict[str, Any]]) -> None:
        if len(defects) > 200:
            raise DiscError("that is enough: 200 marks at most")
        self.defects = [_defect(d) for d in defects]

    def light(self, sector: float, cells: int) -> np.ndarray:
        """How much light comes back along the track from a sector on, at steps of 32 channel bits: 1 where nothing is in the way."""
        m = self.medium
        steps = max(2, cells // 32)
        out = np.ones(steps, np.float32)
        if not self.defects:
            return out
        x, y = self._path(sector, cells, steps)
        spot = m.spot_on_surface()
        for d in self.defects:
            if d["kind"] == "scratch":
                ax, ay, bx, by = d["x"], d["y"], d["x2"], d["y2"]
                dx, dy = bx - ax, by - ay
                long = math.hypot(dx, dy) or 1e-6
                along = np.clip(((x - ax) * dx + (y - ay) * dy) / long ** 2, 0, 1)
                away = np.hypot(x - ax - along * dx, y - ay - along * dy)
                half = d["width"] / 2
                near = away < half + spot
                if near.any():
                    out[near] *= (1 - d["loss"] * _covered(away[near], half, spot)).astype(np.float32) ** 2          # on its way in and out
            else:
                away = np.hypot(x - d["x"], y - d["y"])
                near = away < d["size"] / 2 + spot
                if near.any():
                    edge = np.clip((d["size"] / 2 + spot - away[near]) / (2 * spot), 0, 1)
                    part = edge
                    if d["kind"] == "print":                                                                          # ridges of a finger, 0.45 mm apart
                        turn = np.hypot(x[near] - d["x"] - 2, (y[near] - d["y"]) * 0.8)
                        part = edge * (0.55 + 0.45 * np.sin(turn * 2 * math.pi / 0.45) * math.exp(-(spot / 0.3) ** 2))
                    out[near] *= (1 - d["loss"] * part).astype(np.float32) ** 2
        return out

    def _path(self, sector: float, cells: int, steps: int) -> tuple[np.ndarray, np.ndarray]:
        r = self.medium.radius(sector)
        angle = 2 * math.pi * (self.medium.turns(sector) % 1) + np.linspace(0, cells * self.medium.cell * 1e-6 / r, steps)
        return r * np.cos(angle), r * np.sin(angle)

    def touched(self, sector: float, sectors: int) -> bool:
        """Is anything in the way of the light over these sectors? Quick, for whole discs."""
        if not self.defects:
            return False
        f = self.medium.family
        return bool(self.light(sector, int(sectors / f.block * f.block_bits)).min() < 0.93)


def _covered(away: np.ndarray, half: float, spot: float) -> np.ndarray:
    """The share of a round spot that a strip covers whose middle is ``away`` from the spot's."""
    def left(d: np.ndarray) -> np.ndarray:                       # of a unit circle: the area left of a line at d
        d = np.clip(d, -1, 1)
        return 1 - (np.arccos(d) - d * np.sqrt(1 - d * d)) / math.pi
    return left((away + half) / spot) - left((away - half) / spot)


# -- the user's discs ----------------------------------------------------------------------------------------------------------------------------------
def _path(name: str) -> Path:
    if not re.fullmatch(r"[^\W_][\w .+-]{0,59}", name) or name.endswith((".", " ")):
        raise DiscError("a name has letters, digits, spaces and . + - _")
    return folder() / f"{name}.json"


_open: dict[Path, Disc] = {}


def names() -> list[str]:
    return sorted((p.stem for p in folder().glob("*.json")), key=str.casefold)


def find(name: str) -> Disc:
    """A disc by its name; the same object for everyone who has it in hand."""
    path = _path(name)
    with _lock:
        if path in _open and path.is_file():
            one = _open[path]
            if path.stat().st_mtime_ns == one.saved:                    # else another program, a burning one for example, wrote to it
                return one
            one.close_file()
        try:
            made = Disc(json.loads(path.read_text(encoding="utf-8")), path)
        except FileNotFoundError:
            raise DiscError(f"there is no disc called {name!r}") from None
        except (KeyError, TypeError, ValueError) as error:
            raise DiscError(f"the disc {name!r} cannot be read: {error}") from None
        made.name, made.saved = name, path.stat().st_mtime_ns
        _open[path] = made
        return made


def create(name: str, kind: str, **more: Any) -> Disc:
    path = _path(name)
    with _lock:
        if path.exists():
            raise DiscError(f"there is a disc called {name!r} already")
        rng = np.random.default_rng()
        doc = {"needs": round(float(rng.normal(1, 0.04)), 3), "drift": round(float(rng.normal(0.03, 0.015)), 3), "seed": int(rng.integers(1, 1 << 30)), "off_centre": round(float(rng.uniform(15, 45)), 1), "warp": round(float(rng.uniform(0.05, 0.2)), 2)}
        made = Disc({**doc, **more, "name": name, "medium": kind}, path)
        path.with_suffix(".img").unlink(missing_ok=True)
        made.save()
        _open[path] = made
        return made


def remove(name: str) -> None:
    path = _path(name)
    with _lock:
        if not path.is_file():
            raise DiscError(f"there is no disc called {name!r}")
        one = _open.pop(path, None)
        if one:
            one.close_file()
        path.with_suffix(".img").unlink(missing_ok=True)
        path.unlink()



__all__ = ["Disc", "DiscError", "MEDIA", "SECTOR", "create", "find", "folder", "names", "number", "remove"]
