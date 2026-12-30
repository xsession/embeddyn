"""One part, its tool paths, and G-code of them for milling machines of three, four and five axes.

The paths are lists of places of the tool's tip and of its direction in the axes of the part (z up as on its drawing). They know no machine.
:func:`program` turns them into G-code for one: it chooses the clamping in which the machine can hold the tool that way, turns the table, and
lets the operator clamp the part anew or change the tool where it must (``M0 (clamping 2)``, ``M0 (tool 3)``: MachineTools.cs plays the operator).

Machines have x to the right, y to the back, z up, and their zero where grblHAL finds it: x and y at the low end, z at the upper one. The
part stands on a table that turns about A (parallel to x) and, on five axes, about C on top of it. A place ``p`` of the part is at
``centre + Rx(A) Rz(C) (turn p + at)``.

:func:`run_dry` reads such a program without firmware and moves the tool of a :class:`~embeddyn.mechatronics.solidwork.Solid`: a check
in seconds of what then runs in the machine.
"""
from __future__ import annotations

import math
import re
from typing import Any, Iterator

import numpy as np

SQ = math.sqrt(0.5)
UP, RIGHT, LEFT, BACK, FRONT = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, -1.0, 0.0)
SLOPES = {"back": (0.0, SQ, SQ), "front": (0.0, -SQ, SQ)}
FLAT, BALL, DRILL = 1, 2, 3
TOOLS = [{"name": "flat 6", "shape": "flat", "across": 6, "long": 45, "holder": 24}, {"name": "ball 6", "shape": "ball", "across": 6, "long": 45, "holder": 24}, {"name": "flat 4", "shape": "flat", "across": 4, "long": 45, "holder": 24}]
SPEED = 18000                                                    # rpm

# -- the part: a valve body ---------------------------------------------------------------------------------------------------------
STOCK = [[-20, -20, 0], [20, 20, 48]]
DOME = {"at": [0, 0, 18.92], "radius": 27.08}                    # its top is at 46, its rim (17 from the axis) at 40
GROOVE = {"far": 19.2, "radius": 3, "low": 14, "rise": 6, "turns": 1}          # a ball of 6 mm, 0.8 deep in the cylinder
BASE = [[-20, -20, -20], [20, 20, 0]]                            # the block that the part is screwed on: vice, chuck and table hold this
WANTED = [
    {"op": "add", "shape": "cylinder", "at": [0, 0, 0], "along": UP, "radius": 17, "tall": 60},
    {"op": "keep", "shape": "ball", **DOME},
    {"op": "add", "shape": "box", "low": [-20, -20, 0], "high": [20, 20, 10]},
    {"op": "cut", "shape": "cylinder", "at": [10, 0, 31], "along": RIGHT, "radius": 7, "tall": 12},
    {"op": "cut", "shape": "slot", "at": [-12, 0, 26], "along": LEFT, "way": [0, 0, 10], "radius": 3, "tall": 12},
    {"op": "cut", "shape": "cylinder", "at": [0, 8, 31], "along": BACK, "radius": 4, "tall": 14}, {"op": "cut", "shape": "cylinder", "at": [0, -8, 31], "along": FRONT, "radius": 4, "tall": 14},
    *({"op": "cut", "shape": "cylinder", "at": [0, s * 14.5, 39.24], "along": SLOPES[name], "radius": 4.5, "tall": 12} for name, s in (("back", 1), ("front", -1))),
    *({"op": "cut", "shape": "cylinder", "at": [0, s * (14.5 - 8 * SQ), 39.24 - 8 * SQ], "along": SLOPES[name], "radius": 2, "tall": 12} for name, s in (("back", 1), ("front", -1))),
    {"op": "cut", "shape": "groove", "far": GROOVE["far"], "radius": GROOVE["radius"], "rise": GROOVE["rise"], "turns": GROOVE["turns"], "at": [0, 0, GROOVE["low"]]},
]


def _ring(centre: Any, along: Any, radius: float, most: float = 1.2, over: float = 0.0) -> np.ndarray:
    """A circle across ``along``; ``over``: how many degrees it goes on past its beginning."""
    from .solidwork import _frame
    u, v, _ = _frame(along)
    if radius < 1e-6:
        return np.array([centre], dtype=float)
    many = max(16, math.ceil(2 * math.pi * radius / most))
    a = np.arange(many + 1 + round(over / 360 * many)) * 2 * math.pi / many
    return np.array(centre, dtype=float) + radius * (np.cos(a)[:, None] * u + np.sin(a)[:, None] * v)


