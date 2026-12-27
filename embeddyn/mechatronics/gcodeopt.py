"""Makes the feeds and speeds of a milling program fit the material: a G-code optimizer.

It reads the program, cuts it out of the block of solidwork.py piece by piece, and so knows for each millimetre how much the tool takes and
how deep it is in. From that it sets the feed as high as the limits allow, for the material and the tool (cutheat.py):

* the chip of a tooth, as the tool makers advise, more where the cut is thin;
* the power of the spindle;
* how far the tool bends: less where it makes the wanted surface;
* the temperature at the cutting edge;
* how full the flutes get with loose chips (chips.py).

Where nothing is cut it goes as fast as the machine can. The way of the tool is not changed: lines are only divided where the feed changes.
Then both programs are cut out again, with the ramps of the machine, the heat and the coolant, to say what came of it.

Read are G0 to G3 (arcs in the xy plane), G4, G10 L2, G20/21, G53, G54, G90/91, M3, M5, M7 to M9, grblHAL's M851/M850 (the tool's tip is
kept on its way over the part while the table turns), its settings $11, $30, $110 to $124, and the stops ``M0 (tool 2)`` and ``M0 (clamping 2)``.
"""
from __future__ import annotations

import math
import re
from typing import Any, Callable

import numpy as np

from . import chips, cutheat
from .solidwork import TURNS, Solid

PIECE = 1.0                                                      # mm of a program that are looked at together
LETTERS = "XYZAC"
USUAL = {"rate": (6000.0, 6000.0, 5000.0, 9000.0, 18000.0), "pull": (600.0, 600.0, 500.0, 1200.0, 2400.0), "corner": 0.02, "spin": 24000.0}
LIMITS = {"rough": 0.10, "finish": 0.04, "power": 0.8, "edge": 0.9, "thin": 0.15, "flute": 0.6}        # mm of bending, share of the spindle, of the melting point, of the advised chip below which it rubs, share of the flutes
LAB = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])                 # x right, y back, z up -> x right, y up, z to the front


class NotRead(ValueError):
    """The program has something that would be misunderstood."""


