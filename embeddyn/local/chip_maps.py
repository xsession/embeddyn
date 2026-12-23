"""Names for peripheral addresses, and which chips a firmware may have been written for.

Two sources, both read from files that are there already: a CMSIS-SVD file names every register of one chip; Renode's
platform files (``platforms/cpus``) name the peripherals and memories of a few hundred. ``candidates`` compares the
peripherals that a firmware uses with every map. Chips of a family share their addresses, so the answer is a short list with
its reasons, never one name.
"""

from __future__ import annotations

import os
import re
import shutil
import xml.etree.ElementTree as ET
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

# registers of the Cortex-M core itself: SVD files leave them out
CORE = {0xE000E004: "SCB.ICTR", 0xE000E008: "SCB.ACTLR", 0xE000E010: "SysTick.CTRL", 0xE000E014: "SysTick.LOAD", 0xE000E018: "SysTick.VAL", 0xE000E01C: "SysTick.CALIB",
        0xE000ED00: "SCB.CPUID", 0xE000ED04: "SCB.ICSR", 0xE000ED08: "SCB.VTOR", 0xE000ED0C: "SCB.AIRCR", 0xE000ED10: "SCB.SCR", 0xE000ED14: "SCB.CCR",
        0xE000ED18: "SCB.SHPR1", 0xE000ED1C: "SCB.SHPR2", 0xE000ED20: "SCB.SHPR3", 0xE000ED24: "SCB.SHCSR", 0xE000ED28: "SCB.CFSR", 0xE000ED2C: "SCB.HFSR",
        0xE000ED30: "SCB.DFSR", 0xE000ED34: "SCB.MMFAR", 0xE000ED38: "SCB.BFAR", 0xE000ED88: "SCB.CPACR", 0xE000ED90: "MPU.TYPE", 0xE000ED94: "MPU.CTRL",
        0xE000ED98: "MPU.RNR", 0xE000ED9C: "MPU.RBAR", 0xE000EDA0: "MPU.RASR", 0xE000EDF0: "DebugCore.DHCSR", 0xE000EDFC: "DebugCore.DEMCR", 0xE000EF00: "SCB.STIR",
        0xE000EF34: "FPU.FPCCR", 0xE000EF38: "FPU.FPCAR", 0xE0001000: "DWT.CTRL", 0xE0001004: "DWT.CYCCNT", 0xE0042000: "DBGMCU.IDCODE"}
_CORE_RANGES = [(0xE000E100, 0xE000E140, "NVIC.ISER"), (0xE000E180, 0xE000E1C0, "NVIC.ICER"), (0xE000E200, 0xE000E240, "NVIC.ISPR"), (0xE000E280, 0xE000E2C0, "NVIC.ICPR"),
                (0xE000E300, 0xE000E340, "NVIC.IABR"), (0xE000E400, 0xE000E4F0, "NVIC.IPR"), (0xE0000000, 0xE0001000, "ITM"), (0xE0001000, 0xE0002000, "DWT"),
                (0xE0002000, 0xE0003000, "FPB"), (0xE000E000, 0xE000F000, "SCS")]


@dataclass
class Peripheral:
    name: str
    base: int
    size: int
    kind: str = ""                                               # Renode's model, or the group in an SVD file
    registers: dict[int, tuple[str, int, str]] = field(default_factory=dict)      # offset: name, bytes, description


@dataclass
class ChipMap:
    name: str
    source: str
    path: str
    peripherals: list[Peripheral]
    memories: list[tuple[int, int, str]] = field(default_factory=list)            # start, size, name

    def __post_init__(self) -> None:
        self.peripherals.sort(key=lambda p: (p.base, -p.size))
        self._bases = [p.base for p in self.peripherals]

    def find(self, address: int) -> Peripheral | None:
        index = bisect_right(self._bases, address) - 1
        for back in range(index, max(index - 6, -1), -1):        # areas may overlap: the nearest start wins
            one = self.peripherals[back]
            if address < one.base + one.size:
                return one
        return None

    def name_of(self, address: int) -> dict[str, str] | None:
        """``{peripheral, register, text, description}`` of an address."""
        if (core := core_name(address)) is not None:
            return core
        one = self.find(address)
        if one is None:
            return None
        offset = address - one.base
        register, description = "", ""
        for start in (offset, offset & ~1, offset & ~3):         # a byte of a wider register
            if start in one.registers and offset < start + one.registers[start][1]:
                register, description = one.registers[start][0] + (f"+{offset - start}" if offset != start else ""), one.registers[start][2]
                break
        return {"peripheral": one.name, "register": register, "text": f"{one.name}.{register}" if register else f"{one.name}+0x{offset:x}", "description": description}


