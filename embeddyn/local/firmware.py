from __future__ import annotations

import hashlib
import math
import re
import struct
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

try:
    from elftools.elf.elffile import ELFFile
except ImportError:  # pragma: no cover
    ELFFile = None

try:
    from capstone import (
        Cs,
        CS_ARCH_ARM,
        CS_ARCH_ARM64,
        CS_ARCH_MIPS,
        CS_ARCH_PPC,
        CS_ARCH_RISCV,
        CS_ARCH_X86,
        CS_MODE_16,
        CS_MODE_32,
        CS_MODE_64,
        CS_MODE_ARM,
        CS_MODE_BIG_ENDIAN,
        CS_MODE_LITTLE_ENDIAN,
        CS_MODE_MCLASS,
        CS_MODE_RISCV32,
        CS_MODE_RISCV64,
        CS_MODE_RISCVC,
        CS_MODE_THUMB,
    )
except ImportError:  # pragma: no cover
    Cs = None


ASCII_RE = re.compile(rb"[\x20-\x7e]{4,}")
UTF16LE_RE = re.compile(rb"(?:[\x20-\x7e]\x00){4,}")
HEX_LINE = re.compile(rb"^:[0-9A-Fa-f]{10,}$")
SREC_LINE = re.compile(rb"^S[0-9][0-9A-Fa-f]{6,}$")
UF2_MAGIC_START0 = 0x0A324655
UF2_MAGIC_START1 = 0x9E5D5157
UF2_MAGIC_END = 0x0AB16F30
UF2_BLOCK_SIZE = 512
UF2_MAX_PAYLOAD = 476


def is_cortex(architecture: str) -> bool:
    """Whether a typed architecture means 32-bit ARM."""
    text = architecture.lower()
    return any(word in text for word in ("arm", "cortex", "thumb")) and "64" not in text


