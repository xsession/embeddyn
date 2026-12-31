"""Where an emulated chip spends its instructions: the block counts that Renode wrote (mechatronics/peripherals/CodeHeat.cs)
laid over the functions, files and lines of the firmware.

The counts are exact, not samples. What they count is instructions: Renode has no pipeline, caches or wait states, so they
say what the code does, and only roughly how long a real chip takes for it."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from bisect import bisect_right
from collections import defaultdict
from importlib.resources import files as package_files
from pathlib import Path
from typing import Any, Callable, Sequence

from .crash import symbolizer

NO_SOURCE, NO_SYMBOL = "(no source line)", "(not in the firmware file)"
PAGE = 256                                                       # bytes: code without a symbol is told in pages of this size


# ── the meter in Renode ─────────────────────────────────────────────────

class Meter:
    """One Renode's counts: the monitor commands that begin to count, and the file they arrive in."""

    def __init__(self, memory: bool = False, image: str = "") -> None:
        self.memory = memory                                     # count its accesses to memory from the start
        self._folder = tempfile.TemporaryDirectory(prefix="embeddyn-heat-")      # gone with this object
        self.path = Path(self._folder.name) / "heat.json"
        self._read: dict[Path, tuple[int, dict[str, Any]]] = {}
        self._lock = threading.Lock()

        self.image = image                                       # a firmware that is not loaded over the bus, which Renode does not tell

    def commands(self) -> str:
        model = Path(self._folder.name) / "CodeHeat.cs"
        shutil.copyfile(str(package_files("embeddyn.mechatronics").joinpath("peripherals/CodeHeat.cs")), model)
        if any(c.isspace() or c in ';"' for c in str(model)):
            raise ValueError(f"the folder for temporary files must not contain spaces, ';' or quotes: {model.parent}")
        image = f' "{self.image}"' if self.image else ""
        return f'include @{model.as_posix()}; emulation CodeHeatStart "{self.path.as_posix()}"{image}' + ("; emulation CodeHeatMemory true" if self.memory else "")

    def ask(self, what: str, timeout: float = 2.0) -> bool:
        """``flush``, ``clear`` or ``memory`` (also count the accesses to memory); False when no Renode answered."""
        if not self.path.exists():
            return False                                         # it has not begun: nothing would answer
        note = self.path.with_name(self.path.name + ".ask")
        note.write_text(what, encoding="ascii")
        deadline = time.monotonic() + timeout
        while note.exists():
            if time.monotonic() > deadline:
                note.unlink(missing_ok=True)
                return False
            time.sleep(0.02)
        return True

    def read(self, what: str = "") -> dict[str, Any] | None:
        """The latest counts, or with ``.time`` the latest moments; None before the first."""
        path = self.path.with_name(self.path.name + what)
        with self._lock:
            for _ in range(3):
                try:
                    stamp = path.stat().st_mtime_ns
                    if path not in self._read or self._read[path][0] != stamp:
                        self._read[path] = (stamp, json.loads(path.read_text(encoding="utf-8")))
                    break
                except FileNotFoundError:
                    break
                except (OSError, ValueError):                    # Windows, while it is being replaced
                    time.sleep(0.02)
            return self._read[path][1] if path in self._read else None

    def keep(self) -> "Meter":
        """A copy of the counts as they are now, to compare with later ones."""
        kept = Meter()
        for suffix in ("", ".time"):
            data = self.read(suffix)
            if data is not None:
                kept.path.with_name(kept.path.name + suffix).write_text(json.dumps(data), encoding="utf-8")
        return kept


# ── the code ────────────────────────────────────────────────────────────

def _thumb(code: bytes, at: int) -> int:
    return 4 if code[at + 1] >> 3 in (0b11101, 0b11110, 0b11111) else 2


def _riscv(code: bytes, at: int) -> int:
    return 4 if code[at] & 3 == 3 else 2


