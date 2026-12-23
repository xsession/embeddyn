"""Where a raw Cortex-M file belongs in memory: candidates in order, each with what speaks for it.

A linked program is full of its own addresses. At the right base its vectors lead to code, its pointers to functions hit
the starts of functions, and its pointers to texts hit the starts of texts; at a wrong base they hit anything. So every
pair of a word and a target votes for the base that would join them, and the bases with the most votes are looked at closely.
The best candidate is a proposal: a small or packed file holds too little evidence, and the user decides.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np

from . import memory_image as mi

MOST_WORDS, MOST_TARGETS = 6000, 1500
_TEXT = re.compile(rb"[\x09\x0a\x0d\x20-\x7e]{5,}\x00")
_NAMES = {0x08000000: "start of the flash of STM32, GD32, CH32", 0x0: "start of the memory (NXP, Nordic, TI, Microchip)", 0x10000000: "start of the XIP flash of RP2040",
          0x10000100: "RP2040, behind the boot stage", 0x00400000: "flash of SAM3, SAM4 and SAME70", 0x60000000: "external flash of i.MX RT", 0x20000000: "RAM"}


def text_starts(data: bytes) -> np.ndarray:
    """Offsets of C texts: printable, ended by a zero, and with no printable byte before."""
    return np.array([m.start() for m in _TEXT.finditer(data)], dtype=np.int64)


def function_starts(data: bytes) -> np.ndarray:
    """Offsets where a function probably begins: ``push {.., lr}``, or the first halfword behind a return."""
    half = np.frombuffer(data[:len(data) & ~1], dtype="<u2")
    if len(half) < 4:
        return np.array([], dtype=np.int64)
    push = (half & 0xFF00) == 0xB500
    push[:-1] |= (half[:-1] == 0xE92D) & ((half[1:] & 0x4000) != 0)
    ends = (half == 0x4770) | ((half & 0xFF00) == 0xBD00)
    ends[1:] |= (half[:-1] == 0xE8BD) & ((half[1:] & 0x8000) != 0)
    behind = np.zeros(len(half), dtype=bool)
    behind[1:] = ends[:-1]
    behind &= (half != 0xBF00) & (half != 0)                     # filling, or the constants of the function before
    return np.flatnonzero(push | behind).astype(np.int64) * 2


def _pointers(data: bytes) -> np.ndarray:
    """The distinct words that may be addresses of the program: no peripherals, no small numbers, no erased flash."""
    words = np.unique(np.frombuffer(data[:len(data) & ~3], dtype="<u4")).astype(np.int64)
    words = words[(words >= 0x100) & (words < 0x9000_0000) & ~((words >= 0x4000_0000) & (words < 0x6000_0000))]
    if not len(words):
        return words
    # an address has neighbours: other addresses less than the file's size away
    span = max(len(data), 4096)
    near = np.searchsorted(words, words + span) - np.searchsorted(words, words - span)
    return words[near >= 4]


def _thin(values: np.ndarray, most: int) -> np.ndarray:
    return values if len(values) <= most else values[np.linspace(0, len(values) - 1, most).astype(np.int64)]


def _votes(words: np.ndarray, targets: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The bases that join many words with a target, and how many."""
    if not len(words) or not len(targets):
        return np.array([], dtype=np.int64), np.array([], dtype=np.int64)
    bases = (_thin(words, MOST_WORDS)[:, None] - _thin(targets, MOST_TARGETS)[None, :]).ravel()
    bases = bases[(bases >= 0) & (bases & 3 == 0)]
    found, count = np.unique(bases, return_counts=True)
    best = np.argsort(-count, kind="stable")[:24]
    return found[best], count[best]


def evidence(data: bytes, base: int, parts: dict[str, np.ndarray]) -> dict[str, Any]:
    """What speaks for one base."""
    words, size = parts["words"], len(data)
    inside = words[(words >= base) & (words < base + size)] - base
    texts = int(np.isin(inside, parts["texts"]).sum())
    odd = inside[inside & 1 == 1] - 1
    functions = int(np.isin(odd, parts["functions"]).sum())
    image = mi.MemoryImage([(base, data)])
    table = mi.vector_table(image, base)
    handlers = {v["handler"] & ~1 for v in table["vectors"] if v["handler"]} if table else set()
    landed = sum(1 for h in handlers if _is_code(image, h))
    # what chance would hit: so many targets among so many places
    chance = len(inside) * len(parts["texts"]) / max(size, 1) + len(odd) * len(parts["functions"]) / max(size / 2, 1)
    score = texts + functions + (4 + 2 * landed if table and landed == len(handlers) else 0) - chance
    said = []
    if table:
        said.append(f"the vector table at its start leads to {landed} of {len(handlers)} handlers with code")
    if functions:
        said.append(f"{functions} of {len(odd)} pointers to code hit the start of a function")
    if texts:
        said.append(f"{texts} pointers hit the start of a text")
    if base in _NAMES:
        said.append(_NAMES[base])
        score += 1.5
    elif base & 0xFFF == 0:
        score += 0.5
    return {"base": base, "score": round(float(score), 1), "texts": texts, "functions": functions, "handlers": landed, "vectors": table is not None, "evidence": said}


def _is_code(image: mi.MemoryImage, address: int) -> bool:
    head = image.read(address, 4)
    return len(head) >= 2 and head[:2] not in (b"\0\0", b"\xff\xff") and bool(mi.decodes(head, address))


def candidates(data: bytes, most: int = 5) -> list[dict[str, Any]]:
    """Up to ``most`` bases, the best first; empty when nothing in the file speaks for any."""
    if len(data) < 64:
        return []
    parts = {"words": _pointers(data), "texts": text_starts(data), "functions": function_starts(data)}
    bases = {base for base in mi.FLASH_BASES}
    guess = mi.guess_base(data)
    if guess is not None:
        bases.add(guess)
    first = np.frombuffer(data[:64], dtype="<u4").astype(np.int64)
    if len(first) == 16:                                         # the vectors allow these
        for handler in {int(h) & ~0xFF for h in first[1:4] if h & 1}:
            bases |= {handler - step for step in range(0, min(len(data), 0x20000), 0x100) if handler >= step and _fits(first, handler - step, len(data))}
    odd = parts["words"][parts["words"] & 1 == 1] - 1
    for words, targets in ((parts["words"], parts["texts"]), (odd, parts["functions"])):
        found, count = _votes(words, targets)
        bases |= {int(b) for b, n in zip(found, count) if n >= 3}
    bases = {b for b in bases if b + len(data) <= 1 << 32}
    found = [evidence(data, base, parts) for base in bases]
    found = [one for one in found if one["score"] >= 3 and (one["texts"] + one["functions"] >= 3 or one["vectors"])]
    found.sort(key=lambda one: (-one["score"], one["base"]))
    found = found[:most]
    for one in found:
        rest = max((other["score"] for other in found if other is not one), default=0.0)
        one["sure"] = one is found[0] and one["score"] >= 8 and one["score"] >= 1.5 * rest
    return found


def _fits(first: np.ndarray, base: int, size: int) -> bool:
    handlers = [int(v) & ~1 for v in first[1:] if v & 1 and v != 0xFFFFFFFF]
    return all(base + 64 <= h < base + size for h in handlers)
