#include "generator.h"

#define DT 0.001f
#define ANODE_SPEED 135.0f       /* turns/s from which on it may be loaded: 90 % */
#define STORE 5.3e6f             /* J of a hot anode, 7.5 MHU */
#define COOLING 25e3f            /* W that it gives away then */
#define WAITING 3.6f             /* A: warm, but no current */

static const struct generator_settings *set;
static uint32_t state, timer, fault, arcs, low, off_kv, off_ma, lit, unasked;
static float correction, heat;

/* the tube's table from the service: heating for a current at 120 kV */
static const float MA[] = {5, 10, 20, 50, 100, 200, 300, 400, 500}, HEAT[] = {4.081f, 4.231f, 4.391f, 4.618f, 4.802f, 5.0f, 5.122f, 5.211f, 5.283f};

static float heating_for(float ma)
{
    for (int n = 1; n < 9; n++) {
        if (ma <= MA[n]) {
            /* the current grows about like the 20th power, so a square root's curve lies closer than a line */
            const float part = (ma - MA[n - 1]) / (MA[n] - MA[n - 1]);
            return HEAT[n - 1] + (HEAT[n] - HEAT[n - 1]) * part * (1.0f + 0.3f * (1.0f - part));
        }
    }
    return HEAT[8];
}
static uint32_t guard(uint32_t bit) { return (set->guards & bit) != 0; }
static float size(float v) { return v < 0 ? -v : v; }

void generator_init(const struct generator_settings *s, float first)
{
    set = s;
    state = X_STANDBY;
    timer = fault = arcs = low = off_kv = off_ma = lit = unasked = 0;
    correction = 0;
    heat = first;
}

static void go(uint32_t next)
{
    state = next;
    timer = 0;
}

void generator_step(const struct generator_in *in, struct generator_out *out)
{
    uint32_t wrong = 0;
    timer++;
    heat += (in->kv * in->ma - COOLING * heat * 0.01f) * DT / STORE * 100.0f;

    /* voltage without being asked: this is watched in every state */
    unasked = !in->xray && in->kv > 0.3f * 80.0f ? unasked + 1u : 0u;
    wrong |= unasked > 20u ? H_UNASKED : 0u;

    if (in->xray) {
        lit++;
        const uint32_t down = in->kv < 0.75f * in->kv_wanted;
        if (lit > 2u) {
            if (down && !low) {                  /* the inverter restarts by itself after 1 ms; here arcs are only counted */
                arcs++;
            }
            low = down;
            off_kv = size(in->kv - in->kv_wanted) > set->kv_within * in->kv_wanted ? off_kv + 1u : 0u;
            off_ma = lit > 100u && !down && size(in->ma - in->ma_wanted) > set->ma_within * in->ma_wanted ? off_ma + 1u : 0u;
            if (!down) {
                correction += (in->ma_wanted - in->ma) / in->ma_wanted * 0.4f * DT;
                correction = correction > 0.2f ? 0.2f : correction < -0.2f ? -0.2f : correction;
            }
        }
        wrong |= off_kv > 5u ? H_KV : 0u;
        wrong |= off_ma > 50u ? H_MA : 0u;
        wrong |= arcs > set->arcs_max ? H_ARCS : 0u;
        wrong |= in->anode < ANODE_SPEED ? H_ANODE : 0u;
        wrong |= heat > set->heat_max ? H_HEAT : 0u;
        wrong |= (float)lit * DT > set->longest ? H_LONG : 0u;
    } else {
        lit = low = off_kv = off_ma = 0;
    }
    if (state == X_PREPARE && (in->kv_wanted < 80.0f || in->kv_wanted > 140.0f || in->ma_wanted < 10.0f || in->ma_wanted > 440.0f || in->kv_wanted * in->ma_wanted > 60000.0f)) {
        wrong |= H_RANGE;
    }
    wrong &= set->guards;
    if (wrong && state != X_FAULT) {
        fault |= wrong;
        go(X_FAULT);
    }

    switch (state) {
    case X_STANDBY:
        arcs = 0;
        correction = 0;
        if (in->prepare) {
            go(X_PREPARE);
        }
        break;
    case X_PREPARE:
        /* the filament needs a second to be even; the anode must turn; a hot anode must cool first */
        if (!in->prepare) {
            go(X_STANDBY);
        } else if (timer > 1500u && (in->anode >= ANODE_SPEED || !guard(H_ANODE)) && (heat < 0.8f * set->heat_max || !guard(H_HEAT))) {
            go(X_READY);
        }
        break;
    case X_READY:
    case X_EXPOSE:
        if (!in->prepare && !in->xray) {
            go(X_STANDBY);
        } else {
            state = in->xray ? X_EXPOSE : X_READY;
        }
        break;
    case X_FAULT:
        if (in->reset && !in->prepare && !in->xray && timer > 50u) {
            fault = 0;
            go(X_STANDBY);
        }
        break;
    }
    const uint32_t warm = state == X_PREPARE || state == X_READY || state == X_EXPOSE;
    out->kv = warm ? in->kv_wanted : 0.0f;
    out->heating = warm ? heating_for(in->ma_wanted) + correction : WAITING;
    out->anode = warm;
    out->ready = state == X_READY || state == X_EXPOSE;
    out->state = state;
    out->fault = fault;
    out->arcs = arcs;
    out->heat = heat;
}
