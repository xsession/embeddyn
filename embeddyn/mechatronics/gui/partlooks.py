"""What the parts of the library look like: a 3-D model for each, of the kind the 3-D body editor makes (bodymodel.py).

The Lab draws the small pictures of its lists from them, shows them beside the pins of a chosen part, and puts one next to an actuator on
the schematic, with joints that follow its ``angle`` or ``position``. They are drawn after the usual size of such a part, for the
eye: nothing is calculated from them. As they are models of the editor, one can take any of them over and change it; a version of a
part (partkinds.py) keeps its own in ``body``.

Millimetres, y up; a shaft looks to the front (z) or up. The lengths that one may want to change are parameters."""
from __future__ import annotations

import copy
import math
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

    def part(self, name: str, looks: str, size: Place, at: Place, color: str, finish: str = "", rides: str = "", turn: Place | None = None) -> Body:
        """A box that is drawn as a thing one knows (static/detail3d.js): ``kind:what is printed on it:how many``."""
        return self.add(name, "box", size, at, color, finish, rides, turn, looks=looks)

    def joint(self, name: str, kind: str, axis: str, at: Place | None = None, reverse: bool = False, low: Any = "", high: Any = "", drive: str = "pin", rides: str = "") -> Body:
        self.model["joints"].append({"id": name, "type": kind, "axis": axis, "of": "", "at": at or [0, 0, 0], "rides": rides, "min": low, "max": high, "reverse": reverse, "drive": drive})
        return self

    def wires(self, colors: str, at: Place, step: float = 2.2, long: float = 22, thick: float = 1.4) -> Body:
        """Leads side by side, away to the back."""
        table = {"r": "#d0312d", "k": BLACK, "y": YELLOW, "b": "#2f6fdf", "g": "#2f9e4f", "w": WHITE, "o": "#e67e22", "n": "#7a4a21", "p": "#e58fb1"}
        for k, c in enumerate(colors):
            off = (k - (len(colors) - 1) / 2) * step
            self.rod("wire", thick, long, [f"{at[0]} + {off}" if isinstance(at[0], str) else at[0] + off, at[1], at[2] - long / 2 if not isinstance(at[2], str) else f"{at[2]} - {long / 2}"], table[c], "rubber", axis="z")
        return self


# -- motors ----------------------------------------------------------------------------------------------------------------------------
def can(across: float, long: float, shaft: float = 2, color: str = STEEL, cap: str = WHITE, out: float = 9) -> Body:
    """A motor in a drawn steel can, lying, with a coupling that shows how it turns."""
    b = Body(diameter=(across, across / 2, across * 3), length=(long, long / 2, long * 3), shaft=(shaft, shaft / 2, shaft * 3))
    mid = "diameter / 2"
    b.joint("angle", "turn", "z", [0, mid, 0])
    b.part("can", "motor:DC MOTOR", ["diameter", "diameter", "length + 2"], [0, mid, 1], color, "metal").rod("cap", "diameter * 0.95", "length * 0.12", [0, mid, "-length * 0.555"], cap, "gloss", axis="z")
    b.rod("bearing", "diameter * 0.3", "length * 0.05", [0, mid, "-length * 0.63"], cap, "gloss", axis="z")
    b.rod("shaft", "shaft", out, [0, mid, f"length / 2 + {out / 2}"], STEEL, "metal", "angle", "z")
    b.rod("wheel", "diameter * 0.46", out * 0.35, [0, mid, f"length / 2 + {out * 0.8}"], GOLD, "metal", "angle", "z").rod("wheel_hub", "diameter * 0.24", out * 0.5, [0, mid, f"length / 2 + {out * 0.78}"], GOLD, "metal", "angle", "z")
    b.box("mark", ["diameter * 0.07", "diameter * 0.15", 0.4], [0, "diameter * 0.64", f"length / 2 + {out * 0.975}"], RED, rides="angle")
    for side in (-1, 1):
        b.box("terminal", ["diameter * 0.03", "diameter * 0.16", "length * 0.14"], [f"{side} * diameter * 0.32", mid, "-length * 0.67"], COPPER, "metal")
    return b


def geared(across: float, long: float) -> Body:
    """The same with a gearbox in front, its shaft off the middle."""
    b = can(across, long, 4, out=16)
    for s in b.model["solids"]:
        if s["id"] in ("shaft_part", "wheel", "wheel_hub", "mark"):
            s["at"][2] = s["at"][2].replace("length / 2 +", "length / 2 + diameter * 0.7 +")
    b.rod("gearbox", "diameter", "diameter * 0.66", [0, "diameter / 2", "length / 2 + diameter * 0.35"], ALU, "metal", axis="z").rod("seam", "diameter * 1.01", 0.5, [0, "diameter / 2", "length / 2 + diameter * 0.18"], DARK, "metal", axis="z").rod("seam", "diameter * 1.01", 0.5, [0, "diameter / 2", "length / 2 + diameter * 0.5"], DARK, "metal", axis="z")
    for x, y in ((0.32, 0.18), (-0.32, 0.18), (0, -0.36)):
        b.part("screw", "screw", ["diameter * 0.12", "diameter * 0.12", 1], [f"{x} * diameter", f"{0.5 + y} * diameter", "length / 2 + diameter * 0.68 + 0.4"], DARK, "metal")
    return b


def tt_gear() -> Body:
    b = Body(wheel=(65, 30, 120), width=(26, 8, 60))
    b.joint("angle", "turn", "z", [22, 32.5, 0])
    b.box("gearbox", [47, 22.5, 9.2], [10, 32.5, 4.7], YELLOW, "gloss").box("gearbox", [47, 22.5, 9.2], [10, 32.5, -4.7], YELLOW, "gloss").part("motor", "motor", [20, 20, 28], [-27, 32.5, 0], STEEL, "metal", turn=[0, -90, 0]).rod("cap", 19, 4, [-42.5, 32.5, 0], WHITE, axis="x")
    b.box("strap", [30, 21, 1], [-24, 32.5, 10], "#e8e2c8", "glass").rod("axle", 5.4, 14, [22, 32.5, 15], WHITE, "", "angle", "z").rod("axle_back", 5.4, 6, [22, 32.5, -11], WHITE, "", "angle", "z")
    for x, y in ((28, 41), (28, 24), (-9, 41), (-9, 24)):
        b.part("screw", "screw", [3.6, 3.6, 1], [x, y, 9.6], STEEL, "metal")
    b.rod("tyre", "wheel", "width", [22, 32.5, "18 + width / 2"], BLACK, "rubber", "angle", "z", shape="tube", wall="wheel * 0.1").rod("rim", "wheel * 0.82", "width * 0.8", [22, 32.5, "18 + width / 2"], YELLOW, "gloss", "angle", "z", shape="tube", wall="wheel * 0.06")
    for k in range(24):                                  # the tread
        b.box("tread", ["wheel * 0.02", "wheel * 0.03", "width * 0.96"], [f"22 + wheel * {0.502 * math.cos(math.tau * k / 24):.4f}", f"32.5 + wheel * {0.502 * math.sin(math.tau * k / 24):.4f}", "18 + width / 2"], BLACK, "rubber", "angle", [0, 0, 15 * k])
    for k in range(3):
        b.box("spoke", ["wheel * 0.74", 6, "width * 0.24"], [22, 32.5, "18 + width / 2"], "#d9a81c", "gloss", "angle", [0, 0, 60 * k])
    return b.rod("hub", 15, "width * 0.6", [22, 32.5, "18 + width / 2"], YELLOW, "gloss", "angle", "z").part("hub_screw", "screw", [6, 6, 1.4], [22, 32.5, "18.6 + width * 0.8"], STEEL, "metal", "angle")


def propeller(b: Body, height: Any, long: str, color: str, rides: str = "angle") -> Body:
    return b.part("propeller", "propeller::2", [long, 5, long], [0, height, 0], color, "gloss", rides)


def coreless() -> Body:
    b = Body(diameter=(8.5, 4, 20), length=(20, 8, 50), propeller=(55, 20, 120)).joint("angle", "turn", "y")
    b.part("can", "motor", ["diameter", "diameter", "length"], [0, "length / 2 + 3", 0], ALU, "metal", turn=[-90, 0, 0]).rod("foot", "diameter * 1.3", 3, [0, 1.5, 0], BLACK).rod("shaft", 1, 7, [0, "length + 6", 0], STEEL, "metal", "angle")
    return propeller(b.wires("rb", [0, 1.5, -4], 2, 16, 1), "length + 8.5", "propeller", "#e2582b")


def coin() -> Body:
    b = Body(diameter=(10, 6, 24), height=(3.4, 2, 9)).joint("angle", "turn", "y")
    b.rod("base", "diameter * 1.02", 0.5, [0, 0.25, 0], STEEL, "metal").rod("board", "diameter * 0.9", 0.2, [0, 0.64, 0], "#d9822b", "gloss").rod("magnet", "diameter * 0.86", "height * 0.22", [0, "height * 0.32", 0], DARK, "metal", shape="tube", wall="diameter * 0.17").rod("cover", "diameter", "height - 0.5", [0, "height / 2 + 0.25", 0], GLASS, "glass")
    b.box("weight", ["diameter * 0.72", "height * 0.32", "diameter * 0.32"], [0, "height * 0.68", "diameter * 0.2"], GOLD, "metal", "angle").rod("pin", "diameter * 0.14", "height * 0.9", [0, "height / 2", 0], STEEL, "metal")
    for side in (-1, 1):
        b.part("coil", "coil", ["diameter * 0.27", "diameter * 0.27", "height * 0.26"], [f"{side} * diameter * 0.2", "height * 0.68", "-diameter * 0.16"], COPPER, "metal", "angle", [90, 0, 0])
    return b.wires("rb", [0, 0.6, "-diameter * 0.45"], 1.2, 9, 0.7)


def servo(size: tuple[float, float, float], color: str, horn: str = WHITE, disc: bool = False, metal: bool = False) -> Body:
    x, y, z = size
    b = Body(length=(x, x / 2, x * 2), height=(y, y / 2, y * 2), width=(z, z / 2, z * 2), horn=(x * 0.75, x * 0.3, x * 4))
    turn_x = "length / 2 - width / 2"
    b.joint("angle", "turn", "y", [turn_x, 0, 0])
    b.part("case", "servo", ["length", "height / 0.86", "width"], [0, "height / 1.72", 0], color, "gloss", turn=[0, 180, 0])
    b.rod("spline", "width * 0.44", y * 0.2, [turn_x, f"height + {y * 0.13}", 0], GOLD if metal else WHITE, "metal" if metal else "", "angle")
    top = f"height + {y * 0.3}"
    if disc:
        b.rod("wheel", "horn * 1.6", y * 0.1, [turn_x, top, 0], horn, "gloss", "angle").rod("wheel_hub", "width * 0.62", y * 0.2, [turn_x, top, 0], horn, "gloss", "angle").box("mark", ["horn * 0.4", 0.4, "horn * 0.1"], [f"{turn_x} + horn * 0.52", f"height + {y * 0.35 + 0.1}", 0], RED, "", "angle")
        for k in range(8):
            b.rod("wheel_hole", "horn * 0.09", y * 0.102, [f"{turn_x} + horn * {0.5 * math.cos(math.tau * (k + 0.5) / 8):.4f}", top, f"horn * {0.5 * math.sin(math.tau * (k + 0.5) / 8):.4f}"], BLACK, "", "angle")
    else:
        b.rod("hub", "width * 0.62", y * 0.12, [turn_x, top, 0], horn, "gloss", "angle").box("horn", ["horn", y * 0.07, "width * 0.36"], [f"{turn_x} + horn * 0.45", top, 0], horn, "gloss", "angle")
        b.rod("tip", "width * 0.36", y * 0.07, [f"{turn_x} + horn * 0.95", top, 0], horn, "gloss", "angle")
        for k in range(4):
            b.rod("horn_hole", "width * 0.09", y * 0.072, [f"{turn_x} + horn * {0.46 + 0.16 * k:.2f}", top, 0], BLACK, "", "angle")
    b.part("horn_screw", "screw", ["width * 0.26", "width * 0.26", y * 0.03], [turn_x, f"height + {y * (0.41 if disc else 0.37)}", 0], STEEL, "metal", "angle", [-90, 0, 0])
    for k, c in enumerate(("#7a4a21", "#d0312d", "#e67e22")):
        b.rod("lead", 1.3, x * 0.6, [f"-length / 2 - {x * 0.3}", "height * 0.11", (k - 1) * 1.3], c, "rubber", axis="x")
    return b


def bus_servo() -> Body:
    b = servo((45.2, 35, 24.7), "#24282e", "#8a93a0", True, True)
    return b.box("socket", [8, 6, 5], [-16, "height * 0.2", "-width / 2 - 1"], WHITE).box("socket", [8, 6, 5], [-6, "height * 0.2", "-width / 2 - 1"], WHITE)


def geared_stepper() -> Body:
    b = Body(diameter=(28, 14, 60), height=(19, 8, 50)).joint("angle", "turn", "y", [0, 0, "diameter * 0.285"])
    b.rod("can", "diameter", "height", [0, "height / 2", 0], ALU, "metal").rod("seam", "diameter * 1.008", 0.5, [0, "height * 0.6", 0], DARK, "metal").box("ears", ["diameter * 1.25", 1, 7], [0, "height - 0.52", 0], ALU, "metal").box("socket", [15, "height * 0.85", 6], [0, "height * 0.45", "-diameter / 2"], "#3f8fd0", "gloss")
    for side in (-1, 1):
        b.rod("ear", 7, 1, [f"{side} * diameter * 0.625", "height - 0.52", 0], ALU, "metal").rod("ear_hole", 4.2, 1.1, [f"{side} * diameter * 0.625", "height - 0.52", 0], BLACK).rod("rivet", 2, 0.4, [f"{side} * diameter * 0.36", "height + 0.1", "-diameter * 0.2"], DARK, "metal")
    b.part("label", "print:+y 28BYJ-48|5 V DC", [13, 0.2, 7], [0, "height + 0.1", "-diameter * 0.14"], WHITE)
    b.rod("boss", 9, 1.6, [0, "height + 0.8", "diameter * 0.285"], ALU, "metal").rod("shaft", 5, 9.8, [0, "height + 5.1", "diameter * 0.285"], GOLD, "metal", "angle")
    b.rod("pointer_hub", 9, 2.4, [0, "height + 8", "diameter * 0.285"], RED, "gloss", "angle").box("pointer", [15, 2, 3], [8, "height + 8", "diameter * 0.285"], RED, "gloss", "angle")
    return b.wires("bpyor", [0, 6, "-diameter / 2 - 2"], 2.2, 26)


def stepper() -> Body:
    b = Body(size=(42.3, 20, 110), length=(40, 20, 120), shaft=(5, 3, 14)).joint("angle", "turn", "y")
    b.part("body", "stepper:STEPPER|1.8°/step", ["size", "length", "size"], [0, "length / 2", 0], BLACK, "gloss")
    b.rod("boss", "size * 0.52", 2, [0, "length + 1", 0], ALU, "metal").rod("bearing", "size * 0.3", 0.3, [0, "length + 2.1", 0], DARK, "metal").rod("shaft", "shaft", 22, [0, "length + 12", 0], STEEL, "metal", "angle")
    b.rod("pulley", "shaft * 2.4", 7, [0, "length + 14", 0], GOLD, "metal", "angle").rod("flange", "shaft * 3.2", 1.2, [0, "length + 10", 0], GOLD, "metal", "angle").rod("flange", "shaft * 3.2", 1.2, [0, "length + 18", 0], GOLD, "metal", "angle")
    for k in range(20):
        b.box("tooth", [0.7, 6.8, "shaft * 0.2"], [f"shaft * {1.22 * math.cos(math.tau * k / 20):.4f}", "length + 14", f"shaft * {1.22 * math.sin(math.tau * k / 20):.4f}"], RED if k == 0 else GOLD, "metal", "angle", [0, -18 * k, 0])
    return b.box("socket", [16, 7, 6], [0, "length * 0.12", "-size / 2 - 2"], WHITE).wires("kgbr", [0, "length * 0.12", "-size / 2 - 4"], 2.6, 24)


def outrunner(across: float = 27.5, high: float = 26, prop: float = 110) -> Body:
    b = Body(diameter=(across, across / 2, across * 4), height=(high, high / 2, high * 3), propeller=(prop, prop / 3, prop * 3)).joint("angle", "turn", "y")
    b.rod("foot", "diameter * 0.9", 3, [0, 1.5, 0], DARK, "metal")
    for k in range(2):
        b.box("arm", ["diameter * 1.35", 2, 5], [0, 1, 0], DARK, "metal", "", [0, 45 + 90 * k, 0])
    for k in range(4):
        a = math.tau * (k + 0.5) / 4
        b.rod("arm_hole", 2.6, 2.1, [f"diameter * {0.61 * math.cos(a):.4f}", 1, f"diameter * {0.61 * math.sin(a):.4f}"], "#0d0f12")
    for k in range(12):                                  # the wound teeth, seen below the bell
        a = math.tau * k / 12
        b.part("coil", "coil", ["diameter * 0.16", "height * 0.3", "diameter * 0.2"], [f"diameter * {0.32 * math.cos(a):.4f}", "3 + height * 0.12", f"diameter * {0.32 * math.sin(a):.4f}"], COPPER, "metal", "", [0, 90 - 30 * k, 0])
    b.rod("bell", "diameter", "height * 0.52", [0, "height * 0.565", 0], "#24282e", "metal", "angle", shape="tube", wall="diameter * 0.06").rod("ring", "diameter * 1.012", "height * 0.05", [0, "height * 0.4", 0], GOLD, "metal", "angle", shape="tube", wall="diameter * 0.05").rod("stator", "diameter * 0.74", "height * 0.4", [0, "height * 0.5", 0], "#5d646d", "metal")
    b.rod("crown", "diameter * 0.52", "height * 0.1", [0, "height * 0.93", 0], STEEL, "metal", "angle")
    for k in range(6):                                   # it is open between the spokes
        a = math.tau * k / 6
        b.box("spoke", ["diameter * 0.26", "height * 0.09", "diameter * 0.1"], [f"diameter * {0.35 * math.cos(a):.4f}", "height * 0.87", f"diameter * {0.35 * math.sin(a):.4f}"], STEEL, "metal", "angle", [0, -60 * k, -16])
    b.rod("shaft", 5, 12, [0, "height + 4", 0], STEEL, "metal", "angle").rod("nut", 9, 5, [0, "height + 10", 0], RED, "metal", "angle", shape="cone", top=3)
    return propeller(b.wires("rky", [0, 3, "-diameter * 0.45"], 3, 22, 2), "height + 4.5", "propeller", "#e8872b")


