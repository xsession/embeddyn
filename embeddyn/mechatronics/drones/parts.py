"""What a drone is built of, and what follows from it: weight, inertia, thrust, hover, speed, flight time.

The parts are those of a class ("a 2306 motor of 1950 KV"), with numbers that are usual for it; none is a maker's product. A
build is a plain document that the Lab's Drone workspace edits::

    {"name", "frame", "motor", "prop", "battery", "camera_tilt": deg, "payload": g, "colour", "tune": {...}, "rates": {...}}
"""
from __future__ import annotations

import copy
import math
from typing import Any

G, RHO = 9.80665, 1.225

# arm: from the middle to a motor, mm. body: length, height, width of the stack in the middle, mm. drag: Cd*A along x, y, z, m^2.
# tough: how fast it may hit something and still fly, m/s
FRAMES: dict[str, dict[str, Any]] = {
    "whoop65": {"name": "65 mm whoop with ducts", "arm": 32.5, "mass": 6.5, "body": [30, 14, 26], "drag": [0.0016, 0.0024, 0.0016], "largest": 31, "tough": 9.0, "ducts": True},
    "cine3": {"name": "3 inch with ducts", "arm": 71, "mass": 95, "body": [90, 34, 42], "drag": [0.0085, 0.013, 0.0085], "largest": 78, "tough": 6.0, "ducts": True},
    "race5": {"name": "5 inch, light, for racing", "arm": 108, "mass": 78, "body": [110, 26, 36], "drag": [0.0062, 0.0165, 0.0072], "largest": 131, "tough": 6.5},
    "free5": {"name": "5 inch, strong, for freestyle", "arm": 112, "mass": 125, "body": [140, 34, 40], "drag": [0.0085, 0.0200, 0.0100], "largest": 131, "tough": 8.0},
    "long7": {"name": "7 inch for long range", "arm": 160, "mass": 170, "body": [170, 38, 44], "drag": [0.0110, 0.0290, 0.0140], "largest": 180, "tough": 6.0},
}
# resistance: winding, controller and wires together with what commutation costs, ohm. rotor: kg*m^2
MOTORS: dict[str, dict[str, Any]] = {
    "0802-19500": {"name": "0802, 19500 KV", "kv": 19500, "resistance": 0.300, "mass": 1.9, "idle_current": 0.25, "rotor": 1.0e-8},
    "1404-3800": {"name": "1404, 3800 KV", "kv": 3800, "resistance": 0.200, "mass": 9.5, "idle_current": 0.5, "rotor": 3.4e-7},
    "2207-1750": {"name": "2207, 1750 KV", "kv": 1750, "resistance": 0.100, "mass": 32.0, "idle_current": 1.0, "rotor": 2.3e-6},
    "2306-1950": {"name": "2306, 1950 KV", "kv": 1950, "resistance": 0.100, "mass": 31.0, "idle_current": 1.1, "rotor": 2.3e-6},
    "2306-2450": {"name": "2306, 2450 KV", "kv": 2450, "resistance": 0.070, "mass": 31.0, "idle_current": 1.3, "rotor": 2.3e-6},
    "2806-1300": {"name": "2806.5, 1300 KV", "kv": 1300, "resistance": 0.085, "mass": 47.0, "idle_current": 1.2, "rotor": 5.5e-6},
}
# merit: how near the propeller comes to the least power that its thrust needs, at a standstill
PROPS: dict[str, dict[str, Any]] = {
    "31x3": {"name": "31 mm, 3 blades", "diameter": 31, "pitch": 30, "blades": 3, "mass": 0.25, "ct": 0.200, "merit": 0.42},
    "76x5": {"name": "3 inch, 5 blades", "diameter": 76, "pitch": 58, "blades": 5, "mass": 1.7, "ct": 0.260, "merit": 0.50},
    "129x3": {"name": "5.1 x 4.3 inch, 3 blades", "diameter": 129.5, "pitch": 109, "blades": 3, "mass": 4.3, "ct": 0.190, "merit": 0.55},
    "127x3": {"name": "5 x 3.7 inch, 3 blades", "diameter": 127, "pitch": 94, "blades": 3, "mass": 3.8, "ct": 0.165, "merit": 0.57},
    "178x2": {"name": "7 x 3.5 inch, 2 blades", "diameter": 178, "pitch": 89, "blades": 2, "mass": 6.2, "ct": 0.115, "merit": 0.62},
}
# resistance: of one cell with its share of the leads, ohm
BATTERIES: dict[str, dict[str, Any]] = {
    "1s300": {"name": "1S 300 mAh", "cells": 1, "capacity": 300, "resistance": 0.022, "mass": 8.0, "size": [55, 7, 12]},
    "4s850": {"name": "4S 850 mAh", "cells": 4, "capacity": 850, "resistance": 0.0050, "mass": 102, "size": [60, 30, 30]},
    "4s1500": {"name": "4S 1500 mAh", "cells": 4, "capacity": 1500, "resistance": 0.0030, "mass": 178, "size": [74, 32, 36]},
    "6s1100": {"name": "6S 1100 mAh", "cells": 6, "capacity": 1100, "resistance": 0.0036, "mass": 195, "size": [74, 38, 37]},
    "6s1400": {"name": "6S 1400 mAh", "cells": 6, "capacity": 1400, "resistance": 0.0030, "mass": 235, "size": [76, 44, 38]},
    "6s3000": {"name": "6S 3000 mAh", "cells": 6, "capacity": 3000, "resistance": 0.0020, "mass": 445, "size": [138, 42, 44]},
}
# gains count as in Betaflight; roll, pitch, yaw. filter: of the D term, Hz
TUNE = {"p": [45, 47, 45], "i": [80, 84, 80], "d": [30, 34, 0], "f": [120, 125, 120], "angle": 50, "angle_limit": 60, "idle": 5.5, "airmode": True, "gyro_filter": 250, "d_filter": 100}
RATES = {"kind": "actual", "centre": [70, 70, 70], "most": [670, 670, 670], "expo": [0.5, 0.5, 0.5], "throttle_mid": 0.5, "throttle_expo": 0.0, "deadband": 0.0}
READY: dict[str, dict[str, Any]] = {
    "trainer": {"name": "5 inch freestyle", "text": "Strong and forgiving: the one to learn on", "frame": "free5", "motor": "2306-1950", "prop": "127x3", "battery": "6s1100", "camera_tilt": 20, "payload": 0, "colour": "#2f6fdf"},
    "racer": {"name": "5 inch racer", "text": "Light, with a steep camera", "frame": "race5", "motor": "2207-1750", "prop": "129x3", "battery": "6s1100", "camera_tilt": 35, "payload": 0, "colour": "#e0453a"},
    "whoop": {"name": "65 mm whoop", "text": "For rooms: 25 g, and its ducts bounce off things", "frame": "whoop65", "motor": "0802-19500", "prop": "31x3", "battery": "1s300", "camera_tilt": 15, "payload": 0, "colour": "#e8a13a"},
    "cinema": {"name": "3 inch with a camera", "text": "Slow and steady, with 60 g of camera", "frame": "cine3", "motor": "1404-3800", "prop": "76x5", "battery": "4s850", "camera_tilt": 12, "payload": 60, "colour": "#6c7683"},
    "far": {"name": "7 inch long range", "text": "Heavy and slow to turn, flies the longest", "frame": "long7", "motor": "2806-1300", "prop": "178x2", "battery": "6s3000", "camera_tilt": 18, "payload": 0, "colour": "#3a9a6a"},
}
# where a build differs from TUNE because it is that much smaller or larger
_TUNES = {"whoop65": {"p": [60, 63, 60], "i": [80, 84, 80], "d": [36, 40, 0], "f": [90, 95, 90]}, "long7": {"p": [52, 56, 45], "d": [42, 47, 0], "f": [110, 115, 100]}}


