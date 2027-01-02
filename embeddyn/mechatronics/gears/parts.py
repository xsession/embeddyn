"""One part of a drive: its settings, and the bodies they make. A part lies with the lower face of its teeth at z = 0 and its axis at x = y = 0."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import shapely
from shapely.geometry import Polygon, box

from . import belts, solids, teeth
from .solids import Body, circle, frame_along, prism, turned

KINDS = {"gear": "Gear", "internal": "Ring gear", "rack": "Rack", "planetary": "Planetary gear set", "bevel": "Bevel gear", "timing": "Timing belt pulley", "belt": "Belt pulley"}
TOOTHED, ROUND = ("gear", "internal", "rack", "planetary", "bevel"), ("gear", "bevel", "timing", "belt")
# what a shaft needs: (title, across, and for a flat one the height over the flat). Sizes of ready motors differ a little: measure yours.
BORES = {"round": ("Round", None), "none": ("No bore", None), "dshaft": ("D shaft", None), "hex": ("Hexagon", None), "n20": ("N20 motor, 3 mm D", (3.0, 2.5)), "tt": ("TT motor, 5.4 × 3.7", (5.4, 3.7)),
         "stepper5": ("NEMA 17 stepper, 5 mm D", (5.0, 4.5)), "sg90": ("SG90 servo, press fit", (4.7, 0)), "servo25": ("25T servo (MG996R), press fit", (5.8, 0)), "horn25": ("25T round horn, 4 × M3", (8.0, 0)),
         "608": ("Bearing 608, 22 × 7", (22.0, 7.0)), "688": ("Bearing 688, 16 × 5", (16.0, 5.0)), "625": ("Bearing 625, 16 × 5", (16.0, 5.0)), "624": ("Bearing 624, 13 × 5", (13.0, 5.0))}
BEARINGS = ("608", "688", "625", "624")
STARTS = {"bevel": {"module": 2.0}, "internal": {"teeth": 40}}         # a new part of this kind, where the usual settings do not go together
KEYS = ((6, 8, 2, 1.0), (8, 10, 3, 1.4), (10, 12, 4, 1.8), (12, 17, 5, 2.3), (17, 22, 6, 2.8), (22, 30, 8, 3.3), (30, 38, 10, 3.3), (38, 44, 12, 3.3), (44, 50, 14, 3.8), (50, 58, 16, 4.3), (58, 65, 18, 4.4))         # DIN 6885: shaft over, up to, width, depth in the hub
NUTS = {"M2": (4.2, 1.4, 2.0), "M3 thin": (5.7, 2.0, 3.0), "M3 wide": (8.2, 1.7, 3.0), "M4": (7.2, 2.4, 4.0)}                      # side, thickness with 0.2 mm of room, screw

N, B, C = "number", "flag", "choice"
ALL = tuple(KINDS)


def _f(key: str, label: str, kind: str, first: Any, group: str, kinds: Any = ALL, low: float = 0, high: float = 1000, unit: str = "mm", when: dict[str, Any] | None = None, options: Any = None, step: float = 0.1, hint: str = "") -> dict[str, Any]:
    return {"key": key, "label": label, "type": kind, "first": first, "group": group, "kinds": list(kinds), **({"low": low, "high": high, "unit": unit, "step": step} if kind == N else {}), **({"when": when} if when else {}),
            **({"options": [[str(k), v] for k, v in (options.items() if isinstance(options, dict) else options)]} if options else {}), **({"hint": hint} if hint else {})}


PLAIN, SPUR = ("gear", "bevel", "timing", "belt"), ("gear", "internal", "rack")
FIELDS = [
    _f("module", "Module", N, 1.0, "teeth", TOOTHED, 0.1, 50, step=0.05, hint="Across the tooth. Gears that run together have the same"),
    _f("profile", "Belt", C, "GT2", "teeth", ("timing",), options=[(k, v["title"]) for k, v in belts.PROFILES.items()]),
    _f("teeth", "Teeth", N, 20, "teeth", ("gear", "internal", "rack", "bevel", "timing"), 4, 400, "", step=1),
    _f("mate", "Teeth of its partner", N, 20, "teeth", ("bevel",), 4, 400, "", step=1, hint="Both cones follow from it. A partner that is mounted here takes its own teeth"),
    _f("shaft", "Angle of the shafts", N, 90.0, "teeth", ("bevel",), 20, 150, "°", step=1),
    _f("sun", "Teeth of the sun", N, 12, "teeth", ("planetary",), 5, 200, "", step=1), _f("planet", "Teeth of a planet", N, 9, "teeth", ("planetary",), 5, 200, "", step=1), _f("ring", "Teeth of the ring", N, 30, "teeth", ("planetary",), 15, 400, "", step=1),
    _f("planets", "Planets", N, 3, "teeth", ("planetary",), 1, 12, "", step=1),
    _f("auto_shift", "Work out the profile shifts", B, True, "teeth", ("planetary",), hint="Without undercut, and for teeth that do not add up exactly"),
    _f("face", "Width of the teeth", N, 8.0, "teeth", ("gear", "internal", "rack", "planetary", "bevel"), 0.5, 500, step=0.5),
    _f("belt_width", "Width of the belt", N, 6.0, "teeth", ("timing",), 1, 200, step=1), _f("room", "Room beside the belt", N, 1.0, "teeth", ("timing",), 0, 20, step=0.5, hint="With flanges 1 mm up to a belt of 15 mm, 2 mm up to 25, else 3 mm; without flanges 3 to 6 mm"),
    _f("shape", "Teeth run", C, "straight", "teeth", (*SPUR, "planetary"), options={"straight": "Straight", "helical": "Helical", "herringbone": "Herringbone"}),
    _f("beta", "Helix angle", N, 20.0, "teeth", (*SPUR, "planetary"), 1, 45, "°", {"shape": ["helical", "herringbone"]}, step=1), _f("hand", "Hand", C, "right", "teeth", (*SPUR, "planetary"), when={"shape": ["helical", "herringbone"]}, options={"right": "Right", "left": "Left"}, hint="A gear mounted on another takes the hand that fits"),
    _f("backlash", "Backlash", N, 0.1, "teeth", TOOTHED, 0, 3, step=0.01, hint="Between two gears that run together; each gives half of it"),
    _f("rim", "Wall of the ring", N, 6.0, "teeth", ("internal", "planetary"), 0.5, 200, step=0.5), _f("rack_height", "Height below the teeth", N, 6.0, "teeth", ("rack",), 0.5, 200, step=0.5),
    _f("back", "Thickness of the back", N, 2.0, "teeth", ("bevel",), 0, 100, step=0.5), _f("groove_room", "Room in the grooves", N, 0.0, "teeth", ("timing",), -0.3, 0.6, step=0.05, hint="Printed grooves come out narrow: 0.1 to 0.2 helps"),
    _f("alpha", "Pressure angle", N, 20.0, "more", TOOTHED, 10, 35, "°", step=0.5), _f("x", "Profile shift", N, 0.0, "more", ("gear", "internal"), -1, 1, "× m", step=0.05), _f("ha", "Head", N, 1.0, "more", TOOTHED, 0.4, 1.5, "× m", step=0.05),
    _f("c", "Clearance", N, 0.25, "more", TOOTHED, 0.05, 0.6, "× m", step=0.05), _f("fillet", "Rounding at the root", N, 0.3, "more", TOOTHED, 0, 0.6, "× m", step=0.05),
    _f("belt_type", "Belt", C, "round", "teeth", ("belt",), options=belts.TYPES), _f("od", "Outer diameter", N, 30.0, "teeth", ("belt",), 4, 1000, step=1),
    _f("cord", "Thickness of the cord", N, 3.0, "teeth", ("belt",), 0.5, 50, when={"belt_type": ["round", "square"]}), _f("groove", "Groove", C, "half", "teeth", ("belt",), when={"belt_type": ["round"]}, options={"half": "Half round", "u": "Deep (U)"}),
    _f("vee", "Size", C, "2L", "teeth", ("belt",), when={"belt_type": ["vee"]}, options={**{k: v["title"] for k, v in belts.VEES.items()}, "own": "Own size"}),
    _f("vee_top", "Width at the top", N, 6.4, "teeth", ("belt",), 1, 60, when={"belt_type": ["vee"], "vee": ["own"]}), _f("vee_deep", "Depth", N, 4.8, "teeth", ("belt",), 0.5, 60, when={"belt_type": ["vee"], "vee": ["own"]}), _f("vee_angle", "Angle", N, 38.0, "teeth", ("belt",), 20, 90, "°", {"belt_type": ["vee"], "vee": ["own"]}, step=1),
    _f("flat_width", "Width of the belt", N, 8.0, "teeth", ("belt",), 1, 300, when={"belt_type": ["flat"]}), _f("flat_thick", "Thickness of the belt", N, 1.5, "teeth", ("belt",), 0.1, 20, when={"belt_type": ["flat"]}), _f("flat_face", "Keeps the belt by", C, "flanges", "teeth", ("belt",), when={"belt_type": ["flat"]}, options={"flanges": "Flanges", "crown": "A crowned face"}), _f("crown", "Height of the crown", N, 0.5, "teeth", ("belt",), 0.05, 5, when={"belt_type": ["flat"], "flat_face": ["crown"]}, step=0.05),
    _f("grooves", "Grooves", N, 1, "teeth", ("belt",), 1, 12, "", step=1), _f("edge", "Wall at the sides", N, 1.8, "teeth", ("belt",), 0.4, 50), _f("between", "Wall between grooves", N, 1.5, "teeth", ("belt",), 0.4, 50, when={"grooves": ["more"]}), _f("belt_room", "Room for the belt", N, 0.15, "teeth", ("belt",), 0, 2, step=0.05),
    _f("split", "In two halves, to print without supports", B, False, "teeth", ("belt",), when={"grooves": [1]}), _f("step2", "A second, other diameter", B, False, "teeth", ("belt",)), _f("od2", "Its diameter", N, 20.0, "teeth", ("belt",), 4, 1000, when={"step2": [True]}, step=1),
    _f("flange", "Flanges", C, "none", "flange", ("timing",), options={"none": "None", "both": "Both sides", "low": "Below", "high": "Above"}), _f("flange_over", "Wider than the teeth by", N, 3.0, "flange", ("timing",), 0.5, 50, when={"flange": ["both", "low", "high"]}, step=0.5, hint="On each side"), _f("flange_thick", "Thickness", N, 1.5, "flange", ("timing",), 0.4, 20, when={"flange": ["both", "low", "high"]}),
    _f("bore", "Bore", C, "round", "bore", (*PLAIN, "planetary"), options={k: v[0] for k, v in BORES.items()}), _f("bore_d", "Diameter", N, 5.0, "bore", (*PLAIN, "planetary"), 0.5, 500, when={"bore": ["round", "dshaft", "hex"]}, hint="Of a hexagon: from flat to flat"), _f("bore_flat", "Over the flat", N, 4.5, "bore", (*PLAIN, "planetary"), 0.5, 500, when={"bore": ["dshaft"]}),
    _f("planet_bore", "Bore of the planets", N, 3.0, "bore", ("planetary",), 0, 200), _f("ring_holes", "Screw holes in the ring", N, 0, "bore", ("planetary", "internal"), 0, 24, "", step=1), _f("ring_hole_d", "Their diameter", N, 3.2, "bore", ("planetary", "internal"), 0.5, 30),
    _f("bore_room", "Room for the shaft", N, 0.0, "bore", (*PLAIN, "planetary"), -0.5, 1, step=0.05, hint="Added to the diameter"), _f("chamfer", "Chamfer", N, 0.0, "bore", (*PLAIN, "planetary"), 0, 5), _f("double", "Two bearings, one from each side", B, False, "bore", PLAIN, when={"bore": list(BEARINGS)}),
    _f("key", "Keyway", B, False, "bore", PLAIN, when={"bore": ["round"]}), _f("key_w", "Width of the key", N, 2.0, "bore", PLAIN, 0.5, 60, when={"key": [True], "bore": ["round"]}), _f("key_deep", "Depth in the hub", N, 1.0, "bore", PLAIN, 0.3, 30, when={"key": [True], "bore": ["round"]}, hint="DIN 6885 gives both by the shaft"),
    _f("hub", "Hub", C, "none", "hub", PLAIN, options={"none": "None", "high": "Above", "low": "Below", "both": "Both sides"}), _f("hub_d", "Diameter", N, 12.0, "hub", PLAIN, 1, 500, when={"hub": ["high", "low", "both"]}, step=0.5), _f("hub_h", "Height", N, 5.0, "hub", PLAIN, 0.5, 500, when={"hub": ["high", "low", "both"]}, step=0.5),
    _f("screws", "Set screws", C, "0", "hub", PLAIN, options={"0": "None", "1": "One", "90": "Two at 90°", "180": "Two at 180°"}), _f("screw_d", "Diameter of their holes", N, 3.0, "hub", PLAIN, 0.5, 30, when={"screws": ["1", "90", "180"]}),
    _f("nut", "Pockets for square nuts", B, False, "hub", PLAIN, when={"screws": ["1", "90", "180"]}), _f("nut_w", "Side of the nut", N, 5.7, "hub", PLAIN, 1, 50, when={"nut": [True], "screws": ["1", "90", "180"]}), _f("nut_t", "Thickness of the nut", N, 2.0, "hub", PLAIN, 0.5, 30, when={"nut": [True], "screws": ["1", "90", "180"]}), _f("nut_wall", "Wall to the bore", N, 2.0, "hub", PLAIN, 0.4, 50, when={"nut": [True], "screws": ["1", "90", "180"]}),
    _f("holes", "Holes in the face", N, 0, "holes", PLAIN, 0, 24, "", step=1), _f("holes_pcd", "On a circle of", N, 12.0, "holes", PLAIN, 1, 900, when={"holes": ["more"]}, step=0.5), _f("holes_d", "Diameter", N, 3.2, "holes", PLAIN, 0.3, 100, when={"holes": ["more"]}), _f("holes_kind", "Kind", C, "through", "holes", PLAIN, when={"holes": ["more"]}, options={"through": "Through", "sink": "Countersunk 90°", "head": "For a cylinder head"}),
    _f("head_d", "Diameter of the head", N, 6.2, "holes", PLAIN, 0.5, 150, when={"holes": ["more"], "holes_kind": ["sink", "head"]}), _f("head_deep", "Depth of the head", N, 3.0, "holes", PLAIN, 0.2, 100, when={"holes": ["more"], "holes_kind": ["head"]}),
    _f("seat", "Seat for a bearing", C, "none", "seat", PLAIN, options={"none": "None", "high": "Above", "both": "Both sides"}), _f("seat_d", "Outer diameter of the bearing", N, 16.0, "seat", PLAIN, 2, 500, when={"seat": ["high", "both"]}), _f("seat_deep", "Its thickness", N, 5.0, "seat", PLAIN, 0.5, 100, when={"seat": ["high", "both"]}), _f("seat_room", "Room", N, 0.1, "seat", PLAIN, -0.3, 0.6, when={"seat": ["high", "both"]}, step=0.05),
    _f("circlip", "Groove for a circlip", B, False, "seat", PLAIN, when={"seat": ["high", "both"]}), _f("circlip_w", "Width of the groove", N, 1.1, "seat", PLAIN, 0.5, 6, when={"circlip": [True], "seat": ["high", "both"]}, step=0.05),
    _f("web", "Lighter", C, "none", "web", PLAIN, options={"none": "Solid", "recess": "Recess", "ribs": "Recess with ribs", "holes": "Round holes"}), _f("web_count", "How many", N, 6, "web", PLAIN, 3, 16, "", when={"web": ["ribs", "holes"]}, step=1), _f("web_thick", "Thickness that stays", N, 2.8, "web", PLAIN, 0.6, 200, when={"web": ["recess", "ribs"]}), _f("web_side", "Hollowed from", C, "high", "web", PLAIN, when={"web": ["recess", "ribs"]}, options={"high": "Above", "both": "Both sides"}),
    _f("rack_holes", "Screw holes", N, 0, "holes", ("rack",), 0, 40, "", step=1), _f("rack_side", "Seen on", C, "back", "holes", ("rack",), when={"rack_holes": ["more"]}, options={"back": "The back", "teeth": "The teeth", "high": "The upper side", "low": "The lower side", "left": "The left end", "right": "The right end"}), _f("rack_hole_d", "Diameter", N, 3.2, "holes", ("rack",), 0.3, 50, when={"rack_holes": ["more"]}), _f("rack_hole_deep", "Depth", N, 0.0, "holes", ("rack",), 0, 1000, when={"rack_holes": ["more"]}, hint="0: all the way through"),
    _f("rack_kind", "Kind", C, "through", "holes", ("rack",), when={"rack_holes": ["more"]}, options={"through": "Plain", "sink": "Countersunk 90°", "head": "For a cylinder head"}), _f("rack_head_d", "Diameter of the head", N, 6.2, "holes", ("rack",), 0.5, 80, when={"rack_holes": ["more"], "rack_kind": ["sink", "head"]}), _f("rack_head_deep", "Depth of the head", N, 3.0, "holes", ("rack",), 0.2, 80, when={"rack_holes": ["more"], "rack_kind": ["head"]}),
]
BY_KEY = {f["key"]: f for f in FIELDS}
WHOLE = {f["key"] for f in FIELDS if f.get("step") == 1 and isinstance(f["first"], int)}


def checked(part: dict[str, Any]) -> dict[str, Any]:
    """All settings of a part's kind, filled in; a value that cannot be is an error that names it."""
    kind = part.get("kind")
    if kind not in KINDS:
        raise ValueError(f"unknown kind of part: {kind!r}")
    made = {"kind": kind}
    for f in FIELDS:
        if kind not in f["kinds"]:
            continue
        v = part.get(f["key"])
        if v is None:
            v = f["first"]
        elif f["type"] == N:
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{f['label']} is no number") from None
            if not (f["low"] - 1e-9 <= v <= f["high"] + 1e-9):
                raise ValueError(f"{f['label']} must be from {f['low']:g} to {f['high']:g}{' ' + f['unit'] if f['unit'] else ''}, not {v:g}")
            if f["key"] in WHOLE:
                if v != round(v):
                    raise ValueError(f"{f['label']} must be a whole number")
                v = int(v)
        elif f["type"] == C:
            v = str(v)
            if v not in [o[0] for o in f["options"]]:
                raise ValueError(f"{f['label']}: {v!r} is none of its choices")
        else:
            v = bool(v)
        made[f["key"]] = v
    return made


