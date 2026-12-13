/*
 * Host machine for translated DSP56300 programs (see dsp_machine.h).
 *
 * Copyright (c) 2026 embeddyn contributors
 * This file is licensed under the MIT License.
 */
#include "dsp_machine.h"

#include <stdlib.h>
#include <string.h>

#define M24 0xFFFFFFu
#define IO_BASE 0xFFFF80u

/* ---------------------------------------------------------------------------------------------------- */
/* ESAI (DSP56362/DSP56367 user manual chapter 8; the same model as Renode's DSP56362_ESAI) */

#define ESAI_SYN (1u << 6)
#define ESAI_PR (1u << 19)
#define ESAI_EIE (1u << 20)
#define ESAI_EDIE (1u << 21)
#define ESAI_IE (1u << 22)
#define ESAI_LIE (1u << 23)

static int tx_enabled(const dsp_esai *e) { return (e->tcr & ESAI_PR) ? 0 : (int)(e->tcr & 0x3F); }
static int rx_enabled(const dsp_esai *e) { return (e->rcr & ESAI_PR) ? 0 : (int)(e->rcr & 0x0F); }

static int slot_bits(uint32_t sws)
{
    switch(sws & 0x1F) {
    case 0x00: return 8;
    case 0x04: case 0x01: return 12;
    case 0x08: case 0x05: case 0x02: return 16;
    case 0x0C: case 0x09: case 0x06: case 0x03: return 20;
    case 0x18: case 0x15: case 0x12: case 0x0F: case 0x1F: return 32;
    default: return 24;
    }
}

static double esai_rate(dsp_machine *m, uint32_t ccr, uint32_t cr)
{
    if(m->word_rate > 0) return m->word_rate;
    double pm = (ccr & 0xFF) + 1, psr = (ccr & (1u << 8)) ? 1 : 8, fp = ((ccr >> 14) & 0xF) + 1;
    return m->clock_hz / (2.0 * pm * psr * fp) / slot_bits(cr >> 10);
}

static void esai_schedule(dsp_machine *m)
{
    dsp_esai *e = &m->esai;
    double now = (double)m->s.instructions;
    e->tx_next = tx_enabled(e) ? now + m->clock_hz / esai_rate(m, e->tccr, e->tcr) : -1;
    e->rx_next = -1;
    if(rx_enabled(e)) {
        int sync = (e->saicr & ESAI_SYN) != 0;
        e->rx_next = now + m->clock_hz / (sync ? esai_rate(m, e->tccr, e->tcr) : esai_rate(m, e->rccr, e->rcr));
    }
    m->deadline = 0;                              /* re-plan the next event */
}

static int slot_on(uint32_t cr, uint32_t ma, uint32_t mb, int slot)
{
    int network = ((cr >> 8) & 3) == 1;
    return network ? (int)((((mb << 16) | ma) >> slot) & 1) : slot == 0;
}

static void esai_tx_slot(dsp_machine *m)
{
    dsp_esai *e = &m->esai;
    int slots = (int)((e->tccr >> 9) & 0x1F) + 1;
    int network = ((e->tcr >> 8) & 3) == 1;
    if(network || e->tx_slot == 0) {
        if(slot_on(e->tcr, e->tsma, e->tsmb, e->tx_slot) && !e->skip_next) {
            if(e->tde) e->tue = 1;
            e->transmitted++;
            if(e->out) {
                fprintf(e->out, "%d %06x %06x %06x %06x %06x %06x\n", e->tx_slot, e->tx[0], e->tx[1], e->tx[2],
                        e->tx[3], e->tx[4], e->tx[5]);
            }
        }
        e->skip_next = 0;
        int next = e->tx_slot + 1 == slots ? 0 : e->tx_slot + 1;   /* the flags describe the next slot */
        e->tde = 1;
        e->tede = (next & 1) == 0;
        e->tode = !e->tede;
        e->written = 0;
        e->status_read = 0;
    }
    if(e->tx_slot == slots - 1) e->tx_last = 1;   /* latched until the interrupt is taken */
    e->tx_slot = e->tx_slot == slots - 1 ? 0 : e->tx_slot + 1;
}

