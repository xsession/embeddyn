/*
 * The logic of the patient table's controller, without any register: main.c feeds it, and bench.py runs the same file on a
 * computer. Millimetres, seconds, N m, kg. Called once a millisecond.
 */
#ifndef TABLE_H
#define TABLE_H
#include <stdint.h>

enum { LIFT, TRAVEL, AXES };
enum { T_START, T_HOLD, T_BRAKE_TEST, T_RELEASE, T_MOVE, T_SETTLE, T_BRAKE, T_CHECK, T_FAULT };       /* state of an axis; the table's is the highest */
enum { G_FOLLOW = 1, G_SENSOR = 2, G_BRAKE = 4, G_SCREW_BRAKE = 8, G_LOAD = 16, G_RANGE = 32, G_STALL = 64, G_SAFETY = 128, G_SETTLE = 256, G_GANTRY = 512 };
#define BUSY 1024u               /* refused, because it is not at rest */

struct table_settings {          /* the service settings, at 0x20000000 in the chip */
    uint32_t magic;              /* +0x00 0x4C424154 "TABL" */
    uint32_t guards;             /* +0x04 which guards work: bits G_... */
    uint32_t smooth;             /* +0x08 1: accelerate without waking the tabletop's sway; 0: plain ramps */
    float sway_hz;               /* +0x0C of the tabletop */
    float ramp;                  /* +0x10 mm/s2, the plain ramps of the travel */
    float load_max;              /* +0x14 kg */
};
struct table_in {
    uint16_t encoder[AXES];      /* the motors' counters */
    float place[AXES];           /* the scales on the load side: height and travel */
    float load;                  /* load cell, kg */
    uint32_t safe;               /* the safety node lets the drives run */
    uint32_t clear;              /* the gantry's heads are out of the table's way */
    uint32_t stop, reset;        /* buttons */
    uint32_t order;              /* a new number is a new order to go to: */
    float target[AXES];
    float speed;                 /* of the travel, mm/s */
};
struct table_out {
    float torque[AXES];
    uint32_t brake[AXES];        /* 1 opens it */
    uint32_t moving[AXES];       /* lines to the safety node: this axis is about to move */
    uint32_t beat;
    uint32_t state, fault, refused;
    float place[AXES];           /* what it reports: the load side */
    float drift;                 /* mm since the brakes closed, the larger of both */
};
void table_init(const struct table_settings *s);
void table_step(const struct table_in *in, struct table_out *out);
#endif
