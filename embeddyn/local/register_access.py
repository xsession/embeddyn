"""The fixed addresses that Cortex-M code reads and writes: which peripherals a firmware uses, and where.

The code found by ``memory_image.walk_thumb`` is followed function by function with the values that registers are known to
hold: constants from the code and from its literal pools, sums of them, and what comes together from two paths only when
both agree. A load or store whose address is known that way is an access. Addresses that come from memory or from a
caller stay unknown; an address in the peripheral area that is handed to a function is listed as ``passed``.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Sequence

from . import firmware as fw
from .memory_image import MemoryImage, walk_thumb

_MASK = 0xFFFFFFFF
_SIZES = {"b": 1, "h": 2, "d": 8}


def is_peripheral(address: int) -> bool:
    """The areas that ARM gives to peripherals: vendor (0x40000000), the core's own (0xE0000000); RP2040's SIO, Cortex-M0+ port."""
    return 0x40000000 <= address < 0x60000000 or 0xD0000000 <= address < 0xD0001000 or 0xE0000000 <= address < 0xE0100000 or 0x60000000 <= address < 0x60000200


def find_accesses(image: MemoryImage, seeds: Sequence[int], limit: int = 50000) -> dict[str, Any]:
    """``{accesses: [{at, function, address, kind, size, value}], functions, instructions}``; ``kind``: read, write, passed."""
    if fw.Cs is None:
        return {"accesses": [], "functions": 0, "instructions": 0}
    from capstone import CS_AC_READ, CS_AC_WRITE, arm

    listing, functions = walk_thumb(image, list(seeds), limit)
    engine = fw.Cs(fw.CS_ARCH_ARM, fw.CS_MODE_THUMB | fw.CS_MODE_MCLASS)
    engine.detail = True
    code: dict[int, Any] = {}
    for row in listing:
        ins = next(engine.disasm(bytes.fromhex(row["bytes"]), row["address"], 1), None)
        if ins is not None:
            code[row["address"]] = ins
    starts = set(functions)

    def next_places(ins: Any) -> tuple[int | None, bool]:
        """Where a branch of the same function goes, and whether the code goes on behind it."""
        name = ins.mnemonic.split(".")[0]
        if name in ("bl", "blx"):
            return None, True
        if name in ("cbz", "cbnz"):
            return ins.operands[1].imm & _MASK, True
        if ins.id == arm.ARM_INS_B:
            target = ins.operands[0].imm & _MASK
            return (None if target in starts else target), name != "b"
        ends = name in ("bx", "tbb", "tbh", "udf") or any(o.type == arm.ARM_OP_REG and o.reg == arm.ARM_REG_PC and o.access & CS_AC_WRITE for o in ins.operands)
        return None, not ends or ins.cc not in (arm.ARM_CC_AL, arm.ARM_CC_INVALID)

    def step(ins: Any, known: dict[int, int], report: Any = None) -> None:
        """Changes ``known`` (register: value) as the instruction does."""
        name, ops = ins.mnemonic.split(".")[0], ins.operands
        sure = ins.cc in (arm.ARM_CC_AL, arm.ARM_CC_INVALID)     # inside an IT block it may not happen

        def value(op: Any) -> int | None:
            if op.type == arm.ARM_OP_IMM:
                return op.imm & _MASK
            if op.type != arm.ARM_OP_REG:
                return None
            if op.reg == arm.ARM_REG_PC:
                return (ins.address + 4) & ~3
            got = known.get(op.reg)
            if got is not None and op.shift.type == arm.ARM_SFT_LSL:
                return got << op.shift.value & _MASK
            return got if op.shift.type == arm.ARM_SFT_INVALID else None

        result: tuple[int, int] | None = None
        memory = next((o for o in ops if o.type == arm.ARM_OP_MEM), None)
        moved: dict[int, int | None] = {}
        if memory is not None and name[:3] in ("ldr", "str", "vld", "vst"):
            base = (ins.address + 4) & ~3 if memory.mem.base == arm.ARM_REG_PC else known.get(memory.mem.base)
            index = known.get(memory.mem.index) if memory.mem.index else 0
            if index is not None and memory.mem.index and memory.shift.type == arm.ARM_SFT_LSL:
                index = index << memory.shift.value & _MASK
            post = ins.writeback and ops[-1] is not memory and ops[-1].type == arm.ARM_OP_IMM
            address = None if base is None or index is None else base + index + (0 if post else memory.mem.disp) & _MASK
            if ins.writeback and memory.mem.base:
                step_size = ops[-1].imm if post else memory.mem.disp
                moved[memory.mem.base] = None if base is None else base + step_size & _MASK
            loads = name[0] == "l" or name[:3] == "vld"
            letters = name[3:].replace("ex", "").lstrip("s") if name[0] != "v" else ""
            size = _SIZES.get(letters[:1], 4)
            if address is not None:
                if loads and memory.mem.base == arm.ARM_REG_PC and size == 4 and name[0] == "l" and (word := image.word(address)) is not None:
                    result = ops[0].reg, word                    # a constant beside the code
                elif report and memory.mem.base != arm.ARM_REG_PC:
                    report(ins, address, "read" if loads else "write", size, None if loads or name[0] == "v" else value(ops[0]))
        elif name in ("ldm", "stm") and ops[0].type == arm.ARM_OP_REG:
            base = known.get(ops[0].reg)
            if base is not None and report:
                for place, op in enumerate(ops[1:]):
                    report(ins, base + 4 * place & _MASK, "read" if name == "ldm" else "write", 4, None if name == "ldm" else known.get(op.reg))
            if ins.writeback:
                moved[ops[0].reg] = None if base is None else base + 4 * (len(ops) - 1) & _MASK
        elif ops and ops[0].type == arm.ARM_OP_REG and name in ("mov", "movs", "movw", "movt", "mvn", "mvns", "adr", "add", "adds", "addw", "sub", "subs", "subw", "lsl", "lsls",
                                                               "lsr", "lsrs", "orr", "orrs", "bic", "bics", "eor", "eors", "and", "ands"):
            target, given = ops[0].reg, [value(o) for o in ops[1:]]
            if name in ("mov", "movs", "movw") and len(given) == 1 and given[0] is not None:
                result = target, given[0]
            elif name in ("mvn", "mvns") and given[0] is not None:
                result = target, ~given[0] & _MASK
            elif name == "movt" and target in known:
                result = target, known[target] & 0xFFFF | (given[0] or 0) << 16
            elif name == "adr" and given[0] is not None:
                result = target, ((ins.address + 4) & ~3) + given[0] & _MASK
            else:
                if len(given) == 1:                              # adds r0, #4 is adds r0, r0, #4
                    given.insert(0, known.get(target))
                if len(given) == 2 and None not in given:
                    a, b = given
                    kind = name.rstrip("w") if name in ("addw", "subw") else name[:3]
                    number = {"add": a + b, "sub": a - b, "lsl": a << b if b < 32 else 0, "lsr": a >> b if b < 32 else 0, "orr": a | b, "bic": a & ~b, "eor": a ^ b, "and": a & b}[kind]
                    result = target, number & _MASK
        if name in ("bl", "blx"):
            if report:
                for register in (arm.ARM_REG_R0, arm.ARM_REG_R1, arm.ARM_REG_R2, arm.ARM_REG_R3):
                    if is_peripheral(known.get(register, 0)):
                        report(ins, known[register], "passed", 0, None)
            for register in (arm.ARM_REG_R0, arm.ARM_REG_R1, arm.ARM_REG_R2, arm.ARM_REG_R3, arm.ARM_REG_R12, arm.ARM_REG_LR):
                known.pop(register, None)
            return
        for register in ins.regs_access()[1]:
            known.pop(register, None)
        for register, number in moved.items():
            known.pop(register, None)
            if number is not None and sure:
                known[register] = number
        if result is not None and sure:
            known[result[0]] = result[1]

    accesses: list[dict[str, Any]] = []
    seen: set[tuple[int, int, str]] = set()
    for start in functions:
        # what is known at every place that is jumped to; two ways into it leave only what both say
        states: dict[int, dict[int, int]] = {start: {}}
        waiting, targets, steps = [start], {start}, 0
        while waiting and steps < 20000:
            at = waiting.pop()
            known = dict(states[at])
            while (ins := code.get(at)) is not None and steps < 20000:
                steps += 1
                step(ins, known)
                target, on = next_places(ins)
                following = at + ins.size
                places = [target] if target is not None else []
                if on and (target is not None or following in targets):
                    places.append(following)                     # behind a branch a new piece begins
                for place in places:
                    old = states.get(place)
                    both = dict(known) if old is None else {r: v for r, v in old.items() if known.get(r) == v}
                    if old is None or both != old:
                        states[place] = both
                        waiting.append(place)
                    targets.add(place)
                if not on or places and following in places:
                    break
                at = following

        def report(ins: Any, address: int, kind: str, size: int, value: int | None, function: int = start) -> None:
            if (ins.address, address, kind) not in seen:
                seen.add((ins.address, address, kind))
                accesses.append({"at": ins.address, "function": function, "address": address, "kind": kind, "size": size, "value": None if value is None else value & (1 << 8 * min(size or 4, 4)) - 1})
        done: set[int] = set()
        for place in states:
            at, known = place, dict(states[place])
            while (ins := code.get(at)) is not None and at not in done:
                done.add(at)
                step(ins, known, report)
                target, on = next_places(ins)
                at += ins.size
                if not on or at in states:
                    break
    return {"accesses": sorted(accesses, key=lambda a: a["at"]), "functions": len(functions), "instructions": len(code)}


def used_blocks(accesses: Sequence[dict[str, Any]]) -> dict[int, int]:
    """1 KiB blocks of the vendor's peripheral area that the code touches, with the number of places."""
    blocks: dict[int, int] = defaultdict(int)
    for one in accesses:
        if is_peripheral(one["address"]) and one["address"] < 0xE0000000:
            blocks[one["address"] & ~0x3FF] += 1
    return dict(blocks)
