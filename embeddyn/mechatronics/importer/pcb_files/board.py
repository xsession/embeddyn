"""Read a board from its manufacturing files: parts, pins and nets.

``read_files(inputs, drills, placements, ipc, pdfs, work)``:

1. sort the inputs (folders and .zip archives are opened) into Gerber layers, drill files, pick-and-place, IPC-D-356
   and PDF, and name each layer (X2 file function, else the file name);
2. draw every copper layer into a grid (25 px/mm, less for big boards), label its connected copper and join the
   layers through plated holes: the copper nets;
3. pads are the flashes on the outer copper layers (and pad regions with X2 pin attributes, and paste flashes where
   the copper has none); vias are left out (X2 ``ViaPad``/``ViaDrill``, IPC ``VIA``, else small plated holes under
   solder mask);
4. parts and pins, best source first: X2 pin attributes (``%TO.P%``: exact), IPC-D-356 records (exact), the X2
   component layer, pick-and-place files (position, rotation, side, value, package), the assembly PDF (designators
   on the drawing, BOM values and part numbers); pads without a part go to the nearest placed part within its
   reach, and are numbered by rule (``number_part``); what is left becomes unnamed parts ``X1, X2 ...``;
5. nets: names from X2 ``%TO.N%`` or IPC-D-356 (exact), else from the copper.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ...smd import number_pins
from ...smd.packages import package as find_package
from . import excellon, gerber
from .assembly_pdf import Assembly, read_assembly
from .inputs import LayerInfo, expand, identify, sort_files
from .placement import Placed, TestPoint, read_ipc356, read_placement
from .raster import Grid, choose_px, label_at, rasterise

KIND = {"R": "resistor", "RN": "resistor", "C": "capacitor", "L": "inductor", "FB": "inductor", "D": "diode",
        "LED": "led", "Q": "transistor", "U": "ic", "IC": "ic", "J": "connector", "P": "connector", "CN": "connector",
        "Y": "crystal", "X": "crystal", "SW": "switch", "S": "switch", "F": "fuse", "K": "relay", "BT": "battery",
        "TP": "test point", "H": "mechanical", "MH": "mechanical", "FID": "fiducial"}


@dataclass
class Pin:
    pin: str
    x: float                          # mm, board coordinates (y up)
    y: float
    side: str                         # top | bottom | both
    w: float = 0.0                    # pad extent, mm
    h: float = 0.0
    hole: float = 0.0
    shape: str = ""                   # aperture template (C R O P, macro name) or "region"
    net: str = ""
    name: str = ""                    # pin function (X2)
    guessed: bool = False
    source: str = ""                  # x2 | ipc | rule | square pad
    node: int = 0                     # copper connectivity (0: none)
    ref: str = ""                     # set while assigning
    via: bool = False
    layer: int = -1


@dataclass
class BoardPart:
    ref: str
    value: str = ""
    package: str = ""
    footprint: str = ""
    part_number: str = ""
    manufacturer: str = ""
    side: str = "top"
    x: float | None = None
    y: float | None = None
    rotation: float | None = None
    pins: list[Pin] = field(default_factory=list)
    source: str = ""
    kind: str = ""
    notes: list[str] = field(default_factory=list)

    def extent(self) -> tuple[float, float, float, float] | None:
        """x0, y0, x1, y1 in mm: the pins' pads, else the package body around the centre."""
        if self.pins:
            return (min(p.x - p.w / 2 for p in self.pins), min(p.y - p.h / 2 for p in self.pins),
                    max(p.x + p.w / 2 for p in self.pins), max(p.y + p.h / 2 for p in self.pins))
        if self.x is None or self.y is None:
            return None
        pkg = find_package(self.package) if self.package else None
        half = (max(pkg.length, pkg.width) / 2 + 0.3) if pkg else 1.0
        return self.x - half, self.y - half, self.x + half, self.y + half


@dataclass
class CopperLayer:
    path: Path
    info: LayerInfo
    labels: np.ndarray
    count: int
    offset: int                        # global node = offset + label


