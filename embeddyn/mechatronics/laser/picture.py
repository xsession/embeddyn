"""Pictures for the laser: grey values made into dots or powers, and the outlines of a picture as curves."""
from __future__ import annotations

import base64
import io
import re
from typing import Any

import numpy as np

from . import shapes

MOST = 60_000_000                                          # points of a picture that is read
# error diffusion: (dx, dy, share), and what the shares are divided by
SPREAD = {
    "floyd": (((1, 0, 7), (-1, 1, 3), (0, 1, 5), (1, 1, 1)), 16),
    "jarvis": (((1, 0, 7), (2, 0, 5), (-2, 1, 3), (-1, 1, 5), (0, 1, 7), (1, 1, 5), (2, 1, 3), (-2, 2, 1), (-1, 2, 3), (0, 2, 5), (1, 2, 3), (2, 2, 1)), 48),
    "stucki": (((1, 0, 8), (2, 0, 4), (-2, 1, 2), (-1, 1, 4), (0, 1, 8), (1, 1, 4), (2, 1, 2), (-2, 2, 1), (-1, 2, 2), (0, 2, 4), (1, 2, 2), (2, 2, 1)), 42),
    "atkinson": (((1, 0, 1), (2, 0, 1), (-1, 1, 1), (0, 1, 1), (1, 1, 1), (0, 2, 1)), 8),
}
WAYS = ("grey", "threshold", *SPREAD, "ordered", "halftone", "sketch")


def opened(data: Any) -> np.ndarray:
    """A file's bytes, or a data URL, as darkness: (rows, columns) from 0 (white, or nothing) to 1 (black), the top row first."""
    from PIL import Image, ImageOps
    if isinstance(data, str):
        found = re.fullmatch(r"data:image/[\w.+-]+;base64,(.*)", data, re.S)
        if not found:
            raise ValueError("this is no picture")
        data = base64.b64decode(found[1])
    Image.MAX_IMAGE_PIXELS = MOST
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        if image.width * image.height > MOST:
            raise ValueError(f"this picture has {image.width * image.height / 1e6:.0f} million points; {MOST // 1_000_000} million are the most")
        if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
            image = image.convert("RGBA")
            image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
        return 1 - np.asarray(image.convert("L"), dtype=np.float32) / 255
    except (OSError, Image.DecompressionBombError):
        raise ValueError("this picture cannot be read: it is damaged, or of an unknown kind") from None


def sized(dark: np.ndarray, width: int, height: int) -> np.ndarray:
    from PIL import Image
    if width * height > MOST:
        raise ValueError("the lines are too close together for a picture of this size")
    way = Image.Resampling.BOX if width < dark.shape[1] else Image.Resampling.BICUBIC
    return np.clip(np.asarray(Image.fromarray(dark.astype(np.float32), "F").resize((max(1, width), max(1, height)), way)), 0, 1)


def tuned(dark: np.ndarray, how: dict[str, Any]) -> np.ndarray:
    """brightness and contrast from -100 to 100, gamma, sharpen in percent, invert."""
    light = 1 - dark
    if sharp := float(how.get("sharpen") or 0):
        from scipy.ndimage import gaussian_filter
        light = light + sharp / 100 * (light - gaussian_filter(light, float(how.get("radius") or 2)))
    contrast = np.clip(float(how.get("contrast") or 0), -100, 100) / 100
    light = (light - 0.5) * ((1 + contrast) / max(1.004 - contrast, 1e-3)) + 0.5 + float(how.get("brightness") or 0) / 100
    light = np.clip(light, 0, 1) ** (1 / max(0.05, float(how.get("gamma") or 1)))
    return light if how.get("invert") else 1 - light


