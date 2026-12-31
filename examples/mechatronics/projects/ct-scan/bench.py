"""Both controllers of the CT on this computer: the same scan.c and generator.c as in the chips, joined to the same gantry and to a simple table.

    python bench.py              # a scan step by step, and all guards
    python bench.py guards       # only the guards

It needs a C compiler (cc). The logic of the FPGA is its Verilog when Verilator is there (``--hdl``), else the same rules in Python, which is
faster. What it cannot show is the chips themselves: that is what ct-scan.yaml is for.
"""
from __future__ import annotations

import ctypes as c
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
from embeddyn.mechatronics.imaging.ctcore import TRIPS  # noqa: E402
from embeddyn.mechatronics.imaging.ctscanner import CtGantry  # noqa: E402

STATES = ("idle", "prepare", "approach", "ready", "run-up", "expose", "run-down", "fault")
SCAN = {"table": 1, "speed": 2, "protocol": 4, "time": 8}
FPGA = {name: 1 << n for n, name in enumerate(TRIPS)}
TUBE = {"voltage": 1, "current": 2, "arcs": 4, "anode": 8, "heat": 16, "unasked": 32, "range": 64, "long": 128}
SCAN_FAULTS = {"speed": 1, "table": 2, "generator": 4, "FPGA": 8, "stopped": 16, "no X-rays": 32, "protocol": 64, "time": 128, "busy": 256}
u, f = c.c_uint32, c.c_float


def _struct(name: str, **fields: type) -> type:
    return type(name, (c.Structure,), {"_fields_": list(fields.items())})


def _of(kind: type, names: str) -> dict[str, type]:
    return dict.fromkeys(names.split(), kind)


Protocol = _struct("Protocol", **_of(f, "kv ma turns pitch from_ length"))
ScanSettings = _struct("ScanSettings", magic=u, guards=u, fpga_guards=u, **_of(f, "torque_max table_within lead height"))
ScanIn = _struct("ScanIn", speed=f, **_of(u, "homed locked speed_ok xray done trip taken chain generator generator_fault"), travel=f, **_of(u, "table_state table_fault stop reset order"), wanted=Protocol)
ScanOut = _struct("ScanOut", torque=f, speed_set=f, **_of(u, "arm start clear table_ok views guards"), longest=f, prepare=u, kv=f, ma=f, table_order=u, **_of(f, "table_height table_travel table_speed"), **_of(u, "state fault refused"), off=f, halt=u)
TubeSettings = _struct("TubeSettings", magic=u, guards=u, kv_within=f, ma_within=f, arcs_max=u, heat_max=f, longest=f)
TubeIn = _struct("TubeIn", prepare=u, xray=u, **_of(f, "kv_wanted ma_wanted kv ma anode"), reset=u)
TubeOut = _struct("TubeOut", kv=f, heating=f, **_of(u, "anode ready state fault arcs"), heat=f)
_library: c.CDLL | None = None


def library() -> c.CDLL:
    global _library
    if _library is None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "ct.so"
            subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", target, HERE / "firmware/scan-l476/scan.c", HERE / "firmware/generator-l476/generator.c", "-lm"], check=True)
            _library = c.CDLL(str(target))
            _library.generator_init.argtypes = [c.c_void_p, c.c_float]
    return _library


class Table:
    """The patient table as its controller shows it: goes to a place evenly, 800 mm/s2."""

    def __init__(self, travel: float) -> None:
        self.travel = self.to = travel
        self.speed = self.top = 0.0
        self.order, self.wrong, self.state = 0, 1.0, 1           # wrong: its real speed is so much of what it should be

    def step(self, dt: float) -> None:
        way = self.to - self.travel
        want = min(self.top, (2 * 800 * abs(way)) ** 0.5) * (1 if way > 0 else -1) * self.wrong
        self.speed += min(max(want - self.speed, -800 * dt), 800 * dt)
        if abs(way) < 0.05 and abs(self.speed) < 2:
            self.travel, self.speed, self.state = self.to, 0.0, 1
        else:
            self.travel += self.speed * dt
            self.state = 4