class DroneError(ValueError):
    """Something in a build, a track or a request does not fit; the text says what."""


def number(value: Any, what: str, low: float, high: float) -> float:
    try:
        found = float(value)
    except (TypeError, ValueError):
        raise DroneError(f"{what}: a number is needed") from None
    if not low <= found <= high:                             # also refuses nan
        raise DroneError(f"{what} is {found:g}; it must lie between {low:g} and {high:g}")
    return found


def _three(value: Any, what: str, low: float, high: float) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise DroneError(f"{what}: three numbers are needed, for roll, pitch and yaw")
    return [number(v, f"{what}, {axis}", low, high) for v, axis in zip(value, ("roll", "pitch", "yaw"))]


def ready(key: str) -> dict[str, Any]:
    if key not in READY:
        raise DroneError(f"no drone is called {key!r}: {', '.join(READY)}")
    return checked({**READY[key], "id": key})


def checked(doc: dict[str, Any]) -> dict[str, Any]:
    """The build with everything in it that it leaves out. DroneError says what does not fit."""
    if not isinstance(doc, dict):
        raise DroneError("a drone is described by its parts")
    out = {"name": str(doc.get("name") or "My drone").strip()[:60], "text": str(doc.get("text") or "")[:200], "colour": str(doc.get("colour") or "#2f6fdf")[:9], "id": str(doc.get("id") or "")[:60]}
    for key, table in (("frame", FRAMES), ("motor", MOTORS), ("prop", PROPS), ("battery", BATTERIES)):
        if doc.get(key) not in table:
            raise DroneError(f"no {key} is called {doc.get(key)!r}: {', '.join(table)}")
        out[key] = doc[key]
    if PROPS[out["prop"]]["diameter"] > FRAMES[out["frame"]]["largest"]:
        raise DroneError(f"the propeller of {PROPS[out['prop']]['name']} does not fit the frame: {FRAMES[out['frame']]['largest']} mm is the largest")
    out["camera_tilt"] = number(doc.get("camera_tilt", 20), "camera tilt", -10, 70)
    out["payload"] = number(doc.get("payload", 0), "payload", 0, 2000)
    tune = {**copy.deepcopy(TUNE), **copy.deepcopy(_TUNES.get(out["frame"], {})), **(doc.get("tune") or {})}
    for key, high in (("p", 250), ("i", 250), ("d", 250), ("f", 1000)):
        tune[key] = _three(tune[key], key.upper(), 0, high)
    for key, what, low, high in (("angle", "strength of the levelling", 5, 200), ("angle_limit", "largest angle", 10, 85), ("idle", "idle", 0, 20), ("gyro_filter", "gyro filter", 20, 1000), ("d_filter", "D filter", 10, 1000)):
        tune[key] = number(tune[key], what, low, high)
    tune["airmode"] = bool(tune["airmode"])
    out["tune"] = {k: tune[k] for k in TUNE}
    rates = {**copy.deepcopy(RATES), **(doc.get("rates") or {})}
    if rates["kind"] not in ("actual", "betaflight"):
        raise DroneError("the rates are of the kind actual or betaflight")
    if rates["kind"] == "actual":
        rates["centre"], rates["most"] = _three(rates["centre"], "rate in the middle", 1, 1000), _three(rates["most"], "highest rate", 10, 2000)
    else:                                                    # RC rate and super rate
        rates["centre"], rates["most"] = _three(rates["centre"], "RC rate", 0.01, 2.55), _three(rates["most"], "super rate", 0, 0.99)
    rates["expo"] = _three(rates["expo"], "expo", 0, 1)
    for key, what, high in (("throttle_mid", "middle of the throttle", 1), ("throttle_expo", "expo of the throttle", 1), ("deadband", "deadband", 0.2)):
        rates[key] = number(rates[key], what, 0, high)
    out["rates"] = {k: rates[k] for k in RATES}
    return out


