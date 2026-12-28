"""What the parts of the library look like: a 3-D model for each, of the kind the 3-D body editor makes (bodymodel.py).

The Lab draws the small pictures of its lists from them, shows them beside the pins of a chosen part, and puts one next to an actuator on
the schematic, with joints that follow its ``angle`` or ``position``. They are drawn after the usual size of such a part, for the
eye: nothing is calculated from them. As they are models of the editor, one can take any of them over and change it; a version of a
part (partkinds.py) keeps its own in ``body``.

Millimetres, y up; a shaft looks to the front (z) or up. The lengths that one may want to change are parameters."""
from __future__ import annotations

import copy
from functools import lru_cache
from typing import Any, Callable

STEEL, ALU, DARK, BLACK, COPPER, GOLD = "#b9c0c8", "#d3d7db", "#3a3f46", "#1d2024", "#b87333", "#d9b44a"
WHITE, GREEN, BLUE, RED, YELLOW = "#eceff1", "#1f7a45", "#1d4f9c", "#b3262e", "#f2c230"
GLASS, SCREEN = "#bfe3f2", "#12324a"
_FLAT = {"x": [0, 0, 90], "y": [0, 0, 0], "z": [90, 0, 0]}
Place = list[Any]


class Body:
    """A model that is put together: every call adds a shape; ``rides`` names the joint that moves it."""

    def __init__(self, **params: tuple[float, float, float]) -> None:
        self.model: dict[str, Any] = {"params": [{"name": k, "value": v, "unit": "mm", "min": low, "max": high} for k, (v, low, high) in params.items()], "solids": [], "rules": [], "joints": []}
        self.taken: dict[str, int] = {}

    def add(self, name: str, shape: str, size: Place, at: Place, color: str, finish: str = "", rides: str = "", turn: Place | None = None, **more: Any) -> Body:
        if name in {p["name"] for p in self.model["params"]} | {j["id"] for j in self.model["joints"]}:
            name += "_part"                              # a size or a joint has that name
        self.taken[name] = count = self.taken.get(name, 0) + 1
        solid = {"id": name if count == 1 else f"{name}_{count}", "shape": shape, "size": size, "at": at, "turn": turn or [0, 0, 0], "color": color, **more}
        self.model["solids"].append({**solid, **({"finish": finish} if finish else {}), **({"rides": rides} if rides else {})})
        return self

    def box(self, name: str, size: Place, at: Place, color: str, finish: str = "", rides: str = "", turn: Place | None = None) -> Body:
        return self.add(name, "box", size, at, color, finish, rides, turn)

    def rod(self, name: str, across: Any, long: Any, at: Place, color: str, finish: str = "", rides: str = "", axis: str = "y", **more: Any) -> Body:
        return self.add(name, more.pop("shape", "cylinder"), [across, long, ""], at, color, finish, rides, list(_FLAT[axis]), **more)

    def ball(self, name: str, across: Any, at: Place, color: str, finish: str = "", rides: str = "") -> Body:
        return self.add(name, "ball", [across, across, across], at, color, finish, rides)

    def joint(self, name: str, kind: str, axis: str, at: Place | None = None, reverse: bool = False, low: Any = "", high: Any = "", drive: str = "pin", rides: str = "") -> Body:
        self.model["joints"].append({"id": name, "type": kind, "axis": axis, "of": "", "at": at or [0, 0, 0], "rides": rides, "min": low, "max": high, "reverse": reverse, "drive": drive})
        return self

    def wires(self, colors: str, at: Place, step: float = 2.2, long: float = 22, thick: float = 1.4) -> Body:
        """Leads side by side, away to the back."""
        table = {"r": "#d0312d", "k": BLACK, "y": YELLOW, "b": "#2f6fdf", "g": "#2f9e4f", "w": WHITE, "o": "#e67e22", "n": "#7a4a21", "p": "#e58fb1"}
        for k, c in enumerate(colors):
            self.rod("wire", thick, long, [at[0] + (k - (len(colors) - 1) / 2) * step, at[1], at[2] - long / 2 if not isinstance(at[2], str) else f"{at[2]} - {long / 2}"], table[c], "rubber", axis="z")
        return self


# -- motors ----------------------------------------------------------------------------------------------------------------------------
def can(across: float, long: float, shaft: float = 2, color: str = STEEL, cap: str = WHITE, out: float = 9) -> Body:
    """A motor in a drawn steel can, lying, with a coupling that shows how it turns."""
    b = Body(diameter=(across, across / 2, across * 3), length=(long, long / 2, long * 3), shaft=(shaft, shaft / 2, shaft * 3))
    mid = "diameter / 2"
    b.joint("angle", "turn", "z", [0, mid, 0])
    b.rod("can", "diameter", "length", [0, mid, 0], color, "metal", axis="z").rod("cap", "diameter * 0.96", "length * 0.12", [0, mid, "-length * 0.55"], cap, axis="z")
    b.rod("boss", "diameter * 0.32", 2, [0, mid, "length / 2 + 1"], color, "metal", axis="z")
    b.rod("shaft", "shaft", out, [0, mid, f"length / 2 + {out / 2}"], STEEL, "metal", "angle", "z")
    b.rod("wheel", "diameter * 0.46", out * 0.35, [0, mid, f"length / 2 + {out * 0.8}"], GOLD, "metal", "angle", "z")
    b.box("mark", ["diameter * 0.09", "diameter * 0.2", out * 0.36], [0, "diameter * 0.63", f"length / 2 + {out * 0.82}"], RED, rides="angle")
    for side in (-1, 1):
        b.box("terminal", ["diameter * 0.08", "diameter * 0.16", "length * 0.12"], [f"{side} * diameter * 0.26", mid, "-length * 0.66"], COPPER, "metal")
    return b


def geared(across: float, long: float) -> Body:
    """The same with a gearbox in front, its shaft off the middle."""
    b = can(across, long, 4, out=16)
    for s in b.model["solids"]:
        if s["id"] in ("shaft_part", "wheel", "mark"):
            s["at"][2] = s["at"][2].replace("length / 2 +", "length / 2 + diameter * 0.7 +")
    return b.rod("gearbox", "diameter", "diameter * 0.7", [0, "diameter / 2", "length / 2 + diameter * 0.35"], ALU, "metal", axis="z")


def tt_gear() -> Body:
    b = Body(wheel=(65, 30, 120), width=(26, 8, 60))
    b.joint("angle", "turn", "z", [22, 32.5, 0])
    b.box("gearbox", [47, 22.5, 18.6], [10, 32.5, 0], YELLOW).rod("motor", 20, 26, [-27, 32.5, 0], STEEL, "metal", axis="x").rod("cap", 19, 4, [-42, 32.5, 0], WHITE, axis="x")
    b.box("strap", [22, 21, 4], [-20, 32.5, 9.5], "#e8e2c8").rod("axle", 5.4, 14, [22, 32.5, 15], WHITE, "", "angle", "z")
    b.rod("tyre", "wheel", "width", [22, 32.5, "18 + width / 2"], BLACK, "rubber", "angle", "z", shape="tube", wall="wheel * 0.1").rod("rim", "wheel * 0.82", "width * 0.55", [22, 32.5, "18 + width / 2"], YELLOW, "", "angle", "z")
    for k in range(3):
        b.box("spoke", ["wheel * 0.7", 5, "width * 0.6"], [22, 32.5, "19 + width / 2"], "#d9a81c", "", "angle", [0, 0, 60 * k])
    return b


def propeller(b: Body, height: Any, long: str, color: str, rides: str = "angle") -> Body:
    for side in (-1, 1):
        b.box("blade", [f"{long} * 0.47", 0.8, f"{long} * 0.11"], [f"{side} * {long} * 0.26", height, 0], color, "gloss", rides, [14 * side, 0, 0])
    return b.rod("hub", f"{long} * 0.1", 5, [0, height, 0], color, "gloss", rides)


def coreless() -> Body:
    b = Body(diameter=(8.5, 4, 20), length=(20, 8, 50), propeller=(55, 20, 120)).joint("angle", "turn", "y")
    b.rod("can", "diameter", "length", [0, "length / 2 + 3", 0], ALU, "metal").rod("foot", "diameter * 1.3", 3, [0, 1.5, 0], BLACK).rod("shaft", 1, 7, [0, "length + 6", 0], STEEL, "metal", "angle")
    return propeller(b.wires("rb", [0, 1.5, -4], 2, 16, 1), "length + 8.5", "propeller", "#e2582b")


def coin() -> Body:
    b = Body(diameter=(10, 6, 24), height=(3.4, 2, 9)).joint("angle", "turn", "y")
    b.rod("base", "diameter", 0.5, [0, 0.25, 0], STEEL, "metal").rod("cover", "diameter", "height", [0, "height / 2", 0], GLASS, "glass")
    b.box("weight", ["diameter * 0.75", "height * 0.6", "diameter * 0.36"], [0, "height / 2", "diameter * 0.2"], GOLD, "metal", "angle").rod("pin", "diameter * 0.14", "height * 0.9", [0, "height / 2", 0], STEEL, "metal")
    return b.wires("rb", [0, 0.6, "-diameter * 0.45"], 1.2, 9, 0.7)


def servo(size: tuple[float, float, float], color: str, horn: str = WHITE, disc: bool = False, metal: bool = False) -> Body:
    x, y, z = size
    b = Body(length=(x, x / 2, x * 2), height=(y, y / 2, y * 2), width=(z, z / 2, z * 2), horn=(x * 0.75, x * 0.3, x * 4))
    turn_x = "length / 2 - width / 2"
    b.joint("angle", "turn", "y", [turn_x, 0, 0])
    b.box("case", ["length", "height", "width"], [0, "height / 2", 0], color, "gloss").box("ears", ["length * 1.4", y * 0.1, "width"], [0, "height * 0.72", 0], color, "gloss")
    b.box("label", ["length * 0.7", "height * 0.36", "width + 0.3"], [0, "height * 0.38", 0], WHITE if color != "#2f6fdf" else "#dfe8f5")
    b.rod("tower", "width * 0.95", y * 0.16, [turn_x, f"height + {y * 0.08}", 0], color, "gloss").rod("spline", "width * 0.4", y * 0.26, [turn_x, f"height + {y * 0.16}", 0], GOLD if metal else WHITE, "metal" if metal else "", "angle")
    top = f"height + {y * 0.3}"
    if disc:
        b.rod("wheel", "horn * 1.6", y * 0.22, [turn_x, top, 0], horn, "", "angle").box("mark", ["horn * 0.6", y * 0.24, "horn * 0.12"], [f"{turn_x} + horn * 0.35", top, 0], RED, "", "angle")
    else:
        b.rod("hub", "width * 0.62", y * 0.1, [turn_x, top, 0], horn, "", "angle").box("horn", ["horn", y * 0.07, "width * 0.4"], [f"{turn_x} + horn * 0.45", top, 0], horn, "", "angle")
        b.rod("tip", "width * 0.4", y * 0.07, [f"{turn_x} + horn * 0.95", top, 0], horn, "", "angle")
    for side in (-1, 1):
        b.rod("hole", "width * 0.2", y * 0.11, [f"{side} * length * 0.62", "height * 0.72", 0], BLACK)
    return b.rod("lead", 3, x * 0.6, [f"-length / 2 - {x * 0.28}", "height * 0.16", 0], "#e67e22", "rubber", axis="x")


def bus_servo() -> Body:
    b = servo((45.2, 35, 24.7), "#24282e", "#8a93a0", True, True)
    return b.box("socket", [8, 6, 5], [-16, "height * 0.2", "-width / 2 - 1"], WHITE).box("socket", [8, 6, 5], [-6, "height * 0.2", "-width / 2 - 1"], WHITE)


