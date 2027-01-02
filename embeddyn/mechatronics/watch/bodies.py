"""Every part of a watch as a body: plate, bridges, jewels, barrel, wheels, lever, balance, hands. Made of flat layers, closed, in millimetres.

A part is {"name", "title", "layer", "metal", "shape" (layers or triangles), "places": [(x, y, z, angle)], "turns"}; ``turns`` says what moves it:
("escape", ratio): with the escape wheel; "lever"; "balance"; None: it stands."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon

from ..gears import solids
from ..gears import teeth as involute
from . import teeth
from .design import ARM, PLATE, Watch, Wrong, balance_shape, levels, staff
from .escapement import RAD

LAYERS = {"plate": "Plate", "bridges": "Bridges", "train": "Train", "escapement": "Escapement", "balance": "Balance", "motion": "Hands' wheels", "dial": "Dial and hands", "small": "Jewels and screws"}
PIVOT = 0.07                                                 # mm, radius
GROUND = -PLATE


def disc(r: float, x: float = 0, y: float = 0, hole: float = 0) -> Any:
    one = Polygon(involute.circle(r), [involute.circle(hole)] if hole else [])
    return affinity.translate(one, x, y) if x or y else one


def stack(rows: list[tuple[float, float, Any]]) -> np.ndarray:
    """Flat shapes on each other, from below: [(from, to, shape)] as a closed body."""
    rows = [(a, b, shapely.set_precision(s, solids.GRID)) for a, b, s in rows if b - a > 1e-6]
    made = []
    for a, b, s in rows:
        made += [solids.wall(r, a, r, b) for r in solids.rings(s)]
    nothing = Polygon()
    for below, above in zip([None, *rows], [*rows, None]):
        if below and above and abs(below[1] - above[0]) > 1e-6:
            raise ValueError("the layers of this body do not touch")
        one, two = (below[2] if below else nothing), (above[2] if above else nothing)
        z = below[1] if below else above[0]
        made += [solids.level(shapely.difference(one, two, grid_size=solids.GRID), z, True), solids.level(shapely.difference(two, one, grid_size=solids.GRID), z, False)]
    return solids.sealed(np.concatenate([m for m in made if len(m)]))


def strip(line: np.ndarray, thick: float, z0: float, z1: float) -> np.ndarray:
    """A thin band on its edge along a line: a spring."""
    way = np.gradient(line, axis=0)
    way /= np.linalg.norm(way, axis=1)[:, None]
    side = np.c_[-way[:, 1], way[:, 0]] * thick / 2
    ring = np.concatenate([line - side, (line + side)[::-1]])
    n = len(line)
    tops = []
    for k in range(n - 1):
        a, b, c, d = ring[k], ring[k + 1], ring[2 * n - 2 - k], ring[2 * n - 1 - k]
        tops += [(a, b, c), (a, c, d)]
    flat = np.array(tops)
    return np.concatenate([solids.wall(ring, z0, ring, z1), np.dstack([flat, np.full(flat.shape[:2], z1)]), np.dstack([flat[:, ::-1], np.full(flat.shape[:2], z0)])])


def coiled(watch: Watch, left: float) -> np.ndarray:
    """The line of the mainspring with ``left`` turns to give: some coils lie on the arbor, the others on the wall of the barrel."""
    p, s = watch.p, watch.spring
    e, r0, r1 = p["s_thick"], p["s_arbor"], watch.room
    n = s["down"] + left
    area = p["s_long"] * e / math.pi
    low, high = 0.0, n
    for _ in range(50):                                       # coils on the arbor: all coils together have the spring's length
        x = (low + high) / 2
        used = (r0 + x * e) ** 2 - r0 ** 2 + r1 ** 2 - (r1 - (n - x) * e) ** 2
        low, high = (x, high) if used > area else (low, x)
    inner = (low + high) / 2
    outer = n - inner
    turn = np.linspace(0, n, max(60, int(n * 40)))
    on_arbor, on_wall = r0 + e * (0.5 + turn), r1 - e * (0.5 + n - turn)
    mix = np.clip((turn - inner) / 0.7 + 0.5, 0, 1) if inner > 0.05 and outer > 0.05 else (turn > inner).astype(float)
    mix = mix * mix * (3 - 2 * mix)
    r = np.maximum(on_arbor, r0 + 0.5 * e) * (1 - mix) + on_wall * mix
    return np.c_[r * np.cos(2 * math.pi * turn), r * np.sin(2 * math.pi * turn)]


def crossed(outline: np.ndarray, rim: float, hub: float, hole: float, arms: int) -> Any:
    """A wheel with arms: ``rim`` is the inner radius of its rim."""
    shape = Polygon(outline, [involute.circle(hole)])
    if rim < hub + 0.35:
        return shape
    wide = max(0.18, 0.1 * rim)
    bars = shapely.union_all([LineString([(0, 0), (2 * rim * math.cos(a), 2 * rim * math.sin(a))]).buffer(wide / 2, cap_style="flat") for a in (2 * math.pi * k / arms for k in range(arms))])
    gaps = shapely.difference(disc(rim, hole=hub), bars)
    soft = min(0.12, 0.2 * (rim - hub))
    return shapely.difference(shape, gaps.buffer(-soft).buffer(soft, 6))


def _turn(at: np.ndarray, z: float = 0.0, angle: float = 0.0) -> tuple[float, float, float, float]:
    return float(at[0]), float(at[1]), z, float(angle)


def _feet(watch: Watch, at: dict[str, np.ndarray], radius: float, groups: dict[str, tuple[list[str], int]]) -> dict[str, list[np.ndarray]] | None:
    """Where the bridges stand on the plate, clear of everything that moves. None: there is no room."""
    foot = 0.85
    grid = np.arange(-radius, radius + 0.01, 0.3)
    spots = np.stack(np.meshgrid(grid, grid), -1).reshape(-1, 2)
    spots = spots[np.hypot(*spots.T) < radius - foot - 0.1]
    for _, where, r, _, _ in watch.discs():
        spots = spots[np.hypot(*(spots - at[where]).T) > r + foot + 0.12]
    for q in _pallet_feet(watch, at):
        spots = spots[np.hypot(*(spots - q).T) > foot + 0.75]
    made: dict[str, list[np.ndarray]] = {}
    for name, (pivots, count) in groups.items():
        made[name] = []
        for k in range(count):
            if not len(spots):
                return None
            near = np.min([np.hypot(*(spots - at[q]).T) for q in pivots], axis=0)
            if k:                                            # the second one rather on the other side
                middle = np.mean([at[q] for q in pivots], axis=0)
                a, b = spots - middle, made[name][0] - middle
                near = near + 1.5 * (a @ b) / np.maximum(1e-9, np.linalg.norm(a, axis=1) * max(1e-9, np.linalg.norm(b)))
            made[name].append(spots[int(np.argmin(near))])
            spots = spots[np.hypot(*(spots - made[name][-1]).T) > 2 * foot + 0.3]
    return made


def _pallet_feet(watch: Watch, at: dict[str, np.ndarray]) -> list[np.ndarray]:
    return [at["foot_a"], at["foot_b"]]


def stands(watch: Watch) -> dict[str, Any]:
    """The radius of the plate, the feet of the bridges, and where 12 o'clock is."""
    at = watch.places()
    need = max(float(np.hypot(*at[where])) + r for _, where, r, _, _ in watch.discs()) + 0.35
    need = max(need, *(float(np.hypot(*q)) + 0.8 for q in _pallet_feet(watch, at)))
    given = watch.p["plate"]
    if given and given < need:
        raise Wrong("plate", f"the parts need a plate of {need:.1f} mm radius at least")
    groups = {"cock": (["balance"], 1), "barrel": (["barrel"], 2), "train": (["center", "third", "fourth", "escape"], 2)}
    radius = given or need
    for _ in range(1 if given else 16):
        feet = _feet(watch, at, radius, groups)
        if feet:
            noon = math.atan2(-at["fourth"][1], -at["fourth"][0])            # the small seconds stand at 6 o'clock
            return {"at": at, "radius": radius, "feet": feet, "noon": noon}
        radius += 0.4
    raise Wrong("plate" if given else "a_third", "the bridges find no place to stand between the wheels: press Arrange, or give the plate a larger radius")


