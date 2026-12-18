"""The exact 3-D board: the bare board cut from its outline with its holes, both faces painted from the copper,
solder mask, silkscreen and finish, and every part as its KiCad model or a generated body, placed by position,
rotation and side.

``from_files(result)`` builds it from a board read from its manufacturing files (``importer.pcb_files``),
``from_kicad(path)`` from a .kicad_pcb. ``payload(scene)`` is what the Lab's 3-D view draws (board3d.js / exact3d.js),
``glb.write(scene)`` the file for Blender or SolidCraft.

Frames: the board frame is millimetres with x right, y up the board and z up from its underside (the top face is
at z = thickness). The viewer frame (render3d.js, glTF) is x right, y up from the board, z toward the viewer: x - cx,
z, cy - y, about the middle (cx, cy) of the board's outline.
"""
from __future__ import annotations

import base64
import io
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import bodies, geometry, library
from .vrml import Model

THICKNESS = 1.6
TEXTURE_MAX = 4096          # px, the longer side of a face picture in a .glb
BROWSER_MAX = 2048          # px, in the Lab
TEXTURE_PX = 40.0           # px per mm at most

MASKS = {"green": (0.11, 0.36, 0.2), "red": (0.55, 0.08, 0.08), "blue": (0.08, 0.2, 0.52), "black": (0.07, 0.07, 0.08),
         "white": (0.9, 0.9, 0.88), "yellow": (0.8, 0.68, 0.1), "purple": (0.32, 0.16, 0.45),
         "matte green": (0.13, 0.33, 0.2), "matte black": (0.09, 0.09, 0.1), "matte blue": (0.1, 0.2, 0.45),
         "matte red": (0.5, 0.1, 0.1), "none": (0.76, 0.69, 0.47)}
FINISHES = {"enig": (0.86, 0.69, 0.34), "hasl": (0.8, 0.8, 0.79), "lead-free hasl": (0.8, 0.8, 0.79),
            "immersion silver": (0.85, 0.85, 0.84), "immersion tin": (0.78, 0.78, 0.77), "osp": (0.75, 0.45, 0.25),
            "none": (0.75, 0.45, 0.25), "hard gold": (0.88, 0.7, 0.32), "enepig": (0.86, 0.7, 0.36),
            "gold": (0.86, 0.69, 0.34), "hal": (0.8, 0.8, 0.79), "silver": (0.85, 0.85, 0.84), "tin": (0.78, 0.78, 0.77),
            "copper": (0.75, 0.45, 0.25)}
SUBSTRATE = (0.74, 0.67, 0.46)
SILKS = {"white": (0.94, 0.94, 0.92), "black": (0.08, 0.08, 0.08), "yellow": (0.9, 0.82, 0.2)}

KIND_BY_PREFIX = {"R": "resistor", "RN": "resistor", "C": "capacitor", "L": "inductor", "FB": "inductor",
                  "D": "diode", "LED": "led", "Q": "transistor", "U": "ic", "IC": "ic", "J": "connector",
                  "P": "connector", "CN": "connector", "CON": "connector", "Y": "crystal", "X": "crystal",
                  "SW": "button", "S": "button", "BTN": "button", "KEY": "button", "F": "fuse", "K": "relay",
                  "RV": "knob", "VR": "knob", "POT": "knob", "ENC": "knob", "DS": "display", "DISP": "display",
                  "LCD": "display", "OLED": "display", "BZ": "buzzer", "LS": "buzzer", "M": "motor",
                  "TP": "testpoint", "H": "mechanical", "MH": "mechanical", "FID": "fiducial"}


