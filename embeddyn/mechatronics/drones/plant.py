"""The drone and its radio in a project: plants for firmware that runs in Renode or on a real board (examples/mechatronics/drone).

:class:`Quadcopter` takes four motor duties and gives what the chips on the flight controller measure. :class:`Radio` is the
transmitter with its receiver: sticks in, CRSF frames on a serial line out, as ExpressLRS and Crossfire receivers send them.
"""
from __future__ import annotations

import math
from typing import Any

from . import parts, tracks, world as worlds
from .craft import STEP, Craft, angles


class Quadcopter:
    """A drone of the Drone workspace in a run: motors in, gyro, acceleration, battery and flight path out."""
    inputs = ("motor1", "motor2", "motor3", "motor4")
    outputs = ("gyro_x", "gyro_y", "gyro_z", "accel_x", "accel_y", "accel_z", "battery", "current", "x", "y", "z", "roll", "pitch", "yaw", "speed", "rpm1", "rpm2", "rpm3", "rpm4", "hit", "gates", "power")
    units = {**{f"motor{k}": "1" for k in range(1, 5)}, **{f"rpm{k}": "rpm" for k in range(1, 5)}, "gyro_x": "deg/s", "gyro_y": "deg/s", "gyro_z": "deg/s", "accel_x": "g", "accel_y": "g", "accel_z": "g", "battery": "V",
             "current": "A", "x": "mm", "y": "mm", "z": "mm", "roll": "deg", "pitch": "deg", "yaw": "deg", "speed": "m/s", "hit": "m/s", "gates": "1", "power": "W"}
    states = ()
    step_limit = STEP

    def __init__(self, drone: str = "trainer", track: str = "field", wind: float = 0.0, gusts: float = 0.0, seed: int = 1) -> None:
        """Its chip lies with x forward, y to the left and z up, as the arrow of most flight controllers has it."""
        track_doc = tracks.ready(track)
        track_doc.update(wind=wind or track_doc["wind"], gusts=gusts or track_doc["gusts"])
        self.world = worlds.World(track_doc)
        self.craft = Craft(parts.ready(drone), int(seed), self.world.wind, track_doc["gusts"])
        start = track_doc["start"]
        self.craft.reset([start["at"][0], 0.0, start["at"][1]], start["yaw"])
        self.next, self.flown, self.hit = 0, 0, 0.0

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: dict[str, float]) -> list[float]:
        return []

    def integrate(self, t: float, x: list[float], h: float, u: dict[str, float]) -> list[float]:
        c, before = self.craft, list(self.craft.x)
        c.hit = 0.0
        c.step([u.get(f"motor{k}", 0.0) for k in range(1, 5)], h)
        touch = self.world.touch(c)
        self.hit = max(c.hit, touch[0] if touch else 0.0)
        if self.world.openings and self.world.crossed(self.next, before, c.x) == 1:
            self.next, self.flown = (self.next + 1) % len(self.world.openings), self.flown + 1
        return x

    def output(self, t: float, x: list[float], u: dict[str, float]) -> dict[str, float]:
        c = self.craft
        gyro, a = c.gyro(), [v / parts.G for v in c.accel]
        roll, pitch, yaw = angles(c.q)
        return {"gyro_x": gyro[0], "gyro_y": -gyro[2], "gyro_z": gyro[1], "accel_x": a[0], "accel_y": -a[2], "accel_z": a[1], "battery": c.volts, "current": c.current, "x": c.x[0] * 1000, "y": c.x[1] * 1000, "z": c.x[2] * 1000,
                "roll": roll, "pitch": pitch, "yaw": yaw, "speed": math.sqrt(sum(v * v for v in c.v)), **{f"rpm{k + 1}": s * 30 / math.pi for k, s in enumerate(c.rotors)}, "hit": self.hit, "gates": float(self.flown),
                "power": c.volts * c.current}


