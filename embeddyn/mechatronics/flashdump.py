"""Wrap a raw flash dump (a .bin read out of a board with a debug probe) in an ELF a Renode board can load.

``python -m embeddyn.mechatronics.flashdump dump.bin firmware.elf --base 0x0`` writes a 32-bit little-endian ARM
ELF with one loadable segment. Erased flash at the end (0xFF) is left out; the entry point is the reset vector.
"""
from __future__ import annotations

import argparse
import struct
from pathlib import Path


def wrap(image: bytes, base: int = 0, keep_erased: bool = False) -> bytes:
    """The ELF of a Cortex-M flash image that starts with its vector table at ``base``."""
    if not keep_erased:
        used = len(image.rstrip(b"\xff"))
        image = image[:(used + 3) & ~3]
    if len(image) < 8:
        raise ValueError("the image is empty (erased flash?)")
    stack, entry = struct.unpack_from("<II", image)
    if not entry & 1 or not base <= entry < base + len(image):
        raise ValueError(f"no Cortex-M vector table at 0x{base:08X}: reset vector 0x{entry:08X}, stack 0x{stack:08X}")
    offset = 0x1000
    header = b"\x7fELF" + bytes([1, 1, 1]) + bytes(9)
    header += struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, entry, 52, 0, 0x05000000, 52, 32, 1, 0, 0, 0)
    header += struct.pack("<IIIIIIII", 1, offset, base, base, len(image), len(image), 5, 0x1000)
    return header.ljust(offset, b"\0") + image


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m embeddyn.mechatronics.flashdump", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dump", type=Path)
    ap.add_argument("elf", type=Path)
    ap.add_argument("--base", type=lambda text: int(text, 0), default=0, help="flash address of the dump (default 0)")
    a = ap.parse_args(argv)
    try:
        a.elf.write_bytes(wrap(a.dump.read_bytes(), a.base))
    except ValueError as error:
        ap.error(str(error))
    print(f"wrote {a.elf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
