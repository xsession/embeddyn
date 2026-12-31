"""The coordinator of the SPECT/CT on this computer: the same hybrid.c as in the chip, joined to a table, two scanners and an image computer that are simple.

    python bench.py              # an alignment scan and a patient, step by step, and all guards
    python bench.py guards       # only the guards

It needs a C compiler (cc). The heads are those of the project (parts/spect_gantry.py); the CT, its controllers and the images are only
as much as the coordinator sees of them. The real ones run in spect-ct.yaml.
"""
from __future__ import annotations

import ctypes as c
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[3]), str(HERE / "parts")]
from spect_gantry import SpectGantry  # noqa: E402

STATES = ("idle", "CT", "heads out", "table on its way", "heads in", "SPECT", "heads back", "images", "fault")
FAULTS = {name: 1 << n for n, name in enumerate(("CT", "table", "SPECT", "heads", "stopped", "late", "images", "misfit", "jump", "load", "alignment", "busy"))}
GUARD = {name: 1 << n for n, name in enumerate(("place", "load", "alignment", "misfit", "jump", "heads", "time"))}
u, f, f3, f2 = c.c_uint32, c.c_float, c.c_float * 3, c.c_float * 2


def _struct(name: str, fields: str) -> type:
    kinds = {"u": u, "f": f, "f2": f2, "f3": f3, "f33": f3 * 3}
    return type(name, (c.Structure,), {"_fields_": [(n, kinds[k]) for n, k in (item.split(":") for item in fields.split())]})


Settings = _struct("Settings", "magic:u guards:u align:f3 aligned:u zero:f within:f sag:f top:f gap:f out:f fit:f jump:f load:f speed:f")
In = _struct("In", "order:u capsules:u travel_wanted:f half:f2 chain:u stop:u reset:u load:f ct_state:u ct_fault:u ct_refused:u xray:u ct_table_order:u ct_table:f3 table_state:u table_fault:u travel:f height:f clear:u "
             "spect_state:u spect_scan:u angle:f radius:f2 ready:u failed:u ct_point:f33 spect_point:f33")
Out = _struct("Out", "ct_order:u ct_stop:u spect_order:u spect_go:u table_order:u table:f3 halt:u radius:f2 align:f3 aligned:u lift:f misfit:f state:u fault:u refused:u")
CAPSULES = ((-20.0, 60.0, 10.0), (0.0, -50.0, 45.0), (20.0, -10.0, -55.0))
OFF = (1.8, -1.2, 0.9)                                           # mm: how far the SPECT gantry is really mounted off the CT's axis
ZERO_CT, ZERO = 1260.0, 2560.0
_library: c.CDLL | None = None


def library() -> c.CDLL:
    global _library
    if _library is None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "hybrid.so"
            subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", target, HERE / "firmware/hybrid-l476/hybrid.c"], check=True)
            _library = c.CDLL(str(target))
            _library.hybrid_way.argtypes, _library.hybrid_way.restype = [f, c.c_void_p], f
    return _library


def sag(load: float, travel: float) -> float:
    """That of the table in embeddyn/mechatronics/imaging/table.py"""
    return 3.0 * (load + 30) / 165 * (max(travel, 0.0) / 2000) ** 3


