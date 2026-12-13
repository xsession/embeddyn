"""The board cut out of a maker's catalogue photo: a straight view from above on a plain background.

Phone photos go through ``importers.straighten_photo`` instead, which undoes their perspective."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from . import manual


def cut_out(photo: Path, output: Path, size: tuple[float, float] | None) -> dict[str, Any] | None:
    """Write the board alone to ``output``: {size, portrait}. None when the photo is not a straight view from above, or
    nothing in it has the board's proportions."""
    import numpy as np
    from PIL import Image
    with Image.open(photo) as opened:
        image = opened.convert("RGBA")
    ground = Image.new("RGBA", image.size, "white")
    ground.alpha_composite(image)
    image = ground.convert("RGB")
    pixels = np.asarray(image, dtype=np.int16)
    best = None
    things = _things(pixels)
    largest = (things[0][2] - things[0][0]) * (things[0][3] - things[0][1])
    for x0, y0, x1, y1, full in things:
        w, h = x1 - x0, y1 - y0
        if w * h < 0.6 * largest:                          # what lies beside the board, such as a logo
            break
        if min(w, h) < 60 or full < 0.8:                   # a slanted view fills less of its frame
            continue
        detail = np.abs(np.diff(pixels[y0:y1, x0:x1], axis=1)).max(axis=2)
        if (detail > 20).mean() < 0.06:                    # a logo, not a board full of parts
            continue
        box, error = (x0, y0, x1, y1), 0.0
        if size:
            error = min(abs(math.log(w / h * size[1] / size[0])), abs(math.log(w / h * size[0] / size[1])))
            if error > 0.035:                              # a plug stands out, or a shadow: look for the board's own edges
                pad = 3
                left, top = max(0, x0 - pad), max(0, y0 - pad)
                found = manual.fit(pixels[top:y1 + pad, left:x1 + pad], [size], 0.85)
                if found and found[0] > 1.3:
                    a, t, b, u = found[1]
                    box, error = (left + a, top + t, left + b, top + u), 0.02
            if error > 0.06:
                continue
        score = (box[2] - box[0]) * (box[3] - box[1]) * (1 - 4 * error)
        if best is None or score > best[0]:
            best = (score, box)
    if best is None:
        return None
    x0, y0, x1, y1 = best[1]
    board = image.crop((x0, y0, x1, y1))
    output.parent.mkdir(parents=True, exist_ok=True)
    board.thumbnail((1600, 1600))
    board.save(output, quality=92)
    w, h = x1 - x0, y1 - y0
    if size:
        size = size if (w > h) == (size[0] > size[1]) or abs(w - h) < 0.03 * w else size[::-1]
    return {"size": size, "ratio": w / h}


def _things(pixels: Any) -> list[tuple[int, int, int, int, float]]:
    """What stands out from the plain background: (left, top, right, bottom, how full the frame is), largest first."""
    import numpy as np
    step = max(1, max(pixels.shape[:2]) // 320)
    small = pixels[::step, ::step]
    rim = np.concatenate([small[0], small[-1], small[:, 0], small[:, -1]])
    plain = np.median(rim, axis=0)
    whole = [(0, 0, pixels.shape[1], pixels.shape[0], 1.0)]
    if (np.abs(rim - plain).max(axis=1) > 24).mean() > 0.5:          # the board fills the picture
        return whole
    mask = np.abs(small - plain).max(axis=2) > 24
    # background is what the rim reaches; holes inside a thing belong to it
    outside = np.zeros_like(mask)
    stack = [(y, x) for y in range(mask.shape[0]) for x in range(mask.shape[1]) if (y in (0, mask.shape[0] - 1) or x in (0, mask.shape[1] - 1)) and not mask[y, x]]
    for y, x in stack:
        outside[y, x] = True
    _spread(outside, ~mask, stack)
    left = ~outside
    out = []
    for y, x in np.argwhere(left):
        if not left[y, x]:
            continue
        thing = np.zeros_like(left)
        thing[y, x] = True
        _spread(thing, left, [(y, x)])
        left &= ~thing
        rows, columns = np.flatnonzero(thing.sum(axis=1) > 2), np.flatnonzero(thing.sum(axis=0) > 2)
        if len(rows) < 12 or len(columns) < 12:
            continue
        # a plug that stands out of the edge is not the board: where most of the width is there
        across, along = thing.sum(axis=1), thing.sum(axis=0)
        rows, columns = np.flatnonzero(across > 0.5 * np.percentile(across[rows], 90)), np.flatnonzero(along > 0.5 * np.percentile(along[columns], 90))
        y0, y1, x0, x1 = rows[0], rows[-1] + 1, columns[0], columns[-1] + 1
        full = float(thing[y0:y1, x0:x1].mean())
        out.append((int(x0 * step), int(y0 * step), int(min(x1 * step, pixels.shape[1])), int(min(y1 * step, pixels.shape[0])), full))
    return sorted(out, key=lambda t: -(t[2] - t[0]) * (t[3] - t[1]))[:6] or whole


def _spread(filled: Any, allowed: Any, stack: list[tuple[int, int]]) -> None:
    height, width = allowed.shape
    while stack:
        y, x = stack.pop()
        for j, i in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= j < height and 0 <= i < width and allowed[j, i] and not filled[j, i]:
                filled[j, i] = True
                stack.append((j, i))
