"""The flying school: from the first hover to dives, each lesson a track of its own with steps that are checked while one flies.

A step is {say, do, ...}: ``arm``; ``hold`` a place (at, reach, low, high) for ``seconds``; ``go`` to a place; ``gates`` until that
many are flown; ``trick`` by its name, ``times`` over; ``land`` within ``reach`` of a place.
"""
from __future__ import annotations

import copy
import math
from typing import Any

from .parts import DroneError
from .world import checked


def _gate(x: float, z: float, yaw: float, **more: Any) -> dict[str, Any]:
    return {"at": [x, z], "yaw": yaw, "width": 3.2, "height": 2.8, **more}


LESSONS: list[dict[str, Any]] = [
    {"id": "hover", "name": "Off the ground", "mode": "angle", "par": 25, "text": "The throttle alone: up, wait, and down again. The drone levels itself.",
     "steps": [{"do": "arm", "say": "Pull the throttle all the way down, then arm"}, {"do": "hold", "at": [0, 0], "reach": 3, "low": 1, "high": 3, "seconds": 5, "say": "Raise the throttle gently and stay between 1 and 3 m for 5 seconds"},
               {"do": "land", "at": [0, 0], "reach": 3, "say": "Ease the throttle back and set it down softly"}]},
    {"id": "move", "name": "Go there and stop", "mode": "angle", "par": 45, "text": "Tilting moves the drone, and only tilting the other way stops it.",
     "steps": [{"do": "arm", "say": "Throttle down, then arm"}, {"do": "hold", "at": [8, 0], "reach": 1.5, "low": 0.8, "high": 4, "seconds": 2, "say": "Pitch forward to the marker, and stay in it for 2 seconds"},
               {"do": "hold", "at": [8, 8], "reach": 1.5, "low": 0.8, "high": 4, "seconds": 2, "say": "Roll to the right, to the next one"}, {"do": "hold", "at": [0, 0], "reach": 1.5, "low": 0.8, "high": 4, "seconds": 2, "say": "Back to where you began"},
               {"do": "land", "at": [0, 0], "reach": 2, "say": "Land on the pad"}]},
    {"id": "turn", "name": "Round the corner", "mode": "angle", "par": 40, "text": "Yaw turns the nose, roll pulls the drone round. A smooth curve needs both.",
     "gates": [_gate(8, 0, 0), _gate(16, -8, 90), _gate(8, -16, 180), _gate(0, -8, 270)],
     "steps": [{"do": "arm", "say": "Throttle down, then arm"}, {"do": "gates", "times": 4, "say": "Through the four gates of the square: roll into the curve and yaw along with it"}, {"do": "gates", "times": 8, "say": "Once more, without stopping"}]},
    {"id": "acro", "name": "Nothing levels it now", "mode": "acro", "par": 40, "text": "In acro the sticks say how fast it turns. Let go, and it stays as it is.",
     "steps": [{"do": "arm", "say": "Throttle down, then arm"}, {"do": "hold", "at": [0, 0], "reach": 6, "low": 1.5, "high": 7, "seconds": 6, "say": "Climb, and stay within the ring for 6 seconds. Small touches of the sticks, then back to the middle"},
               {"do": "go", "at": [15, 0], "reach": 3, "low": 1, "high": 8, "say": "Tip the nose down a little, let go, and fly to the marker"}, {"do": "hold", "at": [15, 0], "reach": 5, "low": 1, "high": 8, "seconds": 3, "say": "Nose up to stop, and stay there for 3 seconds"}]},
    {"id": "gates", "name": "A lap in acro", "mode": "acro", "par": 45, "text": "Look at the gate after the one in front of you.",
     "gates": [_gate(12, 0, 0), _gate(26, -5, 45), _gate(28, -20, 120), _gate(14, -27, 180), _gate(-1, -22, 225), _gate(-5, -8, 300)],
     "steps": [{"do": "arm", "say": "Throttle down, then arm"}, {"do": "gates", "times": 6, "say": "One lap through the six gates"}, {"do": "gates", "times": 12, "say": "And a second one"}]},
    {"id": "rolls", "name": "Flips and rolls", "mode": "acro", "par": 40, "text": "Give a push of throttle first: nothing holds the drone up while it is upside down.",
     "steps": [{"do": "arm", "say": "Throttle down, then arm"}, {"do": "go", "at": [0, 0], "reach": 12, "low": 8, "high": 40, "say": "Climb over 8 m"}, {"do": "trick", "trick": "Roll", "times": 1, "say": "Throttle up, then roll all the way over and catch it level"},
               {"do": "trick", "trick": "Flip", "times": 1, "say": "Now forward or backward"}, {"do": "trick", "trick": "Roll", "times": 3, "say": "And two more rolls"}]},
    {"id": "dive", "name": "Loops and dives", "mode": "acro", "par": 50, "text": "A power loop goes over a thing, a split-S turns back under it.",
     "things": [{"kind": "box", "at": [14, 0], "size": [0.4, 0.4, 6], "raise": 4, "colour": "#d9a23a"}, {"kind": "pole", "at": [14, -3], "size": [0.3, 4.4, 0.3]}, {"kind": "pole", "at": [14, 3], "size": [0.3, 4.4, 0.3]}],
     "steps": [{"do": "arm", "say": "Throttle down, then arm"}, {"do": "go", "at": [0, 0], "reach": 14, "low": 6, "high": 40, "say": "Climb over 6 m"}, {"do": "trick", "trick": "Split-S", "times": 1, "say": "Fly level, half a roll, then pull the nose through until you fly back the other way, lower"},
               {"do": "trick", "trick": "Power loop", "times": 1, "say": "Fly under the bar, throttle up and pull back until you are round it"}]},
    {"id": "race", "name": "Final test", "mode": "acro", "par": 45, "text": "Gates high and low, a flag, and one that is flown from above.",
     "gates": [_gate(10, 0, 0), {"kind": "flag", "at": [22, 0], "yaw": 30, "side": "right"}, _gate(32, -12, 90, **{"raise": 1.5}), _gate(24, -26, 170), {"kind": "dive", "at": [8, -26], "yaw": 180, "raise": 5, "width": 3.4, "height": 3.4}, _gate(-6, -14, 270)],
     "steps": [{"do": "arm", "say": "Throttle down, then arm"}, {"do": "gates", "times": 12, "say": "Two laps. The flag is passed on its right, the flat gate from above"}, {"do": "land", "at": [0, 0], "reach": 5, "say": "Land near the pad"}]},
]


def lesson(key: str) -> dict[str, Any]:
    """The lesson with its track."""
    found = next((q for q in LESSONS if q["id"] == key), None)
    if found is None:
        raise DroneError(f"no lesson is called {key!r}: {', '.join(q['id'] for q in LESSONS)}")
    found = copy.deepcopy(found)
    far = [{"kind": "tree", "at": [round(50 * math.cos(a), 1), round(-10 + 50 * math.sin(a), 1)], "size": [3.4, 7.5, 3]} for a in (0.3, 1.0, 1.6, 2.3, 3.0, 3.8, 4.4, 5.1, 5.7)]
    found["track"] = checked({"name": found["name"], "text": found["text"], "id": f"lesson-{key}", "laps": 50, "gates": found.pop("gates", []), "things": [*found.pop("things", []), *far]})
    return found


def stars(par: float, took: float, crashes: int) -> int:
    return max(1, (3 if took <= par else 2 if took <= 1.8 * par else 1) - (crashes > 0))
