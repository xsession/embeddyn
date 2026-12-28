"""The cooling of a laptop as one machine: processors, heat pipes, fins, blowers with their motors, and what one hears of them.

:class:`Cooling` is a simulator for a project (``backend: python``, ``model: embeddyn.mechatronics.cooling:Cooling``). Its two
fans take a PWM duty and give tacho pulses, its two processors take a power and give the voltage of the thermistor beside
them, so a firmware can control it. :func:`steady` finds the state that it settles in, :func:`quietest` the pair of fan
speeds that keeps the processors cool with the least noise.

What it knows of a fan comes from a file, made from runs of a flow simulation by :func:`fan_from_runs`: flow and shaft power at one
speed for several losses in the outlets, and the noise. A loss is in heads of the outlet's speed, ``pressure = loss · ρ/2 · v²``, so it
stays the same at every speed, and other speeds follow from the fan laws: flow with the speed, power with its cube. Nothing in this
module stands in for a missing run: without a file there is no fan.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .adapters.engine import Engine

AIR_DENSITY, AIR_HEAT, AIR_CONDUCTIVITY, AIR_VISCOSITY, PRANDTL = 1.16, 1006.0, 0.026, 1.6e-5, 0.71
PULSES = 2                                   # of a tacho in a turn


def add_levels(levels: Iterable[float]) -> float:
    """Sounds that do not know of each other, together: dB."""
    total = sum(10.0 ** (level / 10.0) for level in levels if level > -200.0)
    return 10.0 * math.log10(total) if total > 0.0 else -200.0


@dataclass(frozen=True)
class Fan:
    """A blower at `rpm`: points (loss in its outlets, flow m³/s, shaft power W), the least loss first."""
    rpm: float
    points: tuple[tuple[float, float, float], ...]
    dba: float | None = None                 # at the user's place, `dba_m` from the fan
    dba_m: float = 0.67
    exponent: float = 50.0                   # dB per tenfold speed
    blades: int = 0
    inertia: float = 2.0e-6                  # kg m²
    name: str = ""

    def __post_init__(self) -> None:
        if self.rpm <= 0 or not self.points or any(b[0] <= a[0] for a, b in zip(self.points, self.points[1:])):
            raise ValueError("a fan needs a speed and a point or more, from the least loss to the most")

    def at(self, loss: float) -> tuple[float, float]:
        """(flow, shaft power) at the fan's own speed. Between the runs along log(1 + loss); beyond them the nearest run counts."""
        first, last = self.points[0], self.points[-1]
        if loss <= first[0]:
            return first[1], first[2]
        for a, b in zip(self.points, self.points[1:]):
            if loss <= b[0]:
                s = (math.log1p(loss) - math.log1p(a[0])) / (math.log1p(b[0]) - math.log1p(a[0]))
                return a[1] + s * (b[1] - a[1]), a[2] + s * (b[2] - a[2])
        return last[1], last[2]

    def noise(self, rpm: float, metres: float | None = None) -> float:
        """dB(A) of this fan alone at the user's place, or as loud as it is at another distance in the open."""
        if self.dba is None:
            raise ValueError(f"no noise was calculated for the fan {self.name}")
        if rpm < 60.0:
            return -200.0
        near = 20.0 * math.log10(self.dba_m / metres) if metres else 0.0
        return self.dba + self.exponent * math.log10(rpm / self.rpm) + near


def fan_from_dict(raw: Mapping[str, Any]) -> Fan:
    return Fan(rpm=float(raw["rpm"]), points=tuple(tuple(float(v) for v in p) for p in raw["points"]), dba=raw.get("dba"),  # type: ignore[misc]
               dba_m=float(raw.get("dba_m", 0.67)), exponent=float(raw.get("exponent", 50.0)), blades=int(raw.get("blades", 0)),
               inertia=float(raw.get("inertia", 2.0e-6)), name=str(raw.get("name", "")))


def read_fans(path: Path | str) -> dict[str, Fan]:
    """The fans of a file: ``{"fans": {id: {...}}}``."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return {key: fan_from_dict({"name": key, **value}) for key, value in raw["fans"].items()}


def fan_from_runs(folder: Path | str, variant: str, rpm: int = 4000) -> dict[str, Any]:
    """A fan's entry for the file, from the finished runs of a blower study (``cfd-solve batch``) with nothing in front of its openings."""
    points, dba = [], None
    for path in Path(folder).glob(f"runs/{variant}_i0_o0_r{rpm}_k*/fan_report.json"):
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["true_sound_speed"]:
            dba = next(m["a_weighted_db"] for m in report["microphones"] if m["name"] == "user")
            continue
        loss = float(re.search(r"_k([0-9.]+)_", path.parent.name).group(1))          # type: ignore[union-attr]
        flow = sum(p["flow_m3_per_s"] for p in report["planes"] if p["name"] in ("outlet", "side outlet"))
        points.append((loss, flow, report["rotor"]["shaft_power_w"]))
    return {"rpm": rpm, "points": sorted(points), "dba": dba}


