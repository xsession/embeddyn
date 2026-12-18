"""python -m embeddyn.mechatronics.importer.pcb_files GERBERS... [--drill F] [--pos F] [--ipc F] [--pdf F] --out DIR

Read a board from its manufacturing files. GERBERS are Gerber files, folders or .zip archives (drill, placement,
IPC-D-356 and PDF files inside them are found by their content too). Writes DIR/board.net (KiCad netlist),
DIR/board.json (parts, pins, nets, layers, notes), DIR/overlay-top.png / overlay-bottom.png and DIR/schematic.svg.
With only --pos and/or --pdf (no Gerbers) the parts are read without nets.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import read_files, write_all


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m embeddyn.mechatronics.importer.pcb_files", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", type=Path, nargs="*", help="Gerber files, a folder or a .zip of the fabrication files")
    ap.add_argument("--drill", type=Path, action="append", default=[], help="Excellon drill file (repeatable)")
    ap.add_argument("--pos", type=Path, action="append", default=[], help="pick-and-place / centroid / CPL file")
    ap.add_argument("--ipc", type=Path, action="append", default=[], help="IPC-D-356 netlist")
    ap.add_argument("--pdf", type=Path, action="append", default=[], help="assembly drawing PDF (with a BOM table)")
    ap.add_argument("--px-per-mm", type=float, help="drawing resolution for the copper (default 25, less for big "
                                                    "boards)")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if not (a.inputs or a.drill or a.pos or a.ipc or a.pdf):
        ap.error("give Gerber files, a folder or .zip, or --pos/--ipc/--pdf")
    result = read_files(a.inputs, a.drill, a.pos, a.ipc, a.pdf, work=a.out / "input", px_per_mm=a.px_per_mm)
    files = write_all(result, a.out)
    guessed = sum(1 for part in result.parts for p in part.pins if p.guessed)
    print(f"{len(result.parts)} parts, {sum(len(p.pins) for p in result.parts)} pins ({guessed} numbers guessed), "
          f"{len(result.nets)} nets ({result.net_source})")
    for layer in result.layers:
        print(f"layer: {layer['file']}: {layer['label']} (from {layer['from']})")
    for note in result.notes:
        print("note:", note)
    for name, path in files.items():
        print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
