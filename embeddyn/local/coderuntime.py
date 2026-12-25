"""What an emulated firmware does over time, from the call tree and the moments that Renode noted
(mechatronics/peripherals/CodeHeat.cs): who called whom, tasks and interrupts on the clock, how regular a main loop is,
what it costs in cycles and stack, which code uses which variable. With or without an operating system.

Times are those of the emulated clock: every instruction takes 1/MIPS and sleep takes what it takes. Cycles are an
estimate from Arm's published instruction timings, without wait states."""
from __future__ import annotations

import subprocess
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from typing import Any, Sequence

from .codeheat import PAGE, CodeMap

FUNCTION, TASK, INTERRUPTS = 0, 1, 2
ROW = 32                                                         # bytes of memory without a name that are told as one


# ── the call tree ───────────────────────────────────────────────────────

def call_tree(core: dict[str, Any], code: CodeMap) -> dict[str, Any]:
    """The places of the call tree: ``[parent, kind, function, name, self, total, entered, longest, least apart, most
    apart, stack]``; function is an index into the map or -1, times are in ns, stack in bytes or None."""
    names = task_names(core, code)
    frames = code_frames(code)
    rows: list[list[Any]] = []
    for parent, kind, address, own, entered, longest, least, most, *_ in core["nodes"]:
        at, frame = -1, 0
        if kind == FUNCTION:
            found = code.function(address)
            at = -1 if found is None else found
            name = code.functions[at]["name"] if at >= 0 else f"0x{address:08x}"
            frame = frames.get(code.functions[at]["address"]) if at >= 0 else None
        elif kind == INTERRUPTS:
            name = "interrupts"
        else:
            name = names.get(address, f"task 0x{address:08x}") if address else ("before the first task" if core["task_variable"] and core["tasks"] else "main program")
        above = rows[parent][10] if parent >= 0 else 0
        rows.append([parent, kind, at, name, own, own, entered, longest, least, most, None if above is None or frame is None else above + frame])
    for at in range(len(rows) - 1, -1, -1):                      # a child always comes after its parent
        if rows[at][0] >= 0:
            rows[rows[at][0]][5] += rows[at][5]
    return {"nodes": rows, "tasks": bool(core["tasks"]), "deepest": _deepest(rows)}


def _deepest(rows: list[list[Any]]) -> list[dict[str, Any]]:
    """For every task and handler the chain of calls that took the most stack, of those that ran."""
    best: dict[int, tuple[int, int]] = {}
    unknown: set[int] = set()
    for at, row in enumerate(rows):
        top, above = at, row[0]
        while above >= 0 and rows[above][1] != INTERRUPTS:
            top, above = above, rows[above][0]
        if row[1] == INTERRUPTS:
            continue
        if row[10] is None:
            unknown.add(top)
        elif row[10] >= best.get(top, (-1, 0))[0]:
            best[top] = (row[10], at)
    out = []
    for top, (size, at) in best.items():
        chain = []
        while at >= 0 and at != top:
            chain.append(rows[at][3])
            at = rows[at][0]
        if rows[top][1] == FUNCTION:
            chain.append(rows[top][3])
        out.append({"name": rows[top][3], "interrupt": rows[top][1] == FUNCTION, "bytes": size, "chain": chain[::-1], "complete": top not in unknown})
    return sorted(out, key=lambda row: -row["bytes"])


