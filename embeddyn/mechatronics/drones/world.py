"""Where a drone flies: gates, flags and things in the way, and what happens on touching them.

A track is a document that the Lab's track builder edits::

    {name, text, level: 1..5, place: meadow | night | hall | room, size: [length, height, width] of a hall or room, laps, wind: m/s, wind_from: deg, gusts: m/s, drone,
     start: {at: [x, z], yaw}, gates: [{kind: gate | double | dive | flag, at: [x, z], yaw, width, height, raise, level, side, up}],
     things: [{kind: box | pole | tree, at: [x, z], yaw, size: [l, h, w], raise, colour}]}

Metres and degrees; x forward, z to the right, yaw to the left. A gate is flown along its yaw. ``raise``: how high its lower
edge is. A ``double`` has two openings above each other, ``level`` says which counts. A ``dive`` lies flat and is flown downwards
(``up``: upwards). A ``flag`` is passed on one ``side`` (left | right), seen in the direction of flight.
"""
from __future__ import annotations

import math
from typing import Any

from .craft import Craft
from .parts import DroneError, number

KINDS, THINGS, PLACES = ("gate", "double", "dive", "flag"), ("box", "pole", "tree"), ("meadow", "night", "hall", "room")
BAR = 0.12                                                    # thickness of a gate's frame, m
FLAG_REACH = 5.0                                              # how far from a flag still counts as round it
CELL = 4.0


def _place(value: Any, what: str, reach: float = 500) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise DroneError(f"{what}: its place is two numbers, x and z")
    return [number(v, f"{what}, {axis}", -reach, reach) for v, axis in zip(value, "xz")]


def checked(doc: Any) -> dict[str, Any]:
    """The track with everything in it that it leaves out. DroneError says what does not fit."""
    if not isinstance(doc, dict):
        raise DroneError("a track is described by its gates")
    out: dict[str, Any] = {"name": str(doc.get("name") or "My track").strip()[:60], "text": str(doc.get("text") or "")[:300], "drone": str(doc.get("drone") or "trainer")[:60], "id": str(doc.get("id") or "")[:60]}
    out["level"], out["laps"] = int(number(doc.get("level", 2), "level", 1, 5)), int(number(doc.get("laps", 3), "laps", 1, 50))
    out["place"] = doc.get("place", "meadow")
    if out["place"] not in PLACES:
        raise DroneError(f"a track is in one of these places: {', '.join(PLACES)}")
    if out["place"] in ("hall", "room"):
        size = doc.get("size") or ([60, 9, 36] if out["place"] == "hall" else [8, 2.6, 6])
        if not isinstance(size, (list, tuple)) or len(size) != 3:
            raise DroneError("a hall has a length, a height and a width")
        out["size"] = [number(v, what, low, 300) for v, what, low in zip(size, ("length of the hall", "its height", "its width"), (3, 2, 3))]
    for key, what, high in (("wind", "wind", 25), ("gusts", "gusts", 10)):
        out[key] = number(doc.get(key, 0), what, 0, high)
    out["wind_from"] = number(doc.get("wind_from", 0), "where the wind comes from", -360, 360)
    start = doc.get("start") or {}
    out["start"] = {"at": _place(start.get("at", [0, 0]), "the start"), "yaw": number(start.get("yaw", 0), "the start's direction", -360, 360)}
    gates, things = doc.get("gates") or [], doc.get("things") or []
    if not isinstance(gates, list) or not isinstance(things, list) or len(gates) > 100 or len(things) > 400:
        raise DroneError("at most 100 gates and 400 things")
    whoop = out["place"] == "room"
    out["gates"] = []
    for n, g in enumerate(gates, 1):
        kind, what = g.get("kind", "gate"), f"gate {n}"
        if kind not in KINDS:
            raise DroneError(f"{what} is one of {', '.join(KINDS)}")
        one = {"kind": kind, "at": _place(g.get("at"), what), "yaw": number(g.get("yaw", 0), f"{what}, direction", -720, 720)}
        if kind == "flag":
            one.update(height=number(g.get("height", 1.2 if whoop else 3), f"{what}, height", 0.3, 20), side="left" if g.get("side") == "left" else "right")
        else:
            one.update(width=number(g.get("width", 0.7 if whoop else 2.1), f"{what}, width", 0.2, 30), height=number(g.get("height", 0.7 if whoop else 2.1), f"{what}, height", 0.2, 30))
            one["raise"] = number(g.get("raise", 3.5 if kind == "dive" else 0), f"{what}, height of its lower edge", 0, 60)
            if kind == "double":
                one["level"] = 1 if g.get("level") in (1, "1", True) else 0
            if kind == "dive":
                one["up"] = bool(g.get("up"))
        out["gates"].append(one)
    out["things"] = []
    for n, t in enumerate(things, 1):
        kind, what = t.get("kind", "box"), f"thing {n}"
        if kind not in THINGS:
            raise DroneError(f"{what} is one of {', '.join(THINGS)}")
        size = t.get("size") or {"box": [2, 2, 2], "pole": [0.3, 5, 0.3], "tree": [3, 7, 3]}[kind]
        if not isinstance(size, (list, tuple)) or len(size) != 3:
            raise DroneError(f"{what} has a length, a height and a width")
        out["things"].append({"kind": kind, "at": _place(t.get("at"), what), "yaw": number(t.get("yaw", 0), f"{what}, direction", -720, 720), "size": [number(v, f"{what}, size", 0.02, 300) for v in size],
                              "raise": number(t.get("raise", 0), f"{what}, height over the ground", 0, 100), "colour": str(t.get("colour") or "")[:9]})
    return out


