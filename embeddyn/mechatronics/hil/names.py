"""What a real board gives and takes, written in one line each::

    gives:  speed [rpm], temperature [degC] = tm.motor_temp, button = D7
    takes:  duty [%] 0..100 safe 0 slew 200 = pwm 9, angle [deg] 0..180 safe 90 = servo 10

``gives`` are the numbers that come from the hardware into the run, ``takes`` those that the run sends to it. What is sent has a range, and a
value that is safe: sent when the run begins, ends, halts or is late. What stands after ``=`` says where the number is on the board: a pin
for the sketch (sketch.py), a variable of the firmware for a debug probe. Without it the board calls the number as the run does.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_NAME = re.compile(r"\s*([A-Za-z_]\w*)\s*(?:\[([^\]]*)\])?\s*")
_RANGE = re.compile(rf"({NUMBER})\s*\.\.\s*({NUMBER})")
_WORD = re.compile(rf"(safe|slew)\s+({NUMBER})")


class NamesError(ValueError):
    """What is wrong with the line, in words."""


@dataclass(frozen=True)
class Given:
    name: str
    unit: str = ""
    where: str = ""


@dataclass(frozen=True)
class Taken(Given):
    low: float = math.nan                                # no range yet: the board gets nothing before it has one
    high: float = math.nan
    safe: float = math.nan
    slew: float | None = None                            # at most so much a second

    @property
    def ready(self) -> bool:
        return math.isfinite(self.low)


def _pieces(text: str) -> list[str]:
    """At the commas, but not inside of brackets: a[1,2]."""
    out, depth = [""], 0
    for c in str(text or ""):
        depth += (c in "[(") - (c in "])")
        if c in ",;\n" and depth <= 0:
            out.append("")
        else:
            out[-1] += c
    return [p.strip() for p in out if p.strip()]


def _head(piece: str) -> tuple[str, str, str, str]:
    """(name, unit, what follows, where)"""
    piece, _, where = piece.partition("=")
    m = _NAME.match(piece)
    if not m:
        raise NamesError(f"{piece.strip()!r}: a name begins with a letter and has letters, digits and _")
    return m[1], (m[2] or "").strip(), piece[m.end():].strip(), where.strip()


def _once(rows: list) -> list:
    names = [r.name for r in rows]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise NamesError(f"{', '.join(twice)} is there twice")
    return rows


def gives(text: str) -> list[Given]:
    rows = []
    for piece in _pieces(text):
        name, unit, rest, where = _head(piece)
        if rest:
            raise NamesError(f"{name}: {rest!r} is not understood. What the hardware gives is a name, [its unit] and = its place")
        rows.append(Given(name, unit, where))
    return _once(rows)


def takes(text: str) -> list[Taken]:
    rows = []
    for piece in _pieces(text):
        name, unit, rest, where = _head(piece)
        reach = _RANGE.search(rest)
        words = {m[1]: float(m[2]) for m in _WORD.finditer(rest)}
        left = _WORD.sub("", _RANGE.sub("", rest, count=1)).strip()
        if left:
            raise NamesError(f"{name}: {left!r} is not understood. Write its range and the safe value, as in {name} 0..100 safe 0")
        if reach is None:
            if words:
                raise NamesError(f"{name} needs its range, as in {name} 0..100 safe {words.get('safe', 0):g}")
            rows.append(Taken(name, unit, where))
            continue
        low, high = float(reach[1]), float(reach[2])
        if not low < high:
            raise NamesError(f"{name}: its range goes from the lower to the higher number")
        safe = words.get("safe", min(max(0.0, low), high))
        if not low <= safe <= high:
            raise NamesError(f"{name}: the safe value {safe:g} is outside of {low:g}..{high:g}")
        slew = words.get("slew")
        if slew is not None and slew <= 0:
            raise NamesError(f"{name}: slew is how much it may change in a second, more than 0")
        rows.append(Taken(name, unit, where, low, high, safe, slew))
    return _once(rows)


def written(row: Given) -> str:
    """The row as text again."""
    text = row.name + (f" [{row.unit}]" if row.unit else "")
    if isinstance(row, Taken) and row.ready:
        text += f" {row.low:g}..{row.high:g} safe {row.safe:g}" + (f" slew {row.slew:g}" if row.slew else "")
    return text + (f" = {row.where}" if row.where else "")


# -- lines of text, as a board prints them -------------------------------------------------------------------------------
_PAIR = re.compile(rf"([A-Za-z_][\w.]*)\s*[=:]\s*({NUMBER})(?![\w.])")


def heard(line: str) -> dict[str, float]:
    """The numbers of a line: ``speed=12.5 temperature=31``, ``speed:12.5,temperature:31`` as the Arduino plotter takes, ``Embeddyn:speed=12.5``."""
    return {m[1]: value for m in _PAIR.finditer(line) if math.isfinite(value := float(m[2]))}


def said(values: dict[str, float]) -> str:
    return " ".join(f"{name}={value:.7g}" for name, value in values.items()) + "\n"
