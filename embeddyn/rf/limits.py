"""Published emission limits as lines over frequency.

The values are those of the United States' rules, which are public: 47 CFR 15.107 (conducted, on a 50 uH / 50 ohm
LISN) and 15.109 (radiated). The tables of CISPR 11, 25 and 32 are sold: enter those from your own copy as a custom mask.
"""

from __future__ import annotations

import math
from typing import Any

READ_ON = "2026-12"


def _steps(unit: str, *spans: tuple[float, float, float, float]) -> list[dict[str, Any]]:
    """(from MHz, to MHz, limit there, limit at the end): at a step both values stand, and the lower one holds."""
    return [{"frequency_hz": f * 1e6, "limit": round(value, 2), "unit": unit}
            for start, end, first, last in spans for f, value in ((start, first), (end, last))]


def _field(*spans: tuple[float, float, float]) -> list[dict[str, Any]]:
    """Field strengths in microvolt per metre, as the rule gives them, in dBuV/m."""
    return _steps("dBuV/m", *((a, b, 20 * math.log10(v), 20 * math.log10(v)) for a, b, v in spans))


_CONDUCTED, _RADIATED = "47 CFR 15.107", "47 CFR 15.109"
_LISN = "50 uH / 50 ohm LISN, 9 kHz bandwidth"
_WIDE = "120 kHz bandwidth up to 1 GHz"

LIMITS: dict[str, dict[str, Any]] = {
    "fcc-b-conducted-qp": {"title": "FCC class B, conducted, quasi-peak", "source": _CONDUCTED, "detector": "quasi-peak", "setup": _LISN,
                           "points": _steps("dBuV", (0.15, 0.5, 66, 56), (0.5, 5, 56, 56), (5, 30, 60, 60))},
    "fcc-b-conducted-avg": {"title": "FCC class B, conducted, average", "source": _CONDUCTED, "detector": "average", "setup": _LISN,
                            "points": _steps("dBuV", (0.15, 0.5, 56, 46), (0.5, 5, 46, 46), (5, 30, 50, 50))},
    "fcc-a-conducted-qp": {"title": "FCC class A, conducted, quasi-peak", "source": _CONDUCTED, "detector": "quasi-peak", "setup": _LISN,
                           "points": _steps("dBuV", (0.15, 0.5, 79, 79), (0.5, 30, 73, 73))},
    "fcc-a-conducted-avg": {"title": "FCC class A, conducted, average", "source": _CONDUCTED, "detector": "average", "setup": _LISN,
                            "points": _steps("dBuV", (0.15, 0.5, 66, 66), (0.5, 30, 60, 60))},
    "fcc-b-radiated-3m": {"title": "FCC class B, radiated, 3 m", "source": _RADIATED, "detector": "quasi-peak", "setup": f"antenna at 3 m, {_WIDE}",
                          "points": _field((30, 88, 100), (88, 216, 150), (216, 960, 200), (960, 1000, 500))},
    "fcc-a-radiated-10m": {"title": "FCC class A, radiated, 10 m", "source": _RADIATED, "detector": "quasi-peak", "setup": f"antenna at 10 m, {_WIDE}",
                           "points": _field((30, 88, 90), (88, 216, 150), (216, 960, 210), (960, 1000, 300))},
}


def describe() -> list[dict[str, Any]]:
    return [{"id": key, **line, "unit": line["points"][0]["unit"], "read_on": READ_ON} for key, line in LIMITS.items()]