static void esai_rx_slot(dsp_machine *m)
{
    dsp_esai *e = &m->esai;
    uint32_t ccr = (e->saicr & ESAI_SYN) ? e->tccr : e->rccr;
    int slots = (int)((ccr >> 9) & 0x1F) + 1;
    if(slot_on(e->rcr, e->rsma, e->rsmb, e->rx_slot)) {
        if(e->rdf) e->roe = 1;
        for(int i = 0; i < 4; i++) {
            if(rx_enabled(e) & (1 << i)) e->rx[i] = 0;   /* no input stream: silence */
        }
        e->rdf = 1;
        e->redf = (e->rx_slot & 1) == 0;
        e->rodf = !e->redf;
        e->read_mask = 0;
    }
    if(e->rx_slot == slots - 1) e->rx_last = 1;
    e->rx_slot = e->rx_slot == slots - 1 ? 0 : e->rx_slot + 1;
}

static uint32_t esai_read(dsp_machine *m, int w, int peek)
{
    dsp_esai *e = &m->esai;
    if(w >= 8 && w <= 11) {
        int n = w - 8;
        if(!peek) {
            e->read_mask |= 1 << n;
            if((e->read_mask & rx_enabled(e)) == rx_enabled(e)) {
                e->rdf = e->redf = e->rodf = 0;
                if(e->status_read) e->roe = 0;
            }
        }
        return e->rx[n];
    }
    switch(w) {
    case 0x13:
        if(!peek) e->status_read = 1;
        return (uint32_t)((e->rx_slot == 1 ? 1 << 6 : 0) | (e->roe << 7) | (e->rdf << 8) | (e->redf << 9)
                          | (e->rodf << 10) | (e->tx_slot == 1 ? 1 << 13 : 0) | (e->tue << 14) | (e->tde << 15)
                          | (e->tede << 16) | (e->tode << 17));
    case 0x14: return e->saicr;
    case 0x15: return e->tcr;
    case 0x16: return e->tccr;
    case 0x17: return e->rcr;
    case 0x18: return e->rccr;
    case 0x19: return e->tsma;
    case 0x1A: return e->tsmb;
    case 0x1B: return e->rsma;
    case 0x1C: return e->rsmb;
    case 0x1D: case 0x1E: case 0x1F: return e->port[w - 0x1D];
    }
    return 0;
}

static void tx_full(dsp_esai *e)
{
    e->tde = e->tede = e->tode = 0;
    if(e->status_read) e->tue = 0;
}

static void esai_write(dsp_machine *m, int w, uint32_t v)
{
    dsp_esai *e = &m->esai;
    v &= M24;
    if(w <= 5) {
        e->tx[w] = v;
        e->written |= 1 << w;
        if((e->written & tx_enabled(e)) == tx_enabled(e)) tx_full(e);
        return;
    }
    switch(w) {
    case 6: e->skip_next = 1; tx_full(e); break;     /* TSR */
    case 0x14: e->saicr = v & 0x1C7; esai_schedule(m); break;
    case 0x15: {
        int was = tx_enabled(e) != 0;
        e->tcr = v;
        if(!(e->tcr & ESAI_LIE)) e->tx_last = 0;
        if((e->tcr & ESAI_PR) || tx_enabled(e) == 0) {
            e->tde = e->tede = e->tode = e->tue = e->tx_last = 0;
        } else if(!was) {
            e->tx_slot = 0;
        }
        esai_schedule(m);
        break;
    }
    case 0x16: e->tccr = v; esai_schedule(m); break;
    case 0x17: {
        int was = rx_enabled(e) != 0;
        e->rcr = v;
        if(!(e->rcr & ESAI_LIE)) e->rx_last = 0;
        if((e->rcr & ESAI_PR) || rx_enabled(e) == 0) {
            e->rdf = e->redf = e->rodf = e->roe = e->rx_last = 0;
        } else if(!was) {
            e->rx_slot = 0;
        }
        esai_schedule(m);
        break;
    }
    case 0x18: e->rccr = v; esai_schedule(m); break;
    case 0x19: e->tsma = v & 0xFFFF; break;
    case 0x1A: e->tsmb = v & 0xFFFF; break;
    case 0x1B: e->rsma = v & 0xFFFF; break;
    case 0x1C: e->rsmb = v & 0xFFFF; break;
    case 0x1D: case 0x1E: case 0x1F: e->port[w - 0x1D] = v; break;
    }
}

/* ---------------------------------------------------------------------------------------------------- */
/* triple timer (DSP56303 user manual chapter 9, modes 0-2 counting CLK/2; the same model as Renode's) */