def beta_of(p: dict[str, Any]) -> float:
    """The helix angle in degrees, above 0 for a right-handed one."""
    return 0.0 if p.get("shape", "straight") == "straight" else p["beta"] * (1 if p["hand"] == "right" else -1)


def size_of(p: dict[str, Any], **other: Any) -> teeth.Size:
    """The circles of a gear or ring."""
    given = {"z": p.get("teeth"), "x": p.get("x", 0.0), "inner": p["kind"] == "internal", **other}
    return teeth.Size(m=p["module"], alpha=p["alpha"], beta=abs(beta_of(p)), ha=p["ha"], c=p["c"], fillet=p["fillet"], play=p["backlash"] / 2, **given)


def key_for(shaft: float) -> tuple[float, float] | None:
    """Width of the key and its depth in the hub for a shaft (DIN 6885)."""
    return next(((w, t) for low, high, w, t in KEYS if low < shaft <= high), None)


# -- openings along the axis -----------------------------------------------------------------------------------------------------------

def bore_shape(p: dict[str, Any]) -> tuple[Any, float]:
    """(the opening for the shaft or None, the radius of the circle around it)."""
    kind, room = p["bore"], p["bore_room"]
    across, flat = (p["bore_d"], p["bore_flat"]) if kind in ("round", "dshaft", "hex") else BORES[kind][1] or (0, 0)
    if kind == "none":
        return None, 0.0
    if kind in BEARINGS:                                       # the shaft and the inner ring pass freely; the seat is made apart
        r = across / 2 - max(1.2, 0.11 * across)
        return Polygon(circle(r)), r
    r = (across + room) / 2
    if kind == "hex":
        a = np.arange(6) * math.pi / 3 + math.pi / 6
        return Polygon(np.c_[np.cos(a), np.sin(a)] * r / math.cos(math.pi / 6)), r / math.cos(math.pi / 6)
    shape = Polygon(circle(r))
    if kind in ("dshaft", "n20", "stepper5"):
        if not across / 2 < flat <= across:
            raise ValueError("the D shaft: what is left over the flat must lie between half and the whole diameter")
        shape = shape.intersection(box(-r - 1, -r - 1, r + 1, flat + room / 2 - across / 2))
    elif kind == "tt":
        shape = shape.intersection(box(-r - 1, -(flat + room) / 2, r + 1, (flat + room) / 2))
    elif kind == "round" and p.get("key"):
        high = r + p["key_deep"]
        if p["key_w"] >= 2 * r:
            raise ValueError("the key is wider than the shaft")
        return shapely.union(shape, box(-p["key_w"] / 2, 0, p["key_w"] / 2, high), grid_size=solids.GRID), math.hypot(high, p["key_w"] / 2)
    return shape, r


