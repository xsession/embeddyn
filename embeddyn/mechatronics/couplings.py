"""What couples the links of a mechanism besides their joints: gears, racks, belts, screws, ropes, rods and springs, each with the force in it.

They stand in ``ties`` of a mechanism (mechanism.py), beside its ``gear`` and ``pin``::

    {name, kind: mesh,   a, b, play, drag, rated}         two gears whose teeth are in each other
    {name, kind: rack,   a, b, play, drag, rated}         a gear on ``a`` and a rack on ``b``
    {name, kind: worm,   a, b, starts, reverse, …}        a worm on the axle of ``a``, a gear on ``b``
    {name, kind: belt,   a, b, across_a, across_b, reverse, …}    pulleys (mm) or, without them, their gears as sprockets
    {name, kind: screw,  a, b, lead, reverse, …}          ``a`` turns, ``b`` slides ``lead`` mm a turn
    {name, kind: rope,   a, b, at, at_b, over: [{link, at}], long, winch, drum, rated}     it only pulls; ``winch``: a pin says how long
                                                          it is; ``drum`` (mm across): wound on ``a``, which its pull turns; ``at`` is where it leaves the drum
    {name, kind: rod,    a, b, at, at_b, rated}            keeps two points as far apart as they are at the start
    {name, kind: spring, a, b, at, at_b, long, stiff (N/mm), damp (N*s/m), rated}

A gear is a shape of its link: ``{shape: gear, teeth, module, wide, inside, at, turn, mass}``, with its axle along y as a cylinder has it;
``inside`` is a ring with teeth on the inside. ``{shape: rack, teeth, module, wide, …}`` runs along its x, its teeth look to +y. The ratio
comes from the teeth. Where the axle of one gear is carried round by a link that turns itself, as a planet's by its carrier, that is
reckoned with; so planetary gears and differentials need nothing more than their gears.

How it is done: each is a tendon of MuJoCo whose length is the way (m) that the teeth, the belt or the rope would slip. Held at one length
it is without play; ``play`` (mm at the teeth) lets it go to and fro so far. The force along it is the force at the teeth. No efficiency:
``drag`` (N) is a friction at the teeth that does not depend on the load. ``rated`` (N) is only for the display.

Pins out: ``<name>_force`` (N; teeth: + pushes ``a`` on in its own + direction, rope and spring: + pulls), ``<name>_length`` (mm) of a rope and a spring, ``<name>_long`` (mm off the drum) of one on a drum; in: ``<name>_long`` (mm) of a winch.
"""
from __future__ import annotations

import math
from typing import Any, Callable
from xml.sax.saxutils import quoteattr

import numpy as np

TEETH, LINES = ("mesh", "rack", "worm", "belt", "screw"), ("rope", "rod", "spring")
KINDS = (*TEETH, *LINES)
FINE = 0.0005                                                    # s: the step of the physics with any of them
AXES = ("x", "y", "z")


def _error(text: str) -> Exception:
    from .gui.builder import BuilderError
    return BuilderError(text)


def size_of(part: dict[str, Any], number: Callable[..., float], what: str) -> dict[str, Any]:
    """The size of a gear or a rack from its teeth, for the physics (a cylinder or a box) and for the picture."""
    teeth, module, wide = round(number("teeth", 20, 5, 400, "teeth")), number("module", 2, 0.1, 100, "module"), number("wide", 10, 0.1, 3000, "width")
    made = {"teeth": teeth, "module": module, "inside": bool(part.get("inside"))}
    return {**made, "size": [module * teeth, wide, 0.0]} if part["shape"] == "gear" else {**made, "size": [math.pi * module * teeth, 4 * module, wide]}


