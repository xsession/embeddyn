// Turns the encoder and the clock of ct_core for a piece of time, and collects what came out. embeddyn/mechatronics/imaging/ctcore.py loads it.
#include "Vct_core.h"
#include "verilated.h"
#include <cmath>
#include <cstdint>

struct In {
    double from, to;                 // the rotor, in counts since the index: at the beginning and at the end
    int32_t clocks, lose;            // lose: from now on this many counts do not come (rounded to whole periods)
    uint32_t arm, start, reset, table_ok, chain, link_ok, generator_ready, kv_ok, speed_wanted, speed_window, views, longest, guards;
};
struct Head { int32_t at; uint32_t view, number, time, marks; };
struct Out {
    uint32_t xray, done, taken, trip, position, homed, locked, speed_ok, speed, conv;
    int32_t edge;                    // the clock at which xray changed, -1: it did not
    int32_t heads;
    Head head[64];
};
struct Core { VerilatedContext context; Vct_core *chip; int64_t dark, shown; };

static const int64_t COUNTS = 106496;

extern "C" Core *ct_new()
{
    Core *c = new Core();
    c->chip = new Vct_core(&c->context);
    c->dark = -1;
    c->shown = 0;
    c->chip->rst = 1;
    for (int n = 0; n < 8; n++) {
        c->chip->clk = n & 1;
        c->chip->eval();
    }
    c->chip->rst = 0;
    return c;
}
extern "C" void ct_free(Core *c)
{
    c->chip->final();
    delete c->chip;
    delete c;
}
extern "C" void ct_run(Core *c, const In *in, Out *out)
{
    Vct_core &v = *c->chip;
    v.arm = in->arm; v.start = in->start; v.reset = in->reset; v.table_ok = in->table_ok; v.chain = in->chain; v.link_ok = in->link_ok;
    v.generator_ready = in->generator_ready; v.kv_ok = in->kv_ok; v.speed_wanted = in->speed_wanted; v.speed_window = in->speed_window;
    v.views = in->views; v.longest = in->longest; v.guards = in->guards;
    if (in->lose > 0) {
        c->dark = (int64_t)std::floor(in->from) + (in->lose + 3) / 4 * 4;
    }
    out->edge = -1;
    out->heads = 0;
    const uint32_t before = v.xray;
    for (int n = 0; n < in->clocks; n++) {
        const int64_t count = (int64_t)std::floor(in->from + (in->to - in->from) * (n + 1) / in->clocks);
        if (count >= c->dark) {          // the track is clean again
            c->shown = count;
        }
        const int64_t turn = ((c->shown % COUNTS) + COUNTS) % COUNTS;
        v.enc_a = (turn & 3) == 1 || (turn & 3) == 2;
        v.enc_b = (turn & 3) >= 2;
        v.enc_z = turn == 0;
        v.clk = 1;
        v.eval();
        v.clk = 0;
        v.eval();
        if (v.head && out->heads < 64) {
            out->head[out->heads++] = {n, v.head_view, v.head_number, v.head_time, v.head_marks};
        }
        if (v.xray != before && out->edge < 0) {
            out->edge = n;
        }
    }
    out->xray = v.xray; out->done = v.done; out->taken = v.taken; out->trip = v.trip; out->position = v.position; out->homed = v.homed;
    out->locked = v.locked; out->speed_ok = v.speed_ok; out->speed = v.speed; out->conv = v.conv;
}
