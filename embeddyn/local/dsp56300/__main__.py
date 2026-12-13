from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import asm, isa, listing


def _num(s: str) -> int:
    s = s.strip()
    return int(s[1:], 16) if s.startswith("$") else int(s, 0)


def _words(path: str, le: bool) -> list[int]:
    b = Path(path).read_bytes()
    if len(b) % 3:
        raise SystemExit(f"{path}: size is not a multiple of 3 bytes")
    order = "little" if le else "big"
    return [int.from_bytes(b[i:i + 3], order) for i in range(0, len(b), 3)]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m embeddyn.local.dsp56300", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("disasm", help="linear disassembly")
    d.add_argument("image")
    d.add_argument("--base", default="0")
    d.add_argument("--le", action="store_true")
    li = sub.add_parser("listing", help="traced, reassemblable listing")
    li.add_argument("image")
    li.add_argument("out")
    li.add_argument("--base", default="0")
    li.add_argument("--space", default="p")
    li.add_argument("--entry", action="append", default=[])
    li.add_argument("--le", action="store_true")
    a = sub.add_parser("asm", help="assemble; writes <out>_<space>_<addr>.bin per org block")
    a.add_argument("sources", nargs="+")
    a.add_argument("-o", "--out", required=True)
    c = sub.add_parser("cgen", help="translate assembly to C (generated/ and runtime/ in the output directory)")
    c.add_argument("sources", nargs="+")
    c.add_argument("-o", "--out", required=True)
    c.add_argument("--prefix", default="dsp")
    c.add_argument("--start", default="0", help="address execution starts at")
    args = p.parse_args(argv)
    if args.cmd == "disasm":
        for addr, ws, text in isa.disassemble_words(_words(args.image, args.le), _num(args.base)):
            print(f"{addr:06x}  {' '.join(f'{w:06x}' for w in ws):14s} {text}")
        return 0
    if args.cmd == "listing":
        base = _num(args.base)
        block = listing.MemBlock(args.space, base, _words(args.image, args.le), Path(args.image).name,
                                 program_visible=args.space == "p")
        entries = [_num(e) for e in args.entry] or [base]
        texts, an = listing.write_listing([block], entries)
        Path(args.out).write_text(texts[0])
        print(f"{args.out}: {len(an.code)} instructions, {len(an.labels)} labels, {an.aliases} alias words as dc")
        return 0
    if args.cmd == "cgen":
        from . import cgen
        try:
            stats = cgen.generate(args.sources, args.out, args.prefix, start=_num(args.start))
        except asm.AsmError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(", ".join(f"{v} {k}" for k, v in stats.items()))
        return 0
    try:
        prog = asm.assemble_files(args.sources)
    except asm.AsmError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for b in prog.blocks:
        out = Path(f"{args.out}_{b.space}_{b.start:06x}.bin")
        out.write_bytes(b"".join(w.to_bytes(3, "big") for w in b.words))
        print(f"{out}: {len(b.words)} words")
    return 0


if __name__ == "__main__":
    sys.exit(main())
