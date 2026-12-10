// The FPGA design as a shared library for Renode: Verilator's model of fpga_top behind a small C interface.
// One clock, generated here from the model's own time in nanoseconds: edge n is at n / (2 hz) seconds, exactly.
#include <cstdint>
#include <memory>
#include "Vfpga_top.h"

namespace {
using Wide = unsigned __int128;

struct Model {
    VerilatedContext context;
    std::unique_ptr<Vfpga_top> dut;
    const uint32_t hz;
    uint64_t edges = 0, now = 0;

    explicit Model(uint32_t clock) : hz(clock)
    {
        context.threads(1);
        dut = std::make_unique<Vfpga_top>(&context);
        dut->clk_a = 0;
        dut->clk_b = 0;
        dut->pins_in = 0;
        dut->eval();
    }

    void advance(uint64_t deadline)
    {
        const auto limit = uint64_t(Wide(deadline) * (2ULL * hz) / 1000000000ULL);
        while (edges < limit) {
            dut->clk_a = (++edges & 1);
            dut->eval();
        }
        now = deadline;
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
    m.advance(ns);
    return 1;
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
}