class Bench:
    """`break_it(bench)` runs every millisecond after the logic: change what you like."""

    def __init__(self, guards: int = 127, align: tuple[float, ...] | None = OFF, load: float = 75.0) -> None:
        self.lib = library()                                     # it has statics: one bench at a time
        self.set = Settings(0, guards, f3(*(align or (0, 0, 0))), int(align is not None), ZERO, 0.5, 3 / 165, 30, 15, 330, 1.0, 2.0, 8, 150)
        self.lib.hybrid_init(c.byref(self.set))
        self.i, self.o = In(chain=1, load=load, height=800, travel=1140, table_state=1, spect_state=6, travel_wanted=ZERO, half=f2(170, 110)), Out()
        self.i.ct_table = f3(800, 1140, 150)
        self.gantry = SpectGantry(angle=0.0)
        self.drives = {"drive_a": 1.0, "drive_b": 1.0}
        self.i.radius = f2(330, 330)
        self.i.clear = 1
        self.travel, self.speed, self.goal, self.top, self.halted = 1140.0, 0.0, 1140.0, 150.0, False      # the true table
        self.seen = [0, 0, 0]                                    # orders of the CT, the table, the SPECT
        self.ct_time = self.nm_time = -1.0
        self.slip, self.lost, self.hang = 0.0, 0.0, set()        # mm of the first capsule between the scans; mm that the table's scale is wrong
        self.ct_at = self.nm_at = None
        self.time = 0.0
        self.rows: list[tuple] = []                              # time, state, travel, true height of the body, radius a, way a, radius b, way b, SPECT counts, load
        self.run(0.02)

    def go(self, capsules: bool = False) -> None:
        self.i.capsules, self.i.order = int(capsules), self.i.order + 1

    # -- the simple machines ---------------------------------------------------------------------------------------------------------------
    def _table(self) -> None:
        i, o = self.i, self.o
        if o.table_order != self.seen[1]:
            self.seen[1], self.goal, self.top = o.table_order, o.table[1], o.table[2]
        if o.halt:
            self.goal = self.travel
        way = self.goal - i.travel
        want = min(self.top, math.sqrt(1600 * abs(way))) * (1 if way > 0 else -1)
        self.speed += min(max(want - self.speed, -0.8), 0.8)
        if abs(way) < 0.05 and abs(self.speed) < 2:
            self.speed, i.table_state = 0.0, 1
        else:
            i.table_state = 4
        self.travel += self.speed * 1e-3
        i.travel = self.travel + self.lost

    def _ct(self) -> None:
        i, o = self.i, self.o
        if o.ct_order != self.seen[0]:
            self.seen[0], self.ct_time = o.ct_order, 0.0
            i.ct_state, i.ct_table_order = 1, i.ct_table_order + 1
            i.ct_table = f3(800, 1140, 150)
        if self.ct_time < 0:
            return
        self.ct_time += 1e-3
        if i.ct_state == 1 and self.ct_time > 0.5 and i.table_state == 1 and abs(i.travel - 1140) < 1:
            i.ct_state, i.ct_table_order = 5, i.ct_table_order + 1
            i.ct_table = f3(800, 1380, 33)
        i.xray = int(i.ct_state == 5 and i.travel > 1240)
        if i.xray and self.ct_at is None and i.travel >= ZERO_CT:
            self.ct_at = (self.travel - ZERO_CT - (i.travel - ZERO_CT), -sag(i.load, self.travel))       # x is by the table's word
        if i.ct_state == 5 and i.travel > 1375:
            i.ct_state, i.xray, self.ct_time = 0, 0, -1.0

    def _spect(self) -> None:
        i, o = self.i, self.o
        if "spect" in self.hang:
            return
        if not o.spect_go and i.spect_state == 3:
            i.spect_state, self.nm_time = 7, -1.0
        if o.spect_order != self.seen[2] and o.spect_go:
            self.seen[2], self.nm_time, i.spect_state, i.spect_scan = o.spect_order, 0.0, 3, i.spect_scan + 1
        if self.nm_time >= 0:
            if self.nm_time == 0 and self.gantry.angle > 0:     # back to the beginning first
                i.angle = self.gantry.angle = max(self.gantry.angle - 0.52e-3, 0.0)
                return
            self.nm_time += 1e-3
            i.angle = self.gantry.angle = min(self.turning * self.nm_time, math.pi)
            if self.nm_time > 3 and self.nm_at is None:
                self.nm_at = (self.travel - ZERO + OFF[0], OFF[1], -sag(i.load, self.travel) + OFF[2])
            if self.nm_time > math.pi / self.turning + 0.2:
                i.spect_state, self.nm_time = 6, -1.0
                self._images()

    def _images(self) -> None:
        i = self.i
        for n, at in enumerate(CAPSULES):
            i.ct_point[n] = f3(at[0] + self.ct_at[0], at[1], at[2] + self.ct_at[1])
            i.spect_point[n] = f3(*(a + b for a, b in zip((at[0] + self.slip * (n == 0), *at[1:]), self.nm_at)))
        i.ready += 1

    def _heads(self) -> None:
        i, o = self.i, self.o
        got = self.gantry.step(self.time, self.time + 1e-3, {"torque": 0.0, "brake": 0.0, "to_a": o.radius[0], "to_b": o.radius[1], **self.drives})
        i.radius, i.clear = f2(got["radius_a"] * 1000, got["radius_b"] * 1000), int(got["clear"])

    def run(self, seconds: float, break_it: Callable[["Bench"], None] = lambda b: None, until: Callable[["Bench"], bool] = lambda b: False) -> "Bench":
        for _ in range(round(seconds * 1000)):
            self.lib.hybrid_step(c.byref(self.i), c.byref(self.o))
            self._table()
            self._ct()
            self._spect()
            self._heads()
            break_it(self)
            i = self.i
            self.rows.append((self.time, self.o.state, self.travel, i.height - sag(i.load, self.travel), i.radius[0], self.lib.hybrid_way(i.angle, i.half), i.radius[1], self.lib.hybrid_way(i.angle + math.pi, i.half),
                              i.spect_state == 3, i.load))
            self.time += 1e-3
            if until(self):
                break
        return self

    def finish(self, seconds: float = 60.0, break_it: Callable[["Bench"], None] = lambda b: None) -> "Bench":
        return self.run(seconds, break_it, lambda b: self.time > 0.1 and self.o.state in (0, 8) and self.time - self.asked > 0.05)

    asked = 0.0
    turning = 0.3                                                # rad/s of the gantry

    def scan(self, capsules: bool = False, seconds: float = 60.0, break_it: Callable[["Bench"], None] = lambda b: None) -> "Bench":
        self.ct_at = self.nm_at = None
        self.asked = self.time
        self.go(capsules)
        return self.finish(seconds, break_it)

    @property
    def state(self) -> str:
        return STATES[self.o.state]

    def faults(self) -> set[str]:
        return {name for name, bit in FAULTS.items() if (self.o.fault | self.o.refused) & bit}

    def wrong(self) -> float:
        """mm between the alignment table and the truth, the largest axis"""
        return max(abs(a - b) for a, b in zip(self.o.align, OFF))

    def fused_wrong(self) -> float:
        """mm that the last pair of images misses each other"""
        if self.nm_at is None or self.o.state == 8:
            return 0.0
        used = (self.i.travel - ZERO + self.o.align[0], self.o.align[1], self.o.lift + self.o.align[2])
        true = (self.nm_at[0] - self.ct_at[0], self.nm_at[1], self.nm_at[2] - self.ct_at[1])
        return max(abs(a - b) for a, b in zip(used, true))