def _through(body: Body, p: dict[str, Any], low: float, high: float, free: float, valley: float, face: tuple[float, float]) -> dict[str, float]:
    """Cuts the openings into a round body from ``low`` to ``high``. ``free``: the radius inside which nothing else is; ``valley``: the angle of a gap between teeth."""
    bore, around = bore_shape(p)
    inner = around
    far = high + 1
    if bore is not None:
        if around >= free - 0.3:
            raise ValueError(f"the bore leaves no wall: there are {free:.1f} mm from the middle to the teeth")
        if not p.get("joined"):                                # several parts in one piece get their bore together (drive.py)
            body.hole(low - 1, far, bore)
        if p["chamfer"] and not p.get("joined") and p["bore"] not in BEARINGS:
            if p["chamfer"] * 2 >= high - low:
                raise ValueError("the chamfers of the bore are higher than the part")
            body.chamfer(low, p["chamfer"], True, bore)
            body.chamfer(high, p["chamfer"], False, bore)
    seats = []
    if p["bore"] in BEARINGS:
        d, t = BORES[p["bore"]][1]
        seats = [(d + p["bore_room"], t, "both" if p["double"] else "high", False)]
    if p["seat"] != "none":
        seats.append((p["seat_d"] + p["seat_room"], p["seat_deep"], p["seat"], p["circlip"]))
    if len(seats) > 1:
        raise ValueError("the bore is a seat for a bearing already: choose another bore, or no second seat")
    seated = 0.0
    for d, t, where, clip in seats:
        deep = t + ((p["circlip_w"] + 0.6) if clip else 0)
        groove = d + max(0.6, 0.05 * d) if clip else d
        if groove / 2 >= free - 0.6:
            raise ValueError(f"the seat of the bearing leaves no wall: it is {groove:.1f} mm wide, and there are {2 * free:.1f} mm")
        if deep * (2 if where == "both" else 1) > high - low - 0.4:
            raise ValueError(f"the part is {high - low:.1f} mm high: too low for this bearing")
        seat, slot, inner, seated = Polygon(circle(d / 2)), Polygon(circle(groove / 2)), max(inner, groove / 2), deep
        for up in ((True, False) if where == "both" else (True,)):
            body.hole(*((high - deep, far) if up else (low - 1, low + deep)), seat)
            if clip:
                z = high - deep + t if up else low + deep - t
                body.hole(*((z, z + p["circlip_w"]) if up else (z - p["circlip_w"], z)), slot)
    hub = p["hub_d"] / 2 if p["hub"] != "none" else 0
    if hub and hub <= max(inner, around + p["chamfer"]) + 0.3:
        raise ValueError(f"the hub needs a diameter over {2 * max(inner, around + p['chamfer']) + 0.6:.1f} mm, or it has no wall")
    if p["holes"] or p["bore"] == "horn25":
        count, pcd, d, kind = (p["holes"], p["holes_pcd"], p["holes_d"], p["holes_kind"]) if p["holes"] else (4, 14.0, 3.2, "through")
        head = p["head_d"] if kind != "through" else d
        if pcd / 2 - head / 2 < inner + 0.4 or pcd / 2 + head / 2 > free - 0.4 or (count > 1 and 2 * pcd / 2 * math.sin(math.pi / count) < head + 0.4):
            raise ValueError(f"the holes in the face do not fit: their circle must keep them between {2 * inner:.1f} and {2 * free:.1f} mm, apart from each other")
        if hub and p["hub"] in ("high", "both") and pcd / 2 - head / 2 < hub < pcd / 2 + head / 2:
            raise ValueError("the holes in the face meet the edge of the hub")
        top = high if not hub or pcd / 2 < hub else face[1]
        for k in range(count):
            a = 2 * math.pi * k / count + math.pi / count
            one = Polygon(circle(d / 2, 48) + [pcd / 2 * math.cos(a), pcd / 2 * math.sin(a)])
            body.hole(low - 1, far, one)
            if kind == "head":
                body.hole(top - min(p["head_deep"], top - low - 0.4), far, Polygon(circle(head / 2, 48) + [pcd / 2 * math.cos(a), pcd / 2 * math.sin(a)]))
            elif kind == "sink":
                if (head - d) / 2 > top - low - 0.2:
                    raise ValueError("the countersinks are deeper than the part")
                body.chamfer(top, (head - d) / 2, False, one)
        inner = max(inner, pcd / 2 + head / 2) if p["web"] != "none" else inner
    _screws(body, p, low, high, face, around, free, valley)
    if p["web"] != "none":
        _web(body, p, face, max(inner + 1.6, hub), free)
    return {"bore": around, "seat": seated}


