#include "table.h"

#define DT 0.001f
#define PI 3.14159265f

/* The scissor: arm, height of its foot joint, foot at the lowest height (mm). See embeddyn/mechatronics/imaging/table.py. */
#define ARM 750.0f
#define FOOT 304.066232f
#define CLOSED 733.610701f
static const float LOW[AXES] = {462.0f, 0.0f}, HIGH[AXES] = {828.0f, 3880.0f};
static const float PER_COUNT[AXES] = {1.0f / 4096.0f, 15.7079633f / 4096.0f};      /* mm of nut and belt */
static const float KV[AXES] = {0.10f, 0.030f}, KI[AXES] = {1.0f, 0.30f}, TOP[AXES] = {6.0f, 3.0f};
#define KP 12.0f
#define LIFT_SPEED 25.0f

static const struct table_settings *set;
static struct axis {
    uint32_t state;
    uint16_t last;
    int32_t counts;
    float zero, drive, speed;            /* drive: the motor's place, mm of nut or belt */
    float from, goal, way, top, ramp, time;      /* of the move */
    float ref, old, trim, sum, torque, preload;
    float held;                          /* the load side when the brake closed */
    uint32_t timer, good, stall, retorque;
} axis[AXES];
static uint32_t ticks, order, was_reset, fault, refused, grace;

static float absf(float v) { return v < 0 ? -v : v; }
static float clampf(float v, float limit) { return v > limit ? limit : v < -limit ? -limit : v; }
static float rootf(float v) { return __builtin_sqrtf(v > 0 ? v : 0); }
static float cosine(float x)             /* 0 .. 2 pi, to 1e-5 */
{
    x = absf(x - PI);                    /* cos x = -cos(x - pi) */
    float sign = -1.0f;
    if (x > PI / 2) {
        x = PI - x;
        sign = 1.0f;
    }
    float s = x * x;
    return sign * (1.0f + s * (-0.5f + s * (4.1666667e-2f + s * (-1.3888889e-3f + s * 2.4801587e-5f))));
}
static float to_drive(int a, float place)
{
    float h = place - FOOT;
    return a == LIFT ? CLOSED - rootf(ARM * ARM - h * h) : place;
}
static float to_place(int a, float drive)
{
    float foot = CLOSED - drive;
    return a == LIFT ? FOOT + rootf(ARM * ARM - foot * foot) : drive;
}
static uint32_t on(uint32_t guard) { return set->guards & guard; }

void table_init(const struct table_settings *s)
{
    set = s;
    grace = 100;
    ticks = order = was_reset = fault = refused = 0;
    for (int a = 0; a < AXES; a++) {
        axis[a] = (struct axis){0};
    }
}

/* Way done at a time after the start. Speed rises and falls over `ramp` seconds, as a versine (smooth) or a straight line.
 * With ramp = 2 periods of the tabletop's sway a versine leaves it at rest, and nearly so when the frequency is a little off. */
static float way_at(const struct axis *x, float t)
{
    float whole = x->way / x->top + x->ramp;
    if (t >= whole) {
        return x->way;
    }
    if (t > whole / 2) {
        return x->way - way_at(x, whole - t);
    }
    if (t >= x->ramp) {
        return x->top * (t - x->ramp / 2);
    }
    float u = t / x->ramp;
    return x->top * x->ramp * (set->smooth ? u * u / 2 + (cosine(2 * PI * u) - 1) / (4 * PI * PI) : u * u / 2);
}

static void begin(int a, float place, float target, float speed)
{
    struct axis *x = &axis[a];
    float way = absf(target - place);
    x->from = place;
    x->goal = target;                    /* another order meanwhile does not change it */
    x->way = way;
    x->ramp = set->smooth || a == LIFT ? 2.0f / set->sway_hz : speed / set->ramp;
    if (way < speed * x->ramp) {         /* a short way: never at full speed */
        if (set->smooth || a == LIFT) {
            speed = way / x->ramp;
        } else {
            speed = rootf(way * set->ramp);
            x->ramp = speed / set->ramp;
        }
    }
    x->top = speed;
    x->time = 0;
    x->timer = 0;
    x->state = T_BRAKE_TEST;
}

static void fail(uint32_t why)
{
    fault |= why;
    for (int a = 0; a < AXES; a++) {
        axis[a].state = T_FAULT;
        axis[a].timer = 0;
    }
}

