#include "hybrid.h"

#define DT 0.001f
#define PI 3.14159265f
#define TABLE_HALF 215.0f        /* mm: half the width of the tabletop, and its lower and upper side below the axis */
#define TABLE_LOW (-150.0f)
#define TABLE_HIGH (-114.0f)
#define NEAREST 110.0f           /* mm, the heads go no nearer */
#define AHEAD 0.08f              /* rad: the heads keep clear of what comes next, because they need time to give way */
#define REST 1u                  /* states of the table's and of the gantry's controllers */
#define SPECT_DONE 6u
#define SPECT_FAULT 7u

static const struct hybrid_settings *set;
static float align[3], misfit, place_sum, place_ct, load_ct, travel_at, height_at;
static uint32_t aligned, state, timer, fault, orders, refused, capsules, ct_orders, seen, begun, scans, images, places, sent;

static float size(float v) { return v < 0 ? -v : v; }
static uint32_t guard(uint32_t bit) { return (set->guards & bit) != 0; }

static float root(float v)       /* Newton, from above; for the few numbers here it is exact after ten steps */
{
    float r = v > 1.0f ? v : 1.0f;
    if (v <= 0) {
        return 0;
    }
    for (int n = 0; n < 20; n++) {
        r = 0.5f * (r + v / r);
    }
    return r;
}
static float sine(float x)
{
    while (x > PI) {
        x -= 2.0f * PI;
    }
    while (x < -PI) {
        x += 2.0f * PI;
    }
    if (x > PI / 2) {
        x = PI - x;
    } else if (x < -PI / 2) {
        x = -PI - x;
    }
    const float s = x * x;
    return x * (1.0f + s * (-1.6666667e-1f + s * (8.3333333e-3f + s * (-1.9841270e-4f + s * 2.7557319e-6f))));
}

float hybrid_way(float angle, const float half[2])
{
    const float y = -sine(angle), z = sine(angle + PI / 2);
    const float body = root(half[0] * half[0] * y * y + half[1] * half[1] * z * z);
    const float table = TABLE_HALF * size(y) + (z > 0 ? TABLE_HIGH : TABLE_LOW) * z;
    return body > table ? body : table;
}

static float widest(float angle, const float half[2])
{
    float most = 0;
    for (int k = -1; k <= 1; k++) {
        const float way = hybrid_way(angle + (float)k * AHEAD, half);
        most = way > most ? way : most;
    }
    return most;
}

/* Where the body lies, in height: the carriage, less what the end of the tabletop hangs under this load. */
static float lies(const struct hybrid_in *in)
{
    const float reach = in->travel > 0 ? in->travel / 2000.0f : 0;
    return in->height - set->sag * (in->load + set->top) * reach * reach * reach;
}

void hybrid_init(const struct hybrid_settings *s)
{
    set = s;
    for (int k = 0; k < 3; k++) {
        align[k] = s->align[k];
    }
    aligned = s->aligned;
    misfit = place_sum = place_ct = load_ct = travel_at = height_at = 0;
    state = H_IDLE;
    timer = fault = orders = refused = capsules = ct_orders = seen = begun = scans = images = places = sent = 0;
}

static void go(uint32_t next)
{
    state = next;
    timer = 0;
}

/* The three capsules must all say the same shift: one that has slid, or two that were mixed up, do not. */
static uint32_t measure(const struct hybrid_in *in, float lift)
{
    const float way[3] = {in->travel - set->zero, 0, lift};
    float new[3], jump = 0;
    misfit = 0;
    for (int k = 0; k < 3; k++) {
        new[k] = 0;
        for (int n = 0; n < CAPSULES; n++) {
            new[k] += (in->spect_point[n][k] - in->ct_point[n][k] - way[k]) / (float)CAPSULES;
        }
        for (int n = 0; n < CAPSULES; n++) {
            const float off = size(in->spect_point[n][k] - in->ct_point[n][k] - way[k] - new[k]);
            misfit = off > misfit ? off : misfit;
        }
        jump = size(new[k] - align[k]) > jump ? size(new[k] - align[k]) : jump;
    }
    if (guard(G_FIT) && misfit > set->fit) {
        return F_FIT;
    }
    if (guard(G_JUMP) && aligned && jump > set->jump) {
        return F_JUMP;
    }
    for (int k = 0; k < 3; k++) {
        align[k] = new[k];
    }
    aligned = 1;
    return 0;
}

