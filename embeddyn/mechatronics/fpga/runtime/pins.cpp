// An FPGA image as a shared library with any number of named pins (interface 2). fpga_pins.h is generated: the
// model's class, its input, output and clock pins. Clock edge n is at n / (2 hz) seconds of the model's own time.
#include <cstdint>
#include <memory>
#include "fpga_pins.h"
#ifdef FPGA_DEBUG
#include "debug.h"
#include "settle.h"             // made by the build
#endif

namespace {
struct Model {
    std::unique_ptr<VerilatedContext> context;
    std::unique_ptr<Design> dut;
    CData* in[INPUTS + 1];
    CData* out[OUTPUTS + 1];
    CData* clock[CLOCKS];
    uint64_t edges[CLOCKS] = {}, now = 0, seen[2] = {};

#ifdef FPGA_DEBUG
    fpga::Debugger debugger;
#endif

    Model() { load(); }

    void load()
    {
        CData level[INPUTS + 1] = {};
        if (dut) for (int i = 0; i < INPUTS; i++) level[i] = *in[i];
        dut.reset();
        context = std::make_unique<VerilatedContext>();
        context->threads(1);
        dut = std::make_unique<Design>(context.get());
        connect(*dut, in, out, clock);
        for (int i = 0; i < INPUTS; i++) *in[i] = level[i];
        dut->eval();
        changed();
#ifdef FPGA_DEBUG
        debugger.domains = CLOCKS;
        debugger.attach(*context, TOP_NAME);
#endif
    }
    // time of the next edge of clock c, in nanoseconds (rounded down)
    uint64_t next(int c) const { return uint64_t((unsigned __int128)(edges[c] + 1) * 1000000000ULL / (2ULL * CLOCK_HZ[c])); }

    bool changed()
    {
        uint64_t level[2] = {};
        for (int i = 0; i < OUTPUTS; i++) level[i / 64] |= uint64_t(*out[i] & 1) << (i % 64);
        const bool differs = level[0] != seen[0] || level[1] != seen[1];
        seen[0] = level[0];
        seen[1] = level[1];
        return differs;
    }

    // Run to the deadline (0), or to the first clock edge that changes an output (1). 2: the debugger holds the design before that.
    uint32_t run(uint64_t deadline)
    {
        for (;;) {
#ifdef FPGA_DEBUG
            if (debugger.stopped) return 2;
#endif
            int first = 0;
            uint64_t at = next(0);
            for (int c = 1; c < CLOCKS; c++)
                if (next(c) < at) at = next(first = c);
            if (at > deadline) {
                now = deadline;
                return 0;
            }
#ifdef FPGA_DEBUG
            const bool rising = first == debugger.domain && !(edges[first] & 1), look = rising && debugger.active;
            if (look) debugger.before();
#endif
            *clock[first] = ++edges[first] & 1;
            dut->eval();
            now = at;
#ifdef FPGA_DEBUG
            debugger.clock += rising;
            if (look) debugger.after();
#endif
            if (changed()) return 1;
        }
    }
    ~Model() { dut->final(); }
};
}

extern "C" {
uint32_t fpga_abi() { return 2; }
const char* fpga_input_names() { return INPUT_NAMES; }
const char* fpga_output_names() { return OUTPUT_NAMES; }
void* fpga_create() { try { return new Model; } catch (...) { return nullptr; } }
void fpga_destroy(void* model) { delete static_cast<Model*>(model); }
uint32_t fpga_run(void* model, uint64_t deadline) { return static_cast<Model*>(model)->run(deadline); }
uint64_t fpga_time(void* model) { return static_cast<Model*>(model)->now; }
uint32_t fpga_drive(void* model, uint32_t pin, uint32_t level)
{
    auto& m = *static_cast<Model*>(model);
    if (pin >= INPUTS) return 0;
    *m.in[pin] = level & 1;
    m.dut->eval();
    return m.changed();
}
uint64_t fpga_outputs(void* model, uint32_t word) { return static_cast<Model*>(model)->seen[word & 1]; }
#ifdef FPGA_DEBUG
const char* fpga_debug(void* model, const char* line)
{
    auto& m = *static_cast<Model*>(model);
    return m.debugger.ask(line, [&m](bool anew) {
        if (anew) {
            for (auto& n : m.edges) n += n & 1;     // the clocks are low after loading
            m.load();
        }
        else {                                      // what follows from the written value
            settle(*m.dut);
            m.dut->eval();
            m.changed();
        }
    });
}
#endif
}
