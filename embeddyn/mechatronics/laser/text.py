"""Writing for the laser: as outlines, from the fonts of this computer (TrueType, OpenType), or as single lines that are engraved once.

Sizes are the height of a capital letter in mm, which is what one measures on the work, not the size of a print shop."""
from __future__ import annotations

import functools
import math
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

from . import shapes

LINE = "Single line"                                       # the font below
# A letter: its width, then lines, divided by "/". A point is x and y, each one digit; y 2 is the line one writes on, 6 the height of an "x", 9 of an "H".
_LETTERS = {
    " ": "3", '!': "0|0905/0302", '"': "2|0907/2927", '#': "4|1218/3238/0646/0444", '$': "4|4839190807163645444332120303/2921", '%': "5|0259/0809191808/4243535242",
    '&': "5|54031202120304152637382817161552", "'": "0|0907", '(': "2|29170422", ')': "2|09171402", '*': "4|2824/0735/0537", '+': "4|2327/0545", ',': "1|130201", '-': "3|0535",
    '.': "0|0203", '/': "4|0249", '0': "4|120308193948433212/0348", '1': "2|072922/0242", '2': "4|08193948460242", '3': "4|0819394847364543321203/1636", '4': "4|32390444",
    '5': "4|490906364543321203", '6': "4|483919080312324345361605", '7': "4|094912", '8': "4|16070819394847361605031232434536", '9': "4|031232434839190807163647", ':': "0|0304/0607",
    ';': "1|130201/1617", '<': "3|370533", '=': "4|0444/0646", '>': "3|073503", '?': "4|08193948472625/2322", '@': "6|6353321204081959685534251626374745", 'A': "4|0207294742/0545",
    'B': "4|02093948473645433202/0636", 'C': "4|4839190803123243", 'D': "4|02093948433202", 'E': "4|49090242/0636", 'F': "4|490902/0636", 'G': "4|48391908031232434525",
    'H': "4|0902/4942/0646", 'I': "2|0929/0222/1912", 'J': "3|3933221203", 'K': "4|0902/4905/1642", 'L': "4|090242", 'M': "6|0209356962", 'N': "4|02094249", 'O': "4|190803123243483919",
    'P': "4|02093948463505", 'Q': "4|190803123243483919/2442", 'R': "4|02093948463505/2542", 'S': "4|483919080716364543321203", 'T': "4|0949/2922", 'U': "4|090312324349",
    'V': "4|092249", 'W': "6|0912365269", 'X': "4|0942/4902", 'Y': "4|092549/2522", 'Z': "4|09490242", '[': "2|29090222", '\\': "4|0942", ']': "2|09292202", '^': "4|072947",
    '_': "4|0141", '`': "2|0927", 'a': "4|0516364542/441403123243", 'b': "4|0902/0516364543321203", 'c': "4|4536160503123243", 'd': "4|4942/4536160503123243",
    'e': "4|04444536160503123243", 'f': "3|39291812/0636", 'g': "4|4641301001/4536160503123243", 'h': "4|0902/0516364542", 'i': "0|0602/0809", 'j': "1|161100/1819",
    'k': "3|0902/3603/1432", 'l': "1|090312", 'm': "6|0602/0516263532/3546566562", 'n': "4|0602/0516364542", 'o': "4|160503123243453616", 'p': "4|0600/0516364543321203",
    'q': "4|4640/4536160503123243", 'r': "3|0602/05162636", 's': "4|45361605143443321203", 't': "3|19132232/0636", 'u': "4|0603123243/4642", 'v': "4|062246", 'w': "6|0612355266",
    'x': "4|0642/4602", 'y': "4|0622/4610", 'z': "4|06460242", '{': "3|392817160514132230", '|': "0|0900", '}': "3|091827263524231200", '~': "4|05163445", 'ß': "4|02081939483645433222",
    '°': "2|1807162718", '·': "0|0506", '–': "4|0545", '—': "6|0565", '×': "4|0743/4703", '÷': "4|0545/2223/2728", '±': "4|2428/0646/0343", '€': "4|4839190803123243/0636/0535",
    'Ø': "4|190803123243483919/0249", 'ø': "4|160503123243453616/0246", 'µ': "4|0600/03123243/4642", 'Ł': "4|090242/0527", 'ł': "2|190312/0426", 'ı': "0|0602",
    'Ω': "4|02120408193948443242",
}
_MARKS = {"\u0301": "0011", "\u0300": "1001", "\u0308": "0001/2021", "\u030b": "0011/2031", "\u0302": "001120", "\u030c": "011021", "\u0303": "00112031", "\u0304": "0020", "\u030a": "1001112010", "\u0307": "1011"}