def timing(core: dict[str, Any], code: CodeMap) -> list[dict[str, Any]]:
    """What comes again and again, and how regularly: main loops, interrupts, and the functions that they call."""
    rows = call_tree(core, code)["nodes"]
    now = core["now_us"] * 1000
    out: list[dict[str, Any]] = []
    main: dict[int, list[int]] = {}
    for loop in core["loops"]:                                   # of the loops that still go round the one with the most code in it
        node, head, end, count, _, most, _, last = loop
        if count > 1 and rows[node][7] == 0 and now - last < 5 * most + 1e6 and (node not in main or end - head > main[node][2] - main[node][1]):
            main[node] = loop
    for node, head, _, count, least, most, first, last in main.values():
        out.append({"kind": "loop", "name": f"loop in {rows[node][3]}", "function": rows[node][2], "in": _root(rows, node), "line": code.line(head)[1], "count": count,
                    "least": least, "mean": (last - first) / (count - 1), "most": most, "longest": 0, "instructions": 0})
    for at, row in enumerate(rows):
        if row[1] != FUNCTION or row[6] < 2:
            continue
        interrupt, by = rows[row[0]][1] == INTERRUPTS, rows[row[0]][3]
        first, last = core["nodes"][at][8:10]
        # what a function without a return calls again and again is the main loop too: loop() of an Arduino sketch
        loop = not interrupt and row[3] == "loop" and by == "main"
        out.append({"kind": "interrupt" if interrupt else "loop" if loop else "function", "name": "loop()" if loop else row[3], "function": row[2], "in": "" if interrupt else by, "line": 0,
                    "count": row[6], "least": row[8], "mean": (last - first) / (row[6] - 1), "most": row[9], "longest": row[7],
                    "instructions": 0 if core.get("unit") else row[5] / row[6]})
    order = {"loop": 0, "interrupt": 1, "function": 2}
    return sorted(out, key=lambda r: (order[r["kind"]], -r["count"] * (r["instructions"] or 1)))[:400]


def _root(rows: list[list[Any]], at: int) -> str:
    while rows[at][0] >= 0:
        at = rows[at][0]
    return rows[at][3]


def task_names(core: dict[str, Any], code: CodeMap) -> dict[int, str]:
    """The names of the tasks, read out of their control blocks where the debug information says."""
    out: dict[int, str] = {}
    place = _name_place(code) if core["tasks"] else None
    for address, dump in core["tasks"]:
        block, name = bytes.fromhex(dump), ""
        if place:
            offset, pointer = place
            if pointer:
                where = int.from_bytes(block[offset:offset + 4], "little")
                raw = next((data[where - base:where - base + 32] for base, data in code.contents() if base <= where < base + len(data)), b"")
            else:
                raw = block[offset:offset + 32]
            name = raw.split(b"\0")[0].decode("ascii", "replace")
        out[address] = name if name.isprintable() and name else f"task 0x{address:08x}"
    return out


# the type of a control block and its member with the name: FreeRTOS, ThreadX, Zephyr, uC/OS-III, uC/OS-II
_NAMES = {b"tskTaskControlBlock": b"pcTaskName", b"TX_THREAD_STRUCT": b"tx_thread_name", b"k_thread": b"name", b"os_tcb": (b"NamePtr", b"OSTCBTaskName")}


def _name_place(code: CodeMap) -> tuple[int, bool] | None:
    """(offset, whether it is a pointer) of the name in a control block."""
    def look() -> tuple[int, bool] | None:
        from elftools.elf.elffile import ELFFile
        for path in code.elfs:
            with open(path, "rb") as handle:
                elf = ELFFile(handle)
                if not elf.has_dwarf_info():
                    continue
                for unit in elf.get_dwarf_info().iter_CUs():
                    for die in unit.iter_DIEs():
                        if die.tag != "DW_TAG_structure_type" or "DW_AT_name" not in die.attributes or die.attributes["DW_AT_name"].value not in _NAMES:
                            continue
                        wanted = _NAMES[die.attributes["DW_AT_name"].value]
                        for member in die.iter_children():
                            name = member.attributes.get("DW_AT_name")
                            if name is None or name.value not in (wanted if isinstance(wanted, tuple) else (wanted,)):
                                continue
                            kind = member.get_DIE_from_attribute("DW_AT_type")
                            while kind.tag in ("DW_TAG_const_type", "DW_TAG_typedef", "DW_TAG_volatile_type"):
                                kind = kind.get_DIE_from_attribute("DW_AT_type")
                            return int(member.attributes["DW_AT_data_member_location"].value), kind.tag == "DW_TAG_pointer_type"
        return None
    return code.once("names", look)


def timeline(core: dict[str, Any], times: dict[str, Any], code: CodeMap) -> dict[str, Any]:
    """The moments with the places of the tree they belong to; -1 is sleep."""
    tree = call_tree(core, code)
    known = len(tree["nodes"])                                   # the moments may be some ticks newer than the tree
    return {**tree, "start_ns": core["start_us"] * 1000, "now_ns": times["now_ns"], "moments_lost": times["moments_lost"], "changes_lost": times["changes_lost"],
            "moments": [row for row in times["moments"] if row[1] < known], "changes": [row for row in times["changes"] if row[1] < known]}