def _screws(body: Body, p: dict[str, Any], low: float, high: float, face: tuple[float, float], around: float, free: float, valley: float) -> None:
    if p["screws"] == "0":
        return
    if p["bore"] == "none" or p["bore"] in BEARINGS:
        raise ValueError("set screws need a bore with a shaft")
    above = p["hub"] in ("high", "both")
    z0, z1 = (face[1], high) if above else (low, face[0]) if p["hub"] == "low" else face
    z = (z0 + z1) / 2
    first = valley if p["hub"] == "none" else 0.0
    if p["screw_d"] > z1 - z0 - 0.4:
        raise ValueError(f"the set screws need {p['screw_d'] + 0.4:.1f} mm of height, there are {z1 - z0:.1f} mm")
    outer = p["hub_d"] / 2 if p["hub"] != "none" else free
    for a in (first, *((first + math.radians(float(p["screws"])),) if p["screws"] != "1" else ())):
        way = np.array([math.cos(a), math.sin(a), 0.0])
        if p["nut"]:
            w, t, near = p["nut_w"], p["nut_t"], around + p["nut_wall"]
            corner = math.hypot(near + t, w / 2)
            if corner > outer - 0.4:
                raise ValueError(f"the pocket for the nut does not fit: it reaches {corner:.1f} mm from the middle, of {outer:.1f} mm")
            pocket = Polygon(turned(np.array([[near, -w / 2], [near + t, -w / 2], [near + t, w / 2], [near, w / 2]]), a))
            deep = z - w / 2 if above or p["hub"] == "none" else z + w / 2
            if above or p["hub"] == "none":
                body.hole(max(deep, low + 0.6) if p["hub"] == "none" else deep, high + 1, pocket)
            else:
                body.hole(low - 1, deep, pocket)
        body.cuts.append(prism(circle(p["screw_d"] / 2, 32), frame_along(way), np.array([0, 0, z]), 3 * free + 50 if p["hub"] == "none" else outer + 1))