static void control(int a, float ref, float push)
{
    struct axis *x = &axis[a];
    float want = to_drive(a, ref + x->trim);
    float speed = (want - x->old) / DT, error = want - x->drive;
    x->old = want;
    float e = speed + KP * error - x->speed;
    x->sum = clampf(x->sum + KI[a] * e * DT, TOP[a]);
    x->torque = clampf(push + KV[a] * e + x->sum, TOP[a]);
}

/* The motor's torque that carries the load at this height. */
static float weight(int a, const struct table_in *in)
{
    if (a != LIFT) {
        return 0;
    }
    float foot = CLOSED - axis[a].drive;
    return (in->load + 150.0f) * 9.81f * foot / rootf(ARM * ARM - foot * foot) / 6283.185f;
}

static void run(int a, const struct table_in *in, struct table_out *out)
{
    struct axis *x = &axis[a];
    const float place = in->place[a], target = x->goal, push = weight(a, in);
    float direction = target >= x->from ? 1.0f : -1.0f;
    uint32_t open = 0, moving = 0;
    x->timer++;
    switch (x->state) {
    case T_START:
        x->held = place;
        x->state = T_HOLD;
        break;
    case T_HOLD:                                         /* brakes closed; retorque: a brake that does not hold gets help */
    case T_FAULT:
        x->torque = 0;
        if (x->state == T_FAULT && !x->retorque && x->timer < 100u) {
            x->held = place;                             /* it was moving, and the brakes are closing: from now on it must stay */
        }
        if (on(G_BRAKE) && absf(place - x->held) > (a == LIFT ? 0.5f : 1.0f) && in->safe && !x->retorque) {
            x->retorque = 1;
            x->trim = 0;
            x->sum = 0;
            x->old = x->drive;
            x->ref = to_place(a, x->drive);
            fail(G_BRAKE);
        }
        if (x->retorque && in->safe) {
            control(a, x->ref, push);
        }
        break;
    case T_BRAKE_TEST:                                   /* the screw's brake must hold alone: the motor's opens first, without torque */
        open = a == LIFT;
        x->torque = 0;
        if (on(G_SCREW_BRAKE) && a == LIFT && absf(place - x->held) > 0.5f) {
            fail(G_SCREW_BRAKE);
            open = 0;
        } else if (x->timer > (a == LIFT ? 150u : 1u)) {
            x->state = T_RELEASE;
            x->timer = 0;
            x->trim = x->sum = 0;
            x->old = x->drive;
            x->ref = to_place(a, x->drive);
            x->trim = 0;
        }
        break;
    case T_RELEASE:                                      /* torque first, then the brakes open */
        open = moving = 1;
        control(a, x->ref, push);
        if (x->timer > 100u) {
            x->from = x->ref;
            x->way = absf(target - x->from);
            x->state = T_MOVE;
        }
        break;
    case T_MOVE:
        open = moving = 1;
        x->time += DT;
        x->ref = x->from + direction * way_at(x, x->time);
        x->trim = clampf(x->trim + 4.0f * (x->ref - place) * DT, 4.0f);     /* the motor's place is not the table's: screw and frame give way */
        control(a, x->ref, push);
        if (x->time >= x->way / x->top + x->ramp) {
            x->state = T_SETTLE;
            x->timer = x->good = 0;
        }
        break;
    case T_SETTLE:
        open = moving = 1;
        x->trim = clampf(x->trim + 6.0f * (target - place) * DT, 4.0f);
        control(a, target, push);
        x->good = absf(target - place) < 0.08f ? x->good + 1 : 0;
        if (x->good > 150u) {
            x->state = T_BRAKE;
            x->timer = 0;
        } else if (on(G_SETTLE) && x->timer > 3000u) {
            fail(G_SETTLE);
        }
        break;
    case T_BRAKE:                                        /* the motor's brake closes, then the torque goes away */
        moving = 0;
        if (x->timer <= 80u) {
            control(a, target, push);
            x->held = place;
        } else {
            x->torque *= 0.9f;
            if (x->timer > 140u) {
                x->state = T_CHECK;
                x->timer = 0;
            }
        }
        break;
    case T_CHECK:                                        /* the motor's brake holds alone: the screw's closes 0.5 s after `moving` fell */
        x->torque = 0;
        if (on(G_BRAKE) && absf(place - x->held) > 0.5f) {
            x->retorque = 1;
            x->sum = 0;
            x->old = x->drive;
            x->ref = to_place(a, x->drive);
            x->trim = 0;
            fail(G_BRAKE);
        } else if (x->timer > 700u) {
            x->state = T_HOLD;
        }
        break;
    default:
        break;
    }
    if (x->state == T_MOVE || x->state == T_SETTLE) {
        float lag = absf(to_drive(a, x->ref + x->trim) - x->drive);
        if (on(G_FOLLOW) && x->state == T_MOVE && lag > (a == LIFT ? 1.0f : 6.0f)) {
            fail(G_FOLLOW);
        }
        x->stall = absf(x->torque) > 0.98f * TOP[a] ? x->stall + 1 : 0;
        if (on(G_STALL) && x->stall > 100u) {
            fail(G_STALL);
        }
    }
    if (on(G_SENSOR) && x->state >= T_RELEASE && x->state <= T_SETTLE && absf(to_place(a, x->drive) - place) > 3.0f) {
        fail(G_SENSOR);
    }
    if (x->state == T_FAULT && !x->retorque) {
        open = moving = 0;
        x->torque = 0;
    }
    out->torque[a] = x->torque;
    out->brake[a] = open;
    out->moving[a] = moving;
}