class FirmwareAnalyzer:
    def analyze(self, path: str | Path, architecture: str | None = None, base_address: int | None = None) -> dict[str, Any]:
        """``base_address``: where a raw file is loaded; without it, taken from its Cortex-M vectors, else 0."""
        from . import memory_image

        file_path = Path(path)
        data = file_path.read_bytes()
        report: dict[str, Any] = {
            "name": file_path.name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "md5": hashlib.md5(data, usedforsecurity=False).hexdigest(),
            "format": detect_format(data, file_path.suffix),
            "entropy": shannon_entropy(data),
            "byte_histogram": list(Counter(data).get(index, 0) for index in range(256)),
            "strings": extract_strings(data, limit=500),
            "architecture_hint": architecture,
            "hexdump_preview": hexdump(data[:512]),
            "findings": [],
        }
        if report["format"] == "ELF":
            report["elf"] = self._analyze_elf(file_path, architecture)
        elif report["format"] == "TI COFF":
            report["coff"] = analyze_ti_coff(data, architecture)
        elif report["format"] == "UF2":
            report["uf2"] = analyze_uf2(data)
        elif report["format"] == "Intel HEX":
            report["intel_hex"] = analyze_intel_hex(data)
        elif report["format"] == "Raw binary":
            cortex = not architecture or is_cortex(architecture)
            guessed, source, candidates = memory_image.best_base(data) if cortex else (None, "unknown", [])
            base = base_address if base_address is not None else guessed or 0
            report["raw"] = analyze_raw(data, architecture)
            report["raw"].update(base_address=base, base_from="given" if base_address is not None else source, base_candidates=candidates)
        try:
            image = memory_image.load_image(data, report["format"], report.get("raw", {}).get("base_address", 0))
            if report["format"] in ("ELF", "TI COFF"):              # these name their sections and entry themselves
                report["image"] = {"size": image.size, "map": memory_image.block_map(image)}
            else:
                report["image"] = memory_image.analyze_image(image, architecture, report.get("raw", {}).get("base_from") in ("given", "evidence"))
        except (ValueError, struct.error, OverflowError) as error:
            report["image"] = {"error": str(error)}
        report["findings"].extend(security_findings(data, report))
        return report

    def compare(self, left: str | Path, right: str | Path) -> dict[str, Any]:
        left_data = Path(left).read_bytes()
        right_data = Path(right).read_bytes()
        maximum = max(len(left_data), len(right_data))
        changed_count = 0
        ranges = []
        range_start = None
        for offset in range(maximum):
            left_byte = left_data[offset] if offset < len(left_data) else None
            right_byte = right_data[offset] if offset < len(right_data) else None
            if left_byte != right_byte:
                changed_count += 1
                if range_start is None:
                    range_start = offset
            elif range_start is not None:
                ranges.append([range_start, offset - 1])
                range_start = None
        if range_start is not None:
            ranges.append([range_start, maximum - 1])
        return {
            "left_size": len(left_data),
            "right_size": len(right_data),
            "changed_bytes": changed_count,
            "changed_ratio": changed_count / maximum if maximum else 0.0,
            "changed_ranges": ranges[:1000],
            "left_entropy": shannon_entropy(left_data),
            "right_entropy": shannon_entropy(right_data),
        }

    def _analyze_elf(self, path: Path, architecture: str | None) -> dict[str, Any]:
        if ELFFile is None:
            return {
                "available": False,
                "reason": "Install the studio extra or pyelftools to decode ELF metadata.",
            }
        with path.open("rb") as handle:
            elf = ELFFile(handle)
            sections = []
            for section in elf.iter_sections():
                sections.append(
                    {
                        "name": section.name,
                        "type": str(section["sh_type"]),
                        "address": int(section["sh_addr"]),
                        "offset": int(section["sh_offset"]),
                        "size": int(section["sh_size"]),
                        "flags": int(section["sh_flags"]),
                        "entropy": shannon_entropy(section.data()) if section["sh_size"] else 0.0,
                    }
                )
            segments = [
                {
                    "type": str(segment["p_type"]),
                    "virtual_address": int(segment["p_vaddr"]),
                    "physical_address": int(segment["p_paddr"]),
                    "file_size": int(segment["p_filesz"]),
                    "memory_size": int(segment["p_memsz"]),
                    "flags": int(segment["p_flags"]),
                }
                for segment in elf.iter_segments()
            ]
            symbols = []
            for section in elf.iter_sections():
                if len(symbols) >= 5000:
                    break
                if not hasattr(section, "iter_symbols"):
                    continue
                for symbol in section.iter_symbols():
                    if len(symbols) >= 5000:
                        break
                    symbols.append(
                        {
                            "name": symbol.name,
                            "address": int(symbol["st_value"]),
                            "size": int(symbol["st_size"]),
                            "bind": str(symbol["st_info"]["bind"]),
                            "type": str(symbol["st_info"]["type"]),
                            "section": str(symbol["st_shndx"]),
                        }
                    )
            machine = architecture or infer_architecture(str(elf["e_machine"]), elf.elfclass)
            functions = [symbol["address"] for symbol in symbols if symbol["type"] == "STT_FUNC" and symbol["address"]]
            odd = sum(address & 1 for address in functions)
            if machine == "arm" and (int(elf.header["e_entry"]) & 1 or (functions and odd * 2 > len(functions))):
                machine = "thumb"           # Thumb code: an odd entry or odd functions (every Cortex-M image; as ARM it is noise)
            executable_sections = []
            for section in elf.iter_sections():
                if int(section["sh_flags"]) & 0x4 and section["sh_size"]:
                    code = section.data()
                    executable_sections.append(
                        {
                            "name": section.name,
                            "address": int(section["sh_addr"]),
                            "disassembly": disassemble(
                                code[:65536],
                                int(section["sh_addr"]),
                                machine,
                                little_endian=elf.little_endian,
                                limit=2000,
                            ),
                        }
                    )
            return {
                "available": True,
                "entry": int(elf.header["e_entry"]),
                "machine": str(elf.header["e_machine"]),
                "disassembled_as": machine,
                "class": elf.elfclass,
                "little_endian": elf.little_endian,
                "sections": sections,
                "segments": segments,
                "symbols": symbols,
                "executable_sections": executable_sections,
            }


