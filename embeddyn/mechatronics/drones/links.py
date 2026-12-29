"""To other programs, over UDP: telemetry in Liftoff's format, and Betaflight's own firmware as the flight controller.

:class:`Telemetry` sends what Liftoff sends, after its guide "Liftoff - Drone Telemetry" (Steam, 27 January 2025): a program that
reads the game's stream reads this one. Its configuration has the same two entries, EndPoint and StreamFormat.

:class:`Betaflight` flies with a Betaflight that runs on this computer (its SITL target). The simulator sends the state of the
gyro and the sticks, and gets the motors. Ports as in its sitl.c: 9003 state, 9004 sticks, 9001 motors in the order of the
firmware; each ten higher per ``--instance``.
"""
from __future__ import annotations

import ipaddress
import math
import socket
import struct
from typing import Any, Mapping, Sequence

from .craft import Craft
from .parts import DroneError

ALL = ["Timestamp", "Position", "Attitude", "Velocity", "Gyro", "Input", "Battery", "MotorRPM"]
_PARTS = {"Position": ("PositionX", "PositionY", "PositionZ"), "Attitude": ("AttitudeX", "AttitudeY", "AttitudeZ", "AttitudeW"), "Velocity": ("SpeedX", "SpeedY", "SpeedZ"),
          "Gyro": ("GyroPitch", "GyroRoll", "GyroYaw"), "Input": ("InputThrottle", "InputYaw", "InputPitch", "InputRoll"), "Battery": ("BatteryVoltage", "BatteryPercentage")}
FIELDS = {"Timestamp", "MotorRPM", *_PARTS, *(name for group in _PARTS.values() for name in group)}
_LEFT_FRONT_FIRST = (3, 1, 2, 0)                              # left front, right front, left back, right back


def _local(host: str, what: str) -> str:
    """The address, when it is on this computer or its own network: a flight is not sent into the internet."""
    try:
        found = ipaddress.ip_address("127.0.0.1" if host == "localhost" else host)
    except ValueError:
        raise DroneError(f"{what}: give an address of numbers, such as 127.0.0.1") from None
    if not (found.is_loopback or found.is_private) or found.version != 4:
        raise DroneError(f"{what}: only this computer and its own network can be reached")
    return str(found)


class Telemetry:
    def __init__(self, config: Mapping[str, Any]) -> None:
        host, _, port = str(config.get("EndPoint") or "127.0.0.1:9001").rpartition(":")
        if not port.isdigit() or not 1 <= int(port) <= 65535:
            raise DroneError("telemetry: the end point is an address and a port, such as 127.0.0.1:9001")
        self.to = (_local(host, "telemetry"), int(port))
        self.format = list(config.get("StreamFormat") or ALL)
        wrong = [str(f) for f in self.format if f not in FIELDS]
        if wrong:
            raise DroneError(f"telemetry has no {', '.join(wrong)}; it has {', '.join(ALL)} and their single components")
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.setblocking(False)

    def values(self, craft: Craft, sticks: Sequence[float], gyro: Sequence[float] | None = None) -> dict[str, float]:
        """Every number under its name. Liftoff's axes are left-handed: x to the right, y up, z forward."""
        (x, y, z), (vx, vy, vz), (w, a, b, c) = craft.x, craft.v, craft.q
        rates = gyro or [math.degrees(v) for v in craft.w]
        roll, pitch, yaw, throttle = sticks
        return {"Timestamp": craft.t, "PositionX": z, "PositionY": y, "PositionZ": x, "SpeedX": vz, "SpeedY": vy, "SpeedZ": vx,
                "AttitudeX": -c, "AttitudeY": -b, "AttitudeZ": -a, "AttitudeW": w, "GyroPitch": -rates[2], "GyroRoll": -rates[0], "GyroYaw": -rates[1],
                "InputThrottle": throttle, "InputYaw": yaw, "InputPitch": pitch, "InputRoll": roll, "BatteryVoltage": craft.volts, "BatteryPercentage": craft.left}

    def packet(self, craft: Craft, sticks: Sequence[float]) -> bytes:
        values, out = self.values(craft, sticks), b""
        for field in self.format:
            if field == "MotorRPM":
                out += struct.pack("<B4f", 4, *(craft.rotors[k] * 30 / math.pi for k in _LEFT_FRONT_FIRST))
            else:
                names = _PARTS.get(field, (field,))
                out += struct.pack(f"<{len(names)}f", *(values[n] for n in names))
        return out

    def send(self, craft: Craft, sticks: Sequence[float]) -> None:
        try:
            self.socket.sendto(self.packet(craft, sticks), self.to)
        except OSError:                                            # nobody listens: a stream has no one to complain to
            pass

    def close(self) -> None:
        self.socket.close()


