"""DSP56300 instruction decoder (DSP56300 Family Manual, appendix A; same pattern table as embeddyn's core).

`decode(w0, w1)` returns an `Insn`: its length in words, a text template and typed operand slots. Numbers are
never baked into the template, so the assembler (`asm.py`) can invert the decoder exactly, and a listing writer
can replace addresses by labels. Slot kinds:

  imm     immediate held in the opcode            ext_imm   immediate in the extension word
  abs     data address held in the opcode         ext_abs   data address in the extension word
  io      I/O address ($FFFFxx) in the opcode     ext_pabs  program address in the extension word
  pabs    program address in the opcode          ext_prel  PC-relative program address (extension word)
  prel    PC-relative program address (opcode)   ext_la    DO loop end (LA+1) in the extension word
  disp    signed displacement in the opcode       ext_lar   DOR loop end (PC-relative) in the extension word
                                                  ext_disp  signed displacement in the extension word

Syntax follows Motorola's with explicit size forcing: `<` short (in the opcode), `>` long (extension word),
`<<` I/O short. Every numeric operand is one slot; undecodable words come back as None.
"""
from __future__ import annotations

from dataclasses import dataclass, field

M24 = 0xFFFFFF

CC = ["cc", "ge", "ne", "pl", "nn", "ec", "lc", "gt", "cs", "lt", "eq", "mi", "nr", "es", "ls", "le"]

REG6 = {4: "x0", 5: "x1", 6: "y0", 7: "y1", 8: "a0", 9: "b0", 0xA: "a2", 0xB: "b2", 0xC: "a1", 0xD: "b1",
        0xE: "a", 0xF: "b", 0x2A: "ep", 0x30: "vba", 0x31: "sc", 0x38: "sz", 0x39: "sr", 0x3A: "omr",
        0x3B: "sp", 0x3C: "ssh", 0x3D: "ssl", 0x3E: "la", 0x3F: "lc"}
for _i in range(8):
    REG6[0x10 + _i] = f"r{_i}"
    REG6[0x18 + _i] = f"n{_i}"
    REG6[0x20 + _i] = f"m{_i}"

LREG = ["a10", "b10", "x", "y", "a", "b", "ab", "ba"]
ACC = ["a", "b"]
JJ = ["x0", "y0", "x1", "y1"]
QQ_SHIFT = ["y1", "x0", "y0", "x1"]                         # MPY/MAC (±)S,#n,D
QQQ = ["x0,x0", "y0,y0", "x1,x0", "y1,y0", "x0,y1", "y0,x0", "x1,y0", "y1,x1"]
QQQQ = ["x0,x0", "y0,y0", "x1,x0", "y1,y0", "x0,y1", "y0,x0", "x1,y0", "y1,x1",
        "x1,x1", "y1,y1", "x0,x1", "y0,y1", "y1,x0", "x0,y0", "y0,x1", "x1,y1"]
SSS = {2: "a1", 3: "b1", 4: "x0", 5: "y0", 6: "x1", 7: "y1"}   # shift counts, EXTRACT/INSERT/MERGE controls
QQQ_INS = {2: "a0", 3: "b0", 4: "x0", 5: "y0", 6: "x1", 7: "y1"}


def five_to_six(d: int) -> int:
    d &= 0x1F
    if d < 0x10:
        return d
    return (0x18 | (d & 7)) if d & 8 else (0x10 | (d & 7))


def movec_to_six(d: int) -> int | None:
    d &= 0x1F
    if d < 8:
        return 0x20 | d
    if d == 0x0A:
        return 0x2A
    if d == 0x10:
        return 0x30
    if d == 0x11:
        return 0x31
    if d >= 0x18:
        return 0x38 | (d & 7)
    return None


def sext(v: int, bits: int) -> int:
    v &= (1 << bits) - 1
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


@dataclass
class Insn:
    size: int
    template: str                                  # "{0}", "{1}" ... mark the slots
    slots: list = field(default_factory=list)      # [(kind, value)], value as encoded (displacements signed)

    @property
    def mnemonic(self) -> str:
        return self.template.split(" ", 1)[0]


