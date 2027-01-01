#include "pet.h"

#define DT 0.001f
#define REST 1u                  /* state of the table's controller */
#define ALL ((1u << MODULES) - 1u)

static const struct pet_settings *set;
static uint32_t state, timer, fault, refused, orders, bed, seen, images, open_ms, use, asked, waited, told, sent_images, clears;
static uint32_t before[MODULES], rate[MODULES], when[MODULES], looked, clocked;       /* singles at the last look, those between two looks, ms of counting then */
static float lead[MODULES];
static float at_travel, at_height;

static float size(float v) { return v < 0 ? -v : v; }
static uint32_t guard(uint32_t bit) { return (set->guards & bit) != 0; }

/* Where the body lies, in height: the carriage, less what the end of the tabletop hangs under this load. */
static float lies(const struct pet_in *in)
{
    const float reach = in->travel > 0 ? in->travel / 2000.0f : 0;
    return in->lift - set->sag * (in->load + set->top) * reach * reach * reach;
}

static void go(uint32_t next)
{
    state = next;
    timer = 0;
}

void pet_init(const struct pet_settings *s)
{
    set = s;
    state = P_IDLE;
    timer = fault = refused = orders = bed = seen = images = open_ms = waited = told = sent_images = looked = clocked = clears = 0;
    use = ALL;
    asked = 1;
    at_travel = at_height = 0;
    for (uint32_t n = 0; n < MODULES; n++) {
        before[n] = rate[n] = when[n] = 0;
        lead[n] = 0;
    }
}

static void begin_look(void)     /* the processor's counters are at 0 again */
{
    looked = clocked = 0;
    for (uint32_t n = 0; n < MODULES; n++) {
        before[n] = rate[n] = when[n] = 0;
    }
}

/* All modules have been looked at: a dead or a broken one is left out, and the image is made without it. */
static uint32_t judge(void)
{
    float sum = 0;
    uint32_t count = 0, missing = 0;
    for (uint32_t n = 0; n < MODULES; n++) {
        if (use >> n & 1u) {
            sum += (float)rate[n];
            count++;
        }
    }
    for (uint32_t n = 0; n < MODULES && count; n++) {
        const float usual = sum / (float)count;
        if ((use >> n & 1u) && ((float)rate[n] < set->quiet * usual || (float)rate[n] > set->loud * usual)) {
            use &= ~(1u << n);
        }
        missing += !(use >> n & 1u);
    }
    return missing > set->spare ? F_MODULES : 0u;
}

/* How far the nearest module in use is from module n, in steps of `way`. */
static uint32_t next(uint32_t n, uint32_t way)
{
    uint32_t far = 1;
    while (far < MODULES && !(use >> ((n + far * way) % MODULES) & 1u)) {
        far++;
    }
    return far;
}

/* A source beside the middle makes the photons of one side come earlier, but smoothly from module to module: a clock is wrong if it differs from the nearest modules in use on both sides. */
static float clocks(void)
{
    float most = 0;
    for (uint32_t n = 0; n < MODULES; n++) {
        if (use >> n & 1u) {
            const uint32_t right = next(n, 1u), left = next(n, MODULES - 1u);
            const float a = lead[(n + left * (MODULES - 1u)) % MODULES], b = lead[(n + right) % MODULES];
            const float off = size(lead[n] - ((float)right * a + (float)left * b) / (float)(left + right));
            most = off > most ? off : most;
        }
    }
    return most;
}

/* One module after the other; the answer takes a few milliseconds. */
static uint32_t look(const struct pet_in *in, struct pet_out *out)
{
    uint32_t wrong = 0;
    waited++;
    if (in->shown != asked || waited < 4u) {
        return 0;
    }
    const uint32_t n = asked - 1u;
    if (guard(G_HOT) && in->warm > set->hot) {
        wrong |= F_HOT;
    }
    told = asked;
    out->bias = set->bias + (guard(G_BIAS) ? set->rise * (in->warm - 25.0f) : 0.0f);
    if (state == P_SCAN && (float)(open_ms - when[n]) * DT >= set->look) {
        const float time = (float)(open_ms - when[n]);
        rate[n] = (uint32_t)((float)(in->singles - before[n]) * 1000.0f / time);
        lead[n] = in->led > 20u ? in->lead / (float)in->led : 0;
        clocked += in->led > 400u;
        before[n] = in->singles;
        when[n] = open_ms;
        if (++looked == MODULES) {
            looked = 0;
            if (guard(G_MODULES)) {
                wrong |= judge();
            }
            if (clocked == MODULES || (clocked && clocked + set->spare >= MODULES)) {
                out->worst = clocks();
                wrong |= guard(G_CLOCK) && out->worst > set->clock ? F_CLOCK : 0u;
            }
            clocked = 0;
        }
    }
    return wrong;
}

