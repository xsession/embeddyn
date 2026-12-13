"""DSP56300 assembler: the exact inverse of `isa.decode`.

Every encoding the decoder accepts is indexed by its operand template (numbers replaced by slots), so any line
the disassembler prints assembles back to the same words, and a hand-edited line assembles as long as it uses the
same syntax. The index is built once (about 10 s) and cached under ~/.cache/embeddyn.

Source format (one statement per line, `;` starts a comment):

    label:                      a label at column 0 (letters, digits, `_`, `.`, `@`)
    name   equ  expr            a constant
           org  p:$100          start a block in memory space p, x or y (any other name, e.g. `ypack`, is kept
                                as given: the block's space is just a tag for whoever packs the image)
           dc   expr[,expr...]  data words
           <instruction>        as printed by `isa.render`, labels allowed wherever an address or number goes

Expressions: `$hex`, decimal, `%binary`, a symbol, `*` (address of the statement), joined with + and -.
"""
from __future__ import annotations

import hashlib
import os
import pickle
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import isa

M24 = 0xFFFFFF

RESERVED = set(isa.REG6.values()) | set(isa.LREG) | {"x", "y", "l", "p", "forever", "mr", "ccr", "com", "eom"}
RESERVED |= {f"if{c}" for c in isa.CC} | {f"if{c}.u" for c in isa.CC}

_SLOT = re.compile(r"\{\d+\}")


class AsmError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------
# index


def _generic(template: str) -> str:
    return _SLOT.sub("{}", template)


def _add(index: dict, template: str, slots: list, code: int):
    key = _generic(template)
    slots = [slots[int(n)] for n in re.findall(r"\{(\d+)\}", template)]    # in text order
    kinds = tuple(k for k, _ in slots)
    ext = next((i for i, k in enumerate(kinds) if k.startswith("ext_")), None)
    entry = index.get(key)
    if entry is None:
        entry = index[key] = (kinds, ext, {})
    elif entry[0] != kinds:
        raise AssertionError(f"slot kinds differ for {key}")
    vals = tuple(v for i, (_, v) in enumerate(slots) if i != ext)
    entry[2].setdefault(vals, code)                 # the first (lowest) code wins for aliases


def build_index() -> dict:
    np_idx = isa.np_index()
    nonpar: dict = {}
    for w in range(1 << 20):
        i = int(np_idx[w])
        if i < 0:
            continue
        ins = isa.decode(w, 0)
        if ins is not None:
            _add(nonpar, ins.template, ins.slots, w)
    moves: dict = {}
    for f in range(1 << 16):
        w = f << 8
        if not isa.is_parallel(w):
            continue
        b = isa._B(0)
        try:
            mv = isa.move_field(b, w)
        except isa.Bad:
            continue
        if mv is None:
            continue
        _add(moves, mv, b.slots, f)
    alu = {}
    for opb, t in isa.ALU_TEXT.items():
        if t is not None:
            alu.setdefault(t, opb)
    return {"nonpar": nonpar, "moves": moves, "alu": alu}


_INDEX = None


def index() -> dict:
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    src = Path(isa.__file__).read_bytes() + Path(__file__).read_bytes()
    tag = hashlib.sha256(src).hexdigest()[:16]
    cache_dir = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "embeddyn"
    cache = cache_dir / f"dsp56300-asm-{tag}.pickle"
    if cache.exists():
        try:
            _INDEX = pickle.loads(cache.read_bytes())
            return _INDEX
        except Exception:                            # pragma: no cover - rebuild a damaged cache
            pass
    _INDEX = build_index()
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps(_INDEX, protocol=pickle.HIGHEST_PROTOCOL))
        tmp.replace(cache)
    except OSError:                                  # pragma: no cover - read-only home
        pass
    return _INDEX


# ---------------------------------------------------------------------------------------------------------
# expressions and operand templates

_IDENT = re.compile(r"[A-Za-z_.@][\w.@]*")
_TERM = re.compile(r"\$[0-9a-fA-F]+|%[01]+|\d+|[A-Za-z_.@][\w.@]*|\*")


