"""OrcaSlicer's profiles: every maker's printers, the ways to print on them (process) and the filaments.

A profile names the one it is made from (``inherits``) and says only what differs. :func:`pack` writes what was fetched into one file per
maker and an index; :func:`resolve` puts a profile together. The user's own ones are changes to one of these, kept in ``profiles`` of
the folder of prints."""
from __future__ import annotations

import functools
import gzip
import json
import re
from pathlib import Path
from typing import Any

from . import engine

LIBRARY = "OrcaFilamentLibrary"                            # the filaments of all makers
KINDS = ("machine", "process", "filament")
_OWN = ("type", "name", "inherits", "from", "setting_id", "instantiation", "include", "description", "filament_id", "renamed_from")


def pack(tree: Path, folder: Path) -> None:
    """One ``<maker>.json.gz`` for each maker, and ``index.json`` with the printers that can be chosen."""
    target, index = folder / "profiles", []
    target.mkdir(parents=True, exist_ok=True)
    for maker in sorted(p for p in tree.iterdir() if p.is_dir()):
        held: dict[str, dict[str, Any]] = {k: {} for k in KINDS}
        for kind in KINDS:
            for file in sorted((maker / kind).rglob("*.json")):
                try:
                    row = json.loads(file.read_text(encoding="utf-8-sig"))
                except ValueError as error:
                    print(f"left out {file.name}: {error}")
                    continue
                if isinstance(row, dict) and "name" in row and row.get("type", kind) == kind:
                    held[kind][row["name"]] = row
        with gzip.open(target / f"{maker.name}.json.gz", "wt", encoding="utf-8") as out:
            json.dump(held, out)
        for name, row in held["machine"].items():
            if str(row.get("instantiation", "true")) != "true":
                continue
            whole = _whole(held, {}, "machine", name)
            if not whole.get("printable_area"):
                continue
            index.append({"maker": maker.name, "name": name, "model": whole.get("printer_model") or name, "nozzle": _first(whole.get("nozzle_diameter"), "0.4"),
                          "size": [*bed(whole)["size"], _number(whole.get("printable_height"), 200)], "flavor": whole.get("gcode_flavor", "marlin")})
    (folder / "index.json").write_text(json.dumps(index), encoding="utf-8")


def _first(value: Any, other: str = "") -> str:
    return str(value[0] if isinstance(value, list) and value else other if isinstance(value, list) or value is None else value)


def _number(value: Any, other: float = 0.0) -> float:
    try:
        return float(_first(value))
    except ValueError:
        return other


def bed(machine: dict[str, Any]) -> dict[str, Any]:
    """{outline: [[x, y]], size: [w, d], low: [x, y]} of the plate, in mm."""
    area = machine.get("printable_area") or []
    points = [[float(v) for v in re.split(r"[x,]", p)[:2]] for p in (area if isinstance(area, list) else str(area).split(","))] or [[0, 0], [200, 0], [200, 200], [0, 200]]
    low, high = ([f(p[k] for p in points) for k in (0, 1)] for f in (min, max))
    return {"outline": points, "low": low, "size": [high[0] - low[0], high[1] - low[1]]}


def _whole(held: dict[str, Any], library: dict[str, Any], kind: str, name: str, depth: int = 0) -> dict[str, Any]:
    row = held.get(kind, {}).get(name) or library.get(kind, {}).get(name)
    if row is None:
        raise LookupError(f"there is no {kind} profile {name!r}")
    if depth > 20:
        raise ValueError(f"the {kind} profile {name!r} is made from itself")
    made = _whole(held, library, kind, row["inherits"], depth + 1) if row.get("inherits") else {}
    for more in row.get("include") or []:
        made.update({k: v for k, v in _whole(held, library, kind, more, depth + 1).items() if k not in _OWN})
    return {**made, **{k: v for k, v in row.items() if k != "include"}}


def _folder() -> Path:
    at = engine.source()
    if at is None:
        raise engine.NoEngine("OrcaSlicer's profiles are not here yet")
    return at


@functools.lru_cache(maxsize=12)
def _maker(folder: str, name: str) -> dict[str, Any]:
    file = Path(folder) / "profiles" / f"{name}.json.gz"
    if not re.fullmatch(r"[\w .+-]+", name) or not file.is_file():
        raise LookupError(f"there is no maker {name!r}")
    with gzip.open(file, "rt", encoding="utf-8") as held:
        return json.load(held)


def maker(name: str) -> dict[str, Any]:
    return _maker(str(_folder()), name)