def _chain(link: dict[str, Any] | None, by: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    while link is not None:
        out.append(link)
        link = by.get(link["parent"])
    return out


def _axle(link: dict[str, Any]) -> np.ndarray:
    return link["_rot"][:, AXES.index(link["axis"])]


def _turning(link: dict[str, Any], seen_from: dict[str, Any] | None, along: np.ndarray, by: dict[str, dict[str, Any]]) -> dict[str, float]:
    """How far ``link`` has turned about ``along``, seen from another link, as a sum over joints: {joint: factor}."""
    mine, theirs, out = _chain(link, by), _chain(seen_from, by), {}
    for chain, other, way in ((mine, theirs, 1.0), (theirs, mine, -1.0)):
        for q in chain:
            if q["joint"] == "hinge" and not any(q is o for o in other):
                c = float(_axle(q) @ along)
                if abs(c) > 1e-6:
                    out[q["name"]] = out.get(q["name"], 0.0) + way * c
    return out


def _toothed(link: dict[str, Any], shape: str) -> list[tuple[int, dict[str, Any], np.ndarray, np.ndarray]]:
    """[(which part, the part, its middle, its axle; of a rack: its direction)] in the room, at rest."""
    from .mechanism import rotation
    out = []
    for k, part in enumerate(link["parts"]):
        if part["shape"] == shape:
            turned = link["_rot"] @ rotation(part["turn"])
            out.append((k, part, link["_at"] + link["_rot"] @ np.array(part["at"]), turned[:, 1] if shape == "gear" else turned))
    return out


def _gear(link: dict[str, Any], what: str) -> list[tuple[int, dict[str, Any], np.ndarray, np.ndarray]]:
    found = _toothed(link, "gear")
    if not found:
        raise _error(f"{what}: {link['name']} has no gear among its shapes")
    return found


def written_out(rows: list[tuple[int, dict[str, Any]]], names: dict[str, float], links: list[dict[str, Any]], stands: dict[str, list[str]], taken: list[str]) -> list[dict[str, Any]]:
    """The couplings with every number worked out; ``links`` with ``_at`` and ``_rot``."""
    from .gui import partmath
    from .gui.builder import _identifier
    from .senses import reader
    by, out = {q["name"]: q for q in links}, []
    for number, row in rows:
        kind, name = row["kind"], _identifier(row.get("name") or f"tie_{number}", "a tie's name")
        for a, b in (pairs := partmath.join(row, stands, f"tie {name}")):
            mine = name if len(pairs) == 1 else f"{name}_{pairs.index((a, b)) + 1}"
            what = f"the {kind if kind != 'mesh' else 'gears of'} {mine}"
            if a not in by or b not in by or a == b:
                raise _error(f"{what}: choose two links")
            if mine in {*by, *taken, *(c["name"] for c in out)}:
                raise _error(f"{what}: something else is called {mine}")
            value, three = reader(row, names, what)
            one = {"name": mine, "kind": kind, "a": a, "b": b, "play": value("play", 0, 0, 1000, "play (mm)"), "drag": value("drag", 0, 0, 1e9, "drag (N)"), "rated": value("rated", 0, 0, 1e12, "rated force (N)")}
            (_lines if kind in LINES else _teeth)(one, by[a], by[b], by, row, value, three, what, names, stands)
            out.append(one)
    return out


def _lines(one: dict[str, Any], a: dict[str, Any], b: dict[str, Any], by: dict[str, Any], row: dict[str, Any], value: Any, three: Any, what: str, names: dict[str, float], stands: dict[str, list[str]]) -> None:
    from .gui import partmath
    points = [(a["name"], three("at", "place on the first"))]
    for n, p in enumerate(row.get("over") or [], 1):
        if p.get("link") not in by:
            raise _error(f"{what}, {n}. guide: on which link is it?")
        points.append((p["link"], [partmath.evaluate(v or 0, names, f"{what}, {n}. guide") for v in (list(p.get("at") or []) + [0, 0, 0])[:3]]))
    one["path"] = [*points, (b["name"], three("at_b", "place on the second"))]
    spots = [by[q]["_at"] + by[q]["_rot"] @ np.array(at) for q, at in one["path"]]
    straight = sum(float(np.linalg.norm(p - q)) for p, q in zip(spots, spots[1:]))
    if straight < 0.1:
        raise _error(f"{what}: its two ends are at the same place")
    one["drum"] = value("drum", 0, 0, 1e5, "drum (mm)") if one["kind"] == "rope" else 0.0
    if one["drum"]:
        if a["joint"] != "hinge":
            raise _error(f"{what}: {a['name']}, the drum, must turn")
        lever = float(np.cross(spots[0] - a["_at"], (spots[1] - spots[0]) / (np.linalg.norm(spots[1] - spots[0]) or 1.0)) @ _axle(a))
        if abs(abs(lever) - one["drum"] / 2) > 0.1 * one["drum"]:
            raise _error(f"{what}: it leaves the drum where it touches it, {one['drum'] / 2:g} mm beside the axle; the place on {a['name']} makes that {abs(lever):.1f} mm")
        holder = by.get(a["parent"])
        if holder is None:
            raise _error(f"{what}: a link must carry the drum")
        # the place where the rope leaves does not go round with the drum: it is held by what carries the drum
        one["path"][0] = (holder["name"], (holder["_rot"].T @ (spots[0] - holder["_at"])).tolist())
        one["pays"] = math.copysign(one["drum"] / 2000, lever)                # m of rope that a radian lets off
        one["weight"] = 0.02 * max(0.05, sum(q["mass"] or 0 for q in b["parts"]))
        one["holder"], one["begin"] = holder["name"], math.radians(a["start"] or 0.0)
    one["long"], one["winch"] = value("long", straight, 0.1, 1e7, "length"), one["kind"] == "rope" and bool(row.get("winch")) and not one["drum"]
    if one["kind"] == "spring":
        one.update(stiff=value("stiff", 1, 0, 1e9, "stiffness (N/mm)"), damp=value("damp", 0, 0, 1e9, "damping"))
    one["along"] = {}


def _teeth(one: dict[str, Any], a: dict[str, Any], b: dict[str, Any], by: dict[str, Any], row: dict[str, Any], value: Any, three: Any, what: str, names: dict[str, float], stands: dict[str, list[str]]) -> None:
    kind = one["kind"]
    holder = max((by.get(a["parent"]), by.get(b["parent"])), key=lambda q: len(_chain(q, by)))          # the link in which the place of the teeth stays
    way, along = -1.0 if row.get("reverse") else 1.0, {}

    def add(terms: dict[str, float], factor: float) -> None:
        for joint, c in terms.items():
            along[joint] = along.get(joint, 0.0) + factor * c

    def turns(link: dict[str, Any], axle: np.ndarray, factor: float) -> None:                  # factor: mm at the teeth for a radian
        add(_turning(link, holder, axle, by), factor / 1000)

    def slides(link: dict[str, Any], direction: np.ndarray, factor: float) -> None:            # joints of slides are in m already
        mine, theirs = _chain(link, by), _chain(holder, by)
        terms = {q["name"]: float(_axle(q) @ direction) for q in mine if q["joint"] == "slide" and not any(q is o for o in theirs)}
        if not any(abs(c) > 0.99 for c in terms.values()):
            raise _error(f"{what}: {link['name']} does not slide that way")
        add(terms, factor)
    if kind == "mesh":
        best = None
        for ka, ga, pa, ua in _gear(a, what):
            for kb, gb, pb, ub in _gear(b, what):
                if abs(ga["module"] - gb["module"]) > 1e-6 * ga["module"]:
                    continue
                ra, rb, flat = ga["size"][0] / 2, gb["size"][0] / 2, abs(float(ua @ ub))
                if flat > 0.999:
                    wants = abs(ra - rb) if ga["inside"] or gb["inside"] else ra + rb
                    off = pb - pa
                    miss = abs(float(np.linalg.norm(off - (off @ ua) * ua)) - wants) + max(0.0, abs(float(off @ ua)) - (ga["size"][1] + gb["size"][1]) / 2)
                else:
                    miss = _bevel(pa, ua, ra, pb, ub, rb)[0]
                if best is None or miss < best[0]:
                    best = (miss, ka, kb, ga, gb, pa, pb, ua, ub, ra, rb, flat)
        if best is None:
            raise _error(f"{what}: the gears of {a['name']} and {b['name']} have other modules, so their teeth do not fit")
        miss, ka, kb, ga, gb, pa, pb, ua, ub, ra, rb, flat = best
        if miss > max(0.25 * ga["module"], 0.05):
            raise _error(f"{what}: the teeth are {miss:.2f} mm away from where they meet. {'Their axles must be ' + format(abs(ra - rb) if ga['inside'] or gb['inside'] else ra + rb, '.4g') + ' mm apart, the gears beside each other' if flat > 0.999 else 'Two gears at a right angle meet where their pitch circles touch'}")
        if flat > 0.999:
            ub = ub if ua @ ub > 0 else -ub
            sign = -1.0 if ga["inside"] or gb["inside"] else 1.0
            turns(a, ua, ra)
            turns(b, ub, sign * rb)
            toward = (pb - pa) - ((pb - pa) @ ua) * ua
            toward /= np.linalg.norm(toward)
            where = pa + toward * ra * (-1 if gb["inside"] else 1)          # in a ring the teeth meet on the side away from its middle
            tangent = np.cross(ua, where - pa)
        else:
            _, sa, sb, where = _bevel(pa, ua, ra, pb, ub, rb)
            turns(a, ua, sb * ra)
            turns(b, ub, sa * rb)
            tangent = np.cross(ua, where - pa)
        one.update(teeth=[ga["teeth"], gb["teeth"]], parts=[ka, kb])
    elif kind == "rack":
        racks = _toothed(b, "rack")
        if not racks:
            raise _error(f"{what}: {b['name']} has no rack among its shapes")
        ka, ga, pa, ua = min(_gear(a, what), key=lambda q: abs(q[1]["module"] - racks[0][1]["module"]))
        kb, gb, pb, turned = racks[0]
        if abs(ga["module"] - gb["module"]) > 1e-6 * ga["module"]:
            raise _error(f"{what}: the gear has module {ga['module']:g}, the rack {gb['module']:g}")
        direction, face, ra = turned[:, 0], turned[:, 1], ga["size"][0] / 2
        apart = float((pa - pb) @ face)
        if abs(apart - ra) > max(0.25 * ga["module"], 0.05) or abs(float(ua @ direction)) > 1e-3 or abs(float(ua @ face)) > 1e-3:
            raise _error(f"{what}: the middle of the rack must be {ra:g} mm below the axle, and its teeth look at it; now it is {apart:.2f} mm")
        where = pa - ra * face
        tangent = np.cross(ua, where - pa)
        turns(a, ua, ra * float(np.cross(ua, -face) @ direction))
        slides(b, direction, -1.0)
        one.update(teeth=[ga["teeth"], gb["teeth"]], parts=[ka, kb])
    elif kind == "worm":
        kb, gb, pb, ub = _gear(b, what)[0]
        starts, rb, ua = value("starts", 1, 1, 12, "starts"), gb["size"][0] / 2, _axle(a)
        if a["joint"] != "hinge":
            raise _error(f"{what}: {a['name']}, the worm, must turn")
        turns(a, ua, way * rb * starts / gb["teeth"])
        turns(b, ub, -rb)
        off = a["_at"] - pb
        off = off - (off @ ub) * ub
        where = pb + rb * off / (np.linalg.norm(off) or 1.0)
        tangent = np.cross(ub, where - pb)
        one.update(teeth=[starts, gb["teeth"]], parts=[None, kb])
    elif kind == "belt":
        sizes, spots, axles = [], [], []
        for q, key in ((a, "across_a"), (b, "across_b")):
            if row.get(key) in (None, ""):
                _, g, p, u = _gear(q, f"{what}, without the size of its pulleys")[0]
                sizes.append(g["size"][0]), spots.append(p), axles.append(u)
            else:
                sizes.append(value(key, 20, 0.5, 1e5, "pulley (mm)")), spots.append(q["_at"]), axles.append(_axle(q) if q["joint"] == "hinge" else None)
        axles = [u if u is not None else axles[1 - k] for k, u in enumerate(axles)]
        if any(u is None for u in axles) or abs(float(axles[0] @ axles[1])) < 0.999:
            raise _error(f"{what}: both must turn, about axles that lie the same way")
        turns(a, axles[0], sizes[0] / 2)
        turns(b, axles[1] if axles[0] @ axles[1] > 0 else -axles[1], -way * sizes[1] / 2)
        where, tangent = (spots[0] + spots[1]) / 2, spots[1] - spots[0]
        # the belt as it is drawn: a ring round both pulleys, in the plane across the axles
        one.update(across=sizes, spots=[p.tolist() for p in spots], axle=axles[0].tolist(), crossed=way < 0)
    else:
        if a["joint"] != "hinge":
            raise _error(f"{what}: {a['name']}, the screw, must turn")
        direction, lead = _axle(a), value("lead", 5, 0.01, 1e4, "lead (mm a turn)")
        turns(a, direction, way * lead / (2 * math.pi))
        slides(b, direction, -1.0)
        where, tangent = b["_at"], direction
        one.update(lead=lead)
    along = {joint: c for joint, c in along.items() if abs(c) > 1e-12}
    if not along:
        raise _error(f"{what}: neither {a['name']} nor {b['name']} can move")
    # + is the force that drives ``a`` on
    own = along.get(a["name"]) or next(iter(along.values()))
    along = {joint: c * math.copysign(1.0, own) for joint, c in along.items()}
    one.update(along=along, holder=holder["name"] if holder else "", where=[float(v) for v in where], tangent=[float(v) for v in tangent / (np.linalg.norm(tangent) or 1.0)])


def _bevel(pa: np.ndarray, ua: np.ndarray, ra: float, pb: np.ndarray, ub: np.ndarray, rb: float) -> tuple[float, float, float, np.ndarray]:
    """Two gears whose axles cross at a right angle: how far their pitch circles are from touching, on which side each is, where they touch."""
    across = np.cross(ua, ub)
    if np.linalg.norm(across) < 0.999:
        return 1e9, 1.0, 1.0, pa                                 # slanted against each other: not known here
    # where the axles cross, measured along each
    apex = pa + float((pb - pa) @ ua) * ua
    sa, sb = (1.0 if float((p - apex) @ u) >= 0 else -1.0 for p, u in ((pa, ua), (pb, ub)))
    here, there = pa + sb * ra * ub, pb + sa * rb * ua
    return float(np.linalg.norm(here - there)), sa, sb, (here + there) / 2


FAR = 1000.0                                                      # m between the two weights of a drum: more rope than any has


def _most(c: dict[str, Any]) -> float:
    return c["long"] / 1000 + (FAR - c["pays"] * c["begin"] if c["drum"] else 0.0)


# -- the physics ------------------------------------------------------------------------------------------------------------------------
def mjcf(plan: dict[str, Any]) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """({link: sites}, tendons, equalities)"""
    n = lambda *v: " ".join(f"{x:.9g}" for x in v)                         # noqa: E731
    sites, tendons, equal = {}, [], []
    for c in plan["couplings"]:
        name = quoteattr(f"tie {c['name']}")
        if c["kind"] in LINES:
            spots = []
            for k, (link, at) in enumerate(c["path"]):
                spots.append(f'<site site={quoteattr(f"tie {c["name"]} {k}")}/>')
                sites.setdefault(link, []).append(f'<site name={quoteattr(f"tie {c["name"]} {k}")} pos="{n(*(v / 1000 for v in at))}" size="0.001"/>')
            # A drum: two weights far from each other in the same rope, over a pulley of their own, that the drum pulls together as it lets
            # rope off. They stand in the room, not on the machine, and only pull each other; their pull turns the drum, and the slack is that of the one rope.
            if c["drum"]:
                spots.append('<pulley divisor="1"/>')
                for side in (1, -1):
                    end = quoteattr(f"tie {c['name']} drum {side}")
                    spots.append(f"<site site={end}/>")
                    sites.setdefault("", []).append(f'<body pos="{side * FAR / 2} 0 0"><inertial pos="0 0 0" mass="{c["weight"]:.9g}" diaginertia="1e-6 1e-6 1e-6"/><joint name={end} type="slide" axis="{-side} 0 0"/><site name={end} size="0.001"/></body>')
                    equal.append(f'<joint joint1={end} joint2={quoteattr(c["a"])} polycoef="0 {c["pays"] / 2:.12g} 0 0 0" solref="0.0015 1" solimp="0.95 0.999 0.0001"/>')
            more = f' stiffness="{c["stiff"] * 1000:.9g}" springlength="{c["long"] / 1000:.9g}" damping="{c["damp"]:.9g}"' if c["kind"] == "spring" else f' limited="true" range="0 {_most(c):.9g}" solreflimit="0.004 1"' if c["kind"] == "rope" else ""
            tendons.append(f"<spatial name={name}{more} frictionloss=\"{c['drag']:.9g}\">{''.join(spots)}</spatial>")
        else:
            more = f' limited="true" range="-1 1" solreflimit="0.0015 1" solimplimit="0.95 0.999 0.0001"' if c["play"] else ""
            tendons.append(f"<fixed name={name}{more} frictionloss=\"{c['drag']:.9g}\">" + "".join(f'<joint joint={quoteattr(j)} coef="{k:.12g}"/>' for j, k in c["along"].items()) + "</fixed>")
        if c["kind"] == "rod" or (c["kind"] in TEETH and not c["play"]):
            equal.append(f'<tendon name={name} tendon1={name} polycoef="0 0 0 0 0" solref="0.0015 1" solimp="0.95 0.999 0.0001"/>')
    return sites, tendons, equal


def begin(plan: dict[str, Any], mujoco: Any, model: Any, data: Any) -> None:
    """The teeth are in each other as the joints stand at the start, whatever their angles are."""
    for c in plan["couplings"]:
        for side in (1, -1) if c.get("drum") else ():
            data.qpos[model.joint(f"tie {c['name']} drum {side}").qposadr[0]] = c["pays"] / 2 * c["begin"]
    mujoco.mj_fwdPosition(model, data)
    for c in plan["couplings"]:
        k = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_TENDON, f"tie {c['name']}")
        now = float(data.ten_length[k])
        equal = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_EQUALITY, f"tie {c['name']}")
        if equal >= 0:
            model.eq_data[equal, 0] = now - model.tendon_length0[k]
        elif c["kind"] in TEETH:
            model.tendon_range[k] = now - c["play"] / 2000, now + c["play"] / 2000


def inputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    return [{"name": f"{c['name']}_long", "unit": "mm"} for c in plan.get("couplings") or [] if c.get("winch")]


def outputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    return [p for c in plan.get("couplings") or [] for p in ({"name": f"{c['name']}_force", "unit": "N"}, *([{"name": f"{c['name']}_length", "unit": "mm"}] if c["kind"] in ("rope", "spring") else []), *([{"name": f"{c['name']}_long", "unit": "mm"}] if c.get("drum") else []))]


def readers(plan: dict[str, Any], mujoco: Any, model: Any) -> list[tuple[str, Callable[[Any], float]]]:
    out: list[tuple[str, Callable[[Any], float]]] = []
    kinds = mujoco.mjtConstraint
    for c in plan["couplings"]:
        name = f"tie {c['name']}"
        k, equal = (mujoco.mj_name2id(model, kind, name) for kind in (mujoco.mjtObj.mjOBJ_TENDON, mujoco.mjtObj.mjOBJ_EQUALITY))

        def force(data: Any, c: dict[str, Any] = c, k: int = k, equal: int = equal) -> float:
            if c["kind"] == "spring":
                return c["stiff"] * 1000 * (float(data.ten_length[k]) - c["long"] / 1000) + c["damp"] * float(data.ten_velocity[k])
            rows = (data.efc_type[:data.nefc] == int(kinds.mjCNSTR_EQUALITY)) & (data.efc_id[:data.nefc] == equal) if equal >= 0 else (data.efc_type[:data.nefc] == int(kinds.mjCNSTR_LIMIT_TENDON)) & (data.efc_id[:data.nefc] == k)
            found = np.nonzero(rows)[0]
            if not len(found):
                return 0.0
            total = float(data.efc_force[found].sum())
            if equal >= 0:
                return total if c["kind"] in TEETH else -total
            if c["kind"] in LINES:
                return abs(total)
            # which flank bears it: the way that the limit pushes the length
            return total * (1.0 if float(data.ten_length[k]) < float(model.tendon_range[k].mean()) else -1.0)
        out.append((f"{c['name']}_force", force))
        if c["kind"] in ("rope", "spring"):
            if c.get("drum"):
                q = model.joint(c["a"]).qposadr[0]
                let = lambda data, c=c, q=q: c["pays"] * float(data.qpos[q])       # noqa: E731
                out += [(f"{c['name']}_length", lambda data, k=k, let=let: (float(data.ten_length[k]) - FAR + let(data)) * 1000),
                        (f"{c['name']}_long", lambda data, c=c, let=let: c["long"] + (let(data) - c["pays"] * c["begin"]) * 1000)]
            else:
                out.append((f"{c['name']}_length", lambda data, k=k: float(data.ten_length[k]) * 1000))
    return out


