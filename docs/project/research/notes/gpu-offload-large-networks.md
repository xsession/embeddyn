# GPU offload for large emulated networks (Cortex-M, FPGA, PowerPC)

Study, 2026-12-09. Question: can embeddyn move compute to a GPU so that large
networks of Arm Cortex-M nodes, FPGA designs and PowerPC nodes can be emulated?

## Short answer

- A GPU does not speed up Renode as it is. Renode's cores are JIT translators
  (tlib) whose generated code is branchy x86 that calls back into C# device
  models. None of that maps to a GPU.
- A GPU helps where there are **many similar things stepped in lock-step**:
  hundreds to tens of thousands of nodes running the same firmware, many
  instances of one FPGA netlist, the radio medium between N nodes, and plant
  models. That needs a second, data-parallel engine next to Renode, not a
  faster Renode.
- Today's limit is not instruction speed but synchronisation (measured below).
  Fixing that on the CPU is cheaper than any GPU work and should come first.
- PowerPC nodes are a poor GPU fit. They should stay on the CPU and scale
  across cores and hosts.

## Where the time goes today (measured)

`uartnet` example: N LP-MSPM0C1104 (Cortex-M0+) nodes on one UART line, one
Renode process, global quantum 100 µs, 1 s of virtual time. Host: i7-8750H
(12 threads). GPUs present but unused: Tesla V100 32 GB, GTX 1050 Ti 4 GB.

| Nodes | Wall time for 1 virtual s | CPU time (user + sys) | Threads busy |
|---:|---:|---:|---:|
| 1 | 4.9 s (mostly start-up) | 6.3 s | 1.3 |
| 8 | 12.8 s | 29.6 s | 2.3 |
| 32 | 25.6 s | 106 s | 4.1 |
| 124 | 156 s | 529 s | 3.4 |

What this shows:

- 124 nodes run about 156 times slower than real time.
- Only 3.4 of 12 threads are busy, and a quarter of the CPU time is system
  time. The nodes mostly wait at the 10,000 sync points per virtual second
  (1.24 million node-quanta, about 126 µs of wall time each). The firmware
  itself sleeps most of the time.
- So the bottleneck is the lock-step time protocol, not executing Thumb code.
  A GPU that executed instructions for free would change little here.

## Profiling results and fixes (same day)

Profiled the 124-node run with a sampling profiler on gdb (`perf` is locked on this host). Findings, in the
order they were fixed in the Renode fork:

1. **Spin-waits.** Every wait in the time framework (`MonitorCondition`) used a `SemaphoreSlim`, which spins
   about 66 `sched_yield` calls before sleeping. With 124 waiting threads on 12 cores that burned about three
   cores and 645,000 context switches per second. Fix: only a few threads may spin at a time, the rest block.
   System time halved; wall time gained only 5 %.
2. **A lookup linear in the number of machines.** Every `LimitTimer` update calls
   `Emulation.TryGetExecutionContext`, which asked each machine in turn. The UART model updates timers on each
   received byte, the hub delivers each byte to 123 nodes, so one byte cost about 90,000 lookups, all on the one
   thread that runs the sync phase. Fix: threads that cannot have a context answer at once; CPU threads try
   their own machine first. Wall time for 0.25 virtual s: 32.2 s to 13.4 s.

| 124 nodes, 1 virtual s (with loading) | Before | After |
|---|---:|---:|
| One Renode | 156 s | 47 s |
| Four local shards (`servers: 4`) | – | 31 s |

What is left: node threads now wait 99 % of the time and the sync thread about 45 %. The cost is waking and
parking 124 threads 10,000 times per virtual second (about 43 us of wall time per node per quantum). That is
inherent in one-thread-per-node with a quantum of one character time; the next steps are more hosts
(multi-server support, added to `uartnet`), or the batched engine below, where a sleeping node costs nothing.

## What a GPU is good and bad at for emulation

| Workload | GPU fit | Why |
|---|---|---|
| One fast CPU core (JIT) | Bad | Serial, branchy, pointer-chasing; a CPU core wins by 10–100 times per instance |
| Thousands of identical small cores | Good | Same firmware and peripherals: state as arrays, one kernel steps all nodes |
| One small FPGA design | Bad | Verilator on a CPU core is faster; GPU simulators can be up to 10 times slower without batching |
| Large netlist, or many instances of one netlist | Good | GEM reports 5–40 times over CPU simulators; RTLflow about 40 times with 65,536 stimuli |
| Radio/bus medium between N nodes | Good | N² link budgets and collisions are dense array maths |
| Plant, tolerance and Monte-Carlo batches | Good | Independent runs of the same model |
| PowerPC with MMU and tens of MB of RAM | Bad | Memory per instance, divergent control flow, few instances |