def core_name(address: int) -> dict[str, str] | None:
    if not 0xE0000000 <= address < 0xE0100000:
        return None
    text = CORE.get(address)
    if text is None:
        start, name = next(((a, n) for a, b, n in _CORE_RANGES if a <= address < b), (0, ""))
        if not name:
            return None
        text = f"{name}{(address - start) // 4}" if name[:5] == "NVIC." else f"{name}+0x{address - start:x}"
    peripheral, _, register = text.partition(".")
    return {"peripheral": peripheral.split("+")[0], "register": register, "text": text, "description": "of the Cortex-M core"}


# ── SVD ─────────────────────────────────────────────────────────────────

def _number(text: str | None, default: int = 0) -> int:
    if not text:
        return default
    text = text.strip().lower()
    try:
        return int(text[1:].replace("x", "0"), 2) if text.startswith("#") else int(text, 0) if not re.fullmatch(r"0\d+", text) else int(text)
    except ValueError:
        return default


def load_svd(path: str | Path) -> ChipMap:
    """A CMSIS-SVD file, with ``derivedFrom``, clusters and ``dim`` lists; ValueError when it is none."""
    data = Path(path).read_bytes()
    if b"<!ENTITY" in data:                                      # entities can blow a small file up; SVD has none
        raise ValueError("this SVD file declares XML entities: not read")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError(f"this is no SVD file ({error})") from error
    if root.tag != "device" or root.find("peripherals") is None:
        raise ValueError("this is no SVD file: it has no <device> with <peripherals>")
    width = _number(root.findtext("size") or root.findtext("width"), 32)
    nodes = {p.findtext("name", "").strip(): p for p in root.find("peripherals")}
    found = []
    for name, node in nodes.items():
        source, steps = node, 0
        while source.find("registers") is None and source.get("derivedFrom") in nodes and steps < 8:
            source, steps = nodes[source.get("derivedFrom")], steps + 1
        registers: dict[int, tuple[str, int, str]] = {}
        if (block := source.find("registers")) is not None:
            _registers(block, 0, "", _number(source.findtext("size"), width), registers)
        blocks = node.findall("addressBlock") or source.findall("addressBlock")
        size = max([_number(b.findtext("offset")) + _number(b.findtext("size")) for b in blocks] + [offset + r[1] for offset, r in registers.items()] + [4])
        found.append(Peripheral(name, _number(node.findtext("baseAddress") or source.findtext("baseAddress")), size,
                                (node.findtext("groupName") or source.findtext("groupName") or "").strip(), registers))
    return ChipMap((root.findtext("name") or Path(path).stem).strip(), "SVD", str(path), found)