def gimbal() -> Body:
    b = Body(diameter=(34.5, 15, 120), height=(15, 6, 50)).joint("angle", "turn", "y")
    b.rod("foot", "diameter * 0.92", "height * 0.25", [0, "height * 0.125", 0], DARK, "metal").rod("winding", "diameter * 0.84", "height * 0.1", [0, "height * 0.28", 0], COPPER, "metal").rod("bell", "diameter", "height * 0.62", [0, "height * 0.63", 0], "#2b2f36", "metal", "angle").rod("plate", "diameter * 0.8", "height * 0.1", [0, "height * 0.98", 0], ALU, "metal", "angle")
    b.rod("ring", "diameter * 1.008", "height * 0.05", [0, "height * 0.45", 0], ALU, "metal", "angle").rod("bore", "diameter * 0.2", 0.3, [0, "height * 1.035", 0], BLACK, "", "angle")
    for x, z in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        b.part("screw", "screw", ["diameter * 0.09", "diameter * 0.09", 0.8], [f"{x} * diameter * 0.28", "height * 1.03 + 0.4", f"{z} * diameter * 0.28"], DARK, "metal", "angle", [-90, 0, 0])
    b.box("mark", ["diameter * 0.12", 0.4, "diameter * 0.04"], ["diameter * 0.18", "height * 1.03 + 0.2", "diameter * 0.18"], RED, "", "angle")
    return b.wires("ykr", [0, 2, "-diameter * 0.45"], 2, 20, 1.2)


def linear_actuator() -> Body:
    b = Body(stroke=(100, 20, 600), tube=(24, 12, 60)).joint("position", "slide", "x", low=0, high="stroke")
    y = "tube * 0.75 + 34"
    b.rod("tube", "tube", "stroke + 45", ["-(stroke + 45) / 2", y, 0], ALU, "metal", axis="x").part("motor", "motor:12 V DC", [32, 32, 62], [-14, 17, 0], DARK, "metal", turn=[0, -90, 0]).box("gearbox", [24, "tube + 40", "tube * 1.5"], ["-stroke - 57", "tube / 2 + 22", 0], BLACK, "gloss").box("gear_cover", [6, "tube + 36", "tube * 1.4"], ["-stroke - 42.5", "tube / 2 + 22", 0], DARK, "gloss").rod("motor_neck", 28, "stroke - 4", ["-stroke / 2 - 44", 17, 0], DARK, "metal", axis="x")
    b.rod("seal", "tube * 1.08", 6, [-2, y, 0], BLACK, "rubber", axis="x").rod("rod", "tube * 0.6", "stroke + 20", ["-(stroke + 20) / 2 + 12", y, 0], STEEL, "metal", "position", "x")
    for dy in (-0.42, 0.42):
        for z in (-0.52, 0.52):
            b.part("screw", "screw", [4.4, 4.4, 1.4], ["-stroke - 69.4", f"tube / 2 + 22 + {dy} * (tube + 40)", f"{z} * tube"], STEEL, "metal", turn=[0, -90, 0])
    b.part("label", "print:+z LINEAR ACTUATOR|12 V DC", ["stroke * 0.55", "tube * 0.34", 0.4], ["-stroke / 2 - 10", y, "tube / 2"], WHITE)
    b.rod("eye", "tube * 0.7", 10, [16, y, 0], STEEL, "metal", "position", "z", shape="tube", wall="tube * 0.19")
    return b.rod("rear_eye", "tube * 0.7", 10, ["-stroke - 74", y, 0], STEEL, "metal", axis="z", shape="tube", wall="tube * 0.19").wires("rk", ["-stroke - 57", 8, "-tube * 0.75"], 4, 24, 2)


def solenoid() -> Body:
    b = Body(length=(30, 15, 80), size=(16, 8, 50), stroke=(10, 2, 40)).joint("position", "slide", "z", low=0, high="stroke", reverse=True)
    mid = "size * 0.6"
    b.part("coil", "coil", ["size * 0.92", "size * 0.92", "length * 0.84"], [0, mid, 0], COPPER, "metal").box("bracket", ["size * 1.1", "size * 0.1", "length"], [0, "size * 0.05", 0], STEEL, "metal")
    for end in (-1, 1):
        b.box("cheek", ["size * 1.1", "size * 1.05", "length * 0.06"], [0, "size * 0.625", f"{end} * length * 0.47"], STEEL, "metal").rod("flange", "size * 0.98", "length * 0.03", [0, mid, f"{end} * length * 0.425"], WHITE, "gloss", axis="z")
    b.rod("plunger", "size * 0.5", "length", [0, mid, "stroke + 4"], STEEL, "metal", "position", "z").rod("head", "size * 0.7", 3, [0, mid, "length / 2 + stroke + 5"], STEEL, "metal", "position", "z")
    b.rod("spring", "size * 0.66", 1, [0, mid, "length / 2 + 2.5"], DARK, "metal", axis="z", shape="tube", wall=1).rod("spring", "size * 0.66", 1, [0, mid, "length / 2 + 5"], DARK, "metal", axis="z", shape="tube", wall=1)
    return b.wires("rk", [0, 12, "-length / 2"], 3, 20)


def pump() -> Body:
    b = Body(diameter=(48, 20, 200), length=(46, 20, 200), hose=(12, 5, 60)).joint("angle", "turn", "z", [0, "diameter / 2 + 3", 0])
    mid = "diameter / 2 + 3"
    b.part("motor", "motor:PUMP 12 V", ["diameter * 0.82", "diameter * 0.82", "length"], [0, mid, "-length / 2 - 8.2"], "#4a5058", "metal").rod("volute", "diameter", 15, [0, mid, 0], "#4d555f", "gloss", axis="z", shape="tube", wall="diameter * 0.07").rod("back", "diameter * 0.98", 2, [0, mid, -6.4], "#4d555f", axis="z")
    b.rod("window", "diameter * 0.96", 1.2, [0, mid, 6.4], GLASS, "glass", axis="z").rod("inlet", "hose", 20, [0, mid, 17], DARK, "gloss", axis="z", shape="tube", wall=2).rod("outlet", "hose", 24, ["diameter * 0.38", "diameter + 10", 0], DARK, "gloss", shape="tube", wall=2)
    for k in range(6):
        a = math.tau * k / 6
        b.part("screw", "screw", [4, 4, 1.4], [f"diameter * {0.465 * math.cos(a):.4f}", f"{mid} + diameter * {0.465 * math.sin(a):.4f}", 8], STEEL, "metal")
        b.box("impeller", ["diameter * 0.32", 1.6, 8], [f"diameter * {0.24 * math.cos(a):.4f}", f"{mid} + diameter * {0.24 * math.sin(a):.4f}", 0], "#3fa7d6", "gloss", "angle", [0, 0, 60 * k - 24])
    for at in (12, 17, 22):
        b.rod("barb", "hose * 1.16", 2, [0, mid, at], DARK, "gloss", axis="z", shape="tube", wall="hose * 0.16")
    b.rod("hub", "diameter * 0.22", 9, [0, mid, 0], WHITE, "gloss", "angle", "z")
    return b.box("foot", ["diameter * 0.8", 3, "length * 0.8"], [0, 1.5, "-length / 2 - 8"], DARK).box("neck", ["diameter * 0.4", "diameter * 0.2", "length * 0.7"], [0, "diameter * 0.12 + 2", "-length / 2 - 8"], DARK).wires("rk", [0, 10, "-length - 8"], 4, 24, 2)


def valve(body: str, finish: str) -> Body:
    b = Body(length=(66, 30, 200), pipe=(21, 10, 80), coil=(30, 15, 80), lift=(5, 1, 20))
    b.joint("opening", "slide", "y").joint("stem", "slide", "y", drive="opening * lift / 1000")              # the pin goes from 0 to 1
    b.rod("pipe", "pipe", "length", [0, "pipe * 0.62", 0], body, finish, axis="x", shape="tube", wall=3)
    for side in (-1, 1):
        b.rod("nut", "pipe * 1.22", "length * 0.14", [f"{side} * length * 0.3", "pipe * 0.62", 0], body, finish, axis="x", shape="prism", sides=6)
        for k in range(3):                               # its thread
            b.rod("thread", "pipe * 1.06", 1, [f"{side} * (length * 0.48 - {2.4 * k})", "pipe * 0.62", 0], body, finish, axis="x", shape="tube", wall="pipe * 0.05")
    b.box("body", ["length * 0.42", "pipe * 1.2", "pipe * 1.5"], [0, "pipe * 0.66", 0], body, finish).box("cover", ["length * 0.46", "pipe * 0.14", "pipe * 1.64"], [0, "pipe * 1.26", 0], body, finish)
    b.part("coil", "print:+z SOLENOID|VALVE", ["coil", "coil", "coil"], [0, "pipe * 1.35 + coil / 2", 0], BLACK, "gloss")
    for side in (-1, 1):
        b.box("yoke", ["coil * 0.06", "coil * 1.02", "coil * 0.56"], [f"{side} * coil * 0.53", "pipe * 1.35 + coil / 2", 0], STEEL, "metal")
        for z in (-1, 1):
            b.part("screw", "screw", [4.4, 4.4, 1.6], [f"{side} * length * 0.19", "pipe * 1.33 + 0.8", f"{z} * pipe * 0.66"], STEEL, "metal", turn=[-90, 0, 0]) if z > 0 else None
    b.box("yoke_top", ["coil * 1.12", "coil * 0.06", "coil * 0.56"], [0, "pipe * 1.35 + coil * 1.04", 0], STEEL, "metal")
    b.rod("sleeve", "coil * 0.46", 14, [0, "pipe * 1.35 + coil * 1.07 + 7", 0], GLASS, "glass").rod("stem", "coil * 0.3", 8, [0, "pipe * 1.35 + coil * 1.07 + 4.3", 0], RED, "gloss", "stem")
    for side in (-1, 1):
        b.box("tab", [6, 1, 12], [f"{side} * 7", "pipe * 1.35 + coil * 0.7", "-coil / 2 - 5"], STEEL, "metal")
    return b


def finned(across: float, long: float, color: str, capacitor: bool = False) -> Body:
    b = Body(diameter=(across, across / 2, across * 3), length=(long, long / 2, long * 3), shaft=(across * 0.15, 5, across * 0.5))
    mid = "diameter * 0.62"
    b.joint("angle", "turn", "z", [0, mid, 0])
    b.rod("frame", "diameter * 0.86", "length", [0, mid, 0], color, "gloss", axis="z")
    for k in range(15):
        b.box("fin", ["diameter * 0.98", "diameter * 0.016", "length * 0.88"], [0, mid, 0], color, "gloss", "", [0, 0, 12 * k])
    b.rod("front", "diameter", "length * 0.07", [0, mid, "length * 0.52"], color, "gloss", axis="z").part("cowl", "cowl", ["diameter", "diameter", "length * 0.22"], [0, mid, "-length * 0.57"], DARK, "gloss")
    b.rod("shield", "diameter * 0.72", "length * 0.03", [0, mid, "length * 0.57"], color, "gloss", axis="z").rod("boss", "diameter * 0.3", "length * 0.06", [0, mid, "length * 0.61"], color, "gloss", axis="z").rod("shaft", "shaft", "length * 0.24", [0, mid, "length * 0.72"], STEEL, "metal", "angle", "z").box("key", ["shaft * 0.3", "shaft * 0.3", "length * 0.15"], [0, "diameter * 0.62 + shaft * 0.46", "length * 0.75"], GOLD, "metal", "angle")
    for k in range(4):
        a = math.tau * (k + 0.5) / 4
        b.rod("bolt", "diameter * 0.055", "length * 0.03", [f"diameter * {0.43 * math.cos(a):.4f}", f"{mid} + diameter * {0.43 * math.sin(a):.4f}", "length * 0.565"], STEEL, "metal", axis="z", shape="prism", sides=6)
    for side in (-1, 1):
        b.box("foot", ["diameter * 0.24", "diameter * 0.05", "length * 0.76"], [f"{side} * diameter * 0.4", "diameter * 0.025", 0], color, "gloss").box("leg", ["diameter * 0.1", "diameter * 0.24", "length * 0.66"], [f"{side} * diameter * 0.36", "diameter * 0.16", 0], color, "gloss")
        for z in (-0.3, 0.3):
            b.rod("foot_bolt", "diameter * 0.07", "diameter * 0.04", [f"{side} * diameter * 0.46", "diameter * 0.068", f"{z} * length"], STEEL, "metal", shape="prism", sides=6)
    b.box("terminals", ["diameter * 0.5", "diameter * 0.2", "length * 0.4"], [0, "diameter * 1.14", "length * 0.12"], DARK, "gloss").box("lid", ["diameter * 0.53", "diameter * 0.05", "length * 0.42"], [0, "diameter * 1.265", "length * 0.12"], DARK, "gloss").rod("gland", "diameter * 0.12", "diameter * 0.1", ["-diameter * 0.29", "diameter * 1.14", "length * 0.06"], BLACK, "gloss", axis="x", shape="prism", sides=6)
    b.part("plate", f"print:+z {'1~' if capacitor else '3~'} MOTOR|IP55  50 Hz", ["length * 0.34", "diameter * 0.2", 1.4], ["diameter * 0.492", mid, "length * 0.1"], ALU, "metal", turn=[0, 90, 0])
    return b.rod("capacitor", "diameter * 0.26", "length * 0.55", ["diameter * 0.44", "diameter * 1.1", "-length * 0.1"], WHITE, "gloss", axis="z").rod("capacitor_cap", "diameter * 0.27", "length * 0.05", ["diameter * 0.44", "diameter * 1.1", "length * 0.19"], DARK, "gloss", axis="z") if capacitor else b


def servo_motor() -> Body:
    b = Body(size=(60, 30, 200), length=(100, 50, 300), shaft=(14, 6, 40))
    mid = "size / 2"
    b.joint("angle", "turn", "z", [0, mid, 0])
    b.box("flange", ["size", "size", "size * 0.12"], [0, mid, "length / 2"], ALU, "metal").box("frame", ["size * 0.95", "size * 0.95", "length * 0.66"], [0, mid, "length * 0.11"], BLACK, "gloss").box("frame_end", ["size * 0.98", "size * 0.98", "length * 0.05"], [0, mid, "-length * 0.235"], ALU, "metal").box("encoder", ["size * 0.9", "size * 0.9", "length * 0.22"], [0, mid, "-length * 0.37"], DARK, "gloss")
    for x in (-1, 1):
        for y in (-1, 1):
            b.part("screw", "screw", ["size * 0.1", "size * 0.1", 2], [f"{x} * size * 0.42", f"size * {0.5 + 0.42 * y:.2f}", "length / 2 + size * 0.06 + 1"], DARK, "metal")
    b.part("plate", "print:+z SERVO|400 W", ["length * 0.44", "size * 0.42", 0.6], ["size * 0.477", mid, "length * 0.11"], ALU, "metal", turn=[0, 90, 0])
    b.rod("boss", "size * 0.83", 3, [0, mid, "length / 2 + size * 0.06 + 1.5"], ALU, "metal", axis="z").rod("seal", "size * 0.4", 0.6, [0, mid, "length / 2 + size * 0.06 + 3.2"], BLACK, "rubber", axis="z").rod("shaft", "shaft", 29, [0, mid, "length / 2 + size * 0.06 + 15.5"], STEEL, "metal", "angle", "z").box("key", ["shaft * 0.32", "shaft * 0.3", 20], [0, "size / 2 + shaft * 0.45", "length / 2 + size * 0.06 + 18"], GOLD, "metal", "angle")
    for z, across in ((0.05, 16), (-0.36, 20)):
        b.box("connector", [across, 14, across], [0, "size + 5", f"{z} * length"], BLACK, "gloss").rod("cable", across * 0.45, 40, [0, "size + 5", f"{z} * length - {across / 2 + 18}"], "#e67e22" if z > 0 else "#2f9e4f", "rubber", axis="z").rod("gland", across * 0.6, 6, [0, "size + 5", f"{z} * length - {across / 2 + 2}"], STEEL, "metal", axis="z", shape="prism", sides=6)
    return b


def brake() -> Body:
    b = Body(diameter=(120, 40, 400))
    mid = "diameter * 0.6"
    for z in (-3.4, 3.4):                                # a ventilated disc: two plates, ribs between
        b.rod("disc", "diameter", 2.4, [0, mid, z], STEEL, "metal", axis="z", shape="tube", wall="diameter * 0.24")
    for k in range(24):
        a = math.tau * k / 24
        b.box("rib", ["diameter * 0.2", 1.6, 4.4], [f"diameter * {0.385 * math.cos(a):.4f}", f"{mid} + diameter * {0.385 * math.sin(a):.4f}", 0], DARK, "metal", "", [0, 0, 15 * k])
        r = 0.34 + 0.055 * (k % 3)
        b.rod("bore", "diameter * 0.028", 0.3, [f"diameter * {r * math.cos(a):.4f}", f"{mid} + diameter * {r * math.sin(a):.4f}", 4.6], "#0d0f12", axis="z")
    b.rod("hat", "diameter * 0.54", 11, [0, mid, 4], DARK, "metal", axis="z").rod("hub", "diameter * 0.26", 16, [0, mid, 6], STEEL, "metal", axis="z").rod("shaft", "diameter * 0.12", 60, [0, mid, 8], STEEL, "metal", axis="z")
    for k in range(5):
        a = math.tau * k / 5
        b.rod("bolt", "diameter * 0.055", 4, [f"diameter * {0.2 * math.cos(a):.4f}", f"{mid} + diameter * {0.2 * math.sin(a):.4f}", 11], ALU, "metal", axis="z", shape="prism", sides=6)
    for z in (-1, 1):                                    # the caliper holds the disc from both sides
        b.box("caliper", ["diameter * 0.22", "diameter * 0.42", 11], ["diameter * 0.42", mid, z * 13], RED, "gloss").box("pad", ["diameter * 0.16", "diameter * 0.3", 2.4], ["diameter * 0.39", mid, z * 6.2], BLACK)
        for y in (-0.1, 0.1):
            b.rod("piston", "diameter * 0.11", 3, ["diameter * 0.42", f"diameter * {0.6 + y}", z * 19.4], DARK, "metal", axis="z")
    return b.box("bridge", ["diameter * 0.07", "diameter * 0.3", 16], ["diameter * 0.545", mid, 0], RED, "gloss").box("stand", ["diameter * 0.14", "diameter * 0.42", 9], ["diameter * 0.46", "diameter * 0.2", -14], DARK, "gloss").box("foot", ["diameter * 1.05", 8, 60], ["diameter * 0.04", 4, 0], DARK, "gloss").rod("hose", 6, 40, ["diameter * 0.44", "diameter * 0.87", -14], BLACK, "rubber")


def tank() -> Body:
    b = Body(width=(200, 60, 800), height=(300, 60, 1200)).joint("level", "slide", "y", low=0, high="height")
    for x, z, w, d in ((0, 1, "width", 3), (0, -1, "width", 3), (1, 0, 3, "width"), (-1, 0, 3, "width")):
        b.box("wall", [w, "height", d], [f"{x} * width / 2", "height / 2 + 4", f"{z} * width / 2"], GLASS, "glass")
    for x in (-1, 1):
        for z in (-1, 1):
            b.box("post", [7, "height + 4", 7], [f"{x} * width / 2", "height / 2 + 4", f"{z} * width / 2"], ALU, "metal")
        b.box("rim", ["width", 6, 6], [0, "height + 4", f"{x} * width / 2"], ALU, "metal").box("rim", [6, 6, "width"], [f"{x} * width / 2", "height + 4", 0], ALU, "metal")
    for k in range(1, 10):
        b.box("scale", ["width * 0.12" if k % 5 == 0 else "width * 0.06", 1.6, 0.6], ["-width * 0.4", f"4 + height * {k / 10}", "width / 2 + 1.9"], DARK)
    b.box("floor", ["width + 12", 4, "width + 12"], [0, 2, 0], DARK).box("surface", ["width - 6", 3, "width - 6"], [0, 5.6, 0], "#3fa7d6", "glass", "level").ball("float", "width * 0.18", ["width * 0.2", 12, "width * 0.1"], RED, "gloss", "level")
    return b.rod("pipe", "width * 0.1", "width * 0.3", ["width * 0.65", 18, 0], STEEL, "metal", axis="x", shape="tube", wall=3).rod("pipe_flange", "width * 0.17", 6, ["width * 0.8", 18, 0], STEEL, "metal", axis="x", shape="tube", wall="width * 0.04").rod("pipe_nut", "width * 0.15", 8, ["width * 0.53", 18, 0], STEEL, "metal", axis="x", shape="prism", sides=6)


