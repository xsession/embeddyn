"""The patient table of a scanner: lift, horizontal travel, brakes, sensors, and what fails in them.

Lift: servo motor - toothed gear 5:1 - ball screw at the foot of a scissor. The lower the table, the more force the screw needs,
and a ball screw does not hold by itself: the load turns it back. Two brakes, that a spring closes, hold it: one on the motor, one
on the screw behind the gear. Below the nut runs a safety nut. Travel: servo motor - gear 10:1 - toothed belt - carriage, one brake.

Height and travel are those of the carriage. The tabletop on it is long and soft: it sways along the travel like a published one
(US9161726B2: 5 Hz, damping 0.025, ``986 / (s2 + 1.57 s + 986)``), and its end sags with the load and the cube of its reach.

Motor data, brake torques, stiffness and friction are not published for any scanner. Those here are chosen to be plausible, so
the distances in which this table stops say nothing about a real one.

:class:`TablePlant` is the machine alone, for tests in plain Python; :class:`PatientTable` is it as a part of a project.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

from ..adapters.engine import Engine

GRAVITY = 9.81
LOWEST, HIGHEST, TRAVEL = 460.0, 830.0, 3885.0                    # mm, of the Mediso AnyScan's table
ARM, FOOT = 750.0, 460.0 - 750.0 * math.sin(math.radians(12))     # mm: scissor arm; height of its lower joint in table height
LEAD, LIFT_GEAR, TRAVEL_GEAR, PULLEY = 5.0, 5.0, 10.0, 25.0       # mm per screw turn; motor turns per screw turn; ...; mm radius
COUNTS = 4096                                                    # of both motor encoders, per turn of the motor
LIFT_PER_TURN = LEAD / LIFT_GEAR                                 # mm of the nut for a turn of the motor
TRAVEL_PER_TURN = 2 * math.pi * PULLEY / TRAVEL_GEAR             # mm of the belt for a turn of the motor
RATED_LOAD = 229.0                                               # kg
_CLOSED = math.sqrt(ARM ** 2 - (LOWEST - FOOT) ** 2)             # mm: foot of the scissor at the lowest height


def height_of(nut: float) -> float:
    """Table height for the way of the nut from the lowest place, mm."""
    foot = min(_CLOSED - nut, ARM)
    return FOOT + math.sqrt(ARM ** 2 - foot ** 2)


def nut_of(height: float) -> float:
    return _CLOSED - math.sqrt(max(ARM ** 2 - (height - FOOT) ** 2, 0.0))


def slope_of(nut: float) -> float:
    """How far the table rises for 1 mm of the nut."""
    foot = min(_CLOSED - nut, ARM - 1e-6)
    return foot / math.sqrt(ARM ** 2 - foot ** 2)


class _Brake:
    """Closed by a spring, opened by a coil: it takes 30 ms to close and 40 ms to open."""

    def __init__(self) -> None:
        self.closed = 1.0

    def step(self, release: bool, dt: float) -> float:
        self.closed = max(0.0, self.closed - dt / 0.04) if release else min(1.0, self.closed + dt / 0.03)
        return self.closed


def _slide(speed: float, push: float, hold: float, mass: float, dt: float) -> float:
    """The new speed of a mass with dry friction: it sticks as long as `hold` is more than `push`."""
    if speed == 0.0:
        return 0.0 if abs(push) <= hold else (push - math.copysign(hold, push)) / mass * dt
    new = speed + (push - math.copysign(hold, speed)) / mass * dt
    return 0.0 if new * speed < 0 and abs(push) <= hold else new


class TablePlant:
    """Millimetres, newtons, kilograms, seconds. Set the attributes under "what fails" at any time."""

    def __init__(self, height: float = 600.0, travel: float = 0.0, load: float = 75.0) -> None:
        self.load, self.moved = float(load), 150.0                # the patient; what the lift carries beside that (kg)
        self.nut, self.nut_speed = nut_of(height), 0.0
        self.motor, self.motor_speed = self.nut, 0.0              # the motor's place as mm of the nut
        self.x, self.x_speed = float(travel), 0.0
        self.sway, self.sway_speed = 0.0, 0.0                     # of the tabletop against its carriage, mm
        self.brakes = {name: _Brake() for name in ("motor", "screw", "travel")}
        self.time = 0.0
        self.dropped = 0.0                                       # mm onto the safety nut
        self._was = 0.0
        self.zero = self.motor, self.x                           # where the encoders were switched on
        # what fails: 1 is healthy
        self.motor_brake = self.screw_brake = self.travel_brake = 1.0
        self.coupling = self.main_nut = 1.0                      # 0: broken
        self.drag = 0.0                                          # N at the nut, a screw that runs hard
        self.obstacle = math.inf                                 # mm of travel, something in the way
        self.touch = 0.0                                         # N on the pad at the front of the tabletop

    # -- what the machine is at the moment ---------------------------------------------------------------------------------------
    @property
    def height(self) -> float:
        nut = max(self.nut, 0.0)
        # the screw and the frame give way under the force: at the lowest height 1 mm of table for 13 kN
        soft = self._force(nut) / 6e4
        wave = 0.01 * math.sin(2 * math.pi * nut / LEAD)          # mm, the screw's own error in each turn
        return height_of(max(nut - soft - wave, 0.0)) - self.dropped

    @property
    def travel(self) -> float:
        return self.x * 1.0002 + 0.03 * math.sin(2 * math.pi * self.x / 157.08)       # the belt's pitch and the pulley's run-out

    @property
    def top(self) -> float:
        """The tabletop's place along the travel, with its sway."""
        return self.travel + self.sway

    def sag(self) -> float:
        """How far the end of the tabletop hangs, mm: 3 mm for 135 kg at 2000 mm out."""
        return 3.0 * (self.load + 30) / 165 * (max(self.top, 0.0) / 2000) ** 3

    def _force(self, nut: float) -> float:
        return (self.load + self.moved) * GRAVITY * slope_of(nut)

    # -- time ----------------------------------------------------------------------------------------------------------------------
    def step(self, dt: float, lift_torque: float, travel_torque: float, enable: bool, motor_brake: bool, screw_brake: bool, travel_brake: bool) -> None:
        """Torques of the motors in N m; `enable`: the drives have power; ..._brake: True opens it."""
        parts = max(1, math.ceil(dt / 2e-4 - 1e-9))
        for _ in range(parts):
            self._step(dt / parts, *((lift_torque, travel_torque) if enable else (0.0, 0.0)), motor_brake, screw_brake, travel_brake)
        self.time += dt

    def _step(self, dt: float, lift: float, travel: float, motor_open: bool, screw_open: bool, travel_open: bool) -> None:
        on_motor = self.brakes["motor"].step(motor_open, dt) * self.motor_brake
        on_screw = self.brakes["screw"].step(screw_open, dt) * self.screw_brake
        on_belt = self.brakes["travel"].step(travel_open, dt) * self.travel_brake
        # Lift, as forces at the nut. 1 N m at the motor is 2 pi / LIFT_PER_TURN N.
        per_torque = 2000 * math.pi / LIFT_PER_TURN
        rise, weight = slope_of(self.nut), self._force(self.nut)
        motor_mass, screw_mass = 2e-4 * per_torque ** 2, 3e-4 * (2000 * math.pi / LEAD) ** 2      # inertia in kg at the nut
        load_mass = (self.load + self.moved) * rise ** 2 + screw_mass
        rub = 0.08 * weight + 100.0 + self.drag
        hold_motor, hold_screw = 5.0 * per_torque * on_motor, 24.0 * 2000 * math.pi / LEAD * on_screw
        push = lift * per_torque * 0.95
        if self.coupling > 0.5:
            speed = _slide(self.nut_speed, push - weight, rub + hold_motor + hold_screw, motor_mass + load_mass, dt * 1000)
            self.motor_speed = self.nut_speed = speed
        else:                                                    # the motor turns alone, and only the screw's brake holds the table
            self.motor_speed = _slide(self.motor_speed, push, 60.0 + hold_motor, motor_mass, dt * 1000)
            self.nut_speed = _slide(self.nut_speed, -weight, rub + hold_screw, load_mass, dt * 1000)
        self.motor += self.motor_speed * dt
        self.nut += self.nut_speed * dt
        if self.nut < 0.0:                                       # the lower stop
            self.nut, self.nut_speed = 0.0, max(self.nut_speed, 0.0)
        if self.main_nut < 0.5 and self.dropped < 5.0:
            self.dropped = min(5.0, self.dropped + 1500 * dt)    # the thread is gone: 5 mm to the safety nut
        # Travel, as forces at the belt.
        per_torque = 1000 / PULLEY * TRAVEL_GEAR
        mass = self.load + 60 + 2e-4 * per_torque ** 2
        push = travel * per_torque * 0.95
        self.touch = max(0.0, (self.x - self.obstacle) * 20.0)   # soft: 20 N for 1 mm
        self.x_speed = _slide(self.x_speed, push - self.touch, 25.0 + 0.004 * (self.load + 60) * GRAVITY + 700.0 * on_belt, mass, dt * 1000)
        self.x += self.x_speed * dt
        if not -5.0 <= self.x <= TRAVEL + 5.0:
            self.x, self.x_speed = min(max(self.x, -5.0), TRAVEL + 5.0), 0.0
        self.sway_speed += dt * (-986 * self.sway - 1.57 * self.sway_speed) - self._kick(self.x_speed)
        self.sway += self.sway_speed * dt

    def _kick(self, speed: float) -> float:
        change, self._was = speed - self._was, speed
        return change

    # -- sensors --------------------------------------------------------------------------------------------------------------------
    def sensors(self) -> dict[str, float]:
        height, travel = self.height, self.travel
        return {"lift_encoder": math.floor((self.motor - self.zero[0]) / LIFT_PER_TURN * COUNTS), "travel_encoder": math.floor((self.x - self.zero[1]) / TRAVEL_PER_TURN * COUNTS),
                "height_sensor": round(height * 100) / 100, "travel_sensor": round(travel * 100) / 100,                         # digital scales, 0.01 mm
                "height_volts": 0.3 + 2.7 * (height - LOWEST) / (HIGHEST - LOWEST), "travel_volts": 0.3 + 2.7 * travel / TRAVEL,      # potentiometers of the safety node
                "load_volts": 0.3 + 2.4 * self.load / 300,
                "low_end": float(height <= LOWEST + 1), "high_end": float(height >= HIGHEST - 1), "in_end": float(travel <= -2), "out_end": float(travel >= TRAVEL + 2),
                "pad": float(self.touch > 30)}


