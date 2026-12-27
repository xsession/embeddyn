# Emulator profiling, coverage and cycle estimation for firmware (Renode first)

State as checked on 2026-12-25. Dates marked "last commit" / "release" were read from the GitHub (or GitLab) commit and release feeds that day.
Local Renode citations use these shorthands. The checkout reports version 1.17.1 (`tools/version`) and **contains local modifications, so line numbers may differ from upstream**:

- `R/` = `/media/riko/model_store/renode-merge/renode/`
- `CPU/` = `R/src/Infrastructure/src/Emulator/Peripherals/Peripherals/CPU/`
- `tlib/` = `R/src/Infrastructure/src/Emulator/Cores/tlib/`

## 1. Renode: what is already built in, and its limits

### Takeaway
Renode already emits call stacks over time (collapsed stack, Perfetto protobuf, Trace Event JSON), full execution traces with memory accesses, LCOV coverage and a simple cache model. The main limit for Cortex-M is RTOS context switches: the default profiler never sees them, and only `enableFrameTracking=true` infers them from the stack pointer. All profiler time is instruction count divided by MIPS, not cycles.

### Cited Findings

**Guest profiler: interface**
- `cpu EnableProfiler <CollapsedStack|Perfetto|TraceEvent> <file> flushInstantly=false enableMultipleTracks fileSizeLimit maximumNestedContexts enableFrameTracking=false`, plus shortcuts `EnableProfilerCollapsedStack/Perfetto/TraceEvent`, and `FlushProfiler`, `DisableProfiler`, `GetProfilerStack` — `CPU/TranslationCPU_Profiler.cs:21-159`
- `GetProfilerStack` returns the live stack as a `;`-separated string — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html); `CPU/GuestProfiling/BaseProfiler.cs:208-219`
- Suggested viewers: speedscope (CollapsedStack), Perfetto (binary), Zephelin (TraceEvent JSON) — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)
- Documented CPUs: RISC-V, Cortex-A, Cortex-R, Cortex-M — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html). In source, `SUPPORTS_GUEST_PROFILING` is defined for arm, arm64, riscv and sparc only (`tlib/arch/arm/cpu.h:33`, `arm64/cpu_h_epilogue.h:13`, `riscv/cpu.h:10`, `sparc/cpu.h:22`). Any other architecture aborts with "This architecture does not support the profiler" — `tlib/arch/translate-all.c:552-577`
- Frame tracking is accepted for architectures containing arm, sparc or riscv — `CPU/TranslationCPU_Profiler.cs:226-232`
- Only one profiler per CPU: enabling a second disposes the first — `CPU/TranslationCPU_Profiler.cs:38-43`
- The profiler is written to a file, but `Profiler` and `ProfilerAdapter` are public properties — `CPU/TranslationCPU_Profiler.cs:163-165`. The type switch is a fixed enum (`:54-60`)
- Enabling or disabling it invalidates the translation cache — `tlib/exports.c:895-911`

**Guest profiler: the two tracking methods**
- *Control tracking* (default) handles call/return events emitted at translation. On Arm: push on BL/BLX, pop on `BX LR` or on loading PC from the stack — `tlib/arch/arm/translate.c:8349-8384, 9246, 9311, 15188-15194, 15868, 16257`; handler in `CPU/GuestProfiling/ControlTrackingProfilerAdapter.cs:19-41`
- It hooks interrupt begin and end, and pushes/pops a nested stack for each — `CPU/GuestProfiling/ControlTrackingProfilerAdapter.cs:50-62`; `BaseProfiler.cs:151-206`
- *Context change* is announced only from RISC-V, on a write to SATP/SPTBR — `tlib/arch/riscv/op_helper.c:603-622`. A search of `tlib/arch` found **no** caller for Arm.
- *Frame tracking* follows SP changes instead. It creates a new "context" when SP falls outside the range of every known stack, with a 0x150-byte margin (`GlueArea`) — `CPU/GuestProfiling/FrameTrackingProfilerAdapter.cs:35-99, 146-162, 279`
- The docs say frame tracking helps detect context changes on ARM and recommend it for RTOS programs in Perfetto. They warn that functions which do not change SP can be missed under optimisation — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)
- `FrameTrackingProfilerAdapter` does not override `InterruptEnter`/`InterruptExit`, which are no-ops in the base class — `FrameTrackingProfilerAdapter.cs` (whole file); `BaseProfilerAdapter.cs`
- Tracks are named `Context <id>`, not by task name — `CPU/GuestProfiling/PerfettoProfiler.cs:99-106`; `TraceEventProfiler.cs:117-124`

