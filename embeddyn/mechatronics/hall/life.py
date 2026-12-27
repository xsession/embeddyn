"""How long a tool lasts. Taylor: minutes = life x (speed of the table / speed) ^ steep, with cutheat.py's numbers until there are measured ones."""
from __future__ import annotations

import math
from typing import Any

from .. import cutheat


def book(material: str) -> dict[str, float]:
    """{speed m/min, minutes, steep} of the material in cutheat.py: carbide at the speed that is advised lasts so many minutes."""
    return {"speed": cutheat.MATERIALS[material]["speed"], "minutes": cutheat.LIFE / 60, "steep": cutheat.TAYLOR}


def minutes(line: dict[str, float], speed: float) -> float:
    return line["minutes"] * (line["speed"] / max(speed, 1e-3)) ** line["steep"]


def fitted(material: str, measured: list[dict[str, float]]) -> dict[str, Any]:
    """The line through tools that were used until they were worn: [{speed m/min, minutes}].

    One speed moves the line of the book up or down and keeps its slope. Two speeds that differ by a tenth or more also give the slope.
    ``off``: by which factor single tools lie beside the line (one standard deviation), None if that cannot be told."""
    line: dict[str, Any] = {**book(material), "from": "book", "off": None}
    rows = [(math.log(r["speed"]), math.log(r["minutes"])) for r in measured]
    if not rows:
        return line
    n = len(rows)
    x, y = sum(r[0] for r in rows) / n, sum(r[1] for r in rows) / n
    wide = sum((r[0] - x) ** 2 for r in rows)
    apart = max(r[0] for r in rows) - min(r[0] for r in rows)
    steep, told = line["steep"], 1
    if apart > math.log(1.1):
        slope = -sum((a - x) * (b - y) for a, b in rows) / wide
        if slope < 0.5:
            raise ValueError(f"{material}: the measured tools do not wear faster at a higher speed (slope {slope:.2f}). Look at the numbers again")
        steep, told = min(slope, 12.0), 2
    left = sum((b - (y - steep * (a - x))) ** 2 for a, b in rows)
    return {"speed": math.exp(x), "minutes": math.exp(y), "steep": steep, "from": "measured", "tools": n, "slope": "measured" if told == 2 else "book",
            "off": math.exp(math.sqrt(left / (n - told))) if n > told else None}


def shape_of(off: float) -> float:
    """The shape of a Weibull distribution whose lives spread by the factor ``off``: sd(ln life) = pi / (sqrt(6) shape)."""
    return min(20.0, max(0.8, math.pi / math.sqrt(6) / max(math.log(off), 1e-3)))