class PatientTable(Engine):
    """The table in a project. ``enable``, brakes and torques come from its controllers, the rest are its faults."""
    inputs = ("lift_torque", "travel_torque", "enable", "motor_brake", "screw_brake", "travel_brake", "load", "motor_brake_strength", "screw_brake_strength", "travel_brake_strength", "coupling",
              "main_nut", "drag", "obstacle")
    outputs = ("height", "travel", "top", "sag", "height_speed", "travel_speed", "lift_encoder", "travel_encoder", "height_sensor", "travel_sensor", "height_volts", "travel_volts", "load_volts",
               "low_end", "high_end", "in_end", "out_end", "pad", "lifted", "out", "lean")
    units = {"lift_torque": "N*m", "travel_torque": "N*m", "load": "kg", "drag": "N", "obstacle": "mm", "height": "mm", "travel": "mm", "top": "mm", "sag": "mm", "height_speed": "mm/s",
             "travel_speed": "mm/s", "height_sensor": "mm", "travel_sensor": "mm", "height_volts": "V", "travel_volts": "V", "load_volts": "V", "lifted": "m", "out": "m", "lean": "rad"}

    def __init__(self, height: float = 600.0, travel: float = 0.0) -> None:
        self.begin = float(height), float(travel)

    def start(self, values: Mapping[str, float]) -> None:
        self.plant = TablePlant(*self.begin, load=values["load"])

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        plant = self.plant
        plant.load, plant.drag = max(0.0, values["load"]), values["drag"]
        plant.motor_brake, plant.screw_brake, plant.travel_brake = (max(0.0, values[f"{n}_brake_strength"]) for n in ("motor", "screw", "travel"))
        plant.coupling, plant.main_nut = min(plant.coupling, values["coupling"]), min(plant.main_nut, values["main_nut"])      # broken stays broken
        plant.obstacle = values["obstacle"]
        before = plant.height, plant.travel
        plant.step(until - now, values["lift_torque"], values["travel_torque"], values["enable"] > 0.5, *(values[n] > 0.5 for n in ("motor_brake", "screw_brake", "travel_brake")))
        out: dict[str, Any] = {"height": plant.height, "travel": plant.travel, "top": plant.top, "sag": plant.sag()}
        out |= {"height_speed": (out["height"] - before[0]) / (until - now), "travel_speed": (out["travel"] - before[1]) / (until - now)}
        out |= {"lifted": (plant.height - LOWEST) / 1000, "out": plant.top / 1000, "lean": math.asin((plant.height - FOOT) / ARM)}      # for a 3-D body
        return out | plant.sensors()
