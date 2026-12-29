"""A flight: craft, controller and world, stepped by the sticks, with the rules of what is flown (free, race, freestyle, lesson).

There is one clock, the flight's own. The Lab's page hands in how long its last picture took; the learning environment (env.py)
and the tests hand in what they like. The same steps give the same flight.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

from . import lessons, parts, tracks, world as worlds
from .control import MODES, Controller
from .craft import STEP, Craft, angles
from .parts import DroneError
from .pilot import Pilot
from .tricks import Tricks

KINDS = ("free", "race", "freestyle", "lesson")
COUNTDOWN, FREESTYLE_S, FALL = 3.0, 120.0, 2.0
TRACE = 0.05                                                 # a point of the recorded way every so often, s


class Flight:
    def __init__(self, build: dict[str, Any] | str = "trainer", track: dict[str, Any] | str = "field", kind: str = "free", lesson: str = "", laps: int | None = None, seed: int = 1,
                 endless: bool = False, unbreakable: bool = False, auto: float = 0.0, link: Any = None, noise: bool = True) -> None:
        if kind not in KINDS:
            raise DroneError(f"a flight is one of {', '.join(KINDS)}")
        self.kind, self.lesson, self.link = kind, None, link
        if kind == "lesson":
            self.lesson = lessons.lesson(lesson)
            track = self.lesson["track"]
        self.build = parts.ready(build) if isinstance(build, str) else parts.checked(build)
        self.track = tracks.ready(track) if isinstance(track, str) else worlds.checked(track)
        if kind == "race" and not self.track["gates"]:
            raise DroneError("a race needs a track with gates")
        if auto and not self.track["gates"]:
            raise DroneError("the autopilot follows gates, and this track has none")
        self.laps = int(laps or self.track["laps"])
        self.world, self.control = worlds.World(self.track), Controller(self.build)
        self.craft = Craft(self.build, seed, self.world.wind, self.track["gusts"], endless, noise)
        self.unbreakable, self.auto, self.crashes = unbreakable, auto, 0
        self.reset()

    def reset(self) -> None:
        """Back to the start, everything from the beginning."""
        start = self.track["start"]
        self.craft.reset([start["at"][0], 0.0, start["at"][1]], start["yaw"])
        self.control.reset()
        self.over, self.rest, self.armed, self.want_arm, self.crash, self.crashed_at, self.events = False, 0.0, False, False, "", 0.0, []
        self.clock = -COUNTDOWN if self.kind == "race" else 0.0
        self.sticks: list[float] = [0.0, 0.0, 0.0, 0.0]
        self.next, self.flown, self.lap, self.lap_from, self.times, self.splits, self.wrong = 0, 0, 0, 0.0, [], [], -9.0
        self.tricks = Tricks()
        self.stage, self.held, self.base, self.result = 0, 0.0, {}, None
        self.trace: list[list[float]] = []
        self.pilot = Pilot(self.world, self.build, self.auto, self.laps) if self.auto else None
        if self.kind != "lesson":
            self.crashes = 0
        if self.link:
            self.link.reset()

    # -- time goes on ------------------------------------------------------------------------------------------------------------
    def advance(self, seconds: float, sticks: Sequence[float], mode: str = "acro", arm: bool = True) -> None:
        """Fly on with these sticks (roll, pitch, yaw -1..1, throttle 0..1) and the arming switch."""
        if mode not in MODES:
            raise DroneError(f"the modes are {', '.join(MODES)}")
        sticks = [max(-1.0, min(1.0, float(v))) if float(v) == float(v) else 0.0 for v in sticks]
        if len(sticks) != 4:
            raise DroneError("four sticks: roll, pitch, yaw, throttle")
        sticks[3] = max(0.0, sticks[3])
        self.rest += max(0.0, min(0.25, float(seconds)))
        if arm and not self.want_arm and not self.pilot:
            if sticks[3] > 0.08:
                self._say("wait", "Pull the throttle down before arming")
                arm = False
        self.want_arm = arm
        count = int(self.rest / STEP + 1e-6)
        self.rest -= count * STEP
        if self.over and self.kind != "free":
            arm = arm and self.kind == "race"                     # after the finish it may still be flown home
        for _ in range(count):
            self._step(sticks, mode, arm)

    def _step(self, sticks: list[float], mode: str, arm: bool) -> None:
        craft = self.craft
        self.clock += STEP
        waiting = self.kind == "race" and self.clock < 0
        self.armed = bool((arm or self.pilot) and not waiting and not self.crash)
        if self.pilot and self.armed:
            mode = "acro"
            if round(craft.t / STEP) % 5 == 0:
                self.sticks = self.pilot.sticks(craft, 5 * STEP)
        else:
            self.sticks = sticks
        gyro = craft.gyro()
        if self.link:
            duty = self.link.step(craft, gyro, self.sticks, mode, self.armed)
        else:
            duty = self.control.step(self.sticks, mode, self.armed, gyro, craft.q, STEP)
        before = list(craft.x)
        craft.hit = 0.0
        craft.step(duty)
        touch = self.world.touch(craft)
        hit, what = (touch if touch else (0.0, ""))
        if craft.hit > hit:
            hit, what = craft.hit, "the ground"
        flipped = craft.touching and craft.q[0] ** 2 + craft.q[2] ** 2 < 0.35        # on its back
        tough = craft.p["tough"]
        if not self.crash and not self.unbreakable and (hit > tough or flipped and hit > 1.0):
            self.crash, self.crashed_at = f"It hit {what} at {hit * 3.6:.0f} km/h", self.clock
            self.crashes += 1
            self.tricks.bank(lost=True)
            self._say("crash", self.crash)
        elif hit > 1.0:
            self._say("bump", what, strength=round(hit, 1))
        if not all(math.isfinite(v) for v in craft.x) or max(abs(craft.x[0]), abs(craft.x[2])) > 1500 or craft.x[1] > 1000:
            self.crash = self.crash or "It flew out of reach"
            craft.reset([self.track["start"]["at"][0], 0, self.track["start"]["at"][1]])
        if waiting:
            return
        if not self.over and not self.crash:
            self._gates(before)
            if self.kind in ("freestyle", "lesson"):
                self._tricks(hit)
            if self.kind == "lesson" and round(craft.t / STEP) % 10 == 0:
                self._lesson(10 * STEP)
        if round(craft.t / STEP) % round(TRACE / STEP) == 0 and len(self.trace) < 12000:
            self.trace.append([round(v, 3) for v in (*craft.x, *craft.q)])

    def _say(self, what: str, text: str = "", **more: Any) -> None:
        if what in ("wait", "bump") and any(e["what"] == what for e in self.events):
            return
        self.events.append({"what": what, "text": text, **more})

    # -- the rules -------------------------------------------------------------------------------------------------------------------
    def _gates(self, before: list[float]) -> None:
        gates = self.track["gates"]
        if not gates:
            return
        way = self.world.crossed(self.next, before, self.craft.x)
        if way == -1 and self.clock - self.wrong > 2:
            self.wrong = self.clock
            self._say("wrong", "Wrong way through")
        if way != 1:
            return
        self.flown += 1
        self.next = (self.next + 1) % len(gates)
        self.splits.append(round(self.clock - self.lap_from, 3))
        self._say("gate", "", number=self.flown, split=self.splits[-1])
        if self.next == 0:
            self.times.append(round(self.clock - self.lap_from, 3))
            self.lap, self.lap_from = self.lap + 1, self.clock
            self._say("lap", f"Lap {self.lap}: {self.times[-1]:.2f} s", time=self.times[-1])
            self.splits = []
            if self.kind == "race" and self.lap >= self.laps:
                self.over = True
                self.result = {"time": round(self.clock, 3), "laps": list(self.times), "best": min(self.times)}
                self._say("finish", f"Finished in {self.clock:.2f} s", **self.result)

    def _tricks(self, hit: float) -> None:
        craft = self.craft
        near = min((d for d, *_ in self.world.nearest(*craft.x, 1.5)), default=9.0) - craft.p["arm"] if round(craft.t / STEP) % 20 == 0 else 9.0
        speed = math.sqrt(sum(v * v for v in craft.v))
        for name in self.tricks.step(self.clock, STEP, craft.w, craft.x, speed, near if hit <= 0 else 9.0, craft.touching):
            self._say("trick", name)
        if self.kind == "freestyle" and self.clock >= FREESTYLE_S:
            self.tricks.bank()
            self.over, self.result = True, {"score": round(self.tricks.score), "tricks": dict(self.tricks.counts)}
            self._say("finish", f"{round(self.tricks.score)} points", **self.result)

    def _lesson(self, h: float) -> None:
        steps = self.lesson["steps"]
        if self.stage >= len(steps):
            return
        step, craft, done = steps[self.stage], self.craft, False
        x, y, z = craft.x
        there = "at" in step and math.hypot(x - step["at"][0], z - step["at"][1]) <= step["reach"]
        if step["do"] == "arm":
            done = self.armed
        elif step["do"] in ("hold", "go"):
            there = there and step["low"] <= y <= step["high"]
            self.held = self.held + h if there else max(0.0, self.held - 2 * h)
            done = there and self.held >= step.get("seconds", 0)
        elif step["do"] == "gates":
            done = self.flown >= step["times"]
        elif step["do"] == "trick":
            done = self.tricks.counts.get(step["trick"], 0) >= step["times"]
        elif step["do"] == "land":
            still = craft.touching and math.sqrt(sum(v * v for v in craft.v)) < 0.3 and self.sticks[3] < 0.1
            self.held = self.held + h if there and still else 0.0
            done = self.held > 0.4
        if done:
            self.stage, self.held = self.stage + 1, 0.0
            if self.stage == len(steps):
                self.over = True
                self.result = {"time": round(self.clock, 2), "stars": lessons.stars(self.lesson["par"], self.clock, self.crashes), "crashes": self.crashes}
                self._say("finish", "Lesson passed", **self.result)
            else:
                self._say("step", steps[self.stage]["say"])

    # -- what the page sees ---------------------------------------------------------------------------------------------------------------
    def frame(self) -> dict[str, Any]:
        """The state now, and what has happened since the last call."""
        c = self.craft
        roll, pitch, yaw = angles(c.q)
        cells = c.p["cells"]
        out: dict[str, Any] = {"t": round(self.clock, 3), "x": [round(v, 4) for v in c.x], "q": [round(v, 5) for v in c.q], "v": [round(v, 3) for v in c.v], "w": [round(v, 3) for v in c.w],
                               "duty": [round(v, 3) for v in c.duty], "rpm": [round(v * 30 / math.pi) for v in c.rotors], "volts": round(c.volts, 2), "cell": round(c.volts / cells, 2), "amps": round(c.current, 1),
                               "used": round(c.used / 3.6), "left": round(c.left, 3), "roll": round(roll, 1), "pitch": round(pitch, 1), "yaw": round(yaw, 1), "armed": self.armed, "crash": self.crash, "over": self.over,
                               "sticks": [round(v, 3) for v in self.sticks], "next": self.next, "flown": self.flown, "lap": self.lap, "laps": self.laps, "times": self.times, "events": self.events}
        if self.kind == "race":
            out["lap_time"] = round(max(0.0, self.clock - self.lap_from), 2)
        if self.kind == "freestyle":
            points, factor = self.tricks.running
            out.update(score=round(self.tricks.score), combo=points, factor=factor, remains=round(max(0.0, FREESTYLE_S - self.clock), 1))
        if self.kind == "lesson":
            steps = self.lesson["steps"]
            step = steps[min(self.stage, len(steps) - 1)]
            share = {"hold": self.held / (step.get("seconds") or 1), "gates": self.flown / step.get("times", 1), "trick": self.tricks.counts.get(step.get("trick", ""), 0) / step.get("times", 1)}.get(step["do"], 0.0)
            out["step"] = {"n": self.stage, "of": len(steps), "say": step["say"], "share": round(min(1.0, share), 2), **{k: step[k] for k in ("at", "reach", "low", "high", "do") if k in step}}
        if self.result:
            out["result"] = self.result
        self.events = []
        return out