def detect_format(data: bytes, suffix: str = "") -> str:
    if data.startswith(b"\x7fELF"):
        return "ELF"
    if is_ti_coff(data):
        return "TI COFF"
    if len(data) >= UF2_BLOCK_SIZE:
        magic0, magic1 = struct.unpack_from("<II", data, 0)
        magic_end = struct.unpack_from("<I", data, UF2_BLOCK_SIZE - 4)[0]
        if magic0 == UF2_MAGIC_START0 and magic1 == UF2_MAGIC_START1 and magic_end == UF2_MAGIC_END:
            return "UF2"
    head = data.lstrip()[:4096].splitlines()[:8]          # by content: a stored upload has no file name suffix
    if head and all(HEX_LINE.match(line.strip()) for line in head if line.strip()) and head[0].startswith(b":"):
        return "Intel HEX"
    if head and all(SREC_LINE.match(line.strip()) for line in head if line.strip()) and head[0].startswith(b"S"):
        return "Motorola S-record"
    if data.lstrip().startswith(b":") and suffix.lower() in {".hex", ".ihex", ".ihx"}:
        return "Intel HEX"
    if suffix.lower() in {".srec", ".s19"}:
        return "Motorola S-record"
    if data.startswith(b"MZ"):
        return "PE/COFF"
    return "Raw binary"


# The other kind of .out file: TI's compilers wrote COFF before ELF (TI application report SPRAAO8).
# machine, bytes per address, what Capstone can read it as
TI_COFF_TARGETS = {0x0097: ("TI ARM (TMS470)", 1, "arm"), 0x0098: ("TMS320C5400", 2, None), 0x0099: ("TMS320C6000", 1, None),
                   0x009C: ("TMS320C5500", 1, None), 0x009D: ("TMS320C2800", 2, None), 0x00A0: ("MSP430", 1, None),
                   0x00A1: ("TMS320C5500+", 1, None)}


def is_ti_coff(data: bytes) -> bool:
    """A COFF1 or COFF2 header with a TI target, whose section table lies inside the file."""
    if len(data) < 22:
        return False
    version, count = struct.unpack_from("<HH", data)
    optional, _, target = struct.unpack_from("<HHH", data, 16)
    return (version in (0xC1, 0xC2) and target in TI_COFF_TARGETS and optional in (0, 28)
            and 0 < count and 22 + optional + count * (48 if version == 0xC2 else 40) <= len(data))


