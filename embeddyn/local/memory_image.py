"""One memory image for every firmware format, and what can be read from it without symbols.

``load_image`` turns ELF, TI COFF, Intel HEX, Motorola S-record, UF2 and raw files into the same list of
``(address, bytes)`` blocks. On that work the block map (erased, zero, text, code or data, packed), the Cortex-M
vector table and the code walk, which follows branches from the vectors instead of reading everything as code.
"""

from __future__ import annotations

import io
import math
import struct
from bisect import bisect_right
from collections import Counter
from typing import Any

from . import firmware as fw

# where the flash of common microcontrollers starts: tried for a raw file, which has no addresses of its own
FLASH_BASES = (0x0, 0x08000000, 0x00400000, 0x10000000, 0x10000100, 0x60000000, 0x01000000, 0x20000000, 0x1FFF0000)
CORTEX_VECTORS = ("Initial SP", "Reset", "NMI", "HardFault", "MemManage", "BusFault", "UsageFault", "SecureFault",
                  "", "", "", "SVCall", "DebugMonitor", "", "PendSV", "SysTick")


class MemoryImage:
    """Sorted blocks without gaps or overlaps inside a block; where two records overlap, the later one wins."""

    def __init__(self, parts: list[tuple[int, bytes]]):
        blocks: list[list[Any]] = []
        for address, data in sorted((p for p in parts if p[1]), key=lambda p: p[0]):
            if blocks and address <= blocks[-1][0] + len(blocks[-1][1]):
                at = address - blocks[-1][0]
                blocks[-1][1][at:at + len(data)] = data
            else:
                blocks.append([address, bytearray(data)])
        self.blocks = [(address, bytes(data)) for address, data in blocks]
        self._starts = [address for address, _ in self.blocks]

    @property
    def size(self) -> int:
        return sum(len(data) for _, data in self.blocks)

    def read(self, address: int, length: int) -> bytes:
        """The bytes at an address; shorter than asked for, or empty, where the image ends."""
        index = bisect_right(self._starts, address) - 1
        if index < 0:
            return b""
        start, data = self.blocks[index]
        return data[address - start:address - start + length]

    def word(self, address: int) -> int | None:
        raw = self.read(address, 4)
        return struct.unpack("<I", raw)[0] if len(raw) == 4 else None


def load_image(data: bytes, kind: str, base: int = 0) -> MemoryImage:
    if kind == "Intel HEX":
        return MemoryImage(_intel_hex(data))
    if kind == "Motorola S-record":
        return MemoryImage(_srec(data))
    if kind == "UF2":
        return MemoryImage(_uf2(data))
    if kind == "ELF" and fw.ELFFile is not None:
        elf = fw.ELFFile(io.BytesIO(data))
        return MemoryImage([(int(s["p_paddr"]), s.data()) for s in elf.iter_segments() if s["p_type"] == "PT_LOAD" and s["p_filesz"]])
    if kind == "TI COFF":
        sections = fw.analyze_ti_coff(data)["sections"]
        return MemoryImage([(s["load_address"], data[s["offset"]:s["offset"] + s["size"]]) for s in sections if s["offset"] and s["size"]])
    return MemoryImage([(base, data)])


def _intel_hex(data: bytes) -> list[tuple[int, bytes]]:
    upper, parts = 0, []
    for line in data.decode("ascii", errors="replace").splitlines():
        try:
            record = bytes.fromhex(line.strip().removeprefix(":"))
        except ValueError:
            continue
        if len(record) < 5 or len(record) != record[0] + 5 or sum(record) & 0xFF:
            continue
        payload = record[4:-1]
        if record[3] == 0:
            parts.append((upper + int.from_bytes(record[1:3], "big"), payload))
        elif record[3] in (2, 4) and len(payload) == 2:
            upper = int.from_bytes(payload, "big") << (4 if record[3] == 2 else 16)
    return parts


def _srec(data: bytes) -> list[tuple[int, bytes]]:
    parts = []
    for line in data.decode("ascii", errors="replace").splitlines():
        line = line.strip()
        width = {"S1": 2, "S2": 3, "S3": 4}.get(line[:2])
        try:
            record = bytes.fromhex(line[2:]) if width else b""
        except ValueError:
            continue
        if width and len(record) == record[0] + 1 and sum(record) & 0xFF == 0xFF:
            parts.append((int.from_bytes(record[1:1 + width], "big"), record[1 + width:-1]))
    return parts


def _uf2(data: bytes) -> list[tuple[int, bytes]]:
    parts = []
    for at in range(0, len(data) - 511, 512):
        magic0, magic1, flags, target, size = struct.unpack_from("<IIIII", data, at)
        if magic0 == fw.UF2_MAGIC_START0 and magic1 == fw.UF2_MAGIC_START1 and size <= fw.UF2_MAX_PAYLOAD and not flags & 1:
            parts.append((target, data[at + 32:at + 32 + size]))         # flag 1: a block that is not for the main flash
    return parts


