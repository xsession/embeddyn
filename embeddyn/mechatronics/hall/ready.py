"""Halls to start from: a job shop of 44 machines that makes three products over some weeks, and a hall of large lasers, gantry mills, borers and lathes
with people who walk, rest, tire, learn and make mistakes."""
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


def heavy() -> dict[str, Any]:
    """Large industrial machines. Sizes, powers and times are planning values in the range of machines of that size, not data of a certain one. What the people
    are like: nights 5 % slower (Folkard and Tucker), about one of twenty absent, and the rest are guesses to be put right with the hall's own numbers."""
    week = ["mon", "tue", "wed", "thu", "fri"]
    crew = {"walk": 1.2, "varies": 0.2, "differ": 0.08, "night": 0.05, "tires": 0.06, "learns": 0.5, "absent": 0.05}
    cutting = {"people": "machinists", "hands": 2, "crane": True, "repaired_by": "maintenance"}
    return {
        "name": "Heavy hall", "rule": "due", "days": 180, "repeats": 20, "seed": 1, "kwh_price": 0.20,
        "note": "Large CNC machines and laser cutters. All numbers are planning values. Put in your own.",
        "shifts": {
            "early": {"days": week, "from": "6:00", "to": "14:00", "breaks": [{"at": "9:00", "minutes": 15}, {"at": "11:30", "minutes": 30}]},
            "late": {"days": week, "from": "14:00", "to": "22:00", "breaks": [{"at": "16:30", "minutes": 15}, {"at": "19:00", "minutes": 30}]},
            "night": {"days": week, "from": "22:00", "to": "6:00", "breaks": [{"at": "0:30", "minutes": 15}, {"at": "3:00", "minutes": 30}]},
        },
        "holidays": [4],
        "people": [
            {"name": "laser operators", "count": 3, "shifts": ["early", "late", "night"], "pay": 30, "at": [2, 30], "cover": 1, "errors": 0.02, "slips": 0.002, **crew},
            {"name": "machinists", "count": 6, "shifts": ["early", "late", "night"], "pay": 36, "at": [60, 30], "cover": 2, "errors": 0.03, "slips": 0.003, **crew},
            {"name": "welders", "count": 5, "shifts": ["early", "late"], "pay": 34, "at": [2, 30], "errors": 0.02, **crew},
            {"name": "fitters", "count": 5, "shifts": ["early"], "pay": 32, "at": [100, 30], "errors": 0.01, **crew},
            {"name": "inspectors", "count": 2, "shifts": ["early", "late"], "pay": 35, "at": [100, 30], **crew},
            {"name": "maintenance", "count": 2, "shifts": ["early", "late"], "pay": 38, "at": [60, 30], **crew},
        ],
        "machines": [
            {"name": "laser 12 m", "title": "Fiber laser 12 x 2.5 m, 20 kW", "kind": "laser", "count": 2, "at": [16, 5], "size": [28, 6.5], "gap": 3, "people": "laser operators", "setup": 900, "load": 900, "swap": 60, "crane": True, "fails_every_h": 250, "repair_h": 5, "repaired_by": "maintenance", "kw_ready": 8, "kw_works": 45},
            {"name": "laser 6 m", "title": "Fiber laser 6 x 2 m, 12 kW", "kind": "laser", "count": 2, "at": [10, 15], "size": [15.5, 6.4], "gap": 3, "people": "laser operators", "setup": 600, "load": 420, "swap": 45, "hold": 12, "crane": True, "fails_every_h": 250, "repair_h": 4, "repaired_by": "maintenance", "kw_ready": 6, "kw_works": 28},
            {"name": "press brake", "title": "Press brake 6 m, 640 t", "kind": "press", "count": 2, "at": [10, 24], "size": [8, 4], "gap": 6, "people": "laser operators", "setup": 2400, "load": 30, "hands": 2, "by_hand": True, "fails_every_h": 500, "repair_h": 4, "repaired_by": "maintenance", "kw_ready": 4, "kw_works": 25},
            {"name": "saw", "title": "Band saw 800 mm", "kind": "saw", "at": [45, 15], "size": [6, 4], "people": "machinists", "setup": 600, "load": 480, "crane": True, "fails_every_h": 400, "repair_h": 3, "repaired_by": "maintenance", "kw_ready": 1, "kw_works": 9},
            {"name": "welding", "title": "Welding place", "kind": "assembly", "count": 4, "at": [10, 38], "size": [9, 6], "gap": 2, "people": "welders", "setup": 1800, "load": 900, "crane": True, "by_hand": True, "kw_ready": 0.5, "kw_works": 14},
            {"name": "oven", "title": "Stress-relief oven", "kind": "oven", "at": [10, 48], "size": [10, 6], "people": "welders", "load": 1800, "crane": True, "fails_every_h": 1000, "repair_h": 8, "repaired_by": "maintenance", "kw_ready": 2, "kw_works": 110},
            {"name": "gantry mill", "title": "5-axis gantry mill 6 x 3 m", "kind": "mill", "count": 2, "at": [70, 7], "size": [16, 11], "gap": 4, "setup": 7200, "load": 2700, "fails_every_h": 180, "repair_h": 10, "kw_ready": 14, "kw_works": 38, **cutting},
            {"name": "borer", "title": "Floor-type boring mill 8 m", "kind": "mill", "at": [70, 20], "size": [18, 9], "setup": 5400, "load": 2400, "fails_every_h": 200, "repair_h": 10, "kw_ready": 12, "kw_works": 35, **cutting},
            {"name": "pallet mill", "title": "Horizontal mill, 1000 mm pallets", "kind": "mill", "count": 2, "at": [66, 38], "size": [8, 9], "gap": 3, "setup": 3600, "load": 1200, "swap": 90, "fails_every_h": 180, "repair_h": 6, "kw_ready": 8, "kw_works": 26, **{**cutting, "hands": 1}},
            {"name": "vertical lathe", "title": "Vertical lathe 2 m", "kind": "lathe", "at": [90, 38], "size": [8, 7], "setup": 3600, "load": 1500, "fails_every_h": 220, "repair_h": 8, "kw_ready": 8, "kw_works": 40, **{**cutting, "hands": 1}},
            {"name": "long lathe", "title": "CNC lathe 1 x 5 m", "kind": "lathe", "count": 2, "at": [68, 50], "size": [12, 4.5], "gap": 3, "setup": 3600, "load": 1200, "fails_every_h": 220, "repair_h": 6, "kw_ready": 6, "kw_works": 32, **{**cutting, "hands": 1}},
            {"name": "deburr", "title": "Deburring", "kind": "assembly", "count": 3, "at": [105, 20], "size": [5, 4], "gap": 1.5, "people": "fitters", "load": 300, "by_hand": True},
            {"name": "measure", "title": "Gantry measuring machine", "kind": "inspect", "at": [112, 7], "size": [9, 7], "people": "inspectors", "setup": 1200, "load": 900, "crane": True, "fails_every_h": 800, "repair_h": 8, "repaired_by": "maintenance", "kw_ready": 2, "kw_works": 2},
            {"name": "assembly", "title": "Assembly place", "kind": "assembly", "count": 2, "at": [108, 48], "size": [10, 8], "gap": 2, "people": "fitters", "setup": 900, "load": 900, "hands": 2, "crane": True, "by_hand": True},
        ],
        "carts": {"count": 3, "speed": 1.2, "handling": 120},
        "cranes": {"count": 4, "speed": 0.7, "handling": 180, "at": [60, 30]},
        "tools": [
            {"name": "laser nozzle", "price": 18, "change": 120, "off": 1.5, "breaks_part": 0.1},
            {"name": "face mill 160, inserts", "price": 190, "change": 900, "change_at": 0.8, "off": 1.35, "sisters": 1, "breaks_part": 0.1},
            {"name": "end mill 50, inserts", "price": 95, "change": 420, "change_at": 0.75, "off": 1.4, "sisters": 2, "breaks_part": 0.15},
            {"name": "boring bar", "price": 140, "change": 600, "change_at": 0.7, "off": 1.4, "breaks_part": 0.2},
            {"name": "turning insert", "price": 14, "change": 240, "change_at": 0.8, "off": 1.4, "sisters": 3, "breaks_part": 0.1},
            {"name": "saw band 67 mm", "price": 260, "change": 1500, "off": 1.4},
        ],
        "programs": [
            {"name": "cut the plates of a frame", "seconds": 4200, "tools": {"laser nozzle": 6}}, {"name": "cut a panel", "seconds": 75, "tools": {"laser nozzle": 250}}, {"name": "bend a panel", "seconds": 150, "spread": 0.1},
            {"name": "weld a frame", "seconds": 28800, "spread": 0.12}, {"name": "relieve stress", "seconds": 36000}, {"name": "mill a frame", "seconds": 32400, "spread": 0.02, "tools": {"face mill 160, inserts": 3, "end mill 50, inserts": 2}},
            {"name": "bore a frame", "seconds": 14400, "spread": 0.02, "tools": {"boring bar": 5}}, {"name": "cut off a shaft", "seconds": 1500, "tools": {"saw band 67 mm": 60}}, {"name": "turn a shaft", "seconds": 9000, "spread": 0.02, "tools": {"turning insert": 2}},
            {"name": "turn a housing", "seconds": 6600, "spread": 0.02, "tools": {"turning insert": 3}}, {"name": "mill a housing", "seconds": 7800, "spread": 0.02, "tools": {"end mill 50, inserts": 8, "boring bar": 20}},
            {"name": "deburr", "seconds": 1500, "spread": 0.25}, {"name": "measure", "seconds": 2700, "spread": 0.05}, {"name": "assemble", "seconds": 21600, "spread": 0.2},
        ],
        "products": [
            {"name": "frame", "title": "Welded machine frame", "pieces": 40, "lot": 1, "due_day": 45, "again": True, "again_days": 3, "route": [
                {"machine": "laser 12 m", "program": "cut the plates of a frame"}, {"machine": "welding", "program": "weld a frame"}, {"machine": "oven", "program": "relieve stress"}, {"machine": "gantry mill", "program": "mill a frame", "scrap": 0.01},
                {"machine": "borer", "program": "bore a frame", "scrap": 0.01}, {"machine": "measure", "program": "measure"}, {"machine": "assembly", "program": "assemble"}]},
            {"name": "shaft", "title": "Drive shaft, 3 m", "pieces": 200, "lot": 4, "due_day": 40, "again": True, "again_days": 3, "route": [
                {"machine": "saw", "program": "cut off a shaft"}, {"machine": "long lathe", "program": "turn a shaft", "scrap": 0.01}, {"machine": "measure", "program": "measure", "seconds": 900}]},
            {"name": "housing", "title": "Bearing housing, 1.2 m", "pieces": 160, "lot": 4, "due_day": 40, "again": True, "again_days": 4, "route": [
                {"machine": "vertical lathe", "program": "turn a housing", "scrap": 0.01}, {"machine": "pallet mill", "program": "mill a housing", "scrap": 0.01}, {"machine": "deburr", "program": "deburr"}, {"machine": "measure", "program": "measure", "seconds": 1200}]},
            {"name": "panel", "title": "Bent cover panel", "pieces": 9600, "lot": 120, "due_day": 25, "again": True, "again_days": 1, "route": [
                {"machine": "laser 6 m", "program": "cut a panel", "scrap": 0.005}, {"machine": "press brake", "program": "bend a panel", "load": 0, "scrap": 0.01}]},
        ],
    }


READY = {"shop": ("Job shop, 44 machines", shop), "heavy": ("Heavy hall, large CNC and lasers", heavy)}


def of(which: Any = "") -> dict[str, Any]:
    if (which or "shop") not in READY:
        raise ValueError(f"there is no example {which!r}: one of {', '.join(READY)}")
    return READY[which or "shop"][1]()
