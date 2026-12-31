#include "scan.h"

#define DT 0.001f
#define INERTIA 570.0f           /* kg m2, for the feed-forward */
#define DRAG 13.6f               /* N m */
#define TWO_PI 6.2831853f
#define COLLIMATION 12.0f        /* mm: 16 rows of 0.75 mm */
#define VIEWS 984u
#define FAN 170u                 /* views that a half turn needs more, because the rays are a fan */

static const struct scan_settings *set;
static struct protocol now;
static float aim, sum, began, table_speed;
static uint32_t state, timer, fault, orders, refused, views, seen, reached, halt;

static float clamp(float v, float low, float high) { return v < low ? low : v > high ? high : v; }
static uint32_t guard(uint32_t bit) { return (set->guards & bit) != 0; }

void scan_init(const struct scan_settings *s)
{
    set = s;
    aim = sum = began = table_speed = 0;
    state = C_IDLE;
    timer = fault = orders = refused = views = seen = reached = halt = 0;
}

static void go(uint32_t next)
{
    state = next;
    timer = 0;
}

static void drive_table(struct scan_out *out, float to, float speed)
{
    out->table_travel = to;
    out->table_speed = speed;
    out->table_height = set->height;
    out->table_order++;
}

/* The rotor: a ramp that the drive can follow, its torque in advance, and a slow correction. */
static void rotor(const struct scan_in *in, struct scan_out *out)
{
    const float most = (0.9f * set->torque_max - DRAG) / INERTIA / TWO_PI;       /* turns/s in a second */
    const float before = aim;
    aim += clamp(now.turns - aim, -most * DT, most * DT);
    if (!in->chain) {                            /* the brake has it: begin again from where it is */
        aim = in->speed;
        sum = 0;
        out->torque = 0;
        return;
    }
    const float error = aim - in->speed;
    if (error > -0.05f && error < 0.05f) {
        sum = clamp(sum + error * 600.0f * DT, -60.0f, 60.0f);
    } else if (error > 0.15f || error < -0.15f) {
        aim = in->speed + clamp(error, -0.15f, 0.15f);           /* do not run away from it */
    }
    out->torque = clamp((aim - before) / DT * INERTIA * TWO_PI + (aim > 0.01f ? DRAG : 0.0f) + 2500.0f * error + sum, -set->torque_max, set->torque_max);
}

static uint32_t allowed(const struct protocol *p)
{
    const float end = p->from + p->length;
    const float power = p->kv * p->ma * 0.001f;                  /* kW */
    return p->kv >= 80.0f && p->kv <= 140.0f && p->ma >= 10.0f && p->ma <= 440.0f && power <= 60.0f && p->turns >= 0.25f && p->turns <= 2.0f && p->pitch >= 0.0f && p->pitch <= 1.5f &&
           p->length >= 0.0f && p->from >= set->lead && end + set->lead <= 3885.0f && p->pitch * COLLIMATION * p->turns <= 100.0f;
}

static void plan(void)
{
    const float feed = now.pitch * COLLIMATION;                  /* mm a turn */
    table_speed = feed * now.turns;
    if (feed > 0) {                              /* what is asked for, and half the detector at both ends */
        views = (uint32_t)((now.length + COLLIMATION) / feed * (float)VIEWS) + 1u;
        views = views < VIEWS ? VIEWS : views;
    } else {
        views = VIEWS + 2u;
    }
    if (views > 60000u) {
        views = 60000u;
    }
}

