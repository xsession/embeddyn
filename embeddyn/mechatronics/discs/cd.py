"""What stands on a CD: mode 1 sectors (ECMA-130) with their check words, scrambled, spread by the cross-interleaved Reed-Solomon
code, and turned into pits by eight-to-fourteen modulation. Every step is the real one, in both directions.

A *burst* is the sectors that are encoded together, followed by the frames over which the interleaving still spreads them."""
from __future__ import annotations

import binascii
from functools import lru_cache

import numpy as np

from . import rs

FRAMES, TAIL = 98, 112                          # frames in a sector; frames until the last byte of a burst is out
FRAME_BITS = 588
SYNC = np.array([int(c) for c in "100000000001000000000010"], np.uint8)
_EFM = (
    "12202100242022201100011004200900124020402440224010400040044008402020208024800820108000800480088012102010241022101010021004100810"
    "00202108022009201108010810200908124820482448224810480048044808480100208824882110108800880488088812082008240822081008020804080808"
    "12242124242422241124002404240924124420442444224410440044044408442024208424840824108400840484088412042004240422041004020404040804"
    "12222122242222221122002210240922124220422442224210420042044208422022208224820822108200820482088212020248240222021002020204020802"
    "12212121242122211121002104210921124120412441224110410041044108412021208124810821108100810481088112012090240122011090020104010890"
    "02212109111001211109010910210909124920492449224910490049044908490120208924890910108900890489088912092009240922091009020904090809"
    "11202111249002241111011104900911024121010244024011010101009009010124209124912120109100910491089112112011241122111011021104110811"
    "11020102211209021112011210220912210221040249024211040104042209040122209224920222109200920492089212122012241222121012021204120812"
)
EFM = np.array([int(_EFM[k:k + 4], 16) for k in range(0, 1024, 4)])
S0, S1 = 0b00100000000001, 0b00000000010010     # the subcode's own two sync words
_DECODE = np.full(1 << 14, -1, np.int16)
_DECODE[EFM] = np.arange(256)
# where the 24 bytes of a frame go before the outer code: even words two frames late, first; then its four check bytes; then the odd words
_EVEN = [2 * w + b for w in (0, 4, 8, 1, 5, 9) for b in (0, 1)]
_ODD = [2 * w + b for w in (2, 6, 10, 3, 7, 11) for b in (0, 1)]


def bcd(v: int) -> int:
    return v // 10 << 4 | v % 10


def msf(lba: int) -> tuple[int, int, int]:
    lba += 150
    return lba // 4500, lba // 75 % 60, lba % 75


@lru_cache(maxsize=None)
def _edc_table() -> np.ndarray:
    out = np.zeros(256, np.uint32)
    for i in range(256):
        v = i
        for _ in range(8):
            v = v >> 1 ^ (0xD8018001 if v & 1 else 0)
        out[i] = v
    return out


def edc(data: np.ndarray) -> np.ndarray:
    """The 32 check bits of each row, low byte first."""
    table, v = _edc_table(), np.zeros(len(data), np.uint32)
    for k in range(data.shape[1]):
        v = v >> 8 ^ table[(v ^ data[:, k]) & 0xFF]
    return v


@lru_cache(maxsize=None)
def _ecc_places() -> tuple[np.ndarray, np.ndarray]:
    def lines(major: int, minor: int, mult: int, step: int) -> np.ndarray:
        return np.array([[((m >> 1) * mult + (m & 1) + n * step) % (major * minor) for n in range(minor)] for m in range(major)])
    return lines(86, 24, 2, 86), lines(52, 43, 86, 88)


@lru_cache(maxsize=None)
def _scramble() -> np.ndarray:
    v, out = 1, np.zeros(2340, np.uint8)
    for k in range(2340):
        for bit in range(8):
            out[k] |= (v & 1) << bit
            v = v >> 1 | ((v ^ v >> 1) & 1) << 14
    return out


