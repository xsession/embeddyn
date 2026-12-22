"""The 3-D model of a board: its picture (``DevBoard.panel``) with the height of everything on it.

:func:`model` turns the shapes of the picture into boxes and cylinders, as ``arduino_parts.py`` has them: millimetres, y up,
the board's underside on y = 0, centred in x and z, the top edge of the picture at the back. What is flat (silkscreen, pads,
the photo) is not in the list: the viewer (gui/static/board3d.js) and :func:`glb` put the picture itself on the board and on
the tops of its parts. ``live``: which shape of the picture a piece belongs to, so LEDs light and motors turn in 3-D too.
``skin``: the piece shows the picture on its top."""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any

THICK = 1.6
PITCH = 2.54
BLACK, STEEL, GOLD, LIGHT, SMD = "#1a1b1e", "#c4c8cc", "#d4a94a", "#f0efe8", "#b9a98c"
PLUGS = {"micro": 2.7, "mini": 3.9, "c": 3.2, "b": 10.9}

Prim = dict[str, Any]


class _Maker:
    """Pieces at places of the picture."""

    def __init__(self, width: float, height: float, bare: bool = False) -> None:
        self.width, self.height, self.prims, self.bare = width, height, [], bare

    def add(self, kind: str, s: dict[str, Any], size: tuple[float, float, float], at: tuple[float, float] = (0, 0), base: float = 0.0,
            color: str = BLACK, **extra: Any) -> None:
        """A piece ``size`` (along x, up, along y) whose foot is ``at`` mm from the shape's middle and ``base`` over the board."""
        turn = math.radians(float(s.get("turn") or 0))
        x = s["x"] + at[0] * math.cos(turn) - at[1] * math.sin(turn)
        y = s["y"] + at[0] * math.sin(turn) + at[1] * math.cos(turn)
        on_board = 0 <= s["x"] <= self.width and 0 <= s["y"] <= self.height
        base += float(s.get("lift") or 0.0)                 # on a module: over the module's board
        prim = {"t": kind, "s": [round(v, 3) for v in size], "p": [round(x - self.width / 2, 3), round((THICK if on_board and not self.bare else 0) + base + size[1] / 2, 3), round(y - self.height / 2, 3)], "c": color, **extra}
        if turn:
            tilt = prim.get("r") or [0, 0, 0]
            prim["r"] = [tilt[0], -float(s["turn"]) if not tilt[0] else 0, tilt[2]]
        self.prims.append(prim)

    def box(self, s: dict[str, Any], w: float, h: float, d: float, color: str, at: tuple[float, float] = (0, 0), base: float = 0.0, **extra: Any) -> None:
        self.add("box", s, (w, h, d), at, base, color, **extra)

    def cyl(self, s: dict[str, Any], d: float, h: float, color: str, at: tuple[float, float] = (0, 0), base: float = 0.0, **extra: Any) -> None:
        self.add("cyl", s, (d, h, d), at, base, color, **extra)


def _corner(s: dict[str, Any]) -> dict[str, Any]:
    """A shape given by its corner, by its middle instead."""
    return {**s, "x": s["x"] + s["w"] / 2, "y": s["y"] + s["h"] / 2}


def _size(s: dict[str, Any], w: float, h: float) -> tuple[float, float]:
    return float(s.get("w") or w), float(s.get("h") or h)


def _rect(m: _Maker, s: dict[str, Any], live: int) -> None:
    w, h = s["w"], s["h"]
    tall = s.get("z")
    if tall is None:                                       # drawn without a height: the usual one of a part that large
        area = w * h
        tall = 0.0 if area < 0.8 else 0.6 if area < 8 else 2.6 if area < 110 else 0.0
    if tall:
        m.box(_corner(s), w, tall, h, s.get("fill") or SMD, skin=True)