class Bad(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------
# operand builders: each returns (text, slots, needs_ext)

class _B:
    """Collects template text and slots while an instruction is formatted."""

    def __init__(self, w1: int | None):
        self.w1 = w1
        self.slots: list = []
        self.ext = False

    def slot(self, kind: str, value: int) -> str:
        self.slots.append((kind, value))
        return "{%d}" % (len(self.slots) - 1)

    def extword(self, kind: str) -> str:
        if self.ext:
            raise Bad("two extension words")
        self.ext = True
        v = self.w1 if self.w1 is not None else 0
        if kind in ("ext_disp", "ext_prel", "ext_lar"):
            v = sext(v, 24)
        return self.slot(kind, v)

    def ea(self, mmmrrr: int, allow_imm: bool = True, abs_kind: str = "ext_abs") -> str:
        """Effective address text without the space prefix."""
        m, r = (mmmrrr >> 3) & 7, mmmrrr & 7
        if m == 0:
            return f"(r{r})-n{r}"
        if m == 1:
            return f"(r{r})+n{r}"
        if m == 2:
            return f"(r{r})-"
        if m == 3:
            return f"(r{r})+"
        if m == 4:
            return f"(r{r})"
        if m == 5:
            return f"(r{r}+n{r})"
        if m == 7:
            return f"-(r{r})"
        if r == 0:
            return ">" + self.extword(abs_kind)
        if r == 4 and allow_imm:
            return "#>" + self.extword("ext_imm")
        raise Bad("ea")

    def ea_mem(self, mmmrrr: int, space: str, allow_imm: bool = True, abs_kind: str = "ext_abs") -> str:
        t = self.ea(mmmrrr, allow_imm, abs_kind)
        return t if t.startswith("#") else f"{space}:{t}"


def reg6(code: int) -> str:
    try:
        return REG6[code & 0x3F]
    except KeyError:
        raise Bad("register") from None


def _f(pattern: str, op: int, letter: str) -> int:
    v = 0
    for i, ch in enumerate(pattern):
        if ch == letter:
            v = (v << 1) | ((op >> (23 - i)) & 1)
    return v


# ---------------------------------------------------------------------------------------------------------
# non-parallel instructions: (pattern, formatter); formatter(b, F) -> template text

def _bitops(name: str, b: _B, F, kind: str) -> str:
    bit = b.slot("imm", F("b"))
    if kind == "ea":
        return f"{name} #{bit},{b.ea_mem((F('M') << 3) | F('R'), 'xy'[F('S')], allow_imm=False)}"
    if kind == "aa":
        return f"{name} #{bit},{'xy'[F('S')]}:<{b.slot('abs', F('a'))}"
    if kind == "pp":
        return f"{name} #{bit},{'xy'[F('S')]}:<<{b.slot('io', 0xFFFFC0 | F('p'))}"
    if kind == "qq":
        return f"{name} #{bit},{'xy'[F('S')]}:<<{b.slot('io', 0xFFFF80 | F('q'))}"
    return f"{name} #{bit},{reg6(F('D'))}"


def _bitjump(name: str, b: _B, F, kind: str, rel: bool) -> str:
    text = _bitops(name, b, F, kind)
    return text + "," + b.extword("ext_prel" if rel else "ext_pabs")


def _mul_shift(name):
    def fmt(b, F):
        n = F("s")
        if n == 0:
            raise Bad("n=0")
        sign = "-" if F("k") else ""
        return f"{name} {sign}{QQ_SHIFT[F('Q')]},#{b.slot('imm', n)},{ACC[F('d')]}"
    return fmt


def _mul_imm(name):
    def fmt(b, F):
        sign = "-" if F("k") else ""
        return f"{name} {sign}#>{b.extword('ext_imm')},{JJ[F('q')]},{ACC[F('d')]}"
    return fmt


def _mulsu(name):
    def fmt(b, F):
        sign = "-" if F("k") else ""
        return f"{name}{'uu' if F('s') else 'su'} {sign}{QQQQ[F('Q')]},{ACC[F('d')]}"
    return fmt


def _dmac(b, F):
    ss = F("s")
    if ss == 1:
        raise Bad("dmac ss")
    sign = "-" if F("k") else ""
    return f"dmac{['ss', 'xx', 'su', 'uu'][ss]} {sign}{QQQQ[F('Q')]},{ACC[F('d')]}"


def _tcc(b, F):
    j = F("J")
    d = F("d")
    if j == 0:
        src = ACC[1 - d]
    elif j >= 4:
        src = JJ[j & 3]
    else:
        raise Bad("tcc")
    return f"t{CC[F('C')]} {src},{ACC[d]}"


def _tcc2(b, F):
    t = _tcc(b, F)
    return t + f" r{F('t')},r{F('T')}"


def _sss(code: int, table=SSS) -> str:
    try:
        return table[code]
    except KeyError:
        raise Bad("sss") from None


def _cmpu(b, F):
    g, d = F("g"), F("d")
    if g == 0:
        src = ACC[1 - d]
    elif g >= 4:
        src = JJ[g & 3]
    else:
        raise Bad("cmpu")
    return f"cmpu {src},{ACC[d]}"


def _movec_ctrl(F) -> str:
    c = movec_to_six(F("d"))
    if c is None:
        raise Bad("movec")
    return reg6(c)


def _movec_ea(b, F):
    mem = b.ea_mem((F("M") << 3) | F("R"), "xy"[F("S")])
    c = _movec_ctrl(F)
    return f"movec {mem},{c}" if F("W") else f"movec {c},{mem}"


def _movec_aa(b, F):
    mem = f"{'xy'[F('S')]}:<{b.slot('abs', F('a'))}"
    c = _movec_ctrl(F)
    return f"movec {mem},{c}" if F("W") else f"movec {c},{mem}"


def _movec_reg(b, F):
    c = _movec_ctrl(F)
    r = reg6(F("e"))
    return f"movec {r},{c}" if F("W") else f"movec {c},{r}"


def _movec_imm(b, F):
    return f"movec #<{b.slot('imm', F('i'))},{_movec_ctrl(F)}"


def _movem_ea(b, F):
    mem = b.ea_mem((F("M") << 3) | F("R"), "p", abs_kind="ext_pabs")
    r = reg6(F("d"))
    return f"movem {mem},{r}" if F("W") else f"movem {r},{mem}"


def _movem_aa(b, F):
    mem = f"p:<{b.slot('pabs', F('a'))}"
    r = reg6(F("d"))
    return f"movem {mem},{r}" if F("W") else f"movem {r},{mem}"


def _movep(b, F, periph: str, other: str) -> str:
    return f"movep {other},{periph}" if F("W") else f"movep {periph},{other}"


def _pp(b, F, sp_letter="s"):
    return f"{'xy'[F(sp_letter)]}:<<{b.slot('io', 0xFFFFC0 | F('p'))}"


def _movep_pp_ea(b, F):
    return _movep(b, F, _pp(b, F), b.ea_mem((F("M") << 3) | F("R"), "xy"[F("S")]))


def _movep_xqq_ea(b, F):
    return _movep(b, F, f"x:<<{b.slot('io', 0xFFFF80 | F('q'))}", b.ea_mem((F("M") << 3) | F("R"), "xy"[F("S")]))


def _movep_yqq_ea(b, F):
    return _movep(b, F, f"y:<<{b.slot('io', 0xFFFF80 | F('q'))}", b.ea_mem((F("M") << 3) | F("R"), "xy"[F("S")]))


def _movep_pp_p(b, F):
    return _movep(b, F, _pp(b, F), b.ea_mem((F("M") << 3) | F("R"), "p", allow_imm=False, abs_kind="ext_pabs"))


def _movep_qq_p(b, F):
    return _movep(b, F, f"{'xy'[F('S')]}:<<{b.slot('io', 0xFFFF80 | F('q'))}",
                  b.ea_mem((F("M") << 3) | F("R"), "p", allow_imm=False, abs_kind="ext_pabs"))


def _movep_pp_d(b, F):
    return _movep(b, F, _pp(b, F), reg6(F("d")))


def _movep_xqq_d(b, F):
    return _movep(b, F, f"x:<<{b.slot('io', 0xFFFF80 | F('q'))}", reg6(F("d")))


def _movep_yqq_d(b, F):
    return _movep(b, F, f"y:<<{b.slot('io', 0xFFFF80 | F('q'))}", reg6(F("d")))


def _move_long(space):
    def fmt(b, F):
        mem = f"{space}:(r{F('R')}+>{b.extword('ext_disp')})"
        r = reg6(F("D"))
        return f"move {mem},{r}" if F("W") else f"move {r},{mem}"
    return fmt


def _move_short(space):
    def fmt(b, F):
        reg = F("D")                       # DDDD: x0 x1 y0 y1 a0 b0 a2 b2 a1 b1 a b (0-3 reserved)
        if reg < 4:
            raise Bad("move short reg")
        mem = f"{space}:(r{F('R')}+<{b.slot('disp', sext(F('a'), 7))})"
        r = reg6(reg)
        return f"move {mem},{r}" if F("W") else f"move {r},{mem}"
    return fmt


def _lua(b, F):
    mm, r = F("M"), F("R")
    src = [f"(r{r})-n{r}", f"(r{r})+n{r}", f"(r{r})-", f"(r{r})+"][mm]
    return f"lua {src},{reg6(five_to_six(F('d')))}"


def _lua_rel(b, F):
    d = F("d")
    dst = f"n{d & 7}" if d & 8 else f"r{d & 7}"
    return f"lua (r{F('R')}+<{b.slot('disp', sext(F('a'), 7))}),{dst}"


def _lra_r(b, F):
    return f"lra r{F('R')},{reg6(F('d'))}"


def _lra_l(b, F):
    return f"lra >{b.extword('ext_prel')},{reg6(F('d'))}"


def _vsl(b, F):
    return f"vsl {ACC[F('S')]},{b.slot('imm', F('i'))},l:{b.ea((F('M') << 3) | F('R'), allow_imm=False)}"


def _do(name, kind, rel):
    end = "ext_lar" if rel else "ext_la"

    def fmt(b, F):
        if kind == "ea":
            src = b.ea_mem((F("M") << 3) | F("R"), "xy"[F("S")], allow_imm=False)
        elif kind == "aa":
            src = f"{'xy'[F('S')]}:<{b.slot('abs', F('a'))}"
        elif kind == "imm":
            src = f"#<{b.slot('imm', (F('h') << 8) | F('i'))}"
        elif kind == "reg":
            code = F("D")
            if code in (0x3C,):
                raise Bad("do ssh")
            src = reg6(code)
        else:
            src = "forever"
        return f"{name} {src},{b.extword(end)}"
    return fmt


def _rep(kind):
    def fmt(b, F):
        if kind == "ea":
            return f"rep {b.ea_mem((F('M') << 3) | F('R'), 'xy'[F('S')], allow_imm=False)}"
        if kind == "aa":
            return f"rep {'xy'[F('S')]}:<{b.slot('abs', F('a'))}"
        if kind == "imm":
            return f"rep #<{b.slot('imm', (F('h') << 8) | F('i'))}"
        return f"rep {reg6(F('d'))}"
    return fmt


def _imm_alu(name, long_form):
    def fmt(b, F):
        if long_form:
            return f"{name} #>{b.extword('ext_imm')},{ACC[F('d')]}"
        return f"{name} #<{b.slot('imm', F('i'))},{ACC[F('d')]}"
    return fmt


def _cc_suffix(base):
    return lambda b, F: f"{base}{CC[F('C')]}"


def _short_disp(F) -> int:
    return sext(F("a"), 9)


NP_TABLE = [
    ("000000000000000000000000", lambda b, F: "nop"),
    ("000000000000000000000101", lambda b, F: "illegal"),
    ("000000000000000000000110", lambda b, F: "trap"),
    ("00000000000000000001CCCC", _cc_suffix("trap")),
    ("000000000000001000000000", lambda b, F: "debug"),
    ("00000000000000110000CCCC", _cc_suffix("debug")),
    ("000000000000000010000110", lambda b, F: "wait"),
    ("000000000000000010000111", lambda b, F: "stop"),
    ("000000000000000010000100", lambda b, F: "reset"),
    ("000000000000000000000100", lambda b, F: "rti"),
    ("000000000000000000001100", lambda b, F: "rts"),
    ("000000000000000010001100", lambda b, F: "enddo"),
    ("000000000000000000000011", lambda b, F: "pflush"),
    ("000000000000000000000001", lambda b, F: "pflushun"),
    ("000000000000000000000010", lambda b, F: "pfree"),
    ("000000000000000000001111", lambda b, F: f"plockr >{b.extword('ext_prel')}"),
    ("000000000000000000001110", lambda b, F: f"punlockr >{b.extword('ext_prel')}"),
    ("0000101011MMMRRR10000001", lambda b, F: f"plock {b.ea((F('M') << 3) | F('R'), False, 'ext_pabs')}"),
    ("0000101111MMMRRR10000001", lambda b, F: f"punlock {b.ea((F('M') << 3) | F('R'), False, 'ext_pabs')}"),
    ("00000000000000100001CCCC", _cc_suffix("brk")),
    ("00000000000000000000100d", lambda b, F: f"inc {ACC[F('d')]}"),
    ("00000000000000000000101d", lambda b, F: f"dec {ACC[F('d')]}"),
    ("00000000iiiiiiii101110EE", lambda b, F: f"andi #{b.slot('imm', F('i'))},{['mr', 'ccr', 'com', 'eom'][F('E')]}"),
    ("00000000iiiiiiii111110EE", lambda b, F: f"ori #{b.slot('imm', F('i'))},{['mr', 'ccr', 'com', 'eom'][F('E')]}"),
    ("0000000101iiiiii1000d000", _imm_alu("add", False)),
    ("00000001010000001100d000", _imm_alu("add", True)),
    ("0000000101iiiiii1000d100", _imm_alu("sub", False)),
    ("00000001010000001100d100", _imm_alu("sub", True)),
    ("0000000101iiiiii1000d101", _imm_alu("cmp", False)),
    ("00000001010000001100d101", _imm_alu("cmp", True)),
    ("0000000101iiiiii1000d110", _imm_alu("and", False)),
    ("00000001010000001100d110", _imm_alu("and", True)),
    ("0000000101iiiiii1000d010", _imm_alu("or", False)),
    ("00000001010000001100d010", _imm_alu("or", True)),
    ("0000000101iiiiii1000d011", _imm_alu("eor", False)),
    ("00000001010000001100d011", _imm_alu("eor", True)),
    ("0000110000011101SiiiiiiD", lambda b, F: f"asl #{b.slot('imm', F('i'))},{ACC[F('S')]},{ACC[F('D')]}"),
    ("0000110000011100SiiiiiiD", lambda b, F: f"asr #{b.slot('imm', F('i'))},{ACC[F('S')]},{ACC[F('D')]}"),
    ("0000110000011110010SsssD", lambda b, F: f"asl {_sss(F('s'))},{ACC[F('S')]},{ACC[F('D')]}"),
    ("0000110000011110011SsssD", lambda b, F: f"asr {_sss(F('s'))},{ACC[F('S')]},{ACC[F('D')]}"),
    ("000011000001111010iiiiiD", lambda b, F: f"lsl #{b.slot('imm', F('i'))},{ACC[F('D')]}"),
    ("000011000001111011iiiiiD", lambda b, F: f"lsr #{b.slot('imm', F('i'))},{ACC[F('D')]}"),
    ("00001100000111100001sssD", lambda b, F: f"lsl {_sss(F('s'))},{ACC[F('D')]}"),
    ("00001100000111100011sssD", lambda b, F: f"lsr {_sss(F('s'))},{ACC[F('D')]}"),
    ("00001100000111100010sssD", lambda b, F: f"normf {_sss(F('s'))},{ACC[F('D')]}"),
    ("0000110000011110000000SD", lambda b, F: f"clb {ACC[F('S')]},{ACC[F('D')]}"),
    ("00001100000111111111gggd", _cmpu),
    ("0000000111011RRR0001d101", lambda b, F: f"norm r{F('R')},{ACC[F('d')]}"),
    ("000000011000000001JJd000", lambda b, F: f"div {JJ[F('J')]},{ACC[F('d')]}"),
    ("0000110000011010000sSSSD", lambda b, F: f"extract {_sss(F('S'))},{ACC[F('s')]},{ACC[F('D')]}"),
    ("0000110000011000000s000D", lambda b, F: f"extract #>{b.extword('ext_imm')},{ACC[F('s')]},{ACC[F('D')]}"),
    ("0000110000011010100sSSSD", lambda b, F: f"extractu {_sss(F('S'))},{ACC[F('s')]},{ACC[F('D')]}"),
    ("0000110000011000100s000D", lambda b, F: f"extractu #>{b.extword('ext_imm')},{ACC[F('s')]},{ACC[F('D')]}"),
    ("00001100000110110qqqSSSD", lambda b, F: f"insert {_sss(F('S'))},{_sss(F('q'), QQQ_INS)},{ACC[F('D')]}"),
    ("00001100000110010qqq000D", lambda b, F: f"insert #>{b.extword('ext_imm')},{_sss(F('q'), QQQ_INS)},{ACC[F('D')]}"),
    ("00001100000110111000SSSD", lambda b, F: f"merge {_sss(F('S'))},{ACC[F('D')]}"),
    ("00000001000sssss11QQdk00", _mul_shift("mpy")),
    ("00000001000sssss11QQdk10", _mul_shift("mac")),
    ("00000001000sssss11QQdk01", _mul_shift("mpyr")),
    ("00000001000sssss11QQdk11", _mul_shift("macr")),
    ("000000010100000111qqdk00", _mul_imm("mpyi")),
    ("000000010100000111qqdk10", _mul_imm("maci")),
    ("000000010100000111qqdk01", _mul_imm("mpyri")),
    ("000000010100000111qqdk11", _mul_imm("macri")),
    ("00000001001001111sdkQQQQ", _mulsu("mpy")),
    ("00000001001001101sdkQQQQ", _mulsu("mac")),
    ("000000010010010s1sdkQQQQ", _dmac),
    ("00000010CCCC00000JJJd000", _tcc),
    ("00000011CCCC0ttt0JJJdTTT", _tcc2),
    ("00000010CCCC1ttt00000TTT", lambda b, F: f"t{CC[F('C')]} r{F('t')},r{F('T')}"),
]

for _name, _sfx in (("bclr", "0S0"), ("bset", "0S1")):
    _hi = {"ea": "0000101001MMMRRR", "aa": "0000101000aaaaaa", "pp": "0000101010pppppp", "qq": "0000000100qqqqqq"}
    for _k, _p in _hi.items():
        NP_TABLE.append((_p + _sfx + "bbbbb", (lambda n, k: lambda b, F: _bitops(n, b, F, k))(_name, _k)))
NP_TABLE.append(("0000101011DDDDDD010bbbbb", lambda b, F: _bitops("bclr", b, F, "D")))
NP_TABLE.append(("0000101011DDDDDD011bbbbb", lambda b, F: _bitops("bset", b, F, "D")))
for _name, _sfx in (("bchg", "0S0"), ("btst", "0S1")):
    _hi = {"ea": "0000101101MMMRRR", "aa": "0000101100aaaaaa", "pp": "0000101110pppppp", "qq": "0000000101qqqqqq"}
    for _k, _p in _hi.items():
        NP_TABLE.append((_p + _sfx + "bbbbb", (lambda n, k: lambda b, F: _bitops(n, b, F, k))(_name, _k)))
NP_TABLE.append(("0000101111DDDDDD010bbbbb", lambda b, F: _bitops("bchg", b, F, "D")))
NP_TABLE.append(("0000101111DDDDDD011bbbbb", lambda b, F: _bitops("btst", b, F, "D")))

_BITJUMPS = [
    # name, rel, {kind: pattern}
    ("jclr", False, {"ea": "0000101001MMMRRR1S0bbbbb", "aa": "0000101000aaaaaa1S0bbbbb",
                     "pp": "0000101010pppppp1S0bbbbb", "qq": "0000000110qqqqqq1S0bbbbb", "D": "0000101011DDDDDD000bbbbb"}),
    ("jset", False, {"ea": "0000101001MMMRRR1S1bbbbb", "aa": "0000101000aaaaaa1S1bbbbb",
                     "pp": "0000101010pppppp1S1bbbbb", "qq": "0000000110qqqqqq1S1bbbbb", "D": "0000101011DDDDDD001bbbbb"}),
    ("jsclr", False, {"ea": "0000101101MMMRRR1S0bbbbb", "aa": "0000101100aaaaaa1S0bbbbb",
                      "pp": "0000101110pppppp1S0bbbbb", "qq": "0000000111qqqqqq1S0bbbbb", "D": "0000101111DDDDDD000bbbbb"}),
    ("jsset", False, {"ea": "0000101101MMMRRR1S1bbbbb", "aa": "0000101100aaaaaa1S1bbbbb",
                      "pp": "0000101110pppppp1S1bbbbb", "qq": "0000000111qqqqqq1S1bbbbb", "D": "0000101111DDDDDD001bbbbb"}),
    ("brclr", True, {"ea": "0000110010MMMRRR0S0bbbbb", "aa": "0000110010aaaaaa1S0bbbbb",
                     "pp": "0000110011pppppp0S0bbbbb", "qq": "0000010010qqqqqq0S0bbbbb", "D": "0000110011DDDDDD100bbbbb"}),
    ("brset", True, {"ea": "0000110010MMMRRR0S1bbbbb", "aa": "0000110010aaaaaa1S1bbbbb",
                     "pp": "0000110011pppppp0S1bbbbb", "qq": "0000010010qqqqqq0S1bbbbb", "D": "0000110011DDDDDD101bbbbb"}),
    ("bsclr", True, {"ea": "0000110110MMMRRR0S0bbbbb", "aa": "0000110110aaaaaa1S0bbbbb",
                     "pp": "0000110111pppppp0S0bbbbb", "qq": "0000010010qqqqqq1S0bbbbb", "D": "0000110111DDDDDD100bbbbb"}),
    ("bsset", True, {"ea": "0000110110MMMRRR0S1bbbbb", "aa": "0000110110aaaaaa1S1bbbbb",
                     "pp": "0000110111pppppp0S1bbbbb", "qq": "0000010010qqqqqq1S1bbbbb", "D": "0000110111DDDDDD101bbbbb"}),
]
for _name, _rel, _pats in _BITJUMPS:
    for _k, _p in _pats.items():
        NP_TABLE.append((_p, (lambda n, k, r: lambda b, F: _bitjump(n, b, F, k, r))(_name, _k, _rel)))

NP_TABLE += [
    ("00001101000100000100CCCC", lambda b, F: f"b{CC[F('C')]} >{b.extword('ext_prel')}"),
    ("00000101CCCC01aaaa0aaaaa", lambda b, F: f"b{CC[F('C')]} <{b.slot('prel', _short_disp(F))}"),
    ("0000110100011RRR0100CCCC", lambda b, F: f"b{CC[F('C')]} r{F('R')}"),
    ("000011010001000011000000", lambda b, F: f"bra >{b.extword('ext_prel')}"),
    ("00000101000011aaaa0aaaaa", lambda b, F: f"bra <{b.slot('prel', _short_disp(F))}"),
    ("0000110100011RRR11000000", lambda b, F: f"bra r{F('R')}"),
    ("00001101000100000000CCCC", lambda b, F: f"bs{CC[F('C')]} >{b.extword('ext_prel')}"),
    ("00000101CCCC00aaaa0aaaaa", lambda b, F: f"bs{CC[F('C')]} <{b.slot('prel', _short_disp(F))}"),
    ("0000110100011RRR0000CCCC", lambda b, F: f"bs{CC[F('C')]} r{F('R')}"),
    ("000011010001000010000000", lambda b, F: f"bsr >{b.extword('ext_prel')}"),
    ("00000101000010aaaa0aaaaa", lambda b, F: f"bsr <{b.slot('prel', _short_disp(F))}"),
    ("0000110100011RRR10000000", lambda b, F: f"bsr r{F('R')}"),
    ("00001110CCCCaaaaaaaaaaaa", lambda b, F: f"j{CC[F('C')]} <{b.slot('pabs', F('a'))}"),
    ("0000101011MMMRRR1010CCCC", lambda b, F: f"j{CC[F('C')]} {b.ea((F('M') << 3) | F('R'), False, 'ext_pabs')}"),
    ("0000101011MMMRRR10000000", lambda b, F: f"jmp {b.ea((F('M') << 3) | F('R'), False, 'ext_pabs')}"),
    ("000011000000aaaaaaaaaaaa", lambda b, F: f"jmp <{b.slot('pabs', F('a'))}"),
    ("00001111CCCCaaaaaaaaaaaa", lambda b, F: f"js{CC[F('C')]} <{b.slot('pabs', F('a'))}"),
    ("0000101111MMMRRR1010CCCC", lambda b, F: f"js{CC[F('C')]} {b.ea((F('M') << 3) | F('R'), False, 'ext_pabs')}"),
    ("0000101111MMMRRR10000000", lambda b, F: f"jsr {b.ea((F('M') << 3) | F('R'), False, 'ext_pabs')}"),
    ("000011010000aaaaaaaaaaaa", lambda b, F: f"jsr <{b.slot('pabs', F('a'))}"),
    ("0000011001MMMRRR0S000000", _do("do", "ea", False)),
    ("0000011000aaaaaa0S000000", _do("do", "aa", False)),
    ("00000110iiiiiiii1000hhhh", _do("do", "imm", False)),
    ("0000011011DDDDDD00000000", _do("do", "reg", False)),
    ("000000000000001000000011", _do("do", "forever", False)),
    ("0000011001MMMRRR0S010000", _do("dor", "ea", True)),
    ("0000011000aaaaaa0S010000", _do("dor", "aa", True)),
    ("00000110iiiiiiii1001hhhh", _do("dor", "imm", True)),
    ("0000011011DDDDDD00010000", _do("dor", "reg", True)),
    ("000000000000001000000010", _do("dor", "forever", True)),
    ("0000011001MMMRRR0S100000", _rep("ea")),
    ("0000011000aaaaaa0S100000", _rep("aa")),
    ("00000110iiiiiiii1010hhhh", _rep("imm")),
    ("0000011011dddddd00100000", _rep("reg")),
    ("00000101W1MMMRRR0S1ddddd", _movec_ea),
    ("00000101W0aaaaaa0S1ddddd", _movec_aa),
    ("00000100W1eeeeee101ddddd", _movec_reg),
    ("00000101iiiiiiii101ddddd", _movec_imm),
    ("00000111W1MMMRRR10dddddd", _movem_ea),
    ("00000111W0aaaaaa00dddddd", _movem_aa),
    ("0000100sW1MMMRRR1Spppppp", _movep_pp_ea),
    ("00000111W1MMMRRR0Sqqqqqq", _movep_xqq_ea),
    ("00000111W0MMMRRR1Sqqqqqq", _movep_yqq_ea),
    ("0000100sW1MMMRRR01pppppp", _movep_pp_p),
    ("000000001WMMMRRR0Sqqqqqq", _movep_qq_p),
    ("0000100sW1dddddd00pppppp", _movep_pp_d),
    ("00000100W1dddddd1q0qqqqq", _movep_xqq_d),
    ("00000100W1dddddd0q1qqqqq", _movep_yqq_d),
    ("0000101001110RRR1WDDDDDD", _move_long("x")),
    ("0000101101110RRR1WDDDDDD", _move_long("y")),
    ("0000001aaaaaaRRR1a0WDDDD", _move_short("x")),
    ("0000001aaaaaaRRR1a1WDDDD", _move_short("y")),
    ("00000100010MMRRR000ddddd", _lua),
    ("0000010000aaaRRRaaaadddd", _lua_rel),
    ("0000010011000RRR000ddddd", _lra_r),
    ("0000010001000000010ddddd", _lra_l),
    ("0000101S11MMMRRR110i0000", _vsl),
]


def _compile(table):
    out = []
    for pat, fmt in table:
        assert len(pat) == 24, pat
        mask = value = 0
        for i, ch in enumerate(pat):
            if ch in "01":
                mask |= 1 << (23 - i)
                if ch == "1":
                    value |= 1 << (23 - i)
        out.append((bin(mask).count("1"), mask, value, pat, fmt))
    out.sort(key=lambda e: -e[0])               # most fixed bits first, as the core does
    return [(m, v, p, f) for _, m, v, p, f in out]


NP = _compile(NP_TABLE)


_NP_INDEX = None


def np_index():
    """Entry number (into NP) of every non-parallel first word $000000-$0FFFFF; -1 when undefined."""
    global _NP_INDEX
    if _NP_INDEX is None:
        try:
            import numpy as np
        except ImportError:                          # pragma: no cover - slow fallback
            _NP_INDEX = [next((i for i, (m, v, _, _) in enumerate(NP) if w & m == v), -1) for w in range(1 << 20)]
            return _NP_INDEX
        words = np.arange(1 << 20, dtype=np.uint32)
        idx = np.full(1 << 20, -1, dtype=np.int16)
        for i, (mask, value, _, _) in enumerate(NP):
            if mask & 0xF00000 != 0xF00000:
                continue
            hit = (idx < 0) & ((words & mask) == value)
            idx[hit] = i
        _NP_INDEX = idx
    return _NP_INDEX


def np_entry(op: int):
    if op & 0xF00000:
        return None
    i = int(np_index()[op])
    if i < 0:
        return None
    _, _, pat, fmt = NP[i]
    return pat, fmt


# ---------------------------------------------------------------------------------------------------------
# parallel instructions

def alu_text(opb: int) -> str | None:
    """Data ALU operation of a parallel instruction (bits 7..0); None when reserved."""
    d = (opb >> 3) & 1
    D, other = ACC[d], ACC[1 - d]
    if opb & 0x80:
        q, k, kind = (opb >> 4) & 7, (opb >> 2) & 1, opb & 3
        name = ["mpy", "mpyr", "mac", "macr"][kind]
        return f"{name} {'-' if k else ''}{QQQ[q]},{D}"
    jjj, kkk = (opb >> 4) & 7, opb & 7
    if jjj == 0:
        if kkk == 0:
            return "move" if d == 0 else None
        return {1: f"tfr {other},{D}", 2: f"addr {other},{D}", 3: f"tst {D}", 5: f"cmp {other},{D}",
                6: f"subr {other},{D}", 7: f"cmpm {other},{D}"}.get(kkk)
    if jjj == 1:
        if kkk == 5:
            return "max a,b" if d else "maxm a,b"
        return {0: f"add {other},{D}", 1: f"rnd {D}", 2: f"addl {other},{D}", 3: f"clr {D}",
                4: f"sub {other},{D}", 6: f"subl {other},{D}", 7: f"not {D}"}[kkk]
    if jjj in (2, 3):
        s = "xy"[jjj - 2]
        if kkk in (0, 1, 4, 5):
            return f"{['add', 'adc', '', '', 'sub', 'sbc'][kkk]} {s},{D}"
        return {2: ["asr", "asl"], 3: ["lsr", "lsl"], 6: ["abs", "neg"], 7: ["ror", "rol"]}[kkk][jjj - 2] + f" {D}"
    src = JJ[jjj & 3]
    return f"{['add', 'tfr', 'or', 'eor', 'sub', 'cmp', 'and', 'cmpm'][kkk]} {src},{D}"


ALU_TEXT = {opb: alu_text(opb) for opb in range(256)}


def _reg_any(code: int) -> str:
    if code < 4:
        raise Bad("reg")
    return reg6(code)


def move_field(b: _B, op: int) -> str | None:
    """Parallel move text for a parallel instruction; '' for no move."""
    f = op >> 8
    if op & 0xFE4000 == 0x080000:                   # X:R / R:Y class II
        d = (op >> 16) & 1
        mem_ea = (op >> 8) & 0x3F
        if (op >> 15) & 1:
            return f"y0,{ACC[d]} {ACC[d]},{b.ea_mem(mem_ea, 'y', allow_imm=False)}"
        return f"{ACC[d]},{b.ea_mem(mem_ea, 'x', allow_imm=False)} x0,{ACC[d]}"
    top = f >> 12
    if top >= 8:                                    # XY
        ee, ff = (op >> 18) & 3, (op >> 16) & 3
        wx, wy = (op >> 15) & 1, (op >> 22) & 1
        xmm, xrn = (op >> 11) & 3, (op >> 8) & 7
        ymm, yrn = (op >> 20) & 3, ((op >> 13) & 3) | (0 if xrn & 4 else 4)
        modes = ["(r{r})", "(r{r})+n{r}", "(r{r})-", "(r{r})+"]
        xa, ya = modes[xmm].format(r=xrn), modes[ymm].format(r=yrn)
        xr, yr = ["x0", "x1", "a", "b"][ee], ["y0", "y1", "a", "b"][ff]
        xt = f"x:{xa},{xr}" if wx else f"{xr},x:{xa}"
        yt = f"y:{ya},{yr}" if wy else f"{yr},y:{ya}"
        return f"{xt} {yt}"
    if top == 1:
        w = (op >> 15) & 1
        mem_ea = (op >> 8) & 0x3F
        if not (op >> 14) & 1:                      # X:R class I
            ff, d, Fb = (op >> 18) & 3, (op >> 17) & 1, (op >> 16) & 1
            r = ["x0", "x1", "a", "b"][ff]
            mem = b.ea_mem(mem_ea, "x", allow_imm=bool(w))
            first = f"{mem},{r}" if w else f"{r},{mem}"
            return f"{first} {ACC[d]},{['y0', 'y1'][Fb]}"
        d, e, ff = (op >> 19) & 1, (op >> 18) & 1, (op >> 16) & 3
        r = ["y0", "y1", "a", "b"][ff]
        mem = b.ea_mem(mem_ea, "y", allow_imm=bool(w))
        second = f"{mem},{r}" if w else f"{r},{mem}"
        return f"{ACC[d]},{['x0', 'x1'][e]} {second}"
    if top == 2:
        if f & 0xFFE0 == 0x2000:
            if f & 0xFF == 0:
                return ""
            return None
        if f & 0xFFF0 == 0x2020:
            return f"if{CC[f & 15]}"
        if f & 0xFFF0 == 0x2030:
            return f"if{CC[f & 15]}.u"
        if f & 0xFFE0 == 0x2040:
            mm, r = (op >> 11) & 3, (op >> 8) & 7
            return [f"(r{r})-n{r}", f"(r{r})+n{r}", f"(r{r})-", f"(r{r})+"][mm]
        if f & 0xFC00 == 0x2000:
            src, dst = five_to_six((op >> 13) & 0x1F), five_to_six((op >> 8) & 0x1F)
            return f"{_reg_any(src)},{_reg_any(dst)}"
        dst = five_to_six((op >> 16) & 0x1F)
        return f"#<{b.slot('imm', (op >> 8) & 0xFF)},{_reg_any(dst)}"
    if top == 3:
        dst = five_to_six((op >> 16) & 0x1F)
        return f"#<{b.slot('imm', (op >> 8) & 0xFF)},{_reg_any(dst)}"
    # top 4..7: X/Y and L moves
    w = (op >> 15) & 1
    if (op >> 14) & 1:
        mem_ea = (op >> 8) & 0x3F
        addr = None
    else:
        mem_ea = None
        addr = (op >> 8) & 0x3F
    if f & 0xF400 == 0x4000:
        lll = (((op >> 19) & 1) << 2) | ((op >> 16) & 3)
        if mem_ea is not None:
            mem = b.ea_mem(mem_ea, "l", allow_imm=False)
        else:
            mem = f"l:<{b.slot('abs', addr)}"
        return f"{mem},{LREG[lll]}" if w else f"{LREG[lll]},{mem}"
    reg = five_to_six((((op >> 20) & 3) << 3) | ((op >> 16) & 7))
    space = "y" if (op >> 19) & 1 else "x"
    if mem_ea is not None:
        mem = b.ea_mem(mem_ea, space, allow_imm=bool(w))
    else:
        mem = f"{space}:<{b.slot('abs', addr)}"
    r = _reg_any(reg)
    return f"{mem},{r}" if w else f"{r},{mem}"


def is_parallel(op: int) -> bool:
    return bool(op & 0xF00000) or (op & 0xFE4000) == 0x080000


def decode(w0: int, w1: int | None = None) -> Insn | None:
    """Decode the instruction whose first word is w0 (w1: the following word, if any)."""
    w0 &= M24
    b = _B(w1)
    try:
        if is_parallel(w0):
            alu = ALU_TEXT[w0 & 0xFF]
            if alu is None:
                return None
            mv = move_field(b, w0)
            if mv is None:
                return None
            if mv.startswith("if"):
                if alu == "move":
                    return None
                text = f"{alu} {mv}"
            else:
                text = f"{alu} {mv}" if mv else alu
        else:
            e = np_entry(w0)
            if e is None:
                return None
            pat, fmt = e
            text = fmt(b, lambda letter: _f(pat, w0, letter))
    except Bad:
        return None
    size = 2 if b.ext else 1
    if size == 2 and w1 is None:
        pass                                        # caller only asked for the shape
    return Insn(size, text, b.slots)


# ---------------------------------------------------------------------------------------------------------
# rendering

REL_KINDS = {"prel", "ext_prel", "ext_lar"}
PROGRAM_KINDS = {"pabs", "ext_pabs", "prel", "ext_prel", "ext_la", "ext_lar"}


def hexnum(v: int) -> str:
    return f"-${-v:x}" if v < 0 else f"${v:x}"


def slot_target(kind: str, value: int, pc: int) -> int:
    """Absolute value a slot stands for (program targets resolved against pc)."""
    if kind in ("prel", "ext_prel"):
        return (pc + value) & M24
    if kind == "ext_la":
        return (value + 1) & M24
    if kind == "ext_lar":
        return (pc + value + 1) & M24
    return value


def render(insn: Insn, pc: int = 0, label=None) -> str:
    """Text of an instruction; label(kind, address) may return a symbol for program/data addresses."""
    parts = []
    for kind, value in insn.slots:
        target = slot_target(kind, value, pc)
        name = label(kind, target) if label else None
        if name:
            parts.append(name)
        elif kind in ("disp", "ext_disp"):
            parts.append(hexnum(value))
        else:
            parts.append(hexnum(target))
    return insn.template.format(*parts)


def disassemble_words(words: list[int], base: int = 0):
    """Linear sweep: yields (address, words, text)."""
    i = 0
    while i < len(words):
        w1 = words[i + 1] if i + 1 < len(words) else None
        ins = decode(words[i], w1)
        if ins is None or (ins.size == 2 and w1 is None):
            yield base + i, words[i:i + 1], f"dc ${words[i]:06x}"
            i += 1
            continue
        yield base + i, words[i:i + ins.size], render(ins, base + i)
        i += ins.size