def _lines(text: str) -> list[list[tuple[int, int]]]:
    return [[(int(part[k]), int(part[k + 1])) for k in range(0, len(part), 2)] for part in text.split("/") if part]


@functools.lru_cache(maxsize=1024)
def _single(letter: str) -> tuple[float, tuple[tuple[tuple[float, float], ...], ...]] | None:
    """(width, lines) in units of a seventh of a capital's height."""
    if letter in _LETTERS:
        width, _, rest = _LETTERS[letter].partition("|")
        return float(width), tuple(tuple((float(x), y - 2.0) for x, y in p) for p in _lines(rest))
    parts = unicodedata.normalize("NFD", letter)
    if len(parts) > 1 and parts[0] in _LETTERS and all(q in _MARKS for q in parts[1:]):
        width, drawn = _single("ı" if parts[0] == "i" else parts[0])
        lift, marks = 8.0 if parts[0].isupper() or parts[0] in "bdfhklt" else 5.0, []
        for q in parts[1:]:
            pieces = _lines(_MARKS[q])
            reach = max(x for p in pieces for x, _ in p)
            marks += [tuple((x + (width - reach) / 2, y + lift) for x, y in p) for p in pieces]
        return width, tuple([*drawn, *marks])
    return None


def folders() -> list[Path]:
    home = Path.home()
    if sys.platform == "win32":
        return [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", home / "AppData/Local/Microsoft/Windows/Fonts"]
    if sys.platform == "darwin":
        return [Path("/System/Library/Fonts"), Path("/Library/Fonts"), home / "Library/Fonts"]
    return [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), home / ".local/share/fonts", home / ".fonts"]


@functools.lru_cache(maxsize=1)
def fonts() -> dict[str, tuple[str, int]]:
    """Name -> (file, its number in the file). Found by their files, the names read from them."""
    from fontTools.ttLib import TTCollection, TTFont
    found: dict[str, tuple[str, int]] = {}
    for folder in folders():
        if not folder.is_dir():
            continue
        for file in sorted(folder.rglob("*")):
            if file.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                continue
            try:
                several = TTCollection(str(file), lazy=True).fonts if file.suffix.lower() == ".ttc" else [TTFont(str(file), lazy=True)]
                for n, font in enumerate(several):
                    names = font["name"]
                    family = names.getBestFamilyName()
                    style = names.getBestSubFamilyName() or "Regular"
                    if family and ("glyf" in font or "CFF " in font or "CFF2" in font):
                        found.setdefault(family if style in ("Regular", "Book", "Roman", "Normal") else f"{family} {style}", (str(file), n))
                    font.close()
            except Exception:                                    # noqa: BLE001: one broken font must not take the others away
                continue
    return dict(sorted(found.items(), key=lambda q: q[0].casefold()))


def filled() -> str:
    """A plain font whose letters have an inside, for layers that fill; the single line where the computer has none."""
    have = fonts()
    return next((n for n in ("DejaVu Sans", "Arial", "Liberation Sans", "Noto Sans", "Helvetica", "Segoe UI", "Roboto") if n in have), next(iter(have), LINE))


@functools.lru_cache(maxsize=8)
def _font(name: str) -> Any:
    from fontTools.ttLib import TTFont
    at = fonts().get(name)
    if at is None:
        raise LookupError(f"the font {name!r} is not on this computer")
    font = TTFont(at[0], fontNumber=at[1])
    glyphs, cmap = font.getGlyphSet(), font.getBestCmap() or {}
    high = getattr(font["OS/2"], "sCapHeight", 0) if "OS/2" in font else 0
    if not high and ord("H") in cmap:
        from fontTools.pens.boundsPen import BoundsPen
        pen = BoundsPen(glyphs)
        glyphs[cmap[ord("H")]].draw(pen)
        high = pen.bounds[3] if pen.bounds else 0
    kern = {}
    if "kern" in font:
        for table in font["kern"].kernTables:
            kern.update(getattr(table, "kernTable", {}))
    return glyphs, cmap, float(high or font["head"].unitsPerEm * 0.7), kern


def capital(name: str) -> float:
    """The height of a capital letter as a share of the font's size."""
    from fontTools.ttLib import TTFont
    at = fonts()[name]
    with TTFont(at[0], fontNumber=at[1], lazy=True) as font:
        return _font(name)[2] / font["head"].unitsPerEm