def geared_stepper() -> Body:
    b = Body(diameter=(28, 14, 60), height=(19, 8, 50)).joint("angle", "turn", "y", [0, 0, "diameter * 0.285"])
    b.rod("can", "diameter", "height", [0, "height / 2", 0], ALU, "metal").box("ears", ["diameter * 1.5", 1, 7], [0, "height - 0.5", 0], ALU, "metal").box("socket", [15, "height * 0.85", 6], [0, "height * 0.45", "-diameter / 2"], "#3f8fd0")
    b.rod("boss", 9, 1.6, [0, "height + 0.8", "diameter * 0.285"], ALU, "metal").rod("shaft", 5, 10, [0, "height + 5", "diameter * 0.285"], GOLD, "metal", "angle")
    b.rod("pointer_hub", 9, 2.4, [0, "height + 8", "diameter * 0.285"], RED, "gloss", "angle").box("pointer", [15, 2, 3], [8, "height + 8", "diameter * 0.285"], RED, "gloss", "angle")
    return b.wires("bpyor", [0, 6, "-diameter / 2 - 2"], 2.2, 26)


def stepper() -> Body:
    b = Body(size=(42.3, 20, 110), length=(40, 20, 120), shaft=(5, 3, 14)).joint("angle", "turn", "y")
    b.box("rear", ["size", "length * 0.24", "size"], [0, "length * 0.12", 0], ALU, "metal").box("stack", ["size * 0.985", "length * 0.52", "size * 0.985"], [0, "length * 0.5", 0], BLACK, "gloss").box("front", ["size", "length * 0.24", "size"], [0, "length * 0.88", 0], ALU, "metal")
    b.rod("boss", "size * 0.52", 2, [0, "length + 1", 0], ALU, "metal").rod("shaft", "shaft", 22, [0, "length + 12", 0], STEEL, "metal", "angle")
    b.rod("pulley", "shaft * 3", 9, [0, "length + 14", 0], GOLD, "metal", "angle").box("mark", ["shaft * 0.5", 9.4, "shaft * 0.5"], ["shaft * 1.35", "length + 14", 0], RED, "", "angle")
    for x in (-1, 1):
        for z in (-1, 1):
            b.rod("screw", "size * 0.08", 0.8, [f"{x} * size * 0.366", "length + 0.2", f"{z} * size * 0.366"], DARK, "metal")
    return b.box("socket", [16, 7, 6], [0, "length * 0.14", "-size / 2 - 2"], WHITE).wires("kgbr", [0, 6, "-size / 2 - 4"], 2.6, 24)


def outrunner(across: float = 27.5, high: float = 26, prop: float = 110) -> Body:
    b = Body(diameter=(across, across / 2, across * 4), height=(high, high / 2, high * 3), propeller=(prop, prop / 3, prop * 3)).joint("angle", "turn", "y")
    b.rod("foot", "diameter * 0.9", 3, [0, 1.5, 0], DARK, "metal")
    for k in range(4):
        b.box("arm", ["diameter * 1.35", 2, 5], [0, 1, 0], DARK, "metal", "", [0, 45 + 90 * k, 0]) if k < 2 else None
    b.rod("coils", "diameter * 0.8", "height * 0.25", [0, "3 + height * 0.12", 0], COPPER, "metal")
    b.rod("bell", "diameter", "height * 0.55", [0, "height * 0.55", 0], "#24282e", "metal", "angle").rod("ring", "diameter * 1.01", "height * 0.06", [0, "height * 0.36", 0], GOLD, "metal", "angle")
    b.rod("crown", "diameter", "height * 0.14", [0, "height * 0.89", 0], STEEL, "metal", "angle", shape="cone", top="diameter * 0.55")
    b.rod("shaft", 5, 12, [0, "height + 4", 0], STEEL, "metal", "angle").rod("nut", 9, 5, [0, "height + 10", 0], RED, "metal", "angle", shape="cone", top=3)
    return propeller(b.wires("rky", [0, 3, "-diameter * 0.45"], 3, 22, 2), "height + 4.5", "propeller", "#e8872b")


def gimbal() -> Body:
    b = Body(diameter=(34.5, 15, 120), height=(15, 6, 50)).joint("angle", "turn", "y")
    b.rod("foot", "diameter * 0.92", "height * 0.25", [0, "height * 0.125", 0], DARK, "metal").rod("bell", "diameter", "height * 0.68", [0, "height * 0.61", 0], "#2b2f36", "metal", "angle").rod("plate", "diameter * 0.8", "height * 0.1", [0, "height", 0], ALU, "metal", "angle")
    for x, z in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        b.rod("screw", "diameter * 0.08", 0.6, [f"{x} * diameter * 0.28", "height * 1.06", f"{z} * diameter * 0.28"], DARK, "metal", "angle")
    b.box("mark", ["diameter * 0.12", 0.6, "diameter * 0.05"], ["diameter * 0.18", "height * 1.06", "diameter * 0.12"], RED, "", "angle")
    return b.wires("ykr", [0, 2, "-diameter * 0.45"], 2, 20, 1.2)


def linear_actuator() -> Body:
    b = Body(stroke=(100, 20, 600), tube=(24, 12, 60)).joint("position", "slide", "x", low=0, high="stroke")
    y = "tube * 0.75 + 34"
    b.rod("tube", "tube", "stroke + 45", ["-(stroke + 45) / 2", y, 0], ALU, "metal", axis="x").rod("motor", 32, 62, [-50, 17, 0], DARK, "metal", axis="x").box("gearbox", [24, "tube + 40", "tube * 1.5"], ["-stroke - 57", "tube / 2 + 22", 0], BLACK, "gloss").rod("motor_neck", 28, "stroke - 24", ["-stroke / 2 - 57", 17, 0], DARK, "metal", axis="x")
    b.rod("seal", "tube * 1.08", 6, [-2, y, 0], BLACK, "rubber", axis="x").rod("rod", "tube * 0.6", "stroke + 20", ["-(stroke + 20) / 2 + 12", y, 0], STEEL, "metal", "position", "x")
    b.rod("eye", "tube * 0.7", 10, [16, y, 0], STEEL, "metal", "position", "z").rod("eye_hole", "tube * 0.3", 10.4, [16, y, 0], BLACK, "", "position", "z")
    return b.rod("rear_eye", "tube * 0.7", 10, ["-stroke - 74", y, 0], STEEL, "metal", axis="z").rod("rear_hole", "tube * 0.3", 10.4, ["-stroke - 74", y, 0], BLACK, axis="z")


def solenoid() -> Body:
    b = Body(length=(30, 15, 80), size=(16, 8, 50), stroke=(10, 2, 40)).joint("position", "slide", "z", low=0, high="stroke", reverse=True)
    mid = "size * 0.6"
    b.rod("coil", "size * 0.9", "length * 0.86", [0, mid, 0], "#2d6b3c", "gloss", axis="z").box("bracket", ["size * 1.1", "size * 0.1", "length"], [0, "size * 0.05", 0], STEEL, "metal")
    for end in (-1, 1):
        b.box("cheek", ["size * 1.1", "size * 1.15", "length * 0.07"], [0, "size * 0.575", f"{end} * length * 0.465"], STEEL, "metal")
    b.rod("plunger", "size * 0.5", "length", [0, mid, "stroke + 4"], STEEL, "metal", "position", "z").rod("head", "size * 0.7", 3, [0, mid, "length / 2 + stroke + 5"], STEEL, "metal", "position", "z")
    return b.wires("rk", [0, 12, "-length / 2"], 3, 20)


def pump() -> Body:
    b = Body(diameter=(48, 20, 200), length=(46, 20, 200), hose=(12, 5, 60)).joint("angle", "turn", "z", [0, "diameter / 2 + 3", 0])
    mid = "diameter / 2 + 3"
    b.rod("motor", "diameter * 0.82", "length", [0, mid, "-length / 2 - 8"], BLACK, "gloss", axis="z").rod("volute", "diameter", 16, [0, mid, 0], "#4d555f", "gloss", axis="z", shape="tube", wall="diameter * 0.07").rod("back", "diameter", 2, [0, mid, -7], "#4d555f", axis="z")
    b.rod("window", "diameter * 0.98", 1.2, [0, mid, 7.6], GLASS, "glass", axis="z").rod("inlet", "hose", 20, [0, mid, 18], DARK, "gloss", axis="z", shape="tube", wall=2).rod("outlet", "hose", 24, ["diameter * 0.38", "diameter + 10", 0], DARK, "gloss", shape="tube", wall=2)
    for k in range(3):
        b.box("impeller", ["diameter * 0.8", 2.4, 9], [0, mid, 0], "#3fa7d6", "", "angle", [0, 0, 60 * k])
    b.rod("hub", "diameter * 0.22", 10, [0, mid, 0], WHITE, "", "angle", "z")
    return b.box("foot", ["diameter * 0.8", 3, "length"], [0, 1.5, "-length / 2 - 8"], DARK).wires("rk", [0, 10, "-length - 8"], 4, 24, 2)


def valve(body: str, finish: str) -> Body:
    b = Body(length=(66, 30, 200), pipe=(21, 10, 80), coil=(30, 15, 80), lift=(5, 1, 20))
    b.joint("opening", "slide", "y").joint("stem", "slide", "y", drive="opening * lift / 1000")              # the pin goes from 0 to 1
    b.rod("pipe", "pipe", "length", [0, "pipe * 0.62", 0], body, finish, axis="x", shape="tube", wall=3)
    for side in (-1, 1):
        b.rod("nut", "pipe * 1.22", "length * 0.14", [f"{side} * length * 0.3", "pipe * 0.62", 0], body, finish, axis="x", shape="prism", sides=6)
    b.box("body", ["length * 0.42", "pipe * 1.2", "pipe * 1.5"], [0, "pipe * 0.66", 0], body, finish).box("coil", ["coil", "coil", "coil"], [0, "pipe * 1.3 + coil / 2", 0], BLACK, "gloss").box("yoke", ["coil * 1.1", "coil * 0.9", "coil * 0.5"], [0, "pipe * 1.3 + coil / 2", 0], STEEL, "metal")
    b.rod("sleeve", "coil * 0.46", 14, [0, "pipe * 1.3 + coil + 7", 0], GLASS, "glass").rod("stem", "coil * 0.3", 8, [0, "pipe * 1.3 + coil + 4", 0], RED, "gloss", "stem")
    for side in (-1, 1):
        b.box("tab", [1, 10, 6], [f"{side} * 5", "pipe * 1.3 + coil * 0.7", "-coil / 2 - 5"], STEEL, "metal", turn=[90, 0, 0])
    return b


def finned(across: float, long: float, color: str, capacitor: bool = False) -> Body:
    b = Body(diameter=(across, across / 2, across * 3), length=(long, long / 2, long * 3), shaft=(across * 0.15, 5, across * 0.5))
    mid = "diameter * 0.62"
    b.joint("angle", "turn", "z", [0, mid, 0])
    b.rod("frame", "diameter * 0.9", "length", [0, mid, 0], color, axis="z")
    for k in range(9):
        b.box("fin", ["diameter * 0.98", "diameter * 0.022", "length * 0.86"], [0, mid, 0], color, "", "", [0, 0, 20 * k])
    b.rod("front", "diameter", "length * 0.07", [0, mid, "length * 0.52"], color, axis="z").rod("cowl", "diameter", "length * 0.22", [0, mid, "-length * 0.58"], DARK, axis="z").rod("grille", "diameter * 0.75", 2, [0, mid, "-length * 0.69 - 1"], BLACK, axis="z")
    b.rod("boss", "diameter * 0.3", "length * 0.06", [0, mid, "length * 0.58"], color, axis="z").rod("shaft", "shaft", "length * 0.24", [0, mid, "length * 0.7"], STEEL, "metal", "angle", "z").box("key", ["shaft * 0.3", "shaft * 0.35", "length * 0.17"], [0, "diameter * 0.62 + shaft * 0.45", "length * 0.72"], GOLD, "metal", "angle")
    for side in (-1, 1):
        b.box("foot", ["diameter * 0.24", "diameter * 0.2", "length * 0.7"], [f"{side} * diameter * 0.4", "diameter * 0.1", 0], color)
    b.box("terminals", ["diameter * 0.5", "diameter * 0.26", "length * 0.4"], [0, "diameter * 1.17", "length * 0.12"], DARK, "gloss").box("plate", [1, "diameter * 0.2", "length * 0.3"], ["-diameter * 0.47", mid, "length * 0.1"], ALU, "metal")
    return b.rod("capacitor", "diameter * 0.26", "length * 0.55", ["diameter * 0.42", "diameter * 1.08", "-length * 0.1"], WHITE, "gloss", axis="z") if capacitor else b


