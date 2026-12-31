"""The hall as a document, checked and with every default written out. Times of a plan are in seconds unless the name says otherwise.

A plan has ``shifts``, ``people``, ``machines`` (each row a kind, ``count`` of them side by side), ``programs``, ``tools``, ``products`` (orders with their
way through the machines), ``carts`` and ``cranes``. Time 0 is a Monday, 0:00.

What makes people more than a number (breaks, ways, tiredness, mistakes, ...) is 0 unless the plan says it: then they are at the machine at once, and
work like clockwork."""
from __future__ import annotations

import copy
import math
import re
from typing import Any

from .. import cutheat

DAY, WEEK = 86400.0, 7 * 86400.0
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
KINDS = {"mill": "Mill", "lathe": "Lathe", "printer": "3-D printer", "laser": "Laser cutter", "saw": "Saw", "press": "Press", "robot": "Robot cell", "oven": "Oven", "wash": "Washing", "inspect": "Inspection", "assembly": "Assembly", "store": "Store", "other": "Other"}
RULES = {"first": "first come, first served", "due": "the earliest due date first", "short": "the shortest work first", "same": "what needs no change-over first"}
MACHINE = {"title": "", "kind": "other", "count": 1, "at": [0.0, 0.0], "size": [3.0, 3.0], "gap": 1.0, "people": "", "attended": False, "together": False, "setup": 0.0, "load": 0.0, "hold": 1, "fails_every_h": 0.0, "repair_h": 2.0,
           "kw_ready": 0.0, "kw_works": 0.0, "room": 0, "hands": 1, "crane": False, "swap": 0.0, "by_hand": False, "repaired_by": ""}
GROUP = {"count": 1, "shifts": [], "pay": 0.0, "at": [0.0, 0.0], "walk": 0.0, "cover": 0, "varies": 0.0, "differ": 0.0, "night": 0.0, "tires": 0.0, "learns": 0.0, "absent": 0.0, "errors": 0.0, "slips": 0.0}
HUMAN = ("walk", "varies", "differ", "night", "tires", "learns", "absent", "errors", "slips")       # one of them, or a break, and a group is made of single persons
CARTS = {"count": 0, "speed": 1.0, "handling": 30.0}
CRANES = {"count": 0, "speed": 0.7, "handling": 120.0, "at": [0.0, 0.0]}
PROGRAM = {"file": "", "ready": 0, "axes": 0, "stock": None, "cutters": [], "material": "", "coolant": "none", "rate": 12000.0, "pull": 1500.0, "seconds": 0.0, "spread": 0.0, "tools": {}, "measured": [], "speed": 1.0}
TOOL = {"price": 0.0, "change": 180.0, "change_at": 0.8, "off": 1.35, "sisters": 0, "stock": 0, "lead_days": 5.0, "breaks_part": 0.5, "measured": [], "speed": 0.0}
PRODUCT = {"title": "", "pieces": 1, "lot": 0, "start_day": 0.0, "due_day": 0.0, "again": False, "again_days": 0.0, "route": []}
STEP = {"machine": "", "program": "", "seconds": 0.0, "setup": None, "load": None, "scrap": 0.0}
_NAME = re.compile(r"[^\W_][^|<>\n\r\t]{0,59}$")


class PlanError(ValueError):
    """The plan has something that cannot be built, said for a person."""


def clock(value: Any) -> float:
    """Seconds since midnight of "6:00", 6 or 6.5."""
    if isinstance(value, (int, float)):
        hours = float(value)
    else:
        found = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*", str(value))
        if not found:
            raise PlanError(f"{value!r} is no time of the day: write it as 6:00")
        hours = int(found[1]) + int(found[2] or 0) / 60
    if not 0 <= hours <= 24:
        raise PlanError(f"{value!r} is no time of the day")
    return hours * 3600


def _filled(row: Any, usual: dict[str, Any], what: str) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise PlanError(f"{what} must be a table of names and values")
    unknown = set(row) - set(usual) - {"name"}
    if unknown:
        raise PlanError(f"{what}: {', '.join(sorted(map(str, unknown)))} is not known. Known are {', '.join(usual)}")
    return {**copy.deepcopy(usual), **{k: v for k, v in row.items() if v is not None}}


