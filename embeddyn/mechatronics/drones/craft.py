"""The flying machine: four motors on a battery, four propellers in moving air, one rigid body.

Axes are those of the Lab (mechanism.py): x forward, y up, z to the right, in metres and seconds; of the body as of the world.
Motors are numbered as in Betaflight: 1 rear right, 2 front right, 3 rear left, 4 front left; 1 and 4 turn clockwise seen
from above. A command of a motor is its duty, 0 to 1.

What is in it: the battery's voltage over its charge and its drop under load, motors with back-EMF, propellers whose thrust
fades with the speed through them, ground effect, the rough air of a descent into the own wake, drag of body and rotors, wind
with gusts, the rotors' torque and gyroscopic moment, and contact with the ground. What is not: flexing of the frame, the wake
of one propeller on another, and the noise of the bearings in the gyro.
"""
from __future__ import annotations

import math
import random
from typing import Any, Sequence

from .parts import G, RHO, drag_of_rotors, physical

STEP = 0.001
TURNS = (1.0, -1.0, -1.0, 1.0)                               # clockwise from above: the reaction turns the body to the left, +y
# a cell's voltage without load over what is left in it
_CELL = ((0.0, 3.0), (0.03, 3.3), (0.08, 3.5), (0.15, 3.62), (0.3, 3.72), (0.5, 3.82), (0.7, 3.95), (0.85, 4.07), (1.0, 4.2))


def cell_voltage(left: float) -> float:
    left = min(1.0, max(0.0, left))
    for (a, u), (b, v) in zip(_CELL, _CELL[1:]):
        if left <= b:
            return u + (v - u) * (left - a) / (b - a)
    return _CELL[-1][1]


def matrix(q: Sequence[float]) -> tuple[float, ...]:
    """The turn of a quaternion (w, x, y, z) as nine numbers, row by row: body to world."""
    w, x, y, z = q
    return (1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), 2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
            2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y))


def heading(yaw: float) -> list[float]:
    """The quaternion that looks along ``yaw`` degrees, to the left of x."""
    return [math.cos(math.radians(yaw) / 2), 0.0, math.sin(math.radians(yaw) / 2), 0.0]


def times(a: Sequence[float], b: Sequence[float]) -> list[float]:
    return [a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3], a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
            a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1], a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0]]


def angles(q: Sequence[float]) -> tuple[float, float, float]:
    """(roll to the right, nose up, turned to the left) in degrees."""
    m = matrix(q)
    return math.degrees(math.atan2(m[5] * -1, m[4])), math.degrees(math.asin(max(-1.0, min(1.0, m[3])))), math.degrees(math.atan2(-m[6], m[0]))