# ── block map ───────────────────────────────────────────────────────────

def classify(chunk: bytes) -> str:
    counts = Counter(chunk)
    size = len(chunk)
    if counts[0xFF] == size:
        return "erased"
    if counts[0] == size:
        return "zero"
    entropy = -sum(n / size * math.log2(n / size) for n in counts.values())
    # what random bytes reach at this size (256: 7.17, 512: 7.59, then 8 - 184/size), less a margin; code stays below 6.9
    if size >= 256 and entropy > (7.17 if size < 512 else 7.59 if size < 1024 else 8 - 184 / size) - 0.12:
        return "packed"
    printable = sum(n for byte, n in counts.items() if 32 <= byte < 127 or byte in (0, 9, 10, 13))
    if printable > 0.9 * size and counts[0] < 0.5 * size:
        return "text"
    return "sparse" if counts[0] + counts[0xFF] > 0.75 * size else "code/data"


def block_map(image: MemoryImage, cells: int = 256) -> dict[str, Any]:
    """Every block cut into equal pieces with their kind, and the runs of pieces of one kind."""
    step = 256
    while image.size > step * cells:
        step *= 2
    regions = []
    for start, data in image.blocks:
        runs: list[dict[str, Any]] = []
        for at in range(0, len(data), step):
            chunk = data[at:at + step]
            kind = classify(chunk)
            if runs and runs[-1]["kind"] == kind:
                runs[-1]["size"] += len(chunk)
            else:
                runs.append({"address": start + at, "size": len(chunk), "kind": kind})
        regions.append({"address": start, "size": len(data), "runs": runs})
    totals: Counter[str] = Counter()
    for region in regions:
        for run in region["runs"]:
            totals[run["kind"]] += run["size"]
    return {"cell": step, "regions": regions, "totals": dict(totals)}


# ── Cortex-M ────────────────────────────────────────────────────────────

def vector_table(image: MemoryImage, address: int) -> dict[str, Any] | None:
    """The Cortex-M table at an address, or None when what stands there cannot be one."""
    stack, reset = image.word(address), image.word(address + 4)
    if stack is None or reset is None or stack & 3 or not 0x10000000 <= stack <= 0x60000000 or not reset & 1:
        return None
    if not image.read(reset & ~1, 2):
        return None
    vectors = []
    for index in range(1, 256):
        value = image.word(address + 4 * index)
        inside = value is not None and value & 1 and image.read(value & ~1, 2)
        if not inside and value not in (0, 0xFFFFFFFF):
            break                                                   # neither a handler nor an empty entry: the table ends
        if index == 16 and not any(v["handler"] for v in vectors[1:]):
            break
        name = CORTEX_VECTORS[index] if index < 16 else f"IRQ{index - 16}"
        vectors.append({"index": index, "name": name or f"reserved {index}", "handler": value if inside else None})
    while vectors and vectors[-1]["handler"] is None:
        vectors.pop()
    handlers = {v["handler"] for v in vectors if v["handler"]}
    if len(vectors) < 3 or (len(handlers) < 2 and vectors[2]["handler"] is None):
        return None                                                 # NMI and HardFault have a handler in every real table
    return {"address": address, "stack": stack, "reset": reset, "vectors": vectors}


def find_vector_tables(image: MemoryImage) -> list[dict[str, Any]]:
    """Tables at block starts and at 256-byte steps: a bootloader and its application each have one."""
    found = []
    for start, data in image.blocks:
        for address in [start, *range((start + 256) & ~255, start + len(data) - 63, 256)]:
            if table := vector_table(image, address):
                found.append(table)
                if len(found) >= 8:
                    return found
    return found


def guess_base(data: bytes) -> int | None:
    """Load address of a raw Cortex-M file: the one at which its vectors point into the file."""
    if len(data) < 64:
        return None
    stack, *vectors = struct.unpack_from("<16I", data)
    handlers = [v & ~1 for v in vectors if v & 1 and v != 0xFFFFFFFF]
    if stack & 3 or not 0x10000000 <= stack <= 0x60000000 or not vectors[0] & 1 or not handlers:
        return None
    near = handlers[0] & ~0xFFF
    candidates = [*FLASH_BASES, *(near - step for step in range(0, min(len(data), 0x200000), 0x1000) if near >= step)]
    for base in candidates:                                         # the known flash starts first, then what the reset vector allows
        if all(base + 64 <= h < base + len(data) for h in handlers):
            return base
    return None


def best_base(data: bytes) -> tuple[int | None, str, list[dict[str, Any]]]:
    """The base to work with, what it comes from (``vectors``, ``evidence``, ``unknown``), and every candidate.

    A base that only a few pointers speak for is listed, but not used."""
    try:
        from .base_address import candidates
    except ImportError:                                             # without numpy the vectors alone decide
        guess = guess_base(data)
        return guess, "unknown" if guess is None else "vectors", []
    found = candidates(data)
    if found and (found[0]["vectors"] or found[0]["sure"]):
        return found[0]["base"], "vectors" if found[0]["vectors"] else "evidence", found
    guess = guess_base(data)
    return guess, "unknown" if guess is None else "vectors", found


