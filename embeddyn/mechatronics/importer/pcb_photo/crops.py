"""One upright picture per part that may carry a marking, for a person to read and type, the largest ICs first.

Every picture is cut from the sharpest photo that shows the part: the original board photo (not the straightened copy)
or a close-up whose body was found on the part. It is turned so that the marking reads upright, when OCR found its
direction, else to the body's long axis; a bottom part is shown as seen from below.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

from .image import homography, load
from .parts import Part

LONGEST = 480                    # px, the longer side of a picture
MARGIN_MM = 0.4


def expects_marking(part: Part) -> bool:
    """Ceramic capacitors and other small light bodies carry none."""
    return bool(part.marking) or part.tone == "dark" or len(part.pads) > 2


def order(part: Part) -> tuple:
    """Controllers and other many-pin parts first, connectors and mechanical parts last."""
    last = part.kind in ("mechanical", "battery", "connector")
    return last, -len(part.pads), -part.length * part.width, part.ref


def directions(part: Part) -> tuple[tuple[float, float], tuple[float, float]]:
    """(right, up) of the picture on the board: unit vectors in board pixels, y down."""
    if part.marking:
        ux, uy = part.up
    else:
        ux, uy = math.sin(part.angle), -math.cos(part.angle)
        if uy > 1e-9 or (abs(uy) <= 1e-9 and ux > 0):
            ux, uy = -ux, -uy
    norm = math.hypot(ux, uy) or 1.0
    ux, uy = ux / norm, uy / norm
    right = (-uy, ux) if part.side == "top" else (uy, -ux)          # the bottom photo is kept mirrored
    return right, (ux, uy)


class _Photos:
    """The photos a part can be cut from; each file is read once."""

    def __init__(self, result):
        self.result = result
        self.files: dict[str, np.ndarray] = {}

    def pixels(self, path: str) -> np.ndarray:
        if path not in self.files:
            self.files[path] = load(Path(path))
        return self.files[path]

    def sources(self, part: Part):
        """(path, board px -> photo px) of every photo with this part."""
        side = self.result.top if part.side == "top" else self.result.bottom
        height, width = side.balanced.shape[:2]
        board = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype=float)
        matrix = homography(board, side.image.corners)
        if side.image.mirrored:
            matrix = matrix @ np.array([[-1.0, 0, width - 1], [0, 1, 0], [0, 0, 1]])
        yield str(side.image.source), matrix
        from .reader import _bodies_on, _to_board
        for reader, m, body in _bodies_on(part, self.result.readers, self.result.px_per_mm):
            if m is None or body.word:
                continue
            scale = math.sqrt(abs(np.linalg.det(m[:, :2])))
            if not all(0.6 < a * scale / max(b, 1e-6) < 1.6 for a, b in ((body.length, part.length), (body.width, part.width))):
                continue
            x, y = _to_board(m, body.cx, body.cy)                   # a close-up is placed to a millimetre or so: centre it on the body
            forward = np.vstack([m, [0, 0, 1]])
            forward[0, 2] += part.cx - x
            forward[1, 2] += part.cy - y
            photo = self.pixels(reader.source)
            shrunk = max(photo.shape[:2]) / max(reader.grey.shape)
            yield reader.source, np.diag([shrunk, shrunk, 1.0]) @ np.linalg.inv(forward)


def _apply(matrix: np.ndarray, points: np.ndarray) -> np.ndarray:
    out = points @ matrix[:, :2].T + matrix[:, 2]
    return out[..., :2] / out[..., 2:]


def cut(part: Part, photos: _Photos, px_per_mm: float) -> tuple[np.ndarray, str, float] | None:
    """(picture, photo it is from, photo pixels per mm)."""
    right, up = (np.array(v) for v in directions(part))
    centre = np.array([part.cx, part.cy])
    offsets = np.array(part.corners()) - centre
    margin = MARGIN_MM * px_per_mm
    half_w, half_h = np.abs(offsets @ right).max() + margin, np.abs(offsets @ up).max() + margin
    corners = np.array([centre + a * half_w * right + b * half_h * up for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))])
    best = None
    for path, matrix in photos.sources(part):
        height, width = photos.pixels(path).shape[:2]
        seen = _apply(matrix, corners)
        if (seen < -2).any() or (seen > (width + 1, height + 1)).any():
            continue
        density = float(np.linalg.norm(seen[1] - seen[0]) / (2 * half_w))        # photo px per board px
        if best is None or density > best[0]:
            best = density, path, matrix
    if best is None:
        return None
    density, path, matrix = best
    zoom = LONGEST / (2 * max(half_w, half_h))
    fine = max(1, math.ceil(density / zoom))                       # more pixels in the photo than in the picture: average them
    cols, rows = max(8, round(2 * half_w * zoom)), max(8, round(2 * half_h * zoom))
    xs = ((np.arange(cols * fine) + 0.5) / (cols * fine) * 2 - 1) * half_w
    ys = (1 - (np.arange(rows * fine) + 0.5) / (rows * fine) * 2) * half_h
    points = _apply(matrix, centre + xs[None, :, None] * right + ys[:, None, None] * up)
    photo = photos.pixels(path)
    picture = np.stack([ndimage.map_coordinates(photo[..., c], [points[..., 1], points[..., 0]], output=np.float32, order=1, mode="nearest")
                        for c in range(3)], axis=-1)
    picture = picture.reshape(rows, fine, cols, fine, 3).mean(axis=(1, 3))
    low, high = np.percentile(picture.mean(axis=-1), (1, 99.7))     # laser marks are faint: use the whole range
    picture = np.clip((picture - low) * 255 / max(high - low, 24), 0, 255).astype(np.uint8)
    return picture, path, density * px_per_mm


def marking_crops(result, folder: Path) -> list[dict]:
    """Write the pictures as ``folder/<ref>.jpg``; one row per part, in the order to work through."""
    folder.mkdir(parents=True, exist_ok=True)
    photos = _Photos(result)
    rows = []
    for part in sorted(filter(expects_marking, result.parts), key=order):
        found = cut(part, photos, result.px_per_mm)
        if found is None:
            continue
        picture, path, density = found
        target = folder / f"{part.ref}.jpg"
        Image.fromarray(picture).save(target, quality=90)
        right, up = directions(part)
        rows.append({"ref": part.ref, "image": str(target), "width": picture.shape[1], "height": picture.shape[0], "photo": Path(path).name,
                     "px_per_mm": round(density, 1), "right": [round(v, 5) for v in right], "up": [round(v, 5) for v in up]})
    return rows
