"""Which chip a Cortex-M firmware is for, and what its code does with the peripherals, by name.

``inspect`` finds the fixed register accesses, proposes chips, and names every access with the map that was chosen: an SVD
file, or a chip of Renode's. Without a choice only the core's own registers get names; a proposal is never taken as the answer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import chip_maps, firmware as fw, memory_image as mi
from .register_access import find_accesses, is_peripheral

MOST_PLACES = 200


def inspect(path: str | Path, architecture: str | None = None, base_address: int | None = None, svd: str | Path | None = None,
            chip: str | None = None, marking: str = "") -> dict[str, Any]:
    """The report of one file; ``chip``: the ``path`` or name of a known chip. ValueError says why there is none."""
    path = Path(path)
    data = path.read_bytes()
    kind = fw.detect_format(data, path.suffix)
    if kind in ("TI COFF", "PE/COFF") or (architecture and not fw.is_cortex(architecture)):
        raise ValueError("register accesses are read from Cortex-M code only")
    if fw.Cs is None:
        raise ValueError("capstone is needed to read the code (install the studio extra)")
    base = None
    if kind == "Raw binary":
        base = base_address if base_address is not None else mi.best_base(data)[0]
        if base is None:
            raise ValueError("the load address of this raw file is not known: choose one first")
    if kind == "ELF" and fw.ELFFile is None:
        raise ValueError("pyelftools is needed to read ELF files")
    image = mi.load_image(data, kind, base or 0)
    seeds, stacks = _starts(data, kind, image)
    if not seeds:
        raise ValueError("no Cortex-M code found: no vector table, and no pointers to functions" + ("" if base is None else f" at 0x{base:08x}"))
    chosen = chip_maps.load_svd(svd) if svd else None
    known = chip_maps.known_chips()
    if chosen is None and chip:
        chosen = next((one for one in known if chip in (one.path, one.name)), None)
        if chosen is None:
            raise ValueError("this chip is not in Renode's list")
    found = find_accesses(image, seeds)
    used = [a for a in found["accesses"] if is_peripheral(a["address"])]
    first = image.blocks[0][0] if image.blocks else 0
    size = len(image.blocks[0][1]) if image.blocks else 0
    chips = chip_maps.candidates([a["address"] for a in used], stacks, first, size, marking=marking, data=data)
    return {"base_address": base, "functions": found["functions"], "instructions": found["instructions"], "stacks": stacks,
            "map": None if chosen is None else {"name": chosen.name, "source": chosen.source, "path": chosen.path},
            "chips": chips, "chips_known": len(known), "accesses": len(used), "peripherals": _table(used, chosen), "notes": _notes(used, chosen)}


def _starts(data: bytes, kind: str, image: mi.MemoryImage) -> tuple[list[int], list[int]]:
    """Where code begins, and the initial stacks."""
    tables = mi.find_vector_tables(image)
    seeds = [v["handler"] for table in tables for v in table["vectors"] if v["handler"]]
    if kind == "ELF":
        import io
        elf = fw.ELFFile(io.BytesIO(data))
        if elf["e_machine"] != "EM_ARM" or not elf.little_endian:
            raise ValueError("register accesses are read from Cortex-M code only")
        seeds += [int(s["st_value"]) for section in elf.iter_sections() if hasattr(section, "iter_symbols")
                  for s in section.iter_symbols() if s["st_info"]["type"] == "STT_FUNC" and int(s["st_value"]) & 1]
    seeds += mi.pointed_functions(image)
    return list(dict.fromkeys(seeds)), list(dict.fromkeys(table["stack"] for table in tables))


def _name(address: int, chosen: chip_maps.ChipMap | None) -> dict[str, str]:
    named = chosen.name_of(address) if chosen else chip_maps.core_name(address)
    return named or {"peripheral": "", "register": "", "text": f"0x{address:08x}", "description": ""}


def _table(used: list[dict[str, Any]], chosen: chip_maps.ChipMap | None) -> list[dict[str, Any]]:
    """One row per peripheral, or per 1 KiB block without a name; the registers inside with every place."""
    rows: dict[tuple[str, int], dict[str, Any]] = {}
    for one in used:
        named = _name(one["address"], chosen)
        owner = chosen.find(one["address"]) if chosen and one["address"] < 0xE0000000 else None
        base = owner.base if owner else one["address"] & ~0x3FF if not named["peripheral"] else 0
        row = rows.setdefault((named["peripheral"], base), {"name": named["peripheral"], "base": base or one["address"] & ~0xFFF, "kind": owner.kind if owner else "",
                                                            "read": 0, "write": 0, "passed": 0, "functions": set(), "registers": {}})
        row[one["kind"]] += 1
        row["functions"].add(one["function"])
        if one["kind"] == "passed":
            continue
        register = row["registers"].setdefault(one["address"], {"address": one["address"], "name": named["text"], "description": named["description"],
                                                                "read": 0, "write": 0, "places": []})
        register[one["kind"]] += 1
        if len(register["places"]) < MOST_PLACES:
            register["places"].append({"at": one["at"], "kind": one["kind"], "value": one["value"], "function": one["function"]})
    table = sorted(rows.values(), key=lambda row: row["base"])
    for row in table:
        row["functions"] = sorted(row["functions"])
        row["registers"] = sorted(row["registers"].values(), key=lambda r: r["address"])
    return table


def _notes(used: list[dict[str, Any]], chosen: chip_maps.ChipMap | None) -> dict[int, str]:
    """What stands beside an instruction in the listing."""
    notes: dict[int, list[str]] = {}
    for one in used:
        text = _name(one["address"], chosen)["text"]
        value = "" if one["value"] is None else f" = 0x{one['value']:x}"
        notes.setdefault(one["at"], []).append({"read": f"reads {text}", "write": f"writes {text}{value}", "passed": f"passes {text}"}[one["kind"]])
    return {at: ", ".join(parts[:4]) for at, parts in notes.items()}