@dataclass(frozen=True)
class Fins:
    """A stack of fins in one fan's outlets."""
    area_m2: float = 1.125e-3                 # of the outlets, across the air
    length_m: float = 0.006                  # along the air
    gap_m: float = 1.0e-3
    pitch_m: float = 1.2e-3

    def conductance(self, flow: float) -> float:
        """W per K between the fins and the air that comes in, at `flow` m³/s. Laminar flow that develops between plates."""
        still = 0.05                         # W/K left without a fan: a guess, small against the rest
        if flow <= 1e-9:
            return still
        faces = 2.0 * self.area_m2 / self.pitch_m * self.length_m
        speed = flow / (self.area_m2 * self.gap_m / self.pitch_m)
        graetz = 2.0 * self.gap_m / self.length_m * (speed * 2.0 * self.gap_m / AIR_VISCOSITY) * PRANDTL
        nusselt = 7.54 + 0.03 * graetz / (1.0 + 0.016 * graetz ** (2.0 / 3.0))
        film = nusselt * AIR_CONDUCTIVITY / (2.0 * self.gap_m)
        capacity = AIR_DENSITY * AIR_HEAT * flow
        return still + capacity * (1.0 - math.exp(-film * faces / capacity))


@dataclass(frozen=True)
class Laptop:
    """The numbers of a cooling system. Resistances in K/W, capacities in J/K, losses of the air in heads of the outlet's speed."""
    left: Fan
    right: Fan
    cpu_to_pipes: float = 0.45
    gpu_to_pipes: float = 0.25
    pipes_to_fins: float = 0.12              # to each of the two stacks
    cpu_capacity: float = 12.0
    gpu_capacity: float = 25.0
    pipes_capacity: float = 110.0
    fins_capacity: float = 22.0
    case: float = 0.3                        # W/K from the pipes through the case, without a fan
    left_fins: Fins = field(default_factory=Fins)
    right_fins: Fins = field(default_factory=Fins)
    fins_loss: float = 2.0                   # of the air in the fins
    grille_loss: float = 0.4                 # and in the grille below each fan while it is free
    blocked: float = 0.0                     # share of the bottom's grille that is covered, 0 to 0.95
    warm_back: float = 0.1                   # share of the heated air's warmth that comes in again
    supply: float = 5.0
    motor_resistance: float = 3.0
    motor_constant: float = 0.0085           # V s/rad and N m/A
    motor_friction: float = 1.0e-4           # N m
    metres: float = 0.0                      # where the noise is heard; 0: the user's place of the fan's runs
    background: float = 0.0                  # dB(A) of the room

    def loss(self) -> float:
        open_share = 1.0 - min(max(self.blocked, 0.0), 0.95)
        return self.fins_loss + self.grille_loss / open_share ** 2

    def air(self, rpm: float, fan: Fan) -> tuple[float, float]:
        """(flow m³/s, shaft power W) of a fan in its place."""
        if rpm <= 0.0:
            return 0.0, 0.0
        flow, power = fan.at(self.loss())
        s = rpm / fan.rpm
        return flow * s, power * s ** 3

    def noise(self, left_rpm: float, right_rpm: float) -> float:
        levels = [f.noise(n, self.metres or None) for f, n in ((self.left, left_rpm), (self.right, right_rpm))]
        return add_levels([*levels, self.background] if self.background > 0.0 else levels)


STATES = ("cpu", "gpu", "pipes", "left fins", "right fins")


def heat_flows(m: Laptop, t: Sequence[float], cpu_w: float, gpu_w: float, room: float, rpm: Sequence[float]) -> tuple[list[float], float]:
    """(K/s of each of the :data:`STATES`, W into the room)."""
    cpu, gpu, pipes, left, right = t
    into, out = [], 0.0
    for fins_t, fins, fan, n in ((left, m.left_fins, m.left, rpm[0]), (right, m.right_fins, m.right, rpm[1])):
        # What the air takes also warms the air that comes in: a share of its warmth returns.
        g = fins.conductance(m.air(n, fan)[0]) * (1.0 - m.warm_back)
        gone = g * (fins_t - room)
        out += gone
        into.append(((pipes - fins_t) / m.pipes_to_fins - gone) / m.fins_capacity)
    a, b = (cpu - pipes) / m.cpu_to_pipes, (gpu - pipes) / m.gpu_to_pipes
    spread = (pipes - left) / m.pipes_to_fins + (pipes - right) / m.pipes_to_fins
    lost = m.case * (pipes - room)
    return [(cpu_w - a) / m.cpu_capacity, (gpu_w - b) / m.gpu_capacity, (a + b - spread - lost) / m.pipes_capacity, *into], out + lost