class Betaflight:
    """Betaflight in the place of control.py. The switches: AUX1 arms, AUX2 is low for acro, middle for horizon, high for angle."""
    STATE, STICKS, MOTORS = 9003, 9004, 9001

    def __init__(self, instance: int = 0, host: str = "127.0.0.1", patience: float = 0.05) -> None:
        if not 0 <= int(instance) <= 99:
            raise DroneError("Betaflight's instance is 0 to 99")
        self.host, self.more = _local(host, "Betaflight"), 10 * int(instance)
        self.patience, self.duty, self.answers, self.silent, self.t = patience, [0.0] * 4, 0, 0, 0.0
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.motors = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.motors.bind(("127.0.0.1" if self.host.startswith("127.") else "0.0.0.0", self.MOTORS + self.more))
        except OSError:
            self.close()
            raise DroneError(f"port {self.MOTORS + self.more} is taken by another program (a reader of telemetry?): start Betaflight with --instance 1 and say so here") from None

    @property
    def heard(self) -> bool:
        return self.answers > 0 and self.silent < 200

    def reset(self) -> None:
        self.duty = [0.0] * 4                                     # its clock goes on: Betaflight wants one that never goes back

    def state(self, craft: Craft, gyro: Sequence[float]) -> bytes:
        """fdm_packet: doubles; turning and acceleration of the body with x forward, y right, z down; the rest with x north, y west, z up."""
        k, (w, x, y, z), a = math.pi / 180, craft.q, craft.accel
        height = craft.x[1]
        return struct.pack("<18d", self.t, gyro[0] * k, gyro[2] * k, -gyro[1] * k, a[0], a[2], -a[1], w, x, -z, y, -craft.v[2], craft.v[0], craft.v[1],
                           craft.x[0], craft.x[2], -height, 101325.0 * (1 - 2.25577e-5 * height) ** 5.25588)

    def channels(self, sticks: Sequence[float], mode: str, armed: bool) -> bytes:
        roll, pitch, yaw, throttle = sticks
        aux2 = {"acro": 1000, "horizon": 1500, "angle": 2000}[mode]
        rows = [1500 + 500 * roll, 1500 + 500 * pitch, 1000 + 1000 * throttle, 1500 + 500 * yaw, 2000 if armed else 1000, aux2] + [1000] * 10
        return struct.pack("<d16H", self.t, *(int(round(min(2000, max(1000, v)))) for v in rows))

    def step(self, craft: Craft, gyro: Sequence[float], sticks: Sequence[float], mode: str, armed: bool) -> list[float]:
        self.t += 0.001
        try:
            if round(self.t * 1000) % 5 == 0:
                self.out.sendto(self.channels(sticks, mode, armed), (self.host, self.STICKS + self.more))
            self.out.sendto(self.state(craft, gyro), (self.host, self.STATE + self.more))
            self.motors.settimeout(self.patience if self.heard else 0.0)
            data = self.motors.recv(256)
            while True:                                            # the newest that is there
                self._take(data)
                self.motors.settimeout(0.0)
                data = self.motors.recv(256)
        except (BlockingIOError, TimeoutError, ConnectionError):
            self.silent += 1
            if self.silent > 200:
                self.duty = [0.0] * 4
        return list(self.duty)

    def _take(self, data: bytes) -> None:
        if len(data) < 20:                                         # motorCount, two bytes that align it, then floats of 1000 to 2000
            return
        self.duty = [min(1.0, max(0.0, (v - 1000) / 1000)) if v == v else 0.0 for v in struct.unpack_from("<4f", data, 4)]
        self.answers, self.silent = self.answers + 1, 0

    def close(self) -> None:
        self.out.close()
        self.motors.close()
