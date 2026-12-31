/*
 * The logic of the X-ray generator's controller, without any register. It warms the filament, starts the anode, sets voltage and current,
 * and watches both. The line that lets X-rays through comes from the FPGA and goes to the inverter without passing here; this
 * program only sees a copy of it. Kilovolts, milliamperes, amperes of heating, seconds. Called once a millisecond.
 */
#ifndef GENERATOR_H
#define GENERATOR_H
#include <stdint.h>

enum { X_STANDBY, X_PREPARE, X_READY, X_EXPOSE, X_FAULT };
enum { H_KV = 1, H_MA = 2, H_ARCS = 4, H_ANODE = 8, H_HEAT = 16, H_UNASKED = 32, H_RANGE = 64, H_LONG = 128 };

struct generator_settings {      /* at 0x20000000 in the chip */
    uint32_t magic;              /* +0x00 0x20564820 " HV " */
    uint32_t guards;             /* +0x04 which guards work: bits H_... */
    float kv_within;             /* +0x08 part of the voltage */
    float ma_within;             /* +0x0C part of the current */
    uint32_t arcs_max;           /* +0x10 in one scan */
    float heat_max;              /* +0x14 % of the anode's heat */
    float longest;               /* +0x18 s of one exposure, whatever is asked for */
};
struct generator_in {
    uint32_t prepare;            /* line from the scan controller */
    uint32_t xray;               /* copy of the enable line */
    float kv_wanted, ma_wanted;
    float kv, ma;                /* the meters */
    float anode;                 /* turns/s */
    uint32_t reset;
};
struct generator_out {
    float kv;                    /* set-point of the inverter */
    float heating;               /* A of the filament */
    uint32_t anode;              /* turn it */
    uint32_t ready;              /* line to the FPGA and to the scan controller */
    uint32_t state, fault, arcs;
    float heat;                  /* % as this program reckons it */
};
void generator_init(const struct generator_settings *s, float heat);
void generator_step(const struct generator_in *in, struct generator_out *out);
#endif
