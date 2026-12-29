"""What stands on a DVD: 16 sectors in one block of 208 x 182 bytes with a product code (ECMA-267), scrambled, and 8 bits as 16.

The code words here follow the rules of the DVD's 8/16 modulation (runs of 2 to 10 zeros, four states, spare words for the first 88
bytes that keep the mean of the light still) but are numbered by this program and not as in the standard's printed table: the signal
is of the same kind, a dump of the channel bits is not the same as a real disc's."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from . import rs

ROWS, COLS, PER_SYNC = 208, 182, 91
FRAME_BITS = 32 + 16 * PER_SYNC
SYNC_LOW = "0001001001000100" + "0000000000010001"
SYNC_HIGH = "1001001000000100" + "0000000000010001"
_SEEDS = (0x0001, 0x5500, 0x0002, 0x2A00, 0x0004, 0x5400, 0x0008, 0x2800, 0x0010, 0x5000, 0x0020, 0x2001, 0x0040, 0x4002, 0x0080, 0x0005)


@lru_cache(maxsize=16)
def _scramble(group: int) -> np.ndarray:
    v, out = _SEEDS[group], np.zeros(2048, np.uint8)
    for k in range(2048):
        out[k] = v & 0xFF
        for _ in range(8):
            v = (v << 1 | (v >> 14 ^ v >> 10) & 1) & 0x7FFF
    return out


@lru_cache(maxsize=None)
def _edc_table() -> np.ndarray:
    out = np.zeros(256, np.uint32)
    for i in range(256):
        v = i << 24
        for _ in range(8):
            v = (v << 1 ^ (0x80000011 if v & 0x80000000 else 0)) & 0xFFFFFFFF
        out[i] = v
    return out


def edc(data: np.ndarray) -> np.ndarray:
    table, v = _edc_table(), np.zeros(len(data), np.uint32)
    for k in range(data.shape[1]):
        v = v << np.uint32(8) ^ table[(v >> np.uint32(24)) ^ data[:, k]]
    return v


def _bytes(v: np.ndarray) -> np.ndarray:
    return np.stack([v >> np.uint32(s) & 0xFF for s in (24, 16, 8, 0)], axis=1).astype(np.uint8)


def pack(user: np.ndarray, lba: int = 0) -> np.ndarray:
    """16 sectors of 2048 bytes -> the block as it is recorded, 208 rows of 182 bytes."""
    if len(user) != 16:
        raise ValueError("a DVD block has 16 sectors")
    frame = np.zeros((16, 2064), np.uint8)
    frame[:, :4] = _bytes(np.arange(lba, lba + 16, dtype=np.uint32) + np.uint32(0x30000))
    frame[:, 4:6] = rs.parity(frame[:, :4], 2)
    frame[:, 12:2060] = user
    frame[:, 2060:] = _bytes(edc(frame[:, :2060]))
    frame[:, 12:2060] ^= _scramble((lba >> 4) % 16)
    block = np.zeros((ROWS, COLS), np.uint8)
    block[:192, :172] = frame.reshape(192, 172)
    block[192:, :172] = rs.parity(block[:192, :172].T, 16).T
    block[:, 172:] = rs.parity(block[:, :172], 10)
    order = [r for k in range(16) for r in (*range(12 * k, 12 * k + 12), 192 + k)]            # a check row after every 12
    return block[order]


def unpack(rows: np.ndarray, bad: np.ndarray | None = None, lba: int | None = None) -> tuple[np.ndarray, np.ndarray, dict[str, int]]:
    order = np.array([r for k in range(16) for r in (*range(12 * k, 12 * k + 12), 192 + k)])
    block = np.zeros_like(rows)
    block[order] = rows
    marks = None if bad is None else np.zeros(rows.shape, bool)
    if marks is not None:
        marks[order] = bad
    inner, fixed = rs.decode(block, 10)
    hard = np.flatnonzero(fixed < 0)
    if len(hard) and marks is not None:
        inner[hard], again = rs.decode(block[hard], 10, marks[hard])
        fixed[hard] = np.where(again >= 0, 6, -1)
    stats = {"pi": int((fixed != 0).sum()), "pif": int((fixed < 0).sum()), "rows": len(fixed)}
    lost = np.repeat((fixed < 0)[None], 172, axis=0)
    outer, miss = rs.decode(inner[:, :172].T, 16, lost)
    stats.update(po=int((miss > 0).sum()), pof=int((miss < 0).sum()))
    frame = outer.T[:192].reshape(16, 2064).copy()
    number = frame[:, :4].astype(np.uint32) @ np.array([1 << 24, 1 << 16, 1 << 8, 1], np.uint32) - np.uint32(0x30000)
    first = int(number[0]) if lba is None else lba
    frame[:, 12:2060] ^= _scramble((first >> 4) % 16)
    good = (_bytes(edc(frame[:, :2060])) == frame[:, 2060:]).all(axis=1)
    return frame[:, 12:2060], good, stats


@lru_cache(maxsize=None)
def _code() -> tuple[list, list, list, list, np.ndarray]:
    """main and spare words of the four states with the state they lead to, the sums of their levels, and the way back."""
    def fits(text: str) -> bool:
        runs = text.split("1")
        return all(2 <= len(r) <= 10 for r in runs[1:-1]) and len(runs) > 1
    words = [w for w in range(1 << 16) if fits(f"{w:016b}")]
    text = {w: f"{w:016b}" for w in words}
    head = {w: text[w].find("1") for w in words}
    tail = {w: 15 - text[w].rfind("1") for w in words}
    after = lambda w: (1,) if tail[w] < 2 else (2, 3) if tail[w] < 6 else (4,)                 # noqa: E731
    total, turn = {}, {}
    for w in words:
        level, sum_ = 1, 0
        for c in text[w]:
            level = -level if c == "1" else level
            sum_ += level
        total[w], turn[w] = sum_, level
    allowed = {1: lambda w: 2 <= head[w] <= 9, 2: lambda w: head[w] <= 5 and not w & 0x8008, 3: lambda w: head[w] <= 5 and w & 0x8008, 4: lambda w: head[w] <= 1}
    main, spare, back = [], [], np.full((5, 1 << 16, 2), -1, np.int16)
    for state in (1, 2, 3, 4):
        pairs = [(w, n) for w in words if tail[w] <= 9 and allowed[state](w) for n in after(w)]
        pairs.sort(key=lambda p: (abs(total[p[0]]), p[0], p[1]))
        if len(pairs) < 344:
            raise AssertionError("too few code words")
        base, extra = pairs[:256], pairs[256:]
        pick = []
        for w, _ in base[:88]:                                  # the spare one turns the light the other way
            k = next((k for k, (x, _n) in enumerate(extra) if turn[x] != turn[w]), 0)
            pick.append(extra.pop(k))
        main.append(base)
        spare.append(pick)
        for table in (base, pick):
            for value, (w, n) in enumerate(table):
                back[state, w, 1 if n == 3 else 0] = value
    return main, spare, total, turn, back                      # type: ignore[return-value]


def modulate(rows: np.ndarray) -> np.ndarray:
    """The recorded block -> 416 frames of 1488 channel bits."""
    main, spare, total, turn, _ = _code()
    data = rows.reshape(-1, PER_SYNC).tolist()
    out, words, level, dsv, state = np.zeros((len(data), FRAME_BITS), np.uint8), np.zeros((len(data), PER_SYNC), np.int32), 1, 0, 1
    for f, row in enumerate(data):
        sync = SYNC_LOW if state < 3 else SYNC_HIGH
        out[f, :32] = [int(c) for c in sync]
        for c in sync:
            level = -level if c == "1" else level
            dsv += level
        state = 1
        for k, value in enumerate(row):
            w, n = main[state - 1][value]
            if value < 88:
                x, m = spare[state - 1][value]
                if abs(dsv + level * total[x]) < abs(dsv + level * total[w]):
                    w, n = x, m
            words[f, k] = w
            dsv += level * total[w]
            level *= turn[w]
            state = n
    out[:, 32:] = ((words[:, :, None] >> np.arange(15, -1, -1)) & 1).reshape(len(data), -1)
    return out


def demodulate(bits: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    *_, back = _code()
    weights = 1 << np.arange(15, -1, -1)
    words = bits[:, 32:].reshape(len(bits), PER_SYNC, 16).astype(np.int32) @ weights
    first = bits[:, :16].astype(np.int32) @ weights
    following = np.concatenate([words[:, 1:], np.append(first[1:], 0)[:, None]], axis=1)
    lowest = words & -words
    tail = np.where(words > 0, np.log2(np.maximum(lowest, 1)).astype(np.int32), 16)
    before = np.concatenate([np.zeros((len(words), 1), np.int32), tail[:, :-1]], axis=1)
    high = (words & 0x8008) != 0
    state = np.where(before < 2, 1, np.where(before < 6, np.where(high, 3, 2), 4))
    follows3 = ((tail >= 2) & (tail < 6) & ((following & 0x8008) != 0)).astype(np.int32)
    value = back[state, words, follows3]
    bad = value < 0
    return np.where(bad, 0, value).astype(np.uint8).reshape(-1, COLS), bad.reshape(-1, COLS)