def _chip(m: _Maker, s: dict[str, Any], live: int) -> None:
    across, side = s.get("pins") or (0, 0)
    through = s.get("pitch", 0) >= 2.5                     # a DIP stands on its legs
    tall = 3.6 if through else 1.2 if max(s["w"], s["h"]) > 4 else 0.9
    long = min(1.0, s["w"] * 0.22)
    if across:
        m.box(s, across * s["pitch"], 0.25, s["h"] + 2 * long, STEEL, skin=True)
    if side:
        m.box(s, s["w"] + 2 * long, 0.25, side * s["pitch"], STEEL, skin=True)
    m.box(s, s["w"], tall, s["h"], "#1d1f22", base=0.5 if through else 0.1, skin=True)


def _header(m: _Maker, s: dict[str, Any], live: int) -> None:
    """Connector pins: s.x, s.y is the first one's middle."""
    columns, rows, style = s["columns"], s["rows"], s.get("style", "pins")
    if style == "holes":
        return
    w, h = columns * PITCH, rows * PITCH
    middle = {"x": s["x"] + (columns - 1) * PITCH / 2, "y": s["y"] + (rows - 1) * PITCH / 2}
    if style == "socket":
        m.box(middle, w, 8.5, h, BLACK, skin=True)
        return
    for i in range(columns):                               # a block a pin: the viewer sorts pieces by their middles
        for k in range(rows):
            at = ((i - (columns - 1) / 2) * PITCH, (k - (rows - 1) / 2) * PITCH)
            m.box(middle, PITCH, 2.5, PITCH, BLACK, at=at)
            m.box(middle, 0.64, 6.0, 0.64, GOLD, at=at, base=2.5)


def _plug(m: _Maker, s: dict[str, Any], live: int) -> None:
    tall = PLUGS.get(s.get("style", ""), s.get("z") or 3.0)
    m.box(s, s["w"], tall, s["h"], STEEL, skin=True)
    edge = s.get("edge")
    if edge:                                               # its mouth
        dx, dy = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}[edge]
        w, d = (0.2, s["h"] * 0.8) if dx else (s["w"] * 0.8, 0.2)
        m.box(s, w, tall * 0.6, d, "#0c0d0e", at=(dx * s["w"] / 2, dy * s["h"] / 2), base=tall * 0.2)


def _boxheader(m: _Maker, s: dict[str, Any], live: int) -> None:
    middle = _corner(s)
    wall = 1.2
    m.box(middle, s["w"], 2.0, s["h"], BLACK)
    for dx, w, dy, h in ((0, s["w"], -(s["h"] - wall) / 2, wall), (0, s["w"], (s["h"] - wall) / 2, wall), (-(s["w"] - wall) / 2, wall, 0, s["h"]), ((s["w"] - wall) / 2, wall, 0, s["h"])):
        m.box(middle, w, 7.0, h, BLACK, at=(dx, dy), base=2.0)
    for k in range(s["columns"]):
        for row in (-1, 1):
            m.box(middle, 0.64, 5.5, 0.64, GOLD, at=((k - (s["columns"] - 1) / 2) * PITCH, row * PITCH / 2), base=2.0)


def _led(m: _Maker, s: dict[str, Any], live: int) -> None:
    w, h = _size(s, 2.8, 1.1)
    if s.get("style") == "round" and w >= 2.5:             # a 3 mm or 5 mm one on legs
        m.cyl(s, w, w * 1.1, LIGHT, live=live, glow=True)
        m.cyl(s, w * 0.7, w * 0.3, LIGHT, base=w * 1.1, live=live, glow=True)
        return
    m.box(s, w, 0.3, h, STEEL)
    m.box(s, w * 0.6, 0.75, h * 0.94, LIGHT, live=live, glow=True)


def _rgbled(m: _Maker, s: dict[str, Any], live: int) -> None:
    w, h = _size(s, 3.5, 2.8)
    m.box(s, w, 1.3, h, "#e9e9e4")
    m.cyl(s, min(w, h) * 0.7, 0.15, LIGHT, base=1.3, live=live, glow=True)