class Bench:
    """`break_it(bench)` runs every millisecond after the logic: change what you like."""

    def __init__(self, scan: int = 15, fpga: int = 0x3FF, tube: int = 255, speed: float = 1.95, travel: float = 640.0, heat: float = 5.0, model: str = "python", **gantry: object) -> None:
        # a second object of the library's statics is not possible: one bench at a time
        self.lib = library()
        self.gantry = CtGantry(speed=speed, heat=heat, model=model, hdl=str(HERE / "fpga"), **{"record": 0, "workers": 0, "image": 0, **gantry})
        self.table = Table(travel)
        self.set_scan, self.set_tube = ScanSettings(0, scan, fpga, 480, 1.0, 40, 800), TubeSettings(0, tube, 0.05, 0.2, 3, 90, 60)
        self.lib.scan_init(c.byref(self.set_scan))
        self.lib.generator_init(c.byref(self.set_tube), heat)
        self.scan_in, self.scan, self.tube_in, self.tube = ScanIn(chain=1), ScanOut(), TubeIn(), TubeOut()
        self.lines = dict.fromkeys(CtGantry.inputs, 0.0) | {"chain": 1.0, "height": 800.0}
        self.out = dict(self.gantry.given)
        self.gantry.start(self.lines)
        self.time, self.lit, self.hang = 0.0, 0.0, set()          # lit: s of X-rays
        self.rows: list[tuple] = []                              # time, state, speed, travel, xray, kV, mA, off
        self.run(0.02)

    def go(self, kv: float = 120, ma: float = 200, turns: float = 2.0, pitch: float = 1.375, start: float = 700, length: float = 40) -> None:
        self.scan_in.wanted = Protocol(kv, ma, turns, pitch, start, length)
        self.scan_in.order += 1

    def run(self, seconds: float, break_it: Callable[["Bench"], None] = lambda bench: None, until: Callable[["Bench"], bool] = lambda bench: False) -> "Bench":
        for _ in range(round(seconds * 1000)):
            a, b, o, t, line = self.scan_in, self.tube_in, self.out, self.table, self.lines
            for name in ("homed", "locked", "speed_ok", "xray", "done", "trip", "taken"):
                setattr(a, name, int(o[name]))
            a.speed, a.chain, a.generator, a.generator_fault, a.travel, a.table_state = o["speed"], int(line["chain"]), self.tube.ready, self.tube.fault, t.travel, t.state
            b.prepare, b.xray, b.kv_wanted, b.ma_wanted, b.kv, b.ma, b.anode, b.reset = self.scan.prepare, int(o["xray"]), self.scan.kv, self.scan.ma, o["kv"], o["ma"], o["anode"], a.reset
            if "scan" not in self.hang:
                self.lib.scan_step(c.byref(a), c.byref(self.scan))
            if "tube" not in self.hang:
                self.lib.generator_step(c.byref(b), c.byref(self.tube))
            s, g = self.scan, self.tube
            if s.table_order != t.order:
                t.order, t.to, t.top = s.table_order, s.table_travel, s.table_speed
            line.update(torque=s.torque, anode_on=g.anode, kv_ref=g.kv, heating=g.heating, generator_ready=g.ready, arm=s.arm, start=s.start, reset=s.clear, table_ok=s.table_ok, views=s.views, longest=s.longest, speed_set=s.speed_set, guards=s.guards)
            if s.halt:
                t.to, t.wrong = t.travel + t.speed * abs(t.speed) / 1600, 1.0
            break_it(self)
            t.step(1e-3)
            line.update(top=t.travel, said_travel=t.travel)
            self.out = dict(self.gantry.step(self.time, self.time + 1e-3, dict(line)))
            self.time += 1e-3
            self.lit += 1e-3 * (self.gantry.tube.kv > 20)
            self.rows.append((self.time, s.state, self.gantry.rotor.speed, t.travel, o["xray"], self.gantry.tube.kv, self.gantry.tube.ma, s.off))
            if until(self):
                break
        return self

    @property
    def state(self) -> str:
        return STATES[self.scan.state]

    def names(self, bits: int, names: dict[str, int]) -> set[str]:
        return {n for n, bit in names.items() if bits & bit}

    def faults(self) -> dict[str, set[str]]:
        return {"scan": self.names(self.scan.fault | self.scan.refused, SCAN_FAULTS), "fpga": self.names(int(self.out["trip"]), FPGA), "tube": self.names(self.tube.fault, TUBE)}


# -- the guards ------------------------------------------------------------------------------------------------------------------
def _expose(b: Bench) -> bool:
    return b.scan.state == 5 and b.out["taken"] > 300