@dataclass
class FilesResult:
    parts: list[BoardPart] = field(default_factory=list)
    nets: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    net_source: str = "none"           # x2 | ipc | copper | none
    layers: list[dict] = field(default_factory=list)
    gerbers: dict[str, gerber.Layer] = field(default_factory=dict)
    infos: dict[str, LayerInfo] = field(default_factory=dict)
    copper: list[CopperLayer] = field(default_factory=list)
    holes: list[excellon.Hole] = field(default_factory=list)
    vias: list[tuple[float, float]] = field(default_factory=list)
    roots: np.ndarray | None = None     # node -> net root
    grid: Grid | None = None
    board: tuple[float, float, float, float] | None = None
    outline: bool = False
    assembly: Assembly | None = None
    inputs: dict[str, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def part(self, ref: str) -> BoardPart | None:
        return next((p for p in self.parts if p.ref == ref), None)

    @property
    def exact(self) -> bool:
        return self.net_source in ("x2", "ipc")

    def node_root(self, node: int) -> int:
        if not node or self.roots is None or node >= len(self.roots):
            return 0
        return int(self.roots[node])


# --- helpers ---------------------------------------------------------------------------------------------------

def _prefix(ref: str) -> str:
    m = re.match(r"[A-Za-z]+", ref)
    return m.group(0).upper() if m else ""


def kind_of(ref: str) -> str:
    return KIND.get(_prefix(ref), "")


def normalise_package(name: str) -> str:
    """A footprint name as an SMD package name where one is recognised (``R_0603_1608Metric`` -> ``0603``,
    ``SOIC-8_3.9x4.9mm_P1.27mm`` -> ``SOIC-8``); else the name without its library."""
    text = name.strip().split(":")[-1]
    if not text:
        return ""
    candidates = []
    m = re.search(r"(?:^|[_\s-])(\d{4})_\d{4}Metric", text)
    if m:
        candidates.append(m.group(1))
    m = re.match(r"(?:R|C|L|D|LED|F|FB|CP)_?(\d{4})(?:$|[_\s])", text, re.I)
    if m:
        candidates.append(m.group(1))
    m = re.search(r"(SOIC|SOP|TSSOP|SSOP|MSOP|VSSOP|QFN|DFN|LQFP|TQFP|SOT|SOD|DIP|PDIP|TO|SC|LGA|WSON|UDFN)"
                  r"-?(\d+(?:-\d+)?)", text, re.I)
    if m:
        candidates.append(f"{m.group(1).upper()}-{m.group(2)}")
    for token in re.split(r"[_\s]+", text):
        candidates.append(token)
    candidates.append(text)
    for c in candidates:
        pkg = find_package(c)
        if pkg is not None:
            return pkg.name
    for c in candidates[:1]:
        if re.fullmatch(r"\d{4}", c):
            return c
    return text


class _Index:
    """Points in square cells, for the neighbours of a point without looking at all of them."""

    def __init__(self, items: list, cell: float = 2.0):
        self.cell = cell
        self.cells: dict[tuple[int, int], list[int]] = {}
        self.items = items
        for k, it in enumerate(items):
            self.cells.setdefault((int(math.floor(it.x / cell)), int(math.floor(it.y / cell))), []).append(k)

    def near(self, x: float, y: float, r: float) -> list[int]:
        c = self.cell
        out: list[int] = []
        for i in range(int(math.floor((x - r) / c)), int(math.floor((x + r) / c)) + 1):
            for j in range(int(math.floor((y - r) / c)), int(math.floor((y + r) / c)) + 1):
                out += self.cells.get((i, j), [])
        return out


def _uf_find(parent: list[int], a: int) -> int:
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a


# --- reading ---------------------------------------------------------------------------------------------------

def read_files(inputs: list[Path] | None = None, drills: list[Path] | None = None,
               placements: list[Path] | None = None, ipc: list[Path] | None = None,
               pdfs: list[Path] | None = None, work: Path | None = None,
               px_per_mm: float | None = None) -> FilesResult:
    """Read a board from Gerber/Excellon files (``inputs``: files, folders or .zip archives; other kinds of file in
    them are sorted out by their content) and/or placement, IPC-D-356 and assembly PDF files."""
    import tempfile
    result = FilesResult()
    work = Path(work) if work else Path(tempfile.mkdtemp(prefix="pcbfiles-"))
    files = expand([Path(p) for p in inputs or []], work / "unpacked")
    found = sort_files(files)
    drills = list(drills or []) + found.drills
    placements = list(placements or []) + found.placements
    ipc = list(ipc or []) + found.ipc
    pdfs = list(pdfs or []) + found.pdfs
    result.inputs = {"gerber": [str(p) for p in found.gerbers], "drill": [str(p) for p in drills],
                     "placement": [str(p) for p in placements], "ipc356": [str(p) for p in ipc],
                     "pdf": [str(p) for p in pdfs], "skipped": found.skipped}
    if found.skipped:
        result.notes.append("not used: " + ", ".join(found.skipped[:12]) + (" ..." if len(found.skipped) > 12 else ""))

    _read_gerbers(result, found.gerbers)
    for path in drills:
        d = excellon.parse(Path(path))
        result.holes += d.holes
        result.notes += d.notes
    placed: list[Placed] = []
    for path in placements:
        rows, notes = read_placement(Path(path))
        placed += rows
        result.notes += notes
    points: list[TestPoint] = []
    for path in ipc:
        rows, notes = read_ipc356(Path(path))
        points += rows
        result.notes += notes
    for path in pdfs:
        assembly = read_assembly(Path(path), work / "pdf")
        result.notes += assembly.notes
        if result.assembly is None:
            result.assembly = assembly
        else:
            result.assembly.pages += assembly.pages
            result.assembly.bom.update({k: v for k, v in assembly.bom.items() if k not in result.assembly.bom})

    _board_extent(result, placed, points)
    if result.board is not None and any(i.kind == "copper" for i in result.infos.values()):
        _connect(result, px_per_mm)
    pads = _pads(result, points)
    _parts(result, pads, placed, points)
    _nets(result)
    if not result.gerbers and not points:
        result.notes.append("no Gerber copper and no IPC-D-356 netlist: parts only, no nets")
    elif not any(i.kind == "copper" for i in result.infos.values()) and not points:
        result.notes.append("no copper layer among the Gerber files: no nets")
    return result


def _read_gerbers(result: FilesResult, paths: list[Path]) -> None:
    for path in paths:
        layer = gerber.parse(path)
        info = identify(path, layer.function)
        key = str(path)
        result.gerbers[key] = layer
        result.infos[key] = info
        result.notes += layer.notes
    copper = [k for k, i in result.infos.items() if i.kind == "copper"]
    if len(copper) == 1 and result.infos[copper[0]].side == "inner":
        result.infos[copper[0]].side = "top"
    # copper order: top first, bottom last
    ordered = sorted(copper, key=lambda k: (result.infos[k].side != "top", result.infos[k].side == "bottom",
                                            result.infos[k].order))
    for n, k in enumerate(ordered, 1):
        result.infos[k].order = n
    for key, layer in result.gerbers.items():
        info = result.infos[key]
        result.layers.append({"file": Path(key).name, "kind": info.kind, "side": info.side,
                              "order": info.order if info.kind == "copper" else 0, "from": info.source,
                              "label": info.label(), "objects": len(layer.objects), "units": layer.units})
    sides = {(i.kind, i.side) for i in result.infos.values()}
    if ("copper", "inner") in sides:
        inner = sum(1 for i in result.infos.values() if i.kind == "copper" and i.side == "inner")
        result.notes.append(f"{inner} inner copper layer(s) read")
    unknown = [Path(k).name for k, i in result.infos.items() if i.kind == "other"]
    if unknown:
        result.notes.append("Gerber files of unknown function (not used): " + ", ".join(unknown[:10]))


def _board_extent(result: FilesResult, placed: list[Placed], points: list[TestPoint]) -> None:
    outline = [result.gerbers[k] for k, i in result.infos.items() if i.kind == "outline"]
    boxes = [b for b in (_centre_line_box(layer) for layer in outline) if b]
    if boxes:
        result.outline = True
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    else:
        boxes = [b for k, i in result.infos.items() if i.kind in ("copper", "mask", "paste", "silk")
                 for b in [result.gerbers[k].bbox()] if b]
        xs = [b[0] for b in boxes] + [b[2] for b in boxes] + [h.x for h in result.holes] + \
             [p.x for p in placed if p.x is not None] + [t.x for t in points]
        ys = [b[1] for b in boxes] + [b[3] for b in boxes] + [h.y for h in result.holes] + \
             [p.y for p in placed if p.y is not None] + [t.y for t in points]
        if not xs:
            return
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        if result.gerbers:
            result.notes.append("no board outline layer (Edge_Cuts / .GKO / profile): the extent of the copper is used")
    margin = 1.0
    result.board = (x0 - margin, y0 - margin, x1 + margin, y1 + margin)


def _centre_line_box(layer: gerber.Layer) -> tuple[float, float, float, float] | None:
    """The extent of an outline layer's lines themselves (not their stroke width)."""
    pts = []
    for obj in layer.objects:
        if isinstance(obj, gerber.Draw):
            pts += obj.points
        elif isinstance(obj, gerber.Region):
            pts += [p for c in obj.contours for p in c]
        elif isinstance(obj, gerber.Flash):
            pts.append((obj.x, obj.y))
    if not pts:
        return None
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def _connect(result: FilesResult, wanted: float | None) -> None:
    from scipy import ndimage
    x0, y0, x1, y1 = result.board
    px = choose_px(x1 - x0, y1 - y0, wanted)
    grid = Grid(x0, y0, x1, y1, px)
    result.grid = grid
    if px < 15:
        result.notes.append(f"copper drawn at {px:.1f} px/mm (big board): copper closer than {2 / px:.2f} mm "
                            "may look joined")
    offset = 0                          # node = layer offset + label; node 0: no copper
    structure = np.ones((3, 3), bool)
    keys = sorted((k for k, i in result.infos.items() if i.kind == "copper"), key=lambda k: result.infos[k].order)
    for key in keys:
        mask = rasterise(result.gerbers[key], grid)
        labels, count = ndimage.label(mask, structure=structure)
        result.copper.append(CopperLayer(Path(key), result.infos[key], labels.astype(np.int32), count, offset))
        offset += count
    parent = list(range(offset + 1))
    joins = 0
    for hole in result.holes:
        if not hole.plated:
            continue
        ends = [(hole.x, hole.y)] + ([hole.end] if hole.end else [])
        nodes = []
        for layer in result.copper:
            for hx, hy in ends:
                label = label_at(layer.labels, grid, hx, hy, hole.diameter / 2 + 0.05)
                if label:
                    nodes.append(layer.offset + label)
        for a in nodes[1:]:
            ra, rb = _uf_find(parent, a), _uf_find(parent, nodes[0])
            if ra != rb:
                parent[ra] = rb
                joins += 1
    result.roots = np.array([_uf_find(parent, k) for k in range(offset + 1)], np.int64)
    if len(result.copper) > 1 and not any(h.plated for h in result.holes):
        result.notes.append("no plated drill holes: the copper layers are not joined (give the drill file)")
    elif len(result.copper) > 1:
        result.notes.append(f"{sum(1 for h in result.holes if h.plated)} plated holes join the copper layers")


# --- pads ------------------------------------------------------------------------------------------------------

def _outer(result: FilesResult) -> dict[str, tuple[str, int]]:
    """Gerber key -> (side, copper index) for the outer copper layers."""
    keys = sorted((k for k, i in result.infos.items() if i.kind == "copper"), key=lambda k: result.infos[k].order)
    out = {}
    if keys:
        out[keys[0]] = ("top" if result.infos[keys[0]].side != "bottom" else "bottom", 0)
        if len(keys) > 1:
            out[keys[-1]] = ("bottom", len(keys) - 1)
    return out


def _pad_from(obj, side: str, index: int, info_shape: str) -> Pin:
    box = gerber.object_bbox(obj)
    cx = (box[0] + box[2]) / 2 if box else 0.0
    cy = (box[1] + box[3]) / 2 if box else 0.0
    if isinstance(obj, gerber.Flash):
        cx, cy = obj.x, obj.y
    pin = Pin("", cx, cy, side, (box[2] - box[0]) if box else 0.0, (box[3] - box[1]) if box else 0.0,
              shape=info_shape, layer=index)
    attrs = obj.attrs
    if ".P" in attrs and attrs[".P"]:
        values = attrs[".P"]
        pin.ref = values[0]
        pin.pin = values[1] if len(values) > 1 else ""
        pin.name = values[2] if len(values) > 2 and values[2] not in ("~", "") else ""
        pin.source = "x2"
    elif ".C" in attrs and attrs[".C"]:
        pin.ref = attrs[".C"][0]
    if ".N" in attrs and attrs[".N"]:
        pin.net = attrs[".N"][0]
    return pin


def _pads(result: FilesResult, points: list[TestPoint]) -> list[Pin]:
    pads: list[Pin] = []
    outer = _outer(result)
    has_x2 = False
    for key, (side, index) in outer.items():
        for obj in result.gerbers[key].objects:
            if not obj.dark:
                continue
            if isinstance(obj, gerber.Flash):
                fn = obj.aperture.function
                if fn in ("FiducialPad",):
                    continue
                pad = _pad_from(obj, side, index, obj.aperture.template)
                pad.via = fn == "ViaPad"
                pads.append(pad)
            elif isinstance(obj, gerber.Region) and ".P" in obj.attrs:
                pads.append(_pad_from(obj, side, index, "region"))
            if ".P" in obj.attrs or ".N" in obj.attrs:
                has_x2 = True
    # paste flashes where the copper has no pad (copper drawn as regions or draws)
    for key, info in result.infos.items():
        if info.kind != "paste" or not outer:
            continue
        side = info.side or "top"
        index = next((i for s, i in outer.values() if s == side), None)
        if index is None:
            continue
        for obj in result.gerbers[key].objects:
            if isinstance(obj, gerber.Flash) and obj.dark and not any(
                    p.side == side and abs(p.x - obj.x) <= max(p.w / 2, 0.05) and abs(p.y - obj.y) <= max(p.h / 2, 0.05)
                    for p in pads):
                pads.append(_pad_from(obj, side, index, obj.aperture.template))
    # holes: through pads (one pad for both sides) and vias
    plated = [h for h in result.holes if h.plated and h.end is None]
    mask = _masks(result)
    merged: list[Pin] = []
    used = [False] * len(pads)
    index = _Index(pads, 1.0)
    mask_index = {side: _Index([o for o in layer.objects if isinstance(o, gerber.Flash) and o.dark], 1.0)
                  for side, layer in mask.items()}
    for hole in plated:
        here = [k for k in index.near(hole.x, hole.y, 0.2) if not used[k] and math.hypot(pads[k].x - hole.x,
                                                                                          pads[k].y - hole.y) < 0.1]
        if not here:
            continue
        keep = pads[here[0]]
        for k in here:
            used[k] = True
            if pads[k].side == "top":
                keep = pads[k] if not keep.ref or pads[k].ref else keep
        for k in here:                                           # attributes from whichever side has them
            other = pads[k]
            keep.ref, keep.pin = keep.ref or other.ref, keep.pin or other.pin
            keep.net, keep.name = keep.net or other.net, keep.name or other.name
            keep.source = keep.source or other.source
            keep.via = keep.via or other.via
        keep.side, keep.hole = "both", hole.diameter
        if hole.via:
            keep.via = True
        elif not keep.ref and not keep.via and not has_x2:
            covered = _covered(mask_index, keep)
            if covered is True and hole.diameter <= 0.6:
                keep.via = True
            elif covered is None and hole.diameter <= 0.4 and max(keep.w, keep.h) <= 1.0:
                keep.via = True
        merged.append(keep)
    pads = merged + [p for k, p in enumerate(pads) if not used[k]]
    # IPC-D-356 records: exact pins and nets, matched to the pads by position
    index = _Index(pads, 2.0)
    for t in points:
        if t.via:
            for k in index.near(t.x, t.y, 0.1):
                p = pads[k]
                if abs(p.x - t.x) < 0.1 and abs(p.y - t.y) < 0.1:
                    p.via = True
            continue
        best, dist = None, 1e9
        for k in index.near(t.x, t.y, 3.0):
            p = pads[k]
            if p.via or (p.source == "x2"):
                continue
            if t.side != "both" and p.side not in (t.side, "both"):
                continue
            d = math.hypot(p.x - t.x, p.y - t.y)
            if d < dist and d <= max(0.3, min(p.w, p.h) / 2):
                best, dist = p, d
        if best is None:
            best = Pin("", t.x, t.y, t.side, t.width, t.height, t.drill, "ipc")
            best.layer = 0 if t.side != "bottom" else max(0, len(result.copper) - 1)
            pads.append(best)
        best.ref, best.pin = t.ref, t.pin
        if t.net and t.net.upper() not in ("N/C", "NC") and not t.net.lower().startswith("unconnected"):
            best.net = best.net or t.net
        best.source = best.source or "ipc"
        if t.drill and not best.hole:
            best.hole, best.side = t.drill, "both"
    # connectivity node of each pad
    if result.grid is not None and result.copper:
        for p in pads:
            index = p.layer if 0 <= p.layer < len(result.copper) else 0
            layer = result.copper[index]
            label = label_at(layer.labels, result.grid, p.x, p.y, max(0.05, min(p.w, p.h) / 2))
            p.node = layer.offset + label if label else 0
    result.vias = [(p.x, p.y) for p in pads if p.via]
    return [p for p in pads if not p.via]


def _masks(result: FilesResult) -> dict[str, gerber.Layer]:
    return {info.side or "top": result.gerbers[k] for k, info in result.infos.items() if info.kind == "mask"}


def _covered(masks: dict, pad: Pin) -> bool | None:
    """True: solder mask covers the hole on every side with a mask layer (a via); None: no mask layers."""
    if not masks:
        return None
    for index in masks.values():
        for k in index.near(pad.x, pad.y, 0.1):
            obj = index.items[k]
            if abs(obj.x - pad.x) < 0.05 and abs(obj.y - pad.y) < 0.05:
                return False
    return True


# --- parts -----------------------------------------------------------------------------------------------------

def _parts(result: FilesResult, pads: list[Pin], placed: list[Placed], points: list[TestPoint]) -> None:
    parts: dict[str, BoardPart] = {}

    def get(ref: str) -> BoardPart:
        if ref not in parts:
            parts[ref] = BoardPart(ref, kind=kind_of(ref))
        return parts[ref]
    # exact pins
    for p in pads:
        if p.ref and p.pin:
            part = get(p.ref)
            p.guessed = False
            part.pins.append(p)
            part.source = part.source or p.source
    for part in parts.values():
        sides = {p.side for p in part.pins}
        part.side = "bottom" if sides == {"bottom"} else "top"
        part.x = sum(p.x for p in part.pins) / len(part.pins)
        part.y = sum(p.y for p in part.pins) / len(part.pins)
    # X2 component layer
    for key, info in result.infos.items():
        if info.kind != "component":
            continue
        for obj in result.gerbers[key].objects:
            if not isinstance(obj, gerber.Flash) or ".C" not in obj.attrs or ".P" in obj.attrs:
                continue
            part = get(obj.attrs[".C"][0])
            a = obj.attrs
            part.x, part.y = obj.x, obj.y
            part.side = "bottom" if info.side == "bottom" else "top"
            if ".CRot" in a and a[".CRot"]:
                try:
                    part.rotation = float(a[".CRot"][0])
                except ValueError:
                    pass
            part.value = part.value or (a.get(".CVal") or [""])[0]
            part.footprint = part.footprint or (a.get(".CFtp") or [""])[0]
            part.part_number = part.part_number or (a.get(".CMPN") or [""])[0]
            part.manufacturer = part.manufacturer or (a.get(".CMfr") or [""])[0]
            part.source = part.source or "x2 component layer"
    # pick-and-place
    for row in placed:
        part = get(row.ref)
        if not part.pins or part.x is None:
            part.x, part.y = row.x, row.y
        if not part.pins:
            part.side = row.side
        part.rotation = row.rotation if part.rotation is None else part.rotation
        part.value = part.value or row.value
        part.footprint = part.footprint or row.package
        part.part_number = part.part_number or row.part_number
        part.source = part.source or "placement"
    # assembly PDF
    if result.assembly is not None:
        _from_pdf(result, parts, get, placed)
    # geometry: pads without a part go to the nearest placed part that has no exact pins
    loose = [p for p in pads if not p.ref]
    _assign(result, parts, loose)
    for part in parts.values():
        part.package = normalise_package(part.footprint) if part.footprint else part.package
        if part.pins and any(not p.pin for p in part.pins):
            number_part(part)
    # what is left: clusters of pads become unnamed parts
    rest = [p for p in loose if not p.ref]
    if rest:
        clusters = _clusters(rest)
        for k, cluster in enumerate(sorted(clusters, key=lambda c: (-max(p.y for p in c), min(p.x for p in c))), 1):
            ref = f"X{k}"
            while ref in parts:
                k += 1000
                ref = f"X{k}"
            part = get(ref)
            part.kind = ""
            part.source = "pads"
            for p in cluster:
                p.ref = ref
            part.pins = cluster
            part.x = sum(p.x for p in cluster) / len(cluster)
            part.y = sum(p.y for p in cluster) / len(cluster)
            part.side = "bottom" if all(p.side == "bottom" for p in cluster) else "top"
            part.notes.append("pads no part claims: an unnamed part (give the pick-and-place file or the assembly "
                              "drawing to name it)")
            number_part(part)
        result.notes.append(f"{len(clusters)} group(s) of pads without a part: named X1, X2 ...")
    for part in parts.values():
        part.pins.sort(key=lambda p: _natural(p.pin))
        if part.pins and part.x is None:
            part.x = sum(p.x for p in part.pins) / len(part.pins)
            part.y = sum(p.y for p in part.pins) / len(part.pins)
    result.parts = sorted(parts.values(), key=lambda p: _natural(p.ref))
    sources = sorted({p.source for p in result.parts if p.source})
    if result.parts:
        result.notes.append(f"{len(result.parts)} parts from " + ", ".join(sources))
    no_pins = [p.ref for p in result.parts if not p.pins]
    if no_pins and result.gerbers:
        result.notes.append(f"{len(no_pins)} part(s) without pads found: " + ", ".join(no_pins[:15]) +
                            (" ..." if len(no_pins) > 15 else ""))


def _from_pdf(result: FilesResult, parts: dict, get, placed: list[Placed]) -> None:
    asm = result.assembly
    for ref, row in asm.bom.items():
        part = get(ref)
        part.value = part.value or row.value
        part.footprint = part.footprint or row.package
        part.part_number = row.part_number or part.part_number
        part.manufacturer = part.manufacturer or row.manufacturer
        part.source = part.source or "assembly PDF"
    if asm.bom:
        result.notes.append(f"BOM in the PDF: {len(asm.bom)} designators")
    drawn = [d for page in asm.pages for d in page.refs]
    if not drawn:
        return
    known = {p.ref: (p.x, p.y) for p in placed if p.x is not None}
    for ref, part in parts.items():
        if part.pins and part.x is not None:
            known.setdefault(ref, (part.x, part.y))
    used = 0
    for page in asm.pages:
        mapping = _page_map(result, page, [d for d in page.refs if d.ref in known], known)
        if mapping is None:
            continue
        for d in page.refs:
            part = get(d.ref)
            if part.x is None:
                part.x, part.y = mapping(d.x, d.top)
                part.side = page.side
                part.source = part.source if part.source and part.source != "assembly PDF" else "assembly PDF"
                part.notes.append(f"placed from the assembly drawing (page {page.index})")
                used += 1
    if used:
        result.notes.append(f"{used} part position(s) from the assembly drawing: designator text taken as the "
                            "part centre")


def _page_map(result: FilesResult, page, matched: list, known: dict):
    """PDF page (points from the top left) -> board mm: fitted on parts known elsewhere (3 or more), else the drawn
    outline onto the board outline, else 1:1 with the outline's lower left at 0, 0."""
    sign = -1.0 if page.side == "bottom" else 1.0
    if len(matched) >= 3:
        u = np.array([sign * d.x for d in matched])
        v = np.array([-d.top for d in matched])
        X = np.array([known[d.ref][0] for d in matched])
        Y = np.array([known[d.ref][1] for d in matched])
        su = np.vstack([u, np.ones_like(u)]).T
        sv = np.vstack([v, np.ones_like(v)]).T
        (ax, bx), *_ = np.linalg.lstsq(su, X, rcond=None)
        (ay, by), *_ = np.linalg.lstsq(sv, Y, rcond=None)
        if ax > 0 and ay > 0:
            return lambda x, top: (float(ax * sign * x + bx), float(ay * -top + by))
    if page.outline is None:
        return None
    ox0, otop, ox1, obottom = page.outline
    if result.board is not None and result.outline and page.outline_found:
        bx0, by0, bx1, by1 = result.board
        bx0, by0, bx1, by1 = bx0 + 1, by0 + 1, bx1 - 1, by1 - 1                   # the margin added before
        sx, sy = (bx1 - bx0) / max(1e-6, ox1 - ox0), (by1 - by0) / max(1e-6, obottom - otop)
        if abs(sx / sy - 1) > 0.1:
            result.notes.append(f"page {page.index}: the drawn outline's shape differs from the board outline "
                                f"(x {sx:.3f}, y {sy:.3f} mm/pt): positions may be off")
        if sign < 0:
            return lambda x, top: (bx1 - (x - ox0) * sx, by1 - (top - otop) * sy)
        return lambda x, top: (bx0 + (x - ox0) * sx, by1 - (top - otop) * sy)
    k = 25.4 / 72.0
    result.notes.append(f"page {page.index}: drawing scale unknown: positions taken 1:1 from the page")
    if sign < 0:
        return lambda x, top: ((ox1 - x) * k, (obottom - top) * k)
    return lambda x, top: ((x - ox0) * k, (obottom - top) * k)


def _reach(part: BoardPart, others: list[BoardPart]) -> float:
    pkg = find_package(normalise_package(part.footprint)) if part.footprint else None
    if pkg is not None:
        return 0.5 * math.hypot(pkg.length, pkg.width) + 1.0
    near = [math.hypot(o.x - part.x, o.y - part.y) for o in others if o is not part and o.x is not None]
    nearest = min(near) if near else 15.0
    return min(15.0, max(2.0, nearest))


def _assign(result: FilesResult, parts: dict[str, BoardPart], loose: list[Pin]) -> None:
    targets = [p for p in parts.values() if p.x is not None and not p.pins]
    if not targets or not loose:
        return
    placed = [p for p in parts.values() if p.x is not None]
    reach = {p.ref: _reach(p, placed) for p in targets}
    exact = [p for p in parts.values() if p.pins]
    count = 0
    for pad in loose:
        best, dist = None, 1e9
        for part in targets:
            if pad.side != "both" and part.side != pad.side:
                continue
            d = math.hypot(pad.x - part.x, pad.y - part.y)
            if d < dist:
                best, dist = part, d
        if best is None or dist > reach[best.ref]:
            continue
        # a pad nearer a part whose pins are all known belongs to neither
        if any(o.x is not None and math.hypot(pad.x - o.x, pad.y - o.y) < dist * 0.5 for o in exact):
            continue
        pad.ref = best.ref
        best.pins.append(pad)
        count += 1
    for part in targets:
        if part.pins:
            part.source = part.source or "placement"
            part.notes.append("pads assigned by position (nearest part centre)")
    if count:
        result.notes.append(f"{count} pad(s) assigned to parts by position")


def _clusters(pads: list[Pin]) -> list[list[Pin]]:
    n = len(pads)
    parent = list(range(n))
    index = _Index(pads, 4.0)
    for i in range(n):
        reach = 1.0 + max(pads[i].w, pads[i].h) + 3.0
        for j in index.near(pads[i].x, pads[i].y, reach):
            if j <= i:
                continue
            a, b = pads[i], pads[j]
            if a.side != b.side and "both" not in (a.side, b.side):
                continue
            gap_x = abs(a.x - b.x) - (a.w + b.w) / 2
            gap_y = abs(a.y - b.y) - (a.h + b.h) / 2
            gap = max(gap_x, gap_y, 0.0)
            similar = max(a.w * a.h, b.w * b.h) <= 4 * max(1e-6, min(a.w * a.h, b.w * b.h))
            if gap <= 1.0 and similar:
                ra, rb = _uf_find(parent, i), _uf_find(parent, j)
                if ra != rb:
                    parent[ra] = rb
    groups: dict[int, list[Pin]] = {}
    for i in range(n):
        groups.setdefault(_uf_find(parent, i), []).append(pads[i])
    return list(groups.values())


# --- pin numbers -----------------------------------------------------------------------------------------------

def _layout(part: BoardPart, pins: list[Pin]) -> str:
    pkg = find_package(part.package) if part.package else None
    if len(pins) == 2:
        return "two-terminal"
    if pkg is not None:
        return pkg.layout
    if len(pins) == 3:
        return "sot"
    if "DIP" in part.package.upper() or "DIP" in part.footprint.upper():
        return "dual"
    cx = sum(p.x for p in pins) / len(pins)
    cy = sum(p.y for p in pins) / len(pins)
    span_x = max(abs(p.x - cx) for p in pins) or 1.0
    span_y = max(abs(p.y - cy) for p in pins) or 1.0
    sides = set()
    for p in pins:
        u, v = (p.x - cx) / span_x, (p.y - cy) / span_y
        if abs(u) > 0.8 and abs(v) < 0.95:
            sides.add("lr"[u > 0])
        if abs(v) > 0.8 and abs(u) < 0.95:
            sides.add("bt"[v > 0])
    return "quad" if len(sides) == 4 else "dual"


def _axis(pins: list[Pin]) -> float:
    pts = np.array([(p.x, p.y) for p in pins])
    pts = pts - pts.mean(axis=0)
    if len(pts) < 2:
        return 0.0
    _, _, vt = np.linalg.svd(pts, full_matrices=False)
    return math.atan2(vt[0][1], vt[0][0])


def number_part(part: BoardPart) -> None:
    """Pin numbers for pads that have none.

    * through-hole pads with exactly one square pad: that is pin 1; a single row counts away from it (not guessed),
      two rows count across (1-2, 3-4 ...: pin headers) or round (DIP packages): guessed;
    * else the package rule (``smd.number_pins``) in the part's own frame: the placement rotation turns the pads back
      to IPC-7351 zero orientation (pin 1 upper left; two-terminal parts: pin 1 left), bottom parts are mirrored;
      without a rotation the frame comes from the pads' long axis. Guessed (red), except where an exact source
      numbered them.
    """
    todo = [p for p in part.pins if not p.pin]
    if not todo:
        return
    if len(todo) == 1:
        todo[0].pin, todo[0].guessed, todo[0].source = "1", True, "rule"
        return
    holes = [p for p in todo if p.hole > 0]
    square = [p for p in holes if p.shape == "R" and abs(p.w - p.h) < 0.05]
    if len(holes) == len(todo) and len(square) == 1 and len(todo) >= 2:
        first = square[0]
        angle = _axis(todo)
        ux, uy = math.cos(angle), math.sin(angle)
        across = [abs(-(p.x - first.x) * uy + (p.y - first.y) * ux) for p in todo]
        along = [(p.x - first.x) * ux + (p.y - first.y) * uy for p in todo]
        if max(across) < 0.3:                                       # one row
            for n, k in enumerate(sorted(range(len(todo)), key=lambda k: abs(along[k])), 1):
                todo[k].pin, todo[k].guessed, todo[k].source = str(n), False, "square pad"
            return
        if "DIP" not in (part.package + part.footprint).upper():
            row_of = [0 if a < 0.3 else 1 for a in across]
            pitch_order = sorted(range(len(todo)), key=lambda k: (round(abs(along[k]), 1), row_of[k]))
            for n, k in enumerate(pitch_order, 1):
                todo[k].pin, todo[k].guessed, todo[k].source = str(n), n != 1, "square pad"
            return
        part.notes.append("DIP: numbered round from the square pad")
    layout = _layout(part, todo)
    cx = part.x if part.x is not None else sum(p.x for p in todo) / len(todo)
    cy = part.y if part.y is not None else sum(p.y for p in todo) / len(todo)
    if part.rotation is not None:
        theta = math.radians(part.rotation)
        local = []
        for p in todo:
            dx, dy = p.x - cx, p.y - cy
            qx = dx * math.cos(-theta) - dy * math.sin(-theta)
            qy = dx * math.sin(-theta) + dy * math.cos(-theta)
            if part.side == "bottom":
                qx = -qx
            local.append((qx, -qy))                                  # image coordinates (y down)
        up = (1.0, 0.0) if layout in ("dual", "sot") else (0.0, -1.0)
        numbers = number_pins(local, layout, up, (0.0, 0.0))
        why = "numbered by the package rule from the placement rotation"
    else:
        pts = [(p.x, -p.y) for p in todo]
        if layout in ("two-terminal", "quad", "bottom"):
            up = (0.0, -1.0)
        else:
            # dual rows run across the pads' long side; round pads: along the pads' main axis
            elong = sum((p.w - p.h) / max(p.w, p.h, 1e-6) for p in todo) / len(todo)
            if abs(elong) > 0.2:
                rx, ry = (0.0, 1.0) if elong > 0 else (1.0, 0.0)
            else:
                angle = _axis(todo)
                rx, ry = math.cos(angle), math.sin(angle)
            rx, ry = rx, -ry                                         # image coordinates
            up = (ry, -rx)
        numbers = number_pins(pts, layout, up, (cx, -cy))
        why = "numbered by the package rule from the pads' layout (orientation unknown)"
    if 0 in numbers:
        numbers = list(range(1, len(todo) + 1))
    for p, n in zip(todo, numbers):
        p.pin, p.guessed, p.source = str(n), True, "rule"
    part.notes.append(why + ": check pin 1")


def _natural(text: str) -> tuple:
    m = re.match(r"([A-Za-z#_]*)(\d*)(.*)", text or "")
    return (m.group(1), int(m.group(2) or 0), m.group(3)) if m else (text, 0, "")


# --- nets ------------------------------------------------------------------------------------------------------

def _named(net: str) -> bool:
    return bool(net) and net.upper() not in ("N/C", "NC", "<NO NET>") and not net.lower().startswith("unconnected")


def _nets(result: FilesResult) -> None:
    pins = [(part, p) for part in result.parts for p in part.pins]
    x2 = any(p.source == "x2" and p.net for _, p in pins)
    ipc = any(p.source == "ipc" and p.net for _, p in pins)
    names_by_root: dict[int, dict[str, int]] = {}
    for _, p in pins:
        root = result.node_root(p.node)
        if root and _named(p.net):
            names_by_root.setdefault(root, {}).setdefault(p.net, 0)
            names_by_root[root][p.net] += 1
    clash = {r: n for r, n in names_by_root.items() if len(n) > 1}
    if clash:
        sample = ", ".join(" + ".join(sorted(n)) for n in list(clash.values())[:4])
        result.notes.append(f"the drawn copper joins {len(clash)} group(s) of differently named nets ({sample}): the "
                            "names are kept; the drawing may be too coarse, or the files disagree")
    nets: dict[str, list[tuple[str, str]]] = {}
    unnamed: dict[int, list[tuple[str, str]]] = {}
    for part, p in pins:
        if _named(p.net):
            nets.setdefault(p.net, []).append((part.ref, p.pin))
            continue
        if p.net:                         # explicitly unconnected
            continue
        root = result.node_root(p.node)
        if not root:
            continue
        names = names_by_root.get(root)
        if names:
            name = max(names.items(), key=lambda kv: kv[1])[0]
            nets.setdefault(name, []).append((part.ref, p.pin))
            p.net = name
        else:
            unnamed.setdefault(root, []).append((part.ref, p.pin))
    for root, nodes in sorted(unnamed.items(), key=lambda kv: -len(kv[1])):
        nodes = sorted(set(nodes), key=lambda n: (_natural(n[0]), _natural(n[1])))
        if len(nodes) >= 2:
            name = f"Net-({nodes[0][0]}-Pad{nodes[0][1]})"
            nets[name] = nodes
            for part, p in pins:
                if (part.ref, p.pin) in nodes and not p.net:
                    p.net = name
    result.nets = {k: sorted(set(v), key=lambda n: (_natural(n[0]), _natural(n[1]))) for k, v in nets.items()}
    result.net_source = "x2" if x2 else "ipc" if ipc else "copper" if result.copper else "none"
    if result.net_source == "x2":
        result.notes.append("nets and pins from the Gerber X2 attributes (exact)")
    elif result.net_source == "ipc":
        result.notes.append("nets and pins from the IPC-D-356 netlist (exact)")
    elif result.net_source == "copper":
        result.notes.append("nets traced from the copper of the Gerber layers; pin numbers by rule where marked")
