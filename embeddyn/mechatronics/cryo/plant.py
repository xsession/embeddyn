"""Cryogenic parts for the schematic: they run, can be controlled by firmware, and go wrong as real ones do.

Cold things are slow. Each part has ``hurry``: how many seconds go by in one second of the run. Parts that pass heat or gas to each other need the same.
Temperatures are K, those of a mixing chamber mK."""
from __future__ import annotations

import math
import random
from typing import Any

import numpy as np

from . import coolers, lines, magnet, materials, thermal

U = dict[str, float]


def _between(value: float, low: float, high: float, what: str) -> float:
    if not low <= float(value) <= high:
        raise ValueError(f"{what}: {low:g} to {high:g}")
    return float(value)


def _known(name: str) -> str:
    if name not in materials.MATERIALS:
        raise ValueError(f"unknown material {name!r}: one of {', '.join(materials.MATERIALS)}")
    return name


class _Slow:
    """A plant that keeps its own state and goes on in small steps of its own time."""
    inputs: tuple[str, ...] = ()
    states: tuple[str, ...] = ()
    hurry = 1.0
    longest = 5.0                                        # s of its own time in one step

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: U) -> list[float]:
        return []

    def advance(self, start: float, end: float, u: U) -> None:
        left = (end - start) * self.hurry
        while left > 1e-12:
            step = min(left, self.longest, self.pace(u))
            self.go(step, u)
            left -= step

    def pace(self, u: U) -> float:
        return self.longest

    def go(self, dt: float, u: U) -> None:
        raise NotImplementedError


def _warmed(t: float, watts: float, mass: float, material: str, dt: float, low: float = 0.005) -> float:
    """The temperature after ``dt`` with ``watts`` into it, by its heat content, so that no step can overshoot far."""
    return max(low, min(400.0, t + max(-0.2 * t, min(0.2 * t + 0.01, watts * dt / (mass * materials.capacity(material, t))))))


class Cryocooler(_Slow):
    """A cooler of two stages with the shield and the plate it cools. Without a vacuum it only cools the room. ``heater``: W that warm both stages up again."""
    inputs = ("on", "water", "pressure", "heat1", "heat2", "heater")
    outputs = ("first", "second", "power", "lift1", "lift2", "running", "fault")
    units = {"on": "1", "water": "degC", "pressure": "mbar", "heat1": "W", "heat2": "W", "heater": "W", "first": "K", "second": "K", "power": "kW", "lift1": "W", "lift2": "W", "running": "1", "fault": "1"}

    def __init__(self, model: str = "pt15", health: float = 1.0, mass1: float = 15.0, mass2: float = 10.0, area1: float = 1.5, area2: float = 1.0, layers: int = 30, start: float = 293.0, hurry: float = 600.0) -> None:
        """``mass1`` kg of aluminium at the first stage, ``mass2`` kg of copper at the second; ``area1``, ``area2`` m2 that the radiation finds; ``health``: 1 new, 0.7 worn."""
        if model not in coolers.COOLERS:
            raise ValueError(f"the cooler is one of {', '.join(coolers.COOLERS)}")
        self.model, self.health, self.hurry = model, _between(health, 0, 1.2, "health"), _between(hurry, 0.01, 1e5, "hurry")
        self.mass = (_between(mass1, 0.1, 1e5, "mass1"), _between(mass2, 0.1, 1e5, "mass2"))
        self.area, self.layers = (_between(area1, 0, 1e3, "area1"), _between(area2, 0, 1e3, "area2")), int(_between(layers, 0, 200, "layers"))
        self.t = [_between(start, 3, 330, "start")] * 2
        self.lift, self.fault, self.running = [0.0, 0.0], 0.0, 0.0

    def _loads(self, u: U) -> tuple[float, float]:
        p = max(u.get("pressure", 1e-7), 1e-9)
        outer = thermal.radiation(293.0, self.t[0], self.area[0], self.layers, "clean") + thermal.gas(293.0, self.t[0], self.area[0], p, self.layers)
        inner = thermal.radiation(self.t[0], self.t[1], self.area[1], self.layers // 3, "clean") + thermal.gas(self.t[0], self.t[1], self.area[1], p, self.layers // 3)
        warm = max(0.0, u.get("heater", 0.0))            # the heaters for warming up, 60 % of them at the first stage
        return outer - inner + u.get("heat1", 0.0) + 0.6 * warm, inner + u.get("heat2", 0.0) + 0.4 * warm

    def pace(self, u: U) -> float:
        return max(0.5, min(120.0, *(0.05 * t * m * materials.capacity(k, t) / 60.0 for t, m, k in zip(self.t, self.mass, ("al6061", "cu")))))
    longest = 120.0

    def go(self, dt: float, u: U) -> None:
        if u.get("water", 20.0) > 35.0:                  # the compressor's oil gets too hot: it switches off until it is switched off and on
            self.fault = 1.0
        if u.get("on", 1.0) < 0.5:
            self.fault = 0.0
        self.running = 1.0 if u.get("on", 1.0) >= 0.5 and not self.fault else 0.0
        load = self._loads(u)
        for n, material in ((0, "al6061"), (1, "cu")):
            self.lift[n] = max(0.0, coolers.capacity(self.model, n + 1, self.t[n], self.t[0] if n else None, self.health)) if self.running else 0.0
            self.t[n] = _warmed(self.t[n], load[n] - self.lift[n], self.mass[n], material, dt)
        self.t[1] = min(self.t[1], self.t[0] + 5.0)

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"first": self.t[0], "second": self.t[1], "power": coolers.COOLERS[self.model]["kw"] * self.running, "lift1": self.lift[0], "lift2": self.lift[1], "running": self.running, "fault": self.fault}