def eval_expr(text: str, symbols: dict, pc: int) -> int:
    text = text.replace(" ", "")
    if not text:
        raise AsmError("empty expression")
    pos, total, sign = 0, 0, 1
    if text[0] in "+-":
        sign = -1 if text[0] == "-" else 1
        pos = 1
    while True:
        m = _TERM.match(text, pos)
        if not m:
            raise AsmError(f"bad expression '{text}'")
        t = m.group(0)
        if t.startswith("$"):
            v = int(t[1:], 16)
        elif t.startswith("%"):
            v = int(t[1:], 2)
        elif t.isdigit():
            v = int(t)
        elif t == "*":
            v = pc
        else:
            if t not in symbols:
                raise AsmError(f"undefined symbol '{t}'")
            v = symbols[t]
        total += sign * v
        pos = m.end()
        if pos == len(text):
            return total
        if text[pos] not in "+-":
            raise AsmError(f"bad expression '{text}'")
        sign = -1 if text[pos] == "-" else 1
        pos += 1


def templatize(operands: str) -> tuple[str, list[str]]:
    """Replace every number/symbol expression in an operand string by {}; returns (key, expressions)."""
    out, exprs = [], []
    i, n = 0, len(operands)
    while i < n:
        c = operands[i]
        start_expr = False
        if c == "$" or c == "%" and i + 1 < n and operands[i + 1] in "01" or c.isdigit():
            start_expr = True
        elif c == "-" and i + 1 < n and (operands[i + 1] == "$" or operands[i + 1].isdigit()) \
                and (i == 0 or operands[i - 1] in "<>#,( +"):
            start_expr = True
        elif c == "*" and (i == 0 or operands[i - 1] in "<>#,( "):
            start_expr = True
        elif _IDENT.match(operands, i) and (i == 0 or not (operands[i - 1].isalnum() or operands[i - 1] in "_.@")):
            word = _IDENT.match(operands, i).group(0)
            if word.lower() in RESERVED:
                out.append(word.lower())
                i += len(word)
                continue
            start_expr = True
        if not start_expr:
            out.append(c.lower())
            i += 1
            continue
        j = i
        depth_ok = True
        while j < n and operands[j] not in ",() " and depth_ok:
            j += 1
        exprs.append(operands[i:j])
        out.append("{}")
        i = j
    return "".join(out), exprs


def encode_slot(kind: str, value: int, pc: int) -> int:
    if kind in ("prel", "ext_prel"):
        return isa.sext((value - pc) & M24, 24)
    if kind == "ext_la":
        return (value - 1) & M24
    if kind == "ext_lar":
        return isa.sext((value - pc - 1) & M24, 24)
    if kind in ("disp", "ext_disp"):
        return isa.sext(value & M24, 24)
    return value & M24 if kind.startswith("ext_") else value


def _lookup(entry, exprs, symbols, pc, need_values):
    kinds, ext, table = entry
    if len(kinds) != len(exprs):
        return None
    if not need_values:
        return 0, (2 if ext is not None else 1), None
    vals, w1 = [], None
    for i, (k, e) in enumerate(zip(kinds, exprs)):
        v = encode_slot(k, eval_expr(e, symbols, pc), pc)
        if i == ext:
            w1 = v & M24
        else:
            vals.append(v)
    code = table.get(tuple(vals))
    if code is None:
        raise AsmError("operand out of range for this form")
    return code, (2 if ext is not None else 1), w1


def assemble_line(text: str, pc: int = 0, symbols: dict | None = None, need_values: bool = True) -> list[int]:
    """Assemble one instruction. With need_values=False only the length is wanted (words are zeros)."""
    symbols = symbols or {}
    idx = index()
    text = " ".join(text.split())
    if not text:
        return []
    parts = text.split(" ", 1)
    mnem = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""
    errors = []
    # non-parallel
    key, exprs = templatize(rest)
    full = f"{mnem} {key}" if rest else mnem
    entry = idx["nonpar"].get(full)
    if entry is not None:
        try:
            r = _lookup(entry, exprs, symbols, pc, need_values)
            if r:
                code, size, w1 = r
                return [code] + ([w1 if w1 is not None else 0] if size == 2 else [])
        except AsmError as e:
            errors.append(str(e))
    # parallel: ALU part is the mnemonic plus at most one operand token
    toks = text.split(" ")
    for n_alu in (1, 2):
        if len(toks) < n_alu:
            continue
        alu_t = " ".join(toks[:n_alu]).lower()
        if alu_t not in idx["alu"]:
            continue
        opb = idx["alu"][alu_t]
        moves = " ".join(toks[n_alu:])
        if not moves:
            mv_entry, mexprs = idx["moves"].get(""), []
        else:
            mkey, mexprs = templatize(moves)
            mv_entry = idx["moves"].get(mkey)
        if mv_entry is None:
            continue
        if moves.lower().startswith("if") and alu_t == "move":
            continue
        try:
            r = _lookup(mv_entry, mexprs, symbols, pc, need_values)
        except AsmError as e:
            errors.append(str(e))
            continue
        if r:
            f, size, w1 = r
            return [(f << 8) | opb] + ([w1 if w1 is not None else 0] if size == 2 else [])
    raise AsmError(errors[0] if errors else f"unknown instruction or operand form: '{text}'")