def _button(m: _Maker, s: dict[str, Any], live: int, cap: str = "#26282c") -> None:
    w, h = _size(s, 6.2, 6.2)
    k = max(0.35, min(w, h) / 6.2)
    m.box(s, 6.2 * k, 3.4 * k, 6.2 * k, STEEL)
    m.box(s, 4.6 * k, 0.12, 7.6 * k, STEEL)
    m.cyl(s, 3.5 * k, 1.6 * k, cap, base=3.4 * k, live=live, press=True)


def _slide(m: _Maker, s: dict[str, Any], live: int) -> None:
    w, h = _size(s, 8.6, 4)
    m.box(s, w, 3.5, h, STEEL)
    m.box(s, w * 0.26, 3.0, h * 0.44, LIGHT, at=(-w * 0.17, 0), base=3.5, live=live, slide=round(w * 0.34, 2))


def _display(m: _Maker, s: dict[str, Any], live: int) -> None:
    w, h = _size(s, 20, 12)
    if s.get("top") is not None:                           # in a module's own model: only the glass, at the model's height
        m.box(s, w, 0.2, h, "#05060a", base=float(s["top"]) - 0.1, live=live, screen=True)
        return
    middle, base = (s, 2.0) if s.get("bezel") else (_corner({**s, "w": w, "h": h}), 1.0)
    if s.get("bezel"):
        m.box(middle, w + 1.6, 2.0, h + 1.6, "#1a1c1f")
    m.box(middle, w, 0.4 if s.get("bezel") else 1.4, h, "#05060a", base=base if s.get("bezel") else 0.0, live=live, screen=True)


def _module(m: _Maker, s: dict[str, Any], live: int) -> None:
    """A display module's board with its connector, or the module's own model (board3d.js loads it from s.model)."""
    w, h, z = s["w"], s["h"], float(s.get("z") or 1.6)
    if s.get("model"):
        m.add("model", s, (w, z, h), url=s["model"])
        return
    m.box(s, w, z, h, s.get("color") or "#1d3f8f", under=True)   # painted before what sits on it; no printed skin
    pitch, below = float(s.get("pitch") or PITCH), float(s.get("lift") or 0.0) >= 2.5
    for dx, dy, _ in s.get("pins") or ():
        m.cyl(s, pitch * 0.62, 0.06, GOLD, at=(dx, dy), base=z)
        if s.get("style") == "pins" and below:             # a header under the module, down to the board
            m.box(s, pitch, 2.5, pitch, BLACK, at=(dx, dy), base=-2.5)
        elif s.get("style") == "socket":
            m.box(s, pitch, 2.0, pitch, BLACK, at=(dx, dy), base=z)


def _knob(m: _Maker, s: dict[str, Any], live: int) -> None:
    d = min(_size(s, 10, 10))
    m.box(s, d, 5.0, d, "#2b5fa8")
    m.cyl(s, d * 0.62, 11.0, "#2a2d31", base=5.0, live=live, dial=True)
    m.box(s, d * 0.08, 0.3, d * 0.28, LIGHT, at=(0, -d * 0.15), base=16.0, live=live, dial=True, o=True)


def _servo(m: _Maker, s: dict[str, Any], live: int) -> None:
    w = min(_size(s, 23, 23))
    m.box(s, w * 0.54, w * 0.95, w, "#2763b8")
    m.box(s, w * 0.54, w * 0.11, w * 1.4, "#2763b8", base=w * 0.66)
    hub = (0, w * 0.12)
    m.cyl(s, w * 0.5, w * 0.17, "#2763b8", at=hub, base=w * 0.95)
    m.cyl(s, w * 0.2, w * 0.14, LIGHT, at=hub, base=w * 1.12)
    m.box(s, w * 0.2, w * 0.07, w * 0.7, LIGHT, at=(0, hub[1] - w * 0.28), base=w * 1.26, live=live, dial=True, o=hub)


