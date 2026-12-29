"""Tracks to begin with. Each is flown to its end by the autopilot in the tests (tests/mechatronics/test_drones.py)."""
from __future__ import annotations

import math
from typing import Any

from .parts import DroneError
from .world import checked


def _ring(count: int, along: float, across: float, first: float = 0.0) -> list[tuple[float, float, float]]:
    """(x, z, yaw) of places round an oval, flown to the left."""
    out = []
    for k in range(count):
        a = math.radians(first + 360 * k / count)
        x, z = along * math.sin(a), across * (math.cos(a) - 1)
        out.append((round(x, 2), round(z, 2), round(math.degrees(math.atan2(across * math.sin(a), along * math.cos(a))), 1)))
    return out


def _trees(places: list[tuple[float, float]]) -> list[dict[str, Any]]:
    return [{"kind": "tree", "at": [x, z], "size": [3 + (k * 7 % 5) * 0.4, 6 + (k * 5 % 7) * 0.6, 3]} for k, (x, z) in enumerate(places)]


def _all() -> dict[str, dict[str, Any]]:
    forest = _trees([(-30, 25), (-38, 8), (-34, -20), (-20, -62), (4, -70), (28, -66), (46, -48), (50, -20), (48, 6), (36, 24), (12, 28), (-10, 30)])
    park = {"name": "Open field", "text": "Grass, trees, a tower and some boxes: to fly about and to practise tricks", "level": 1, "place": "meadow", "laps": 1,
            "things": forest + [{"kind": "box", "at": [22, -14], "size": [6, 2.6, 2.4], "yaw": 25, "colour": "#b4552d"}, {"kind": "box", "at": [24, -20], "size": [6, 2.6, 2.4], "yaw": -40, "colour": "#2d6c8f"},
                                {"kind": "box", "at": [24, -20], "size": [6, 2.6, 2.4], "yaw": -20, "raise": 2.6, "colour": "#8a8f3c"}, {"kind": "box", "at": [-18, -30], "size": [4, 16, 4], "colour": "#8b919a"},
                                {"kind": "pole", "at": [-4, -24], "size": [0.3, 7, 0.3]}, {"kind": "pole", "at": [2, -24], "size": [0.3, 7, 0.3]}, {"kind": "box", "at": [-1, -24], "size": [6.3, 0.3, 0.3], "raise": 7, "colour": "#d9a23a"}],
            "gates": []}
    oval = {"name": "First laps", "text": "Eight wide gates round an oval", "level": 1, "place": "meadow", "laps": 3, "start": {"at": [-7, 0], "yaw": 0}, "things": forest,
            "gates": [{"at": [x, z], "yaw": yaw, "width": 3.6, "height": 2.8} for x, z, yaw in _ring(8, 24, 18)]}
    slalom = {"name": "Slalom", "text": "Out through a row of flags, and back through gates", "level": 2, "place": "meadow", "laps": 3, "start": {"at": [-6, 0], "yaw": 0}, "things": forest,
              "gates": [{"at": [0, 0], "yaw": 0, "width": 2.8, "height": 2.4}, *({"kind": "flag", "at": [9 + 8 * k, 0], "yaw": 0, "side": "left" if k % 2 else "right"} for k in range(4)),
                        {"at": [41, -9], "yaw": 100, "width": 2.8, "height": 2.4}, {"at": [32, -21], "yaw": 180, "width": 2.8, "height": 2.4, "raise": 1.2}, {"at": [16, -22], "yaw": 180, "width": 2.8, "height": 2.4},
                        {"at": [0, -20], "yaw": 190, "width": 2.8, "height": 2.4, "raise": 1.2}, {"at": [-12, -10], "yaw": 275, "width": 2.8, "height": 2.4}]}
    dives = {"name": "Up and over", "text": "Double gates, and two that lie flat and are flown from above", "level": 4, "place": "meadow", "laps": 3, "wind": 2, "wind_from": 60, "gusts": 0.6, "drone": "racer",
             "start": {"at": [-7, 0], "yaw": 0}, "things": forest,
             "gates": [{"at": [0, 0], "yaw": 0}, {"kind": "double", "at": [14, -1], "yaw": 5, "level": 1}, {"kind": "dive", "at": [27, -4], "yaw": 20, "raise": 5, "width": 3, "height": 3},
                       {"at": [34, -15], "yaw": 100}, {"at": [26, -28], "yaw": 170, "raise": 1.5}, {"kind": "double", "at": [10, -30], "yaw": 180, "level": 0}, {"kind": "dive", "at": [-5, -29], "yaw": 180, "raise": 5, "width": 3, "height": 3},
                       {"at": [-16, -20], "yaw": 255}, {"at": [-14, -7], "yaw": 300}]}
    pillars = [{"kind": "box", "at": [x, z], "size": [0.6, 9, 0.6], "colour": "#9aa1ab"} for x in (-18, -6, 6, 18) for z in (-6, 6)]
    hall = {"name": "Factory hall", "text": "Between pillars and shelves, under a roof: gates of 2.1 m", "level": 3, "place": "hall", "size": [60, 9, 36], "laps": 3, "start": {"at": [-14, 11], "yaw": 0},
            "things": [*pillars, *({"kind": "box", "at": [x, 0], "size": [5, 4, 1.2], "colour": "#3b6ea5"} for x in (-12, 0, 12))],
            "gates": [{"at": [-8, 11], "yaw": 0}, {"at": [8, 11.5], "yaw": 0, "raise": 1.5}, {"at": [23, 6], "yaw": 80}, {"at": [23, -6], "yaw": 100, "raise": 1.5}, {"at": [10, -11.5], "yaw": 180},
                      {"kind": "double", "at": [-6, -11], "yaw": 180, "level": 1}, {"at": [-22, -6], "yaw": 260}, {"at": [-23, 5], "yaw": 285}]}
    furniture = [{"kind": "box", "at": [-3.2, -2.6], "size": [1.6, 0.8, 0.7], "colour": "#7a5636"}, {"kind": "box", "at": [0, 0], "size": [1.6, 0.06, 0.9], "raise": 0.72, "colour": "#a9743f"},
                 *({"kind": "pole", "at": [x, z], "size": [0.06, 0.72, 0.06], "colour": "#a9743f"} for x in (-0.7, 0.7) for z in (-0.38, 0.38)), {"kind": "box", "at": [3.55, 1.6], "size": [0.6, 1.9, 1.6], "colour": "#d8d3c8"},
                 {"kind": "box", "at": [-0.4, 2.6], "size": [2.1, 0.45, 0.7], "colour": "#5a7890"}]
    room = {"name": "Living room", "text": "A lap round the table for the small one", "level": 3, "place": "room", "size": [8, 2.6, 6], "laps": 3, "drone": "whoop", "start": {"at": [-2.4, 1.6], "yaw": 0}, "things": furniture,
            "gates": [{"at": [-1.2, 1.6], "yaw": 0, "raise": 0.8}, {"at": [2.3, 0.6], "yaw": 80, "raise": 0.4}, {"at": [2.2, -1.4], "yaw": 125}, {"at": [-0.2, -2], "yaw": 180, "raise": 0.9}, {"at": [-2.9, -0.6], "yaw": 260, "raise": 0.6}]}
    night = {"name": "Night race", "text": "Fast straights between lit gates", "level": 5, "place": "night", "laps": 3, "drone": "racer", "start": {"at": [-8, 0], "yaw": 0},
             "things": [{"kind": "box", "at": [x, z], "size": [12, 5, 3], "yaw": y, "colour": "#39424f"} for x, z, y in ((20, 9, 0), (60, 10, 0), (40, -20, 0), (0, -42, 0))],
             "gates": [{"at": [0, 0], "yaw": 0}, {"at": [25, 0], "yaw": 0}, {"at": [50, -1], "yaw": 5, "raise": 1.5}, {"at": [71, -12], "yaw": 80}, {"kind": "flag", "at": [68, -28], "yaw": 135, "side": "right"}, {"at": [50, -32], "yaw": 180, "raise": 1.5},
                       {"at": [25, -31], "yaw": 180}, {"kind": "double", "at": [0, -30], "yaw": 180, "level": 1}, {"at": [-19, -20], "yaw": 255}, {"at": [-18, -7], "yaw": 300}]}
    return {"field": park, "oval": oval, "slalom": slalom, "hall": hall, "room": room, "dives": dives, "night": night}


READY = _all()


def ready(key: str) -> dict[str, Any]:
    if key not in READY:
        raise DroneError(f"no track is called {key!r}: {', '.join(READY)}")
    return checked({**READY[key], "id": key})