def _sunk(centre: Any, along: Any, rings: list[float], start: float, depths: list[float]) -> list[np.ndarray]:
    """A round hole or pocket from its mouth down: ``centre`` is the middle of its floor, ``start`` how far above the mouth is."""
    c, w, points = np.array(centre, dtype=float), np.array(along, dtype=float), []
    for height in depths:
        at = c + w * height
        for r in rings:
            points.append(_ring(at, along, r))
        points.append(at[None])
    return [np.concatenate([(c + w * start)[None], *points])]


def paths(leaned: bool = False, deep: float = 7.0) -> list[dict[str, Any]]:
    """[{name, tool, feed (mm/min), along: direction of the tool, or None, lines: [points], ways: [directions of each point]}] in an order
    that goes from the top to the sides. ``leaned``: the tool follows the dome, 12 degrees off its normal, which only five axes can do.
    ``deep``: of a rough cut at most."""
    out: list[dict[str, Any]] = []

    def add(name: str, tool: int, along: Any, lines: list[np.ndarray], feed: float = 3000, ways: Any = None) -> None:
        out.append({"name": name, "tool": tool, "along": along, "lines": lines, "feed": feed, "ways": ways})
    levels = ((46.3, (0, 4.5, 9, 13.5, 18)), (44, (13.6, 18.4)), (42, (17.5, 21)), *((z, (20.0, 25.5)) for z in ((37, 30, 23, 16.5, 10) if deep >= 7 else np.linspace(42, 10, math.ceil(32 / max(deep, 0.3)) + 1)[1:])))
    rough = [np.array([[26.0, 0, 50]])]
    for z, rings in levels:
        rough.append(np.array([[rings[-1], 0, rough[-1][-1][2]]]))            # out first, then down: slantwise it would graze the dome
        for r in reversed(rings):
            rough.append(_ring([0, 0, z], UP, r))
    add("top and outside, rough", FLAT, UP, [np.concatenate(rough)])
    # the dome: a spiral from its top to its rim, 0.9 mm from turn to turn; the ball's middle runs 3 mm above it
    step, reach, centre = 0.9 / DOME["radius"], math.radians(40.5), np.array(DOME["at"])
    points, ways, around = [], [], 0.0
    while (lean := step * around / (2 * math.pi)) <= reach:
        out_way = np.array([math.sin(lean) * math.cos(around), math.sin(lean) * math.sin(around), math.cos(lean)])
        tilt = lean + math.radians(12) * min(1.0, lean / math.radians(6))        # upright in the middle, where the table would have to spin
        way = np.array([math.sin(tilt) * math.cos(around), math.sin(tilt) * math.sin(around), math.cos(tilt)]) if leaned else np.array(UP)
        points.append(centre + (DOME["radius"] + 3) * out_way - 3 * way)
        ways.append(way)
        around += min(math.radians(20), 1.2 / max(DOME["radius"] * math.sin(lean), 0.5))
    add("dome, finish", BALL, None if leaned else UP, [np.array(points)], 2400, [np.array(ways)] if leaned else None)
    for name, s in (("back", 1), ("front", -1)):
        face, way = np.array([0, s * 14.5, 39.24]), SLOPES[name]
        add(f"seat, {name}", FLAT, way, _sunk(face, way, [1.5], 6, [0.0]), 2000)
        add(f"port, {name}", DRILL, way, [np.concatenate([[face + np.array(way) * 2], *([face - np.array(way) * d, face - np.array(way) * (d - 1.5)] for d in (3, 6)), [face - np.array(way) * 8]])], 900)
    add("pocket, right", FLAT, RIGHT, _sunk([10, 0, 31], RIGHT, [2.2, 4], 12, [7, 3.5, 0]), 2400)
    add("slot, left", FLAT, LEFT, [np.array([[-20, 0, 26], *(q for x in (-14.5, -12) for q in ([x, 0, 26], [x, 0, 36], [x, 0, 26]))])], 2000)
    for name, s, way in (("back", 1, BACK), ("front", -1, FRONT)):
        add(f"bore, {name}", FLAT, way, _sunk([0, s * 8, 31], way, [1], 12, [6, 3, 0]), 2000)
    return out