#define TCSR_TE (1u << 0)
#define TCSR_TOIE (1u << 1)
#define TCSR_TCIE (1u << 2)
#define TCSR_TRM (1u << 9)
#define TCSR_TOF (1u << 20)
#define TCSR_TCF (1u << 21)

static uint32_t timer_count(const dsp_machine *m, const dsp_timer *t)
{
    return t->next >= 0 ? (uint32_t)(t->count + (m->s.instructions - t->since) / 2) & M24 : t->count;
}

static uint64_t to_compare(const dsp_timer *t) { return (uint64_t)((t->tcpr - t->count) & M24) + 1; }
static uint64_t to_overflow(const dsp_timer *t) { return 0x1000000ull - t->count; }

static void timer_schedule(dsp_machine *m, dsp_timer *t, uint64_t now)
{
    t->next = -1;
    t->since = now;
    m->deadline = 0;
    if(!(t->tcsr & TCSR_TE)) return;
    t->steps = to_compare(t) < to_overflow(t) ? to_compare(t) : to_overflow(t);
    t->next = (double)(now + 2 * t->steps);
}

static void timer_event(dsp_machine *m, dsp_timer *t)
{
    int compare = t->steps == to_compare(t), overflow = t->steps == to_overflow(t);
    uint64_t at = t->since + 2 * t->steps;
    t->count = (uint32_t)(t->count + t->steps) & M24;
    if(compare) {
        t->tcsr |= TCSR_TCF;
        if(t->tcsr & TCSR_TRM) t->count = t->tlr;
    }
    if(overflow) t->tcsr |= TCSR_TOF;
    timer_schedule(m, t, at);
}

static uint32_t timer_read(dsp_machine *m, int w)
{
    if(w == 2) return m->tpcr;
    if(w == 3) return m->tplr;
    if(w < 4) return 0;
    const dsp_timer *t = &m->timer[(15 - w) / 4];
    switch(w & 3) {
    case 0: return timer_count(m, t);
    case 1: return t->tcpr;
    case 2: return t->tlr;
    default: return t->tcsr;
    }
}

static void timer_write(dsp_machine *m, int w, uint32_t v)
{
    if(w == 2) m->tpcr = v;
    if(w == 3) m->tplr = v;
    if(w < 4) return;
    dsp_timer *t = &m->timer[(15 - w) / 4];
    uint64_t now = m->s.instructions;
    switch(w & 3) {
    case 0: return;                               /* TCR is read-only */
    case 1:
        t->count = timer_count(m, t);
        t->tcpr = v;
        timer_schedule(m, t, now);
        return;
    case 2: t->tlr = v; return;
    }
    int was = (t->tcsr & TCSR_TE) != 0;
    uint32_t count = timer_count(m, t), flags = TCSR_TOF | TCSR_TCF;
    t->tcsr = (v & 0x00AFF7) | (t->tcsr & flags & ~v);       /* writing 1 clears a flag */
    if(!(t->tcsr & TCSR_TE)) t->tcsr &= ~flags;
    t->count = (t->tcsr & TCSR_TE) && !was ? t->tlr : count;
    timer_schedule(m, t, now);
}

/* ---------------------------------------------------------------------------------------------------- */
/* HDI08 (DSP56303 user manual chapter 6; the DSP side of Renode's model) */

#define HPCR_HEN (1u << 6)

static void hdi08_transfer(dsp_hdi08 *h)
{
    if(h->to_dsp_full && !h->hrdf) {
        h->hrx = h->to_dsp;
        h->hrdf = 1;
        h->to_dsp_full = 0;
    }
    if(!h->htde && !h->to_host_full) {
        h->to_host = h->htx;
        h->to_host_full = 1;
        h->htde = 1;
    }
}

static uint32_t hdi08_read(dsp_machine *m, int w, int peek)
{
    dsp_hdi08 *h = &m->hdi08;
    uint32_t v;
    switch(w) {
    case 0: return h->hcr;
    case 1: return (h->hrdf ? 1u : 0) | (h->htde ? 2u : 0);
    case 2: return h->hpcr;
    case 3: return h->hbar;
    case 4:
        v = h->hrx;
        if(!peek && h->hrdf) {
            h->hrdf = 0;
            hdi08_transfer(h);
        }
        return v;
    case 6: return h->hddr;
    case 7: return h->hdr;
    }
    return 0;
}

