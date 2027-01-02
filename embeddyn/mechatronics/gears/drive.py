"""A whole drive: parts that are mounted on each other, so each gets its place, its speed and the turn at which its teeth fit into those of the other.

{"name", "parts": [{"id", "kind", ...settings (parts.FIELDS), "parent", "mount": "mesh" | "coax" | "belt", "angle", "offset", "gap", "side", "join"}], "driver", "rpm", "load": {"kind", "value"}}.
Speeds are in turns per minute, above 0 to the left when seen from above."""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import shapely
from shapely.geometry import Polygon

from . import belts, parts, solids, teeth
from .solids import Body, circle

SCHEMA = "embeddyn.gears/1"
MOST = 60
MATES = {"gear": ("gear", "internal", "rack"), "internal": ("gear",), "bevel": ("bevel",), "rack": (), "planetary": (), "timing": (), "belt": ()}
SAME = ("module", "alpha", "shape", "beta", "backlash", "ha", "c")       # what a gear takes from the one it runs with
MEMBERS = ("sun", "carrier", "ring")


class Wrong(ValueError):
    """What cannot be made, and which part it is about."""

    def __init__(self, part: str, text: str) -> None:
        super().__init__(text)
        self.part = part


def new() -> dict[str, Any]:
    return {"schema": SCHEMA, "name": "", "parts": [{"id": "1", "kind": "gear"}], "driver": "1", "rpm": 10.0, "load": {"kind": "torque", "value": 1.0}}


def _number(part: dict[str, Any], key: str, first: float, low: float, high: float) -> float:
    try:
        v = float(part.get(key, first) if part.get(key) is not None else first)
    except (TypeError, ValueError):
        raise Wrong(str(part.get("id")), f"{key} is no number") from None
    if not low <= v <= high:
        raise Wrong(str(part.get("id")), f"{key} must be from {low:g} to {high:g}")
    return v


