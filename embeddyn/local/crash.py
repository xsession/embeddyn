"""Why a Cortex-M firmware crashed, from the registers in its log or read by a debugger, and where in the source.

``explain(text, elf)`` finds a crash dump in any text (Zephyr, FreeRTOS and CMSIS style handlers, the debug probe's
report: everything that writes ``CFSR=0x...`` or ``pc: 0x...``), says in words what the fault bits mean, and turns the
addresses into functions and source lines with the ELF file. ``annotate`` does the last part for ordinary log lines.
"""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path
from typing import Any

try:
    from elftools.elf.elffile import ELFFile
except ImportError:  # pragma: no cover
    ELFFile = None

TABLE = json.loads((Path(__file__).with_name("cortex_faults.json")).read_text(encoding="utf-8"))

_NAMES = {"PC": r"pc|r15|epc|mepc", "LR": r"lr|r14|ra", "SP": r"sp|r13|msp|psp", "XPSR": r"xpsr|psr", "R12": r"r12|ip", "CFSR": r"cfsr", "HFSR": r"hfsr",
          "MMFAR": r"mmfar|mmar", "BFAR": r"bfar|bfar address", "EXC_RETURN": r"exc_return|exc_ret", **{f"R{i}": rf"r{i}" for i in range(4)}}
_VALUE = r"\s*(?:address)?\s*\)?\s*[:=]\s*\[?\s*(0x[0-9a-fA-F]{1,8}|[0-9a-fA-F]{8})\b"
_REGISTERS = {name: re.compile(rf"(?<![\w]){'(?:' + pattern + ')'}(?:/[a-z]\w*)?{_VALUE}", re.IGNORECASE) for name, pattern in _NAMES.items()}
# what handlers print instead of the status registers
_WORDS = {
    "IACCVIOL": r"instruction access violation", "DACCVIOL": r"data access violation", "MSTKERR": r"stacking error \(context area might be not valid\)|MSTKERR",
    "PRECISERR": r"(?<!im)precise data bus error|\bPRECISERR", "IMPRECISERR": r"imprecise data bus error|IMPRECISERR", "IBUSERR": r"instruction bus error|IBUSERR",
    "UNDEFINSTR": r"attempt to execute undefined instruction|UNDEFINSTR", "INVSTATE": r"illegal use of the EPSR|INVSTATE", "INVPC": r"illegal load of EXC_RETURN|INVPC",
    "NOCP": r"no coprocessor instructions|\bNOCP", "UNALIGNED": r"unaligned memory access|\bUNALIGNED\b", "DIVBYZERO": r"division by zero|DIVBYZERO",
    "STKOF": r"stack overflow \(context area not valid\)|\bSTKOF",
}
_WORDS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in _WORDS.items()}
_START = re.compile(r"\*{3,} *(?:\w+ )+FAULT|ZEPHYR FATAL|hard ?fault|bus ?fault|usage ?fault|mem ?manage|guru meditation|stack overflow|assertion failed|\bpanic\b|"
                    r"\bCFSR\b|load access fault|illegal instruction", re.IGNORECASE)


def crash_lines(lines: list[str]) -> list[int]:
    """Indices where a crash report begins; lines of one report are not listed again."""
    found: list[int] = []
    for index, line in enumerate(lines):
        if _START.search(line) and (not found or index - last > 12):
            found.append(index)
        if _START.search(line):
            last = index
    return found


def read_registers(text: str) -> dict[str, int]:
    """The first value of each register that the text names."""
    out = {}
    for name, pattern in _REGISTERS.items():
        if match := pattern.search(text):
            out[name] = int(match[1], 16)
    return out