@functools.lru_cache(maxsize=2)
def _index(folder: str) -> list[dict[str, Any]]:
    return json.loads((Path(folder) / "index.json").read_text(encoding="utf-8"))


def printers() -> list[dict[str, Any]]:
    return _index(str(_folder()))


@functools.lru_cache(maxsize=2)
def _options(folder: str) -> dict[str, Any]:
    return json.loads((Path(folder) / "options.json").read_text(encoding="utf-8"))


def options() -> dict[str, Any]:
    return _options(str(_folder()))


def resolve(maker_name: str, kind: str, name: str) -> dict[str, Any]:
    """A whole profile, all that it is made from put together."""
    whole = _whole(maker(maker_name), maker(LIBRARY) if kind == "filament" else {}, kind, name)
    whole.pop("inherits", None)
    return whole


def _condition(text: str, machine: dict[str, Any]) -> bool:
    """``compatible_printers_condition``, as far as its simple forms go: what is not understood does not rule a profile out."""
    def one(part: str) -> bool:
        part = part.strip().strip("()").strip()
        if m := re.fullmatch(r"(!?)\s*(\w+)\s*(=~|!~)\s*/(.*)/", part):
            found = re.search(m[4], _first(machine.get(m[2]))) is not None
            return (found if m[3] == "=~" else not found) != bool(m[1])
        if m := re.fullmatch(r"(\w+)(?:\[0\])?\s*(==|!=|>=|<=|>|<)\s*\"?([^\"]*)\"?", part):
            a, b = _first(machine.get(m[1])), m[3]
            try:
                left, right = float(a), float(b)
            except ValueError:
                return (a == b) if m[2] == "==" else (a != b) if m[2] == "!=" else True
            return {"==": left == right, "!=": left != right, ">=": left >= right, "<=": left <= right, ">": left > right, "<": left < right}[m[2]]
        return True
    return any(all(one(p) for p in re.split(r"\band\b|&&", either)) for either in re.split(r"\bor\b|\|\|", text))


def fits(whole: dict[str, Any], machine: dict[str, Any]) -> bool:
    named = [n for n in (whole.get("compatible_printers") or []) if n]
    if named:
        return machine["name"] in named
    rule = _first(whole.get("compatible_printers_condition"))
    return _condition(rule, machine) if rule else True


@functools.lru_cache(maxsize=24)
def _choices(folder: str, maker_name: str, printer: str) -> dict[str, Any]:
    machine = resolve(maker_name, "machine", printer)
    own, library = maker(maker_name), maker(LIBRARY)
    found: dict[str, Any] = {"process": [], "filament": []}
    for kind in ("process", "filament"):
        names = [(n, r) for held in ((own, library) if kind == "filament" and maker_name != LIBRARY else (own,)) for n, r in held[kind].items()]
        have: set[str] = set()
        for name, row in names:
            if str(row.get("instantiation", "true")) != "true" or name in have:
                continue
            whole = _whole(own, library, kind, name)
            if not fits(whole, machine):
                continue
            have.add(name)
            found[kind].append({"name": name, "height": _number(whole.get("layer_height"))} if kind == "process" else
                               {"name": name, "type": _first(whole.get("filament_type")), "maker": _first(whole.get("filament_vendor"))})
    # a filament that the maker tuned for this printer stands for the general one of the same name
    tuned = {f["name"].split(" @")[0] for f in found["filament"] if not f["name"].endswith("@System")}
    found["filament"] = [f for f in found["filament"] if not f["name"].endswith("@System") or f["name"].split(" @")[0] not in tuned]
    found["process"].sort(key=lambda p: (p["height"], p["name"]))
    found["filament"].sort(key=lambda f: (f["type"], f["name"].casefold()))
    first = _first(machine.get("default_print_profile"))
    wanted = [n for n in (machine.get("default_filament_profile") or []) if n]
    there = [f["name"] for f in found["filament"]]
    pla = next((n for n in there if n.startswith("Generic PLA") and "CF" not in n and "Silk" not in n), there[0] if there else "")
    found["first"] = {"process": first if any(p["name"] == first for p in found["process"]) else found["process"][0]["name"] if found["process"] else "",
                      "filament": next((n for n in wanted if n in there), pla)}
    return found


def choices(maker_name: str, printer: str) -> dict[str, Any]:
    """The processes and filaments for a printer, and with which to begin."""
    return _choices(str(_folder()), maker_name, printer)