# -- electronics -----------------------------------------------------------------------------------------------------------------------
def pcb(w: float, d: float, color: str, thick: float = 1.6, name: str = "", holes: int = 0) -> Body:
    b = Body(width=(w, w / 2, w * 2), depth=(d, d / 2, d * 2))
    return b.part("board", f"pcb:{name}:{holes}", ["width", thick, "depth"], [0, 5 + thick / 2, 0], color, "gloss")


def chip(b: Body, w: float, d: float, at: tuple[float, float], legs: int = 8, high: float = 1.6, name: str = "chip", mark: str = "") -> Body:
    """A chip with ``legs`` on two sides; below nothing: all are below."""
    if not legs:
        return b.part(name, f"print:+y {mark}", [w, high, d], [at[0], 6.6 + high / 2, at[1]], BLACK)
    return b.part(name, f"ic:{mark}:{legs}", [w, high, d + 2.4], [at[0], 6.6 + high / 2, at[1]], BLACK)


def pins(b: Body, count: int, z: float, x: float = 0, step: float = 2.54) -> Body:
    return b.part("header", f"header::{count}", [count * step, 8.6, 2.5], [x, 3, z], BLACK)


def package(w: float, d: float, high: float, balls: int = 0, sides: int = 0, legs: int = 0) -> Body:
    """A chip alone, as the many are that nobody measured: ``legs`` on each of two or four ``sides``, or a field of ``balls`` below."""
    b = Body(width=(w, w / 3, w * 3), depth=(d, d / 3, d * 3), height=(high, high / 3, high * 3))
    if not balls:
        return b.part("case", f"{'qfp' if sides == 4 else 'ic'}::{legs}", ["width * 1.2" if sides == 4 else "width", "height", "depth * 1.2"], [0, "height / 2", 0], BLACK)
    low = 0.4
    b.box("substrate", ["width", "height * 0.35", "depth"], [0, f"{low} + height * 0.175", 0], "#2c5f46", "gloss").box("case", ["width * 0.86", "height * 0.65", "depth * 0.86"], [0, f"{low} + height * 0.675", 0], BLACK)
    for i in range(balls):                               # the two outer rows: all that can be seen of them
        for x, z in ((i / (balls - 1) - 0.5, 0.5), (i / (balls - 1) - 0.5, -0.5), (0.5, i / (balls - 1) - 0.5), (-0.5, i / (balls - 1) - 0.5)):
            b.ball("ball", w * 0.5 / balls, [f"width * {x * 0.9}", low * 0.6, f"depth * {z * 0.9}"], STEEL, "metal")
    return b.rod("dot", "width * 0.07", 0.06, ["-width * 0.34", f"{low} + height + 0.03", "depth * 0.34"], "#8a93a0")


def breakout() -> Body:
    """A sensor on a small board with one row of pins."""
    b = pcb(18, 15, "#3d2a78", name="SENSOR").box("chip", [3.4, 1, 3.4], [0, 7.1, -1.5], "#3a3f46", "metal").rod("dot", 0.5, 0.1, [-1.1, 7.62, -0.5], "#8a93a0")
    for x in (-6.4, 6.4):
        b.rod("hole", 3.4, 1.7, [x, 5.8, -4.6], GOLD, "metal", shape="tube", wall=0.6).rod("bore", 2.2, 1.66, [x, 5.8, -4.6], "#0d0f12")
    for x, z, c in ((-4.4, 1.8, "#c9a26a"), (4.4, 1.8, "#c9a26a"), (-4.4, -0.4, BLACK), (4.4, -0.4, BLACK), (4.4, -2.4, "#c9a26a")):
        b.part("smd", "smd", [1.6, 0.8, 0.9], [x, 7, z], c)
    return pins(b, 6, 5.8).part("regulator", "ic::3", [2.6, 1.1, 2.6], [-4.2, 7.15, -3], BLACK)


def screws(b: Body, count: int, at: tuple[float, float], color: str = "#2f6fdf", turned: bool = False) -> Body:
    """Terminals in a row; the wires come in from the edge of the board that is near."""
    side = at[0] if turned else at[1]
    turn = (90 if side >= 0 else -90) if turned else (0 if side >= 0 else 180)
    return b.part("terminal", f"terminal::{count}", [count * 5.08, 10, 8], [at[0], 11.6, at[1]], color, "gloss", turn=[0, turn, 0])


def heatsink(b: Body, w: float, d: float, h: float, at: tuple[float, float], color: str = BLACK, y: float = 6.6, fins: int = 6, under: bool = False) -> Body:
    return b.part("heatsink", f"fins::{fins}", [w, h, d], [at[0], y + h / 2, at[1]], color, "metal", turn=[180 if under else 0, 0, 0])


def can_up(b: Body, d: float, h: float, at: tuple[float, float], color: str = "#23314f") -> Body:
    return b.part("capacitor", f"electrolytic:{'470 µF|35 V' if d > 7 else '100 µF'}", [d, h, d], [at[0], 6.6 + h / 2, at[1]], color, "gloss")


def to220(label: str) -> Body:
    b = Body(size=(10, 5, 30))
    return b.part("transistor", f"to220:{label}", ["size", "size * 2.86", "size * 0.45"], [0, "size * 1.43", 0], BLACK)


def sot23() -> Body:
    b = Body(size=(2.9, 1.5, 9))
    b.box("case", ["size", "size * 0.38", "size * 0.45"], [0, "size * 0.24", 0], BLACK).box("line", ["size * 0.5", 0.02, "size * 0.1"], [0, "size * 0.435", 0], WHITE)
    for x, z in ((-0.33, 1), (0.33, 1), (0, -1)):
        b.box("leg", ["size * 0.15", "size * 0.06", "size * 0.28"], [f"{x} * size", "size * 0.03", f"{z} * size * 0.33"], STEEL, "metal")
    return b