static void hdi08_write(dsp_machine *m, int w, uint32_t v)
{
    dsp_hdi08 *h = &m->hdi08;
    switch(w) {
    case 0: h->hcr = v & 0x1F; break;
    case 2:
        h->hpcr = v & 0xFF7F;
        if(!(h->hpcr & HPCR_HEN)) {               /* individual reset: the data registers are empty */
            h->hrdf = h->to_dsp_full = h->to_host_full = 0;
            h->htde = 1;
        }
        break;
    case 3: h->hbar = v & 0xFF; break;
    case 5:
        h->htx = v;
        h->htde = 0;
        hdi08_transfer(h);
        break;
    case 6: h->hddr = v & 0xFFFF; break;
    case 7: h->hdr = v & 0xFFFF; break;
    }
}

int dsp_host_send(dsp_machine *m, uint32_t word)
{
    dsp_hdi08 *h = &m->hdi08;
    if(!(h->hpcr & HPCR_HEN) || h->to_dsp_full) return 0;
    h->to_dsp = word & M24;
    h->to_dsp_full = 1;
    hdi08_transfer(h);
    return 1;
}

int dsp_host_receive(dsp_machine *m, uint32_t *word)
{
    dsp_hdi08 *h = &m->hdi08;
    if(!(h->hpcr & HPCR_HEN) || !h->to_host_full) return 0;
    *word = h->to_host;
    h->to_host_full = 0;
    hdi08_transfer(h);
    return 1;
}

/* ---------------------------------------------------------------------------------------------------- */
/* interrupt requests: ESAI, HDI08 and timers at their IPR-P levels (DSP56362 Table D-3 order within a level) */

static int esai_request(const dsp_esai *e, int v)
{
    switch(v) {
    case 0x30: return e->rdf && (e->rcr & ESAI_IE);
    case 0x32: return e->redf && (e->rcr & ESAI_EDIE);
    case 0x34: return e->roe && (e->rcr & ESAI_EIE);
    case 0x36: return e->rx_last && (e->rcr & ESAI_LIE);
    case 0x38: return e->tde && (e->tcr & ESAI_IE);
    case 0x3A: return e->tede && (e->tcr & ESAI_EDIE);
    case 0x3C: return e->tue && (e->tcr & ESAI_EIE);
    case 0x3E: return e->tx_last && (e->tcr & ESAI_LIE);
    }
    return 0;
}

static int timer_request(const dsp_machine *m, int v)
{
    uint32_t tcsr = m->timer[(v - 0x54) / 4].tcsr;
    uint32_t need = v & 2 ? TCSR_TOF | TCSR_TOIE : TCSR_TCF | TCSR_TCIE;
    return (tcsr & need) == need;
}

static int hdi08_request(const dsp_hdi08 *h, int v)
{
    if(!(h->hpcr & HPCR_HEN)) return 0;
    return v == 0x60 ? h->hrdf && (h->hcr & 1) : h->htde && (h->hcr & 2);
}

static int pending_irq(dsp_machine *m, int *vector, int *level)
{
    static const int order[16] = { 0x34, 0x32, 0x30, 0x36, 0x3C, 0x3E, 0x3A, 0x38, 0x60, 0x62,
                                   0x56, 0x54, 0x5A, 0x58, 0x5E, 0x5C };
    int best = -1;
    for(int i = 0; i < 16; i++) {
        int v = order[i];
        int field = v < 0x40 ? 0 : v >= 0x60 ? 4 : 8;         /* IPR-P: ESAI, HDI08, timers */
        int lvl = (int)((m->iprp >> field) & 3) - 1;
        if(lvl <= best) continue;
        if(v < 0x40 ? esai_request(&m->esai, v) : v >= 0x60 ? hdi08_request(&m->hdi08, v) : timer_request(m, v)) {
            best = lvl;
            *vector = v;
        }
    }
    *level = best;
    return best >= 0;
}

static int take_irq(dsp_machine *m)
{
    int vector = 0, level;
    if(!pending_irq(m, &vector, &level)) return 0;
    m->s.halted = 0;                              /* a request ends WAIT even when it is masked */
    if(!dsp563_interrupt_allowed(&m->s, level)) return 0;
    if(vector == 0x3E) m->esai.tx_last = 0;
    if(vector == 0x36) m->esai.rx_last = 0;
    if(vector >= 0x54 && vector < 0x60) m->timer[(vector - 0x54) / 4].tcsr &= ~(vector & 2 ? TCSR_TOF : TCSR_TCF);
    m->interrupts++;
    dsp563_interrupt(&m->s, &m->bus, m->s.vba + (uint32_t)vector, level);
    return 1;
}