def explain(text: str, elf: str | Path | None = None) -> dict[str, Any]:
    """``{registers, causes: [{name, text, advice}], places: [...], notes, thread, reason}``"""
    registers = read_registers(text)
    status = {"CFSR": registers.get("CFSR", 0), "HFSR": registers.get("HFSR", 0)}
    causes = [bit for bit in TABLE["bits"] if status[bit["register"]] >> bit["bit"] & 1]
    if not causes:
        causes = [bit for bit in TABLE["bits"] if bit["name"] in _WORDS and _WORDS[bit["name"]].search(text)]
    names = {cause["name"] for cause in causes}
    notes = []
    for field, valid, holders in (("MMFAR", 7, {"DACCVIOL", "MLSPERR"}), ("BFAR", 15, {"PRECISERR"})):
        if field in registers and (status["CFSR"] >> valid & 1 or (not status["CFSR"] and names & holders)):
            notes.append(f"The address it used: 0x{registers[field]:08X}{address_hint(registers[field])}.")
    if status["HFSR"] >> 30 & 1 and causes:
        notes.append("It ended as a HardFault because the handler of this fault is not switched on (SHCSR), or another fault was being handled.")
    if not causes and status["HFSR"] >> 31 & 1:
        notes.append("HardFault from a debug event: a breakpoint instruction ran without a debugger attached (a failed assertion often does that).")
    places = []
    symbols = symbolizer(elf) if elf else None
    broken = names & {"MSTKERR", "STKERR", "STKOF"}
    for name, title in (("PC", "It stopped in"), ("LR", "Called from")):
        value = registers.get(name)
        if value is None:
            continue
        place: dict[str, Any] = {"register": name, "title": title, "address": value & ~1 if name == "LR" else value}
        if name == "LR" and value >= 0xFFFFFF00 or name == "LR" and value >> 24 == 0xFF:
            place.update(title="Before the exception", text=exception_return(value))
        elif symbols:
            # LR points behind the call: one instruction back is the line that called
            place.update(symbols.find((value & ~1) - 2 if name == "LR" else value & ~1) or {"text": "not in this firmware"})
        if broken:
            place["doubt"] = "read from a stack that was not valid"
        places.append(place)
    if elf and not symbols:
        notes.append("The firmware file has no symbols that could be read: addresses stay numbers.")
    if symbols and places and not any(p.get("function") for p in places if p["register"] == "PC"):
        notes.append("The stopping address is not inside this firmware: is it the ELF of the build that crashed?")
    thread = re.search(r"Current thread:\s*(0x[0-9a-fA-F]+)(?:\s*\(([^)]+)\))?", text)
    reason = re.search(r"ZEPHYR FATAL ERROR (\d+: [^\n]+)|Guru Meditation Error: ([^\n]+)|(\w[\w ]*stack overflow[^\n]*)", text, re.IGNORECASE)
    return {"registers": registers, "causes": causes, "notes": notes, "places": places,
            "thread": (thread[2] or thread[1]) if thread else "", "reason": next((g for g in reason.groups() if g), "").strip() if reason else "",
            "found": bool(causes or "PC" in registers or reason), "source": TABLE["source"]}


def address_hint(address: int) -> str:
    return next((f", {row['text']}" for row in TABLE["addresses"] if row["from"] <= address <= row["to"]), "")


def exception_return(value: int) -> str:
    who = "a thread using the process stack (PSP)" if value & 4 else "code using the main stack (MSP)"
    return f"{'an interrupt handler' if not value & 8 else who}, {'without' if value & 16 else 'with'} floating-point registers saved"


# ── addresses to source ─────────────────────────────────────────────────