def _line(name: str, value: float) -> Callable[[Bench], None]:
    return lambda b: b.lines.update({name: value})


def _drag(b: Bench) -> None:
    b.gantry.rotor.speed -= 0.0002                               # 0.2 turns/s in a second: a bearing seizes


def _slow_table(b: Bench) -> None:
    b.table.wrong = 0.8


def _door(b: Bench) -> None:
    b.hang.add("scan")
    b.lines["chain"] = 0.0


def _once(name: str) -> Callable[[Bench], None]:
    return lambda b: b.lines.update({name: float(b.time < b.broken + 0.003)})


def _stuck_views(b: Bench) -> None:                              # the FPGA has the wrong number of views
    b.lines["views"] = 60000.0


def _arcs(b: Bench) -> None:
    b.lines["arc"] = float(int(b.time * 1000) % 20 < 2)


def _heating(b: Bench) -> None:
    b.lines["heating"] += 0.25


def _anode(b: Bench) -> None:
    b.lines["anode_on"] = 0.0
    b.gantry.tube.anode *= 0.985


def _meter(b: Bench) -> None:                                    # the inverter gives 12 % less than it is told
    b.lines["kv_ref"] *= 0.88


def _leak(b: Bench) -> None:
    b.gantry.tube.kv = 60.0                                      # the inverter's switch has failed: voltage with the line down


def after(b: Bench) -> float:
    """ms of X-rays after the fault"""
    return (b.lit - b.lit_before) * 1000


# guard: (what goes wrong, settings, protocol, what breaks, whether it breaks during the exposure, what is measured, harmless below, harm above, unit)
GUARDS: dict[tuple[str, str], tuple] = {
    ("scan", "table"): ("the table runs 20 % too slow", {}, {}, _slow_table, True, lambda b: max(abs(r[7]) for r in b.rows if r[4]), 1.3, 4, "mm off the plan with X-rays on"),
    ("scan", "speed"): ("the rotor slows down", {}, {}, _drag, True, after, 260, 500, "ms of X-rays after it"),
    ("scan", "protocol"): ("600 mA asked for", {}, {"ma": 600}, lambda b: None, False, lambda b: max(r[6] for r in b.rows), 1, 450, "mA in the tube"),
    ("scan", "time"): ("the FPGA has a wrong number of views", {}, {}, _stuck_views, True, after, 1550, 2000, "ms of X-rays after it"),
    ("fpga", "rotor speed"): ("the rotor slows down", {}, {}, _drag, True, after, 160, 500, "ms of X-rays after it"),
    ("fpga", "encoder"): ("the encoder loses 3 views", {}, {}, _once("lose"), True, after, 3, 500, "ms of X-rays after it"),
    ("fpga", "table"): ("the table's line falls", {}, {}, _line("table_ok", 0.0), True, after, 3, 500, "ms of X-rays after it"),
    ("fpga", "safety chain"): ("the door opens, the program hangs", {}, {}, _door, True, after, 3, 500, "ms of X-rays after it"),
    ("fpga", "data link"): ("the slip ring loses the data", {}, {}, lambda b: setattr(b.gantry.settings, "link_ok", 0), True, after, 3, 500, "ms of X-rays after it"),
    ("fpga", "generator"): ("the generator takes its line back", {}, {}, _line("generator_ready", 0.0), True, after, 3, 500, "ms of X-rays after it"),
    ("fpga", "backup timer"): ("the FPGA has a wrong number of views", {}, {}, _stuck_views, True, after, 1600, 2000, "ms of X-rays after it"),
    ("fpga", "miscounted turn"): ("the encoder loses 3 views", {}, {}, _once("lose"), True, after, 510, 600, "ms of X-rays after it"),
    ("tube", "voltage"): ("the inverter gives 12 % too little", {}, {}, _meter, True, after, 12, 500, "ms of X-rays after it"),
    ("tube", "current"): ("the filament is heated too much", {}, {}, _heating, True, after, 700, 900, "ms of X-rays after it"),
    ("tube", "arcs"): ("the tube arcs again and again", {}, {}, _arcs, True, after, 100, 500, "ms of X-rays after it"),
    ("tube", "anode"): ("the anode stops", {}, {}, _anode, True, after, 15, 500, "ms of X-rays after it"),
    ("tube", "heat"): ("the anode is nearly too hot", {"heat": 89.9}, {}, lambda b: None, False, lambda b: b.lit * 1000, 1, 800, "ms of X-rays"),
    ("tube", "range"): ("600 mA asked for", {}, {"ma": 600}, lambda b: None, False, lambda b: max(r[6] for r in b.rows), 1, 450, "mA in the tube"),
    ("tube", "long"): ("everything goes on too long", {}, {}, _stuck_views, True, after, 2900, 2990, "ms of X-rays after it"),
    ("tube", "unasked"): ("voltage while the line is down", {}, None, _leak, False, lambda b: 1.0 - (b.tube.state == 4), 0.5, 0.9, "1: nobody notices"),
}


