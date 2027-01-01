"""The scan controller of the PET on this computer: the same pet.c as in the chip, joined to a table, a ring of 24 modules and an image computer that are simple.

    python bench.py              # a scan of three beds, step by step, and all guards
    python bench.py guards       # only the guards
    python bench.py image        # the chest with the ring of the project, and its image: some minutes

It needs a C compiler (cc). For the guards the ring only counts: every module so many photons and pairs each millisecond. For the image it is that of the project, with
the coincidence logic; only the three chips are missing, and the table is simple.
"""
from __future__ import annotations

import ctypes as c
import math
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
MODULES = 24
STATES = ("idle", "table moves", "counts", "image", "fault")
FAULTS = {name: 1 << n for n, name in enumerate(("table", "modules", "clock", "hot", "stopped", "late", "image", "service", "busy"))}
GUARD = {name: 1 << n for n, name in enumerate(("place", "modules", "clock", "voltage", "hot", "time", "service"))}
ALL = 127
u, f, f3 = c.c_uint32, c.c_float, c.c_float * 3


def _struct(name: str, fields: str) -> type:
    kinds = {"u": u, "f": f, "f3": f3}
    return type(name, (c.Structure,), {"_fields_": [(n, kinds[k]) for n, k in (item.split(":") for item in fields.split())]})


Settings = _struct("Settings", "magic:u guards:u align:f3 zero:f place_ct:f within:f sag:f top:f speed:f quiet:f loud:f spare:u clock:f bias:f rise:f hot:f look:f")
In = _struct("In", "order:u beds:u first:f step:f seconds:f height:f chain:u stop:u reset:u gate:u load:f table_state:u table_fault:u travel:f lift:f serviced:u detector:u shown:u singles:u led:u lead:f warm:f "
             "ready:u failed:u")
Out = _struct("Out", "table_order:u table:f3 halt:u arm:u table_ok:u clear:u use:u show:u bias:f bed:u counted:f lift:f worst:f images:u state:u fault:u refused:u")
_library: c.CDLL | None = None


def library() -> c.CDLL:
    global _library
    if _library is None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "pet.so"
            subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", target, HERE / "firmware/pet-l476/pet.c"], check=True)
            _library = c.CDLL(str(target))
    return _library


def sag(load: float, travel: float) -> float:
    """That of the table in embeddyn/mechatronics/imaging/table.py"""
    return 3.0 * (load + 30) / 165 * (max(travel, 0.0) / 2000) ** 3


