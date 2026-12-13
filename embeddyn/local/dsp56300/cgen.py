"""Translate DSP56300 assembly sources into C that runs on a host (static recompilation).

    generate(sources, out_dir, prefix, image, windows=...)

`sources` are assembly files in the dialect of `asm.py` (the listings `listing.py` writes). Instructions in P-visible
memory become functions, one per routine (a `sub_` label) or contiguous run:

    void vti_f_0537c9(dsp_machine *m)
    {
        ...
    dispatch:                        a switch on the PC: entry at any instruction, returns, computed jumps
    L_0537cd: G(0x0537cd, ...)       /* mac x1,x0,a x:(r0)+,x0 */
        { uint32_t t0 = RD(SP_X, rn_inc(s, 0)); A = alu_mac(s, A, mul(X1, X0)); X0 = t0; COUNT(1) } NEXT(0x0537cd, 1)
    }

`ctrans.py` writes the statements; instructions it leaves out (DEBUG, TRAP, WAIT, ...) run through the interpreter
(`X`). The guard `G` returns to the dispatch loop when the program has patched the instruction, so self-modified
code runs interpreted. The runtime (c_runtime/) is copied next to the generated files: dsp563_core.c (the
interpreter), dsp_machine.c (memory, I/O, interrupts, dispatch loop), dsp_ops.h (ALU and address primitives) and
dsp_gen.h (the macros). Build with -DDSP_CHECK to compare every native instruction with the interpreter.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import asm, ctrans, isa

RUNTIME = Path(__file__).resolve().parent / "c_runtime"
M24 = 0xFFFFFF
SPACES = {"p": "SP_P", "x": "SP_X", "y": "SP_Y"}
# P-visible memory: own P RAM and the external windows that P, X and Y share (start, end, C array, base)
DEFAULT_WINDOWS = [(0x000000, 0x010000, "m->pram", 0x000000), (0x040000, 0x080000, "m->ext0", 0x040000),
                   (0x080000, 0x100000, "m->ext1", 0x080000)]
SHARED = [(0x040000, 0x100000)]


@dataclass
class Insn:
    pc: int
    words: list
    text: str
    label: str | None
    where: str
    dec: isa.Insn = None


@dataclass
class Func:
    name: str
    insns: list = field(default_factory=list)

    @property
    def start(self):
        return self.insns[0].pc

    @property
    def end(self):
        return self.insns[-1].pc + len(self.insns[-1].words)


def _p_visible(space, addr):
    return space == "p" or (space in "xy" and any(a <= addr < b for a, b in SHARED))


def _word_expr(pc, windows):
    for a, b, arr, base in windows:
        if a <= pc < b:
            return f"{arr}[0x{pc - base:06x}]"
    return None


def collect(program: asm.Program, image: dict | None):
    """P-visible instruction lines whose words are those of the final memory image (later blocks may overwrite)."""
    out = {}
    for ln in program.lines:
        if ln.kind != "insn" or not _p_visible(ln.space, ln.address):
            continue
        words = list(ln.words)
        if image is not None and any(image.get((ln.address + i) & M24) != w for i, w in enumerate(words)):
            continue
        ins = Insn(ln.address, words, ln.text, ln.label, ln.where)
        try:
            ins.dec = isa.decode(words[0], words[1] if len(words) > 1 else None)
        except isa.Bad:
            continue
        if ins.dec.size != len(words):
            continue
        out[ln.address] = ins
    return [out[a] for a in sorted(out)]


def partition(insns, max_insns=1500, prefix="dsp"):
    funcs, cur, prev_end = [], None, None
    for ins in insns:
        new = (cur is None or ins.pc != prev_end or len(cur.insns) >= max_insns
               or (ins.label or "").startswith("sub_"))
        if new:
            cur = Func(f"{prefix}_f_{ins.pc:06x}")
            funcs.append(cur)
        cur.insns.append(ins)
        prev_end = ins.pc + len(ins.words)
    return funcs


def loop_addresses(insns):
    """{LA: {addresses of the first instruction of the loops that end there}}: where the end-of-loop step follows an
    instruction. A loop whose LA is written by MOVEC with a value that no DO uses would not be seen; check mode
    reports it."""
    las = {}
    for ins in insns:
        for kind, value in ins.dec.slots:
            if kind in ("ext_la", "ext_lar"):
                las.setdefault((isa.slot_target(kind, value, ins.pc) - 1) & M24, set()).add(ins.pc + len(ins.words))
    return las


def _indent(text, by="    "):
    return [by + line for line in text]


def emit_insn(i: Insn, f: Func, starts, las, loops, windows, after_rep, stats):
    """C lines of one instruction."""
    pc, n = i.pc, len(i.words)
    nxt = (pc + n) & M24
    same = " && ".join(f"{_word_expr(pc + k, windows)} == 0x{w:06x}" for k, w in enumerate(i.words))
    comment = f"/* {i.text} */"
    out = [f"    /* {i.label}: */"] if i.label else []
    tr = ctrans.translate(pc, i.words, i.dec.mnemonic)
    if tr is not None and after_rep and tr.flow != ("seq",):
        tr = None
    if tr is None:
        stats["interpreted"] += 1
        return out + [f"L_{pc:06x}: G(0x{pc:06x}, {same}) X(0x{pc:06x}) {comment}"], False
    stats["native"] += 1

    def go(t):
        """Leave for target t (address or C expression) after the state is final."""
        if isinstance(t, str):
            return f"s->pc = {t}; CK_END(0x{pc:06x}) goto dispatch;"
        to = f"goto L_{t:06x};" if t in starts else "return;"
        return f"s->pc = 0x{t:06x}; CK_END(0x{pc:06x}) {to}"

    def call(t):                                   # calls go through dispatch: it sees a stack error
        return f"PUSH(0x{nxt:06x}, SR); s->pc = {t if isinstance(t, str) else f'0x{t:06x}'}; CK_END(0x{pc:06x}) goto dispatch;"

    body = list(tr.body)
    kind, *arg = tr.flow
    tail = []
    if kind == "jump":
        body.append(f"COUNT({n}) {go(arg[0])}")
    elif kind == "call":
        body.append(f"COUNT({n}) {call(arg[0])}")
    elif kind == "ret":
        body.append(f"uint32_t t; POP(&t, NULL); COUNT({n}) {go('t')}")
    elif kind == "rti":
        body.append(f"uint32_t t, sr; POP(&t, &sr); SR = sr; COUNT({n}) s->pc = t; CK_END(0x{pc:06x}) return;")
    else:
        if after_rep:
            body = ["REPEAT {"] + _indent(body) + [f"    REPEATED({n})", "}", "REPEAT_END"]
        else:
            body.append(f"COUNT({n})")
        if kind == "cjump":
            body.append(f"if({arg[0]}) {{ {go(arg[1])} }}")
        elif kind == "ccall":
            body.append(f"if({arg[0]}) {{ {call(arg[1])} }}")
        elif kind == "brk":
            body.append(f"if({arg[0]}) {{ uint32_t la = LA; loop_leave(s); {go('(la + 1) & 0xffffff')} }}")
        elif kind == "loop":
            la, count = arg
            body.append(f"uint32_t n = {count};")
            body.append(f"if(n == 0 && !(SR & SR_SC)) {{ {go((la + 1) & M24)} }}")
            body.append(f"loop_begin(s, 0x{la:06x}, n, 0x{nxt:06x});")
        if (pc + n - 1) & M24 in las and not tr.rep:
            tail.append(f"NEXT_LA(0x{pc:06x}, {n})")
            for st in sorted(loops.get((pc + n - 1) & M24, ())):
                if st in starts:
                    tail.append(f"if(s->pc == 0x{st:06x}) goto L_{st:06x};")
            tail.append(f"if(s->pc != 0x{nxt:06x}) goto dispatch;")
        else:
            tail.append(f"NEXT(0x{pc:06x}, {n})")
        if tr.leave:
            tail.append("return;")                 # the interrupt mask may have changed
        elif kind == "loop":
            tail.append("if(s->exception) return;")
    out.append(f"L_{pc:06x}: {'G_REP' if after_rep else 'G'}(0x{pc:06x}, {same}) {comment}")
    one = " ".join(body)
    if len(one) < 100 and not after_rep:
        out.append(f"    {{ {one} }} {' '.join(tail)}".rstrip())
    else:
        out += ["    {"] + _indent(body, "        ") + [f"    }} {' '.join(tail)}".rstrip()]
    return out, tr.rep


def emit_function(f: Func, las, loops, windows, stats):
    starts = {i.pc for i in f.insns}
    out = [f"/* {f.insns[0].where} */", f"void {f.name}(dsp_machine *m)", "{", "    dsp_s *const s = &m->s;", "dispatch:",
           "    if(DSP_UNLIKELY(s->exception)) return;", "    switch(s->pc) {"]
    out += [f"    case 0x{i.pc:06x}: goto L_{i.pc:06x};" for i in f.insns]
    out += ["    default: return;", "    }"]
    after_rep = False
    for i in f.insns:
        lines, after_rep = emit_insn(i, f, starts, las, loops, windows, after_rep, stats)
        out += lines
    out += ["}", ""]
    return out


def generate(sources, out_dir, prefix="dsp", image_blocks=None, windows=None, max_insns=1500, per_file=4000,
             start=None, header=""):
    """Write the C translation of `sources` into out_dir (generated/ and runtime/).

    image_blocks: [(space, address, words)] loaded at start (default: the assembled blocks). Returns statistics."""
    windows = windows or DEFAULT_WINDOWS
    out_dir = Path(out_dir)
    gen = out_dir / "generated"
    rt = out_dir / "runtime"
    gen.mkdir(parents=True, exist_ok=True)
    rt.mkdir(parents=True, exist_ok=True)
    for f in ("dsp563_core.c", "dsp563_core.h", "dsp_machine.c", "dsp_machine.h", "dsp_fuzz.c", "dsp_ops.h", "dsp_gen.h"):
        shutil.copyfile(RUNTIME / f, rt / f)
    prog = asm.assemble_files([Path(s) for s in sources])
    if image_blocks is None:
        image_blocks = [(b.space, b.start, b.words) for b in prog.blocks]
    pview = {}
    for sp, a, words in image_blocks:
        if _p_visible(sp, a):
            for k, w in enumerate(words):
                if _p_visible(sp, a + k):
                    pview[(a + k) & M24] = w & M24
    insns = collect(prog, pview)
    funcs = partition(insns, max_insns, prefix)
    loops = loop_addresses(insns)
    stats = {"instructions": len(insns), "functions": len(funcs), "native": 0, "interpreted": 0, "files": 0}
    banner = header + "/* Generated by embeddyn dsp56300 cgen from the assembly sources: edit those, or this file. */\n"
    proto = [f"void {f.name}(dsp_machine *m);" for f in funcs]
    (gen / f"{prefix}_code.h").write_text(
        banner + f"#ifndef {prefix.upper()}_CODE_H\n#define {prefix.upper()}_CODE_H\n#include \"dsp_machine.h\"\n\n"
        + "\n".join(proto) + f"\n\nextern const dsp_fn_range {prefix}_functions[];\nextern const size_t "
        f"{prefix}_function_count;\nextern const dsp_image_block {prefix}_image[];\nextern const size_t "
        f"{prefix}_image_count;\nextern const uint32_t {prefix}_start;\nextern const uint32_t "
        f"{prefix}_loop_ends[];\nextern const size_t {prefix}_loop_end_count;\n\n#endif\n")
    chunk, size, n = [], 0, 0

    def flush():
        nonlocal chunk, size, n
        if chunk:
            (gen / f"{prefix}_code_{n:02d}.c").write_text(
                banner + f"#include \"dsp_gen.h\"\n#include \"{prefix}_code.h\"\n\n" + "\n".join(chunk))
            n += 1
        chunk, size = [], 0

    for f in funcs:
        chunk += emit_function(f, loops, loops, windows, stats)
        size += len(f.insns)
        if size >= per_file:
            flush()
    flush()
    stats["files"] = n
    table = [f"    {{ 0x{f.start:06x}, 0x{f.end:06x}, {f.name} }}," for f in funcs]
    (gen / f"{prefix}_table.c").write_text(
        banner + f"#include \"{prefix}_code.h\"\n\nconst dsp_fn_range {prefix}_functions[] = {{\n" + "\n".join(table)
        + f"\n}};\nconst size_t {prefix}_function_count = {len(funcs)};\n"
        f"\n/* last addresses of the DO loops (LA) */\nconst uint32_t {prefix}_loop_ends[] = {{\n    "
        + ", ".join(f"0x{a:06x}" for a in sorted(loops) or [M24]) + f"\n}};\nconst size_t {prefix}_loop_end_count"
        f" = {len(loops)};\n")
    img = [banner + f"#include \"{prefix}_code.h\"\n"]
    refs = []
    for k, (sp, a, words) in enumerate(image_blocks):
        name = f"{prefix}_image_{k:02d}"
        rows = [", ".join(f"0x{w & M24:06x}" for w in words[i:i + 12]) for i in range(0, len(words), 12)]
        img.append(f"/* {sp.upper()}:${a:06x}, {len(words)} words */\nstatic const uint32_t {name}[] = {{\n    "
                   + ",\n    ".join(rows) + "\n};\n")
        refs.append(f"    {{ {SPACES[sp]}, 0x{a:06x}, {len(words)}, {name} }},")
    img.append(f"const dsp_image_block {prefix}_image[] = {{\n" + "\n".join(refs).replace("SP_P", "DSP563_P")
               .replace("SP_X", "DSP563_X").replace("SP_Y", "DSP563_Y") + f"\n}};\nconst size_t {prefix}_image_count"
               f" = {len(image_blocks)};\nconst uint32_t {prefix}_start = 0x{(start or 0) & M24:06x};\n")
    (gen / f"{prefix}_image.c").write_text("\n".join(img))
    return stats