def _registers(block: ET.Element, base: int, prefix: str, width: int, found: dict[int, tuple[str, int, str]]) -> None:
    names = {r.findtext("name", "").strip(): r for r in block if r.tag == "register"}
    for node in block:
        if node.tag not in ("register", "cluster"):
            continue
        source = names.get(node.get("derivedFrom", ""), node)
        pick = lambda tag: node.findtext(tag) or source.findtext(tag)  # noqa: E731, B023
        count, step = min(_number(node.findtext("dim"), 1), 4096), _number(node.findtext("dimIncrement"))
        labels = _labels(node.findtext("dimIndex"), count)
        for index in range(count):
            name = (node.findtext("name") or "").strip().replace("[%s]", labels[index]).replace("%s", labels[index])
            offset = base + _number(node.findtext("addressOffset")) + index * step
            if len(found) > 20000:
                return
            if node.tag == "cluster":
                _registers(node, offset, f"{prefix}{name}.", _number(pick("size"), width), found)
            else:
                text = " ".join((pick("description") or "").split())[:160]
                size = max(_number(pick("size"), width) // 8, 1)
                if offset in found and found[offset][0] != prefix + name:                     # two views of one place, e.g. input and output mode
                    before = found[offset][0]
                    if before.rsplit(".", 1)[-1].split("/")[-1] == name:                      # the same register in every mode
                        name = name if "/" not in before else before
                    else:
                        name = f"{before}/{prefix}{name}"
                    found[offset] = (name if len(name) < 60 else before, max(size, found[offset][1]), found[offset][2])
                else:
                    found[offset] = (prefix + name, size, text)


def _labels(text: str | None, count: int) -> list[str]:
    if text and (match := re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", text)):
        labels = [str(i) for i in range(int(match[1]), int(match[2]) + 1)]
    elif text and (match := re.fullmatch(r"\s*([A-Z])\s*-\s*([A-Z])\s*", text)):
        labels = [chr(i) for i in range(ord(match[1]), ord(match[2]) + 1)]
    else:
        labels = [part.strip() for part in text.split(",")] if text else []
    return labels if len(labels) >= count else [str(i) for i in range(count)]


# ── Renode's platform files ─────────────────────────────────────────────

_ENTRY = re.compile(r"^(\w+)\s*:(?:\s*([\w.]+)?\s*@\s*(.*))?", re.MULTILINE)
_HEX = r"0x[0-9A-Fa-f_]+|\d+"
_PLACE = re.compile(rf"sysbus\s+(?:<\s*({_HEX})\s*,\s*(\+?)\s*({_HEX})\s*>|({_HEX}))|address:\s*({_HEX})\s*;\s*size:\s*({_HEX})")
_TAG = re.compile(rf"Tag\s*<\s*({_HEX})\s*,?\s*(\+?)\s*({_HEX})\s*>\s*\"([^\"]+)\"")
_USING = re.compile(r'^using\s+"([^"]+)"', re.MULTILINE)
_SIZE = re.compile(rf"^\s+size:\s*({_HEX})", re.MULTILINE)


def load_repl(path: str | Path) -> ChipMap | None:
    """A platform file of a Cortex-M chip; None for another processor."""
    path = Path(path)
    entries: dict[str, tuple[str, str]] = {}
    text = _collect(path, entries, set())
    if "CPU.CortexM" not in text:
        return None
    peripherals, memories = [], []
    for name, (kind, body) in entries.items():
        for match in _PLACE.finditer(body):
            low, plus, high, single, start, length = match.groups()
            base = int(low or single or start, 0)
            size = int(length, 0) if length else 0 if not low else int(high, 0) if plus else int(high, 0) - base
            if kind.startswith("Memory."):
                given = _SIZE.search(body)
                memories.append((base, size or (int(given[1], 0) if given else 0), name))
            elif not kind.startswith(("CPU.", "Python.")) or kind == "Python.PythonPeripheral":
                peripherals.append(Peripheral(name, base, max(size, 0), kind))
    for low, plus, high, label in _TAG.findall(text):
        base = int(low, 0)
        peripherals.append(Peripheral(label.split("_BASE")[0], base, int(high, 0) if plus else max(int(high, 0) - base + 1, 4), "named only"))
    peripherals = [p for p in peripherals if p.base < 0xE0000000]
    peripherals.sort(key=lambda p: p.base)
    for one, after in zip(peripherals, [*[p.base for p in peripherals[1:]], 1 << 32]):
        if not one.size:                                         # the file gives the start only
            one.size = max(4, min(after - one.base, 0x1000)) if after > one.base else 0x400
    return ChipMap(path.stem, "Renode", str(path), peripherals, memories)


def _collect(path: Path, entries: dict[str, tuple[str, str]], seen: set[Path]) -> str:
    path = path.resolve()
    if path in seen or len(seen) > 20 or not path.is_file():
        return ""
    seen.add(path)
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", path.read_text(encoding="utf-8", errors="replace"), flags=re.DOTALL)
    before = "".join(_collect(path.parent / name, entries, seen) for name in _USING.findall(text))
    found = list(_ENTRY.finditer(text))
    for match, end in zip(found, [*[m.start() for m in found[1:]], len(text)]):
        if match[2]:                                             # without a type it only changes an entry
            entries[match[1]] = (match[2], text[match.start():end])
    return before + text


def renode_folder() -> Path | None:
    """``platforms/cpus`` of the installed Renode, else of this checkout's submodule."""
    program = os.environ.get("RENODE_BIN") or shutil.which("renode")
    near = [p / "platforms" / "cpus" for p in list(Path(program).resolve().parents)[:4]] if program else []
    near.append(Path(__file__).resolve().parents[2] / "externals" / "renode" / "platforms" / "cpus")
    return next((folder for folder in near if folder.is_dir()), None)


@lru_cache(maxsize=2)
def _known(folder: str) -> tuple[ChipMap, ...]:
    maps = []
    for path in sorted(Path(folder).rglob("*.repl")):
        try:
            if (one := load_repl(path)) is not None and one.peripherals:
                maps.append(one)
        except (OSError, ValueError):
            continue
    return tuple(maps)


def known_chips() -> tuple[ChipMap, ...]:
    folder = renode_folder()
    return _known(str(folder)) if folder else ()


def marking_fits(marking: str, chip: str) -> int:
    """2: the marking names this chip; 1: a chip of the same family; 0: something else, or nothing."""
    name = re.sub(r"[^A-Z0-9]", "", chip.upper())
    for line in re.split(r"[\n/]", marking.upper()):
        for token in [re.sub(r"[^A-Z0-9]", "", line), *re.findall(r"[A-Z0-9]+", line)]:
            token = re.sub(r"^N(?=5[1-4]\d)", "NRF", token)       # Nordic prints N52840, Raspberry Pi RP2-B2
            token = "RP2040" if re.match(r"RP2B[0-2]", token) else token
            if len(token) >= 5 and len(name) >= 5 and any(c.isdigit() for c in name):
                if name in token or len(token) >= 7 and name.startswith(token):
                    return 2
                if len(token) >= 7 and token[:7] == name[:7] and token[:7] != "STM32" and any(c.isdigit() for c in token[5:7]):
                    return 1
    return 0


# ── which chip ──────────────────────────────────────────────────────────

def candidates(addresses: Sequence[int], stacks: Sequence[int] = (), base: int | None = None, size: int = 0,
               maps: Sequence[ChipMap] | None = None, most: int = 8, marking: str = "", data: bytes = b"") -> list[dict[str, Any]]:
    """Chips whose map has the peripherals that are used, the best first; chips with the same evidence share a place.

    ``marking``: what is printed on the chip; ``data``: the file, whose texts may name the chip."""
    blocks: dict[int, list[int]] = defaultdict(list)
    for address in addresses:
        if 0x40000000 <= address < 0x60000000 or 0xD0000000 <= address < 0xD0001000:
            blocks[address & ~0x3FF].append(address)
    enough, texts = len(blocks) >= 2, data.upper()               # one address fits half of all chips
    groups: dict[tuple, dict[str, Any]] = {}
    for chip in known_chips() if maps is None else maps:
        hit = {block: one.name for block, inside in blocks.items() if (one := next((p for a in inside if (p := chip.find(a))), None))}
        printed = marking_fits(marking, chip.name)
        if printed < 2 and (not enough or len(hit) < 0.5 * len(blocks)):
            continue
        named = len(chip.name) >= 6 and any(c.isdigit() for c in chip.name) and chip.name.upper().encode() in texts
        ram = [(s, n) for s, n, name in chip.memories if n]
        top = [stack for stack in stacks if any(start < stack <= start + n for start, n in ram)]
        exact = [stack for stack in stacks if any(stack == start + n for start, n in ram)]
        flash = base is None or not ram or any(start <= base and base + size <= start + n for start, n in ram)
        score = len(hit) / max(len(blocks), 1) + (0, 0.2, 1.0)[printed] + (0.05 if named else 0) + (0.05 if exact else 0) - (0.1 if stacks and ram and not top else 0) - (0 if flash else 0.1)
        missing = tuple(sorted(set(blocks) - set(hit)))
        key = (round(score, 4), missing, printed, named)
        if key not in groups:
            said = [["", "the marking is of its family", "the marking names it"][printed]] if printed else []
            if blocks:
                said.append(f"{len(hit)} of {len(blocks)} used peripheral areas are in its map")
            if named:
                said.append("a text in the file names it")
            if exact:
                said.append(f"the stack begins at the end of its RAM (0x{exact[0]:08x})")
            elif stacks and ram and not top:
                said.append(f"the stack (0x{stacks[0]:08x}) is outside its RAM")
            if not flash:
                said.append("the file does not fit its memory at this address")
            groups[key] = {"score": round(score, 3), "chips": [], "peripherals": sorted(set(hit.values()), key=str.lower)[:60], "missing": list(missing)[:20], "evidence": said}
        groups[key]["chips"].append({"name": chip.name, "path": chip.path})
    ranked = sorted(groups.values(), key=lambda g: (-g["score"], len(g["chips"])))
    return ranked[:most]