/* ---------------------------------------------------------------------------------------------------- */
/* bus */

static uint32_t io_read(dsp_machine *m, int space, uint32_t a, int peek)
{
    if(space != DSP563_X) return 0;
    uint32_t off = a - IO_BASE;
    if(off >= 0x20 && off < 0x40) return esai_read(m, (int)off - 0x20, peek);
    switch(off) {
    case 0x7E: return m->iprp;
    case 0x7F: return m->iprc;
    }
    if(off < 0x10) return timer_read(m, (int)off);
    if(off >= 0x42 && off <= 0x49) return hdi08_read(m, (int)off - 0x42, peek);
    return 0;
}

static void io_write(dsp_machine *m, int space, uint32_t a, uint32_t v)
{
    if(space != DSP563_X) return;
    uint32_t off = a - IO_BASE;
    if(off >= 0x20 && off < 0x40) {
        esai_write(m, (int)off - 0x20, v);
    } else if(off == 0x7E) {
        m->iprp = v & 0xFFF;
    } else if(off == 0x7F) {
        m->iprc = v & M24;
    } else if(off < 0x10) {
        timer_write(m, (int)off, v & M24);
    } else if(off >= 0x42 && off <= 0x49) {
        hdi08_write(m, (int)off - 0x42, v & M24);
    }
    m->deadline = 0;                              /* an interrupt may be pending now */
}

uint32_t dsp_read(dsp_machine *m, int space, uint32_t a)
{
    a &= M24;
    uint32_t *pg = m->page[space][a >> 12];
    if(pg) return pg[a & 0xFFF];
    if(a >= IO_BASE) return io_read(m, space, a, 0);
    return 0;
}

void dsp_write(dsp_machine *m, int space, uint32_t a, uint32_t v)
{
    a &= M24;
    uint32_t *pg = m->page[space][a >> 12];
    if(pg) {
        pg[a & 0xFFF] = v & M24;
    } else if(a >= IO_BASE) {
        io_write(m, space, a, v & M24);
    }
}

static uint32_t peek(dsp_machine *m, int space, uint32_t a)
{
    a &= M24;
    uint32_t *pg = m->page[space][a >> 12];
    if(pg) return pg[a & 0xFFF];
    if(a >= IO_BASE) return io_read(m, space, a, 1);
    return 0;
}

static uint32_t bus_read(void *ctx, int space, uint32_t a) { return dsp_read(ctx, space, a); }
static void bus_write(void *ctx, int space, uint32_t a, uint32_t v) { dsp_write(ctx, space, a, v); }

/* ---------------------------------------------------------------------------------------------------- */

dsp_machine *dsp_machine_new(void)
{
    dsp_machine *m = calloc(1, sizeof(*m));
    m->pram = calloc(0x10000, 4);
    m->xram = calloc(0x10000, 4);
    m->yram = calloc(0x10000, 4);
    m->ext0 = calloc(0x40000, 4);
    m->ext1 = calloc(0x80000, 4);
    uint32_t *own[3] = { m->pram, m->xram, m->yram };
    for(int sp = 0; sp < 3; sp++) {
        for(int p = 0; p < 16; p++) m->page[sp][p] = own[sp] + p * 0x1000;
        for(int p = 0x40; p < 0x80; p++) m->page[sp][p] = m->ext0 + (p - 0x40) * 0x1000;
        for(int p = 0x80; p < 0x100; p++) m->page[sp][p] = m->ext1 + (p - 0x80) * 0x1000;
    }
    m->bus.ctx = m;
    m->bus.read = bus_read;
    m->bus.write = bus_write;
    m->clock_hz = 100e6;
    m->esai.tsma = m->esai.tsmb = m->esai.rsma = m->esai.rsmb = 0xFFFF;
    m->esai.tx_next = m->esai.rx_next = -1;
    for(int i = 0; i < 3; i++) m->timer[i].next = -1;
    m->hdi08.htde = 1;
    m->hdi08.hbar = 0x80;
    dsp563_reset(&m->s);
    return m;
}

