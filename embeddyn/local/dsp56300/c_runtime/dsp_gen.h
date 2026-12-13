/*
 * Macros for C code generated from DSP56300 assembly (embeddyn dsp56300 cgen).
 *
 * Every instruction of a translated function starts with a label L_<address> and a guard G(): the function
 * returns to dsp_run() when the time budget is used up (peripheral event, possible interrupt), when the previous
 * instruction was REP (dsp_run repeats the next one), or when the instruction words in P memory are no longer the
 * ones translated (the program patched its code): dsp_run() then interprets one instruction.
 *
 * After the guard comes the instruction in C (primitives: dsp_ops.h), COUNT (time) and NEXT (the new PC). X() runs an
 * instruction through the interpreter instead. With DSP_CHECK defined the interpreter also runs every native
 * instruction on a copy of the state, and the results and memory writes
 * are compared.
 *
 * Copyright (c) 2026 embeddyn contributors
 * This file is licensed under the MIT License.
 */
#ifndef DSP_GEN_H
#define DSP_GEN_H

#include "dsp_machine.h"
#include "dsp_ops.h"

#if defined(__GNUC__)
#define DSP_UNLIKELY(x) __builtin_expect(!!(x), 0)
#else
#define DSP_UNLIKELY(x) (x)
#endif

static inline uint32_t dsp_rd(dsp_machine *m, int space, uint32_t a)
{
    const uint32_t *pg = m->page[space][(a & 0xFFFFFF) >> 12];
    return pg ? pg[a & 0xFFF] : dsp_read(m, space, a);
}
static inline void dsp_wr(dsp_machine *m, int space, uint32_t a, uint32_t v)
{
    uint32_t *pg = m->page[space][(a & 0xFFFFFF) >> 12];
#ifdef DSP_CHECK
    if(m->check) dsp_check_write(m, space, a, v);
#endif
    if(pg) pg[a & 0xFFF] = v;
    else dsp_write(m, space, a, v);
}

#define SP_P DSP563_P
#define SP_X DSP563_X
#define SP_Y DSP563_Y
#define RD(space, a) dsp_rd(m, (space), (a))
#define WR(space, a, v) dsp_wr(m, (space), (a), (v))

/* registers (s is the machine's dsp563_state) */
#define A s->a
#define B s->b
#define X0 s->x0
#define X1 s->x1
#define Y0 s->y0
#define Y1 s->y1
#define R0 s->r[0]
#define R1 s->r[1]
#define R2 s->r[2]
#define R3 s->r[3]
#define R4 s->r[4]
#define R5 s->r[5]
#define R6 s->r[6]
#define R7 s->r[7]
#define N0 s->n[0]
#define N1 s->n[1]
#define N2 s->n[2]
#define N3 s->n[3]
#define N4 s->n[4]
#define N5 s->n[5]
#define N6 s->n[6]
#define N7 s->n[7]
#define M0 s->m[0]
#define M1 s->m[1]
#define M2 s->m[2]
#define M3 s->m[3]
#define M4 s->m[4]
#define M5 s->m[5]
#define M6 s->m[6]
#define M7 s->m[7]
#define SR s->sr
#define LA s->la
#define LC s->lc
#define CC(cc) cc_true(s, (cc))
#define PUSH(hi, lo) dsp563_push(s, (hi), (lo));
#define POP(hi, lo) dsp563_pop(s, (hi), (lo))

#ifdef DSP_CHECK
#define CK_BEGIN(at) if(m->check) dsp_check_begin(m, at);
#define CK_END(at) if(m->check) dsp_check_end(m, at);
#else
#define CK_BEGIN(at)
#define CK_END(at)
#endif

/* guards; `same`: the P words are still the translated ones */
#define G_IF(at, stop)                                                                                 \
    if(DSP_UNLIKELY(stop)) return;                                                                     \
    if(DSP_UNLIKELY(m->seen != NULL)) m->seen[(at) >> 3] |= (uint8_t)(1u << ((at) & 7));
#define G(at, same) G_IF(at, s->instructions >= m->deadline || s->rep_pending || !(same)) CK_BEGIN(at)
#define G_REP(at, same) G_IF(at, s->instructions >= m->deadline || !(same)) CK_BEGIN(at)

#define COUNT(words) s->instructions++; s->cycles += (words);
#define NEXT(at, words) s->pc = (at) + (words); CK_END(at)
/* the last instruction of a DO loop: back to its start or on */
#define NEXT_LA(at, words) s->pc = (at) + (words); dsp563_loop_end(s, (at), (words)); CK_END(at)

/* the instruction after a REP runs LC times (0: 65,536), then LC gets its old value back */
#define REPEAT                                                                                         \
    uint32_t rep = s->rep_pending, left = rep ? (LC ? LC : 0x10000) : 1;                               \
    for(s->rep_pending = 0; left; left--)
#define REPEATED(words) if(rep) LC = (LC - 1) & 0xFFFFFF; COUNT(words)
#define REPEAT_END if(rep) LC = s->rep_saved_lc;

/* the instruction at `at` through the interpreter */
#define X(at)                                                                                          \
    {                                                                                                  \
        uint32_t sr0 = SR;                                                                             \
        int sequential = dsp563_step(s, &m->bus);                                                      \
        if(DSP_UNLIKELY(s->exception || s->halted || ((SR ^ sr0) & (SR_I0 | SR_I1)))) return;          \
        if(!sequential) goto dispatch;                                                                 \
    }

#endif