static void to_bed(const struct pet_in *in, struct pet_out *out)
{
    out->table[0] = in->height;
    out->table[1] = in->first + in->step * (float)(bed - 1u);
    out->table[2] = set->speed;
    out->table_order++;
    seen = 0;
    go(P_TRAVEL);
}

void pet_step(const struct pet_in *in, struct pet_out *out)
{
    uint32_t wrong = 0;
    timer++;
    out->halt = 0;
    if (in->order != orders) {
        orders = in->order;
        if (state != P_IDLE) {
            refused = BUSY;
        } else if (guard(G_SERVICE) && in->serviced != in->detector) {
            refused = F_SERVICE;
        } else if (in->beds) {
            refused = 0;
            bed = 1;
            use = ALL;
            to_bed(in, out);
        }
    }
    if (told == asked) {                         /* the voltage stood for one step beside its module's number */
        asked = asked % MODULES + 1u;
        told = waited = 0;
    }
    wrong |= look(in, out);
    if (state == P_IDLE || state == P_FAULT) {
        wrong = 0;                               /* warm modules are nobody's harm now; the next scan sees them */
    } else {
        wrong |= in->stop || !in->chain ? F_STOPPED : 0u;
        wrong |= in->table_fault ? F_TABLE : 0u;
    }

    switch (state) {
    case P_TRAVEL:                               /* at rest and in its place for a quarter of a second */
        if (timer > 100u && in->table_state == REST && (!guard(G_PLACE) || size(in->travel - out->table[1]) < set->within)) {
            if (++seen > 250u) {
                at_travel = in->travel;
                at_height = in->lift;
                open_ms = 0;
                out->clear = ++clears;
                begin_look();
                go(P_SCAN);
            }
        } else {
            seen = 0;
        }
        wrong |= guard(G_TIME) && timer > 30000u ? F_LATE : 0u;
        break;
    case P_SCAN:
        if (guard(G_PLACE) && (size(in->travel - at_travel) > set->within || size(in->lift - at_height) > set->within)) {
            wrong |= F_TABLE;
        }
        out->lift = lies(in) - set->place_ct;
        open_ms += in->gate;
        if (guard(G_TIME) && (float)timer * DT > 2.0f * in->seconds + 2.0f) {
            wrong |= F_LATE;                     /* the processor does not count */
        }
        if ((float)open_ms * DT >= in->seconds) {
            if (bed < in->beds) {
                bed++;
                to_bed(in, out);
            } else {
                images = in->ready;
                out->images = ++sent_images;
                go(P_IMAGE);
            }
        }
        break;
    case P_IMAGE:
        if (in->ready != images) {
            wrong |= in->failed ? F_IMAGE : 0u;
            if (!wrong) {
                bed = 0;
                go(P_IDLE);
            }
        }
        break;
    case P_FAULT:
        if (in->reset && in->chain && !in->stop && !in->table_fault && timer > 50u) {
            fault = bed = 0;
            go(P_IDLE);
        }
        break;
    default:
        break;
    }
    if (wrong) {
        fault |= wrong;
        out->halt = state == P_TRAVEL;
        go(P_FAULT);
    }
    out->arm = state == P_SCAN;
    out->table_ok = !guard(G_PLACE) || size(in->travel - out->table[1]) < set->within;
    out->use = use;
    out->show = asked;
    out->bed = bed;
    out->counted = (float)open_ms * DT;
    out->state = state;
    out->fault = fault;
    out->refused = refused;
}
