"""The coincidence processor of the PET ring: the Verilog of the project as a compiled model, or the same rules in Python.

Both take single photons in the order in which they come and give the same pairs, one by one; a test compares them. A run hands them a short piece of the scan at the true rate, for the counters that the scan
controller watches. The pairs of the image, millions of them, come from petring.py.
"""
from __future__ import annotations

import ctypes as c
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .ctcore import build, missing

MODULES, DEEP = 24, 16
PHOTON = np.dtype([("time", "<u4"), ("crystal", "<u2"), ("module", "u1"), ("spare", "u1"), ("energy", "<u2"), ("spare2", "<u2")])      # time: 10 ps
FOUND = np.dtype([("first", "<u2"), ("second", "<u2"), ("difference", "<i2"), ("first_module", "u1"), ("second_module", "u1"), ("delayed", "u1"), ("spare", "u1")])


@dataclass
class Settings:
    """The registers. Times in 10 ps, energies in keV."""
    arm: int = 1
    table_ok: int = 1
    chain: int = 1
    low: int = 435
    high: int = 650
    window: int = 250                                            # half
    delay: int = 10000
    apart: int = 6
    use_module: int = 0xFFFFFF
    clear: int = 0
    clocks: tuple[int, ...] = (0,) * MODULES


@dataclass
class Counters:
    gate: int = 0
    prompts: int = 0
    delayeds: int = 0
    misses: int = 0
    singles: np.ndarray = field(default_factory=lambda: np.zeros(MODULES, np.int64))
    lead: np.ndarray = field(default_factory=lambda: np.zeros(MODULES, np.int64))          # sum of a module's time differences, 10 ps
    led: np.ndarray = field(default_factory=lambda: np.zeros(MODULES, np.int64))           # in so many pairs


_REGISTERS = ("arm", "table_ok", "chain", "low", "high", "window", "delay", "apart", "use_module", "clear")


class _Settings(c.Structure):
    _fields_ = [*((n, c.c_uint32) for n in _REGISTERS), ("clocks", c.c_int32 * MODULES)]


class _Counters(c.Structure):
    _fields_ = [*((n, c.c_uint32) for n in ("gate", "prompts", "delayeds", "misses")), ("singles", c.c_uint32 * MODULES), ("lead", c.c_int32 * MODULES), ("led", c.c_uint32 * MODULES)]


class HdlCore:
    kind = "HDL"

    def __init__(self, folder: Path) -> None:
        self.library = build(folder, "pet_core")
        self.library.core_new.restype = c.c_void_p
        self.library.core_free.argtypes = [c.c_void_p]
        self.library.core_run.argtypes = [c.c_void_p, c.POINTER(_Settings), c.c_void_p, c.c_int32, c.c_void_p, c.c_int32, c.POINTER(_Counters)]
        self.chip = self.library.core_new()

    def run(self, photons: np.ndarray, settings: Settings) -> tuple[np.ndarray, Counters]:
        photons = np.ascontiguousarray(photons, PHOTON)
        given, told = _Settings(*(getattr(settings, n) for n in _REGISTERS), (c.c_int32 * MODULES)(*settings.clocks)), _Counters()
        out = np.zeros(len(photons) * 4 + 64, FOUND)
        found = self.library.core_run(self.chip, c.byref(given), photons.ctypes.data, len(photons), out.ctypes.data, len(out), c.byref(told))
        if found > len(out):
            raise RuntimeError(f"{found} pairs of {len(photons)} photons: more than fit")
        return out[:found], Counters(told.gate, told.prompts, told.delayeds, told.misses, *(np.array(getattr(told, n), np.int64) for n in ("singles", "lead", "led")))

    def close(self) -> None:
        if self.chip:
            self.library.core_free(self.chip)
            self.chip = None


