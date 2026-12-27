"""What moves in the CAD of a machine: its links, its joints and how far they go, found from the shapes and the names of its bodies.

:func:`understood` takes the bodies of an assembly (openmachines.parts) and gives a draft that a person can correct::

    {"turn": the CAD's axes to x, y up, z to the front; "zero": the middle of the machine on its floor, in those axes, mm,
     "links": [{"name", "parent", "joint": fixed | slide | hinge, "axis", "at", "low", "high", "why", "mass", …}],
     "of": the link of every body ("" leaves it out), "devices": [{"kind", "name", "link", "at", "size"}], "notes": [what a person should look at]}

How it goes about it:

1. **Which way is up and where the front is**: parts called top, bottom, feet, front, back.
2. **Guides**: long thin bodies called rail, shaft, guide …, with a carriage or a linear bearing on them. Parallel guides whose
   carriages stand abreast are one joint.
3. **What touches what**, on a grid: with the guides cut from their carriages, from a guide along what touches one comes either to the
   carriage of another joint (it is carried by that one) or to the guide of another (both stand on the same thing).
4. **Every body goes to a link**: an assembly that holds guides or carriages of one link only is that link; the rest goes to the link that is
   nearest along what touches. Belts, cables and drag chains bridge the joints, so nothing is followed along them.
5. **Doors and lids**: two hinges or more on one line, and the plate they carry.
6. **How far it goes**: until the carriage is at the end of its guide or something of the link meets what does not move with it.
"""
from __future__ import annotations

import heapq
import math
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Sequence

import numpy as np

Body = tuple[str, np.ndarray, np.ndarray, tuple[float, ...]]         # openmachines.parts

_I = re.IGNORECASE
CARRIAGE = re.compile(r"carriage|linear.{0,3}(ball.{0,3})?bearing|bearing.?block|slide.?block|runner|\bMGN\d+[HC]|\b(MGN|HG|EG)\w*\W?(cart|block)\b|\b[HQE]G?[HW]H?\d+C|\bLML?\d+\w*UU|\bSCE?S?\d+\w*UU|\bSBR\d+\w*UU|bushing", _I)
GUIDE = re.compile(r"\brail|linear.?(guide|shaft|rod)|guide.?(rail|rod|shaft)|\bshaft|smooth.?rod|\brods?\b|\b(MGN|HGR|EGR|SBR|LFS) ?\d+|welle|schiene|f[uü]hrung", _I)
NOT_GUIDE = re.compile(r"screw|threaded|leadscrew|spindle|coupl|clamp|mount|holder|support|bracket|cover|spacer|adapter|adaptor", _I)
FIXING = re.compile(r"\b(DIN|ISO)[ _]?\d|washer|\b(hex|lock|t|m\d+|heat.?set|threaded)[ -]?(nut|insert)|\bnuts?\b(?! ?block)|heat.?set|\bscrews?\b|\bbolts?\b|\b[BSF]HCS\b|\bfasteners?\b|\brivets?\b|\bM\d(\.\d)?x\d+", _I)
LOOSE = re.compile(r"cable.?(chain|carrier)|drag.?chain|e.?chain|energy.?chain|igus|\bcables?\b(?!.*(clip|guide|holder|cover|organi|mount|tie))|\bhose|\bwires?\b|\bwiring|filament.?(path|tube|guide path)|bowden|\bbeam\b(?!.*(extrusion|profile))", _I)
BELT = re.compile(r"\bbelts?\b(?!.*(attach|clamp|holder|mount|tension|clip))|\bGT2\b.*belt|riemen", _I)
SCREW = re.compile(r"lead.?screw|ball.?screw|trapezoid|\bT8\b(?!.*(nut|block))|\bTR\d+x\d|\bSFU\d+", _I)
PLATE = re.compile(r"panel|door|window|lid\b|hood|cover|tophat|top.?hat|enclosure|acrylic|plexi|glass|skirt|shell", _I)
DOOR = re.compile(r"door|window|lid\b|hood|hatch|flap", _I)
HINGE = re.compile(r"hinge|scharnier", _I)
STRUT = re.compile(r"piston|gas.?(spring|strut)|damper", _I)

# what the electronics and the drives of a machine are called; the first that fits
DEVICES: list[tuple[str, str]] = [
    ("driver", r"motor.?driver|stepper.?driver|\bDM\d{3}|\bTB6600|\bTMC\d{4}"), ("supply", r"power.?supply|\bPSU\b|\b[LRHUD][RS]S?P?-\d+|meanwell|mean.?well"),
    ("laser_supply", r"laser.?(power|psu|supply)|\bMYJG"), ("tube", r"laser.?tube|CO2.?(40|50|60|80)"), ("spindle", r"\bspindle(?!.*(mount|block))|router.?motor|\bAMB ?\d{3,4}(?!\d)|\bkress\b"),
    ("computer", r"raspberry|\bpi ?[2345]\b|orange.?pi|jetson|\b(m|mini.?|micro.?)?(ATX|ITX)\b"), ("display", r"display|\bLCD\b|touch.?screen"),
    ("board", r"controller|main.?board|mother.?board|\bSKR\b|\bBTT\b|octopus|spider|duet|\brambo|ramps|nucleo|arduino|grbl|\bPCBA?\b"),
    ("fan", r"\bfans?\b|blower"), ("heater", r"heater(?!.?block)|heat.?bed|silicone.?(bed|heat)"), ("sensor", r"thermistor|\bPT100"),
    ("switch", r"end.?stop|limit.?switch|micro.?switch|inductive|proximity|\bLJ\d+A|\bPS-3150|(window|door|run.?out).?sens"), ("stop", r"emergency|e.?stop\b"),
    ("motor", r"stepper|step.?motor|\bnema.?\d+|\b(14|17|23|24)HS\d+|servo.?motor|\bLDO-\d+|\bmotors?\b|\bi?H?SV\d{2}T?\b"),
    ("nozzle", r"^(?!.*(coolant|\bair\b|mist|spray)).*nozzle(?!.?led)"), ("hotend", r"hot.?end(?!.*mount)|\bE3D\b|^\W*V6\b|\brevo\b|dragon(fly)?\b|rapido"), ("lens", r"laser.?head|focus.?lens"), ("mains", r"\bIEC\b|mains|power.?(inlet|socket|switch)|\bC14\b"),
]
_HOLDS = re.compile(r"mount|holder|bracket|cover|clip|spacer|plate|panel|feet|foot\b|adapter|adaptor|screw\b|leadscrew nut|pulley|support|\bduct|guide|faceplate|housing(?!.*fan)|pocket|attach|organizer|belt|magnet|\bLEDs?\b|3D.?print|_x\d", _I)
_DEVICES = [(kind, re.compile(rule, _I)) for kind, rule in DEVICES]
DENSITY = [(r"alumin|\balu\b|extrusion|profile|MIC6", 2.7e-6), (r"steel|rail|shaft|rod|bearing|screw|carriage|stepper|motor|nema|\bMGN", 7.8e-6), (r"acryl|glass|print|_x\d|panel|abs\b|pla\b|petg", 1.2e-6)]
STEPS = {(1, 0, 0): "x", (0, 1, 0): "y", (0, 0, 1): "z"}


