"""The cables of a mechanism: what runs over its joints, how long each piece has to be, how it is bent and when it breaks.

A row of ``leads`` in a mechanism (mechanism.py) is one cable, or many::

    {name: "knee_lead", count: 4, wire: "servo-26", cores: 3, feeds: "knee", grip, end: "MG996R servo",
     path: [{link: "body", at: [x, y, z], way: [x, y, z], length}, …]}

``path`` names the places where the cable is held (a plug, a clamp, a cable tie): on which link, where (from the joint of the
link) and which way the cable runs there. ``length`` is the free cable from there to the next place; empty, a good length is
taken: between two links that a joint moves the shortest that lasts (flexlife.best_length), else the straight way and a
little more. Links of a row go with cables of a row as links go with links: the first with the first; ``side_2`` is one of them alone.

Two places that follow each other may be moved against each other by **one** joint. The cable has to cross a hinge beside
its axis; a cable that runs along the axis is twisted, and that is not reckoned here.

``feeds`` is the link whose drive has its current from this cable: when the copper has cracked, that drive is limp.
``end`` is what the cable goes to and ``start`` where it comes from (the servo driver or the sensor inputs, if it is empty), for the
wiring diagram and the parts list. ``plug`` at a place draws a connector there: ``dupont`` (one row of 2.54 mm) or ``xt60``. ``wear`` of the mechanism makes the cables age so many times faster, so that a run of seconds shows what takes weeks.
``work_low``, ``work_high`` and ``pace`` of a link say between which places it goes to and fro, and how often a minute.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Sequence

import numpy as np

from . import flexlife
from .gui import partmath
from .gui.builder import BuilderError, _identifier

BROKEN = 1.0
PLUGS = ("", "dupont", "xt60", "ffc")


def written_out(doc: dict[str, Any], names: dict[str, float], stands: dict[str, list[str]], by: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The cables in numbers, one entry for each: with ``sections``, the pieces between two places that hold them."""
    from .mechanism import _three
    out: list[dict[str, Any]] = []
    for row in doc.get("leads") or []:
        name = _identifier(row.get("name"), "a cable's name")
        many = partmath.count_of(row, names, name)
        wire = str(row.get("wire") or "servo-26")
        if wire not in flexlife.WIRES:
            raise BuilderError(f"{name}: there is no wire {wire!r}; there are {', '.join(flexlife.WIRES)}")
        if len(row.get("path") or []) < 2:
            raise BuilderError(f"{name}: a cable needs two places that hold it, at least")

        def link_of(which: str, k: int, what: str) -> str:
            if which not in stands and any(which in group for group in stands.values()):
                return which                                     # one of many: side_2
            if which not in stands:
                raise BuilderError(f"{what}: there is no link {which!r}")
            mine = stands[which]
            if len(mine) > 1 and len(mine) != many:
                raise BuilderError(f"{what}: {many} cables go to {len(mine)} {which}: they must be as many")
            return mine[k - 1 if len(mine) > 1 else 0]
        for k in range(1, many + 1):
            one = f"{name}_{k}" if row.get("count") not in (None, "", 1) else name
            if any(o["name"] == one for o in out):
                raise BuilderError(f"two cables are called {one}")
            scope = {**names, "i": float(k), "n": float(many)}
            number = lambda key, given, low: None if given.get(key) in (None, "") else _least(partmath.evaluate(given[key], scope, f"{one}, {key}"), low, f"{one}, {key}")      # noqa: E731,B023
            path = [{"link": link_of(str(p.get("link") or ""), k, f"{one}, place {j}"), "at": _three(p.get("at"), scope, f"{one}, place {j}"), "way": _three(p.get("way"), scope, f"{one}, way at place {j}"), "plug": _plug(p, f"{one}, place {j}"),
                     "length": number("length", p, 1)} for j, p in enumerate(row["path"], 1)]
            cable = {"name": one, "row": name, "wire": wire, "cores": int(number("cores", row, 1) or 3), "grip": number("grip", row, 0), "bend": bool(row.get("bend")), "end": str(row.get("end") or ""), "start": str(row.get("start") or ""),
                     "feeds": link_of(str(row["feeds"]), k, f"{one}, feeds") if row.get("feeds") else "", "path": path}
            if cable["grip"] is not None and cable["grip"] > 1:
                raise BuilderError(f"{one}, grip: from 0 (the strands slide) to 1 (like solid copper)")
            cable["sections"] = [_section(cable, j, a, b, by) for j, (a, b) in enumerate(zip(path, path[1:]), 1)]
            out.append(cable)
    return out