def _web(body: Body, p: dict[str, Any], face: tuple[float, float], hub: float, free: float) -> None:
    """Takes material out between hub and teeth."""
    rim = free - max(1.5, 0.06 * free)
    if hub and rim - hub < 2:
        raise ValueError("there is no room between the hub and the teeth to make the part lighter")
    ring = Polygon(circle(rim)).difference(Polygon(circle(hub)))
    high = face[1] - face[0]
    if p["web"] == "holes":
        mid, count = (rim + hub) / 2, p["web_count"]
        r = min((rim - hub) / 2 * 0.86, mid * math.sin(math.pi / count) - 0.9)
        if r < 0.8:
            raise ValueError("there is no room for so many holes")
        for k in range(count):
            a = 2 * math.pi * (k + 0.5) / count
            body.hole(face[0] - 1, face[1] + 1, Polygon(circle(r) + [mid * math.cos(a), mid * math.sin(a)]).intersection(ring))
        return
    if p["web_thick"] >= high - 0.2:
        raise ValueError(f"the part is {high:.1f} mm thick: nothing can be taken away")
    if p["web"] == "ribs":
        w = max(1.6, min(p["web_thick"], 6))
        ribs = [Polygon(turned(np.array([[0, -w / 2], [free, -w / 2], [free, w / 2], [0, w / 2]]), 2 * math.pi * k / p["web_count"])) for k in range(p["web_count"])]
        ring = shapely.difference(ring, shapely.union_all(ribs), grid_size=solids.GRID)
    both = p["web_side"] == "both"
    rest = (high - p["web_thick"]) / (2 if both else 1)
    for z0, z1 in ((face[1] - rest, face[1]), *(((face[0], face[0] + rest),) if both else ())):
        body.hole(z0, z1, ring)