def groove(first: float = 0.0, last: float = 360.0, along: Any = None) -> dict[str, Any]:
    """The groove round the cylinder between two angles. ``along``: the tool keeps one direction, else it points to the axis."""
    angles = np.radians(np.linspace(first, last, max(3, math.ceil((last - first) / 3) + 1)))
    middle = np.stack([GROOVE["far"] * np.cos(angles), GROOVE["far"] * np.sin(angles), GROOVE["low"] + GROOVE["rise"] * angles / (2 * math.pi)], 1)
    ways = np.stack([np.cos(angles), np.sin(angles), np.zeros_like(angles)], 1) if along is None else np.tile(np.array(along, dtype=float), (len(angles), 1))
    return {"name": "groove" if along is None else f"groove, {first:.0f} to {last:.0f} degrees", "tool": BALL, "along": along, "lines": [middle - 3 * ways], "ways": [ways] if along is None else None, "feed": 1800}


# -- the machines ----------------------------------------------------------------------------------------------------------------------
def _rx(a: float) -> np.ndarray:
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _rz(a: float) -> np.ndarray:
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def _laid(way: Any) -> np.ndarray:
    """How the part lies on the table of a machine of three axes for the tool to come ``way``: that direction up."""
    w = np.array(way, dtype=float)
    if abs(w[2]) > 0.99:
        return np.eye(3)
    side = np.cross(w, [0, 0, 1])                                  # level on the table, and the part's top away from the operator
    side /= np.linalg.norm(side)
    return np.array([side, np.cross(w, side), w])


TRAVEL = {"x": 300.0, "y": 240.0, "z": 200.0}
CENTRE = np.array([150.0, 120.0, -140.0])                         # the middle of the table, or where the turning axes cross; z from the upper end
STEPS = {"x": 200.0, "y": 200.0, "z": 200.0, "a": 80.0, "c": 80.0}          # a mm or a degree
RATES = {"x": 6000.0, "y": 6000.0, "z": 5000.0, "a": 9000.0, "c": 18000.0}
PULLS = {"x": 600.0, "y": 600.0, "z": 500.0, "a": 1200.0, "c": 2400.0}


def clampings(axes: int) -> list[dict[str, Any]]:
    """[{name, turn, at, ways: the tool directions that are reached in it, hold}]: ``turn p + at`` is the part on the table."""
    if axes == 5:
        return [{"name": "on the platter", "turn": np.eye(3), "at": np.array([0.0, 0, 0]), "ways": "all", "hold": [BASE]}]
    if axes == 4:
        lying = np.array([[0.0, 0, 1], [0, 1, 0], [-1, 0, 0]])                              # the part's z along x: its base in the chuck
        angle = [[[-40, -25, -28], [22, 25, -20]], [[-40, -25, -20], [-34, 25, 45]]]                 # the plate that it stands on, and the one at the chuck
        return [{"name": "standing on an angle plate", "turn": np.eye(3), "at": np.array([0.0, 0, -20]), "ways": "tilted", "hold": [BASE, *angle]},
                {"name": "lying in the chuck", "turn": lying, "at": np.array([-20.0, 0, 0]), "ways": "round", "hold": [BASE]}]
    names = {"top": UP, "back slope": SLOPES["back"], "front slope": SLOPES["front"], "right side": RIGHT, "left side": LEFT, "back": BACK, "front": FRONT}
    out = []
    for name, way in names.items():
        turn, hold = _laid(way), [BASE]
        if "slope" in name:                                        # a V of two plates holds its edge
            s = 1 if name == "back slope" else -1
            hold = [BASE, [[-20, -20, -26], [20, 20, -20]], [[-20, *sorted((-20 * s, -26 * s))[:1], -20], [20, *sorted((-20 * s, -26 * s))[1:], 0]]]
        corners = np.array([[x, y, z] for low, high in hold for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]) @ turn.T
        middle = turn @ np.array([0, 0, 0 if name == "top" else 20.0])
        out.append({"name": name, "turn": turn, "at": np.array([-middle[0], -middle[1], -corners[:, 2].min()]), "ways": way, "hold": hold})
    return out


def _turns(degrees: float) -> int:
    """Whole turns nearest to an angle. Just half a turn is the same choice on every computer, whatever its last digit says."""
    return round(round(degrees / 360, 9))