def sectors(user: np.ndarray, lba: int) -> np.ndarray:
    """2048 bytes each -> raw sectors of 2352, not scrambled."""
    raw = np.zeros((len(user), 2352), np.uint8)
    raw[:, 1:11] = 0xFF
    for k in range(len(user)):
        raw[k, 12:16] = [*map(bcd, msf(lba + k)), 1]
    raw[:, 16:2064] = user
    v = edc(raw[:, :2064])
    for b in range(4):
        raw[:, 2064 + b] = v >> 8 * b & 0xFF
    for places, at in zip(_ecc_places(), (2076, 2248)):
        lines = raw[:, 12 + places]
        check = rs.parity(lines.reshape(-1, places.shape[1]), 2).reshape(len(raw), -1, 2)
        raw[:, at:at + len(places)], raw[:, at + len(places):at + 2 * len(places)] = check[:, :, 0], check[:, :, 1]
    return raw


def repair(raw: np.ndarray, doubtful: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The third code of a data CD: its own check words, P and Q in turns. Gives the sectors and whether each is right."""
    raw, doubtful = raw.copy(), doubtful.copy()
    fine = lambda: edc(raw[:, :2064]) == sum(raw[:, 2064 + b].astype(np.uint32) << 8 * b for b in range(4))     # noqa: E731
    good = fine()
    p, q = _ecc_places()
    for turn in range(6):
        if good.all():
            break
        for places, at in ((p, 2076), (q, 2248)):
            for k in np.flatnonzero(~good):
                where = np.concatenate([12 + places, at + np.arange(len(places))[:, None], at + len(places) + np.arange(len(places))[:, None]], axis=1)
                flags = doubtful[k][where]
                words, fixed = rs.decode(raw[k][where], 2, flags if turn < 4 else None)
                use = fixed >= 0
                raw[k][where[use]] = words[use]
                doubtful[k][where[use]] = False
        good = fine()
    return raw, good


def _q(lba: int) -> np.ndarray:
    """The 96 bits of the Q channel: where on the disc this is."""
    body = bytes([0x41, 1, 1, *map(bcd, msf(lba - 150)), 0, *map(bcd, msf(lba))])
    return np.unpackbits(np.frombuffer(body + (binascii.crc_hqx(body, 0) ^ 0xFFFF).to_bytes(2, "big"), np.uint8))


def pack(user: np.ndarray, lba: int = 0) -> np.ndarray:
    """A burst as rows of 33 bytes: the subcode byte (two sync words come as 0) and the 32 bytes of a frame."""
    raw = sectors(user, lba)
    raw[:, 12:] ^= _scramble()
    f1 = np.concatenate([raw.reshape(-1, 24), np.zeros((TAIL, 24), np.uint8)])
    f1 = f1.reshape(len(f1), 12, 2)[:, :, ::-1].reshape(len(f1), 24)              # the two bytes of a word change places
    late = lambda a, by: np.concatenate([np.zeros((by, *a.shape[1:]), np.uint8), a[:len(a) - by]]) if by else a    # noqa: E731
    first, last = late(f1[:, _EVEN], 2), f1[:, _ODD]
    outer = np.concatenate([first, _middle(first, last), last], axis=1)
    spread = np.stack([late(outer[:, k], 4 * k) for k in range(28)], axis=1)
    inner = np.concatenate([spread, rs.parity(spread, 4)], axis=1)
    inner = np.stack([late(inner[:, k], 1 - k % 2) for k in range(32)], axis=1)
    inner[:, 12:16] ^= 0xFF
    inner[:, 28:32] ^= 0xFF
    rows = np.zeros((len(inner), 33), np.uint8)
    rows[:, 1:] = inner
    for k in range(len(user)):
        rows[k * FRAMES + 2:(k + 1) * FRAMES, 0] = _q(lba + k) << 6
    return rows


@lru_cache(maxsize=None)
def _middle_table() -> np.ndarray:
    """The outer code's four check bytes stand in the middle of the word: what each data byte adds to them."""
    places = [*range(12), *range(16, 28)]
    power = lambda k, j: int(rs.EXP[(27 - k) * j % 255])      # noqa: E731
    m = np.array([[power(k, j) for k in range(12, 16)] for j in range(4)], np.uint8)
    full = np.concatenate([m, np.eye(4, dtype=np.uint8)], axis=1)
    for c in range(4):                                         # Gauss-Jordan over the field
        r = next(r for r in range(c, 4) if full[r, c])
        full[[c, r]] = full[[r, c]]
        full[c] = rs.MUL[full[c], rs.INV[full[c, c]]]
        for r in range(4):
            if r != c:
                full[r] ^= rs.MUL[full[c], full[r, c]]
    out = np.zeros((24, 4), np.uint8)
    for n, k in enumerate(places):
        for j in range(4):
            out[n] ^= rs.MUL[full[:, 4 + j], power(k, j)]
    return out


def _middle(first: np.ndarray, last: np.ndarray) -> np.ndarray:
    data, out = np.concatenate([first, last], axis=1), np.zeros((len(first), 4), np.uint8)
    for k in range(24):
        out ^= rs.MUL[data[:, k]][:, _middle_table()[k]]
    return out


def unpack(rows: np.ndarray, bad: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, dict[str, int]]:
    """Rows as they were read -> the sectors' 2048 bytes, which of them are right, and how the decoder fared."""
    count = (len(rows) - TAIL) // FRAMES
    inner = rows[:, 1:].copy()
    marks = np.zeros(inner.shape, bool) if bad is None else bad[:, 1:]
    inner[:, 12:16] ^= 0xFF
    inner[:, 28:32] ^= 0xFF
    early = lambda a, by: np.concatenate([a[by:], np.zeros((by, *a.shape[1:]), a.dtype)]) if by else a    # noqa: E731
    inner = np.stack([early(inner[:, k], 1 - k % 2) for k in range(32)], axis=1)
    marks = np.stack([early(marks[:, k], 1 - k % 2) for k in range(32)], axis=1)
    whole = inner[:-1]
    words, fixed = rs.decode(whole, 4)
    hard = np.flatnonzero(fixed < 0)
    if len(hard):                                              # more than two: the marks of the demodulator help
        again, more = rs.decode(whole[hard], 4, marks[:-1][hard])
        words[hard], fixed[hard] = again, np.where(more >= 0, np.maximum(more, 3), -1)
    c1 = {"c1": int((fixed != 0).sum()), "e11": int((fixed == 1).sum()), "e21": int((fixed == 2).sum()), "e31": int(((fixed < 0) | (fixed > 2)).sum()), "frames": len(fixed)}
    words = np.concatenate([words, np.zeros((1, 32), np.uint8)])
    lost = np.append(fixed < 0, False)
    outer = np.stack([early(words[:, k], 4 * k) for k in range(28)], axis=1)
    doubt = np.stack([early(lost, 4 * k) for k in range(28)], axis=1)
    use = len(outer) - 108
    got, fixed = rs.decode(outer[:use], 4, doubt[:use])
    miss = fixed < 0
    c2 = {"c2": int((fixed > 0).sum()), "e22": int((fixed == 2).sum()), "cu": int(miss.sum())}
    even, odd = got[:, :12], got[:, 16:28]
    f1, wrong = np.zeros((count * FRAMES, 24), np.uint8), np.zeros((count * FRAMES, 24), bool)
    f1[:, _EVEN], f1[:, _ODD] = even[2:2 + len(f1)], odd[:len(f1)]
    wrong[:, _EVEN], wrong[:, _ODD] = miss[2:2 + len(f1), None], miss[:len(f1), None]
    flip = lambda a: a.reshape(len(a), 12, 2)[:, :, ::-1].reshape(count, 2352)            # noqa: E731
    raw, doubtful = flip(f1).copy(), flip(wrong).copy()
    raw[:, 12:] ^= _scramble()
    raw, good = repair(raw, doubtful)
    return raw[:, 16:2064], good, {**c1, **c2}


@lru_cache(maxsize=None)
def _tables() -> tuple[list, ...]:
    """Of each 14-bit word: zeros before its first one, zeros after its last, sum of its levels, whether it turns the level."""
    head, tail, total, turn = [], [], [], []
    for w in range(1 << 14):
        text = f"{w:014b}"
        head.append(text.find("1") if w else 14)
        tail.append(13 - text.rfind("1") if w else 14)
        level, sum_ = 1, 0
        for c in text:
            level = -level if c == "1" else level
            sum_ += level
        total.append(sum_)
        turn.append(level)
    return head, tail, total, turn


def modulate(rows: np.ndarray) -> np.ndarray:
    """Rows of 33 bytes -> frames of 588 channel bits; a 1 is an edge of a pit. The three merging bits keep the mean of the light still."""
    head, tail, total, turn = _tables()
    merges = [(0, 3, 0, 3), (4, 0, 1, 2), (2, 1, 1, 1), (1, 2, 1, 0)]            # bits, zeros before the one, ones, zeros after
    out, dsv, level, run = np.zeros((len(rows), FRAME_BITS), np.uint8), 0, 1, 2
    words_of = EFM[rows].tolist()
    shifts = np.arange(16, -1, -1)
    for f, words in enumerate(words_of):
        if f % FRAMES < 2:
            words[0] = S1 if f % FRAMES else S0
        packed, sync_level = [], level
        level = -level if SYNC.sum() % 2 else level
        dsv += _sync_sum() * sync_level
        run = 1                                                # the sync ends with 1 0
        for w in words:
            best = None
            for bits, before, ones, after in merges:
                if ones:
                    if not 2 <= run + before <= 10 or not 2 <= after + head[w] <= 10:
                        continue
                    if run + before == after + head[w] == 10:            # would look like a sync
                        continue
                    now, here = -level, level * before - level * (3 - before)
                else:
                    if not 2 <= run + 3 + head[w] <= 10:
                        continue
                    now, here = level, 3 * level
                end = dsv + here + now * total[w]
                if best is None or abs(end) < abs(best[0]):
                    best = (end, bits, now * turn[w])
            assert best is not None
            dsv, level, run = best[0], best[2], tail[w]
            packed.append(best[1] << 14 | w)
        level, dsv, last = _close(run, level, dsv)
        out[f, :24], out[f, 24:585], out[f, 585:] = SYNC, ((np.array(packed)[:, None] >> shifts) & 1).reshape(-1), last
    return out


@lru_cache(maxsize=None)
def _sync_sum() -> int:
    level, total = 1, 0
    for bit in SYNC:
        level = -level if bit else level
        total += level
    return total


def _close(run: int, level: int, dsv: int) -> tuple[int, int, list[int]]:
    """The three merging bits before the next sync, which begins with a one."""
    best = None
    for bits, before, after in (([0, 0, 0], None, 3), ([1, 0, 0], 0, 2)):
        if before is None:
            if not 2 <= run + 3 <= 10:
                continue
            end, now = dsv + 3 * level, level
        else:
            if not 2 <= run + before <= 10:
                continue
            end, now = dsv - 3 * level, -level
        if best is None or abs(end) < abs(best[1]):
            best = (now, end, bits)
    assert best is not None
    return best


def demodulate(bits: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Frames of channel bits -> rows of bytes, and which bytes had a word that does not exist."""
    words = bits[:, 24:585].reshape(len(bits), 33, 17)[:, :, 3:]
    value = _DECODE[(words.astype(np.int32) << np.arange(13, -1, -1)).sum(axis=2)]
    bad = value < 0
    bad[np.arange(len(bits)) % FRAMES < 2, 0] = False
    return np.where(bad | (value < 0), 0, value).astype(np.uint8), bad