def analyze_ti_coff(data: bytes, architecture: str | None = None) -> dict[str, Any]:
    """Sections, symbols and entry of a TI COFF file, in the shape of the ELF report."""
    version, count, _, symbol_table, symbol_count, optional, _, target = struct.unpack_from("<HHIIIHHH", data)
    machine, unit, readable = TI_COFF_TARGETS[target]
    machine_code = architecture or readable
    strings = symbol_table + 18 * symbol_count

    def name(raw: bytes) -> str:
        zero, offset = struct.unpack("<II", raw)
        if zero == 0 and offset and symbol_table:
            end = data.find(b"\0", strings + offset)
            return data[strings + offset:end if end >= 0 else len(data)].decode("latin-1")
        return raw.rstrip(b"\0").decode("latin-1")

    entry = struct.unpack_from("<I", data, 22 + 16)[0] if optional == 28 else None
    sections, code, errors = [], [], []
    for index in range(count):
        at = 22 + optional + index * (48 if version == 0xC2 else 40)
        load, run, size, offset = struct.unpack_from("<IIII", data, at + 8)
        flags = struct.unpack_from("<I" if version == 0xC2 else "<H", data, at + (40 if version == 0xC2 else 36))[0]
        length = size * unit                                    # the DSPs that count in 16-bit words give sizes in words
        body = data[offset:offset + length] if offset else b""
        if offset and len(body) < length:
            errors.append(f"section {name(data[at:at + 8])}: {length} bytes at 0x{offset:X} reach past the end of the file")
        kind = "code" if flags & 0x20 else "data" if flags & 0x40 else "uninitialised" if flags & 0x80 else "regular"
        sections.append({"name": name(data[at:at + 8]), "type": kind, "address": run, "load_address": load, "offset": offset,
                         "size": length, "flags": flags, "entropy": shannon_entropy(body) if body else 0.0})
        if kind == "code" and body and machine_code:
            code.append((sections[-1], body))
    symbols, index = [], 0
    while index < symbol_count and len(symbols) < 5000 and symbol_table + 18 * (index + 1) <= len(data):
        at = symbol_table + 18 * index
        value, section, kind, storage, extra = struct.unpack_from("<IhHBB", data, at + 8)
        if storage in (2, 3, 6):                                 # external, static, label
            section_name = sections[section - 1]["name"] if 0 < section <= count else {0: "undefined", -1: "absolute"}.get(section, "")
            symbols.append({"name": name(data[at:at + 8]), "address": value, "size": 0, "bind": "local" if storage in (3, 6) else "global",
                            "type": "STT_FUNC" if kind & 0x30 == 0x20 else "STT_NOTYPE", "section": section_name})
        index += 1 + extra
    if machine_code == "arm" and entry is not None and entry & 1:
        machine_code = "thumb"
    return {"available": True, "version": version - 0xC0, "machine": machine, "entry": entry, "disassembled_as": machine_code,
            "word_bytes": unit, "sections": sections, "symbols": symbols, "errors": errors,
            "executable_sections": [{"name": s["name"], "address": s["address"],
                                     "disassembly": disassemble(body[:65536], s["address"], machine_code, limit=2000)} for s, body in code]}


def shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = Counter(data)
    length = len(data)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def extract_strings(data: bytes, limit: int = 500) -> list[dict[str, Any]]:
    found = []
    for match in ASCII_RE.finditer(data):
        found.append({"offset": match.start(), "encoding": "ascii", "value": match.group().decode("ascii")})
    for match in UTF16LE_RE.finditer(data):
        found.append({"offset": match.start(), "encoding": "utf-16le", "value": match.group().decode("utf-16le")})
    found.sort(key=lambda item: item["offset"])
    return found[:limit]


def hexdump(data: bytes, width: int = 16) -> str:
    lines = []
    for offset in range(0, len(data), width):
        chunk = data[offset:offset + width]
        hex_part = " ".join(f"{byte:02x}" for byte in chunk).ljust(width * 3 - 1)
        ascii_part = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in chunk)
        lines.append(f"{offset:08x}  {hex_part}  |{ascii_part}|")
    return "\n".join(lines)


def analyze_uf2(data: bytes) -> dict[str, Any]:
    blocks = []
    invalid_blocks = 0
    for offset in range(0, len(data) - (UF2_BLOCK_SIZE - 1), UF2_BLOCK_SIZE):
        block = data[offset:offset + UF2_BLOCK_SIZE]
        magic0, magic1, flags, target, payload_size, block_no, block_count, family = struct.unpack_from(
            "<IIIIIIII", block, 0
        )
        magic_end = struct.unpack_from("<I", block, UF2_BLOCK_SIZE - 4)[0]
        if magic0 != UF2_MAGIC_START0 or magic1 != UF2_MAGIC_START1 or magic_end != UF2_MAGIC_END:
            invalid_blocks += 1
            continue
        if payload_size > UF2_MAX_PAYLOAD:
            invalid_blocks += 1
            continue
        blocks.append(
            {
                "block": block_no,
                "block_count": block_count,
                "target_address": target,
                "payload_size": payload_size,
                "flags": flags,
                "family_id": family,
            }
        )
    return {
        "block_count": len(blocks),
        "invalid_blocks": invalid_blocks,
        "trailing_bytes": len(data) % UF2_BLOCK_SIZE,
        "declared_block_count": max((block["block_count"] for block in blocks), default=0),
        "address_min": min((block["target_address"] for block in blocks), default=None),
        "address_max": max((block["target_address"] + block["payload_size"] for block in blocks), default=None),
        "families": sorted({block["family_id"] for block in blocks}),
        "blocks_preview": blocks[:64],
    }


