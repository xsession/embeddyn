/*
 * The logic of the CT's scan controller, without any register: main.c feeds it, and bench.py runs the same file on a computer.
 * It turns the rotor, sends the table, prepares the generator, and asks the FPGA for X-rays. Whether there are any is decided by the FPGA
 * and by the lines of the enable chain, not here. Millimetres, seconds, N m, turns a second. Called once a millisecond.
 */
#ifndef SCAN_H
#define SCAN_H
#include <stdint.h>

enum { C_IDLE, C_PREPARE, C_APPROACH, C_READY, C_RUN_UP, C_EXPOSE, C_RUN_DOWN, C_FAULT };
enum { F_ROTOR = 1, F_TABLE = 2, F_GENERATOR = 4, F_FPGA = 8, F_STOPPED = 16, F_NO_XRAY = 32, F_RANGE = 64, F_LATE = 128 };
#define BUSY 256u                /* refused, because a scan is running */
enum { G_TABLE = 1, G_SPEED = 2, G_PROTOCOL = 4, G_TIME = 8 };          /* checks of this program that can be switched off to see what they are for */

struct scan_settings {           /* the service settings, at 0x20000000 in the chip */
    uint32_t magic;              /* +0x00 0x4E414353 "SCAN" */
    uint32_t guards;             /* +0x04 bits G_... */
    uint32_t fpga_guards;        /* +0x08 written to the FPGA's register; 0x3FF: all */
    float torque_max;            /* +0x0C N m of the rotor's drive */
    float table_within;          /* +0x10 mm that the table may be off its plan */
    float lead;                  /* +0x14 mm of run-up before the first view */
    float height;                /* +0x18 mm of the table in a scan */
};
struct protocol {
    float kv, ma;
    float turns;                 /* a second */
    float pitch;                 /* feed in a turn / 12 mm; 0: the table stands still */
    float from, length;          /* mm of the table's travel */
};
struct scan_in {
    float speed;                 /* of the rotor, from the encoder */
    uint32_t homed, locked, speed_ok, xray, done, trip;      /* from the FPGA */
    uint32_t taken;
    uint32_t chain;              /* the emergency chain is closed and the table's safety node agrees */
    uint32_t generator;          /* the generator is ready */
    uint32_t generator_fault;
    float travel;                /* what the table reports */
    uint32_t table_state, table_fault;
    uint32_t stop, reset;
    uint32_t order;              /* a new number is a new scan of: */
    struct protocol wanted;
};
struct scan_out {
    float torque;                /* of the rotor's drive */
    float speed_set;             /* registers of the FPGA ... */
    uint32_t arm, start, clear, table_ok, views, guards;
    float longest;               /* s; ... up to here */
    uint32_t prepare;            /* line to the generator: warm up, turn the anode */
    float kv, ma;
    uint32_t table_order;        /* a new number is a new order */
    float table_height, table_travel, table_speed;
    uint32_t state, fault, refused;
    float off;                   /* mm: table against its plan */
    uint32_t halt;               /* line to the table: stop where you are */
};
void scan_init(const struct scan_settings *s);
void scan_step(const struct scan_in *in, struct scan_out *out);
#endif