def _plug(place: dict[str, Any], what: str) -> str:
    plug = str(place.get("plug") or "")
    if plug not in PLUGS:
        raise BuilderError(f"{what}: there is no plug {plug!r}; there are {', '.join(PLUGS[1:])}")
    return plug


def _least(value: float, low: float, what: str) -> float:
    if value < low:
        raise BuilderError(f"{what} is {value:g}; it must be at least {low:g}")
    return value


def _over(a: str, b: str, by: dict[str, dict[str, Any]]) -> tuple[list[str], list[str]]:
    """The links from a and from b up to the one that carries both, that one left out."""
    def up(link: str) -> list[str]:
        out = [link]
        while by[out[-1]]["parent"]:
            out.append(by[out[-1]]["parent"])
        return out
    left, right = up(a), up(b)
    return [q for q in left if q not in right], [q for q in right if q not in left]


def _pose(link: dict[str, Any], place: float) -> tuple[np.ndarray, np.ndarray]:
    from .mechanism import AXES, _about, rotation
    turn, at = rotation(link["turn"]), np.array(link["at"], dtype=float)
    axis = AXES.index(link["axis"])
    if link["joint"] == "hinge":
        return turn @ _about(axis, place), at
    return turn, at + turn[:, axis] * place if link["joint"] == "slide" else at


def laid(p: np.ndarray, v: np.ndarray, q: np.ndarray, w: np.ndarray, pieces: int = 24) -> np.ndarray:
    """A cable between two places that do not move against each other: a smooth curve that leaves and arrives as it is held (cables3d.js draws the same)."""
    far = float(np.linalg.norm(q - p))
    a, b = (far * x / float(np.linalg.norm(x)) if np.any(x) else q - p for x in (v, w))
    t = np.linspace(0, 1, pieces + 1)[:, None]
    return (2 * t**3 - 3 * t**2 + 1) * p + (t**3 - 2 * t**2 + t) * a + (3 * t**2 - 2 * t**3) * q + (t**3 - t**2) * b