def analyze_intel_hex(data: bytes) -> dict[str, Any]:
    upper = 0
    records = 0
    intervals: list[tuple[int, int]] = []
    errors = []
    data_bytes = 0
    for line_no, raw_line in enumerate(data.decode("ascii", errors="replace").splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            errors.append(f"line {line_no}: missing ':'")
            continue
        try:
            record = bytes.fromhex(line[1:])
            if len(record) < 5:
                raise ValueError("record too short")
            length = record[0]
            if len(record) != length + 5:
                errors.append(
                    f"line {line_no}: record length mismatch (declared {length}, encoded {max(0, len(record) - 5)})"
                )
                continue
            address = int.from_bytes(record[1:3], "big")
            record_type = record[3]
            payload = record[4:4 + length]
            if sum(record) & 0xFF:
                errors.append(f"line {line_no}: checksum mismatch")
            if record_type == 0x04:
                if len(payload) != 2:
                    errors.append(f"line {line_no}: invalid extended linear address record")
                else:
                    upper = int.from_bytes(payload, "big") << 16
            elif record_type == 0x02:
                if len(payload) != 2:
                    errors.append(f"line {line_no}: invalid extended segment address record")
                else:
                    upper = int.from_bytes(payload, "big") << 4
            elif record_type == 0x01 and payload:
                errors.append(f"line {line_no}: EOF record must not contain data")
            elif record_type == 0x00:
                data_bytes += len(payload)
                absolute = upper + address
                intervals.append((absolute, absolute + len(payload)))
            records += 1
        except (ValueError, IndexError):
            errors.append(f"line {line_no}: invalid record")

    ranges: list[list[int]] = []
    for start, end in sorted(intervals):
        if not ranges or start > ranges[-1][1]:
            ranges.append([start, end])
        else:
            ranges[-1][1] = max(ranges[-1][1], end)
    return {"records": records, "data_bytes": data_bytes, "ranges": ranges, "errors": errors[:100]}

def analyze_raw(data: bytes, architecture: str | None) -> dict[str, Any]:
    vectors = detect_vector_table(data, architecture)
    return {
        "vector_table": vectors,
    }


def detect_vector_table(data: bytes, architecture: str | None) -> dict[str, Any] | None:
    normalized = (architecture or "").lower()
    if any(name in normalized for name in ("arm", "cortex", "thumb")) and len(data) >= 8:
        stack_pointer, reset_vector = struct.unpack_from("<II", data, 0)
        plausible_stack = 0x10000000 <= stack_pointer <= 0x60000000
        plausible_reset = reset_vector != 0 and reset_vector != 0xFFFFFFFF
        return {
            "type": "arm",
            "initial_stack_pointer": stack_pointer,
            "reset_vector": reset_vector,
            "thumb": bool(reset_vector & 1),
            "plausible": plausible_stack and plausible_reset,
            "entries": [struct.unpack_from("<I", data, offset)[0] for offset in range(0, min(len(data), 256) - (min(len(data), 256) % 4), 4)],
        }
    if "avr" in normalized and len(data) >= 4:
        return {
            "type": "avr",
            "reset_instruction": data[:4].hex(),
            "plausible": data[:2] not in {b"\xff\xff", b"\x00\x00"},
        }
    return None


def infer_architecture(machine: str, elf_class: int = 32) -> str | None:
    """Capstone's name for an ELF ``e_machine`` (``EM_RISCV``) or the words of a tool (``Intel 80386``)."""
    known = {
        "EM_ARM": "arm", "EM_AARCH64": "arm64", "EM_386": "x86", "EM_X86_64": "x86_64", "EM_MIPS": "mips",
        "EM_RISCV": f"riscv{elf_class}", "EM_PPC": "ppc", "EM_PPC64": "ppc64",
    }
    if machine.upper().startswith("EM_"):
        return known.get(machine.upper())
    normalized = machine.lower()
    mapping = {"aarch64": "arm64", "arm": "arm", "x86-64": "x86_64", "intel 80386": "x86", "risc-v": f"riscv{elf_class}",
               "mips": "mips", "powerpc64": "ppc64", "powerpc": "ppc"}
    return next((value for key, value in mapping.items() if key in normalized), None)


def disassemble(
    data: bytes,
    address: int,
    architecture: str | None,
    *,
    little_endian: bool = True,
    limit: int = 1000,
) -> list[dict[str, Any]]:
    if Cs is None or not architecture:
        return []
    normalized = architecture.lower().replace("-", "_")
    endian = CS_MODE_LITTLE_ENDIAN if little_endian else CS_MODE_BIG_ENDIAN
    spec = None
    if normalized in {"arm", "arm32"}:
        spec = (CS_ARCH_ARM, CS_MODE_ARM | endian)
    elif normalized in {"thumb", "cortex_m", "cortex_m0", "cortex_m3", "cortex_m4", "cortex_m7"}:
        spec = (CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS | endian)
    elif normalized in {"arm64", "aarch64"}:
        spec = (CS_ARCH_ARM64, endian)
    elif normalized in {"x86", "i386"}:
        spec = (CS_ARCH_X86, CS_MODE_32)
    elif normalized in {"x86_64", "amd64"}:
        spec = (CS_ARCH_X86, CS_MODE_64)
    elif normalized in {"x86_16"}:
        spec = (CS_ARCH_X86, CS_MODE_16)
    elif normalized in {"riscv32", "rv32"}:
        spec = (CS_ARCH_RISCV, CS_MODE_RISCV32 | CS_MODE_RISCVC | endian)
    elif normalized in {"riscv64", "rv64"}:
        spec = (CS_ARCH_RISCV, CS_MODE_RISCV64 | CS_MODE_RISCVC | endian)
    elif normalized.startswith("mips"):
        spec = (CS_ARCH_MIPS, CS_MODE_32 | endian)
    elif normalized == "ppc64":
        spec = (CS_ARCH_PPC, CS_MODE_64 | endian)
    elif normalized.startswith("ppc"):
        spec = (CS_ARCH_PPC, CS_MODE_32 | endian)
    if spec is None:
        return []
    engine = Cs(*spec)
    engine.detail = False
    engine.skipdata = True          # constants between the code: go on behind them
    output: list[dict[str, Any]] = []
    for instruction in engine.disasm(data, address):
        if instruction.id == 0:     # no instruction: one line for a whole run of such bytes
            if output and output[-1]["mnemonic"] == "(data)":
                output[-1]["count"] += instruction.size
                output[-1]["operands"] = f"{output[-1]['count']} bytes"
            else:
                output.append({"address": instruction.address, "bytes": instruction.bytes.hex(), "mnemonic": "(data)",
                               "operands": f"{instruction.size} bytes", "count": instruction.size})
            continue
        output.append(
            {
                "address": instruction.address,
                "bytes": instruction.bytes.hex(),
                "mnemonic": instruction.mnemonic,
                "operands": instruction.op_str,
            }
        )
        if len(output) >= limit:
            break
    return output


def security_findings(data: bytes, report: dict[str, Any]) -> list[dict[str, Any]]:
    findings = []
    lowered = data.lower()
    indicators = {
        b"password=": "Possible embedded password assignment",
        b"api_key": "Possible API key identifier",
        b"private key": "Possible private-key marker",
        b"-----begin": "PEM-like embedded material",
        b"http://": "Unencrypted HTTP URL",
        b"telnet": "Telnet functionality marker",
        b"debug": "Debug marker present",
    }
    for needle, message in indicators.items():
        offset = lowered.find(needle)
        if offset >= 0:
            findings.append({"severity": "warning", "offset": offset, "message": message})
    if report.get("entropy", 0) > 7.7:
        findings.append(
            {
                "severity": "info",
                "offset": 0,
                "message": "High overall entropy may indicate compression, encryption or packed data.",
            }
        )
    return findings