# -- the kinds ------------------------------------------------------------------------------------------------------------------------

def _hubs(body: Body, p: dict[str, Any], high: float, fill: Any) -> tuple[float, float]:
    """The hubs around what ``fill`` puts between 0 and ``high``."""
    low, top = (-p["hub_h"] if p["hub"] in ("low", "both") else 0.0), high + (p["hub_h"] if p["hub"] in ("high", "both") else 0.0)
    hub = circle(p["hub_d"] / 2)
    if low < 0:
        body.slab(low, 0, hub)
    fill()
    if top > high:
        body.slab(high, top, hub)
    return low, top


def _toothed(body: Body, outline: np.ndarray, r: float, p: dict[str, Any], hand: int = 1) -> None:
    """Teeth from 0 to the width of the face, turning with the helix; the middle of the face is where the outline is as drawn."""
    b, h = beta_of(p) * hand, p["face"]
    if not b:
        body.slab(0, h, outline)
        return
    turn = h * math.tan(math.radians(b)) / r
    if p["shape"] == "helical":
        body.turned(0, h, outline, -turn / 2, turn / 2)
    else:
        body.turned(0, h / 2, outline, -turn / 2, 0)
        body.turned(h / 2, h, outline, 0, -turn / 2)


def gear(p: dict[str, Any], hand: int = 1, **other: Any) -> tuple[Body, teeth.Size, np.ndarray]:
    s = size_of(p, **other)
    outline, body = teeth.gear(s), Body()
    low, high = _hubs(body, p, p["face"], lambda: _toothed(body, outline, s.r, p, hand))
    _through(body, p, low, high, s.rf, math.pi / s.z, (0.0, p["face"]))
    return body, s, outline


def internal(p: dict[str, Any], hand: int = 1, **other: Any) -> tuple[Body, teeth.Size, np.ndarray]:
    """A ring: the opening with its teeth is what turns with the helix, so it is made as walls that face inwards."""
    s = size_of(p, inner=True, **other)
    opening = teeth.ring(s)
    outer = circle(s.rf + p["rim"])
    body, h = _Ring(outer), p["face"]
    _toothed(body, opening, s.r, p, hand)
    if p["ring_holes"]:
        d, at = p["ring_hole_d"], s.rf + p["rim"] / 2
        if d > p["rim"] - 0.8:
            raise ValueError(f"the screw holes do not fit into the wall of the ring: it needs {d + 0.8:.1f} mm")
        for k in range(p["ring_holes"]):
            a = 2 * math.pi * k / p["ring_holes"]
            body.hole(-1, h + 1, Polygon(circle(d / 2, 48) + [at * math.cos(a), at * math.sin(a)]))
    return body, s, opening


class _Ring(Body):
    """A body around an opening that changes with the height: ``slab`` gets the opening."""

    def __init__(self, outer: np.ndarray) -> None:
        super().__init__()
        self.outer = outer

    def triangles(self) -> np.ndarray:
        low, high = self.slabs[0][0], self.slabs[-1][1]
        holes = shapely.union_all([h[2] for h in self.holes], grid_size=solids.GRID) if self.holes else Polygon()
        made = [solids.wall(self.outer, low, self.outer, high), *(solids.wall(r, low, r, high)[:, ::-1] for r in solids.rings(holes))]
        made += [solids.wall(a, z0, b, z1)[:, ::-1] for z0, z1, a, b, _ in self.slabs]
        for z, opening, up in ((low, self.slabs[0][2], False), (high, self.slabs[-1][3], True)):
            made.append(solids.level(shapely.difference(Polygon(self.outer, [opening]), holes, grid_size=solids.GRID), z, up))
        return solids.sealed(np.concatenate(made))