def ways(yaw: float) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """(forward, to the right) of something that looks along ``yaw``."""
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return (c, 0.0, -s), (s, 0.0, c)


def opening(gate: dict[str, Any]) -> dict[str, Any]:
    """The hole a gate asks to be flown through: its middle, its direction, the two ways across it and half its size."""
    (x, z), (forward, right) = gate["at"], ways(gate["yaw"])
    if gate["kind"] == "flag":
        way = -1 if gate["side"] == "left" else 1
        half = FLAG_REACH / 2
        return {"at": (x + right[0] * half * way, gate["height"], z + right[2] * half * way), "along": forward, "a": right, "b": (0.0, 1.0, 0.0), "half": (half, gate["height"] * 1.5)}
    w, h = gate["width"] / 2, gate["height"] / 2
    if gate["kind"] == "dive":
        return {"at": (x, gate["raise"], z), "along": (0.0, 1.0 if gate["up"] else -1.0, 0.0), "a": right, "b": forward, "half": (w, h)}
    y = gate["raise"] + BAR * (gate["raise"] > 0) + h + (gate.get("level", 0) * (gate["height"] + BAR))
    return {"at": (x, y, z), "along": forward, "a": right, "b": (0.0, 1.0, 0.0), "half": (w, h)}


def bars(gate: dict[str, Any]) -> list[dict[str, Any]]:
    """The solid parts of a gate: boxes {at: middle, size, yaw}, which the 3-D view draws too."""
    (x, z), yaw = gate["at"], gate["yaw"]
    forward, right = ways(yaw)

    def bar(along: float, across: float, low: float, size: list[float]) -> dict[str, Any]:
        return {"at": [x + forward[0] * along + right[0] * across, low + size[1] / 2, z + forward[2] * along + right[2] * across], "size": size, "yaw": yaw}
    if gate["kind"] == "flag":
        return [bar(0, 0, 0, [0.08, gate["height"], 0.08])]
    w, h, low = gate["width"], gate["height"], gate["raise"]
    if gate["kind"] == "dive":
        out = [bar(s * (h + BAR) / 2, 0, low - BAR / 2, [BAR, BAR, w + 2 * BAR]) for s in (-1, 1)] + [bar(0, s * (w + BAR) / 2, low - BAR / 2, [h, BAR, BAR]) for s in (-1, 1)]
        return out + [bar(a * (h + BAR) / 2, b * (w + BAR) / 2, 0, [BAR * 0.7, low - BAR / 2, BAR * 0.7]) for a in (-1, 1) for b in (-1, 1) if low > BAR]
    floors = 2 if gate["kind"] == "double" else 1
    under = BAR * (low > 0)
    top = low + under + floors * h + (floors - 1) * BAR
    out = [bar(0, s * (w + BAR) / 2, 0, [BAR, top + BAR, BAR]) for s in (-1, 1)] + [bar(0, 0, top, [BAR, BAR, w])]
    if low > 0:
        out.append(bar(0, 0, low, [BAR, BAR, w]))
    if floors == 2:
        out.append(bar(0, 0, low + under + h, [BAR, BAR, w]))
    return out


