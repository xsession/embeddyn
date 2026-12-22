"""Part identities: one place that says which names mean the same chip (docs/SYSTEM_WORKBENCH.md, step P0).

Before this, every tool guessed on its own: the Lab's Pins workspace matched MCU names to pin configurator
packages with a private alias table and an STM32 pin-letter table, and the SMD marking decoder had a second,
different pin-letter table. Both now read this module.

* :func:`key` — the comparable form of any part or board name: ``STM32L476RG`` / ``stm32l476rg`` / ``STM32-L476RG``
  all become ``stm32l476rg``; a note in brackets is dropped (``R5F100LEA (RL78/G13)`` → ``r5f100lea``).
* :func:`canonical` — follows aliases: a dev board id gives its MCU (``nucleo_l476rg`` → ``stm32l476rg``), a known
  other name gives the registry name (``rpi_pico`` → ``rp2040``).
* :func:`parse` — what the part number itself says (vendor family, base part, pin count from the STM32 pin letter).
* :func:`rank` — tool items (pin configurator packages, chip files, …) that are the part, best first.

Aliases can be added at run time (:func:`add_alias`), e.g. by a private library that names its boards.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable

__all__ = ["STM32_PINS", "PartId", "key", "canonical", "parse", "rank", "aliases", "add_alias"]

#: STM32 part-number pin letter -> pins (STM32L476**R**G: 64). One table for the Pins workspace and the SMD decoder.
STM32_PINS: dict[str, int] = {
    "F": 20, "G": 28, "K": 32, "T": 36, "S": 44, "C": 48, "U": 63, "R": 64, "J": 72, "M": 81, "O": 90, "V": 100,
    "Q": 132, "Z": 144, "A": 169, "I": 176, "B": 208, "N": 216, "X": 256, "E": 25,
}

#: other names of a part -> its registry key. Keys and values are in key() form.
_ALIASES: dict[str, str] = {
    "rpipico": "rp2040", "raspberrypipico": "rp2040", "pico": "rp2040",
    "esp32d0wdq6": "esp32", "esp32wroom32": "esp32",
    "f28069": "tms320f28069", "tms320f28069m": "tms320f28069", "f28069m": "tms320f28069",
    "launchxlf28069m": "tms320f28069",
}

#: a registry key -> stems a tool may use for it (searched as prefixes): RP2040 is the pin configurator's "rpi_pico".
_TOOL_STEMS: dict[str, tuple[str, ...]] = {
    "rp2040": ("rpipico", "rp2040"),
    "esp32": ("esp32",),
}

_STM32 = re.compile(r"^(stm32[a-z][0-9][0-9a-z][0-9])([a-z])([0-9a-z])?")


def key(text: str) -> str:
    """The comparable form of a name: lower case, letters and digits only, a bracketed note dropped."""
    return re.sub(r"[^a-z0-9]", "", str(text).split("(")[0].lower())


def add_alias(name: str, part: str) -> None:
    """``name`` (a board, an order code, a nickname) means ``part`` from now on."""
    _ALIASES[key(name)] = key(part)
    _board_aliases.cache_clear()


@lru_cache(maxsize=1)
def _board_aliases() -> dict[str, str]:
    """Dev board ids -> their MCU (devboards.py); a board with two chips (an MCU + an FPGA) names the first."""
    try:
        from . import devboards
    except Exception:                                   # noqa: BLE001 - the registry works without the board list
        return {}
    found = {}
    for board in devboards.BOARDS:
        mcu = key(board.mcu.split("+")[0])
        if mcu:
            found[key(board.id)] = mcu
            found[key(f"devboard_{board.id}")] = mcu
    return found


def aliases() -> dict[str, str]:
    """Every alias the registry knows: name -> registry key."""
    return {**_board_aliases(), **_ALIASES}


def canonical(text: str) -> str:
    """The registry key of a part, a board id or a known other name (unknown names come back as key(text))."""
    name = key(text)
    seen = set()
    table = aliases()
    while name in table and name not in seen:
        seen.add(name)
        name = table[name]
    return name


@dataclass(frozen=True)
class PartId:
    text: str              # as given
    key: str               # canonical()
    family: str            # "stm32", "nrf", "rp", "mspm0", "atmega", … ("" when unknown)
    base: str              # the part without its package/flash/temperature letters: stm32l476 for stm32l476rg
    pins: int | None       # pin count the part number says (STM32 pin letter), else None


_FAMILIES = ("stm32", "nrf", "rp", "mspm0", "msp430", "atmega", "attiny", "atsam", "esp32", "tms320", "lm3s", "lpc",
             "mkl", "ch32", "r5f", "r7f", "pic", "dspic", "efm32", "gd32", "xc6s", "xc7")


def parse(text: str) -> PartId:
    name = canonical(text)
    family = next((f for f in _FAMILIES if name.startswith(f)), "")
    base, pins = name, None
    found = _STM32.match(name)
    if found:
        base = found.group(1)
        pins = STM32_PINS.get(found.group(2).upper())
    return PartId(text=str(text), key=name, family=family, base=base, pins=pins)


def _stems(part: PartId) -> tuple[str, ...]:
    return _TOOL_STEMS.get(part.key, ()) + ((part.base,) if part.base != part.key else ()) + (part.key,)


def rank(part: str, items: Iterable[str]) -> list[str]:
    """The items (tool names such as ``stm32l476_lqfp64``) that are ``part``, best first.

    An item matches when it starts with one of the part's stems (its tool names, its base part, itself) or when
    the item's first ``_`` word is a long enough start of the part (``stm32l476`` for STM32L476RG). Among the
    matches the one whose pin count is the part number's comes first (STM32L476**R**G → the 64-pin package).
    """
    info = parse(part)
    stems = _stems(info)
    hits, exact = [], set()
    for item in items:
        name = re.sub(r"^(?:lp|launchxl)_(?=\w)", "", str(item).lower())     # lp_mspm0c1104: TI's board of that chip
        whole = key(name)
        first = key(name.split("_")[0])
        rest = info.key[len(first):]
        # ATmega32 is no ATmega328P: the number must end where the item's does
        starts = len(first) >= 5 and info.key.startswith(first) and not (first[-1].isdigit() and rest[:1].isdigit())
        if any(whole.startswith(stem) for stem in stems if stem) or starts:
            hits.append(item)
            if first == info.key:
                exact.add(item)
    want = str(info.pins) if info.pins else ""
    return sorted(hits, key=lambda item: (0 if want and re.search(rf"(?<!\d){want}(?!\d)", str(item)) else 1,
                                          item not in exact, item))