class PythonCore:
    kind = "Python"

    def __init__(self) -> None:
        self.held: list[tuple[int, int, int] | None] = [None] * DEEP                   # (module, crystal, time)
        self.next, self.told = 0, Counters()

    def run(self, photons: np.ndarray, settings: Settings) -> tuple[np.ndarray, Counters]:
        s, out = settings, []
        if s.clear:
            self.told = Counters()
        told = self.told
        told.gate = int(bool(s.arm and s.table_ok and s.chain))
        for time, crystal, module, _, energy, _ in photons.tolist():
            if not (told.gate and s.use_module >> module & 1 and s.low <= energy < s.high):
                continue
            told.singles[module] += 1
            now, both = _wrap(time - s.clocks[module]), ([], [])
            for old in self.held:
                if old is None:
                    continue
                away = abs(module - old[0])
                if min(away, MODULES - away) < s.apart:
                    continue
                since = _wrap(now - old[2])
                if abs(since) < s.window:
                    both[0].append((old[1], crystal, -since, old[0], module, 0, 0))
                if abs(since - s.delay) < s.window and module > old[0]:                   # one of the two is delayed, not both
                    both[1].append((old[1], crystal, s.delay - since, old[0], module, 1, 0))
            for pair in both[0]:
                told.prompts += 1
                told.lead[pair[3]] += pair[2]
                told.lead[module] -= pair[2]
                told.led[pair[3]] += 1
                told.led[module] += 1
            told.delayeds += len(both[1])
            out += both[0] + both[1]
            oldest = self.held[self.next]
            told.misses += oldest is not None and _wrap(now - oldest[2]) < s.delay + s.window
            self.held[self.next] = (module, crystal, now)
            self.next = (self.next + 1) % DEEP
        copy = Counters(told.gate, told.prompts, told.delayeds, told.misses, told.singles.copy(), told.lead.copy(), told.led.copy())
        return np.array(out, FOUND) if out else np.zeros(0, FOUND), copy

    def close(self) -> None:
        pass


def _wrap(ticks: int) -> int:
    return (ticks + 2 ** 31) % 2 ** 32 - 2 ** 31


def open_core(folder: Path | None, model: str = "auto") -> Any:
    """``model``: hdl, python or auto (the HDL if it can be compiled here)."""
    if model not in ("auto", "hdl", "python"):
        raise ValueError(f"model: auto, hdl or python, not {model!r}")
    return PythonCore() if model == "python" or folder is None or model == "auto" and missing() else HdlCore(folder)


def photons(pairs: np.ndarray, singles: np.ndarray, seconds: float, clocks: np.ndarray, rng: np.random.Generator, around: int = 648, wide: int = 27, start: int = 0) -> np.ndarray:
    """The single photons of a short piece of time, as the modules send them: those of real `pairs` (petring.PAIR; their ``dt`` is without the clocks), and as many others that `singles` (counts/s of each
    crystal) comes out. ``clocks``: what each module's clock is ahead, ns. A tenth more come with an energy outside the window."""
    n = len(pairs)
    share = np.cumsum(singles)
    extra = rng.poisson(max(share[-1] * seconds - 2 * n, 0) if len(share) else 0)
    lost = rng.poisson(0.1 * (extra + 2 * n))
    alone = np.minimum(np.searchsorted(share, rng.random(extra + lost) * share[-1]), len(singles) - 1)
    when = rng.random(n) * seconds * 1e11
    time = np.concatenate([when, when - pairs["dt"], rng.random(extra + lost) * seconds * 1e11])
    crystal = np.concatenate([pairs["a"], pairs["b"], alone]).astype(np.int64)
    module = crystal % around // wide
    out = np.zeros(len(time), PHOTON)
    out["module"], out["crystal"] = module, crystal // around * wide + crystal % wide
    out["energy"] = np.clip(np.concatenate([rng.normal(511, 28, 2 * n + extra).clip(440, 640), rng.uniform(150, 430, lost)]), 0, 1023)
    ticks = np.rint(time).astype(np.int64)
    order = np.argsort(ticks, kind="stable")
    out["time"] = (ticks + np.rint(np.asarray(clocks)[module] * 100).astype(np.int64) + start) % 2 ** 32
    return out[order]