class ColdPlate(_Slow):
    """A plate that hangs on something colder by a strap, with a heater: a sample, a detector, a stage of its own."""
    inputs = ("cold", "heater", "load")
    outputs = ("temperature", "heat")
    units = {"cold": "K", "heater": "W", "load": "W", "temperature": "K", "heat": "W"}
    longest = 20.0

    def __init__(self, material: str = "cu", mass: float = 1.0, strap: str = "cu", area: float = 20.0, length: float = 100.0, start: float = 293.0, hurry: float = 600.0) -> None:
        """``mass`` kg; the strap has ``area`` mm2 and ``length`` mm. ``heat`` is what goes on to the cold side: wire it to the cooler's heat2."""
        self.material, self.strap = _known(material), _known(strap)
        self.mass, self.shape = _between(mass, 1e-4, 1e5, "mass"), _between(area, 1e-3, 1e6, "area") * 1e-6 / (_between(length, 0.1, 1e5, "length") / 1000)
        self.t, self.hurry, self.through = _between(start, 0.01, 330, "start"), _between(hurry, 0.01, 1e5, "hurry"), 0.0

    def go(self, dt: float, u: U) -> None:
        cold, into = max(0.01, u.get("cold", 4.0)), u.get("heater", 0.0) + u.get("load", 0.0)
        store = self.mass * materials.capacity(self.material, self.t)
        g = self.shape * materials.conductivity(self.strap, (self.t + cold) / 2)
        settled = cold + into / g                        # it goes there with its own time constant, which any step may exceed
        before = self.t
        self.t = settled + (self.t - settled) * math.exp(-min(50.0, g * dt / store))
        self.t = max(0.01, min(400.0, max(0.8 * before, min(1.25 * before + 0.01, self.t))))
        self.through = self.shape * (materials.integral(self.strap, cold, self.t) if self.t >= cold else -materials.integral(self.strap, self.t, cold))

    def pace(self, u: U) -> float:
        return self.longest

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"temperature": self.t, "heat": self.through}


class HeatLink:
    """A support, neck or wire between two temperatures: the heat that comes through it."""
    inputs = ("warm", "cold")
    outputs = ("heat",)
    states: tuple[str, ...] = ()
    units = {"warm": "K", "cold": "K", "heat": "W"}

    def __init__(self, material: str = "g10", area: float = 100.0, length: float = 200.0, count: int = 1) -> None:
        """``area`` mm2, ``length`` mm of one."""
        self.material, self.shape = _known(material), _between(area, 0, 1e7, "area") * 1e-6 / (_between(length, 0.1, 1e5, "length") / 1000) * max(0, int(count))

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: U) -> list[float]:
        return []

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        a, b = max(0.005, u.get("warm", 293.0)), max(0.005, u.get("cold", 4.0))
        return {"heat": self.shape * (materials.integral(self.material, b, a) if a >= b else -materials.integral(self.material, a, b))}


_DIODE = ((1.4, 1.644), (4.2, 1.578), (10, 1.420), (20, 1.214), (30, 1.107), (50, 1.071), (77.35, 1.020), (100, 0.9755), (150, 0.868), (200, 0.756), (250, 0.640), (300, 0.519))
SENSORS = {"diode": "silicon diode", "resistor": "thin-film resistor for 1 K to 300 K (as Cernox)", "ruo2": "ruthenium oxide, for 20 mK to 10 K", "pt100": "platinum Pt100"}


def sensed(kind: str, t: float) -> float:
    """V at 10 µA of a diode, ohm of the others. Usual curves: a real sensor comes with its own."""
    if kind == "diode":
        return float(np.interp(t, *zip(*_DIODE)))
    if kind == "resistor":
        return 30.0 + 5200.0 * max(t, 0.05) ** -1.05 + 2.0e4 * math.exp(-max(t, 0.05) / 1.3)
    if kind == "ruo2":
        return 1000.0 * math.exp(min(6.0, 1.3 / max(t, 0.005) ** 0.25)) / math.exp(1.3 / 300 ** 0.25)
    if kind == "pt100":
        c = t - 273.15
        if t >= 73:
            return 100 * (1 + 3.9083e-3 * c - 5.775e-7 * c * c + (-4.183e-12 * (c - 100) * c ** 3 if c < 0 else 0))
        return 0.9 + (sensed("pt100", 73.0) - 0.9) * (max(t, 4) / 73.0) ** 2.1
    raise ValueError(f"the sensor is one of {', '.join(SENSORS)}")


