/*
 * The logic of the coordinator of a CT, a PET and a SPECT, without any register: main.c feeds it, and bench.py runs the same file on a
 * computer. One patient, one table, three scanners in a row: it lets the CT scan, hands the table to the PET, takes it on to the SPECT,
 * leads both heads round the body, and says where the body lay in each. Then it asks for the images of all three. It keeps an alignment
 * table for the PET and one for the SPECT, and makes both from one scan of three capsules.
 * Millimetres, kilograms, seconds, radians. Called once a millisecond.
 */
#ifndef MACHINE_H
#define MACHINE_H
#include <stdint.h>

enum { M_IDLE, M_CT, M_OUT, M_PET, M_TRAVEL, M_IN, M_SPECT, M_BACK, M_IMAGES, M_FAULT };
enum { F_CT = 1, F_TABLE = 2, F_PET = 4, F_SPECT = 8, F_HEADS = 16, F_STOPPED = 32, F_LATE = 64, F_IMAGES = 128, F_FIT = 256, F_JUMP = 512, F_LOAD = 1024, F_ALIGN = 2048 };
#define BUSY 4096u               /* refused, because a scan is running */
enum { G_PLACE = 1, G_LOAD = 2, G_ALIGN = 4, G_FIT = 8, G_JUMP = 16, G_HEADS = 32, G_TIME = 64 };         /* checks that can be switched off to see what they are for */
#define CAPSULES 3
enum { PET, SPECT, PLANES };      /* the planes after the CT; bit 0 and bit 1 of `planes` and `aligned` */

struct machine_settings {         /* the service settings, at 0x20000000 in the chip */
    uint32_t magic;              /* +0x00 0x4843414D "MACH" */
    uint32_t guards;             /* +0x04 bits G_... */
    float align[PLANES][3];      /* +0x08 mm: what to add to a place in the CT to get it in this plane, beside the way of the table */
    uint32_t aligned;            /* +0x20 bit of a plane: its alignment was measured */
    float within;                /* +0x24 mm that the table may be off its place during a scan */
    float sag;                   /* +0x28 mm for each kg on the end of the tabletop at 2000 mm of travel */
    float top;                   /* +0x2C kg: the part of the tabletop's own weight that bends it */
    float gap;                   /* +0x30 mm between a head and the body */
    float out;                   /* +0x34 mm, radius of the heads out of the table's way */
    float fit;                   /* +0x38 mm that a capsule may miss the common shift */
    float jump;                  /* +0x3C mm that a new alignment may differ from the old one */
    float load;                  /* +0x40 kg that the load may change after the CT */
    float speed;                 /* +0x44 mm/s of the table between the planes */
};
struct machine_in {
    uint32_t order;              /* a new number is a new scan ... */
    uint32_t capsules;           /* ... of the three capsules, for the alignment */
    uint32_t planes;             /* bit 0: with the PET, bit 1: with the SPECT; the CT always */
    float travel_wanted;         /* mm: the table in the SPECT */
    float half[2];               /* mm: half the width and height of the body, for the way of the heads */
    uint32_t chain, stop, reset;
    float load;                  /* kg */
    uint32_t ct_state, ct_fault, ct_refused, xray;
    uint32_t ct_table_order;     /* what the CT's controller wants of the table */
    float ct_table[3];           /* height, travel, speed */
    uint32_t pet_state, pet_refused;
    uint32_t pet_table_order;    /* what the PET's controller wants of the table */
    float pet_table[3];
    uint32_t table_state, table_fault;
    float travel, height;        /* as the table reports them */
    uint32_t clear;              /* contacts of both heads: they are out of the table's way */
    uint32_t spect_state, spect_scan;
    float angle;                 /* of the SPECT gantry */
    float radius[2];             /* of its heads */
    uint32_t ready, failed;      /* images made so far; the last one could not be made */
    float ct_point[CAPSULES][3], point[PLANES][CAPSULES][3];     /* mm, all in the CT's frame by what the controllers say, without the alignment */
};
struct machine_out {
    uint32_t ct_order, ct_stop;
    uint32_t pet_order, pet_stop;
    uint32_t spect_order, spect_go;                              /* spect_go: its stop chain is closed */
    uint32_t table_order;
    float table[3];              /* height, travel, speed */
    uint32_t halt;               /* line to the table */
    float radius[2];             /* where the heads should be */
    float align[PLANES][3];
    uint32_t aligned;
    float place_ct;              /* mm: how high the body lay in the CT; the PET's controller compares with it */
    float lift;                  /* mm: how much higher the body lies in the SPECT than in the CT, with the sag of the tabletop */
    float misfit;                /* mm, of the last alignment */
    uint32_t images;             /* a new number: all planes are done, make the images */
    uint32_t state, fault, refused;
};
void machine_init(const struct machine_settings *s);
void machine_step(const struct machine_in *in, struct machine_out *out);
float machine_way(float angle, const float half[2]);              /* mm from the axis to the body or the table, in the direction of head A */
#endif
