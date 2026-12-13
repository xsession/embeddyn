/*
 * DSP56300 data ALU, address and register primitives for translated code (embeddyn dsp56300 cgen).
 *
 * Accumulators are int64_t holding the 56-bit value sign-extended (bits 47..0 are the fraction, 55..48 the
 * extension); data words are 24-bit values in a uint32_t. A word in an accumulator sits at bits 47..24.
 * The alu_* functions take the machine state for the condition codes and return the new accumulator value.
 * They are written independently of the interpreter (dsp563_core.c), which check mode compares them with.
 *
 * Copyright (c) 2026 embeddyn contributors
 * This file is licensed under the MIT License.
 */
#ifndef DSP_OPS_H
#define DSP_OPS_H

#include <stdint.h>

#include "dsp563_core.h"

#define MASK24 0xFFFFFFu
#define MASK48 0xFFFFFFFFFFFFull
#define MASK56 0xFFFFFFFFFFFFFFull

typedef dsp563_state dsp_s;

/* ---- words and accumulators ---- */

static inline int32_t sx24(uint32_t v) { return (int32_t)(v << 8) >> 8; }
static inline int64_t sx56(uint64_t v) { return (int64_t)(v << 8) >> 8; }

static inline int64_t word(uint32_t w) { return (int64_t)sx24(w) * (1 << 24); }              /* w in A1, A0 = 0 */
static inline int64_t lword(uint32_t hi, uint32_t lo) { return word(hi) | (lo & MASK24); }   /* hi:lo in A1:A0 */

static inline uint32_t part0(int64_t a) { return (uint32_t)a & MASK24; }
static inline uint32_t part1(int64_t a) { return (uint32_t)(a >> 24) & MASK24; }
static inline uint32_t part2(int64_t a) { return (uint32_t)(int32_t)(a >> 48) & MASK24; }    /* sign-extended byte */
static inline int64_t set0(int64_t a, uint32_t w) { return sx56(((uint64_t)a & ~(uint64_t)MASK24) | w); }
static inline int64_t set1(int64_t a, uint32_t w) { return sx56(((uint64_t)a & ~((uint64_t)MASK24 << 24)) | ((uint64_t)w << 24)); }
static inline int64_t set2(int64_t a, uint32_t w) { return sx56(((uint64_t)a & MASK48) | ((uint64_t)(w & 0xFF) << 48)); }
static inline int64_t set10(int64_t a, uint32_t hi, uint32_t lo) { return sx56(((uint64_t)a & ~MASK48) | ((uint64_t)hi << 24) | lo); }

/* ---- condition codes ---- */

static inline void flag(dsp_s *s, uint32_t f, int on) { s->sr = on ? s->sr | f : s->sr & ~f; }
static inline int scale_mode(const dsp_s *s) { return (int)(s->sr >> 10) & 3; }     /* S1:S0: 1 down, 2 up */

static inline void flags_result(dsp_s *s, int64_t r)                                /* E U N Z */
{
    int mode = scale_mode(s), top = mode == 1 ? 48 : mode == 2 ? 46 : 47;
    int64_t ext = r >> top;
    uint32_t f = 0;
    if(ext != 0 && ext != -1) f |= SR_E;
    if(!(((r >> top) ^ (r >> (top - 1))) & 1)) f |= SR_U;
    if(r < 0) f |= SR_N;
    if(r == 0) f |= SR_Z;
    s->sr = (s->sr & ~(uint32_t)(SR_E | SR_U | SR_N | SR_Z)) | f;
}

static inline void flag_v(dsp_s *s, int v) { if(v) s->sr |= SR_V | SR_L; else s->sr &= ~(uint32_t)SR_V; }

static inline void flags_word(dsp_s *s, uint32_t w)                                 /* logic results: N Z, V = 0 */
{
    s->sr = (s->sr & ~(uint32_t)(SR_N | SR_Z | SR_V)) | (w & 0x800000 ? SR_N : 0) | (w ? 0 : SR_Z);
}

/* CCCC: 0 CC 1 GE 2 NE 3 PL 4 NN 5 EC 6 LC 7 GT, +8 for the opposite (CS LT EQ MI NR ES LS LE) */
static inline int cc_true(const dsp_s *s, int cc)
{
    uint32_t sr = s->sr;
    int lt = !(sr & SR_N) != !(sr & SR_V), r;
    switch(cc & 7) {
    case 0: r = !(sr & SR_C); break;
    case 1: r = !lt; break;
    case 2: r = !(sr & SR_Z); break;
    case 3: r = !(sr & SR_N); break;
    case 4: r = !(sr & SR_Z) && (sr & (SR_U | SR_E)) != 0; break;
    case 5: r = !(sr & SR_E); break;
    case 6: r = !(sr & SR_L); break;
    default: r = !(sr & SR_Z) && !lt; break;
    }
    return cc & 8 ? !r : r;
}