def decodes(code: bytes, address: int) -> bool:
    """Whether a Thumb instruction stands there; True when there is no disassembler to ask."""
    if fw.Cs is None:
        return True
    return next(fw.Cs(fw.CS_ARCH_ARM, fw.CS_MODE_THUMB | fw.CS_MODE_MCLASS).disasm(code, address, 1), None) is not None


# ── code walk ───────────────────────────────────────────────────────────

def walk_thumb(image: MemoryImage, seeds: list[int], limit: int = 50000) -> tuple[list[dict[str, Any]], list[int]]:
    """Instructions reached from the seeds by following branches and calls, and the addresses that are called.

    What is listed is code, not constants; code that nothing points to is not found.
    """
    if fw.Cs is None:
        return [], []
    engine = fw.Cs(fw.CS_ARCH_ARM, fw.CS_MODE_THUMB | fw.CS_MODE_MCLASS)
    seen: dict[int, dict[str, Any]] = {}
    functions: set[int] = set()
    queue = [(seed & ~1, True) for seed in reversed(seeds)]
    while queue and len(seen) < limit:
        address, entry = queue.pop()
        if entry and image.read(address, 2):
            functions.add(address)
        while address not in seen and len(seen) < limit:
            ins = next(engine.disasm(image.read(address, 4), address, 1), None)
            if ins is None:
                break
            name, ops = ins.mnemonic.split(".")[0], ins.op_str
            seen[address] = {"address": address, "bytes": ins.bytes.hex(), "mnemonic": ins.mnemonic, "operands": ops}
            target = int(ops.rsplit("#", 1)[1], 0) if "#0x" in ops and name[0] in "bc" else None
            if name == "bl" and target is not None:
                queue.append((target, True))
            elif name in ("cbz", "cbnz") or (name[0] == "b" and name not in ("bl", "blx", "bx", "bkpt", "bic", "bics", "bfi", "bfc")):
                if target is not None:
                    queue.append((target, False))
                if name == "b":
                    break
            elif name == "bx" or name in ("udf", "tbb", "tbh") or (name in ("pop", "ldm", "ldr", "mov") and "pc" in ops.split("[")[0]
                                                                   and (name != "ldr" or ops.startswith("pc"))
                                                                   and (name != "mov" or ops.startswith("pc"))):
                break
            address += ins.size
    return [seen[a] for a in sorted(seen)], sorted(functions)


def pointed_functions(image: MemoryImage) -> list[int]:
    """Words of the image that are Thumb pointers to a ``push {.., lr}``: callbacks, tasks and dispatch tables."""
    found = set()
    for start, data in image.blocks:
        skip = -start % 4
        for (value,) in struct.iter_unpack("<I", data[skip:len(data) - (len(data) - skip) % 4]):
            if value & 1 and value not in found:
                head = image.read(value & ~1, 4)
                if len(head) == 4 and (head[1] == 0xB5 or (head[:2] == b"\x2d\xe9" and head[3] & 0x40)):
                    found.add(value)
    return sorted(found)


def analyze_image(image: MemoryImage, architecture: str | None, placed: bool = False) -> dict[str, Any]:
    """Block map, vector tables and code of an image that has no sections; ``placed``: its address is known, so its pointers count."""
    report: dict[str, Any] = {"size": image.size, "map": block_map(image), "vector_tables": [], "functions": [], "executable_sections": [],
                              "disassembled_as": None}
    normalized = (architecture or "").lower()
    if not image.blocks:
        return report
    if not normalized or fw.is_cortex(normalized):
        tables = find_vector_tables(image)
        pointed = pointed_functions(image) if tables or placed else []
        if tables or len(pointed) >= 8:                             # a part of a program has no vectors, but still its pointers
            seeds = list(dict.fromkeys(v["handler"] for t in tables for v in t["vectors"] if v["handler"]))
            listing, functions = walk_thumb(image, [*seeds, *pointed])
            report.update(vector_tables=tables, functions=functions, disassembled_as="thumb",
                          executable_sections=[{"name": "code reached from the vectors" if tables else "code reached from pointers", "address": listing[0]["address"] if listing else 0,
                                                "instructions": len(listing), "disassembly": listing[:5000]}])
            return report
    if normalized:                                                  # no vectors to follow: read on from the start, over what is no code
        start, data = image.blocks[0]
        report["disassembled_as"] = architecture
        report["executable_sections"] = [{"name": "read from the start", "address": start,
                                          "disassembly": fw.disassemble(data[:65536], start, architecture, limit=2000)}]
    return report
