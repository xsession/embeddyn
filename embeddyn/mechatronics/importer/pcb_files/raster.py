"""Draw Gerber layers into pixel grids (board millimetres, y up, to image rows, y down), with polarity.

Objects are drawn in file order: dark ones set pixels, clear ones (``%LPC%``) reset them. A flash whose aperture has
clear parts (thermals, macros with exposure off) is drawn into its own small picture first, so that its clear parts
only cut the flash and not the copper under it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw

from .gerber import Draw, Flash, Layer, Region, shapes_bbox

MAX_PIXELS = 12_000_000            # per layer: labels are int32, a few layers stay well below 1 GB


@dataclass
class Grid:
    x0: float
    y0: float
    x1: float
    y1: float
    px: float                       # pixels per mm

    @property
    def size(self) -> tuple[int, int]:
        return max(1, int(math.ceil((self.x1 - self.x0) * self.px))), \
            max(1, int(math.ceil((self.y1 - self.y0) * self.px)))

    def to_px(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.x0) * self.px, (self.y1 - y) * self.px

    def to_mm(self, col: float, row: float) -> tuple[float, float]:
        return self.x0 + col / self.px, self.y1 - row / self.px

    def scaled(self, px: float) -> "Grid":
        return Grid(self.x0, self.y0, self.x1, self.y1, px)


def choose_px(width_mm: float, height_mm: float, wanted: float | None = None) -> float:
    """Pixels per mm: 25 (0.04 mm), less for big boards so a layer stays under MAX_PIXELS."""
    px = wanted or 25.0
    area = max(1.0, width_mm * height_mm)
    return max(2.0, min(px, math.sqrt(MAX_PIXELS / area)))


def _shape(draw: ImageDraw.ImageDraw, grid: Grid, shape, value: int, dx: float = 0.0, dy: float = 0.0) -> None:
    if shape[0] == "circle":
        cx, cy = grid.to_px(shape[1], shape[2])
        r = max(0.5, shape[3] * grid.px)
        draw.ellipse([cx - r - dx, cy - r - dy, cx + r - dx, cy + r - dy], fill=value)
    else:
        pts = [grid.to_px(x, y) for x, y in shape[1]]
        if len(pts) >= 3:
            draw.polygon([(x - dx, y - dy) for x, y in pts], fill=value)


def _hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def draw_object(image: Image.Image, draw: ImageDraw.ImageDraw, grid: Grid, obj, min_width: float = 0.0) -> None:
    value = 255 if getattr(obj, "dark", True) else 0
    if isinstance(obj, Flash):
        if obj.aperture.clear_inside:
            box = shapes_bbox(obj.shapes)
            if not box:
                return
            c0, r0 = grid.to_px(box[0], box[3])
            c1, r1 = grid.to_px(box[2], box[1])
            c0, r0 = int(math.floor(c0)) - 1, int(math.floor(r0)) - 1
            c1, r1 = int(math.ceil(c1)) + 1, int(math.ceil(r1)) + 1
            if c1 <= c0 or r1 <= r0 or (c1 - c0) * (r1 - r0) > 4_000_000:
                return
            mask = Image.new("L", (c1 - c0, r1 - r0), 0)
            md = ImageDraw.Draw(mask)
            for shape in obj.shapes:
                _shape(md, grid, shape, 255 if shape[-1] else 0, c0, r0)
            image.paste(value, (c0, r0, c1, r1), mask)
        else:
            for shape in obj.shapes:
                _shape(draw, grid, shape, value if shape[-1] else 255 - value)
    elif isinstance(obj, Draw):
        ap = obj.aperture
        pts = [grid.to_px(x, y) for x, y in obj.points]
        if ap.template == "R" and shapes_bbox(ap.shapes):
            box = shapes_bbox(ap.shapes)
            hw, hh = (box[2] - box[0]) / 2 * grid.px, (box[3] - box[1]) / 2 * grid.px
            for (ax, ay), (bx, by) in zip(pts, pts[1:] or pts):
                corners = [(px + sx * hw, py + sy * hh) for px, py in ((ax, ay), (bx, by))
                           for sx in (-1, 1) for sy in (-1, 1)]
                draw.polygon(_hull(corners), fill=value)
            return
        box = shapes_bbox(ap.shapes)
        width = (min(box[2] - box[0], box[3] - box[1]) if box else 0.0) * grid.px
        width = max(width, min_width, 1.0)
        r = width / 2
        if len(pts) == 1:
            pts = pts * 2
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if width <= 1.5:
                draw.line([(ax, ay), (bx, by)], fill=value, width=1)
                continue
            dx, dy = bx - ax, by - ay
            n = math.hypot(dx, dy)
            if n > 1e-9:
                nx, ny = -dy / n * r, dx / n * r
                draw.polygon([(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)],
                             fill=value)
        if width > 1.5:
            for x, y in pts:
                draw.ellipse([x - r, y - r, x + r, y + r], fill=value)
    elif isinstance(obj, Region):
        for contour in obj.contours:
            poly = [grid.to_px(x, y) for x, y in contour]
            if len(poly) >= 3:
                draw.polygon(poly, fill=value)


def rasterise(layer: Layer, grid: Grid, min_width: float = 0.0) -> np.ndarray:
    """The layer as a bool array (rows, cols); ``min_width`` (px) keeps thin outline strokes visible."""
    w, h = grid.size
    image = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(image)
    for obj in layer.objects:
        draw_object(image, draw, grid, obj, min_width)
    return np.asarray(image) > 127


def disc_values(labels: np.ndarray, grid: Grid, x: float, y: float, r_mm: float) -> np.ndarray:
    """Label values inside a disc (mm) on a label grid."""
    c, r = grid.to_px(x, y)
    rad = max(1.0, r_mm * grid.px)
    c0, c1 = int(max(0, math.floor(c - rad))), int(min(labels.shape[1], math.ceil(c + rad) + 1))
    r0, r1 = int(max(0, math.floor(r - rad))), int(min(labels.shape[0], math.ceil(r + rad) + 1))
    if c1 <= c0 or r1 <= r0:
        return np.zeros(0, labels.dtype)
    yy, xx = np.mgrid[r0:r1, c0:c1]
    sel = (xx + 0.5 - c) ** 2 + (yy + 0.5 - r) ** 2 <= rad * rad
    return labels[r0:r1, c0:c1][sel]


def label_at(labels: np.ndarray, grid: Grid, x: float, y: float, r_mm: float = 0.05) -> int:
    """The copper label at (x, y): the pixel itself, else the most common label within ``r_mm``."""
    c, r = grid.to_px(x, y)
    ci, ri = int(c), int(r)
    if 0 <= ri < labels.shape[0] and 0 <= ci < labels.shape[1] and labels[ri, ci]:
        return int(labels[ri, ci])
    vals = disc_values(labels, grid, x, y, r_mm)
    vals = vals[vals > 0]
    return int(np.bincount(vals).argmax()) if vals.size else 0
