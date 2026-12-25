"""What a mechanism hears and feels its way with: lidars, and microphones with the sounds they hear. Its cameras are cameras.py.

::

    lidars: [{name, link, at, turn, rays, span, range, rate, noise}]
    sounds: [{name, link, at, kind: beep | tone | noise, frequency, level}]
    mics:   [{name, link, at, loudest, servos}]

**A lidar** sends ``rays`` light pulses over ``span`` degrees in the plane of its x and z, ``rate`` scans a second, each scan at
one instant. The middle ray goes along x; angles count to the left, as the heading does. ``noise`` (mm) is the scatter of a
distance. Pins: ``uart:<name>``, the scans as events ``{"frame", "span", "range", "mm": [...]}`` (0: nothing in reach), for the Lidar
instrument; ``<name>_near`` (mm) and ``<name>_way`` (deg), the nearest thing.

**A microphone** hears every sound of the mechanism with the delay and the loss of its way through the air (343 m/s, 1/distance), so
the pitch of what comes nearer is higher. ``level`` is in dB (20 uPa) at 1 m, ``loudest`` the level at which it clips. ``servos`` is
the level of the gears at 1 m when all joints together turn at 1 rad/s: a rough figure, noise and no more. Nothing echoes and nothing stands in the
way. Pins: ``uart:<name>``, the sound for a speaker or the Microphone instrument; ``<name>_level`` (dB).
"""
from __future__ import annotations

import math
import zlib
from typing import Any

import numpy as np

from .gui import partmath
from .gui.builder import BuilderError, _identifier
from .sound import Track

AIR = 343.0                                                      # m/s at 20 deg C
KINDS = ("beep", "tone", "noise")
RATE = 16000
QUIET = 20.0                                                     # dB: what a microphone says when there is nothing to hear
_LISTS = {"lidars": "lidar", "sounds": "sound", "mics": "microphone"}


def reader(row: dict[str, Any], names: dict[str, float], what: str) -> tuple[Any, Any]:
    """(number(key, usual, low, high, words), three(key, words)) of a row whose numbers may be formulas."""
    def number(key: str, usual: float, low: float, high: float, words: str) -> float:
        value = usual if row.get(key) in (None, "") else partmath.evaluate(row[key], names, f"{what}, {words}")
        if not low <= value <= high:
            raise BuilderError(f"{what}, {words}: {value:g} is not between {low:g} and {high:g}")
        return value

    def three(key: str, words: str) -> list[float]:
        given = list(row.get(key) or [])
        return [0.0 if k >= len(given) or given[k] in (None, "") else partmath.evaluate(given[k], names, f"{what}, {words}") for k in range(3)]
    return number, three