void table_step(const struct table_in *in, struct table_out *out)
{
    ticks += ticks != 0xFFFFFFFFu;       /* it may stay on for months */
    for (int a = 0; a < AXES; a++) {
        struct axis *x = &axis[a];
        int16_t moved = (int16_t)(uint16_t)(in->encoder[a] - x->last);
        x->last = in->encoder[a];
        if (ticks < 10u || (in->reset && !was_reset)) {  /* the motor's zero comes from the absolute scale */
            x->counts = 0;
            x->zero = to_drive(a, in->place[a]);
            x->held = in->place[a];
            moved = 0;
        }
        x->counts += moved;
        x->drive = x->zero + (float)x->counts * PER_COUNT[a];
        x->speed += 0.3f * ((float)moved * PER_COUNT[a] / DT - x->speed);
    }
    out->beat = (ticks / 5u) & 1u;
    if (ticks < 10u) {
        order = in->order;
        return;
    }
    if (in->reset && !was_reset) {
        fault = refused = 0;
        grace = 100;                                     /* ms for the safety node, which has the same button */
        order = in->order;                               /* it does not go on by itself */
        for (int a = 0; a < AXES; a++) {
            axis[a].state = T_HOLD;
            axis[a].retorque = axis[a].stall = 0;
        }
    }
    was_reset = in->reset;
    grace -= grace != 0;
    if (!fault && ((on(G_SAFETY) && !in->safe && !grace) || in->stop)) {
        fail(G_SAFETY);
    }
    if (in->order != order && (axis[LIFT].state != T_HOLD || axis[TRAVEL].state != T_HOLD)) {
        order = in->order;                               /* not kept for later: nobody would expect it then */
        refused = BUSY;
    } else if (in->order != order) {
        order = in->order;
        refused = 0;
        for (int a = 0; a < AXES; a++) {
            if (!(in->target[a] >= LOW[a] && in->target[a] <= HIGH[a])) {
                refused |= on(G_RANGE);
            }
        }
        if (in->load > set->load_max) {
            refused |= on(G_LOAD);
        }
        if (!in->clear) {
            refused |= on(G_GANTRY);
        }
        if (!refused) {
            for (int a = 0; a < AXES; a++) {
                if (absf(in->target[a] - in->place[a]) > 0.1f) {
                    float speed = in->speed < 1.0f ? 1.0f : in->speed > 200.0f ? 200.0f : in->speed;
                    begin(a, in->place[a], in->target[a], a == LIFT ? LIFT_SPEED : speed);
                }
            }
        }
    }
    out->state = out->drift = 0;
    for (int a = 0; a < AXES; a++) {
        run(a, in, out);
        out->place[a] = in->place[a];
        if (axis[a].state > out->state) {
            out->state = axis[a].state;
        }
        float drift = absf(in->place[a] - axis[a].held);
        if (axis[a].state != T_MOVE && axis[a].state != T_SETTLE && drift > out->drift) {
            out->drift = drift;
        }
    }
    if (fault) {
        out->state = T_FAULT;
    }
    out->fault = fault;
    out->refused = refused;
}