**Guest profiler: time and output**
- Perfetto time = `TimeInterval.FromCPUCycles(instructionCount, cpu.PerformanceInMips)` in ns — `PerfettoProfiler.cs:94-97`. TraceEvent does the same in microseconds — `TraceEventProfiler.cs:112-115`
- Collapsed-stack weights are instruction deltas. It appends one line per interval and does not aggregate — `CollapsedStackProfiler.cs:61-90`. It also adds `SkipInstructions + SkippedInstructions` (`:63`).
- TraceEvent is a JSON array of `B`/`E` duration events plus `M` thread names — `TraceEventProfiler.cs:136-158, 186-191`
- Stack events carry `instructions_count_total_value` (`tlib/arch/translate-all.c:555, 573`), which is synchronised at block boundaries (`tlib/helper.c:84`; `tlib/include/cpu-all.h:669-674`)
- 1.17.x changelog: TraceEvent profiler added, SP tracking extended to all profilers, TrustZone integration on Armv8-M, Perfetto crash after reset fixed — `R/CHANGELOG.rst:141, 198-204`

**Execution tracing**
- `cpu CreateExecutionTracing "name" @file <format> [isBinary] [compress] [isSynchronous]`; formats PC, Opcode, PCAndOpcode, Disassembly, TraceBasedModel — `CPU/ExecutionTracer/ExecutionTracer.cs:25`; `TraceFormat.cs:17-24`. Binary covers the first three — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/execution-tracing.html)
- Binary signature `ReTrace`, version byte 5. The writer expands blocks to one record per instruction — `TraceBinaryWriter.cs:81-113, 186-187`
- `TrackMemoryAccesses` records PC, operation, virtual and physical address and value. Also available: `TrackRegisters`, `TrackVectorConfiguration` and `TrackRiscvAtomics` (RISC-V only) — `ExecutionTracer.cs:73-191`. Memory tracking is refused on i386 (`:75-78`).
- The tracer uses the **block-end** hook (`ExecutionTracer.cs:70`)
- `SetHookAtBlockBegin`, `SetHookAtBlockEnd` and `SetHookAtMemoryAccess` are single-slot setters, where a new hook replaces the old. Interrupt hooks are additive (`+=`) — `CPU/TranslationCPU.cs:59-66, 218-235, 247-259, 384-395`
- Existing users of the single memory slot: execution tracer, metrics profiler, and some peripheral models (STM32H7 and STM32L0 flash controllers, C2000 ERAD) — `ExecutionTracer.cs:79`; `TranslationCPU.cs:643`; `R/src/Infrastructure/src/Emulator/Peripherals/Peripherals/MTD/STM32H7_FlashController.cs:467`; `STM32L0_FlashController.cs:314`; `TIC2000/C2000_ERAD.cs:277`
- The memory hook receives `(virtualPC, operation, virtualAddress, physicalAddress, width, value)` — `R/src/Infrastructure/src/Emulator/Main/Peripherals/CPU/ICPUWithMemoryAccessHooks.cs:17`
- Enabling it stops TCG using the TLB, so every access goes the slow way — `tlib/exports.c:784-789`
- Changelog for 1.17.1: fixed segfaults with execution tracing during exception return on Cortex-M — `R/CHANGELOG.rst:42`

**Trace-based model (TBM) format**
- FlatBuffers, each buffer preceded by a 4-byte size — `TraceBasedModelFlatBufferWriter.cs:66-80`; schema in `CPU/ExecutionTracer/FBInstruction/instruction.fbs`
- The register-operand helper is RISC-V specific — `CPU/ExecutionTracer/TBMRiscVHelper.cs`. The shipped example is RISC-V: `R/scripts/single-node/hifive_unmatched-tbm.resc:13`