# ── stack ───────────────────────────────────────────────────────────────

def code_frames(code: CodeMap) -> dict[int, int]:
    """Bytes of stack that a function takes, by its address: from the call frame information that debuggers use."""
    def look() -> dict[int, int]:
        from elftools.dwarf.callframe import FDE
        from elftools.elf.elffile import ELFFile
        out: dict[int, int] = {}
        for path in code.elfs:
            with open(path, "rb") as handle:
                elf = ELFFile(handle)
                if not elf.has_dwarf_info():
                    continue
                dwarf = elf.get_dwarf_info()
                entries = dwarf.CFI_entries() if dwarf.has_CFI() else dwarf.EH_CFI_entries() if dwarf.has_EH_CFI() else []
                for entry in entries:
                    if isinstance(entry, FDE):
                        offsets = [row["cfa"].offset for row in entry.get_decoded().table if row["cfa"].offset is not None]
                        out[entry["initial_location"] & ~1 if elf["e_machine"] == "EM_ARM" else entry["initial_location"]] = max(offsets, default=0)
        return out
    return code.once("frames", look)


# ── cycles ──────────────────────────────────────────────────────────────

# Core: (refill of the pipeline after a branch: least, most), (a load: least, most), (entry of an interrupt), (its return), remark
_CORES = {
    "m0": ((2, 2), (2, 2), (16, 16), (16, 16), ""), "m0+": ((1, 1), (2, 2), (15, 15), (15, 15), ""),
    "m3": ((1, 3), (1, 2), (12, 12), (10, 12), ""), "m4": ((1, 3), (1, 2), (12, 12), (10, 12), ""),
    "m33": ((1, 3), (1, 2), (12, 12), (10, 12), "taken as a Cortex-M4"),
    "m7": ((0, 3), (1, 2), (12, 12), (10, 12), "taken as a Cortex-M4 that can start two instructions at once"),
}


def core_kind(model: str) -> str | None:
    """The core whose timings are used for a Renode model name such as ``cortex-m4f``."""
    name = model.lower().removeprefix("cortex-").replace("plus", "+")
    name = name[:-1] if name.endswith("f") else name
    return name if name in _CORES else None


def instruction_cycles(kind: str, raw: bytes) -> tuple[int, int, bool]:
    """(least, most, whether it is a branch that may not be taken: then without the refill) of one Thumb instruction."""
    refill, load, small = _CORES[kind][0], _CORES[kind][1], kind in ("m0", "m0+")
    one = int.from_bytes(raw[:2], "little")
    jump = (1 + refill[0], 1 + refill[1], False)
    store = (2, 2, False) if small else (1, 2, False)
    several = lambda n, pc: (1 + n + (refill[0] + (1 if small else 0) if pc else 0), 1 + n + (refill[1] + (1 if small else 0) if pc else 0), False)      # noqa: E731
    if len(raw) == 2:
        top = one >> 12
        if one >> 10 == 0b010001:
            to_pc = (one >> 8) & 3 == 3 or ((one >> 8) & 3 != 1 and (one >> 7 & 1) << 3 | one & 7 == 15)
            return jump if to_pc else (1, 1, False)
        if one >> 11 == 0b01001:
            return (*load, False)
        if top in (5, 6, 7, 8, 9):
            is_load = (one >> 9 & 7) >= 3 if top == 5 else bool(one >> 11 & 1)
            return (*load, False) if is_load else store
        if top == 11:
            if one & 0xFE00 == 0xB400:
                return several(bin(one & 0x1FF).count("1"), False)
            if one & 0xFE00 == 0xBC00:
                return several(bin(one & 0x1FF).count("1"), bool(one & 0x100))
            if one & 0xF500 == 0xB100:
                return 1, 1, True                                # CBZ, CBNZ
            if one & 0xFF00 == 0xBF00 and one & 0xF:
                return (0 if not small else 1), 1, False         # IT is often folded into the instruction before it
            return 1, 1, False
        if top == 12:
            return several(bin(one & 0xFF).count("1"), False)
        if top == 13:
            return jump if one >> 8 & 15 >= 14 else (1, 1, True)
        if top == 14:
            return jump
        return 1, 1, False
    two = int.from_bytes(raw[2:4], "little")
    if one & 0xF800 == 0xF000 and two & 0x8000:
        if two & 0x5000 == 0 and one & 0x0380 != 0x0380:
            return 1, 1, True                                    # B<cond>.W
        if two & 0x5000 == 0:                                    # MRS, MSR, barriers
            return (4, 4, False) if kind == "m0" else (3, 3, False) if kind == "m0+" else (1, 4, False)
        return (jump[0] + small, jump[1] + small, False)         # BL, B.W
    if one & 0xFE40 == 0xE800:
        return several(bin(two & 0xFFFF).count("1"), bool(one & 0x10 and two & 0x8000))
    if one & 0xFFF0 == 0xE8D0 and two & 0xFFE0 == 0xF000:
        return 2 + refill[0], 2 + refill[1], False               # TBB, TBH
    if one & 0xFE40 == 0xE840:
        return 2, 3, False                                       # LDRD, STRD, exclusive ones
    if one & 0xEC00 == 0xEC00 and two & 0x0E00 == 0x0A00:
        return _float_cycles(one, two)
    if one & 0xFE00 == 0xF800:
        if one & 0x10:
            pc = two >> 12 == 15 and one & 0x60 == 0x40
            return (load[0] + refill[0], load[1] + refill[1], False) if pc else (*load, False)
        return store
    if one & 0xFF80 == 0xFB80:                                   # long multiplication, division
        if one & 0xFFD0 == 0xFB90 and two & 0xF0 == 0xF0:
            return 2, 12, False
        return (3, 7, False) if kind == "m3" else (1, 1, False)
    if one & 0xFF80 == 0xFB00 and two >> 12 != 15:
        return (2, 2, False) if kind == "m3" else (1, 1, False)
    return 1, 1, False


