#include "safety.h"

#define ARM 750.0f
#define FOOT 304.066232f
#define CLOSED 733.610701f
#define WINDOW 32u                       /* ms over which it measures speed */

static const struct safety_settings *set;
static uint32_t ticks, turn, trip, tripped, quiet, was_beat, was_reset, was_end[4], still[2];
static uint16_t last[2];
static int32_t counts[2];
static float zero[2], held[2], past[2][WINDOW];

static float absf(float v) { return v < 0 ? -v : v; }
static float rootf(float v) { return __builtin_sqrtf(v > 0 ? v : 0); }

void safety_init(const struct safety_settings *s)
{
    set = s;
    ticks = turn = trip = tripped = quiet = was_beat = was_reset = 0;
    for (int a = 0; a < 2; a++) {
        last[a] = 0;
        counts[a] = 0;
        still[a] = 0;
    }
    for (int k = 0; k < 4; k++) {
        was_end[k] = 1;                  /* it may be switched on at an end */
    }
}

static float motor_place(int a)
{
    float way = (float)counts[a] * (a ? 15.7079633f : 1.0f) / 4096.0f;
    if (a) {
        return zero[a] + way;
    }
    float h = zero[a] - FOOT, foot = rootf(ARM * ARM - h * h) - way;
    return FOOT + rootf(ARM * ARM - foot * foot);
}

void safety_step(const struct safety_in *in, struct safety_out *out)
{
    const uint32_t first = ticks < 50u, reset = in->reset && !was_reset;
    uint32_t now = 0;
    turn = (turn + 1u) % WINDOW;
    was_reset = in->reset;
    ticks += ticks != 0xFFFFFFFFu;       /* it may stay on for months */
    for (int a = 0; a < 2; a++) {
        const float place = a ? (in->volts[a] - 0.3f) / 2.7f * 3885.0f : 460.0f + (in->volts[a] - 0.3f) / 2.7f * 370.0f;
        out->place[a] = place;
        counts[a] += (int16_t)(uint16_t)(in->encoder[a] - last[a]);
        last[a] = in->encoder[a];
        if (first || reset) {
            counts[a] = 0;
            zero[a] = held[a] = place;
            for (uint32_t k = 0; k < WINDOW; k++) {
                past[a][k] = place;
            }
        }
        if (in->volts[a] < 0.15f || in->volts[a] > 3.15f) {
            now |= S_SENSOR;
        }
        const float before = past[a][turn];
        past[a][turn] = place;
        if (absf(place - before) > set->speed_max[a] * (float)WINDOW * 0.001f + (a ? 2.0f : 0.25f)) {
            now |= S_SPEED;
        }
        if (absf(motor_place(a) - place) > set->differ_max[a]) {
            now |= S_DISAGREE;
        }
        still[a] = in->moving[a] ? 0 : still[a] + 1;
        if (still[a] == 0 || (trip && tripped < 300u)) {         /* after a trip it may run out, then it must stand */
            held[a] = place;
        } else if (absf(place - held[a]) > set->drift_max[a]) {
            now |= S_DRIFT;
        }
        if (in->moving[a] && !in->clear) {
            now |= S_GANTRY;
        }
    }
    if (!in->chain) {
        now |= S_STOP;
    }
    if (in->pad) {
        now |= S_PAD;
    }
    for (int k = 0; k < 4; k++) {        /* only on arrival, so that a reset lets the table leave again */
        if (in->end[k] && !was_end[k]) {
            now |= S_END;
        }
        was_end[k] = in->end[k];
    }
    quiet = in->beat == was_beat ? quiet + 1 : 0;
    was_beat = in->beat;
    if (quiet > 50u) {
        now |= S_BEAT;
    }
    now &= set->guards;
    if (first) {
        now &= S_STOP | S_PAD | S_SENSOR;
    }
    tripped = trip ? tripped + (tripped < 300u) : 0;
    if (reset) {
        trip = 0;                        /* what is still wrong trips again at once */
    }
    trip |= now;
    out->trip = trip;
    out->enable = !trip && !first;
    out->screw_brake = out->enable && (in->moving[0] || (still[0] < 500u && ticks > 600u));
    out->xray = out->enable;
}