def pile(rows: list[tuple[float, float, Any]]) -> list[tuple[float, float, Any]]:
    return rows


def mesh(part: dict[str, Any]) -> np.ndarray:
    """The triangles of a part, in its own frame."""
    shape = part["shape"]()
    return stack(shape) if isinstance(shape, list) else shape


def angle(part: dict[str, Any], wheel: float, lever: float, balance: float) -> float:
    """How far a part has turned when the escape wheel has gone on by ``wheel`` and lever and balance stand at these angles."""
    t = part["turns"]
    return 0.0 if t is None else lever if t == "lever" else balance if t == "balance" else t[1] * wheel


def moment(watch: Watch, share: float) -> tuple[float, float, float]:
    """(escape wheel, lever, balance) at ``share`` of a swing to and fro, from the balance's left end on, as the amplitude of 270° would have it."""
    lever = watch.lever
    theta = 1.5 * math.pi * math.cos(2 * math.pi * share)
    first = share % 1 < 0.5
    m, table = lever.made, lever.table()
    phi = float(lever.of_balance(theta)) if abs(theta) < m["beta"] else (-m["swing"] if (theta > 0) else m["swing"])
    row = table[0 if first else 1]
    at = np.interp(phi if first else -phi, row["lever"] if first else -row["lever"], row["wheel"])
    return table[0]["start"] + math.floor(share) * 2 * math.pi / lever.teeth + (0 if first else table[0]["whole"]) + float(at), phi, theta