def servo_motor() -> Body:
    b = Body(size=(60, 30, 200), length=(100, 50, 300), shaft=(14, 6, 40))
    mid = "size / 2"
    b.joint("angle", "turn", "z", [0, mid, 0])
    b.box("flange", ["size", "size", "size * 0.12"], [0, mid, "length / 2"], ALU, "metal").box("frame", ["size * 0.96", "size * 0.96", "length * 0.68"], [0, mid, "length * 0.12"], BLACK, "gloss").box("encoder", ["size * 0.9", "size * 0.9", "length * 0.24"], [0, mid, "-length * 0.36"], DARK, "gloss")
    b.rod("boss", "size * 0.83", 3, [0, mid, "length / 2 + size * 0.06 + 1.5"], ALU, "metal", axis="z").rod("shaft", "shaft", 30, [0, mid, "length / 2 + size * 0.06 + 15"], STEEL, "metal", "angle", "z").box("key", ["shaft * 0.32", "shaft * 0.3", 20], [0, "size / 2 + shaft * 0.45", "length / 2 + size * 0.06 + 18"], GOLD, "metal", "angle")
    for z, across in ((0.05, 16), (-0.36, 20)):
        b.box("connector", [across, 14, across], [0, "size + 5", f"{z} * length"], BLACK).rod("cable", across * 0.45, 40, [0, "size + 5", f"{z} * length - {across / 2 + 18}"], "#e67e22" if z > 0 else "#2f9e4f", "rubber", axis="z")
    return b


def brake() -> Body:
    b = Body(diameter=(120, 40, 400))
    mid = "diameter * 0.6"
    b.rod("disc", "diameter", 6, [0, mid, 0], STEEL, "metal", axis="z").rod("hub", "diameter * 0.3", 18, [0, mid, 4], DARK, "metal", axis="z").rod("shaft", "diameter * 0.12", 60, [0, mid, 10], STEEL, "metal", axis="z")
    return b.box("caliper", ["diameter * 0.32", "diameter * 0.36", 34], ["diameter * 0.38", "diameter * 0.75", 0], RED, "gloss").box("stand", ["diameter * 0.16", "diameter * 0.75", 14], ["diameter * 0.46", "diameter * 0.37", -14], DARK).box("foot", ["diameter * 0.9", 8, 60], [0, 4, 0], DARK)


def tank() -> Body:
    b = Body(width=(200, 60, 800), height=(300, 60, 1200)).joint("level", "slide", "y", low=0, high="height")
    for x, z, w, d in ((0, 1, "width", 3), (0, -1, "width", 3), (1, 0, 3, "width"), (-1, 0, 3, "width")):
        b.box("wall", [w, "height", d], [f"{x} * width / 2", "height / 2 + 4", f"{z} * width / 2"], GLASS, "glass")
    b.box("floor", ["width + 4", 4, "width + 4"], [0, 2, 0], DARK).box("surface", ["width - 6", 3, "width - 6"], [0, 5, 0], "#3fa7d6", "glass", "level").ball("float", "width * 0.18", ["width * 0.2", 12, "width * 0.1"], RED, "gloss", "level")
    return b.rod("pipe", "width * 0.1", "width * 0.3", ["width * 0.65", 14, 0], STEEL, "metal", axis="x")


# -- electronics -----------------------------------------------------------------------------------------------------------------------
def pcb(w: float, d: float, color: str, thick: float = 1.6) -> Body:
    b = Body(width=(w, w / 2, w * 2), depth=(d, d / 2, d * 2))
    return b.box("board", ["width", thick, "depth"], [0, 5 + thick / 2, 0], color, "gloss")


def chip(b: Body, w: float, d: float, at: tuple[float, float], legs: int = 8, high: float = 1.6, name: str = "chip") -> Body:
    b.box(name, [w, high, d], [at[0], 6.6 + high / 2, at[1]], BLACK).rod("dot", min(w, d) * 0.12, 0.1, [at[0] - w * 0.36, 6.62 + high, at[1] + d * 0.34], "#8a93a0")
    for side in (-1, 1):
        b.box("legs", [w * 0.94, 0.5, d + 2.4], [at[0], 6.9, at[1]], STEEL, "metal") if side == 1 and legs else None
    return b


def pins(b: Body, count: int, z: float, x: float = 0, step: float = 2.54) -> Body:
    long = count * step
    b.box("header", [long, 2.5, 2.5], [x, 3.6, z], BLACK).box("gold", [long - 1.6, 0.3, 1.4], [x, 6.8, z], GOLD, "metal")
    for k in range(min(count, 10)):
        b.box("pin", [0.7, 5, 0.7], [x + (k - (min(count, 10) - 1) / 2) * long / min(count, 10), 1.2, z], GOLD, "metal")
    return b


def package(w: float, d: float, high: float, balls: int = 0, sides: int = 0, legs: int = 0) -> Body:
    """A chip alone, as the many are that nobody measured: ``legs`` on each of two or four ``sides``, or a field of ``balls`` below."""
    b = Body(width=(w, w / 3, w * 3), depth=(d, d / 3, d * 3), height=(high, high / 3, high * 3))
    low = 0.4 if balls else 0.15
    if balls:
        b.box("substrate", ["width", "height * 0.35", "depth"], [0, f"{low} + height * 0.175", 0], "#2c5f46").box("case", ["width * 0.86", "height * 0.65", "depth * 0.86"], [0, f"{low} + height * 0.675", 0], BLACK, "metal")
        for i in range(balls):                           # the outer row: all that can be seen of them
            for x, z in ((i / (balls - 1) - 0.5, 0.5), (i / (balls - 1) - 0.5, -0.5), (0.5, i / (balls - 1) - 0.5), (-0.5, i / (balls - 1) - 0.5)):
                b.ball("ball", w * 0.5 / balls, [f"width * {x * 0.9}", low * 0.6, f"depth * {z * 0.9}"], STEEL, "metal")
    else:
        b.box("case", ["width", "height", "depth"], [0, f"{low} + height / 2", 0], BLACK)
        for i in range(legs):
            at = (i - (legs - 1) / 2) / legs
            for s in (-1, 1):
                b.box("leg", [f"width * {0.42 / legs}", 0.25, "depth * 0.14"], [f"width * {at}", 0.2, f"{s} * depth * 0.56"], STEEL, "metal")
                if sides == 4:
                    b.box("leg", ["width * 0.14", 0.25, f"depth * {0.42 / legs}"], [f"{s} * width * 0.56", 0.2, f"depth * {at}"], STEEL, "metal")
    return b.rod("dot", "width * 0.07", 0.06, ["-width * 0.34", f"{low} + height + 0.03", "depth * 0.3"], "#8a93a0")


def breakout() -> Body:
    """A sensor on a small board with one row of pins."""
    b = chip(pcb(18, 15, "#3d2a78"), 3.4, 3.4, (0, -1.5), high=1)
    for x in (-6.4, 6.4):
        b.rod("hole", 3, 1.7, [x, 5.8, -4.6], GOLD, "metal").rod("bore", 2.1, 1.8, [x, 5.8, -4.6], BLACK)
    for x, c in ((-4.4, "#c9a26a"), (4.4, "#c9a26a"), (-4.4, BLACK), (4.4, BLACK)):
        b.box("smd", [1.6, 0.8, 0.9], [x, 7, -0.4 if c == BLACK else 1.8], c)
    return pins(b, 6, 5.8)


def screws(b: Body, count: int, at: tuple[float, float], color: str = "#2f6fdf", turned: bool = False) -> Body:
    long, k0 = count * 5.08, (count - 1) / 2
    b.box("terminal", [8, 10, long] if turned else [long, 10, 8], [at[0], 11.6, at[1]], color, "gloss")
    for k in range(count):
        off = (k - k0) * 5.08
        b.rod("screw", 3.2, 0.4, [at[0], 16.7, at[1] + off] if turned else [at[0] + off, 16.7, at[1]], STEEL, "metal")
    return b


def heatsink(b: Body, w: float, d: float, h: float, at: tuple[float, float], color: str = BLACK, y: float = 6.6, fins: int = 6) -> Body:
    b.box("heatsink", [w, h * 0.25, d], [at[0], y + h * 0.125, at[1]], color, "metal")
    for k in range(fins):
        b.box("fin", [w / fins * 0.4, h * 0.8, d], [at[0] + (k - (fins - 1) / 2) * w / fins, y + h * 0.6, at[1]], color, "metal")
    return b


def can_up(b: Body, d: float, h: float, at: tuple[float, float], color: str = DARK) -> Body:
    return b.rod("capacitor", d, h, [at[0], 6.6 + h / 2, at[1]], color, "gloss").rod("vent", d * 0.86, 0.3, [at[0], 6.7 + h, at[1]], ALU, "metal")


def to220(label: str) -> Body:
    b = Body(size=(10, 5, 30))
    b.box("tab", ["size", "size * 0.62", "size * 0.13"], [0, "size * 2.55", 0], STEEL, "metal").rod("hole", "size * 0.36", "size * 0.14", [0, "size * 2.6", 0], BLACK, axis="z").box("case", ["size", "size * 0.92", "size * 0.45"], [0, "size * 1.8", "size * 0.12"], BLACK).box("line", ["size * 0.7", "size * 0.08", 0.1], [0, "size * 1.95", "size * 0.35"], label)
    b.box("line", ["size * 0.5", "size * 0.08", 0.1], [0, "size * 1.75", "size * 0.35"], label)
    for k in (-1, 0, 1):
        b.box("leg", ["size * 0.09", "size * 1.35", "size * 0.06"], [f"{k} * size * 0.254", "size * 0.68", "size * 0.12"], STEEL, "metal")
    return b


def sot23() -> Body:
    b = Body(size=(2.9, 1.5, 9))
    b.box("case", ["size", "size * 0.38", "size * 0.45"], [0, "size * 0.24", 0], BLACK).box("line", ["size * 0.5", 0.02, "size * 0.1"], [0, "size * 0.435", 0], WHITE)
    for x, z in ((-0.33, 1), (0.33, 1), (0, -1)):
        b.box("leg", ["size * 0.15", "size * 0.06", "size * 0.28"], [f"{x} * size", "size * 0.03", f"{z} * size * 0.33"], STEEL, "metal")
    return b


def l298n() -> Body:
    b = pcb(43, 43, RED)
    b.box("chip", [20, 18, 4.5], [0, 16, -6], BLACK).box("heatsink", [23, 25, 2], [0, 19, -10], BLACK, "metal")
    for k in range(6):
        b.box("fin", [1.6, 25, 11], [(k - 2.5) * 4.2, 19, -15], BLACK, "metal")
    return pins(screws(screws(screws(can_up(can_up(b, 8, 12, (-15, 6)), 8, 12, (15, -13)), 3, (-6, 17)), 2, (-18, -6), turned=True), 2, (18, -6), turned=True), 6, 18, 13, 2.54)


def small_module(w: float, d: float, color: str, case: tuple[float, float] = (6, 6), rows: int = 8, more: Callable[[Body], Any] | None = None) -> Body:
    b = pins(pins(chip(pcb(w, d, color), *case, (0, 0)), rows, d / 2 - 1.6), rows, -d / 2 + 1.6)
    for k in range(4):
        b.box("smd", [1.6, 0.8, 0.9], [(k - 1.5) * w / 4.6, 7, d * 0.27], ("#c9a26a", BLACK)[k % 2])
    if more:
        more(b)
    return b


def stepstick(color: str) -> Body:
    def more(b: Body) -> None:
        heatsink(b, 8.5, 8.5, 6, (-1, 0), ALU, 8.2, 5)
        b.rod("trimmer", 3, 1.4, [7, 7.3, 0], STEEL, "metal").box("slot", [2.4, 0.2, 0.5], [7, 8.05, 0], BLACK)
    return small_module(20.3, 15.2, color, (5, 5), 8, more)


def bts7960() -> Body:
    b = heatsink(pcb(50, 43, "#1b4b8a"), 48, 41, 18, (0, 0), ALU, -13, 9)
    for side in (-1, 1):
        b.box("bridge", [10, 4, 9], [side * 11, 8.6, 2], BLACK).box("bridge_tab", [10, 1, 13], [side * 11, 7.1, 1], STEEL, "metal")
    return pins(screws(can_up(b, 10, 13, (0, -12)), 4, (0, 17), GREEN), 8, -19)