def angles(axes: int, clamping: dict[str, Any], way: np.ndarray, near: tuple[float, float] = (0.0, 0.0)) -> tuple[float, float] | None:
    """(A, C) that bring the tool direction ``way`` of the part upright, C as near as can be to the one before; None if this clamping cannot."""
    d = clamping["turn"] @ np.array(way, dtype=float)
    if axes == 3:
        return (0.0, 0.0) if d[2] > 0.99999 else None
    if axes == 4:
        if abs(d[0]) > 1e-4:
            return None
        a = math.degrees(math.atan2(d[1], d[2]))
        a += 360 * _turns(near[0] - a)
        return (a, 0.0) if clamping["ways"] == "round" or abs(a) <= 60 else None
    a = math.degrees(math.acos(min(1.0, max(-1.0, d[2]))))
    if a < 1e-3:
        return 0.0, near[1]
    c = 90 - math.degrees(math.atan2(d[1], d[0]))
    return a, c + 360 * _turns(near[1] - c)


def place(clamping: dict[str, Any], p: np.ndarray, a: float, c: float) -> np.ndarray:
    return CENTRE + _rx(a) @ _rz(c) @ (clamping["turn"] @ np.asarray(p, dtype=float) + clamping["at"])


def settings(axes: int) -> list[str]:
    names = "xyzac"[:axes]
    out = [f"${group + k}={table[a]:g}" for k, a in enumerate(names) for group, table in ((100, STEPS), (110, RATES), (120, PULLS))]
    out += [f"${130 + k}={TRAVEL[a]:g}" for k, a in enumerate("xyz")]
    # the switches: z first and up, then x and y; the turning axes have none, they stand at their zero when the machine is switched on
    out += ["$32=0", "$31=0", "$23=3", "$44=4", "$45=3", *(["$46=0"] if axes > 3 else []), "$27=3", "$25=3000", "$24=300", "$30=24000", "$11=0.02", *(["$701=0"] if axes > 3 else [])]
    if axes == 5:
        out += [f"${640 + k}={v:g}" for k, v in enumerate((*CENTRE, 0, 0, 0, 0.5))]              # where A and C are, for M851
    return out