def l298n() -> Body:
    b = pcb(43, 43, RED, holes=4)
    b.box("chip", [20, 16, 4.5], [0, 16.4, -6], BLACK).part("chip_mark", "print:+z L298N", [14, 6, 0.2], [0, 18, -3.7], BLACK).box("chip_tab", [20, 5, 1.6], [0, 26.6, -7.6], STEEL, "metal")
    for k in range(15):
        b.box("chip_leg", [0.8, 3.4, 0.6], [(k - 7) * 1.27, 7.6, -4.6 if k % 2 else -6.4], STEEL, "metal")
    b.part("heatsink", "fins::7", [24, 13, 25], [0, 19.2, -14.9], BLACK, "metal", turn=[-90, 0, 0])
    b = screws(screws(screws(can_up(can_up(b, 8, 12, (-13, 5)), 8, 12, (13, 5)), 3, (-6, 17.3)), 2, (-17.3, -6), turned=True), 2, (17.3, -6), turned=True)
    for k in range(8):
        b.part("diode", "smd", [2.6, 1.8, 1.6], [-7 + 4.6 * (k % 4), 7.5, 3 + 4 * (k // 4)], BLACK)
    return pins(b, 6, 19.4, 12, 2.54).part("led", "smd", [1.6, 0.8, 0.9], [17, 7, 14], "#e2322b")


def small_module(w: float, d: float, color: str, case: tuple[float, float] = (6, 6), rows: int = 8, more: Callable[[Body], Any] | None = None, mark: str = "") -> Body:
    b = pins(pins(chip(pcb(max(w, rows * 2.54 + 0.3), d, color), *case, (0, 0), 7, mark=mark), rows, d / 2 - 1.6), rows, -d / 2 + 1.6)
    for k in range(3):
        for side in (-1, 1):
            b.part("smd", "smd", [1.6, 0.8, 0.9], [side * w * 0.36, 7, (k - 1) * d * 0.15], ("#c9a26a", BLACK, "#8a6b4a")[k])
    if more:
        more(b)
    return b


def stepstick(color: str) -> Body:
    def more(b: Body) -> None:
        heatsink(b, 8.5, 8.5, 6, (-1, 0), ALU, 8.2, 5)
        b.rod("trimmer", 3, 1.4, [5.1, 7.5, 3.2], STEEL, "metal").box("slot", [2.4, 0.2, 0.5], [5.1, 8.2, 3.2], BLACK)
    return small_module(20.3, 15.2, color, (5, 5), 8, more)


def bts7960() -> Body:
    b = heatsink(pcb(50, 43, "#1b4b8a", holes=4), 48, 41, 18, (0, 0), ALU, -13.05, 9, under=True)
    for side in (-1, 1):
        b.box("bridge", [10, 4, 9], [side * 11, 8.6, 2], BLACK).part("bridge_mark", "print:+y BTS7960", [9, 0.1, 5], [side * 11, 10.65, 2], BLACK).box("bridge_tab", [10, 1, 4], [side * 11, 7.12, -4.4], STEEL, "metal")
        for k in range(7):
            b.box("bridge_leg", [0.7, 0.5, 4], [side * 11 + (k - 3) * 1.27, 6.9, 7.6], STEEL, "metal")
    return pins(screws(chip(can_up(b, 10, 13, (0, -12)), 10, 5, (-15, -11), 10, mark="HC244"), 4, (0, 17.3), GREEN), 8, -19)


def uln2003() -> Body:
    b = chip(pcb(35, 32, "#1c6b3c", holes=4), 19.5, 6.5, (0, 0), high=3.6, mark="ULN2003")
    for k in range(4):
        b.part("led", "led", [3.4, 5.4, 3.4], [-12 + k * 5, 9.3, 11], "#e2322b", "gloss").part("resistor", "smd", [2, 0.8, 1.2], [-12 + k * 5, 7, 7], BLACK)
    b.box("socket", [14, 1.4, 6], [2, 7.3, -11], WHITE).box("socket_wall", [14, 7, 1], [2, 10.1, -13.5], WHITE).box("socket_wall", [14, 7, 1], [2, 10.1, -8.5], WHITE)
    for side in (-1, 1):
        b.box("socket_end", [1, 7, 4.2], [2 + side * 6.5, 10.1, -11], WHITE)
    for k in range(5):
        b.box("socket_pin", [0.6, 5, 0.6], [2 + (k - 2) * 2.5, 10, -11], GOLD, "metal")
    return pins(b, 4, 13.6, 11)


def esc() -> Body:
    b = Body(length=(45, 20, 120), width=(24, 10, 60), height=(8, 4, 30))
    b.box("sleeve", ["length", "height", "width"], [0, "height / 2 + 3", 0], YELLOW, "gloss").part("label", "print:+y ESC 30 A|2-4S LiPo", ["length * 0.66", 0.2, "width * 0.7"], [0, "height + 3.1", 0], BLACK, "gloss")
    for k, c in enumerate((BLACK, "#2f6fdf", RED)):
        b.rod("motor_lead", 3, 28, ["length / 2 + 13", "height / 2 + 3", (k - 1) * 7], c, "rubber", axis="x").rod("bullet", 3.6, 9, ["length / 2 + 30", "height / 2 + 3", (k - 1) * 7], GOLD, "metal", axis="x").rod("bullet_collar", 4.4, 2, ["length / 2 + 27", "height / 2 + 3", (k - 1) * 7], GOLD, "metal", axis="x")
    for k, c in enumerate((BLACK, RED)):
        b.rod("battery_lead", 3.6, 32, ["-length / 2 - 15", "height / 2 + 3", (k - 0.5) * 9], c, "rubber", axis="x").rod("contact", 5, 1, ["-length / 2 - 46.2", "height / 2 + 3", (k - 0.5) * 7.4], GOLD, "metal", axis="x", shape="tube", wall=1)
    for k, c in enumerate(("#7a4a21", "#d0312d", "#e67e22")):
        b.rod("signal", 1.2, 34, ["-length / 2 - 16", "height / 2 + 6", (k - 1) * 1.3], c, "rubber", axis="x")
    return b.box("plug", [16, 8, 17], ["-length / 2 - 38", "height / 2 + 3", 0], YELLOW).box("signal_plug", [12, 2.6, 7.6], ["-length / 2 - 38", "height / 2 + 9", 0], BLACK)


def simplefoc() -> Body:
    b = pcb(68, 53, "#22262c", holes=4).part("chip", "qfp:FOC:12", [11, 1.6, 11], [-8, 7.4, 0], BLACK)
    for k in range(6):
        b.part("mosfet", "ic::4", [5, 1.6, 7.2], [8 + 8 * (k % 3), 7.4, 9 - 9 * (k // 3)], BLACK)
    for k in range(3):
        b.box("shunt", [6, 0.9, 3], [8 + 8 * k, 7.05, -6.5], DARK).part("smd", "smd", [1.6, 0.8, 0.9], [-20, 7, -6 + 4 * k], "#c9a26a")
    return pins(pins(screws(screws(can_up(b, 8, 9, (24, -14)), 3, (0, 22.4), GREEN), 2, (-24, 22.4), GREEN), 18, -24.4, 4), 6, 24.4, 24)


def relay() -> Body:
    b = pcb(50, 26, "#1b4b8a", holes=4).box("relay", [19, 15.5, 15.5], [2, 14.4, 0], "#2f7fdb", "gloss").part("relay_label", "print:+y RELAY|10 A 250 V~", [16, 0.1, 11], [2, 22.2, 0], "#2f7fdb", "gloss")
    b.part("led", "led", [3.2, 5, 3.2], [-15, 9.1, 8], "#e2322b", "gloss").part("led", "led", [3.2, 5, 3.2], [-10.5, 9.1, 8], "#39d353", "gloss").part("transistor", "ic::3", [3, 1.2, 3.4], [-13, 7.2, -4], BLACK).part("diode", "smd", [3, 1.6, 1.6], [-13, 7.4, 1.4], BLACK).part("smd", "smd", [1.8, 0.8, 1], [-13, 7, 4], "#c9a26a")
    return screws(b, 3, (20.6, 0), turned=True).part("header", "header::3", [7.62, 8.6, 2.5], [-22.8, 3, 0], BLACK, turn=[0, 90, 0])


def rail_device(w: float, h: float, d: float, color: str, accents: str) -> Body:
    """What sits on the rail of a cabinet: a low body with terminals above and below, a front that stands out."""
    b = Body(width=(w, w / 2, w * 3), height=(h, h / 2, h * 2), depth=(d, d / 2, d * 2))
    for y in (-17.5, 17.5):
        b.box("rail_edge", ["width * 1.5", 5, 1], [0, f"height / 2 + {y - (1 if y > 0 else -1) * 2.5}", "-depth / 2 - 0.6"], ALU, "metal")
    b.box("rail", ["width * 1.5", 27, 1], [0, "height / 2", "-depth / 2 - 7"], ALU, "metal")
    b.box("case", ["width", "height", "depth * 0.62"], [0, "height / 2", "-depth * 0.19"], color, "gloss").box("middle", ["width", "height * 0.62", "depth * 0.38 + 4"], [0, "height / 2", "depth * 0.31 + 1.9"], color, "gloss").box("front", ["width * 0.92", "height * 0.46", 6], [0, "height / 2", "depth / 2 + 6.6"], color, "gloss")
    for y in (0.095, 0.905):
        for k in range(3):
            x = f"{k - 1} * width * 0.31"
            b.box("chamber", ["width * 0.25", "height * 0.15", 1], [x, f"{y} * height", "depth * 0.12 + 0.2"], "#15181c").part("screw", "screw", ["width * 0.17", "width * 0.17", 2], [x, f"{y} * height", "depth * 0.12 + 1.4"], STEEL, "metal")
            b.part("number", f"print:+z {(k * 2 + 1) if y > 0.5 else (k * 2 + 2)}", ["width * 0.12", "height * 0.055", 0.2], [x, f"height * {0.775 if y > 0.5 else 0.225}", "depth / 2 + 4"], color)
        for k in (-1, 1):
            b.box("wall", ["width * 0.035", "height * 0.19", "depth * 0.2"], [f"{k} * width * 0.155", f"{y} * height", "depth * 0.18"], color, "gloss")
    for side in (-1, 1):                                 # slots for the air
        for k in range(5):
            b.box("slot", [0.4, "height * 0.3", 1.6], [f"{side} * width / 2", "height * 0.5", f"-depth * {0.1 + 0.06 * k}"], "#15181c")
    return b.box("accent", ["width * 0.36", "height * 0.14", 3], [0, "height * 0.42", "depth / 2 + 11"], accents, "gloss")


def contactor() -> Body:
    b = rail_device(45, 74, 70, "#dfe2e5", DARK)
    for side in (-1, 1):
        b.part("coil_terminal", "screw", [6, 6, 2], [f"{side} * width * 0.38", "height * 0.4", "depth / 2 + 10.6"], STEEL, "metal")
    return b.part("label", "print:+z CONTACTOR|3P 9 A  AC-3", ["width * 0.8", "height * 0.17", 0.4], [0, "height * 0.61", "depth / 2 + 9.8"], WHITE)


def overload() -> Body:
    b = rail_device(45, 60, 62, "#3b4148", "#2f6fdf")
    b.part("dial", "knob", [13, 13, 5], ["-width * 0.3", "height * 0.58", "depth / 2 + 11.8"], WHITE).part("dial_text", "print:+z A", [6, 5, 0.2], ["-width * 0.08", "height * 0.6", "depth / 2 + 9.7"], "#3b4148")
    return b.box("reset", [7, 7, 6], ["width * 0.27", "height * 0.61", "depth / 2 + 12"], "#2f9e4f", "gloss").box("test", [5, 3, 4], ["width * 0.3", "height * 0.36", "depth / 2 + 11"], RED, "gloss")


def vfd() -> Body:
    b = Body(width=(72, 40, 300), height=(142, 80, 600), depth=(130, 60, 400))
    b.part("sink", "fins::11", ["width * 0.96", "depth * 0.28", "height * 0.98"], [0, "height / 2", "-depth * 0.36"], ALU, "metal", turn=[-90, 0, 0]).box("case", ["width", "height", "depth * 0.72"], [0, "height / 2", "depth * 0.14"], "#4a5058", "gloss")
    front = "depth / 2 + 1"
    for side, face in ((-1, "-x"), (1, "+x")):
        b.part("vents", f"vents:{face}:12", [0.4, "height * 0.42", "depth * 0.46"], [f"{side} * width / 2", "height * 0.6", "depth * 0.12"], "#4a5058", "gloss")
    b.part("top_vents", "vents:+y:12", ["width * 0.86", 0.4, "depth * 0.5"], [0, "height", "depth * 0.12"], "#4a5058", "gloss")
    b.box("panel", ["width * 0.86", "height * 0.52", 3], [0, "height * 0.68", front], BLACK, "gloss").part("display", "screen:red 50.0", ["width * 0.66", "height * 0.14", 1], [0, "height * 0.84", "depth / 2 + 3"], "#4a0f0f", "gloss")
    b.part("knob", "knob", ["width * 0.32", "width * 0.32", 12], ["-width * 0.2", "height * 0.6", "depth / 2 + 8.4"], DARK, "gloss")
    for x, y, c, t in ((0.11, 0.65, "#2f9e4f", "RUN"), (0.31, 0.65, RED, "STOP"), (0.11, 0.54, ALU, "FUNC"), (0.31, 0.54, ALU, "SET")):
        b.part("key", f"print:+z {t}", ["width * 0.17", "height * 0.075", 3], [f"{x} * width", f"{y} * height", "depth / 2 + 4"], c, "gloss")
    b.part("name", "print:+z INVERTER|3~ 400 V", ["width * 0.7", "height * 0.1", 0.4], [0, "height * 0.32", "depth / 2 + 0.2"], "#4a5058", "gloss")
    return b.part("terminals", "terminal::7", ["width * 0.9", 12, "height * 0.09"], [0, "height * 0.13", "depth / 2 + 5"], GREEN, "gloss", turn=[90, 0, 0])


def plc() -> Body:
    b = Body(width=(96, 40, 300), height=(90, 40, 200), depth=(60, 30, 150))
    b.box("case", ["width", "height", "depth * 0.8"], [0, "height / 2", "-depth * 0.1"], "#cfd4d9", "gloss").box("middle", ["width", "height * 0.68", "depth * 0.24"], [0, "height / 2", "depth * 0.38"], "#cfd4d9", "gloss").box("front", ["width * 0.96", "height * 0.5", 4], [0, "height / 2", "depth / 2 + 2"], DARK, "gloss").part("display", "screen:terminal", ["width * 0.44", "height * 0.36", 1], ["-width * 0.22", "height / 2", "depth / 2 + 4.5"], SCREEN, "gloss")
    for k in range(8):
        b.box("led", ["width * 0.03", "height * 0.04", 1], [f"width * {0.1 + 0.095 * (k % 4)}", f"height * {0.68 - 0.13 * (k // 4)}", "depth / 2 + 4.4"], "#39d353" if k in (0, 1, 5) else "#30503a", "gloss")
        b.part("led_name", f"print:+z {'I' if k < 4 else 'Q'}{k % 4}", ["width * 0.06", "height * 0.05", 0.2], [f"width * {0.1 + 0.095 * (k % 4)}", f"height * {0.62 - 0.13 * (k // 4)}", "depth / 2 + 4.1"], DARK)
    for x, c in ((0.12, ALU), (0.25, ALU), (0.38, RED)):
        b.box("key", ["width * 0.09", "height * 0.08", 2], [f"{x} * width", "height * 0.35", "depth / 2 + 5"], c, "gloss")
    for y, flip in ((0.08, 0), (0.92, 1)):
        b.part("terminals", "terminal::11", ["width * 0.94", 11, "height * 0.13"], [0, f"{y} * height", "depth * 0.3 + 5"], GREEN, "gloss", turn=[90, 0, 180 if flip else 0])
    for side, face in ((-1, "-x"), (1, "+x")):
        b.part("vents", f"vents:{face}:8", [0.4, "height * 0.5", "depth * 0.4"], [f"{side} * width / 2", "height * 0.5", "-depth * 0.1"], "#cfd4d9", "gloss")
    return b.box("rail", ["width * 1.2", 27, 1], [0, "height / 2", "-depth / 2 - 7"], ALU, "metal").box("rail_edge", ["width * 1.2", 5, 1], [0, "height / 2 + 15", "-depth / 2 - 0.6"], ALU, "metal").box("rail_edge", ["width * 1.2", 5, 1], [0, "height / 2 - 15", "-depth / 2 - 0.6"], ALU, "metal")


def servo_drive() -> Body:
    b = Body(width=(45, 25, 200), height=(160, 80, 400), depth=(130, 60, 300))
    b.box("plate", ["width * 1.2", "height * 1.08", 3], [0, "height / 2", "-depth * 0.5"], ALU, "metal").part("sink", "fins::14", ["height * 0.92", "width * 0.5", "depth * 0.7"], ["width * 0.72", "height / 2", "-depth * 0.1"], ALU, "metal", turn=[0, 0, -90]).box("case", ["width", "height", "depth * 0.96"], [0, "height / 2", "depth * 0.02"], "#e3e6e9", "gloss").box("panel", ["width * 0.9", "height * 0.94", 3], [0, "height / 2", "depth / 2 + 1"], "#2b3138", "gloss")
    b.part("display", "screen:red r1500", ["width * 0.76", "height * 0.12", 2], [0, "height * 0.86", "depth / 2 + 3"], BLACK, "gloss").part("top_vents", "vents:+y:8", ["width * 0.8", 0.4, "depth * 0.8"], [0, "height", 0], "#e3e6e9", "gloss").part("side_vents", "vents:-x:16", [0.4, "height * 0.7", "depth * 0.7"], ["-width / 2", "height * 0.55", 0], "#e3e6e9", "gloss")
    for k, t in enumerate(("M", "▲", "▼", "S")):
        b.part("key", f"print:+z {t}", ["width * 0.15", "height * 0.045", 2], [f"{(k - 1.5) * 0.2} * width", "height * 0.76", "depth / 2 + 3.4"], "#dfe3e6", "gloss")
    for y, c, h, n, t in ((0.58, DARK, 0.16, 8, "CN1"), (0.36, "#2f9e4f", 0.2, 5, "CN2"), (0.12, "#e67e22", 0.16, 4, "PWR")):
        b.box("connector", ["width * 0.36", f"height * {h}", 8], ["width * 0.14", f"height * {y}", "depth / 2 + 5"], c, "gloss").part("connector_name", f"print:+z {t}", ["width * 0.3", "height * 0.05", 0.2], ["-width * 0.24", f"height * {y}", "depth / 2 + 2.6"], "#2b3138")
        for k in range(n):
            b.box("way", ["width * 0.2", f"height * {h / n * 0.5:.4f}", 0.4], ["width * 0.14", f"height * {y + (k - (n - 1) / 2) * h / n:.4f}", "depth / 2 + 9.1"], "#0d0f12")
    return b


def program() -> Body:
    """What is only a program: a processor on a small board."""
    b = pcb(36, 30, "#26435f").part("chip", "qfp:</>:11", [15, 2, 15], [0, 7.6, 0], BLACK)
    for k in range(4):
        b.part("smd", "smd", [1.6, 0.8, 0.9], [12, 7, -7 + 3 * k], ("#c9a26a", BLACK)[k % 2])
    return pins(pins(b.box("crystal", [7, 2.4, 3], [12, 7.8, 8], ALU, "metal").part("led", "smd", [1.8, 0.9, 1], [-13, 7, 6], "#39d353").part("button", "button", [4.6, 3, 4.6], [-13, 8.1, -5], BLACK), 12, 13), 12, -13)


def devboard(color: str = "#1d6fa5", usb: bool = True) -> Body:
    b = pcb(68, 40, color, holes=4).part("chip", "qfp:MCU|32 BIT:14", [17, 1.8, 17], [4, 7.5, 0], BLACK)
    if usb:
        b.part("usb", "usb:b", [13, 6, 12], [-31, 9.6, 6], ALU, "metal")
    b.part("button", "button", [6, 4, 6], [-18, 8.6, -8], BLUE).part("regulator", "ic::3", [6.5, 1.8, 7], [-17, 7.5, 7], BLACK).box("crystal", [8, 3, 3.4], [19, 8.1, 6], ALU, "metal")
    for k in range(7):
        b.part("smd", "smd", [1.6, 0.8, 0.9], [17 + 2.6 * (k % 4), 7, -3 - 3 * (k // 4)], ("#c9a26a", BLACK, "#8a6b4a")[k % 3])
    for k, c in enumerate(("#39d353", "#e2322b")):
        b.part("led", "smd", [1.8, 0.9, 1], [-28 + 3.4 * k, 7, -4], c)
    return pins(pins(b, 20, 17.6), 20, -17.6)


def esp32() -> Body:
    b = pcb(52, 28, "#22262c").part("module", "radio:ESP32", [25, 3.4, 18], [13, 8.3, 0], "#22262c", "metal")
    b.part("usb", "usb:c", [7.4, 3.2, 9], [-23, 8.2, 0], ALU, "metal").part("regulator", "ic::3", [6, 1.8, 6.4], [-11, 7.5, 5], BLACK).part("bridge", "ic::6", [6, 1.4, 6.4], [-11, 7.3, -5], BLACK)
    for z in (-8, 8):
        b.part("button", "button", [4, 2.4, 4], [-19, 7.8, z], BLACK)
    for k in range(4):
        b.part("smd", "smd", [1.6, 0.8, 0.9], [-4.4, 7, -5 + 3.2 * k], ("#c9a26a", BLACK)[k % 2])
    return pins(pins(b, 15, 12.3, 0, 3), 15, -12.3, 0, 3)


# -- supplies --------------------------------------------------------------------------------------------------------------------------
def bench() -> Body:
    b = Body(width=(110, 60, 400), height=(150, 80, 400), depth=(200, 80, 400))
    front = "depth / 2 + 1"
    b.box("case", ["width", "height", "depth"], [0, "height / 2 + 6", 0], "#d9dde0", "gloss").box("panel", ["width * 0.94", "height * 0.92", 2], [0, "height / 2 + 6", front], "#2b3138")
    for side, face in ((-1, "-x"), (1, "+x")):
        b.part("vents", f"vents:{face}:18", [0.4, "height * 0.4", "depth * 0.7"], [f"{side} * width / 2", "height * 0.62", 0], "#d9dde0", "gloss")
    b.part("back_vents", "vents:-z:12", ["width * 0.6", "height * 0.4", 0.4], [0, "height * 0.66", "-depth / 2"], "#d9dde0", "gloss").box("inlet", [28, 20, 3], ["-width * 0.2", "height * 0.24", "-depth / 2 - 1"], BLACK, "gloss").box("inlet_hole", [22, 14, 0.4], ["-width * 0.2", "height * 0.24", "-depth / 2 - 2.7"], "#050607")
    for row, t, unit in ((0.86, "red 12.04", "V"), (0.68, "green 0.732", "A")):
        b.part("display", f"screen:{t}", ["width * 0.66", "height * 0.145", 2], ["-width * 0.08", f"height * {row}", "depth / 2 + 2.6"], "#1c0d0d", "gloss").part("unit", f"print:+z {unit}", ["width * 0.1", "height * 0.09", 0.2], ["width * 0.36", f"height * {row}", "depth / 2 + 2.1"], "#2b3138")
    for x, t in ((-0.24, "VOLTAGE"), (0.24, "CURRENT")):
        b.part("knob", "knob", ["width * 0.22", "width * 0.22", 14], [f"{x} * width", "height * 0.45", "depth / 2 + 9"], ALU, "metal").part("knob_name", f"print:+z {t}", ["width * 0.3", "height * 0.035", 0.2], [f"{x} * width", "height * 0.565", "depth / 2 + 2.1"], "#2b3138")
    for x, c, t in ((-0.28, BLACK, "-"), (0, "#2f9e4f", "GND"), (0.28, RED, "+")):
        b.rod("jack", "width * 0.13", 12, [f"{x} * width", "height * 0.2", "depth / 2 + 9"], c, "gloss", axis="z").rod("jack_foot", "width * 0.17", 3, [f"{x} * width", "height * 0.2", "depth / 2 + 3.5"], c, "gloss", axis="z").rod("jack_ring", "width * 0.08", 2, [f"{x} * width", "height * 0.2", "depth / 2 + 15"], GOLD, "metal", axis="z", shape="tube", wall="width * 0.018").part("jack_name", f"print:+z {t}", ["width * 0.14", "height * 0.05", 0.2], [f"{x} * width", "height * 0.32", "depth / 2 + 2.1"], "#2b3138")
    for x in (-1, 1):
        for z in (-1, 1):
            b.rod("foot", 12, 6, [f"{x} * width * 0.4", 3, f"{z} * depth * 0.4"], BLACK, "rubber")
    return b


def charger(usb: bool) -> Body:
    b = Body(width=(38 if usb else 45, 20, 100), height=(50 if usb else 75, 25, 140), depth=(28, 14, 60))
    color = WHITE if usb else BLACK
    b.box("case", ["width", "height", "depth * 0.72"], [0, "height / 2", "depth * 0.12"], color, "gloss").box("back", ["width * 0.97", "height * 0.97", "depth * 0.29"], [0, "height / 2", "-depth * 0.36"], color, "gloss").part("plate", f"print:+z {'USB CHARGER|5 V  2.1 A' if usb else 'AC ADAPTER|12 V  2 A'}", ["width * 0.74", "height * 0.36", 0.4], [0, "height * 0.4", "depth * 0.48"], "#d3d7db" if usb else BLACK, "gloss")
    for x in (-1, 1):
        b.rod("prong", 4, 19, [f"{x} * 9.5", "height * 0.6", "-depth / 2 - 9"], STEEL, "metal", axis="z").rod("prong_sleeve", 4.2, 10, [f"{x} * 9.5", "height * 0.6", "-depth / 2 - 5"], color, "gloss", axis="z")
    if usb:
        return b.box("socket", [14, 0.4, 6.6], [0, "height + 0.1", 2], "#0d0f12").box("tongue", [11, 0.4, 2], [0, "height + 0.4", 1], BLUE).part("plug", "usb:a", [12, 5, 12], [0, "height + 18", 2], ALU, "metal", turn=[0, 90, 90]).box("grip", [15, 16, 8], [0, "height + 32", 2], WHITE, "gloss").rod("cable", 3.6, 26, [0, "height + 52", 2], WHITE, "rubber")
    b.rod("strain", 6, 10, ["width / 2 + 4", 6, 0], BLACK, "rubber", axis="x", shape="cone", top=9)
    return b.rod("cable", 4, 60, ["width / 2 + 36", 6, 0], BLACK, "rubber", axis="x").rod("plug", 9, 18, ["width / 2 + 72", 6, 0], BLACK, "gloss", axis="x").rod("tip", 5.5, 10, ["width / 2 + 86", 6, 0], STEEL, "metal", axis="x", shape="tube", wall=1.5).box("led", [3, 3, 1], [0, "height * 0.85", "depth * 0.48"], "#39d353", "gloss")


def psu_24v() -> Body:
    b = Body(width=(215, 100, 400), height=(50, 25, 100), depth=(115, 50, 250))
    b.part("case", "vents:+y:26", ["width * 0.86", "height - 2", "depth"], ["width * 0.07", "height / 2 + 1", 0], ALU, "metal").box("base", ["width", 2, "depth"], [0, 1, 0], ALU, "metal")
    b.part("label", "print:+z POWER SUPPLY|IN 230 V~   OUT 24 V 10 A", ["width * 0.56", "height * 0.62", 0.4], ["width * 0.07", "height * 0.52", "depth / 2"], WHITE)
    for side in (-1, 1):
        b.box("tray", ["width * 0.14", "height * 0.3", 2], ["-width * 0.43", "height * 0.17", f"{side} * (depth / 2 - 1)"], ALU, "metal")
        b.part("screw", "screw", [5, 5, 1.4], ["width * 0.42", "height * 0.5", f"{side} * (depth / 2 + 0.7)"], STEEL, "metal", turn=[0, 0 if side > 0 else 180, 0])
    return b.part("terminals", "terminal::9", ["depth * 0.9", 18, 20], ["-width * 0.42", 12, 0], BLACK, turn=[0, -90, 0]).box("led", [3, 3, 3], ["-width * 0.34", "height * 0.8", "depth * 0.38"], "#39d353", "gloss")


def lipo(cells: int) -> Body:
    big = cells > 1
    b = Body(length=(105 if big else 50, 20, 250), width=(34 if big else 25, 10, 100), height=(24 if big else 7, 4, 60))
    words = f"{cells}S LiPo  {cells * 3.7:.1f} V|{'2200' if big else '500'} mAh"
    if big:
        for k in range(cells):
            b.box("cell", ["length * 0.99", f"height * {0.98 / cells:.4f}", "width * 0.97"], [0, f"height * {(k + 0.5) / cells:.4f}", 0], "#17306b", "gloss")
        b.box("sleeve", ["length * 0.93", "height * 1.02", "width"], [0, "height / 2", 0], "#1f3f8a", "gloss").part("label", f"print:+y {words}", ["length * 0.76", 0.3, "width * 0.84"], [0, "height * 1.01 + 0.1", 0], YELLOW, "gloss").part("label_side", f"print:+z {words}", ["length * 0.76", "height * 0.7", 0.3], [0, "height / 2", "width / 2"], YELLOW, "gloss")
    else:
        b.box("pack", ["length", "height", "width"], [0, "height / 2", 0], ALU, "metal").part("label", f"print:+y {words}", ["length * 0.6", 0.2, "width * 0.7"], [0, "height + 0.1", 0], WHITE).box("tape", ["length * 0.1", "height * 1.02", "width * 1.01"], ["length * 0.46", "height / 2", 0], "#d9a81c", "gloss")
    for k, c in enumerate((BLACK, RED)):
        b.rod("lead", 4 if big else 1.4, 40 if big else 24, [f"length / 2 + {18 if big else 11}", "height * 0.5", (k - 0.5) * (9 if big else 4)], c, "rubber", axis="x")
    plug = f"length / 2 + {46 if big else 27}"
    b.box("plug", [16, 8, 16] if big else [8, 4.5, 6], [plug, "height * 0.5", 0], YELLOW if big else WHITE, "gloss")
    if not big:
        return b
    for k in (-1, 1):
        b.rod("contact", 5, 1, [f"{plug} + 8.2", "height * 0.5", k * 3.7], GOLD, "metal", axis="x", shape="tube", wall=1)
    for k, c in enumerate((BLACK, "#2f6fdf", YELLOW, RED)):
        b.rod("balance_lead", 1.2, 14, ["length / 2 + 4", "height * 0.86", f"width * 0.3 + {(k - 1.5) * 2.4}"], c, "rubber", axis="x")
    return b.box("balance", [8, 6, 12], ["length / 2 + 14", "height * 0.86", "width * 0.3"], WHITE, "gloss")


def holder(cells: int, across: float, long: float, color: str, cap: str) -> Body:
    b = Body(length=(long + 12, long, long * 2))
    wide = cells * (across + 1.5) + 3
    b.box("tray", ["length", 3, wide], [0, 1.5, 0], BLACK, "gloss")
    for side in (-1, 1):
        b.box("end", [3, across * 0.85, wide - 0.4], [f"{side} * (length / 2 - 1.6)", across * 0.42 + 0.2, 0], BLACK, "gloss").box("side", ["length - 0.4", across * 0.5, 2], [0, across * 0.25 + 0.2, side * (wide / 2 - 1.1)], BLACK, "gloss")
    for k in range(cells):
        z, way = (k - (cells - 1) / 2) * (across + 1.5), -1 if k % 2 else 1
        b.part("cell", f"cell:{'AA 1.5 V' if across < 16 else '18650 3.7 V'}", [long, across, across], [0, 3 + across / 2, z], color, "gloss", turn=[0, 0 if way > 0 else 180, 0])
        for step in range(3):                            # the spring at its minus
            b.rod("spring", across * (0.5 - 0.1 * step), 0.6, [-way * (long / 2 + 0.8 + 0.9 * step), 3 + across / 2, z], STEEL, "metal", axis="x", shape="tube", wall=0.7)
        b.box("contact", [0.6, across * 0.6, across * 0.6], [f"{way} * (length / 2 - 3.5)", 3 + across / 2, z], STEEL, "metal")
    for k, c in enumerate((BLACK, RED)):
        b.rod("lead", 1.6, 30, ["length / 2 + 14", 5, (k - 0.5) * 5], c, "rubber", axis="x")
    return b


def block_9v() -> Body:
    b = Body(width=(26.5, 15, 60), height=(46, 20, 100), depth=(17.5, 10, 40))
    b.box("case", ["width", "height", "depth"], [0, "height / 2", 0], "#2b2f36", "gloss").box("band", ["width * 1.01", "height * 0.26", "depth * 1.01"], [0, "height * 0.84", 0], GOLD, "metal").box("top", ["width * 0.96", 1, "depth * 0.94"], [0, "height + 0.3", 0], BLACK)
    b.part("words", "print:+z 9 V|ALKALINE", ["width * 0.8", "height * 0.46", 0.2], [0, "height * 0.4", "depth / 2"], "#2b2f36", "gloss").part("words_back", "print:-z 6LR61", ["width * 0.8", "height * 0.2", 0.2], [0, "height * 0.4", "-depth / 2"], "#2b2f36", "gloss")
    for x, t in ((-1, "+"), (1, "-")):
        b.part("sign", f"print:+z {t}", ["width * 0.24", "height * 0.14", 0.2], [f"{x} * width * 0.3", "height * 0.84", "depth * 0.505"], GOLD, "metal")
    return b.rod("plus", 5.8, 3, [-6.3, "height + 2.2", 0], STEEL, "metal").rod("plus_foot", 8, 0.8, [-6.3, "height + 1.2", 0], STEEL, "metal").rod("minus", 8.6, 3, [6.3, "height + 2.2", 0], STEEL, "metal", shape="tube", wall=1.2).rod("minus_foot", 9.4, 0.8, [6.3, "height + 1.2", 0], STEEL, "metal")


def lead_battery() -> Body:
    b = Body(width=(151, 80, 400), height=(94, 50, 250), depth=(65, 40, 200))
    b.box("case", ["width", "height", "depth"], [0, "height / 2", 0], "#3b4148", "gloss").box("rim", ["width * 1.012", 3, "depth * 1.02"], [0, "height * 0.9", 0], "#3b4148", "gloss").box("lid", ["width * 0.98", 4, "depth * 0.96"], [0, "height + 2", 0], BLACK, "gloss").part("label", "print:+z 12 V  7 Ah|SEALED LEAD-ACID", ["width * 0.76", "height * 0.5", 0.6], [0, "height * 0.42", "depth / 2"], WHITE, "gloss").box("label_band", ["width * 0.76", "height * 0.1", 0.7], [0, "height * 0.73", "depth / 2"], RED, "gloss")
    for k in range(6):
        b.part("vent", "screw", [12, 12, 1.6], [f"width * {(k - 2.5) * 0.13:.4f}", "height + 4.7", "-depth * 0.12"], DARK, "gloss", turn=[-90, 0, 0])
    for x, c, t in ((-1, RED, "+"), (1, BLACK, "-")):
        b.box("pole_base", [14, 3, 12], [f"{x} * width * 0.42", "height + 5", "depth * 0.25"], c, "gloss").box("pole", [1, 9, 6], [f"{x} * width * 0.42", "height + 10", "depth * 0.25"], STEEL, "metal").part("sign", f"print:+y {t}", [9, 0.3, 9], [f"{x} * width * 0.31", "height + 4.1", "depth * 0.28"], BLACK)
    return b


def buck() -> Body:
    b = can_up(can_up(pcb(43, 21, "#1b4b8a"), 8, 10, (-15, 1)), 8, 10, (15, 1))
    b.box("coil_base", [9.6, 1, 11.6], [5, 7.2, 3], BLACK).part("winding", "coil", [9, 9, 5], [5, 10.1, 3], COPPER, "metal", turn=[90, 0, 0]).rod("coil_top", 11, 1, [5, 13.1, 3], "#4a5058").rod("core", 11, 0.8, [5, 7.9, 3], "#4a5058")
    b.box("chip", [10, 4.4, 6.6], [-5, 8.8, 0.4], BLACK).part("chip_mark", "print:+y LM2596", [9, 0.1, 4], [-5, 11.05, 0.4], BLACK).box("chip_tab", [10, 1.2, 3], [-5, 7.2, 5], STEEL, "metal").box("trimmer", [9.5, 10, 4.6], [5, 11.6, -7.6], "#2f7fdb", "gloss").part("trimmer_screw", "screw", [2.4, 2.4, 1.2], [8, 17, -7.6], GOLD, "metal", turn=[-90, 0, 0])
    for k in range(5):
        b.box("chip_leg", [0.8, 0.6, 3.4], [-5 + (k - 2) * 1.7, 6.95, -4.4], STEEL, "metal")
    for x in (-1, 1):
        for z in (-1, 1):
            b.box("pad", [3.4, 0.2, 3.4], [x * 19, 6.7, z * 8], GOLD, "metal").rod("pad_hole", 1.6, 0.3, [x * 19, 6.72, z * 8], BLACK)
    return b


def socket_230() -> Body:
    b = Body(size=(80, 40, 160))
    b.box("plate", ["size", "size", 7], [0, "size / 2", 0], WHITE, "gloss").box("inner", ["size * 0.72", "size * 0.72", 3], [0, "size / 2", 4], WHITE, "gloss").rod("rim", "size * 0.58", 6, [0, "size / 2", 5.6], WHITE, "gloss", axis="z", shape="tube", wall="size * 0.03").rod("well", "size * 0.52", 0.6, [0, "size / 2", 5.6], "#c9ced3", "gloss", axis="z")
    for x in (-1, 1):
        b.rod("hole", 6, 0.4, [f"{x} * size * 0.12", "size / 2", 6], "#0d0f12", axis="z").rod("hole_ring", 8, 0.5, [f"{x} * size * 0.12", "size / 2", 6], "#b5bcc3", "gloss", axis="z", shape="tube", wall=1).box("earth", [5, 5, 2.6], [0, f"size * {0.5 + 0.235 * x}", 7], GOLD, "metal").box("guide", ["size * 0.06", "size * 0.14", 2.6], [f"{x} * size * 0.235", "size / 2", 7], WHITE, "gloss")
    return b.part("screw", "screw", [6, 6, 1], [0, "size / 2", 6.4], STEEL, "metal").box("back", ["size * 0.6", "size * 0.6", 26], [0, "size / 2", -16], BLACK, "gloss")


def socket_400() -> Body:
    b = Body(size=(90, 50, 180))
    mid = "size * 0.72"
    b.box("box", ["size", "size * 1.3", "size * 0.42"], [0, "size * 0.65", "-size * 0.05"], ALU, "gloss").box("cover", ["size * 0.97", "size * 1.26", "size * 0.1"], [0, "size * 0.65", "size * 0.2"], ALU, "gloss").rod("collar", "size * 0.78", "size * 0.42", [0, mid, "size * 0.44"], RED, "gloss", axis="z", shape="tube", wall="size * 0.05").rod("collar_rim", "size * 0.84", "size * 0.06", [0, mid, "size * 0.62"], RED, "gloss", axis="z", shape="tube", wall="size * 0.07").rod("face", "size * 0.6", "size * 0.34", [0, mid, "size * 0.4"], RED, axis="z")
    for x, y, t in ((0, 0.2, "L2"), (0.19, 0.06, "L3"), (0.12, -0.16, "N"), (-0.12, -0.16, "PE"), (-0.19, 0.06, "L1")):
        b.rod("hole", "size * 0.1", 0.6, [f"{x} * size", f"size * {0.72 + y}", "size * 0.571"], "#0d0f12", axis="z").rod("contact", "size * 0.08", 0.6, [f"{x} * size", f"size * {0.72 + y}", "size * 0.572"], GOLD, "metal", axis="z", shape="tube", wall="size * 0.014").part("name", f"print:+z {t}", ["size * 0.09", "size * 0.05", 0.2], [f"{x * 0.5} * size", f"size * {0.72 + y * 0.5}", "size * 0.571"], RED)
    for x in (-1, 1):
        for y in (0.07, 1.23):
            b.part("screw", "screw", ["size * 0.06", "size * 0.06", 2], [f"{x} * size * 0.43", f"size * {y}", "size * 0.25 + 1"], STEEL, "metal")
    return b.part("name", "print:+z 400 V 3~", ["size * 0.4", "size * 0.1", 0.4], ["size * 0.14", "size * 0.15", "size * 0.25"], ALU, "gloss").box("switch", ["size * 0.16", "size * 0.16", 6], ["-size * 0.24", "size * 0.15", "size * 0.27"], BLACK, "gloss").rod("gland", "size * 0.2", "size * 0.12", [0, "size * 1.36", "-size * 0.05"], BLACK, "gloss", shape="prism", sides=6)


# -- sensors, instruments and what is only an idea ----------------------------------------------------------------------------------------
def encoder(across: float = 40) -> Body:
    b = Body(diameter=(across, across / 2, across * 3), length=(across * 0.9, across / 3, across * 3)).joint("angle", "turn", "z", [0, "diameter / 2", 0])
    mid = "diameter / 2"
    b.rod("case", "diameter", "length", [0, mid, 0], DARK, "metal", axis="z").rod("lid", "diameter * 0.9", 2, [0, mid, "-length / 2 - 1"], BLACK, "gloss", axis="z").rod("face", "diameter * 0.96", 2, [0, mid, "length / 2 + 1"], ALU, "metal", axis="z").rod("boss", "diameter * 0.5", 6, [0, mid, "length / 2 + 4"], ALU, "metal", axis="z")
    for k in range(3):
        a = math.tau * (k + 0.25) / 3
        b.part("screw", "screw", ["diameter * 0.08", "diameter * 0.08", 1], [f"diameter * {0.37 * math.cos(a):.4f}", f"{mid} + diameter * {0.37 * math.sin(a):.4f}", "length / 2 + 2.4"], DARK, "metal")
    b.part("label", "print:+y ENCODER", ["diameter * 0.44", 0.3, "length * 0.5"], [0, "diameter * 0.997", 0], ALU, "metal").box("flat", ["diameter * 0.09", 0.6, 8], [0, f"{mid} + diameter * 0.074", "length / 2 + 18.8"], RED, "", "angle")
    return b.rod("shaft", "diameter * 0.15", 18, [0, mid, "length / 2 + 14"], STEEL, "metal", "angle", "z").rod("gland", "diameter * 0.22", 8, ["diameter * 0.55", mid, "-length * 0.2"], BLACK, "gloss", axis="x", shape="prism", sides=6).rod("cable", "diameter * 0.13", 34, ["diameter * 0.55 + 20", mid, "-length * 0.2"], BLACK, "rubber", axis="x")


def encoder_chip() -> Body:
    b = chip(pcb(23, 23, "#1c6b3c", holes=4), 5, 4, (0, 0), 7, mark="AS5048").joint("angle", "turn", "y")
    for k in range(4):
        b.part("smd", "smd", [1.6, 0.8, 0.9], [-6 if k < 2 else 6, 7, -1.4 + 2.8 * (k % 2)], ("#c9a26a", BLACK)[k % 2])
    b.add("magnet_n", "prism", [7, 2.6, ""], [0, 12.4, 0], RED, "metal", "angle", sides=24).box("magnet_s", [3.44, 2.7, 6.6], [1.76, 12.4, 0], BLUE, "metal", "angle").rod("holder", 9, 5, [0, 16.2, 0], ALU, "metal", "angle").rod("shaft", 5, 12, [0, 24, 0], STEEL, "metal", "angle")
    return pins(b, 6, 9.8)


def linear_scale() -> Body:
    b = Body(length=(200, 60, 800))
    b.box("rail", ["length", 14, 20], [0, 7, 0], ALU, "metal").box("rail_top", ["length", 3, 14], [0, 15.4, 0], ALU, "metal").box("scale", ["length * 0.96", 0.4, 9], [0, 17, 0], GOLD, "metal")
    for k in range(41):
        b.box("line", [0.6, 0.12, 7 if k % 5 == 0 else 4], [f"length * {(k - 20) * 0.0234:.4f}", 17.24, 0 if k % 5 == 0 else 1.5], BLACK)
    for side in (-1, 1):
        b.part("screw", "screw", [6, 6, 1.6], [f"{side} * length * 0.47", 14.8, 8], DARK, "metal", turn=[-90, 0, 0]).box("end", [3, 18, 22], [f"{side} * (length / 2 + 1.4)", 9, 0], DARK, "gloss")
    b.box("head", [44, 14, 30], ["length * 0.1", 27, 0], DARK, "gloss").part("head_label", "print:+y READ HEAD|5 µm", [28, 0.2, 16], ["length * 0.1 - 3", 34.1, 0], DARK, "gloss").box("led", [3, 1, 3], ["length * 0.1 + 16", 34.4, 8], "#39d353", "gloss")
    for side in (-1, 1):
        b.box("wing", [40, 18, 3], ["length * 0.1", 18, side * 12.6], DARK, "gloss")
    return b.rod("cable", 5, 40, ["length * 0.1", 27, -34], BLACK, "rubber", axis="z").rod("gland", 9, 6, ["length * 0.1", 27, -17.6], STEEL, "metal", axis="z", shape="prism", sides=6)


def bench_device(face: Callable[[Body], Any], w: float = 190, h: float = 110, d: float = 70) -> Body:
    """An instrument of the bench: a case, and a front that says which it is."""
    b = Body(width=(w, w / 2, w * 2), height=(h, h / 2, h * 2))
    b.box("case", ["width", "height", d - 10], [0, "height / 2 + 5", -5], "#dfe3e6", "gloss").box("bumper", ["width * 1.03", "height * 1.04", 10], [0, "height / 2 + 5", d / 2 - 5], "#3b434c", "gloss").box("panel", ["width * 0.95", "height * 0.92", 2], [0, "height / 2 + 5", d / 2 + 0.6], "#dfe3e6", "gloss")
    for side in (-1, 1):
        b.box("foot", [16, 5, d * 0.8], [f"{side} * width * 0.36", 2.5, 0], BLACK, "rubber").box("handle_post", [5, 22, 8], [f"{side} * width * 0.3", "height + 14", -8], DARK, "gloss")
    b.box("handle", ["width * 0.62", 6, 10], [0, "height + 26", -8], DARK, "gloss").part("vents", "vents:-z:20", ["width * 0.7", "height * 0.5", 0.4], [0, "height * 0.6", -d / 2], "#dfe3e6", "gloss").box("inlet", [28, 18, 3], ["-width * 0.3", "height * 0.2 + 5", -d / 2 - 1], BLACK, "gloss")
    face(b)
    return b


def scope() -> Body:
    def face(b: Body) -> None:
        b.box("bezel", [120, 84, 2], [-30, 62, 36], "#1b2026", "gloss").part("screen", "screen:scope", [112, 76, 1], [-30, 62, 37.4], SCREEN, "gloss").part("name", "print:+z OSCILLOSCOPE", [50, 5, 0.2], [-60, 14, 36], "#dfe3e6")
        for k in range(4):
            b.part("knob", "knob", [14, 14, 10], [46 + 26 * (k % 2), 92 - 26 * (k // 2), 41], DARK, "gloss")
        for k in range(8):
            b.box("key", [9, 5, 2], [40 + 12.6 * (k % 4), 47 - 9 * (k // 4), 37], ("#2f9e4f" if k == 0 else RED if k == 3 else "#aab2ba"), "gloss")
        for k, c in enumerate((YELLOW, "#4ad6ff", "#e58fb1", "#39d353")):
            b.rod("input", 9.6, 9, [40 + 13 * k, 21, 40.6], STEEL, "metal", axis="z", shape="tube", wall=1).rod("input_ring", 12, 1.6, [40 + 13 * k, 21, 37], c, "gloss", axis="z").rod("input_pin", 3, 7, [40 + 13 * k, 21, 40], GOLD, "metal", axis="z").part("input_name", f"print:+z CH{k + 1}", [9, 4, 0.2], [40 + 13 * k, 30.4, 36], "#dfe3e6")
    return bench_device(face)


def generator() -> Body:
    def face(b: Body) -> None:
        b.box("bezel", [92, 52, 2], [-34, 78, 36], "#1b2026", "gloss").part("screen", "screen:wave", [84, 44, 1], [-34, 78, 37.4], SCREEN, "gloss").part("knob", "knob", [34, 34, 14], [48, 76, 43], DARK, "gloss")
        for k, t in enumerate(("SINE", "SQR", "RAMP", "PULS", "NOISE")):
            b.part("key", f"print:+z {t}", [15, 9, 3], [-74 + 20 * k, 38, 37], "#f4f6f8", "gloss")
        for x, t in ((34, "SYNC"), (62, "OUT")):
            b.rod("output", 9.6, 9, [x, 24, 40.6], STEEL, "metal", axis="z", shape="tube", wall=1).rod("output_ring", 12, 1.6, [x, 24, 37], GOLD, "metal", axis="z").rod("output_pin", 3, 7, [x, 24, 40], GOLD, "metal", axis="z").part("output_name", f"print:+z {t}", [13, 4.4, 0.2], [x, 35, 36], "#dfe3e6")
        b.part("name", "print:+z FUNCTION GENERATOR", [70, 5, 0.2], [-42, 18, 36], "#dfe3e6")
    return bench_device(face, 170, 105)


def meter() -> Body:
    b = Body(height=(180, 90, 300))
    b.box("case", [86, "height", 30], [0, "height / 2", 2], YELLOW, "gloss").box("back", [76, "height * 0.94", 12], [0, "height / 2", -15], DARK, "rubber").box("panel", [72, "height * 0.92", 2], [0, "height / 2", 17], DARK).box("bezel", [66, "height * 0.27", 2], [0, "height * 0.8", 18.6], BLACK, "gloss").part("display", "screen:grey 230.1", [58, "height * 0.21", 1], [0, "height * 0.8", 19.8], "#b9c9a8")
    b.part("dial", "knob", [48, 48, 12], [0, "height * 0.44", 24], BLACK, "gloss")
    for k, t in enumerate(("OFF", "V~", "V=", "mV", "Ω", "►|", "µA", "mA", "A", "Hz", "°C")):
        a = math.radians(-150 + 30 * k)
        b.part("range", f"print:+z {t.replace('|', '')}", [9, 5, 0.2], [round(31 * math.sin(a), 2), f"height * 0.44 + {31 * math.cos(a):.2f}", 18], DARK)
    for k, t in enumerate(("HOLD", "RANGE", "MAX")):
        b.part("key", f"print:+z {t}", [15, 6, 2.4], [(k - 1) * 20, "height * 0.635", 18.8], "#5d646d", "gloss")
    for x, c, t in ((-22, RED, "A"), (0, BLACK, "COM"), (22, RED, "VΩ")):
        b.rod("jack", 12, 3, [x, "height * 0.11", 19], c, "gloss", axis="z", shape="tube", wall=3).rod("jack_hole", 6.4, 0.4, [x, "height * 0.11", 18.1], "#050607", axis="z").part("jack_name", f"print:+z {t}", [12, 5, 0.2], [x, "height * 0.17", 18], DARK)
    return b


def panel_screen(shows: str, w: float = 150, h: float = 100) -> Body:
    """A screen on a stand, with something on it."""
    b = Body()
    b.box("frame", [w, h, 6], [0, h / 2 + 22, 1], BLACK, "gloss").part("screen", f"screen:{shows}", [w - 8, h - 8, 1], [0, h / 2 + 22, 4.2], SCREEN, "gloss").box("back", [w * 0.7, h * 0.6, 8], [0, h / 2 + 18, -5], DARK, "gloss").part("vents", "vents:-z:20", [w * 0.5, 8, 0.4], [0, h / 2 + 32, -9.1], DARK, "gloss")
    return b.box("neck", [16, 44, 5], [0, 24, -11], ALU, "metal").box("foot", [76, 3, 50], [0, 1.5, -2], ALU, "metal").box("light", [3, 1.4, 0.6], [w / 2 - 12, 24.4, 4.2], "#39d353", "gloss")


def gauge() -> Body:
    b = Body(diameter=(90, 40, 200))
    mid = "diameter / 2 + 4"
    b.rod("case", "diameter * 0.96", 20, [0, mid, 0], DARK, "metal", axis="z").rod("bezel", "diameter", 6, [0, mid, 10], STEEL, "metal", axis="z", shape="tube", wall="diameter * 0.045").rod("face", "diameter * 0.9", 1, [0, mid, 10.4], WHITE, axis="z").box("foot", ["diameter * 0.6", 6, 40], [0, 3, 0], DARK, "gloss").box("neck", ["diameter * 0.24", 10, 16], [0, 8, 0], DARK, "gloss")
    for k in range(41):
        a, big = math.radians(-120 + 6 * k), k % 5 == 0
        b.box("tick", ["diameter * 0.018" if big else "diameter * 0.008", "diameter * 0.08" if big else "diameter * 0.045", 0.3], [f"diameter * {(0.37 if big else 0.388) * math.sin(a):.4f}", f"{mid} + diameter * {(0.37 if big else 0.388) * math.cos(a):.4f}", 11], RED if k > 30 else BLACK, turn=[0, 0, round(-math.degrees(a), 1)])
        if k % 10 == 0:
            b.part("number", f"print:+z {k // 4 * 10}", ["diameter * 0.12", "diameter * 0.07", 0.1], [f"diameter * {0.27 * math.sin(a):.4f}", f"{mid} + diameter * {0.27 * math.cos(a):.4f}", 10.95], WHITE)
    a = math.radians(40)
    return b.box("needle", ["diameter * 0.02", "diameter * 0.44", 0.8], [f"diameter * {0.14 * math.sin(a):.4f}", f"{mid} + diameter * {0.14 * math.cos(a):.4f}", 12], RED, turn=[0, 0, -40]).rod("cap", "diameter * 0.1", 3, [0, mid, 12.4], BLACK, "gloss", axis="z").rod("glass", "diameter * 0.9", 0.6, [0, mid, 14], GLASS, "glass", axis="z").part("unit", "print:+z °C", ["diameter * 0.16", "diameter * 0.09", 0.1], [0, f"{mid} - diameter * 0.2", 10.95], WHITE)


def led(color: str = "#e2322b") -> Body:
    b = Body(diameter=(5, 3, 20))
    return b.part("lens", "led", ["diameter * 1.16", "diameter * 1.72", "diameter * 1.16"], [0, "diameter * 2.82", 0], color, "gloss").box("anode", [0.5, "diameter * 2", 0.5], [1.27, "diameter", 0], STEEL, "metal").box("cathode", [0.5, "diameter * 1.6", 0.5], [-1.27, "diameter * 1.2", 0], STEEL, "metal")


def led_matrix() -> Body:
    b = Body().part("board", "pcb::4", [66, 2, 66], [0, 1, 0], "#22262c", "gloss")
    for x in range(8):
        for z in range(8):
            c = ("#ff5f4a", "#ffd84a", "#39d353", "#4ad6ff", "#8d7bff", "#ff7bd1")[(x + z) % 6]
            b.box("led", [5, 1.6, 5], [(x - 3.5) * 7, 2.8, (z - 3.5) * 7], WHITE).rod("lens", 3.9, 0.2, [(x - 3.5) * 7, 3.7, (z - 3.5) * 7], c, "gloss")
    return b


def lcd() -> Body:
    b = Body(width=(80, 30, 200), height=(56, 20, 150))
    b.part("board", "pcb::4", ["width", 1.6, "height"], [0, "height / 2 + 8", 0], "#1b4b8a", "gloss", turn=[90, 0, 0]).box("frame", ["width * 0.9", "height * 0.84", 3], [0, "height * 0.55 + 8", 2.3], BLACK, "gloss").part("picture", "screen:panel", ["width * 0.84", "height * 0.74", 0.4], [0, "height * 0.56 + 8", 4], SCREEN, "gloss")
    b.box("ribbon", ["width * 0.3", "height * 0.14", 0.4], [0, "height * 0.16 + 8", 1.2], "#d9822b", "gloss").part("chip", "qfp::10", ["width * 0.17", 1.6, "width * 0.17"], ["width * 0.1", "height * 0.55 + 8", -1.7], BLACK, turn=[-90, 0, 0]).box("card", ["width * 0.32", "height * 0.36", 2.6], ["-width * 0.26", "height * 0.6 + 8", -2.1], ALU, "metal")
    return b.part("header", "header::8", [20.3, 12, 2.5], [0, 9, -1], BLACK)


def speaker() -> Body:
    b = Body(diameter=(57, 20, 200))
    mid = "diameter / 2"
    b.rod("rim", "diameter", 2, [0, mid, 3], DARK, "metal", axis="z", shape="tube", wall="diameter * 0.07").rod("surround", "diameter * 0.9", 3, [0, mid, 4], BLACK, "rubber", axis="z", shape="tube", wall="diameter * 0.07")
    for k in range(5):                                   # the cone goes in, in steps that the eye joins
        b.rod("cone", f"diameter * {0.79 - 0.1 * k:.2f}", 2, [0, mid, 2.4 - 1.4 * k], "#4a4038", axis="z", shape="tube", wall="diameter * 0.055")
    b.ball("dome", "diameter * 0.32", [0, mid, "-diameter * 0.07"], "#5a4e44", "gloss")
    for k in range(4):
        a = math.tau * (k + 0.5) / 4
        b.box("strut", ["diameter * 0.12", 2, "diameter * 0.26"], [f"diameter * {0.36 * math.cos(a):.4f}", f"{mid} + diameter * {0.36 * math.sin(a):.4f}", "2 - diameter * 0.12"], DARK, "metal", "", [0, 0, 45 + 90 * k]).part("screw", "screw", ["diameter * 0.06", "diameter * 0.06", 1], [f"diameter * {0.468 * math.cos(a):.4f}", f"{mid} + diameter * {0.468 * math.sin(a):.4f}", 4.4], STEEL, "metal")
    b.rod("plate", "diameter * 0.74", 1.6, [0, mid, "1 - diameter * 0.24"], DARK, "metal", axis="z").rod("magnet", "diameter * 0.58", "diameter * 0.16", [0, mid, "-diameter * 0.33"], "#5d646d", axis="z").rod("yoke", "diameter * 0.54", 2, [0, mid, "-diameter * 0.42"], STEEL, "metal", axis="z")
    return b.part("label", "print:-z 8 Ω  3 W", ["diameter * 0.36", "diameter * 0.16", 0.2], [0, mid, "-diameter * 0.42 - 1.1"], STEEL, "metal").box("tag", ["diameter * 0.2", 3, 1], [0, "diameter * 0.86", "-diameter * 0.1"], "#b8a468")


def camera(lenses: int = 1, color: str = GREEN) -> Body:
    b = Body().part("board", "pcb::4", [25 + 20 * (lenses - 1), 1.6, 24], [0, 14, 0], color, "gloss", turn=[90, 0, 0])
    for k in range(lenses):
        x = (k - (lenses - 1) / 2) * 20
        b.box("mount", [10, 10, 4], [x, 15, 2.9], BLACK, "gloss").rod("holder", 8.6, 3, [x, 15, 6], BLACK, "gloss", axis="z").rod("lens", 7.4, 4, [x, 15, 8.4], BLACK, "gloss", axis="z", shape="tube", wall=1.2).rod("glass", 5.2, 1, [x, 15, 8.9], "#26345f", "gloss", axis="z").rod("pupil", 2, 0.2, [x, 15, 9.5], "#050607", "gloss", axis="z")
    for k in range(4):
        b.part("smd", "smd", [1.6, 0.8, 0.9], [-9, 9.6 + 2.6 * k, 1.2], ("#c9a26a", BLACK)[k % 2], turn=[90, 0, 0])
    return b.box("ribbon", [16, 0.4, 24], [0, 3.6, -13], "#f4f6f8", "gloss").box("ribbon_blue", [16.1, 0.5, 4], [0, 3.6, -23.4], "#2f6fdf", "gloss").box("connector", [21, 4, 3.4], [0, 4.4, -2.5], BLACK).box("connector_bar", [21, 2, 1], [0, 3.4, -4.6], WHITE)


def tof() -> Body:
    b = Body().part("board", "pcb::", [18, 1.6, 25], [0, 12.5, 0], "#6b2fa0", "gloss", turn=[90, 0, 0]).box("chip", [6.4, 3, 1.4], [0, 15, 1.5], BLACK).rod("eye", 1.6, 0.3, [-1.8, 15, 2.3], "#7a1f2a", "gloss", axis="z").rod("eye", 1.6, 0.3, [1.8, 15, 2.3], "#2b3358", "gloss", axis="z")
    for x in (-1, 1):
        b.rod("hole", 4, 1.7, [x * 6.2, 21.6, 0], GOLD, "metal", axis="z", shape="tube", wall=0.7).rod("bore", 2.6, 1.66, [x * 6.2, 21.6, 0], "#0d0f12", axis="z").part("smd", "smd", [1.6, 0.8, 0.9], [x * 5.4, 13, 1.2], "#c9a26a", turn=[90, 0, 0]).part("smd", "smd", [1.6, 0.8, 0.9], [x * 5.4, 10.6, 1.2], BLACK, turn=[90, 0, 0])
    b.part("regulator", "ic::3", [2.8, 1.1, 2.8], [0, 9.4, 1.35], BLACK, turn=[90, 0, 0]).part("header", "header::6", [15.2, 8.6, 2.5], [0, 2, -2.2], BLACK, turn=[-90, 0, 0])
    return b.rod("ray", 1.2, 26, [-1.8, 15, 15.6], "#ff5f5f", "glass", axis="z", shape="cone", top=9)


def lidar() -> Body:
    b = Body(diameter=(70, 30, 160))
    b.rod("base", "diameter * 1.1", 10, [0, 5, 0], BLACK, "gloss").rod("base_top", "diameter * 1.02", 4, [0, 11.6, 0], DARK, "gloss").rod("gap", "diameter * 0.9", 3, [0, 14.4, 0], "#0d0f12").rod("head", "diameter", 21, [0, 26, 0], DARK, "gloss").rod("lid", "diameter * 0.96", 2, [0, 37.4, 0], BLACK, "gloss").rod("lid_ring", "diameter * 0.6", 0.4, [0, 38.5, 0], ALU, "metal", shape="tube", wall=1.4).part("name", "print:+y LIDAR|360°", ["diameter * 0.36", 0.2, "diameter * 0.2"], [0, 38.4, 0], BLACK, "gloss")
    b.box("window", ["diameter * 0.56", 13, "diameter * 0.12"], [0, 26, "diameter * 0.45"], "#2a1016", "gloss")
    for side in (-1, 1):
        b.rod("lens_ring", 12, 2, [f"{side} * diameter * 0.13", 26, "diameter * 0.51 + 0.6"], BLACK, "gloss", axis="z", shape="tube", wall=1.4).rod("lens", 9.4, 1.6, [f"{side} * diameter * 0.13", 26, "diameter * 0.51 + 0.6"], "#5a1f2a" if side < 0 else "#2b3a72", "gloss", axis="z")
    for k in range(3):
        a = math.tau * k / 3 + 0.5
        b.rod("foot", "diameter * 0.16", 5, [f"diameter * {0.58 * math.cos(a):.4f}", 2.5, f"diameter * {0.58 * math.sin(a):.4f}"], BLACK, "gloss").part("screw", "screw", [5, 5, 1.2], [f"diameter * {0.61 * math.cos(a):.4f}", 5.6, f"diameter * {0.61 * math.sin(a):.4f}"], STEEL, "metal", turn=[-90, 0, 0])
    return b.rod("cable", 4, 34, [0, 5, "-diameter * 0.55 - 15"], BLACK, "rubber", axis="z")


def microphone() -> Body:
    b = Body().ball("top", 36, [0, 108, 0], "#8d949c", "metal").rod("grille", 36, 24, [0, 96, 0], "#8d949c", "metal")
    for k in range(9):
        b.rod("mesh", 36.5, 0.7, [0, 86 + 2.8 * k, 0], "#4a5058", "metal", shape="tube", wall=0.7)
    for k in range(12):
        a = math.tau * k / 12
        b.box("wire", [0.7, 24, 0.7], [round(18.1 * math.cos(a), 3), 97, round(18.1 * math.sin(a), 3)], "#4a5058", "metal")
    return b.rod("ring", 38, 5, [0, 83, 0], GOLD, "metal").rod("body", 26, 58, [0, 52, 0], DARK, "gloss", shape="cone", top=34).box("switch", [5, 10, 3], [0, 62, 15.6], ALU, "metal").rod("plug", 20, 12, [0, 17, 0], STEEL, "metal").rod("stand", 9, 14, [0, 9, 0], DARK, "metal").rod("foot", 64, 5, [0, 2.5, 0], BLACK, "gloss")


def slider() -> Body:
    b = Body(length=(110, 50, 300))
    b.box("case", ["length", 11, 34], [0, 5.5, 0], DARK, "metal").box("plate", ["length * 0.98", 1, 32], [0, 11.4, 0], BLACK, "gloss").box("slot", ["length * 0.84", 0.3, 3], [0, 12, 0], "#050607").box("stem", [3, 6, 2], ["length * 0.14", 14, 0], STEEL, "metal").box("cap", [16, 8, 22], ["length * 0.14", 20, 0], ALU, "gloss").box("cap_top", [9, 3, 21], ["length * 0.14", 24.6, 0], ALU, "gloss").box("line", [1.4, 0.4, 21.2], ["length * 0.14", 26.2, 0], RED)
    for k in range(11):
        b.box("tick", [0.8, 0.3, 5 if k % 5 == 0 else 3], [f"length * {(k - 5) * 0.084:.4f}", 12, 9.4], WHITE)
        if k % 5 == 0:
            b.part("number", f"print:+y {k * 10}", [9, 0.1, 4], [f"length * {(k - 5) * 0.08:.4f}", 11.95, 13.6], BLACK)
    for side in (-1, 1):
        b.part("screw", "screw", [5, 5, 1], [f"{side} * length * 0.46", 12.3, 0], STEEL, "metal", turn=[-90, 0, 0])
    return b


def switch() -> Body:
    b = Body().box("case", [30, 14, 20], [0, 11, 0], "#2f6fdf", "gloss").box("bracket", [32, 1, 21], [0, 18.6, 0], STEEL, "metal").rod("nut", 15, 3, [0, 21, 0], STEEL, "metal", shape="prism", sides=6)
    for k in range(6):
        b.rod("thread", 9.4 if k % 2 else 8.6, 1, [0, 23 + k, 0], STEEL, "metal")
    for x in (-1, 0, 1):
        b.box("tab", [1, 8, 4], [x * 10, 2, 0], GOLD, "metal")
    return b.rod("collar", 7, 3, [0, 30, 0], STEEL, "metal").add("lever", "cone", [3.6, 22, ""], [4.4, 40, 0], STEEL, "metal", "", [0, 0, -22], top=6).ball("tip", 6.2, [8.6, 50.4, 0], STEEL, "metal")


def table() -> Body:
    return panel_screen("table")


def bus() -> Body:
    b = Body()
    for side, c in ((-1, YELLOW), (1, GREEN)):           # a twisted pair: each core is short pieces of its own winding line
        spots = [(6 * i - 57, 14 + 3 * side * math.sin(math.tau * i / 8), 3 * side * math.cos(math.tau * i / 8)) for i in range(20)]
        for (x0, y0, z0), (x1, y1, z1) in zip(spots, spots[1:]):
            long = math.dist((x0, y0, z0), (x1, y1, z1))
            b.add("strand", "cylinder", [5, round(long + 1.6, 3), ""], [round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3), round((z0 + z1) / 2, 3)], c, "rubber", "", [round(math.degrees(math.asin((z1 - z0) / long)), 2), 0, round(-math.degrees(math.atan2(x1 - x0, y1 - y0)), 2)])
    for x in (-1, 1):
        b.box("plug", [26, 18, 34], [x * 70, 14, 0], DARK, "gloss").box("shell", [10, 11, 26], [x * 87, 14, 0], STEEL, "metal").box("flange", [2, 15, 40], [x * 83, 14, 0], STEEL, "metal")
        for z in (-1, 1):
            b.rod("jackscrew", 5, 8, [x * 57, 14, z * 14.5], STEEL, "metal", axis="x").rod("post", 3, 8, [x * 88, 14, z * 17], STEEL, "metal", axis="x")
        for k in range(9):
            b.rod("contact", 1.4, 0.6, [x * 92.1, 16 if k < 5 else 12, (k - 2) * 4 if k < 5 else (k - 6.5) * 4], "#0d0f12", axis="x")
    return b


def radio() -> Body:
    b = pcb(34, 26, "#1b4b8a").part("shield", "print:+y 2.4 GHz", [16, 3, 15], [-6, 8.1, -2], ALU, "metal").rod("socket", 7, 8, [13, 10.6, -7], GOLD, "metal", shape="prism", sides=6).rod("socket_thread", 5.4, 5, [13, 16, -7], GOLD, "metal").rod("knurl", 9, 8, [13, 20, -7], BLACK, "gloss").rod("antenna", 9, 42, [13, 45, -7], BLACK, "rubber", shape="cone", top=7).ball("antenna_tip", 7, [13, 66, -7], BLACK, "rubber").box("crystal", [6, 2, 3], [7, 7.6, 4], STEEL, "metal")
    for k in range(4):
        b.part("smd", "smd", [1.6, 0.8, 0.9], [4 + 3 * k, 7, 0.4], ("#c9a26a", BLACK)[k % 2])
    for k in range(3):
        b.add("wave", "tube", [22 + 14 * k, 1, ""], [13, 62, -7], "#4ad6ff", "gloss", "", [90, 0, 0], wall=1)
    return pins(b, 8, 11)


def gears() -> Body:
    b = Body().joint("angle", "turn", "z", [-24, 40, 0]).joint("second", "turn", "z", [36, 40, 0], drive="-angle * 24 / 16")
    wheel = {"module": 3, "inside": False}
    b.add("wheel", "gear", [78, 14, ""], [-24, 40, 0], "#8a93a0", "metal", "angle", [90, 0, 0], teeth=24, phase=0.0, **wheel).add("pinion", "gear", [54, 14, ""], [36, 40, 0], GOLD, "metal", "second", [90, 0, 0], teeth=16, phase=0.5, **wheel)
    for k in range(5):
        a = math.tau * k / 5
        b.rod("bore", 9, 14.3, [round(-24 + 20 * math.cos(a), 3), round(40 + 20 * math.sin(a), 3), 0], "#2b3036", "metal", "angle", "z")
    b.rod("hub", 22, 18, [-24, 40, 0.4], "#8a93a0", "metal", "angle", "z").rod("hub", 18, 18, [36, 40, 0.4], GOLD, "metal", "second", "z")
    b.rod("axle", 12, 34, [-24, 40, 0], STEEL, "metal", "angle", "z").rod("axle", 10, 34, [36, 40, 0], STEEL, "metal", "second", "z").box("plate", [140, 92, 5], [2, 46, -14], DARK, "gloss").box("foot", [140, 5, 40], [2, 2.5, 0], DARK, "gloss").rod("bearing", 24, 4, [-24, 40, -11], STEEL, "metal", axis="z", shape="tube", wall=5).rod("bearing", 20, 4, [36, 40, -11], STEEL, "metal", axis="z", shape="tube", wall=4)
    for x in (-62, 66):
        for y in (12, 84):
            b.part("screw", "screw", [6, 6, 2], [x, y, -10.6], STEEL, "metal")
    return b


def heat() -> Body:
    b = heatsink(Body(), 60, 50, 34, (0, 0), ALU, 8, 11).box("chip", [26, 4, 22], [0, 6, 0], BLACK).part("board", "pcb::4", [104, 2, 66], [8, 3, 0], GREEN, "gloss")
    b.rod("glass", 8, 62, [48, 40, 12], GLASS, "glass").rod("mercury", 3, 36, [48, 28, 12], RED, "gloss").ball("bulb", 11, [48, 9.5, 12], RED, "gloss").box("scale", [13, 58, 1.4], [48, 42, 7], WHITE, "gloss")
    for k in range(12):
        b.box("degree", [6 if k % 5 == 0 else 3, 0.6, 0.2], [44.4 if k % 5 == 0 else 43, 18 + 4.4 * k, 7.8], BLACK)
    return b


def circuit() -> Body:
    b = can_up(chip(pcb(60, 42, "#1f7a45", holes=4), 12, 6, (5, 0), 7, 2.4, mark="NE555"), 8, 12, (-18, -8))
    b.rod("resistor", 4.4, 10, [-14, 9.3, 10], "#d8b98a", "gloss", axis="x")
    for side in (-1, 1):
        b.rod("resistor_end", 5.2, 3.4, [-14 + side * 4.4, 9.3, 10], "#d8b98a", "gloss", axis="x").rod("resistor_leg", 0.8, 3, [-14 + side * 10, 8, 10], STEEL, "metal")
    for k, c in enumerate(("#7a4a21", BLACK, RED, GOLD)):
        b.rod("band", 4.6, 1.2, [-16.6 + 1.9 * k, 9.3, 10], c, "gloss", axis="x")
    b.rod("lead", 0.8, 20, [-14, 9.3, 10], STEEL, "metal", axis="x").part("coil", "coil", [11, 11, 6], [21, 10.6, -9], COPPER, "metal", turn=[90, 0, 0]).rod("core", 13, 1, [21, 7.2, -9], DARK).rod("core", 13, 1, [21, 14, -9], DARK).part("led", "led", [5, 8, 5], [-5, 10.6, -13], "#e2322b", "gloss")
    for k in range(5):
        b.part("smd", "smd", [2, 0.9, 1.2], [-2 + 4 * k, 7.05, 8], ("#c9a26a", BLACK)[k % 2])
    return screws(b, 2, (22, 15.6), GREEN)


def crate() -> Body:
    b = Body().box("case", [90, 56, 60], [0, 31, 0], "#5b6570", "gloss").box("lid", [91, 6, 61], [0, 61, 0], "#4a535d", "gloss").box("front", [78, 40, 1.4], [0, 32, 30.4], DARK, "gloss").box("led", [3, 3, 0.6], [32, 46, 31.3], "#39d353", "gloss").part("vents", "vents:-z:14", [60, 30, 0.4], [0, 34, -30], "#5b6570", "gloss").part("top_vents", "vents:+y:18", [70, 0.4, 30], [0, 64, 0], "#4a535d", "gloss")
    for side in (-1, 1):
        b.part("plug", "terminal::3", [44, 10, 12], [side * 49, 30, 0], GREEN, "gloss", turn=[90 * side, 90 * side, 0])
        for y in (16, 48):
            b.part("screw", "screw", [4, 4, 1.4], [side * 35, y, 31.6], STEEL, "metal")
        for z in (-1, 1):
            b.rod("foot", 10, 3, [side * 36, 1.5, z * 22], BLACK, "rubber")
    return b


def machine() -> Body:
    """Many parts as one: a motor drives a belt axis, a controller beside it."""
    b = Body()
    for z in (-34, 34):
        b.box("beam", [170, 16, 16], [0, 8, z], ALU, "metal").box("groove", [170.2, 4, 4], [0, 16, z], "#4a5058", "metal").box("groove", [170.2, 4, 0.8], [0, 8, z + (8 if z > 0 else -8)], "#4a5058", "metal")
    for x in (-77, 77):
        b.box("cross", [16, 16, 52], [x, 8, 0], ALU, "metal")
    b.box("rail", [120, 5, 9], [8, 18.6, 34], STEEL, "metal").box("rail", [120, 5, 9], [8, 18.6, -34], STEEL, "metal")
    for z in (-34, 34):
        b.box("shoe", [30, 9, 20], [20, 25, z], DARK, "gloss")
    b.box("carriage", [40, 6, 96], [20, 32.6, 0], "#2f6fdf", "gloss").box("head", [30, 44, 26], [20, 57, 18], "#e8872b", "gloss").part("spindle", "motor", [20, 20, 40], [20, 58, 41], DARK, "metal", turn=[90, 0, 0]).rod("tool", 6, 22, [20, 28, 41], STEEL, "metal")
    b.part("motor", "stepper::", [38, 34, 38], [-68, 34, 0], BLACK, "gloss", turn=[0, 0, 180]).rod("screw", 7, 132, [8, 24, 0], STEEL, "metal", axis="x")
    for k in range(40):
        b.rod("thread", 8, 1, [-52 + 3.2 * k, 24, 0], STEEL, "metal", axis="x")
    return b.box("cabinet", [26, 40, 34], [68, 37, -28], "#d9dde0", "gloss").part("display", "screen:green 24.0", [20, 10, 0.6], [68, 46, -10.8], BLACK, "gloss").part("stop", "knob", [10, 10, 8], [68, 30, -7], RED, "gloss")


def robot() -> Body:
    b = Body(upper=(90, 30, 300), fore=(80, 30, 300))
    b.joint("shoulder", "turn", "z", [0, 52, 0]).joint("elbow", "turn", "z", [0, "52 + upper", 0], rides="shoulder")
    paint = "#e8872b"
    b.rod("base", 74, 8, [0, 4, 0], DARK, "metal").rod("base_top", 58, 8, [0, 12, 0], DARK, "gloss", shape="cone", top=48).rod("column", 46, 18, [0, 24, 0], paint, "gloss").box("cheek", [38, 40, 12], [0, 46, -15], paint, "gloss")
    for k in range(6):
        a = math.tau * k / 6
        b.part("bolt", "screw", [6, 6, 2], [round(32.6 * math.cos(a), 3), 9, round(32.6 * math.sin(a), 3)], STEEL, "metal", turn=[-90, 0, 0])
    b.rod("joint_one", 36, 17, [0, 52, -1], DARK, "metal", "shoulder", "z").rod("joint_one_cap", 26, 4, [0, 52, 14], ALU, "metal", "shoulder", "z").rod("shoulder_round", 38, 18, [0, 52, 2], paint, "gloss", "shoulder", "z").box("upper_arm", [24, "upper", 16], [0, "52 + upper / 2", 2], paint, "gloss", "shoulder").box("upper_groove", [10, "upper * 0.5", 1], [0, "52 + upper / 2", 10.2], DARK, "", "shoulder")
    b.rod("elbow_round", 32, 18.4, [0, "52 + upper", 2], paint, "gloss", "shoulder", "z").part("elbow_motor", "motor", [24, 24, 26], [0, "52 + upper", -20], DARK, "metal", "shoulder", [0, 180, 0]).rod("joint_two", 26, 12, [0, "52 + upper", 15], DARK, "metal", "elbow", "z")
    b.box("fore_arm", ["fore", 17, 13], ["fore / 2", "52 + upper", 18], paint, "gloss", "elbow").rod("cable", 4, "fore * 0.8", ["fore / 2", "62 + upper", 18], BLACK, "rubber", "elbow", "x").rod("wrist", 18, 10, ["fore + 4", "52 + upper", 18], DARK, "metal", "elbow", "x").box("hand", [8, 30, 16], ["fore + 12", "52 + upper", 18], ALU, "metal", "elbow")
    for side in (1, -1):
        b.box("finger", [22, 5, 9], ["fore + 26", f"52 + {side * 10} + upper", 18], STEEL, "metal", "elbow").box("finger_pad", [12, 1.6, 9.4], ["fore + 30", f"52 + {side * 7} + upper", 18], BLACK, "rubber", "elbow")
    return b


def ultrasonic(across: float) -> Body:
    b = Body(diameter=(across, across / 2, across * 2)).joint("angle", "turn", "y")
    b.rod("housing", "diameter", 14, [0, 7, 0], ALU, "metal").rod("stator", "diameter * 0.9", 3, [0, 15.4, 0], GOLD, "metal")
    for k in range(36):                                  # the teeth of the stator
        a = math.tau * k / 36
        b.box("tooth", ["diameter * 0.07", 2, "diameter * 0.04"], [f"diameter * {0.415 * math.cos(a):.4f}", 17.6, f"diameter * {0.415 * math.sin(a):.4f}"], GOLD, "metal", "", [0, -10 * k, 0])
    for k in range(4):
        a = math.tau * (k + 0.5) / 4
        b.rod("mount", "diameter * 0.08", 0.6, [f"diameter * {0.46 * math.cos(a):.4f}", 14.1, f"diameter * {0.46 * math.sin(a):.4f}"], BLACK)
    b.rod("rotor", "diameter * 0.94", 4, [0, 20.8, 0], DARK, "metal", "angle").rod("spring", "diameter * 0.4", 2, [0, 23.6, 0], STEEL, "metal", "angle").rod("shaft", 8, 22, [0, 34, 0], STEEL, "metal", "angle").box("mark", ["diameter * 0.2", 0.4, 3], ["diameter * 0.33", 23, 0], RED, "", "angle")
    return b.wires("rwkg", [0, 5, -across / 2], 3, 24)


def fan_motor() -> Body:
    b = Body(size=(80, 40, 200)).joint("angle", "turn", "z", [0, "size / 2", 0])
    mid = "size / 2"
    b.rod("ring", "size * 0.98", 20, [0, mid, 0], DARK, "gloss", axis="z", shape="tube", wall="size * 0.03")
    for z in (-10.5, 10.5):                              # a square plate in front and behind, pillars between
        b.part("frame", "plate::93", ["size", "size", 4], [0, mid, z], DARK, "gloss")
    for x in (-1, 1):
        for y in (0, 1):
            at = [f"{x} * size * 0.42", f"size * {0.08 + 0.84 * y:.2f}"]
            for z in (-10.5, 10.5):
                b.rod("hole", "size * 0.055", 4.2, [*at, z], "#050607", axis="z")
            b.rod("pillar", "size * 0.1", 18, [*at, 0], DARK, "gloss", axis="z", shape="tube", wall="size * 0.02")
    for k in range(4):
        a = math.tau * (k + 0.5) / 4
        b.box("strut", ["size * 0.34", 3, 3], [f"size * {0.32 * math.cos(a):.4f}", f"{mid} + size * {0.32 * math.sin(a):.4f}", -10.6], DARK, "gloss", "", [0, 0, 45 + 90 * k])
    return b.rod("motor", "size * 0.36", 4, [0, mid, -10.4], DARK, "gloss", axis="z").part("label", "print:-z FAN 12 V", ["size * 0.24", "size * 0.16", 0.2], [0, mid, -12.5], WHITE).part("wheel", "fan::9", ["size * 0.91", "size * 0.91", 19], [0, mid, 1.8], "#8a5a3c", "gloss", "angle").wires("ykr", [20, 5, -12], 2.4, 22)


def belt(one: float, two: float, centres: float, wide: float, color: str = BLACK, teeth: bool = True) -> Body:
    """Two pulleys with a belt round them; a mark on each shows how it turns."""
    b = Body(small=(one, one / 2, one * 3), large=(two, two / 2, two * 3), centres=(centres, centres * 0.7, centres * 4), width=(wide, wide / 2, wide * 4))
    high = "large / 2 + 6"
    b.joint("motor_angle", "turn", "z", [0, high, 0]).joint("load_angle", "turn", "z", ["centres", high, 0])
    b.box("plate", ["centres + (small + large) / 2 + 12", 4, "width + 14"], ["centres / 2 + (large - small) / 4", 2, "-width / 2 - 6"], DARK, "gloss")
    for name, at, across, rides in (("small", 0, "small", "motor_angle"), ("large", "centres", "large", "load_angle")):
        b.box("stand", ["small * 0.8", high, 4], [at, "(large / 2 + 6) / 2 + 0.2", "-width / 2 - 8"], DARK, "gloss").rod("bearing", "small * 0.8", 6, [at, high, "-width / 2 - 8"], STEEL, "metal", axis="z")
        b.rod("axle", "small * 0.35", "width + 20", [at, high, "-width * 0.2"], STEEL, "metal", rides, "z").rod("hub", "small * 0.7", 3, [at, high, "width / 2 + 2.6"], ALU, "metal", rides, "z")
        b.rod("pulley", across, "width", [at, high, 0], ALU, "metal", rides, "z")
        b.rod("rim", f"{across} + small * 0.24", 1.2, [at, high, "width / 2 + 0.6"], ALU, "metal", rides, "z").rod("rim", f"{across} + small * 0.24", 1.2, [at, high, "-width / 2 - 0.6"], ALU, "metal", rides, "z")
        if name == "large":
            for k in range(5):
                a = math.tau * (k + 0.5) / 5
                b.rod("lightening", "large * 0.19", 0.2, [f"centres + large * {0.3 * math.cos(a):.4f}", f"{high} + large * {0.3 * math.sin(a):.4f}", "width / 2 + 1.25"], "#2b3036", "", rides, "z")
        b.box("mark", [f"{across} * 0.07", f"{across} * 0.22", 0.3], [at, f"{high} + {across} * 0.36", "width / 2 + 1.35"], RED, rides=rides)
        b.rod("round", f"{across} + 3", "width * 0.9", [at, high, 0], color, "rubber", axis="z", shape="tube", wall=1.5)
    lean = "deg(asin((large - small) / 2 / centres))"
    for side in (1, -1):                                 # the spans touch both pulleys
        b.box("span", ["centres * cos(asin((large - small) / 2 / centres))", 1.5, "width * 0.9"], [f"centres / 2 - (large - small) / 2 / centres * (small + large + 1.5) / 4", f"{high} + {side} * ((small + large + 1.5) / 4) * cos(asin((large - small) / 2 / centres))", 0], color, "rubber", turn=[0, 0, f"{side} * {lean}"])
    return b


def belt_axis() -> Body:
    b = Body(length=(300, 120, 1500), pulley=(12.7, 8, 40), width=(6, 4, 30))
    high = 30
    b.joint("motor_angle", "turn", "z", [0, high, 0]).joint("position", "slide", "x", [0, 0, 0], low=0, high="length - 90")
    b.box("rail", ["length + 60", 10, 20], ["length / 2", 5, -8], ALU, "metal").box("groove", ["length + 60.4", 3, 0.6], ["length / 2", 5, 2], "#4a5058", "metal").box("guide", ["length - 24", 4, 9], ["length / 2", 12.2, -8], STEEL, "metal")
    b.part("motor", "stepper:STEPPER", [42, 34, 42], [0, high, -30], BLACK, "gloss", turn=[90, 0, 0]).box("bracket", [46, 46, 3], [0, high, -11.4], DARK, "metal").box("idler_stand", [12, 30, 4], ["length", 25, -9], DARK, "metal")
    for x in (-19, 19):
        for y in (-19, 19):
            b.part("screw", "screw", [5, 5, 2], [x, high + y, -8.9], STEEL, "metal")
    b.rod("shaft_part", 5, 26, [0, high, 0], STEEL, "metal", "motor_angle", "z").rod("pulley", "pulley", "width + 2", [0, high, 0], ALU, "metal", "motor_angle", "z").rod("idler", "pulley", "width + 2", ["length", high, 0], STEEL, "metal", axis="z").part("idler_screw", "screw", [6, 6, 3], ["length", high, "width / 2 + 2.4"], DARK, "metal")
    for at, rides in ((0, "motor_angle"), ("length", "")):
        for side in (1, -1):
            b.rod("rim", "pulley + 5", 1, [at, high, f"{side} * (width / 2 + 0.6)"], ALU, "metal", rides, "z")
        b.rod("round", "pulley + 2.8", "width * 0.98", [at, high, 0], BLACK, "rubber", axis="z", shape="tube", wall=1.4)
    b.box("mark", [1.6, "pulley * 0.4", 0.4], [0, f"{high} + pulley * 0.25", "width / 2 + 1.3"], RED, rides="motor_angle")
    for side in (1, -1):
        b.box("belt", ["length", 1.4, "width"], ["length / 2", f"{high} + {side} * (pulley / 2 + 0.7)", 0], BLACK, "rubber")
    b.box("carriage", [50, 30, 6], [45, 34, 9], "#e8872b", "gloss", "position").box("carriage_top", [50, 6, 34], [45, 46, -4], "#e8872b", "gloss", "position").box("shoe", [46, 7, 24], [45, 17, -8], DARK, "gloss", "position").box("clamp", [22, 12, 4], [45, 42, 4], DARK, "gloss", "position").box("back", [50, 30, 3], [45, 29, -22], "#e8872b", "gloss", "position")
    for x in (-18, 18):
        for y in (24, 44):
            b.part("carriage_screw", "screw", [5, 5, 2], [45 + x, y, 13], STEEL, "metal", "position")
    return b.rod("nozzle_body", 14, 16, [45, 32, 20], DARK, "metal", "position").rod("nozzle", 3, 7, [45, 20.6, 20], GOLD, "metal", "position", shape="cone", top=9)


def mast(b: Body, high: float) -> Body:
    """What an antenna stands on: a foot, a post and the box with the drive, up to ``high``."""
    b.rod("foot", 420, 16, [0, 8, 0], DARK, "metal").rod("post", 110, high - 190, [0, 16 + (high - 190) / 2, 0], "#e4e8eb", "gloss").rod("collar", 170, 24, [0, 27, 0], "#c3c9cf", "metal")
    for k in range(6):
        b.part("bolt", "screw", [24, 24, 12], [170 * math.cos(math.tau * k / 6), 18, 170 * math.sin(math.tau * k / 6)], STEEL, "metal", turn=[-90, 0, 0])
    b.box("drive_box", [230, 130, 230], [0, high - 110, 0], "#e4e8eb", "gloss").box("drive_door", [170, 90, 4], [0, high - 110, 116], "#c3c9cf", "gloss").part("sign", "print:+z AZIMUTH DRIVE", [120, 20, 1], [0, high - 90, 118.6], "#c3c9cf")
    return b.rod("cable", 22, high - 200, [70, (high - 200) / 2 + 13, 40], BLACK, "rubber")


def dish(round_one: bool = False) -> Body:
    """A reflector on a turntable; ``angle`` turns it, ``elevation`` tilts it. It looks to the back, which is north."""
    b = Body(width=(1200, 200, 6000), tall=(1200 if round_one else 300, 60, 6000), focus=(0.4, 0.25, 1))
    b.joint("angle", "turn", "y", [0, 0, 0], reverse=True).joint("elevation", "turn", "x", [0, 1000, 0], low=-10, high=90, rides="angle")
    mast(b, 860)
    b.rod("turntable", 210, 26, [0, 829, 0], STEEL, "metal", "angle").box("mark", [16, 6, 40], [0, 845, -80], RED, rides="angle")
    for side in (-1, 1):
        b.box("fork", [22, 170, 90], [side * 74, 925, 20], "#e4e8eb", "gloss", "angle").rod("pivot", 44, 34, [side * 78, 1000, 0], STEEL, "metal", "angle", "x")
    b.box("hub", [118, 90, 90], [0, 1000, -10], "#c3c9cf", "metal", "elevation").rod("neck", 80, 60, [0, 1000, -60], "#c3c9cf", "metal", "elevation", "z").box("receiver", [104, 70, 60], [0, 1000, 60], DARK, "gloss", "elevation")
    b.box("rib", ["width * 0.62", 14, 26], [0, 1000, -76], "#c3c9cf", "metal", "elevation")
    deep = "width / (16 * focus)"
    b.part("reflector", "reflector", ["width", "tall", deep], [0, 1000, f"-90 - {deep} / 2"], "#f3f5f6", "gloss", "elevation")
    far = "-90 - width * focus"
    b.rod("feed", "width * 0.05", "width * 0.07", [0, 1000, f"{far} - width * 0.035"], GOLD, "metal", "elevation", "z", shape="cone", top="width * 0.028")
    b.box("feed_arm", ["width * 0.016", "width * 0.022", "width * focus"], [0, "1000 - width * 0.03", "-90 - width * focus / 2"], "#c3c9cf", "metal", "elevation")
    b.model["beam"] = {"rides": "elevation", "at": [0, 1000, -300], "reach": 2600}
    b.model["shown"] = {"angle": 150, "elevation": 12}   # in a picture one sees it from the front
    return b


def _antenna(shape: str) -> Body:
    """One of the ready antennas for radio, as the antenna builder has it."""
    from ...rf.design import ownantenna
    from .antennabody import body
    b = Body()
    b.model = body(ownantenna.start(shape, 2450.0 if shape == "patch" else 433.0))
    return b


def array_panel() -> Body:
    """A beam-forming array on a mast that need not turn; ``angle`` and ``panel_elevation`` move the panel, never the beam in it."""
    b = Body(width=(480, 60, 4000), tall=(260, 40, 4000))
    b.joint("angle", "turn", "y", [0, 0, 0], reverse=True).joint("panel_elevation", "turn", "x", [0, 1000, 0], low=-90, high=90, rides="angle")
    mast(b, 860)
    b.rod("turntable", 180, 26, [0, 829, 0], STEEL, "metal", "angle")
    for side in (-1, 1):
        b.box("fork", [18, 170, 70], [side * 64, 925, 20], "#e4e8eb", "gloss", "angle").rod("pivot", 40, 30, [side * 68, 1000, 0], STEEL, "metal", "angle", "x")
    b.box("hub", [104, 80, 60], [0, 1000, -4], "#c3c9cf", "metal", "panel_elevation").part("cooler", "fins::14", ["width * 0.9", 30, "tall * 0.86"], [0, 1000, -40], DARK, "metal", "panel_elevation", [90, 0, 0])
    b.box("housing", ["width", "tall", 34], [0, 1000, -72], "#e4e8eb", "gloss", "panel_elevation").part("elements", "patches::16", ["width * 0.96", "tall * 0.93", 4], [0, 1000, -91], "#1f5d45", "gloss", "panel_elevation")
    b.model["beam"] = {"rides": "panel_elevation", "at": [0, 1000, -95], "reach": 2600}
    b.model["shown"] = {"angle": 160, "panel_elevation": 10}
    return b


def flying(what: str, size: Place, color: str) -> Body:
    """A target of the radar, that its own pins carry about; it stands where it is on the map, not beside the other bodies."""
    b = Body()
    b.joint("x", "slide", "x").joint("z", "slide", "z", rides="x").joint("y", "slide", "y", rides="z").joint("heading", "turn", "y", reverse=True, rides="y")
    b.part("body", what, size, [0, 0, 0], color, "gloss", "heading")
    b.model["over"] = True
    return b


def cryocooler() -> Body:
    """Cold head: motor on top, flange, two tubes to the first stage and two to the second."""
    b = Body()
    b.rod("motor", 110, 130, [0, 440, 0], "#2b5f8a", "gloss").rod("flange", 230, 18, [0, 365, 0], STEEL, "metal").rod("first", 150, 14, [0, 190, 0], COPPER, "metal").rod("second", 90, 16, [0, 20, 0], COPPER, "metal")
    for side in (-1, 1):
        b.rod("tube", 48, 160, [side * 38, 277, 0], STEEL, "metal").rod("tube_thin", 26, 156, [side * 24, 106, 0], STEEL, "metal").rod("hose", 22, 120, [side * 34, 470, 90], DARK, "rubber", axis="z")
    return b


def coldplate() -> Body:
    b = Body()
    b.rod("plate", 200, 12, [0, 40, 0], GOLD, "metal").box("sample", [40, 26, 40], [0, 59, 0], COPPER, "metal").box("strap", [24, 40, 4], [0, 20, 60], COPPER, "metal")
    for k in range(8):
        b.part("bolt", "screw", [10, 10, 5], [84 * math.cos(math.tau * k / 8), 47, 84 * math.sin(math.tau * k / 8)], STEEL, "metal", turn=[-90, 0, 0])
    return b


def dilution_fridge() -> Body:
    """The five gold plates, each smaller, with their posts and lines."""
    b = Body()
    for k, (across, high) in enumerate(((440, 900), (390, 720), (340, 540), (290, 400), (250, 250))):
        b.rod("plate", across, 14, [0, high, 0], GOLD, "metal")
        if k < 4:
            low = (720, 540, 400, 250)[k]
            for q in range(3):
                b.rod("post", 12, high - low, [across * 0.34 * math.cos(math.tau * q / 3), (high + low) / 2, across * 0.34 * math.sin(math.tau * q / 3)], WHITE, "gloss")
            for q in range(6):
                b.rod("line", 4, high - low, [-60 + 24 * q, (high + low) / 2, across * 0.2], STEEL, "metal")
    return b.rod("chamber", 90, 70, [0, 292, 0], "#c3c9cf", "metal").rod("can", 90, 170, [0, 158, 0], COPPER, "metal")


def dewar() -> Body:
    b = Body()
    b.rod("vessel", 460, 640, [0, 340, 0], STEEL, "metal").rod("shoulder", 460, 110, [0, 715, 0], STEEL, "metal", shape="cone", top=200).rod("neck", 110, 120, [0, 825, 0], STEEL, "metal").rod("cap", 140, 24, [0, 895, 0], "#2b5f8a", "gloss")
    return b.rod("valve", 26, 90, [80, 850, 0], GOLD, "metal", axis="x").rod("foot", 420, 20, [0, 10, 0], DARK, "rubber")


def vacuum_pump() -> Body:
    b = Body()
    b.rod("chamber", 300, 300, [0, 330, 0], STEEL, "metal").rod("lid", 340, 18, [0, 489, 0], STEEL, "metal").rod("turbo", 140, 150, [0, 100, 0], ALU, "metal").rod("neck", 160, 14, [0, 178, 0], STEEL, "metal")
    return b.box("drive", [90, 60, 60], [0, 60, 90], DARK, "gloss").rod("gauge", 34, 110, [190, 360, 0], "#e4e8eb", "gloss", axis="x")


def cold_strap() -> Body:
    """Two copper blocks with braids between them."""
    b = Body()
    for side in (-1, 1):
        b.box("block", [26, 14, 40], [side * 50, 8, 0], COPPER, "metal").rod("bolt", 7, 5, [side * 50, 17.4, 0], STEEL, "metal")
    for k in range(5):
        b.rod("braid", 5, 74, [0, 8, -14 + 7 * k], "#c98a55", "metal", axis="x")
    return b


def cryo_sensor() -> Body:
    """A diode in its little gold can on a copper bobbin, with four wires."""
    b = Body()
    b.rod("bobbin", 14, 5, [0, 2.5, 0], COPPER, "metal").rod("can", 8, 4, [0, 7.1, 0], GOLD, "metal").rod("screw", 3, 1.4, [0, 9.7, 0], STEEL, "metal")
    return b.wires("rkgw", [0, 3, -7], 2.2, 24, 1)


def oxygen_monitor() -> Body:
    """The warning box at the door of a room with helium in it."""
    b = Body()
    b.box("housing", [120, 160, 40], [0, 90, 0], "#e4e8eb", "gloss").box("display", [84, 40, 2], [0, 130, 20.6], BLACK, "gloss").box("bar", [60, 12, 1], [0, 130, 22], "#4fe08a", "glow")
    return b.rod("sensor", 30, 14, [-28, 70, 26.6], DARK, "metal", axis="z").rod("horn", 30, 10, [28, 70, 24.6], "#d0312d", "gloss", axis="z").rod("lamp", 26, 26, [0, 183, 0], "#e67e22", "glass")


def phantom() -> Body:
    """The bottle of water that stands in for a patient, in its coil."""
    b = Body()
    b.rod("bottle", 160, 300, [0, 130, 0], "#8fc7e8", "glass", axis="z").rod("cap", 60, 24, [0, 130, 162.5], WHITE, "gloss", axis="z")
    for z in (-110, 110):
        b.rod("coil_ring", 230, 22, [0, 130, z], WHITE, "gloss", axis="z", shape="tube", wall=16)
    for k in range(8):
        a = math.tau * (k + 0.5) / 8
        b.rod("rung", 9, 196, [107 * math.cos(a), 130 + 107 * math.sin(a), 0], COPPER, "metal", axis="z")
    return b.box("cradle", [120, 14, 260], [0, 7, 0], DARK, "gloss")


def mri_magnet() -> Body:
    """The scanner: a ring of covers with the table in its bore and the cold head on top."""
    b = Body()
    b.rod("cover", 1880, 1500, [0, 980, 0], "#eef1f3", "gloss", axis="z", shape="tube", wall=490).rod("rim", 1000, 1520, [0, 980, 0], "#8fb7d3", "gloss", axis="z", shape="tube", wall=40)
    return b.box("foot", [1300, 160, 1200], [0, 80, 0], "#c3c9cf", "gloss").box("table", [440, 60, 1900], [0, 790, 900], WHITE, "gloss").rod("cold_head", 170, 260, [0, 1990, -300], "#2b5f8a", "gloss")


LOOKS: dict[str, Callable[[], Body]] = {
    "cryocooler": cryocooler, "coldplate": coldplate, "dilution": dilution_fridge, "dewar": dewar, "vacuum": vacuum_pump, "mrimagnet": mri_magnet,
    "strap": cold_strap, "cryosensor": cryo_sensor, "oxygen": oxygen_monitor, "phantom": phantom,
    **{f"antenna_{k}": (lambda k=k: _antenna(k)) for k in ("dipole", "ground_plane", "yagi", "helix", "patch")},
    "dish": dish, "radar_dish_round": lambda: dish(True), "array": array_panel, "aircraft": lambda: flying("aircraft", [420, 110, 460], "#eef1f3"), "ship": lambda: flying("ship", [90, 110, 420], "#2b3a55"), "ppi": lambda: panel_screen("radar", 150, 140),
    "pack_bga": lambda: package(17, 17, 1.6, balls=12), "pack_qfp": lambda: package(10, 10, 1.4, sides=4, legs=12), "pack_soic": lambda: package(5, 4, 1.5, legs=4), "pack_tsop": lambda: package(12, 18.4, 1, legs=16),
    "breakout": breakout, "belt_gt2": lambda: belt(12.7, 38.2, 100, 6), "belt_flat": lambda: belt(20, 60, 120, 8, "#7a4a21"), "belt_v": lambda: belt(63, 160, 350, 13), "belt_axis": belt_axis,
    "mover_dc_130": lambda: can(20.4, 25, 2), "mover_dc_385": lambda: can(27.7, 38, 2.3, cap=BLACK), "mover_tt_gear": tt_gear, "mover_coreless_8520": coreless, "mover_vibration_coin": coin,
    "mover_servo_sg90": lambda: servo((22.8, 22.5, 12.2), "#2f6fdf"), "mover_servo_mg996r": lambda: servo((40.7, 38, 19.7), "#24282e", BLACK, metal=True), "mover_servo_fs90r": lambda: servo((23.2, 22, 12.5), "#2b2f36", WHITE, True),
    "mover_servo_bus": bus_servo, "mover_stepper_28byj": geared_stepper, "mover_stepper_nema17": stepper, "mover_outrunner_2212": outrunner, "mover_gimbal_2804": gimbal, "mover_linear_12v": linear_actuator,
    "mover_solenoid": solenoid, "mover_pump": pump, "mover_valve": lambda: valve("#e9ecee", "gloss"), "mover_valve_direct": lambda: valve("#c9a24a", "metal"), "mover_single_phase": lambda: finned(140, 200, "#2b5f8a", True),
    "mover_three_phase": lambda: finned(140, 210, "#5f7f8c"), "mover_servo_400w": servo_motor, "mover_brake": brake, "mover_tank": tank,
    "driver_irfz44n": lambda: to220("IRFZ44N"), "driver_irlz44n": lambda: to220("IRLZ44N"), "driver_ao3400": sot23, "driver_l298n": l298n, "driver_tb6612": lambda: small_module(20.5, 20.5, RED, mark="TB6612"), "driver_drv8833": lambda: small_module(18.5, 16, "#1b4b8a", (4, 4), 6, mark="DRV8833"),
    "driver_drv8871": lambda: screws(screws(pins(chip(pcb(24, 20, "#1b4b8a"), 5, 4, (0, -1)), 4, -8.4), 2, (-6, 6), "#2f7fdb"), 2, (6, 6), "#2f7fdb"), "driver_bts7960": bts7960, "driver_uln2003": uln2003, "driver_a4988": lambda: stepstick(RED), "driver_drv8825": lambda: stepstick("#6b2fa0"),
    "driver_esc_30a": esc, "driver_simplefoc": simplefoc, "driver_relay_5v": relay, "driver_contactor": contactor, "driver_overload": overload, "driver_vfd": vfd, "driver_vfd_master": plc, "driver_servo_drive": servo_drive, "driver_pump_guard": plc,
    "supply_bench": bench, "supply_usb": lambda: charger(True), "supply_wall_12v": lambda: charger(False), "supply_psu_24v": psu_24v, "supply_lipo_3s": lambda: lipo(3), "supply_lipo_1s": lambda: lipo(1), "supply_18650_2s": lambda: holder(2, 18.4, 65, "#2f9e6e", WHITE),
    "supply_aa_4": lambda: holder(4, 14.5, 50.5, "#24282e", COPPER), "supply_9v_block": block_9v, "supply_lead_12v": lead_battery, "supply_buck_5v": buck, "supply_7805": lambda: to220("7805"), "supply_mains_230": socket_230, "supply_mains_400": socket_400, "supply_esp32": esp32,
    # motors and sensors that are known by their kind
    "motor_gear": lambda: geared(25, 30), "motor_coreless": lambda: can(16, 32, 2, BLACK, BLACK), "motor_small": lambda: outrunner(28, 20, 90), "motor_square": servo_motor, "motor_fan": fan_motor, "motor_large": lambda: finned(200, 300, "#5f7f8c"), "motor_ring": lambda: ultrasonic(60),
    "encoder": encoder, "encoder_chip": encoder_chip, "encoder_scale": linear_scale,
    # by the sign of their box
    "chip": program, "mcu": lambda: devboard("#1d6fa5"), "board": lambda: devboard("#1c6b3c"), "circuit": circuit, "thermo": heat, "wave": generator, "table": table, "bus": bus, "radio": radio, "gear": gears, "slider": slider, "switch": switch, "mic": microphone,
    "scope": scope, "meter": meter, "logic": lambda: panel_screen("logic"), "xy": lambda: panel_screen("xy"), "gauge": gauge, "led": led, "leds": led_matrix, "terminal": lambda: panel_screen("terminal"), "lcd": lcd, "speaker": speaker, "camera": camera,
    "tof": tof, "lidar": lidar, "box": crate, "machine": machine, "robot": robot}
ICONS = {"servo": "mover_servo_mg996r", "motor": "mover_dc_385"}
_OF = {"mover_bus_master": "chip", "driver_direction": "chip", "driver_ramp": "chip", "rc_servo": "mover_servo_mg996r", "drivetrain": "mover_tt_gear", "dc_motor_rl": "mover_dc_385", "h_bridge": "driver_l298n", "led_array": "leds", "motor_dc": "mover_dc_385",
       "motor_pmsm": "motor_square", "motor_bldc": "mover_outrunner_2212", "motor_induction": "mover_three_phase", "motor_vibration": "mover_vibration_coin", "motor_ultrasonic": "motor_ring", "motor_dc_130_3v": "mover_dc_130", "motor_dc_385_12v": "mover_dc_385",
       "motor_dc_gearmotor_25mm_12v": "motor_gear", "motor_dc_coreless_16mm_12v": "motor_coreless", "motor_pmsm_servo_400w": "motor_square", "motor_pmsm_gimbal_12v": "mover_gimbal_2804", "motor_pmsm_ipm_48v_2kw": "motor_large", "motor_bldc_2205_2300kv": "motor_small",
       "motor_bldc_42mm_24v": "motor_square", "motor_bldc_fan_12v": "motor_fan", "motor_induction_5_5kw_4p_400v_vf": "motor_large", "motor_lra_coin_175hz": "mover_vibration_coin", "motor_lra_x_axis_150hz": "mover_vibration_coin", "motor_erm_cylinder_3v": "motor_coreless",
       "encoder_absolute_14bit": "encoder_chip", "encoder_absolute_12bit": "encoder_chip", "encoder_hall_bldc_4pp": "encoder_chip", "encoder_gearmotor_hall_11": "motor_gear", "encoder_linear_scale_5um": "encoder_scale"}
_STARTS = (("motor_induction", "mover_three_phase"), ("motor_erm", "mover_vibration_coin"), ("motor_usm", "motor_ring"), ("encoder_", "encoder"))
MOVES = ("Actuators", "Motors", "Belts", "Radar and antennas")                          # the categories whose parts bring their body to the 3-D view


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
    """Moves a new 3-D body to the right of those that are there; one that is ``over`` the map stays there."""
    if node["settings"].get("model", {}).get("over"):
        return
    others = [n for n in others if not (n.get("settings") or {}).get("model", {}).get("over")] if node["kind"] == "scene" else others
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
    from .antennabody import body
    antennas = {row["doc"]["antenna"]["shape"]: body(row["doc"]["antenna"]) for row in machines.starts()["antenna"]}
    from ..imaging.detectorpart import body as detector
    detectors = {row["doc"]["detector"]["module"]: detector(row["doc"]["detector"]) for row in machines.starts()["detector"]}
    return {"looks": {key: _made(key) for key in LOOKS}, "mechanisms": starts, "antennas": antennas, "detectors": detectors}