def steady(m: Laptop, cpu_w: float, gpu_w: float, room: float, left_rpm: float, right_rpm: float) -> dict[str, float]:
    """Where the temperatures settle."""
    way = []
    for fins, fan, n in ((m.left_fins, m.left, left_rpm), (m.right_fins, m.right, right_rpm)):
        way.append(1.0 / (m.pipes_to_fins + 1.0 / (fins.conductance(m.air(n, fan)[0]) * (1.0 - m.warm_back))))
    pipes = room + (cpu_w + gpu_w) / (sum(way) + m.case)
    return {"cpu": pipes + cpu_w * m.cpu_to_pipes, "gpu": pipes + gpu_w * m.gpu_to_pipes, "pipes": pipes,
            "noise": m.noise(left_rpm, right_rpm), "fan_power": sum(m.air(n, f)[1] for f, n in ((m.left, left_rpm), (m.right, right_rpm)))}


def quietest(m: Laptop, cpu_w: float, gpu_w: float, room: float, cpu_limit: float, gpu_limit: float,
             slowest: float = 800.0, fastest: float = 4000.0, apart: float = 0.0) -> dict[str, float] | None:
    """The two speeds that keep both processors under their limits with the least noise, `apart` rpm or more from each other
    (two nearly equal tones beat). None when full speed is not enough."""
    def cool(a: float, b: float) -> bool:
        s = steady(m, cpu_w, gpu_w, room, a, b)
        return s["cpu"] <= cpu_limit and s["gpu"] <= gpu_limit
    if cool(0.0, 0.0):
        return {"left": 0.0, "right": 0.0, **steady(m, cpu_w, gpu_w, room, 0.0, 0.0)}
    best = None
    steps = 65
    for i in range(steps):
        a = slowest + (fastest - slowest) * i / (steps - 1)
        if not cool(a, fastest):
            continue
        low, high = slowest, fastest
        if cool(a, slowest):
            high = slowest
        for _ in range(24):
            mid = 0.5 * (low + high)
            low, high = (low, mid) if cool(a, mid) else (mid, high)
        b = high
        if abs(a - b) < apart:
            b = a + apart
        if b > fastest:
            continue
        s = steady(m, cpu_w, gpu_w, room, a, b)
        if best is None or s["noise"] < best["noise"]:
            best = {"left": a, "right": b, **s}
    return best


def thermistor_volts(celsius: float, supply: float = 3.3, pull_up: float = 10_000.0, r25: float = 10_000.0, beta: float = 3435.0) -> float:
    """Of a 10 kΩ thermistor to ground with a pull-up."""
    r = r25 * math.exp(beta * (1.0 / (celsius + 273.15) - 1.0 / 298.15))
    return supply * r / (r + pull_up)


NUMBERS = ("cpu_to_pipes", "gpu_to_pipes", "pipes_to_fins", "cpu_capacity", "gpu_capacity", "pipes_capacity", "fins_capacity", "case", "fins_loss",
           "grille_loss", "blocked", "warm_back", "supply", "motor_resistance", "motor_constant", "motor_friction", "metres", "background")