def program(axes: int, deep: float = 7.0) -> str:
    """The whole job. On five axes the places are those of the part itself: grblHAL (kinematics rtcp_ac) keeps the tip on it while the table turns."""
    held, jobs = clampings(axes), paths(axes == 5, deep)
    if axes == 3:
        # four pieces, each from its own side, with a little overlap: only as the groove is shallow does the shank stay clear of its walls
        for middle, way in ((0, RIGHT), (90, BACK), (180, LEFT), (270, FRONT)):
            low, high = max(0, middle - 46), min(360, middle + 46)
            jobs.append(groove(low, high, way))
            if middle == 0:
                jobs.append(groove(314, 360, way))
    else:
        jobs.append(groove())
    order = []
    for n, clamping in enumerate(held):
        mine = [j for j in jobs if not any(j is k for _, k in order) and all(angles(axes, clamping, w) is not None for w in (j["ways"][0] if j["ways"] else [j["along"]]))]
        first = {j["tool"]: k for k, j in reversed(list(enumerate(mine)))}
        # what one tool can do goes together, but nothing before the rough cut that makes room for it
        mine.sort(key=lambda j: (0 if "rough" in j["name"] else 1, first[j["tool"]] if n or axes != 5 else [FLAT, BALL, DRILL].index(j["tool"])))
        order += [(n, j) for j in mine]
    left = [j["name"] for j in jobs if not any(j is k for _, k in order)]
    if left:
        raise ValueError(f"no clamping reaches {', '.join(left)}")
    tip = axes == 5
    rows = [f"; The valve body on a machine of {axes} axes: {len(held)} clamping{'s' if len(held) > 1 else ''}. Made by embeddyn (millpaths.py).", *settings(axes), "$H", "G21 G90 G17 G94 G54"]
    zero = place(held[0], np.zeros(3), 0, 0) if tip else CENTRE
    rows.append("G10 L2 P1 " + " ".join(f"{a}{v:.3f}" for a, v in zip("XYZ", zero)) + ("" if axes == 3 else " A0" if axes == 4 else " A0 C0"))
    rows += ["M852"] if tip else []
    clamped, tool, turned = 0, 0, (0.0, 0.0)
    for n, job in order:
        clamping = held[n]
        if n != clamped or job["tool"] != tool:
            rows += ["M5", "G53 G0 Z-1"]
            if n != clamped:
                rows += [*([f"G0 A{0:.3f}"] if axes == 4 and turned[0] else []), f"M0 (clamping {n + 1})"]
                turned = (0.0, 0.0)
            if job["tool"] != tool:
                rows.append(f"M0 (tool {job['tool']})")
            clamped, tool = n, job["tool"]
            rows += [f"M3 S{SPEED}", "G4 P0.3"]
        rows.append(f"; {job['name']}")
        for line, ways in zip(job["lines"], job["ways"] or [None] * len(job["lines"])):
            ways = np.tile(np.array(job["along"], dtype=float), (len(line), 1)) if ways is None else ways
            turns, near = [], turned
            for w in ways:
                near = angles(axes, clamping, w, near)
                turns.append(near)
            turned = turns[-1]
            spots = np.array([place(clamping, p, *q) for p, q in zip(line, turns)])
            # above everything, turn the table, over the beginning, down
            rows.append("G53 G0 Z-1")
            if axes > 3:
                rows.append(f"G0 A{turns[0][0]:.3f}" + (f" C{turns[0][1]:.3f}" if tip else ""))
            rows.append(f"G53 G0 X{spots[0][0]:.3f} Y{spots[0][1]:.3f}")
            show = [line, *()] if tip else [spots - zero]
            word = lambda k: "X{:.3f} Y{:.3f} Z{:.3f}".format(*(show[0][k] + 0.0)) + (f" A{turns[k][0]:.3f}" if axes > 3 else "") + (f" C{turns[k][1]:.3f}" if tip else "")      # noqa: E731,B023
            rows += ["M851"] if tip else []
            above = line[0] + ways[0] * 4                                      # quick to 4 mm above it
            rows.append("G0 " + "X{:.3f} Y{:.3f} Z{:.3f}".format(*((above if tip else place(clamping, above, *turns[0]) - zero) + 0.0)))
            rows.append(f"G1 {word(0)} F1200")
            for k in range(1, len(line)):
                far = float(np.linalg.norm(line[k] - line[k - 1]))
                if far < 1e-4:
                    continue
                whole = math.sqrt(float(((spots[k] - spots[k - 1]) ** 2).sum()) + (turns[k][0] - turns[k - 1][0]) ** 2 + (turns[k][1] - turns[k - 1][1]) ** 2)
                down = float((line[k] - line[k - 1]) @ ways[k]) < -0.7 * far                      # straight in: slower
                rows.append(f"G1 {word(k)} F{min(job['feed'], 1200 if down else 1e9) * whole / far:.0f}")
            rows += ["M850"] if tip else []
    rows += ["M5", "G53 G0 Z-1", *(["G0 A0"] if axes == 4 else ["G0 A0 C0"] if tip else []), "M2", ""]
    return "\n".join(rows)


# what stands on the table and goes with it, seen from its joint with y up: the table's top, nothing, the platter
AROUND = {3: [[[-100, -12, -80], [100, 0, 80]]], 4: [], 5: [[[-32, -32, -32], [32, -20, 32]]]}


NOZZLE = [46.0, -34.0, 34.0]                                     # the mouth of the coolant's nozzle, from the joint of the spindle's link
POWER = 500                                                      # W of the spindle


def solid_row(axes: int, cell: float = 0.5, material: Any = None, coolant: dict[str, Any] | None = None) -> dict[str, Any]:
    """The work (works.py) of the machine: the part and its clampings, seen from the middle of the table with y up, as mechanisms have it."""
    lab = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])                  # x right, z up, y back  ->  x right, y up, z to the front
    return {"kind": "solid", "stock": STOCK, "cell": cell, "tools": [dict(t) for t in TOOLS], "wanted": [dict(w) for w in WANTED], "tolerance": 0.25, "need": 0.05, "rate": 2,
            "clampings": [{"name": c["name"], "turn": np.round(lab @ c["turn"], 9).tolist(), "at": np.round(lab @ c["at"], 6).tolist(), "hold": c["hold"]} for c in clampings(axes)], "around": AROUND[axes], "machine": CENTRE.tolist(),
            **({"material": material, "coolant": {"kind": "none", "at": NOZZLE, **(coolant or {})}, "power": POWER} if material else {})}


