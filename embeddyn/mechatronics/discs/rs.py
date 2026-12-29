"""Reed-Solomon codes over GF(256) with the polynomial 0x11D and the first root 1, as CD, DVD and Blu-ray use them; many words at once."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

EXP = np.zeros(510, np.uint8)
LOG = np.zeros(256, np.int32)
_v = 1
for _i in range(255):
    EXP[_i] = EXP[_i + 255] = _v
    LOG[_v] = _i
    _v = _v << 1 ^ (0x11D if _v & 0x80 else 0)
MUL = np.zeros((256, 256), np.uint8)
MUL[1:, 1:] = EXP[LOG[1:, None] + LOG[None, 1:]]
INV = np.zeros(256, np.uint8)
INV[1:] = EXP[255 - LOG[1:]]


def _xor(terms: np.ndarray, axis: int) -> np.ndarray:
    return np.bitwise_xor.reduce(terms, axis=axis)


@lru_cache(maxsize=None)
def _generator(k: int, roots: int) -> np.ndarray:
    """The parity of each single data symbol: k rows of ``roots``."""
    poly = [1]
    for j in range(roots):
        poly = [a ^ int(MUL[b, EXP[j]]) for a, b in zip(poly + [0], [0] + poly)]
    out = np.zeros((k, roots), np.uint8)
    rest = np.array(poly[1:], np.uint8)
    for row in range(k - 1, -1, -1):
        out[row] = rest
        rest = np.append(rest[1:], 0).astype(np.uint8) ^ MUL[rest[0], np.array(poly[1:], np.uint8)]
    return out


def parity(data: np.ndarray, roots: int) -> np.ndarray:
    """The ``roots`` check symbols of each row of ``data``."""
    table, out = _generator(data.shape[1], roots), np.zeros((data.shape[0], roots), np.uint8)
    for k in range(data.shape[1]):
        out ^= MUL[data[:, k]][:, table[k]]
    return out


@lru_cache(maxsize=None)
def _powers(n: int, roots: int) -> np.ndarray:
    return EXP[(np.arange(n - 1, -1, -1)[:, None] * np.arange(roots)[None]) % 255]


def syndromes(words: np.ndarray, roots: int) -> np.ndarray:
    table, out = _powers(words.shape[1], roots), np.zeros((words.shape[0], roots), np.uint8)
    for k in range(words.shape[1]):
        out ^= MUL[words[:, k]][:, table[k]]
    return out


def decode(words: np.ndarray, roots: int, erased: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Corrected words, and for each how many symbols were changed (-1: it could not be corrected and is left as it came).

    ``erased`` marks symbols that are known to be doubtful: each costs one check symbol instead of two."""
    out, fixed = words.copy(), np.zeros(len(words), np.int32)
    s_all = syndromes(words, roots)
    rows = np.flatnonzero(s_all.any(axis=1))
    if not len(rows):
        return out, fixed
    s, n = s_all[rows], words.shape[1]
    many = len(rows)
    lam = np.zeros((many, roots + 1), np.uint8)
    lam[:, 0] = 1
    rho = np.zeros(many, np.int32)
    if erased is not None:
        gone = erased[rows]
        rho = gone.sum(axis=1).astype(np.int32)
        use = rho <= roots
        rho = np.where(use, rho, 0)                        # too many: try without the marks
        for k in np.flatnonzero((gone & use[:, None]).any(axis=0)):
            hit = gone[:, k] & use
            lam[hit, 1:] ^= MUL[lam[hit, :-1], EXP[(n - 1 - k) % 255]]
    b, size = lam.copy(), rho.copy()
    for r in range(1, roots + 1):
        live = r > rho
        delta = np.zeros(many, np.uint8)
        for j in range(r):
            delta ^= MUL[lam[:, j], s[:, r - 1 - j]]
        delta[~live] = 0
        xb = np.concatenate([np.zeros((many, 1), np.uint8), b[:, :-1]], axis=1)
        new = lam ^ MUL[delta[:, None], xb]
        longer = (delta != 0) & (2 * size <= r + rho - 1)
        b = np.where(longer[:, None], MUL[INV[delta][:, None], lam], np.where(live[:, None], xb, b))
        size = np.where(longer, r + rho - size, size)
        lam = new
    at = np.arange(n - 1, -1, -1) % 255                    # the power of each place
    inverse = (255 - at) % 255
    value, slope = np.zeros((many, n), np.uint8), np.zeros((many, n), np.uint8)
    for j in range(roots + 1):
        term = MUL[lam[:, j]][:, EXP[(inverse * j) % 255]]
        value ^= term
        if j & 1:
            slope ^= term                                  # x times the derivative
    wrong = value == 0
    omega = np.zeros((many, roots), np.uint8)
    for j in range(roots):
        for i in range(j + 1):
            omega[:, j] ^= MUL[lam[:, i], s[:, j - i]]
    top = np.zeros((many, n), np.uint8)
    for j in range(roots):
        top ^= MUL[omega[:, j]][:, EXP[(inverse * j) % 255]]
    error = np.where(wrong, MUL[top, INV[slope]], 0).astype(np.uint8)
    degree = roots - np.argmax(lam[:, ::-1] != 0, axis=1)
    good = (wrong.sum(axis=1) == degree) & (degree == size) & (2 * size - rho <= roots)
    tried = words[rows] ^ error
    good &= ~syndromes(tried, roots).any(axis=1)
    out[rows[good]] = tried[good]
    fixed[rows] = np.where(good, (error != 0).sum(axis=1), -1)
    return out, fixed