void scan_step(const struct scan_in *in, struct scan_out *out)
{
    const float scan_time = now.turns > 0 ? (float)views / (float)VIEWS / now.turns : 0;
    timer++;
    out->clear = in->reset;
    out->guards = set->fpga_guards;
    if (in->order != orders) {
        orders = in->order;
        if (state == C_IDLE && (!guard(G_PROTOCOL) || allowed(&in->wanted))) {
            now = in->wanted;
            refused = 0;
            plan();
            go(C_PREPARE);
        } else {
            refused = state == C_IDLE ? F_RANGE : BUSY;
        }
    }

    /* the table against its plan, from the first view on */
    out->off = 0;
    out->table_ok = in->table_fault == 0;
    if (state == C_READY || state == C_RUN_UP) {
        const uint32_t there = now.pitch > 0 ? in->travel >= now.from : 1u;
        reached = there;
        began = in->travel;
    }
    if (state == C_EXPOSE) {
        out->off = in->travel - (began + table_speed * (float)timer * DT);
        if (guard(G_TABLE) && (out->off > set->table_within || out->off < -set->table_within)) {
            out->table_ok = 0;
        }
    }

    uint32_t wrong = 0;
    if (state != C_IDLE && state != C_FAULT) {
        wrong |= in->table_fault ? F_TABLE : 0u;
        wrong |= in->generator_fault ? F_GENERATOR : 0u;
        wrong |= in->trip ? F_FPGA : 0u;
        wrong |= in->stop || !in->chain ? F_STOPPED : 0u;
        wrong |= guard(G_SPEED) && state >= C_READY && state <= C_EXPOSE && (in->speed > now.turns * 1.02f || in->speed < now.turns * 0.98f) ? F_ROTOR : 0u;
        wrong |= guard(G_TIME) && state == C_EXPOSE && (float)timer * DT > scan_time * 1.05f + 0.01f ? F_LATE : 0u;
    }
    if (wrong) {
        fault |= wrong;
        halt = state == C_RUN_UP || state == C_EXPOSE;           /* do not leave the table running */
        go(C_FAULT);
    }

    switch (state) {
    case C_IDLE:
        break;
    case C_PREPARE:                              /* everything at once: rotor, anode and filament, table to the run-up */
        if (timer == 1u) {
            drive_table(out, now.pitch > 0 ? now.from - set->lead : now.from, 150.0f);
        }
        if (timer > 100u) {                      /* the table has heard it */
            go(C_APPROACH);
        }
        break;
    case C_APPROACH: {
        const float missing = in->travel - (now.pitch > 0 ? now.from - set->lead : now.from);
        if (in->table_state == 1u && missing < 1.0f && missing > -1.0f && in->homed && in->locked && in->speed_ok && in->generator) {
            if (++seen > 200u) {                 /* all of it, for a fifth of a second */
                go(C_READY);
            }
        } else {
            seen = 0;
        }
        if (timer > 60000u) {
            fault |= in->table_state != 1u ? F_TABLE : in->generator ? F_ROTOR : F_GENERATOR;
            go(C_FAULT);
        }
        break;
    }
    case C_READY:
        if (now.pitch > 0) {                     /* past the end, so that the table is even for the whole scan */
            drive_table(out, now.from + (float)views / (float)VIEWS * now.pitch * COLLIMATION + set->lead, table_speed);
        }
        go(C_RUN_UP);
        break;
    case C_RUN_UP:
        if (reached) {
            go(C_EXPOSE);
        } else if (timer > 20000u) {
            fault |= F_TABLE;
            go(C_FAULT);
        }
        break;
    case C_EXPOSE:
        if (in->done) {
            go(C_RUN_DOWN);
        } else if (timer > 20u && !in->xray) {   /* asked for, but nothing came */
            fault |= F_NO_XRAY;
            go(C_FAULT);
        }
        break;
    case C_RUN_DOWN:
        if (timer > 100u && in->table_state == 1u && !in->done) {
            go(C_IDLE);
        }
        break;
    case C_FAULT:
        if (in->reset && in->chain && !in->stop && !in->trip && !in->generator_fault && !in->table_fault && timer > 50u) {
            fault = 0;
            go(C_IDLE);
        }
        break;
    }

    out->halt = halt && state == C_FAULT && timer < 20u;         /* a pulse: the table's own fault keeps it still until the reset */
    out->arm = state >= C_READY && state <= C_EXPOSE;
    out->start = state == C_EXPOSE;
    out->prepare = state >= C_PREPARE && state <= C_EXPOSE;
    out->speed_set = now.turns;
    out->views = views;
    out->longest = scan_time * 1.1f;
    out->kv = now.kv;
    out->ma = now.ma;
    rotor(in, out);
    out->state = state;
    out->fault = fault;
    out->refused = refused;
}