def written_out(doc: dict[str, Any], names: dict[str, float], by: dict[str, Any], taken: list[str]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    used = set(taken)
    for key, word in _LISTS.items():
        rows = out[key] = []
        for row in doc.get(key) or []:
            name = _identifier(row.get("name"), f"a {word}'s name")
            what = f"the {word} {name}"
            if name in used:
                raise BuilderError(f"two senses are called {name}")
            used.add(name)
            if row.get("link") not in by:
                raise BuilderError(f"{what}: on which link is it?" + (f" There is no {row['link']}" if row.get("link") else ""))
            number, three = reader(row, names, what)
            made = {"name": name, "link": row["link"], "at": three("at", "place")}
            if key == "lidars":
                made.update(turn=three("turn", "turned"), rays=int(number("rays", 360, 1, 4000, "rays")), span=number("span", 360, 1, 360, "how far round"),
                            range=number("range", 12000, 10, 200000, "reach"), rate=number("rate", 10, 0.1, 100, "scans a second"), noise=number("noise", 0, 0, 1000, "scatter"))
            elif key == "sounds":
                made.update(kind=str(row.get("kind") or "beep"), frequency=number("frequency", 1000, 20, 7500, "pitch"), level=number("level", 75, 0, 140, "how loud"))
                if made["kind"] not in KINDS:
                    raise BuilderError(f"{what}: a beep, a tone or a noise?")
            else:
                made.update(loudest=number("loudest", 94, 40, 150, "the loudest it can take"), servos=number("servos", 0, 0, 120, "noise of the servos"))
            rows.append(made)
    return out


def outputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    return [p for c in plan.get("lidars") or [] for p in ({"name": f"{c['name']}_near", "unit": "mm"}, {"name": f"{c['name']}_way", "unit": "deg"})] + \
           [{"name": f"{c['name']}_level", "unit": "dB"} for c in plan.get("mics") or []]


def topics(plan: dict[str, Any]) -> list[str]:
    return [c["name"] for key in ("lidars", "mics") for c in plan.get(key) or []]


def cast(mujoco: Any, model: Any, data: Any, eye: np.ndarray, rays: np.ndarray, reach: float, inside: Any = ()) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(what each ray meets, -1 for nothing; how far, m; the normals there, zero when this MuJoCo gives none). ``inside`` are the shapes
    that the light starts in, the case of the sensor itself: it goes through them."""
    n = len(rays)
    hit, far, facing = np.full(n, -1, np.int32), np.zeros(n), np.zeros(3 * n)
    flat = np.ascontiguousarray(rays, dtype=float).ravel()
    groups = np.array([1, 1, 1, 1, 1, 0], np.uint8) if len(inside) else None
    kept = model.geom_group[inside].copy() if len(inside) else None
    if len(inside):
        model.geom_group[inside] = 5
    try:
        mujoco.mj_multiRay(model, data, eye, flat, groups, True, -1, hit, far, facing, n, reach)
    except TypeError:                                            # the normals came with a later MuJoCo
        mujoco.mj_multiRay(model, data, eye, flat, groups, True, -1, hit, far, n, reach)
    finally:
        if len(inside):
            model.geom_group[inside] = kept
    hit = np.where((far < 0) | (far > reach), -1, hit)
    return hit, far, facing.reshape(-1, 3)


def around(mujoco: Any, model: Any, body: int, at: np.ndarray) -> np.ndarray:
    """The shapes of a body that a point of it (m) is in."""
    found = []
    for g in range(model.ngeom):
        if model.geom_bodyid[g] != body:
            continue
        turned = np.zeros(9)
        mujoco.mju_quat2Mat(turned, model.geom_quat[g])
        p, size, kind = turned.reshape(3, 3).T @ (at - model.geom_pos[g]), model.geom_size[g], model.geom_type[g]
        if kind == mujoco.mjtGeom.mjGEOM_BOX and np.all(np.abs(p) <= size) or kind == mujoco.mjtGeom.mjGEOM_SPHERE and np.linalg.norm(p) <= size[0] \
                or kind == mujoco.mjtGeom.mjGEOM_CYLINDER and np.hypot(p[0], p[1]) <= size[0] and abs(p[2]) <= size[1]:
            found.append(g)
    return np.array(found, dtype=int)


def scatter(name: str) -> np.random.Generator:
    """Chance that is the same in every run."""
    return np.random.default_rng(zlib.crc32(name.encode()))


class Senses:
    """The lidars and microphones of a running mechanism."""

    def __init__(self, plan: dict[str, Any], mujoco: Any, model: Any) -> None:
        from .mechanism import rotation
        self.mujoco, self.model = mujoco, model
        body = lambda link: mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, link)                      # noqa: E731
        place = lambda c: {**c, "body": body(c["link"]), "at": np.array(c["at"]) / 1000}                  # noqa: E731
        self.lidars = []
        for c in plan["lidars"]:
            whole = c["span"] >= 360
            angles = np.radians(np.arange(c["rays"]) * c["span"] / (c["rays"] if whole else max(1, c["rays"] - 1)) - c["span"] / 2)
            fan = np.stack([np.cos(angles), np.zeros_like(angles), -np.sin(angles)], -1) @ rotation(c["turn"]).T
            row = place(c)
            self.lidars.append({**row, "inside": around(mujoco, model, row["body"], row["at"]), "fan": fan, "angles": np.degrees(angles), "taken": 0, "frame": 0, "chance": scatter(c["name"]), "near": 0.0, "way": 0.0})
        self.sounds = [place(c) for c in plan["sounds"]]
        self.mics = [{**place(c), "track": Track(RATE), "done": 0, "chance": scatter(c["name"]), "level_now": QUIET, "before": None} for c in plan["mics"]]
        self.hiss = scatter("hiss").standard_normal(1 << 16)
        self.joints = [int(model.jnt_dofadr[k]) for k in range(model.njnt) if model.jnt_type[k] == mujoco.mjtJoint.mjJNT_HINGE]
        self.events: list[tuple[float, str, dict[str, Any]]] = []

    def _where(self, c: dict[str, Any], data: Any) -> np.ndarray:
        return data.xpos[c["body"]] + data.xmat[c["body"]].reshape(3, 3) @ c["at"]

    def look(self, t: float, data: Any) -> None:
        for c in self.lidars:
            if t + 1e-9 < (c["taken"] - 1) / c["rate"]:          # the run was set back in time
                c["taken"] = 0
            if t + 1e-9 >= c["taken"] / c["rate"]:
                c["taken"] = math.floor(t * c["rate"] + 1e-6) + 1
                self._scan(t, c, data)
        for c in self.mics:
            self._listen(t, c, data)

    def _scan(self, t: float, c: dict[str, Any], data: Any) -> None:
        hit, far, _ = cast(self.mujoco, self.model, data, self._where(c, data), c["fan"] @ data.xmat[c["body"]].reshape(3, 3).T, c["range"] / 1000, c["inside"])
        mm = np.where(hit >= 0, far * 1000 + (c["chance"].normal(0, c["noise"], len(far)) if c["noise"] else 0), 0)
        mm = np.where(hit >= 0, np.maximum(1, mm), 0)
        c["frame"] += 1
        there = np.flatnonzero(mm)
        nearest = there[np.argmin(mm[there])] if len(there) else None
        c["near"], c["way"] = (float(mm[nearest]), float(c["angles"][nearest])) if nearest is not None else (c["range"], 0.0)
        self.events.append((t, c["name"], {"frame": c["frame"], "span": c["span"], "range": c["range"], "mm": np.round(mm).astype(int).tolist()}))

    def _made(self, sound: dict[str, Any], when: np.ndarray) -> np.ndarray:
        """The sound at 1 m, Pa, at the times when it left."""
        loud = 2e-5 * 10 ** (sound["level"] / 20)
        if sound["kind"] == "noise":
            return loud * self.hiss[np.floor(when * RATE).astype(np.int64) & 0xFFFF]
        wave = loud * math.sqrt(2) * np.sin(2 * np.pi * sound["frequency"] * when)
        if sound["kind"] == "beep":                              # 0.12 s of every half second, without a click
            into = np.mod(when, 0.5)
            wave = wave * np.clip(np.minimum(into, 0.12 - into) / 0.005, 0, 1)
        return np.where(when >= 0, wave, 0)

    def _listen(self, t: float, c: dict[str, Any], data: Any) -> None:
        ear = self._where(c, data)
        far = [max(0.02, float(np.linalg.norm(self._where(s, data) - ear))) for s in self.sounds]
        turning = float(sum(abs(data.qvel[k]) for k in self.joints)) if c["servos"] else 0.0
        end, before = int(t * RATE + 1e-6), c["before"] or (far, turning)
        c["before"] = (far, turning)
        n = end - c["done"]
        if n <= 0:
            c["done"] = min(c["done"], end)
            return
        n = min(n, RATE)                                         # a step of more than a second: only its end is heard
        at, part = (end - n + np.arange(n)) / RATE, (np.arange(n) + 1) / n
        heard = c["chance"].normal(0, 2e-5 * 10 ** (QUIET / 20), n)
        for sound, old, new in zip(self.sounds, before[0], far):
            r = old + (new - old) * part
            heard += self._made(sound, at - r / AIR) / r
        if turning or before[1]:
            heard += 2e-5 * 10 ** (c["servos"] / 20) * (before[1] + (turning - before[1]) * part) * c["chance"].standard_normal(n)
        full = 2e-5 * 10 ** (c["loudest"] / 20) * math.sqrt(2)
        c["track"].append(np.clip(heard / full * 32767, -32768, 32767).astype("<i2"))
        c["done"] = end
        strong = float(np.mean(heard ** 2))
        keep = math.exp(-n / RATE / 0.125)                       # as a sound level meter set to fast
        c["power"] = strong + (c.get("power", strong) - strong) * keep
        c["level_now"] = 10 * math.log10(max(c["power"], 1e-12) / 4e-10)

    def pins(self) -> dict[str, float]:
        return {**{f"{c['name']}_near": c["near"] for c in self.lidars}, **{f"{c['name']}_way": c["way"] for c in self.lidars}, **{f"{c['name']}_level": c["level_now"] for c in self.mics}}

    def pop(self) -> list[tuple[float, str, dict[str, Any]]]:
        events, self.events = self.events, []
        return events

    def track(self, name: str) -> Track | None:
        return next((c["track"] for c in self.mics if c["name"] == name), None)