def physical(doc: dict[str, Any]) -> dict[str, Any]:
    """The numbers of the model (craft.py) that follow from the parts, in SI units."""
    frame, motor, prop, pack = FRAMES[doc["frame"]], MOTORS[doc["motor"]], PROPS[doc["prop"]], BATTERIES[doc["battery"]]
    electronics = 0.16 * frame["mass"] + (3.0 if frame["arm"] < 50 else 75.0)              # flight controller, receiver, camera, video
    arm, radius = frame["arm"] / 1000, prop["diameter"] / 2000
    corner = (motor["mass"] + prop["mass"]) / 1000
    boxes = [(frame["mass"] * 0.55 / 1000, frame["body"], 0.0), (electronics / 1000, [0.6 * v for v in frame["body"]], 0.0),
             (pack["mass"] / 1000, pack["size"], (frame["body"][1] + pack["size"][1]) / 2000)]
    if doc["payload"]:
        boxes.append((doc["payload"] / 1000, [50, 40, 40], (frame["body"][1] + 40) / 2000))
    arms = frame["mass"] * 0.45 / 1000
    mass = 4 * corner + arms + sum(m for m, _, _ in boxes)
    height = sum(m * y for m, _, y in boxes) / mass                                        # of the centre of mass over the arms
    flat = arm * arm / 2                                                                   # a motor's distance from x or z, squared (an X frame)
    inertia = [4 * corner * (flat + height ** 2) + arms * (arm * arm / 6 + height ** 2), 4 * corner * 2 * flat + arms * arm * arm / 3, 0.0]
    inertia[2] = inertia[0]
    for m, size, y in boxes:
        a, b, c = (v / 1000 for v in size)
        off = (y - height) ** 2
        for k, value in enumerate(((b * b + c * c) / 12 + off, (a * a + c * c) / 12, (a * a + b * b) / 12 + off)):
            inertia[k] += m * value
    diameter = 2 * radius
    kt = prop["ct"] * RHO * diameter ** 4 / (4 * math.pi ** 2)                             # thrust = kt w^2
    kq = kt ** 1.5 / (math.sqrt(2 * RHO * math.pi * radius ** 2) * prop["merit"])          # torque = kq w^2, from the power that this thrust needs
    return {"mass": mass, "inertia": inertia, "arm": arm, "radius": radius, "kt": kt, "kq": kq, "pitch": prop["pitch"] / 1000,
            "rotor": motor["rotor"] + 0.13 * prop["mass"] / 1000 * radius ** 2 * 2, "volt_second": 60 / (2 * math.pi * motor["kv"]), "resistance": motor["resistance"], "idle_current": motor["idle_current"],
            "cells": pack["cells"], "capacity": pack["capacity"] / 1000, "pack_resistance": pack["resistance"] * pack["cells"], "drag": list(frame["drag"]),
            "height": frame["body"][1] / 1000, "above": height, "tough": frame["tough"], "ducts": bool(frame.get("ducts")), "size": arm + radius}