# -- the guards ------------------------------------------------------------------------------------------------------------------------------
def _counting(b: Bench) -> list[tuple]:
    return [r for r in b.rows if r[8]]


def _pushed(b: Bench) -> None:                                   # somebody leans on the tabletop: its brake slips, the scale sees it
    if b.o.state == 5 and b.nm_time > 1:
        b.travel += 0.002
        b.goal = b.travel + b.lost


def _gets_up(b: Bench) -> None:
    if b.o.state == 3:
        b.i.load = 35.0


def _runaway(b: Bench) -> None:
    if b.o.state == 5 and b.nm_time > 1:
        b.drives["drive_a"] = -1.0 if b.o.spect_go else 1.0      # without power for the gantry the head goes back


def _no_answer(b: Bench) -> None:
    b.drives["drive_b"] = 0.0


def _deaf(b: Bench) -> None:
    b.hang.add("spect")


def _slides(b: Bench) -> None:
    b.slip = 6.0


def _scale(b: Bench) -> None:                                    # after the CT the table's scale is 4 mm wrong
    b.lost = 4.0 if b.o.state >= 2 else b.lost


# guard: (what goes wrong, alignment before, capsules, what breaks, what is measured, harmless below, harm above, unit)
GUARDS: dict[str, tuple] = {
    "place": ("somebody pushes the tabletop", OFF, False, _pushed, lambda b: max((r[2] for r in _counting(b)), default=0) - min((r[2] for r in _counting(b)), default=0), 0.7, 5, "mm of motion while it counts"),
    "load": ("40 kg less on the table after the CT", OFF, False, _gets_up, lambda b: 75 - min((r[9] for r in _counting(b)), default=75), 1, 30, "kg missing while it counts"),
    "alignment": ("nobody has measured the alignment", None, False, lambda b: None, Bench.fused_wrong, 0.1, 1.5, "mm between the images"),
    "misfit": ("a capsule slides between the scans", OFF, True, _slides, Bench.wrong, 0.05, 1.8, "mm that the new table is wrong"),
    "jump": ("the table's scale loses 4 mm", OFF, True, _scale, Bench.wrong, 0.05, 3.5, "mm that the new table is wrong"),
    "heads": ("a head runs towards the body", OFF, False, _runaway, lambda b: max((r[5] - r[4] for r in _counting(b)), default=0), -5, 5, "mm that the head is in the body"),
    "time": ("a head's drive has no power", OFF, False, _no_answer, lambda b: b.time - b.asked - next(r[0] for r in b.rows if r[1] == 4), 11, 30, "s of waiting"),
    "time, deaf": ("the SPECT gantry does not hear the order", OFF, False, _deaf, lambda b: b.time - b.asked - next(r[0] for r in b.rows if r[1] == 5), 1.1, 30, "s of waiting"),
}


