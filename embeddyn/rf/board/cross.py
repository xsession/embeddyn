"""The cross-section under a trace: what the field solver (``design/section.py``) makes of the board's layers. Millimetres in, SI out."""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import numpy as np

from ..design.circuit import DesignError
from ..design.lines import C0
from ..design.section import Section
from .model import Board, BoardError

F0 = 1e9                                                      # losses are solved here and follow √f (copper) and f (plastic)
FAR = 4.0                                                     # copper at the side counts up to this many heights


def _plastics(board: Board, low: str, high: str) -> list[tuple[float, float, float]]:
    """From the copper ``low`` up to ``high`` (the upper one on the board); copper in between without a plane is filled with resin."""
    names = [r.get("copper") for r in board.stack]
    a, b = names.index(high), names.index(low)
    out: list[tuple[float, float, float]] = []
    for r in reversed(board.stack[a + 1:b]):
        if "copper" in r:
            out.append((r["t"], out[-1][1] if out else 4.0, out[-1][2] if out else 0.02))
        else:
            out.append((r["h"], r["er"], r.get("tand") or 0.0))
    return _joined(out)


def _joined(rows: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    out: list[tuple[float, float, float]] = []
    for h, er, tand in rows:
        if out and out[-1][1:] == (er, tand):
            out[-1] = (out[-1][0] + h, er, tand)
        else:
            out.append((h, er, tand))
    return out


def layers(board: Board, layer: str, up: str | None, down: str | None) -> tuple[tuple[tuple[float, float, float], ...], int, bool, float]:
    """The plastics from the reference upwards, how many lie under the trace, whether a plane closes the top, and the copper's thickness."""
    if not up and not down:
        raise BoardError("no plane above or below")
    names = [r.get("copper") for r in board.stack]
    at = names.index(layer)
    t = board.stack[at]["t"]
    if down:
        under, rest = _plastics(board, down, layer), list(reversed(board.stack[:at]))
        over = _plastics(board, layer, up) if up else None
    else:                                                                      # seen from the other side
        under, rest = list(reversed(_plastics(board, layer, str(up)))), board.stack[at + 1:]
        over = None
    if over is None:                                                           # what covers it, up to the air
        over = _joined([(r["h"], r["er"], r.get("tand") or 0.0) for r in rest if "h" in r])
    if over and (up and down or len(over) and at not in (names.index(board.copper[0]), names.index(board.copper[-1]))):
        over = [(over[0][0] + t, *over[0][1:]), *over[1:]]                     # the trace is pressed into it
    return tuple((*under, *over)), len(under), bool(up and down), t


@lru_cache(maxsize=4096)
def _solve(rows: tuple[tuple[float, float, float], ...], under: int, lid: bool, t: float, widths: tuple[float, ...], gaps: tuple[float, ...], sides: tuple[float, float]) -> dict[str, Any]:
    mm = 1e-3
    h = sum(r[0] for r in rows[:under])
    strips: list[dict[str, Any]] = []
    x = 0.0
    if sides[0]:
        strips.append({"x": (-sides[0] - 4 * h) * mm, "w": 4 * h * mm, "t": t * mm, "layer": under, "ground": True})
    for i, w in enumerate(widths):
        strips.append({"x": x * mm, "w": w * mm, "t": t * mm, "layer": under})
        x += w + (gaps[i] if i < len(gaps) else 0.0)
    if sides[1]:
        strips.append({"x": (x + sides[1]) * mm, "w": 4 * h * mm, "t": t * mm, "layer": under, "ground": True})
    try:
        s = Section([{"h": a * mm, "er": er, "tand": tand} for a, er, tand in rows], strips, 0.0, 1.4, lid)
        m = s.solve(F0)
    except DesignError as error:
        raise BoardError(f"a trace of {', '.join(f'{w:g}' for w in widths)} mm: {error}") from error
    c, l, r, g = (np.atleast_2d(m[k]) for k in "clrg")
    if len(widths) == 1:
        z = math.sqrt(l[0, 0] / c[0, 0])
        return {"z": z, "eeff": l[0, 0] * c[0, 0] * C0 ** 2, "copper": r[0, 0] / (2 * z), "plastic": g[0, 0] * z / 2}
    cs, cm, ls, lm = (c[0, 0] + c[1, 1]) / 2, -c[0, 1], (l[0, 0] + l[1, 1]) / 2, l[0, 1]
    zo, ze = math.sqrt((ls - lm) / (cs + cm)), math.sqrt((ls + lm) / (cs - cm))
    ro, go = (r[0, 0] + r[1, 1]) / 2 - r[0, 1], (g[0, 0] + g[1, 1]) / 2 - g[0, 1]
    return {"z": 2 * zo, "common": ze / 2, "eeff": (ls - lm) * (cs + cm) * C0 ** 2, "copper": ro / (2 * zo), "plastic": go * zo / 2,
            "next": (cm / cs + lm / ls) / 4, "fext": math.sqrt(ls * cs) * (cm / cs - lm / ls) / 2}


def solve(board: Board, layer: str, widths: tuple[float, ...], gaps: tuple[float, ...] = (), up: str | None = None, down: str | None = None, sides: tuple[float, float] = (0.0, 0.0)) -> dict[str, Any]:
    """One trace: ``z``; two traces: ``z`` is the differential impedance, and ``next``, ``fext`` say how much one gives to the other.
    ``copper`` and ``plastic`` are the losses at 1 GHz in nepers per metre."""
    rows, under, lid, t = layers(board, layer, up, down)
    q = lambda v, step: round(round(v / step) * step, 6)                                            # noqa: E731 - nearly equal ones are solved once
    return _solve(tuple((round(h, 5), round(er, 4), round(d, 5)) for h, er, d in rows), under, lid, round(t, 5), tuple(q(w, 0.001) for w in widths), tuple(max(q(g, 0.005), 0.005) for g in gaps),
                  (q(sides[0], 0.025), q(sides[1], 0.025)))


def height(board: Board, layer: str, up: str | None, down: str | None) -> float:
    """To the nearer plane, mm."""
    return min(abs(board.depth[layer] - board.depth[p]) for p in (up, down) if p)


def width_for(board: Board, target: float, layer: str, up: str | None, down: str | None, gap: float = 0.0, sides: tuple[float, float] = (0.0, 0.0)) -> float | None:
    """The width for an impedance; for a pair (``gap`` given) the width of both at that gap. None when no usual width does it."""
    of = lambda w: solve(board, layer, (w, w) if gap else (w,), (gap,) if gap else (), up, down, sides)["z"]      # noqa: E731
    low, high = 0.05, 5.0
    if of(low) < target or of(high) > target:
        return None
    for _ in range(12):
        mid = math.sqrt(low * high)
        low, high = (mid, high) if of(mid) > target else (low, mid)
    return round(math.sqrt(low * high), 3)
