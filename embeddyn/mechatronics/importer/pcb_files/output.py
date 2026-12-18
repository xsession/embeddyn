"""Results of a board read from its files: KiCad netlist, JSON report, overlay pictures per side and a draft
net-label schematic (the same files as the photo reader writes)."""
from __future__ import annotations

import colorsys
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ..kicad_netlist import Component, Net, Netlist, Node
from ..pcb_photo.output import _num, net_label_svg
from ..schematic_scan.assemble import write_kicad_netlist
from .board import FilesResult, _natural
from .raster import Grid, rasterise

OVERLAY_MAX = 1600                      # px, the longer side of an overlay picture


def netlist(result: FilesResult, source: Path) -> Netlist:
    out = Netlist(source=source)
    names = {(part.ref, p.pin): p.name for part in result.parts for p in part.pins if p.name}
    for part in result.parts:
        fields = {k: v for k, v in (("MPN", part.part_number), ("Manufacturer", part.manufacturer),
                                    ("Footprint", part.footprint), ("Side", part.side)) if v}
        out.components[part.ref] = Component(ref=part.ref, value=part.value or part.part_number or "",
                                             footprint=part.package or part.footprint, fields=fields)
    for name, nodes in result.nets.items():
        out.nets.append(Net(name=name, nodes=[Node(ref=r, pin=p, pin_name=names.get((r, p), "")) for r, p in nodes]))
    return out


def report(result: FilesResult) -> dict:
    parts = []
    for part in result.parts:
        ext = part.extent()
        parts.append({
            "ref": part.ref, "value": part.value, "package": part.package, "footprint": part.footprint,
            "part_number": part.part_number, "manufacturer": part.manufacturer, "kind": part.kind,
            "side": part.side, "source": part.source,
            "centre_mm": [round(part.x, 3), round(part.y, 3)] if part.x is not None else None,
            "rotation_deg": part.rotation,
            "size_mm": [round(ext[2] - ext[0], 2), round(ext[3] - ext[1], 2)] if ext else None,
            "pins": [{"pin": p.pin, "name": p.name, "net": p.net, "guessed": p.guessed, "numbered_by": p.source,
                      "side": p.side, "at_mm": [round(p.x, 3), round(p.y, 3)],
                      "pad_mm": [round(p.w, 3), round(p.h, 3)], "hole_mm": round(p.hole, 3)} for p in part.pins],
            "notes": part.notes,
        })
    board = result.board
    return {
        "source": "board files", "net_source": result.net_source, "exact_nets": result.exact,
        "board_mm": [round(board[2] - board[0] - 2, 2), round(board[3] - board[1] - 2, 2)] if board else None,
        "origin_mm": [round(board[0] + 1, 3), round(board[1] + 1, 3)] if board else None,
        "px_per_mm": round(result.grid.px, 3) if result.grid else None,
        "layers": result.layers, "inputs": result.inputs,
        "holes": {"plated": sum(1 for h in result.holes if h.plated), "non_plated": sum(1 for h in result.holes
                                                                                         if not h.plated),
                  "vias": len(result.vias)},
        "parts": parts, "nets": {k: [f"{r}.{p}" for r, p in v] for k, v in result.nets.items()},
        "bom": {ref: {"value": row.value, "package": row.package, "part_number": row.part_number,
                      "manufacturer": row.manufacturer} for ref, row in (result.assembly.bom.items()
                                                                          if result.assembly else [])},
        "notes": result.notes,
    }


def _colour(k: int) -> tuple[int, int, int]:
    h = (k * 0.6180339887) % 1.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.8, 1.0)
    return int(r * 255), int(g * 255), int(b * 255)


def overlay_grid(result: FilesResult) -> Grid | None:
    if result.board is None:
        return None
    x0, y0, x1, y1 = result.board
    px = OVERLAY_MAX / max(x1 - x0, y1 - y0, 1e-3)
    if result.grid is not None:
        px = min(px, result.grid.px)
    return Grid(x0, y0, x1, y1, px)