def _float_cycles(one: int, two: int) -> tuple[int, int, bool]:
    if one & 0xFE00 == 0xEC00:                                   # loads, stores and moves of two registers
        if one & 0xFFE0 == 0xEC40:
            return 2, 2, False
        single = one & 0x0120 == 0x0100
        return (2, 2, False) if single else (1 + (two & 0xFF),) * 2 + (False,)
    if two & 0x10:
        return 1, 1, False                                       # moves between the two register files
    what = one >> 4 & 0b1011
    if what == 0b1000 or (what == 0b1011 and one & 15 == 1 and two & 0xC0 == 0xC0):
        return 14, 14, False                                     # division, square root
    if what in (0b0000, 0b0001, 0b1001, 0b1010):
        return 3, 3, False                                       # multiply and add
    return 1, 1, False


def cycles(core: dict[str, Any], code: CodeMap, extra: Sequence[dict[str, Any]] = ()) -> dict[str, Any] | None:
    """The least and the most cycles per function; None for a core without published timings here. Renode's AVR core
    counts the cycles itself: there both are the same. ``extra`` is the code without a name, as picture() tells it."""
    pages = {row["address"]: len(code.functions) + n for n, row in enumerate(extra)}

    def owner(address: int) -> int | None:
        at = code.function(address)
        return pages.get(address - address % PAGE) if at is None else at
    if core.get("cycles"):
        out: dict[int, list[float]] = defaultdict(lambda: [0, 0])
        for address, _, _, spent in core["blocks"]:
            at = owner(address)
            if at is not None:
                out[at][0] += spent
                out[at][1] += spent
        return {"core": core["model"], "remark": "counted by the emulated core", "exact": True, "functions": [[at, *row] for at, row in out.items()], "interrupts": [0, 0]}
    kind = core_kind(core["model"]) if core["architecture"].lower() == "arm-m" else None
    if kind is None or core.get("unit"):
        return None
    refill, _, entry, back, remark = _CORES[kind]
    after: dict[int, set[int]] = defaultdict(set)                # block -> where the code goes on without a jump
    blocks = []
    for address, size, count, *_ in core["blocks"]:
        places, known = code.instructions(address, size)
        if known:
            after[address].add(places[-1][0] + places[-1][1])
            blocks.append((address, places, count))
    taken: dict[int, int] = defaultdict(int)
    for before, to, count in core["edges"]:
        if to not in after[before]:
            taken[before] += count
    out = defaultdict(lambda: [0, 0])
    scale = 0.5 if kind == "m7" else 1
    for address, places, count in blocks:
        for place, length in places:
            at = owner(place)
            raw = code.bytes_at(place, length)
            if at is None or raw is None:
                continue
            least, most, may = instruction_cycles(kind, raw)
            out[at][0] += least * count * scale
            out[at][1] += most * count
            if may and place == places[-1][0]:
                times = min(count, taken[address])
                taken[address] -= times
                out[at][0] += times * refill[0]
                out[at][1] += times * refill[1]
    interrupts = sum(count for _, count in core["interrupts"])
    return {"core": f"Cortex-{kind.upper()}", "remark": remark, "exact": False, "functions": [[at, *row] for at, row in out.items()],
            "interrupts": [interrupts * (entry[0] + back[0]), interrupts * (entry[1] + back[1])]}


