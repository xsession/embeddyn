"""Both controllers of the table on this computer: the same table.c and safety.c as in the chips, joined to the same mechanics.

A second of the table takes a tenth of a second here, so every guard can be tried with it and without it:

    python bench.py              # accuracy, sway, stopping, and all guards
    python bench.py guards       # only the guards

It needs a C compiler (cc). What it cannot show is the chips themselves: that is what patient-table.yaml is for.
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
sys.path.insert(0, str(HERE.parents[3]))
from embeddyn.mechatronics.imaging.table import TablePlant  # noqa: E402

LIFT, TRAVEL = 0, 1
STATES = ("start", "hold", "brake test", "release", "move", "settle", "brake", "check", "fault")
TABLE = {"follow": 1, "sensor": 2, "brake": 4, "screw brake": 8, "load": 16, "range": 32, "stall": 64, "safety": 128, "settle": 256, "gantry": 512}
SAFETY = {"stop": 1, "pad": 2, "speed": 4, "drift": 8, "disagree": 16, "end": 32, "beat": 64, "sensor": 128, "gantry": 256}
ALL_TABLE, ALL_SAFETY = sum(TABLE.values()), sum(SAFETY.values())
u, f = c.c_uint32, c.c_float


def _struct(name: str, *fields: tuple[str, type]) -> type:
    return type(name, (c.Structure,), {"_fields_": list(fields)})


TableSettings = _struct("TableSettings", ("magic", u), ("guards", u), ("smooth", u), ("sway_hz", f), ("ramp", f), ("load_max", f))
TableIn = _struct("TableIn", ("encoder", c.c_uint16 * 2), ("place", f * 2), ("load", f), ("safe", u), ("clear", u), ("stop", u), ("reset", u), ("order", u), ("target", f * 2), ("speed", f))
TableOut = _struct("TableOut", ("torque", f * 2), ("brake", u * 2), ("moving", u * 2), ("beat", u), ("state", u), ("fault", u), ("refused", u), ("place", f * 2), ("drift", f))
SafetySettings = _struct("SafetySettings", ("magic", u), ("guards", u), ("speed_max", f * 2), ("drift_max", f * 2), ("differ_max", f * 2))
SafetyIn = _struct("SafetyIn", ("volts", f * 2), ("encoder", c.c_uint16 * 2), ("chain", u), ("pad", u), ("end", u * 4), ("beat", u), ("moving", u * 2), ("clear", u), ("reset", u))
SafetyOut = _struct("SafetyOut", ("enable", u), ("screw_brake", u), ("xray", u), ("trip", u), ("place", f * 2))
_library: c.CDLL | None = None


def library() -> c.CDLL:
    global _library
    if _library is None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "table.so"
            subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", target, HERE / "firmware/table-l476/table.c", HERE / "firmware/safety-l476/safety.c", "-lm"], check=True)
            _library = c.CDLL(str(target))
    return _library


class Bench:
    """One table with its two controllers. `break_it(bench)` runs every millisecond after the logic: change what you like."""

    def __init__(self, height: float = 600.0, travel: float = 0.0, load: float = 75.0, table: int = ALL_TABLE, safety: int = ALL_SAFETY, smooth: bool = True) -> None:
        self.lib, self.plant = library(), TablePlant(height, travel, load)
        self.set_table = TableSettings(0x4C424154, table, smooth, 5.0, 800.0, 232.0)
        self.set_safety = SafetySettings(0x45464153, safety, (f * 2)(45, 230), (f * 2)(1.5, 4.0), (f * 2)(5.0, 8.0))
        self.lib.table_init(c.byref(self.set_table))
        self.lib.safety_init(c.byref(self.set_safety))
        self.table_in, self.table, self.safety_in, self.safety = TableIn(clear=1, speed=100), TableOut(), SafetyIn(chain=1, clear=1), SafetyOut()
        self.sensors: dict[str, float] = self.plant.sensors()
        self.time, self.hang = 0.0, False
        self.rows: list[tuple[float, ...]] = []                  # time, height, travel, top, lift torque, travel torque, state
        self.run(0.15)

    def go(self, height: float | None = None, travel: float | None = None, speed: float = 100.0) -> None:
        self.table_in.target[:] = [self.sensors["height_sensor"] if height is None else height, self.sensors["travel_sensor"] if travel is None else travel]
        self.table_in.speed = speed
        self.table_in.order += 1

    def run(self, seconds: float, break_it: Callable[["Bench"], None] = lambda bench: None, until_still: bool = False) -> "Bench":
        for _ in range(round(seconds * 1000)):
            s, a, b, plant = self.sensors, self.table_in, self.safety_in, self.plant
            a.encoder[:] = b.encoder[:] = [int(s["lift_encoder"]) & 0xFFFF, int(s["travel_encoder"]) & 0xFFFF]
            a.place[:] = [s["height_sensor"], s["travel_sensor"]]
            volts = {n: round(s[n] / 3.3 * 4095) / 4095 * 3.3 for n in ("height_volts", "travel_volts", "load_volts")}     # 12-bit converters
            a.load, a.safe = (volts["load_volts"] - 0.3) / 2.4 * 300, self.safety.enable
            b.volts[:] = [volts["height_volts"], volts["travel_volts"]]
            b.end[:] = [int(s[n]) for n in ("low_end", "high_end", "in_end", "out_end")]
            b.pad, b.beat, b.moving[:] = int(s["pad"]), self.table.beat, self.table.moving[:]
            if not self.hang:
                self.lib.table_step(c.byref(a), c.byref(self.table))
            self.lib.safety_step(c.byref(b), c.byref(self.safety))
            break_it(self)
            power = bool(self.safety.enable)                     # it feeds the drives and the coils of all brakes
            plant.step(1e-3, self.table.torque[0], self.table.torque[1], power, power and self.table.brake[0], bool(self.safety.screw_brake), power and self.table.brake[1])
            self.sensors = plant.sensors()
            self.time += 1e-3
            self.rows.append((self.time, plant.height, plant.travel, plant.top, self.table.torque[0], self.table.torque[1], self.table.state))
            break_it(self)
            if until_still and self.table.state == 1 and self.table_in.order and self.rows[-20:][0][-1] == 1:
                break
        return self

    @property
    def state(self) -> str:
        return STATES[self.table.state]

    def faults(self) -> set[str]:
        return {n for n, bit in TABLE.items() if (self.table.fault | self.table.refused) & bit}

    def trips(self) -> set[str]:
        return {n for n, bit in SAFETY.items() if self.safety.trip & bit}


# -- the guards ------------------------------------------------------------------------------------------------------------------
def _set(**values: float) -> Callable[[Bench], None]:
    return lambda b: b.plant.__dict__.update(values)


def _reading(name: str, value: float | None) -> Callable[[Bench], None]:
    kept: dict[str, float] = {}

    def change(b: Bench) -> None:
        b.sensors[name] = kept.setdefault(name, b.sensors[name]) if value is None else value
    return change


def _torque(axis: int, value: float, announce: bool = True) -> Callable[[Bench], None]:
    def change(b: Bench) -> None:                                # the controller has gone mad: full torque, brakes open
        b.hang = True
        b.table.torque[axis], b.table.brake[axis], b.table.moving[axis], b.table.beat = value, 1, announce, int(b.time * 200) & 1
    return change


def _gantry(b: Bench) -> None:
    b.table_in.clear = b.safety_in.clear = 0


def _hang(b: Bench) -> None:
    b.hang = True


def _chain(b: Bench) -> None:
    b.safety_in.chain = 0


def _no_power(b: Bench) -> None:
    b.safety.enable = b.safety.screw_brake = 0


def _fallen(b: Bench) -> float:
    return 600 - b.plant.height


# guard: (what goes wrong, start values, order, seconds before it, what breaks, seconds after it, what is measured, harmless below, harm above)
GUARDS: dict[tuple[str, str], tuple] = {
    ("table", "follow"): ("the screw runs hard", {}, {"height": 700}, 1.5, _set(drag=6e4), 2, lambda b: max(abs(r[4]) for r in b.rows[-1000:]), 0.1, 5, "N m of the motor against the screw, after 1 s"),
    ("table", "stall"): ("the screw runs hard", {}, {"height": 700}, 1.5, _set(drag=6e4), 2, lambda b: max(abs(r[4]) for r in b.rows[-1000:]), 0.1, 5, "N m of the motor against the screw, after 1 s"),
    ("table", "sensor"): ("the height scale stands still", {}, {"height": 700}, 1.5, _reading("height_sensor", None), 6, lambda b: abs(b.plant.height - b.sensors["height_sensor"]), 6, 50, "mm between the height and what it reports"),
    ("table", "brake"): ("both lift brakes lose their grip at rest", {}, {}, 0.5, _set(motor_brake=0.0, screw_brake=0.0), 2, _fallen, 2, 50, "mm fallen"),
    ("table", "screw brake"): ("the second brake is worn, nobody knows", {}, {}, 0.5, _set(screw_brake=0.0), 0.1, lambda b: _worn_brake(b), 0.5, 0.9, "1: the table goes on with one brake"),
    ("table", "load"): ("280 kg on a table for 229 kg", {"load": 280}, {"height": 700}, 0, lambda b: None, 6, lambda b: b.plant.height - b.rows[0][1], 0.5, 50, "mm lifted"),
    ("table", "range"): ("an order beyond the end", {"travel": 3700}, {"travel": 4000}, 0, lambda b: None, 5, lambda b: b.plant.travel - b.rows[0][2], 0.5, 180, "mm travelled"),
    ("table", "gantry"): ("an order while the heads are in the way", {}, {}, 0, lambda b: (_gantry(b), b.table_in.order or b.go(travel=300))[0], 5, lambda b: b.plant.travel, 0.5, 200, "mm travelled"),
    ("table", "safety"): ("the safety node takes the power away", {}, {"travel": 800}, 1.5, _no_power, 1.5, lambda b: max(abs(r[5]) for r in b.rows[-300:]), 0.01, 0.5, "N m still asked for, a jump when power returns"),
    ("table", "settle"): ("something soft holds the table back", {}, {"travel": 300}, 0, _set(obstacle=200.0), 10, lambda b: abs(b.table.torque[1]), 0.01, 2, "N m of the motor against it, for ever"),
    ("safety", "stop"): ("the emergency stop is pressed", {}, {"travel": 900}, 3, _chain, 1, lambda b: b.plant.travel - b.rows[-1000][2], 25, 80, "mm to standstill"),
    ("safety", "pad"): ("someone is in the way", {}, {"travel": 900}, 1, _set(obstacle=60.0), 4, lambda b: max(b.plant.touch, 0), 260, 700, "N against them"),
    ("safety", "speed"): ("the controller goes mad", {}, {}, 0.5, _torque(TRAVEL, 1.5), 1, lambda b: max(r[2] - q[2] for q, r in zip(b.rows[-1000:], b.rows[-999:])) * 1000, 360, 1000, "mm/s at most"),
    ("safety", "drift"): ("the controller moves without announcing it", {}, {}, 0.5, _torque(TRAVEL, 0.12, announce=False), 3, lambda b: b.plant.travel, 15, 100, "mm travelled"),
    ("safety", "disagree"): ("the coupling of the lift breaks", {"load": 135}, {"height": 700}, 1.5, _set(coupling=0.0), 1.5, lambda b: b.rows[-1500][1] - b.plant.height, 15, 60, "mm fallen"),
    ("safety", "end"): ("the controller drives slowly past the end", {"travel": 3800}, {}, 0.5, _torque(TRAVEL, 0.09), 6, lambda b: b.plant.x - 3885, 4.5, 4.9, "mm past the end (5 is the hard stop)"),
    ("safety", "beat"): ("the controller's program stops", {}, {"travel": 900}, 2, _hang, 2, lambda b: b.plant.travel - b.rows[-2000][2], 40, 150, "mm travelled without a master"),
    ("safety", "sensor"): ("the wire of a potentiometer breaks", {}, {}, 0.5, _reading("height_volts", 0.0), 0.5, lambda b: float(b.safety.enable), 0.5, 0.9, "1: the drives still have power"),
    ("safety", "gantry"): ("a head swings into the way", {}, {"travel": 900}, 2, _gantry, 2, lambda b: b.plant.travel - b.rows[-2000][2], 25, 150, "mm to standstill"),
}


def _worn_brake(b: Bench) -> float:
    b.go(height=620)
    b.run(4)
    return float(b.plant.height > 610)


def try_guard(key: tuple[str, str], working: str) -> tuple[Bench, float]:
    """`working`: "alone" (every other guard is off), "none" or "all": (the bench after the fault, what was measured)."""
    _, begin, order, before, fault, after, measure, *_ = GUARDS[key]
    bits = {"table": 0, "safety": 0}
    if working == "all":
        bits = {"table": ALL_TABLE, "safety": ALL_SAFETY}
    elif working == "alone":
        bits[key[0]] = {"table": TABLE, "safety": SAFETY}[key[0]][key[1]]
    bench = Bench(**begin, **bits)
    if order:
        bench.go(**order)
    bench.run(before)
    bench.run(after, fault)
    return bench, measure(bench)


def show_guards() -> bool:
    good = True
    print(f"\n{'guard':20}{'fault':46}{'alone':>10}{'none':>10}{'all':>10}  measured")
    for key, (what, *_, harmless, harm, unit) in GUARDS.items():
        (bench, with_it), (_, without) = try_guard(key, "alone"), try_guard(key, "none")
        together = try_guard(key, "all")[1]
        seen = key[1] in (bench.faults() if key[0] == "table" else bench.trips())
        ok = seen and with_it <= harmless and without >= harm and together <= harmless
        good &= ok
        print(f"{key[0] + ' ' + key[1]:20}{what:46}{with_it:10.2f}{without:10.2f}{together:10.2f}  {unit}{'' if ok else '   <-- NOT AS EXPECTED' + ('' if seen else ' (not seen)')}")
    return good


# -- accuracy and sway -------------------------------------------------------------------------------------------------------------
def accuracy() -> dict[str, float]:
    """The largest error of the place, mm, over loads, ways and speeds."""
    worst = {"height": 0.0, "travel": 0.0, "longest": 0.0}
    for load in (0, 75, 229):
        bench = Bench(620, 100, load)
        for height, travel, speed in ((820, 1500, 200), (470, 1400, 50), (471, 1401, 100), (640, 3800, 200), (639.5, 20, 200)):
            begun = bench.time
            bench.go(height, travel, speed)
            bench.run(0.05).run(60, until_still=True)
            if bench.table.fault or bench.table.refused or bench.state != "hold":
                raise RuntimeError(f"{load} kg to {height}, {travel}: {bench.state}, {bench.faults()}, {bench.trips()}")
            worst["height"] = max(worst["height"], abs(bench.plant.height - height))
            worst["travel"] = max(worst["travel"], abs(bench.plant.travel - travel))
            worst["longest"] = max(worst["longest"], bench.time - begun)
    return worst


def sway(smooth: bool) -> tuple[float, float, float]:
    """After a step of 100 mm: (mm of sway left, its frequency in Hz, seconds from the start until it stays under 0.25 mm)."""
    bench = Bench(600, 500, 75, smooth=smooth)
    bench.go(travel=600, speed=100)
    begun = bench.time
    bench.run(12)
    rows = [r for r in bench.rows if r[0] > begun]
    stopped = next(r[0] for r in rows if r[6] == 5)
    rest = [(r[0], r[3] - r[2]) for r in rows if r[0] >= stopped]
    crossings = [a[0] for a, b in zip(rest, rest[1:]) if a[1] < 0 <= b[1]][:10]
    hertz = (len(crossings) - 1) / (crossings[-1] - crossings[0]) if len(crossings) > 2 else math.nan
    late = [r[0] for r in rows if abs(r[3] - 600) > 0.25]
    return max(abs(s) for _, s in rest[:400]), hertz, late[-1] - begun


def main() -> int:
    if sys.argv[1:] != ["guards"]:
        worst = accuracy()
        print(f"15 orders, 0 to 229 kg: height within {worst['height']:.2f} mm (allowed 0.5), travel within {worst['travel']:.2f} mm (allowed 0.25), the longest took {worst['longest']:.0f} s")
        for smooth in (False, True):
            left, hertz, still = sway(smooth)
            print(f"100 mm step, {'smooth' if smooth else 'plain'} ramps: sway left {left:.2f} mm" + (f" at {hertz:.2f} Hz" if left > 0.05 else "") + f", still (0.25 mm) after {still:.1f} s")
    return 0 if show_guards() else 1


if __name__ == "__main__":
    sys.exit(main())
