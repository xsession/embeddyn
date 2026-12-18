"""python -m embeddyn.mechatronics.exact3d BOARD [--glb out.glb] [--png out.png] [--json out.json]

BOARD is a .kicad_pcb, or a folder / .zip / files of Gerbers and drill files (with a pick-and-place file given by
--pos or found among them). Writes the exact 3-D board as .glb (Blender, SolidCraft), a picture, or the Lab's JSON.
KiCad's 3-D models are taken from the folder in EMBEDDYN_KICAD_3D (else generated bodies stand in)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def build(paths: list[Path], pos: list[Path], mask: str = "", finish: str = "",
          work: Path | None = None):
    from . import scene
    first = paths[0]
    if first.suffix.lower() == ".kicad_pcb":
        look = scene.Look.of(mask, finish) if (mask or finish) else None
        board = scene.from_kicad(first, look)
    else:
        import tempfile

        from ..importer.pcb_files import read_files
        work = work or Path(tempfile.mkdtemp(prefix="exact3d-"))
        result = read_files(paths, placements=pos, work=work)
        job = scene.read_job([*paths, work])
        look = scene.Look.of(mask or job.get("mask", ""), finish or job.get("finish", ""), job.get("silk", ""))
        board = scene.from_files(result, job, look, first.stem)
    return board


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m embeddyn.mechatronics.exact3d", description=__doc__.split("\n\n")[0])
    parser.add_argument("board", nargs="+", type=Path, help=".kicad_pcb, or Gerber/drill files, a folder or a .zip")
    parser.add_argument("--pos", action="append", type=Path, default=[], help="pick-and-place file")
    parser.add_argument("--glb", type=Path, help="write the board as binary glTF")
    parser.add_argument("--png", type=Path, help="write a picture of it")
    parser.add_argument("--json", type=Path, help="write what the Lab draws (board3d.json)")
    parser.add_argument("--mask", default="", help="solder mask colour (green, blue, red, black, white, #rrggbb)")
    parser.add_argument("--finish", default="", help="pad finish: ENIG (gold), HASL (silver), OSP (copper)")
    parser.add_argument("--texture", type=int, default=4096, help="longest side of the face pictures, px")
    parser.add_argument("--size", default="1600x1000", help="picture size, WxH")
    args = parser.parse_args(argv)
    board = build(args.board, args.pos, args.mask, args.finish)
    for note in board.notes:
        print(note)
    if not (args.glb or args.json):
        args.glb = args.board[0].with_suffix(".glb") if args.board[0].is_file() else Path(args.board[0].name + ".glb")
    if args.glb:
        from . import glb
        glb.write(board, args.glb, args.texture)
        print(f"wrote {args.glb}")
    if args.png:
        from . import render
        w, h = (int(v) for v in args.size.lower().split("x"))
        render.save(board, args.png, width=w, height=h, longest=min(args.texture, 4096))
        print(f"wrote {args.png}")
    if args.json:
        from . import scene
        args.json.write_text(scene.to_json(board, min(args.texture, 2048)), encoding="utf-8")
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