# ── memory ──────────────────────────────────────────────────────────────

def memory(core: dict[str, Any], code: CodeMap) -> dict[str, Any]:
    """Variables, registers of peripherals and other memory with who read and wrote them how often."""
    objects = code_objects(code)
    starts = [row[0] for row in objects]
    devices = dict(core["devices"])
    found: dict[tuple[str, int], dict[str, Any]] = {}
    for address, function, reads, writes in core["memory"]:
        at = bisect_right(starts, address + 3) - 1
        inside = code.function(address)
        if address in devices:
            key, about = ("register", address), {"name": f"{devices[address].removeprefix('sysbus.')} 0x{address:08x}".strip(), "size": 4}
        elif at >= 0 and address < starts[at] + objects[at][1]:
            key, about = ("variable" if objects[at][3] else "constant", starts[at]), {"name": objects[at][2], "size": objects[at][1]}
        elif inside is not None:
            f = code.functions[inside]
            key, about = ("constant", f["address"]), {"name": f"constants of {f['name']}", "size": f["size"]}
        elif any(base <= address < base + len(data) for base, data in code.contents()):
            row = address - address % ROW
            key, about = ("constant", row), {"name": f"0x{row:08x}", "size": ROW}
        else:                                                    # the stack, the heap
            row = address - address % ROW
            key, about = ("other", row), {"name": f"0x{row:08x}", "size": ROW}
        entry = found.setdefault(key, {"kind": key[0], "address": key[1], **about, "reads": 0, "writes": 0, "words": defaultdict(lambda: [0, 0]), "by": defaultdict(lambda: [0, 0])})
        by = code.function(function)
        for where in (entry["words"][max(0, address - key[1])], entry["by"][-1 if by is None else by]):
            where[0] += reads
            where[1] += writes
        entry["reads"] += reads
        entry["writes"] += writes
    rows = [{**e, "words": [[k, *v] for k, v in sorted(e["words"].items())], "by": sorted(([k, *v] for k, v in e["by"].items()), key=lambda r: -r[1] - r[2])} for e in found.values()]
    return {"state": core["memory_state"], "rows": sorted(rows, key=lambda r: -r["reads"] - r["writes"])}


def code_objects(code: CodeMap) -> list[tuple[int, int, str, bool]]:
    """(address, size, name, whether it can be written) of the variables."""
    def look() -> list[tuple[int, int, str, bool]]:
        from elftools.elf.elffile import ELFFile
        out = {}
        for path in code.elfs:
            with open(path, "rb") as handle:
                elf = ELFFile(handle)
                for section in elf.iter_sections():
                    if not hasattr(section, "iter_symbols"):
                        continue
                    for symbol in section.iter_symbols():
                        if symbol["st_info"]["type"] == "STT_OBJECT" and symbol["st_size"] and isinstance(symbol["st_shndx"], int):
                            writable = bool(int(elf.get_section(symbol["st_shndx"])["sh_flags"]) & 1)
                            out[int(symbol["st_value"])] = (int(symbol["st_value"]), int(symbol["st_size"]), symbol.name, writable)
        return sorted(out.values())
    return code.once("objects", look)


# ── the history of the sources ──────────────────────────────────────────