def _rgb(text: str, table: dict, default: tuple) -> tuple:
    if not text:
        return default
    t = text.strip().lower()
    m = re.fullmatch(r"#?([0-9a-f]{6})(?:[0-9a-f]{2})?", t)
    if m:
        n = int(m.group(1), 16)
        return ((n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255)
    if t in table:
        return table[t]
    return next((v for k, v in table.items() if k in t), default)


@dataclass
class Look:
    mask: tuple = MASKS["green"]
    silk: tuple = SILKS["white"]
    finish: tuple = FINISHES["enig"]
    substrate: tuple = SUBSTRATE
    names: dict = field(default_factory=lambda: {"mask": "green", "finish": "ENIG", "silk": "white"})

    @classmethod
    def of(cls, mask: str = "", finish: str = "", silk: str = "") -> "Look":
        return cls(_rgb(mask, MASKS, MASKS["green"]), _rgb(silk, SILKS, SILKS["white"]),
                   _rgb(finish, FINISHES, FINISHES["enig"]), SUBSTRATE,
                   {"mask": mask or "green", "finish": finish or "ENIG", "silk": silk or "white"})


@dataclass
class Placed:
    ref: str
    kind: str
    side: str
    x: float
    y: float
    rotation: float
    model: int
    matrix: np.ndarray                       # model frame -> board frame
    source: str                              # kicad | generated
    name: str
    value: str = ""
    package: str = ""
    footprint: str = ""
    colour: tuple | None = None              # an LED's light
    live: int | None = None                  # the board picture's shape it belongs to


@dataclass
class Scene:
    name: str
    thickness: float
    regions: list[geometry.Region]
    look: Look
    layers: dict = field(default_factory=dict)          # (kind, side) -> [gerber.Layer]
    texts: dict = field(default_factory=dict)           # (kind, side) -> [kicad_pcb.Text]
    models: list[Model] = field(default_factory=list)
    model_names: list[str] = field(default_factory=list)
    parts: list[Placed] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    source: str = ""

    @property
    def extent(self) -> tuple[float, float, float, float]:
        pts = [p for r in self.regions for p in r.outer]
        if not pts:
            return 0.0, 0.0, 1.0, 1.0
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)

    @property
    def centre(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.extent
        return (x0 + x1) / 2, (y0 + y1) / 2

    def view(self) -> np.ndarray:
        """Board frame -> viewer frame (mm)."""
        cx, cy = self.centre
        return np.array([[1, 0, 0, -cx], [0, 0, 1, 0], [0, -1, 0, cy], [0, 0, 0, 1]], dtype=np.float64)


# --- matrices -----------------------------------------------------------------------------------------------------

def move(x: float, y: float, z: float) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def turn(axis: str, degrees: float) -> np.ndarray:
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[axis]
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def placement(x: float, y: float, rotation: float, back: bool, thickness: float) -> np.ndarray:
    """A footprint's frame on the board: KiCad's own (rotate about z, then a bottom part turned over about x)."""
    m = move(x, y, 0.0 if back else thickness) @ turn("z", rotation)
    return m @ turn("x", 180.0) if back else m


def kicad_model_matrix(ref) -> np.ndarray:
    """A (model ...) entry's offset, rotation and scale, as KiCad's 3-D viewer applies them."""
    sx, sy, sz = ref.scale
    rx, ry, rz = ref.rotate
    return move(*ref.offset) @ turn("z", -rz) @ turn("y", -ry) @ turn("x", -rx) @ np.diag([sx, sy, sz, 1.0])


def box_of(model: Model, matrix: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = model.box
    if matrix is None:
        return lo, hi
    corners = np.array([[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    moved = corners @ matrix.T
    return moved[:, :3].min(axis=0), moved[:, :3].max(axis=0)


def kind_of(ref: str, value: str = "", footprint: str = "") -> str:
    prefix = (re.match(r"[A-Za-z]+", ref or "") or [""])[0].upper()
    kind = KIND_BY_PREFIX.get(prefix, "")
    text = f"{value} {footprint}".upper()
    if kind in ("diode", "") and re.search(r"\bLED|LED_|_LED", text):
        return "led"
    if re.search(r"OLED|LCD|TFT|DISPLAY|SSD13|ST77|ILI9|7SEG|SEGMENT", text) and kind in ("", "ic", "connector", "display", "module"):
        return "display"
    if kind == "button" and re.search(r"SLIDE|TOGGLE|DIP_?SW|SW_DIP|SPDT", text):
        return "switch"
    if kind == "" and re.search(r"SW_PUSH|TACT|BUTTON", text):
        return "button"
    return kind


# --- the bare board -----------------------------------------------------------------------------------------------

def regions_from(edges: list[list[tuple[float, float]]], fallback: tuple[float, float, float, float] | None,
                 notes: list[str]) -> list[geometry.Region]:
    loops, open_ = geometry.chain(edges)
    if open_:
        notes.append(f"{len(open_)} outline stroke(s) do not close a loop: left out")
    regions = geometry.nest(loops) if loops else []
    if not regions and fallback:
        x0, y0, x1, y1 = fallback
        regions = [geometry.Region([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])]
        notes.append("no closed board outline: a rectangle round the copper stands in for it")
    return regions


def drill_holes(regions: list[geometry.Region], holes, notes: list[str]) -> None:
    items = []
    for h in holes:
        r = h.diameter / 2
        if r <= 0:
            continue
        kind = "via" if getattr(h, "via", False) else "plated" if h.plated else "npth"
        if getattr(h, "end", None):
            loop = geometry.stadium(h.x, h.y, h.end[0], h.end[1], h.diameter)
            centre = ((h.x + h.end[0]) / 2, (h.y + h.end[1]) / 2)
            r = h.diameter / 2 + math.dist((h.x, h.y), h.end) / 2
        else:
            loop = geometry.circle(h.x, h.y, r)
            centre = (h.x, h.y)
        items.append((loop, kind, centre, r if not getattr(h, "end", None) else h.diameter / 2))
    geometry.add_holes(regions, items, notes)


# --- the faces' pictures ------------------------------------------------------------------------------------------

@dataclass
class Grid:
    x0: float
    y0: float
    x1: float
    y1: float
    px: float

    @property
    def size(self) -> tuple[int, int]:
        return max(1, int(math.ceil((self.x1 - self.x0) * self.px))), max(1, int(math.ceil((self.y1 - self.y0) * self.px)))

    def to_px(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.x0) * self.px, (self.y1 - y) * self.px


def grid_for(scene: Scene, longest: int) -> Grid:
    x0, y0, x1, y1 = scene.extent
    px = min(TEXTURE_PX, longest / max(x1 - x0, y1 - y0, 1e-3))
    return Grid(x0, y0, x1, y1, px)


def _layer_mask(layers, grid: Grid) -> np.ndarray | None:
    if not layers:
        return None
    from ..importer.pcb_files.raster import Grid as RGrid, rasterise
    g = RGrid(grid.x0, grid.y0, grid.x1, grid.y1, grid.px)
    out = None
    for layer in layers:
        m = rasterise(layer, g, min_width=1.0)
        out = m if out is None else out | m
    return out


def _pads_mask(layers, grid: Grid) -> np.ndarray | None:
    """Openings where a copper layer has pads (flashes), for boards without a solder mask file."""
    from ..importer.pcb_files import gerber
    from ..importer.pcb_files.raster import Grid as RGrid, rasterise
    flashes = [o for layer in layers or [] for o in layer.objects if isinstance(o, gerber.Flash)]
    if not flashes:
        return None
    fake = gerber.Layer(Path("pads"), flashes)
    return rasterise(fake, RGrid(grid.x0, grid.y0, grid.x1, grid.y1, grid.px))


def _text_mask(texts, grid: Grid, shape: tuple[int, int]) -> np.ndarray | None:
    if not texts:
        return None
    w, h = grid.size
    image = Image.new("L", (w, h), 0)
    for t in texts:
        size = max(4, int(round(t.size * grid.px * 1.25)))
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:                                  # an old Pillow
            font = ImageFont.load_default()
        lines = t.text.split("\n")
        widths = [font.getbbox(line or " ")[2] for line in lines]
        tw, th = max(widths) + 4, int(size * 1.2) * len(lines) + 4
        piece = Image.new("L", (tw, th), 0)
        d = ImageDraw.Draw(piece)
        for k, line in enumerate(lines):
            d.text(((tw - widths[k]) / 2, 2 + k * int(size * 1.2)), line, fill=255, font=font)
        if t.mirror:
            piece = piece.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        piece = piece.rotate(t.angle if not t.mirror else -t.angle, expand=True, resample=Image.Resampling.BILINEAR)
        cx, cy = grid.to_px(t.x, t.y)
        image.paste(255, (int(cx - piece.width / 2), int(cy - piece.height / 2)), piece)
    return np.asarray(image) > 110


def board_shape(scene: Scene, grid: Grid) -> np.ndarray:
    w, h = grid.size
    image = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(image)
    for region in scene.regions:
        d.polygon([grid.to_px(*p) for p in region.outer], fill=255)
        for hole in region.holes:
            d.polygon([grid.to_px(*p) for p in hole], fill=0)
    return np.asarray(image)


def face_picture(scene: Scene, side: str, longest: int = TEXTURE_MAX) -> tuple[np.ndarray, Grid]:
    """The face of one side, seen from above the board (a bottom face is not mirrored): RGBA, rows from the top."""
    grid = grid_for(scene, longest)
    w, h = grid.size
    look = scene.look
    copper = _layer_mask(scene.layers.get(("copper", side)), grid)
    mask = _layer_mask(scene.layers.get(("mask", side)), grid)
    if mask is None:
        mask = _pads_mask(scene.layers.get(("copper", side)), grid)
    silk = _layer_mask(scene.layers.get(("silk", side)), grid)
    words = _text_mask(scene.texts.get(("silk", side)), grid, (h, w))
    if words is not None:
        silk = words if silk is None else silk | words
    img = np.empty((h, w, 3), np.float32)
    img[:] = look.mask
    if copper is not None:
        img[copper] = np.clip(np.array(look.mask) * 1.25 + 0.04, 0, 1)
    if mask is not None:
        bare = mask & ~copper if copper is not None else mask
        img[bare] = look.substrate
        if copper is not None:
            img[mask & copper] = look.finish
    if silk is not None:
        keep = silk & ~(mask & copper) if (mask is not None and copper is not None) else silk
        img[keep] = look.silk
    alpha = board_shape(scene, grid)
    rgba = np.concatenate([(img * 255 + 0.5).astype(np.uint8), alpha[:, :, None]], axis=2)
    return rgba, grid


def png(rgba: np.ndarray) -> bytes:
    out = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(out, "PNG", optimize=False, compress_level=6)
    return out.getvalue()


# --- the board's own meshes ---------------------------------------------------------------------------------------

@dataclass
class BoardMeshes:
    faces: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]    # side -> positions, normals, uv, tris
    walls: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]                # kind -> positions, normals, tris


def board_meshes(scene: Scene) -> BoardMeshes:
    t = scene.thickness
    x0, y0, x1, y1 = scene.extent
    w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    pts_all, tris_all = [], []
    for region in scene.regions:
        pts, tris = geometry.triangulate(region)
        base = sum(len(p) for p in pts_all)
        pts_all.append(np.array(pts, dtype=np.float64).reshape(-1, 2))
        tris_all.append(np.array(tris, dtype=np.int64).reshape(-1, 3) + base)
    flat = np.concatenate(pts_all) if pts_all else np.zeros((0, 2))
    tris = np.concatenate(tris_all) if tris_all else np.zeros((0, 3), np.int64)
    uv = np.stack([(flat[:, 0] - x0) / w, (y1 - flat[:, 1]) / h], axis=1) if len(flat) else np.zeros((0, 2))
    faces = {}
    for side, z, up in (("top", t, 1.0), ("bottom", 0.0, -1.0)):
        p = np.concatenate([flat, np.full((len(flat), 1), z)], axis=1)
        n = np.tile([0.0, 0.0, up], (len(flat), 1))
        faces[side] = (p.astype(np.float32), n.astype(np.float32), uv.astype(np.float32),
                       (tris if up > 0 else tris[:, ::-1]).astype(np.uint32))
    walls: dict[str, list] = {}
    for region in scene.regions:
        for loop, kind in [(region.outer, "edge"), *zip(region.holes, region.kinds)]:
            key = "plated" if kind in ("plated", "via") else "edge"
            walls.setdefault(key, []).append(loop)
    out_walls = {}
    for key, loops in walls.items():
        ps, ns, ts = [], [], []
        base = 0
        for loop in loops:
            sign = 1.0 if geometry.area(loop) > 0 else -1.0          # outward of the board material
            n = len(loop)
            for k in range(n):
                (ax, ay), (bx, by) = loop[k], loop[(k + 1) % n]
                dx, dy = bx - ax, by - ay
                length = math.hypot(dx, dy) or 1.0
                nx, ny = dy / length * sign, -dx / length * sign
                ps += [(ax, ay, 0.0), (bx, by, 0.0), (bx, by, t), (ax, ay, t)]
                ns += [(nx, ny, 0.0)] * 4
                ts += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
                base += 4
        out_walls[key] = (np.array(ps, np.float32), np.array(ns, np.float32), np.array(ts, np.uint32))
    return BoardMeshes(faces, out_walls)


# --- parts --------------------------------------------------------------------------------------------------------

class _Models:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene
        self.index: dict[str, int] = {}

    def add(self, name: str, model: Model) -> int:
        if name not in self.index:
            self.index[name] = len(self.scene.models)
            self.scene.models.append(model)
            self.scene.model_names.append(name)
        return self.index[name]


def _generated(models: _Models, kind: str, package: str, footprint: str, value: str, extent, through: bool) -> tuple[int, str]:
    key = f"generated|{kind}|{package}|{footprint}|{value if kind == 'led' else ''}|" + \
          (",".join(f"{v:.2f}" for v in extent) if extent else "") + f"|{through}"
    if key in models.index:
        return models.index[key], models.scene.model_names[models.index[key]].split("|", 1)[0]
    model, what = bodies.for_part(kind, package, footprint, value, extent, through)
    models.index[key] = len(models.scene.models)
    models.scene.models.append(model)
    models.scene.model_names.append(f"{what}|generated")
    return models.index[key], what


def _kicad(models: _Models, names: list[str]) -> tuple[int, str] | None:
    if not library.available():
        return None
    found = library.best(names)
    if found is None:
        return None
    return models.add(found.name, found.model), found.name


def place_part(scene: Scene, models: _Models, ref: str, value: str, footprint: str, package: str, x: float, y: float,
               rotation: float, back: bool, extent=None, through: bool = False, kicad_refs=None,
               centred: bool = False) -> Placed:
    """One part on the board: its KiCad model when the library has one, else a generated body."""
    kind = kind_of(ref, value, f"{footprint} {package}")
    frame = placement(x, y, rotation, back, scene.thickness)
    found = None
    local = np.eye(4)
    for entry in kicad_refs or []:
        if entry.hide:
            continue
        found = _kicad(models, [library.model_path(entry.path)])
        if found:
            local = kicad_model_matrix(entry)
            break
    if found is None:
        found = _kicad(models, library.candidates(footprint, package, ref, value))
    if found is not None:
        index, name = found
        source = "kicad"
        if centred:                                          # placed by the middle of its pads: centre the body
            lo, hi = box_of(scene.models[index], local)
            local = move(-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, 0.0) @ local
    else:
        size = (extent[2] - extent[0], extent[3] - extent[1]) if extent else None
        index, name = _generated(models, kind, package, footprint, value, size, through)
        source = "generated"
        if extent:                                           # the body's middle over the middle of its pads
            lo, hi = box_of(scene.models[index])
            bw, bh, ew, eh = hi[0] - lo[0], hi[1] - lo[1], extent[2] - extent[0], extent[3] - extent[1]
            if (bw > 1.3 * bh and eh > 1.3 * ew) or (bh > 1.3 * bw and ew > 1.3 * eh):     # its long side along the pads'
                lo, hi = box_of(scene.models[index], turn("z", 90.0))
                local = turn("z", 90.0)
            local = move((extent[0] + extent[2]) / 2 - (lo[0] + hi[0]) / 2, (extent[1] + extent[3]) / 2 - (lo[1] + hi[1]) / 2, 0.0) @ local
    colour = bodies.led_colour(f"{value} {footprint} {package}") if kind == "led" else None
    return Placed(ref, kind, "bottom" if back else "top", x, y, rotation, index, frame @ local, source, name, value,
                  package, footprint, colour)


# --- from the board files -----------------------------------------------------------------------------------------

def read_job(paths: list[Path]) -> dict[str, Any]:
    """Thickness, mask and silk colours and finish from a Gerber job file (.gbrjob) among ``paths``."""
    found: list[Path] = []
    for path in paths:
        path = Path(path)
        if path.is_dir():
            found += sorted(path.rglob("*.gbrjob"))
        elif path.suffix.lower() == ".gbrjob":
            found.append(path)
    out: dict[str, Any] = {}
    for path in found[:1]:
        try:
            job = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        specs = job.get("GeneralSpecs") or {}
        if isinstance(specs.get("BoardThickness"), (int, float)):
            out["thickness"] = float(specs["BoardThickness"])
        for key, value in specs.items():
            if "finish" in key.lower() and isinstance(value, str):
                out["finish"] = value
        for layer in job.get("MaterialStackup") or []:
            kind = str(layer.get("Type", "")).lower()
            colour = layer.get("Color")
            if kind == "soldermask" and colour and "mask" not in out:
                out["mask"] = str(colour)
            elif kind == "legend" and colour and "silk" not in out:
                out["silk"] = str(colour)
        out["job"] = str(path)
    return out


def _outline_lines(result) -> list[list[tuple[float, float]]]:
    from ..importer.pcb_files import gerber
    lines = []
    for key, info in result.infos.items():
        if info.kind != "outline":
            continue
        for obj in result.gerbers[key].objects:
            if isinstance(obj, gerber.Draw) and len(obj.points) >= 2:
                lines.append(list(obj.points))
            elif isinstance(obj, gerber.Region):
                lines += [list(c) + [c[0]] for c in obj.contours if len(c) >= 3]
            elif isinstance(obj, gerber.Flash):
                for s in obj.shapes:
                    if s[0] == "circle" and s[3] > 0.3:
                        loop = geometry.circle(s[1], s[2], s[3])
                        lines.append(loop + loop[:1])
    return lines


def _placements(result) -> dict[str, tuple[float, float, float, str]]:
    """ref -> (x, y, rotation, side): footprint origins from the placement files and the X2 component layer."""
    from ..importer.pcb_files import gerber
    from ..importer.pcb_files.placement import read_placement
    out: dict[str, tuple[float, float, float, str]] = {}
    for path in (result.inputs or {}).get("placement") or []:
        try:
            rows, _ = read_placement(Path(path))
        except (OSError, ValueError):
            continue
        for row in rows:
            if row.x is not None and row.y is not None:
                out[row.ref] = (row.x, row.y, row.rotation or 0.0, row.side)
    for key, info in result.infos.items():
        if info.kind != "component":
            continue
        for obj in result.gerbers[key].objects:
            if isinstance(obj, gerber.Flash) and ".C" in obj.attrs and ".P" not in obj.attrs:
                rot = 0.0
                try:
                    rot = float((obj.attrs.get(".CRot") or ["0"])[0])
                except ValueError:
                    pass
                out[obj.attrs[".C"][0]] = (obj.x, obj.y, rot, "bottom" if info.side == "bottom" else "top")
    return out


def from_files(result, job: dict[str, Any] | None = None, look: Look | None = None, name: str = "") -> Scene:
    """The exact board of a ``pcb_files.FilesResult``."""
    job = job or {}
    notes: list[str] = []
    fallback = None
    if result.board is not None:
        bx0, by0, bx1, by1 = result.board
        fallback = (bx0 + 1, by0 + 1, bx1 - 1, by1 - 1)
    regions = regions_from(_outline_lines(result), fallback, notes)
    drill_holes(regions, result.holes, notes)
    look = look or Look.of(job.get("mask", ""), job.get("finish", ""), job.get("silk", ""))
    scene = Scene(name or "board", float(job.get("thickness") or THICKNESS), regions, look, source="board files")
    for key, info in result.infos.items():
        if info.kind in ("copper", "mask", "paste", "silk"):
            side = info.side if info.kind != "copper" else ("top" if info.side == "top" else "bottom" if info.side == "bottom" else "")
            if side:
                scene.layers.setdefault((info.kind, side), []).append(result.gerbers[key])
    if job.get("thickness"):
        notes.append(f"thickness {scene.thickness:g} mm from {Path(job['job']).name}")
    origins = _placements(result)
    models = _Models(scene)
    for part in result.parts:
        if part.x is None or part.y is None or part.kind in ("fiducial", "test point", "mechanical") and not part.footprint:
            continue
        origin = origins.get(part.ref)
        centred = origin is None
        x, y, rot, side = origin if origin else (part.x, part.y, part.rotation or 0.0, part.side)
        back = side == "bottom"
        extent = None
        if part.pins:
            a = math.radians(-rot)
            c, s = math.cos(a), math.sin(a)
            xs, ys = [], []
            for p in part.pins:
                dx, dy = p.x - x, p.y - y
                lx, ly = dx * c - dy * s, dx * s + dy * c
                if back:
                    ly = -ly
                xs += [lx - p.w / 2, lx + p.w / 2]
                ys += [ly - p.h / 2, ly + p.h / 2]
            extent = (min(xs), min(ys), max(xs), max(ys))
        through = any(p.hole > 0 for p in part.pins)
        scene.parts.append(place_part(scene, models, part.ref, part.value or part.part_number, part.footprint, part.package,
                                      x, y, rot, back, extent, through, centred=centred))
    _count(scene)
    scene.notes = notes + scene.notes
    return scene


def _count(scene: Scene) -> None:
    kicad = sum(1 for p in scene.parts if p.source == "kicad")
    made = len(scene.parts) - kicad
    if scene.parts:
        scene.notes.append(f"{len(scene.parts)} parts: {kicad} KiCad model(s), {made} generated bod(ies)"
                           + ("" if library.available() else f" (no KiCad 3-D library: set {library.ENV})"))


# --- from a .kicad_pcb ----------------------------------------------------------------------------------------------

def from_kicad(path: Path, look: Look | None = None) -> Scene:
    from . import kicad_pcb
    board = kicad_pcb.read(Path(path))
    notes = list(board.notes)
    fallback = None
    copper = [o for key, layer in board.layers.items() if key[0] == "copper" for o in [layer.bbox()] if o]
    if copper:
        fallback = (min(b[0] for b in copper) - 1, min(b[1] for b in copper) - 1, max(b[2] for b in copper) + 1,
                    max(b[3] for b in copper) + 1)
    regions = regions_from(board.edges, fallback, notes)
    drill_holes(regions, board.holes, notes)
    look = look or Look.of(board.mask_colour, board.finish if board.finish and board.finish.lower() != "none" else "",
                           board.silk_colour)
    scene = Scene(Path(path).stem, board.thickness, regions, look, source="kicad_pcb")
    for key, layer in board.layers.items():
        scene.layers.setdefault(key, []).append(layer)
    scene.texts = board.texts
    models = _Models(scene)
    for f in board.footprints:
        if f.skip or not f.ref or f.ref.startswith(("#", "REF**")):
            continue
        if not f.models and (not f.extent or re.search(r"MountingHole|Fiducial|TestPoint|NetTie|Logo|Symbol", f.name, re.I)):
            continue
        scene.parts.append(place_part(scene, models, f.ref, f.value, f.name, "", f.x, f.y, f.angle, f.back,
                                      f.extent, f.through, f.models))
    _count(scene)
    scene.notes = notes + scene.notes
    return scene


# --- links to the board's picture (the board card) -------------------------------------------------------------------

def link(scene: Scene, panel: dict[str, Any], raw: dict[str, Any] | None = None) -> None:
    """Which shape of the board's picture each part is (by its reference), so it lights, presses and shows frames
    with the emulation."""
    ids = {}
    for part in (raw or {}).get("parts") or []:
        if isinstance(part, dict) and part.get("ref") and part.get("id"):
            ids[str(part["id"])] = str(part["ref"])
    by_ref: dict[str, int] = {}
    for n, shape in enumerate(panel.get("shapes") or []):
        ref = ids.get(str(shape.get("part") or "")) or shape.get("ref")
        if ref and shape.get("type") in ("led", "rgbled", "button", "display", "knob", "slide", "relay", "motor",
                                          "stepper", "servo", "speaker", "key", "sensor"):
            by_ref.setdefault(str(ref), n)
    for part in scene.parts:
        if part.ref in by_ref:
            part.live = by_ref[part.ref]
            shape = panel["shapes"][part.live]
            kind = {"rgbled": "led", "key": "button", "slide": "switch"}.get(shape["type"], shape["type"])
            if kind in ("led", "button", "display", "knob", "switch"):
                part.kind = kind


# --- what the Lab draws -----------------------------------------------------------------------------------------------

def _b64(array: np.ndarray, dtype: str) -> str:
    return base64.b64encode(np.ascontiguousarray(array, dtype=dtype).tobytes()).decode()


def _mesh_json(positions, normals, triangles, uv=None) -> dict[str, Any]:
    tri = np.asarray(triangles).reshape(-1)
    wide = len(positions) > 65535
    out = {"p": _b64(positions, "<f4"), "n": _b64(np.clip(np.round(np.asarray(normals) * 127), -127, 127), "i1"),
           "i": _b64(tri, "<u4" if wide else "<u2"), "wide": wide,
           "box": [round(float(v), 4) for v in (*np.min(positions, axis=0), *np.max(positions, axis=0))] if len(positions) else [0] * 6}
    if uv is not None:
        out["uv"] = _b64(uv, "<f4")
    return out


def _hex(c) -> str:
    return "#" + "".join(f"{max(0, min(255, int(round(v * 255)))):02x}" for v in c[:3])


def _roles(model: Model) -> dict[str, list[int]]:
    """Which meshes of a model light (an LED's lens), go down (a button's cap) or are glass."""
    tops = [float(np.max(m.positions[:, 2])) if len(m.positions) else 0.0 for m in model.meshes]
    lows = [float(np.min(m.positions[:, 2])) if len(m.positions) else 0.0 for m in model.meshes]
    high = max(tops) if tops else 0.0
    lens = [k for k, m in enumerate(model.meshes) if m.material == "lens" or (m.material != "body" and m.lens and not m.metal)]
    if not lens:
        plastic = [k for k, m in enumerate(model.meshes) if not m.metal]
        if plastic:
            lens = [max(plastic, key=lambda k: (tops[k], -lows[k]))]
    cap = [k for k, m in enumerate(model.meshes) if m.material == "cap"]
    if not cap:
        cap = [k for k, m in enumerate(model.meshes) if lows[k] > high * 0.45 and tops[k] >= high - 1e-3]
    screen = [k for k, m in enumerate(model.meshes) if m.material == "screen"]
    return {"lens": lens, "cap": cap, "screen": screen}


def payload(scene: Scene, longest: int = BROWSER_MAX) -> dict[str, Any]:
    """The scene for the Lab's 3-D view (exact3d.js): meshes as base64 arrays, parts with their matrices in the
    viewer frame (mm), the faces' pictures as PNG data URLs."""
    view = scene.view()
    meshes: list[dict[str, Any]] = []
    built = board_meshes(scene)
    board: dict[str, Any] = {"walls": [], "faces": {}}
    for key, (p, n, t) in built.walls.items():
        if len(p):
            meshes.append(_mesh_json(p, n, t))
            colour = scene.look.finish if key == "plated" else tuple(np.array(scene.look.mask) * 0.55 + np.array(SUBSTRATE) * 0.45)
            board["walls"].append({"mesh": len(meshes) - 1, "color": _hex(colour), "mat": "metal" if key == "plated" else "matte"})
    for side, (p, n, uv, t) in built.faces.items():
        if not len(t):
            continue
        rgba, grid = face_picture(scene, side, longest)
        meshes.append(_mesh_json(p, n, t, uv))
        board["faces"][side] = {"mesh": len(meshes) - 1, "color": _hex(scene.look.mask),
                                "texture": "data:image/png;base64," + base64.b64encode(png(rgba)).decode(),
                                "size": [int(rgba.shape[1]), int(rgba.shape[0])]}
    models = []
    for k, model in enumerate(scene.models):
        subs = []
        for m in model.meshes:
            meshes.append(_mesh_json(m.positions, m.normals, m.triangles))
            subs.append({"mesh": len(meshes) - 1, "color": _hex(m.color), "alpha": round(float(m.alpha), 3),
                         "mat": "metal" if m.metal else "lens" if m.alpha < 0.95 else "plastic", "name": m.material})
        lo, hi = model.box
        models.append({"name": scene.model_names[k].split("|")[0], "subs": subs, **_roles(model),
                       "box": [round(float(v), 4) for v in (*lo, *hi)]})
    parts = []
    tall = scene.thickness
    for part in scene.parts:
        m = view @ part.matrix
        model = scene.models[part.model]
        lo, hi = box_of(model, m)
        tall = max(tall, float(hi[1]))
        entry: dict[str, Any] = {"ref": part.ref, "kind": part.kind, "side": part.side, "model": part.model,
                                 "m": [round(float(v), 5) for v in m.T.reshape(-1)],
                                 "box": [round(float(v), 4) for v in (*lo, *hi)], "source": part.source,
                                 "name": part.name, "value": part.value}
        if part.colour:
            entry["color"] = _hex(part.colour)
        if part.live is not None:
            entry["live"] = part.live
        if part.kind == "display":
            entry["screen"] = screen_quad(scene, part, view)
        parts.append(entry)
    x0, y0, x1, y1 = scene.extent
    return {"exact": True, "name": scene.name, "board": [round(x1 - x0, 3), round(y1 - y0, 3)],
            "size": [round(x1 - x0, 3), round(tall, 3), round(y1 - y0, 3)], "thickness": scene.thickness,
            "centre": [round(v, 4) for v in scene.centre], "look": scene.look.names, "meshes": meshes,
            "board3d": board, "models": models, "parts": parts, "notes": scene.notes, "source": scene.source,
            "shape": []}


def screen_quad(scene: Scene, part: Placed, view: np.ndarray) -> list[list[float]]:
    """The top face of a display's body (or of its glass) in the viewer frame: corners from the top left of the
    picture, along its width, then down."""
    model = scene.models[part.model]
    glass = [m for m in model.meshes if m.material == "screen"]
    pts = np.concatenate([m.positions for m in glass]) if glass else np.concatenate([m.positions for m in model.meshes])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    z = hi[2] + 0.02
    corners = [(lo[0], hi[1], z), (hi[0], hi[1], z), (hi[0], lo[1], z), (lo[0], lo[1], z)]
    m = view @ part.matrix
    return [[round(float(v), 4) for v in (m @ np.array([*c, 1.0]))[:3]] for c in corners]


def to_json(scene: Scene, longest: int = BROWSER_MAX) -> str:
    return json.dumps(payload(scene, longest), separators=(",", ":"))