@functools.lru_cache(maxsize=4096)
def _outline(name: str, letter: str) -> tuple[float, tuple[Any, ...]] | None:
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    glyphs, cmap, _, _ = _font(name)
    glyph = cmap.get(ord(letter))
    if glyph is None:
        return None
    pen = DecomposingRecordingPen(glyphs)
    glyphs[glyph].draw(pen)
    paths, nodes = [], []

    def end() -> None:
        nonlocal nodes
        if len(nodes) > 1:
            if nodes[0][:2] == nodes[-1][:2]:
                nodes[0][2:4] = nodes[-1][2:4]
                nodes.pop()
            paths.append(nodes)
        nodes = []
    for what, points in pen.value:
        if what == "moveTo":
            end()
            nodes = [shapes.node(*points[0])]
        elif what == "lineTo":
            nodes.append(shapes.node(*points[0]))
        elif what == "curveTo":
            nodes[-1][4:] = points[0]
            nodes.append(shapes.node(*points[2], *points[1]))
        elif what == "qCurveTo":
            points = list(points)
            if points[-1] is None:                              # a curve without a point on it
                points = points[:-1]
                first = ((points[-1][0] + points[0][0]) / 2, (points[-1][1] + points[0][1]) / 2)
                nodes = [shapes.node(*first)]
                points.append(first)
            for k, c in enumerate(points[:-1]):
                to = points[-1] if k == len(points) - 2 else ((c[0] + points[k + 1][0]) / 2, (c[1] + points[k + 1][1]) / 2)
                a = nodes[-1]
                a[4:] = [a[0] + 2 / 3 * (c[0] - a[0]), a[1] + 2 / 3 * (c[1] - a[1])]
                nodes.append(shapes.node(*to, to[0] + 2 / 3 * (c[0] - to[0]), to[1] + 2 / 3 * (c[1] - to[1])))
        elif what in ("closePath", "endPath"):
            end()
    end()
    return float(glyphs[glyph].width), tuple(tuple(tuple(float(v) for v in n) for n in p) for p in paths)


def write(text: str, font: str = LINE, size: float = 10.0, align: str = "left", spacing: float = 0.0, leading: float = 1.6, bend: float = 0.0, weld: bool = False) -> dict[str, Any]:
    """{paths, missing}. The first line stands on y = 0. ``spacing`` mm more between letters, ``leading`` line distance in capitals' heights;
    ``bend``: the radius in mm of a circle the line follows, over it (> 0) or under it (< 0)."""
    size = float(size)
    if not 0.1 <= size <= 2000:
        raise ValueError("letters can be 0.1 to 2000 mm high")
    if len(text) > 4000:
        raise ValueError("a text can have 4000 letters")
    missing: list[str] = []
    made: list[shapes.Path] = []
    for row, words in enumerate(text.replace("\t", "    ").split("\n")):
        x, letters, before = 0.0, [], None
        for letter in words:
            if font == LINE:
                found = _single(letter)
                scale, gap = size / 7, 1.6
                if found is not None:
                    drawn = [[shapes.node(px, py) for px, py in p] for p in found[1]]
                    advance = found[0] + gap
            else:
                found = _outline(font, letter)
                _, cmap, high, kern = _font(font)
                scale = size / high
                if found is not None:
                    drawn, advance = [list(map(list, p)) for p in found[1]], found[0]
                    if before is not None:
                        x += kern.get((cmap.get(ord(before)), cmap.get(ord(letter))), 0) * scale
            if found is None:
                missing.append(letter)
                continue
            letters.append((x, advance * scale, [{"closed": font != LINE, "nodes": [[v * scale for v in n] for n in p]} for p in drawn]))
            x += advance * scale + spacing
            before = letter
        whole = x - spacing - (1.6 * size / 7 if font == LINE else 0) if letters else 0.0
        start = {"center": -whole / 2, "right": -whole}.get(align, 0.0)
        low = -row * leading * size
        for at, wide, drawn in letters:
            if bend:
                r = abs(bend) + (low if bend > 0 else -low)
                turn = (start + at + wide / 2 + (whole / 2 if align == "left" else -whole / 2 if align == "right" else 0)) / abs(bend)
                a = math.pi / 2 - turn if bend > 0 else -math.pi / 2 + turn
                face = a - math.pi / 2 if bend > 0 else a + math.pi / 2
                c, s = math.cos(face), math.sin(face)
                m = [c, s, -s, c, r * math.cos(a) - c * wide / 2, r * math.sin(a) - s * wide / 2]
            else:
                m = [1, 0, 0, 1, start + at, low]
            made += [shapes.moved(p, m) for p in drawn]
    if weld and font != LINE:
        from . import plan
        made = plan.union(made)
    return {"paths": made, "missing": sorted(set(missing))}