void dsp_machine_free(dsp_machine *m)
{
    if(!m) return;
    free(m->pram);
    free(m->xram);
    free(m->yram);
    free(m->ext0);
    free(m->ext1);
    free(m->seen);
    free(m->checked_at);
    free(m);
}

void dsp_load(dsp_machine *m, const dsp_image_block *b, size_t n)
{
    for(size_t i = 0; i < n; i++) {
        for(uint32_t k = 0; k < b[i].count; k++) dsp_write(m, b[i].space, b[i].address + k, b[i].words[k]);
    }
}

void dsp_set_code(dsp_machine *m, const dsp_fn_range *fns, size_t n)
{
    m->fns = fns;
    m->nfns = n;
}

static dsp_fn find_fn(dsp_machine *m, uint32_t pc)
{
    size_t lo = 0, hi = m->nfns;
    while(lo < hi) {
        size_t mid = (lo + hi) / 2;
        if(pc < m->fns[mid].start) hi = mid;
        else if(pc >= m->fns[mid].end) lo = mid + 1;
        else return m->fns[mid].fn;
    }
    return NULL;
}

static void exception(dsp_machine *m, uint32_t pc)
{
    dsp563_state *s = &m->s;
    if(s->exception == DSP563_EXC_NONE) return;
    m->exceptions++;
    if(s->exception == DSP563_EXC_ILLEGAL) {
        m->illegal++;
        if(m->verbose) fprintf(stderr, "illegal instruction at P:$%06X\n", pc);
    } else if(m->verbose) {
        fprintf(stderr, "exception %u at P:$%06X\n", s->exception, pc);
    }
    if(s->exception == DSP563_EXC_DEBUG) {
        s->exception = DSP563_EXC_NONE;
        return;
    }
    uint32_t v = dsp563_exception_vector((int)s->exception);
    s->exception = DSP563_EXC_NONE;
    dsp563_interrupt(s, &m->bus, s->vba + v, 3);
}

static double next_event(dsp_machine *m)
{
    double t = -1;
    if(m->esai.tx_next >= 0) t = m->esai.tx_next;
    if(m->esai.rx_next >= 0 && (t < 0 || m->esai.rx_next < t)) t = m->esai.rx_next;
    for(int i = 0; i < 3; i++) {
        if(m->timer[i].next >= 0 && (t < 0 || m->timer[i].next < t)) t = m->timer[i].next;
    }
    return t;
}

static void events(dsp_machine *m)
{
    double now = (double)m->s.instructions;
    for(int i = 0; i < 3; i++) {
        while(m->timer[i].next >= 0 && m->timer[i].next <= now) timer_event(m, &m->timer[i]);
    }
    dsp_esai *e = &m->esai;
    while(e->tx_next >= 0 && e->tx_next <= now) {
        double period = m->clock_hz / esai_rate(m, e->tccr, e->tcr);
        esai_tx_slot(m);
        e->tx_next += period;
    }
    while(e->rx_next >= 0 && e->rx_next <= now) {
        int sync = (e->saicr & ESAI_SYN) != 0;
        double period = m->clock_hz / (sync ? esai_rate(m, e->tccr, e->tcr) : esai_rate(m, e->rccr, e->rcr));
        esai_rx_slot(m);
        e->rx_next += period;
    }
}

static void mark(dsp_machine *m, uint32_t pc)
{
    if(m->seen) m->seen[(pc & M24) >> 3] |= (uint8_t)(1u << (pc & 7));
}

void dsp_run(dsp_machine *m, uint64_t stop)
{
    dsp563_state *s = &m->s;
    while(s->instructions < stop) {
        events(m);
        if(!s->rep_pending && take_irq(m)) continue;   /* REP and its instruction are not separated */
        double t = next_event(m);
        uint64_t dl = stop;
        if(t >= 0 && (uint64_t)t + 1 < dl) dl = (uint64_t)t + 1;
        m->deadline = dl;
        if(s->halted) {                           /* WAIT/STOP: time passes until the next event */
            s->instructions = dl;
            continue;
        }
        if(!s->rep_pending && !s->irq_fast) {
            dsp_fn fn = find_fn(m, s->pc);
            if(fn) {
                uint64_t n0 = s->instructions;
                uint32_t pc0 = s->pc;
                m->native_entries++;
                fn(m);
                if(s->exception) exception(m, pc0);
                if(s->instructions != n0) continue;
            }
        }
        /* no translation here, a guard failed (patched code, REP) or translated code did nothing: interpret one */
        uint32_t pc = s->pc;
        mark(m, pc);
        m->interpreted++;
        dsp563_step(s, &m->bus);
        exception(m, pc);
    }
}

