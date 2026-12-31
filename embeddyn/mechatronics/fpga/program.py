"""The program of a processor inside an FPGA, from its ELF file: what is in the memory, which line of the source an address belongs to,
and who called whom (from the call frame information)."""
from __future__ import annotations

import bisect
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import FpgaError


@dataclass(frozen=True)
class Line:
    low: int
    high: int
    file: int               # in Program.files
    line: int
    start: bool             # a statement begins here


class Program:
    def __init__(self, path: str | Path) -> None:
        from elftools.common.exceptions import ELFError
        from elftools.elf.elffile import ELFFile
        self.path = Path(path)
        self.files: list[dict[str, Any]] = []           # {name, path: "" when it is not on this computer}
        self.lines: list[Line] = []
        self.points: set[tuple[int, int, int]] = set()  # (address, file, line) where a statement begins, also one without code of its own
        self.functions: list[tuple[int, int, str]] = []
        self._frames: list[tuple[int, int, list[dict[Any, Any]], int]] = []
        try:
            with self.path.open("rb") as file:
                elf = ELFFile(file)
                if elf["e_machine"] != "EM_RISCV" or elf.elfclass != 32:
                    raise FpgaError(f"{self.path.name} is no program for a 32-bit RISC-V processor")
                self.entry = elf["e_entry"]
                self.segments = [(s["p_paddr"], s.data()) for s in elf.iter_segments() if s["p_type"] == "PT_LOAD" and s["p_filesz"]]
                self._read_functions(elf)
                if elf.has_dwarf_info():
                    self._read_lines(elf.get_dwarf_info())
        except (OSError, ELFError) as error:
            raise FpgaError(f"cannot read the program {self.path}: {error}") from None
        self._starts = [row.low for row in self.lines]

    def _read_functions(self, elf: Any) -> None:
        table = elf.get_section_by_name(".symtab")
        if table is None:
            return
        code = [(s["sh_addr"], s["sh_addr"] + s["sh_size"]) for s in elf.iter_sections() if s["sh_flags"] & 4]
        found = {}
        for symbol in table.iter_symbols():
            at, kind = symbol["st_value"], symbol["st_info"]["type"]
            if symbol.name and (kind == "STT_FUNC" or kind == "STT_NOTYPE" and symbol["st_info"]["bind"] == "STB_GLOBAL" and any(a <= at < b for a, b in code)):
                if at not in found or kind == "STT_FUNC":
                    found[at] = (symbol["st_size"], symbol.name)
        starts = sorted(found)
        for n, at in enumerate(starts):
            size, name = found[at]
            end = next((b for a, b in code if a <= at < b), at + 4)
            self.functions.append((at, at + size if size else min(end, starts[n + 1] if n + 1 < len(starts) else end), name))

    def _read_lines(self, dwarf: Any) -> None:
        from elftools.dwarf.callframe import FDE
        numbers: dict[tuple[str, str], int] = {}
        for unit in dwarf.iter_CUs():
            program = dwarf.line_program_for_CU(unit)
            if program is None:
                continue
            place = unit.get_top_DIE().attributes.get("DW_AT_comp_dir")
            home = place.value.decode(errors="replace") if place else "."
            new = unit["version"] >= 5
            folders = [d.decode(errors="replace") for d in program["include_directory"]]
            entries = program["file_entry"]

            def file_of(index: int) -> int:
                entry = entries[index if new else index - 1]
                folder = folders[entry.dir_index] if new else folders[entry.dir_index - 1] if entry.dir_index else ""
                key = (str(Path(home) / folder), entry.name.decode(errors="replace"))
                if key not in numbers:
                    numbers[key] = len(self.files)
                    self.files.append({"name": key[1], "path": self._find(*key)})
                return numbers[key]
            before = None
            for item in program.get_entries():
                state = item.state
                if state is None:
                    continue
                if before is not None and state.address > before.address and before.line:
                    key = (before.address, file_of(before.file), before.line)
                    self.lines.append(Line(before.address, state.address, *key[1:], key in self.points))
                if state.is_stmt and state.line and not state.end_sequence:
                    self.points.add((state.address, file_of(state.file), state.line))
                before = None if state.end_sequence else state
        self.lines.sort(key=lambda row: row.low)
        if dwarf.has_CFI():
            for entry in dwarf.CFI_entries():
                if isinstance(entry, FDE):
                    low = entry["initial_location"]
                    self._frames.append((low, low + entry["address_range"], entry.get_decoded().table, entry.cie["return_address_register"]))

    def _find(self, folder: str, name: str) -> str:
        """The source file: where the compiler had it, or beside the program."""
        for path in (Path(folder) / name, self.path.parent / folder / name, self.path.parent / Path(name).name, self.path.parent.parent / name):
            if path.is_absolute() and path.is_file():
                return str(path.resolve())
        return ""

    def text(self, file: int) -> str:
        path = self.files[file]["path"]
        if not path:
            raise FpgaError(f"the source {self.files[file]['name']} is not on this computer")
        return Path(path).read_text(encoding="utf-8", errors="replace")

    def row(self, address: int) -> Line | None:
        at = bisect.bisect_right(self._starts, address) - 1
        return self.lines[at] if at >= 0 and self.lines[at].low <= address < self.lines[at].high else None

    def range(self, address: int) -> tuple[int, int] | None:
        """The piece of code around an address that belongs to the same line."""
        at = bisect.bisect_right(self._starts, address) - 1
        if at < 0 or not self.lines[at].low <= address < self.lines[at].high:
            return None
        first = last = at
        same = lambda a, b: a.high == b.low and (a.file, a.line) == (b.file, b.line)      # noqa: E731
        while first and same(self.lines[first - 1], self.lines[first]):
            first -= 1
        while last + 1 < len(self.lines) and same(self.lines[last], self.lines[last + 1]):
            last += 1
        return self.lines[first].low, self.lines[last].high

    def function(self, address: int) -> tuple[int, int, str] | None:
        return next((f for f in self.functions if f[0] <= address < f[1]), None)

    def place(self, address: int) -> dict[str, Any]:
        row, function = self.row(address), self.function(address)
        return {"address": address, "function": function[2] if function else "", "file": row.file if row else None, "line": row.line if row else None}

    def addresses(self, file: int, line: int) -> tuple[int, list[int]]:
        """(the line that has code, where it begins: once in each function) for a breakpoint in the source."""
        having = [n for n in self.code_lines(file) if line <= n <= line + 20]
        if not having:
            raise FpgaError(f"no code at line {line} of {self.files[file]['name']}")
        first: dict[Any, int] = {}
        for address, where, number in sorted(self.points):
            if where == file and number == having[0]:
                first.setdefault(self.function(address), address)
        return having[0], sorted(first.values())

    def named(self, name: str) -> int | None:
        return next((low for low, _, found in self.functions if found == name), None)

    def code_lines(self, file: int) -> list[int]:
        return sorted({line for _, where, line in self.points if where == file})

    def stack(self, pc: int, registers: list[int], read: Callable[[int], int]) -> list[dict[str, int]]:
        """[{pc, sp}] from the innermost function out; ``read`` gets a word of the memory."""
        regs, out = list(registers), []
        for depth in range(64):
            out.append({"pc": pc, "sp": regs[2]})
            inside = pc if depth == 0 else pc - 1                       # a return address may already belong to the next function
            frame = next((f for f in self._frames if f[0] <= inside < f[1]), None)
            if frame is None:
                break
            row = next((r for r in reversed(frame[2]) if r["pc"] <= inside), None)
            if row is None or row["cfa"].reg is None:
                break
            cfa, link = (regs[row["cfa"].reg] + row["cfa"].offset) & 0xFFFFFFFF, frame[3]
            before = list(regs)
            try:
                for register, rule in row.items():
                    if isinstance(register, int) and register < 32 and rule.type == "OFFSET":
                        before[register] = read((cfa + rule.arg) & 0xFFFFFFFF)
            except FpgaError:
                break
            before[2] = cfa
            if not before[link] or before[link] == pc and cfa == regs[2] or self.function(before[link] - 1) is None:
                break
            regs, pc = before, before[link]
        return out