class Bench:
    """`break_it(bench)` runs every millisecond after the logic: change what you like."""

    def __init__(self, guards: int = ALL, load: float = 75.0, warm: float = 25.0, seed: int = 1) -> None:
        self.lib, self.random = library(), random.Random(seed)   # the library has statics: one bench at a time
        self.set = Settings(0, guards, f3(), 1910, 800 - sag(75, 1260), 0.5, 3 / 165, 30, 150, 0.2, 4, 1, 0.35, 28.0, 0.021, 35, 0.5)
        self.lib.pet_init(c.byref(self.set))
        self.i = In(beds=3, first=1810, step=100, seconds=2.0, height=800, chain=1, load=load, table_state=1, travel=1700, lift=800, serviced=7, detector=7)
        self.o = Out()
        self.travel, self.speed, self.goal, self.top = 1700.0, 0.0, 1700.0, 150.0                       # the true table
        self.lost = 0.0                                          # mm that the table's scale is wrong
        self.temperature, self.voltage = [warm] * MODULES, [28.0] * MODULES
        self.late = [0.0] * MODULES                              # ns that each module's clock is off its table
        self.pace = [1.0] * MODULES                              # how much each module counts against its usual
        self.singles, self.led, self.lead = [0.0] * MODULES, [0.0] * MODULES, [0.0] * MODULES
        self.table_seen = self.clear_seen = self.images_seen = 0
        self.asked: list[int] = [0, 0, 0]                        # the processor answers two steps later
        self.hang: set[str] = set()
        self.time = 0.0
        self.rows: list[tuple] = []                              # time, state, bed, travel, counts now, how much is counted of what should be, warmest module that counts
        self.run(0.02)

    # -- the simple machines ---------------------------------------------------------------------------------------------------------------
    def _table(self) -> None:
        i, o = self.i, self.o
        if o.table_order != self.table_seen:
            self.table_seen, self.goal, self.top = o.table_order, o.table[1], o.table[2]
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

    def light(self, n: int) -> float:
        """What a module counts against its usual: SiPMs give 3 % less light for each degree, and 14 % more for each 0.1 V; the window then cuts off a part of the 511 keV."""
        height = 1 - 0.03 * (self.temperature[n] - 25) + 0.03 / 0.021 * (self.voltage[n] - 28.0)
        width = 511 * height * 0.13 / 2.3548
        part = 0.5 * (math.erf((650 - 511 * height) / width / math.sqrt(2)) - math.erf((435 - 511 * height) / width / math.sqrt(2)))
        return part / 0.9964 * self.pace[n]

    def _ring(self) -> None:
        i, o = self.i, self.o
        i.gate = int(o.arm and o.table_ok and i.chain and "processor" not in self.hang)
        if o.clear != self.clear_seen:
            self.clear_seen = o.clear
            self.singles, self.led, self.lead = [0.0] * MODULES, [0.0] * MODULES, [0.0] * MODULES
        if i.gate:
            for n in range(MODULES):
                much = self.light(n) * (o.use >> n & 1)
                self.singles[n] += 40 * much                     # in the tenth of the time in which the logic is emulated
                new = 0.85 * much
                self.led[n] += new
                self.lead[n] += new * (0.4 * math.cos(2 * math.pi * n / MODULES) + self.late[n]) + self.random.gauss(0, 1.0) * math.sqrt(new)      # the body lies beside the middle
        if o.show:
            self.voltage[o.show - 1] = o.bias or 28.0
        self.asked = [*self.asked[1:], o.show]
        i.shown = self.asked[0]
        if i.shown:
            n = i.shown - 1
            i.singles, i.led, i.lead, i.warm = int(self.singles[n]), int(self.led[n]), self.lead[n], self.temperature[n]

    def _images(self) -> None:
        if self.o.images != self.images_seen and "images" not in self.hang:
            self.images_seen = self.o.images
            self.i.ready += 1

    def run(self, seconds: float, break_it: Callable[["Bench"], None] = lambda b: None, until: Callable[["Bench"], bool] = lambda b: False) -> "Bench":
        for _ in range(round(seconds * 1000)):
            self.lib.pet_step(c.byref(self.i), c.byref(self.o))
            self._table()
            self._ring()
            self._images()
            break_it(self)
            i, o = self.i, self.o
            using = [n for n in range(MODULES) if o.use >> n & 1]
            counted = sum(self.light(n) for n in using) / max(len(using), 1) if i.gate else 0.0
            self.rows.append((self.time, o.state, o.bed, self.travel, i.gate, counted, max(self.temperature)))
            self.time += 1e-3
            if until(self):
                break
        return self

    def scan(self, seconds: float = 40.0, break_it: Callable[["Bench"], None] = lambda b: None) -> "Bench":
        self.i.order += 1
        begin = self.time
        return self.run(seconds, break_it, lambda b: self.time > begin + 0.05 and self.o.state in (0, 4))

    @property
    def state(self) -> str:
        return STATES[self.o.state]

    def faults(self) -> set[str]:
        return {name for name, bit in FAULTS.items() if (self.o.fault | self.o.refused) & bit}

    def missing(self) -> list[int]:
        return [n + 1 for n in range(MODULES) if not self.o.use >> n & 1]


class RingBench(Bench):
    """The same controller with the ring of the project (imaging/petscanner.py). ``broken``: the ring's own faults, and the cooling."""

    def __init__(self, ring: Any, broken: dict[str, float] | None = None, **more: Any) -> None:
        self.ring, self.scan_event = ring, None
        self.broken = {"water": 18.0, "flow": 1.0, "silent": 0.0, "clock_error": 0.0, "hangs": 0.0, "moved": 0.0, **(broken or {})}
        self.started = False
        super().__init__(**more)

    def _ring(self) -> None:
        i, o = self.i, self.o
        values = {**{name: float(getattr(o, name)) for name in ("arm", "table_ok", "clear", "use", "show", "bias", "bed", "images", "fault")}, "chain": i.chain, "top": self.travel, "height": 800.0,
                  "sag": sag(i.load, self.travel), "said_travel": i.travel, "said_lift": o.lift, **self.broken}
        if not self.started:
            self.ring.start(values)
            self.started = True
        got = self.ring.step(self.time, self.time + 1e-3, values)
        for name in ("gate", "shown", "singles", "led", "detector", "serviced"):
            setattr(i, name, int(got[name]))
        i.lead, i.warm = got["lead"], got["warm"]
        self.scan_event = next((what for _, port, what in self.ring.pop_events() if port == "scan"), self.scan_event)

    def light(self, n: int) -> float:
        return 1.0                                               # the ring knows


def ring_scan(subject: str = "chest", beds: int = 2, first: float = 1870.0, step: float = 80.0, seconds: float = 2.5, broken: dict[str, float] | None = None, after: tuple[int, float] | None = None, guards: int = ALL,
              **settings: Any) -> RingBench:
    """A whole scan with the ring of the project. ``after`` (bed, s): `broken` begins there and not at once."""
    from embeddyn.mechatronics.imaging.petscanner import PetScanner
    ring = PetScanner(subject, **{"hdl": str(HERE / "fpga"), "off_x": -1.4, "off_y": 0.8, "off_z": 1.1, **settings})
    b = RingBench(ring, None if after else broken, guards=guards)
    b.i.beds, b.i.first, b.i.step, b.i.seconds = beds, first, step, seconds

    def later(b: Bench) -> None:
        if after and b.o.state == 2 and (b.o.bed, b.o.counted) >= after:
            b.broken.update(broken or {})      # type: ignore[attr-defined]
    try:
        b.scan(break_it=later)
    finally:
        ring.stop()
    return b