def full_speed(p: dict[str, Any], volts: float, duty: float = 1.0) -> tuple[float, float]:
    """(rad/s, A) of one motor at a standstill, all four pulling at the same pack."""
    k, w = p["volt_second"], 0.0
    r = p["resistance"] + 4 * p["pack_resistance"] * duty * duty
    a, b, c = p["kq"] * r / k, k, p["idle_current"] * r - volts * duty
    if c < 0:
        w = (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)
    return w, p["kq"] * w * w / k + p["idle_current"]


def summary(doc: dict[str, Any]) -> dict[str, Any]:
    """What a pilot asks of a build: the same model at a standstill, worked out and not flown."""
    p = physical(doc)
    volts = 4.1 * p["cells"]
    w, amps = full_speed(p, volts)
    thrust, weight = 4 * p["kt"] * w * w, p["mass"] * G
    out = {"mass": p["mass"] * 1000, "thrust": thrust / G * 1000, "ratio": thrust / weight, "rpm": w * 30 / math.pi, "amps": 4 * amps, "cells": p["cells"], "inertia": p["inertia"], "hover": None, "minutes": None, "hover_amps": None}
    if thrust > weight:
        low, high = 0.0, 1.0
        for _ in range(40):
            mid = (low + high) / 2
            low, high = (mid, high) if 4 * p["kt"] * full_speed(p, 3.8 * p["cells"], mid)[0] ** 2 < weight else (low, mid)
        drawn = 4 * full_speed(p, 3.8 * p["cells"], high)[1] * high + 0.5 * (p["mass"] > 0.1)
        out.update(hover=high * 100, hover_amps=drawn, minutes=0.8 * p["capacity"] / drawn * 60)
    # level flight: the thrust left over from the weight against the drag, the propellers fading with the speed through them
    best = 0.0
    for tilt in range(5, 90):
        s, c = math.sin(math.radians(tilt)), math.cos(math.radians(tilt))
        lo, hi = 0.0, 120.0
        for _ in range(30):
            v = (lo + hi) / 2
            pull = thrust * max(0.0, 1 - v * s / (1.25 * p["pitch"] * w / (2 * math.pi)))
            drag = 0.5 * RHO * v * v * (p["drag"][0] * c ** 3 + p["drag"][1] * s ** 3) + drag_of_rotors(p) * 4 * w * v * c
            lo, hi = (v, hi) if pull * s > drag and pull * c >= weight else (lo, v)
        best = max(best, lo)
    out["top_speed"] = best * 3.6
    if out["ratio"] < 1.3:
        out["warning"] = "It hardly lifts itself: a lighter battery or payload, or more motor." if out["ratio"] > 1 else "It is too heavy to fly."
    elif 4 * amps * p["pack_resistance"] > 0.28 * volts:
        out["warning"] = "The battery gives way under full throttle: one with less resistance suits these motors."
    return out


def drag_of_rotors(p: dict[str, Any]) -> float:
    """Force against flight along the disk, per rad/s and m/s of one rotor: it bends the thrust back. About 0.7 % of thrust per m/s at hover."""
    hover = math.sqrt(p["mass"] * G / 4 / p["kt"])
    return 0.007 * p["kt"] * hover