def read_laptop(path: Path | str) -> Laptop:
    """A laptop of a file: ``{"fans": {...}, "left": id, "right": id, "numbers": {...}, "left_fins": {...}, "right_fins": {...}}``."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    fans = read_fans(path)
    unknown = set(raw.get("numbers") or {}) - set(NUMBERS)
    if unknown:
        raise ValueError(f"{path}: unknown numbers: {', '.join(sorted(unknown))}")
    return Laptop(left=fans[raw["left"]], right=fans[raw["right"]], left_fins=Fins(**raw.get("left_fins", {})), right_fins=Fins(**raw.get("right_fins", {})),
                  **{k: float(v) for k, v in (raw.get("numbers") or {}).items()})


class Cooling(Engine):
    """The cooling system in a run."""
    inputs = ("cpu_power", "gpu_power", "room", "left_duty", "right_duty", "blocked")
    outputs = ("cpu_temperature", "gpu_temperature", "pipes_temperature", "cpu_sensor", "gpu_sensor", "left_rpm", "right_rpm", "left_pulses",
               "right_pulses", "left_angle", "right_angle", "left_flow", "right_flow", "heat", "noise", "beat", "power")
    units = {"cpu_power": "W", "gpu_power": "W", "room": "degC", "left_duty": "1", "right_duty": "1", "blocked": "1", "cpu_temperature": "degC",
             "gpu_temperature": "degC", "pipes_temperature": "degC", "cpu_sensor": "V", "gpu_sensor": "V", "left_rpm": "rpm", "right_rpm": "rpm",
             "left_pulses": "1", "right_pulses": "1", "left_angle": "deg", "right_angle": "deg",
             "left_flow": "m3/h", "right_flow": "m3/h", "heat": "W", "noise": "dB", "beat": "Hz", "power": "W"}

    def __init__(self, laptop: str = "laptop.json", start_temperature: float = 25.0, sensor_seconds: float = 1.5) -> None:
        if sensor_seconds <= 0.0:
            raise ValueError("sensor_seconds must be more than 0")
        self.file, self.sensor_seconds = laptop, sensor_seconds
        self.t = [float(start_temperature)] * 5
        self.felt = [float(start_temperature)] * 2
        self.speed = [0.0, 0.0]              # rad/s
        self.turned = [0.0, 0.0]             # turns
        self.m: Laptop | None = None

    def start(self, values: Mapping[str, float]) -> None:
        self.m = read_laptop(Path(self.folder) / self.file)

    def _advance(self, dt: float, u: Mapping[str, float], m: Laptop) -> tuple[float, float]:
        power = 0.0
        for k, (fan, duty) in enumerate(((m.left, u["left_duty"]), (m.right, u["right_duty"]))):
            w = self.speed[k]
            volts = m.supply * min(max(duty, 0.0), 1.0)
            # The driver does not brake: with less voltage than the motor makes, no current flows.
            current = max(0.0, (volts - m.motor_constant * w) / m.motor_resistance)
            shaft = m.air(w * 30.0 / math.pi, fan)[1]
            load = shaft / w if w > 1e-3 else 0.0
            push = m.motor_constant * current
            hold = m.motor_friction if w > 1e-3 or push > m.motor_friction else push
            # Implicit in the damping by the back-EMF and the air, so that a long step stays stable.
            damp = (m.motor_constant ** 2 / m.motor_resistance if current > 0.0 else 0.0) + (2.0 * load / w if w > 1e-3 else 0.0)
            self.speed[k] = max(0.0, w + dt * (push - load - hold) / (fan.inertia + dt * damp))
            self.turned[k] += 0.5 * (w + self.speed[k]) * dt / (2.0 * math.pi)
            power += volts * current
        rates, heat = heat_flows(m, self.t, u["cpu_power"], u["gpu_power"], u["room"], [w * 30.0 / math.pi for w in self.speed])
        self.t = [a + dt * b for a, b in zip(self.t, rates)]
        share = 1.0 - math.exp(-dt / self.sensor_seconds)
        self.felt = [f + share * (t - f) for f, t in zip(self.felt, self.t)]
        return power, heat

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        assert self.m is not None
        m = replace(self.m, blocked=values.get("blocked", 0.0))
        steps = max(1, math.ceil((until - now) / 0.02 - 1e-9))
        power = heat = 0.0
        for _ in range(steps):
            power, heat = self._advance((until - now) / steps, values, m)
        rpm = [w * 30.0 / math.pi for w in self.speed]
        blades = m.left.blades, m.right.blades
        tones = [n / 60.0 * b for n, b in zip(rpm, blades)]
        return {"cpu_temperature": self.t[0], "gpu_temperature": self.t[1], "pipes_temperature": self.t[2],
                "cpu_sensor": thermistor_volts(self.felt[0]), "gpu_sensor": thermistor_volts(self.felt[1]), "left_rpm": rpm[0], "right_rpm": rpm[1],
                # The counter of a microcontroller's timer: 16 bits.
                "left_pulses": float(int(self.turned[0] * PULSES) % 65536), "right_pulses": float(int(self.turned[1] * PULSES) % 65536),
                "left_angle": self.turned[0] % 1.0 * 360.0, "right_angle": self.turned[1] % 1.0 * 360.0,
                "left_flow": m.air(rpm[0], m.left)[0] * 3600.0, "right_flow": m.air(rpm[1], m.right)[0] * 3600.0, "heat": heat,
                "noise": max(0.0, m.noise(*rpm)), "beat": abs(tones[0] - tones[1]) if min(rpm) > 60.0 else 0.0, "power": power}

    def save(self) -> Any:
        return {"t": self.t, "felt": self.felt, "speed": self.speed, "turned": self.turned}

    def load(self, value: Any) -> None:
        self.t, self.felt, self.speed, self.turned = (list(value[k]) for k in ("t", "felt", "speed", "turned"))