Evidence for the "many small cores" row: NVIDIA's CuLE runs thousands of Atari
(6502) machines on one GPU and gets several times the total throughput of a
CPU farm, while each single instance is slower than on a CPU. EPFL/Bologna
simulated thousands of simple cores of a many-core chip on a 2010 Tesla at up
to 50 MIPS in total. Trail of Bits lifted aarch64 firmware to GPU code for
fuzzing; a critique showed the gain over a well-tuned CPU fuzzer was small.
The lesson is consistent: total throughput scales with instance count,
per-instance speed does not.

## Options by workload

### 1. Cortex-M networks

**1a. Fix synchronisation on the CPU first (no GPU).** Expected gain 5–20
times on the measured case; this is an estimate until tried.

- Skip idle time: a node in WFI with no pending event should jump to its next
  timer or bus event instead of being woken every quantum.
- Use lookahead instead of a fixed quantum: a node that cannot affect the bus
  sooner than one character time (87 µs at 115200) or one CAN bit time need
  not sync more often. Sync groups per bus, not one global quantum.
- Use all cores: 3.4 of 12 threads are busy. Find the lock or the serial
  phase in the time-source handshake.
- Shard: several Renode processes, one per bus segment, joined at gateways.
  embeddyn already has a coordinator (`mechatronics/distributed`) that can
  place shards on several hosts.

**1b. A GPU "fleet engine" for homogeneous nodes.** A new batched interpreter
for the common case "N nodes, one firmware, one board":

- State as arrays on the GPU: registers, flags, RAM (16 KB per MSPM0C1104
  node: 100,000 nodes fit in 1.6 GB), peripheral registers.
- The flash image is decoded once into a shared micro-op table, since every
  node runs the same binary.
- One kernel advances every node by one quantum. Sleeping nodes cost nothing.
- Only the peripherals the firmware uses are modelled, as array code: SysTick,
  timers, UART, GPIO, NVIC, later CAN. The UART hub or CAN bus is a
  scatter/gather step between quanta on the GPU.
- Scope: Cortex-M0/M0+ (Thumb-1, about 60 instruction forms) first. M3/M4
  (Thumb-2, FPU) is several times the work.
- Correctness: lock-step comparison against Renode on the same firmware,
  instruction by instruction, as done for the dsPIC and C2000 cores.

**1c. Hybrid network.** A few nodes of interest stay in Renode (full
peripherals, GDB, cortex-debug). The rest run in the fleet engine. The two
exchange bus traffic and time through Renode's External Control interface,
which embeddyn and `renode_can` already use.

**1d. Host-compiled nodes** (the Zephyr `native_sim`/BabbleSim approach):
firmware built as a host program with modelled hardware. Much faster than
instruction emulation, but it does not run the real binary, so it does not
replace 1b for firmware verification.

### 2. FPGA emulation

- One or a few instances of a small device (the XC6SLX9 job: about 9,000
  logic cells): recover the netlist from the bitstream, then run it with
  Verilator on the CPU. Renode already has a co-simulation plugin for
  Verilated peripherals. A GPU would be slower here.
- Many instances of the same FPGA (one per network node), or a large design:
  this is the GPU case. Two open tools exist:
  - **GEM** (NVIDIA, open source, CUDA): takes a synthesised gate-level
    netlist (Yosys works), turns it into an and-inverter graph and runs it
    like a hardware emulator. 2-state only, single GPU.
  - **RTLflow**: Verilog to CUDA for batches of stimuli, checked against
    Verilator.
- Both need a clean synchronous netlist. Bitstream-recovered designs with
  DCM/PLL, BRAM and DSP blocks need those primitives modelled first; that work
  is the same for Verilator and is the real blocker, not the GPU.
- The `fpga_emulator` submodule was empty when this note was written. It now runs
  decoded images and netlists on Verilator inside Renode (see
  [FPGA emulator](../../../tools/fpga-emulator.md)), so a GPU engine would be an
  alternative back end for the same Verilog.

### 3. PowerPC

- Renode's tlib has a PowerPC core; it runs on the CPU JIT like the Arm cores.
- An MPC5200B platform now uses it (`platforms/cpus/nxp/mpc5200b.repl` in the Renode
  tree, with the time base and decrementer in virtual time); U-Boot 2017.05 and
  Linux 6.6 boot there, about as fast as real time on one host core. See the `mpc5200b` profile of the
  [agent kit](../../../guides/agent-kit-mcu-emulation.md).