class CryoSensor:
    """A thermometer with its input stage: volts for the ADC of a microcontroller, and the temperature that its curve gives."""
    inputs = ("temperature",)
    outputs = ("signal", "volts", "reading", "own_heat")
    states: tuple[str, ...] = ()
    units = {"temperature": "K", "signal": "1", "volts": "V", "reading": "K", "own_heat": "W"}

    def __init__(self, kind: str = "diode", current: float = 10.0, gain: float = 1.0, contact: float = 0.0, noise: float = 0.0, scale: float = 1.0) -> None:
        """``current`` µA; ``gain`` before the ADC, which ends at 3.3 V; ``contact`` K/W: how badly it is mounted; ``noise`` V; ``scale`` 0.001 if the temperature comes in mK.
        ``signal`` is V for a diode and ohm for the others."""
        if kind not in SENSORS:
            raise ValueError(f"the sensor is one of {', '.join(SENSORS)}")
        self.kind, self.current, self.gain = kind, _between(current, 1e-6, 1e4, "current") * 1e-6, _between(gain, 1e-3, 1e6, "gain")
        self.contact, self.noise, self.scale, self.dice = _between(contact, 0, 1e9, "contact"), _between(noise, 0, 1, "noise"), _between(scale, 1e-6, 1e3, "scale"), random.Random(7)
        self.grid = np.geomspace(0.01, 330, 1500)
        self.curve = np.array([sensed(kind, float(t)) for t in self.grid])
        self.seen: tuple[float, float] = (-1.0, 0.0)

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: U) -> list[float]:
        return []

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        place = max(0.005, u.get("temperature", 293.0) * self.scale)
        own, raw = 0.0, sensed(self.kind, place)
        for _ in range(3):                               # its current warms it above what it sits on
            own = raw * self.current if self.kind == "diode" else raw * self.current ** 2
            raw = sensed(self.kind, place + own * self.contact)
        if t != self.seen[0]:
            self.seen = (t, self.dice.gauss(0, self.noise) if self.noise else 0.0)
        volts = max(0.0, min(3.3, (raw if self.kind == "diode" else raw * self.current) * self.gain + self.seen[1]))
        back = volts / self.gain / (1.0 if self.kind == "diode" else self.current)
        order = slice(None) if self.curve[-1] > self.curve[0] else slice(None, None, -1)
        return {"signal": raw, "volts": volts, "reading": float(np.interp(back, self.curve[order], self.grid[order])) / self.scale, "own_heat": own}


class TemperatureController(_Slow):
    """Holds a temperature with a heater: PI with a ramp, and a limit of its power."""
    inputs = ("measured", "target", "on")
    outputs = ("heater", "percent", "setpoint", "error")
    units = {"measured": "K", "target": "K", "on": "1", "heater": "W", "percent": "%", "setpoint": "K", "error": "K"}
    longest = 10.0

    def __init__(self, p: float = 0.05, i: float = 0.002, most: float = 5.0, ramp: float = 0.0, hurry: float = 600.0) -> None:
        """``p`` W/K, ``i`` W/(K s), ``most`` W, ``ramp`` K/min (0: at once)."""
        self.p, self.i, self.most, self.ramp, self.hurry = _between(p, 0, 1e6, "p"), _between(i, 0, 1e6, "i"), _between(most, 0, 1e5, "most"), _between(ramp, 0, 1e4, "ramp"), _between(hurry, 0.01, 1e5, "hurry")
        self.sum, self.goal, self.heater, self.error = 0.0, None, 0.0, 0.0

    def go(self, dt: float, u: U) -> None:
        now, target = u.get("measured", 293.0), u.get("target", 0.0)
        if u.get("on", 1.0) < 0.5 or target <= 0:
            self.sum, self.goal, self.heater, self.error = 0.0, None, 0.0, 0.0
            return
        if self.goal is None or not self.ramp:
            self.goal = now if self.ramp else target
        if self.ramp:
            most = self.ramp / 60 * dt
            self.goal += max(-most, min(most, target - self.goal))
        self.error = self.goal - now
        wish = self.p * self.error + self.sum
        self.heater = max(0.0, min(self.most, wish))
        if self.heater == wish or (wish - self.heater) * self.error < 0:       # no winding up at the limits
            self.sum = max(0.0, min(self.most, self.sum + self.i * self.error * dt))

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"heater": self.heater, "percent": 100 * self.heater / self.most if self.most else 0.0, "setpoint": self.goal or 0.0, "error": self.error}