def changes(code: CodeMap) -> dict[str, int]:
    """How many commits of the last year touched each file of the map, for sources that are in git."""
    def look() -> dict[str, int]:
        shown: dict[Path, str] = {}
        for f in code.functions:
            place = code.source(f["source"]) if f["source"] else None
            if place:
                shown[place.resolve()] = f["file"]
        out: dict[str, int] = {}
        folders: dict[Path, Path | None] = {}
        for folder in {place.parent for place in shown}:
            top = _git(folder, "rev-parse", "--show-toplevel")
            folders[folder] = Path(top.strip()).resolve() if top else None
        for top in {top for top in folders.values() if top}:
            names = [str(place.relative_to(top)) for place in shown if folders[place.parent] == top]
            if len(names) > 2000:
                continue
            log = _git(top, "log", "--since=1 year ago", "--no-merges", "--format=", "--name-only", "-z", "--", *(f":(literal){n}" for n in names))
            if log is None:
                continue
            counted: dict[str, int] = defaultdict(int)
            for name in log.replace("\n", "\0").split("\0"):
                counted[name] += 1
            for name in names:
                out[shown[top / name]] = counted[name]
        return out
    return code.once("changes", look)


def _git(folder: Path, *words: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(folder), *words], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


# ── files for other tools ───────────────────────────────────────────────

EXPORTS = {"folded": "folded", "callgrind": "callgrind", "lcov": "info", "csv": "csv", "trace": "trace.json"}


def export(what: str, core: dict[str, Any], times: dict[str, Any] | None, code: CodeMap) -> str:
    """Stacks for flame graph tools, callgrind for KCachegrind, LCOV for coverage tools, a table, or a Chrome trace for Perfetto."""
    if what == "trace":
        if times is None:
            raise LookupError("no moments have been recorded")
        return _trace(timeline(core, times, code))
    if what not in EXPORTS:
        raise LookupError(f"no such file: {what}")
    return {"folded": _folded, "callgrind": _callgrind, "lcov": _lcov, "csv": _csv}[what](core, code)


def _folded(core: dict[str, Any], code: CodeMap) -> str:
    rows, paths, out = call_tree(core, code)["nodes"], [], []
    for row in rows:
        paths.append((paths[row[0]] + ";" if row[0] >= 0 else "") + row[3].replace(";", ":"))
        if row[4]:
            out.append(f"{paths[-1]} {row[4]}")
    return "\n".join(out) + "\n"


def _lines(core: dict[str, Any], code: CodeMap) -> dict[tuple[int | None, str, int], int]:
    """Instructions by (function, file, line)."""
    heat: dict[tuple[int | None, str, int], int] = defaultdict(int)
    for address, size, count, *_ in core["blocks"]:
        places, known = code.instructions(address, size)
        for place, _ in places:
            heat[(code.function(place), *code.line(place))] += count if known else count * size
    return heat


def _callgrind(core: dict[str, Any], code: CodeMap) -> str:
    rows = call_tree(core, code)["nodes"]
    file = lambda f: str(code.source(f["source"]) or f["source"] or "???")      # noqa: E731
    own: dict[int, list[tuple[str, int, int]]] = defaultdict(list)
    for (at, name, line), count in _lines(core, code).items():
        if at is not None:
            own[at].append((str(code.source(name) or name or "???"), line, count))
    calls: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])
    for parent, _, at, _, _, total, entered, *_ in rows:
        if at >= 0 and parent >= 0 and rows[parent][2] >= 0:
            pair = calls[rows[parent][2], at]
            pair[0] += entered
            pair[1] += total
    out = ["# callgrind format", "version: 1", "creator: embeddyn", "positions: line", "events: Instructions", f"summary: {core['instructions']}", ""]
    for at, f in enumerate(code.functions):
        if at not in own:
            continue
        out += [f"fl={file(f)}", f"fn={f['name']}"]
        for name, line, count in sorted(own[at]):
            out += [f"fi={name}"] * (name != file(f)) + [f"{line} {count}"] + [f"fe={file(f)}"] * (name != file(f))
        for (by, to), (entered, total) in calls.items():
            if by == at:
                callee = code.functions[to]
                out += [f"cfi={file(callee)}", f"cfn={callee['name']}", f"calls={entered} {callee['line']}", f"{f['line']} {total}"]
        out.append("")
    return "\n".join(out)


