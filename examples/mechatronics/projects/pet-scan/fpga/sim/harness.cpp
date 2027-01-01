// Hands photons to pet_core one by one and collects the pairs. embeddyn/mechatronics/imaging/petcore.py loads it.
#include "Vpet_core.h"
#include "verilated.h"
#include <cstdint>

struct Photon { uint32_t time; uint16_t crystal; uint8_t module, spare; uint16_t energy, spare2; };
struct Pair { uint16_t first, second; int16_t difference; uint8_t first_module, second_module, delayed, spare; };
struct Settings { uint32_t arm, table_ok, chain, low, high, window, delay, apart, use_module, clear; int32_t clocks[24]; };
struct Counters { uint32_t gate, prompts, delayeds, misses, singles[24]; int32_t lead[24]; uint32_t led[24]; };
struct Core { VerilatedContext context; Vpet_core *chip; };

static void turn(Vpet_core &v)
{
    v.clk = 0;
    v.eval();
    v.clk = 1;
    v.eval();
}
extern "C" Core *core_new()
{
    Core *c = new Core();
    c->chip = new Vpet_core(&c->context);
    c->chip->rst = 1;
    turn(*c->chip);
    turn(*c->chip);
    c->chip->rst = 0;
    return c;
}
extern "C" void core_free(Core *c)
{
    c->chip->final();
    delete c->chip;
    delete c;
}
// How many pairs there were; at most `room` are written.
extern "C" int32_t core_run(Core *c, const Settings *s, const Photon *in, int32_t count, Pair *out, int32_t room, Counters *counters)
{
    Vpet_core &v = *c->chip;
    int32_t found = 0;
    v.valid = 0;
    for (int n = 0; n < 24; n++) {
        v.clock_write = 1;
        v.clock_module = n;
        v.clock_value = (uint16_t)s->clocks[n];
        turn(v);
    }
    v.clock_write = 0;
    v.arm = s->arm; v.table_ok = s->table_ok; v.chain = s->chain; v.low = s->low; v.high = s->high; v.window = s->window; v.delay = s->delay;
    v.apart = s->apart; v.use_module = s->use_module; v.clear = s->clear;
    turn(v);
    v.clear = 0;
    auto look = [&]() {
        if (v.pair || v.pair_delayed) {
            if (found < room) {
                out[found] = {(uint16_t)v.first_crystal, (uint16_t)v.second_crystal, (int16_t)v.difference, (uint8_t)v.first_module, (uint8_t)v.second_module, (uint8_t)v.pair_delayed, 0};
            }
            found++;
        }
    };
    for (int32_t k = 0; k < count; k++) {
        v.module_in = in[k].module;
        v.crystal_in = in[k].crystal;
        v.time_in = in[k].time;
        v.energy_in = in[k].energy;
        v.valid = 1;
        v.eval();
        bool taken = false;
        while (!taken) {
            v.clk = 0;
            v.eval();
            taken = v.ready;
            v.clk = 1;
            v.eval();
            look();
        }
        v.valid = 0;
    }
    for (int n = 0; n < 40; n++) {
        turn(v);
        look();
    }
    counters->gate = v.gate;
    counters->prompts = v.prompts; counters->delayeds = v.delayeds; counters->misses = v.misses;
    for (int n = 0; n < 24; n++) {
        v.show = n;
        v.eval();
        counters->singles[n] = v.singles;
        counters->lead[n] = (int32_t)v.lead;
        counters->led[n] = v.led;
    }
    return found;
}