class Craft:
    def __init__(self, build: dict[str, Any], seed: int = 1, wind: Sequence[float] = (0.0, 0.0, 0.0), gusts: float = 0.0, endless: bool = False, noise: bool = True) -> None:
        self.build, self.p = build, physical(build)
        p = self.p
        self.random = random.Random(seed)
        self.wind, self.gusts, self.endless, self.noise = [float(v) for v in wind], float(gusts), endless, noise
        d = p["arm"] / math.sqrt(2)
        self.places = ((-d, d), (d, d), (-d, -d), (d, -d))     # x, z of the motors
        self.h_force = drag_of_rotors(p)
        self.pitch_speed = 1.25 * p["pitch"] / (2 * math.pi)   # the speed through a propeller at which it pulls no more, per rad/s
        self.disk = 2 * RHO * math.pi * p["radius"] ** 2
        self.low = p["height"] / 2 + (0.004 if p["ducts"] else 0.01)       # the feet under the middle, the tips above it
        self.stiff = p["mass"] * G / 0.003 / 4                 # it stands 3 mm deep on its feet
        self.damp = 0.9 * math.sqrt(self.stiff * p["mass"] / 4)
        self.reset([0.0, 0.0, 0.0], 0.0)

    def reset(self, at: Sequence[float], yaw: float = 0.0) -> None:
        """Stand on the ground at a place (or in the air over it), at rest, with a full battery."""
        self.x = [float(at[0]), max(float(at[1]), 0.0) + self.low - 0.003, float(at[2])]
        self.v, self.q, self.w = [0.0, 0.0, 0.0], heading(yaw), [0.0, 0.0, 0.0]
        self.rotors, self.duty = [0.0] * 4, [0.0] * 4
        self.t, self.used, self.current, self.volts = 0.0, 0.0, 0.0, 4.2 * self.p["cells"]
        self.air, self.rough = [0.0, 0.0, 0.0], [0.0] * 4
        self.accel, self.touching, self.hit = [0.0, G, 0.0], True, 0.0
        self.push, self.twist = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]            # what obstacles give it in this step (world.py)

    # -- what the instruments read ---------------------------------------------------------------------------------
    @property
    def left(self) -> float:
        """Share of the battery's charge that is left."""
        return 1.0 if self.endless else max(0.0, 1.0 - self.used / (self.p["capacity"] * 3600))

    def gyro(self) -> list[float]:
        """Turning about the body's axes in deg/s, as the chip has it: with its noise."""
        k = 180 / math.pi
        if not self.noise:
            return [v * k for v in self.w]
        shake = 0.3 + 1.2 * sum(self.duty) / 4
        gauss = self.random.gauss
        return [v * k + gauss(0.0, shake) for v in self.w]

    # -- one step -------------------------------------------------------------------------------------------------------
    def step(self, duty: Sequence[float], h: float = STEP) -> None:
        p, q, w, v = self.p, self.q, self.w, self.v
        m = matrix(q)
        # the air: wind that is weaker near the ground, and gusts that come and go over a second
        air = self.air
        if self.gusts:
            keep = h / 0.8
            kick = self.gusts * math.sqrt(2 * keep)
            for k in range(3):
                air[k] += -air[k] * keep + kick * (0.5 if k == 1 else 1.0) * self.random.gauss(0.0, 1.0)
        fade = min(1.0, 0.35 + 0.65 * max(0.0, self.x[1]) / 10)
        ax, ay, az = (v[k] - (self.wind[k] + air[k]) * fade for k in range(3))               # its way through the air, in the world
        bx, by, bz = m[0] * ax + m[3] * ay + m[6] * az, m[1] * ax + m[4] * ay + m[7] * az, m[2] * ax + m[5] * ay + m[8] * az      # and in the body
        # battery and motors
        ke, resistance = p["volt_second"], p["resistance"]
        empty = not self.endless and self.used >= p["capacity"] * 3600
        rest = p["cells"] * cell_voltage(1.0 if self.endless else self.left)
        volts = max(0.0, rest - self.current * p["pack_resistance"]) if not empty else 0.0
        total, rotors, spin = 0.0, self.rotors, 0.0
        fx = fy = fz = tx = ty = tz = 0.0
        ground = max(self.x[1] - self.low, 0.0) + p["radius"] * 0.35
        lift = 1 / (1 - (p["radius"] / (4 * ground)) ** 2) if ground < 3 * p["radius"] and m[4] > 0.5 else 1.0
        for k in range(4):
            d = duty[k]
            d = 0.0 if d < 0.0 else 1.0 if d > 1.0 else d
            self.duty[k] = d
            s = rotors[k]
            amps = (d * volts - ke * s) / resistance
            if amps < -20.0 * p["idle_current"]:                                             # controllers brake, though not without end
                amps = -20.0 * p["idle_current"]
            total += amps * d
            px, pz = self.places[k]
            through = by + w[2] * px - w[0] * pz                                             # climbing of this rotor along its axis
            pull = p["kt"] * s * s
            ratio = through / (self.pitch_speed * s + 0.5)
            thrust = pull * max(-0.3, min(1.35, 1.0 - ratio)) * lift
            still = math.sqrt(pull / self.disk)                                              # the wake's speed in the disk
            if through < -0.4 * still and still > 0.5:                                       # it sinks into its own wake
                side = math.sqrt(bx * bx + bz * bz)
                depth = max(0.0, 1.0 - abs(-through / still - 1.1) / 1.1) * max(0.0, 1.0 - side / (3.0 * still))
                self.rough[k] += -self.rough[k] * h / 0.03 + math.sqrt(2 * h / 0.03) * self.random.gauss(0.0, 1.0)
                thrust *= 1.0 - 0.25 * depth + 0.16 * depth * max(-2.0, min(2.0, self.rough[k]))
            drag = p["kq"] * s * s * max(0.35, 1.0 - 0.55 * max(0.0, ratio))
            motor = ke * (amps - (p["idle_current"] * min(1.0, s / 200.0)))
            change = (motor - drag) / p["rotor"]
            new = s + h * change
            rotors[k] = new if new > 0.0 else 0.0
            hx, hz = -self.h_force * s * (bx + w[1] * pz), -self.h_force * s * (bz - w[1] * px)
            fx += hx
            fy += thrust
            fz += hz
            tx += -pz * thrust
            tz += px * thrust
            ty += TURNS[k] * (motor if new > 0.0 else 0.0) + pz * hx - px * hz
            spin -= TURNS[k] * s                                                              # turning of the rotors about +y
        self.current += (max(0.0, total + 0.5 * (p["mass"] > 0.1)) - self.current) * min(1.0, h / 0.002)
        self.used += self.current * h
        self.volts = volts
        # the body in the air
        half = 0.5 * RHO
        cx, cy, cz = p["drag"]
        speed = math.sqrt(bx * bx + by * by + bz * bz)
        fx -= half * cx * speed * bx
        fy -= half * cy * speed * by
        fz -= half * cz * speed * bz
        size = p["size"]
        for_turn = half * size ** 4 * 0.9
        tx -= for_turn * abs(w[0]) * w[0] + p["rotor"] * spin * w[2] * -1.0
        ty -= for_turn * abs(w[1]) * w[1]
        tz -= for_turn * abs(w[2]) * w[2] + p["rotor"] * spin * w[0]
        # into the world, with what the ground and the obstacles give
        gx, gy, gz = m[0] * fx + m[1] * fy + m[2] * fz + self.push[0], m[3] * fx + m[4] * fy + m[5] * fz + self.push[1], m[6] * fx + m[7] * fy + m[8] * fz + self.push[2]
        tx, ty, tz = tx + self.twist[0], ty + self.twist[1], tz + self.twist[2]
        self.push, self.twist, self.touching = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], False
        if self.x[1] < size + self.low:
            for px, pz in self.places:
                for py in (-self.low, self.low):
                    rx, ry, rz = m[0] * px + m[1] * py + m[2] * pz, m[3] * px + m[4] * py + m[5] * pz, m[6] * px + m[7] * py + m[8] * pz
                    deep = -(self.x[1] + ry)
                    if deep <= 0.0:
                        continue
                    ox, oy, oz = m[0] * w[0] + m[1] * w[1] + m[2] * w[2], m[3] * w[0] + m[4] * w[1] + m[5] * w[2], m[6] * w[0] + m[7] * w[1] + m[8] * w[2]
                    ux, uy, uz = v[0] + oy * rz - oz * ry, v[1] + oz * rx - ox * rz, v[2] + ox * ry - oy * rx
                    up = max(0.0, self.stiff * min(deep, 0.05) - self.damp * uy)
                    slide = math.sqrt(ux * ux + uz * uz)
                    grip = min(0.6 * up, self.damp * slide) / (slide + 1e-9)
                    qx, qy, qz = -grip * ux, up, -grip * uz
                    gx, gy, gz = gx + qx, gy + qy, gz + qz
                    nx, ny, nz = ry * qz - rz * qy, rz * qx - rx * qz, rx * qy - ry * qx
                    tx, ty, tz = tx + m[0] * nx + m[3] * ny + m[6] * nz, ty + m[1] * nx + m[4] * ny + m[7] * nz, tz + m[2] * nx + m[5] * ny + m[8] * nz
                    self.touching = True
                    self.hit = max(self.hit, -uy)
        one = 1 / p["mass"]
        gx, gy, gz = gx * one, gy * one, gz * one
        self.accel = [m[0] * gx + m[3] * gy + m[6] * gz, m[1] * gx + m[4] * gy + m[7] * gz, m[2] * gx + m[5] * gy + m[8] * gz]         # as an accelerometer has it: without the weight
        v[0] += h * gx
        v[1] += h * (gy - G)
        v[2] += h * gz
        for k in range(3):
            self.x[k] += h * v[k]
        a, b, c = p["inertia"]
        w0, w1, w2 = w
        w[0] += h * (tx - (c - b) * w1 * w2) / a
        w[1] += h * (ty - (a - c) * w2 * w0) / b
        w[2] += h * (tz - (b - a) * w0 * w1) / c
        turn = times(q, (0.0, w[0], w[1], w[2]))
        q = [q[k] + 0.5 * h * turn[k] for k in range(4)]
        size = 1 / math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
        self.q = [k * size for k in q]
        self.t += h