- PowerPC nodes are usually few, large (MMU, tens of MB of RAM, an RTOS or
  Linux) and all different. A V100 with 32 GB would hold a few hundred such
  instances at best, each far slower than on a CPU core.
- Recommendation: keep PowerPC in Renode, one node per host thread, and give
  it the same sync fixes as 1a. Use the GPU only for what surrounds it (medium,
  plant, FPGA instances).

### 4. Other GPU work that pays off sooner

- **Medium models**: radio link budgets, interference and collisions between
  all node pairs; the RF lab already computes these per link on the CPU.
- **Plant and tolerance batches**: Monte-Carlo and parameter sweeps of the
  same model are independent runs.

## Proposed architecture

```text
            embeddyn orchestrator (virtual time, lookahead per bus)
                 |                    |                     |
   Renode (CPU JIT)          Fleet engine (GPU)      Netlist engine
   nodes of interest,        N identical Cortex-M0+   Verilator (CPU, few)
   PowerPC, odd MCUs         nodes, array state       or GEM/RTLflow (GPU, many)
                 \                    |                     /
                  bus and medium model (UART hub, CAN, radio; GPU when large)
```

## Roadmap with go/no-go checks

1. **Profile and fix sync (CPU).** Done in part (see above): 124 nodes went
   from about 130 to about 55 times slower than real time, and the network can
   be split over servers. Idle skipping and per-bus lookahead are still open.
2. **Fleet engine prototype.** Cortex-M0+ interpreter on the CPU with array
   state first (it is also the reference), then the CUDA version on the V100.
   Go if 10,000 nodes of the `uartnet` firmware run at least as fast as real
   time; this number is a target, not a measurement.
3. **Hybrid coupling** through External Control: one Renode node debugged in
   VS Code inside a 10,000-node fleet.
4. **FPGA path.** Netlist recovery and primitives first, Verilator co-sim
   second, GEM only when there are many instances or a large design.
5. **PowerPC.** No GPU work; scale by processes and hosts.

## Risks and open questions

- The fleet engine is a second emulator to keep correct; lock-step tests
  against Renode are mandatory.
- Nodes that diverge (different firmware, heavy interrupt load) reduce the
  GPU gain; mixed networks need one fleet per firmware.
- GEM and RTLflow are research code (2-state, limited primitives, NVIDIA
  only). The GTX 1050 Ti is too small; the V100 is the usable card.
- Not verified here: how far lookahead can be pushed before UART framing
  breaks (the current 100 µs quantum was chosen for that reason).
- All speed-up figures for steps 1–2 are estimates until a prototype exists.

## Sources

- [GEM: GPU-Accelerated Emulator-Inspired RTL Simulation (NVIDIA, DAC 2025)](https://research.nvidia.com/publication/2025-06_gem-gpu-accelerated-emulator-inspired-rtl-simulation)
- [GEM source](https://github.com/NVlabs/GEM)
- [From RTL to CUDA: RTLflow (NVIDIA)](https://research.nvidia.com/publication/2022-08_rtl-cuda-gpu-acceleration-flow-rtl-simulation-batch-stimulus)
- [CCSS: hardware-accelerated RTL simulation (notes GPU simulators can be slower without batching)](https://arxiv.org/pdf/2507.08406)
- [Emulator-like simulation acceleration on GPUs (SemiWiki review of GEM)](https://semiwiki.com/artificial-intelligence/362468-emulator-like-simulation-acceleration-on-gpus-innovation-in-verification/)
- [Accelerating Reinforcement Learning through GPU Atari Emulation (CuLE)](https://arxiv.org/pdf/1907.08467)
- [GPU Acceleration for Simulating Massively Parallel Many-Core Platforms (IEEE TPDS 2015)](https://infoscience.epfl.ch/record/208143)
- [Let's build a high-performance fuzzer with GPUs (Trail of Bits)](https://blog.trailofbits.com/2020/10/22/lets-build-a-high-performance-fuzzer-with-gpus/)
- [Some thoughts on GPU fuzzing (critique)](https://gamozolabs.github.io/2020/10/23/some_thoughts_on_gpu_fuzzing.html)
- [Renode time framework](https://renode.readthedocs.io/en/latest/advanced/time_framework.html)
- [Additional notes about temporal decoupling (Intel)](https://www.intel.com/content/www/us/en/developer/articles/technical/additional-notes-about-temporal-decoupling.html)
- [QEMU multi-threaded TCG](https://wiki.qemu-project.org/Features/tcg-multithread)
- [Zephyr BabbleSim boards](https://docs.zephyrproject.org/latest/boards/native/doc/bsim_boards_design.html)
