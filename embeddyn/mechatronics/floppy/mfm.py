"""The track format of the PC (IBM System 34): bytes and address marks as MFM cells, and back.

A cell holds a change of the magnetic field (1) or none (0). Each bit takes two: a clock cell, set between two zeros, and a data cell. Address
marks begin with three bytes A1 in which one clock is left out, a pattern that no data can make."""
from __future__ import annotations

from typing import Any

import numpy as np

from .media import Medium

SYNC, INDEX = 0x4489, 0x5224
_TABLE = np.zeros(256, np.uint16)
for _n in range(256):
    _v = _n << 8
    for _ in range(8):
        _v = ((_v << 1) ^ 0x1021 if _v & 0x8000 else _v << 1) & 0xFFFF
    _TABLE[_n] = _v
_LIST = _TABLE.tolist()
MARK = np.tile(np.unpackbits(np.array([SYNC >> 8, SYNC & 255], np.uint8)), 3).tobytes()
KINDS = ("gap", "index", "id", "data")


def crc(data: bytes, value: int = 0xFFFF) -> int:
    for b in data:
        value = ((value << 8) & 0xFFFF) ^ _LIST[(value >> 8) ^ b]
    return value


def encode(data: bytes, before: int = 0, marks: dict[int, int] | None = None) -> np.ndarray:
    """Cells of ``data``. ``before``: the bit in front; ``marks``: places of bytes with a missing clock, and their cells."""
    bits = np.unpackbits(np.frombuffer(data, np.uint8))
    last = np.concatenate([[before], bits[:-1]]).astype(np.uint8)
    cells = np.empty(2 * len(bits), np.uint8)
    cells[0::2], cells[1::2] = (bits | last) ^ 1, bits
    for at, pattern in (marks or {}).items():
        cells[at * 16:at * 16 + 16] = np.unpackbits(np.array([pattern >> 8, pattern & 255], np.uint8))
    return cells


def _field(first: int, body: bytes) -> bytes:
    inside = b"\xA1\xA1\xA1" + bytes([first]) + body
    return inside + crc(inside).to_bytes(2, "big")


def data_field(body: bytes) -> tuple[bytes, dict[int, int]]:
    """What a drive writes when it writes one sector: run-in, mark, data, check sum, and a byte to end on."""
    return bytes(12) + _field(0xFB, body) + b"\x4E", {12: SYNC, 13: SYNC, 14: SYNC}


def track(m: Medium, cylinder: int, side: int, sectors: list[bytes], cells: int = 0, ids: list[bytes] | None = None, gap: int = 0) -> np.ndarray:
    """A whole formatted track. ``ids``: the addresses of its sectors, four bytes each, if not the usual ones."""
    out, marks = bytearray(b"\x4E" * 80 + bytes(12) + b"\xC2\xC2\xC2\xFC" + b"\x4E" * 50), {92: INDEX, 93: INDEX, 94: INDEX}
    for r, body in enumerate(sectors):
        out += bytes(12)
        marks.update({len(out) + n: SYNC for n in range(3)})
        out += _field(0xFE, ids[r] if ids else bytes([cylinder, side, r + 1, 2])) + b"\x4E" * m.gap2 + bytes(12)
        marks.update({len(out) + n: SYNC for n in range(3)})
        out += _field(0xFB, body) + b"\x4E" * (gap or m.gap3)
    size = cells or m.cells
    out += b"\x4E" * max(0, size // 16 + 1 - len(out))
    return encode(bytes(out), 0, marks)[:size]


def _bytes(cells: np.ndarray, at: int, count: int) -> bytes:
    return np.packbits(cells[at + 1:at + count * 16:2]).tobytes()


def fields(cells: np.ndarray) -> list[dict[str, Any]]:
    """The sectors of a track, in their order: {r, c, h, n, id_ok, at (cell of the ID mark), data_at (of the first byte, or None), data, ok}."""
    many = len(cells)
    round_ = np.concatenate([cells, cells[:min(many, 24000)]])
    text, found, p = round_.tobytes(), [], 0
    while 0 <= (p := text.find(MARK, p)) < many:
        found.append(p)
        p += 48
    out: list[dict[str, Any]] = []
    for p in found:
        head = _bytes(round_, p + 48, 7)
        if len(head) < 7:
            continue
        if head[0] == 0xFE:
            out.append({"c": head[1], "h": head[2], "r": head[3], "n": head[4], "id_ok": crc(b"\xA1\xA1\xA1" + head) == 0, "at": p, "end": p + 48 + 112, "data_at": None, "data": b"", "ok": False})
        elif head[0] in (0xFB, 0xF8) and out and out[-1]["data_at"] is None and 0 < p - out[-1]["end"] < 60 * 16:
            one = out[-1]
            size = 128 << min(one["n"], 4)
            body = _bytes(round_, p + 48, size + 3)
            one.update(mark_at=p, data_at=p + 64, data=body[1:size + 1], ok=len(body) == size + 3 and crc(b"\xA1\xA1\xA1" + body) == 0)
    return out
