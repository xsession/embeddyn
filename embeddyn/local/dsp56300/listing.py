"""Reassemblable DSP56300 listings from memory blocks.

`write_listing(blocks, entries, program_visible)` traces code from the entry points through the blocks that the
core can fetch from, labels every branch/jump/call/loop target, and writes one source text per block. Every
instruction is assembled back while it is written; a word whose text would not give the same bits (an alias
encoding, or text the decoder cannot express) is written as `dc` with the instruction in a comment, so
`asm.assemble` of the listing always reproduces the input words exactly.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import asm, isa

TERMINATORS = ("jmp", "bra", "rts", "rti")
CALLS = ("jsr", "bsr", "js", "bs")
FLOW_KINDS = {"pabs", "prel", "ext_pabs", "ext_prel", "ext_la", "ext_lar"}
NON_FLOW = ("movem", "lra", "plock", "punlock", "plockr", "punlockr", "movep")


@dataclass
class MemBlock:
    space: str            # p, x, y or a tag such as ypack
    start: int
    words: list
    title: str = ""
    program_visible: bool = False


@dataclass
class Analysis:
    code: dict = field(default_factory=dict)        # address -> (Insn, words)
    labels: dict = field(default_factory=dict)      # address -> name
    entries: set = field(default_factory=set)
    pointer_entries: set = field(default_factory=set)
    aliases: int = 0
    owner: dict = field(default_factory=dict)
    pointer_words: set = field(default_factory=set)  # (block index, offset) of data words used as code pointers


def _is_terminator(ins: isa.Insn) -> bool:
    m = ins.mnemonic
    if m in ("jmp", "bra", "rts", "rti"):
        return True
    return False


def _flow_targets(ins: isa.Insn, pc: int):
    m = ins.mnemonic
    if m in NON_FLOW:
        return []
    out = []
    for kind, value in ins.slots:
        if kind in FLOW_KINDS:
            out.append((kind, isa.slot_target(kind, value, pc)))
    return out


def _is_call(ins: isa.Insn) -> bool:
    m = ins.mnemonic
    return m in ("jsr", "bsr") or (m.startswith("js") and m[2:] in isa.CC) or \
        (m.startswith("bs") and m[2:] in isa.CC) or m in ("jsclr", "jsset", "bsclr", "bsset")


def analyse(blocks: list[MemBlock], entries: list[int], pointer_heuristic: bool = True,
            entry_hint=None) -> Analysis:
    """entry_hint(address, pmap) -> bool may accept more pointer targets as code (firmware-specific rules)."""
    pmap: dict[int, int] = {}                       # P address -> word (later blocks win)
    owner: dict[int, int] = {}                      # P address -> index of the block that holds it last
    for bi, b in enumerate(blocks):
        if b.program_visible:
            for i, w in enumerate(b.words):
                pmap[b.start + i] = w
                owner[b.start + i] = bi
    a = Analysis()
    a.owner = owner
    covered: dict[int, int] = {}                    # word address -> instruction start
    calls: set[int] = set()

    def trace(starts):
        work = list(starts)
        while work:
            pc = work.pop()
            while pc in pmap and pc not in a.code:
                if pc in covered:                    # lands inside another instruction
                    break
                w1 = pmap.get(pc + 1)
                ins = isa.decode(pmap[pc], w1)
                if ins is None or (ins.size == 2 and (pc + 1) not in pmap) or (ins.size == 2 and pc + 1 in covered):
                    break
                words = [pmap[pc + k] for k in range(ins.size)]
                a.code[pc] = (ins, words)
                for k in range(ins.size):
                    covered[pc + k] = pc
                for kind, t in _flow_targets(ins, pc):
                    if t in pmap and t not in a.code:
                        work.append(t)
                    if _is_call(ins) and kind in ("pabs", "prel", "ext_pabs", "ext_prel"):
                        calls.add(t)
                if _is_terminator(ins):
                    break
                pc += ins.size

    a.entries = {e for e in entries if e in pmap}
    trace(a.entries)
    if pointer_heuristic:
        # immediates that point just behind the end of traced code (after a jmp/bra/rts/rti) are taken as
        # code addresses: function pointers loaded with move #>func,Rn and called through jsr (Rn)
        while True:
            new = set()

            def candidate(v):
                if v not in pmap or v in covered:
                    return False
                prev = covered.get(v - 1)
                if prev is not None and _is_terminator(a.code[prev][0]):
                    return True
                return bool(entry_hint and entry_hint(v, pmap))

            for pc, (ins, _) in list(a.code.items()):
                for kind, v in ins.slots:
                    if kind == "ext_imm" and candidate(v):
                        new.add(v)
            # pointer tables: data words anywhere (X, Y or untraced P) holding such an address
            for bi, b in enumerate(blocks):
                if b.space not in ("p", "x", "y"):
                    continue
                for i, v in enumerate(b.words):
                    if b.program_visible and (b.start + i) in covered:
                        continue
                    if candidate(v) or v in a.pointer_entries:
                        new.add(v)
                        a.pointer_words.add((bi, i))
            new -= a.pointer_entries
            if not new:
                break
            a.pointer_entries |= new
            trace(new)

    # labels
    def name_for(t):
        return ("sub_" if t in calls else "loc_") + f"{t:06x}"

    for pc, (ins, _) in a.code.items():
        for kind, t in _flow_targets(ins, pc):
            if t in pmap and (t in a.code or t not in covered):
                a.labels.setdefault(t, name_for(t))
        if a.pointer_entries:
            for kind, v in ins.slots:
                if kind == "ext_imm" and v in a.pointer_entries:
                    a.labels.setdefault(v, name_for(v))
    for e in a.entries | a.pointer_entries:
        a.labels.setdefault(e, name_for(e))
    for t in list(a.labels):
        if t in calls:
            a.labels[t] = name_for(t)
    return a


def _label_fn(a: Analysis):
    def label(kind, target):
        if kind in FLOW_KINDS or (kind == "ext_imm" and target in a.pointer_entries):
            return a.labels.get(target)
        return None
    return label


def write_listing(blocks: list[MemBlock], entries: list[int], header: str = "",
                  pointer_heuristic: bool = True, entry_hint=None) -> tuple[list[str], Analysis]:
    """Source text per block (same order as `blocks`) and the analysis."""
    a = analyse(blocks, entries, pointer_heuristic, entry_hint)
    symbols = {name: addr for addr, name in a.labels.items()}
    label = _label_fn(a)
    texts = []
    for bi, b in enumerate(blocks):
        out = []
        if header:
            out += [f"; {line}" if line else ";" for line in header.splitlines()]
        out.append(f"; block {bi}: {b.space}:${b.start:06x}, {len(b.words)} words. {b.title}".rstrip())
        out.append(f"        org     {b.space}:${b.start:x}")
        i = 0
        n = len(b.words)
        data_run: list[tuple[int, int]] = []

        def flush():
            for k in range(0, len(data_run), 8):
                chunk = data_run[k:k + 8]
                vals = ",".join(a.labels[w] if (bi, ad - b.start) in a.pointer_words and w in a.labels
                                and a.owner.get(w) is not None else f"${w:06x}" for ad, w in chunk)
                out.append(f"        dc      {vals:<70s}; {chunk[0][0]:06x}")
            data_run.clear()

        while i < n:
            addr = b.start + i
            code = a.code.get(addr) if b.program_visible else None
            if code is not None and (code[1] != b.words[i:i + code[0].size]):
                code = None                         # this block's words are not the ones traced (overwritten)
            if addr in a.labels and b.program_visible and a.owner.get(addr) == bi:
                flush()
                out.append(f"{a.labels[addr]}:")
            if code is None or i + code[0].size > n:
                data_run.append((addr, b.words[i]))
                i += 1
                continue
            ins, words = code
            text = isa.render(ins, addr, label)
            try:
                ok = asm.assemble_line(text, addr, symbols) == words
            except asm.AsmError:
                ok = False
            flush()
            hexw = " ".join(f"{w:06x}" for w in words)
            if ok:
                op, _, rest = text.partition(" ")
                out.append(f"        {op:<8} {rest:<61s}; {addr:06x}  {hexw}")
            else:
                a.aliases += 1
                for k, w in enumerate(words):
                    note = f"  alias of: {text}" if k == 0 else ""
                    out.append(f"        dc      ${w:06x}{'':<63s}; {addr + k:06x}{note}")
            i += ins.size
        flush()
        texts.append("\n".join(out) + "\n")
    return texts, a