def _rx(a: float) -> np.ndarray:
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _rz(a: float) -> np.ndarray:
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def read(text: str, row: dict[str, Any], centre: Any = None) -> dict[str, Any]:
    """{lines, pieces, rate, pull, corner, spin}: a piece is a dict {line, to: x y z a c of the machine, part: from 0 to 1 how far on its line,
    fast, feed mm/min, far: mm on the part, whole: what the feed counts, spin, tool, clamping, cool, wait: s, name, arc}.

    ``centre``: the machine's place of the table's joint. Without it the program's zero is that of the part in its first clamping."""
    first = row["clampings"][0]
    own_zero = re.search(r"^\s*G10\s*L2\b", text, re.M) is not None
    if centre is None:
        if own_zero:
            raise NotRead("The program sets its own zero with G10: say where the table is on the machine")
        centre = -LAB.T @ np.array(first["at"])
    centre = np.array(centre, dtype=float)
    lines, pieces = text.splitlines(), []
    at, offset = np.zeros(5), np.zeros(3)
    if not own_zero:
        at[2] = 100.0
    start = at.copy()
    motion, feed, spin, tool, clamping, cool, tip_on, scale, absolute, name = 0, 600.0, 0.0, 1 if not re.search(r"M0 \(tool", text) else 0, 1, 0.0, False, 1.0, True, ""
    machine = {"rate": list(USUAL["rate"]), "pull": list(USUAL["pull"]), "corner": USUAL["corner"], "spin": USUAL["spin"]}

    def add(n: int, **more: Any) -> None:
        pieces.append({"line": n, "to": at.copy(), "part": 1.0, "fast": False, "feed": feed, "far": 0.0, "whole": 0.0, "spin": spin, "tool": tool, "clamping": clamping, "cool": cool, "wait": 0.0, "name": name, "arc": False, **more})

    def on_part(m: np.ndarray) -> np.ndarray:
        return _rz(m[4]).T @ _rx(m[3]).T @ (m[:3] - centre)
    for n, raw in enumerate(lines):
        said = re.search(r"\bM0*0?\s*\((clamping|tool)\s+(\d+)\)", raw)
        if said:
            tool, clamping = (int(said[2]), clamping) if said[1] == "tool" else (tool, int(said[2]))
            add(n, wait=0.75)
            continue
        if raw.lstrip().startswith((";", "(")):
            name = raw.strip().strip(";() ")
        row_ = re.sub(r"\([^)]*\)", "", raw.split(";")[0]).strip().upper()
        setting = re.match(r"\$(\d+)=([-\d.]+)$", row_)
        if setting:
            key, value = int(setting[1]), float(setting[2])
            if 110 <= key <= 114:
                machine["rate"][key - 110] = value
            elif 120 <= key <= 124:
                machine["pull"][key - 120] = value
            elif key in (11, 30):
                machine["corner" if key == 11 else "spin"] = value
            continue
        if not row_ or row_[0] in "$%":
            continue
        row_ = re.sub(r"^N\d+\s*", "", row_)
        words = [(w, float(v)) for w, v in re.findall(r"([A-Z])\s*([-+]?\d*\.?\d+)", row_)]
        codes = [round(v, 1) for w, v in words if w == "G"]
        value = {w: v for w, v in words if w not in "GM"}
        for m in (int(v) for w, v in words if w == "M"):
            if m in (3, 4):
                spin = value.get("S", spin)
            elif m == 5:
                spin = 0.0
            elif m in (7, 8):
                cool = 1.0
            elif m == 9:
                cool = 0.0
            elif m in (850, 851):
                tip_on = m == 851
            elif m == 6:
                tool = int(value.get("T", tool))
                add(n, wait=0.75)
            elif m in (98, 99):
                raise NotRead(f"line {n + 1}: subprograms are not read")
        for g in codes:
            if g in (0, 1, 2, 3):
                motion = int(g)
            elif g in (20, 21):
                scale = 25.4 if g == 20 else 1.0
            elif g in (90, 91):
                absolute = g == 90
            elif g in (18, 19, 41, 42, 43.1, 73, 76, 81, 82, 83, 84, 85, 89, 93, 95) or 55 <= g <= 59.3 or g == 92:
                raise NotRead(f"line {n + 1}: G{g:g} is not read. Write the program without it")
        if "F" in value:
            feed = value["F"] * scale
        if 4 in codes:
            add(n, wait=value.get("P", 0.0))
            continue
        if 10 in codes:
            offset = np.array([value.get(a, 0.0) * scale for a in "XYZ"])
            continue
        if not any(a in value for a in LETTERS):
            continue
        own, there = 53 in codes, at.copy()
        zero = np.zeros(3) if own else offset
        if own and not own_zero:                                     # the machine's zero is not known: far above
            if "Z" in value:
                there[2] = max(at[2], 100.0)
        elif not tip_on:
            for k, a in enumerate(LETTERS):
                if a in value:
                    turned = k > 2
                    there[k] = (value[a] * (1 if turned else scale) + (0 if turned else zero[k])) if absolute else at[k] + value[a] * (1 if turned else scale)
        stops: list[np.ndarray] = []
        if tip_on:
            part, turns = on_part(at) + centre - offset, [value.get("A", at[3]), value.get("C", at[4])]
            goal = np.array([value.get(a, part[k]) for k, a in enumerate("XYZ")])
            many = max(1, math.ceil(max(float(np.linalg.norm(goal - part)) / PIECE, abs(turns[0] - at[3]) / 4, abs(turns[1] - at[4]) / 4)))
            for f in np.arange(1, many + 1) / many:
                a, c = at[3] + (turns[0] - at[3]) * f, at[4] + (turns[1] - at[4]) * f
                stops.append(np.array([*(centre + _rx(a) @ _rz(c) @ (part + (goal - part) * f + offset - centre)), a, c]))
        elif motion in (2, 3) and not own:
            middle = at[:2] + np.array([value.get("I", 0.0), value.get("J", 0.0)]) * scale
            if "R" in value:
                r, chord = value["R"] * scale, there[:2] - at[:2]
                half = float(np.linalg.norm(chord)) / 2
                if half < 1e-9 or abs(r) < half - 1e-3:
                    raise NotRead(f"line {n + 1}: its radius does not reach")
                side = math.sqrt(max(0.0, r * r - half * half)) * (1 if (motion == 3) == (r > 0) else -1)
                middle = at[:2] + chord / 2 + side * np.array([-chord[1], chord[0]]) / (2 * half)
            r = float(np.linalg.norm(at[:2] - middle))
            begin, end = (math.atan2(q[1] - middle[1], q[0] - middle[0]) for q in (at, there))
            sweep = (end - begin) % (2 * math.pi) if motion == 3 else -((begin - end) % (2 * math.pi))
            if abs(sweep) < 1e-9:
                sweep = 2 * math.pi if motion == 3 else -2 * math.pi
            many = max(4, math.ceil(abs(sweep) * r / PIECE))
            for f in np.arange(1, many + 1) / many:
                spot = at + (there - at) * f
                spot[:2] = middle + r * np.array([math.cos(begin + sweep * f), math.sin(begin + sweep * f)])
                stops.append(spot)
        else:
            many = max(1, math.ceil(max(float(np.linalg.norm(there[:3] - at[:3])) / PIECE if motion else 1, float(np.abs(there[3:] - at[3:]).max()) / 3)))
            stops = [at + (there - at) * f for f in np.arange(1, many + 1) / many]
        for k, stop in enumerate(stops):
            far, whole = float(np.linalg.norm(on_part(stop) - on_part(at))), float(np.linalg.norm(stop - at))
            if whole < 1e-9:
                continue
            at = stop
            add(n, part=(k + 1) / len(stops), fast=motion == 0, far=far, whole=whole, arc=motion in (2, 3))
    return {"lines": lines, "pieces": pieces, "start": start, "centre": centre, **machine}