def _motor(m: _Maker, s: dict[str, Any], live: int) -> None:
    d = min(_size(s, 24, 24))
    m.cyl(s, d, d * 1.1, "#a8adb3")
    m.cyl(s, d * 0.12, d * 0.4, STEEL, base=d * 1.1)
    m.box(s, d * 1.5, d * 0.04, d * 0.18, LIGHT, base=d * 1.38, live=live, dial=True)
    m.box(s, d * 0.18, d * 0.04, d * 1.5, LIGHT, base=d * 1.38, live=live, dial=True)


def _stepper(m: _Maker, s: dict[str, Any], live: int) -> None:
    w = min(_size(s, 28, 28))
    m.box(s, w, w * 0.9, w, "#2a2d31")
    m.cyl(s, w * 0.5, w * 0.05, STEEL, base=w * 0.9)
    m.cyl(s, w * 0.14, w * 0.5, STEEL, base=w * 0.95)
    m.box(s, w * 0.05, w * 0.04, w * 0.3, "#b3261e", at=(0, -w * 0.14), base=w * 1.4, live=live, dial=True, o=True)


def _relay(m: _Maker, s: dict[str, Any], live: int) -> None:
    w, h = _size(s, 15.5, 19)
    m.box(s, w, 15.0, h, "#2f6fb5", skin=True)
    m.box(s, 1.6, 0.4, 0.9, "#7a1f1f", at=(w * 0.34, h * 0.4), base=15.0, live=live, glow=True)


def _speaker(m: _Maker, s: dict[str, Any], live: int) -> None:
    d = min(_size(s, 12, 12))
    m.cyl(s, d, min(9.0, d * 0.8), "#17181a")
    m.cyl(s, d * 0.2, 0.1, "#000000", base=min(9.0, d * 0.8))


def _microphone(m: _Maker, s: dict[str, Any], live: int) -> None:
    d = min(_size(s, 6, 6))
    m.cyl(s, d, d * 0.5, STEEL)
    m.cyl(s, d * 0.72, 0.1, "#2a2d31", base=d * 0.5)


def _sensor(m: _Maker, s: dict[str, Any], live: int) -> None:
    w, h = _size(s, 4, 4)
    m.box(s, w, 1.0, h, "#1d1f22", skin=True)


def _body(m: _Maker, s: dict[str, Any], live: int) -> None:
    w, h = _size(s, 8, 8)
    style = s.get("style")
    tall, color = {"connector": (8.0, "#e8e4d6"), "metal": (2.6, STEEL), "crystal": (3.5, "#d5d8dc")}.get(style, (1.2 if min(w, h) < 20 else 3.0, "#1d1f22"))
    m.box(s, w, float(s.get("z") or tall), h, color, skin=style not in ("connector", "crystal"))


def _key(m: _Maker, s: dict[str, Any], live: int) -> None:
    _button(m, s, live)


def _lamp(m: _Maker, s: dict[str, Any], live: int) -> None:
    m.box(s, s["w"], 0.7, s["h"], LIGHT)


SOLIDS = {"rect": _rect, "chip": _chip, "header": _header, "plug": _plug, "boxheader": _boxheader, "led": _led, "rgbled": _rgbled, "button": _button, "slide": _slide,
          "display": _display, "module": _module, "knob": _knob, "servo": _servo, "motor": _motor, "stepper": _stepper, "relay": _relay, "speaker": _speaker,
          "microphone": _microphone, "sensor": _sensor, "body": _body, "key": _key, "lamp": _lamp}


def _slab(panel: dict[str, Any], width: float, height: float) -> list[Prim]:
    """The bare board. One with an outline of its own is cut into strips."""
    color, outline = panel.get("color") or "#12513c", panel.get("outline")
    if not outline or len(outline) < 3:
        return [{"t": "box", "s": [width, THICK, height], "p": [0, THICK / 2, 0], "c": color, "board": True}]
    out, strips = [], min(160, max(32, round(height / 0.5)))      # fine enough that a round edge looks round
    for k in range(strips):
        y = (k + 0.5) * height / strips
        cuts = sorted(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) for a, b in zip(outline, outline[1:] + outline[:1]) if (a[1] <= y) != (b[1] <= y))
        for left, right in zip(cuts[::2], cuts[1::2]):
            out.append({"t": "box", "s": [round(right - left, 2), THICK, round(height / strips, 3)],
                        "p": [round((left + right) / 2 - width / 2, 2), THICK / 2, round(y - height / 2, 3)], "c": color, "board": True})
    return out


