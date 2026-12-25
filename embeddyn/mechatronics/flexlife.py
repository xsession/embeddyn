"""How long the copper of a cable lasts that is bent by a joint: its shape, its smallest radius, the strain, the cycles.

A cable crosses a joint between two clamps, one on each side. Between them it is free, and takes the shape of an elastic rod
of its length that leaves both clamps in their direction (:func:`shape`). Every turn of the joint changes how much it is
bent at each place, and that change, not the bend itself, wears the copper out:

* **strain range** of a strand = its thickness x change of curvature / 2. ``grip`` says how far the strands of a conductor
  hold on to each other: 0, each slides and bends by itself; 1, the conductor bends as if it were solid. This is the number
  nobody knows without a bending test, so every life is given with the range it lies in (:data:`GRIPS`);
* **cycles until the first strands crack**: the copper equation of IPC-TM-650 2.4.2.1 (flexural fatigue of copper foil),
  ``N^-0.6 D^0.75 + 0.9 S/E (exp(D)/0.36)^(0.1785 log10(1e5/N)) = strain range``. It is made for foil; for the strands of a
  wire it is an estimate;
* cycles of different size add up by Miner's rule.

A cable that is **too short** is pulled tight before the joint is at its stop: it has no life then, the plug, the crimp or the
copper gives way. One in a **drag chain** does not take a shape of its own: it lies straight, turns back in a half circle and
lies straight again (:func:`_chained`), and every movement rolls that half circle along it. One that is **nearly** too short is bent sharply where it leaves its clamps.

Not in it: the insulation, wear by rubbing, cables that are twisted along the axis of a joint, their weight and the
things they lie against. Millimetres, degrees, newtons.
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Any, Iterable, Sequence

import numpy as np

# id: name, strands, thickness of a strand, thickness over the insulation. Typical figures: measure the wire you have.
WIRES: dict[str, dict[str, Any]] = {
    "servo-26": {"name": "Servo lead 26 AWG, 30 x 0.08", "awg": 26, "strands": 30, "strand": 0.08, "outer": 1.3},
    "servo-22": {"name": "Servo lead 22 AWG, 60 x 0.08", "awg": 22, "strands": 60, "strand": 0.08, "outer": 1.7},
    "silicone-26": {"name": "Silicone wire 26 AWG, 66 x 0.05", "awg": 26, "strands": 66, "strand": 0.05, "outer": 1.5},
    "silicone-16": {"name": "Silicone wire 16 AWG, 252 x 0.08", "awg": 16, "strands": 252, "strand": 0.08, "outer": 3.0},
    "ffc-05": {"name": "Flat flexible cable 0.5 mm pitch, copper 0.05 x 0.3", "awg": 36, "strands": 1, "strand": 0.05, "outer": 0.2, "pitch": 0.5},
    "hookup-26": {"name": "Hook-up wire 26 AWG, 7 x 0.16", "awg": 26, "strands": 7, "strand": 0.16, "outer": 1.3},
    "silicone-24": {"name": "Silicone wire 24 AWG, 40 x 0.08", "awg": 24, "strands": 40, "strand": 0.08, "outer": 1.6},
    "silicone-18": {"name": "Silicone wire 18 AWG, 150 x 0.08", "awg": 18, "strands": 150, "strand": 0.08, "outer": 2.3},
    # several cores in one sheath: `jacket` is its thickness
    "sheathed-025": {"name": "Shielded cable, cores of 0.25 mm2, 14 x 0.15", "awg": 24, "strands": 14, "strand": 0.15, "outer": 1.3, "jacket": 4.5},
    "sheathed-05": {"name": "Shielded cable, cores of 0.5 mm2, 16 x 0.2", "awg": 20, "strands": 16, "strand": 0.2, "outer": 1.8, "jacket": 6.2},
    "sheathed-1": {"name": "Cable, cores of 1 mm2, 32 x 0.2", "awg": 17, "strands": 32, "strand": 0.2, "outer": 2.4, "jacket": 6.6},
    "sheathed-15": {"name": "Mains cable, cores of 1.5 mm2, 30 x 0.25", "awg": 15, "strands": 30, "strand": 0.25, "outer": 2.8, "jacket": 8.0},
    "solid-24": {"name": "Solid wire 24 AWG, 1 x 0.51", "awg": 24, "strands": 1, "strand": 0.51, "outer": 1.4},
}
STRENGTH, MODULUS, DUCTILITY = 240.0, 110_000.0, 0.30            # soft copper, MPa, MPa (16e6 psi: IPC's figure for wrought), -
GRIPS = (0.0, 0.1, 0.3)                                          # the strands slide; what is reckoned with; they hold on to each other
RULE = 10                                                        # the usual rule: a cable that moves is bent no tighter than 10 x its thickness
FOREVER = 1e8                                                    # more than the equation can tell
ENOUGH = 1e6                                                     # cycles that a cable is made for, when a length is suggested
PIECES, PLACES = 28, 13                                          # of the free cable; places of the joint that are worked out


def conductor(wire: dict[str, Any]) -> float:
    """Thickness of the bunch of strands."""
    return wire["strand"] if wire["strands"] == 1 else wire["strand"] * math.sqrt(wire["strands"] / 0.75)


def thickness(wire: dict[str, Any]) -> float:
    """Of the whole cable: over its sheath, or of a single wire."""
    return wire.get("jacket") or wire["outer"]


def acting(wire: dict[str, Any], grip: float) -> float:
    """The thickness that is strained when the wire is bent."""
    return wire["strand"] + grip * (conductor(wire) - wire["strand"])


def _strain(cycles: Any) -> Any:
    return cycles ** -0.6 * DUCTILITY ** 0.75 + 0.9 * STRENGTH / MODULUS * (math.exp(DUCTILITY) / 0.36) ** (0.1785 * np.log10(1e5 / cycles))


_CYCLES = np.logspace(-1, 9, 600)
_STRAINS = _strain(_CYCLES)                                       # falls all the way


def cycles(strain: Any) -> Any:
    """Cycles until the first strands crack, for a strain range (0.004 is 0.4 %)."""
    e = np.maximum(np.asarray(strain, dtype=float), 1e-12)
    return np.where(e < _STRAINS[-1], np.inf, np.exp(np.interp(-np.log(e), -np.log(_STRAINS), np.log(_CYCLES))))


# -- the shape -----------------------------------------------------------------------------------------------------------------
_K = np.zeros((PIECES, PIECES))
for _j in range(PIECES - 1):
    _K[_j:_j + 2, _j:_j + 2] += [[1, -1], [-1, 1]]
_K[0, 0] += 2                                                    # half a piece from the clamp to the middle of the first
_K[-1, -1] += 2


def _settle(first: float, last: float, reach: np.ndarray, turn: np.ndarray) -> tuple[np.ndarray, bool]:
    """The directions of the pieces with the least bending that begin and end as they must (cable of length 1)."""
    n, h, t, pull = PIECES, 1 / PIECES, turn.copy(), np.zeros(2)
    k = _K / h
    fixed = np.zeros(n)
    fixed[0], fixed[-1] = 2 * first / h, 2 * last / h
    system = np.zeros((n + 2, n + 2))
    for step in range(80):
        c, s = np.cos(t) * h, np.sin(t) * h
        gap = np.array([c.sum(), s.sum()]) - reach
        curved = -(pull[0] * c + pull[1] * s)
        system[:n, :n] = k + np.diag(np.maximum(curved, 0) if step < 25 else curved)
        system[:n, n], system[:n, n + 1], system[n, :n], system[n + 1, :n] = -s, c, -s, c
        try:
            found = np.linalg.solve(system, np.concatenate([fixed - k @ t, -gap]))
        except np.linalg.LinAlgError:
            return t, False
        most = float(np.abs(found[:n]).max())
        ease = min(1.0, 0.6 / most) if most else 1.0
        t = t + ease * found[:n]
        pull = pull + ease * (found[n:] - pull)
        if most < 1e-7 and float(np.abs(gap).max()) < 1e-7:
            return t, True
    return t, False


def _bend(first: float, last: float, t: np.ndarray) -> np.ndarray:
    """Curvature at the clamps and between the pieces (cable of length 1)."""
    return np.concatenate([[2 * (t[0] - first)], np.diff(t), [2 * (last - t[-1])]]) * PIECES


def shapes(first: float, last: float, reach: Sequence[float], length: float, near: np.ndarray | None = None) -> list[np.ndarray] | None:
    """The directions (radians) of the pieces of a cable that leaves a clamp at (0, 0) towards ``first`` and arrives at
    ``reach`` in the direction ``last``. Of the shapes that it can rest in the one with the least bending, and those it may
    take as well, for they need hardly more. ``near`` is the shape a moment before. None: it is too short."""
    goal = np.asarray(reach, dtype=float) / length
    if math.hypot(*goal) >= 0.9995:
        return None
    if near is not None:
        t, good = _settle(first, last, goal, near)
        if good and float(np.abs(t - near).max()) < 1.5:
            return [t]
    along = (np.arange(PIECES) + 0.5) / PIECES
    found: list[tuple[float, np.ndarray]] = []
    for bulge in (0.0, 0.8, -0.8, 1.8, -1.8):
        t, good = _settle(first, last, goal, first + (last - first) * along + bulge * np.sin(2 * math.pi * along))
        if not good:
            t, good = _settle(first, last, goal, first + (last - first) * along + bulge * np.sin(math.pi * along))
        if good and not any(float(np.abs(t - o).max()) < 1e-3 for _, o in found):
            found.append((float((_bend(first, last, t) ** 2).sum()), t))
    least = min((energy for energy, _ in found), default=0.0)
    return [t for energy, t in sorted(found, key=lambda f: f[0]) if energy <= 1.05 * least]


def points(directions: np.ndarray, length: float) -> np.ndarray:
    """The cable as a line, from its first clamp."""
    step = np.stack([np.cos(directions), np.sin(directions)], 1) * length / PIECES
    return np.vstack([[0, 0], np.cumsum(step, 0)])


# -- a cable over a joint ---------------------------------------------------------------------------------------------------------
Ends = tuple[tuple[float, float, float, float], ...]             # for every place of the joint: x, y of the far clamp, first, last


def _chained(ends: Ends, length: float) -> dict[str, Any]:
    """The same as :func:`crossing` for a cable in a drag chain: straight, a half circle between the two runs, straight."""
    bends, lines, slack = [], [], []
    piece, step = length / PIECES, np.arange(PIECES + 1) * length / PIECES
    for x, y, _, _ in ends:
        radius = max(abs(y) / 2, 1e-3)
        half = math.pi * radius
        out, back = (length - half + x) / 2, (length - half - x) / 2          # the two straight runs
        slack.append(min(out, back))
        if slack[-1] < 0:
            bends.append(None)
            lines.append(None)
            continue
        inside = np.clip(np.minimum(step + piece / 2, out + half) - np.maximum(step - piece / 2, out), 0, piece) / piece
        bends.append(math.copysign(1, y) * inside / radius)
        lines.append(math.copysign(1, y) * np.clip((step[:-1] + piece / 2 - out) / radius, 0, math.pi))
    return {"bend": bends, "lines": lines, "short": [k for k, b in enumerate(bends) if b is None], "bad": [], "slack": np.array(slack)}


@lru_cache(maxsize=4000)
def crossing(ends: Ends, length: float, chain: bool = False) -> dict[str, Any]:
    """The cable at every place of the joint: ``{bend: curvatures (places x points), lines, short: [place, …], bad}``."""
    if chain:
        return _chained(ends, length)
    start = len(ends) // 2
    x, y, first, last = ends[start]
    ways = [_followed(ends, length, begin) for begin in shapes(first, last, (x, y), length) or [None]]
    return max(ways, key=lambda way: (len(way["bad"]), max((float(np.abs(b).max()) for b in way["bend"] if b is not None), default=0.0)))    # it may lie either way: the worse one


def _followed(ends: Ends, length: float, begin: np.ndarray | None) -> dict[str, Any]:
    start = len(ends) // 2
    bends: list[Any] = [None] * len(ends)
    lines: list[Any] = [None] * len(ends)
    short, bad = [], []
    for order in (range(start, len(ends)), range(start - 1, -1, -1)):
        near = begin
        for k in order:
            x, y, first, last = ends[k]
            found = shapes(first, last, (x, y), length, near)
            if not found:
                (short if found is None else bad).append(k)
                near = None
                continue
            near = found[0]
            bends[k], lines[k] = _bend(first, last, near) / length, near
    return {"bend": bends, "lines": lines, "short": sorted(short), "bad": sorted(bad), "slack": length - np.array([math.hypot(x, y) for x, y, _, _ in ends])}


def turning(angles: Iterable[float], least: float = 0.5) -> list[tuple[float, float, float]]:
    """The cycles in a movement, counted by rainflow: ``(low, high, how many: 1 or 0.5)``. Shaking below ``least`` is left out."""
    ends: list[float] = []
    for a in angles:
        if len(ends) >= 2 and (ends[-1] - ends[-2]) * (a - ends[-1]) >= 0:
            ends[-1] = a
        elif not ends or abs(a - ends[-1]) >= least:
            ends.append(a)
    out, stack = [], []
    for a in ends:
        stack.append(a)
        while len(stack) >= 3 and abs(stack[-1] - stack[-2]) >= abs(stack[-2] - stack[-3]):
            low, high = sorted(stack[-3:-1])
            if len(stack) == 3:
                out.append((low, high, 0.5))
                stack.pop(0)
            else:
                out.append((low, high, 1.0))
                del stack[-3:-1]
    return out + [(min(a, b), max(a, b), 0.5) for a, b in zip(stack, stack[1:])]


def curvature(found: dict[str, Any], places: np.ndarray, at: float) -> np.ndarray | None:
    """How the cable is bent with the joint at ``at``; None when it is pulled tight there."""
    x = float(np.clip(np.interp(at, places, np.arange(len(places))), 0, len(places) - 1))
    k = min(int(x), len(places) - 2)
    a, b = found["bend"][k], found["bend"][k + 1]
    part = x - k
    if (a is None and b is None) or found["slack"][k] + (found["slack"][k + 1] - found["slack"][k]) * part <= 0:
        return None
    return b if a is None else a if b is None else a + (b - a) * part


def wear(found: dict[str, Any], places: np.ndarray, moves: Iterable[tuple[float, float, float]], wire: dict[str, Any], grip: float) -> float:
    """The part of its life that these movements take, at the point of the cable that suffers most (1: strands crack)."""
    thick, total = acting(wire, grip), np.zeros(PIECES + 1)
    for low, high, many in moves:
        # a bend that rolls along the cable passes a point on the way: straight, bent, straight are two cycles and not none
        on_way = [low, *(float(p) for p in places if low < p < high), high]
        bent = [curvature(found, places, at) for at in on_way]
        if any(b is None for b in bent):
            return math.inf
        rows = np.array(bent)
        widest = rows.max(axis=0) - rows.min(axis=0)
        passes = np.abs(np.diff(rows, axis=0)).sum(axis=0) / np.maximum(widest, 1e-12)
        total += many * np.maximum(passes, 1) / cycles(thick * widest / 2)
    return float(total.max())


def reach(ends: Ends, chain: bool = False) -> float:
    """The longest straight way between the clamps: a shorter cable is pulled. In a chain the half circle comes on top."""
    if chain:
        return max(abs(x) + math.pi * abs(y) / 2 for x, y, _, _ in ends)
    return max(math.hypot(x, y) for x, y, _, _ in ends)


def _tight(found: dict[str, Any], places: np.ndarray) -> tuple[float, float] | None:
    """Between which places of the joint the cable is pulled."""
    fine = np.linspace(places[0], places[-1], 400)
    pulled = fine[np.interp(fine, places, found["slack"]) <= 0]
    return (float(pulled[0]), float(pulled[-1])) if len(pulled) else None


def judged(ends: Ends, places: np.ndarray, length: float, moves: Sequence[tuple[float, float, float]], wire: dict[str, Any], grip: float | None = None, chain: bool = False) -> dict[str, Any]:
    """``{radius, at, cycles: (fewest, likely, most), short}``: the smallest radius over the whole travel, where the joint is then,
    and how often the movement can be made. ``short`` is by how much the cable is too short (mm), else 0."""
    found = crossing(ends, round(length, 3), chain)
    tight = [(float(np.abs(b).max()), k) for k, b in enumerate(found["bend"]) if b is not None]
    most, k = max(tight) if tight else (math.inf, 0)
    grips = GRIPS if grip is None else (grip, grip, grip)
    likely, best, least = (min(FOREVER, 1 / w) if (w := wear(found, places, moves, wire, g)) > 0 else FOREVER for g in (grips[1], grips[0], grips[2]))
    return {"radius": 0.0 if found["short"] else 1 / most if most else math.inf, "at": float(places[found["short"][0] if found["short"] else k]), "cycles": (least, likely, best),
            "short": max(0.0, reach(ends, chain) - length) if found["short"] else 0.0, "tight": _tight(found, places), "bad": bool(found["bad"])}


LENGTHS = (1.03, 1.06, 1.1, 1.15, 1.2, 1.3, 1.4, 1.55, 1.7, 1.9, 2.2, 2.6)


@lru_cache(maxsize=1000)
def lengths(ends: Ends, places: tuple[float, ...], moves: tuple[tuple[float, float, float], ...], wire: str, grip: float | None = None, chain: bool = False) -> tuple[tuple[float, dict[str, Any]], ...]:
    """The same joint with shorter and longer cables: ``((length, judged), …)``."""
    far, at = max(reach(ends, chain), 5.0), np.array(places)
    return tuple((length, judged(ends, at, length, moves, WIRES[wire], grip, chain)) for length in (float(math.ceil(far * k)) for k in LENGTHS))


def best_length(ends: Ends, places: tuple[float, ...], moves: tuple[tuple[float, float, float], ...], wire: str, grip: float | None = None, chain: bool = False) -> float:
    """The shortest cable that is good for :data:`ENOUGH` cycles and nowhere bent tighter than the rule. If there is none: the
    one that is bent least of those that last, else the one that lasts longest. More slack is only in the way."""
    if chain:
        return float(math.ceil(reach(ends, True) + 10))          # its radius is that of the chain: more of it only lies there
    rows = [(length, r["cycles"][1], r["radius"]) for length, r in lengths(ends, places, moves, wire, grip) if not r["bad"] and not r["short"]]
    if not rows:
        return float(math.ceil(reach(ends) * 1.3))
    lasting = [row for row in rows if row[1] >= ENOUGH]
    if not lasting:
        return max(rows, key=lambda row: row[1])[0]
    return next((row for row in lasting if row[2] >= RULE * thickness(WIRES[wire])), max(lasting, key=lambda row: row[2]))[0]


def grip_of_test(wire: dict[str, Any], radius: float, counted: float) -> float:
    """What ``grip`` is, from a bending test: a wire bent to ``radius`` one way and the other until it broke after so many cycles."""
    low, high = 0.0, 1.0
    for _ in range(50):
        middle = (low + high) / 2
        low, high = (middle, high) if float(cycles(acting(wire, middle) / radius)) > counted else (low, middle)
    return (low + high) / 2