def look(job: dict[str, Any], row: dict[str, Any], said: Callable[[float], None] | None = None) -> dict[str, float]:
    """Cuts the job out of the block and writes to each piece what it takes: ``removed`` mm3, ``deep`` mm, ``finish``, ``down``."""
    solid = Solid({**row, "material": None})
    solid.looks, before = True, None
    for n, q in enumerate(job["pieces"]):
        p, d, clamping = *_seen(solid, job, q), q["clamping"] - 1
        q.update(removed=0.0, deep=0.0, finish=False, down=False)
        key = (q["tool"], clamping)
        if before is not None and before[0] == key and q["tool"] and q["whole"] > 0:
            way = p - before[1]
            far = max(float(np.linalg.norm(way)), float(np.linalg.norm(way + row["tools"][q["tool"] - 1]["long"] * (d - before[2]))))
            solid.where = [np.zeros(3), 0.0, math.inf, -math.inf, False]
            q["removed"] = solid.sweep(before[1], before[2], p, d, q["tool"] - 1, clamping, max(q["spin"], 0.0), far)
            if q["removed"] > 0.02 * solid.p ** 3:
                q.update(deep=min(max(solid.p, solid.where[3] - solid.where[2] + solid.p), row["tools"][q["tool"] - 1]["long"]), finish=solid.where[4], down=float(way @ d) < -0.7 * float(np.linalg.norm(way)))
        before = (key, p, d)
        if said and n % 500 == 0:
            said(n / len(job["pieces"]))
    solid.measure()
    return dict(zip(("removed", "load", "crash", "left", "gouge"), solid.sums))


