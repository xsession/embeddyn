/*
 * The logic of the safety node: a second controller with sensors of its own. It does not know where the table should go. It
 * only knows what must never happen, and takes the drives' power and the brakes' current away. A trip stays until a reset.
 * No registers here: main.c feeds it, and bench.py runs the same file on a computer. Called once a millisecond.
 */
#ifndef SAFETY_H
#define SAFETY_H
#include <stdint.h>

enum { S_STOP = 1, S_PAD = 2, S_SPEED = 4, S_DRIFT = 8, S_DISAGREE = 16, S_END = 32, S_BEAT = 64, S_SENSOR = 128, S_GANTRY = 256 };

struct safety_settings {         /* at 0x20000000 in the chip */
    uint32_t magic;              /* +0x00 0x45464153 "SAFE" */
    uint32_t guards;             /* +0x04 which guards work: bits S_... */
    float speed_max[2];          /* +0x08 mm/s: height, travel */
    float drift_max[2];          /* +0x10 mm at rest */
    float differ_max[2];         /* +0x18 mm between motor and load */
};
struct safety_in {
    float volts[2];              /* its own potentiometers: height, travel */
    uint16_t encoder[2];
    uint32_t chain;              /* emergency stop chain: 1 = closed */
    uint32_t pad;                /* the pad at the tabletop's front is pressed */
    uint32_t end[4];             /* end switches: low, high, in, out */
    uint32_t beat;               /* the table controller lives */
    uint32_t moving[2];          /* it is about to move an axis */
    uint32_t clear;              /* the gantry's heads are out of the way */
    uint32_t reset;
};
struct safety_out {
    uint32_t enable;             /* power for the drives, and current for all brakes */
    uint32_t screw_brake;        /* 1 opens the second brake of the lift */
    uint32_t xray;               /* X-rays may be switched on */
    uint32_t trip;               /* bits S_... */
    float place[2];
};
void safety_init(const struct safety_settings *s);
void safety_step(const struct safety_in *in, struct safety_out *out);
#endif