# -- the guards ------------------------------------------------------------------------------------------------------------------------------
def _moved(b: Bench) -> float:
    """mm that the body moved while a bed was counted"""
    most = 0.0
    for bed in (1, 2, 3):
        at = [r[3] for r in b.rows if r[4] and r[2] == bed]
        most = max(most, max(at) - min(at)) if at else most
    return most


def _pushed(b: Bench) -> None:                                   # somebody leans on the tabletop, and its brake slips
    if b.o.state == 2 and b.o.bed == 2:
        b.travel += 0.004
        b.goal = b.travel + b.lost


def _dies(b: Bench) -> None:
    if b.o.bed == 2:
        b.pace[4] = 0.0


def _many_die(b: Bench) -> None:
    if b.o.bed == 2:
        b.pace[4:8] = [0.0] * 4


def _jumps(b: Bench) -> None:
    if b.o.bed == 2:
        b.late[9] = 1.5


def _jumps_beside(b: Bench) -> None:
    _dies(b)                                                     # module 5
    if b.o.bed == 3:                                             # when the dead one is left out already
        b.late[3] = 0.6                                          # its neighbour; by half as much it would not be noticed


def _warms(top: float) -> Callable[[Bench], None]:
    def go(b: Bench) -> None:
        b.temperature = [min(t + 0.004, top) for t in b.temperature]
    return go


def _deaf(b: Bench) -> None:
    b.hang.add("processor")


# name: (what goes wrong, which guard sees it, the harm: from what the machines did, not from what the controller says, more than this is harm, how it should end)
TRIALS: dict[str, tuple] = {
    "table slips": (_pushed, "place", _moved, 1.0, {"table"}),
    "a module dies": (_dies, "modules", lambda b: float(b.pace[4] == 0 and 5 not in b.missing()), 0.5, set()),
    "four modules die": (_many_die, "modules", lambda b: float(b.o.state == 0), 0.5, {"modules"}),
    "a clock jumps": (_jumps, "clock", lambda b: float(b.o.state == 0), 0.5, {"clock"}),
    "a clock beside a dead module": (_jumps_beside, "clock", lambda b: float(b.o.state == 0), 0.5, {"clock"}),
    "the room warms": (_warms(31.0), "voltage", lambda b: 1 - min(r[5] for r in b.rows if r[4]), 0.05, set()),
    "cooling fails": (_warms(60.0), "hot", lambda b: max(r[6] for r in b.rows), 45.0, {"hot"}),
    "the processor is deaf": (_deaf, "time", lambda b: b.time, 30.0, {"late"}),
    "other detector": (lambda b: setattr(b.i, "detector", 8), "service", lambda b: float(b.o.state == 0 and any(r[4] for r in b.rows)), 0.5, {"service"}),
}


def trial(name: str, guards: int) -> tuple[Bench, float, bool]:
    """(the bench after it, the harm, whether that is too much)"""
    wrong, _, harm, most, _ = TRIALS[name]
    b = Bench(guards)
    wrong(b)
    b.scan(break_it=wrong)
    much = float(harm(b))
    return b, much, much > most


def main(only_guards: bool = False) -> int:
    if not only_guards:
        b = Bench()
        b.scan()
        before = None
        for time, state, bed, travel, *_ in b.rows:
            if (state, bed) != before:
                print(f"{time:7.2f} s  {STATES[state]:12} bed {bed}  table {travel:7.1f} mm")
                before = (state, bed)
        print(f"faults: {b.faults() or 'none'}; clocks agree within {b.o.worst:.2f} ns; the body moved {_moved(b):.3f} mm while a bed was counted\n")
    bad = 0
    print(f"{'what goes wrong':30}{'without guards':>16}{'only its guard':>16}{'all guards':>12}   ends with")
    for name, (_, guard, _, _, ends) in TRIALS.items():
        none, alone, every = trial(name, 0), trial(name, GUARD[guard]), trial(name, ALL)
        fine = none[2] and not alone[2] and not every[2] and every[0].faults() == ends
        bad += not fine
        print(f"{name:30}{none[1]:16.2f}{alone[1]:16.2f}{every[1]:12.2f}   {', '.join(sorted(every[0].faults())) or 'the image'}{'' if fine else '   NOT AS IT SHOULD BE'}")
    return bad


def image() -> int:
    from embeddyn.mechatronics.imaging import petfile
    from embeddyn.mechatronics.imaging.petbody import CtMap
    b = ring_scan(name="pet-bench")
    if b.scan_event is None or not b.scan_event["complete"]:
        print(f"no whole scan: {b.faults()}")
        return 1
    folder = Path(b.scan_event["folder"])
    print(f"counted; now the image in {folder}")
    petfile.make_image(folder, CtMap.load(HERE / "ct/chest.npz"), (-1.4, 0.8, 1.1))
    print(folder / "image.png")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[3]))
    raise SystemExit(image() if "image" in sys.argv[1:] else main("guards" in sys.argv[1:]))