def ordered(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """The parts with all settings, each after the one it is mounted on, which gave it what two partners must have in common."""
    given = doc.get("parts")
    if not isinstance(given, list) or not given:
        raise ValueError("there is no part yet")
    if len(given) > MOST:
        raise ValueError(f"{MOST} parts are the most")
    ids = [str(q.get("id")) for q in given]
    if len(set(ids)) != len(ids) or not all(re.fullmatch(r"[\w-]{1,20}", i) for i in ids):
        raise ValueError("each part needs its own short name of letters and digits")
    rows, done = [], {}
    waiting = list(given)
    while waiting:
        later = []
        for raw in waiting:
            up = raw.get("parent")
            if up is not None and str(up) not in done:
                if str(up) not in ids:
                    raise Wrong(str(raw["id"]), f"part {up} that this is mounted on is not there")
                later.append(raw)
                continue
            over = done.get(str(up)) if up is not None else None
            one = _one(raw, over)
            rows.append(one)
            done[one["id"]] = one
        if len(later) == len(waiting):
            raise Wrong(str(later[0]["id"]), "these parts are mounted on each other in a circle")
        waiting = later
    for one in rows:                                        # both cones of a bevel pair follow from both numbers of teeth
        over = done.get(one["parent"]) if one["parent"] else None
        if over and one["mount"] == "mesh" and one["kind"] == "bevel":
            held = over.setdefault("fixed_mate", one["p"]["teeth"])
            if held != one["p"]["teeth"]:
                raise Wrong(one["id"], f"all gears that run on bevel gear {over['id']} need the same number of teeth: {held}")
            over["p"]["mate"] = one["p"]["teeth"]
    return rows


def _one(raw: dict[str, Any], over: dict[str, Any] | None) -> dict[str, Any]:
    name = str(raw.get("id"))
    try:
        settings, kind, mount = dict(raw), raw.get("kind"), None
        if over:
            mount = raw.get("mount") or ("mesh" if kind in MATES.get(over["kind"], ()) else "coax")
            if mount == "mesh":
                if kind not in MATES[over["kind"]]:
                    raise ValueError(f"a {parts.KINDS.get(kind, kind).lower()} cannot run in the teeth of a {parts.KINDS[over['kind']].lower()}")
                settings.update({k: over["p"][k] for k in SAME if k in over["p"]})
                if kind == "bevel":
                    settings.update(mate=over["p"]["teeth"], shaft=over["p"]["shaft"])
                if "hand" in over["p"]:
                    turn = {"right": "left", "left": "right"}
                    settings["hand"] = over["p"]["hand"] if "internal" in (kind, over["kind"]) or kind == "rack" else turn[over["p"]["hand"]]
            elif mount == "belt":
                if kind != over["kind"] or kind not in ("timing", "belt"):
                    raise ValueError("a belt runs between two pulleys of the same kind")
                settings.update({k: over["p"][k] for k in (("profile", "belt_width", "room") if kind == "timing" else ("belt_type", "cord", "vee", "vee_top", "vee_deep", "vee_angle", "flat_width", "flat_thick", "grooves", "edge", "between", "belt_room"))})
            elif mount == "coax":
                if "rack" in (kind, over["kind"]):
                    raise ValueError("a rack has no shaft")
            else:
                raise ValueError(f"unknown way to mount a part: {mount!r}")
        made = {"id": name, "kind": kind, "name": str(raw.get("name") or ""), "parent": over["id"] if over else None, "mount": mount, "p": parts.checked(settings), "role": raw.get("role") or "",
                "angle": math.radians(_number(raw, "angle", 0, -360, 360)), "offset": _number(raw, "offset", 0, -50, 50), "distance": _number(raw, "distance", 0, 0, 5000), "side": "below" if raw.get("side") == "below" else "above"}
        join = raw.get("join") if mount == "coax" and isinstance(raw.get("join"), dict) else {}
        made["gap"] = _number(raw, "gap", 0.8, 0, 500)
        made["join"] = {"one": bool(join.get("one")), "fill": "teeth" if join.get("fill") == "teeth" else "round", "d": float(join.get("d") or 0)}
        if made["join"]["one"] and ({kind, over["kind"]} - {"gear", "timing", "belt"}):
            raise ValueError("gears and pulleys can be made in one piece with each other, other parts cannot")
        if kind == "planetary":
            held, driven = raw.get("held") or "ring", raw.get("input") or "sun"
            if held not in MEMBERS or driven not in MEMBERS or held == driven:
                raise ValueError("of sun, carrier and ring one is held, another is driven")
            made.update(held=held, input=driven, output=next(m for m in MEMBERS if m not in (held, driven)))
        return made
    except Wrong:
        raise
    except ValueError as error:
        raise Wrong(name, str(error)) from None


# -- planetary sets ----------------------------------------------------------------------------------------------------------------------

def planetary(p: dict[str, Any]) -> dict[str, Any]:
    """The three sizes of a planetary set, its distance and its ratios; an error says what does not go together."""
    sun, planet, ring, count = p["sun"], p["planet"], p["ring"], p["planets"]
    beta = abs(parts.beta_of(p))
    if ring <= planet + 2:
        raise ValueError("the ring needs more teeth than sun and planets leave it")
    if (sun + ring) % count:
        near = [r for d in range(1, count + 1) for r in (ring - d, ring + d) if (sun + r) % count == 0]
        raise ValueError(f"{count} planets cannot stand evenly: teeth of sun and ring together ({sun + ring}) must be a multiple of {count}. A ring with {min(near, key=lambda r: abs(r - ring))} teeth fits")
    off = ring - sun - 2 * planet
    gives = {"m": p["module"], "alpha": p["alpha"], "beta": beta, "ha": p["ha"], "c": p["c"], "fillet": p["fillet"], "play": p["backlash"] / 2}
    probe = teeth.Size(sun, **gives)
    one, two = probe.mt * (sun + planet) / 2, probe.mt * (ring - planet) / 2
    xs = xp = xr = 0.0
    if p["auto_shift"]:
        sin2 = math.sin(probe.at) ** 2
        least = 2 * (p["ha"] - 0.0) * math.cos(math.radians(beta)) / sin2             # teeth that need no shift
        xs = min(0.6, max(0.0, (least - sun) / least * 0.95))
        far = one if off == 0 else (one + two) / 2
        try:
            both = teeth.shift_for(sun + planet, far, probe.mt, probe.at, p["alpha"]) if off else 0.0
            apart = teeth.shift_for(ring - planet, far, probe.mt, probe.at, p["alpha"]) if off else 0.0
        except ValueError:
            raise ValueError(f"these teeth are too far from a set that fits: the ring should have about {sun + 2 * planet} teeth, sun + 2 × planet") from None
        xp = both - xs
        if off == 0 and planet < least and xp < 0:                       # both small: share it
            xs = xp = 0.0
        xr = xp + apart
        if max(abs(xs), abs(xp), abs(xr)) > 1.0 or abs(off) > 3:
            raise ValueError(f"these teeth are too far from a set that fits: the ring should have about {sun + 2 * planet} teeth, sun + 2 × planet")
    elif off:
        raise ValueError(f"without profile shift the ring needs sun + 2 × planet = {sun + 2 * planet} teeth, not {ring}")
    s, q, r = teeth.Size(sun, x=xs, **gives), teeth.Size(planet, x=xp, **gives), teeth.Size(ring, x=xr, inner=True, **gives)
    for size in (s, q):
        teeth.gear(size)                                     # works out where the involute begins
    r = teeth.Size(ring, x=xr, inner=True, trim=teeth.trimmed(q, r), **gives)
    inner, outer = teeth.pair(s, q), teeth.pair(q, r)
    a = inner["distance"]
    if count > 1 and 2 * a * math.sin(math.pi / count) < 2 * q.ra + 0.2:
        raise ValueError(f"{count} planets with {planet} teeth touch each other: fewer planets, or a larger sun")
    if a + q.ra > r.rf + 1e-6:
        raise ValueError("the planets do not fit into the ring: less profile shift or more clearance")
    return {"sun": s, "planet": q, "ring": r, "distance": a, "inner": inner, "outer": outer}


def willis(p: dict[str, Any], held: str, driven: str) -> dict[str, float]:
    """The speeds of sun, carrier, ring and planets (the planets' own axis, seen from outside) when the driven one makes one turn."""
    s, r = p["sun"], p["ring"]
    w = {held: 0.0, driven: 1.0}
    last = next(m for m in MEMBERS if m not in w)
    if last == "carrier":
        w["carrier"] = (s * w["sun"] + r * w["ring"]) / (s + r)
    elif last == "sun":
        w["sun"] = ((s + r) * w["carrier"] - r * w["ring"]) / s
    else:
        w["ring"] = ((s + r) * w["carrier"] - s * w["sun"]) / r
    w["planet"] = w["carrier"] - (w["sun"] - w["carrier"]) * s / p["planet"]
    return w


# -- places, speeds, angles -----------------------------------------------------------------------------------------------------------------

def _meshed(psi: float, t1: float, z1: float, z2: float, inside: bool, facing: float) -> float:
    """The angle of the second gear when a tooth of the first is at t1. ``psi``: where they touch, seen from the first; ``facing``: seen from the second."""
    u = (psi - t1) * z1 / (2 * math.pi)
    u = u - 0.5 if inside else 0.5 - u
    return facing - u * 2 * math.pi / z2


_held: dict[str, Any] = {}


def _kept(key: Any, make: Any) -> Any:
    """Bodies stay as long as their settings do: most changes touch one part."""
    name = repr(key)
    if name in _held:
        _held[name] = _held.pop(name)
    else:
        _held[name] = make()
        while len(_held) > 160:
            _held.pop(next(iter(_held)))
    return _held[name]


def _shape(one: dict[str, Any], **more: Any) -> dict[str, Any]:
    """{"bodies": [Body], "size", "outline", "high", "low"} of a part that turns as a whole."""
    p = {**one["p"], **more}

    def make() -> dict[str, Any]:
        kind = one["kind"]
        low = -p["hub_h"] if p.get("hub") in ("low", "both") else 0.0
        over = p.get("hub_h", 0) if p.get("hub") in ("high", "both") else 0.0
        if kind == "gear":
            body, s, outline = parts.gear(p)
            return {"bodies": [body], "size": s, "outline": outline, "low": low, "high": p["face"] + over, "mid": p["face"] / 2, "tip": s.ra, "foot": s.rf}
        if kind == "internal":
            body, s, outline = parts.internal(p, trim=one.get("trim", 0.0))
            return {"bodies": [body], "size": s, "outline": outline, "low": 0.0, "high": p["face"], "mid": p["face"] / 2, "tip": s.rf + p["rim"], "foot": s.rf}
        if kind == "rack":
            body, s, outline = parts.rack(p)
            return {"bodies": [body], "size": s, "outline": outline, "low": 0.0, "high": p["face"], "mid": p["face"] / 2, "tip": 0.0, "foot": 0.0}
        if kind == "bevel":
            body, s, outline, q = parts.bevel(p)
            return {"bodies": [body], "size": s, "outline": outline, "low": low, "high": q["top"], "mid": q["pitch_z"], "tip": q["tip"], "foot": q["foot"], "cone": q}
        if kind == "timing":
            body, s, outline = parts.timing(p)
            return {"bodies": [body], "size": s, "outline": outline, "low": low, "high": s["face"] + over, "mid": s["mid"], "tip": s["over"] / 2, "foot": s["foot"] / 2}
        bodies, s, outline = parts.belt(p)
        return {"bodies": bodies, "size": s, "outline": outline, "low": low, "high": s["face"] + over, "mid": s["mid"], "tip": s["tip"], "foot": s["foot"] / 2}
    return _kept((one["kind"], sorted(p.items()), one.get("trim", 0)), make)


def solved(doc: dict[str, Any]) -> dict[str, Any]:
    """Everything about a drive: for each part its place, speed, angle, sizes and bodies, the pairs that run together, and what is worth a warning."""
    rows = ordered(doc)
    by = {o["id"]: o for o in rows}
    notes: list[dict[str, str]] = []
    pairs, loops = [], []
    for one in rows:                                         # rings whose teeth would touch a gear below its involute get shorter ones
        over = by.get(one["parent"] or "")
        if over and one["mount"] == "mesh" and "internal" in (one["kind"], over["kind"]):
            gear, ring = (over, one) if one["kind"] == "internal" else (one, over)
            try:
                s = parts.size_of(gear["p"])
                teeth.gear(s)
                ring["trim"] = max(ring.get("trim", 0.0), teeth.trimmed(s, parts.size_of(ring["p"])))
            except ValueError as error:
                raise Wrong(one["id"], str(error)) from None
    for one in rows:
        over = by.get(one["parent"] or "")
        try:
            if one["kind"] == "planetary":
                one["set"] = planetary(one["p"])
                one["speeds"] = willis(one["p"], one["held"], one["input"])
                ring = one["set"]["ring"]
                one["made"] = {"low": 0.0, "high": one["p"]["face"], "mid": one["p"]["face"] / 2, "tip": ring.rf + one["p"]["rim"], "foot": 0.0}
            else:
                one["made"] = _shape(one)
            _place(one, over, pairs, loops)
        except Wrong:
            raise
        except ValueError as error:
            raise Wrong(one["id"], str(error)) from None
    _speeds(doc, rows, by)
    for one in rows:
        s = one["made"].get("size")
        if isinstance(s, teeth.Size):
            notes += [{"part": one["id"], "level": "warning", "text": n} for n in s.notes]
            if s.undercut and s.z < 30:
                notes.append({"part": one["id"], "level": "note", "text": "the teeth are undercut at the root; a little profile shift helps" if one["kind"] == "gear" else "the teeth are undercut at the root"})
    for q in pairs:
        if q["contact"] < 1.1:
            notes.append({"part": q["b"], "level": "warning", "text": f"only {q['contact']:.2f} teeth carry between {q['a']} and {q['b']}: below 1.1 it runs in jerks"})
    notes += _clashes(rows, pairs, loops)
    return {"rows": rows, "pairs": pairs, "belts": loops, "notes": notes}


def _place(one: dict[str, Any], over: dict[str, Any] | None, pairs: list[dict[str, Any]], loops: list[dict[str, Any]]) -> None:
    """Its frame (three axes as columns, and the origin), its angle at the time 0, and its speed for one turn of the first part."""
    one.update(frame=np.eye(3), at=np.zeros(3), turn=0.0, speed=1.0, slide=0.0)
    if one["kind"] == "planetary" and not over:
        return
    if not over:
        one["turn"] = one["angle"]
        return
    frame, at, mine, its = over["frame"], over["at"], one["made"], over["made"]
    phi = one["angle"]
    out = np.array([math.cos(phi), math.sin(phi), 0.0])
    along = its["mid"] - mine["mid"]
    if over["kind"] == "rack":
        raise ValueError("a rack is the end of a drive: nothing can be mounted on it")
    shaft = over["speeds"][over["output"]] * over["speed"] if over["kind"] == "planetary" else over["speed"]
    if one["mount"] == "coax":
        up = one["side"] == "above"
        z = its["high"] + one["gap"] - mine["low"] if up else its["low"] - one["gap"] - mine["high"]
        one.update(frame=frame, at=at + frame @ [0, 0, z], turn=phi + (over["turn"] if over["kind"] != "planetary" else 0.0), speed=shaft)
        return
    if one["mount"] == "belt":
        _belted(one, over, out, along, loops)
        return
    if one["kind"] == "bevel":
        mine_q, its_q = mine["cone"], its["cone"]
        a = math.radians(one["p"]["shaft"])
        back = -math.cos(a) * np.array([0, 0, 1.0]) + math.sin(a) * out               # from the tip of the cones to its foot
        touch = -math.cos(its_q["delta"]) * np.array([0, 0, 1.0]) + math.sin(its_q["delta"]) * out
        z2 = -back
        x2 = touch - (touch @ z2) * z2
        x2 /= np.linalg.norm(x2)
        own = np.array([x2, np.cross(z2, x2), z2]).T
        tip = at + frame @ [0, 0, its_q["apex_z"]]
        ratio = -over["p"]["teeth"] / one["p"]["teeth"]
        one.update(frame=frame @ own, at=tip - frame @ own @ [0, 0, mine_q["apex_z"]], speed=over["speed"] * ratio, turn=_meshed(phi, over["turn"], over["p"]["teeth"], one["p"]["teeth"], False, 0.0))
        a_, b_ = (teeth.Size(q["p"]["teeth"] / math.cos(c["delta"]), q["p"]["module"], q["p"]["alpha"], ha=q["p"]["ha"], c=q["p"]["c"], fillet=q["p"]["fillet"]) for q, c in ((over, its_q), (one, mine_q)))
        pairs.append({"a": over["id"], "b": one["id"], "kind": "bevel", "distance": None, "contact": teeth.pair(a_, b_)["contact"], "angle": one["p"]["alpha"], "ratio": abs(ratio), "r": [its_q["mean"], mine_q["mean"]], "delta": [its_q["delta"], mine_q["delta"]], "beta": 0.0})
        return
    s1, s2 = its["size"], mine["size"]
    beta = abs(parts.beta_of(one["p"]))
    wide = min(one["p"]["face"], over["p"]["face"]) * math.sin(math.radians(beta)) / (math.pi * one["p"]["module"])
    if one["kind"] == "rack":
        far = s1.r + over["p"]["x"] * over["p"]["module"] + one["offset"]
        y2 = -out
        own = np.array([np.cross(y2, [0, 0, 1.0]), y2, [0, 0, 1.0]]).T
        p = s2["pitch"]
        u = (phi - over["turn"]) * over["p"]["teeth"] / (2 * math.pi)
        odd = 0.0 if one["p"]["teeth"] % 2 else 0.5                          # an even rack has a gap at its middle
        slide = ((0.5 - u + odd + 0.5) % 1 - 0.5) * p
        depth = one["p"]["ha"] * one["p"]["module"] - over["p"]["x"] * over["p"]["module"]
        contact = (math.sqrt(max(0.0, s1.ra ** 2 - s1.rb ** 2)) - s1.r * math.sin(s1.at) + min(depth / math.sin(s1.at), s1.r * math.sin(s1.at))) / (s1.p * math.cos(s1.at))
        one.update(frame=frame @ own, at=at + frame @ (far * out + [0, 0, along]), speed=0.0, slide=over["speed"] * s1.r, turn=slide, rack_pitch=p)
        pairs.append({"a": over["id"], "b": one["id"], "kind": "rack", "distance": far, "contact": contact + wide, "angle": math.degrees(s1.at), "ratio": 0.0, "r": [s1.r, None], "beta": beta})
        return
    inside = "internal" in (one["kind"], over["kind"])
    q = teeth.pair(s1, s2) if one["kind"] != "gear" or over["kind"] != "internal" else teeth.pair(s2, s1)
    far = q["distance"] + (-one["offset"] if inside else one["offset"])
    sign = 1 if inside else -1
    ratio = sign * over["p"]["teeth"] / one["p"]["teeth"]
    psi = phi if not inside or over["kind"] == "internal" else phi + math.pi
    facing = psi if inside else phi + math.pi
    one.update(frame=frame, at=at + frame @ (far * out + [0, 0, along]), speed=over["speed"] * ratio, turn=_meshed(psi, over["turn"], over["p"]["teeth"], one["p"]["teeth"], inside, facing))
    rw = [far * v / q["distance"] for v in (q["rw"] if one["kind"] != "gear" or over["kind"] != "internal" else q["rw"][::-1])]
    pairs.append({"a": over["id"], "b": one["id"], "kind": "ring" if inside else "outer", "distance": far, "contact": q["contact"] + wide, "angle": q["angle"], "ratio": abs(ratio), "r": rw, "beta": beta})


def _belted(one: dict[str, Any], over: dict[str, Any], out: np.ndarray, along: float, loops: list[dict[str, Any]]) -> None:
    s1, s2 = over["made"]["size"], one["made"]["size"]
    r1, r2 = s1["pd"] / 2, s2["pd"] / 2
    far = one["distance"] or belts.near_distance(s1, s2, over["p"])
    if far <= over["made"]["tip"] + one["made"]["tip"] + 0.2:
        raise ValueError(f"the pulleys touch each other: their distance must be over {over['made']['tip'] + one['made']['tip']:.1f} mm")
    phi = one["angle"]
    psi = phi - math.acos((r1 - r2) / far)
    span = math.sqrt(far ** 2 - (r1 - r2) ** 2)
    turn = psi - ((psi - over["turn"]) * r1 + span) / r2
    one.update(frame=over["frame"], at=over["at"] + over["frame"] @ (far * out + [0, 0, along]), speed=over["speed"] * r1 / r2, turn=turn)
    loops.append({"a": over["id"], "b": one["id"], "distance": far, "r": [r1, r2], "angle": phi, "ratio": r1 / r2, **belts.loop(r1, r2, far, over["p"])})


def _speeds(doc: dict[str, Any], rows: list[dict[str, Any]], by: dict[str, Any]) -> None:
    """Turns per minute, torque and power, as if all the power went through each part; losses are not counted."""
    driver = by.get(str(doc.get("driver"))) or rows[0]
    if driver["kind"] == "rack":
        driver = rows[0]
    try:
        rpm = float(doc.get("rpm") or 0)
        load = doc.get("load") or {}
        value = float(load.get("value") or 0)
    except (TypeError, ValueError):
        raise ValueError("speed and load must be numbers") from None
    if abs(rpm) > 1e6 or not 0 <= value <= 1e9:
        raise ValueError("speed or load is out of reach")
    scale = rpm / driver["speed"]
    turns = abs(rpm) * 2 * math.pi / 60
    power = value if load.get("kind") == "power" else value * turns
    for one in rows:
        one["rpm"], one["v"] = one["speed"] * scale, one["slide"] * scale * 2 * math.pi / 60                       # a rack: mm/s
        one["power"] = power
        one["driver"] = one is driver
        here = abs(one["rpm"]) * 2 * math.pi / 60
        one["torque"] = power / here if here > 1e-12 else value if one is driver and load.get("kind") != "power" else 0.0
        if one["kind"] == "planetary":
            one["members"] = {k: v * one["rpm"] for k, v in one["speeds"].items()}
    for one in rows:
        one["ratio"] = driver["rpm"] / one["rpm"] if one["rpm"] else None


def _clashes(rows: list[dict[str, Any]], pairs: list[dict[str, Any]], loops: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Parts on parallel shafts that run into each other. Gears that are meant to touch are left out."""
    known = {frozenset((q["a"], q["b"])) for q in (*pairs, *loops)}
    found = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if frozenset((a["id"], b["id"])) in known or "rack" in (a["kind"], b["kind"]) or abs(a["frame"][:, 2] @ b["frame"][:, 2]) < 0.999:
                continue
            gap = a["frame"].T @ (b["at"] - a["at"])
            far, same = math.hypot(gap[0], gap[1]), a["frame"][:, 2] @ b["frame"][:, 2] > 0
            low, high = (gap[2] + b["made"]["low"], gap[2] + b["made"]["high"]) if same else (gap[2] - b["made"]["high"], gap[2] - b["made"]["low"])
            if high <= a["made"]["low"] + 1e-6 or low >= a["made"]["high"] - 1e-6:
                continue
            big, small = (a, b) if a["made"]["tip"] > b["made"]["tip"] else (b, a)
            if big["kind"] == "internal" and far + small["made"]["tip"] < big["made"]["size"].ra:
                continue
            if far < a["made"]["tip"] + b["made"]["tip"] - 1e-6:
                found.append({"part": b["id"], "level": "warning", "text": f"parts {a['id']} and {b['id']} run into each other"})
    return found


# -- bodies ---------------------------------------------------------------------------------------------------------------------------------

def member(p: dict[str, Any], of: dict[str, Any], what: str) -> tuple[Body, np.ndarray]:
    """Sun, planet or ring of a planetary set as a body."""
    gear = {k: v for k, v in p.items() if k in ("module", "alpha", "ha", "c", "fillet", "backlash", "face", "shape", "beta", "hand", "chamfer")}
    size = of[what]
    if what == "ring":
        full = parts.checked({**gear, "kind": "internal", "teeth": size.z, "x": size.x, "rim": p["rim"], "ring_holes": p["ring_holes"], "ring_hole_d": p["ring_hole_d"]})
        body, _, outline = parts.internal(full, trim=size.trim, hand=-1)
        return body, outline
    bore = {k: p[k] for k in ("bore", "bore_d", "bore_flat", "bore_room")} if what == "sun" else {"bore": "round" if p["planet_bore"] else "none", "bore_d": p["planet_bore"] or 1.0}
    full = parts.checked({**gear, **bore, "kind": "gear", "teeth": size.z, "x": size.x})
    body, _, outline = parts.gear(full, 1 if what == "sun" else -1)
    return body, outline


def bodies(one: dict[str, Any]) -> list[dict[str, Any]]:
    """The bodies of a part in its own frame: {"name", "body": Body, "key", "at", "turn", "spin", "orbit"}. Speeds in turns per minute."""
    if one["kind"] != "planetary":
        key = (one["kind"], sorted(one["p"].items()), one.get("trim", 0))
        return [{"name": ("lower half", "upper half")[k] if len(one["made"]["bodies"]) > 1 else "", "body": b, "key": (*key, k), "at": [0.0, 0.0, 0.0], "turn": one["turn"], "spin": one["rpm"], "slide": one["v"]} for k, b in enumerate(one["made"]["bodies"])]
    p, s, made = one["p"], one["set"], []
    forms = {w: _kept(("planetary", w, sorted(p.items())), lambda w=w: member(p, s, w)) for w in ("sun", "planet", "ring")}
    speeds, a, n = one["members"], s["distance"], p["planets"]
    made.append({"name": "sun", "body": forms["sun"][0], "turn": 0.0, "spin": speeds["sun"]})
    first = _meshed(0.0, 0.0, p["sun"], p["planet"], False, math.pi)
    for k in range(n):
        phi = 2 * math.pi * k / n
        made.append({"name": f"planet {k + 1}", "body": forms["planet"][0], "turn": _meshed(phi, 0.0, p["sun"], p["planet"], False, phi + math.pi), "spin": speeds["planet"], "orbit": {"r": a, "angle": phi, "rpm": speeds["carrier"]}})
    made.append({"name": "ring", "body": forms["ring"][0], "turn": _meshed(0.0, first, p["planet"], p["ring"], True, 0.0), "spin": speeds["ring"]})
    for q in made:
        q.update(key=("planetary", q["name"].split()[0], sorted(p.items())), at=[q["orbit"]["r"] * math.cos(q["orbit"]["angle"]), q["orbit"]["r"] * math.sin(q["orbit"]["angle"]), 0.0] if "orbit" in q else [0.0, 0.0, 0.0], slide=0.0)
    return made


def triangles(body: Body) -> np.ndarray:
    if not hasattr(body, "done"):
        body.done = body.triangles()
    return body.done


def flat(body: Body, z: float) -> Any:
    """The section of a body across its axis at the height z, without the cuts from the side."""
    slab = next((s for s in body.slabs if s[0] - 1e-6 <= z <= s[1] + 1e-6), body.slabs[0])
    t = min(1.0, max(0.0, (z - slab[0]) / (slab[1] - slab[0])))
    ring = slab[2] + (slab[3] - slab[2]) * t
    if isinstance(body, parts._Ring):
        holes = [h[2] for h in body.holes]
        return shapely.difference(Polygon(body.outer, [ring]), shapely.union_all(holes), grid_size=solids.GRID) if holes else Polygon(body.outer, [ring])
    return shapely.difference(Polygon(ring), body._open(z), grid_size=solids.GRID)


def groups(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Parts that are made in one piece."""
    made: dict[str, list[dict[str, Any]]] = {}
    root = {}
    for one in rows:
        root[one["id"]] = root[one["parent"]] if one["parent"] and one["mount"] == "coax" and one["join"]["one"] else one["id"]
        made.setdefault(root[one["id"]], []).append(one)
    return list(made.values())


def joined(group: list[dict[str, Any]]) -> tuple[Body, float]:
    """Several parts on one shaft as one body, in the frame of the first, with its bore through them all; and the lowest point of it."""
    first = group[0]
    bore = {k: first["p"][k] for k in ("bore", "bore_d", "bore_flat", "bore_room", "chamfer", "key", "key_w", "key_deep") if k in first["p"]}
    if first["p"]["bore"] in parts.BEARINGS or any(o["p"]["seat"] != "none" for o in group):
        raise Wrong(first["id"], "parts in one piece cannot have a seat for a bearing: make them apart")
    if any(len(o["made"]["bodies"]) > 1 for o in group):
        raise Wrong(first["id"], "a pulley in two halves cannot be in one piece with another part")
    rows = []
    for one in group:
        z = float((first["frame"].T @ (one["at"] - first["at"]))[2])
        try:
            held = _shape(one, **bore, joined=True)
        except ValueError as error:
            raise Wrong(one["id"], str(error)) from None
        rows.append((z, one["turn"] - first["turn"], held, one))
    rows.sort(key=lambda r: r[0] + r[2]["low"])
    whole = Body()
    for k, (z, turn, held, one) in enumerate(rows):
        body = held["bodies"][0]
        low, high = z + held["low"], z + held["high"]
        if k:
            before = rows[k - 1]
            start = before[0] + before[2]["high"]
            if low < start - 1e-6:
                raise Wrong(one["id"], "parts in one piece overlap: more distance between them")
            child = one if one["parent"] == before[3]["id"] else before[3]
            if low - start > 1e-6:
                if child["join"]["fill"] == "teeth":
                    small = min((before, rows[k]), key=lambda r: r[2]["tip"])
                    slab = small[2]["bodies"][0].slabs[-1 if small is before else 0]
                    ring = solids.turned(slab[3] if small is before else slab[2], small[1])
                else:
                    ring = circle((child["join"]["d"] or 1.9 * min(before[2]["foot"], held["foot"])) / 2)
                _, around = parts.bore_shape(first["p"])
                if float(np.hypot(*ring.T).min()) < around + 0.4:
                    raise Wrong(child["id"], "the shoulder between the parts leaves no wall around the bore")
                whole.slab(start, low, ring)
        for z0, z1, a, b, walls in body.slabs:
            whole.slab(z + z0, z + z1, solids.turned(a, turn), solids.turned(b, turn), walls)
        for z0, z1, shape in body.holes:
            whole.hole(max(z + z0, low), min(z + z1, high), _spun(shape, turn))
        for z0, z1, down, ring, shape in body.chamfers:
            whole.chamfers.append((z + z0, z + z1, down, solids.turned(ring, turn), _spun(shape, turn)))
        c, s = math.cos(turn), math.sin(turn)
        spin = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        for planes in body.cuts:
            n = planes[:, :3] @ spin.T
            whole.cuts.append(np.c_[n, planes[:, 3] + n[:, 2] * z])
    low, high = rows[0][0] + rows[0][2]["low"], rows[-1][0] + rows[-1][2]["high"]
    shape, _ = parts.bore_shape(first["p"])
    if shape is not None:
        whole.hole(low - 1, high + 1, shape)
        if first["p"]["chamfer"]:
            whole.chamfer(low, first["p"]["chamfer"], True, shape)
            whole.chamfer(high, first["p"]["chamfer"], False, shape)
    return whole, low


def _spun(shape: Any, angle: float) -> Any:
    return shapely.transform(shape, lambda q: solids.turned(q, angle)) if angle else shape


# -- what is said about it ---------------------------------------------------------------------------------------------------------------------

def facts(one: dict[str, Any], found: dict[str, Any]) -> list[dict[str, Any]]:
    """Groups of (label, number or text, unit) for the table beside the drawing. Lengths stay in mm; the page shows inches if wanted."""
    p, made = one["p"], one["made"]
    at = one["at"]
    low, high = (np.array([-made["tip"], -made["tip"], made["low"]]), np.array([made["tip"], made["tip"], made["high"]])) if one["kind"] != "rack" else (np.array([-made["size"]["long"] / 2, made["size"]["floor"], 0]), np.array([made["size"]["long"] / 2, made["size"]["top"], p["face"]]))
    rows = [["Center X, Y, Z", [float(v) for v in at], "mm"], ["Turns", one["rpm"], "rpm"] if one["kind"] != "rack" else ["Moves", one["v"], "mm/s"]]
    if one["ratio"] is not None:
        rows.append(["Driver turns for one turn of it", abs(one["ratio"]), ""])
    rows += [["Torque", one["torque"], "N·m"] if one["kind"] != "rack" else ["Force", 1000 * one["power"] / abs(one["v"]) if one["v"] else 0.0, "N"], ["Power", one["power"], "W"], ["Size", [float(v) for v in high - low], "mm"]]
    out = [{"title": "State and load", "rows": rows}]
    s = made.get("size")
    if one["kind"] == "planetary":
        t = one["set"]
        c = one["speeds"]
        out.append({"title": "The set", "rows": [["Ratio", 1 / c[one["output"]], ": 1"], *([m.capitalize() + (" (held)" if m == one["held"] else " (driven)" if m == one["input"] else " (output)"), one["members"][m], "rpm"] for m in MEMBERS), ["A planet turns", one["members"]["planet"], "rpm"],
                                                    ["Torque at the output", one["torque"] / abs(c[one["output"]]), "N·m"], ["Distance sun to planet", t["distance"], "mm"], ["Outer diameter", 2 * made["tip"], "mm"], ["Contact ratio sun/planet", t["inner"]["contact"], ""], ["Contact ratio planet/ring", t["outer"]["contact"], ""]]})
        for name in ("sun", "planet", "ring"):
            q = t[name]
            out.append({"title": name.capitalize(), "rows": [["Pitch diameter", 2 * q.r, "mm"], ["Tip diameter", 2 * q.ra, "mm"], ["Root diameter", 2 * q.rf, "mm"], ["Profile shift", q.x, "× m"]]})
    elif isinstance(s, teeth.Size):
        c = made.get("cone")
        scale = 1.0 if not c else math.cos(c["delta"])
        rows = [["Module", p["module"], "mm"], ["Diametral pitch", 25.4 / p["module"], "1/in"], ["Pitch diameter", 2 * s.r * scale, "mm"]]
        rows += [["Base diameter", 2 * s.rb, "mm"], ["Tip diameter", 2 * s.ra, "mm"], ["Root diameter", 2 * s.rf, "mm"], ["The involute begins at", 2 * s.start, "mm"], ["Transverse module", s.mt, "mm"]] if not c else \
                [["Outer diameter", 2 * c["tip"], "mm"], ["Angle of the pitch cone", math.degrees(c["delta"]), "°"], ["Length of the cone", c["far"], "mm"], ["Tip of the cone above the foot", c["apex_z"], "mm"], ["Teeth of the unrolled gear", s.z, ""]]
        rows += [["Pitch", s.p, "mm"], ["Face width", p["face"], "mm"]]
        out.append({"title": "Sizes", "rows": rows})
        thick = 2 * s.half if one["kind"] != "internal" else s.p - 2 * s.half
        out.append({"title": "Teeth", "rows": [["Pressure angle", p["alpha"], "°"], ["Helix angle", abs(parts.beta_of(p)), "°"], ["Head / foot", [abs(s.ra - s.r), abs(s.r - s.rf)], "mm"], ["Whole depth", abs(s.ra - s.rf), "mm"], ["Profile shift", p.get("x", 0.0) * p["module"], "mm"],
                                                 ["Tooth / gap on the pitch circle", [thick, s.p - thick], "mm"], ["Backlash of a pair", p["backlash"], "mm"], ["Undercut", "yes" if s.undercut else "no", ""]]})
        if one["kind"] == "gear" and p["shape"] == "straight":
            span = max(2, round(p["teeth"] * p["alpha"] / 180 + 0.5))
            w = p["module"] * math.cos(s.at) * (math.pi * (span - 0.5) + p["teeth"] * teeth.inv(s.at)) + 2 * p["x"] * p["module"] * math.sin(s.at) - p["backlash"] / 2 * math.cos(s.at)
            out[-1]["rows"].append([f"Measured over {span} teeth", w, "mm"])
    elif one["kind"] == "rack":
        out.append({"title": "Sizes", "rows": [["Module", p["module"], "mm"], ["Pitch", s["pitch"], "mm"], ["Length", s["long"], "mm"], ["Pitch line above the back", -s["floor"], "mm"], ["Whole depth", (2 * p["ha"] + p["c"]) * p["module"], "mm"], ["Way for one turn of the gear", abs(one["slide"]) * 2 * math.pi if one["slide"] else None, "mm"]]})
    else:
        out.append({"title": "Sizes", "rows": [["Pitch diameter", s["pd"], "mm"], ["Outer diameter", s["od"], "mm"], ["With flanges", 2 * made["tip"], "mm"], *([["Pitch of the belt", s["pitch"], "mm"], ["Pitch line over the teeth", s["u"], "mm"], ["Depth of a groove", s["depth"], "mm"]] if one["kind"] == "timing" else [["Bottom of the groove", s["foot"], "mm"]]), ["Height", s["face"], "mm"]]})
        if s.get("note"):
            out[-1]["note"] = s["note"]
    for q in found["pairs"]:
        if one["id"] in (q["a"], q["b"]):
            out.append({"title": f"Runs with {q['b'] if q['a'] == one['id'] else q['a']}", "rows": _forces(one, q)})
    for q in found["belts"]:
        if one["id"] in (q["a"], q["b"]):
            pull = 1000 * one["torque"] / (q["r"][0 if q["a"] == one["id"] else 1]) if one["torque"] else 0.0
            out.append({"title": f"Belt to {q['b'] if q['a'] == one['id'] else q['a']}", "rows": [["Distance of the shafts", q["distance"], "mm"], ["Length of the belt", q["length"], "mm"], *([["Teeth of the belt", q["belt_teeth"], ""], ["Distance for a whole number", q["whole"], "mm"]] if q.get("belt_teeth") else []),
                                                                                                             ["Wraps around", q["wrap"][0 if q["a"] == one["id"] else 1], "°"], ["Pull by the torque", pull, "N"]]})
    return [{**g, "rows": [r for r in g["rows"] if r[1] is not None]} for g in out]


def _forces(one: dict[str, Any], q: dict[str, Any]) -> list[list[Any]]:
    k = 0 if q["a"] == one["id"] else 1
    rows = [["Distance of the shafts", q["distance"], "mm"], ["Working pressure angle", q["angle"], "°"], ["Contact ratio", q["contact"], ""]]
    r = q["r"][k]
    push = 1000 * one["torque"] / r if r else 1000 * one["power"] / abs(one["v"]) if one.get("v") else 0.0
    tan = math.tan(math.radians(q["angle"]))
    if q["kind"] == "bevel":
        d = q["delta"][k]
        radial, axial = push * tan * math.cos(d), push * tan * math.sin(d)
    else:
        radial, axial = push * tan, push * math.tan(math.radians(q["beta"]))
    if one["p"].get("shape") == "herringbone":
        axial = 0.0
    return rows + [["Force along the turn", push, "N"], ["Force between the shafts", radial, "N"], ["Force along the shaft", axial, "N"]]