def rack(p: dict[str, Any], hand: int = 1) -> tuple[Body, dict[str, float], np.ndarray]:
    """Along x, its pitch line at y = 0, the teeth towards +y."""
    b, h = beta_of(p) * hand, p["face"]
    lean = h * math.tan(math.radians(abs(b)))
    _, pitch = teeth.rack(p["module"], 1, p["alpha"], abs(b), p["ha"], p["c"], p["fillet"], p["backlash"] / 2)
    more = 2 * math.ceil(lean / pitch / 2 + 0.5) if b else 0              # teeth that the ends cut away again
    edge, _ = teeth.rack(p["module"], p["teeth"] + more, p["alpha"], abs(b), p["ha"], p["c"], p["fillet"], p["backlash"] / 2)
    low = -(p["ha"] + p["c"]) * p["module"]
    floor, long, wide = low - p["rack_height"], p["teeth"] * pitch, (p["teeth"] + more) * pitch
    outline = np.concatenate([[[wide / 2, low]], edge, [[-wide / 2, low], [-wide / 2, floor], [wide / 2, floor]]])
    body, way = Body(), math.copysign(lean, b) if b else 0.0
    if not b:
        body.slab(0, h, outline)
    elif p["shape"] == "helical":
        body.slab(0, h, outline - [way / 2, 0], outline + [way / 2, 0])
    else:
        body.slab(0, h / 2, outline - [way / 2, 0], outline)
        body.slab(h / 2, h, outline, outline - [way / 2, 0])
    if b:
        side, span = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * (h + p["rack_height"] + 20 * p["module"]), wide
        for s in (1, -1):
            body.cuts.append(prism(side, frame_along((s, 0, 0)), (s * long / 2, 0, h / 2), span))
    count, where = p["rack_holes"], p["rack_side"]
    if count:
        mid, tall = (low + floor) / 2, p["rack_height"]
        place = {"back": ((0, 1, 0), lambda q: (q, floor, h / 2)), "teeth": ((0, -1, 0), lambda q: (q, p["ha"] * p["module"], h / 2)), "high": ((0, 0, -1), lambda q: (q, mid, h)), "low": ((0, 0, 1), lambda q: (q, mid, 0)),
                 "left": ((1, 0, 0), lambda q: (-long / 2, mid, q)), "right": ((-1, 0, 0), lambda q: (long / 2, mid, q))}[where]
        ends = where in ("left", "right")
        d, head = p["rack_hole_d"], p["rack_head_d"] if p["rack_kind"] != "through" else p["rack_hole_d"]
        if max(d, head) > (h if where in ("back", "teeth") else min(tall, h) if ends else tall) - 0.4:
            raise ValueError("the screw holes are wider than this side of the rack")
        span = h if ends else long
        if count * (max(d, head) + 0.5) > span:
            raise ValueError("there is no room for so many screw holes")
        deep = p["rack_hole_deep"] or (long if ends else h if where in ("high", "low") else p["rack_height"] + (2 * p["ha"] + p["c"]) * p["module"])
        frame, way_ = frame_along(place[0]), np.array(place[0], float)
        for k in range(count):
            at = np.array(place[1]((k + 0.5) / count * span - (0 if ends else span / 2)), float)
            body.cuts.append(prism(circle(d / 2, 32), frame, at - way_, deep + (2 if not p["rack_hole_deep"] else 1)))
            if head > d:
                if p["rack_kind"] == "head":
                    body.cuts.append(prism(circle(head / 2, 32), frame, at - way_, 1 + p["rack_head_deep"]))
                else:                                       # wider outside by 90°
                    body.cuts.append(prism(circle(head / 2 + 0.5, 32), frame, at - 0.5 * way_, head / 2 + 0.5 - d / 2 * 0.98, d / 2 * 0.98 / (head / 2 + 0.5)))
    return body, {"pitch": pitch, "long": long, "floor": floor, "top": p["ha"] * p["module"]}, outline


def cones(p: dict[str, Any]) -> dict[str, float]:
    """The cone of a bevel gear: its angle, pitch radius, distance from the edge of the teeth to the tip of the cone."""
    a, z1, z2 = math.radians(p["shaft"]), p["teeth"], p["mate"]
    d = math.atan2(math.sin(a), z2 / z1 + math.cos(a))
    if d <= 0.02 or d >= math.pi / 2 - 0.02 or a - d >= math.pi / 2 - 0.02:
        raise ValueError("this angle of the shafts and these teeth make a crown gear or an inner cone: change one of them")
    r = p["module"] * z1 / 2
    return {"delta": d, "r": r, "far": r / math.sin(d), "apex": r / math.tan(d)}


