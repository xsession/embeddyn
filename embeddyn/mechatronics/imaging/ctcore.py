"""The logic of the CT's rotating part: the Verilog of the project as a compiled model, or its rules in Python where no compiler is.

:func:`open_core` takes the HDL when Verilator and a C++ compiler are there (on the path or in ``OSS_CAD_SUITE_ROOT``), else :class:`PythonCore`.
The Python one follows the same rules with exact times but has no clock: its phase-locked loop is ideal. A test compares both.
"""
from __future__ import annotations

import ctypes as c
import hashlib
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

COUNTS, VIEWS, CLOCK = 106496, 984, 4_000_000
ON, PARTLY, BROKE = 1, 2, 4                                       # marks of a view
TRIPS = ("rotor speed", "encoder", "table", "safety chain", "data link", "generator", "backup timer", "miscounted turn")
ALL = 0x3FF
_IN = ("arm", "start", "reset", "table_ok", "chain", "link_ok", "generator_ready", "kv_ok", "speed_wanted", "speed_window", "views", "longest", "guards")
_OUT = ("xray", "done", "taken", "trip", "position", "homed", "locked", "speed_ok", "speed", "conv")


class _In(c.Structure):
    _fields_ = [("from_", c.c_double), ("to", c.c_double), ("clocks", c.c_int32), ("lose", c.c_int32), *((n, c.c_uint32) for n in _IN)]


class _Head(c.Structure):
    _fields_ = [("at", c.c_int32), ("view", c.c_uint32), ("number", c.c_uint32), ("time", c.c_uint32), ("marks", c.c_uint32)]


class _Out(c.Structure):
    _fields_ = [*((n, c.c_uint32) for n in _OUT), ("edge", c.c_int32), ("heads", c.c_int32), ("head", _Head * 64)]


@dataclass
class Settings:
    """What the scan controller has written into the registers, and the lines from outside."""
    arm: int = 0
    start: int = 0
    reset: int = 0
    table_ok: int = 0
    chain: int = 0
    link_ok: int = 1
    generator_ready: int = 0
    kv_ok: int = 1
    speed_wanted: int = 0
    speed_window: int = 0
    views: int = 0
    longest: int = 0xFFFFFFFF
    guards: int = ALL

    def turns(self, per_second: float, window: float = 0.01) -> "Settings":
        self.speed_wanted = round(per_second * VIEWS / CLOCK * 2 ** 38)
        self.speed_window = round(self.speed_wanted * window)
        return self


@dataclass
class Head:
    at: float                                                    # s from the beginning of the piece to the view's end
    view: int                                                    # place in the turn
    number: int
    time: float                                                  # s: when it began, by the core's own clock
    marks: int


@dataclass
class State:
    xray: int = 0
    done: int = 0
    taken: int = 0
    trip: int = 0
    position: int = 0
    homed: int = 0
    locked: int = 0
    speed_ok: int = 0
    speed: int = 0
    conv: int = 0
    edge: float = -1.0                                           # s from the beginning of the piece to the change of xray, below 0: none
    heads: list[Head] = field(default_factory=list)


def _tool(name: str) -> str | None:
    suite = os.environ.get("OSS_CAD_SUITE_ROOT")
    inside = Path(suite) / "bin" / name if suite else None
    return shutil.which(name) or (str(inside) if inside and inside.is_file() else None)


def missing() -> list[str]:
    return [name for name in ("verilator", "make", os.environ.get("CXX") or "g++") if not _tool(name)]


_lock, _loaded = threading.Lock(), {}


def build(folder: Path, top: str = "ct_core") -> c.CDLL:
    """The HDL in `folder` with the module `top` as a library, joined by its ``sim/harness.cpp``; it is kept in the cache and made anew when a source has changed."""
    folder = Path(folder).resolve()
    sources, harness = sorted(folder.glob("*.v")), folder / "sim" / "harness.cpp"
    key = hashlib.sha256(b"".join(p.name.encode() + p.read_bytes() for p in (*sources, harness)) + (_tool("verilator") or "").encode()).hexdigest()[:20]
    with _lock:
        if key in _loaded:
            return _loaded[key]
        home = Path(os.environ.get("EMBEDDYN_FPGA_CACHE") or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "embeddyn" / "fpga").expanduser()
        library = home / f"{top.replace('_', '-')}-{key}" / f"{top}.so"
        if not library.is_file():
            if missing():
                raise RuntimeError(f"compiling the HDL needs {', '.join(missing())} on the path (or OSS_CAD_SUITE_ROOT)")
            work = library.parent / f"make-{os.getpid()}"
            work.mkdir(parents=True, exist_ok=True)
            suite = os.environ.get("OSS_CAD_SUITE_ROOT")
            env = {**os.environ, "PATH": os.pathsep.join([*([str(Path(suite) / "bin")] if suite else []), os.environ.get("PATH", "")])}
            command = [_tool("verilator"), "--cc", "--build", "--exe", "-j", "2", "-O3", "-Wno-fatal", "-Wno-WIDTH", "--top-module", top, "--Mdir", str(work),
                       "-CFLAGS", "-O2 -fPIC", "-LDFLAGS", "-shared", "-o", f"{top}.so", *map(str, sources), str(harness)]
            made = subprocess.run(command, env=env, capture_output=True, text=True)
            if made.returncode:
                raise RuntimeError(f"the HDL in {folder} does not compile:\n{(made.stderr or made.stdout).strip()[-2000:]}")
            os.replace(work / f"{top}.so", library)
            shutil.rmtree(work, ignore_errors=True)
        _loaded[key] = c.CDLL(str(library))
        return _loaded[key]


class HdlCore:
    kind = "HDL"

    def __init__(self, folder: Path) -> None:
        self.library = build(folder)
        self.library.ct_new.restype = c.c_void_p
        self.library.ct_free.argtypes = [c.c_void_p]
        self.library.ct_run.argtypes = [c.c_void_p, c.POINTER(_In), c.POINTER(_Out)]
        self.chip = self.library.ct_new()
        self._in, self._out = _In(), _Out()

    def run(self, begin: float, end: float, seconds: float, settings: Settings, lose: int = 0) -> State:
        """The rotor goes evenly from `begin` to `end` (turns since the index) in `seconds`."""
        given, out = self._in, self._out
        given.from_, given.to, given.clocks, given.lose = begin * COUNTS, end * COUNTS, round(seconds * CLOCK), int(lose)
        for name in _IN:
            setattr(given, name, int(getattr(settings, name)))
        self.library.ct_run(self.chip, c.byref(given), c.byref(out))
        heads = [Head(h.at / CLOCK, h.view, h.number, h.time / CLOCK, h.marks) for h in out.head[:out.heads]]
        return State(*(getattr(out, n) for n in _OUT), out.edge / CLOCK if out.edge >= 0 else -1.0, heads)

    def close(self) -> None:
        if self.chip:
            self.library.ct_free(self.chip)
            self.chip = None


def open_core(folder: Path | None, model: str = "auto") -> Any:
    """``model``: hdl, python or auto (the HDL if it can be compiled here)."""
    if model not in ("auto", "hdl", "python"):
        raise ValueError(f"model: auto, hdl or python, not {model!r}")
    if model == "python" or folder is None or model == "auto" and missing():
        from .ctrules import PythonCore
        return PythonCore()
    return HdlCore(folder)
