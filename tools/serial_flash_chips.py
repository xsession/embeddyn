#!/usr/bin/env python3
"""Write the serial flash chips the emulation knows: every SPI flash of openFPGALoader's table, and a few more.

openFPGALoader's table (``externals/openFPGALoader/src/protocols/spiFlashdb.hpp``) gives the JEDEC number, the size and
what the chip can erase and protect. Two sizes there do not fit the chips' own part numbers; ``CORRECTED`` has the data
sheet's. ``EXTRA`` adds chips that share a number with another one or that the loader does not list.

    python3 tools/serial_flash_chips.py            # writes both files
    python3 tools/serial_flash_chips.py --check    # fails when one is out of date
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "externals/openFPGALoader/src/protocols/spiFlashdb.hpp"
NAMES = ROOT / "embeddyn/mechatronics/boardkit/flashes.json"
MODEL = ROOT / "externals/renode/src/Infrastructure/src/Emulator/Peripherals/Peripherals/Parts/SerialNorChips.cs"

CORRECTED = {0x0B4016: 64, 0xC22016: 64}                    # 64 KB blocks: both are 32 Mbit chips
SKIP = {0x05059093}                                         # XCF32P: a configuration PROM on JTAG, no SPI
# what comes after the three numbers of READ ID
LONGER = {0x20BA: (0x10, 0x00, 0x00), 0x20BB: (0x10, 0x00, 0x00), 0x010216: (0x4D, 0x00), 0x010219: (0x4D, 0x01, 0x80),
          0x010220: (0x4D, 0x00, 0x80), 0x012018: (0x4D, 0x01, 0x80)}
# JEDEC maker -> whose command set
FAMILY = {0x01: "Spansion", 0x0B: "Winbond", 0x1F: "Winbond", 0x20: "Micron", 0x6B: "Micron", 0x77: "Macronix", 0x85: "Winbond",
          0x9D: "Issi", 0xBA: "Winbond", 0xBF: "Sst26", 0xC2: "Macronix", 0xC8: "Winbond", 0xEF: "Winbond"}
SPECIAL = {0x1F4701: "Adesto", 0xBF258D: "Sst25", **{0x202010 + n: "St" for n in range(3, 7)}}
# name, READ ID, blocks of 64 KB, family, erases 64 KB, erases 4 KB, protection bits
EXTRA = (
    ("MT25QL64", "20BA17104000", 128, "Micron", True, True, 0x5C), ("MT25QL128", "20BA18104000", 256, "Micron", True, True, 0x5C),
    ("MT25QL256", "20BA19104400", 512, "Micron", True, True, 0x5C), ("MT25QL512", "20BA20104400", 1024, "Micron", True, True, 0x5C),
    ("MT25QL01G", "20BA21104400", 2048, "Micron", True, True, 0x5C), ("MT25QU128", "20BB18104000", 256, "Micron", True, True, 0x5C),
    ("MT25QU256", "20BB19104400", 512, "Micron", True, True, 0x5C), ("MT25QU512", "20BB20104400", 1024, "Micron", True, True, 0x5C),
    ("MT25QU01G", "20BB21104400", 2048, "Micron", True, True, 0x5C), ("MT25QU02G", "20BB22104400", 4096, "Micron", True, True, 0x5C),
    ("N25Q128A11", "20BB18100000", 256, "Micron", True, True, 0x5C), ("N25Q256A11", "20BB19100000", 512, "Micron", True, True, 0x5C),
    ("W25Q256", "EF4019", 512, "Winbond", True, True, 0x3C), ("W25Q512", "EF4020", 1024, "Winbond", True, True, 0x3C),
)


def names(model: str) -> list[str]:
    """The part numbers an entry's text stands for."""
    if model.startswith("MT25/N25Q128") or model.startswith("MT25QL256/"):
        return []                                           # the 1.8 V parts, by their own names in EXTRA
    out = []
    for text in re.split(r"\s*/\s*", model):
        text = text.removesuffix("_3V")
        if text not in ("MT25QL256A", "MT25QU512", "MT25QU01G", "MT25QU02G"):
            out.append(text)
    return out


def chips() -> list[dict]:
    text = re.sub(r"/\*.*?\*/", "", SOURCE.read_text(encoding="utf-8"), flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    rows: dict[str, dict] = {}
    for entry in re.finditer(r"\{(0x[0-9a-fA-F]+), \{(.*?)\n\t\}\}", text, re.S):
        jedec = int(entry[1], 16)
        if jedec in SKIP:
            continue
        fields = dict(re.findall(r"\.(\w+)\s*=\s*(.*?)\s*,?\s*(?=\n)", entry[2] + "\n"))
        protect = sum(eval(bit, {}) for bit in re.findall(r"\(1 << \d+\)", fields["bp_offset"]))          # noqa: S307
        more = LONGER.get(jedec, LONGER.get(jedec >> 8, ()))
        for name in names(fields["model"].strip('"')):
            if name in rows:                                # the second number of the MX77L25650F
                name = f"{name}-{jedec:06X}"
            rows[name] = {"name": name, "id": f"{jedec:06X}" + "".join(f"{b:02X}" for b in more),
                          "blocks": CORRECTED.get(jedec, int(fields["nr_sector"])),
                          "family": SPECIAL.get(jedec, FAMILY[jedec >> 16]), "erase64": fields["sector_erase"] == "true",
                          "erase4": fields["subsector_erase"] == "true", "protect": protect}
    for name, number, blocks, family, big, small, protect in EXTRA:
        rows.setdefault(name, {"name": name, "id": number, "blocks": blocks, "family": family, "erase64": big, "erase4": small,
                               "protect": protect})
    return sorted(rows.values(), key=lambda row: row["name"])


def source(rows: list[dict]) -> str:
    def line(row: dict) -> str:
        return (f'            new SerialNorChip("{row["name"]}", "{row["id"]}", {row["blocks"]}, SerialNorFamily.{row["family"]}, '
                f'{str(row["erase64"]).lower()}, {str(row["erase4"]).lower()}, 0x{row["protect"]:02X}),')
    return "\n".join([
        "//", "// Copyright (c) 2026 embeddyn contributors", "// This file is licensed under the MIT License.", "//",
        "// Written by embeddyn's tools/serial_flash_chips.py from openFPGALoader's flash table; do not edit.", "//",
        "namespace Antmicro.Renode.Peripherals.Parts", "{",
        "    /// <summary>The chips <see cref=\"SerialNorFlash\"/> can be.</summary>",
        "    public static class SerialNorChips", "    {", "        public static readonly SerialNorChip[] All =", "        {",
        *map(line, rows), "        };", "    }", "}", ""])


def main() -> int:
    rows = chips()
    wanted = {NAMES: json.dumps([row["name"] for row in rows], indent=0) + "\n", MODEL: source(rows)}
    if "--check" in sys.argv:
        old = [path for path, text in wanted.items() if not path.is_file() or path.read_text(encoding="utf-8") != text]
        print("\n".join(f"out of date: {path}" for path in old) or f"{len(rows)} chips, up to date")
        return 1 if old else 0
    target = Path(sys.argv[sys.argv.index("--model") + 1]) if "--model" in sys.argv else MODEL
    NAMES.write_text(wanted[NAMES], encoding="utf-8", newline="\n")
    target.write_text(wanted[MODEL], encoding="utf-8", newline="\n")
    print(f"{len(rows)} chips")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