class DilutionUnit(_Slow):
    """Still, cold plate and mixing chamber. It begins once 4 K is there and the mixture goes round."""
    inputs = ("four", "circulate", "still_heat", "plate_heat", "mix_heat")
    outputs = ("still", "plate", "mixing", "flow", "power", "four_heat")
    units = {"four": "K", "circulate": "1", "still_heat": "mW", "plate_heat": "uW", "mix_heat": "uW", "still": "K", "plate": "mK", "mixing": "mK", "flow": "umol/s", "power": "uW", "four_heat": "W"}
    longest = 30.0

    def __init__(self, rated: float = 500.0, base: float = 8.0, mass: float = 14.0, own: float = 0.3, start: float = 293.0, hurry: float = 600.0) -> None:
        """``rated`` µmol/s of helium-3, ``base`` mK without load, ``mass`` kg of copper of each plate, ``own`` µW that always reach the mixing chamber. Still heat in mW, that of the others in µW."""
        self.rated, self.base, self.mass, self.own, self.hurry = _between(rated, 1, 1e5, "rated") * 1e-6, _between(base, 1, 100, "base") / 1000, _between(mass, 0.01, 1e4, "mass"), _between(own, 0, 1e4, "own") * 1e-6, _between(hurry, 0.01, 1e5, "hurry")
        self.t = [_between(start, 0.05, 330, "start")] * 3
        self.n, self.condensed, self.four_heat = 0.0, 0.0, 0.0

    def go(self, dt: float, u: U) -> None:
        four = max(2.0, u.get("four", 4.0))
        rounds = u.get("circulate", 1.0) >= 0.5 and four < 5.0 and max(self.t) < 12.0
        self.condensed = min(1.0, self.condensed + dt / 5400) if rounds else max(0.0, self.condensed - dt / 1800)      # 90 minutes to condense the mixture
        self.four_heat = 0.0
        heat = (u.get("still_heat", 0.0) * 1e-3 + 2e-4, u.get("plate_heat", 0.0) * 1e-6 + 1e-5, u.get("mix_heat", 0.0) * 1e-6 + self.own)
        cold = self.condensed >= 1.0
        self.n = coolers.flow(heat[0]) if cold else 0.0
        for n in range(3):
            now = self.t[n]
            store = self.mass * materials.capacity("cu", now)
            if not cold:                                 # the heat switches, or the mixture in the pre-cooling loop
                g = 4.0 * min(1.0, now / 20.0)
                aim = four + heat[n] / g
                self.t[n] = aim + (now - aim) * math.exp(-min(50.0, g * dt / store))
                self.four_heat += g * (self.t[n] - four)
                continue
            aim = coolers.still_temperature(self.n, self.rated) if n == 0 else math.sqrt((0.08 if n == 1 else self.base) ** 2 + heat[n] / (coolers.MIX * max(self.n, 1e-9) * (coolers.EXCHANGE if n == 1 else 1.0)))
            aim = min(aim, 4.0)
            g = max(coolers.MIX * max(self.n, 2e-6) * max(now, 0.02), 30 * self.n if n == 0 else 0.0)      # how strongly the streams pull it there
            self.t[n] = aim + (now - aim) * math.exp(-min(50.0, g * dt / store))
        if cold:
            self.four_heat = 60.0 * self.n
        self.t[2] = min(self.t[2], self.t[1] * 1.5) if cold else self.t[2]

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"still": self.t[0], "plate": 1000 * self.t[1], "mixing": 1000 * self.t[2], "flow": 1e6 * self.n, "power": 1e6 * max(0.0, coolers.mixing(self.n, self.t[2], self.base)), "four_heat": self.four_heat}