WORDS = {"place": "table", "time": "late", "time, deaf": "SPECT"}                       # what the coordinator calls it, where that is not the guard's name


def try_guard(key: str, working: str) -> tuple[set[str], float]:
    """`working`: "alone" (every other guard is off), "none" or "all": (who complained, what was measured)."""
    _, align, capsules, fault, measure, *_ = GUARDS[key]
    b = Bench({"alone": GUARD[key.split(",")[0]], "none": 0, "all": 127}[working], align)
    b.scan(capsules, 60, fault)
    return b.faults(), float(measure(b))


def show_guards() -> bool:
    good = True
    names = WORDS
    clean = Bench().scan()
    if clean.faults() or clean.state != "idle":
        print("a scan without any fault is stopped:", clean.faults())
        good = False
    print(f"{'guard':11}{'fault':42}{'alone':>8}{'none':>8}{'all':>8}  measured")
    for key, (what, *_, harmless, harm, unit) in GUARDS.items():
        (seen, alone), (_, none), (_, together) = (try_guard(key, how) for how in ("alone", "none", "all"))
        ok = names.get(key, key) in seen and alone <= harmless and none >= harm and together <= harmless
        good &= ok
        print(f"{key:11}{what:42}{alone:8.2f}{none:8.2f}{together:8.2f}  {unit}{'' if ok else f'   <-- NOT AS EXPECTED {seen}'}", flush=True)
    return good


def main() -> int:
    if "guards" not in sys.argv[1:]:
        bench = Bench(align=None, load=0.0)
        for capsules in (True, False):
            before = None
            bench.i.load = 0.0 if capsules else 75.0
            bench.asked, bench.ct_at, bench.nm_at = bench.time, None, None
            bench.go(capsules)
            while bench.time - bench.asked < 60 and not (bench.o.state in (0, 8) and bench.time - bench.asked > 0.05):
                bench.run(0.001)
                if bench.state != before:
                    before = bench.state
                    print(f"{bench.time:7.2f} s  {before:17} table {bench.travel:7.1f} mm, heads {bench.i.radius[0]:5.1f} {bench.i.radius[1]:5.1f} mm")
            print("alignment", [round(a, 3) for a in bench.o.align], f"body {bench.o.lift:.2f} mm higher than in the CT; the images miss each other by {bench.fused_wrong():.3f} mm", bench.faults() or "")
    return 0 if show_guards() else 1


if __name__ == "__main__":
    sys.exit(main())