class Symbolizer:
    """Functions and lines of an ELF file, by address."""

    def __init__(self, path: str | Path):
        self.functions: list[tuple[int, int, str]] = []
        self.lines: list[tuple[int, str, int]] = []
        with open(path, "rb") as handle:
            elf = ELFFile(handle)
            thumb = elf["e_machine"] == "EM_ARM"
            seen: dict[int, tuple[int, str]] = {}
            for section in elf.iter_sections():
                if not hasattr(section, "iter_symbols"):
                    continue
                for symbol in section.iter_symbols():
                    if symbol["st_info"]["type"] == "STT_FUNC" and symbol["st_shndx"] != "SHN_UNDEF" and symbol.name:
                        address = int(symbol["st_value"]) & (~1 if thumb else ~0)
                        size = int(symbol["st_size"])
                        if address not in seen or size > seen[address][0]:
                            seen[address] = (size, symbol.name)
            self.functions = sorted((address, size, name) for address, (size, name) in seen.items())
            self.code = [(int(s["sh_addr"]), int(s["sh_addr"]) + int(s["sh_size"])) for s in elf.iter_sections() if int(s["sh_flags"]) & 4 and s["sh_size"]]
            if elf.has_dwarf_info():
                self.lines = self._read_lines(elf.get_dwarf_info())
        self._starts = [f[0] for f in self.functions]
        self._line_starts = [row[0] for row in self.lines]

    @staticmethod
    def _read_lines(dwarf: Any) -> list[tuple[int, str, int]]:
        rows: dict[int, tuple[str, int]] = {}
        for unit in dwarf.iter_CUs():
            program = dwarf.line_program_for_CU(unit)
            if program is None:
                continue
            files, version = program["file_entry"], program["version"]
            folders = program["include_directory"]

            def name(index: int, files: Any = files, version: int = version, folders: Any = folders) -> str:
                position = index if version >= 5 else index - 1
                if not 0 <= position < len(files):
                    return ""
                entry = files[position]
                text = entry.name.decode("utf-8", "replace")
                folder = entry.dir_index if version >= 5 else entry.dir_index - 1
                if 0 <= folder < len(folders) and not text.startswith("/"):
                    base = folders[folder]
                    text = f"{(base if isinstance(base, bytes) else str(base).encode()).decode('utf-8', 'replace')}/{text}"
                return text
            names: dict[int, str] = {}
            for entry in program.get_entries():
                state = entry.state
                if state is None:
                    continue
                if state.end_sequence:
                    rows.setdefault(state.address, ("", 0))
                elif state.line:
                    rows[state.address] = (names.setdefault(state.file, name(state.file)), state.line)
        rows.pop(0, None)                                        # code the linker threw away is left at address 0
        return [(address, file, line) for address, (file, line) in sorted(rows.items())]

    def is_code(self, address: int) -> bool:
        return any(start <= address < end for start, end in self.code)

    def find(self, address: int) -> dict[str, Any] | None:
        """``{function, offset, file, line, text}`` of the code at an address."""
        if not self.is_code(address):
            return None
        out: dict[str, Any] = {}
        index = bisect_right(self._starts, address) - 1
        if index >= 0:
            start, size, name = self.functions[index]
            if address < start + max(size, 1) or not size:
                out.update(function=name, offset=address - start)
        index = bisect_right(self._line_starts, address) - 1
        if index >= 0 and self.lines[index][1]:
            out.update(file=self.lines[index][1], line=self.lines[index][2])
        if not out:
            return None
        where = f"{out['file'].rsplit('/', 1)[-1]}:{out['line']}" if "file" in out else ""
        name = f"{out['function']}+0x{out['offset']:x}" if "function" in out else ""
        return {**out, "text": f"{name} ({where})" if name and where else name or where}


def symbolizer(path: str | Path | None) -> Symbolizer | None:
    """The symbols of an ELF file; None when it is no ELF file or has neither functions nor lines."""
    if path is None or ELFFile is None:
        return None
    file = Path(path)
    try:
        stat = file.stat()
        return _symbolizer(str(file), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None


@lru_cache(maxsize=4)
def _symbolizer(path: str, _changed: int, _size: int) -> Symbolizer | None:
    try:
        found = Symbolizer(path)
    except Exception:                                            # noqa: BLE001 - a damaged or foreign file: no symbols
        return None
    return found if found.functions or found.lines else None


_ADDRESS = re.compile(r"\b0x([0-9a-fA-F]{5,8})\b")


def annotate(line: str, symbols: Symbolizer) -> list[dict[str, Any]]:
    """The code addresses in a log line with their function and source line."""
    out = []
    for match in _ADDRESS.finditer(line):
        if place := symbols.find(int(match[1], 16) & ~1):
            out.append({"at": match.start(), "length": len(match[0]), **place})
    return out
