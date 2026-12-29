"""What stands on a Blu-ray Disc: 32 sectors in one cluster with the long-distance code RS(248,216) and the burst indicator RS(62,30),
and the 1,7PP modulation, whose bits keep their parity so that single added bits can hold the mean of the light still.

The burst indicator's bytes are spread over their columns by a plain rule of this program; everything else follows the disc's format."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from . import rs
from .dvd import _bytes, edc

ROWS, COLS = 496, 155
FRAME_BITS = 1932
_SYNC = "001010000000010000000010"
_IDS = ("000001", "010010", "101000", "100001", "000100", "001001", "010000")
_ORDER = (0, 1, 2, 3, 3, 1, 4, 1, 5, 5, 4, 6, 6, 5, 1, 2, 4, 2, 0, 3, 4, 6, 3, 2, 5, 6, 1, 4, 0, 6, 5)      # any fixed order serves here
SYNCS = np.array([[int(c) for c in _SYNC + _IDS[_ORDER[k % 31]]] for k in range(ROWS)], np.uint8)
_PICKETS = (38, 77, 116)
_LDC = np.array([c for c in range(COLS) if c not in _PICKETS])


@lru_cache(maxsize=64)
def _scramble(address: int) -> np.ndarray:
    v, out = 0x8000 | address & 0x7FFF, np.zeros(2052, np.uint8)
    for k in range(2052):
        out[k] = v & 0xFF
        for _ in range(8):
            v = (v << 1 | (v >> 15 ^ v >> 14 ^ v >> 12 ^ v >> 3) & 1) & 0xFFFF
    return out


@lru_cache(maxsize=None)
def _places() -> tuple[np.ndarray, np.ndarray]:
    """For each byte of the 304 long words, and of the 24 burst words: its row and column in the cluster."""
    n, word = np.meshgrid(np.arange(248), np.arange(304), indexing="ij")
    row = 2 * n + word % 2                                         # even words in one row, odd ones in the next
    col = (word // 2 - 3 * n) % 152                                # and every pair of rows moved on by three
    long_ = np.stack([row, _LDC[col]])
    m, bis = np.meshgrid(np.arange(62), np.arange(24), indexing="ij")
    flat = m * 24 + (bis + 5 * m) % 24
    return long_, np.stack([flat // 3, np.array(_PICKETS)[flat % 3]])


def pack(user: np.ndarray, lba: int = 0) -> np.ndarray:
    if len(user) != 32:
        raise ValueError("a Blu-ray cluster has 32 sectors")
    frame = np.zeros((32, 2052), np.uint8)
    frame[:, :2048] = user
    frame[:, 2048:] = _bytes(edc(frame[:, :2048]))
    frame ^= _scramble(lba >> 5)
    data = frame.reshape(304, 216)
    words = np.concatenate([data, rs.parity(data, 32)], axis=1).T
    own = np.zeros((24, 30), np.uint8)
    own[:, :4] = _bytes(np.full(24, lba, np.uint32) + np.arange(24, dtype=np.uint32))
    burst = np.concatenate([own, rs.parity(own, 32)], axis=1).T
    rows = np.zeros((ROWS, COLS), np.uint8)
    (r, c), (br, bc) = _places()
    rows[r, c], rows[br, bc] = words, burst
    return rows


def unpack(rows: np.ndarray, bad: np.ndarray | None = None, lba: int = 0) -> tuple[np.ndarray, np.ndarray, dict[str, int]]:
    (r, c), (br, bc) = _places()
    burst, fixed = rs.decode(rows[br, bc].T, 32)
    seen = burst.T != rows[br, bc]                                 # where the burst words were wrong, the bytes beside them are doubtful too
    seen[:, fixed < 0] = True
    hit = np.zeros((ROWS, 3), bool)
    hit[br, np.searchsorted(_PICKETS, bc)] = seen
    line = np.append(hit.reshape(-1), False)
    both = np.concatenate([[False], line[:-1]]) & line             # a burst: two pickets after each other
    marks = np.zeros((ROWS, COLS), bool)
    for part, columns in enumerate((range(39), range(39, 78), range(78, 117), range(117, COLS))):
        marks[:, columns] = both[np.arange(ROWS) * 3 + part][:, None]
    if bad is not None:
        marks |= bad
    words = rows[r, c].T
    got, count = rs.decode(words, 32)
    hard = np.flatnonzero(count < 0)
    if len(hard):
        got[hard], again = rs.decode(words[hard], 32, marks[r, c].T[hard])
        count[hard] = again
    wrong = np.where(count >= 0, (got != words).sum(axis=1), 248)
    stats = {"ldc": int(np.minimum(wrong, 248).sum()), "words": 304, "worst": int(wrong.max()), "lost": int((count < 0).sum()), "bis": int(np.where(fixed < 0, 62, fixed).sum())}
    frame = got[:, :216].reshape(32, 2052) ^ _scramble(lba >> 5)
    good = (_bytes(edc(frame[:, :2048])) == frame[:, 2048:]).all(axis=1)
    return frame[:, :2048], good, stats


_CODE = {"00000000": "010100100100", "00001000": "000100100100", "000000": "010100000", "000001": "010100100", "000010": "000100000", "000011": "000100100",
         "0001": "000100", "0010": "010000", "0011": "010100", "01": "010", "10": "001"}
_FOLLOWED_BY_010 = ("01", "001", "00000")


@lru_cache(maxsize=None)
def _encoder() -> tuple[np.ndarray, np.ndarray]:
    """For the last channel bit and the next 14 data bits: how many pairs go, and their channel bits (twelve, from the left)."""
    pairs, code = np.zeros((2, 1 << 14), np.int32), np.zeros((2, 1 << 14), np.int32)
    for w in range(1 << 14):
        text = f"{w:014b}"
        if text.startswith("110111") and text[6:].startswith(_FOLLOWED_BY_010):
            pairs[:, w], code[:, w] = 3, int("001000000000", 2)    # at most six shortest marks in a row
            continue
        if text.startswith("11"):
            pairs[:, w], code[0, w], code[1, w] = 1, 0b101 << 9, 0
            continue
        for size in (8, 6, 4, 2):
            if text[:size] in _CODE:
                pairs[:, w], code[:, w] = size // 2, int(_CODE[text[:size]].ljust(12, "0"), 2)
                break
    return pairs, code


@lru_cache(maxsize=None)
def _decoder() -> tuple[np.ndarray, np.ndarray]:
    """For the next 15 channel bits: how many pairs of data they begin with (0: no such word) and those bits (eight, from the left)."""
    pairs, data = np.zeros(1 << 15, np.int32), np.zeros(1 << 15, np.int32)
    back = sorted(((v, k) for k, v in _CODE.items()), key=lambda p: -len(p[0]))
    for w in range(1 << 15):
        text = f"{w:015b}"
        if text.startswith("001000000010"):
            pairs[w], data[w] = 3, 0b11011100
            continue
        for channel, bits in back:
            if text.startswith(channel) and not (channel.endswith("000") and text[len(channel):].startswith("100")):      # those zeros begin the next word
                pairs[w], data[w] = len(bits) // 2, int(bits.ljust(8, "0"), 2)
                break
        else:
            if text[:3] in ("101", "000"):
                pairs[w], data[w] = 1, 0b11000000
    return pairs, data


def _convert(bits: np.ndarray, before: np.ndarray) -> np.ndarray:
    """Rows of data bits -> rows of channel bits, half as many again."""
    many, size = bits.shape
    pairs, code = _encoder()
    wide = np.concatenate([bits, np.ones((many, 14), np.uint8)], axis=1).astype(np.int32)
    window = np.zeros((many, size // 2), np.int32)
    for k in range(14):
        window = window << 1 | wide[:, k:k + size:2]
    out, wait = np.zeros((many, size // 2 * 3 + 12), np.uint8), np.zeros(many, np.int32)
    now, last = np.zeros(many, np.int32), before.astype(np.int32)       # the code word that is going out, and the bit before it
    for t in range(size // 2):
        new = wait == 0
        w = window[:, t]
        now = np.where(new, code[last, w], now << 3 & 0xFFF)
        wait = np.where(new, pairs[last, w], wait) - 1
        out[:, 3 * t], out[:, 3 * t + 1], last = now >> 11, now >> 10 & 1, now >> 9 & 1
        out[:, 3 * t + 2] = last
    return out[:, :size // 2 * 3]


def modulate(rows: np.ndarray) -> np.ndarray:
    """The cluster -> 496 frames of 1932 channel bits, with 28 bits in each that hold the mean of the light still."""
    many = len(rows)
    bits = np.unpackbits(rows, axis=1)
    full, at = np.zeros((many, 1268), np.uint8), 0
    starts = [0, *range(26, 1268, 46)]
    for k, start in enumerate(starts):
        size = 25 if k == 0 else 45
        full[:, start:start + size] = bits[:, at:at + size]
        at += size
    trial = _convert(full, SYNCS[:many, -1])
    level = 1 - 2 * (np.cumsum(trial, axis=1) % 2).astype(np.int32)
    dsv, parity = np.zeros(many, np.int64), np.zeros(many, np.int32)      # parity: of the added bits so far
    for k, start in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else 1268
        piece = level[:, start * 3 // 2:end * 3 // 2].sum(axis=1)
        if k:
            flip = (np.abs(dsv + np.where(parity, -piece, piece)) > np.abs(dsv - np.where(parity, -piece, piece))).astype(np.int32)
            full[:, start - 1] = flip
            parity ^= flip
        dsv += np.where(parity, -piece, piece)
    full[:, -1] = 1                                                # so that the last code word is always complete
    return np.concatenate([SYNCS[:many], _convert(full, SYNCS[:many, -1])], axis=1)


def demodulate(bits: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    body = bits[:, 30:]
    many, steps = len(body), body.shape[1] // 3
    pairs, data = _decoder()
    wide = np.concatenate([body, np.zeros((many, 15), np.uint8)], axis=1).astype(np.int32)
    wide[:, body.shape[1] + 2] = 1                                 # the sync that follows
    window = np.zeros((many, steps), np.int32)
    for k in range(15):
        window = window << 1 | wide[:, k:k + 3 * steps:3]
    out, wrong = np.zeros((many, 2 * steps), np.uint8), np.zeros((many, 2 * steps), bool)
    wait, now, bad = np.zeros(many, np.int32), np.zeros(many, np.int32), np.zeros(many, bool)
    for t in range(steps):
        new, w = wait == 0, window[:, t]
        size = pairs[w]
        bad = np.where(new, size == 0, bad)
        now = np.where(new, data[w], now << 2 & 0xFF)
        wait = np.where(new, np.maximum(size, 1), wait) - 1
        out[:, 2 * t], out[:, 2 * t + 1] = now >> 7, now >> 6 & 1
        wrong[:, 2 * t] = wrong[:, 2 * t + 1] = bad
    keep = np.ones(1268, bool)
    keep[[25, *range(71, 1268, 46)]] = False
    return np.packbits(out[:, keep], axis=1), wrong[:, keep].reshape(many, COLS, 8).any(axis=2)