def _section(cable: dict[str, Any], number: int, a: dict[str, Any], b: dict[str, Any], by: dict[str, dict[str, Any]]) -> dict[str, Any]:
    what = f"{cable['name']}, from place {number} to {number + 1}"
    left, right = _over(a["link"], b["link"], by)
    moving = [q for q in left + right if by[q]["joint"] != "fixed"]
    if len(moving) > 1:
        raise BuilderError(f"{what}: {len(moving)} joints move between them ({', '.join(moving)}). Hold the cable once between two joints")
    if moving and by[moving[0]]["joint"] == "free":
        raise BuilderError(f"{what}: {moving[0]} is free, a cable cannot follow it")

    def seen(chain: list[str], point: dict[str, Any], place: float) -> tuple[np.ndarray, np.ndarray]:
        """Where the point is and which way it looks, from the link that carries both."""
        at, way = np.array(point["at"], dtype=float), np.array(point["way"], dtype=float)
        for q in chain:
            turned, stands = _pose(by[q], place)
            at, way = stands + turned @ at, turned @ way
        return at, way
    if not moving:
        (p, v), (q, w) = seen(left, a, 0), seen(right, b, 0)
        far = float(np.linalg.norm(q - p))
        length = a["length"] if a["length"] is not None else math.ceil(max(far * 1.05 + 2, float(np.linalg.norm(np.diff(laid(p, v, q, w), axis=0), axis=1).sum())))
        if length < far:
            raise BuilderError(f"{what}: the cable is {length:g} mm, but the way is {far:.0f} mm")
        return {"joint": "", "length": float(length), "given": a["length"] is not None}
    joint = by[moving[0]]
    for point in (a, b):
        if not any(point["way"]):
            raise BuilderError(f"{what}: which way does the cable run where it is held?")
    if joint["low"] is None:
        raise BuilderError(f"{what}: {joint['name']} turns without end. Give it a lowest and a highest place, or a slip ring instead of a cable")
    places = tuple(float(v) for v in np.linspace(joint["low"], joint["high"], flexlife.PLACES))
    # seen from the first clamp: the plane square to a hinge, or for a slide the plane it moves in
    on_left = moving[0] in left
    below = left[left.index(moving[0]) + 1:] if on_left else right[right.index(moving[0]) + 1:]
    from .mechanism import AXES
    carrier, bare = np.eye(3), _pose(joint, 0.0)[0]
    for q in below:
        carrier = _pose(by[q], 0.0)[0] @ carrier
    axis = (carrier @ bare)[:, AXES.index(joint["axis"])]
    first = [seen(left, a, p) for p in places]
    last = [seen(right, b, p) for p in places]
    if joint["joint"] == "slide":                       # the plane that the slide and the way of the cable make
        side = np.cross(axis, first[0][1])
        axis = side / np.linalg.norm(side) if np.linalg.norm(side) > 1e-6 else np.cross(axis, [0.0, 0.0, 1.0] if abs(axis[2]) < 0.9 else [1.0, 0.0, 0.0])
    axis = axis / np.linalg.norm(axis)
    u = np.cross([0.0, 1.0, 0.0] if abs(axis[1]) < 0.9 else [0.0, 0.0, 1.0], axis)
    u = u / np.linalg.norm(u)
    v = np.cross(axis, u)
    ends, off, before = [], 0.0, None
    for (p, w), (q, z) in zip(first, last):
        for way in (w, z):
            if abs(float(way @ axis)) > 0.5 * float(np.linalg.norm(way)):
                raise BuilderError(f"{what}: the cable runs along the axis of {joint['name']} there. It would be twisted, which is not reckoned: let it cross beside the axis")
        d, off = q - p, max(off, abs(float((q - p) @ axis)))
        one, two = (math.atan2(float(way @ v), float(way @ u)) for way in (w, z))
        # turned so that the first clamp looks along x: what is alike is reckoned once
        c, s, x, y = math.cos(one), math.sin(one), float(d @ u), float(d @ v)
        turn = two - one
        turn -= 2 * math.pi * round((turn - (before if before is not None else 0.0)) / (2 * math.pi))
        before = turn
        ends.append((c * x + s * y, -s * x + c * y, turn))
    middle = ends[len(ends) // 2][2]                    # the short way round, in the middle of the travel
    whole = 2 * math.pi * round(middle / (2 * math.pi))
    flip = -1.0 if ends[-1][2] < ends[0][2] or (ends[-1][2] == ends[0][2] and ends[0][1] < 0) else 1.0      # left and right are alike too
    ends = tuple((round(x, 3) + 0.0, round(flip * y, 3) + 0.0, 0.0, round(flip * (t - whole), 6) + 0.0) for x, y, t in ends)
    low, high = (joint[key] if joint[key] is not None else joint[end] for key, end in (("work_low", "low"), ("work_high", "high")))
    low, high = max(min(low, high), joint["low"]), min(max(low, high), joint["high"])
    moves = ((low, high, 1.0),) if high - low > 1e-6 else ()
    whole_way = np.eye(3)                                # how the link of the first clamp is turned, seen from the one that carries both
    for q in left:
        whole_way = _pose(by[q], 0.0)[0] @ whole_way
    length = a["length"]
    if length is None:
        length = flexlife.best_length(ends, places, moves, cable["wire"], cable["grip"])
        length = math.ceil(math.hypot(length, off))
    flat = math.sqrt(max(length ** 2 - off ** 2, 1e-6))        # what is left of it in the plane
    return {"joint": joint["name"], "row": joint["row"], "unit": "deg" if joint["joint"] == "hinge" else "mm", "length": float(length), "given": a["length"] is not None, "flat": round(flat, 3), "off": off,
            "ends": ends, "places": places, "moves": moves, "pace": joint["pace"], "axis": flip * (whole_way.T @ axis)}


# -- the picture -----------------------------------------------------------------------------------------------------------------------
def view(plan: dict[str, Any], rest: dict[str, tuple[str, np.ndarray, np.ndarray]]) -> dict[str, Any]:
    """The cables for the 3-D body (static/cables3d.js), in its millimetres at rest: ``{cables, bends}``. ``rest`` says for each link
    which joint of the body carries it, how it is turned and where it is. A bend is the shape of a cable at every place of its joint:
    the directions of its pieces in thousandths of a radian, from the first clamp; None where it is pulled tight."""
    from .gui.jointcables import conductors
    if not plan["leads"]:
        return {}
    bends: list[Any] = []
    known: dict[Any, int] = {}
    held: dict[Any, list[str]] = {}                      # what is tied down at one place lies side by side
    for cable in plan["leads"]:
        for p in cable["path"]:
            held.setdefault((p["link"], *(round(v, 1) for v in p["at"])), []).append(cable["name"])
    out = []
    for cable in plan["leads"]:
        places, before = [], None
        for j, p in enumerate(cable["path"]):
            rides, turned, at = rest[p["link"]]
            way = turned @ np.array(p["way"], dtype=float)
            way = way / (float(np.linalg.norm(way)) or 1.0)
            joint = next((s for s in cable["sections"][max(0, j - 1):j + 1] if s["joint"]), None)
            if joint is not None:                        # a flat cable is bent over its flat side
                across = rest[cable["path"][cable["sections"].index(joint)]["link"]][1] @ joint["axis"]
            else:
                across = np.cross(way, [1.0, 0.0, 0.0] if abs(way[0]) < 0.9 else [0.0, 1.0, 0.0])
            across = across - way * float(across @ way)
            across = across / (float(np.linalg.norm(across)) or 1.0)
            if before is not None and float(across @ before) < 0:
                across = -across
            before = across
            others = held[(p["link"], *(round(v, 1) for v in p["at"]))]
            places.append({"rides": rides, "at": _short(at + turned @ np.array(p["at"])), "way": _short(way, 4), "across": _short(across, 4), "lane": others.index(cable["name"]) - (len(others) - 1) / 2,
                           **({"plug": p["plug"]} if p["plug"] else {}), **({"tied": True} if others[0] == cable["name"] and not p["plug"] and 0 < j < len(cable["path"]) - 1 else {}), "many": len(others)})
        sections = []
        for j, s in enumerate(cable["sections"]):
            if not s["joint"]:
                sections.append({})
                continue
            key = (s["ends"], round(s["flat"], 3))
            if key not in known:
                known[key] = len(bends)
                bends.append([None if t is None else [round(1000 * float(a)) for a in t] for t in flexlife.crossing(*key)["lines"]])
            sections.append({"pin": f"{s['joint']}_{'angle' if s['unit'] == 'deg' else 'position'}", "from": s["places"][0], "to": s["places"][-1], "bend": known[key], "length": s["flat"],
                             "axis": _short(rest[cable["path"][j]["link"]][1] @ s["axis"], 4)})
        out.append({"name": cable["name"], "thick": flexlife.WIRES[cable["wire"]].get("pitch") or flexlife.WIRES[cable["wire"]]["outer"], "colors": [c for _, _, c in conductors(cable)], "places": places, "sections": sections,
                    "feeds": cable["feeds"], "wears": any(s["joint"] for s in cable["sections"])})
    return {"cables": out, "bends": bends}


def _short(v: Any, digits: int = 2) -> list[float]:
    return [round(float(c), digits) + 0.0 for c in v]


# -- what the editor is told ---------------------------------------------------------------------------------------------------------
def report(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Every place where a cable crosses a joint: its length, what it needs, its smallest radius, its life, and what is wrong."""
    out = []
    for cable in plan["leads"]:
        wire = flexlife.WIRES[cable["wire"]]
        for number, s in enumerate(cable["sections"], 1):
            if not s["joint"]:
                continue
            places = np.array(s["places"])
            now = flexlife.judged(s["ends"], places, s["flat"], s["moves"], wire, cable["grip"])
            others = flexlife.lengths(s["ends"], s["places"], s["moves"], cable["wire"], cable["grip"])
            good = math.ceil(math.hypot(flexlife.best_length(s["ends"], s["places"], s["moves"], cable["wire"], cable["grip"]), s["off"]))
            seen = flexlife.crossing(s["ends"], round(s["flat"], 3))
            lines = [None if t is None else [[round(float(c), 1) for c in p] for p in flexlife.points(t, s["flat"])] for t in seen["lines"]]
            hours = [n / s["pace"] / 60 for n in now["cycles"]] if s["pace"] else None
            needs = flexlife.reach(s["ends"])
            item = {"cable": cable["name"], "row": cable["row"], "section": number, "joint": s["joint"], "over": s["row"], "unit": s["unit"], "wire": wire["name"], "length": s["length"], "given": s["given"],
                    "needs": round(math.hypot(needs, s["off"]), 1), "good": float(good), "radius": round(now["radius"], 1) if math.isfinite(now["radius"]) else None, "at": round(now["at"], 1), "rule": flexlife.RULE * wire["outer"],
                    "cycles": [float(f"{n:.3g}") for n in now["cycles"]], "hours": hours and [float(f"{n:.3g}") for n in hours], "work": [s["moves"][0][0], s["moves"][0][1]] if s["moves"] else None,
                    "lines": [lines[0], lines[len(lines) // 2], lines[-1]], "short": round(now["short"], 1),
                    "curve": [[math.hypot(length, s["off"]), None if r["short"] else round(r["radius"], 1), float(f"{r['cycles'][1]:.3g}")] for length, r in others if not r["bad"]]}
            item["state"], item["said"] = _said(item, now)
            out.append(item)
    return out


def _said(item: dict[str, Any], now: dict[str, Any]) -> tuple[str, str]:
    sign = "°" if item["unit"] == "deg" else " mm"
    if item["short"]:
        return "short", f"{item['short']:g} mm too short: pulled tight with {item['joint']} {_between(now['tight'], sign)}. It needs {item['needs']:g} mm at least, {item['good']:g} mm to last"
    if now["bad"]:
        return "tight", "no smooth shape was found for it: change where it is held, or its length"
    if item["cycles"][1] < 1e5:
        return "tight", f"bent to {item['radius']:g} mm; its strands crack after about {_many(item['cycles'][1])} movements" + ("" if item["good"] == item["length"] else f". {item['good']:g} mm would last longer")
    if item["radius"] is not None and item["radius"] < item["rule"]:
        return "rule", f"bent to {item['radius']:g} mm: under the usual {item['rule']:g} mm for a cable that moves, but its strands are fine enough"
    return "good", ""


def _between(range_: tuple[float, float] | None, sign: str) -> str:
    low, high = range_ or (0.0, 0.0)
    return f"at {low:.0f}{sign}" if high - low < 1.5 else f"between {low:.0f}{sign} and {high:.0f}{sign}"


def _many(n: float) -> str:
    return f"{n:,.0f}" if n < 10 else f"{float(f'{n:.2g}'):,.0f}"


def warnings(cables: list[dict[str, Any]]) -> list[str]:
    """In words, once for all that are alike."""
    alike: dict[tuple[str, str], list[str]] = {}
    for item in cables:
        if item["state"] in ("short", "tight"):
            row = item["said"].replace(item["joint"], "its joint")
            alike.setdefault((item["row"], row), []).append(f"{item['cable']} over {item['joint']}")
    return [f"{names[0]}{f' and {len(names) - 1} more like it' if len(names) > 1 else ''}: {said}" for (_, said), names in alike.items()]


# -- in a run ------------------------------------------------------------------------------------------------------------------------
def outputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    over = [c for c in plan["leads"] if any(s["joint"] for s in c["sections"])]
    return [{"name": f"{c['name']}_left", "unit": "%"} for c in over] + [{"name": f"{c['name']}_bend", "unit": "mm"} for c in over if c["bend"]]


class Wear:
    """How worn the cables are while the mechanism moves. For each crossing three numbers: where the joint last turned back,
    how far it has gone since, and the part of the life that is used."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self.wear = plan["wear"]
        self.over = [(c, s) for c in plan["leads"] for s in c["sections"] if s["joint"]]
        self.size = 3 * len(self.over)
        self.at = [np.array(s["places"]) for _, s in self.over]
        self.shapes = [flexlife.crossing(s["ends"], round(s["flat"], 3)) for _, s in self.over]
        self.cables = {c["name"]: [k for k, (o, _) in enumerate(self.over) if o["name"] == c["name"]] for c, _ in self.over}

    def begin(self, angle: Callable[[str], float]) -> list[float]:
        return [v for _, s in self.over for v in (angle(s["joint"]), angle(s["joint"]), 0.0)]

    def step(self, worn: Sequence[float], angle: Callable[[str], float]) -> list[float]:
        out: list[float] = []
        for k, (cable, s) in enumerate(self.over):
            back, far, used = worn[3 * k:3 * k + 3]
            now = angle(s["joint"])
            grip = flexlife.GRIPS[1] if cable["grip"] is None else cable["grip"]
            if (far - back) * (now - far) >= 0:
                far = now
            elif abs(now - far) > 0.5:
                if abs(far - back) > 0.5:
                    used += self.wear * min(1e9, flexlife.wear(self.shapes[k], self.at[k], [(min(back, far), max(back, far), 0.5)], flexlife.WIRES[cable["wire"]], grip))
                back, far = far, now
            if self.shapes[k]["short"] and flexlife.curvature(self.shapes[k], self.at[k], now) is None:
                used = max(used, BROKEN)                          # pulled off, no matter how new it is
            out += [back, far, used]
        return out

    def used(self, worn: Sequence[float], cable: str) -> float:
        return max(worn[3 * k + 2] for k in self.cables[cable])

    def dead(self, worn: Sequence[float]) -> list[str]:
        return [c["feeds"] for c in {o["name"]: o for o, _ in self.over}.values() if c["feeds"] and self.used(worn, c["name"]) >= BROKEN]

    def read(self, worn: Sequence[float], angle: Callable[[str], float]) -> dict[str, float]:
        out = {f"{name}_left": 100 * max(0.0, 1 - self.used(worn, name)) for name in self.cables}
        for k, (cable, s) in enumerate(self.over):
            if cable["bend"]:
                bent = flexlife.curvature(self.shapes[k], self.at[k], angle(s["joint"]))
                radius = 0.0 if bent is None else min(1000.0, 1 / max(float(np.abs(bent).max()), 1e-6))
                out[f"{cable['name']}_bend"] = min(out.get(f"{cable['name']}_bend", 1000.0), radius)
        return out