def _avr(code: bytes, at: int) -> int:
    word = code[at] | code[at + 1] << 8
    return 4 if word & 0xFE0C == 0x940C or word & 0xFC0F == 0x9000 else 2      # JMP, CALL, LDS, STS


def _xtensa(code: bytes, at: int) -> int:
    return 2 if 8 <= code[at] & 15 <= 13 else 3                                # the code density option


def instruction_length(architecture: str) -> Callable[[bytes, int], int] | None:
    """How long the instruction at a place is; None for an instruction set whose lengths are not known here."""
    name = architecture.lower()
    if name == "arm-m":
        return _thumb
    if name.startswith("riscv"):
        return _riscv
    if name == "avr":
        return _avr
    if name == "xtensa":
        return _xtensa
    if name in ("arm64", "aarch64", "ppc", "ppc64", "sparc", "mips", "mips32"):
        return lambda code, at: 4
    return None


class CodeMap:
    """The functions, files and lines of the firmware files of one core."""

    def __init__(self, elfs: Sequence[Path], architecture: str) -> None:
        self.key = uuid.uuid4().hex                              # the page asks for the map again when it changes
        self.elfs = [path for path in elfs if symbolizer(path)]
        self.length = instruction_length(architecture)
        self.sections: list[tuple[int, bytes]] = []
        self._data: list[tuple[int, bytes]] = []                 # constants and first values
        self._once: dict[str, Any] = {}
        self._once_lock = threading.RLock()
        self.functions: list[dict[str, Any]] = []
        self._lines: list[tuple[int, str, int]] = []
        folders: list[Path] = []
        for path in self.elfs:
            symbols = symbolizer(path)
            self._lines += symbols.lines
            sections, data, built_in = _contents(path)
            self.sections += sections
            self._data += data
            folders += [*built_in, *path.resolve().parents]
            for at, (start, size, name) in enumerate(symbols.functions):
                end = next((base + len(code) for base, code in sections if base <= start < base + len(code)), None)
                if end is None:
                    continue                                     # a symbol without code, such as one of a ROM
                if not size:                                     # assembly often says none: up to the next symbol
                    after = symbols.functions[at + 1][0] if at + 1 < len(symbols.functions) else end
                    size = min(after, end) - start
                if size > 0:
                    self.functions.append({"address": start, "size": size, "name": name})
        self._lines.sort()
        self.functions.sort(key=lambda f: f["address"])
        self._line_starts = [row[0] for row in self._lines]
        self._starts = [f["address"] for f in self.functions]
        self._folders = list(dict.fromkeys(folders))
        self._found: dict[str, Path | None] = {}
        self._addresses: dict[tuple[int, int], tuple[list[tuple[int, int]], bool]] = {}
        named = {name for f in self.functions if (name := self.line(f["address"])[0])}
        shown = _shown({name: self.source(name) for name in named})
        for f in self.functions:
            name, line = self.line(f["address"])
            f.update(file=shown.get(name, NO_SOURCE), source=name, line=line)

    def once(self, what: str, make: Callable[[], Any]) -> Any:
        """Something else about these files, worked out when it is first asked for."""
        with self._once_lock:
            if what not in self._once:
                self._once[what] = make()
            return self._once[what]

    def contents(self) -> list[tuple[int, bytes]]:
        return self.sections + self._data

    def bytes_at(self, address: int, length: int) -> bytes | None:
        for base, code in self.sections:
            if base <= address < base + len(code):
                return code[address - base:address - base + length]
        return None

    def source(self, name: str) -> Path | None:
        """The source file on this computer that the debug information calls ``name``."""
        if name not in self._found:
            candidates = [Path(name)] if Path(name).is_absolute() else [folder / name for folder in self._folders]
            self._found[name] = next((Path(os.path.normpath(c)) for c in candidates if c.is_file()), None)
        return self._found[name]

    def line(self, address: int) -> tuple[str, int]:
        at = bisect_right(self._line_starts, address) - 1
        return self._lines[at][1:] if at >= 0 else ("", 0)

    def function(self, address: int) -> int | None:
        at = bisect_right(self._starts, address) - 1
        return at if at >= 0 and address < self._starts[at] + self.functions[at]["size"] else None

    def instructions(self, address: int, count: int) -> tuple[list[tuple[int, int]], bool]:
        """(address, length) of each instruction of a block, and whether they are known: else its first alone, of length 0."""
        key = (address, count)
        if key not in self._addresses:
            self._addresses[key] = self._walk(address, count)
        return self._addresses[key]

    def _walk(self, address: int, count: int) -> tuple[list[tuple[int, int]], bool]:
        section = next(((base, code) for base, code in self.sections if base <= address < base + len(code)), None)
        if section is None or self.length is None:
            return [(address, 0)], False
        (base, code), found = section, []
        at = address - base
        for _ in range(count):
            if at + 2 > len(code):
                return [(address, 0)], False
            size = self.length(code, at)
            found.append((base + at, size))
            at += size
        return found, True

    def code_lines(self, name: str) -> list[int]:
        return sorted({line for _, file, line in self._lines if file == name and line})