class VacuumChamber(_Slow):
    """The insulation vacuum: fore pump, turbo pump, water on the walls, a leak, and cold surfaces that pump."""
    inputs = ("pump", "vent", "coldest", "leak")
    outputs = ("pressure", "turbo", "gauge", "ready")
    units = {"pump": "1", "vent": "1", "coldest": "K", "leak": "mbar*l/s", "pressure": "mbar", "turbo": "%", "gauge": "V", "ready": "1"}
    longest = 20.0

    def __init__(self, volume: float = 60.0, area: float = 3.0, turbo: float = 80.0, fore: float = 2.0, leak: float = 1e-6, start: float = 1013.0, hurry: float = 600.0) -> None:
        """``volume`` litres, ``area`` m2 of wall that gives off water, ``turbo`` and ``fore`` l/s, ``leak`` mbar l/s of its own. ``gauge``: V = 5 + log10(mbar), as usual."""
        self.volume, self.area, self.speed, self.fore, self.leak = _between(volume, 0.1, 1e6, "volume"), _between(area, 0, 1e4, "area"), _between(turbo, 0, 1e5, "turbo"), _between(fore, 0, 1e4, "fore"), _between(leak, 0, 1e3, "leak")
        self.p, self.spin, self.pumped, self.hurry = _between(start, 1e-9, 1100, "start"), 0.0, 0.0, _between(hurry, 0.01, 1e5, "hurry")

    def go(self, dt: float, u: U) -> None:
        on = u.get("pump", 0.0) >= 0.5
        if u.get("vent", 0.0) >= 0.5:
            self.p, self.pumped = self.p + (1013.0 - self.p) * (1 - math.exp(-dt / 20)), 0.0
        self.spin += (dt / 240 if on and self.p < 2.0 else -dt / 400) if self.p < 20 else -dt / 5
        self.spin = max(0.0, min(1.0, self.spin))
        self.pumped = self.pumped + dt if on and self.p < 1.0 else self.pumped
        speed = (self.fore * max(0.0, 1 - 3e-3 / self.p) if on else 0.0) + (self.speed * self.spin ** 2 if on and self.p < 1.0 else 0.0)
        cold = u.get("coldest", 293.0) or 293.0
        water = 3e-4 * self.area / (1 + self.pumped / 3600) * (1.0 if cold > 150 else 0.02)       # it falls as 1/t, and freezes
        if cold < 20:                                    # air freezes on 4 K, about 10 l/s for each cm2; helium does not
            speed += 2000.0
        gas = self.leak + max(0.0, u.get("leak", 0.0)) + (water if self.p < 10 else 0.0)
        if speed > 0:
            at = gas / speed
            self.p = at + (self.p - at) * math.exp(-min(60.0, speed * dt / self.volume))
        else:
            self.p += gas * dt / self.volume
        self.p = max(1e-9, min(1013.0, self.p))

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"pressure": self.p, "turbo": 100 * self.spin, "gauge": max(0.0, min(10.0, 5 + math.log10(self.p))), "ready": 1.0 if self.p < 1e-4 else 0.0}


class HeliumVessel(_Slow):
    """Liquid helium in its vessel: level, pressure, what boils off, a relief valve and a burst disc. A cooler can turn the vapour back."""
    inputs = ("heat", "cooler", "fill")
    outputs = ("level", "litres", "pressure", "temperature", "boils", "gas", "vented", "valve", "burst", "probe")
    units = {"heat": "W", "cooler": "W", "fill": "l/h", "level": "%", "litres": "l", "pressure": "mbar", "temperature": "K", "boils": "l/h", "gas": "m^3/s", "vented": "m^3", "valve": "1", "burst": "1", "probe": "V"}
    longest = 2.0

    def __init__(self, volume: float = 1600.0, litres: float = 1500.0, loss: float = 0.6, opens: float = 200.0, bursts: float = 1000.0, valve: float = 0.3, open: int = 0, hurry: float = 20.0) -> None:
        """``volume`` and ``litres`` of liquid at the beginning, ``loss`` W that always come in; the valve ``opens`` and the disc ``bursts`` at mbar above the air; ``valve`` kg/s that the open valve lets through, the disc has a wide pipe; ``open``: 1 for a dewar with an open neck. ``probe``: 0 to 5 V."""
        self.volume, self.loss, self.opens, self.bursts, self.wide, self.neck, self.hurry = _between(volume, 0.1, 1e6, "volume"), _between(loss, 0, 1e6, "loss"), _between(opens, 1, 1e5, "opens"), _between(bursts, 1, 1e5, "bursts"), _between(valve, 0, 1e4, "valve"), int(open), _between(hurry, 0.01, 1e5, "hurry")
        self.mass = min(_between(litres, 0, 1e6, "litres"), self.volume) / 1000 * coolers.FLUIDS["helium"]["density"]
        self.t, self.out, self.vented, self.valve, self.burst = 4.22, 0.0, 0.0, 0.0, 0.0

    @staticmethod
    def _over(t: float) -> float:
        return 1013.0 * ((t / 4.22) ** 4.7 - 1)          # mbar above the air of helium that boils at t

    def pace(self, u: U) -> float:
        return max(0.01, min(self.longest, 0.02 * max(self.mass, 0.5) * 4500 / max(abs(u.get("heat", 0.0)) + self.loss, 1.0)))

    def go(self, dt: float, u: U) -> None:
        f = coolers.FLUIDS["helium"]
        self.mass = min(self.volume / 1000 * f["density"], self.mass + max(0.0, u.get("fill", 0.0)) / 3600 * dt / 1000 * f["density"])
        if self.mass <= 1e-6:
            self.out, self.mass, self.valve = 0.0, 0.0, 0.0
            self.t = min(293.0, self.t + 0.01 * dt)
            return
        self.t = min(self.t, 5.15)
        watts = u.get("heat", 0.0) + self.loss - max(0.0, u.get("cooler", 0.0)) * max(0.0, min(1.0, (self.t - 3.4) / 0.8))
        over = self._over(self.t)
        self.valve = 1.0 if over > self.opens or (self.valve and over > 0.8 * self.opens) else 0.0
        if over > self.bursts:
            self.burst = 1.0
        store = max(self.mass, 0.2) * 4500.0             # J/K of the liquid
        warmed = self.t + watts * dt / store
        ends = 4.22 if self.neck or self.burst else 4.22 * (1 + 0.8 * self.opens / 1013) ** (1 / 4.7) if self.valve else 99.0
        self.out = 0.0
        if warmed > ends:                                # what is above goes out as gas
            most = 1e9 if self.neck or self.burst else self.wide * max(over, 0.0) / self.opens
            self.out = min(self.mass / dt, most, (warmed - ends) * store / f["latent"] / dt)
            self.mass -= self.out * dt
            warmed -= self.out * dt * f["latent"] / store          # what a small valve cannot let out makes it warmer still
        self.t = max(2.5, min(5.15, warmed))
        self.vented += self.out * dt / f["gas"]

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        f = coolers.FLUIDS["helium"]
        litres = self.mass / f["density"] * 1000
        share = litres / self.volume
        return {"level": 100 * share, "litres": litres, "pressure": self._over(min(self.t, 5.15)) if self.mass else 0.0, "temperature": self.t, "boils": self.out * 3600 / f["density"] * 1000, "gas": self.out / f["gas"], "vented": self.vented, "valve": self.valve, "burst": self.burst, "probe": 5 * share}