void hybrid_step(const struct hybrid_in *in, struct hybrid_out *out)
{
    static const float LIMIT[] = {0, 180, 10, 60, 10, 180, 10, 5, 0};                   /* s that a state may take */
    uint32_t wrong = 0;
    timer++;
    out->ct_stop = out->halt = 0;
    if (in->order != orders) {
        orders = in->order;
        if (state != H_IDLE) {
            refused = BUSY;
        } else if (guard(G_ALIGN) && !in->capsules && !aligned) {
            refused = F_ALIGN;
        } else {
            refused = 0;
            capsules = in->capsules;
            place_sum = 0;
            places = begun = 0;
            sent = in->ct_table_order;
            go(H_CT);
        }
    }

    const float way[2] = {widest(in->angle, in->half), widest(in->angle + PI, in->half)};
    const uint32_t near = state == H_IN || state == H_SPECT;
    for (int h = 0; h < 2; h++) {
        const float to = way[h] + set->gap > NEAREST ? way[h] + set->gap : NEAREST;
        out->radius[h] = near && to < set->out ? to : set->out;
        if (guard(G_HEADS) && near && in->radius[h] < hybrid_way(in->angle + (h ? PI : 0.0f), in->half) + 0.5f * set->gap) {
            wrong |= F_HEADS;
        }
    }

    if (state != H_IDLE && state != H_FAULT) {
        wrong |= in->stop || !in->chain ? F_STOPPED : 0u;
        wrong |= in->table_fault ? F_TABLE : 0u;
        wrong |= in->spect_state == SPECT_FAULT && state == H_SPECT && begun ? F_SPECT : 0u;
        wrong |= guard(G_TIME) && (float)timer * DT > LIMIT[state] ? F_LATE : 0u;
        if (state > H_CT && state < H_BACK && guard(G_LOAD) && size(in->load - load_ct) > set->load) {
            wrong |= F_LOAD;
        }
    }
    const float lift = lies(in) - place_ct;

    switch (state) {
    case H_CT:                                   /* its controller has the table; the heads are out */
        if (timer == 1u) {
            out->ct_order = ++ct_orders;
        }
        if (in->ct_table_order != sent) {
            sent = in->ct_table_order;
            for (int k = 0; k < 3; k++) {
                out->table[k] = in->ct_table[k];
            }
            out->table_order++;
        }
        if (in->ct_state != 0) {
            begun = 1;
        }
        if (in->xray) {
            place_sum += lies(in);
            places++;
        }
        if (in->ct_fault || (!begun && in->ct_refused && timer > 50u)) {
            wrong |= F_CT;
        } else if (begun && in->ct_state == 0 && places) {
            place_ct = place_sum / (float)places;
            load_ct = in->load;
            go(H_OUT);
        }
        break;
    case H_OUT:
        if (in->clear && in->table_state == REST) {
            out->table[0] = in->ct_table[0];
            out->table[1] = in->travel_wanted;
            out->table[2] = set->speed;
            out->table_order++;
            seen = 0;
            go(H_TRAVEL);
        }
        break;
    case H_TRAVEL:                               /* at rest and in its place for a quarter of a second */
        if (timer > 100u && in->table_state == REST && (!guard(G_PLACE) || size(in->travel - in->travel_wanted) < set->within)) {
            if (++seen > 250u) {
                go(H_IN);
            }
        } else {
            seen = 0;
        }
        break;
    case H_IN:
        if (size(in->radius[0] - out->radius[0]) < 2.0f && size(in->radius[1] - out->radius[1]) < 2.0f && in->spect_state >= SPECT_DONE) {
            scans = in->spect_scan;
            images = in->ready;
            travel_at = in->travel;
            height_at = in->height;
            begun = 0;
            out->spect_order++;
            go(H_SPECT);
        }
        break;
    case H_SPECT:
        if (guard(G_PLACE) && (size(in->travel - travel_at) > set->within || size(in->height - height_at) > set->within)) {
            wrong |= F_TABLE;
        }
        out->lift = lift;
        if (in->spect_state != SPECT_DONE && in->spect_state != SPECT_FAULT) {
            begun = 1;                           /* it has heard the order */
        }
        if (in->spect_scan != scans && in->spect_state == SPECT_DONE) {
            go(H_BACK);
        } else if (guard(G_TIME) && !begun && timer > 1000u) {
            wrong |= F_SPECT;
        }
        break;
    case H_BACK:
        if (in->clear) {
            go(H_IMAGES);
        }
        break;
    case H_IMAGES:
        if (in->ready != images) {
            wrong |= in->failed ? F_IMAGES : 0u;
            wrong |= !in->failed && capsules ? measure(in, out->lift) : 0u;
            if (!wrong) {
                go(H_IDLE);
            }
        }
        break;
    case H_FAULT:
        out->ct_stop = (fault & ~(uint32_t)(F_FIT | F_JUMP)) && timer < 20u;
        if (in->reset && in->chain && !in->stop && !in->table_fault && !in->ct_fault && timer > 50u) {
            fault = 0;
            go(H_IDLE);
        }
        break;
    default:
        break;
    }
    if (wrong) {
        fault |= wrong;
        out->halt = state == H_TRAVEL;
        go(H_FAULT);
    }
    out->spect_go = in->chain && state != H_FAULT;               /* in a fault the gantry stops and the heads go out */
    for (int k = 0; k < 3; k++) {
        out->align[k] = align[k];
    }
    if (state == H_FAULT) {
        out->radius[0] = out->radius[1] = set->out;
    }
    out->aligned = aligned;
    out->misfit = misfit;
    out->state = state;
    out->fault = fault;
    out->refused = refused;
}
