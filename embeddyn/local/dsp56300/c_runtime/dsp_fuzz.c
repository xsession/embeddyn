/*
 * Random-state test of translated DSP56300 code: every translated instruction runs alone from random registers, flags
 * and data memory, and dsp_check_end() compares it with the interpreter. A program run only checks what it executes;
 * this reaches the rest.
 *
 * Copyright (c) 2026 embeddyn contributors
 * This file is licensed under the MIT License.
 */
#include <string.h>

#include "dsp_machine.h"

static uint64_t next64(uint64_t *x)                /* splitmix64 */
{
    uint64_t z = (*x += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

static uint32_t word24(uint64_t *x)                /* edge values often */
{
    static const uint32_t edge[] = { 0, 1, 0xFFFFFF, 0x800000, 0x7FFFFF, 0x400000, 0xC00000, 0x800001 };
    uint64_t r = next64(x);
    return (r & 7) == 0 ? edge[(r >> 3) & 7] : (uint32_t)(r >> 8) & 0xFFFFFF;
}

static int64_t acc56(uint64_t *x)
{
    uint64_t r = next64(x);
    int64_t v = (int64_t)next64(x) >> 8;
    switch(r & 7) {
    case 0: return 0;
    case 1: return v >> 8;                         /* extension = sign: no overflow of the fraction */
    case 2: return v >> ((r >> 8) % 56);
    case 3: return v & ~(int64_t)0xFFFFFF;
    case 4: return (v & ~(int64_t)0xFFFFFF) | 0x800000;       /* a rounding tie */
    case 5: return r & 8 ? INT64_MIN >> 8 : INT64_MAX >> 8;
    case 6: return (int64_t)(uint64_t)((v >> 8) & ~(int64_t)0xFFFFFFFFFF);
    default: return v;
    }
}

static uint32_t address(uint64_t *x)
{
    uint64_t r = next64(x);
    uint32_t v = (uint32_t)(r >> 8) & 0xFFFFFF;
    switch(r & 7) {
    case 0: return v;
    case 1: return 0x040000 | (v & 0x3FFFF);
    case 2: return 0x080000 | (v & 0x7FFFF);
    case 3: return v & 0xFF;
    default: return v & 0xFFFF;
    }
}

static uint32_t modifier(uint64_t *x)
{
    uint64_t r = next64(x);
    uint32_t v = (uint32_t)(r >> 8) & 0xFFFFFF;
    switch(r & 7) {
    case 0: return 0;                              /* reverse carry */
    case 1: case 2: return v & 0x7FFF;             /* modulo */
    case 3: return v & 0x3F;
    case 4: return 0x8000 | ((2u << (v % 14)) - 1);           /* multiple wrap-around */
    default: return 0xFFFFFF;
    }
}

static void random_state(dsp_machine *m, uint64_t *x)
{
    dsp563_state *s = &m->s;
    uint64_t n = s->instructions;
    memset(s, 0, sizeof(*s));
    s->instructions = n;
    s->a = acc56(x);
    s->b = acc56(x);
    s->x0 = word24(x);
    s->x1 = word24(x);
    s->y0 = word24(x);
    s->y1 = word24(x);
    for(int i = 0; i < 8; i++) {
        s->r[i] = address(x);
        s->n[i] = next64(x) & 1 ? (uint32_t)next64(x) & 0x1F : word24(x);
        s->m[i] = modifier(x);
    }
    for(int i = 0; i < 16; i++) {
        s->ssh[i] = word24(x);
        s->ssl[i] = word24(x);
    }
    s->sr = (uint32_t)next64(x) & 0xFFFFFF;
    s->omr = (uint32_t)next64(x) & 0xFFFFFF;
    s->sp = next64(x) % 16;
    s->sc = (uint32_t)next64(x) & 0x1F;
    s->sz = word24(x);
    s->vba = (uint32_t)next64(x) & 0xFFFF00;
    s->ep = word24(x);
    s->la = word24(x);
    s->lc = next64(x) & 1 ? (uint32_t)next64(x) & 3 : word24(x);
}

uint64_t dsp_fuzz(dsp_machine *m, const uint32_t *loop_ends, size_t n_loop_ends, int states, uint64_t seed)
{
    uint64_t x = seed, done = 0;
    dsp563_state *s = &m->s;
    m->check = 1;
    for(uint32_t i = 0; i < 0x10000; i++) {
        m->xram[i] = word24(&x);
        m->yram[i] = word24(&x);
    }
    for(uint32_t i = 0; i < 0x80000; i++) m->ext1[i] = word24(&x);
    for(size_t f = 0; f < m->nfns; f++) {
        for(uint32_t pc = m->fns[f].start; pc < m->fns[f].end; pc++) {
            int ends_loop = 0;
            uint32_t last = (pc + (uint32_t)dsp563_length(&m->bus, pc) - 1) & 0xFFFFFF;
            for(size_t k = 0; k < n_loop_ends; k++) ends_loop |= loop_ends[k] == last;
            for(int k = 0; k < states; k++) {
                random_state(m, &x);
                if(ends_loop && k & 1) s->la = last;
                else if(s->la == last) s->la ^= 0x800000;
                if((k & 6) == 2) {                 /* after a REP: only instructions translated for it run */
                    s->rep_pending = 1;
                    s->rep_saved_lc = word24(&x);
                    s->lc = 1 + (uint32_t)next64(&x) % 12;
                }
                s->pc = pc;
                m->deadline = s->instructions + 1; /* one instruction */
                m->n_native_log = 0;
                uint64_t n0 = s->instructions;
                m->fns[f].fn(m);
                if(s->instructions == n0 && !s->rep_pending && k > 2) break;     /* no instruction starts here */
                done += s->instructions != n0;
                for(int w = m->n_native_log - 1; w >= 0; w--) {                  /* undo: it may have hit the program */
                    const struct dsp_write_log *l = &m->native_log[w];
                    if(m->page[l->space][l->addr >> 12]) dsp_write(m, l->space, l->addr, l->before);
                }
            }
        }
    }
    return done;
}