class Bearings:
    """What the carrier of a link gives it at its joint. MuJoCo tells that from weights, movement, contacts and pins; what teeth, belts, ropes and
    springs do to the bearings is added here: the force at the teeth pushes a gear aside as well as round, and with straight teeth of 20
    degrees two gears are pushed apart by 0.36 of it."""

    def __init__(self, plan: dict[str, Any], mujoco: Any, model: Any, forces: list[tuple[str, Callable[[Any], float]]]) -> None:
        self.links = [q["name"] for q in plan["links"] if q["forces"]]
        by = {q["name"]: q for q in plan["links"]}
        ids = lambda kind, name: mujoco.mj_name2id(model, kind, name)            # noqa: E731
        self.body = {name: ids(mujoco.mjtObj.mjOBJ_BODY, name) for name in by}
        self.first = {name: model.sensor_adr[ids(mujoco.mjtObj.mjOBJ_SENSOR, f"force {name}")] for name in self.links}
        self.first_torque = {name: model.sensor_adr[ids(mujoco.mjtObj.mjOBJ_SENSOR, f"torque {name}")] for name in self.links}
        # which of the links with pins carry a link, itself among them
        self.above = {name: [q["name"] for q in _chain(by[name], by) if q["forces"]] for name in by}
        read = dict(forces)
        self.rows = [(c, read[f"{c['name']}_force"], self._still(c, by)) for c in plan["couplings"]] if self.links else []
        self.sites = {c["name"]: [ids(mujoco.mjtObj.mjOBJ_SITE, f"tie {c['name']} {k}") for k in range(len(c["path"]))] for c in plan["couplings"] if c["kind"] in LINES}
        self.axles = {name: AXES.index(q["axis"]) for name, q in by.items()}

    @staticmethod
    def _still(c: dict[str, Any], by: dict[str, dict[str, Any]]) -> dict[str, np.ndarray]:
        """The places of a coupling seen from the link that holds them."""
        if c["kind"] in LINES:
            return {}
        q = by.get(c["holder"])
        turned, at = (q["_rot"], q["_at"]) if q else (np.eye(3), np.zeros(3))
        put = lambda p: turned.T @ (np.array(p) - at) / 1000                # noqa: E731
        out = {"where": put(c["where"]), "tangent": turned.T @ np.array(c["tangent"])}
        if c["kind"] in ("mesh", "rack"):
            a = by[c["a"]]
            out["middle"] = put(a["_at"] + a["_rot"] @ np.array(a["parts"][c["parts"][0]]["at"]))
        if c["kind"] == "belt":
            out.update(one=put(c["spots"][0]), two=put(c["spots"][1]), axle=turned.T @ np.array(c["axle"]))
        return out

    def read(self, data: Any) -> dict[str, float]:
        """The pins ``<link>_fx`` … ``_tz``, in the directions of the room."""
        total = {}
        for name in self.links:
            turned, a, b = data.xmat[self.body[name]].reshape(3, 3), self.first[name], self.first_torque[name]
            total[name] = np.concatenate([turned @ data.sensordata[a:a + 3], turned @ data.sensordata[b:b + 3]])
        for c, force, still in self.rows:
            f = force(data)
            if f == 0.0:
                continue
            for link, push, point, couple in self._acts(c, f, still, data):
                for name in self.above[link]:
                    total[name][:3] -= push
                    total[name][3:] -= np.cross(point - data.xpos[self.body[name]], push) + couple
        return {f"{name}_{key}": float(v) for name in self.links for key, v in zip(("fx", "fy", "fz", "tx", "ty", "tz"), total[name])}

    def _acts(self, c: dict[str, Any], f: float, still: dict[str, np.ndarray], data: Any) -> list[tuple[str, np.ndarray, np.ndarray, Any]]:
        """[(link, force on it, where, couple on it besides)]"""
        if c["kind"] in LINES:
            spots = [data.site_xpos[k] for k in self.sites[c["name"]]]
            out = []
            for k, (link, _) in enumerate(c["path"]):
                pull = np.zeros(3)
                for n in (k - 1, k + 1):
                    if 0 <= n < len(spots):
                        way = spots[n] - spots[k]
                        pull += f * way / (np.linalg.norm(way) or 1.0)
                out.append((c["a"] if c["drum"] and not k else link, pull, spots[k], 0.0))
            return out
        turned, at = (data.xmat[self.body[c["holder"]]].reshape(3, 3), data.xpos[self.body[c["holder"]]]) if c["holder"] else (np.eye(3), np.zeros(3))
        where, tangent = at + turned @ still["where"], turned @ still["tangent"]
        if c["kind"] in ("mesh", "rack"):
            apart = at + turned @ still["middle"] - where
            push = f * tangent + abs(f) * math.tan(math.radians(20)) * apart / (np.linalg.norm(apart) or 1.0)
            return [(c["a"], push, where, 0.0), (c["b"], -push, where, 0.0)]
        if c["kind"] == "belt":                                   # all of it in the side that pulls; without what it was put on with
            one, two, axle = at + turned @ still["one"], at + turned @ still["two"], turned @ still["axle"]
            line = (two - one) / (np.linalg.norm(two - one) or 1.0)
            beside = np.cross(line, axle) * math.copysign(1.0, f)               # the side on which a pull to the other pulley turns the first that way
            here, there = one + beside * c["across"][0] / 2000, two + beside * c["across"][1] / 2000 * (-1 if c["crossed"] else 1)
            pull = abs(f) * (there - here) / (np.linalg.norm(there - here) or 1.0)
            return [(c["a"], pull, here, 0.0), (c["b"], -pull, there, 0.0)]
        # a worm and a screw: what the wheel or the nut gets along the axle of the first, which is pushed back and gets its torque
        own = c["along"].get(c["b"], 0.0)
        push = math.copysign(f, f * own) * tangent if own else np.zeros(3)
        axle = data.xmat[self.body[c["a"]]].reshape(3, 3)[:, self.axles[c["a"]]]
        return [(c["b"], push, where, 0.0), (c["a"], -push, data.xpos[self.body[c["a"]]], f * c["along"].get(c["a"], 0.0) * axle)]


