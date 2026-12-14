#!/usr/bin/env python3
"""Write the tables of the emulated JTAG devices: every part of openFPGALoader and its SPI-over-JTAG bridge files.

* parts: openFPGALoader's ``src/utils/part.hpp`` (IDCODE, maker, family, names, length of the instruction register);
* bridges: a fingerprint of each bridge file's configuration data, so the emulated FPGA knows when it holds a design
  that passes SPI from JTAG to the flash. Further folders with bridge files can follow ``--bridges``.

    python3 tools/jtag_parts.py [--check] [--bridges FOLDER ...] [--folder WHERE]
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOADER = ROOT / "externals/openFPGALoader"
FOLDER = ROOT / "externals/renode/src/Infrastructure/src/Emulator/Peripherals/Peripherals/Parts/Jtag"
NAMES = ROOT / "embeddyn/mechatronics/boardkit/fpgas.json"
HEAD = ["//", "// Copyright (c) 2026 embeddyn contributors", "// This file is licensed under the MIT License.", "//",
        "// Written by embeddyn's tools/jtag_parts.py from openFPGALoader; do not edit.", "//",
        "namespace Antmicro.Renode.Peripherals.Parts.Jtag", "{"]


def names(model: str) -> list[str]:
    """The part numbers of one entry, as a person writes them; * stands for any one letter."""
    model = re.sub(r"\(R\)", "", model)
    model = re.sub(r"^(xc7s\d+)ftgb.*$", r"\1", model)                # xc7s15ftgb196-1: the one entry with its package
    if zynq := re.match(r"^(xczu\d+)(cg/eg(?:/ev)?)$", model):
        return [zynq[1] + core for core in zynq[2].split("/")]
    if model == "GM1Ax":                                              # CologneChip's order codes
        return ["CCGM1A1", "CCGM1A2", "CCGM1A4", model]
    out: list[str] = []
    for name in model.split("/"):
        for text in ([name[:-3], name[:-3] + "C"] if name.endswith("(C)") else [name]):
            out.append({"Ti60ES": "Ti60ES", "GX160": "10AX016"}.get(text, text))
    return out


def arria(model: str) -> list[str]:
    """Arria 10 parts by their ordering codes: GX160 is 10AX016."""
    kind, size = re.match(r"(GX|GT|SX)(\d+)", model).groups()
    return [f"10A{kind[-1] if kind != 'SX' else 'S'}{int(size) // 10:03d}", model]


def parts() -> list[dict]:
    text = re.sub(r"/\*.*?\*/", "", (LOADER / "src/utils/part.hpp").read_text(encoding="utf-8"), flags=re.S)
    text = text.split("misc_device")[0]
    rows = []
    for code, maker, family, model, length in re.findall(
            r'\{(0x[0-9a-fA-F]+), \{"([^"]+)",\s*"([^"]+)",\s*"([^"]+)",\s*(\d+)\}\}', text):
        rows.append({"id": int(code, 16), "maker": maker.lower(), "family": family, "model": model, "ir": int(length),
                     "names": arria(model) if family.startswith("arria") else names(model)})
    # a name with two codes means the first one: the code AMD's own bitstreams for the part carry
    rows.sort(key=lambda r: r["names"] == ["xcau10p"] and r["id"] != 0x04AC4093)
    at = next(i for i, r in enumerate(rows) if r["id"] == 0x04AC4093)
    rows.insert(at + 1, rows.pop())
    return rows


def payload(path: Path) -> bytes:
    data = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    kind = path.name.removesuffix(".gz").rsplit(".", 1)[-1]
    if kind == "bit" and data[:2] == b"\x00\x09":               # Xilinx: fields a to d, then e with the data
        at = 13
        while data[at:at + 1] in (b"a", b"b", b"c", b"d"):
            at += 3 + int.from_bytes(data[at + 1:at + 3], "big")
        if data[at:at + 1] == b"e":
            return data[at + 5:]
    if kind == "bit" and "efinix" in path.name:                 # text: one hexadecimal byte per line
        return bytes(int(line, 16) for line in data.split())
    return data


def fingerprint(data: bytes) -> str:
    """The emulation calculates the same over the bits shifted in: without filling at both ends."""
    return hashlib.sha1(data.strip(b"\xff").strip(b"\x00").strip(b"\xff")).hexdigest()[:16]


def bridges(folders: list[Path]) -> dict[str, str]:
    found = {}
    for folder in folders:
        for path in sorted([*folder.glob("spiOverJtag_*"), *folder.glob("bpiOverJtag_*")]):
            found.setdefault(fingerprint(payload(path)), path.name.split(".")[0])
    return found


def main() -> int:
    argv = sys.argv[1:]
    folders = [LOADER / "spiOverJtag"]
    if "--bridges" in argv:
        folders += [Path(a) for a in argv[argv.index("--bridges") + 1:] if not a.startswith("--")]
    target = Path(argv[argv.index("--folder") + 1]) if "--folder" in argv else FOLDER
    rows = parts()
    quoted = lambda values: ", ".join(f'"{v}"' for v in values)                                     # noqa: E731
    wanted = {target / "JtagParts.cs": "\n".join([
        *HEAD, "    public static class JtagParts", "    {", "        public static readonly JtagPart[] All =", "        {",
        *(f'            new JtagPart(0x{r["id"]:08X}, "{r["maker"]}", "{r["family"]}", {r["ir"]}, {quoted(r["names"])}),' for r in rows),
        "        };", "    }", "}", ""])}
    known = bridges(folders)
    wanted[target / "JtagBridges.cs"] = "\n".join([
        *HEAD, "    /// <summary>Designs that pass SPI (or a parallel flash) from JTAG to the pins, by the fingerprint of their data.</summary>",
        "    public static class JtagBridges", "    {",
        "        public static readonly System.Collections.Generic.Dictionary<string, string> All = new System.Collections.Generic.Dictionary<string, string>",
        "        {", *(f'            {{ "{key}", "{name}" }},' for key, name in known.items()), "        };", "    }", "}", ""])
    listing: list[str] = []
    for row in rows:
        listing += [n for n in row["names"] if n not in listing]
    wanted[NAMES] = json.dumps(listing, indent=0) + "\n"
    if "--check" in argv:
        old = [path for path, text in wanted.items() if path.name != "JtagBridges.cs"
               and (not path.is_file() or path.read_text(encoding="utf-8") != text)]
        print("\n".join(f"out of date: {path}" for path in old) or f"{len(rows)} parts, up to date")
        return 1 if old else 0
    for path, text in wanted.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(rows)} parts, {len(known)} bridges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