def made(watch: Watch) -> dict[str, Any]:
    """All parts, and what the page needs to move them."""
    p, z = watch.p, levels(watch.p)
    base = stands(watch)
    at, feet, radius, noon = base["at"], base["feet"], base["radius"], base["noon"]
    gamma = p["a_lever"] * RAD - math.pi / 2                                  # the escapement is drawn with the lever straight up
    low, high = z["bridge"]
    rows: list[dict[str, Any]] = []

    def put(name: str, title: str, layer: str, metal: str, shape: Any, places: Any, turns: Any = None, **more: Any) -> None:
        rows.append({"name": name, "title": title, "layer": layer, "metal": metal, "shape": shape, "places": places if isinstance(places, list) else [places], "turns": turns, **more})
    ratio = {"escape": -1.0}                                                 # turns for each turn of the escape wheel, to the left seen from above
    ratio["fourth"] = p["z_escape_p"] / p["z_fourth"]
    ratio["third"] = -ratio["fourth"] * p["z_fourth_p"] / p["z_third"]
    ratio["center"] = -ratio["third"] * p["z_third_p"] / p["z_center"]
    ratio["barrel"] = -ratio["center"] * p["z_center_p"] / p["z_barrel"]
    line = {"center": p["a_barrel"] * RAD + math.pi, "third": p["a_third"] * RAD, "fourth": p["a_fourth"] * RAD, "escape": p["a_escape"] * RAD}

    # -- barrel and mainspring --------------------------------------------------------------------------------------------------------------
    b0, b1 = z["barrel"]
    arbor, out = p["s_arbor"], watch.barrel_r
    outline = Polygon(teeth.wheel(p["z_barrel"], p["z_center_p"], p["m_barrel"]))
    small = min(0.6 * arbor, 0.9)
    floor, top = b0 + 0.18, b1 - 0.18
    toothed = z["barrel_teeth"][1]
    bore = disc(small + 0.02)
    well = disc(watch.room)
    put("barrel", "Barrel", "train", "brass", lambda: pile([(b0, floor, outline.difference(bore)), (floor, toothed, outline.difference(well)), (toothed, top, disc(out, hole=watch.room))]), _turn(at["barrel"]), ("escape", ratio["barrel"]))
    put("barrel-cover", "Cover of the barrel", "train", "brass", lambda: pile([(top, b1, disc(out, hole=small + 0.02))]), _turn(at["barrel"]), ("escape", ratio["barrel"]), clear=True)
    square = Polygon([(s * 0.62 * small, t * 0.62 * small) for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    put("barrel-arbor", "Arbor of the barrel, wound with a key", "train", "steel", lambda: pile([(-0.6, floor + 0.02, disc(small)), (floor + 0.02, top - 0.02, disc(arbor - 0.5 * p["s_thick"])), (top - 0.02, high + 0.02, disc(small)), (high + 0.02, high + 1.1, square)]), _turn(at["barrel"]))
    left = p["wound"] / 100 * watch.spring["turns"]
    put("mainspring", "Mainspring", "train", "spring", lambda: strip(coiled(watch, left), 0.72 * p["s_thick"], floor + 0.05, floor + 0.05 + p["s_wide"]), _turn(at["barrel"]), ("escape", ratio["barrel"]), bought=True, state=round(left, 3), note=f"{p['s_wide']:g} × {p['s_thick']:g} × {p['s_long']:g} mm")
    saw = 0.62 * out
    count = 36
    spots = [(r * math.cos(a), r * math.sin(a)) for k in range(count) for a, r in ((2 * math.pi * k / count, 0.9 * saw), (2 * math.pi * (k + 0.96) / count, saw))]
    put("ratchet", "Ratchet wheel", "bridges", "steel", lambda: pile([(high + 0.05, high + 0.3, Polygon(spots).difference(square.buffer(0.02, join_style="mitre")))]), _turn(at["barrel"]))
    to = feet["barrel"][0] - at["barrel"]
    step = 2 * math.pi / count
    tip = math.floor((math.atan2(to[1], to[0]) - 0.4) / step) * step + 0.96 * step
    post = np.array([math.cos(tip + 0.42), math.sin(tip + 0.42)]) * (saw + 0.55)
    nose = [np.array([math.cos(tip + 0.02 / saw), math.sin(tip + 0.02 / saw)]) * r for r in (0.915 * saw, 0.99 * saw)]
    click = shapely.union_all([Point(*post).buffer(0.45, 24), Polygon([*nose, post + 0.4 * post / np.linalg.norm(post), post - 0.1 * post / np.linalg.norm(post)]).buffer(0)]).difference(shapely.union_all([Point(*post).buffer(0.2, 24), Point(0, 0).buffer(0.9 * saw + 0.01, 64)]))
    click = max(shapely.get_parts(click.difference(Polygon(spots).buffer(0.008))), key=lambda g: g.area)
    put("click", "Click: it holds the ratchet wheel", "bridges", "steel", lambda: pile([(high + 0.05, high + 0.3, click)]), _turn(at["barrel"]))

    # -- the train -------------------------------------------------------------------------------------------------------------------------------
    train = {"center": ("z_center_p", "z_barrel", "m_barrel", "z_center", "z_third_p", "m_center", "barrel", -1), "third": ("z_third_p", "z_center", "m_center", "z_third", "z_fourth_p", "m_third", "center", 1),
             "fourth": ("z_fourth_p", "z_third", "m_third", "z_fourth", "z_escape_p", "m_fourth", "third", -1), "escape": ("z_escape_p", "z_fourth", "m_fourth", None, None, None, "fourth", 1)}
    called = {"center": "Centre", "third": "Third", "fourth": "Fourth", "escape": "Escape"}
    for name, (leaves, by, m, wheel, mate, mw, _, way) in train.items():
        thin = watch.arbor(name)
        q0, q1 = z[f"{name}_p"]
        phase = teeth.follow(p[by], p[leaves], line[name], 0.0, way)
        pin = Polygon(teeth.pinion(p[leaves], p[by], p[m]))
        pivot = 0.25 if name == "center" else min(PIVOT, 0.6 * thin)
        foot = {"center": [(-PLATE - 2.1, 0.0, disc(pivot))], "fourth": [(-PLATE - 1.52, 0.0, disc(pivot))]}.get(name, [(-0.3, 0.0, disc(pivot))])
        put(f"{name}-pinion", f"{called[name]} pinion and arbor", "train", "steel", lambda foot=foot, thin=thin, pin=pin, q0=q0, q1=q1, pivot=pivot: pile([*foot, (0.0, q0, disc(thin)), (q0, q1, pin), (q1, low - 0.03, disc(thin)), (low - 0.03, low + 0.3, disc(pivot))]), _turn(at[name], 0, phase), ("escape", ratio[name]), teeth=p[leaves], module=p[m])
        if wheel:
            w0, w1 = z[name]
            far = p[mw] * (p[wheel] / 2 - teeth.leaf(p[mate]) / 2 - teeth.CLEAR)
            inside = w0 > q1 or w1 < q0
            hole = (thin if inside else teeth.radius(p[by], p[leaves], p[m])[1]) + 0.004
            shape = crossed(teeth.wheel(p[wheel], p[mate], p[mw]), far - max(0.18, 1.6 * p[mw]), hole + 0.35, hole, 5 if p[wheel] > 90 else 4)
            put(f"{name}-wheel", f"{called[name]} wheel", "train", "brass", lambda shape=shape, w0=w0, w1=w1: pile([(w0, w1, shape)]), _turn(at[name]), ("escape", ratio[name]), teeth=p[wheel], module=p[mw])

    # -- escapement -------------------------------------------------------------------------------------------------------------------------------
    lever, far = watch.lever, watch.lever.made["far"]
    e0, e1 = z["escape"]
    hole = watch.arbor("escape") + 0.004
    cut = crossed(lever.wheel(), lever.r * (1 - min(0.3, 4.2 / lever.teeth)) - 0.17, hole + 0.28, hole, 4)
    put("escape-wheel", "Escape wheel", "escapement", "steel", lambda: pile([(e0, e1, cut)]), _turn(at["escape"], 0, gamma), ("escape", -1.0), teeth=p["z_escape"])
    v0, v1 = z["lever"]
    body = affinity.translate(lever.lever(), 0, -far).difference(disc(0.124))
    body = max(shapely.get_parts(body), key=lambda g: g.area)
    put("lever", "Lever", "escapement", "steel", lambda: pile([(v0, v1, body)]), _turn(at["pallets"], 0, gamma), "lever")
    for name, stone in zip(("entry", "exit"), lever.stones()):
        stone = affinity.translate(stone, 0, -far)
        put(f"{name}-stone", f"{name.capitalize()} stone", "escapement", "ruby", lambda stone=stone: pile([(v0 - 0.02, v1 + 0.03, stone)]), _turn(at["pallets"], 0, gamma), "lever")
    g0, g1 = z["pallet_bridge"]
    put("lever-arbor", "Arbor of the lever", "escapement", "steel", lambda: pile([(-0.3, 0.0, disc(PIVOT)), (0.0, g0 - 0.03, disc(0.12)), (g0 - 0.03, g1, disc(PIVOT))]), _turn(at["pallets"]), "lever")

    # -- balance ------------------------------------------------------------------------------------------------------------------------------------
    r0, r1 = z["balance"]
    s0, s1 = z["roller"]
    h0, h1 = z["hairspring"]
    thick, pivot = staff(p), p["b_pivot"] / 2
    ring = Point(0, 0).buffer(p["b_r"], 96).difference(Point(0, 0).buffer(p["b_r"] - p["b_wide"], 96))
    thin = min(ARM, p["b_high"])
    whole = balance_shape(p)
    roller = disc(lever.pin + 0.2, hole=thick + 0.003).difference(affinity.scale(lever.jewel(), 1.03, 1.03, origin=(0, -lever.pin)))
    put("balance", "Balance wheel", "balance", p["b_metal"], lambda: pile([(r0, r0 + thin, whole), (r0 + thin, r1, ring)]), _turn(at["balance"], 0, gamma), "balance")
    put("roller", "Roller", "balance", "steel", lambda: pile([(s0, s1, roller)]), _turn(at["balance"], 0, gamma), "balance")
    put("impulse-pin", "Impulse pin", "balance", "ruby", lambda: pile([(v0 - 0.03, s1 + 0.04, lever.jewel())]), _turn(at["balance"], 0, gamma), "balance")
    put("staff", "Balance staff", "balance", "steel", lambda: pile([(-0.3, 0.0, disc(pivot)), (0.0, r0 - 0.003, disc(thick)), (r0 - 0.003, low - 0.03, disc(thick - 0.003)), (low - 0.03, low + 0.3, disc(pivot))]), _turn(at["balance"]), "balance")
    put("collet", "Collet of the hairspring", "balance", "brass", lambda: pile([(h0 - 0.04, h1 + 0.04, disc(p["h_in"] - 0.5 * p["h_thick"], hole=thick))]), _turn(at["balance"]), "balance")
    way = feet["cock"][0] - at["balance"]
    hold = math.atan2(way[1], way[0]) + 0.5
    spring = {"at": [float(v) for v in at["balance"]], "low": h0, "high": h1, "in": p["h_in"], "out": p["h_out"], "length": watch.length, "thick": p["h_thick"], "hold": hold}
    stud = np.array([math.cos(hold), math.sin(hold)]) * (p["h_out"] + 0.16)
    put("stud", "Stud of the hairspring", "bridges", "steel", lambda: pile([(h0 - 0.05, low, disc(0.15))]), _turn(at["balance"] + stud))

    # -- plate, bridges, jewels, screws ----------------------------------------------------------------------------------------------------------
    d = {k: float(np.hypot(*at[k])) for k in at}
    m2 = p["m_motion"] * (p["z_cannon"] + p["z_minute"]) / (p["z_minute_p"] + p["z_hour"])
    span = p["m_motion"] * (p["z_cannon"] + p["z_minute"]) / 2
    minute = span * np.array([math.cos(noon), math.sin(noon)])
    pivots = {"third": PIVOT, "fourth": PIVOT, "escape": PIVOT, "pallets": PIVOT, "balance": pivot}
    jewel = {k: max(0.34, 3.4 * r) for k, r in pivots.items()}
    spot = lambda q, r: disc(r, float(q[0]), float(q[1]))                                       # noqa: E731
    all_feet = [q for k in feet.values() for q in k]
    little = _pallet_feet(watch, at)
    wide = spot((0, 0), radius)
    through = [spot(at["barrel"], small + 0.02), spot(at["center"], 0.27), *(spot(q, 0.24) for q in all_feet), *(spot(q, 0.14) for q in little)]
    under = shapely.difference(wide, shapely.union_all([*through, *(spot(at[k], 0.2) for k in pivots)]))
    upper = shapely.difference(wide, shapely.union_all([*through, *(spot(at[k], jewel[k]) for k in pivots)]))
    put("plate", "Main plate", "plate", "nickel", lambda: pile([(GROUND - 0.95, GROUND, spot(minute, 0.2)), (GROUND, -0.3, under), (-0.3, 0.0, upper)]), _turn(np.zeros(2)))
    for k, r in pivots.items():
        put(f"jewel-{k}", f"Jewel, {'lever' if k == 'pallets' else k}", "small", "ruby", lambda r=r, k=k: pile([(0.0, 0.3, disc(jewel[k] - 0.002, hole=r + 0.006))]), [_turn(at[k], -0.3), _turn(at[k], g1 - 0.26 if k == "pallets" else low)])

    def bridge(pivot_names: list[str], stand: list[np.ndarray], fat: float) -> Any:
        q = [at[k] for k in pivot_names]
        hub = [np.mean(q, axis=0)] if len(q) > 1 else []
        arms = [LineString([a, min(stand, key=lambda f: float(np.hypot(*(f - a))))]) for a in q] + [LineString([a, b]) for a, b in zip(q, q[1:])]
        arms += [LineString([f, min(q, key=lambda a: float(np.hypot(*(f - a))))]) for f in stand]
        shape = shapely.union_all([*(a.buffer(fat) for a in arms if a.length), *(spot(v, fat + 0.25) for v in q), *(spot(f, 0.85) for f in stand), *(spot(h, fat) for h in hub[:0])])
        return shape.buffer(0.5).buffer(-0.5)
    flat = {"cock": bridge(["balance"], feet["cock"], 0.85), "barrel": bridge(["barrel"], feet["barrel"], 1.15).union(spot(at["barrel"] + post, 0.6)), "train": bridge(["center", "third", "fourth", "escape"], feet["train"], 0.75)}
    taken: Any = Polygon()
    keep = {k: shapely.union_all([*(spot(f, 0.85) for f in feet[k]), *(spot(at[q], max(0.6, 1.25 * jewel.get(q, 0.4) + 0.2)) for q in g)]) for k, g in {"cock": ["balance"], "barrel": ["barrel"], "train": ["center", "third", "fourth", "escape"]}.items()}
    for k, title in (("cock", "Balance cock"), ("barrel", "Barrel bridge"), ("train", "Train bridge")):
        others = shapely.union_all([taken, *(v for q, v in keep.items() if q != k)])
        shape = flat[k].intersection(wide).difference(others.buffer(0.12))
        shape = max(shapely.get_parts(shape.buffer(-0.15).buffer(0.15).intersection(shape)), key=lambda g: g.area)
        names = {"cock": ["balance"], "barrel": ["barrel"], "train": ["center", "third", "fourth", "escape"]}[k]
        if not all(shape.buffer(0.01).contains(spot(at[q], 0.3)) for q in names) or not all(shape.contains(Point(*f)) for f in feet[k]):
            raise Wrong("a_third", f"the {title.lower()} does not reach all its arbors past the other bridges: press Arrange")
        taken = taken.union(shape)
        holes = [spot(at[q], {"barrel": small + 0.02, "center": 0.27}.get(q, jewel.get(q, 0.3))) for q in names]
        above = [spot(at[q], {"barrel": small + 0.02, "center": 0.27}.get(q, 1.25 * jewel.get(q, 0.3))) for q in names]                    # the jewels can be seen
        more = [spot(at["barrel"] + post, 0.18)] if k == "barrel" else []
        bores, heads = [spot(f, 0.27) for f in feet[k]], [spot(f, 0.55) for f in feet[k]]
        posts = shapely.difference(shapely.union_all([spot(f, 0.85).intersection(shape) for f in feet[k]]), shapely.union_all(bores))
        put(f"{k}-bridge" if k != "cock" else "cock", title, "bridges", "nickel", lambda posts=posts, shape=shape, holes=holes, bores=bores, heads=heads, above=above, more=more: pile([
            (0.0, low, posts), (low, low + 0.3, shape.difference(shapely.union_all([*holes, *bores, *more]))), (low + 0.3, high - 0.35, shape.difference(shapely.union_all([*above, *bores, *more]))), (high - 0.35, high, shape.difference(shapely.union_all([*above, *heads, *more])))]), _turn(np.zeros(2)))
    a, b = little
    arm = shapely.union_all([LineString([a, at["pallets"], b]).buffer(0.38), spot(at["pallets"], 0.56), spot(a, 0.55), spot(b, 0.55)])
    put("lever-bridge", "Bridge of the lever", "bridges", "nickel", lambda: pile([(0.0, g0, shapely.union_all([spot(q, 0.55) for q in little]).difference(shapely.union_all([spot(q, 0.16) for q in little]))), (g0, g1, arm.difference(shapely.union_all([*(spot(q, 0.16) for q in little), spot(at["pallets"], jewel["pallets"])])))]), _turn(np.zeros(2)))
    slot = lambda r: disc(r).difference(shapely.box(-r - 1, -0.12 * r - 0.03, r + 1, 0.12 * r + 0.03))               # noqa: E731
    put("screw", "Screw of the bridges", "small", "blue", lambda: pile([(-0.9, high - 0.35, disc(0.236)), (high - 0.35, high - 0.2, disc(0.5)), (high - 0.2, high - 0.05, slot(0.5))]), [_turn(q, 0, k) for k, q in enumerate(all_feet)])
    put("small-screw", "Screw of the lever's bridge", "small", "blue", lambda: pile([(-0.6, g1, disc(0.136)), (g1, g1 + 0.05, disc(0.3)), (g1 + 0.05, g1 + 0.12, slot(0.3))]), [_turn(q, 0, k) for k, q in enumerate(little)])

    # -- hands and their wheels ---------------------------------------------------------------------------------------------------------------------
    t = GROUND
    sizes = [involute.Size(p[k], m, play=0.03 * m / p["m_motion"] * p["m_motion"]) for k, m in (("z_cannon", p["m_motion"]), ("z_minute", p["m_motion"]), ("z_minute_p", m2), ("z_hour", m2))]
    if sizes[0].rf < 0.45 or sizes[2].rf < 0.28:
        raise Wrong("m_motion", "the cannon pinion or the minute pinion is too thin for its hole: give it more teeth or a larger module")
    if span + sizes[1].ra > radius - 0.2 or d["fourth"] - 0.3 < sizes[3].ra:
        raise Wrong("m_motion", "the wheels of the hands reach too far: make their module smaller")
    cannon, big, little_, hour = (Polygon(involute.gear(s)) for s in sizes)
    meet = lambda a, za, zb, way: way + math.pi + math.pi / zb - za / zb * (a - way)                              # noqa: E731
    first = meet(0.0, p["z_cannon"], p["z_minute"], noon)
    turn_m = -ratio["center"] * p["z_cannon"] / p["z_minute"]
    turn_h = -turn_m * p["z_minute_p"] / p["z_hour"]
    put("cannon", "Cannon pinion", "motion", "steel", lambda: pile([(t - 1.95, t - 0.45, disc(0.4, hole=0.255)), (t - 0.45, t - 0.1, cannon.difference(disc(0.255)))]), _turn(np.zeros(2)), ("escape", ratio["center"]), teeth=p["z_cannon"], module=p["m_motion"])
    rim = sizes[1].rf - 0.2
    put("minute-wheel", "Minute wheel and pinion", "motion", "brass", lambda: pile([(t - 0.9, t - 0.3, little_.difference(disc(0.21))), (t - 0.3, t - 0.15, crossed(involute.gear(sizes[1]), rim, sizes[2].ra + 0.1, 0.21, 4))]), _turn(minute, 0, first), ("escape", turn_m), teeth=p["z_minute"], module=p["m_motion"])
    put("hour-wheel", "Hour wheel", "motion", "brass", lambda: pile([(t - 1.72, t - 0.8, disc(0.6, hole=0.43)), (t - 0.8, t - 0.62, hour.difference(disc(0.43)))]), _turn(np.zeros(2), 0, meet(first, p["z_minute_p"], p["z_hour"], noon + math.pi)), ("escape", turn_h), teeth=p["z_hour"], module=m2)
    small_r = min(d["fourth"] - 1.3, radius - d["fourth"] - 0.4)
    face = spot((0, 0), radius).difference(shapely.union_all([spot((0, 0), 0.75), spot(at["fourth"], 0.2)]))
    put("dial", "Dial", "dial", "dial", lambda: pile([(t - 1.3, t - 1.05, face)]), _turn(np.zeros(2)))

    def bar(r_in: float, r_out: float, w: float, a: float, c: Any = (0, 0)) -> Any:
        u = np.array([math.cos(a), math.sin(a)])
        return LineString([np.array(c) + u * r_in, np.array(c) + u * r_out]).buffer(w / 2, cap_style="flat")
    marks = [bar((0.8 if k % 3 == 0 else 0.86) * radius, 0.95 * radius, (0.05 if k % 3 == 0 else 0.03) * radius, noon + k * math.pi / 6) for k in range(12)]
    marks += [bar(0.965 * radius, 0.99 * radius, 0.006 * radius, noon + k * math.pi / 30) for k in range(60)]
    if small_r > 0.8:
        seconds = spot(at["fourth"], small_r + 0.15)
        marks = [q for q in marks if not q.intersects(seconds)] + [bar(0.82 * small_r, small_r, 0.02 * small_r + 0.03, noon + k * math.pi / 6, at["fourth"]) for k in range(12)]
    put("marks", "Marks of the dial", "dial", "dark", lambda: pile([(t - 1.34, t - 1.3, shapely.union_all(marks))]), _turn(np.zeros(2)))

    def hand(long: float, w: float, hub: float, hole: float, tail: float) -> Any:
        shape = Polygon([(-tail, -0.35 * w), (-tail, 0.35 * w), (0.1 * long, 0.5 * w), (0.62 * long, 0.5 * w), (long, 0.06 * w), (long, -0.06 * w), (0.62 * long, -0.5 * w), (0.1 * long, -0.5 * w)])
        return shape.union(disc(hub)).difference(disc(hole))
    put("hour-hand", "Hour hand", "dial", "blue", lambda: pile([(t - 1.72, t - 1.6, hand(0.52 * radius, 0.06 * radius, 0.95, 0.612, 0.0))]), _turn(np.zeros(2), 0, noon), ("escape", turn_h), hand=43200)
    put("minute-hand", "Minute hand", "dial", "blue", lambda: pile([(t - 1.95, t - 1.85, hand(0.8 * radius, 0.045 * radius, 0.7, 0.403, 0.0))]), _turn(np.zeros(2), 0, noon), ("escape", ratio["center"]), hand=3600)
    if small_r > 0.8:
        put("second-hand", "Small seconds hand", "dial", "blue", lambda: pile([(t - 1.52, t - 1.44, hand(0.92 * small_r, 0.12 * small_r, 0.22, PIVOT + 0.002, 0.3 * small_r))]), _turn(at["fourth"], 0, noon), ("escape", ratio["fourth"]), hand=60)
    return {"parts": rows, "spring": spring, "radius": radius, "noon": noon, "gamma": gamma, "at": at, "low": t - 1.95, "high": high + 1.1}


__all__ = ["LAYERS", "angle", "coiled", "disc", "made", "mesh", "moment", "stack", "stands", "strip"]
