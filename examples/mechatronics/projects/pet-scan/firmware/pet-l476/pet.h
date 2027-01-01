/*
 * The logic of the scan controller of a PET, without any register: main.c feeds it, and bench.py runs the same file on a computer.
 * It takes the body through the ring bed by bed, lets the coincidence processor count only while the table is in its place, and looks at
 * every detector module in turn: does it count, is its clock right, how warm is it. Millimetres, kilograms, seconds. Once a millisecond.
 */
#ifndef PET_H
#define PET_H
#include <stdint.h>

#define MODULES 24u
enum { P_IDLE, P_TRAVEL, P_SCAN, P_IMAGE, P_FAULT };
enum { F_TABLE = 1, F_MODULES = 2, F_CLOCK = 4, F_HOT = 8, F_STOPPED = 16, F_LATE = 32, F_IMAGE = 64, F_SERVICE = 128 };
#define BUSY 256u                /* refused, because a scan is running */
enum { G_PLACE = 1, G_MODULES = 2, G_CLOCK = 4, G_BIAS = 8, G_HOT = 16, G_TIME = 32, G_SERVICE = 64 };      /* checks that can be switched off to see what they are for */

struct pet_settings {            /* the service settings, at 0x20000000 in the chip */
    uint32_t magic;              /* +0x00 0x20544550 "PET " */
    uint32_t guards;             /* +0x04 bits G_... */
    float align[3];              /* +0x08 mm: what to add to a place in the CT to get it in the ring, beside the way of the table */
    float zero;                  /* +0x14 mm of travel at which the middle of the body is in the middle of the ring */
    float place_ct;              /* +0x18 mm: how high the body lay in the CT */
    float within;                /* +0x1C mm that the table may be off its place during a bed */
    float sag;                   /* +0x20 mm for each kg on the end of the tabletop at 2000 mm of travel */
    float top;                   /* +0x24 kg: the part of the tabletop's own weight that bends it */
    float speed;                 /* +0x28 mm/s of the table between beds */
    float quiet;                 /* +0x2C a module that counts less than this part of the average is dead ... */
    float loud;                  /* +0x30 ... and one that counts more than so many times the average is broken */
    uint32_t spare;              /* +0x34 so many modules may be missing */
    float clock;                 /* +0x38 ns that a module's clock may be off its two neighbours */
    float bias;                  /* +0x3C V at 25 degrees C */
    float rise;                  /* +0x40 V for each degree: keeps the light of 511 keV at the same height */
    float hot;                   /* +0x44 degrees C: too warm */
    float look;                  /* +0x48 s of counting between two looks at a module */
};
struct pet_in {
    uint32_t order;              /* a new number is a new scan */
    uint32_t beds;
    float first, step;           /* mm of travel: the first bed, and from one to the next */
    float seconds;               /* for each bed, with the gate open */
    float height;                /* mm */
    uint32_t chain, stop, reset;
    uint32_t gate;               /* the processor counts now */
    float load;                  /* kg */
    uint32_t table_state, table_fault;
    float travel, lift;          /* as the table reports them */
    uint32_t serviced;           /* number of the detector for which the tables of the service scan were made ... */
    uint32_t detector;           /* ... and the number that the detector has */
    uint32_t shown;              /* the module of which the following is, from 1 */
    uint32_t singles, led;       /* counted since the bed began */
    float lead;                  /* sum of its time differences, ns */
    float warm;                  /* degrees C */
    uint32_t ready, failed;      /* images made so far; the last one could not be made */
};
struct pet_out {
    uint32_t table_order;
    float table[3];              /* height, travel, speed */
    uint32_t halt;               /* line to the table */
    uint32_t arm, table_ok;      /* lines to the processor */
    uint32_t clear;              /* a new number: its counters begin at 0 */
    uint32_t use;                /* bit n: module n counts */
    uint32_t show;               /* tell me about this module, from 1; and it gets this voltage: */
    float bias;
    uint32_t bed;                /* from 1; 0: none */
    float counted;               /* s of this bed */
    float lift;                  /* mm: how much higher the body lies than in the CT, with the sag of the tabletop */
    float worst;                 /* ns, the largest clock error of the last look */
    uint32_t images;             /* a new number: make the image */
    uint32_t state, fault, refused;
};
void pet_init(const struct pet_settings *s);
void pet_step(const struct pet_in *in, struct pet_out *out);
#endif