def overlay(result: FilesResult, side: str, path: Path) -> tuple[Path, Grid]:
    """The board seen from the top (the bottom side is not mirrored): copper of ``side`` coloured by net (nets with
    part pins in colour, the rest grey), outline, holes, parts boxed with their reference, pins as dots (green:
    exact or certain, red: number guessed)."""
    grid = overlay_grid(result)
    w, h = grid.size
    base = np.zeros((h, w, 3), np.uint8)
    base[:] = (16, 42, 28)
    layer = None
    if result.copper:
        layer = result.copper[0] if side == "top" else result.copper[-1]
        if side == "bottom" and len(result.copper) == 1:
            layer = None
    if layer is not None and result.roots is not None:
        used = {result.node_root(p.node) for part in result.parts for p in part.pins if p.node}
        order = {r: k for k, r in enumerate(sorted(used))}
        lut = np.zeros((layer.count + 1, 3), np.uint8)
        lut[1:] = (110, 110, 110)
        for label in range(1, layer.count + 1):
            root = int(result.roots[layer.offset + label])
            if root in order:
                lut[label] = _colour(order[root])
        src = result.grid
        rows = np.clip(((np.arange(h) + 0.5) / grid.px * src.px).astype(int), 0, layer.labels.shape[0] - 1)
        cols = np.clip(((np.arange(w) + 0.5) / grid.px * src.px).astype(int), 0, layer.labels.shape[1] - 1)
        labels = layer.labels[np.ix_(rows, cols)]
        sel = labels > 0
        base[sel] = (0.25 * base[sel] + 0.75 * lut[labels[sel]]).astype(np.uint8)
    image = Image.fromarray(base)
    d = ImageDraw.Draw(image)
    # silkscreen and outline of this side, thin
    for key, info in result.infos.items():
        if (info.kind == "silk" and (info.side or "top") == side) or info.kind == "outline":
            mask = rasterise(result.gerbers[key], grid, min_width=1.0)
            colour = (235, 235, 235) if info.kind == "outline" else (170, 170, 150)
            arr = np.asarray(image).copy()
            arr[mask] = (0.5 * arr[mask] + 0.5 * np.array(colour)).astype(np.uint8) if info.kind == "silk" else colour
            image = Image.fromarray(arr)
            d = ImageDraw.Draw(image)
    for hole in result.holes:
        cx, cy = grid.to_px(hole.x, hole.y)
        r = max(1.0, hole.diameter / 2 * grid.px)
        if hole.end:
            ex, ey = grid.to_px(*hole.end)
            d.line([(cx, cy), (ex, ey)], fill=(0, 0, 0), width=int(2 * r))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(0, 0, 0))
    for x, y in result.vias:
        cx, cy = grid.to_px(x, y)
        d.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], outline=(0, 230, 230))
    for part in result.parts:
        if not _on(part, side):
            continue
        box = part_box(part, grid)
        if box is None:
            continue
        d.rectangle(box, outline=(255, 255, 255) if part.pins else (200, 200, 120), width=1)
        label = part.ref + (f" {part.value}" if part.value else "")
        d.text((box[0], max(0, box[1] - 11)), label, fill=(255, 255, 0))
        for p in part.pins:
            if p.side not in (side, "both"):
                continue
            x, y = grid.to_px(p.x, p.y)
            r = 2.5
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 80, 80) if p.guessed else (80, 255, 80))
    image.save(path)
    return path, grid


def _on(part, side: str) -> bool:
    if part.pins:
        sides = {p.side for p in part.pins}
        if part.side == side:
            return True
        return side in sides and part.side != side and sides != {"both"}
    return part.side == side


def part_box(part, grid: Grid) -> tuple[float, float, float, float] | None:
    ext = part.extent()
    if ext is None:
        return None
    c0, r0 = grid.to_px(ext[0], ext[3])
    c1, r1 = grid.to_px(ext[2], ext[1])
    pad = 2
    return c0 - pad, r0 - pad, c1 + pad, r1 + pad


def schematic_svg(result: FilesResult, path: Path) -> Path:
    pin_nets = {(r, p): name for name, nodes in result.nets.items() for r, p in nodes}
    order = {"U": 0, "IC": 0, "Q": 1, "D": 2, "LED": 2, "Y": 3, "L": 4, "R": 5, "C": 6}
    parts = sorted([p for p in result.parts if p.pins],
                   key=lambda p: (order.get("".join(ch for ch in p.ref if ch.isalpha()), 9), _num(p.ref)))
    boxes = [(p.ref, p.value or p.package,
              [(pin.pin, pin.guessed) for pin in sorted(p.pins, key=lambda q: _natural(q.pin))]) for p in parts]
    title = "Draft schematic from the board files: net labels at each pin " + \
            ("(nets exact)" if result.exact else "(nets traced from copper; red: pin number guessed)")
    return net_label_svg(boxes, pin_nets, path, title)


def write_all(result: FilesResult, out: Path, source: Path | None = None) -> dict[str, Path]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for stale in list(out.glob("overlay-*.png")):
        stale.unlink()
    files: dict[str, Path] = {"netlist": write_kicad_netlist(netlist(result, source or out), out / "board.net",
                                                             tool="embeddyn pcb_files")}
    (out / "board.json").write_text(json.dumps(report(result), indent=2) + "\n", encoding="utf-8")
    files["report"] = out / "board.json"
    if result.board is not None:
        files["overlay_top"] = overlay(result, "top", out / "overlay-top.png")[0]
        if len(result.copper) > 1 or any(p.side == "bottom" for p in result.parts):
            files["overlay_bottom"] = overlay(result, "bottom", out / "overlay-bottom.png")[0]
    files["schematic"] = schematic_svg(result, out / "schematic.svg")
    return files


def sides(result: FilesResult) -> list[str]:
    out = ["top"] if result.board is not None else []
    if result.board is not None and (len(result.copper) > 1 or any(p.side == "bottom" for p in result.parts)):
        out.append("bottom")
    return out
