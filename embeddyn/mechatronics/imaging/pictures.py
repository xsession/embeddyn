"""Images as pictures: grey or hot colours, with a scale bar and a few words on them. Every image says that it is simulated."""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np

NOTE = "SIMULATED - NOT FOR DIAGNOSIS"
_HOT = np.array([(0, 0, 0), (90, 8, 40), (200, 40, 10), (250, 150, 10), (255, 235, 110), (255, 255, 255)], float)


def colours(values: np.ndarray, top: float | None = None, look: str = "hot") -> np.ndarray:
    """[rows, columns] -> 8-bit RGB. ``look``: hot (dark is empty) or grey (white is empty, as gamma cameras print)."""
    top = float(values.max()) if top is None else top
    v = np.clip(values / top if top > 0 else np.zeros_like(values, float), 0, 1)
    if look == "grey":
        return np.repeat(np.round(255 * (1 - v)).astype(np.uint8)[..., None], 3, -1)
    at = v * (len(_HOT) - 1)
    k = np.minimum(at.astype(int), len(_HOT) - 2)
    return np.round(_HOT[k] + (at - k)[..., None] * (_HOT[k + 1] - _HOT[k])).astype(np.uint8)


def _enlarge(picture: np.ndarray, times: float) -> Any:
    from PIL import Image as Picture
    drawn = Picture.fromarray(picture)
    return drawn.resize((max(1, round(drawn.width * times)), max(1, round(drawn.height * times))), Picture.BICUBIC)


def sheet(tiles: Sequence[tuple[str, np.ndarray]], width: int = 960, words: str = "", bar: tuple[float, str] | None = None) -> np.ndarray:
    """Tiles side by side at one scale, a title on each, a line of words and the note below; RGB. ``bar``: (pixels, its label)."""
    from PIL import Image as Picture, ImageDraw
    gap, head, foot = 6, 18, 34
    times = (width - gap * (len(tiles) + 1)) / sum(t.shape[1] for _, t in tiles)
    drawn = [_enlarge(t, times) for _, t in tiles]
    high = head + max(d.height for d in drawn) + foot
    whole = Picture.new("RGB", (width, high + high % 2), (18, 20, 24))
    pen, left = ImageDraw.Draw(whole), gap
    for (title, _), tile in zip(tiles, drawn):
        whole.paste(tile, (left, head))
        pen.text((left + 2, 3), title, fill=(225, 225, 225))
        left += tile.width + gap
    base = whole.height - foot
    pen.text((gap, base + 4), words, fill=(200, 200, 200))
    pen.text((gap, base + 18), NOTE, fill=(255, 170, 60))
    if bar:
        long = bar[0] * times
        pen.line((width - gap - long, base + 12, width - gap, base + 12), fill=(235, 235, 235), width=3)
        pen.text((width - gap - long, base + 17), bar[1], fill=(200, 200, 200))
    return np.asarray(whole)


def slices(values: np.ndarray, at: Sequence[int]) -> list[tuple[str, np.ndarray]]:
    """The three cuts through a point of an image [x, y, z], as a doctor sees them: from the feet, from the front, from the left."""
    i, j, k = at
    return [("across (seen from the feet)", values[i].T[::-1, ::-1]), ("front", values[:, :, k][::-1, ::-1]), ("side", values[:, j, :][::-1, ::-1])]


def png(rgb: np.ndarray) -> bytes:
    from ..adapters.renode_display import encode_png
    return encode_png(rgb.shape[1], rgb.shape[0], rgb.tobytes())