/* ---- reading an accumulator onto the bus: scaling and limiting (saturation) ---- */

static inline int64_t to_bus(dsp_s *s, int64_t a)
{
    int mode = scale_mode(s);
    if(mode != 3) {
        int b = mode == 1 ? 47 : mode == 2 ? 45 : 46;
        if(((a >> b) ^ (a >> (b - 1))) & 1) s->sr |= SR_S;
    }
    int64_t v = mode == 1 ? a >> 1 : mode == 2 ? a * 2 : a;
    if(v > 0x7FFFFFFFFFFFll) { s->sr |= SR_L; return 0x7FFFFFFFFFFFll; }
    if(v < -0x800000000000ll) { s->sr |= SR_L; return -0x800000000000ll; }
    return v;
}
static inline uint32_t limit(dsp_s *s, int64_t a) { return part1(to_bus(s, a)); }

/* ---- 56-bit arithmetic ---- */

static inline int64_t sum56(dsp_s *s, int64_t d, int64_t v, int carry, int set_c)
{
    uint64_t a = (uint64_t)d & MASK56, b = (uint64_t)v & MASK56, r = a + b + (uint64_t)carry;
    if(set_c) flag(s, SR_C, (int)(r >> 56) & 1);
    flag_v(s, (int)(((a ^ r) & (b ^ r)) >> 55) & 1);
    flags_result(s, sx56(r));
    return sx56(r);
}
static inline int64_t diff56(dsp_s *s, int64_t d, int64_t v, int borrow, int set_c)
{
    uint64_t a = (uint64_t)d & MASK56, b = (uint64_t)v & MASK56, r = a - b - (uint64_t)borrow;
    if(set_c) flag(s, SR_C, (int)(r >> 56) & 1);
    flag_v(s, (int)(((a ^ b) & (a ^ r)) >> 55) & 1);
    flags_result(s, sx56(r));
    return sx56(r);
}

static inline int64_t alu_add(dsp_s *s, int64_t d, int64_t v) { return sum56(s, d, v, 0, 1); }
static inline int64_t alu_adc(dsp_s *s, int64_t d, int64_t v) { return sum56(s, d, v, (int)(s->sr & SR_C), 1); }
static inline int64_t alu_sub(dsp_s *s, int64_t d, int64_t v) { return diff56(s, d, v, 0, 1); }
static inline int64_t alu_sbc(dsp_s *s, int64_t d, int64_t v) { return diff56(s, d, v, (int)(s->sr & SR_C), 1); }
static inline void alu_cmp(dsp_s *s, int64_t d, int64_t v) { diff56(s, d, v, 0, 1); }
static inline int64_t mag(int64_t v) { return sx56((uint64_t)(v < 0 ? -v : v)); }
static inline void alu_cmpm(dsp_s *s, int64_t d, int64_t v) { diff56(s, mag(d), mag(v), 0, 1); }
static inline void alu_tst(dsp_s *s, int64_t d) { flags_result(s, d); s->sr &= ~(uint32_t)SR_V; }
static inline int64_t alu_clr(dsp_s *s)
{
    s->sr = (s->sr & ~(uint32_t)(SR_E | SR_N | SR_V)) | SR_U | SR_Z;
    return 0;
}
static inline int64_t alu_neg(dsp_s *s, int64_t d) { return diff56(s, 0, d, 0, 0); }
static inline int64_t alu_abs(dsp_s *s, int64_t d)
{
    int64_t r = mag(d);
    flag_v(s, r < 0);                                        /* only the most negative value stays negative */
    flags_result(s, r);
    return r;
}
static inline int64_t alu_addr(dsp_s *s, int64_t d, int64_t v) { return alu_add(s, d >> 1, v); }
static inline int64_t alu_subr(dsp_s *s, int64_t d, int64_t v) { return alu_sub(s, d >> 1, v); }
static inline int64_t alu_addl(dsp_s *s, int64_t d, int64_t v)
{
    int lost = (int)((d >> 55) ^ (d >> 54)) & 1;
    int64_t r = alu_add(s, sx56((uint64_t)d << 1), v);
    if(lost) flag_v(s, 1);
    return r;
}
static inline int64_t alu_subl(dsp_s *s, int64_t d, int64_t v)
{
    int lost = (int)((d >> 55) ^ (d >> 54)) & 1;
    int64_t r = alu_sub(s, sx56((uint64_t)d << 1), v);
    if(lost) flag_v(s, 1);
    return r;
}