def uln2003() -> Body:
    b = chip(pcb(35, 32, "#1c6b3c"), 19.5, 6.5, (0, 0), high=3.4)
    for k in range(4):
        b.rod("led", 3, 4, [-12 + k * 5, 8.6, 11], "#e2322b", "gloss").ball("led_top", 3, [-12 + k * 5, 10.6, 11], "#e2322b", "gloss")
    return pins(b.box("socket", [14, 7, 6], [2, 10, -11], WHITE).box("socket_in", [12, 5, 5], [2, 11.6, -11], "#c9ced3"), 6, 14, 11)


def esc() -> Body:
    b = Body(length=(45, 20, 120), width=(24, 10, 60), height=(8, 4, 30))
    b.box("sleeve", ["length", "height", "width"], [0, "height / 2 + 3", 0], YELLOW, "gloss").box("label", ["length * 0.6", 0.2, "width * 0.7"], [0, "height + 3.1", 0], BLACK).box("label_line", ["length * 0.45", 0.2, "width * 0.14"], [0, "height + 3.2", 0], WHITE)
    for k, c in enumerate((BLACK, "#2f6fdf", RED)):
        b.rod("motor_lead", 3, 28, ["length / 2 + 13", "height / 2 + 3", (k - 1) * 7], c, "rubber", axis="x").rod("bullet", 3.6, 9, ["length / 2 + 30", "height / 2 + 3", (k - 1) * 7], GOLD, "metal", axis="x")
    for k, c in enumerate((BLACK, RED)):
        b.rod("battery_lead", 3.6, 32, ["-length / 2 - 15", "height / 2 + 3", (k - 0.5) * 9], c, "rubber", axis="x")
    return b.box("plug", [16, 8, 17], ["-length / 2 - 38", "height / 2 + 3", 0], YELLOW)


def simplefoc() -> Body:
    b = chip(pcb(68, 53, "#22262c"), 9, 9, (-8, 0))
    for k in range(3):
        b.box("mosfet", [6, 2, 6], [14 + 8 * (k - 1), 7.6, 6], BLACK)
    return pins(pins(screws(screws(can_up(b, 8, 9, (22, -10)), 3, (0, 21), GREEN), 2, (-24, 21), GREEN), 18, -24, 4), 8, 24, 24)


def relay() -> Body:
    b = pcb(50, 26, "#1b4b8a").box("relay", [19, 15.5, 15.5], [2, 14.4, 0], "#2f7fdb", "gloss").box("relay_label", [14, 0.2, 9], [2, 22.2, 0], "#dfe8f5")
    b.rod("led", 3, 3, [-16, 8, 8], "#e2322b", "gloss").box("driver", [3, 1.2, 1.6], [-13, 7.2, -4], BLACK)
    return pins(screws(b, 3, (20, 0), turned=True), 3, 0, -22)


def rail_device(w: float, h: float, d: float, color: str, accents: str) -> Body:
    """What sits on the rail of a cabinet: terminals above and below, a front."""
    b = Body(width=(w, w / 2, w * 3), height=(h, h / 2, h * 2), depth=(d, d / 2, d * 2))
    b.box("rail", ["width * 1.5", 35, 5], [0, "height / 2", "-depth / 2 - 2"], ALU, "metal").box("case", ["width", "height", "depth"], [0, "height / 2", 0], color, "gloss").box("front", ["width * 0.92", "height * 0.5", 8], [0, "height / 2", "depth / 2 + 4"], color, "gloss")
    for y in (0.08, 0.92):
        for k in range(3):
            b.rod("screw", "width * 0.16", 1, [f"{k - 1} * width * 0.3", f"{y} * height", "depth / 2"], STEEL, "metal", axis="z")
    return b.box("accent", ["width * 0.36", "height * 0.14", 3], [0, "height * 0.52", "depth / 2 + 9"], accents, "gloss")


def contactor() -> Body:
    b = rail_device(45, 74, 70, "#dfe2e5", DARK)
    return b.box("bridge", ["width * 0.5", "height * 0.24", 3], [0, "height * 0.5", "depth / 2 + 8"], DARK, "gloss").box("label", ["width * 0.6", 6, 0.6], [0, "height * 0.7", "depth / 2 + 8.2"], WHITE)


def overload() -> Body:
    b = rail_device(45, 60, 62, "#3b4148", "#2f6fdf")
    return b.rod("dial", 13, 5, ["-width * 0.24", "height * 0.5", "depth / 2 + 10"], WHITE, axis="z").box("dial_mark", [1.4, 6, 5.4], ["-width * 0.24", "height * 0.55", "depth / 2 + 10"], BLACK).box("reset", [7, 7, 6], ["width * 0.27", "height * 0.5", "depth / 2 + 10"], "#2f6fdf", "gloss")


def vfd() -> Body:
    b = Body(width=(72, 40, 300), height=(142, 80, 600), depth=(130, 60, 400))
    b.box("sink", ["width * 0.96", "height * 0.96", "depth * 0.3"], [0, "height / 2", "-depth * 0.35"], ALU, "metal").box("case", ["width", "height", "depth * 0.72"], [0, "height / 2", "depth * 0.14"], "#4a5058", "gloss")
    front = "depth / 2 + 1"
    b.box("panel", ["width * 0.84", "height * 0.5", 3], [0, "height * 0.68", front], BLACK, "gloss").box("display", ["width * 0.6", "height * 0.13", 1], [0, "height * 0.83", "depth / 2 + 3"], "#4a0f0f", "gloss")
    for k in range(4):
        b.box("digit", ["width * 0.07", "height * 0.08", 0.6], [f"{(k - 1.5) * 0.14} * width", "height * 0.83", "depth / 2 + 3.7"], "#ff4a3d")
    b.rod("knob", "width * 0.3", 10, ["-width * 0.18", "height * 0.6", "depth / 2 + 6"], DARK, "gloss", axis="z")
    for x, y, c in ((0.12, 0.65, "#2f9e4f"), (0.3, 0.65, RED), (0.12, 0.54, ALU), (0.3, 0.54, ALU)):
        b.box("key", ["width * 0.13", "height * 0.06", 3], [f"{x} * width", f"{y} * height", "depth / 2 + 4"], c, "gloss")
    b.box("terminals", ["width * 0.84", "height * 0.14", 5], [0, "height * 0.12", front], GREEN)
    for k in range(6):
        b.rod("screw", "width * 0.07", 1, [f"{(k - 2.5) * 0.13} * width", "height * 0.13", "depth / 2 + 4"], STEEL, "metal", axis="z")
    return b


def plc() -> Body:
    b = Body(width=(96, 40, 300), height=(90, 40, 200), depth=(60, 30, 150))
    b.box("case", ["width", "height", "depth"], [0, "height / 2", 0], "#cfd4d9", "gloss").box("front", ["width * 0.96", "height * 0.46", 4], [0, "height / 2", "depth / 2 + 2"], DARK, "gloss").box("display", ["width * 0.4", "height * 0.28", 1], ["-width * 0.22", "height / 2", "depth / 2 + 4.5"], SCREEN, "gloss")
    for k in range(3):
        b.box("text", [f"width * {0.3 - 0.06 * k}", "height * 0.035", 0.4], [f"-width * {0.25 + 0.03 * k}", f"height * {0.58 - 0.07 * k}", "depth / 2 + 5.1"], "#7fd6ff")
    for k in range(8):
        b.box("led", ["width * 0.03", "height * 0.05", 1], [f"width * {0.1 + 0.095 * (k % 4)}", f"height * {0.6 - 0.18 * (k // 4)}", "depth / 2 + 4.4"], "#39d353" if k in (0, 1, 5) else "#30503a")
    for y in (0.07, 0.93):
        b.box("terminals", ["width * 0.92", "height * 0.12", 8], [0, f"{y} * height", "depth / 2"], GREEN)
    return b


def servo_drive() -> Body:
    b = Body(width=(45, 25, 200), height=(160, 80, 400), depth=(130, 60, 300))
    b.box("sink", ["width * 1.2", "height", "depth * 0.2"], [0, "height / 2", "-depth * 0.4"], ALU, "metal").box("case", ["width", "height", "depth * 0.8"], [0, "height / 2", "depth * 0.1"], "#e3e6e9", "gloss").box("display", ["width * 0.76", "height * 0.12", 2], [0, "height * 0.86", "depth / 2 + 1"], BLACK, "gloss")
    for k in range(5):
        b.box("digit", ["width * 0.08", "height * 0.07", 0.6], [f"{(k - 2) * 0.13} * width", "height * 0.86", "depth / 2 + 2.3"], "#ff4a3d")
        b.rod("key", "width * 0.11", 2, [f"{(k - 2) * 0.16} * width", "height * 0.76", "depth / 2 + 1"], DARK, axis="z")
    for y, c, h in ((0.58, DARK, 0.16), (0.36, "#2f9e4f", 0.2), (0.12, "#e67e22", 0.16)):
        b.box("connector", ["width * 0.6", f"height * {h}", 6], [0, f"height * {y}", "depth / 2 + 2"], c, "gloss")
    return b


def program() -> Body:
    """What is only a program: a processor on a small board."""
    b = chip(pcb(36, 30, "#26435f"), 12, 12, (0, 0), high=2)
    b.box("legs", [14.6, 0.5, 11], [0, 6.9, 0], STEEL, "metal")
    return pins(pins(b.box("crystal", [7, 2.4, 3], [12, 7.8, 8], ALU, "metal").box("led", [1.6, 0.9, 0.9], [-13, 7, 9], "#39d353"), 12, 13), 12, -13)


def devboard(color: str = "#1d6fa5", usb: bool = True) -> Body:
    b = chip(pcb(68, 40, color), 14, 14, (4, 0), high=1.8)
    b.box("legs", [17, 0.5, 13], [4, 6.9, 0], STEEL, "metal")
    if usb:
        b.box("usb", [13, 6, 12], [-31, 9.6, 6], ALU, "metal")
    b.rod("button", 4, 1.6, [-16, 8.2, -8], BLUE, "gloss").box("button_case", [6, 1.4, 6], [-16, 7.3, -8], ALU, "metal")
    for k, c in enumerate(("#39d353", "#e2322b")):
        b.box("led", [1.8, 0.9, 1], [-16 + 4 * k, 7, 8], c)
    return pins(pins(b, 20, 17.6), 20, -17.6)


def esp32() -> Body:
    b = pcb(52, 28, "#22262c").box("module", [18, 3, 25], [10, 8.1, 0], ALU, "metal").box("antenna", [7, 0.9, 25], [22, 7, 0], "#26435f")
    for k in range(4):
        b.box("trace", [1, 0.2, 18], [20 + 1.6 * k, 7.5, 0], GOLD, "metal")
    b.box("usb", [8, 3, 8], [-23, 8.1, 0], ALU, "metal").box("regulator", [6, 1.8, 4], [-12, 7.5, 5], BLACK)
    for z in (-9, 9):
        b.box("button_case", [4, 1.6, 4], [-21, 7.4, z], ALU, "metal").rod("button", 2.4, 0.8, [-21, 8.5, z], BLACK)
    return pins(pins(b, 15, 12.3, 0, 3), 15, -12.3, 0, 3)