def _lcov(core: dict[str, Any], code: CodeMap) -> str:
    """How often the lines ran: for a line of several blocks the count of the busiest."""
    hits: dict[str, dict[int, int]] = defaultdict(dict)
    for _, name, line in code._lines:
        if name and line:
            hits[name].setdefault(line, 0)
    runs: dict[int, int] = defaultdict(int)
    for address, size, count, *_ in core["blocks"]:
        for place, _ in code.instructions(address, size)[0]:
            runs[place] += count
    for place, count in runs.items():
        name, line = code.line(place)
        if name and line:
            hits[name][line] = max(hits[name].get(line, 0), count)
    out = []
    for name in sorted(hits):
        own = [f for f in code.functions if f["source"] == name]
        out += ["TN:", f"SF:{code.source(name) or name}"]
        out += [f"FN:{f['line']},{f['name']}" for f in own] + [f"FNDA:{runs.get(f['address'], 0)},{f['name']}" for f in own]
        out += [f"FNF:{len(own)}", f"FNH:{sum(1 for f in own if runs.get(f['address']))}"]
        out += [f"DA:{line},{count}" for line, count in sorted(hits[name].items())]
        out += [f"LF:{len(hits[name])}", f"LH:{sum(1 for n in hits[name].values() if n)}", "end_of_record"]
    return "\n".join(out) + "\n"


def _csv(core: dict[str, Any], code: CodeMap) -> str:
    import csv
    import io

    from .codeheat import picture
    heat = {row[0]: row[1:] for row in picture(core, code)["heat"]}
    estimate = cycles(core, code)
    cost = {row[0]: row[1:] for row in estimate["functions"]} if estimate else {}
    frames, commits = code_frames(code), changes(code)
    text = io.StringIO()
    out = csv.writer(text, lineterminator="\n")
    out.writerow(["file", "function", "line", "bytes", "instructions", "entered", "bytes_run", "cycles_least", "cycles_most", "stack_bytes", "commits_last_year"])
    for at, f in enumerate(code.functions):
        out.writerow([f["file"], f["name"], f["line"], f["size"], *heat.get(at, [0, 0, 0]), *(round(x) for x in cost.get(at, [0, 0] if estimate else [])),
                      *([] if estimate else ["", ""]), frames.get(f["address"], ""), commits.get(f["file"], "")])
    return text.getvalue()


def _trace(told: dict[str, Any]) -> str:
    """Chrome's trace format, which Perfetto and speedscope open: one track per task and one for the interrupts."""
    import json
    rows, events = told["nodes"], []
    roots = [at for at, row in enumerate(rows) if row[0] < 0]
    for at in roots:
        events.append({"ph": "M", "name": "thread_name", "pid": 1, "tid": at + 1, "args": {"name": rows[at][3]}})

    def chain(at: int) -> list[int]:
        out = []
        while at >= 0:
            out.append(at)
            at = rows[at][0]
        return out[::-1]
    opened: dict[int, list[int]] = {}
    for time, at in told["moments"]:
        if at < 0:
            continue
        path = chain(at)
        root, path = path[0], path[1:]
        stack = opened.setdefault(root, [])
        for other in ([r for r in opened if r != root and rows[r][1] == INTERRUPTS] if rows[root][1] != INTERRUPTS else []):
            for gone in reversed(opened[other]):                 # the handlers have returned
                events.append({"ph": "E", "name": rows[gone][3], "pid": 1, "tid": other + 1, "ts": time / 1000})
            opened[other] = []
        same = 0
        while same < min(len(stack), len(path)) and stack[same] == path[same]:
            same += 1
        for gone in reversed(stack[same:]):
            events.append({"ph": "E", "name": rows[gone][3], "pid": 1, "tid": root + 1, "ts": time / 1000})
        for new in path[same:]:
            events.append({"ph": "B", "name": rows[new][3], "pid": 1, "tid": root + 1, "ts": time / 1000})
        opened[root] = path
    for root, stack in opened.items():
        for gone in reversed(stack):
            events.append({"ph": "E", "name": rows[gone][3], "pid": 1, "tid": root + 1, "ts": told["now_ns"] / 1000})
    return json.dumps({"displayTimeUnit": "ns", "traceEvents": events})