def _seen(solid: Solid, job: dict[str, Any], q: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    back = (_rx(q["to"][3]) @ _rz(q["to"][4])).T
    return solid.seen(LAB @ back @ (q["to"][:3] - job["centre"]), LAB @ back @ np.array([0, 0, 1.0]), min(max(q["clamping"] - 1, 0), len(solid.turned) - 1))


def times(job: dict[str, Any], feeds: list[float] | None = None) -> np.ndarray:
    """Seconds of each piece with the ramps of the machine: at most its rates and pulls, corners as grblHAL takes them ($11)."""
    pieces, n = job["pieces"], len(job["pieces"])
    rate, pull = np.array(job["rate"]) / 60, np.array(job["pull"])
    top, force, corner = np.zeros(n), np.ones(n), np.zeros(n + 1)
    at, before = job["start"], None
    for k, q in enumerate(pieces):
        step = q["to"] - at
        at = q["to"]
        if q["whole"] < 1e-9:
            before = None
            continue
        way = np.abs(step) / q["whole"]
        with np.errstate(divide="ignore"):
            top[k], force[k] = float((rate / way).min()), float((pull / way).min())
        if not q["fast"]:
            top[k] = min(top[k], (feeds[k] if feeds is not None else q["feed"]) / 60)
        unit = step / q["whole"]
        if before is not None:
            cosine = -float(unit @ before)
            if cosine < -0.999999:
                corner[k] = 1e9
            elif cosine < 0.999999:
                s = math.sqrt((1 - cosine) / 2)
                corner[k] = math.sqrt(force[k] * job["corner"] * s / max(1 - s, 1e-9))
        before = unit
    whole = np.array([q["whole"] for q in pieces])
    # the speed at the beginning of each piece: not above both, and to be braked from and got up to
    v = np.zeros(n + 1)
    for k in range(1, n):
        v[k] = min(corner[k], top[k], top[k - 1])
    for k in range(n - 1, -1, -1):
        v[k] = min(v[k], math.sqrt(v[k + 1] ** 2 + 2 * force[k] * whole[k]))
    for k in range(n):
        v[k + 1] = min(v[k + 1], math.sqrt(v[k] ** 2 + 2 * force[k] * whole[k]))
    out = np.array([q["wait"] for q in pieces], dtype=float)
    for k in range(n):
        if whole[k] < 1e-9 or top[k] <= 0:
            continue
        peak = min(top[k], math.sqrt((v[k] ** 2 + v[k + 1] ** 2) / 2 + force[k] * whole[k]))
        ramps = max(0.0, (2 * peak ** 2 - v[k] ** 2 - v[k + 1] ** 2) / (2 * force[k]))
        out[k] = (2 * peak - v[k] - v[k + 1]) / force[k] + max(0.0, whole[k] - ramps) / peak
    return out


def spins(row: dict[str, Any], most: float, coolant: str) -> list[float]:
    """rpm of each tool: what the material bears with carbide, a quarter less without coolant (not for plastics, which are cut dry)."""
    material = cutheat.MATERIALS[row["material"]]
    speed = material["speed"] * (1.0 if coolant in ("emulsion", "oil", "mist") or row["material"] in ("pom", "brass") else 0.75)
    return [float(round(max(1.2 * TURNS, min(most, speed * 1000 / math.pi / t["across"])), -1)) for t in row["tools"]]


def choose(job: dict[str, Any], row: dict[str, Any], spin: list[float], limits: dict[str, float]) -> tuple[list[float], list[dict[str, Any]]]:
    """The feed (mm/min of the tip on the part) for each piece, and what cannot be kept: [{line, name, what, value, limit}]."""
    material, pieces = cutheat.MATERIALS[row["material"]], job["pieces"]
    n = len(pieces)
    feeds, wrong, reason = [0.0] * n, {}, [""] * n
    cross = [q["removed"] / q["far"] if q["far"] > 1e-6 else 0.0 for q in pieces]
    for k, q in enumerate(pieces):
        if not q["whole"] or q["fast"]:
            continue
        beside = [j for j in (k - 1, k, k + 1) if 0 <= j < n and pieces[j]["far"] > 1e-6 and pieces[j]["tool"] == q["tool"] and pieces[j]["clamping"] == q["clamping"]]
        area, deep = max((cross[j] for j in beside), default=0.0), max((pieces[j]["deep"] for j in beside), default=0.0)
        most = 60 * max(1.0, min(job["rate"][:3]) / 60)
        if area < 0.005 or not q["tool"]:                          # it cuts nothing, nor just before or after
            feeds[k] = most
            continue
        tool, s = row["tools"][q["tool"] - 1], spin[q["tool"] - 1]
        advised = material["chip"] * tool["across"]                   # mm a tooth, with the tool half in the material: a mean chip of 2/pi of it
        finish, down = any(pieces[j]["finish"] for j in beside), any(pieces[j]["down"] for j in beside)
        bends = limits["finish" if finish else "rough"]

        def bad(feed: float) -> str:
            c = cutheat.cut_of(material, tool, area * feed / 60, feed / 60, deep, s, down)
            for what, value, limit in (("chip", c["chip"], advised * (0.5 if down else 2 / math.pi)), ("tooth", c["tooth"], 3 * advised), ("power", c["power"], limits["power"] * row["power"]), ("bend", c["bend"], bends),
                                       ("edge", c["edge"], limits["edge"] * material["melts"]), ("flute", chips.flutes(row["material"], tool, area * feed / 60, deep, s, down), limits["flute"])):
                if value > limit:
                    bad.last = (what, value, limit)                          # type: ignore[attr-defined]
                    return what
            return ""
        low = limits["thin"] * advised * s * (tool.get("teeth") or 2)
        if bad(low):
            what, value, limit = bad.last                                  # type: ignore[attr-defined]
            seen = wrong.get((q["name"], what))
            if seen is None or value > seen["value"]:
                wrong[q["name"], what] = {"line": q["line"] + 1, "name": q["name"], "what": what, "value": value, "limit": limit}
            feeds[k], reason[k] = low, what
            continue
        high = most
        reason[k] = bad(high)
        if reason[k]:
            for _ in range(14):
                middle = math.sqrt(low * high)
                now = bad(middle)
                if now:
                    high, reason[k] = middle, now
                else:
                    low = middle
        feeds[k] = low if reason[k] else high
    job["reason"] = reason
    return feeds, sorted(wrong.values(), key=lambda w: -w["value"] / w["limit"])


def write(job: dict[str, Any], feeds: list[float], spin: list[float], coolant: str) -> str:
    """The program with these feeds: lines are divided where the feed changes by more than an eighth."""
    lines, by = job["lines"], {}
    for k, q in enumerate(job["pieces"]):
        if q["whole"] and not q["fast"]:
            by.setdefault(q["line"], []).append(k)
    out, tool, cooled = [], None, False
    wet = coolant != "none"
    tools = {q["line"]: q["tool"] for q in job["pieces"]}
    now, last = 1, max(tools, default=0)
    for n, raw in enumerate(lines):
        now = tools.get(n, now)
        row = raw.split(";")[0].strip().upper()
        if re.search(r"\bM0*[34]\b", row):                             # the tool that runs from here on
            tool = next((tools[m] for m in range(n, last + 1) if m in tools), now)
            raw = re.sub(r"\bS\s*[\d.]+", f"S{spin[max(tool, 1) - 1]:.0f}", raw) if "S" in row else f"{raw} S{spin[max(tool, 1) - 1]:.0f}"
            out.append(raw)
            if wet:
                out.append("M8")
                cooled = True
            continue
        if re.fullmatch(r"(M0*[789]\s*)+", row):                       # it was told already where the spindle was
            continue
        if re.match(r"M0*5\b", row) and cooled:
            out.append("M9")
            cooled = False
        if n not in by:
            out.append(raw)
            continue
        pieces = by[n]
        groups: list[list[int]] = []
        for k in pieces:
            if groups and not job["pieces"][k]["arc"] and not 8 / 9 < feeds[k] / feeds[groups[-1][0]] < 9 / 8:
                groups.append([k])
            elif groups:
                groups[-1].append(k)
            else:
                groups.append([k])
        while len(groups) > 1:                                       # a millimetre is not worth a line: with its slower neighbour
            small = next((g for g in range(len(groups)) if sum(job["pieces"][k]["far"] for k in groups[g]) < 1.5), None)
            if small is None:
                break
            other = small - 1 if small == len(groups) - 1 or (small > 0 and min(feeds[k] for k in groups[small - 1]) < min(feeds[k] for k in groups[small + 1])) else small + 1
            a, b = sorted((small, other))
            groups[a:b + 1] = [groups[a] + groups[b]]
        start = {a: None for a in LETTERS}
        ends = {w: float(v) for w, v in re.findall(r"([XYZAC])\s*([-+]?\d*\.?\d+)", row)}
        bare = re.sub(r"\s*\bF\s*[\d.]+", "", raw.split(";")[0]).rstrip()
        if len(groups) > 1:
            start = job["words"][n]
        for g, group in enumerate(groups):
            tip = min(feeds[k] for k in group)
            whole, far = sum(job["pieces"][k]["whole"] for k in group), sum(job["pieces"][k]["far"] for k in group)
            feed = tip * (whole / far if far > 1e-6 else 1.0)               # the feed counts the way of all axes
            share = job["pieces"][group[-1]]["part"]
            if g == len(groups) - 1 or any(start[a] is None for a in ends):
                text = bare
            else:
                text = re.match(r"\s*((G\s*[\d.]+\s*)*)", bare)[1].strip() + "".join(f" {a}{start[a] + (ends[a] - start[a]) * share + 0.0:.3f}" for a in LETTERS if a in ends)
            out.append(f"{text} F{max(1, feed):.0f}".strip())
            if g < len(groups) - 1 and any(start[a] is None for a in ends):
                out[-1] = f"{bare} F{max(1, min(feeds[k] for k in pieces)):.0f}"
                break
    return "\n".join(out) + ("\n" if out and out[-1] else "")


def _words(job: dict[str, Any]) -> list[dict[str, float | None]]:
    """What X, Y, Z, A and C said before each line, None where a line in between makes that unsure (another zero, relative places)."""
    said: dict[str, float | None] = {a: None for a in LETTERS}
    out, relative = [], False
    for raw in job["lines"]:
        out.append(dict(said))
        row = re.sub(r"\([^)]*\)", "", raw.split(";")[0]).upper()
        relative = (relative or "G91" in row) and "G90" not in row
        if re.search(r"G53|G10|M85[01]|G91", row) or relative:
            said = {a: (said[a] if a in "AC" and not relative else None) for a in LETTERS}
            for w, v in re.findall(r"([AC])\s*([-+]?\d*\.?\d+)", row):
                said[w] = float(v)
            continue
        for w, v in re.findall(r"([XYZAC])\s*([-+]?\d*\.?\d+)", row):
            said[w] = float(v)
    return out


def play(job: dict[str, Any], row: dict[str, Any], seconds: np.ndarray, said: Callable[[float], None] | None = None) -> dict[str, Any]:
    """The program with its heat and coolant: the greatest of each, and how it went, {t, ...} in some 400 places."""
    solid, t = Solid(row), 0.0
    heat, nozzle = solid.heat, np.array(row["coolant"]["at"], dtype=float) - np.array(row.get("tip") or [0, -90, 0], dtype=float)
    most = {k: 0.0 for k in ("load", *(k for k, _ in (*cutheat.TELLS, *chips.TELLS)))}
    track: list[list[float]] = []
    total, every = float(seconds.sum()), max(float(seconds.sum()) / 400, 1e-3)
    peak = dict(most)
    worn: dict[str, float] = {}
    for k, q in enumerate(job["pieces"]):
        spent = max(float(seconds[k]), 1e-4)
        t += spent
        round_ = _rx(q["to"][3]) @ _rz(q["to"][4])
        back = round_.T
        tip, up = LAB @ back @ (q["to"][:3] - job["centre"]), LAB @ back @ np.array([0, 0, 1.0])
        table = LAB @ round_ @ LAB.T
        solid.name = q["name"]
        solid.go(t, tip, up, [q["spin"], q["tool"], q["clamping"], q["cool"]], (table, np.zeros(3)), tip + table.T @ nozzle)
        now = dict(zip(("load", *(name for name, _ in (*cutheat.TELLS, *chips.TELLS))), [heat.now.get("power", 0.0), *heat.tells(), *solid.chips.tells()]))
        for key in peak:
            peak[key], most[key] = max(peak[key], now[key]), max(most[key], now[key])
        worn[q["name"]] = worn.get(q["name"], 0.0) + spent
        if t >= len(track) * every:
            track.append([round(t, 3), *(round(peak[key], 4) for key in peak)])
            peak = {key: 0.0 for key in peak}
        if said and k % 200 == 0:
            said(t / total)
    solid.measure()
    b = heat.books
    return {"seconds": t, "most": most, **dict(zip(("removed", "_", "crash", "left", "gouge"), solid.sums)), "joule": {k: round(v, 1) for k, v in b.items()}, "wear": {row["tools"][n]["name"]: round(v, 3) for n, v in heat.wear.items()},
            "clogs": solid.chips.report(), "chips": {k: round(v, 1) for k, v in solid.chips.places().items()}, "track": {"names": ["t", *most], "rows": track}, "operations": worn, "solid": solid}


def optimize(text: str, row: dict[str, Any], centre: Any = None, limits: dict[str, float] | None = None, said: Callable[[str, float], None] | None = None, verify: bool = True) -> dict[str, Any]:
    """{text, before, after, wrong, spin}. ``row``: the block, written out, with its material (works.py)."""
    if not row.get("material"):
        raise ValueError("say first which material the block is of")
    limits = {**LIMITS, **{k: v for k, v in (limits or {}).items() if v is not None}}
    tell = said or (lambda what, share: None)
    job = read(text, row, centre)
    if not any(q["whole"] and not q["fast"] for q in job["pieces"]):
        raise NotRead("The program has no cutting move (G1, G2, G3)")
    job["words"] = _words(job)
    kind = row["coolant"]["kind"]
    found = look(job, row, lambda s: tell("what each millimetre cuts", s))
    spin = spins(row, job["spin"], kind)
    feeds, wrong = choose(job, row, spin, limits)
    made = write(job, feeds, spin, kind)
    out: dict[str, Any] = {"text": made, "wrong": wrong, "spin": spin, "geometry": found, "reasons": _why(job, feeds)}
    new = read(made, row, centre)
    out["before"], out["after"] = {"seconds": float(times(job).sum())}, {"seconds": float(times(new).sum())}
    out["lines"] = [len(job["lines"]), len(new["lines"])]
    if verify:
        out["before"] = play(job, row, times(job), lambda s: tell("the program as it was", s))
        out["after"] = play(new, row, times(new), lambda s: tell("the new program", s))
    return out


def _why(job: dict[str, Any], feeds: list[float]) -> dict[str, float]:
    """Seconds, without ramps, that each limit holds the feed down."""
    out: dict[str, float] = {}
    for q, f, why in zip(job["pieces"], feeds, job["reason"]):
        if q["far"] and not q["fast"]:
            out[why or "machine"] = out.get(why or "machine", 0.0) + 60 * q["far"] / max(f, 1)
    return {k: round(v, 2) for k, v in sorted(out.items(), key=lambda p: -p[1])}