class SuperconductingMagnet(_Slow):
    """A magnet with its supply, persistent switch and quench. The heat goes into the helium."""
    inputs = ("target", "switch_heater", "temperature", "kick")
    outputs = ("current", "leads", "field", "voltage", "heat", "hottest", "quenched", "persistent", "energy", "margin")
    units = {"target": "A", "switch_heater": "1", "temperature": "K", "kick": "1", "current": "A", "leads": "A", "field": "T", "voltage": "V", "heat": "W", "hottest": "K", "quenched": "1", "persistent": "1", "energy": "MJ", "margin": "K"}
    longest = 0.25

    def __init__(self, henry: float = 56.1, tesla: float = 1.5, amps: float = 400.0, peak: float = 5.0, wire: str = "nbti", density: float = 1490.0, mass: float = 970.0, ramp: float = 0.5, protection: float = 1.0, start: float = 0.0, hurry: float = 20.0) -> None:
        """``tesla`` at ``amps``, with ``peak`` T on the wire and ``density`` A/mm2 in the superconductor there; ``ramp`` A/s; ``mass`` kg of winding; ``protection``: 1 quench heaters, 0 none."""
        if wire not in magnet.WIRES:
            raise ValueError("the wire is nbti or nb3sn")
        self.henry, self.tesla, self.amps, self.peak, self.wire, self.density = _between(henry, 1e-6, 1e6, "henry"), float(tesla), _between(amps, 1e-3, 1e6, "amps"), _between(peak, 1e-3, 50, "peak"), wire, _between(density, 1, 1e6, "density")
        self.mass, self.ramp, self.safe, self.hurry = _between(mass, 1e-3, 1e6, "mass"), _between(ramp, 1e-6, 1e5, "ramp"), float(protection) >= 0.5, _between(hurry, 0.01, 1e5, "hurry")
        self.i = self.lead = float(start)
        self.hot, self.normal, self.volts, self.heat, self.kelvin = 4.22, -1.0, 0.0, 0.0, 9.0
        self.cache: tuple[float, float] = (-1.0, 9.0)

    def _sharing(self) -> float:
        share = round(abs(self.i) / self.amps, 2)
        if share != self.cache[0]:
            low, high = 0.5, magnet.WIRES[self.wire]["tc"]
            for _ in range(24):
                mid = (low + high) / 2
                low, high = (mid, high) if magnet.critical(self.wire, max(0.05, share * self.peak), mid) > share * self.density else (low, mid)
            self.cache = (share, low)
        return self.cache[1]

    def pace(self, u: U) -> float:
        return 0.01 if self.normal >= 0 else self.longest

    def go(self, dt: float, u: U) -> None:
        bath, closed = max(1.5, u.get("temperature", 4.22)), u.get("switch_heater", 1.0) < 0.5
        self.kelvin = self._sharing() - bath
        if self.normal < 0:
            self.hot, self.heat = bath, 0.0
            if abs(self.i) > 0.02 * self.amps and (self.kelvin <= 0 or u.get("kick", 0.0) >= 0.5):
                self.normal = 0.0
        if self.normal >= 0:                             # the supply switches off, the winding turns its energy into heat
            self.normal += dt
            full = 0.0025 * self.henry * 5.0             # ohm of the whole winding at 50 K, so that it is over in some seconds
            spread = min(1.0, (self.normal / (1.0 if self.safe else 6.0)) ** 2) if self.normal > 0.3 or not self.safe else 0.002
            ohm = full * spread * max(0.05, self.hot / 50.0)
            share = max(spread, 0.02)
            lost = min(0.5, ohm / self.henry * dt)
            joule = self.henry * self.i ** 2 / 2 * (1 - (1 - lost) ** 2)
            self.volts, self.heat = ohm * abs(self.i) * (1 - spread), joule / dt
            self.i *= 1 - lost
            self.lead = 0.0
            self.hot = min(1500.0, self.hot + joule / (self.mass * share * materials.capacity("cu", max(self.hot, 10.0))))
            if abs(self.i) < 0.005 * self.amps:
                self.hot += (bath - self.hot) * min(1.0, dt / 60)
                self.heat = 0.0
                self.i = 0.0
                if self.hot < bath + 1 and abs(u.get("target", 0.0)) < 1e-6 and u.get("kick", 0.0) < 0.5:
                    self.normal = -1.0                   # cold again, and the supply is at zero
            return
        gap = u.get("target", 0.0) - self.lead
        rate = max(-self.ramp, min(self.ramp, gap / dt)) if not closed else max(-10 * self.ramp, min(10 * self.ramp, gap / dt))
        self.lead += rate * dt
        self.volts = 0.0
        if closed:
            self.i *= 1 - 1e-12 * dt                     # 1e-8 a year or so of resistance in the joints
        else:
            if abs(self.lead - self.i) > 0.05 * self.amps:        # the switch opens onto leads at another current: that is a quench
                self.normal = 0.0
                return
            self.volts = self.henry * (self.lead - self.i) / dt
            self.i = self.lead

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"current": self.i, "leads": self.lead, "field": self.tesla * self.i / self.amps, "voltage": self.volts, "heat": self.heat, "hottest": self.hot, "quenched": 1.0 if self.normal >= 0 else 0.0,
                "persistent": 1.0 if self.normal < 0 and u.get("switch_heater", 1.0) < 0.5 and abs(self.i) > 0 else 0.0, "energy": self.henry * self.i ** 2 / 2e6, "margin": self.kelvin}