/* round to the word in A1 (convergent unless SR.RM) */
static inline int64_t alu_rnd(dsp_s *s, int64_t d)
{
    int mode = scale_mode(s), pos = mode == 1 ? 24 : mode == 2 ? 22 : 23;
    uint64_t a = (uint64_t)d & MASK56, half = 1ull << pos, low = (half << 1) - 1, r = a + half;
    if(!(s->sr & SR_RM) && (a & low) == half) r &= ~(half << 1);
    r &= MASK56 & ~low;
    flag_v(s, (int)((~a & r) >> 55) & 1);
    flags_result(s, sx56(r));
    return sx56(r);
}

/* MAX/MAXM a,b: B takes A when it is not smaller (in magnitude); C is set when B is kept */
static inline int64_t alu_max(dsp_s *s, int64_t a, int64_t b) { flag(s, SR_C, a < b); return a < b ? b : a; }
static inline int64_t alu_maxm(dsp_s *s, int64_t a, int64_t b)
{
    int keep = (a < 0 ? -a : a) < (b < 0 ? -b : b);
    flag(s, SR_C, keep);
    return keep ? b : a;
}

/* ---- multiplication ---- */

static inline int64_t mul(uint32_t a, uint32_t b) { return (int64_t)sx24(a) * sx24(b) * 2; }           /* signed */
static inline int64_t mul_su(uint32_t a, uint32_t b) { return (int64_t)sx24(a) * (int64_t)b * 2; }
static inline int64_t mul_uu(uint32_t a, uint32_t b) { return (int64_t)a * (int64_t)b * 2; }

static inline int64_t alu_mpy(dsp_s *s, int64_t p)
{
    int64_t r = sx56((uint64_t)p);
    s->sr &= ~(uint32_t)SR_V;
    flags_result(s, r);
    return r;
}
static inline int64_t alu_mac(dsp_s *s, int64_t d, int64_t p) { return sum56(s, d, p, 0, 0); }
static inline int64_t alu_mpyr(dsp_s *s, int64_t p) { return alu_rnd(s, alu_mpy(s, p)); }
static inline int64_t alu_macr(dsp_s *s, int64_t d, int64_t p)
{
    int64_t r = alu_mac(s, d, p);
    int v = (s->sr & SR_V) != 0;
    r = alu_rnd(s, r);
    if(v) flag_v(s, 1);
    return r;
}

/* ---- logic on the A1 word ---- */

static inline int64_t logic(dsp_s *s, int64_t d, uint32_t w) { flags_word(s, w); return set1(d, w); }
static inline int64_t alu_and(dsp_s *s, int64_t d, uint32_t w) { return logic(s, d, part1(d) & w); }
static inline int64_t alu_or(dsp_s *s, int64_t d, uint32_t w) { return logic(s, d, part1(d) | w); }
static inline int64_t alu_eor(dsp_s *s, int64_t d, uint32_t w) { return logic(s, d, part1(d) ^ w); }
static inline int64_t alu_not(dsp_s *s, int64_t d) { return logic(s, d, part1(d) ^ MASK24); }
static inline int64_t alu_ror(dsp_s *s, int64_t d)
{
    uint32_t w = part1(d), c = s->sr & SR_C;
    flag(s, SR_C, (int)(w & 1));
    return logic(s, d, (w >> 1) | (c << 23));
}
static inline int64_t alu_rol(dsp_s *s, int64_t d)
{
    uint32_t w = part1(d), c = s->sr & SR_C;
    flag(s, SR_C, (int)(w >> 23));
    return logic(s, d, ((w << 1) | c) & MASK24);
}

/* ---- shifts ---- */