# ---------------------------------------------------------------------------------------------------------
# source files

_LABEL = re.compile(r"^([A-Za-z_.@][\w.@]*):(?:\s|$)")


@dataclass
class Block:
    space: str
    start: int
    words: list = field(default_factory=list)
    line: int = 0


@dataclass
class Line:
    """One statement that placed words: an instruction or a dc/ds (kind "insn", "dc", "ds")."""
    space: str
    address: int
    words: list
    kind: str
    text: str
    label: str | None
    where: str


@dataclass
class Program:
    blocks: list
    symbols: dict
    lines: list = field(default_factory=list)


def _statements(text: str, name: str):
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.split(";", 1)[0].rstrip()
        if not line.strip():
            continue
        label = None
        m = _LABEL.match(line)
        if m:
            label = m.group(1)
            line = line[m.end():]
        stmt = line.strip()
        yield no, label, stmt


def _split_args(s: str) -> list[str]:
    return [a.strip() for a in s.split(",")] if s.strip() else []


def assemble(text: str, name: str = "<source>", symbols: dict | None = None) -> Program:
    """Two passes: lengths and labels first, then the words."""
    return assemble_sources([(name, text)], symbols)


def assemble_sources(sources: list[tuple[str, str]], symbols: dict | None = None) -> Program:
    """Several source texts as one program (one symbol table, blocks in order)."""
    stmts = [(f"{name}:{no}", label, stmt) for name, text in sources for no, label, stmt in _statements(text, name)]
    for pass_no in (1, 2):
        syms = dict(symbols or {}) if pass_no == 1 else syms
        blocks: list[Block] = []
        lines: list[Line] = []
        cur = None
        for where, label, stmt in stmts:
            no = where
            try:
                op, _, args = stmt.partition(" ")
                opl = op.lower()
                if len(stmt.split()) >= 3 and stmt.split()[1].lower() == "equ":
                    nm, _, expr = stmt.split(None, 2)
                    if pass_no == 1:
                        try:
                            syms[nm] = eval_expr(expr, syms, 0)
                        except AsmError:
                            pass
                    else:
                        syms[nm] = eval_expr(expr, syms, 0)
                    continue
                if opl == "org":
                    sp, _, addr = args.strip().partition(":")
                    cur = Block(sp.strip().lower(), eval_expr(addr, syms, 0), [], no)
                    blocks.append(cur)
                    if label:
                        syms[label] = cur.start
                    continue
                if cur is None:
                    if not stmt and label:
                        raise AsmError("label before the first org")
                    if stmt:
                        raise AsmError("statement before the first org")
                pc = cur.start + len(cur.words) if cur else 0
                if label:
                    if pass_no == 1 and label in syms and label not in (symbols or {}):
                        raise AsmError(f"label '{label}' defined twice")
                    syms[label] = pc
                if not stmt:
                    continue
                if opl == "dc":
                    vals = _split_args(args)
                    if pass_no == 1:
                        cur.words.extend([0] * len(vals))
                    else:
                        cur.words.extend(eval_expr(v, syms, pc + i) & M24 for i, v in enumerate(vals))
                    lines.append(Line(cur.space, pc, cur.words[pc - cur.start:], "dc", stmt, label, no))
                    continue
                if opl == "ds":
                    cur.words.extend([0] * eval_expr(args, syms, pc))
                    lines.append(Line(cur.space, pc, cur.words[pc - cur.start:], "ds", stmt, label, no))
                    continue
                if opl == "end":
                    break
                cur.words.extend(assemble_line(stmt, pc, syms, need_values=pass_no == 2))
                lines.append(Line(cur.space, pc, cur.words[pc - cur.start:], "insn", stmt, label, no))
            except AsmError as e:
                raise AsmError(f"{where}: {e}") from None
    return Program(blocks, syms, lines)


def assemble_files(paths, symbols: dict | None = None) -> Program:
    return assemble_sources([(str(p), Path(p).read_text()) for p in paths], symbols)
