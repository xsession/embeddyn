// An FPGA image as a shared library with any number of named pins (interface 2). fpga_pins.h is generated: the
// model's class, its input, output and clock pins. Clock edge n is at n / (2 hz) seconds of the model's own time.
#include <cstdint>
#include <memory>
#include "fpga_pins.h"

namespace {
struct Model {
    VerilatedContext context;
    std::unique_ptr<Design> dut;
    CData* in[INPUTS + 1];
    CData* out[OUTPUTS + 1];
    CData* clock[CLOCKS];
    uint64_t edges[CLOCKS] = {}, now = 0, seen[2] = {};

    Model()
    {
        context.threads(1);
        dut = std::make_unique<Design>(&context);
        connect(*dut, in, out, clock);
        dut->eval();
        changed();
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

    // Run to the deadline, or to the first clock edge that changes an output.
    bool run(uint64_t deadline)
    {
        for (;;) {
            int first = 0;
            uint64_t at = next(0);
            for (int c = 1; c < CLOCKS; c++)
                if (next(c) < at) at = next(first = c);
            if (at > deadline) {
                now = deadline;
                return false;
            }
            *clock[first] = ++edges[first] & 1;
            dut->eval();
            now = at;
            if (changed()) return true;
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
}