static inline int64_t alu_lsl(dsp_s *s, int64_t d, uint32_t n)
{
    uint32_t w = part1(d);
    n &= 31;
    flag(s, SR_C, n && n <= 24 ? (int)(w >> (24 - n)) & 1 : 0);
    return logic(s, d, n >= 24 ? 0 : (w << n) & MASK24);
}
static inline int64_t alu_lsr(dsp_s *s, int64_t d, uint32_t n)
{
    uint32_t w = part1(d);
    n &= 31;
    flag(s, SR_C, n && n <= 24 ? (int)(w >> (n - 1)) & 1 : 0);
    return logic(s, d, n >= 24 ? 0 : w >> n);
}
static inline int64_t alu_asl(dsp_s *s, int64_t d, uint32_t n)
{
    uint64_t u = (uint64_t)d & MASK56;
    n = (n & 63) > 55 ? 56 : n & 63;
    int64_t r = n == 56 ? 0 : sx56(u << n);
    flag(s, SR_C, n ? (int)(u >> (56 - n)) & 1 : 0);
    flag_v(s, n == 56 ? d != 0 : (r >> n) != d);             /* bits were lost */
    flags_result(s, r);
    return r;
}
static inline int64_t alu_asr(dsp_s *s, int64_t d, uint32_t n)
{
    n = (n & 63) > 55 ? 56 : n & 63;
    int64_t r = d >> n;                                      /* 56: all sign */
    flag(s, SR_C, n ? (int)(d >> (n - 1)) & 1 : 0);
    s->sr &= ~(uint32_t)SR_V;
    flags_result(s, r);
    return r;
}
static inline int64_t alu_normf(dsp_s *s, int64_t d, uint32_t w)
{
    int32_t n = sx24(w);
    return n < 0 ? alu_asl(s, d, (uint32_t)-n) : alu_asr(s, d, (uint32_t)n);
}

/* ---- bit fields, division, count leading bits ---- */

static inline int64_t alu_extract(dsp_s *s, int64_t v, uint32_t ctl, int is_signed)
{
    uint32_t width = (ctl >> 12) & 63, offset = ctl & 63;
    uint64_t f = width ? (((uint64_t)v & MASK56) >> offset) & ((1ull << width) - 1) : 0;
    if(is_signed && width && (f >> (width - 1)) & 1) f |= ~0ull << width;
    int64_t r = sx56(f);
    s->sr &= ~(uint32_t)(SR_C | SR_V);
    flags_result(s, r);
    return r;
}
static inline int64_t alu_insert(dsp_s *s, int64_t d, uint32_t w, uint32_t ctl)
{
    uint32_t width = (ctl >> 12) & 63, offset = ctl & 63;
    uint64_t mask = width >= 56 ? MASK56 : (1ull << width) - 1, u = (uint64_t)d & MASK56;
    if(offset < 56) u = (u & ~(mask << offset)) | (((uint64_t)w & mask) << offset);
    int64_t r = sx56(u);
    s->sr &= ~(uint32_t)(SR_C | SR_V);
    flags_result(s, r);
    return r;
}
static inline int64_t alu_merge(dsp_s *s, int64_t d, uint32_t w) { return logic(s, d, ((w & 0xFFF) << 12) | (part1(d) & 0xFFF)); }

static inline int64_t alu_div(dsp_s *s, int64_t d, uint32_t w)                      /* one quotient bit */
{
    int same = (d < 0) == ((w >> 23) & 1);
    uint64_t sh = ((uint64_t)d << 1) | (s->sr & SR_C);
    int64_t r = sx56(same ? sh - (uint64_t)word(w) : sh + (uint64_t)word(w));
    flag(s, SR_C, r >= 0);
    flag_v(s, (int)((d >> 55) ^ (d >> 54)) & 1);
    return r;
}
static inline int64_t alu_clb(dsp_s *s, int64_t v)
{
    int n = 0;
    if(v) {
        uint64_t u = (uint64_t)(v < 0 ? ~v : v);             /* leading zeros of the 56-bit value */
        while(n < 56 && !((u >> (55 - n)) & 1)) n++;
        n = 9 - n;
    }
    flags_word(s, (uint32_t)n & MASK24);
    return word((uint32_t)n & MASK24);
}
static inline void alu_cmpu(dsp_s *s, int64_t d, int64_t v)
{
    uint64_t a = (uint64_t)d & MASK48, b = (uint64_t)v & MASK48;
    s->sr = (s->sr & ~(uint32_t)(SR_Z | SR_C | SR_N | SR_V)) | (a == b ? SR_Z : 0) | (a < b ? SR_C | SR_N : 0);
}

/* ---- address registers: Rn +- 1, +- Nn or a displacement under the modifier Mn ---- */

static inline uint32_t bitrev24(uint32_t v)
{
    uint32_t r = 0;
    for(int i = 0; i < 24; i++) r |= ((v >> i) & 1) << (23 - i);
    return r;
}

/* step: the signed change; raw: the magnitude reverse-carry addressing uses; multiple: Nn/displacement forms,
   where a multiple of the block size steps linearly */