def _number(row: dict[str, Any], key: str, what: str, low: float, high: float, whole: bool = False) -> None:
    value = row[key]
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise PlanError(f"{what}: {key} is no number: {value!r}") from None
    if not math.isfinite(number) or not low <= number <= high:
        raise PlanError(f"{what}: {key} is {number:g}, and must be between {low:g} and {high:g}")
    if whole and number != int(number):
        raise PlanError(f"{what}: {key} must be a whole number")
    row[key] = int(number) if whole else number


def _rows(doc: dict[str, Any], key: str, usual: dict[str, Any], word: str) -> list[dict[str, Any]]:
    given = doc.get(key) or []
    if not isinstance(given, list):
        raise PlanError(f"{key} must be a list")
    out, names = [], set()
    for n, row in enumerate(given):
        name = str((row or {}).get("name") or "") if isinstance(row, dict) else ""
        if not _NAME.match(name):
            raise PlanError(f"{word} {n + 1} needs a name: up to 60 characters that begin with a letter or a digit")
        if name in names:
            raise PlanError(f"{word} {name!r} is there twice")
        names.add(name)
        out.append({**_filled(row, usual, f"{word} {name!r}"), "name": name})
    return out


def _shapes(row: dict[str, Any], what: str) -> None:
    """The block, seen from the zero of the program, and the cutters by their numbers T1, T2, ... in the program."""
    if row["stock"]:
        try:
            low, high = ([float(v) for v in corner] for corner in row["stock"])
        except (TypeError, ValueError):
            raise PlanError(f"{what}: stock is two corners of the block, [[x, y, z], [x, y, z]] in mm from the zero of the program") from None
        if len(low) != 3 or len(high) != 3 or not all(1 <= b - a <= 2000 for a, b in zip(low, high)):
            raise PlanError(f"{what}: the block's second corner must be 1 to 2000 mm beyond the first, in x, y and z")
        row["stock"] = [low, high]
    cutters = []
    for n, given in enumerate(row["cutters"] or []):
        at = f"{what}, cutter {n + 1}"
        one = _filled(given, {"shape": "flat", "across": 6.0, "long": 45.0, "holder": 24.0, "teeth": 2}, at)
        one["name"] = str(given.get("name") or f"{one['shape']} {one['across']:g}")
        if one["shape"] not in ("flat", "ball"):
            raise PlanError(f"{at}: its shape is flat or ball")
        for key, low_, high_ in (("across", 0.1, 200), ("long", 1, 500), ("holder", 1, 500), ("teeth", 1, 50)):
            _number(one, key, at, low_, high_)
        cutters.append(one)
    row["cutters"] = cutters


def _curve(rows: Any, what: str) -> list[dict[str, float]]:
    out = []
    for row in rows or []:
        try:
            speed, minutes = float(row["speed"]), float(row["minutes"])
        except (TypeError, KeyError, ValueError):
            raise PlanError(f"{what}: a measured tool needs speed (m/min) and minutes") from None
        if not (0 < speed < 1e4 and 0 < minutes < 1e6):
            raise PlanError(f"{what}: a measured tool needs a speed and minutes above 0")
        material = str(row.get("material") or "")
        if material and material not in cutheat.MATERIALS:
            raise PlanError(f"{what}: no material {material!r}: one of {', '.join(cutheat.MATERIALS)}")
        out.append({"speed": speed, "minutes": minutes, "material": material})
    return out


def _spot(row: dict[str, Any], key: str, what: str, low: float) -> None:
    try:
        row[key] = [float(v) for v in row[key]]
    except (TypeError, ValueError):
        raise PlanError(f"{what}: {key} needs two numbers in metres") from None
    if len(row[key]) != 2 or not all(low <= v <= 1e4 for v in row[key]):
        raise PlanError(f"{what}: {key} needs two numbers in metres")


def _no_day(value: Any) -> bool:
    raise ValueError(value)