def felt(plan: dict[str, Any], mujoco: Any, model: Any) -> dict[str, float]:
    """The inertia that each drive has to move, with all that hangs on it over teeth and belts: kg*m2 or kg."""
    data = mujoco.MjData(model)
    for link in plan["links"]:
        if link["start"] is not None and link["joint"] in ("hinge", "slide"):
            data.qpos[model.joint(link["name"]).qposadr[0]] = link["start"] * (math.pi / 180 if link["joint"] == "hinge" else 1e-3)
    begin(plan, mujoco, model, data)
    mujoco.mj_forward(model, data)
    rest, out = data.qacc.copy(), {}
    for link in plan["links"]:
        if link["drive"] != "none":
            v = model.joint(link["name"]).dofadr[0]
            much = float(model.dof_M0[v])
            data.qfrc_applied[:] = 0
            data.qfrc_applied[v] = much
            mujoco.mj_forward(model, data)
            gained = float(data.qacc[v] - rest[v])
            out[link["name"]] = max(much, much / gained) if gained > 1e-9 else much
    return out


# -- the picture -------------------------------------------------------------------------------------------------------------------------
def phases(plan: dict[str, Any]) -> dict[tuple[str, int], float]:
    """How far each gear (degrees about its own axle) and each rack (mm) has to be drawn turned, so that teeth stand in gaps."""
    from .mechanism import rotation
    by, out = {q["name"]: q for q in plan["links"]}, {}

    def frame(link: str, part: int) -> tuple[dict[str, Any], np.ndarray, np.ndarray]:
        q = by[link]
        p = q["parts"][part]
        return p, q["_at"] + q["_rot"] @ np.array(p["at"]), q["_rot"] @ rotation(p["turn"])

    def seen(link: str, part: int, where: np.ndarray) -> tuple[float, np.ndarray, float]:
        """(the angle or the place of the point on it, the way in which that grows, mm for each of its units)"""
        p, middle, turned = frame(link, part)
        x, _, z = turned.T @ (where - middle)
        if p["shape"] == "rack":
            return float(x), turned[:, 0], 1.0
        a = math.atan2(z, x)
        return math.degrees(a), turned @ np.array([-math.sin(a), 0, math.cos(a)]), math.radians(p["size"][0] / 2)
    meshes = [c for c in plan["couplings"] if c["kind"] in ("mesh", "rack")]
    for _ in range(len(meshes) + 1):
        for c in sorted(meshes, key=lambda q: ((q["a"], q["parts"][0]) in out) + ((q["b"], q["parts"][1]) in out) != 1):
            ends = [(c["a"], c["parts"][0]), (c["b"], c["parts"][1])]
            if all(e in out for e in ends):
                continue
            if ends[0] not in out and ends[1] in out:
                ends.reverse()
            where = np.array(c["where"])
            one, two = seen(*ends[0], where), seen(*ends[1], where)
            pitch = math.pi * frame(*ends[0])[0]["module"]
            out.setdefault(ends[0], 0.0)
            shift = ((out[ends[0]] - one[0]) * one[2]) % pitch                      # mm from the point to a tooth of the first, along its way
            shift *= 1.0 if float(one[1] @ two[1]) > 0 else -1.0
            out[ends[1]] = two[0] + (shift + pitch / 2) / two[2]                    # there the second has a gap
            break
        else:
            break
    return {key: round(v, 4) for key, v in out.items()}