# -- without firmware --------------------------------------------------------------------------------------------------------------------
def moves(text: str) -> Iterator[dict[str, Any]]:
    """What a program made here does: {seconds, tip (machine), a, c, spin, tool, clamping, name}. Speeds are as asked for, without ramps."""
    at, offset, tip_on, spin, tool, clamping, name = np.array([0.0, 0, 0, 0, 0]), np.zeros(3), False, 0.0, 0, 1, ""
    letters = "XYZAC"
    feed = 1200.0
    for raw in text.splitlines():
        said = re.search(r"M0 \((clamping|tool) (\d+)\)", raw)
        if said:
            tool, clamping = (int(said[2]), clamping) if said[1] == "tool" else (tool, int(said[2]))
            yield {"seconds": 0.0, "tip": at[:3].copy(), "a": at[3], "c": at[4], "spin": spin, "tool": tool, "clamping": clamping, "name": name}
            continue
        if raw.startswith(";"):
            name = raw[2:]
        row = raw.split(";")[0].strip()
        if not row or row[0] == "$":
            continue
        words = {w[0]: float(w[1:]) for w in re.findall(r"[XYZACFSP]-?[\d.]+", row)}
        if row.startswith("G10"):
            offset = np.array([words[a] for a in "XYZ"])
        elif row in ("M850", "M851"):
            tip_on = row == "M851"
        elif row.startswith("M3"):
            spin = words["S"]
        elif row == "M5":
            spin = 0.0
        elif re.match(r"(G53 )?G[01]\b", row):
            feed = words.get("F", feed)
            own, there = row.startswith("G53"), at.copy()
            if tip_on:
                part = _rz(at[4]).T @ _rx(at[3]).T @ (at[:3] - offset)       # the turning axes cross where the part's zero is
                turns = [words.get("A", at[3]), words.get("C", at[4])]
                goal = np.array([words.get(a, part[k]) for k, a in enumerate("XYZ")])
                many = max(1, math.ceil(max(np.linalg.norm(goal - part), abs(turns[0] - at[3]) / 4, abs(turns[1] - at[4]) / 4) / 1.0))
                stops = [np.array([*(offset + _rx(a) @ _rz(c) @ (part + (goal - part) * f)), a, c]) for f in np.arange(1, many + 1) / many for a, c in [(at[3] + (turns[0] - at[3]) * f, at[4] + (turns[1] - at[4]) * f)]]
            else:
                for k, a in enumerate(letters):
                    if a in words:
                        there[k] = words[a] + (offset[k] if k < 3 and not own else 0)
                many = max(1, math.ceil(float(np.abs(there[3:] - at[3:]).max()) / 3))
                stops = [at + (there - at) * f for f in np.arange(1, many + 1) / many]
            for stop in stops:
                far = np.abs(stop - at)
                least = max(60 * far[k] / RATES["xyzac"[k]] for k in range(5))
                seconds = least if "G0" in row else max(least, 60 * float(np.linalg.norm(stop - at)) / feed)
                at = stop
                yield {"seconds": seconds, "tip": at[:3].copy(), "a": at[3], "c": at[4], "spin": spin, "tool": tool, "clamping": clamping, "name": name}


def run_dry(axes: int, text: str, cell: float = 0.5) -> dict[str, Any]:
    """The program without firmware or masses: {seconds, sums: removed, load, crash, left, gouge, crashes: {operation: mm}, solid}."""
    from .solidwork import TELLS, Solid
    solid, t, crashes = Solid(solid_row(axes, cell)), 0.0, {}
    lab = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])
    for m in moves(text):
        t += max(m["seconds"], 1e-3)
        back, was = (_rx(m["a"]) @ _rz(m["c"])).T, solid.sums[2]
        tip, up = back @ (m["tip"] - CENTRE), back @ np.array([0, 0, 1.0])
        solid.go(t, lab @ tip, lab @ up, [m["spin"], m["tool"], m["clamping"]])
        solid.go(t + 1e-4, lab @ tip, lab @ up, [m["spin"], m["tool"], m["clamping"]])        # it stands still there
        if solid.sums[2] > was:
            crashes[m["name"]] = round(crashes.get(m["name"], 0.0) + solid.sums[2] - was, 2)
    solid.measure()
    return {"seconds": t, **dict(zip((k for k, _ in TELLS), solid.sums)), "crashes": crashes, "solid": solid}