# -- supplies --------------------------------------------------------------------------------------------------------------------------
def bench() -> Body:
    b = Body(width=(110, 60, 400), height=(150, 80, 400), depth=(200, 80, 400))
    front = "depth / 2 + 1"
    b.box("case", ["width", "height", "depth"], [0, "height / 2 + 6", 0], "#d9dde0", "gloss").box("panel", ["width * 0.94", "height * 0.92", 2], [0, "height / 2 + 6", front], "#2b3138")
    for row, c in ((0.82, "#ff4a3d"), (0.62, "#39d353")):
        b.box("display", ["width * 0.72", "height * 0.15", 1], [0, f"height * {row}", "depth / 2 + 2.5"], BLACK, "gloss")
        for k in range(4):
            b.box("digit", ["width * 0.08", "height * 0.09", 0.6], [f"{(k - 1.5) * 0.16} * width", f"height * {row}", "depth / 2 + 3.3"], c)
    for x in (-0.24, 0.24):
        b.rod("knob", "width * 0.22", 14, [f"{x} * width", "height * 0.42", "depth / 2 + 8"], ALU, "metal", axis="z").box("knob_mark", [2, "width * 0.09", 14.6], [f"{x} * width", "height * 0.42 + width * 0.06", "depth / 2 + 8"], RED)
    for x, c in ((-0.28, BLACK), (0, "#2f9e4f"), (0.28, RED)):
        b.rod("jack", "width * 0.13", 16, [f"{x} * width", "height * 0.2", "depth / 2 + 9"], c, "gloss", axis="z").rod("jack_hole", "width * 0.05", 0.6, [f"{x} * width", "height * 0.2", "depth / 2 + 17.2"], GOLD, "metal", axis="z")
    for x in (-1, 1):
        for z in (-1, 1):
            b.rod("foot", 12, 6, [f"{x} * width * 0.4", 3, f"{z} * depth * 0.4"], BLACK, "rubber")
    return b


def charger(usb: bool) -> Body:
    b = Body(width=(38 if usb else 45, 20, 100), height=(50 if usb else 75, 25, 140), depth=(28, 14, 60))
    b.box("case", ["width", "height", "depth"], [0, "height / 2", 0], WHITE if usb else BLACK, "gloss").box("plate", ["width * 0.7", "height * 0.4", 0.4], [0, "height * 0.4", "depth / 2"], "#d3d7db" if usb else ALU)
    for x in (-1, 1):
        b.rod("prong", 4, 19, [f"{x} * 9.5", "height * 0.6", "-depth / 2 - 9"], STEEL, "metal", axis="z")
    if usb:
        return b.box("socket", [14, 1, 6.6], [0, "height + 0.1", 2], BLACK).box("tongue", [11, 0.6, 2], [0, "height + 0.5", 1], BLUE).box("plug", [12, 10, 5], [0, "height + 18", 2], ALU, "metal").box("grip", [15, 16, 8], [0, "height + 30", 2], WHITE).rod("cable", 3.6, 26, [0, "height + 50", 2], WHITE, "rubber")
    return b.rod("cable", 4, 60, ["width / 2 + 28", 6, 0], BLACK, "rubber", axis="x").rod("plug", 9, 18, ["width / 2 + 66", 6, 0], BLACK, axis="x").rod("tip", 5.5, 10, ["width / 2 + 80", 6, 0], STEEL, "metal", axis="x").box("led", [3, 3, 1], [0, "height * 0.85", "depth / 2"], "#39d353")


def psu_24v() -> Body:
    b = Body(width=(215, 100, 400), height=(50, 25, 100), depth=(115, 50, 250))
    b.box("case", ["width * 0.86", "height", "depth"], ["width * 0.07", "height / 2", 0], ALU, "metal").box("base", ["width", 2, "depth"], [0, 1, 0], ALU, "metal").box("label", ["width * 0.4", 0.4, "depth * 0.6"], ["width * 0.2", "height + 0.1", 0], WHITE)
    for k in range(5):
        for j in range(4):
            b.rod("vent", 5, 0.5, [f"width * {-0.27 + 0.045 * k}", "height + 0.1", f"depth * {-0.3 + 0.2 * j}"], BLACK)
    b.box("terminals", ["width * 0.1", 18, "depth * 0.9"], ["-width * 0.42", 12, 0], BLACK)
    for k in range(9):
        b.rod("screw", 6, 1, ["-width * 0.42", 21, f"depth * {(k - 4) * 0.095}"], STEEL if k > 2 else GOLD, "metal")
    return b


def lipo(cells: int) -> Body:
    big = cells > 1
    b = Body(length=(105 if big else 50, 20, 250), width=(34 if big else 25, 10, 100), height=(24 if big else 7, 4, 60))
    b.box("pack", ["length", "height", "width"], [0, "height / 2", 0], "#1f3f8a" if big else ALU, "gloss" if big else "metal").box("label", ["length * 0.7", 0.3, "width * 0.8"], [0, "height + 0.1", 0], YELLOW if big else WHITE).box("label_line", ["length * 0.5", 0.3, "width * 0.16"], [0, "height + 0.3", 0], BLACK)
    if not big:
        b.box("tape", ["length * 0.08", "height * 1.02", "width * 1.01"], ["length * 0.47", "height / 2", 0], "#d9a81c")
    for k, c in enumerate((BLACK, RED)):
        b.rod("lead", 4 if big else 1.4, 40 if big else 24, [f"length / 2 + {20 if big else 12}", "height * 0.5", (k - 0.5) * (9 if big else 4)], c, "rubber", axis="x")
    b.box("plug", [16, 8, 16] if big else [8, 4.5, 6], [f"length / 2 + {46 if big else 27}", "height * 0.5", 0], YELLOW if big else WHITE)
    return b.box("balance", [8, 6, 12], ["length / 2 + 14", "height * 0.9", "width * 0.3"], WHITE) if big else b


def holder(cells: int, across: float, long: float, color: str, cap: str) -> Body:
    b = Body(length=(long + 12, long, long * 2))
    wide = cells * (across + 1.5) + 3
    b.box("tray", ["length", 3, wide], [0, 1.5, 0], BLACK)
    for side in (-1, 1):
        b.box("end", [3, across * 0.85, wide], [f"{side} * (length / 2 - 1.5)", across * 0.42, 0], BLACK).box("side", ["length", across * 0.5, 2], [0, across * 0.25, side * (wide / 2 - 1)], BLACK)
    for k in range(cells):
        z, way = (k - (cells - 1) / 2) * (across + 1.5), -1 if k % 2 else 1
        b.rod("cell", across, long * 0.96, [0, 3 + across / 2, z], color, "gloss", axis="x").rod("end_cap", across * 0.99, long * 0.18, [way * long * 0.4, 3 + across / 2, z], cap, "metal", axis="x").rod("pole", across * 0.36, 2, [way * (long * 0.49 + 0.8), 3 + across / 2, z], STEEL, "metal", axis="x")
    for k, c in enumerate((BLACK, RED)):
        b.rod("lead", 1.6, 30, ["length / 2 + 14", 5, (k - 0.5) * 5], c, "rubber", axis="x")
    return b


def block_9v() -> Body:
    b = Body(width=(26.5, 15, 60), height=(46, 20, 100), depth=(17.5, 10, 40))
    b.box("case", ["width", "height", "depth"], [0, "height / 2", 0], "#2b2f36", "gloss").box("band", ["width * 1.01", "height * 0.3", "depth * 1.01"], [0, "height * 0.8", 0], GOLD, "metal").box("top", ["width * 0.96", 1, "depth * 0.94"], [0, "height + 0.3", 0], BLACK)
    return b.rod("plus", 6, 3, [-6.3, "height + 2", 0], STEEL, "metal").rod("minus", 8.4, 3, [6.3, "height + 2", 0], STEEL, "metal", shape="tube", wall=1.4)


def lead_battery() -> Body:
    b = Body(width=(151, 80, 400), height=(94, 50, 250), depth=(65, 40, 200))
    b.box("case", ["width", "height", "depth"], [0, "height / 2", 0], "#3b4148", "gloss").box("lid", ["width * 0.98", 4, "depth * 0.96"], [0, "height + 2", 0], BLACK).box("label", ["width * 0.7", "height * 0.6", 0.6], [0, "height * 0.45", "depth / 2"], WHITE).box("label_band", ["width * 0.7", "height * 0.15", 0.8], [0, "height * 0.62", "depth / 2"], RED)
    for x, c in ((-1, RED), (1, BLACK)):
        b.box("pole_base", [14, 3, 12], [f"{x} * width * 0.42", "height + 5", "depth * 0.25"], c).box("pole", [1, 9, 6], [f"{x} * width * 0.42", "height + 10", "depth * 0.25"], STEEL, "metal")
    return b


def buck() -> Body:
    b = can_up(can_up(pcb(43, 21, "#1b4b8a"), 8, 10, (-15, 1)), 8, 10, (15, 1))
    b.rod("coil", 11, 7, [4, 10.1, 2], "#4a5058", shape="tube", wall=3.4).rod("winding", 9, 6, [4, 10.1, 2], COPPER, "metal").box("chip", [10, 4.4, 8], [-5, 8.8, -1], BLACK).box("chip_tab", [10, 1.2, 3], [-5, 7.2, 5], STEEL, "metal").box("trimmer", [9.5, 10, 4.6], [3, 11.6, -7.6], "#2f7fdb", "gloss").rod("trimmer_screw", 2.4, 1.2, [6, 17, -7.6], GOLD, "metal")
    for x in (-1, 1):
        for z in (-1, 1):
            b.box("pad", [3.4, 0.2, 3.4], [x * 19, 6.7, z * 8], GOLD, "metal")
    return b


def socket_230() -> Body:
    b = Body(size=(80, 40, 160))
    return b.box("plate", ["size", "size", 9], [0, "size / 2", 0], WHITE, "gloss").rod("well", "size * 0.52", 1, [0, "size / 2", 4.8], "#c9ced3", axis="z").rod("rim", "size * 0.56", 4, [0, "size / 2", 6], WHITE, "gloss", axis="z", shape="tube", wall=2).rod("hole", 6, 1, ["-size * 0.12", "size / 2", 5.4], BLACK, axis="z").rod("hole", 6, 1, ["size * 0.12", "size / 2", 5.4], BLACK, axis="z").box("earth", [5, 2, 4], [0, "size * 0.75", 6], GOLD, "metal").box("earth", [5, 2, 4], [0, "size * 0.25", 6], GOLD, "metal")


def socket_400() -> Body:
    b = Body(size=(90, 50, 180))
    mid = "size * 0.72"
    b.box("box", ["size", "size * 1.3", "size * 0.5"], [0, "size * 0.65", 0], ALU, "gloss").rod("collar", "size * 0.78", "size * 0.5", [0, mid, "size * 0.45"], RED, "gloss", axis="z", shape="tube", wall="size * 0.06").rod("face", "size * 0.6", "size * 0.4", [0, mid, "size * 0.4"], RED, axis="z")
    for x, y in ((0, 0.2), (0.19, 0.06), (0.12, -0.16), (-0.12, -0.16), (-0.19, 0.06)):
        b.rod("hole", "size * 0.09", 1, [f"{x} * size", f"size * {0.72 + y}", "size * 0.602"], BLACK, axis="z")
    return b.box("switch", ["size * 0.16", "size * 0.16", 6], ["-size * 0.3", "size * 0.15", "size * 0.27"], BLACK)


# -- sensors, instruments and what is only an idea ----------------------------------------------------------------------------------------
def encoder(across: float = 40) -> Body:
    b = Body(diameter=(across, across / 2, across * 3), length=(across * 0.9, across / 3, across * 3)).joint("angle", "turn", "z", [0, "diameter / 2", 0])
    mid = "diameter / 2"
    b.rod("case", "diameter", "length", [0, mid, 0], DARK, "metal", axis="z").rod("face", "diameter * 0.96", 2, [0, mid, "length / 2 + 1"], ALU, "metal", axis="z").rod("boss", "diameter * 0.5", 6, [0, mid, "length / 2 + 4"], ALU, "metal", axis="z")
    return b.rod("shaft", "diameter * 0.15", 18, [0, mid, "length / 2 + 14"], STEEL, "metal", "angle", "z").rod("cable", "diameter * 0.13", 40, ["diameter * 0.3", mid, "-length / 2 - 18"], BLACK, "rubber", axis="z")


def encoder_chip() -> Body:
    b = chip(pcb(23, 23, "#1c6b3c"), 5, 6, (0, 0)).joint("angle", "turn", "y")
    b.rod("magnet_n", 6, 2.5, [0, 13, 0], RED, "metal", "angle").box("magnet_s", [3, 2.6, 5.4], [1.5, 13, 0], BLUE, "metal", "angle").rod("shaft", 5, 16, [0, 22, 0], STEEL, "metal", "angle")
    return pins(b, 6, 9.5)