**Coverage (`tools/execution_tracer`)**
- CLI `renode-retracer coverage trace.bin.gz --binary fw.elf [--sources ...] --output x.info`; reads DWARF, or a `PC file:line` text map via `--pc2line` — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/coverage-report.html)
- Output is LCOV `.info` with **line records only** (`SF`, `DA`, `end_of_record`). `--export-for-coverview` makes a zip, `--legacy` a text listing — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/coverage-report.html); `R/tools/execution_tracer/execution_tracer/coverage.py:66-95`
- A line's count is the **maximum** over its addresses, not the sum — `coverage.py:61-64`
- Python >= 3.9, depends on `pyelftools==0.30` — `R/tools/execution_tracer/pyproject.toml`
- The docs recommend `-g3` with `-O0` or `-Og`; optimised builds may give imprecise results — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/coverage-report.html)

**Metrics analyzer**
- `machine EnableProfiler [path]` creates the machine-wide metrics file — `R/src/Infrastructure/src/Emulator/Main/Core/Machine.cs:586-590`. This is a different feature from `cpu EnableProfiler`.
- Four entry types, each stamped with real and virtual time: instructions per CPU, memory read/write, peripheral access, exception — `R/tools/metrics_analyzer/metrics_parser/__init__.py`
- Memory entries hold **no address**; peripheral entries hold the physical address — `CPU/TranslationCPU.cs:636-656`. The hook sets the single memory slot (`:643`).

**Opcode counting**
- `EnableOpcodesCounting true`, `InstallOpcodeCounterPattern name pattern`, `GetAllOpcodesCounters`, `SaveAllOpcodesCounters` (`name;count` lines). Ready-made opcode sets exist for RISC-V only — `CPU/TranslationCPU_OpcodesCounting.cs`; [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)
- Maximum 2048 patterns, and the first match wins — `tlib/include/cpu-defs.h:173`; `tlib/arch/translate-all.c:460-470`
- 1.17.1 fixed counters matching only the first halfword of Thumb-2 instructions — `R/CHANGELOG.rst` (1.17.1, Arm section)

**Cache model (`tools/guest_cache`)**
- Offline Python over a *text* `PCAndOpcode` trace with `TrackMemoryAccesses`; README sets `cpu MaximumBlockSize 1` — `R/tools/guest_cache/README.md`
- L1 I and D only. Reports hits, misses, invalidations. Presets `fe310.e31` and `fu740.u74`, no Cortex-M7 preset — `R/tools/guest_cache/src/renode_cache_interface.py`; `presets.py`

**Cycles**
- `CyclesPerInstruction` is one average per CPU (precision 0.001), used for RISC-V cycle CSRs and the Arm PMU — `CPU/TranslationCPU.cs:908-931`; `tlib/include/cpu-all.h:660-664`
- The Cortex-M `DWT` model's CYCCNT is a timer at a configured frequency on the machine clock, not a pipeline model — `R/src/Infrastructure/src/Emulator/Cores/Arm-M/DWT.cs:17-21, 73-82`

