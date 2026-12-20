"""Grade lecture 23's homework: python check.py answers.yaml  (exit 0: every answer right).

The answers are compared with what the files mystery.elf, mystery.hex and mystery.bin next to this script really
contain, read here with the same routines the Firmware RE workspace uses (embeddyn.local.firmware) and a small ELF
reader, so the check needs neither pyelftools nor capstone. Numbers may be written as 0x… hex or decimal.
"""
from __future__ import annotations

import hashlib
import struct
import sys
from pathlib import Path

import yaml

from embeddyn.local.firmware import analyze_intel_hex, detect_format, detect_vector_table

HERE = Path(__file__).resolve().parent
# the polynomial is the one answer no table shows directly: kept as a hash so this file does not give it away
POLYNOMIAL_SHA256 = "9f762dcb24e51751432dce64fa9e338a8228782686060e817ccc1ab0434fe625"


def elf_facts(data: bytes) -> dict:
    """Entry, machine and the function symbols of a little-endian ELF32 file."""
    assert data[:4] == b"\x7fELF" and data[4] == 1 and data[5] == 1, "not a little-endian ELF32 file"
    machine, _, entry = struct.unpack_from("<HII", data, 18)
    shoff, = struct.unpack_from("<I", data, 32)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 46)
    sections = [struct.unpack_from("<IIIIIIIIII", data, shoff + i * shentsize) for i in range(shnum)]
    functions = {}
    for name, kind, flags, addr, offset, size, link, info, align, entsize in sections:
        if kind != 2:                                   # SHT_SYMTAB
            continue
        strtab = sections[link]
        for k in range(size // 16):
            st_name, value, st_size, st_info, _, _ = struct.unpack_from("<IIIBBH", data, offset + k * 16)
            if st_info & 15 == 2:                       # STT_FUNC
                end = data.index(b"\0", strtab[4] + st_name)
                functions[data[strtab[4] + st_name:end].decode()] = (value, st_size)
    return {"machine": {40: "EM_ARM"}.get(machine, str(machine)), "entry": entry, "functions": functions}


def number(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip(), 0)
    except ValueError:
        return None


def truth() -> dict:
    elf = (HERE / "mystery.elf").read_bytes()
    hexfile = (HERE / "mystery.hex").read_bytes()
    binary = (HERE / "mystery.bin").read_bytes()
    facts = elf_facts(elf)
    vectors = detect_vector_table(binary, "cortex_m4")
    strings = [s.decode() for s in __import__("re").findall(rb"[\x20-\x7e]{6,}", binary)]
    return {
        "formats": {"elf": detect_format(elf, ".elf"), "hex": detect_format(hexfile, ".hex"),
                    "bin": detect_format(binary, ".bin")},
        "machine": facts["machine"],
        "entry": facts["entry"],
        "hex_range": analyze_intel_hex(hexfile)["ranges"][0],
        "initial_stack_pointer": vectors["initial_stack_pointer"],
        "reset_vector": vectors["reset_vector"],
        "crc_function": facts["functions"]["crc16_update"],
        "version": next(s for s in strings if s.startswith("mystery fw")),
        "url": next(s for s in strings if s.startswith("http://")),
    }


def grade(answers: dict) -> list[tuple[str, bool, str]]:
    right = truth()
    a = answers or {}
    formats = a.get("formats") or {}
    rows = []
    for key in ("elf", "hex", "bin"):
        given = str(formats.get(key) or "").strip().lower()
        rows.append((f"formats.{key}", given == right["formats"][key].lower(), "as the Summary shows it"))
    rows.append(("machine", str(a.get("machine") or "").strip().upper() == right["machine"], "the ELF's e_machine"))
    rows.append(("entry", number(a.get("entry")) == right["entry"], "the ELF's entry address"))
    given_range = a.get("hex_range") or [None, None]
    rows.append(("hex_range", [number(x) for x in given_range[:2]] == right["hex_range"],
                 "first and end (exclusive) address of the data in mystery.hex"))
    rows.append(("initial_stack_pointer", number(a.get("initial_stack_pointer")) == right["initial_stack_pointer"],
                 "word 0 of the vector table (open mystery.bin as cortex_m4)"))
    rows.append(("reset_vector", number(a.get("reset_vector")) == right["reset_vector"], "word 1 of the vector table"))
    rows.append(("reset_is_entry", a.get("reset_is_entry") is (right["reset_vector"] == right["entry"]),
                 "true or false: is the reset vector the ELF's entry?"))
    crc = a.get("crc_function") or {}
    rows.append(("crc_function", (number(crc.get("address")), number(crc.get("size"))) == right["crc_function"],
                 "address and size of crc16_update (Symbols)"))
    poly = number(a.get("crc_polynomial"))
    rows.append(("crc_polynomial", poly is not None and
                 hashlib.sha256(f"{poly:#06x}".encode()).hexdigest() == POLYNOMIAL_SHA256,
                 "the constant crc16_update XORs in (Disassembly)"))
    rows.append(("version", str(a.get("version") or "").strip() == right["version"], "the version string (Strings)"))
    rows.append(("finding", str(a.get("finding") or "").strip() == "Unencrypted HTTP URL",
                 "the warning the Summary's Findings give, word for word"))
    rows.append(("url", str(a.get("url") or "").strip() == right["url"], "the address that finding is about"))
    return rows


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    answers = yaml.safe_load(Path(argv[1]).read_text(encoding="utf-8"))
    rows = grade(answers)
    for name, ok, hint in rows:
        print(f"{'ok  ' if ok else 'FAIL'}  {name:22s} {'' if ok else hint}")
    passed = sum(ok for _, ok, _ in rows)
    print(f"{passed}/{len(rows)} right")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