def _breaks(rows: Any, begins: float, ends: float, what: str) -> list[list[float]]:
    """[[from, to], ...] in seconds since midnight of the day the shift begins, of [{at: "9:00", minutes: 15}, ...]."""
    out: list[list[float]] = []
    if not isinstance(rows or [], list):
        raise PlanError(f"{what}: breaks is a list of at and minutes")
    for row in rows or []:
        one = _filled(row, {"at": None, "minutes": 30.0}, f"{what}, a break")
        _number(one, "minutes", f"{what}, a break", 1, 480)
        at = clock(one["at"])
        at += DAY if at < begins else 0.0
        if at < begins or at + one["minutes"] * 60 > ends:
            raise PlanError(f"{what}: the break at {one['at']} is not within the shift")
        out.append([at, at + one["minutes"] * 60])
    out.sort()
    if any(b[0] < a[1] for a, b in zip(out, out[1:])):
        raise PlanError(f"{what}: two breaks are at the same time")
    return out


def written_out(doc: dict[str, Any]) -> dict[str, Any]:
    """The plan with every default, checked. Raises PlanError with what is wrong."""
    if not isinstance(doc, dict):
        raise PlanError("a hall is a table of names and values")
    known = {"schema", "name", "shifts", "people", "machines", "programs", "tools", "products", "carts", "cranes", "holidays", "rule", "days", "repeats", "seed", "kwh_price", "note"}
    if unknown := set(doc) - known:
        raise PlanError(f"{', '.join(sorted(map(str, unknown)))} is not known. A hall has {', '.join(sorted(known))}")
    plan: dict[str, Any] = {"name": str(doc.get("name") or "Hall"), "note": str(doc.get("note") or ""), "rule": str(doc.get("rule") or "first")}
    if plan["rule"] not in RULES:
        raise PlanError(f"no rule {plan['rule']!r}: one of {', '.join(RULES)}")
    for key, usual, low, high, whole in (("days", 60, 0.01, 1000, False), ("repeats", 20, 1, 500, True), ("seed", 1, 0, 2 ** 31, True), ("kwh_price", 0, 0, 1e6, False)):
        plan[key] = usual if doc.get(key) is None else doc[key]
        _number(plan, key, "the hall", low, high, whole)

    shifts = {}
    for name, row in (doc.get("shifts") or {"day": {"days": list(DAYS[:5]), "from": "6:00", "to": "14:00"}}).items():
        what = f"shift {name!r}"
        if not isinstance(row, dict):
            raise PlanError(f"{what} needs days, from and to")
        days = [str(d).lower()[:3] for d in row.get("days") or DAYS[:5]]
        if wrong := [d for d in days if d not in DAYS]:
            raise PlanError(f"{what}: {', '.join(wrong)} is no day: they are {', '.join(DAYS)}")
        begins, ends = clock(row.get("from", 6)), clock(row.get("to", 14))
        ends = ends if ends > begins else ends + DAY                                                          # a night shift ends on the next day
        shifts[str(name)] = {"days": days, "from": begins, "to": ends, "breaks": _breaks(row.get("breaks"), begins, ends, what)}
    plan["shifts"] = shifts
    try:
        plan["holidays"] = sorted({int(d) for d in doc.get("holidays") or [] if int(d) == float(d) and 0 <= int(d) <= 1000 or _no_day(d)})
    except (TypeError, ValueError):
        raise PlanError("holidays is a list of whole days from the start: 0 is the first Monday, 7 the next one") from None

    plan["people"] = _rows(doc, "people", {**GROUP, "shifts": list(shifts)}, "group")
    for row in plan["people"]:
        what = f"group {row['name']!r}"
        _number(row, "count", what, 1, 10000, True)
        for key, low, high in (("pay", 0, 1e6), ("walk", 0, 10), ("varies", 0, 1), ("differ", 0, 0.5), ("night", 0, 1), ("tires", 0, 1), ("learns", 0, 5), ("absent", 0, 0.9), ("errors", 0, 0.5), ("slips", 0, 0.5)):
            _number(row, key, what, low, high)
        _number(row, "cover", what, 0, row["count"], True)
        _spot(row, "at", what, -1e4)
        if wrong := [s for s in row["shifts"] if s not in shifts]:
            raise PlanError(f"{what}: there is no shift {', '.join(map(str, wrong))}")
        if not row["shifts"]:
            raise PlanError(f"{what} works in no shift")
    groups = {row["name"] for row in plan["people"]}

    plan["machines"] = _rows(doc, "machines", MACHINE, "machine")
    for row in plan["machines"]:
        what = f"machine {row['name']!r}"
        row["title"] = str(row["title"] or row["name"])
        if row["kind"] not in KINDS:
            raise PlanError(f"{what}: no kind {row['kind']!r}: one of {', '.join(KINDS)}")
        if row["people"] and row["people"] not in groups:
            raise PlanError(f"{what}: there is no group of people {row['people']!r}")
        if row["attended"] and not row["people"]:
            raise PlanError(f"{what}: somebody must be there while it works, but it says not who (people)")
        for key in ("attended", "together", "crane", "by_hand"):
            row[key] = bool(row[key])
        row["attended"] = row["attended"] or row["by_hand"]
        if row["by_hand"] and not row["people"]:
            raise PlanError(f"{what}: it is worked by hand, but it says not by whom (people)")
        if row["repaired_by"] and row["repaired_by"] not in groups:
            raise PlanError(f"{what}: there is no group of people {row['repaired_by']!r} to repair it")
        for key, low, high, whole in (("count", 1, 1000, True), ("hold", 1, 10000, True), ("room", 0, 10000, True), ("gap", 0, 1000, False), ("setup", 0, 1e7, False), ("load", 0, 1e6, False), ("fails_every_h", 0, 1e6, False), ("repair_h", 0.001, 1e4, False), ("kw_ready", 0, 1e5, False), ("kw_works", 0, 1e5, False), ("hands", 1, 100, True), ("swap", 0, 1e5, False)):
            _number(row, key, what, low, high, whole)
        for key, low in (("at", -1e4), ("size", 0.1)):
            _spot(row, key, what, low)
        crew = next((g for g in plan["people"] if g["name"] == row["people"]), None)
        if crew and row["hands"] > crew["count"]:
            raise PlanError(f"{what} needs {row['hands']} people at once, and {crew['name']!r} are {crew['count']} in a shift")
        if row["swap"] and row["attended"]:
            raise PlanError(f"{what}: with a table to swap the next load is laid on while it works. That does not go with somebody who stays beside it")
    machines = {row["name"]: row for row in plan["machines"]}

    plan["tools"] = _rows(doc, "tools", TOOL, "tool")
    for row in plan["tools"]:
        what = f"tool {row['name']!r}"
        for key, low, high, whole in (("price", 0, 1e6, False), ("change", 0, 1e6, False), ("change_at", 0.05, 5, False), ("off", 1.0, 5, False), ("sisters", 0, 200, True), ("stock", 0, 1e6, True), ("lead_days", 0, 1000, False), ("breaks_part", 0, 1, False)):
            _number(row, key, what, low, high, whole)
        row["measured"] = _curve(row["measured"], what)
    tools = {row["name"] for row in plan["tools"]}

    plan["programs"] = _rows(doc, "programs", PROGRAM, "program")
    for row in plan["programs"]:
        what = f"program {row['name']!r}"
        for key, low, high in (("seconds", 0, 1e7), ("spread", 0, 1), ("rate", 1, 1e6), ("pull", 1, 1e6), ("speed", 0.2, 3)):
            _number(row, key, what, low, high)
        if row["ready"] and row["ready"] not in (3, 4, 5):
            raise PlanError(f"{what}: the ready programs are for 3, 4 and 5 axes")
        row["axes"] = row["axes"] or row["ready"]
        if row["axes"] and row["axes"] not in (3, 4, 5):
            raise PlanError(f"{what}: axes is 3, 4 or 5, or left out for a printer or a laser")
        if row["axes"]:
            try:
                row["material"] = cutheat.material_of(row["material"] or "aluminium")
            except ValueError as error:
                raise PlanError(f"{what}: {error}") from None
            _shapes(row, what)
            if row["coolant"] not in cutheat.FLUIDS:
                raise PlanError(f"{what}: no coolant {row['coolant']!r}: one of {', '.join(cutheat.FLUIDS)}")
        elif row["material"] and row["material"] not in cutheat.MATERIALS:
            raise PlanError(f"{what}: no material {row['material']!r}: one of {', '.join(cutheat.MATERIALS)}")
        if not row["file"] and not row["ready"] and not row["seconds"]:
            raise PlanError(f"{what} needs a file, or its seconds")
        try:
            row["measured"] = [float(v) for v in row["measured"]]
        except (TypeError, ValueError):
            raise PlanError(f"{what}: measured is a list of seconds") from None
        if any(not 0 < v < 1e7 for v in row["measured"]):
            raise PlanError(f"{what}: measured times must be above 0")
        if not isinstance(row["tools"], dict):
            raise PlanError(f"{what}: tools says for each tool how many parts it lasts")
        for tool, parts in list(row["tools"].items()):
            if tool not in tools:
                raise PlanError(f"{what}: there is no tool {tool!r} in the list of tools")
            _number(row["tools"], tool, f"{what}, tool {tool!r}", 1e-3, 1e9)
    programs = {row["name"]: row for row in plan["programs"]}

    plan["products"] = _rows(doc, "products", PRODUCT, "product")
    for row in plan["products"]:
        what = f"product {row['name']!r}"
        row["title"] = str(row["title"] or row["name"])
        for key, low, high, whole in (("pieces", 1, 1e7, True), ("lot", 0, 1e7, True), ("start_day", 0, 1000, False), ("due_day", 0, 1000, False)):
            _number(row, key, what, low, high, whole)
        _number(row, "again_days", what, 0, 1000)
        row["again"] = bool(row["again"])
        row["lot"] = min(row["lot"] or row["pieces"], row["pieces"])
        if not isinstance(row["route"], list) or not row["route"]:
            raise PlanError(f"{what} goes to no machine: it needs a route")
        steps = []
        for n, step in enumerate(row["route"]):
            at = f"{what}, step {n + 1}"
            step = _filled(step, STEP, at)
            if step["machine"] not in machines:
                raise PlanError(f"{at}: there is no machine {step['machine']!r}")
            if step["program"] and step["program"] not in programs:
                raise PlanError(f"{at}: there is no program {step['program']!r}")
            for key, high in (("setup", 1e7), ("load", 1e6)):
                if step[key] is None:
                    step[key] = machines[step["machine"]][key]
                _number(step, key, at, 0, high)
            _number(step, "seconds", at, 0, 1e7)
            _number(step, "scrap", at, 0, 0.95)
            if not step["program"] and not step["seconds"]:
                raise PlanError(f"{at} needs a program or its seconds")
            steps.append(step)
        row["route"] = steps
    if not plan["machines"]:
        raise PlanError("the hall has no machine yet")
    if not plan["products"]:
        raise PlanError("the hall makes nothing yet: add a product")
    lots = sum(math.ceil(p["pieces"] / p["lot"]) for p in plan["products"])
    works = sum(p["pieces"] / max(1, machines[s["machine"]]["hold"]) for p in plan["products"] for s in p["route"])
    if lots > 20000 or works > 400000:
        raise PlanError(f"{lots} lots and {works:.0f} loads of a machine are too many. Make the time shorter, or several parts one piece")

    for name, usual in (("carts", CARTS), ("cranes", CRANES)):
        plan[name] = _filled(doc.get(name) or {}, usual, name)
        for key, low, high, whole in (("count", 0, 1000, True), ("speed", 0.05, 100, False), ("handling", 0, 1e5, False)):
            _number(plan[name], key, name, low, high, whole)
    _spot(plan["cranes"], "at", "cranes", -1e4)
    if lifted := [m["title"] for m in plan["machines"] if m["crane"] and not plan["cranes"]["count"]]:
        raise PlanError(f"{', '.join(lifted)}: loaded with a crane, but the hall has none (cranes)")
    return plan


def places(machine: dict[str, Any]) -> list[list[float]]:
    """Where each machine of a row stands: its middle in metres, side by side."""
    return [[machine["at"][0] + n * (machine["size"][0] + machine["gap"]), machine["at"][1]] for n in range(machine["count"])]


def when(seconds: float) -> str:
    """"Tue 14:05 of week 2"."""
    day = int(seconds // DAY)
    minutes = int(seconds % DAY // 60)
    return f"{DAYS[day % 7].capitalize()} {minutes // 60}:{minutes % 60:02d}, week {day // 7 + 1}"