def linear_scale() -> Body:
    b = Body(length=(200, 60, 800))
    b.box("rail", ["length", 16, 20], [0, 8, 0], ALU, "metal").box("scale", ["length * 0.96", 0.6, 9], [0, 16.3, 0], GOLD, "metal")
    for k in range(16):
        b.box("line", [0.8, 0.8, 7], [f"length * {(k - 7.5) * 0.06}", 16.4, 0], BLACK)
    return b.box("head", [44, 16, 30], ["length * 0.1", 26, 0], DARK, "gloss").box("led", [3, 1, 3], ["length * 0.1 + 14", 34.4, 8], "#39d353").rod("cable", 5, 40, ["length * 0.1", 26, -34], BLACK, "rubber", axis="z")


def bench_device(face: Callable[[Body, str], Any], w: float = 190, h: float = 110, d: float = 70) -> Body:
    """An instrument of the bench: a case, and a front that says which it is."""
    b = Body(width=(w, w / 2, w * 2), height=(h, h / 2, h * 2))
    b.box("case", ["width", "height", d], [0, "height / 2 + 5", 0], "#dfe3e6", "gloss").box("panel", ["width * 0.96", "height * 0.92", 2], [0, "height / 2 + 5", d / 2 + 1], "#3b434c")
    for side in (-1, 1):
        b.box("foot", [16, 5, d * 0.8], [f"{side} * width * 0.36", 2.5, 0], BLACK, "rubber")
    face(b, "")
    return b


def _screen(b: Body, w: float, h: float, x: float, y: float, z: float) -> None:
    b.box("screen", [w, h, 1], [x, y, z], SCREEN, "gloss")


def _wave(b: Body, points: list[tuple[float, float]], z: float, color: str, thick: float = 2.2) -> None:
    import math
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        b.box("trace", [math.hypot(x1 - x0, y1 - y0) + thick * 0.6, thick, 0.8], [(x0 + x1) / 2, (y0 + y1) / 2, z], color, turn=[0, 0, round(math.degrees(math.atan2(y1 - y0, x1 - x0)), 2)])


def _sine(x0: float, wide: float, y: float, high: float, turns: float = 1.5, n: int = 14) -> list[tuple[float, float]]:
    import math
    return [(round(x0 + wide * k / n, 2), round(y + high * math.sin(math.tau * turns * k / n), 2)) for k in range(n + 1)]


