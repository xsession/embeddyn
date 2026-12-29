"""The mechanics of a disc writer in a project, for firmware that runs in Renode or on a real board (examples/mechatronics/disc-writer).

The firmware has the motor, the sled, the laser's write level and the switches. The front-end chip, which is part of this model, closes the
fast loops of focus and tracking, reads the wobble of the groove, and tells the firmware 500 times a second over a UART what it sees."""
from __future__ import annotations

import math
import struct
import time
from typing import Any

from . import channel, disc as discs, drive
from .disc import Disc
from .media import DiscError

FULL = 60.0                                                  # mW of the laser with the PWM at one, when it is cold
TOP = 11500.0                                                # rpm that the motor would reach
REACH = 0.4                                                  # mm that the lens can move from the middle of the sled
FLAGS = ("focused", "tracking", "address", "writing", "sent", "finished", "home", "protect", "ruined", "start")


def crc8(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc << 1 ^ 0x07) & 0xFF if crc & 0x80 else crc << 1
    return crc


class Mechanism:
    """Motor, sled, lens and laser with a disc on them, and the computer that sends the data."""
    inputs = ("spindle", "level", "sled", "laser_on", "focus_on", "track_on", "gate", "test", "jump", "brake", "speed", "host", "megabytes", "protect", "start")
    outputs = ("rpm", "speed_now", "angle", "sled_mm", "radius", "lens", "mw", "laser_temp", "sector", "written", "buffer", "defocus", "asymmetry", "jitter", "errors", "links", "locked", "failed", "frames")
    event_outputs = ("rx",)
    units = {**{k: "1" for k in inputs}, "host": "MB/s", "megabytes": "MB", "rpm": "rpm", "speed_now": "1", "angle": "deg", "sled_mm": "mm", "radius": "mm", "lens": "um", "mw": "mW", "laser_temp": "degC", "sector": "1", "written": "MB",
             "buffer": "%", "defocus": "um", "asymmetry": "%", "jitter": "%", "errors": "1", "links": "1", "locked": "1", "failed": "1", "frames": "1"}
    states = ()
    step_limit = 0.001

    def __init__(self, medium: str = "cd-r", needs: float = 1.06, warp: float = 0.1, off_centre: float = 25.0, buffer: float = 2.0, spin_up: float = 0.8, slow: float = 200.0, keep: str = "", seed: int = 1) -> None:
        """``needs``: the power this disc wants against its kind, which the firmware has to find; ``buffer`` in MB; ``slow``: how much slower ``angle`` turns than the
        disc, for a picture; ``keep``: a name under which the written disc goes to the discs of the Disc workspace."""
        self.disc = Disc({"medium": medium, "needs": needs, "warp": warp, "off_centre": off_centre, "seed": int(seed), "name": keep or medium})
        self.size, self.slow, self.keep, self.spin_up = discs.number(buffer, "the buffer", 0.25, 64) * 1e6, max(1.0, float(slow)), str(keep), discs.number(spin_up, "the motor's time", 0.1, 10)
        if self.keep and self.keep in discs.names():
            raise DiscError(f"there is a disc called {self.keep!r} already: choose another name to keep this one")
        m = self.disc.medium
        self.stop = m.inner - 0.12
        self.rpm, self.angle, self.sled, self.track = 0.0, 0.0, m.inner + 6.0, m.inner + 6.0
        self.temp, self.mw, self.fill, self.sent, self.at, self.exact = 25.0, 0.0, 0.0, 0.0, 0, 0.0
        self.focused, self.tracking, self.since = False, False, [0.0, 0.0]
        self.writing, self.links, self.jump, self.tests, self.trial = False, 0, None, 0, [0.0, 0.0]
        self.asymmetry, self.jitter, self.errors, self.seen, self.speed, self.ready, self.finished = 0.0, 0.0, 0.0, 0, 0.0, 0.0, False
        self.due, self.queue, self.frames, self._linked = 0.0, [], 0, False

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: dict[str, float]) -> list[float]:
        return []

    # -- where things are
    def _sector(self, r: float) -> float:
        m = self.disc.medium
        return (r * r - m.inner ** 2) * math.pi / (m.pitch * 1e-3) / (m.cell * 1e-6 * m.family.block_bits / m.family.block)

    def total(self, u: dict[str, float]) -> int:
        block = self.disc.medium.family.block
        return min(self.disc.medium.sectors, max(block, math.ceil(max(0.0, u.get("megabytes", 5.0)) * 1e6 / 2048 / block) * block))

    # -- time goes by
    def advance(self, start: float, end: float, u: dict[str, float]) -> None:
        n = max(1, math.ceil((end - start) / self.step_limit - 1e-6))
        for k in range(n):
            self._step(start + (end - start) * (k + 1) / n, (end - start) / n, u)

    def _step(self, t: float, h: float, u: dict[str, float]) -> None:
        m = self.disc.medium
        on = lambda key: u.get(key, 0.0) > 0.5                                                # noqa: E731
        # motor and sled
        self.rpm += h * ((min(1.0, max(0.0, u.get("spindle", 0.0))) * TOP - self.rpm) / self.spin_up - (self.rpm / 0.25 if on("brake") else 0.0))
        self.angle = (self.angle + self.rpm * 6 * h / self.slow) % 360
        push = u.get("sled", 0.5) - 0.5
        self.sled = min(m.outer + 1.0, max(self.stop, self.sled + (push * 240 * h if abs(push) > 0.01 and u.get("sled", 0.0) else 0.0)))       # it sticks a little; a PWM that is off holds it
        # focus and tracking: the chip's own fast loops
        good = on("laser_on") and on("focus_on") and self.rpm > 200
        self.since[0] = self.since[0] + h if good else 0.0
        self.focused = self.since[0] > 0.12
        self.since[1] = self.since[1] + h if self.focused and on("track_on") and abs(self.track - self.sled) < REACH else 0.0
        was, self.tracking = self.tracking, self.since[1] > 0.03
        if self.tracking:
            self.track += self.rpm / 60 * h * m.pitch * 1e-3
            if self.jump is not None and on("jump") != self.jump:                            # every change of the pin: one track back
                self.track -= m.pitch * 1e-3
                self._cut(u, "a jump while the laser wrote")
        else:
            self.track = self.sled
            if was:
                self._cut(u, "the track was lost while the laser wrote")
        self.jump = on("jump")
        self.speed = self.rpm / 60 * 2 * math.pi * self.track * 1e-3 / m.speed
        # the computer
        total = self.total(u)
        if on("start"):
            came = min(max(0.0, u.get("host", 5.0)) * 1e6 * h, self.size - self.fill, total * 2048 - self.sent)
            self.fill, self.sent = self.fill + came, self.sent + came
        # the laser: the warmer, the more current it needs
        fire = on("laser_on") and self.focused and (on("test") or self.writing)
        threshold, slope = 0.12 * math.exp((self.temp - 25) / 60), 1.0 * math.exp(-(self.temp - 25) / 150)
        self.mw = max(0.0, u.get("level", 0.0) - threshold) * FULL * slope if fire else 0.7 if on("laser_on") else 0.0
        self.temp += h * (25 + 1.1 * self.mw - self.temp) / 2.5
        self._test(on("test") and fire and self.tracking, h)
        self._write(t, h, u, on("gate"), total)
        while self.due <= t + 1e-9:
            self._tell(self.due, u, total)
            self.due += 0.002

    def _cut(self, u: dict[str, float], why: str) -> None:
        if self.writing and not self.finished:
            self.disc.ruined, self.writing = why, False

    def _test(self, on: bool, h: float) -> None:
        """A short stretch of test marks; what came of it is read as soon as it ends."""
        if on:
            self.trial = [self.trial[0] + self.mw * h, self.trial[1] + h] if self.trial[1] < 0.02 else [self.trial[0] * (1 - h / 0.02) + self.mw * h, self.trial[1]]        # the last 20 ms count
        elif self.trial[1]:
            m, speed = self.disc.medium, max(0.5, self.speed)
            power = self.trial[0] / self.trial[1] / channel.best_power(m, speed) / drive.needs(self.disc, 0)
            s = drive.servo(self.disc, 0, speed)
            read, _, _ = channel.try_out(m, channel.Written(speed=round(speed, 1), power=min(1.8, max(0.3, power)), known=0, noise=m.noise), channel.Seen(defocus=s["defocus"], detrack=s["detrack"]), seed=self.tests)
            self.asymmetry, self.tests, self.trial = read.asymmetry, self.tests + 1, [0.0, 0.0]

    def _write(self, t: float, h: float, u: dict[str, float], gate: bool, total: int) -> None:
        m, disc = self.disc.medium, self.disc
        here = self._sector(self.track)
        if self.writing and not gate:
            self.writing = False
            self.exact = float(self.at)                                                           # a block that was not finished is written again after the link
        if gate and not self.writing and self.tracking and self.since[1] > 0.08 and not disc.ruined and self.at < total:
            step = self.speed * m.family.rate / 2048 * h
            if here - step <= self.at <= here + 1e-6:                                              # it starts just where the written part ends
                self.writing, self.exact = True, float(self.at)
                self.links += self.at > 0
                self._linked = self.at > 0
        if not self.writing or self.finished:
            return
        self.exact = min(float(total), max(self.exact, here))
        block = m.family.block
        to = int(self.exact) // block * block
        if (self.exact - self.at) * 2048 > self.fill + 1 and self.at + self.fill / 2048 < total:
            disc.ruined, self.writing = "the buffer ran dry while the laser wrote", False
        if to > self.at:
            speed = round(self.speed, 1) if self.speed > 8 else round(self.speed * 2) / 2 or 0.5
            power = self.mw / channel.best_power(m, speed) / drive.needs(disc, self.at)
            piece = {"speed": speed, "power": round(round(min(2.0, power) / 0.02) * 0.02, 2), "known": 0, "wobble": 0.0, "cycle": 0}
            disc.add({**piece, "from": self.at, "to": to, **({"link": True} if self._linked else {})})
            self._linked = False
            self.fill = max(0.0, self.fill - (to - self.at) * 2048)
            self.at = to
            if self.at - self.seen >= max(1200, 1200 * self.speed / 16) or self.at >= total:                # a look at what was written
                b = drive.measure(disc, self.at - block, 1.0)
                self.jitter, self.errors, self.asymmetry, self.seen = b.jitter, b.count, b.asymmetry, self.at
        if self.at >= total:
            self.finished, self.writing = True, False
            disc.tracks = [{"from": 0, "to": self.at, "title": "Written by firmware", "when": time.strftime("%Y-%m-%d %H:%M"), "pattern": True, "size": self.at}]
            if self.keep:
                made = discs.create(self.keep, m.key, **{k: v for k, v in disc.doc().items() if k not in ("name", "medium", "schema")})
                made.save()

    # -- what the chip tells
    def _tell(self, t: float, u: dict[str, float], total: int) -> None:
        m, order = self.disc.medium, max(0.5, min(60.0, u.get("speed", 8.0)))
        flags = (self.focused, self.tracking, self.since[1] > 0.08, self.writing, self.sent >= total * 2048 - 1, self.finished, self.sled <= self.stop + 1e-6, u.get("protect", 1.0) > 0.5, bool(self.disc.ruined), u.get("start", 0.0) > 0.5)
        address = int(max(-8e6, min(8e6, self._sector(self.track))))
        whole = lambda v, top=65535: int(max(0, min(top, round(v))))                                    # noqa: E731
        body = struct.pack("<HHH", sum(1 << k for k, f in enumerate(flags) if f), whole(self.rpm), whole(self.speed * 100)) + address.to_bytes(3, "little", signed=True) + self.at.to_bytes(3, "little")
        body += struct.pack("<HHhhBBHH", whole(self.mw * 100), whole(channel.best_power(m, order) * 100), max(-32000, min(32000, round(self.asymmetry * 10))), round((self.track - self.sled) * 1000), whole(100 * self.fill / self.size, 100),
                            self.tests & 0xFF, whole(drive.rpm_at(m, 0, 1.0) * 10), whole(order * 100))
        data = b"\xa5" + body
        self.queue.append((t, "rx", {"proto": "uart", "data": (data + bytes([crc8(data)])).hex(), "src": "front end", "baud": 460800}))
        self.frames += 1

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.queue = self.queue, []
        return out

    def output(self, t: float, x: list[float], u: dict[str, float]) -> dict[str, float]:
        s = drive.servo(self.disc, max(0.0, self._sector(self.track)), max(0.1, self.speed)) if self.focused else {"defocus": 0.0}
        return {"rpm": self.rpm, "speed_now": self.speed if self.tracking else 0.0, "angle": self.angle, "sled_mm": self.sled, "radius": self.track, "lens": (self.track - self.sled) * 1000, "mw": self.mw, "laser_temp": self.temp,
                "sector": self._sector(self.track), "written": self.at * 2048 / 1e6, "buffer": 100 * self.fill / self.size, "defocus": s["defocus"], "asymmetry": self.asymmetry, "jitter": self.jitter, "errors": self.errors,
                "links": float(self.links), "locked": float(self.focused) + float(self.tracking), "failed": float(bool(self.disc.ruined)), "frames": float(self.frames)}


__all__ = ["FLAGS", "Mechanism"]
