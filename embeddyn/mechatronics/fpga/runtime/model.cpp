// The FPGA design as a shared library for Renode: Verilator's model of fpga_top behind a small C interface.
// One clock, generated here from the model's own time in nanoseconds: edge n is at n / (2 hz) seconds, exactly.
#include <cstdint>
#include <memory>
#include "Vfpga_top.h"
#ifdef FPGA_DEBUG
#include "debug.h"
#include "settle.h"             // made by the build
#endif

namespace {
using Wide = unsigned __int128;

struct Model {
    std::unique_ptr<VerilatedContext> context;
    std::unique_ptr<Vfpga_top> dut;
    const uint32_t hz;
    uint64_t edges = 0, now = 0;
#ifdef FPGA_DEBUG
    fpga::Debugger debugger;
#endif

    explicit Model(uint32_t clock) : hz(clock) { load(0); }

    void load(uint32_t pins)
    {
        dut.reset();
        context = std::make_unique<VerilatedContext>();
        context->threads(1);
        dut = std::make_unique<Vfpga_top>(context.get());
        dut->clk_a = 0;
        dut->clk_b = 0;
        dut->pins_in = pins;
        dut->eval();
#ifdef FPGA_DEBUG
        debugger.attach(*context, "fpga_top.design_top");
#endif
    }

    // False: the debugger holds the design before the deadline. Asked again, it goes on from there.
    bool advance(uint64_t deadline)
    {
        const auto limit = uint64_t(Wide(deadline) * (2ULL * hz) / 1000000000ULL);
        while (edges < limit) {
#ifdef FPGA_DEBUG
            if (debugger.stopped) return false;
            const bool rising = !(edges & 1), look = rising && debugger.active;
            if (look) debugger.before();
#endif
            dut->clk_a = (++edges & 1);
            dut->eval();
#ifdef FPGA_DEBUG
            debugger.clock += rising;
            if (look) debugger.after();
#endif
        }
        now = deadline;
        return true;
    }

    ~Model() { dut->final(); }
};
}

extern "C" {
uint32_t fpga_abi() { return 1; }
void* fpga_create(uint32_t hz_a, uint32_t)
{
    if (!hz_a || hz_a > 500000000) return nullptr;
    try { return new Model(hz_a); } catch (...) { return nullptr; }
}
void fpga_destroy(void* model) { delete static_cast<Model*>(model); }
uint32_t fpga_advance(void* model, uint64_t ns)
{
    auto& m = *static_cast<Model*>(model);
    if (ns < m.now) return 0;
    return m.advance(ns) ? 1 : 2;
}
void fpga_drive(void* model, uint32_t pins)
{
    auto& dut = *static_cast<Model*>(model)->dut;
    dut.pins_in = pins;
    dut.eval();
}
uint64_t fpga_outputs(void* model)
{
    const auto& dut = *static_cast<Model*>(model)->dut;
    return (uint64_t(dut.pins_oe) << 32) | dut.pins_out;
}
uint64_t fpga_rising_edges(void* model, uint32_t)
{
    const auto& m = *static_cast<Model*>(model);
    return m.edges / 2 + m.edges % 2;
}
#ifdef FPGA_DEBUG
const char* fpga_debug(void* model, const char* line)
{
    auto& m = *static_cast<Model*>(model);
    return m.debugger.ask(line, [&m](bool anew) {
        if (anew) {
            m.edges += m.edges & 1;                 // the clock is low after loading
            m.load(m.dut->pins_in);
        }
        else {                                      // what follows from the written value
            settle(*m.dut);
            m.dut->eval();
        }
    });
}
#endif
}