def model(panel: dict[str, Any]) -> dict[str, Any]:
    """{name, board: [w, h], size: [x, y, z] in mm, shape: [pieces]} of a board's picture."""
    width, height = (float(v) for v in panel.get("board") or (panel["width"], panel["height"]))
    maker = _Maker(width, height, bool(panel.get("bare")))
    for position, shape in enumerate(panel["shapes"]):
        make = SOLIDS.get(shape["type"])
        if make:
            make(maker, shape, position)
    for prim in maker.prims:                               # what a dial turns about, from the middle of the board
        about = prim.pop("o", None)
        if about is not None:
            s = panel["shapes"][prim["live"]]
            dx, dy = (0.0, 0.0) if about is True else about
            turn = math.radians(float(s.get("turn") or 0))
            prim["o"] = [round(s["x"] + dx * math.cos(turn) - dy * math.sin(turn) - width / 2, 3), round(s["y"] + dx * math.sin(turn) + dy * math.cos(turn) - height / 2, 3)]
        elif prim.get("dial"):
            prim["o"] = [prim["p"][0], prim["p"][2]]
    prims = ([] if panel.get("bare") else _slab(panel, width, height)) + maker.prims      # bare: a module alone, its own board
    tall = max(p["p"][1] + p["s"][1] / 2 for p in prims)
    return {"name": panel.get("name", ""), "board": [width, height], "size": [width, round(tall, 2), height], "shape": prims,
            **({"bare": True} if panel.get("bare") else {})}


# --- glTF -------------------------------------------------------------------------------------------------------------

def _cylinder(n: int = 24) -> tuple[list, list, list]:
    points, normals, faces = [], [], []
    for k in range(n):
        a, b = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
        first = len(points)
        for angle, y in ((a, -0.5), (b, -0.5), (b, 0.5), (a, 0.5)):
            points.append((math.cos(angle) / 2, y, math.sin(angle) / 2))
            normals.append((math.cos(angle), 0, math.sin(angle)))
        faces += [(first, first + 2, first + 1), (first, first + 3, first + 2)]
        for y, up in ((0.5, 1), (-0.5, -1)):
            first = len(points)
            points += [(0, y, 0), (math.cos(a) / 2, y, math.sin(a) / 2), (math.cos(b) / 2, y, math.sin(b) / 2)]
            normals += [(0, up, 0)] * 3
            faces.append((first, first + 2, first + 1) if up > 0 else (first, first + 1, first + 2))
    return points, normals, faces


def _cube() -> tuple[list, list, list]:
    points, normals, faces = [], [], []
    for axis in range(3):
        for sign in (1, -1):
            first, u, v = len(points), (axis + 1) % 3, (axis + 2) % 3
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p, n = [0.0] * 3, [0.0] * 3
                p[axis], p[u], p[v], n[axis] = sign / 2, a * sign / 2, b / 2, float(sign)
                points.append(tuple(p))
                normals.append(tuple(n))
            faces += [(first, first + 1, first + 2), (first, first + 2, first + 3)]
    return points, normals, faces


def _turned(v: tuple, r: list[float]) -> tuple[float, float, float]:
    """About z, then y, then x, as the viewer does."""
    x, y, z = v
    a = math.radians(r[2])
    x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    a = math.radians(r[1])
    x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    a = math.radians(r[0])
    y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    return x, y, z