class World:
    """The solid things of a track, found quickly, and the contact of a craft with them."""

    def __init__(self, track: dict[str, Any]) -> None:
        self.track = track
        self.openings = [opening(g) for g in track["gates"]]
        self.solid: list[tuple[Any, ...]] = []                 # (kind, middle, half size, cos, sin, what)
        for n, gate in enumerate(track["gates"]):
            for b in bars(gate):
                self._box(b["at"], b["size"], b["yaw"], f"gate {n + 1}")
        for t in track["things"]:
            (x, z), (l, h, w) = t["at"], t["size"]
            if t["kind"] == "box":
                self._box([x, t["raise"] + h / 2, z], [l, h, w], t["yaw"], "a box")
            elif t["kind"] == "pole":
                self.solid.append(("pole", (x, t["raise"] + h / 2, z), (l / 2, h / 2, l / 2), 1.0, 0.0, "a pole"))
            else:                                              # a trunk and a crown
                self.solid.append(("pole", (x, h * 0.25, z), (0.06 * l + 0.05, h * 0.25, 0.06 * l + 0.05), 1.0, 0.0, "a tree"))
                self.solid.append(("ball", (x, h - min(l, h) / 2 * 0.95, z), (min(l, h) / 2,) * 3, 1.0, 0.0, "a tree"))
        self.room = track.get("size")
        self.cells: dict[tuple[int, int], list[int]] = {}
        for k, (_, (x, _y, z), (a, _b, c), *_more) in enumerate(self.solid):
            r = math.hypot(a, c) + 0.6
            for i in range(math.floor((x - r) / CELL), math.floor((x + r) / CELL) + 1):
                for j in range(math.floor((z - r) / CELL), math.floor((z + r) / CELL) + 1):
                    self.cells.setdefault((i, j), []).append(k)
        speed, (toward, _) = track["wind"], ways(track["wind_from"] + 180)
        self.wind = [speed * toward[0], 0.0, speed * toward[2]]

    def _box(self, at: list[float], size: list[float], yaw: float, what: str) -> None:
        self.solid.append(("box", tuple(at), tuple(v / 2 for v in size), math.cos(math.radians(yaw)), math.sin(math.radians(yaw)), what))

    def nearest(self, x: float, y: float, z: float, reach: float) -> list[tuple[float, float, float, float, str]]:
        """What is nearer than ``reach``: (distance, direction away from it, what)."""
        out = []
        for k in self.cells.get((math.floor(x / CELL), math.floor(z / CELL)), ()):
            kind, (mx, my, mz), (a, b, c), co, si, what = self.solid[k]
            dx, dy, dz = x - mx, y - my, z - mz
            if abs(dy) > b + reach:
                continue
            if kind == "ball":
                far = math.sqrt(dx * dx + dy * dy + dz * dz) or 1e-9
                if far - a < reach:
                    out.append((far - a, dx / far, dy / far, dz / far, what))
                continue
            if kind == "pole":
                far = math.hypot(dx, dz) or 1e-9
                u, v, inside_u = far, 0.0, far - a
                near = (min(far, a), max(-b, min(b, dy)), 0.0)
                gaps = (u - near[0], dy - near[1], 0.0)
                d = math.hypot(gaps[0], gaps[1])
                if d < 1e-9:
                    d, n = inside_u, (dx / far, 0.0, dz / far)
                else:
                    n = (gaps[0] / d * dx / far, gaps[1] / d, gaps[0] / d * dz / far)
                if d < reach:
                    out.append((d, *n, what))
                continue
            u, v = dx * co - dz * si, dx * si + dz * co               # along and across the box
            gu, gy, gv = u - max(-a, min(a, u)), dy - max(-b, min(b, dy)), v - max(-c, min(c, v))
            d = math.sqrt(gu * gu + gy * gy + gv * gv)
            if d >= reach:
                continue
            if d < 1e-9:                                              # the middle is inside: out by the nearest face
                d, face = max((abs(u) - a, 0), (abs(dy) - b, 1), (abs(v) - c, 2))
                gu, gy, gv = (math.copysign(1.0, u), 0.0, 0.0) if face == 0 else (0.0, math.copysign(1.0, dy), 0.0) if face == 1 else (0.0, 0.0, math.copysign(1.0, v))
            else:
                gu, gy, gv = gu / d, gy / d, gv / d
            out.append((d, gu * co + gv * si, gy, -gu * si + gv * co, what))
        if self.room:
            l, h, w = self.room
            for d, n, what in ((l / 2 - x, (-1.0, 0.0, 0.0), "the wall"), (l / 2 + x, (1.0, 0.0, 0.0), "the wall"), (w / 2 - z, (0.0, 0.0, -1.0), "the wall"), (w / 2 + z, (0.0, 0.0, 1.0), "the wall"), (h - y, (0.0, -1.0, 0.0), "the ceiling")):
                if d < reach:
                    out.append((d, *n, what))
        return out

    def touch(self, craft: Craft) -> tuple[float, str] | None:
        """Keep the craft out of everything. (how fast it hit, what) when it touches something."""
        x, v, worst = craft.x, craft.v, None
        r = craft.p["arm"] + 0.35 * craft.p["radius"]
        for d, nx, ny, nz, what in self.nearest(x[0], x[1], x[2], r):
            deep = r - d
            x[0], x[1], x[2] = x[0] + nx * deep, x[1] + ny * deep, x[2] + nz * deep
            into = -(v[0] * nx + v[1] * ny + v[2] * nz)
            if into > 0:
                gain = into * 1.35                                    # it bounces back with a third of its speed
                v[0], v[1], v[2] = (v[0] + nx * gain) * 0.94, (v[1] + ny * gain) * 0.94, (v[2] + nz * gain) * 0.94
                if not craft.p["ducts"]:
                    kick = min(12.0, into * 2.0)                      # the arm that hits is held back: it is turned
                    for k in range(3):
                        craft.w[k] += kick * craft.random.uniform(-1, 1)
            if worst is None or into > worst[0]:
                worst = (max(0.0, into), what)
        return worst

    def crossed(self, n: int, before: list[float], now: list[float]) -> int:
        """1: gate ``n`` was flown through between two places, -1: the wrong way round, 0: not."""
        o = self.openings[n]
        at, along = o["at"], o["along"]
        a = sum((before[k] - at[k]) * along[k] for k in range(3))
        b = sum((now[k] - at[k]) * along[k] for k in range(3))
        if (a < 0) == (b < 0):
            return 0
        share = a / (a - b)
        there = [before[k] + (now[k] - before[k]) * share - at[k] for k in range(3)]
        for way, half in zip((o["a"], o["b"]), o["half"]):
            if abs(sum(there[k] * way[k] for k in range(3))) > half:
                return 0
        return 1 if a < 0 else -1