SILENT = {("tube", "heat"), ("scan", "table")}                    # the first waits until the anode is cooler; the second lets the FPGA's line fall, which complains


def try_guard(key: tuple[str, str], working: str) -> tuple[dict[str, set[str]], float]:
    """`working`: "alone" (every other guard is off), "none" or "all": (who complained, what was measured)."""
    _, settings, protocol, fault, during, measure, *_ = GUARDS[key]
    bits = {"scan": 0, "fpga": 0, "tube": 0}
    if working == "all":
        bits = {"scan": 15, "fpga": 0x3FF, "tube": 255}
    elif working == "alone":
        bits[key[0]] = {"scan": SCAN, "fpga": FPGA, "tube": TUBE}[key[0]][key[1]]
        if key[1] == "miscounted turn":
            bits["fpga"] |= 1 << 9                               # the comparison itself
        if key == ("scan", "table"):
            bits["fpga"] |= FPGA["table"]                        # the line on which it says so
    b = Bench(**bits, **settings)
    if key[1] == "long":
        b.set_tube.longest = 3.0
    if protocol is not None:
        b.go(**protocol)
    if during:
        b.run(8, until=_expose)
        if not _expose(b):
            raise RuntimeError(f"{key}, {working}: no exposure, {b.state} {b.faults()}")
    b.broken, b.lit_before = b.time, b.lit
    b.run(3.0 if key[1] in ("time", "backup timer", "long") else 1.6 if during or protocol is None else 5.0, fault)
    return b.faults(), measure(b)


def _all(key: tuple[str, str]) -> tuple:
    (seen, alone), (_, none), (_, together) = (try_guard(key, how) for how in ("alone", "none", "all"))
    return key, seen, alone, none, together


def show_guards() -> bool:
    good = True
    print(f"{'guard':22}{'fault':40}{'alone':>9}{'none':>9}{'all':>9}  measured")
    with ProcessPoolExecutor(6) as pool:
        for key, seen, alone, none, together in pool.map(_all, GUARDS):
            what, *_, harmless, harm, unit = GUARDS[key]
            ok = (key[1] in seen[key[0]] or key in SILENT) and alone <= harmless and none >= harm and together <= harmless
            good &= ok
            print(f"{' '.join(key):22}{what:40}{alone:9.1f}{none:9.1f}{together:9.1f}  {unit}{'' if ok else f'   <-- NOT AS EXPECTED {seen}'}", flush=True)
    return good


def main() -> int:
    if "guards" not in sys.argv[1:]:
        bench = Bench(model="auto" if "--hdl" in sys.argv else "python")
        print("logic of the FPGA:", bench.gantry.core.kind)
        bench.go()
        state = None
        while bench.time < 12 and not (state == "run-down" and bench.state == "idle"):
            bench.run(0.001)
            if bench.state != state:
                state = bench.state
                print(f"{bench.time:7.3f} s  {state:10} rotor {bench.gantry.rotor.speed:.3f} turns/s, table {bench.table.travel:6.1f} mm, {bench.gantry.tube.kv:5.1f} kV, {bench.gantry.tube.ma:5.1f} mA")
        lit = [r for r in bench.rows if r[5] > 20]
        print(f"X-rays for {bench.lit:.3f} s, {sum(r[6] for r in lit) / len(lit):.0f} mA in the mean (between {min(r[6] for r in lit[5:]):.0f} and {max(r[6] for r in lit):.0f}), table off its plan by at most {max(abs(r[7]) for r in lit):.2f} mm\n")
        if any(bench.faults().values()):
            print("faults:", bench.faults())
    return 0 if show_guards() else 1


if __name__ == "__main__":
    sys.exit(main())