def _contents(path: Path) -> tuple[list[tuple[int, bytes]], list[tuple[int, bytes]], list[Path]]:
    """The code and the data of an ELF file as (address, bytes), and the folders it was compiled in."""
    from elftools.elf.elffile import ELFFile
    folders: dict[Path, None] = {}
    with open(path, "rb") as handle:
        elf = ELFFile(handle)
        code, data = ([(int(s["sh_addr"]), s.data()) for s in elf.iter_sections()
                       if int(s["sh_flags"]) & 6 == wanted and s["sh_size"] and s["sh_type"] != "SHT_NOBITS"] for wanted in (6, 2))
        if elf.has_dwarf_info():
            for unit in elf.get_dwarf_info().iter_CUs():
                place = unit.get_top_DIE().attributes.get("DW_AT_comp_dir")
                if place is not None and isinstance(place.value, bytes):
                    folders[Path(place.value.decode("utf-8", "replace"))] = None
    return code, data, list(folders)


def _shown(names: dict[str, Path | None]) -> dict[str, str]:
    """Paths as the page shows them: without the folder that all have in common."""
    clean = {name: (place.as_posix() if place else re.sub(r"^(\.\./)+", "", os.path.normpath(name).replace("\\", "/")))
             for name, place in names.items()}
    folders = [os.path.dirname(path) for name, path in clean.items() if names[name]]
    root = os.path.commonpath(folders) if folders else ""
    return {name: os.path.relpath(path, root).replace("\\", "/") if names[name] else path for name, path in clean.items()}


_maps: dict[tuple, CodeMap] = {}
_maps_lock = threading.Lock()


def code_map(files: Sequence[str], architecture: str) -> CodeMap:
    """The map of the files that a machine loaded. A HEX or BIN file has no names: the ELF file beside it has."""
    elfs = []
    for name in files:
        path = Path(name)
        beside = [path] + ([path.with_suffix(s) for s in (".elf", ".out", ".axf")] if path.suffix.lower() in (".hex", ".ihex", ".bin") else [])
        elfs += [found for found in beside if found.is_file() and symbolizer(found)][:1]
    elfs = list(dict.fromkeys(elfs))
    key = (architecture, *((str(p), p.stat().st_mtime_ns) for p in elfs))
    with _maps_lock:
        if key not in _maps:
            made = CodeMap(elfs, architecture)
            while len(_maps) >= 4:
                _maps.pop(next(iter(_maps)))
            _maps[key] = made
        return _maps[key]


# ── the counts on the code ──────────────────────────────────────────────