class RoomAir(_Slow):
    """The air in the room of a cryostat: helium or nitrogen gas drives the oxygen out."""
    inputs = ("gas", "fan")
    outputs = ("oxygen", "alarm")
    units = {"gas": "m^3/s", "fan": "1", "oxygen": "%", "alarm": "1"}
    longest = 5.0

    def __init__(self, volume: float = 120.0, changes: float = 6.0, boost: float = 20.0, pipe: float = 0.0, hurry: float = 20.0) -> None:
        """``volume`` m3; the air ``changes`` an hour, ``boost`` with the fan; ``pipe``: share of the gas that a quench pipe leads outside."""
        self.volume, self.changes, self.boost, self.pipe, self.hurry, self.o2 = _between(volume, 1, 1e6, "volume"), _between(changes, 0, 1e3, "changes"), _between(boost, 0, 1e3, "boost"), _between(pipe, 0, 1, "pipe"), _between(hurry, 0.01, 1e5, "hurry"), 20.9

    def go(self, dt: float, u: U) -> None:
        gas = max(0.0, u.get("gas", 0.0)) * (1 - self.pipe) / self.volume
        air = (self.boost if u.get("fan", 0.0) >= 0.5 else self.changes) / 3600
        whole = gas + air
        if whole > 0:
            at = 20.9 * air / whole
            self.o2 = at + (self.o2 - at) * math.exp(-whole * dt)

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"oxygen": self.o2, "alarm": 1.0 if self.o2 < 19.5 else 0.0}


class QubitLine:
    """A coaxial line with attenuators at 4 K, the cold plate and the mixing chamber: the noise at its end."""
    inputs = ("four", "plate", "mixing")
    outputs = ("photons", "noise", "attenuation")
    states: tuple[str, ...] = ()
    units = {"four": "K", "plate": "mK", "mixing": "mK", "photons": "1", "noise": "mK", "attenuation": "dB"}

    def __init__(self, at_four: float = 20.0, at_plate: float = 20.0, at_mixing: float = 20.0, ghz: float = 6.0) -> None:
        """Attenuators in dB."""
        self.db, self.ghz = [_between(v, 0, 100, "attenuation") for v in (at_four, at_plate, at_mixing)], _between(ghz, 0.1, 100, "ghz")

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: U) -> list[float]:
        return []

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        n = lines.noise([(max(1e-3, u.get("four", 4.0)), self.db[0]), (max(1e-3, u.get("plate", 100.0) / 1000), self.db[1]), (max(1e-3, u.get("mixing", 10.0) / 1000), self.db[2])], self.ghz)[-1]
        return {"photons": n, "noise": 1000 * lines.temperature_of(n, self.ghz), "attenuation": sum(self.db)}


