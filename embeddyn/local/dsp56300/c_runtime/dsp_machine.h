/*
 * Host machine for DSP56300 programs translated to C by embeddyn (python -m embeddyn.local.dsp56300 cgen).
 *
 * A DSP56367-like system: P/X/Y RAM of 64K words each from address 0, one external RAM at $040000-$07FFFF and one
 * at $080000-$0FFFFF that P, X and Y all see (the AAR0/AAR1 windows), and a small set of I/O models in
 * X:$FFFF80-$FFFFFF: interrupt priority registers (IPR-P/IPR-C), the ESAI (time slots, flags and interrupts, as
 * in the Renode model), the triple timer (compare/overflow modes) and the HDI08 data path with its interrupts (the
 * host side is dsp_host_send/dsp_host_receive; host commands and GPIO are not modelled). Every other I/O address
 * reads 0 and ignores writes.
 *
 * Time is counted in instructions (s.instructions); `clock_hz` converts it to seconds for the ESAI word rate.
 *
 * Copyright (c) 2026 embeddyn contributors
 * This file is licensed under the MIT License.
 */
#ifndef DSP_MACHINE_H
#define DSP_MACHINE_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#include "dsp563_core.h"

#ifdef __cplusplus
extern "C" {
#endif

#define DSP_CHECK_LOG 1024            /* memory writes of one checked instruction (REP) */

typedef struct dsp_machine dsp_machine;
typedef void (*dsp_fn)(dsp_machine *m);

/* A translated function: entered at any instruction address in [start, end). */
typedef struct dsp_fn_range {
    uint32_t start, end;
    dsp_fn fn;
} dsp_fn_range;

/* A block of initial memory contents. */
typedef struct dsp_image_block {
    int space;               /* DSP563_P, DSP563_X, DSP563_Y */
    uint32_t address;
    uint32_t count;
    const uint32_t *words;
} dsp_image_block;

typedef struct dsp_esai {
    uint32_t tcr, tccr, rcr, rccr, saicr, tsma, tsmb, rsma, rsmb;
    uint32_t tx[6], rx[4], port[3];
    int tde, tede, tode, tue, rdf, redf, rodf, roe, status_read, skip_next, tx_last, rx_last;
    int written, read_mask, tx_slot, rx_slot;
    double tx_next, rx_next;          /* time of the next slot, in instructions; < 0: stopped */
    uint64_t transmitted;             /* slots sent */
    FILE *out;                        /* optional: every sent slot as "slot tx0 .. tx5" */
} dsp_esai;

typedef struct dsp_timer {
    uint32_t tcsr, tlr, tcpr, count;  /* count at time `since` */
    uint64_t since;                   /* in instructions */
    double next;                      /* time of the next compare/overflow; < 0: stopped */
    uint64_t steps;                   /* counts until then */
} dsp_timer;

typedef struct dsp_hdi08 {
    uint32_t hcr, hpcr, hbar, hddr, hdr, hrx, htx;
    int hrdf, htde;                   /* DSP side: a word received / transmit register empty */
    uint32_t to_dsp, to_host;         /* the host side's data registers */
    int to_dsp_full, to_host_full;
} dsp_hdi08;

struct dsp_machine {
    dsp563_state s;
    dsp563_bus bus;
    uint32_t *page[3][4096];          /* 4K-word pages; NULL: I/O (top page of X/Y) or unmapped */
    uint32_t *pram, *xram, *yram;     /* 64K words each */
    uint32_t *ext0;                   /* $040000-$07FFFF, 256K words */
    uint32_t *ext1;                   /* $080000-$0FFFFF, 512K words */
    uint32_t iprc, iprp;
    dsp_esai esai;
    dsp_timer timer[3];
    dsp_hdi08 hdi08;
    uint32_t tpcr, tplr;              /* prescaler registers (storage only: the timers count CLK/2) */
    double clock_hz;                  /* instructions per second (default 100e6) */
    double word_rate;                 /* ESAI slots per second from an external clock (0: internal clocks) */

    /* translated code */
    const dsp_fn_range *fns;
    size_t nfns;
    uint64_t deadline;                /* translated code returns when s.instructions reaches it */

    /* statistics and tracing */
    uint8_t *seen;                    /* bitmap of executed P addresses (NULL: off) */
    uint64_t interpreted, native_entries, interrupts, exceptions, illegal;
    int verbose;

    /* check mode: every natively translated instruction is also run by the interpreter and compared */
    int check;
    uint64_t checked, mismatches, unchecked;
    uint8_t *checked_at;              /* bitmap of the compared instruction addresses (NULL: off) */
    dsp563_state ref;
    struct dsp_write_log { int space; uint32_t addr, value, before; } log[DSP_CHECK_LOG], native_log[DSP_CHECK_LOG];
    int nlog, n_native_log, incomparable; /* writes of the interpreter / of the translated instruction */
};

dsp_machine *dsp_machine_new(void);
void dsp_machine_free(dsp_machine *m);
void dsp_load(dsp_machine *m, const dsp_image_block *blocks, size_t n);
void dsp_set_code(dsp_machine *m, const dsp_fn_range *fns, size_t n);
/* Run until s.instructions reaches `stop` (interrupts, peripherals and the interpreter fallback included). */
void dsp_run(dsp_machine *m, uint64_t stop);
/* Write the executed P addresses as sorted "aaaaaa-bbbbbb" ranges; returns the number of addresses. */
size_t dsp_write_trace(dsp_machine *m, FILE *f);

uint32_t dsp_read(dsp_machine *m, int space, uint32_t addr);
void dsp_write(dsp_machine *m, int space, uint32_t addr, uint32_t value);

/* The host's end of the HDI08: send a word to the DSP / take one it sent. Returns 0 when the register is still full
   (send) or empty (receive), or while the DSP has the port disabled (HPCR HEN = 0). */
int dsp_host_send(dsp_machine *m, uint32_t word);
int dsp_host_receive(dsp_machine *m, uint32_t *word);

/* used by translated code */
void dsp_check_begin(dsp_machine *m, uint32_t pc);
void dsp_check_end(dsp_machine *m, uint32_t pc);
void dsp_check_write(dsp_machine *m, int space, uint32_t addr, uint32_t value);

/* Builds with DSP_CHECK: run every translated instruction `states` times from random registers, flags and data memory
   and compare with the interpreter (dsp_fuzz.c). Call it after dsp_load and dsp_set_code; it leaves the machine's
   state and data memory random. loop_ends: the LA values the translation knows (<prefix>_loop_ends). Returns the
   number of instructions executed; m->mismatches and m->checked_at have the outcome. */
uint64_t dsp_fuzz(dsp_machine *m, const uint32_t *loop_ends, size_t n_loop_ends, int states, uint64_t seed);

#ifdef __cplusplus
}
#endif
#endif
