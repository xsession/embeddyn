"""Two firmware files compared by address: is the image read from the chip the released one, and if not, what differs.

The files may have different formats (a chip dump as .bin against the ELF or HEX of the release). Both become memory
images. Erased flash (0xFF) and addresses a file says nothing about count as the same thing: a dump holds the whole
flash, a release only what the linker wrote.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import firmware as fw
from .crash import symbolizer
from .memory_image import MemoryImage, analyze_image, best_base, load_image

JOIN = 8                                    # differences closer than this are one change
MAX_RANGES = 2000
_STEP = 1024


def compare(a: str | Path, b: str | Path, base_a: int | None = None, base_b: int | None = None) -> dict[str, Any]:
    """``{verdict, text, bytes: {same, changed, only_a, only_b}, ranges, functions, a, b, notes}``

    verdict: ``same``, ``a_in_b`` / ``b_in_a`` (one holds all of the other, unchanged, and more), ``different``,
    ``apart`` (no address in common) or ``empty``.
    """
    sides = [_load(Path(a), base_a), _load(Path(b), base_b)]
    notes = _place(sides)
    images = [side["image"] for side in sides]
    totals = {"same": 0, "changed": 0, "only_a": 0, "only_b": 0}
    ranges = []
    for start, end in _spans(images):
        ranges += _compare_span(images, start, end, totals)
    names = _Names(sides, bool(ranges))
    for row in ranges[:MAX_RANGES]:
        row["where"] = names.at(row["address"], row["address"] + row["size"], row["kind"])
        for key, image in zip("ab", images):
            row[key] = _view(image, row["address"], min(row["size"], 16)).hex()
    if len(ranges) > MAX_RANGES:
        notes.append(f"{len(ranges)} differences; the first {MAX_RANGES} are listed.")
    verdict, text = _verdict(images, totals, len(ranges))
    return {"verdict": verdict, "text": text, "bytes": totals, "ranges": ranges[:MAX_RANGES], "range_count": len(ranges),
            "functions": _functions(sides), "notes": notes,
            **{key: {"format": side["format"], "base": side["base"], "sha256": side["sha256"], "content": _content(side["image"]),
                     "blocks": [[start, len(data)] for start, data in side["image"].blocks[:100]]} for key, side in zip("ab", sides)}}


def _load(path: Path, base: int | None) -> dict[str, Any]:
    import hashlib

    data = path.read_bytes()
    kind = fw.detect_format(data, path.suffix)
    side: dict[str, Any] = {"path": path, "format": kind, "base": None, "data": data, "sha256": hashlib.sha256(data).hexdigest(), "sure": True}
    if kind == "PE/COFF":
        raise ValueError(f"{path.name}: a Windows program has no fixed addresses to compare")
    if kind == "ELF" and fw.ELFFile is None:
        raise ValueError("pyelftools is needed to compare ELF files")
    if kind == "TI COFF" and fw.analyze_ti_coff(data)["word_bytes"] != 1:
        raise ValueError(f"{path.name}: this processor counts addresses in 16-bit words, which the comparison does not read")
    if kind == "Raw binary":
        side["base"] = base if base is not None else best_base(data)[0]
        side["sure"] = side["base"] is not None
    side["image"] = load_image(data, kind, side["base"] or 0)
    return side


def _place(sides: list[dict[str, Any]]) -> list[str]:
    """A raw file without a known address goes where the other file starts."""
    notes = []
    for index, side in enumerate(sides):
        if side["sure"]:
            continue
        other = sides[1 - index]
        name = "AB"[index]
        if other["sure"] and other["image"].blocks:
            side["base"] = other["image"].blocks[0][0]
            side["image"] = MemoryImage([(side["base"], side["data"])])
            notes.append(f"{name} is a raw file without an address of its own: placed at 0x{side['base']:08X}, where the other one starts. "
                         "Type its load address if that is wrong.")
        else:
            side["base"] = 0
            notes.append(f"{name} is a raw file without an address of its own: taken from address 0.")
    return notes


def _spans(images: list[MemoryImage]) -> list[tuple[int, int]]:
    """Address ranges that at least one image covers, joined where they touch."""
    spans: list[list[int]] = []
    for start, end in sorted((start, start + len(data)) for image in images for start, data in image.blocks):
        if spans and start <= spans[-1][1] + JOIN:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    return [(start, end) for start, end in spans]


def _view(image: MemoryImage, address: int, length: int) -> bytes:
    """Memory as the chip shows it: 0xFF where the image holds nothing."""
    out = bytearray(b"\xff" * length)
    for start, data in image.blocks:
        low, high = max(start, address), min(start + len(data), address + length)
        if low < high:
            out[low - address:high - address] = data[low - start:high - start]
    return bytes(out)


def _content(image: MemoryImage) -> int:
    return sum(len(data) - data.count(0xFF) for _, data in image.blocks)


def _compare_span(images: list[MemoryImage], start: int, end: int, totals: dict[str, int]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    first, second = (_view(image, start, end - start) for image in images)
    for at in range(0, end - start, _STEP):
        x, y = first[at:at + _STEP], second[at:at + _STEP]
        if x == y:
            totals["same"] += len(x) - x.count(0xFF)
            continue
        for offset, (p, q) in enumerate(zip(x, y), at):
            if p == q:
                totals["same"] += p != 0xFF
                continue
            address = start + offset
            if found and address - found[-1]["address"] - found[-1]["size"] < JOIN:
                found[-1]["size"] = address - found[-1]["address"] + 1
            else:
                found.append({"address": address, "size": 1, "differing": 0})
            found[-1]["differing"] += 1
    for row in found:
        low = row["address"] - start
        x, y = first[low:low + row["size"]], second[low:low + row["size"]]
        row["kind"] = "only_b" if x.count(0xFF) == len(x) else "only_a" if y.count(0xFF) == len(y) else "changed"
        totals[row["kind"]] += row["differing"]
    return found


def _verdict(images: list[MemoryImage], totals: dict[str, int], count: int) -> tuple[str, str]:
    contents = [_content(image) for image in images]
    if not all(contents):
        return "empty", f"{'A' if not contents[0] else 'B'} holds no contents to compare."
    if not count:
        return "same", f"The same contents at every address ({totals['same']} bytes)."
    if not totals["same"] and not totals["changed"]:
        return "apart", "The two files have no address in common: is the load address right?"
    if not totals["changed"] and not totals["only_a"]:
        return "a_in_b", f"All of A is in B, unchanged. B holds {totals['only_b']} bytes more, where A is empty or erased."
    if not totals["changed"] and not totals["only_b"]:
        return "b_in_a", f"All of B is in A, unchanged. A holds {totals['only_a']} bytes more, where B is empty or erased."
    differing = totals["changed"] + totals["only_a"] + totals["only_b"]
    return "different", f"Not the same: {differing} bytes differ, in {count} place{'s' if count != 1 else ''}; {totals['same']} bytes are the same."


class _Names:
    """What stands at a load address: a function, a section, or the function a code walk found."""

    def __init__(self, sides: list[dict[str, Any]], wanted: bool):
        self.symbols = [(symbolizer(side["path"]), side["path"]) if side["format"] == "ELF" and wanted else (None, None) for side in sides]
        self.sections = [_elf_sections(side["data"]) if side["format"] == "ELF" and wanted else [] for side in sides]
        self.walked: list[dict[int, int]] = [{}, {}]
        if wanted and not any(symbols for symbols, _ in self.symbols) and not any(self.sections):
            for index, side in enumerate(sides):
                self.walked[index] = _walked(side["image"])

    def at(self, start: int, end: int, kind: str) -> str:
        names: list[str] = []
        fallback = ""
        for index in (1, 0) if kind == "only_b" else (0, 1):
            section = next((s for s in self.sections[index] if s[0] < end and start < s[0] + s[1]), None)
            shift = section[3] - section[0] if section else 0               # .data and RAM code run elsewhere than they are stored
            if symbols := self.symbols[index][0]:
                names += [name for address, size, name in symbols.functions if address < end + shift and start + shift < address + max(size, 1)]
            if section:
                fallback = fallback or section[2]
            elif hit := next((self.walked[index][at] for at in range(start & ~1, min(end, start + 64), 2) if at in self.walked[index]), None):
                fallback = fallback or f"sub_{hit:x}"
        names = list(dict.fromkeys(names))
        return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "") if names else fallback


def _elf_sections(data: bytes) -> list[tuple[int, int, str, int]]:
    """(load address, size, name, run address) of every section with contents in the image."""
    import io

    elf = fw.ELFFile(io.BytesIO(data))
    segments = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD" and s["p_filesz"]]
    out = []
    for section in elf.iter_sections():
        if not int(section["sh_flags"]) & 2 or section["sh_type"] == "SHT_NOBITS" or not section["sh_size"]:
            continue
        for segment in segments:
            inside = int(section["sh_offset"]) - int(segment["p_offset"])
            if 0 <= inside < int(segment["p_filesz"]):
                out.append((int(segment["p_paddr"]) + inside, int(section["sh_size"]), section.name, int(section["sh_addr"])))
                break
    return sorted(out)


def _walked(image: MemoryImage) -> dict[int, int]:
    """Instruction address → start of the function before it, for Cortex-M code reached from the vectors."""
    report = analyze_image(image, None)
    starts, out, current = set(report["functions"]), {}, 0
    for section in report["executable_sections"]:
        for ins in section["disassembly"]:
            current = ins["address"] if ins["address"] in starts else current
            if current:
                out[ins["address"]] = current
    return out


def _functions(sides: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Named functions that were added, removed, changed or only moved; None unless both files name theirs."""
    if any(side["format"] != "ELF" for side in sides):
        return None
    tables = []
    for side in sides:
        symbols = symbolizer(side["path"])
        if not symbols or not symbols.functions:
            return None
        sections = _elf_sections(side["data"])
        table: dict[str, list[tuple[int, int, bytes]]] = {}
        for address, size, name in symbols.functions:
            home = next((s for s in sections if s[3] <= address < s[3] + s[1]), None)
            if home and size:
                table.setdefault(name, []).append((address, size, _view(side["image"], address - home[3] + home[0], size)))
        tables.append(table)
    rows = []
    for name in sorted({*tables[0], *tables[1]}):
        first, second = tables[0].get(name, []), tables[1].get(name, [])
        # static functions of several files may share a name: they are paired in address order
        for index in range(max(len(first), len(second))):
            x = first[index] if index < len(first) else None
            y = second[index] if index < len(second) else None
            change = "added" if not x else "removed" if not y else "changed" if x[1] != y[1] or (x[2] != y[2] and x[0] == y[0]) \
                else "moved" if x[2] == y[2] and x[0] != y[0] else "moved, bytes differ" if x[2] != y[2] else ""
            if change:
                rows.append({"name": name, "change": change, "address_a": x[0] if x else None, "size_a": x[1] if x else None,
                             "address_b": y[0] if y else None, "size_b": y[1] if y else None})
    order = {"changed": 0, "added": 1, "removed": 2, "moved, bytes differ": 3, "moved": 4}
    return sorted(rows, key=lambda row: (order[row["change"]], row["name"]))