def _diffused(dark: np.ndarray, way: str) -> np.ndarray:
    """All points that do not wait for each other at once: those with the same x + 3 y."""
    spread, whole = SPREAD[way]
    rows, columns = dark.shape
    edge = 3
    work = np.zeros((rows + edge, columns + 2 * edge), dtype=np.float32)
    work[:rows, edge:-edge] = dark
    wide = work.shape[1]
    flat, out = work.ravel(), np.zeros(work.size, dtype=bool)
    shares = [(dy * wide + dx, k / whole) for dx, dy, k in spread]
    for t in range(columns + 3 * (rows - 1)):
        low, high = max(0, -(-(t - columns + 1) // 3)), min(rows - 1, t // 3)
        y = np.arange(low, high + 1)
        at = y * wide + edge + t - 3 * y
        value = flat[at]
        on = value > 0.5
        out[at] = on
        rest = value - on
        for step, share in shares:
            flat[at + step] += rest * share
    return out.reshape(work.shape)[:rows, edge:-edge].astype(np.float32)


def dots(dark: np.ndarray, how: dict[str, Any], per_mm: float = 10.0) -> np.ndarray:
    """What the laser does at each point, from 0 to 1."""
    way = how.get("way") or "jarvis"
    if way not in WAYS:
        raise ValueError(f"unknown way to engrave a picture: {way!r}")
    dark = tuned(dark, how)
    if way == "grey":
        return dark
    if way == "threshold":
        return (dark > float(how.get("threshold") or 50) / 100).astype(np.float32)
    if way == "sketch":
        from scipy.ndimage import gaussian_filter
        edges = gaussian_filter(1 - dark, max(0.5, 0.1 * per_mm)) - (1 - dark)
        return (edges > 0.02 + float(how.get("threshold") or 50) / 1000).astype(np.float32)
    rows, columns = dark.shape
    if way == "ordered":
        bayer = np.array([[0]])
        for _ in range(3):
            bayer = np.block([[4 * bayer, 4 * bayer + 2], [4 * bayer + 3, 4 * bayer + 1]])
        level = (bayer + 0.5) / 64
        return (dark > np.tile(level, (rows // 8 + 1, columns // 8 + 1))[:rows, :columns]).astype(np.float32)
    if way == "halftone":
        size, turn = per_mm / max(0.1, float(how.get("cells") or 1.5)), np.radians(float(how.get("angle") or 45))
        y, x = np.mgrid[0:rows, 0:columns]
        u, v = (x * np.cos(turn) + y * np.sin(turn)) * 2 * np.pi / size, (-x * np.sin(turn) + y * np.cos(turn)) * 2 * np.pi / size
        level = np.cos(u) + np.cos(v)
        order = np.argsort(level.ravel(), kind="stable")                     # as many points as the grey value asks for
        rank = np.empty(level.size, dtype=np.float32)
        rank[order] = np.arange(level.size) / level.size
        return (dark > 1 - rank.reshape(level.shape)).astype(np.float32)
    return _diffused(dark, way)


def traced(dark: np.ndarray, width: float, height: float, threshold: float = 50.0, smooth: float = 1.0, least: float = 2.0, lower: float = 0.0, line: bool = False) -> list[shapes.Path]:
    """The edges of what is darker than ``threshold`` percent (and lighter than ``lower``, if given), as closed curves over width x height mm.
    ``least``: mm² below which a spot is left out. ``line``: the middle of thin strokes instead of both their edges."""
    import cv2
    from scipy.ndimage import gaussian_filter1d
    rows, columns = dark.shape
    grow = max(1, min(4, int(1600 / max(rows, columns))))
    image = cv2.resize(dark, None, fx=grow, fy=grow, interpolation=cv2.INTER_CUBIC) if grow > 1 else dark
    if smooth:
        image = cv2.GaussianBlur(image, (0, 0), 0.5 * float(smooth) * grow)
    mask = image > threshold / 100
    if lower:
        mask &= image < 1 - lower / 100
    sx, sy = width / (columns * grow), height / (rows * grow)
    off = max(0.3 * grow * max(sx, sy), 0.01) * (0.4 + 0.6 * float(smooth))
    if line:
        return _middles(mask, sx, sy, height, off, least)
    # the edge runs between the points, where the grey value crosses the threshold: contours of a field, not of a mask
    mask = np.pad(mask, 1)
    found, _ = cv2.findContours(cv2.resize(mask.astype(np.uint8), None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    made = []
    for contour in found:
        points = contour[:, 0, :].astype(np.float64) / 2 - 0.75
        if len(points) < 8 or abs(cv2.contourArea(contour)) / 4 * sx * sy < least:
            continue
        # the steps of the raster are taken out; one point is left for each of the picture's
        points = gaussian_filter1d(points, grow * (0.6 + float(smooth)), axis=0, mode="wrap")[::2 * grow]
        path = shapes.smooth(np.c_[points[:, 0] * sx, height - points[:, 1] * sy], True, off, 38)
        made.append({**path, "nodes": np.clip(path["nodes"], 0, [width, height] * 3).tolist()})                # nothing outside the picture
    return made


def _middles(mask: np.ndarray, sx: float, sy: float, height: float, off: float, least: float) -> list[shapes.Path]:
    """Zhang and Suen's thinning, then the lines that are left are followed from their ends and crossings."""
    a = np.pad(mask, 1).astype(np.uint8)
    for _ in range(400):
        gone = 0
        for odd in (False, True):
            p = [np.roll(a, s, (0, 1)) for s in ((1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1))]       # from above, clockwise
            near = sum(q.astype(np.int16) for q in p)
            turns = sum(((p[k] == 0) & (p[(k + 1) % 8] == 1)).astype(np.int16) for k in range(8))
            n, e, s, w = p[0], p[2], p[4], p[6]
            free = ((n * e * w == 0) & (n * s * w == 0)) if odd else ((n * e * s == 0) & (e * s * w == 0))
            out = (a == 1) & (near >= 2) & (near <= 6) & (turns == 1) & free
            gone += int(out.sum())
            a[out] = 0
        if not gone:
            break
    points = {(int(y), int(x)) for y, x in np.argwhere(a)}

    def around(p: tuple[int, int]) -> list[tuple[int, int]]:
        straight = [q for q in ((p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0] + 1, p[1]), (p[0], p[1] - 1)) if q in points]
        return straight + [q for dy in (-1, 1) for dx in (-1, 1) if (q := (p[0] + dy, p[1] + dx)) in points and (p[0] + dy, p[1]) not in points and (p[0], p[1] + dx) not in points]
    used: set[frozenset[tuple[int, int]]] = set()
    made = []

    def follow(p: tuple[int, int], q: tuple[int, int]) -> list[tuple[int, int]]:
        way = [p, q]
        used.add(frozenset((p, q)))
        while len(around(way[-1])) == 2:
            ahead = [r for r in around(way[-1]) if frozenset((way[-1], r)) not in used]
            if not ahead:
                break
            used.add(frozenset((way[-1], ahead[0])))
            way.append(ahead[0])
        return way
    ends = [p for p in points if len(around(p)) != 2]
    for p in [*ends, *points]:
        for q in around(p):
            if frozenset((p, q)) not in used:
                way = np.array(follow(p, q), dtype=np.float64)
                xy = np.c_[(way[:, 1] - 0.5) * sx, height - (way[:, 0] - 0.5) * sy]
                far = float(np.hypot(*(xy[1:] - xy[:-1]).T).sum())
                if far >= max(least, 3 * max(sx, sy)):
                    made.append(shapes.smooth(xy, bool(len(way) > 3 and (way[0] == way[-1]).all()), off * 1.5, 60))
    return made