class Transmon:
    """A superconducting qubit that is driven and read out again and again: how often it is found excited."""
    inputs = ("mixing", "photons", "pulse", "detuning")
    outputs = ("excited", "shot", "t1", "t2", "idle", "works")
    states: tuple[str, ...] = ()
    units = {"mixing": "mK", "photons": "1", "pulse": "ns", "detuning": "MHz", "excited": "1", "shot": "1", "t1": "us", "t2": "us", "idle": "1", "works": "1"}

    def __init__(self, ghz: float = 5.0, t1: float = 100.0, rabi: float = 10.0, chi: float = 0.5, kappa: float = 1.0, readout_error: float = 0.02) -> None:
        """``rabi`` MHz while the pulse lasts; ``chi`` and ``kappa`` MHz of its readout resonator. ``excited`` is the mean, ``shot`` one measurement, ``idle`` how often noise alone excites it."""
        self.ghz, self.t1, self.rabi, self.chi, self.kappa, self.wrong, self.dice = _between(ghz, 0.1, 50, "ghz"), _between(t1, 0.01, 1e6, "t1"), _between(rabi, 0, 1e3, "rabi"), float(chi), _between(kappa, 1e-3, 1e3, "kappa"), _between(readout_error, 0, 0.5, "readout_error"), random.Random(3)
        self.seen: tuple[float, float] = (-1.0, 0.0)

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: U) -> list[float]:
        return []

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        kelvin, n = max(1e-3, u.get("mixing", 10.0) / 1000), max(0.0, u.get("photons", 0.0))
        works = kelvin < 1.0                             # aluminium is superconducting below 1.2 K; the gap must be far above the temperature
        q = lines.qubit(n, n, kelvin, self.ghz, self.t1, self.chi, self.kappa)
        pulse, off = max(0.0, u.get("pulse", 0.0)) / 1000, u.get("detuning", 0.0)          # µs, MHz
        whole = math.hypot(self.rabi, off)
        fades = math.exp(-pulse * (0.75 / q["t1"] + 0.5 / q["t2"]))
        flip = (self.rabi / whole) ** 2 * (1 - math.cos(2 * math.pi * whole * pulse) * fades) / 2 if whole and pulse else 0.0
        found = q["excited"] + (1 - 2 * q["excited"]) * flip if works else 0.5
        seen = self.wrong + (1 - 2 * self.wrong) * found
        if t != self.seen[0]:
            self.seen = (t, 1.0 if self.dice.random() < seen else 0.0)
        return {"excited": seen, "shot": self.seen[1], "t1": q["t1"] if works else 0.0, "t2": q["t2"] if works else 0.0, "idle": q["excited"] if works else 0.5, "works": 1.0 if works else 0.0}


class SpinEcho:
    """A sample in an MRI magnet: a pulse, the decay after it, and the echo. The receiver listens at a fixed frequency, so a drifting field turns the signal."""
    inputs = ("field", "flip")
    outputs = ("signal", "real", "imaginary", "larmor", "offset", "pulse")
    states: tuple[str, ...] = ()
    units = {"field": "T", "flip": "deg", "signal": "1", "real": "1", "imaginary": "1", "larmor": "MHz", "offset": "Hz", "pulse": "1"}

    def __init__(self, receiver: float = 63.8655, t1: float = 800.0, t2: float = 80.0, ppm: float = 0.5, echo: float = 30.0, repeat: float = 200.0) -> None:
        """``receiver`` MHz; ``t1``, ``t2`` ms of the tissue; ``ppm`` that the field differs over the sample; ``echo`` and ``repeat`` ms."""
        self.receiver, self.t1, self.t2, self.ppm = _between(receiver, 1e-3, 2000, "receiver"), _between(t1, 0.1, 1e6, "t1"), _between(t2, 0.1, 1e6, "t2"), _between(ppm, 0, 1e5, "ppm")
        self.echo, self.repeat = _between(echo, 1, 1e5, "echo"), _between(repeat, 1.5 * echo, 1e6, "repeat")

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: U) -> list[float]:
        return []

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        b, flip = abs(u.get("field", 0.0)), math.radians(u.get("flip", 90.0) or 90.0)
        larmor = b * magnet.GAMMA
        off = (larmor - self.receiver) * 1e6
        ms = (t * 1000) % self.repeat
        back = math.exp(-self.repeat / self.t1)
        size = b / 1.5 * math.sin(flip) * (1 - back) / max(1e-9, 1 - math.cos(flip) * back) * math.exp(-(off / 5e4) ** 2)       # the receiver hears 50 kHz to each side
        spread = math.pi * self.ppm * 1e-6 * larmor * 1e6 / 1000                          # 1/ms
        half = self.echo / 2
        since = ms if ms < half else abs(ms - self.echo)
        level = size * math.exp(-ms / self.t2) * math.exp(-spread * since)
        turn = 2 * math.pi * off * (ms if ms < half else ms - self.echo) / 1000
        return {"signal": level, "real": level * math.cos(turn), "imaginary": level * math.sin(turn), "larmor": larmor, "offset": max(-1e6, min(1e6, off)), "pulse": 1.0 if ms < 1.0 or abs(ms - half) < 0.5 else 0.0}

