/*
 * The logic of the coordinator of a SPECT/CT, without any register: main.c feeds it, and bench.py runs the same file on a computer.
 * One patient, one table, two scanners: it lets the CT scan, takes the table on to the SPECT, leads both heads round the body, and says
 * where the body lay in both. It keeps the alignment table and makes it from a scan of three capsules.
 * Millimetres, kilograms, seconds, radians. Called once a millisecond.
 */
#ifndef HYBRID_H
#define HYBRID_H
#include <stdint.h>

enum { H_IDLE, H_CT, H_OUT, H_TRAVEL, H_IN, H_SPECT, H_BACK, H_IMAGES, H_FAULT };
enum { F_CT = 1, F_TABLE = 2, F_SPECT = 4, F_HEADS = 8, F_STOPPED = 16, F_LATE = 32, F_IMAGES = 64, F_FIT = 128, F_JUMP = 256, F_LOAD = 512, F_ALIGN = 1024 };
#define BUSY 2048u               /* refused, because a scan is running */
enum { G_PLACE = 1, G_LOAD = 2, G_ALIGN = 4, G_FIT = 8, G_JUMP = 16, G_HEADS = 32, G_TIME = 64 };         /* checks that can be switched off to see what they are for */
#define CAPSULES 3

struct hybrid_settings {         /* the service settings, at 0x20000000 in the chip */
    uint32_t magic;              /* +0x00 0x52425948 "HYBR" */
    uint32_t guards;             /* +0x04 bits G_... */
    float align[3];              /* +0x08 mm: what to add to a place in the CT to get it in the SPECT, beside the way of the table */
    uint32_t aligned;            /* +0x14 1: the alignment table was measured */
    float zero;                  /* +0x18 mm of travel at which the middle of the body is in the middle of the heads */
    float within;                /* +0x1C mm that the table may be off its place during a scan */
    float sag;                   /* +0x20 mm for each kg on the end of the tabletop at 2000 mm of travel */
    float top;                   /* +0x24 kg: the part of the tabletop's own weight that bends it */
    float gap;                   /* +0x28 mm between a head and the body */
    float out;                   /* +0x2C mm, radius of the heads out of the table's way */
    float fit;                   /* +0x30 mm that a capsule may miss the common shift */
    float jump;                  /* +0x34 mm that a new alignment may differ from the old one */
    float load;                  /* +0x38 kg that the load may change between both scans */
    float speed;                 /* +0x3C mm/s of the table between them */
};
struct hybrid_in {
    uint32_t order;              /* a new number is a new scan ... */
    uint32_t capsules;           /* ... of the three capsules, for the alignment */
    float travel_wanted;         /* mm: the table in the SPECT */
    float half[2];               /* mm: half the width and height of the body, for the way of the heads */
    uint32_t chain, stop, reset;
    float load;                  /* kg */
    uint32_t ct_state, ct_fault, ct_refused, xray;
    uint32_t ct_table_order;     /* what the CT's controller wants of the table */
    float ct_table[3];           /* height, travel, speed */
    uint32_t table_state, table_fault;
    float travel, height;        /* as the table reports them */
    uint32_t clear;              /* contacts of both heads: they are out of the table's way */
    uint32_t spect_state, spect_scan;
    float angle;                 /* of the SPECT gantry */
    float radius[2];             /* of its heads */
    uint32_t ready, failed;      /* images made so far; the last one could not be made */
    float ct_point[CAPSULES][3], spect_point[CAPSULES][3];
};
struct hybrid_out {
    uint32_t ct_order, ct_stop;
    uint32_t spect_order, spect_go;                              /* spect_go: its stop chain is closed */
    uint32_t table_order;
    float table[3];              /* height, travel, speed */
    uint32_t halt;               /* line to the table */
    float radius[2];             /* where the heads should be */
    float align[3];
    uint32_t aligned;
    float lift;                  /* mm: how much higher the body lies in the SPECT than in the CT, with the sag of the tabletop */
    float misfit;                /* mm, of the last alignment */
    uint32_t state, fault, refused;
};
void hybrid_init(const struct hybrid_settings *s);
void hybrid_step(const struct hybrid_in *in, struct hybrid_out *out);
float hybrid_way(float angle, const float half[2]);              /* mm from the axis to the body or the table, in the direction of head A */
#endif