**Licence and activity**: MIT; release 1.17.1 (changelog 2026-11-23, GitHub 2026-11-25); last commit 2026-12-23 — [releases](https://github.com/renode/renode/releases), [repo](https://github.com/renode/renode)

### Inferences
- The user's block-begin hook can coexist with the execution tracer (block-end slot) and the guest profiler (own callbacks plus additive interrupt hooks). A new memory hook **cannot** coexist with the tracer's `TrackMemoryAccesses`, the metrics profiler, or the listed flash models unless hooks are chained. Overwriting it on STM32H7/L0 could break flash programming or erase in the model.
- With default tracking on Cortex-M, after a PendSV switch the profiler restores the *previous* task's stack on interrupt exit, because no Arm context change is announced. Stacks can therefore be wrong under FreeRTOS, Zephyr and similar. Read from the code, not run.
- The 0x150-byte margin suggests small, adjacent task stacks could be merged into one context by frame tracking. Not tested.
- Naming tasks and detecting switches exactly would need RTOS knowledge (for example watching the current-task pointer). `BaseProfiler.ContextChange(id, instructions)` is a public entry point that such code could call.
- Profiler timestamps are accurate to about one translated block for calls and returns.
- Memory heat map: bin addresses in the C# hook instead of writing the trace, since the trace is one record per instruction. Expect a clear slowdown because the TLB is bypassed; make it opt-in.
- For coverage the app needs no trace: it already has (block start, instruction count) pairs. Expanding them to addresses and mapping through DWARF gives the same `DA` data. Reusing `coverage.py` directly would mean feeding it addresses, one call per execution (`count_up` adds 1).

### Gaps
- No published overhead figures were found for the profiler, tracer or memory hook; none were measured here.
- The consumer of the TBM format was not found: `github.com/google/tbm` and `github.com/google/trace-based-model` both return 404.

## 2. Other emulators and profilers

### Takeaway
QEMU's plugins are the best catalogue of ideas (hot pages, MMIO by register, cache model, control-flow), but are GPL and need QEMU. Callgrind's text format is the most useful export: simple, and it opens in KCachegrind with source and assembly annotation.

### Cited Findings

**QEMU** — GPL-2.0-or-later in the plugin sources read; release v11.2.0 (2026-12-16) — [releases](https://github.com/qemu/qemu/releases). Built plugins: bbv, cache, cflow, drcov, execlog, hotblocks, hotpages, howvec, hwprofile, ips, stoptrigger, traps, uftrace, lockstep, dlcall, cpp — [meson.build](https://raw.githubusercontent.com/qemu/qemu/master/contrib/plugins/meson.build)

| Plugin | Output / purpose | Notes |
|---|---|---|
| hotblocks | PC, translations, instructions, executions | Works best in user mode; system mode retranslates |
| hotpages | reads/writes per page | `pagesize=N`, `io=on`, sort by reads, writes or address |
| hwprofile | device accesses | `source` = by guest PC, `pattern` = by register offset; system mode only |
| howvec | counts by instruction class | |
| execlog | full instruction and memory log | very large output; filters `ifilter`, `afilter`, `reg` |
| cache | L1 I/D, optional L2; misses per instruction | LRU, FIFO, random |
| bbv | basic-block vectors for SimPoint | per-interval, 100M instructions default |
| traps | counts interrupts, exceptions, host calls | |
| uftrace | call trace for uftrace | aarch64, x64, riscv64, Hexagon only; needs frame pointers; 5-15x overhead |

Source for the table: [QEMU emulation docs](https://www.qemu.org/docs/master/about/emulation.html)
- `drcov` writes drcov version 2 "to have coverage log files that work in Lighthouse" — [drcov.c](https://raw.githubusercontent.com/qemu/qemu/master/contrib/plugins/drcov.c). It is not described on the emulation docs page.
- `cflow` tracks control-flow changes: hottest branches, early exits, most destinations — [cflow.c](https://raw.githubusercontent.com/qemu/qemu/master/contrib/plugins/cflow.c)
- Plugin API version 7 has memory callbacks, discontinuity callbacks (interrupts, exceptions), register reads and time control — [qemu-plugin.h](https://raw.githubusercontent.com/qemu/qemu/master/include/plugins/qemu-plugin.h)
- `icount` is not cycle accurate: "QEMU does not attempt to emulate how long an instruction would take" — [tcg-icount](https://raw.githubusercontent.com/qemu/qemu/master/docs/devel/tcg-icount.rst)

**Valgrind/Callgrind and KCachegrind**
- Valgrind 3.28.1, 2026-12-12 — [valgrind.org](https://valgrind.org/downloads/current.html). It profiles host programs; for firmware only its file format matters (inference).
- Format: header with mandatory `events:` and optional `positions:` (`instr`, `bb`, `line`; default `line`). `fl=`/`fn=`/`ob=` set the context, and cost lines are `<position> <counts...>`. A call is `cfn=` + `calls=<count> <target>` + a line with the inclusive cost. `jump=`/`jcnd=` describe jumps. Repeated lines are summed — [format spec](https://valgrind.org/docs/manual/cl-format.html)
- Several events per line are allowed, plus derived ones, e.g. `event: Sum = Ir + Dr` — [format spec](https://valgrind.org/docs/manual/cl-format.html)

```
# callgrind format
events: Ir
fl=main.c
fn=main
10 5
cfn=helper
calls=1 20
10 40
```

- KCachegrind/QCachegrind: treemap, call graph, source and assembly annotation, arbitrary event types; the README says converters exist for other tools — [README](https://raw.githubusercontent.com/KDE/kcachegrind/HEAD/README). GPL family (repo carries GPL-2.0-only, 2.1-only and 3.0-only texts); tag v26.12.0 (2026-12-10) — [repo](https://github.com/KDE/kcachegrind)
- gprof2dot (LGPL-3.0, 2026-12-05) reads callgrind, collapsed stacks and others and draws call graphs — [README](https://raw.githubusercontent.com/jrfonseca/gprof2dot/HEAD/README.md)

**Viewers for the stack formats**
- speedscope: MIT, v1.25.0 (2025-12-03), last commit 2026-05-15 — [repo](https://github.com/jlfwong/speedscope)
- Zephelin Trace Viewer: web viewer for any Trace Event Format file, takes a `profileURL` parameter — [Antmicro, Sept 2026](https://antmicro.com/blog/2026/09/zephelin-and-trace-viewer-1-0-release); Apache-2.0 — [LICENSE](https://raw.githubusercontent.com/antmicro/zephelin-trace-viewer/HEAD/LICENSE)

**gem5** — BSD-style licence, release 26.0.0.0 (2026-10-21), last commit 2026-12-22 — [repo](https://github.com/gem5/gem5). Arm docs describe an **ARMv8.0-A profile** and do not mention M-profile — [gem5 Arm docs](https://www.gem5.org/documentation/general_docs/architecture_support/arm_implementation/)

**Spike (RISC-V)** — UC Regents BSD-style licence, last commit 2026-12-24. Options: `-g` PC histogram, `-l` execution log, `--log-commits`, `--ic/--dc/--l2=S:W:B` cache models, `--log-cache-miss` — [spike.cc](https://raw.githubusercontent.com/riscv-software-src/riscv-isa-sim/HEAD/spike_main/spike.cc)

**Verilator** — repo LICENSE is LGPL-3.0; v5.054 (2026-11-01) — [repo](https://github.com/verilator/verilator). Offers property, covergroup, FSM, line, branch and toggle coverage of the RTL — [docs source](https://raw.githubusercontent.com/verilator/verilator/HEAD/docs/guide/simulating.rst). It needs the core's RTL.

**Unicorn** — GPL-2.0, 2.1.4 (2025-09-11), last commit 2026-02-17, README says "looking for contributors" — [repo](https://github.com/unicorn-engine/unicorn). Models Cortex-M0, M3, M4, M7, M33 — [arm.h](https://raw.githubusercontent.com/unicorn-engine/unicorn/HEAD/include/unicorn/arm.h). Hooks for code, block, memory read/write, interrupt, and new edges (`UC_HOOK_EDGE_GENERATED`) — [unicorn.h](https://raw.githubusercontent.com/unicorn-engine/unicorn/HEAD/include/unicorn/unicorn.h)
**Qiling** — GPL-2.0, 1.4.11 (2026-09-06) — [repo](https://github.com/qilingframework/qiling)

### Inferences
- `hotpages` and `hwprofile` are the models to copy for a memory heat map: region/page bins, and MMIO by peripheral register split by the accessing PC. The Renode hook supplies the same data.
- Callgrind export is feasible from exact per-block counts with `positions: instr line`. Self cost needs no call stack. Inclusive cost and `calls=` need call/return tracking (Renode's profiler events supply it).
- Moving to QEMU or Unicorn gains nothing for counting that the Renode hooks lack, and adds GPL terms.

### Gaps
- No ready-made QEMU plugin that writes callgrind files for Cortex-M was found.
- gem5 M-profile support was judged from the docs only.

## 3. Estimating cycles instead of instructions

### Takeaway
The closest match is `sfwa/mcu-bench` (MIT): per-instruction Cortex-M4F/M7 cycle tables applied to emulator block counts, with 4.99% mean error on a real Cortex-M7 by its own tests. llvm-mca does support Cortex-M3/M4/M7/M33/M55/M85, but its M4 model undercounts several instructions. OSACA and uiCA do not cover Cortex-M.

### Cited Findings

**llvm-mca** (Apache-2.0 with LLVM exceptions; LLVM 23.1.8, 2026-12-15 — [releases](https://github.com/llvm/llvm-project/releases))
- Works only where LLVM has a scheduling model. Does not model branch prediction, front end or caches. Has `-json` output and code regions; bottleneck analysis is not supported for in-order cores — [llvm-mca docs](https://llvm.org/docs/CommandGuide/llvm-mca.html)
- Model assignment on LLVM main — [ARMProcessors.td](https://raw.githubusercontent.com/llvm/llvm-project/main/llvm/lib/Target/ARM/ARMProcessors.td):

| CPU | Model |
|---|---|
| cortex-m3, m4, m33, m35p | CortexM4Model (shared) |
| cortex-m7 | CortexM7Model |
| cortex-m55, m52 | CortexM55Model |
| cortex-m85 | CortexM85Model |
| cortex-m0, m0plus, m1 | itineraries only |
| cortex-m23 | none (`ProcNoItin`) |

- **Local run** of `/usr/bin/llvm-mca-18` (18.1.3): M3, M4, M7, M33, M55 give results. M0 fails: "instruction itineraries are currently unsupported".
- Same run, M4 on GCC output: `push {r4,r5,lr}` latency 1, `pop {r4,r5,pc}` 2, `sdiv` 2, branches 1. The model file agrees: `WriteDIV` 2, `LDM` 2, branches 1, FP divide 14 — [ARMScheduleM4.td](https://raw.githubusercontent.com/llvm/llvm-project/main/llvm/lib/Target/ARM/ARMScheduleM4.td)
- Against the Arm TRM values quoted by two other projects: push/pop `1+N`, divide 2-12, taken branch `1+P` — [mcu-bench](https://github.com/sfwa/mcu-bench), [cortex-cycle-budget timing model](https://raw.githubusercontent.com/embedded-pro/cortex-cycle-budget/HEAD/docs/timing-model.md)

**OSACA** — AGPL-3.0, v0.7.1 (2025-09-08), last commit 2026-12-18. Its Arm table covers AArch64 cores (e.g. Cortex-A72), and it analyses marked assembly — [README](https://raw.githubusercontent.com/RRZE-HPC/OSACA/HEAD/README.rst)
**uiCA** — AGPL-3.0, last commit 2024-01-14; recent **Intel** cores only, assumes cache hits — [README](https://raw.githubusercontent.com/andreas-abel/uiCA/HEAD/README.md)

**Projects with Cortex-M cycle tables or timing models**

| Project | Licence / activity | Scope | Claimed accuracy |
|---|---|---|---|
| [sfwa/mcu-bench](https://github.com/sfwa/mcu-bench) | MIT; last commit 2026-12-08 | M4F and M7 tables; QEMU plugin adds taken-branch, load pipelining, M7 dual issue and branch predictor; min/max bounds | M7 (STM32H735): 4.99% MAPE, max 14.09%, 30 workloads |
| [cortex-cycle-budget](https://github.com/embedded-pro/cortex-cycle-budget) | Apache-2.0; 2026-12-17; 0 stars | M0, M4, M7, M33 `(min,max)` table in one Python file; exception entry/exit costs; static path costing from objdump; JSON output | none stated |
| [CMEmu](https://github.com/mimuw-distributed-systems-group/cmemu) | GitHub API reports no licence; 2025-12-12 | Cortex-M3 (TI CC2650), Rust | cycle-exact for its "Tier 0": 110 Thumb instructions, flash/RAM, line buffer, cache |
| [picoem](https://github.com/0x4D44/picoem) | GitHub: Apache-2.0, README: MIT/Apache-2.0; 2026-06-27 | RP2040 (M0+), RP2350 (M33), Rust | "cycle-accurate", with open timing gaps listed |
| [ACAE](https://github.com/cheater78/acae) | no licence file found at the usual names; v0.0.2, 2026-08-03 | modified QEMU + cycle-accounting plugin, M4 at 100 MHz | not checked |
| [thumb-sim](https://github.com/sca-research/thumb-sim) | MIT; last commit 2020-12-18 | approximate, Cortex-M0 timings from documentation | not stated |

- mcu-bench stores one 32-bit word per halfword address: expected cycles, class flags, and negative/positive uncertainty — [models.py](https://raw.githubusercontent.com/sfwa/mcu-bench/HEAD/python/mcu_bench/models.py)
- mcu-bench M4F costs: ALU/mul 1, load/store 2 (pipelined 1), push/pop/ldm/stm 1+N (+2 if PC loaded), unconditional branch 2, conditional 1 or 2, divide 7 [2..12], `vdiv`/`vsqrt` 14, `vfma` 3. Zero-wait memory assumed — [README](https://github.com/sfwa/mcu-bench)
- mcu-bench states Arm publishes no full cycle table for the M7; its M7 weights come from LLVM, GCC and measurement — [README](https://github.com/sfwa/mcu-bench)
- cortex-cycle-budget lists what it leaves out: flash wait states, caches, bus contention, branch prediction, M7 dual issue. Exception entry/exit: M0 16/16; M4, M7, M33 12-29/12, tail-chain 6 — [timing-model.md](https://raw.githubusercontent.com/embedded-pro/cortex-cycle-budget/HEAD/docs/timing-model.md)

**WCET tools (upper bounds, static)**
- **OTAWA**: LGPL-2.1, fork last commit 2026-04-22; C++ framework for binaries; ARM 32, PowerPC, Sparc, TriCore — [statinf-otawa/otawa](https://github.com/statinf-otawa/otawa). The official site otawa.fr returned HTTP 410.
- **ARMv7t-WCET-Analysis**: OTAWA extended for Thumb, with a script for the XMC4500 (Cortex-M4); GPL-3.0, last commit 2020-04-22 — [repo](https://github.com/uastw-sat/ARMv7t-WCET-Analysis)
- **Heptane**: GPL (GitLab shows GPLv3); MIPS, ARM, MSP430, RISC-V; IPET with cache analysis — [Inria page](https://team.inria.fr/pacap/software/heptane/). Last commit 2025-12-07 — [GitLab](https://gitlab.inria.fr/puaut/heptane)
- **Platin**: Patmos, ARMv6-M (Cortex-M0+, KL46Z), ARMv7-M (Cortex-M4, XMC4500, with pipeline and I-cache model), RISC-V (ESP32-C3), AVR. Tied to an LLVM build that exports PML — [WCET 2024 paper](https://drops.dagstuhl.de/storage/01oasics/oasics-vol121-wcet2024/OASIcs.WCET.2024.2/OASIcs.WCET.2024.2.pdf). The paper evaluates accuracy only for Patmos and RISC-V. Last commit 2024-11-07 — [t-crest/platin](https://github.com/t-crest/platin)
- **SWEET**: flow analysis (loop bounds) on the ALF intermediate format — [Mälardalen paper](https://www.es.mdu.se/publications/3693-SWEET_____a_Tool_for_WCET_Flow_Analysis)

### Inferences
- Since blocks are counted exactly, cycles can be estimated offline: cost each block once from its disassembly, then multiply by its count. This needs no emulator change.
- Taken versus not-taken for the last branch of a block is not in the block count alone. It needs successor counts (previous block -> block edges), or a min/max range.
- mcu-bench's `models.py` table is the best reuse candidate (MIT, per address, has bounds). cortex-cycle-budget is the only one found that also covers M0 and M33. Both are young with few users, so check them against real DWT CYCCNT readings.
- mcu-bench's published silicon validation is for M7. No equivalent M4F figure was seen in the README parts read.
- Using llvm-mca per block would need corrections for push/pop, divide and taken branches, and gives nothing for M0/M0+.
- Flash wait states can dominate on real parts. The estimate should be shown as a range and labelled "zero wait states".
- WCET tools answer a different question (worst case, with loop-bound annotations) and are heavy to integrate.

### Gaps
- Arm's own TRM cycle tables could not be opened (developer.arm.com redirects to support.arm.com, which returned 404). TRM values above are second-hand.
- SWEET's licence and current source were not verified; the project page returned 403.
- Platin's licence file was not found under the usual names; the paper only calls it open source. Whether Heptane's ARM support covers Thumb-2/Cortex-M was not verified.
- CMEmu's and ACAE's licences should be treated as unknown until confirmed.

## 4. Coverage formats and viewers

### Takeaway
LCOV `.info` is the target format: a few text lines per source file, read by genhtml, gcovr and Coverview. drcov or a plain address list serves reverse-engineering viewers such as Lighthouse.

### Cited Findings
- **LCOV file structure**: optional `TN:`, then `SF:<path>`, records, `end_of_record` — [geninfo man page](https://man.archlinux.org/man/geninfo.1.raw)

| Record | Meaning |
|---|---|
| `DA:<line>,<count>[,<checksum>]` | line hits |
| `FNL:<index>,<start>[,<end>]` + `FNA:<index>,<count>,<name>` | functions (current form) |
| `FN:` / `FNDA:<count>,<name>` | functions (obsolete form) |
| `BRDA:<line>,[flags]<block>,<branch>,<taken>` | branches |
| `MCDC:` and `*F:`/`*H:` | condition coverage; found/hit totals |

Source for the table: [geninfo man page](https://man.archlinux.org/man/geninfo.1.raw)

- **lcov/genhtml**: GPL-2.0, v2.6 (2026-10-03), last commit 2026-12-24 — [repo](https://github.com/linux-test-project/lcov)
- **gcovr**: BSD-3-Clause, 8.9 (2026-12-01) — [repo](https://github.com/gcovr/gcovr). Handlers: Clover, Cobertura, Coveralls, CSV, HTML, JaCoCo, JSON, LCOV, LLVM, Markdown, SonarQube, text — [source](https://raw.githubusercontent.com/gcovr/gcovr/HEAD/src/gcovr/formats/__init__.py). It imports its own JSON and Cobertura XML (`--json-add-tracefile`, `--cobertura-add-tracefile`) and writes LCOV — [changelog](https://raw.githubusercontent.com/gcovr/gcovr/HEAD/CHANGELOG.rst)
- **Coverview** (Antmicro): Apache-2.0, last commit 2026-11-27, no tagged releases; static client-side dashboard, `embed.py --inject-data` produces a standalone page — [README](https://raw.githubusercontent.com/antmicro/coverview/HEAD/README.md)
- **drcov** (DynamoRIO): binary by default, text with `-dump_text`; `drcov2lcov` converts to LCOV — [docs](https://dynamorio.org/page_drcov.html)
- **drcov v2 layout** as QEMU writes it: text header `DRCOV VERSION: 2`, `DRCOV FLAVOR`, `Module Table: version 2, count 1`, column line, module line, `BB Table: N bbs`, then 8-byte records `uint32 start, uint16 size, uint16 mod_id` — [drcov.c](https://raw.githubusercontent.com/qemu/qemu/master/contrib/plugins/drcov.c). No execution counts.
- **Lighthouse** (IDA, Binary Ninja): MIT, v0.9.3 (2024-02-05), which is also its last commit — [repo](https://github.com/gaasedelen/lighthouse). Reads drcov, plus `module+offset` lines or absolute addresses, one per line — [coverage README](https://raw.githubusercontent.com/gaasedelen/lighthouse/HEAD/coverage/README.md). Its README lists heat maps and treemaps as future work, and has set algebra (`A & B`, `A - B`) for comparing runs.

### Inferences
- Block trace -> LCOV: (1) expand each block to instruction addresses, (2) map to file:line by DWARF, (3) emit `DA` with the max count over a line's addresses (Renode's choice), and also emit `DA:<line>,0` for every executable line never reached, otherwise the percentage is wrong, (4) emit `FNL`/`FNA` from the count at each function's entry address. Step 4 goes beyond Renode's tool.
- `BRDA` would need block-to-block edges; object-code branches do not map one to one to source branches, so it would only approximate source branch coverage.
- Lighthouse's `A - B` run comparison is an idea worth copying: show what one test executed and another did not.
- The simplest drcov or address export costs little, but only helps users of IDA or Binary Ninja.

### Gaps
- Whether gcovr can *read* LCOV was not verified; only writing is confirmed.
- No DWARF-plus-block-count coverage of optimised Cortex-M builds was evaluated for accuracy.