def glb(solid: dict[str, Any], photo: Path | None = None) -> bytes:
    """The model as binary glTF 2.0, in metres, for Blender, a CAD viewer or a simulator. With the photo of the board on its top."""
    meshes = {"box": _cube(), "cyl": _cylinder()}
    groups: dict[str, tuple[list, list, list, list]] = {}
    width, height = solid["board"]

    def corner(prim: Prim, v: tuple) -> tuple[float, float, float]:
        p = _turned(tuple(v[k] * prim["s"][k] for k in range(3)), prim.get("r") or [0, 0, 0])
        return tuple(p[k] + prim["p"][k] for k in range(3))
    for prim in solid["shape"]:
        points, normals, faces, _ = groups.setdefault(prim["c"], ([], [], [], []))
        first = len(points)
        mesh = meshes.get(prim["t"], meshes["box"])           # a module's own model goes out as its box
        points += [corner(prim, v) for v in mesh[0]]
        normals += [_turned(n, prim.get("r") or [0, 0, 0]) for n in mesh[1]]
        faces += [tuple(first + k for k in face) for face in mesh[2]]
        if photo and (prim.get("skin") or prim.get("board")):         # the picture lies a hair over the top
            points, normals, faces, uvs = groups.setdefault("photo", ([], [], [], []))
            first = len(points)
            for x, z in ((-0.5, -0.5), (-0.5, 0.5), (0.5, 0.5), (0.5, -0.5)):
                p = corner(prim, (x, 0.5, z))
                points.append((p[0], p[1] + 0.02, p[2]))
                normals.append((0, 1, 0))
                uvs.append((min(1.0, max(0.0, p[0] / width + 0.5)), min(1.0, max(0.0, p[2] / height + 0.5))))
            faces += [(first, first + 1, first + 2), (first, first + 2, first + 3)]
    data, views, accessors, materials, primitives = bytearray(), [], [], [], []

    def store(rows: list, form: str, kind: str, target: int, bounds: bool = False) -> int:
        while len(data) % 4:
            data.append(0)
        raw = b"".join(struct.pack(form, *row) for row in rows)
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw), "target": target})
        data.extend(raw)
        accessor = {"bufferView": len(views) - 1, "componentType": 5125 if target == 34963 else 5126, "count": len(rows) * (3 if target == 34963 else 1), "type": kind}
        if bounds:
            accessor.update(min=[min(r[k] for r in rows) for k in range(3)], max=[max(r[k] for r in rows) for k in range(3)])
        accessors.append(accessor)
        return len(accessors) - 1
    for color, (points, normals, faces, uvs) in groups.items():
        points = [tuple(struct.unpack("<f", struct.pack("<f", v / 1000))[0] for v in p) for p in points]
        attributes = {"POSITION": store(points, "<3f", "VEC3", 34962, True), "NORMAL": store(normals, "<3f", "VEC3", 34962)}
        look: dict[str, Any] = {"metallicFactor": 0.0, "roughnessFactor": 0.7}
        if uvs:
            attributes["TEXCOORD_0"] = store(uvs, "<2f", "VEC2", 34962)
            look["baseColorTexture"] = {"index": 0}
        else:
            look["baseColorFactor"] = [round((int(color[k:k + 2], 16) / 255) ** 2.2, 4) for k in (1, 3, 5)] + [1.0]
        materials.append({"name": color, "pbrMetallicRoughness": look})
        primitives.append({"attributes": attributes, "indices": store(faces, "<3I", "SCALAR", 34963), "material": len(materials) - 1})
    head: dict[str, Any] = {"asset": {"version": "2.0", "generator": "embeddyn"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": solid["name"]}],
                            "meshes": [{"name": solid["name"], "primitives": primitives}], "materials": materials, "accessors": accessors}
    if "photo" in groups and photo:
        while len(data) % 4:
            data.append(0)
        raw = photo.read_bytes()
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw)})
        data.extend(raw)
        head.update(images=[{"bufferView": len(views) - 1, "mimeType": "image/png" if photo.suffix.lower() == ".png" else "image/jpeg"}], textures=[{"source": 0}])
    while len(data) % 4:
        data.append(0)
    head.update(bufferViews=views, buffers=[{"byteLength": len(data)}])
    text = json.dumps(head, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(data)) + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)
