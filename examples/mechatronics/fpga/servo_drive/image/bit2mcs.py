#!/usr/bin/env python3
"""A .bit as the .mcs that a configuration flash is programmed with: python bit2mcs.py servo_io.bit servo_io.mcs"""
import sys
from pathlib import Path


def configuration(raw: bytes) -> bytes:
    """The words behind the header of a .bit: fields a to d are texts, e is the configuration with a 32-bit length."""
    at = 2 + int.from_bytes(raw[:2], "big") + 2
    while raw[at:at + 1] != b"e":
        at += 3 + int.from_bytes(raw[at + 1:at + 3], "big")
    return raw[at + 5:at + 5 + int.from_bytes(raw[at + 1:at + 5], "big")]


def record(kind: int, address: int, data: bytes) -> str:
    line = bytes([len(data)]) + address.to_bytes(2, "big") + bytes([kind]) + data
    return f":{(line + bytes([-sum(line) & 0xFF])).hex().upper()}\n"


def intel_hex(data: bytes) -> str:
    lines = []
    for at in range(0, len(data), 16):
        if at % 65536 == 0:
            lines.append(record(4, 0, (at >> 16).to_bytes(2, "big")))
        lines.append(record(0, at & 0xFFFF, data[at:at + 16]))
    return "".join(lines) + record(1, 0, b"")


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(intel_hex(configuration(Path(sys.argv[1]).read_bytes())))
