"""Power supplies as co-simulation plants: bench and wall supplies, batteries, converters, the mains with its breaker, and
the board that hangs on one of them and restarts when its voltage breaks down.

A supply gives a ``voltage``; what hangs on it gives back the ``load1`` … ``load4`` amperes that it takes. The output
capacitor is solved exactly over a step, so a stiff supply needs no small one.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

LOADS = ("load1", "load2", "load3", "load4")


def clip(v: float, low: float, high: float) -> float:
    return low if v < low else high if v > high else v


def table(points: Sequence[tuple[float, float]], x: float) -> float:
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def capacitor(v: float, source: float, resistance: float, capacitance: float, load: float, limit: float, h: float) -> tuple[float, bool]:
    """The voltage of a capacitor after ``h`` s: fed from ``source`` over ``resistance`` with at most ``limit`` A, never drawn
    empty by the source, ``load`` A taken from it. Exact while nothing is limited."""
    current = (source - v) / resistance
    if current > limit:
        return max(v + (limit - load) * h / capacitance, 0.0), True
    if current < 0.0:                                    # the source cannot take current back: a braking motor charges the capacitor
        return max(v - load * h / capacitance, source - load * resistance if load > 0 else 0.0, 0.0), False
    steady = source - load * resistance
    if (source - steady) / resistance > limit:           # it ends in the limit
        return max(v + (min(limit, current) - load) * h / capacitance, 0.0), True
    return max(steady + (v - steady) * math.exp(-h / (resistance * capacitance)), 0.0), False


class PowerSupply:
    """A supply of a fixed voltage: a bench supply, a USB charger, a wall adapter. ``voltage`` V behind ``resistance`` ohms (its
    regulation and leads) with ``capacitance`` F at its output, at most ``limit`` A. What it does at the limit (``at_limit``):
    ``hold`` the current, the voltage falls (bench supply); ``hiccup``, off and again a try every second (wall adapter); ``trip``,
    off until ``on`` is taken away and given again. A motor that brakes pushes current back: the supply cannot take it, so the
    voltage rises up to ``clamp`` times its own.
    """

    inputs = ("on", *LOADS)
    outputs = ("voltage", "current", "power", "limiting", "tripped")
    states = ("voltage",)

    def __init__(self, voltage: float = 12.0, limit: float = 5.0, resistance: float = 0.03, capacitance: float = 1e-3,
                 at_limit: str = "hold", clamp: float = 1.4) -> None:
        if min(voltage, limit, resistance, capacitance) <= 0 or at_limit not in ("hold", "hiccup", "trip"):
            raise ValueError("voltage, limit, resistance and capacitance must be above 0, at_limit hold, hiccup or trip")
        self.v, self.limit, self.r, self.c, self.at_limit, self.clamp = voltage, limit, resistance, capacitance, at_limit, max(clamp, 1.0)
        self.limiting, self.over, self.off_until, self.tripped = False, 0.0, 0.0, False

    def initial_state(self) -> list[float]:
        return [self.v]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0]

    def source(self, h: float, load: float) -> float:
        return self.v

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        load, on = sum(u.get(k, 0.0) for k in LOADS), u.get("on", 1.0) > 0.5
        if not on:
            self.tripped, self.over = False, 0.0
        live = on and not self.tripped and t >= self.off_until
        v, self.limiting = capacitor(x[0], self.source(h, load) if live else 0.0, self.r, self.c, load, self.limit if live else 1e-9, h)
        self.limiting = self.limiting and live
        self.over = self.over + h if self.limiting else 0.0
        if self.over > 0.02 and self.at_limit != "hold":
            self.over = 0.0
            if self.at_limit == "trip":
                self.tripped = True
            else:
                self.off_until = t + 1.0
        return [min(v, self.v * self.clamp)]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        load = sum(u.get(k, 0.0) for k in LOADS)
        return {"voltage": x[0], "current": load, "power": x[0] * load, "limiting": float(self.limiting),
                "tripped": float(self.tripped or t < self.off_until)}


# open-circuit volts of one cell over its charge (0..1): usual curves, rounded
CHEMISTRY = {
    "lipo": ((0.0, 3.0), (0.05, 3.45), (0.1, 3.6), (0.2, 3.7), (0.5, 3.82), (0.8, 4.02), (1.0, 4.2)),
    "li-ion": ((0.0, 2.8), (0.05, 3.2), (0.1, 3.4), (0.3, 3.6), (0.5, 3.7), (0.8, 4.0), (1.0, 4.18)),
    "alkaline": ((0.0, 0.9), (0.1, 1.1), (0.3, 1.2), (0.6, 1.3), (0.9, 1.45), (1.0, 1.58)),
    "nimh": ((0.0, 1.0), (0.1, 1.18), (0.3, 1.24), (0.8, 1.3), (1.0, 1.4)),
    "lead": ((0.0, 1.9), (0.2, 1.98), (0.5, 2.04), (1.0, 2.13)),
}


class Battery:
    """A battery of ``cells`` in series: the open voltage falls with the charge (``chemistry``: lipo, li-ion, alkaline, nimh, lead),
    ``cell_resistance`` ohms a cell, and a slower drop (``slow`` times that, over ``slow_time`` s) that comes back at rest.
    It ages by nothing and takes back what a braking motor returns. ``cutoff`` volts a cell: the protection opens below that,
    0 for a pack without one; ``limit`` A: the protection opens above it."""

    inputs = LOADS
    outputs = ("voltage", "current", "power", "charge", "used", "empty")
    states = ("voltage", "slow_drop", "charge")

    def __init__(self, chemistry: str = "lipo", cells: int = 3, capacity: float = 2.2, cell_resistance: float = 0.008,
                 slow: float = 0.5, slow_time: float = 20.0, cutoff: float = 0.0, limit: float = 0.0, charge: float = 1.0,
                 capacitance: float = 4.7e-4) -> None:
        if chemistry not in CHEMISTRY:
            raise ValueError(f"chemistry is one of {', '.join(CHEMISTRY)}")
        if min(cells, capacity, cell_resistance, slow_time, capacitance) <= 0:
            raise ValueError("cells, capacity, resistance, slow_time and capacitance must be above 0")
        self.curve, self.n, self.ah, self.r = CHEMISTRY[chemistry], int(cells), capacity, cell_resistance * int(cells)
        self.slow, self.tau, self.cut, self.limit, self.q0, self.c = max(slow, 0.0), slow_time, cutoff, limit, clip(charge, 0.0, 1.0), capacitance
        self.open, self.low = False, 0.0

    def initial_state(self) -> list[float]:
        return [self.n * table(self.curve, self.q0), 0.0, self.q0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0, 0.0, 0.0]

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        load = sum(u.get(k, 0.0) for k in LOADS)
        v, drop, q = x
        if self.limit > 0 and load > self.limit:
            self.open = True
        self.low = self.low + h if self.cut > 0 and v < self.cut * self.n else 0.0
        if self.low > 0.1 or q <= 0.0:
            self.open = True
        if self.open:
            return [max(v - (max(load, 0.0) + v / 1e3) * h / self.c, 0.0), drop * math.exp(-h / self.tau), q]
        steady = self.n * table(self.curve, q) - drop - load * self.r
        drop += (load * self.r * self.slow - drop) * (1 - math.exp(-h / self.tau))
        return [max(steady + (v - steady) * math.exp(-h / (self.r * self.c)), 0.0), drop, clip(q - load * h / 3600 / self.ah, 0.0, 1.0)]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        load = 0.0 if self.open else sum(u.get(k, 0.0) for k in LOADS)
        return {"voltage": x[0], "current": load, "power": x[0] * load, "charge": 100 * x[2], "used": (self.q0 - x[2]) * self.ah * 1000,
                "empty": float(self.open)}


class Converter:
    """A regulator between a supply and what needs another voltage. ``kind`` = ``buck``, a switching one that turns the
    voltage down at ``efficiency``, or ``linear`` (7805, AMS1117), which burns the difference: ``losses`` W heat it over
    ``thermal_resistance`` K/W, and at ``hottest`` degC it switches off until it has cooled by 20 K. It needs ``dropout`` V more than it
    gives, and gives at most ``limit`` A."""

    inputs = ("supply", *LOADS)
    outputs = ("voltage", "input_current", "losses", "temperature", "limiting")
    states = ("voltage", "temperature")

    def __init__(self, kind: str = "buck", voltage: float = 5.0, limit: float = 3.0, efficiency: float = 0.9, dropout: float = 1.0,
                 idle: float = 0.005, resistance: float = 0.03, capacitance: float = 4.7e-4, thermal_resistance: float = 30.0,
                 heat_capacity: float = 3.0, hottest: float = 150.0, room: float = 25.0) -> None:
        if kind not in ("buck", "linear") or min(voltage, limit, resistance, capacitance, thermal_resistance, heat_capacity) <= 0 or not 0 < efficiency <= 1:
            raise ValueError("kind is buck or linear; voltage, limit, resistances and capacities above 0, efficiency 0..1")
        self.kind, self.v, self.limit, self.eff, self.drop, self.idle = kind, voltage, limit, efficiency, max(dropout, 0.0), max(idle, 0.0)
        self.r, self.c, self.rth, self.cth, self.hot, self.room = resistance, capacitance, thermal_resistance, heat_capacity, hottest, room
        self.off = self.limiting = False

    def initial_state(self) -> list[float]:
        return [0.0, self.room]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0, 0.0]

    def _drawn(self, v: float, supply: float, load: float) -> tuple[float, float]:
        load = max(load, 0.0)
        if self.off or supply < 0.5:
            return 0.0, 0.0
        if self.kind == "linear":
            return load + self.idle, max(supply - v, 0.0) * load + supply * self.idle
        lost = v * load * (1 / self.eff - 1) + supply * self.idle
        return (v * load + lost) / max(supply, 1.0), lost

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        supply, load = max(u.get("supply", 0.0), 0.0), sum(u.get(k, 0.0) for k in LOADS)
        _, lost = self._drawn(x[0], supply, load)
        steady = self.room + lost * self.rth
        hot = steady + (x[1] - steady) * math.exp(-h / (self.rth * self.cth))
        self.off = hot > self.hot or (self.off and hot > self.hot - 20.0)
        source = 0.0 if self.off else min(self.v, max(supply - self.drop, 0.0))
        v, self.limiting = capacitor(x[0], source, self.r, self.c, load, self.limit if not self.off else 1e-9, h)
        return [min(v, 1.3 * self.v), hot]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        drawn, lost = self._drawn(x[0], u.get("supply", 0.0), sum(u.get(k, 0.0) for k in LOADS))
        return {"voltage": x[0], "input_current": drawn, "losses": lost, "temperature": x[1], "limiting": float(self.limiting and not self.off)}


class Mains:
    """A socket or a machine's connection behind a circuit breaker: ``voltage`` V rms (between the phases, for three) at ``frequency`` Hz
    behind ``resistance`` ohms. The breaker of ``rating`` A trips at once above ``magnetic`` times its rating (5 for type B, 10 for C) and
    slowly, over its heat, above 1.3 times. ``on`` taken away and given again closes it. Mains voltage kills: a model of it does not."""

    inputs = ("on", "load1", "load2")
    outputs = ("voltage", "current", "frequency", "tripped")
    states = ("heat",)

    def __init__(self, voltage: float = 230.0, frequency: float = 50.0, resistance: float = 0.3, rating: float = 16.0, magnetic: float = 7.0,
                 thermal_time: float = 60.0) -> None:
        if min(voltage, frequency, rating, magnetic, thermal_time) <= 0:
            raise ValueError("voltage, frequency, rating, magnetic and thermal_time must be above 0")
        self.v, self.f, self.r, self.rating, self.magnetic, self.tau = voltage, frequency, max(resistance, 0.0), rating, magnetic, thermal_time
        self.tripped = False

    def initial_state(self) -> list[float]:
        return [0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        i = 0.0 if self.tripped else (u.get("load1", 0.0) + u.get("load2", 0.0)) / self.rating
        return [(i * i - x[0]) / self.tau]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        i, on = u.get("load1", 0.0) + u.get("load2", 0.0), u.get("on", 1.0) > 0.5
        if not on:
            self.tripped = False
        elif i > self.magnetic * self.rating or x[0] > 1.3 ** 2:
            self.tripped = True
        live = on and not self.tripped
        return {"voltage": max(self.v - self.r * i, 0.0) if live else 0.0, "current": i if live else 0.0, "frequency": self.f if live else 0.0,
                "tripped": float(self.tripped)}


class BoardOnSupply:
    """An ESP32 board as its supply sees it: a linear regulator that needs ``dropout`` V more than the chip's ``rail``, and the
    brown-out detector, which restarts the chip when the rail falls below ``brown_out`` V. While it starts again (``boot`` s) its
    pins ``out1`` … ``out4`` give ``floating`` instead of what the program wants (``in1`` … ``in4``), and there is no servo ``pulse``. This is why a board restarts when a
    servo on the same 5 V moves."""

    inputs = ("supply", "pulse", "in1", "in2", "in3", "in4")
    outputs = ("running", "restarts", "rail", "current", "pulse_out", "out1", "out2", "out3", "out4")
    states = ("boot",)

    def __init__(self, rail: float = 3.3, dropout: float = 1.1, brown_out: float = 2.43, boot: float = 0.35, takes: float = 0.1,
                 floating: float = 0.0) -> None:
        self.rail, self.drop, self.low, self.boot, self.takes, self.floating = rail, dropout, brown_out, max(boot, 0.0), takes, floating
        self.restarts, self.was = 0, False

    def initial_state(self) -> list[float]:
        return [0.0]

    def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
        return [0.0]

    def _rail(self, u: Mapping[str, float]) -> float:
        return clip(u.get("supply", 5.0) - self.drop, 0.0, self.rail)

    def integrate(self, t: float, x: Sequence[float], h: float, u: Mapping[str, float]) -> list[float]:
        if self._rail(u) < self.low:
            if self.was:
                self.restarts += 1
            self.was = False
            return [self.boot]
        left = max(x[0] - h, 0.0)
        self.was = self.was or left == 0.0
        return [left]

    def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
        rail = self._rail(u)
        runs = rail >= self.low and x[0] <= 0.0
        pins = {f"out{k}": u.get(f"in{k}", 0.0) if runs else self.floating for k in range(1, 5)}
        return {"running": float(runs), "restarts": float(self.restarts), "rail": rail, "current": self.takes if rail > 1.0 else 0.0, "pulse_out": u.get("pulse", 0.0) if runs else 0.0, **pins}


UNITS: dict[str, dict[str, str]] = {
    "PowerSupply": {**{k: "A" for k in LOADS}, "voltage": "V", "current": "A", "power": "W"},
    "Battery": {**{k: "A" for k in LOADS}, "voltage": "V", "current": "A", "power": "W", "charge": "%", "used": "mAh"},
    "Converter": {**{k: "A" for k in LOADS}, "supply": "V", "voltage": "V", "input_current": "A", "losses": "W", "temperature": "degC"},
    "Mains": {"load1": "A", "load2": "A", "voltage": "V", "current": "A", "frequency": "Hz"},
    "BoardOnSupply": {"supply": "V", "pulse": "s", "pulse_out": "s", "rail": "V", "current": "A"},
}
