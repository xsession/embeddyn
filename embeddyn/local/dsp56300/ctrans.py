"""C statements for single DSP56300 instructions, from the opcode fields (used by cgen.py).

    translate(pc, words) -> Native(body, flow, ...) or None

The statements use the primitives of c_runtime/dsp_ops.h and the register names of dsp_gen.h (A, B, X0, R0, ...).
A parallel instruction becomes: read the move sources (and update the address registers), the ALU operation, write
the move destinations; a move into the accumulator the ALU operation writes is dropped, as on the chip.

None means "leave it to the interpreter": instructions that act on the system around the core (DEBUG, TRAP, WAIT,
STOP, RESET, ILLEGAL, the cache control instructions) and undefined words.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import isa

M24 = 0xFFFFFF
DATA = ("X0", "Y0", "X1", "Y1")                    # JJ / qq
QQ_SHIFT = ("Y1", "X0", "Y0", "X1")                # MPY S,#n
QQQ = (("X0", "X0"), ("Y0", "Y0"), ("X1", "X0"), ("Y1", "Y0"), ("X0", "Y1"), ("Y0", "X0"), ("X1", "Y0"), ("Y1", "X1"))
_P = "X0", "Y0", "X1", "Y1"
QQQQ = tuple((_P[a], _P[b]) for a, b in ((0, 0), (1, 1), (2, 0), (3, 1), (0, 3), (1, 0), (2, 1), (3, 2), (2, 2),
                                         (3, 3), (0, 2), (1, 3), (3, 0), (0, 1), (1, 2), (2, 3)))
SPACE = ("SP_X", "SP_Y")
EA_FN = {0: "rn_dec_n(s, {})", 1: "rn_inc_n(s, {})", 2: "rn_dec(s, {})", 3: "rn_inc(s, {})", 4: "R{}",
         5: "rn_plus_n(s, {})", 7: "rn_predec(s, {})"}
SR_CODE, LA_CODE = 0x39, 0x3E
A_CODE, B_CODE = 0x0E, 0x0F


@dataclass
class Native:
    """body: C statements. flow: ("seq",) falls through; ("jump", t) with t an address or a C expression (string);
    ("cjump", cond, t), ("call", t), ("ccall", cond, t), ("ret",), ("rti",), ("brk", cond), ("loop", la, count)."""
    body: list = field(default_factory=list)
    flow: tuple = ("seq",)
    leave: bool = False                            # back to the dispatch loop afterwards (SR written: new mask)
    rep: bool = False                              # a REP: the next instruction repeats


class Unsupported(Exception):
    pass


def hx(v, n=6):
    return f"0x{v & M24:0{n}x}"


def reg_get(code):
    """C expression for a register read by its six-bit code (A and B through the limiter)."""
    g, n = code >> 3, code & 7
    if g == 0 and n >= 4:
        return ("X0", "X1", "Y0", "Y1")[n - 4]
    if g == 1:
        return ("part0(A)", "part0(B)", "part2(A)", "part2(B)", "part1(A)", "part1(B)", "limit(s, A)", "limit(s, B)")[n]
    if g in (2, 3, 4):
        return "RNM"[g - 2] + str(n)
    if code == 0x2A:
        return "s->ep"
    if code in (0x30, 0x31):
        return ("s->vba", "s->sc")[n]
    if g == 7:
        return ("s->sz", "SR", "s->omr", "s->sp", "ssh_pop(s)", "s->ssl[s->sp & 15]", "LA", "LC")[n]
    raise Unsupported("register")


def reg_set(code, v):
    g, n = code >> 3, code & 7
    if g == 0 and n >= 4:
        return f"{('X0', 'X1', 'Y0', 'Y1')[n - 4]} = {v};"
    if g == 1:
        d = "AB"[n & 1]
        return f"{d} = word({v});" if n >= 6 else f"{d} = set{(0, 2, 1)[n >> 1]}({d}, {v});"
    if g in (2, 3, 4):
        return f"{'RNM'[g - 2]}{n} = {v};"
    if code == 0x2A:
        return f"s->ep = {v};"
    if code == 0x30:
        return f"s->vba = {v} & 0xffff00;"
    if code == 0x31:
        return f"s->sc = {v} & 0x1f;"
    if g == 7:
        return (f"s->sz = {v};", f"SR = {v};", f"s->omr = {v};", f"s->sp = {v} & 0x3f;", f"ssh_push(s, {v});",
                f"s->ssl[s->sp & 15] = {v};", f"LA = {v};", f"LC = {v};")[n]
    raise Unsupported("register")


def ea(mode, rn, ext):
    """(C expression of the effective address, is immediate)"""
    if mode == 6:
        if ext is None or rn not in (0, 4):
            raise Unsupported("addressing mode")
        return hx(ext), rn == 4
    return EA_FN[mode].format(rn), False


def rd(space, addr):
    return f"RD({space}, {addr})"


class _Moves:
    """Collects the reads and the writes of a parallel move."""

    def __init__(self):
        self.reads, self.writes, self.n = [], [], 0

    def tmp(self, expr):
        if expr.startswith("0x"):                  # a constant; everything else is read before the ALU writes
            return expr
        name = f"t{self.n}"
        self.n += 1
        self.reads.append(f"uint32_t {name} = {expr};")
        return name

    def to_reg(self, code, expr):
        self.writes.append(("reg", code, self.tmp(expr)))

    def to_mem(self, space, addr, expr):
        v = self.tmp(expr)                         # the value first: a stored Rn is the one before its update
        a = addr if addr.startswith("0x") else self.tmp(addr)
        self.writes.append(("mem", space, a, v))


def _five(d):
    return isa.five_to_six(d)


def _imm8(code, i):
    return hx(i << 16) if 4 <= code <= 7 or code in (A_CODE, B_CODE) else hx(i)


def _parallel_moves(op, ext):
    m = _Moves()
    f, top = op >> 8, op >> 20
    mode, rn = (op >> 11) & 7, (op >> 8) & 7
    w = (op >> 15) & 1
    if op & 0xFE4000 == 0x080000:                  # A,X:ea X0,A / Y0,A A,Y:ea
        d = A_CODE + ((op >> 16) & 1)
        addr, imm = ea(mode, rn, ext)
        if imm:
            raise Unsupported("immediate store")
        sp, src = (SPACE[1], "Y0") if w else (SPACE[0], "X0")
        m.to_mem(sp, addr, reg_get(d))
        m.to_reg(d, src)
        return m
    if top >= 8:                                   # X: and Y: at once
        modes = (4, 1, 2, 3)
        xrn = rn
        yrn = ((op >> 13) & 3) | (0 if xrn & 4 else 4)
        xa, _ = ea(modes[(op >> 11) & 3], xrn, None)
        ya, _ = ea(modes[(op >> 20) & 3], yrn, None)
        xr = (4, 5, A_CODE, B_CODE)[(op >> 18) & 3]
        yr = (6, 7, A_CODE, B_CODE)[(op >> 16) & 3]
        for sp, addr, reg, write in ((SPACE[0], xa, xr, w), (SPACE[1], ya, yr, (op >> 22) & 1)):
            if write:
                m.to_reg(reg, rd(sp, addr))
            else:
                m.to_mem(sp, addr, reg_get(reg))
        return m
    if top == 1:                                   # X:R and R:Y class I
        addr, imm = ea(mode, rn, ext)
        if (op >> 14) & 1:
            sp, reg = SPACE[1], (6, 7, A_CODE, B_CODE)[(op >> 16) & 3]
            src, dst = A_CODE + ((op >> 19) & 1), 5 if (op >> 18) & 1 else 4
        else:
            sp, reg = SPACE[0], (4, 5, A_CODE, B_CODE)[(op >> 18) & 3]
            src, dst = A_CODE + ((op >> 17) & 1), 7 if (op >> 16) & 1 else 6
        if w:
            m.to_reg(reg, addr if imm else rd(sp, addr))
        elif imm:
            raise Unsupported("immediate store")
        else:
            m.to_mem(sp, addr, reg_get(reg))
        m.to_reg(dst, reg_get(src))
        return m
    if top == 2 and f & 0xFC00 == 0x2000:
        if f == 0x2000:
            return m                               # no move
        if f & 0xFFE0 == 0x2040:                   # address register update only
            m.reads.append(ea((op >> 11) & 3, rn, None)[0] + ";")
            return m
        if f & 0xFFE0 == 0x2000:
            raise Unsupported("move field")
        m.to_reg(_five((op >> 8) & 31), reg_get(_five((op >> 13) & 31)))
        return m
    if top in (2, 3):                              # short immediate
        dst = _five((op >> 16) & 31)
        m.to_reg(dst, _imm8(dst, (op >> 8) & 0xFF))
        return m
    # 4..7: one X: or Y: or L: move
    imm = False
    if (op >> 14) & 1:
        addr, imm = ea(mode, rn, ext)
    else:
        addr = hx((op >> 8) & 0x3F)
    if f & 0xF400 == 0x4000:
        lll = ((op >> 17) & 4) | ((op >> 16) & 3)
        if imm:
            raise Unsupported("immediate long move")
        if w:
            a = addr if addr.startswith("0x") else m.tmp(addr)
            m.writes.append(("long", lll, m.tmp(rd(SPACE[0], a)), m.tmp(rd(SPACE[1], a))))
            return m
        if lll in (4, 5):
            m.reads.append(f"int64_t v = to_bus(s, {'AB'[lll & 1]});")
            hi, lo = "part1(v)", "part0(v)"
        else:
            hi, lo = (("part1(A)", "part0(A)"), ("part1(B)", "part0(B)"), ("X1", "X0"), ("Y1", "Y0"), None, None,
                      ("limit(s, A)", "limit(s, B)"), ("limit(s, B)", "limit(s, A)"))[lll]
        hi, lo = m.tmp(hi), m.tmp(lo)
        a = addr if addr.startswith("0x") else m.tmp(addr)
        m.writes += [("mem", SPACE[0], a, hi), ("mem", SPACE[1], a, lo)]
        return m
    reg = _five((((op >> 20) & 3) << 3) | ((op >> 16) & 7))
    sp = SPACE[(op >> 19) & 1]
    if w:
        m.to_reg(reg, addr if imm else rd(sp, addr))
    elif imm:
        raise Unsupported("immediate store")
    else:
        m.to_mem(sp, addr, reg_get(reg))
    return m


def _alu(opb):
    """(C statement or None, accumulator written: 0 A, 1 B, None)"""
    d = (opb >> 3) & 1
    D, O = "AB"[d], "BA"[d]
    if opb & 0x80:
        a, b = QQQ[(opb >> 4) & 7]
        p = f"{'-' if opb & 4 else ''}mul({a}, {b})"
        fn = ("alu_mpy", "alu_mpyr", "alu_mac", "alu_macr")[opb & 3]
        return f"{D} = {fn}(s, {D + ', ' if opb & 2 else ''}{p});", d
    jjj, kkk = (opb >> 4) & 7, opb & 7

    def two(fn, src):
        return f"{D} = {fn}(s, {D}, {src});", d

    if jjj == 0:
        if kkk == 0 and d == 0:
            return None, None
        r = {1: (f"{D} = {O};", d), 2: two("alu_addr", O), 3: (f"alu_tst(s, {D});", None),
             5: (f"alu_cmp(s, {D}, {O});", None), 6: two("alu_subr", O), 7: (f"alu_cmpm(s, {D}, {O});", None)}.get(kkk)
        if r is None:
            raise Unsupported("ALU code")
        return r
    if jjj == 1:
        return (two("alu_add", O), (f"{D} = alu_rnd(s, {D});", d), two("alu_addl", O), (f"{D} = alu_clr(s);", d),
                two("alu_sub", O), (f"B = {'alu_max' if d else 'alu_maxm'}(s, A, B);", 1), two("alu_subl", O),
                (f"{D} = alu_not(s, {D});", d))[kkk]
    if jjj in (2, 3):
        src = "lword(Y1, Y0)" if jjj == 3 else "lword(X1, X0)"
        if kkk in (0, 1, 4, 5):
            return two({0: "alu_add", 1: "alu_adc", 4: "alu_sub", 5: "alu_sbc"}[kkk], src)
        one = {(2, 2): "alu_asr(s, {}, 1)", (3, 2): "alu_asl(s, {}, 1)", (2, 3): "alu_lsr(s, {}, 1)",
               (3, 3): "alu_lsl(s, {}, 1)", (2, 6): "alu_abs(s, {})", (3, 6): "alu_neg(s, {})",
               (2, 7): "alu_ror(s, {})", (3, 7): "alu_rol(s, {})"}[jjj, kkk]
        return f"{D} = {one.format(D)};", d
    r = DATA[jjj & 3]
    return (two("alu_add", f"word({r})"), (f"{D} = word({r});", d), two("alu_or", r), two("alu_eor", r),
            two("alu_sub", f"word({r})"), (f"alu_cmp(s, {D}, word({r}));", None), two("alu_and", r),
            (f"alu_cmpm(s, {D}, word({r}));", None))[kkk]


def _long_write(lll, hi, lo, dest):
    if lll < 2:
        d = "AB"[lll]
        return [] if dest == lll else [f"{d} = set10({d}, {hi}, {lo});"]
    if lll < 4:
        r = "XY"[lll - 2]
        return [f"{r}1 = {hi};", f"{r}0 = {lo};"]
    if lll < 6:
        return [] if dest == lll - 4 else [f"{'AB'[lll - 4]} = lword({hi}, {lo});"]
    a, b = (hi, lo) if lll == 6 else (lo, hi)
    return ([] if dest == 0 else [f"A = word({a});"]) + ([] if dest == 1 else [f"B = word({b});"])


def _parallel(op, ext):
    alu, dest = _alu(op & 0xFF)
    if op & 0xFFE000 == 0x202000:                  # IFcc, IFcc.U
        if alu is None:
            return Native([])
        cc = (op >> 8) & 15
        if (op >> 12) & 1:
            return Native([f"if(CC({cc})) {alu}"])
        return Native([f"if(CC({cc})) {{ uint32_t sr = SR; {alu} SR = sr; }}"])
    m = _parallel_moves(op, ext)
    body = list(m.reads)
    if alu:
        body.append(alu)
    for w in m.writes:
        if w[0] == "mem":
            body.append(f"WR({w[1]}, {w[2]}, {w[3]});")
        elif w[0] == "long":
            body += _long_write(w[1], w[2], w[3], dest)
        elif not (w[1] >> 3 == 1 and dest == (w[1] & 1)):     # the ALU result wins over a move into it
            body.append(reg_set(w[1], w[2]))
    # a single "read then assign" reads better as one statement
    if alu is None and len(m.reads) == 1 and len(body) == 2 and body[0].startswith("uint32_t t0 = "):
        value = body[0][len("uint32_t t0 = "):-1]
        return Native([re.sub(r"\bt0\b", lambda _: value, body[1])])
    return Native(body)


def _mul_body(d, neg, accum, rnd, p):
    D = "AB"[d]
    fn = ("alu_mpy", "alu_mpyr", "alu_mac", "alu_macr")[accum * 2 + rnd]
    return f"{D} = {fn}(s, {D + ', ' if accum else ''}{'-' if neg else ''}{p});"


def _sss(code):
    if code < 2:
        raise Unsupported("register field")
    return ("part1(A)", "part1(B)", "X0", "Y0", "X1", "Y1")[code - 2]


def _sdisp(v, bits):
    v = v - (1 << bits) if v >> (bits - 1) else v
    return v


def _non_parallel(pc, op, ext, mn):
    entry = isa.np_entry(op)
    if entry is None:
        raise Unsupported("undefined")
    pattern = entry[0]

    def F(ch):
        return isa._f(pattern, op, ch)

    def EA():
        return ea(F("M"), F("R"), ext)

    def target_rel():
        return (pc + ext) & M24

    d = "AB"[F("d")] if pattern.count("d") == 1 else None
    if mn == "nop":
        return Native([])
    if mn == "rts":
        return Native([], ("ret",))
    if mn == "rti":
        return Native([], ("rti",))
    if mn == "enddo":
        return Native(["loop_leave(s);"])
    if pattern == "00000000000000100001CCCC":      # BRKcc
        return Native([], ("brk", f"CC({F('C')})"))
    if mn in ("inc", "dec"):
        return Native([f"{d} = alu_{'add' if mn == 'inc' else 'sub'}(s, {d}, 1);"])
    if pattern in ("00000000iiiiiiii101110EE", "00000000iiiiiiii111110EE"):
        i, e, is_or = F("i"), F("E"), mn in ("ori", "or")
        reg, sh = ("SR", 8) if e == 0 else ("SR", 0) if e == 1 else ("s->omr", 0) if e == 2 else ("s->omr", 8)
        v = i << sh
        st = f"{reg} |= {hx(v)};" if is_or else f"{reg} &= {hx(v | (M24 ^ (0xFF << sh)))};"
        return Native([st], leave=e == 0)
    if pattern.startswith("0000000101iiiiii1000d") or pattern.startswith("00000001010000001100d"):
        v = ext if "i" not in pattern else F("i")
        k = int(pattern[-3:], 2)
        src = f"word({hx(v)})"
        return Native([{0: f"{d} = alu_add(s, {d}, {src});", 4: f"{d} = alu_sub(s, {d}, {src});",
                        5: f"alu_cmp(s, {d}, {src});", 6: f"{d} = alu_and(s, {d}, {hx(v)});",
                        2: f"{d} = alu_or(s, {d}, {hx(v)});", 3: f"{d} = alu_eor(s, {d}, {hx(v)});"}[k]])
    D = "AB"[F("D")] if pattern.count("D") == 1 else None
    if pattern in ("0000110000011101SiiiiiiD", "0000110000011100SiiiiiiD"):
        return Native([f"{D} = alu_{mn}(s, {'AB'[F('S')]}, {F('i')});"])
    if pattern in ("0000110000011110010SsssD", "0000110000011110011SsssD"):
        return Native([f"{D} = alu_{mn}(s, {'AB'[F('S')]}, {_sss(F('s'))});"])
    if pattern in ("000011000001111010iiiiiD", "000011000001111011iiiiiD"):
        return Native([f"{D} = alu_{mn}(s, {D}, {F('i')});"])
    if pattern in ("00001100000111100001sssD", "00001100000111100011sssD", "00001100000111100010sssD"):
        return Native([f"{D} = alu_{mn}(s, {D}, {_sss(F('s'))});"])
    if mn == "clb":
        return Native([f"{D} = alu_clb(s, {'AB'[F('S')]});"])
    if mn == "cmpu":
        g = F("g")
        if g in (1, 2, 3):
            raise Unsupported("register field")
        src = "AB"[1 - F("d")] if g == 0 else f"word({DATA[g - 4]})"
        return Native([f"alu_cmpu(s, {d}, {src});"])
    if mn == "div":
        return Native([f"{d} = alu_div(s, {d}, {DATA[F('J')]});"])
    if mn in ("extract", "extractu"):
        ctl = hx(ext) if "SSS" not in pattern else _sss(F("S"))
        return Native([f"{D} = alu_extract(s, {'AB'[F('s')]}, {ctl}, {int(mn == 'extract')});"])
    if mn == "insert":
        if F("q") < 2:
            raise Unsupported("register field")
        ctl = hx(ext) if "SSS" not in pattern else _sss(F("S"))
        src = ("part0(A)", "part0(B)", "X0", "Y0", "X1", "Y1")[F("q") - 2]
        return Native([f"{D} = alu_insert(s, {D}, {src}, {ctl});"])
    if mn == "merge":
        return Native([f"{D} = alu_merge(s, {D}, {_sss(F('S'))});"])
    # multiplies outside the parallel set
    if pattern.startswith("00000001000sssss11"):
        n = (op >> 8) & 31
        if n == 0:
            raise Unsupported("shift count")
        k = hx(0x800000 >> n) if n < 24 else "0"
        return Native([_mul_body((op >> 3) & 1, (op >> 2) & 1, (op >> 1) & 1, op & 1,
                                 f"mul({QQ_SHIFT[(op >> 4) & 3]}, {k})")])
    if pattern.startswith("000000010100000111qq"):
        return Native([_mul_body((op >> 3) & 1, (op >> 2) & 1, (op >> 1) & 1, op & 1,
                                 f"mul({hx(ext)}, {DATA[(op >> 4) & 3]})")])
    if pattern[:14] == "00000001001001" and pattern[14:17] in ("111", "101"):     # MPYsu/uu, MACsu/uu
        a, b = QQQQ[op & 15]
        return Native([_mul_body((op >> 5) & 1, (op >> 4) & 1, int(pattern[14:17] == "101"), 0,
                                 f"{'mul_uu' if (op >> 6) & 1 else 'mul_su'}({a}, {b})")])
    if pattern.startswith("000000010010010s1"):    # DMAC
        a, b = QQQQ[op & 15]
        ss = (((op >> 8) & 1) << 1) | ((op >> 6) & 1)
        if ss == 1:
            raise Unsupported("reserved")
        D = "AB"[(op >> 5) & 1]
        p = f"{'-' if (op >> 4) & 1 else ''}{('mul', '', 'mul_su', 'mul_uu')[ss]}({a}, {b})"
        return Native([f"{D} = alu_mac(s, {D} >> 24, {p});"])
    # Tcc
    if pattern.startswith("0000001") and pattern[8:12] == "CCCC":
        body = []
        cc = (op >> 12) & 15
        if pattern[7] == "1" or pattern[12] == "0":
            jjj, dd = (op >> 4) & 7, (op >> 3) & 1
            if 0 < jjj < 4:
                raise Unsupported("register field")
            body.append(f"{'AB'[dd]} = {'BA'[dd] if jjj == 0 else f'word({DATA[jjj & 3]})'};")
        if "T" in pattern:
            body.append(f"R{op & 7} = R{(op >> 8) & 7};")
        return Native([f"if(CC({cc})) {{ {' '.join(body)} }}" if len(body) > 1 else f"if(CC({cc})) {body[0]}"])
    # bit operations and jumps on bits
    base = mn                                      # e.g. brclr: "b" + "r" relative, "clr" the tested state
    if base in ("bclr", "bset", "bchg", "btst", "jclr", "jset", "jsclr", "jsset", "brclr", "brset", "bsclr", "bsset"):
        b = F("b")
        if b > 23:
            raise Unsupported("bit number")
        code, sp, addr, pre = None, None, None, []
        if "DDDDDD" in pattern:
            code = F("D")
            pre.append(f"uint32_t v = {reg_get(code)};")
        else:
            sp = SPACE[F("S")]
            if "M" in pattern:
                addr, imm = EA()
                if imm or (base[0] != "b" or len(base) == 5) and F("M") == 6:
                    raise Unsupported("addressing mode")     # the extension word is the target
            elif "p" in pattern:
                addr = hx(0xFFFFC0 | F("p"))
            elif "q" in pattern:
                addr = hx(0xFFFF80 | F("q"))
            else:
                addr = hx(F("a"))
            if not addr.startswith("0x"):
                pre.append(f"uint32_t a = {addr};")
                addr = "a"
            pre.append(f"uint32_t v = RD({sp}, {addr});")
        if base in ("bclr", "bset", "bchg", "btst"):
            body = pre + [f"flag(s, SR_C, (v >> {b}) & 1);"]
            if base != "btst":
                e = {"bclr": f"v & ~{hx(1 << b)}u", "bset": f"v | {hx(1 << b)}", "bchg": f"v ^ {hx(1 << b)}"}[base]
                body.append(reg_set(code, f"({e})") if code is not None else f"WR({sp}, {addr}, {e});")
            return Native(body, leave=code == SR_CODE and base != "btst")
        rel = base[0] == "b"
        tgt = target_rel() if rel else ext
        call = base in ("jsclr", "jsset", "bsclr", "bsset")
        cond = f"{'' if base.endswith('set') else '!'}((v >> {b}) & 1)"
        return Native(pre, ("ccall" if call else "cjump", cond, tgt))
    # branches and jumps
    if pattern.startswith("0000110100010000"):     # long relative
        cc = pattern.endswith("CCCC")
        t = target_rel()
        call = pattern[16:18] in ("00", "10") and not pattern[16:20] == "0100"
        if cc:
            return Native([], ("ccall" if call else "cjump", f"CC({F('C')})", t))
        return Native([], ("call" if call else "jump", t))
    if pattern.startswith("0000110100011RRR"):
        t = f"(0x{pc:06x} + R{F('R')}) & 0xffffff"
        if pattern.endswith("CCCC"):
            return Native([], ("cjump" if pattern[16:20] == "0100" else "ccall", f"CC({F('C')})", t))
        return Native([], ("jump" if pattern[16:18] == "11" else "call", t))
    if pattern.startswith("00000101") and pattern[14:20] == "aaaa0a":
        t = (pc + _sdisp((((op >> 6) & 15) << 5) | (op & 31), 9)) & M24
        kind = pattern[8:14]
        if kind.startswith("CCCC"):
            return Native([], ("cjump" if kind.endswith("01") else "ccall", f"CC({F('C')})", t))
        return Native([], ("jump" if kind.endswith("11") else "call", t))
    if pattern[:8] in ("00001110", "00001111"):
        return Native([], ("cjump" if pattern[7] == "0" else "ccall", f"CC({F('C')})", F("a")))
    if pattern in ("000011000000aaaaaaaaaaaa", "000011010000aaaaaaaaaaaa"):
        return Native([], ("jump" if pattern[7] == "0" else "call", F("a")))
    if pattern[:10] in ("0000101011", "0000101111") and pattern[10:16] == "MMMRRR" and pattern[16:20] in ("1010", "1000") \
            and (pattern.endswith("CCCC") or pattern.endswith("10000000")):
        a, imm = EA()
        if imm:
            raise Unsupported("addressing mode")
        call = pattern[:10] == "0000101111"
        body, t = [], ext
        if F("M") != 6:
            body, t = [f"uint32_t t = {a};"], "t"
        if pattern.endswith("CCCC"):
            return Native(body, ("ccall" if call else "cjump", f"CC({F('C')})", t))
        return Native(body, ("call" if call else "jump", t))
    # loops
    if pattern.startswith("00000110"):
        if "iiiiiiii" in pattern:
            count = str((F("h") << 8) | F("i"))
        elif "DDDDDD" in pattern or "dddddd" in pattern:
            count = reg_get(F("D") if "DDDDDD" in pattern else F("d"))
        elif "M" in pattern:
            if F("M") == 6:
                raise Unsupported("addressing mode")
            count = rd(SPACE[F("S")], EA()[0])
        else:
            count = rd(SPACE[F("S")], hx(F("a")))
        if mn == "rep":
            return Native(["s->rep_saved_lc = LC;", f"LC = {count};", "s->rep_pending = 1;"], rep=True)
        la = ext if mn == "do" else (pc + ext) & M24
        return Native([], ("loop", la, count))
    # moves
    if pattern.startswith("00000101W") or pattern in ("00000100W1eeeeee101ddddd", "00000101iiiiiiii101ddddd"):
        reg = isa.movec_to_six(F("d"))
        if reg is None:
            raise Unsupported("register")
        leave = reg == SR_CODE
        if "iiiiiiii" in pattern:
            return Native([reg_set(reg, hx(F("i")))], leave=leave)
        if "eeeeee" in pattern:
            other = F("e")
            return Native([_move(other, reg)], leave=leave) if F("W") else Native([_move(reg, other)], leave=other == SR_CODE)
        return _mem_move(SPACE[F("S")], EA() if "M" in pattern else (hx(F("a")), False), reg, F("W"))
    if pattern in ("00000111W1MMMRRR10dddddd", "00000111W0aaaaaa00dddddd"):
        if "M" in pattern and EA()[1]:
            raise Unsupported("addressing mode")
        return _mem_move("SP_P", EA() if "M" in pattern else (hx(F("a")), False), F("d"), F("W"))
    if mn == "movep":
        return _movep(pattern, op, F, EA)
    if pattern in ("0000101001110RRR1WDDDDDD", "0000101101110RRR1WDDDDDD"):
        a = f"rn_disp(s, {F('R')}, {_sdisp(ext, 24)})"
        return _mem_move(SPACE[int(pattern[7])], (a, False), F("D"), F("W"))
    if pattern in ("0000001aaaaaaRRR1a0WDDDD", "0000001aaaaaaRRR1a1WDDDD"):
        a = f"rn_disp(s, {F('R')}, {_sdisp(F('a'), 7)})"
        reg = F("D")
        if reg < 4:
            raise Unsupported("register")
        return _mem_move(SPACE[int(pattern[18])], (a, False), reg, F("W"))
    if pattern == "00000100010MMRRR000ddddd":      # LUA: the updated address, Rn keeps its value
        fn = ("agu_step_n(s, {}, -1)", "agu_step_n(s, {}, 1)", "agu_step(s, {}, -1)", "agu_step(s, {}, 1)")[F("M")]
        return Native([reg_set(_five(F("d")), fn.format(F("R")))])
    if pattern == "0000010000aaaRRRaaaadddd":
        k = F("d")
        return Native([f"{'N' if k & 8 else 'R'}{k & 7} = rn_disp(s, {F('R')}, {_sdisp(F('a'), 7)});"])
    if mn == "lra":
        v = f"((0x{pc:06x} + R{F('R')}) & 0xffffff)" if "R" in pattern else hx(pc + ext)
        return Native([reg_set(F("d"), v)])
    if mn == "vsl":
        v = "AB"[F("S")]
        return Native([f"uint32_t a = {EA()[0]}; int64_t v = {v};", "WR(SP_X, a, part1(v));",
                       f"WR(SP_Y, a, ((part0(v) << 1) | {F('i')}) & 0xffffff);"])
    return None


def _move(src, dst):
    return reg_set(dst, reg_get(src))


def _mem_move(space, addr_imm, reg, write):
    addr, imm = addr_imm
    if write:
        return Native([reg_set(reg, addr if imm else rd(space, addr))], leave=reg == SR_CODE)
    if imm:
        raise Unsupported("immediate store")
    v = reg_get(reg)
    if addr.startswith(("rn_", "R")) and reg >> 3 == 2:      # a stored Rn is the value before its update
        return Native([f"uint32_t v = {v};", f"WR({space}, {addr}, v);"])
    if "(" in v or "(" in addr:
        return Native([f"uint32_t a = {addr}, v = {v};", f"WR({space}, a, v);"])
    return Native([f"WR({space}, {addr}, {v});"])


def _movep(pattern, op, F, EA):
    if "p" in pattern:
        psp, paddr = SPACE[F("s")], hx(0xFFFFC0 | F("p"))
        mem = "SP_P" if pattern.endswith("01pppppp") else None
    else:
        paddr = hx(0xFFFF80 | F("q"))
        mem = None
        if pattern == "000000001WMMMRRR0Sqqqqqq":
            psp, mem = SPACE[F("S")], "SP_P"
        elif pattern in ("00000111W1MMMRRR0Sqqqqqq", "00000100W1dddddd1q0qqqqq"):
            psp = SPACE[0]
        else:
            psp = SPACE[1]
    if "dddddd" in pattern:
        reg = F("d")
        if F("W"):
            return Native([f"uint32_t v = {reg_get(reg)};", f"WR({psp}, {paddr}, v);"])
        return Native([reg_set(reg, rd(psp, paddr))], leave=reg == SR_CODE)
    addr, imm = EA()
    space = mem or SPACE[F("S")]
    if F("W"):
        return Native([f"WR({psp}, {paddr}, {addr if imm else rd(space, addr)});"])
    if imm:
        raise Unsupported("immediate store")
    return Native([f"uint32_t a = {addr};", f"WR({space}, a, RD({psp}, {paddr}));"])


def translate(pc, words, mnemonic=""):
    """C for the instruction `words` at pc, or None when it stays with the interpreter."""
    op = words[0]
    ext = words[1] if len(words) > 1 else None
    if op & 0xF00000 == 0 and op & 0xFE4000 != 0x080000:
        fn, args = _non_parallel, (pc, op, ext, mnemonic or isa.decode(op, ext).mnemonic)
    else:
        fn, args = _parallel, (op, ext)
    try:
        return fn(*args)
    except Unsupported:
        return None