def _tail(name: str, count: int = 2) -> str:
    return "/".join(name.split("/")[-count:])


class Shape:
    """One body: its name, its box, a guess of its volume and points all over its surface."""
    __slots__ = ("name", "low", "high", "volume", "cells")

    def __init__(self, name: str, corners: np.ndarray, faces: np.ndarray) -> None:
        self.name, self.low, self.high = name.replace("\n", ""), corners.min(axis=0), corners.max(axis=0)
        a, b, c = (corners[faces[:, k]] - self.low for k in range(3))
        closed = abs(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum())) / 6
        self.volume = min(closed, 0.8 * float(np.prod(np.maximum(self.size, 0.2))))         # a body with holes in its skin tells too much
        self.cells: np.ndarray | None = None

    @property
    def size(self) -> np.ndarray:
        return self.high - self.low

    @property
    def middle(self) -> np.ndarray:
        return (self.high + self.low) / 2


def _spread(corners: np.ndarray, faces: np.ndarray, step: float) -> np.ndarray:
    """Points on the triangles, no further apart than ``step``."""
    three = corners[faces]
    sides = np.linalg.norm(np.roll(three, -1, axis=1) - three, axis=2)
    first = sides.argmax(axis=1)                                     # along the longest side, and across it
    rows = np.arange(len(faces))
    a, b, c = (three[rows, (first + k) % 3] for k in range(3))
    long = sides[rows, first]
    tall = np.linalg.norm(np.cross(b - a, c - a), axis=1) / np.maximum(long, 1e-9)
    n, m = (2 ** np.ceil(np.log2(np.clip(np.ceil(v / step), 1, 1024))).astype(int) for v in (long, tall))     # few sizes: each is done in one go
    out = [corners]
    for u, v in np.unique(np.stack([n, m], 1), axis=0):
        if u == v == 1:
            continue
        some = np.flatnonzero((n == u) & (m == v))
        i, j = np.meshgrid(np.arange(u + 1) / u, np.arange(v + 1) / v, indexing="ij")
        along, over = (i * (1 - j)).reshape(1, -1, 1), j.reshape(1, -1, 1)
        for part in np.array_split(some, max(1, len(some) * i.size // 1_000_000)):
            out.append((a[part, None] + (b - a)[part, None] * along + (c - a)[part, None] * over).reshape(-1, 3))
    return np.concatenate(out)


class Grid:
    """Which bodies are in which cell of space, and so what touches what."""

    def __init__(self, bodies: Sequence[Body], shapes: list[Shape], use: Sequence[int], step: float) -> None:
        self.step, self.shapes = step, shapes
        self.zero = np.min([shapes[k].low for k in use], axis=0) - 4 * step
        self.wide = np.ceil((np.max([shapes[k].high for k in use], axis=0) - self.zero) / step).astype(np.int64) + 8
        for k in use:
            _, corners, faces, _ = bodies[k]
            if shapes[k].size.max() < 2 * step:                      # a resistor on a board
                shapes[k].cells = np.unique(self.number(np.floor((corners - self.zero) / step).astype(np.int64)))
                continue
            cells = np.floor((_spread(corners, faces, step) - self.zero) / step).astype(np.int64)
            shapes[k].cells = np.unique(self.number(cells))

    def number(self, cells: np.ndarray) -> np.ndarray:
        return (cells[:, 0] * self.wide[1] + cells[:, 1]) * self.wide[2] + cells[:, 2]

    def moved(self, cells: np.ndarray, axis: int, steps: int) -> np.ndarray:
        return cells + steps * int([self.wide[1] * self.wide[2], self.wide[2], 1][axis])

    def touching(self, use: Sequence[int]) -> dict[int, dict[int, int]]:
        """{body: {body: in how many cells they meet}}, neighbouring cells counted."""
        cells = np.concatenate([self.shapes[k].cells for k in use])
        owner = np.concatenate([np.full(len(self.shapes[k].cells), k) for k in use])
        order = np.argsort(cells, kind="stable")
        cells, owner = cells[order], owner[order]
        many = int(owner.max()) + 1
        found: Counter[int] = Counter()
        for shift in (0, *(int(v) for v in ([self.wide[1] * self.wide[2], self.wide[2], 1]))):
            first, last = np.searchsorted(cells, cells + shift, "left"), np.searchsorted(cells, cells + shift, "right")
            for k in range(int((last - first).max())):
                here = np.flatnonzero(first + k < last)
                a, b = owner[here], owner[first[here] + k]
                here = a != b
                pair, count = np.unique(np.minimum(a[here], b[here]) * many + np.maximum(a[here], b[here]), return_counts=True)
                found.update(dict(zip(pair.tolist(), count.tolist())))
        out: dict[int, dict[int, int]] = defaultdict(dict)
        for pair, count in found.items():
            a, b = divmod(pair, many)
            out[a][b] = out[b][a] = count
        return out


# -- axes ---------------------------------------------------------------------------------------------------------------------
def axes(shapes: list[Shape]) -> tuple[np.ndarray, list[str]]:
    """The matrix from the CAD's axes to x (right), y (up), z (to the front), and what it rests on."""
    low, high = np.min([s.low for s in shapes], axis=0), np.max([s.high for s in shapes], axis=0)
    middle, notes = (low + high) / 2, []

    def way(there: str, back: str) -> np.ndarray:
        pull = np.zeros(3)
        for rule, sign in ((there, 1), (back, -1)):
            rows = [(s.middle - middle) / (high - low) for s in shapes if re.search(rule, _tail(s.name), _I) and not FIXING.search(s.name)]
            if rows:
                pull += sign * np.median(rows, axis=0)
        return pull
    rise = way(r"\btop\b|\bupper\b|\blid\b", r"\bbottom\b|\blower\b|\bfeet\b|\bfoot\b|\bbase\b")
    if np.abs(rise).max() < 0.15:
        rise = np.array([0, 0, 1.0])                              # as most CAD programs have it
        notes.append("Nothing in the CAD is called top or bottom: z was taken for up. Turn the machine if it lies on its side.")
    up = np.zeros(3)
    up[int(np.abs(rise).argmax())] = np.sign(rise[int(np.abs(rise).argmax())])
    ahead = way(r"\bfront\b|\bdoor\b|display", r"\bback\b|\brear\b|exhaust") * (up == 0)
    if np.abs(ahead).max() < 0.1:
        ahead = np.array([0, -1.0, 0]) if up[1] == 0 else np.array([0, 0, 1.0])
        notes.append("Nothing in the CAD is called front or back: the front was guessed.")
    front = np.zeros(3)
    front[int(np.abs(ahead).argmax())] = np.sign(ahead[int(np.abs(ahead).argmax())])
    return np.array([np.cross(up, front), up, front]), notes


# -- guides -------------------------------------------------------------------------------------------------------------------
def _on(guide: Shape, other: Shape, axis: int, room: float) -> bool:
    """Whether the carriage stands on the guide: around it or at its side, and within its length."""
    across = [k for k in range(3) if k != axis]
    gap = [max(guide.low[k] - other.high[k], other.low[k] - guide.high[k]) for k in across]
    return max(gap) < room and other.middle[axis] > guide.low[axis] and other.middle[axis] < guide.high[axis] and other.size[axis] < 0.7 * guide.size[axis]


def joints(shapes: list[Shape], use: Sequence[int], extent: float) -> list[dict[str, Any]]:
    """[{axis, guides: [bodies], carriages: [bodies]}]"""
    rails, blocks = [], []
    for k in use:
        s, name = shapes[k], _tail(shapes[k].name)
        order = np.sort(s.size)
        if CARRIAGE.search(name) and not re.search(r"\bball bearing\b", name, _I):
            blocks.append(k)
        elif order[2] > 0.08 * extent and order[2] > 6 * order[1] and GUIDE.search(name) and not NOT_GUIDE.search(name):
            rails.append(k)
    rows = []
    for g in rails:
        axis = int(shapes[g].size.argmax())
        rides = [c for c in blocks if _on(shapes[g], shapes[c], axis, 3)]
        # carriages apart from each other by more than a carriage are pushed by different things only if other guides say so; one group here
        if rides:
            rows.append({"axis": axis, "guides": [g], "carriages": rides, "at": float(np.mean([shapes[c].middle[axis] for c in rides]))})
    out: list[dict[str, Any]] = []
    for row in rows:
        g = shapes[row["guides"][0]]
        same = next((q for q in out if q["axis"] == row["axis"] and abs(q["at"] - row["at"]) < 0.06 * g.size[row["axis"]]
                     and abs(shapes[q["guides"][0]].middle[row["axis"]] - g.middle[row["axis"]]) < 0.1 * g.size[row["axis"]]), None)
        if same is None:
            out.append(row)
        else:
            same["guides"] += [k for k in row["guides"] if k not in same["guides"]]
            same["carriages"] += [k for k in row["carriages"] if k not in same["carriages"]]
    return out


def _nearest(near: dict[int, dict[int, int]], seeds: dict[int, Any], stop: set[int], shapes: list[Shape]) -> dict[int, tuple[float, Any]]:
    """The seed that is nearest to each body along what touches: {body: (how far, what the seed says)}. A wide contact is short, and so is one within an assembly."""
    out: dict[int, tuple[float, Any]] = {}
    todo = [(0.0, k, said) for k, said in seeds.items()]
    heapq.heapify(todo)
    while todo:
        far, k, said = heapq.heappop(todo)
        if k in out:
            continue
        out[k] = (far, said)
        if k in stop and far > 0:
            continue
        above = shapes[k].name.rsplit("/", 2)[0]
        for q, count in near.get(k, {}).items():
            if q not in out:
                cost = 0.3 + 3 / math.sqrt(count)
                heapq.heappush(todo, (far + cost * (0.4 if shapes[q].name.startswith(above) else 1), q, said))
    return out


def _rails_move(found: list[dict[str, Any]], near: dict[int, dict[int, int]], shapes: list[Shape], floor: float) -> set[int]:
    """The joints whose rails move and whose carriages stand still, as on the z axis of many milling machines: their carriages sit on the
    same plate as those of the joint that carries them. Of two such joints it is the one whose rails lead nowhere else: not to the ground
    and not to a third joint."""
    ends = {k: j for j, row in enumerate(found) for k in (*row["guides"], *row["carriages"])}

    def met(rows: Sequence[int]) -> dict[int, tuple[float, Any]]:
        return _nearest(near, {k: 0 for k in rows}, set(ends), shapes)
    beside = set()                                                 # (j, i): from the carriages of j those of i are nearer than its rails
    for j, row in enumerate(found):
        reach = met(row["carriages"])
        for i, other in enumerate(found):
            ride, rail = (min((reach[k][0] for k in other[what] if k in reach), default=math.inf) for what in ("carriages", "guides"))
            if i != j and ride < rail:
                beside.add((j, i))
    pairs = {(j, i) for j, i in beside if j < i and (i, j) in beside}
    out = set()
    for pair in sorted(pairs):
        held = [min((far for k, (far, _) in met(found[j]["guides"]).items() if ends.get(k, pair[0]) not in pair or shapes[k].low[1] < floor), default=math.inf) for j in pair]
        if max(held) > 1.4 * min(held):
            out.add(pair[held.index(max(held))])
    return out


# -- all of it ------------------------------------------------------------------------------------------------------------------
def understood(bodies: Sequence[Body], say: Callable[[str], None] = lambda text: None, turn: Any = None, change: dict[str, Any] | None = None, kept_from: dict[str, Any] | None = None) -> dict[str, Any]:
    """The draft. ``change`` is what a person says is otherwise: {"links": {path of an assembly: link, "" to leave it out},
    "joints": {link: {"parent", "joint", "axis", "at", "low", "high"}}}; a link that was not found is made. ``kept_from`` is a dict that
    keeps the slow part, what touches what, from one call to the next."""
    kept_from = {} if kept_from is None else kept_from
    if not bodies:
        raise ValueError("there is no body in this CAD")
    first = [Shape(*b[:3]) for b in bodies]
    solid = [s for s in first if not LOOSE.search(s.name) and not FIXING.search(s.name)] or first
    told, notes = axes(solid)
    matrix = np.array(turn, dtype=float) if turn is not None else told
    if matrix.shape != (3, 3) or not np.allclose(matrix @ matrix.T, np.eye(3), atol=1e-6) or np.linalg.det(matrix) < 0:
        raise ValueError("turn is three rows of three numbers: where x, y (up) and z (to the front) are in the CAD's axes")
    if turn is not None:
        notes = []
    turned = [(name, corners @ matrix.T, faces, paint) for name, corners, faces, paint in bodies]
    shapes = [Shape(*b[:3]) for b in turned]
    kept = [k for k, s in enumerate(first) if any(s is q for q in solid)] if len(solid) < 400 else [k for k, s in enumerate(shapes) if not LOOSE.search(s.name) and not FIXING.search(s.name)]
    low, high = np.min([shapes[k].low for k in kept], axis=0), np.max([shapes[k].high for k in kept], axis=0)
    extent = float((high - low).max())
    small = 0.012 * extent
    flexible = {k for k, s in enumerate(shapes) if LOOSE.search(s.name)}
    belts = {k for k, s in enumerate(shapes) if BELT.search(_tail(s.name)) and k not in flexible}
    use = [k for k in range(len(shapes)) if k not in flexible and not (FIXING.search(shapes[k].name) and shapes[k].size.max() < 0.1 * extent)]
    solid_ones = [k for k in use if k not in belts]

    say("looking for guides and what stands on them")
    found = joints(shapes, solid_ones, extent)
    say("looking what touches what")
    if kept_from.get("turn") != matrix.tolist():
        grid = Grid(turned, shapes, use, max(1.0, extent / 450))
        kept_from.update(turn=matrix.tolist(), grid=grid, near=grid.touching(solid_ones), cells=[s.cells for s in shapes])
    grid, near = kept_from["grid"], {a: dict(q) for a, q in kept_from["near"].items()}
    for s, cells in zip(shapes, kept_from["cells"]):
        s.cells = cells
    guides = {k: j for j, row in enumerate(found) for k in row["guides"]}
    riders = {k: j for j, row in enumerate(found) for k in row["carriages"]}
    for a in list(near):                                          # cut: a guide from its carriages, a lead screw from what it moves
        for b in list(near[a]):
            if (a in guides and riders.get(b) == guides[a]) or (SCREW.search(_tail(shapes[a].name)) and re.search(r"\bnut|carriage|spindle.?block", _tail(shapes[b].name), _I)):
                near[a].pop(b, None)
                near[b].pop(a, None)

    turned_round = _rails_move(found, near, shapes, float(low[1]) + 0.02 * extent)
    for j in turned_round:
        found[j]["rails_move"] = True
        for k in found[j]["guides"]:
            guides.pop(k, None)
            riders[k] = j
        for k in found[j]["carriages"]:
            riders.pop(k, None)
            guides[k] = j

    # what carries each joint: the first thing one meets from its guides
    parent: dict[int, int | None] = {}
    ends = set(guides) | set(riders)
    for j, row in enumerate(found):
        reach = _nearest(near, {k: 0 for k in row["carriages" if j in turned_round else "guides"]}, ends, shapes)
        met = sorted((far, riders[k]) for k, (far, _) in reach.items() if k in riders and riders[k] != j and far > 0)
        level = sorted((far, guides[k]) for k, (far, _) in reach.items() if k in guides and guides[k] != j and far > 0)
        parent[j] = met[0][1] if met and (not level or met[0][0] < level[0][0]) else None
    for j in parent:                                              # not in a ring
        seen, at = {j}, parent[j]
        while at is not None:
            if at in seen:
                parent[j] = None
                break
            seen.add(at)
            at = parent[at]

    # the seeds: guides belong to what carries them (-1 is the frame), carriages to what they carry
    seeds: dict[int, int] = {k: (-1 if parent[j] is None else int(parent[j])) for k, j in guides.items()}
    seeds.update(riders)
    if not found and not (change or {}).get("joints"):
        notes.append("No guide with a carriage was found by its name. The machine is one still body: name the joints yourself.")
    of = _assigned(shapes, solid_ones, near, seeds, low, high)
    say("looking for doors")
    lids = _doors(shapes, solid_ones, near, of, extent, low, high, turned)
    names, links = _named(shapes, found, parent, of, lids, notes)

    where = {k: names.get(of.get(k, -1), "frame") for k in range(len(shapes))}
    for lid in lids:
        for k in lid["bodies"]:
            where[k] = lid["name"]
    round_belts = 0
    for k in belts:                                                # a belt is drawn where its guide is: with what carries the joint
        axis = int(shapes[k].size.argmax())
        if shapes[k].size[0] > 0.4 * (high - low)[0] and shapes[k].size[2] > 0.4 * (high - low)[2]:
            round_belts += 1                                       # it goes round the whole machine: crossed belts, their motors stand still
            continue
        rows = [j for j, row in enumerate(found) if row["axis"] == axis]
        close = min(rows, key=lambda j: float(np.linalg.norm(shapes[found[j]["guides"][0]].middle - shapes[k].middle)), default=None)
        where[k] = names[parent[close]] if close is not None and parent[close] is not None else "frame"
    outer = _covers(shapes, solid_ones, where, *_outside(shapes, solid_ones, low, high)[1:])
    for k in outer:
        where[k] = "covers"
    if outer:
        links.append({"name": "covers", "parent": "frame", "joint": "fixed", "why": "plates on the outside: drawn as glass, so that one sees the machine"})
    _changed(shapes, where, links, change or {}, notes)
    say("looking how far each joint goes")
    _travels(shapes, found, links, names, where, grid, solid_ones, small)
    for name, given in ((change or {}).get("joints") or {}).items():
        next(link for link in links if link["name"] == name).update({key: float(given[key]) for key in ("low", "high") if given.get(key) not in (None, "")})
    drawn = [where[k] if k not in flexible and not STRUT.search(shapes[k].name) and shapes[k].size.max() >= small and not FIXING.search(_tail(shapes[k].name, 3)) else "" for k in range(len(shapes))]
    middle = (low + high) / 2
    zero = np.array([middle[0], low[1], middle[2]])
    for link in links:
        link["at"] = [round(float(v), 2) for v in (np.array(link["origin"]) - zero)] if "origin" in link else [0.0, 0.0, 0.0]
        link.pop("origin", None)
        rows = [k for k in range(len(shapes)) if where[k] == link["name"] and k in set(use)]
        link["bodies"] = len(rows)
        link["mass"], link["boxes"] = _weighed([shapes[k] for k in rows], zero + np.array(link["at"]))
    return {"turn": matrix.tolist(), "zero": [round(float(v), 3) for v in zero], "size": [round(float(v), 1) for v in high - low], "links": links, "of": drawn,
            "all": [where[k] for k in range(len(shapes))], "devices": _devices(shapes, where, zero, use), "chains": _chains(shapes, flexible, zero), "small": round(small, 2), "notes": notes,
            "crossed": round_belts >= 2, "tip": _tip(shapes, turned, where, zero, use)}


def _changed(shapes: list[Shape], where: dict[int, str], links: list[dict[str, Any]], change: dict[str, Any], notes: list[str]) -> None:
    """What a person said is otherwise, put over what was found."""
    by = {link["name"]: link for link in links}
    for path, link in sorted((change.get("links") or {}).items(), key=lambda q: q[0].count("/")):
        rows = [k for k, s in enumerate(shapes) if s.name == path or s.name.startswith(path + "/")]
        if not rows:
            raise ValueError(f"there is no assembly {path!r} in this CAD")
        if link and not re.fullmatch(r"[a-z][a-z0-9_]*", link):
            raise ValueError(f"{link!r} is no name for a link: small letters, digits and _")
        for k in rows:                                              # what is left out is in nobody's way either
            where[k] = link
        if link and link not in by:
            by[link] = {"name": link, "parent": "frame", "joint": "fixed", "why": "named by hand"}
            links.append(by[link])
    for name, given in (change.get("joints") or {}).items():
        if name not in by:
            raise ValueError(f"there is no link {name!r}; there are {', '.join(by)}")
        link = by[name]
        for key, allowed in (("parent", set(by) - {name}), ("joint", {"fixed", "slide", "hinge"}), ("axis", {"x", "y", "z"})):
            if given.get(key):
                if given[key] not in allowed:
                    raise ValueError(f"{name}, {key}: one of {', '.join(sorted(allowed))}")
                link[key] = given[key]
        if link["joint"] != "fixed":
            rows = [k for k, q in where.items() if q == name]
            if not rows:
                raise ValueError(f"{name} moves, but no part is in it")
            link.setdefault("axis", "x")
            link.setdefault("origin", ((np.min([shapes[k].low for k in rows], axis=0) + np.max([shapes[k].high for k in rows], axis=0)) / 2).tolist())
            link.setdefault("low", -90.0 if link["joint"] == "hinge" else -50.0)
            link.setdefault("high", 90.0 if link["joint"] == "hinge" else 50.0)
            link["why"] = "told by hand" if "guides" not in link else link["why"]
        seen, at = {name}, link["parent"]
        while at:
            if at in seen:
                raise ValueError(f"{name} would carry itself")
            seen.add(at)
            at = by[at]["parent"]
    links.sort(key=lambda link: _deep(link, by))


def _deep(link: dict[str, Any], by: dict[str, dict[str, Any]]) -> int:
    n = 0
    while link["parent"]:
        link, n = by[link["parent"]], n + 1
    return n


def _tip(shapes: list[Shape], turned: Sequence[Body], where: dict[int, str], zero: np.ndarray, use: Sequence[int]) -> dict[str, Any] | None:
    """The end of the tool: the lowest corner of a nozzle, a hotend, a laser head or a spindle that moves, and the top of the table below it."""
    for kinds in (("nozzle",), ("hotend",), ("lens",), ("spindle",)):
        rows = [q for q in _devices(shapes, where, zero, use) if q["kind"] in kinds and q["link"] not in ("frame", "covers")]
        if rows:
            tool = min(rows, key=lambda q: q["middle"][1] - q["size"][1] / 2)
            corners = np.concatenate([turned[k][1] for k in tool["rows"]])
            end = corners[corners[:, 1] < corners[:, 1].min() + 0.4]
            return {"kind": tool["kind"], "link": tool["link"], "at": [round(float(v), 2) for v in np.array([*((end.min(axis=0) + end.max(axis=0)) / 2)]) * [1, 0, 1] + [0, end[:, 1].min(), 0] - zero]}
    return None


def table_top(bodies: Sequence[Body], draft: dict[str, Any], link: str) -> dict[str, list[float]] | None:
    """The largest flat plate of a link: what it is printed or milled on, {low, high} in the machine's mm."""
    matrix, best = np.array(draft["turn"]), None
    for (name, corners, _, _), mine in zip(bodies, draft["of"]):
        if mine == link:
            at = corners @ matrix.T - np.array(draft["zero"])
            size = np.ptp(at, axis=0)
            if size[1] < 0.2 * min(size[0], size[2]) and (best is None or size[0] * size[2] > 0.9 * best[0]):
                if best is None or size[0] * size[2] > 1.15 * best[0] or at[:, 1].max() > best[2][1]:
                    best = (size[0] * size[2], at.min(axis=0), at.max(axis=0))
    return None if best is None else {"low": best[1].round(2).tolist(), "high": best[2].round(2).tolist()}


def _assigned(shapes: list[Shape], use: Sequence[int], near: dict[int, dict[int, int]], seeds: dict[int, int], low: np.ndarray, high: np.ndarray) -> dict[int, int]:
    """The joint that moves each body; -1 for what stands still."""
    out = dict(seeds)
    inside: dict[str, Counter[int]] = defaultdict(Counter)
    for k, j in seeds.items():
        way = shapes[k].name.split("/")
        for n in range(2, len(way)):
            inside["/".join(way[:n])][j] += 1
    for k in use:                                                  # the smallest assembly with a seed in it decides, if they agree
        if k in out:
            continue
        way = shapes[k].name.split("/")
        for n in range(len(way) - 1, 1, -1):
            said = inside.get("/".join(way[:n]))
            if said:
                if len(said) == 1:
                    out[k] = next(iter(said))
                break
    # the outside of the machine stands still, whatever else is not known: that is where the search begins for the frame
    still = dict(out)
    for k in _outside(shapes, use, low, high)[0]:
        still.setdefault(k, -1)
    reach = _nearest(near, still, set(), shapes)
    for k in use:
        if k not in out:
            out[k] = reach[k][1] if k in reach else -1
    # an assembly that nearly agrees is one thing: a screw that also touches the frame does not leave its carriage
    groups: dict[str, list[int]] = defaultdict(list)
    for k in use:
        way = shapes[k].name.split("/")
        for n in range(3, len(way)):
            groups["/".join(way[:n])].append(k)
    for name, rows in sorted(groups.items(), key=lambda q: q[0].count("/")):                       # the large ones first, so that what is inside may differ
        box = np.max([shapes[k].high for k in rows], axis=0) - np.min([shapes[k].low for k in rows], axis=0)
        if name in inside or box.max() > 0.55 * (high - low).max():          # one drawer for all the electronics says nothing
            continue
        weight: Counter[int] = Counter()
        for k in rows:
            weight[out[k]] += shapes[k].volume + 1
        most, heavy = weight.most_common(1)[0]
        if heavy > 0.8 * sum(weight.values()):
            for k in rows:
                out[k] = most
    return out


def _outside(shapes: list[Shape], use: Sequence[int], low: np.ndarray, high: np.ndarray) -> tuple[list[int], np.ndarray, np.ndarray]:
    """(the long parts of the housing, its lowest and its highest corner): profiles and plates at two or more sides of the box they make."""
    size = high - low
    rows = [k for k in use if re.search(r"extrusion|profile|\bframe\b|housing|panel|bottom", shapes[k].name, _I) and shapes[k].size.max() > 0.35 * size.min()]
    if not rows:
        return [], low, high
    bottom, top = np.min([shapes[k].low for k in rows], axis=0), np.max([shapes[k].high for k in rows], axis=0)
    room = 0.09 * (top - bottom)
    return [k for k in rows if sum((shapes[k].low < bottom + room) & (shapes[k].size < 0.5 * (top - bottom)) | (shapes[k].high > top - room) & (shapes[k].size < 0.5 * (top - bottom))) >= 2
            or (shapes[k].size > 0.6 * (top - bottom)).sum() >= 2], bottom, top


def _doors(shapes: list[Shape], use: Sequence[int], near: dict[int, dict[int, int]], of: dict[int, int], extent: float, low: np.ndarray, high: np.ndarray, turned: Sequence[Body]) -> list[dict[str, Any]]:
    """What hangs on hinges: [{bodies, axis, origin, shut}]"""
    out = []
    plates = [k for k in use if of.get(k, -1) == -1 and DOOR.search(shapes[k].name) and np.sort(shapes[k].size)[1] > 0.3 * extent and not re.search(r"spacer|sub.?window|profile|frame", _tail(shapes[k].name), _I)]
    for plate in sorted(plates, key=lambda k: -float(np.prod(np.sort(shapes[k].size)[1:]))):
        if any(plate in lid["bodies"] for lid in out):
            continue
        above = "/".join(shapes[plate].name.split("/")[:4]) if shapes[plate].name.count("/") > 4 else shapes[plate].name.rsplit("/", 2)[0]
        rows = [k for k in use if shapes[k].name.startswith(above + "/") and of.get(k, -1) == -1]
        hung = [k for k in rows if HINGE.search(shapes[k].name)]
        if len(hung) < 2:
            continue
        pins = [k for k in hung if np.sort(shapes[k].size)[1] < 0.35 * np.sort(shapes[k].size)[2]] or hung
        places = np.array([shapes[k].middle for k in pins])
        axis = int(np.ptp(places, axis=0).argmax())
        across = [k for k in range(3) if k != axis]
        line = np.median(places[:, across], axis=0)
        if np.ptp(places[:, axis]) < 0.25 * shapes[plate].size.max() or np.abs(places[:, across] - line).max() > 0.03 * extent:
            continue
        stops = set(pins)
        leaves = set(hung)                                          # two leaves of a hinge touch each other, but each goes with what it is screwed to
        links = {a: {b: n for b, n in q.items() if a not in stops and b not in stops and not (a in leaves and b in leaves)} for a, q in near.items()}
        seeds = {k: 0 for k in use if k not in rows and k not in stops}
        reach = _nearest(links, {**seeds, plate: 1}, set(), shapes)
        moving = {k for k in rows if reach.get(k, (0, 1 if k in stops else 0))[1] == 1} | {plate}
        origin = np.zeros(3)
        origin[across], origin[axis] = line, (shapes[plate].low[axis] + shapes[plate].high[axis]) / 2
        out.append({"bodies": moving, "axis": axis, "origin": origin, "shut": _closing(turned[plate][1], origin, axis, low, high, [shapes[k] for k in use if k not in moving])})
    return out[:3]


def _closing(corners: np.ndarray, origin: np.ndarray, axis: int, low: np.ndarray, high: np.ndarray, rest: list[Shape]) -> float:
    """The degrees that close a door the CAD shows open: its plate square to the machine and within the box of what stands still."""
    a, b = (axis + 1) % 3, (axis + 2) % 3
    flat = corners[:, [a, b]] - origin[[a, b]]
    _, _, ways = np.linalg.svd(flat - flat.mean(axis=0), full_matrices=False)
    leans = math.degrees(math.atan2(ways[0][1], ways[0][0])) % 90
    if min(leans, 90 - leans) < 2:
        return 0.0
    box_low, box_high = np.min([s.low for s in rest], axis=0)[[a, b]] - origin[[a, b]], np.max([s.high for s in rest], axis=0)[[a, b]] - origin[[a, b]]
    best = []
    for turn in (-leans, 90 - leans, -leans - 90, 180 - leans):
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        at = flat @ np.array([[c, s], [-s, c]])
        best.append((float(np.maximum(box_low - at.min(axis=0), 0).sum() + np.maximum(at.max(axis=0) - box_high, 0).sum()) + abs(turn) * 0.01, turn))
    return round(min(best)[1], 1)


def _covers(shapes: list[Shape], use: Sequence[int], where: dict[int, str], low: np.ndarray, high: np.ndarray) -> list[int]:
    """The plates one looks through: thin, large, at a side or on top, and what is in one assembly with them."""
    out = []
    size = high - low
    for k in use:
        s = shapes[k]
        if where[k] != "frame" or not PLATE.search(s.name):
            continue
        thin = int(s.size.argmin())
        across = [q for q in range(3) if q != thin]
        side = min(abs(s.middle[thin] - low[thin]), abs(s.middle[thin] - high[thin])) < 0.08 * size[thin]
        if s.size[thin] < 0.03 * size[thin] and side and min(s.size[across] / size[across]) > 0.3 and not (thin == 1 and s.middle[1] < low[1] + 0.3 * size[1]):
            out.append(k)
    return out


def _named(shapes: list[Shape], found: list[dict[str, Any]], parent: dict[int, int | None], of: dict[int, int], lids: list[dict[str, Any]], notes: list[str]) -> tuple[dict[int, str], list[dict[str, Any]]]:
    """Names that say what a link does, and the rows of the links, the carrying before the carried."""
    names: dict[int, str] = {-1: "frame"}
    carries = {q for q in parent.values() if q is not None}
    tool, table = re.compile(r"nozzle|hot.?end|extruder|tool.?head|print.?head|laser.?(head|module)|spindle|\bhead\b|stealthburner|gripper", _I), re.compile(r"build.?plate|\bbed\b|heat.?bed|table|work.?holding|spoil", _I)
    votes = {}
    for j in range(len(found)):
        rows = [shapes[k].name for k, q in of.items() if q == j]
        votes[j] = (sum(bool(tool.search(n)) for n in rows) / max(1, len(rows)), sum(bool(table.search(n)) for n in rows) / max(1, len(rows)))
    taken: set[str] = {"frame", "covers"}

    def free(name: str) -> str:
        n, out = 2, name
        while out in taken:
            out, n = f"{name}_{n}", n + 1
        taken.add(out)
        return out
    order: list[int] = []
    while len(order) < len(found):
        order += [j for j in range(len(found)) if j not in order and (parent[j] is None or parent[j] in order)]
    for j in order:
        if j in carries:
            names[j] = free("gantry" if parent[j] is None else "slide")
        elif max(votes[j]) > 0.1:
            names[j] = free("head" if votes[j][0] >= votes[j][1] else "bed")
        else:
            names[j] = free("head" if parent[j] is not None else f"slide_{'xyz'[found[j]['axis']]}")
    links: list[dict[str, Any]] = [{"name": "frame", "parent": "", "joint": "fixed", "why": "all that does not move"}]
    for j in order:
        row = found[j]
        links.append({"name": names[j], "parent": "frame" if parent[j] is None else names[int(parent[j])], "joint": "slide", "axis": "xyz"[row["axis"]], "origin": np.mean([shapes[k].middle for k in row["carriages"]], axis=0).tolist(),
                      "why": f"{len(row['guides'])} guide{'s' if len(row['guides']) > 1 else ''}: {_clean(shapes[row['guides'][0]].name)}{', which move; the carriages stand' if row.get('rails_move') else ''}", "guides": [k for k in row["guides"]]})
    for lid in lids:
        lid["name"] = free("lid" if lid["axis"] != 1 else "door")
        links.append({"name": lid["name"], "parent": "frame", "joint": "hinge", "axis": "xyz"[lid["axis"]], "origin": lid["origin"].tolist(), "shut": lid["shut"], **_opens(lid["shut"]), "why": "a plate on hinges"})
        if lid["shut"]:
            notes.append(f"The CAD shows {lid['name']} open: it was closed by {abs(lid['shut']):g} degrees.")
    return names, links


def _opens(shut: float) -> dict[str, float]:
    if not shut:
        return {"low": -90.0, "high": 90.0}
    far = max(75.0, 1.2 * abs(shut))
    return {"low": -far, "high": 0.0} if shut > 0 else {"low": 0.0, "high": far}


def _clean(name: str) -> str:
    return re.sub(r"(:\d+| ?\(\d+\)|_x\d+)+$", "", re.sub(r"^\[a\]_", "", name.split("/")[-1])).replace("_", " ").strip()


def _travels(shapes: list[Shape], found: list[dict[str, Any]], links: list[dict[str, Any]], names: dict[int, str], where: dict[int, str], grid: Grid, use: Sequence[int], small: float) -> None:
    by = {link["name"]: link for link in links}
    below: dict[str, set[str]] = {}
    for link in links:
        below[link["name"]] = {link["name"]}
    for link in reversed(links):
        if link["parent"]:
            below[link["parent"]] |= below[link["name"]]
    for j, row in enumerate(found):
        link, axis = by[names[j]], row["axis"]
        ride_low, ride_high = min(shapes[k].low[axis] for k in row["carriages"]), max(shapes[k].high[axis] for k in row["carriages"])
        low = max(shapes[k].low[axis] for k in row["guides"]) - ride_low
        high = min(shapes[k].high[axis] for k in row["guides"]) - ride_high
        if row.get("rails_move"):
            low, high = -high, -low
        mine = [k for k in use if where[k] in below[link["name"]] and shapes[k].size.max() >= small]
        # only what the link meets on its way: its own guides and what it touches as it stands lie along its way
        carried, at = {"frame"}, link["parent"]
        while at:
            carried.add(at)
            at = by[at]["parent"]
        rest = [k for k in use if where[k] in carried and not _slides(shapes[k]) and k not in row["guides"] and k not in row["carriages"] and shapes[k].size.max() >= small]
        link["guide_low"], link["guide_high"] = round(float(min(low, 0)), 1), round(float(max(high, 0)), 1)
        link["low"], link["high"] = link["guide_low"], link["guide_high"]
        if not mine or not rest:
            continue
        cells = np.unique(np.concatenate([shapes[k].cells for k in mine]))
        wall = np.zeros(int(np.prod(grid.wide)), dtype=bool)
        for k in rest:
            wall[shapes[k].cells] = True
        room = 60 + 1.5 * int(wall[cells].sum())                       # what brushes along something is no stop
        for side, end in (("low", low), ("high", high)):
            sign, last = (-1 if side == "low" else 1), int(abs(end) / grid.step)
            pace = max(1, last // 150)
            for n in range(pace, last + 1, pace):
                there = grid.moved(cells, axis, sign * n)
                there = there[(there >= 0) & (there < len(wall))]
                if wall[there].sum() > room:
                    link[side] = round(float(sign * max(0, (n - pace) * grid.step)), 1)
                    there = np.sort(there[wall[there]])                 # what it meets now and did not meet where it stands
                    link[f"{side}_why"] = _clean(shapes[max(rest, key=lambda k: len(np.intersect1d(shapes[k].cells, there)) - len(np.intersect1d(shapes[k].cells, cells)))].name)
                    break


def _slides(shape: Shape) -> bool:
    return bool(SCREW.search(_tail(shape.name)))


def _density(name: str) -> float:
    return next((value for rule, value in DENSITY if re.search(rule, name, _I)), 1.2e-6)


def _weighed(rows: list[Shape], origin: np.ndarray, most: int = 6) -> tuple[float, list[dict[str, Any]]]:
    """The weight of a link, kg, by volume and what the names say it is made of, and the boxes that stand for it."""
    groups: dict[str, list[Shape]] = defaultdict(list)
    for s in rows:
        groups[s.name.rsplit("/", 1)[0] if s.name.count("/") > 2 else s.name].append(s)
    parts = []
    for name, some in groups.items():
        low, high = np.min([s.low for s in some], axis=0), np.max([s.high for s in some], axis=0)
        motor = _kind(name) == "motor"
        volume = min(sum(s.volume for s in some), 0.75 * float(np.prod(high - low)))
        side = float(np.median(high - low)) if motor else 0
        mass = 7e-6 * 0.55 * float(np.prod(high - low)) if motor and side < 100 and (high - low).max() < 3.5 * side else volume * _density(_tail(name) + "/" + _tail(some[0].name))
        parts.append((mass, low, high))
    parts.sort(key=lambda p: -p[0])
    total = sum(p[0] for p in parts)
    if not parts or total <= 0:
        return 0.05, [{"size": [20, 20, 20], "at": [0, 0, 0], "mass": 0.05}]
    shown = sum(p[0] for p in parts[:most])
    return round(total, 3), [{"size": [round(max(1.0, float(v)), 1) for v in high - low], "at": [round(float(v), 1) for v in (high + low) / 2 - origin], "mass": round(max(0.001, mass / shown * total), 4)}
                             for mass, low, high in parts[:most]]


def _kind(name: str) -> str:
    text = _tail(name, 1)
    if len(_clean(text)) < 4:                                       # LJ12A3-4-Z/AY: a stroke within a name
        text = _tail(name, 2)
    if FIXING.search(text) or _HOLDS.search(text):
        return ""
    return next((kind for kind, rule in _DEVICES if rule.search(text)), "")


def _devices(shapes: list[Shape], where: dict[int, str], zero: np.ndarray, use: Sequence[int]) -> list[dict[str, Any]]:
    """Motors, boards, supplies, switches, fans: each once, with its link and its place in the machine."""
    groups: dict[tuple[str, str], list[int]] = {}
    for k in use:
        if not where.get(k):                                       # left out by a person
            continue
        way = shapes[k].name.split("/")
        # a board drawn in full has hundreds of parts: the assembly that is called a board stands for all of them
        for n in range(3, len(way) + 1):
            kind = _kind("/".join(way[:n]))
            if kind:
                groups.setdefault(("/".join(way[:n]), kind), []).append(k)
                break
    out: list[dict[str, Any]] = []
    for (name, kind), rows in groups.items():
        low, high = np.min([shapes[k].low for k in rows], axis=0), np.max([shapes[k].high for k in rows], axis=0)
        link = Counter(where[k] for k in rows).most_common(1)[0][0]
        if (high - low).max() < (25 if kind in ("board", "computer", "display", "supply") else 4) or any(q["kind"] == kind and np.allclose(q["middle"], (low + high) / 2 - zero, atol=6) for q in out):
            continue
        way = name.split("/")
        said = _clean(name)
        if len(said) < 4 and len(way) > 2:
            said = _clean("/".join(way[:-1]))
        out.append({"kind": kind, "name": said, "of": " ".join(_clean(w) for w in way[2:-1])[-80:], "link": link, "middle": ((low + high) / 2 - zero).round(1).tolist(), "size": (high - low).round(1).tolist(), "rows": rows})
    return out


def _chains(shapes: list[Shape], flexible: set[int], zero: np.ndarray) -> list[dict[str, Any]]:
    """Where drag chains run: their boxes."""
    groups: dict[str, list[int]] = defaultdict(list)
    for k in flexible:
        name = next(("/".join(shapes[k].name.split("/")[:n + 1]) for n, w in enumerate(shapes[k].name.split("/")) if re.search(r"chain|igus|carrier", w, _I)), "")
        if name:
            groups[name].append(k)
    return [{"name": _clean(name), "low": (np.min([shapes[k].low for k in rows], axis=0) - zero).round(1).tolist(), "high": (np.max([shapes[k].high for k in rows], axis=0) - zero).round(1).tolist()} for name, rows in groups.items()]


def tree(bodies: Sequence[Body], of: Sequence[str], depth: int = 4) -> list[dict[str, Any]]:
    """The assemblies and which link each is in, for a person to correct: opened further only where an assembly is in several links."""
    groups: dict[str, Counter[str]] = defaultdict(Counter)
    for (name, *_), link in zip(bodies, of):
        way = name.split("/")
        for n in range(2, len(way) + 1):
            groups["/".join(way[:n])][link] += 1
    out = []

    def show(name: str, level: int) -> None:
        said = groups[name]
        kinds = {k: v for k, v in said.items() if k}
        inside = sorted({"/".join(q.split("/")[:name.count("/") + 2]) for q in groups if q.startswith(name + "/")})
        mixed = len(kinds) > 1
        out.append({"path": name, "name": _clean(name), "level": level, "bodies": sum(said.values()), "link": "" if not kinds else "*" if mixed else next(iter(kinds)), "in": dict(kinds)})
        if inside and (level < 1 or mixed) and level < depth + 4:
            for q in inside:
                show(q, level + 1)
    for top in sorted({"/".join(name.split("/")[:2]) for name, *_ in bodies}):
        show(top, 0)
    return out