def view(plan: dict[str, Any], rest: dict[str, tuple[str, np.ndarray, np.ndarray]]) -> dict[str, Any]:
    """For the 3-D body (static/loads3d.js): ropes, belts and springs as lines between places that ride links, and where each force is."""
    r = lambda v: [round(float(q), 3) for q in v]                         # noqa: E731
    by, lines, forces = {q["name"]: q for q in plan["links"]}, [], []

    def riding(link: str, spot: np.ndarray) -> dict[str, Any]:          # a place in the room at rest, as the drawing of the link has it
        q = by.get(link)
        if q is None:
            return {"rides": "", "at": r(spot)}
        rides, turned, at = rest[link]
        return {"rides": rides, "at": r(at + turned @ (q["_rot"].T @ (spot - q["_at"])))}
    for c in plan["couplings"]:
        if c["kind"] in LINES:
            path = [riding(link, by[link]["_at"] + by[link]["_rot"] @ np.array(at)) for link, at in c["path"]]
            lines.append({"name": c["name"], "kind": c["kind"], "path": path, "long": round(c["long"], 3), "rated": c["rated"], "winch": c["winch"]})
        else:
            if c["kind"] == "belt":
                lines.append({"name": c["name"], "kind": "belt", "across": [round(v, 3) for v in c["across"]], "path": [riding(c["holder"], np.array(p)) for p in c["spots"]], "axle": r(c["axle"]), "crossed": c["crossed"], "rated": c["rated"]})
            here = riding(c["holder"], np.array(c["where"]))
            ahead = riding(c["holder"], np.array(c["where"]) + np.array(c["tangent"]) * 10)
            forces.append({"name": c["name"], "kind": c["kind"], **here, "way": r((np.array(ahead["at"]) - np.array(here["at"])) / 10), "rated": c["rated"]})
    return {**({"lines": lines} if lines else {}), **({"tooth_forces": forces} if forces else {})}