def scope() -> Body:
    def face(b: Body, _: str) -> None:
        _screen(b, 112, 78, -32, 62, 37)
        _wave(b, _sine(-84, 104, 72, 14), 38, "#ffd84a")
        _wave(b, _sine(-84, 104, 44, 9, 3, 20), 38, "#4ad6ff")
        for k in range(4):
            b.rod("knob", 13, 9, [40 + 24 * (k % 2), 84 - 26 * (k // 2), 40], ALU, "metal", axis="z")
        for k, c in enumerate((YELLOW, "#4ad6ff", "#e58fb1", "#39d353")):
            b.rod("input", 9, 10, [34 + 15 * k, 22, 41], c, "metal", axis="z")
    return bench_device(face)


def generator() -> Body:
    def face(b: Body, _: str) -> None:
        _screen(b, 84, 44, -42, 74, 37)
        _wave(b, _sine(-78, 72, 74, 14, 2, 18), 38, "#39d353")
        b.rod("knob", 34, 14, [44, 72, 43], ALU, "metal", axis="z").box("mark", [2, 12, 15], [44, 82, 43], RED)
        for k in range(5):
            b.box("key", [13, 9, 4], [-78 + 18 * k, 34, 38], WHITE)
        b.rod("output", 10, 12, [58, 26, 41], GOLD, "metal", axis="z")
    return bench_device(face, 170, 105)


def meter() -> Body:
    b = Body(height=(180, 90, 300))
    b.box("case", [86, "height", 38], [0, "height / 2", 0], YELLOW, "gloss").box("panel", [74, "height * 0.92", 2], [0, "height / 2", 19], DARK).box("display", [62, "height * 0.24", 2], [0, "height * 0.79", 20], "#b9c9a8")
    for k in range(4):
        b.box("digit", [6, "height * 0.13", 0.6], [-19 + 13 * k, "height * 0.79", 21.4], BLACK)
    b.rod("dial", 46, 8, [0, "height * 0.44", 23], BLACK, "gloss", axis="z").box("dial_mark", [4, 22, 8.6], [-6, "height * 0.44 + 8", 23], WHITE, turn=[0, 0, 35])
    for x, c in ((-22, RED), (0, BLACK), (22, RED)):
        b.rod("jack", 11, 4, [x, "height * 0.13", 21], c, axis="z")
    return b


def panel_screen(draw: Callable[[Body], Any], w: float = 150, h: float = 100) -> Body:
    """A screen on a stand, with something on it."""
    b = Body()
    b.box("frame", [w, h, 8], [0, h / 2 + 22, 0], BLACK, "gloss").box("screen", [w - 10, h - 10, 1], [0, h / 2 + 22, 4.4], SCREEN, "gloss").box("neck", [14, 26, 6], [0, 14, -4], DARK).box("foot", [70, 4, 46], [0, 2, 0], DARK)
    draw(b)
    return b


def lines(count: int, color: str, prompt: bool = False) -> Callable[[Body], Any]:
    def draw(b: Body) -> None:
        for k in range(count):
            wide = (92, 60, 110, 44, 80, 30)[k % 6]
            b.box("text", [wide, 4.5, 0.6], [-62 + wide / 2 + (8 if prompt else 0), 104 - 14 * k, 5.2], color)
            if prompt:
                b.box("prompt", [4, 4.5, 0.6], [-62, 104 - 14 * k, 5.2], YELLOW)
    return draw


def rows(b: Body) -> None:
    for k in range(6):
        b.box("row", [128, 11, 0.5], [0, 106 - 14 * k, 5.1], "#2f6fdf" if k == 0 else ("#1c4663" if k % 2 else "#255a7d"))
        for j in range(3):
            b.box("cell", [24, 3.4, 0.6], [-42 + 42 * j, 106 - 14 * k, 5.4], WHITE)


def digital(b: Body) -> None:
    for k, (c, steps) in enumerate((("#39d353", "01101"), ("#ffd84a", "10101"), ("#4ad6ff", "00110"), ("#e58fb1", "01110"))):
        points: list[tuple[float, float]] = []
        for j, bit in enumerate(steps):
            y = 100 - 20 * k + (8 if bit == "1" else 0)
            points += [(-64 + 25.2 * j, y), (-64 + 25.2 * (j + 1), y)]
        _wave(b, points, 5.4, c, 1.8)


def figure(b: Body) -> None:
    import math
    _wave(b, [(round(46 * math.sin(math.tau * k / 30 * 3), 2), round(72 + 34 * math.sin(math.tau * k / 30 * 2), 2)) for k in range(31)], 5.4, "#4ad6ff")


def gauge() -> Body:
    b = Body(diameter=(90, 40, 200))
    mid = "diameter / 2 + 4"
    b.rod("case", "diameter", 20, [0, mid, 0], DARK, "metal", axis="z").rod("face", "diameter * 0.9", 1, [0, mid, 10.4], WHITE, axis="z").box("foot", ["diameter * 0.6", 6, 40], [0, 3, 0], DARK)
    import math
    for k in range(9):
        a = math.radians(-120 + 30 * k)
        b.box("tick", ["diameter * 0.025", "diameter * 0.1", 0.6], [f"diameter * {0.37 * math.sin(a):.4f}", f"{mid} + diameter * {0.37 * math.cos(a):.4f}", 11.2], RED if k > 6 else BLACK, turn=[0, 0, round(-math.degrees(a), 1)])
    return b.box("needle", ["diameter * 0.035", "diameter * 0.4", 1], ["diameter * 0.1", f"{mid} + diameter * 0.12", 12], RED, turn=[0, 0, -40]).rod("cap", "diameter * 0.12", 4, [0, mid, 12.4], BLACK, "metal", axis="z")


def led(color: str = "#e2322b") -> Body:
    b = Body(diameter=(5, 3, 20))
    b.rod("lens", "diameter", "diameter * 1.1", [0, "diameter * 2.6", 0], color, "gloss").ball("dome", "diameter", [0, "diameter * 3.15", 0], color, "gloss").rod("rim", "diameter * 1.16", "diameter * 0.2", [0, "diameter * 2.05", 0], color, "gloss")
    return b.box("anode", [0.5, "diameter * 2", 0.5], [1.27, "diameter", 0], STEEL, "metal").box("cathode", [0.5, "diameter * 1.6", 0.5], [-1.27, "diameter * 1.2", 0], STEEL, "metal")


def led_matrix() -> Body:
    b = Body().box("board", [64, 3, 64], [0, 1.5, 0], BLACK, "gloss")
    for x in range(6):
        for z in range(6):
            b.box("led", [6, 1.6, 6], [(x - 2.5) * 10, 3.8, (z - 2.5) * 10], ("#ff5f4a", "#ffd84a", "#39d353", "#4ad6ff", "#8d7bff", "#ff7bd1")[(x + z) % 6], "gloss")
    return b


def lcd() -> Body:
    b = Body(width=(80, 30, 200), height=(56, 20, 150))
    b.box("board", ["width", "height", 1.6], [0, "height / 2 + 8", 0], "#1b4b8a", "gloss").box("glass", ["width * 0.9", "height * 0.8", 3], [0, "height * 0.54 + 8", 2.2], BLACK, "gloss").box("picture", ["width * 0.84", "height * 0.72", 0.4], [0, "height * 0.55 + 8", 4], SCREEN, "gloss")
    b.box("bar", ["width * 0.84", "height * 0.13", 0.4], [0, "height * 0.845 + 8", 4.3], "#2f6fdf").box("tile", ["width * 0.36", "height * 0.38", 0.4], ["-width * 0.21", "height * 0.5 + 8", 4.3], "#39a86b").box("tile", ["width * 0.36", "height * 0.38", 0.4], ["width * 0.21", "height * 0.5 + 8", 4.3], "#e8872b")
    for k in range(8):
        b.box("pin", [0.7, 11, 0.7], [(k - 3.5) * 2.54, 5.5, -1], GOLD, "metal")
    return b


def speaker() -> Body:
    b = Body(diameter=(57, 20, 200))
    mid = "diameter / 2"
    return b.rod("basket", "diameter", 5, [0, mid, 0], DARK, "metal", axis="z").rod("cone", "diameter * 0.86", 8, [0, mid, 2.4], "#4a4038", axis="z", shape="cone", top="diameter * 0.5").rod("surround", "diameter * 0.93", 3, [0, mid, 4], BLACK, "rubber", axis="z", shape="tube", wall="diameter * 0.05").ball("dome", "diameter * 0.3", [0, mid, 5], STEEL, "metal").rod("magnet", "diameter * 0.55", 14, [0, mid, -9], STEEL, "metal", axis="z")


def camera(lenses: int = 1, color: str = GREEN) -> Body:
    b = Body().box("board", [25 + 20 * (lenses - 1), 24, 1.6], [0, 14, 0], color, "gloss")
    for k in range(lenses):
        x = (k - (lenses - 1) / 2) * 20
        b.box("mount", [9, 9, 5], [x, 15, 3.4], BLACK).rod("lens", 7.6, 5, [x, 15, 8], BLACK, "gloss", axis="z").rod("glass", 5, 0.6, [x, 15, 10.6], "#4a5fa8", "gloss", axis="z")
    return b.box("ribbon", [16, 1, 22], [0, 2.4, -10], WHITE).box("connector", [20, 4, 3], [0, 3.6, 1.4], BLACK)


def tof() -> Body:
    b = Body().box("board", [18, 25, 1.6], [0, 12.5, 0], "#6b2fa0", "gloss").box("chip", [6.4, 3, 1.4], [0, 15, 1.4], BLACK).rod("eye", 1.4, 0.4, [-1.8, 15, 2.2], "#d33", axis="z").rod("eye", 1.4, 0.4, [1.8, 15, 2.2], "#77d", axis="z")
    return b.rod("ray", 9, 26, [0, 15, 15], "#ff5f5f", "glass", axis="z", shape="cone", top=1)


def lidar() -> Body:
    b = Body(diameter=(70, 30, 160))
    return b.rod("base", "diameter * 1.1", 14, [0, 7, 0], BLACK, "gloss").rod("head", "diameter", 24, [0, 27, 0], DARK, "gloss").box("window", ["diameter * 0.5", 12, "diameter * 0.2"], [0, 27, "diameter * 0.42"], "#5a1f2a", "gloss").rod("lens", 11, 3, ["-diameter * 0.12", 27, "diameter * 0.52"], "#4a5fa8", "gloss", axis="z").rod("lens", 11, 3, ["diameter * 0.12", 27, "diameter * 0.52"], "#4a5fa8", "gloss", axis="z").rod("lid", "diameter * 0.96", 3, [0, 40, 0], ALU, "metal")


def microphone() -> Body:
    b = Body()
    return b.rod("grille", 34, 34, [0, 92, 0], STEEL, "metal").ball("top", 34, [0, 109, 0], STEEL, "metal").rod("ring", 36, 5, [0, 75, 0], GOLD, "metal").rod("body", 30, 60, [0, 43, 0], DARK, "gloss", shape="cone", top=32).rod("foot", 60, 5, [0, 2.5, 0], BLACK)


def slider() -> Body:
    b = Body(length=(110, 50, 300))
    b.box("case", ["length", 12, 34], [0, 6, 0], DARK, "gloss").box("slot", ["length * 0.84", 0.6, 4], [0, 12.2, 0], BLACK).box("cap", [16, 12, 24], ["length * 0.14", 18, 0], ALU, "gloss").box("line", [1.6, 0.6, 24.4], ["length * 0.14", 24.2, 0], RED)
    for k in range(9):
        b.box("tick", [1, 0.4, 4], [f"length * {(k - 4) * 0.1}", 12.2, 12], WHITE)
    return b


def switch() -> Body:
    return Body().box("case", [34, 14, 26], [0, 7, 0], DARK, "gloss").rod("nut", 14, 4, [0, 16, 0], STEEL, "metal", shape="prism", sides=6).rod("thread", 9, 6, [0, 20, 0], STEEL, "metal").add("lever", "cylinder", [5, 26, ""], [5, 31, 0], STEEL, "metal", "", [0, 0, -22]).ball("tip", 7.5, [10, 43, 0], RED, "gloss")


def table() -> Body:
    return panel_screen(rows)


def bus() -> Body:
    b = Body()
    for k in range(9):
        for side, c in ((-1, YELLOW), (1, GREEN)):
            b.add("strand", "cylinder", [5, 16, ""], [(k - 4) * 13, 14, side * 2.4 * (1 if k % 2 else -1)], c, "rubber", "", [0, 24 * side * (1 if k % 2 else -1), 90])
    for x in (-1, 1):
        b.box("plug", [24, 20, 34], [x * 72, 14, 0], DARK, "gloss").box("shell", [10, 14, 28], [x * 88, 14, 0], STEEL, "metal")
    return b


def radio() -> Body:
    b = pcb(34, 26, "#1b4b8a").box("shield", [18, 3, 16], [-4, 8.1, 0], ALU, "metal").rod("socket", 7, 8, [13, 10, -7], GOLD, "metal").rod("antenna", 8, 46, [13, 36, -7], BLACK, "rubber").ball("antenna_tip", 8, [13, 59, -7], BLACK, "rubber")
    for k in range(3):
        b.add("wave", "tube", [18 + 13 * k, 1.4, ""], [13, 54, -7], "#4ad6ff", "", "", [90, 0, 0], wall=1.2)
    return pins(b, 8, 11)


def gears() -> Body:
    b = Body().joint("angle", "turn", "z", [-24, 40, 0]).joint("second", "turn", "z", [36, 40, 0], drive="-angle * 24 / 16")
    wheel = {"module": 3, "inside": False}
    b.add("wheel", "gear", [78, 14, ""], [-24, 40, 0], "#8a93a0", "metal", "angle", [90, 0, 0], teeth=24, phase=0.0, **wheel).add("pinion", "gear", [54, 14, ""], [36, 40, 0], GOLD, "metal", "second", [90, 0, 0], teeth=16, phase=0.5, **wheel)
    return b.rod("axle", 12, 30, [-24, 40, 0], STEEL, "metal", "angle", "z").rod("axle", 10, 30, [36, 40, 0], STEEL, "metal", "second", "z").box("plate", [140, 92, 5], [2, 46, -14], DARK, "gloss")


def heat() -> Body:
    b = heatsink(Body(), 60, 50, 34, (0, 0), ALU, 8, 9).box("chip", [26, 4, 22], [0, 6, 0], BLACK).box("board", [80, 2, 60], [0, 3, 0], GREEN, "gloss")
    return b.rod("glass", 7, 60, [46, 38, 12], GLASS, "glass").rod("mercury", 3.4, 34, [46, 26, 12], RED).ball("bulb", 11, [46, 8, 12], RED, "gloss")


def circuit() -> Body:
    b = can_up(chip(pcb(60, 42, "#1f7a45"), 12, 8, (4, 2)), 8, 12, (-18, -8))
    b.rod("resistor", 5, 14, [-14, 9.5, 10], "#d8b98a", axis="x")
    for k, c in enumerate(("#7a4a21", BLACK, RED, GOLD)):
        b.rod("band", 5.2, 1.4, [-18.4 + 3 * k, 9.5, 10], c, axis="x")
    b.rod("lead", 0.8, 24, [-14, 9.5, 10], STEEL, "metal", axis="x").rod("coil", 12, 8, [20, 10.6, -9], COPPER, "metal", shape="tube", wall=4)
    return screws(b, 2, (22, 13), GREEN)


def crate() -> Body:
    b = Body().box("case", [90, 60, 60], [0, 32, 0], "#5b6570", "gloss").box("front", [80, 50, 2], [0, 32, 30.6], DARK)
    for side in (-1, 1):
        for k in range(3):
            b.rod("pin", 6, 10, [side * 49, 16 + 16 * k, 0], GOLD, "metal", axis="x")
    return b.box("foot", [80, 3, 50], [0, 1.5, 0], BLACK)


def machine() -> Body:
    """Many parts as one."""
    b = Body().box("plate", [150, 6, 100], [0, 3, 0], DARK, "metal")
    b.box("block", [40, 36, 34], [-48, 24, -22], "#2f6fdf", "gloss").box("block", [34, 24, 34], [0, 18, 24], "#2f9e4f", "gloss").box("block", [40, 50, 34], [48, 31, -18], "#e8872b", "gloss").box("block", [28, 18, 26], [-44, 15, 26], "#8d5bd1", "gloss")
    return b.rod("link", 5, 56, [0, 26, -20], STEEL, "metal", axis="x").rod("link", 5, 30, [-22, 14, 25], STEEL, "metal", axis="x").rod("link", 5, 34, [32, 20, 8], STEEL, "metal", axis="z")


def robot() -> Body:
    b = Body(upper=(90, 30, 300), fore=(80, 30, 300))
    b.joint("shoulder", "turn", "z", [0, 52, 0]).joint("elbow", "turn", "z", [0, "52 + upper", 0], rides="shoulder")
    b.rod("base", 70, 14, [0, 7, 0], DARK, "metal").rod("column", 44, 34, [0, 30, 0], "#e8872b", "gloss").rod("joint_one", 34, 40, [0, 52, 0], DARK, "metal", "shoulder", "z").box("upper_arm", [22, "upper", 22], [0, "52 + upper / 2", 0], "#e8872b", "gloss", "shoulder")
    b.rod("joint_two", 28, 34, [0, "52 + upper", 0], DARK, "metal", "elbow", "z").box("fore_arm", ["fore", 18, 18], ["fore / 2", "52 + upper", 0], "#e8872b", "gloss", "elbow")
    return b.box("hand", [10, 26, 24], ["fore + 4", "52 + upper", 0], DARK, "metal", "elbow").box("finger", [22, 5, 8], ["fore + 18", "62 + upper", 0], STEEL, "metal", "elbow").box("finger", [22, 5, 8], ["fore + 18", "42 + upper", 0], STEEL, "metal", "elbow")


def ultrasonic(across: float) -> Body:
    b = Body(diameter=(across, across / 2, across * 2)).joint("angle", "turn", "y")
    b.rod("housing", "diameter", 14, [0, 7, 0], ALU, "metal").rod("stator", "diameter * 0.9", 4, [0, 16, 0], GOLD, "metal").rod("rotor", "diameter * 0.94", 5, [0, 21, 0], DARK, "metal", "angle").rod("shaft", 8, 22, [0, 32, 0], STEEL, "metal", "angle").box("mark", ["diameter * 0.3", 0.6, 3], ["diameter * 0.28", 23.8, 0], RED, "", "angle")
    return b.wires("rwkg", [0, 5, -across / 2], 3, 24)


def fan_motor() -> Body:
    b = Body(size=(80, 40, 200)).joint("angle", "turn", "z", [0, "size / 2", 0])
    mid = "size / 2"
    b.rod("ring", "size * 0.99", 25, [0, mid, 0], DARK, axis="z", shape="tube", wall="size * 0.03")
    for x in (-1, 1):
        for y in (0, 1):
            b.box("corner", ["size * 0.17", "size * 0.17", 25], [f"{x} * size * 0.415", f"size * {0.085 + 0.83 * y}", 0], DARK)
    b.rod("hub", "size * 0.38", 20, [0, mid, 1], "#b08a5a", "gloss", "angle", "z").box("strut", ["size * 0.94", 5, 3], [0, mid, -11], DARK)
    import math
    for k in range(7):
        a = math.tau * k / 7
        b.box("blade", ["size * 0.29", "size * 0.19", 1.6], [f"size * {0.315 * math.cos(a):.4f}", f"{mid} + size * {0.315 * math.sin(a):.4f}", 1], "#c9a26a", "", "angle", [-32, 0, round(math.degrees(a), 2)])
    return b.wires("ykr", [20, 5, -12], 2.4, 22)


def belt(one: float, two: float, centres: float, wide: float, color: str = BLACK, teeth: bool = True) -> Body:
    """Two pulleys with a belt round them; a mark on each shows how it turns."""
    b = Body(small=(one, one / 2, one * 3), large=(two, two / 2, two * 3), centres=(centres, centres * 0.7, centres * 4), width=(wide, wide / 2, wide * 4))
    high = "large / 2 + 6"
    b.joint("motor_angle", "turn", "z", [0, high, 0]).joint("load_angle", "turn", "z", ["centres", high, 0])
    b.box("plate", ["centres + (small + large) / 2 + 12", 4, "width + 14"], ["centres / 2 + (large - small) / 4", 2, "-width / 2 - 6"], DARK)
    for name, at, across, rides in (("small", 0, "small", "motor_angle"), ("large", "centres", "large", "load_angle")):
        b.box("stand", [8, high, 4], [at, "(large / 2 + 6) / 2", "-width / 2 - 8"], DARK)
        b.rod("axle", "small * 0.35", "width + 20", [at, high, "-width * 0.2"], STEEL, "metal", rides, "z")
        b.rod("pulley", across, "width", [at, high, 0], ALU, "metal", rides, "z")
        b.rod("rim", f"{across} * 1.12", 1.2, [at, high, "width / 2 + 0.6"], ALU, "metal", rides, "z").rod("rim", f"{across} * 1.12", 1.2, [at, high, "-width / 2 - 0.6"], ALU, "metal", rides, "z")
        b.box("mark", [f"{across} * 0.1", f"{across} * 0.36", 1.4], [at, f"{high} + {across} * 0.3", "width / 2 + 1.4"], RED, rides=rides)
        b.rod("round", f"{across} + 3", "width * 0.9", [at, high, 0], color, "rubber", axis="z", shape="tube", wall=1.5)
    lean = "deg(asin((large - small) / 2 / centres))"
    for side in (1, -1):                                 # the spans touch both pulleys
        b.box("span", ["centres", 1.5, "width * 0.9"], ["centres / 2", f"{high} + {side} * ((small + large) / 4 + 0.75)", 0], color, "rubber", turn=[0, 0, f"{side} * {lean}"])
    return b


def belt_axis() -> Body:
    b = Body(length=(300, 120, 1500), pulley=(12.7, 8, 40), width=(6, 4, 30))
    high = 30
    b.joint("motor_angle", "turn", "z", [0, high, 0]).joint("position", "slide", "x", [0, 0, 0], low=0, high="length - 90")
    b.box("rail", ["length + 60", 12, 20], ["length / 2", 6, -8], ALU, "metal")
    b.box("motor", [42, 42, 34], [0, high, -30], BLACK).box("bracket", [46, 46, 3], [0, high, -11.5], DARK).box("idler_stand", [10, 34, 4], ["length", 19, -9], DARK)
    b.rod("shaft_part", 5, 26, [0, high, 0], STEEL, "metal", "motor_angle", "z").rod("pulley", "pulley", "width + 2", [0, high, 0], ALU, "metal", "motor_angle", "z").rod("idler", "pulley", "width + 2", ["length", high, 0], STEEL, "metal", axis="z")
    b.box("mark", [1.6, "pulley * 0.4", 1], [0, f"{high} + pulley * 0.25", "width / 2 + 1.6"], RED, rides="motor_angle")
    for side in (1, -1):
        b.box("belt", ["length", 1.4, "width"], ["length / 2", f"{high} + {side} * (pulley / 2 + 0.7)", 0], BLACK, "rubber")
    return b.box("carriage", [50, 34, 30], [45, "30 + 4", 2], "#e8872b", "gloss", "position").box("shoe", [54, 10, 34], [45, 16, -4], DARK, rides="position").rod("nozzle", 8, 20, [45, 14, 22], GOLD, "metal", "position")


LOOKS: dict[str, Callable[[], Body]] = {
    "pack_bga": lambda: package(17, 17, 1.6, balls=12), "pack_qfp": lambda: package(10, 10, 1.4, sides=4, legs=12), "pack_soic": lambda: package(5, 4, 1.5, legs=4), "pack_tsop": lambda: package(12, 18.4, 1, legs=16),
    "breakout": breakout, "belt_gt2": lambda: belt(12.7, 38.2, 100, 6), "belt_flat": lambda: belt(20, 60, 120, 8, "#7a4a21"), "belt_v": lambda: belt(63, 160, 350, 13), "belt_axis": belt_axis,
    "mover_dc_130": lambda: can(20.4, 25, 2), "mover_dc_385": lambda: can(27.7, 38, 2.3, cap=BLACK), "mover_tt_gear": tt_gear, "mover_coreless_8520": coreless, "mover_vibration_coin": coin,
    "mover_servo_sg90": lambda: servo((22.8, 22.5, 12.2), "#2f6fdf"), "mover_servo_mg996r": lambda: servo((40.7, 38, 19.7), "#24282e", BLACK, metal=True), "mover_servo_fs90r": lambda: servo((23.2, 22, 12.5), "#2b2f36", WHITE, True),
    "mover_servo_bus": bus_servo, "mover_stepper_28byj": geared_stepper, "mover_stepper_nema17": stepper, "mover_outrunner_2212": outrunner, "mover_gimbal_2804": gimbal, "mover_linear_12v": linear_actuator,
    "mover_solenoid": solenoid, "mover_pump": pump, "mover_valve": lambda: valve("#e9ecee", "gloss"), "mover_valve_direct": lambda: valve("#c9a24a", "metal"), "mover_single_phase": lambda: finned(140, 200, "#2b5f8a", True),
    "mover_three_phase": lambda: finned(140, 210, "#5f7f8c"), "mover_servo_400w": servo_motor, "mover_brake": brake, "mover_tank": tank,
    "driver_irfz44n": lambda: to220(ALU), "driver_irlz44n": lambda: to220(GOLD), "driver_ao3400": sot23, "driver_l298n": l298n, "driver_tb6612": lambda: small_module(20.5, 20.5, RED), "driver_drv8833": lambda: small_module(18.5, 16, "#1b4b8a", (4, 4), 6),
    "driver_drv8871": lambda: screws(screws(pins(chip(pcb(24, 20, "#1b4b8a"), 5, 4, (0, -1)), 4, -8.4), 2, (-6, 6), "#2f7fdb"), 2, (6, 6), "#2f7fdb"), "driver_bts7960": bts7960, "driver_uln2003": uln2003, "driver_a4988": lambda: stepstick(RED), "driver_drv8825": lambda: stepstick("#6b2fa0"),
    "driver_esc_30a": esc, "driver_simplefoc": simplefoc, "driver_relay_5v": relay, "driver_contactor": contactor, "driver_overload": overload, "driver_vfd": vfd, "driver_vfd_master": plc, "driver_servo_drive": servo_drive, "driver_pump_guard": plc,
    "supply_bench": bench, "supply_usb": lambda: charger(True), "supply_wall_12v": lambda: charger(False), "supply_psu_24v": psu_24v, "supply_lipo_3s": lambda: lipo(3), "supply_lipo_1s": lambda: lipo(1), "supply_18650_2s": lambda: holder(2, 18.4, 65, "#2f9e6e", WHITE),
    "supply_aa_4": lambda: holder(4, 14.5, 50.5, "#24282e", COPPER), "supply_9v_block": block_9v, "supply_lead_12v": lead_battery, "supply_buck_5v": buck, "supply_7805": lambda: to220(WHITE), "supply_mains_230": socket_230, "supply_mains_400": socket_400, "supply_esp32": esp32,
    # motors and sensors that are known by their kind
    "motor_gear": lambda: geared(25, 30), "motor_coreless": lambda: can(16, 32, 2, BLACK, BLACK), "motor_small": lambda: outrunner(28, 20, 90), "motor_square": servo_motor, "motor_fan": fan_motor, "motor_large": lambda: finned(200, 300, "#5f7f8c"), "motor_ring": lambda: ultrasonic(60),
    "encoder": encoder, "encoder_chip": encoder_chip, "encoder_scale": linear_scale,
    # by the sign of their box
    "chip": program, "mcu": lambda: devboard("#1d6fa5"), "board": lambda: devboard("#1c6b3c"), "circuit": circuit, "thermo": heat, "wave": generator, "table": table, "bus": bus, "radio": radio, "gear": gears, "slider": slider, "switch": switch, "mic": microphone,
    "scope": scope, "meter": meter, "logic": lambda: panel_screen(digital), "xy": lambda: panel_screen(figure), "gauge": gauge, "led": led, "leds": led_matrix, "terminal": lambda: panel_screen(lines(6, "#39d353", True)), "lcd": lcd, "speaker": speaker, "camera": camera,
    "tof": tof, "lidar": lidar, "box": crate, "machine": machine, "robot": robot}
ICONS = {"servo": "mover_servo_mg996r", "motor": "mover_dc_385"}
_OF = {"mover_bus_master": "chip", "driver_direction": "chip", "driver_ramp": "chip", "rc_servo": "mover_servo_mg996r", "drivetrain": "mover_tt_gear", "dc_motor_rl": "mover_dc_385", "h_bridge": "driver_l298n", "led_array": "leds", "motor_dc": "mover_dc_385",
       "motor_pmsm": "motor_square", "motor_bldc": "mover_outrunner_2212", "motor_induction": "mover_three_phase", "motor_vibration": "mover_vibration_coin", "motor_ultrasonic": "motor_ring", "motor_dc_130_3v": "mover_dc_130", "motor_dc_385_12v": "mover_dc_385",
       "motor_dc_gearmotor_25mm_12v": "motor_gear", "motor_dc_coreless_16mm_12v": "motor_coreless", "motor_pmsm_servo_400w": "motor_square", "motor_pmsm_gimbal_12v": "mover_gimbal_2804", "motor_pmsm_ipm_48v_2kw": "motor_large", "motor_bldc_2205_2300kv": "motor_small",
       "motor_bldc_42mm_24v": "motor_square", "motor_bldc_fan_12v": "motor_fan", "motor_induction_5_5kw_4p_400v_vf": "motor_large", "motor_lra_coin_175hz": "mover_vibration_coin", "motor_lra_x_axis_150hz": "mover_vibration_coin", "motor_erm_cylinder_3v": "motor_coreless",
       "encoder_absolute_14bit": "encoder_chip", "encoder_absolute_12bit": "encoder_chip", "encoder_hall_bldc_4pp": "encoder_chip", "encoder_gearmotor_hall_11": "motor_gear", "encoder_linear_scale_5um": "encoder_scale"}
_STARTS = (("motor_induction", "mover_three_phase"), ("motor_erm", "mover_vibration_coin"), ("motor_usm", "motor_ring"), ("encoder_", "encoder"))
MOVES = ("Actuators", "Motors", "Belts")                          # the categories whose parts bring their body to the 3-D view


def key_of(part: dict[str, Any]) -> str:
    """The name of what a part of the library looks like."""
    ident = str(part.get("id") or "")
    if ident in LOOKS:
        return ident
    if ident in _OF:
        return _OF[ident]
    for start, key in _STARTS:
        if ident.startswith(start):
            return key
    if part.get("category") == "Actuators" and part.get("actuator"):
        reference = str(part["template"].get("model"))
        return next((k for name, k in (("BLDC", "mover_outrunner_2212"), ("PMSM", "motor_square"), ("Induction", "mover_three_phase"), ("Vibration", "mover_vibration_coin"), ("DCMotor", "mover_dc_385")) if name in reference), "") or _designed(part)
    icon = str(part.get("icon") or "box")
    return "machine" if part.get("kind") == "system" else ICONS.get(icon, icon if icon in LOOKS else "box")


def _designed(part: dict[str, Any]) -> str:
    """One of the actuator designer: by its position, which is an angle or a way."""
    unit = next((p.get("unit") for p in part.get("ports") or [] if p["name"] == "position"), "deg")
    return "mover_linear_12v" if unit in ("m", "mm") else "mover_servo_sg90" if part.get("icon") == "servo" else "mover_tt_gear"


@lru_cache(maxsize=None)
def _made(key: str) -> dict[str, Any]:
    return LOOKS[key]().model


def model(key: str) -> dict[str, Any]:
    """A copy of the model ``key``, to change as one likes."""
    return copy.deepcopy(_made(key if key in LOOKS else "box"))


def moving(part: dict[str, Any]) -> dict[str, Any] | None:
    """The 3-D body that a part brings along: one's own, or that of an actuator with a joint for one of its outputs."""
    from . import bodymodel
    body = part.get("body")
    if not body and part.get("category") in MOVES and part.get("look"):
        body = model(part["look"])
    if not body:
        return None
    outs = {p["name"] for p in part.get("ports") or [] if p["direction"] == "out"}
    if "angle" not in outs and "position" in outs and not part.get("body"):
        for joint in body["joints"]:                     # the actuator designer calls an angle position, too
            joint["id"] = "position" if joint["id"] == "angle" else joint["id"]
        for solid in body["solids"]:
            if solid.get("rides") == "angle":
                solid["rides"] = "position"
    return body if part.get("body") or any(p["name"] in outs for p in bodymodel.pins(body)) else None


def width(body: dict[str, Any]) -> float:
    """About how much room it takes, mm: so that two do not stand in each other."""
    from .partmath import evaluate
    names = {p["name"]: float(p["value"]) for p in body.get("params") or [] if isinstance(p.get("value"), (int, float))}

    def number(value: Any) -> float:
        try:
            return float(value) if isinstance(value, (int, float)) else evaluate(value, names)
        except (ValueError, TypeError, ArithmeticError):
            return 0.0
    return 2 * max((abs(number(s["at"][k])) + max(number(v) for v in s["size"]) / 2 for s in body.get("solids") or [] for k in (0, 2)), default=50.0)


def beside(node: dict[str, Any], others: list[dict[str, Any]]) -> None:
    """Moves a new 3-D body to the right of those that are there."""
    edges = [float(n["settings"].get("x") or 0) * 1000 + (width(n["settings"]["model"]) if "model" in n["settings"] else 100) / 2 for n in others if n["kind"] == "scene"]
    if edges:
        node["settings"]["x"] = round((max(edges) + width(node["settings"]["model"]) / 2 + 20) / 1000, 3)


def everything() -> dict[str, Any]:
    """For the Lab's small pictures: every model, and the bodies of the mechanisms one can start from."""
    from .. import mechanism
    from . import machines
    starts = {}
    for row in machines.starts().get("mechanism", []):
        try:
            starts[row["name"]] = mechanism.body(mechanism.written_out(row["doc"]))
        except Exception:                                # noqa: BLE001 - a picture less
            continue
    return {"looks": {key: _made(key) for key in LOOKS}, "mechanisms": starts}
