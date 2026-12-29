"""A close look at a disc: the marks that lie at a place, encoded from the data that are really there, with the edges that the laser made."""
from __future__ import annotations

import math
import time
from collections import OrderedDict
from typing import Any

import numpy as np

from . import channel, drive
from .disc import Disc
from .media import BD, CD, Medium

PAD, PIECE = 48, 4096                                        # channel bits
_bits: "OrderedDict[tuple[Any, ...], tuple[np.ndarray, np.ndarray]]" = OrderedDict()


def cell_at(m: Medium, radius: float) -> float:
    """Channel bits of track from the start of the data to a radius (mm)."""
    return (radius * radius - m.inner ** 2) * math.pi / (m.pitch * 1e-3) / (m.cell * 1e-6)


def _block(disc: Disc, start: int, version: int) -> tuple[np.ndarray, np.ndarray]:
    """The channel bits of a block, eight in a byte, and how many edges lie before each 4096th of them."""
    f = disc.medium.family
    key = (disc.name, disc.seed, disc.cycles, version, start)
    if key in _bits:
        _bits.move_to_end(key)
        return _bits[key]
    code = channel.CODES[f.key]
    if f is CD:                                                   # what a frame holds comes from up to 108 frames before it
        first = max(0, start - 2)
        user = np.frombuffer(disc.raw(first, start - first + 1), np.uint8).reshape(-1, 2048)
        bits = code.modulate(code.pack(user, first))[(start - first) * 98:(start - first + 1) * 98].reshape(-1)
    else:
        bits = code.modulate(code.pack(np.frombuffer(disc.raw(start, f.block), np.uint8).reshape(-1, 2048), start)).reshape(-1)
    if f is BD:                                                   # two frames of run-in, whose content is not worked out here
        bits = np.concatenate([np.zeros(f.block_bits - len(bits), np.uint8), bits])
    before = np.concatenate([[0], np.cumsum(np.add.reduceat(bits.astype(np.int64), np.arange(0, len(bits), PIECE)))])
    _bits[key] = (np.packbits(bits), before)
    while len(_bits) > 700:
        _bits.popitem(last=False)
    return _bits[key]


def marks(disc: Disc, a: int, b: int, version: int = 0) -> tuple[list[tuple[float, float]], float]:
    """The marks from channel bit ``a`` to ``b`` of the track, all in one block: where each begins and ends, and how deep they are."""
    m, f = disc.medium, disc.medium.family
    start = a // f.block_bits * f.block
    base = start // f.block * f.block_bits
    how = disc.how(min(m.sectors - 1, start + (a - base) * f.block // f.block_bits))
    if how is None:
        return [], 0.0
    packed, before = _block(disc, start, version)
    written, out, depth = drive.written(disc, how), [], 0.0
    for piece in range((a - base) // PIECE, (b - base - 1) // PIECE + 1):         # in fixed pieces, so that an edge stays where it is when the view moves
        low, high = piece * PIECE, min(f.block_bits, (piece + 1) * PIECE)
        lead = min(PAD, low)
        first = (low - lead) // 8 * 8
        bits = np.unpackbits(packed[first // 8:(min(f.block_bits, high + PAD) + 7) // 8]).copy()
        odd = (int(before[piece]) - int(bits[:low - first].sum())) % 2
        if odd:                                                                     # a mark is on here already
            bits = np.concatenate([[1], bits])
            first -= 1
        at, shift, deep = channel.edges(m, bits, written, np.random.default_rng([disc.seed, start, piece]))
        depth = max(depth, float(deep))
        place = base + first + at + shift
        for begin, end in zip(place[::2].tolist(), place[1::2].tolist()):
            if deep > 0.02 and end > begin and low + base <= (begin + end) / 2 < high + base and end > a and begin < b:
                out.append((begin, end))
    return out, depth


def look(disc: Disc, x: float, y: float, wide: float, tall: float, layer: int = 0, spend: float = 0.5, most: int = 700) -> dict[str, Any]:
    """The tracks in a window of ``wide`` by ``tall`` um round (x, y) mm. ``along`` and ``off`` are um from its middle, along the track and
    outwards. Work ends after ``spend`` seconds: ``more`` then says that some tracks are without their marks."""
    m, f = disc.medium, disc.medium.family
    r, angle = math.hypot(x, y), math.atan2(y, x)
    c, s = math.cos(angle), math.sin(angle)
    each, cell = m.sectors // m.layers, m.cell * 1e-3
    reach = (abs(c) * wide + abs(s) * tall) / 2                                  # outwards
    turn = (r - m.inner) / (m.pitch * 1e-3) - angle / (2 * math.pi)
    rows = [n for n in range(math.ceil(turn - reach / m.pitch), math.floor(turn + reach / m.pitch) + 1)]
    rows.sort(key=lambda n: abs(n - turn))
    until, out, more, version = time.monotonic() + spend, [], False, disc.next + 7 * len(disc.written)
    full = each * f.block_bits // f.block
    fine = 4 if wide < 60 else 2                                                  # decimals: a wide view holds tens of thousands of marks
    for n in rows[:most]:
        off = (n - turn) * m.pitch
        radius = r + off * 1e-3
        low, high = -1e9, 1e9                                                       # the part of this track that the window shows
        for along, out_, half in ((-s, c, wide / 2), (c, s, tall / 2)):
            if abs(along) > 1e-9:
                p, q = sorted(((-half - out_ * off) / along, (half - out_ * off) / along))
                low, high = max(low, p), min(high, q)
            elif abs(out_ * off) > half:
                low, high = 1.0, 0.0
        if high <= low:
            continue
        middle = cell_at(m, radius)
        a, b = middle + low / cell - 14, middle + high / cell + 14
        row: dict[str, Any] = {"off": round(off, 4), "marks": [], "depth": 0.0, "sector": None, "written": False}
        out.append(row)
        if b < 0 or a > full:
            continue
        a, b = max(0.0, a), min(float(full), b)
        way = 1 if not layer else -1                                                # the second layer is written from the outside in
        at = middle if way > 0 else 2 * full - middle
        p, q = (a, b) if way > 0 else (2 * full - b, 2 * full - a)
        sector = int(min(max(at, p), q - 1) * f.block // f.block_bits)
        row.update(sector=sector, written=disc.how(min(m.sectors - 1, sector)) is not None)
        k = int(p)
        ready = time.monotonic() < until or len(out) == 1
        while k < q and row["written"]:
            stop = min(int(math.ceil(q)), (k // f.block_bits + 1) * f.block_bits)
            if not ready and (disc.name, disc.seed, disc.cycles, version, k // f.block_bits * f.block) not in _bits:
                more = row["waits"] = True
                break
            found, deep = marks(disc, k, stop, version)
            row["depth"] = round(max(row["depth"], deep), 3)
            row["marks"] += [[round(way * (u - at) * cell, fine), round(way * (v - at) * cell, fine)][::way] for u, v in found]
            k = stop
    out.sort(key=lambda t: t["off"])
    return {"x": x, "y": y, "angle": angle, "radius": r, "layer": layer, "pitch": m.pitch, "cell": cell, "tracks": out, "more": more, "cut": len(rows) > most}