size_t dsp_write_trace(dsp_machine *m, FILE *f)
{
    size_t n = 0;
    if(!m->seen) return 0;
    long start = -1;
    for(uint32_t a = 0; a <= M24 + 1; a++) {
        int on = a <= M24 && (m->seen[a >> 3] >> (a & 7)) & 1;
        if(on) {
            n++;
            if(start < 0) start = (long)a;
        } else if(start >= 0) {
            fprintf(f, "%06lx-%06x\n", start, a - 1);
            start = -1;
        }
    }
    return n;
}

/* ---------------------------------------------------------------------------------------------------- */
/* check mode */

static uint32_t shadow_read(void *ctx, int space, uint32_t a)
{
    dsp_machine *m = ctx;
    a &= M24;
    for(int i = m->nlog - 1; i >= 0; i--) {
        if(m->log[i].space == space && m->log[i].addr == a) {
            if(!m->page[space][a >> 12]) m->incomparable = 1;    /* a device register read back: its value is not known */
            return m->log[i].value;
        }
    }
    return peek(m, space, a);
}

static void shadow_write(void *ctx, int space, uint32_t a, uint32_t v)
{
    dsp_machine *m = ctx;
    if(m->nlog < DSP_CHECK_LOG) m->log[m->nlog++] = (struct dsp_write_log){ space, a & M24, v & M24, 0 };
    else m->incomparable = 1;
}

void dsp_check_write(dsp_machine *m, int space, uint32_t a, uint32_t v)
{
    if(m->n_native_log < DSP_CHECK_LOG) {
        m->native_log[m->n_native_log++] = (struct dsp_write_log){ space, a & M24, v & M24, peek(m, space, a) };
    } else {
        m->incomparable = 1;
    }
}

void dsp_check_begin(dsp_machine *m, uint32_t pc)
{
    dsp563_bus sb = { m, shadow_read, shadow_write };
    m->ref = m->s;
    m->ref.pc = pc;
    m->nlog = m->n_native_log = m->incomparable = 0;
    dsp563_step(&m->ref, &sb);
}

#define CMP(field) if(a->field != b->field) { fprintf(stderr, "check P:$%06X: " #field " native %llx interpreter %llx\n", pc, (unsigned long long)a->field, (unsigned long long)b->field); bad = 1; }

void dsp_check_end(dsp_machine *m, uint32_t pc)
{
    const dsp563_state *a = &m->s, *b = &m->ref;
    int bad = 0;
    if(m->incomparable) {                             /* more writes than the log holds (REP), or an I/O read-back: not comparable */
        m->incomparable = 0;
        m->unchecked++;
        return;
    }
    m->checked++;
    if(m->checked_at) m->checked_at[pc >> 3] |= (uint8_t)(1u << (pc & 7));
    CMP(x0) CMP(x1) CMP(y0) CMP(y1) CMP(a) CMP(b) CMP(pc) CMP(sr) CMP(omr) CMP(sp) CMP(sc) CMP(sz) CMP(la) CMP(lc)
    CMP(vba) CMP(ep) CMP(rep_pending) CMP(halted) CMP(exception) CMP(instructions) CMP(cycles)
    for(int i = 0; i < 8; i++) { CMP(r[i]) CMP(n[i]) CMP(m[i]) }
    for(int i = 0; i < 16; i++) { CMP(ssh[i]) CMP(ssl[i]) }
    if(m->nlog != m->n_native_log) {
        fprintf(stderr, "check P:$%06X: memory writes native %d interpreter %d\n", pc, m->n_native_log, m->nlog);
        bad = 1;
    }
    for(int i = 0; i < m->nlog && i < m->n_native_log; i++) {
        const struct dsp_write_log *w = &m->native_log[i], *r = &m->log[i];
        if(w->space != r->space || w->addr != r->addr || w->value != r->value) {
            fprintf(stderr, "check P:$%06X: write %d native %c:$%06X=%06x interpreter %c:$%06X=%06x\n", pc, i,
                    "PXY"[w->space], w->addr, w->value, "PXY"[r->space], r->addr, r->value);
            bad = 1;
        }
    }
    if(bad) m->mismatches++;
}
