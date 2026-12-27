"""A hall to start from: a job shop of 44 machines that mills, prints, cuts, washes, inspects and assembles three products over some weeks."""
from __future__ import annotations

from typing import Any


def shop() -> dict[str, Any]:
    return {
        "name": "Job shop", "rule": "due", "days": 90, "repeats": 20, "seed": 1, "kwh_price": 0.20,
        "note": "Prices, failures and hand times are examples. Put in your own.",
        "shifts": {"early": {"days": ["mon", "tue", "wed", "thu", "fri"], "from": "6:00", "to": "14:00"}, "late": {"days": ["mon", "tue", "wed", "thu", "fri"], "from": "14:00", "to": "22:00"}},
        "people": [{"name": "machinists", "count": 7, "shifts": ["early", "late"], "pay": 32}, {"name": "assemblers", "count": 6, "shifts": ["early"], "pay": 26}],
        "machines": [
            {"name": "saw", "title": "Band saw", "kind": "saw", "count": 3, "at": [3, 4], "size": [3, 2.5], "gap": 1.5, "people": "machinists", "setup": 300, "load": 40, "hold": 5, "fails_every_h": 400, "repair_h": 2, "kw_ready": 0.3, "kw_works": 2.2},
            {"name": "mill3", "title": "3-axis mill", "kind": "mill", "count": 8, "at": [3, 11], "size": [3, 3], "gap": 1.2, "people": "machinists", "setup": 1500, "load": 60, "hold": 4, "fails_every_h": 180, "repair_h": 4, "kw_ready": 0.9, "kw_works": 1.5},
            {"name": "mill5", "title": "5-axis mill", "kind": "mill", "count": 6, "at": [3, 18], "size": [4, 3.5], "gap": 1.2, "people": "machinists", "setup": 2400, "load": 90, "hold": 2, "fails_every_h": 150, "repair_h": 6, "kw_ready": 1.6, "kw_works": 2.5},
            {"name": "printer", "title": "3-D printer", "kind": "printer", "count": 12, "at": [40, 4], "size": [0.9, 0.9], "gap": 0.6, "people": "machinists", "setup": 240, "load": 90, "hold": 12, "fails_every_h": 120, "repair_h": 1, "kw_ready": 0.05, "kw_works": 0.25},
            {"name": "laser", "title": "Laser cutter", "kind": "laser", "count": 2, "at": [40, 11], "size": [3, 2.5], "gap": 1.5, "people": "machinists", "setup": 300, "load": 60, "hold": 10, "fails_every_h": 300, "repair_h": 3, "kw_ready": 0.4, "kw_works": 1.8},
            {"name": "wash", "title": "Washing", "kind": "wash", "count": 2, "at": [51, 11], "size": [2.5, 2], "people": "machinists", "load": 60, "hold": 40, "together": True, "kw_ready": 0.5, "kw_works": 6},
            {"name": "measure", "title": "Measuring", "kind": "inspect", "count": 4, "at": [40, 18], "size": [2.5, 2.5], "gap": 1.5, "people": "machinists", "setup": 300, "load": 15, "kw_ready": 0.4, "kw_works": 0.3},
            {"name": "bench", "title": "Assembly bench", "kind": "assembly", "count": 8, "at": [3, 26], "size": [2.4, 1.6], "gap": 1.2, "people": "assemblers", "attended": True, "setup": 120},
        ],
        "carts": {"count": 2, "speed": 1.0, "handling": 45},
        "tools": [{"name": "flat 6", "price": 28, "change": 150, "change_at": 0.8, "off": 1.35, "sisters": 1}, {"name": "ball 6", "price": 34, "change": 150, "change_at": 0.8, "off": 1.35}, {"name": "flat 4", "price": 24, "change": 150, "change_at": 0.7, "off": 1.4},
                  {"name": "saw band", "price": 65, "change": 600, "change_at": 0.8, "off": 1.4}],
        "programs": [
            {"name": "cut off", "seconds": 20, "tools": {"saw band": 4000}},
            {"name": "bracket, 3 axes", "ready": 3, "material": "aluminium", "coolant": "emulsion"},
            {"name": "bracket, 5 axes", "ready": 5, "material": "steel", "coolant": "emulsion", "speed": 0.55},
            {"name": "print a cover", "seconds": 1500, "spread": 0.02},
            {"name": "cut a gasket", "seconds": 35},
            {"name": "wash", "seconds": 900},
            {"name": "measure", "seconds": 30, "spread": 0.1},
            {"name": "assemble", "seconds": 420, "spread": 0.2},
        ],
        "products": [
            {"name": "bracket", "title": "Aluminium bracket", "pieces": 12000, "lot": 100, "due_day": 10, "route": [{"machine": "saw", "program": "cut off"}, {"machine": "mill3", "program": "bracket, 3 axes", "scrap": 0.01}, {"machine": "wash", "program": "wash"}, {"machine": "measure", "program": "measure", "scrap": 0.01}]},
            {"name": "knuckle", "title": "Steel knuckle", "pieces": 4800, "lot": 60, "due_day": 9, "route": [{"machine": "saw", "program": "cut off"}, {"machine": "mill5", "program": "bracket, 5 axes", "scrap": 0.015}, {"machine": "wash", "program": "wash"}, {"machine": "measure", "program": "measure", "scrap": 0.01}]},
            {"name": "drive", "title": "Drive unit", "pieces": 1200, "lot": 60, "due_day": 5, "route": [{"machine": "printer", "program": "print a cover", "scrap": 0.03}, {"machine": "laser", "program": "cut a gasket"}, {"machine": "bench", "program": "assemble", "scrap": 0.005}]},
        ],
    }