def crc8(data: bytes) -> int:
    """CRC-8 with the polynomial 0xD5, as CRSF and DVB-S2 have it."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc << 1 ^ 0xD5) & 0xFF if crc & 0x80 else crc << 1
    return crc


def crsf(channels: list[float]) -> bytes:
    """RC_CHANNELS_PACKED: 16 channels of -1 to 1 as 11 bits each, 172 to 1811."""
    bits = 0
    for n, value in enumerate([*channels, *([-1.0] * 16)][:16]):
        bits |= min(1811, max(172, round(992 + 819.5 * value))) << (11 * n)
    body = b"\x16" + bits.to_bytes(22, "little")
    return b"\xc8" + bytes([len(body) + 1]) + body + bytes([crc8(body)])


class Radio:
    """Sticks and switches in, CRSF frames out: roll, pitch, throttle, yaw, arming and mode on channels 1 to 6."""
    inputs = ("roll", "pitch", "yaw", "throttle", "arm", "angle", "lost")
    outputs = ("frames",)
    event_outputs = ("rx",)
    units = {k: "1" for k in (*inputs, "frames")}
    states = ()

    def __init__(self, rate: float = 100.0, baud: float = 420000.0) -> None:
        if not 10 <= rate <= 1000:
            raise ValueError("a receiver sends 10 to 1000 frames a second")
        self.every, self.baud, self.due, self.sent, self.queue = 1 / rate, int(baud), 0.0, 0, []

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: dict[str, float]) -> list[float]:
        return []

    def advance(self, start: float, end: float, u: dict[str, float]) -> None:
        while self.due <= end + 1e-9:
            if u.get("lost", 0.0) < 0.5:                      # out of reach: a receiver sends no more, and the firmware has to notice
                switch = lambda key: 1.0 if u.get(key, 0.0) > 0.5 else -1.0                     # noqa: E731
                data = crsf([u.get("roll", 0.0), u.get("pitch", 0.0), 2 * u.get("throttle", 0.0) - 1, u.get("yaw", 0.0), switch("arm"), switch("angle")])
                self.queue.append((max(start, self.due), "rx", {"proto": "uart", "data": data.hex(), "src": "receiver", "baud": self.baud}))
                self.sent += 1
            self.due += self.every

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.queue = self.queue, []
        return out

    def output(self, t: float, x: list[float], u: dict[str, float]) -> dict[str, float]:
        return {"frames": float(self.sent)}


class Hand:
    """A pilot who holds a place: sees where the drone is and moves the sticks of a levelled drone. For trying firmware."""
    inputs = ("ahead", "side", "height", "land", "x", "y", "z", "yaw")
    outputs = ("roll", "pitch", "turn", "throttle", "arm", "angle")
    units = {"ahead": "m", "side": "m", "height": "m", "land": "1", "x": "mm", "y": "mm", "z": "mm", "yaw": "deg", **{k: "1" for k in outputs}}
    states = ()

    def __init__(self, hover: float = 0.2, start: float = 0.5, limit: float = 60.0) -> None:
        """``hover``: about where the throttle has to stand, ``start``: seconds until it arms, ``limit``: the drone's largest angle."""
        self.hover, self.start, self.limit = hover, start, limit
        self.last: tuple[float, ...] | None = None
        self.speed, self.more, self.out = [0.0] * 3, 0.0, [0.0] * 6

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: dict[str, float]) -> list[float]:
        return []

    def integrate(self, t: float, x: list[float], h: float, u: dict[str, float]) -> list[float]:
        at = (u.get("x", 0.0) / 1000, u.get("y", 0.0) / 1000, u.get("z", 0.0) / 1000)
        if self.last is not None:
            for k in range(3):
                self.speed[k] += min(1.0, h / 0.05) * ((at[k] - self.last[k]) / h - self.speed[k])
        self.last = at
        flying = t > self.start + 0.3
        height = 0.0 if u.get("land", 0.0) > 0.5 else u.get("height", 1.5)
        off = max(-1.0, min(1.0, height - at[1]))
        if flying and abs(off) < 0.7:                         # on the way there it learns nothing about the hover
            self.more = max(-0.15, min(0.15, self.more + 0.1 * off * h))
        lean = [max(-25.0, min(25.0, 6.0 * max(-3.0, min(3.0, want - at[k])) - 7.0 * self.speed[k])) / self.limit for want, k in ((u.get("ahead", 0.0), 0), (u.get("side", 0.0), 2))]
        yaw = math.radians(u.get("yaw", 0.0))
        c, s = math.cos(yaw), math.sin(yaw)                   # its nose may look elsewhere
        down = height <= 0.0 and at[1] < 0.08
        self.out = [lean[1] * c + lean[0] * s, lean[0] * c - lean[1] * s, max(-0.3, min(0.3, math.sin(yaw) * 0.6)), max(0.0, min(1.0, self.hover + self.more + 0.22 * off - 0.12 * self.speed[1])) if flying and not down else 0.0,
                    float(t > self.start and not down), 1.0]
        return x

    def output(self, t: float, x: list[float], u: dict[str, float]) -> dict[str, float]:
        return dict(zip(self.outputs, self.out))