static inline uint32_t agu_special(uint32_t mod, uint32_t r, int32_t step, uint32_t raw, int negative, int multiple)
{
    if(mod == 0) {                                           /* reverse carry */
        uint32_t a = bitrev24(r), b = bitrev24(raw);
        return bitrev24((negative ? a - b : a + b) & MASK24);
    }
    if(mod < 0x8000) {                                       /* modulo mod + 1 */
        uint32_t size = 1;
        while(size < mod + 1) size <<= 1;
        if(step == 0 || (multiple && (uint32_t)(step < 0 ? -step : step) % size == 0)) return (r + (uint32_t)step) & MASK24;
        uint32_t base = r & ~(size - 1);
        int64_t off = (int64_t)(r - base) + step;
        if(off > (int64_t)mod) off -= (int64_t)mod + 1;
        else if(off < 0) off += (int64_t)mod + 1;
        return (base + (uint32_t)off) & MASK24;
    }
    if((mod & 0xFFC000) == 0x8000) {                         /* multiple wrap-around, power-of-two block */
        uint32_t mask = mod & 0x3FFF;
        return (r & ~mask) | ((r + (uint32_t)step) & mask);
    }
    return (r + (uint32_t)step) & MASK24;
}

static inline uint32_t agu_step(const dsp_s *s, int n, int dir)                     /* Rn + 1 / Rn - 1 */
{
    uint32_t r = s->r[n];
    if(s->m[n] == MASK24) return (r + (uint32_t)dir) & MASK24;
    return agu_special(s->m[n], r, dir, 1, dir < 0, 0);
}
static inline uint32_t agu_step_n(const dsp_s *s, int n, int dir)                   /* Rn + Nn / Rn - Nn */
{
    uint32_t r = s->r[n];
    int32_t step = dir * sx24(s->n[n]);
    if(s->m[n] == MASK24) return (r + (uint32_t)step) & MASK24;
    return agu_special(s->m[n], r, step, s->n[n], dir < 0, 1);
}
static inline uint32_t rn_disp(const dsp_s *s, int n, int32_t disp)                 /* (Rn+disp) */
{
    uint32_t r = s->r[n];
    if(s->m[n] == MASK24) return (r + (uint32_t)disp) & MASK24;
    return agu_special(s->m[n], r, disp, (uint32_t)(disp < 0 ? -disp : disp) & MASK24, disp < 0, 1);
}
static inline uint32_t rn_plus_n(const dsp_s *s, int n) { return agu_step_n(s, n, 1); }                    /* (Rn+Nn) */

/* post-update forms return the address before the update, rn_predec the one after */
static inline uint32_t rn_inc(dsp_s *s, int n) { uint32_t r = s->r[n]; s->r[n] = agu_step(s, n, 1); return r; }       /* (Rn)+ */
static inline uint32_t rn_dec(dsp_s *s, int n) { uint32_t r = s->r[n]; s->r[n] = agu_step(s, n, -1); return r; }      /* (Rn)- */
static inline uint32_t rn_inc_n(dsp_s *s, int n) { uint32_t r = s->r[n]; s->r[n] = agu_step_n(s, n, 1); return r; }   /* (Rn)+Nn */
static inline uint32_t rn_dec_n(dsp_s *s, int n) { uint32_t r = s->r[n]; s->r[n] = agu_step_n(s, n, -1); return r; }  /* (Rn)-Nn */
static inline uint32_t rn_predec(dsp_s *s, int n) { return s->r[n] = agu_step(s, n, -1); }                            /* -(Rn) */

/* ---- system stack and loops ---- */

static inline uint32_t ssh_pop(dsp_s *s) { uint32_t v = s->ssh[s->sp & 15]; s->sp = (s->sp - 1) & 0x3F; return v; }
static inline void ssh_push(dsp_s *s, uint32_t v) { s->sp = (s->sp + 1) & 0x3F; s->ssh[s->sp & 15] = v; }

static inline void loop_begin(dsp_s *s, uint32_t la, uint32_t count, uint32_t start)
{
    dsp563_push(s, s->la, s->lc);
    s->la = la;
    s->lc = count & ((s->sr & SR_SC) ? 0xFFFFu : MASK24);
    dsp563_push(s, start, s->sr);
    s->sr |= SR_LF;
}
static inline void loop_leave(dsp_s *s)                                             /* ENDDO, BRKcc */
{
    uint32_t sr, la, lc;
    dsp563_pop(s, NULL, &sr);
    s->sr = (s->sr & ~(uint32_t)(SR_LF | SR_FV)) | (sr & (SR_LF | SR_FV));
    dsp563_pop(s, &la, &lc);
    s->la = la;
    s->lc = lc;
}

#endif