def bevel(p: dict[str, Any]) -> tuple[Body, teeth.Size, np.ndarray, dict[str, float]]:
    """Straight teeth that come together in the tip of the cone. Their shape is that of a gear unrolled from the back cone (Tredgold)."""
    q = cones(p)
    sin, cos = math.sin(q["delta"]), math.cos(q["delta"])
    if p["face"] > q["far"] * 0.5:
        raise ValueError(f"the teeth may be {q['far'] * 0.5:.1f} mm wide at most: half the length of the cone")
    s = teeth.Size(p["teeth"] / cos, p["module"], p["alpha"], ha=p["ha"], c=p["c"], fillet=p["fillet"], play=p["backlash"] / 2)
    rho, psi = teeth.tooth(s).T
    spin = np.arange(p["teeth"])[:, None] * 2 * math.pi / p["teeth"]
    radius, angle, up = np.tile(rho * cos, p["teeth"]), (psi / cos + spin).ravel(), np.tile((rho - s.r) * sin, p["teeth"])
    low = (s.rf - s.r) * sin - p["back"]                          # the pitch circle lies so much above the foot
    small = 1 - p["face"] / q["far"]
    heel = np.c_[radius * np.cos(angle), radius * np.sin(angle)]
    toe, heel_z = heel * small, up - low
    toe_z = q["apex"] + (up - q["apex"]) * small - low
    foot = s.rf * cos
    body = Body()
    marks = []                                              # the root circle, with its points between the teeth and some below them
    base = radius < foot + 1e-9
    a = np.unique(np.round(np.mod(angle[base], 2 * math.pi), 9))
    for one, two in zip(a, np.r_[a[1:], a[0] + 2 * math.pi]):
        n = teeth._steps(foot, two - one)
        marks += [one + (two - one) * k / n for k in range(n)]
    root = np.c_[foot * np.cos(marks), foot * np.sin(marks)]
    z0, z1 = float(heel_z[base][0]), float(toe_z[base][0])
    side = solids.wall(heel, heel_z, toe, toe_z)
    for ring, high, inner, z, top in ((heel, heel_z, root, z0, False), (toe, toe_z, root * small, z1, True)):
        flat = solids.flat(shapely.difference(Polygon(ring), Polygon(inner), grid_size=solids.GRID))
        points, heights = np.concatenate([ring, inner]), np.r_[high, np.full(len(inner), z)]
        from scipy.spatial import cKDTree
        _, near = cKDTree(points).query(flat.reshape(-1, 2))
        rows = np.c_[points[near], heights[near]].reshape(-1, 3, 3)
        body.more.append(rows if top else rows[:, ::-1])
    body.more.append(side)

    def fill() -> None:
        if p["back"]:
            body.slab(0, z0, root)
        body.slab(z0, z1, root, root * small, walls=False)
    bottom, high = _hubs(body, p, z1, fill)
    if p["web"] != "none" or p["holes"] and p["holes_pcd"] / 2 + p["holes_d"] / 2 > foot * small - 0.4:
        raise ValueError("a bevel gear has no room for this between its teeth and the bore")
    if p["hub"] != "none" and p["hub_d"] / 2 > foot * (small if p["hub"] in ("high", "both") else 1):
        raise ValueError(f"the hub may be {2 * foot * small:.1f} mm wide at most")
    _through(body, p, bottom, high, foot * small, math.pi / p["teeth"], (0.0, z1))
    return body, s, heel, {**q, "pitch_z": -low, "top": high, "tip": float(radius.max()), "foot": foot, "apex_z": q["apex"] - low, "mean": q["r"] * (1 - p["face"] / 2 / q["far"])}


def timing(p: dict[str, Any]) -> tuple[Body, dict[str, float], np.ndarray]:
    size = belts.sizes(p["profile"], p["teeth"])
    outline = belts.outline(p["profile"], p["teeth"], p["groove_room"])
    wide, thick = p["belt_width"] + p["room"], p["flange_thick"]
    low, top = p["flange"] in ("both", "low"), p["flange"] in ("both", "high")
    body, r = Body(), size["od"] / 2
    over = r + p["flange_over"]
    slope = min(1.0, thick * 0.6, p["flange_over"])
    z = thick if low else 0.0
    high = z + wide + (thick if top else 0)

    def fill() -> None:
        if low:
            body.slab(0, z - slope, circle(over))
            n = len(circle(over))
            body.slab(z - slope, z, circle(over), circle(over - slope, n))
        body.slab(z, z + wide, outline)
        if top:
            n = len(circle(over))
            body.slab(z + wide, z + wide + slope, circle(over - slope, n), circle(over))
            body.slab(z + wide + slope, high, circle(over))
    bottom, end = _hubs(body, p, high, fill)
    _through(body, p, bottom, end, size["foot"] / 2, math.pi / p["teeth"], (0.0, high))
    return body, {**size, "face": high, "over": 2 * over if low or top else size["od"], "mid": z + wide / 2}, outline


def belt(p: dict[str, Any]) -> tuple[list[Body], dict[str, Any], np.ndarray]:
    rows, size = belts.pulley(p)
    high, mid = rows[-1][0], size["mid"]
    parts = [(0.0, mid), (mid, high)] if p["split"] and p["grooves"] == 1 and not p["step2"] else [(0.0, high)]
    bodies = []
    n = len(circle(max(r for _, r in rows)))
    for a, b in parts:
        body = Body()

        def fill(a: float = a, b: float = b, body: Body = body) -> None:
            for (z0, r0), (z1, r1) in zip(rows, rows[1:]):
                if z1 - z0 < 1e-9 or z1 <= a + 1e-9 or z0 >= b - 1e-9:
                    continue
                c, d = max(a, z0), min(b, z1)
                body.slab(c, d, *(circle(r0 + (r1 - r0) * (v - z0) / (z1 - z0), n) for v in (c, d)))
        half = {**p, "hub": {"both": "low" if a == 0 else "high", "low": "low" if a == 0 else "none", "high": "high" if b == high else "none"}.get(p["hub"], "none")} if len(parts) > 1 else p
        bottom = a - (p["hub_h"] if half["hub"] in ("low", "both") else 0)
        if bottom < a:
            body.slab(bottom, a, circle(p["hub_d"] / 2))
        fill()
        end = b + (p["hub_h"] if half["hub"] in ("high", "both") else 0)
        if end > b:
            body.slab(b, end, circle(p["hub_d"] / 2))
        if len(parts) > 1 and p["screws"] != "0" and half["hub"] == "none":
            half = {**half, "screws": "0"}
        _through(body, half, bottom, end, min(r for _, r in rows), 0.0, (a, b))
        bodies.append(body)
    return bodies, {**size, "face": high}, circle(size["od"] / 2)
