"""The training environment for programs: fly a track by a policy instead of by hand. Gymnasium's interface, with or without it.

    from embeddyn.mechatronics.drones.env import DroneEnv
    env = DroneEnv(track="oval", drone="trainer")
    seen, info = env.reset(seed=1)
    seen, reward, ended, cut, info = env.step([roll, pitch, yaw, throttle])      # each -1 to 1

What it sees (:data:`SEEN`) is in the drone's own axes: x forward, y up, z to the right. The reward is the way made towards the
next gate in metres, 10 for each gate, less a little for turning fast, and -10 for a crash.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

from .craft import matrix
from .flight import Flight
from .parts import DroneError

try:
    import gymnasium
    from gymnasium import spaces
    _Base: Any = gymnasium.Env
except ImportError:                                               # it works alone too
    _Base, spaces = object, None

SEEN = ("speed x", "speed y", "speed z", "up x", "up y", "up z", "turning x", "turning y", "turning z", "gate x", "gate y", "gate z", "through x", "through y", "through z", "next x", "next y", "next z", "battery")
_SCALE = np.array([20.0] * 3 + [1.0] * 3 + [10.0] * 3 + [20.0] * 3 + [1.0] * 3 + [20.0] * 3 + [1.0], dtype=np.float32)


class DroneEnv(_Base):
    metadata: dict[str, Any] = {"render_modes": []}

    def __init__(self, track: dict[str, Any] | str = "oval", drone: dict[str, Any] | str = "trainer", rate: float = 50.0, seconds: float = 30.0, mode: str = "acro", start: str = "air", noise: bool = True) -> None:
        """``rate``: decisions a second. ``start``: ``air`` begins each time before another gate, ``ground`` on the pad."""
        if start not in ("air", "ground"):
            raise DroneError("it starts in the air or on the ground")
        if not 1 <= rate <= 1000 or 1000 % rate:
            raise DroneError("the rate divides 1000: 50, 100, 200, 250, 500")
        self.flight = Flight(drone, track, "free", noise=noise)
        if not self.flight.track["gates"]:
            raise DroneError("it learns to fly through gates, and this track has none")
        self.h, self.seconds, self.mode, self.start, self.rng = 1 / rate, seconds, mode, start, np.random.default_rng(1)
        if spaces is not None:
            self.action_space = spaces.Box(-1.0, 1.0, (4,), np.float32)
            self.observation_space = spaces.Box(-np.inf, np.inf, (len(SEEN),), np.float32)

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None) -> tuple[np.ndarray, dict[str, Any]]:
        if seed is not None:
            if spaces is not None:
                super().reset(seed=seed)
            self.rng = np.random.default_rng(seed)
        f = self.flight
        f.reset()
        f.craft.random.seed(int(self.rng.integers(1 << 31)))
        if self.start == "air":
            n = int((options or {}).get("gate", self.rng.integers(len(f.track["gates"]))))
            o, before = f.world.openings[n], f.world.openings[n - 1]
            back = self.rng.uniform(3.0, 5.0) * (0.25 if f.track["place"] == "room" else 1.0)
            from_ = o["along"] if abs(o["along"][1]) < 0.5 else before["along"]
            at = [o["at"][k] - from_[k] * back for k in range(3)]
            f.craft.reset([at[0], max(0.3, at[1]), at[2]], math.degrees(math.atan2(-from_[2], from_[0])))
            f.craft.rotors = [math.sqrt(f.craft.p["mass"] * 9.80665 / 4 / f.craft.p["kt"])] * 4
            f.next = n
        f.control.reset()
        f.control.flying = self.start == "air"
        f.want_arm = True
        self.far = self._far()
        return self._seen(), {"gate": f.next}

    def _far(self) -> float:
        return math.dist(self.flight.world.openings[self.flight.next]["at"], self.flight.craft.x)

    def _seen(self) -> np.ndarray:
        f = self.flight
        c, m, gates = f.craft, matrix(f.craft.q), f.world.openings
        own = lambda v: (m[0] * v[0] + m[3] * v[1] + m[6] * v[2], m[1] * v[0] + m[4] * v[1] + m[7] * v[2], m[2] * v[0] + m[5] * v[1] + m[8] * v[2])      # noqa: E731
        gate, then = gates[f.next], gates[(f.next + 1) % len(gates)]
        return np.array([*own(c.v), *own((0, 1, 0)), *c.w, *own([a - b for a, b in zip(gate["at"], c.x)]), *own(gate["along"]), *own([a - b for a, b in zip(then["at"], c.x)]), c.left], dtype=np.float32) / _SCALE

    def step(self, action: Sequence[float]) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        f = self.flight
        a = [max(-1.0, min(1.0, float(v))) for v in action]
        flown = f.flown
        f.advance(self.h, [a[0], a[1], a[2], (a[3] + 1) / 2], self.mode, True)
        passed = f.flown - flown
        far = self._far()
        reward = 10.0 * passed if passed else self.far - far
        self.far = far
        reward -= 0.0002 * sum(v * v for v in f.craft.w) * self.h * 50
        crashed = bool(f.crash)
        info = {"gates": f.flown, "crash": f.crash, "time": f.clock, "laps": list(f.times)}
        f.events = []
        return self._seen(), float(reward - 10.0 * crashed), crashed, f.clock >= self.seconds, info

    def close(self) -> None:
        pass