def picture(core: dict[str, Any], code: CodeMap) -> dict[str, Any]:
    """The heat of one core: per function (the index in ``code.functions``; code without one is appended in ``extra``)
    the instructions, how often it was entered, how many of its bytes ran, and who entered whom."""
    heat: dict[int, list[int]] = {}                              # function -> [instructions, entered, bytes that ran]
    extra: list[dict[str, Any]] = []
    pages: dict[int, int] = {}
    ran: dict[int, int] = {}
    exact = True

    def owner(address: int) -> int:
        at = code.function(address)
        if at is None:
            page = address - address % PAGE
            if page not in pages:
                pages[page] = len(code.functions) + len(extra)
                extra.append({"address": page, "size": PAGE, "name": f"0x{page:08x}", "file": NO_SYMBOL, "source": "", "line": 0})
            at = pages[page]
        return at

    for address, size, count, *_ in core["blocks"]:
        places, known = code.instructions(address, size)
        exact = exact and known
        each = count if known else count * size
        for place, length in places:
            row = heat.setdefault(owner(place), [0, 0, 0])
            row[0] += each
            ran[place] = length
    for place, length in ran.items():
        heat[owner(place)][2] += length
    edges: dict[tuple[int, int], int] = defaultdict(int)
    everything = lambda at: code.functions[at] if at < len(code.functions) else extra[at - len(code.functions)]      # noqa: E731
    for before, address, count in core["edges"]:
        to, by = owner(address), owner(before)
        if to != by and to < len(code.functions) and everything(to)["address"] == address:
            edges[by, to] += count
            heat.setdefault(to, [0, 0, 0])[1] += count
    interrupts: dict[int, int] = defaultdict(int)
    for address, count in core["interrupts"]:
        to = owner(address)
        interrupts[to] += count
        heat.setdefault(to, [0, 0, 0])[1] += count
    span = core["now_us"] - core["start_us"]
    load = (core.get("cycles") or core["instructions"]) / (span * core["mips"]) if span > 0 and core["mips"] else None
    if core.get("unit") == "samples":
        load = core["instructions"] / (core["instructions"] + core["asleep"]) if core["instructions"] else None
    return {"instructions": core["instructions"], "seconds": span / 1e6, "mips": core["mips"], "exact": exact,
            "load": load, "unit": core.get("unit", "instructions"), "way": core.get("way", ""), "lost": core.get("lost", 0),
            "heat": [[at, *row] for at, row in heat.items()], "extra": extra,
            "edges": [[by, to, count] for (by, to), count in edges.items()],
            "interrupts": [[at, count] for at, count in interrupts.items()], "history": load_history(core)}


def load_history(core: dict[str, Any], points: int = 200) -> list[list[float]]:
    """(second, share of the time that the core was not asleep) between the moments that Renode noted."""
    if "load_history" in core:                                   # of a real chip: from its samples
        return core["load_history"]
    rows, out = core["history"], []
    step = max(1, len(rows) // points)
    rows = rows[::step] + ([rows[-1]] if rows and (len(rows) - 1) % step else [])
    for (t0, n0), (t1, n1) in zip(rows, rows[1:]):
        if t1 > t0 and core["mips"]:
            out.append([t1 / 1e6, min(1.0, (n1 - n0) / ((t1 - t0) * core["mips"]))])
    return out


def source_heat(core: dict[str, Any], code: CodeMap, name: str) -> dict[str, Any]:
    """The text of a source file with the instructions that each of its lines ran."""
    if not name or name not in {file for _, file, _ in code._lines}:
        raise LookupError("the firmware has no such source file")
    heat: dict[int, int] = defaultdict(int)
    for address, size, count, *_ in core["blocks"]:
        places, known = code.instructions(address, size)
        for place, _ in places:
            file, line = code.line(place)
            if file == name and line:
                heat[line] += count if known else count * size
    path = code.source(name)
    text = path.read_text(encoding="utf-8", errors="replace").splitlines() if path else None
    newer = bool(path and any(path.stat().st_mtime > elf.stat().st_mtime for elf in code.elfs))
    return {"name": name, "path": str(path) if path else "", "lines": text, "heat": sorted(heat.items()),
            "code": code.code_lines(name), "newer": newer}
