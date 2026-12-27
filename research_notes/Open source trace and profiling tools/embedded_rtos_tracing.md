# Embedded / RTOS tracing and profiling tools (state: 25 December 2026)

Method note: dates come from the GitHub API / commit and tag feeds read on 2026-12-25. "Instrumented" = the firmware must be built with trace code. Statements under "Inferences" are the researcher's own reasoning, not sourced claims. No tool was run.

## 1. Which tools exist, with licence, activity, capture method, format, and need for instrumentation?

### Takeaway
Two finds need little or no new software: Renode itself writes Perfetto files from unmodified firmware, and Zephyr 4.5 ships a pure-Python CTF-to-Perfetto converter. For FreeRTOS on real chips the open projects that reach Perfetto are all young; the best-documented small design polls a RAM ring through OpenOCD's Tcl port.

### Cited Findings

**Summary table** (details and sources below)

| Tool | Licence | Activity | Capture / hardware | Output | Instrumented firmware? |
|---|---|---|---|---|---|
| Renode guest profiler | not checked here | current docs | emulation | CollapsedStack, Perfetto, TraceEvent JSON | No |
| Orbuculum | BSD-3 | V2.2.0 (Sep 2024), commits Dec 2026 | SWO or parallel trace, many probes | text, JSON, KCachegrind, dot/gnuplot | No for PC samples, exceptions, ETM; yes for ITM text |
| ORBTrace (gateware) | BSD-3 | v1.4.3 (Apr 2025), push Feb 2026 | FPGA probe, 1-4 bit trace | USB stream to Orbuculum | No |
| OpenCSD | BSD-3 | v1.9.0, Dec 2026 | decoder library only | decoded packets / program flow | No (hardware trace) |
| Zephyr tracing | Apache-2.0 | 4.5.1, Dec 2026 | UART, USB, RAM, file, RTT, ITM... | CTF, SystemView, Tracealyzer, Perfetto JSON by script | Yes (Kconfig) |
| barectf | MIT | v3.1.2 (May 2023), commit Apr 2026 | your own transport | CTF | Yes (generated C) |
| babeltrace2 | MIT (parts differ) | v2.1.2 (Jul 2025), commits Dec 2026 | host only | reads CTF | n/a |
| Percepio TraceRecorder | Apache-2.0 | v4.12.0, Nov 2026 | RAM ring, RTT, ITM, others | proprietary viewer's .psf stream | Yes |
| SEGGER SystemView | target: permissive source; host app: proprietary | V4.12.0, Jun 2026 | RTT, UART | .SVDat | Yes |
| ESP-IDF esp_trace / app_trace | Apache-2.0 | IDF v6.1.1, Nov 2026 | JTAG+OpenOCD, UART, USB-Serial-JTAG | SystemView, custom | Yes |
| probe-rs | Apache-2.0 per GitHub | v0.32.0, Jul 2026; commits daily | debug probes | flat text, Firefox Profiler JSON, ITM, RTT | No for profiling |
| defmt | Apache-2.0 per GitHub | 1.2.0, Oct 2026 | RTT, ITM, semihosting | log frames; JSON from decoder | Yes (Rust logs) |
| RTIC Scope | MIT/Apache wording with "non-commercial" caveat | v0.3.3 (Jun 2022), last push Jul 2023 | ITM/DWT | RTIC task timeline | Little |
| Tonbandgeraet | target MIT, host tools GPL-3.0 | commit Sep 2026, no stable release | UART, RAM snapshot | Perfetto protobuf | Yes |
| cubeide-rtos-tracer | none stated | Dec 2026 | ST-LINK, RAM ring polled by OpenOCD | .pftrace | Yes |
| ThreadX TraceX + tracex-parser | MIT / MIT | ThreadX 6.5.2 (Nov 2026); TraceX commit Feb 2024; parser 3.0.1 | RAM buffer dump | .trx | Yes (kernel's built-in event trace) |
| NuttX sched note | Apache project | current | RAM note driver | ftrace text | Yes (Kconfig) |

**Renode (found while searching for Perfetto routes; directly relevant)**
- `cpu EnableProfiler <format> @file` accepts `CollapsedStack` (speedscope), `Perfetto` (binary) and `TraceEvent` (JSON, for Zephelin). Shortcuts: `EnableProfilerPerfetto`, `EnableProfilerCollapsedStack`, `EnableProfilerTraceEvent` — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)
- `enableMultipleTracks` puts contexts on separate tracks (default on for Perfetto and TraceEvent). `enableFrameTracking` follows the stack pointer to detect context changes, and is recommended for "running RTOS-based programs with the Perfetto profiler"; it can drop functions that do not move the stack pointer. Nested contexts are created on interrupt entry and removed on exit; file size can be capped — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)

**Orbuculum / ORBTrace**
- BSD-3-Clause — [LICENSE](https://github.com/orbcode/orbuculum/blob/main/LICENSE). Latest tagged release V2.2.0, 21 Sep 2024 — [releases](https://github.com/orbcode/orbuculum/releases); commits to 14 Dec 2026 — [commits](https://github.com/orbcode/orbuculum/commits/main)
- Decodes trace pins of Cortex-M: SWO (UART or Manchester) and 1-4 bit parallel trace; content ranges from ITM text and PC samples to cycle-accurate instruction trace — [README](https://github.com/orbcode/orbuculum#readme)
- Inputs: Black Magic Probe, J-Link, USB serial, FTDI, OpenOCD (`tpiu config internal :3443 uart off 32000000`), pyOCD, ECPIX-5, a file, any TCP port, ORBTrace Mini — [README](https://github.com/orbcode/orbuculum#readme)
- GDB macros configure DWT/ITM, so `orbtop` needs no change to program code; only text output does — [README](https://github.com/orbcode/orbuculum#readme)
- `orbtop`: PC-sample "top" by function or line, JSON output (`-j`), and an exception table (count, max nesting, total/average/min/max ticks). Exception data is the first the target discards when the channel is overfull, so it cannot then be trusted (flag 'V') — [README](https://github.com/orbcode/orbuculum#orbtop)
- `orbcat -x` prints exceptions in time order; `orbstat` can write KCachegrind input — [README](https://github.com/orbcode/orbuculum#readme)
- `orbmortem`: last instructions executed, from parallel trace or a file; protocols listed are ETM3.5 (default) and MTB; the README calls it "not thoroughly tested" — [README](https://github.com/orbcode/orbuculum#orbmortem). V2.2.0 has only "the start of ETM4 support" — [README](https://github.com/orbcode/orbuculum#readme)
- Measured by the project: about 4.3 MB/s ITM over SWO at 48 Mbps Manchester, about 12.5 MB/s over 4-bit parallel trace, both on STM32F427 — [README](https://github.com/orbcode/orbuculum#readme)
- Python binding pyorb: version 0.0.1, last commit Mar 2024 — [pyorb](https://github.com/orbcode/pyorb)
- ORBTrace gateware: BSD-3 — [COPYING](https://github.com/orbcode/orbtrace/blob/main/COPYING). Runs on ORBTrace mini or ECPIX-5; also a CMSIS-DAP v1/v2 probe validated with OpenOCD and pyOCD — [README](https://github.com/orbcode/orbtrace#readme). v1.4.3, 18 Apr 2025 — [releases](https://github.com/orbcode/orbtrace/releases)

**OpenCSD**
- BSD-3 — [LICENSE](https://github.com/Linaro/OpenCSD/blob/master/LICENSE). Version 1.9.0, tagged 10 Dec 2026 — [tags](https://github.com/Linaro/OpenCSD/tags)
- C++ library with C API. Full decode for ETE, ETMv4 (v4.4 M-profile), PTM, ETMv3.5 instruction trace, STM and ITM. ETMv4 data trace and v8.1-M branch-forward instructions are not yet supported — [README](https://github.com/Linaro/OpenCSD#readme)

**Zephyr tracing**
- Formats: CTF, Percepio TraceRecorder, SEGGER SystemView, user callbacks (`CONFIG_TRACING_USER`), and out-of-tree formats (`CONFIG_TRACING_FORMAT_HEADER`) — [Zephyr tracing docs](https://docs.zephyrproject.org/latest/services/tracing/index.html)
- Perfetto support is upstream: `scripts/tracing/ctf2perfetto.py` converts CTF to Trace Event JSON "with Python 3 alone", with one lane per thread plus lanes for ISRs, semaphores, mutexes, timers. It needs the `metadata` from the same build and stops on an unknown event — [Zephyr docs source](https://github.com/zephyrproject-rtos/zephyr/blob/main/doc/services/tracing/index.rst)
- It is new in 4.5: the script exists at tag v4.5.0 and not at v4.4.0 — [script at v4.5.0](https://github.com/zephyrproject-rtos/zephyr/blob/v4.5.0/scripts/tracing/ctf2perfetto.py); release notes list "terminal viewer, Perfetto export, shell and ITM backend" — [4.5 release notes](https://github.com/zephyrproject-rtos/zephyr/blob/v4.5.0/doc/releases/release-notes-4.5.rst). 4.5.0 is dated 28 Oct 2026, 4.5.1 is 17 Dec 2026 — [releases](https://github.com/zephyrproject-rtos/zephyr/releases)
- `trace_viewer.py` (Apache-2.0, no dependencies) holds the CTF decoder and can follow a trace live (`-f`) — [trace_viewer.py](https://github.com/zephyrproject-rtos/zephyr/blob/v4.5.0/scripts/tracing/trace_viewer.py)
- Kconfig backends: UART, USB, POSIX file, RAM, semihosting, ADSP memory window, ITM — [Kconfig](https://github.com/zephyrproject-rtos/zephyr/blob/main/subsys/tracing/Kconfig). The prose docs list fewer (no ITM or semihosting) — [docs](https://docs.zephyrproject.org/latest/services/tracing/index.html). The RAM buffer is read with GDB `dump binary memory` between `ram_tracing_start` and `ram_tracing_end` — [docs](https://docs.zephyrproject.org/latest/services/tracing/index.html)

**barectf, babeltrace2 (CTF tooling)**
- barectf generates C99 tracers that write CTF; made for bare metal — [LTTng blog](https://lttng.org/blog/2014/11/25/tracing-bare-metal-systems). MIT, 3.1.2 on [PyPI](https://pypi.org/project/barectf/); tag from May 2023 — [tags](https://github.com/efficios/barectf/tags); last commit Apr 2026 — [commits](https://github.com/efficios/barectf/commits)
- babeltrace2: MIT, with separately licensed parts (a BSD-4-Clause CRC32, an LGPL list header) — [LICENSE](https://github.com/efficios/babeltrace/blob/master/LICENSE). v2.1.2, 22 Jul 2025 — [releases](https://github.com/efficios/babeltrace/releases)
- Perfetto's list of importable formats (Chrome JSON, Firefox JSON, systrace, perf text, ftrace text, Fuchsia .fxt, pprof, collapsed stacks and more) does not include CTF — [Perfetto other formats](https://github.com/google/perfetto/blob/main/docs/getting-started/other-formats.md)

**Percepio TraceRecorder / Tracealyzer / View**
- TraceRecorder source headers say Apache-2.0, "v4.12.0", copyright 2025 — [trcRecorder.h](https://github.com/percepio/TraceRecorderSource/blob/main/include/trcRecorder.h); tag 2 Nov 2026 — [tags](https://github.com/percepio/TraceRecorderSource/tags)
- Tracealyzer (viewer) is a paid annual subscription; the evaluation licence is time-limited and not for commercial projects; academic licences are free — [Percepio licensing](https://percepio.com/tracealyzer/licensing/)
- Percepio View is free of charge but closed; FreeRTOS and Zephyr; snapshots limited to 16 KB — [traceviewer.io](https://traceviewer.io/get-view/?target=zephyr). Streaming needs the paid Percepio Profile or Tracealyzer; View runs on Windows and Linux — [Zephyr docs](https://docs.zephyrproject.org/latest/services/tracing/index.html)
- Open way out: `trace-recorder-to-ctf` converts streaming-protocol TraceRecorder files to LTTng-shaped CTF for Trace Compass or babeltrace2 — [README](https://github.com/jonlamb-gh/trace-recorder-to-ctf#readme). Last commit 24 Dec 2024 — [commits](https://github.com/jonlamb-gh/trace-recorder-to-ctf/commits). It is listed as MIT — [ecosyste.ms](https://awesome.ecosyste.ms/projects/github.com%2Fjonlamb-gh%2Ftrace-recorder-to-ctf) (secondary source)

**SEGGER SystemView (contrast, not open as a whole)**
- Target source is on GitHub under a permissive one-condition licence (source redistributions keep the notice); V4.12.0, 3 Jun 2026 — [LICENSE.md](https://github.com/SEGGERMicro/SystemView/blob/main/LICENSE.md), [releases](https://github.com/SEGGERMicro/SystemView/releases)
- The host application is free for "educational and non-commercial purposes" and evaluation — [SEGGER news](https://www.segger.com/news/seggers-systemview-now-available-under-friendly-licensing/). Commercial single-user licence from EUR 1,480 — [pricing](https://www.segger.com/purchase/pricing/systemview/)

**ESP-IDF**
- Now organised as `esp_trace` with pluggable encoders and transports; SystemView comes as the `espressif/esp_sysview` dependency, and new formats or transports can be added without modifying IDF — [tracing overview](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/tracing/index.html)
- `app_trace` moves data over JTAG (with OpenOCD) or UART; USB Serial JTAG is a separate transport. Over JTAG data is exposed in 16 KB blocks; the default post-mortem mode overwrites old data — [transports](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/tracing/transports.html)
- Function tracing uses `-finstrument-functions` hooks feeding the same encoder — [function tracing](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/tracing/function-tracing.html)
- `sysviewtrace_proc.py` (Apache-2.0) parses SystemView-format streams in Python and can print JSON (`--to-json`) — [script](https://github.com/espressif/esp-idf/blob/master/tools/esp_app_trace/sysviewtrace_proc.py)
- IDF uses its own FreeRTOS event-ID mapping, so the mapping file must match — [sysview.rst](https://github.com/espressif/esp-idf/blob/master/docs/en/api-guides/tracing/sysview.rst)

**probe-rs / defmt / RTT**
- `probe-rs profile` has `flat` and `callstack` types — [profile.rs](https://github.com/probe-rs/probe-rs/blob/master/probe-rs-tools/src/bin/probe-rs/cmd/profile.rs). Flat methods: halt/read PC/resume, ITM, or DWT_PCSR (the last two Arm only) — [flat.rs](https://github.com/probe-rs/probe-rs/blob/master/probe-rs-tools/src/bin/probe-rs/cmd/profile/flat.rs). Callstack halts, unwinds by DWARF or frame pointers, resumes, and writes Firefox Profiler JSON — [callstack.rs](https://github.com/probe-rs/probe-rs/blob/master/probe-rs-tools/src/bin/probe-rs/cmd/profile/callstack.rs)
- `probe-rs itm` can take ITM/DWT data over SWO or from the on-chip trace buffer (ETB/ETF, usually 4 KiB) through the debug port, needing no trace pins; not all targets have it — [itm.rs](https://github.com/probe-rs/probe-rs/blob/master/probe-rs-tools/src/bin/probe-rs/cmd/itm.rs)
- defmt sends unformatted binary frames for host-side formatting — [defmt book](https://defmt.ferrous-systems.com/); carriers RTT, ITM, semihosting, and a documented JSON schema — [README](https://github.com/knurling-rs/defmt#readme). No timestamp by default; the `timestamp!` macro adds one — [timestamps](https://defmt.ferrous-systems.com/timestamps)

**RTIC Scope**
- Traces RTIC on ARMv7-M through ITM and DWT; the README grants MIT/Apache-2.0 "for non-commercial purposes" and offers alternative licensing for commercial support, which is ambiguous as open source — [README](https://github.com/rtic-scope/cargo-rtic-scope#readme). Dormant: v0.3.3 Jun 2022 — [releases](https://github.com/rtic-scope/cargo-rtic-scope/releases)

**ThreadX, NuttX, micro-ROS**
- TraceX, the Windows viewer, is MIT — [LICENSE](https://github.com/eclipse-threadx/tracex/blob/master/LICENSE.txt), [docs](https://threadx.io/releases/6.5.0/tracex/main/overview-tracex.html); last commit Feb 2024 — [commits](https://github.com/eclipse-threadx/tracex/commits). Its docs say any RTOS may produce the buffer format — [docs](https://threadx.io/releases/6.5.0/tracex/main/chapter1.html) (read as a search extract only)
- `tracex-parser` 3.0.1, MIT, Python library: `parse_tracex_buffer()` returns events and object map — [PyPI](https://pypi.org/project/tracex-parser/)
- NuttX task trace: scheduler-note instrumentation (syscalls and IRQ handlers optional), viewed in Trace Compass with its ftrace extension — [NuttX guide](https://github.com/apache/nuttx/blob/master/Documentation/debugging/tasktraceuser.rst). Perfetto reads ftrace text — [Perfetto other formats](https://github.com/google/perfetto/blob/main/docs/getting-started/other-formats.md)
- ros2_tracing supports only LTTng, hence only Linux — [paper](https://arxiv.org/pdf/2201.00393) (search extract). Nothing specific to micro-ROS was found.

**Converters and recorders that reach Perfetto**
- *Tonbandgeraet*: bare metal and FreeRTOS; streaming and snapshot backends; Rust CLI and in-browser WASM converter. Target code MIT, converters GPL-3.0. Self-described "early development", format may change; multicore untested; stream buffers, task notifications, timers and event groups not traced — [README](https://github.com/schilkp/Tonbandgeraet#readme). Its author says Perfetto cannot show such traces live and forces tracks into a process/thread hierarchy — [README](https://github.com/schilkp/Tonbandgeraet#readme)
- *cubeide-rtos-tracer*: FreeRTOS switch hooks write 32-byte records to a RAM ring of 256 (8,208 bytes). A Python host reads the ring through OpenOCD's Tcl RPC (port 6666) without halting the CPU, marks gaps where records were overwritten, and writes `.pftrace` TrackEvents. Verified on one board, NUCLEO-F401RE with ST-LINK/V2.1 — [IMPLEMENTATION.md](https://github.com/zceemja/cubeide-rtos-tracer/blob/master/IMPLEMENTATION.md). No licence is stated — [repo](https://github.com/zceemja/cubeide-rtos-tracer)
- *rt-perfetto-trace*: FreeRTOS and RT-Thread; Python exporter with no dependencies plus latency, jitter and priority-inversion analysis. Run only on QEMU and the host, never on silicon — [README](https://github.com/yu830/rt-perfetto-trace#readme). GitHub detects no licence — [repo](https://github.com/yu830/rt-perfetto-trace)
- *MRamTrace* (MIT): `-finstrument-functions` into a RAM ring; outputs Chrome JSON for Perfetto, Speedscope, Callgrind, folded stacks — [README](https://github.com/RogerNext/MRamTrace#readme)
- *RTOSTwin*: C SDK and Python CLI; a FreeRTOS scheduler capture on NUCLEO-F401RE decoded 48,460 events in 12 s at 2 Mbaud without loss (own report) — [README](https://github.com/mohammedryn/RTOSTwin#readme). GitHub detects no licence — [repo](https://github.com/mohammedryn/RTOSTwin)
- *SystemView to Perfetto*: MicroEJ's Activity Profiler converts `.SVDat` to Catapult JSON that Perfetto opens; its page states no licence or source location — [MicroEJ docs](https://docs.microej.com/en/latest/ApplicationDeveloperGuide/activityProfiler/index.html)

### Inferences
- For the emulated side, Renode's Perfetto or TraceEvent output is the shortest route to a timeline and should be tried before writing anything. TraceEvent JSON is also easy to parse in JavaScript.
- All reviewed Perfetto recorders for FreeRTOS had 0-6 GitHub stars at the search (Tonbandgeraet's count was not read), so treat them as design references. Code without a licence cannot be copied; the Tonbandgeraet converters are GPL-3.0, which matters if linked in, less so if run as a separate program.
- Zephyr's two Apache-2.0 Python scripts are the most reusable code found: a CTF decoder and a Trace Event exporter with no dependencies.

### Gaps
- No open, standalone `.SVDat`-to-Perfetto converter was found; GitHub search returned none for "systemview perfetto". Searches for "swo", "itm" and "embedded" with Perfetto were cut off by a rate limit.
- Tenstorrent documents a `ctf_to_chrome.py` route, but it is not at that name in Zephyr's `scripts/tracing`.
- Commercial-use terms for Percepio View were not found. The text of SEGGER's Friendly License could not be read.
- No dedicated micro-ROS tracing tool was found. Whether Renode's Perfetto output names RTOS tasks (rather than anonymous stack contexts) is not stated in the docs.

## 2. What do OpenOCD's own profiling features offer on real chips?

### Takeaway
`profile <seconds> <file> [start end]` gives a flat statistical PC histogram in gmon.out. On Cortex-M cores with a working DWT_PCSR it does not halt the CPU; elsewhere it halts and resumes at under 100 samples per second, which disturbs timing.

### Cited Findings
- Up to 1,000,000 samples, gmon.out format, optional address range — [OpenOCD manual source](https://github.com/openocd-org/openocd/blob/master/doc/openocd.texi)
- The manual calls it "non-intrusive" — [manual source](https://github.com/openocd-org/openocd/blob/master/doc/openocd.texi) — but the default implementation halts, reads PC, resumes, then sleeps 10 ms, "i.e. <100 samples/second" — [target.c](https://github.com/openocd-org/openocd/blob/master/src/target/target.c)
- Cortex-M version reads DWT_PCSR in blocks of 1,024 "as fast as we can" on the running core; if PCSR reads 0 it falls back to halting — [cortex_m.c](https://github.com/openocd-org/openocd/blob/master/src/target/cortex_m.c). It is already in v0.12.0 — [v0.12.0 source](https://github.com/openocd-org/openocd/blob/v0.12.0/src/target/cortex_m.c)
- The file holds only histograms: samples are sorted, split where addresses are more than 32 bytes apart, with 2-byte buckets that saturate at 65,535. No call graph and no time order — [target.c](https://github.com/openocd-org/openocd/blob/master/src/target/target.c)
- `tpiu`/`swo` objects: protocol `sync`, `uart` or `manchester`; output to an external capturer, a file or pipe, a TCP port, or the Tcl `trace` command. `-traceclk` is mandatory. `itm port` / `itm ports` enable stimulus ports — [manual source](https://github.com/openocd-org/openocd/blob/master/doc/openocd.texi)
- OpenOCD ships `itmdump`, a simple SWO packet dumper, GPL-3.0-or-later, whose comments name flat PC profiling as a use — [itmdump.c](https://github.com/openocd-org/openocd/blob/master/contrib/itmdump.c)
- ITM is absent on Cortex-M0, M0+ and M23; overflow packets mean the adapter cannot keep up. An example setting samples every 3,072 cycles, about 50 kHz at 168 MHz. Halt-based sampling with GDB and OpenOCD gave about one sample per 50 ms — [Interrupt blog](https://interrupt.nordicsemi.com/blog/profiling-firmware-on-cortex-m)
- Latest full OpenOCD release is still v0.12.0 (Jan 2023); master had commits on 24 Dec 2026 — [releases](https://github.com/openocd-org/openocd/releases), [commits](https://github.com/openocd-org/openocd/commits/master)

### Inferences
- Comparing emulation with a chip: both can be reduced to share of samples or instructions per function. They measure different things: Renode counts executed instructions, PCSR samples time, so flash wait states, bus stalls and sleep appear only on the chip. Differences are the interesting result, not an error.
- For a timeline, gmon.out is unsuitable since order is lost. Reading DWT_PCSR directly over OpenOCD's Tcl port keeps order, though without exact target timestamps.
- On M0-class parts and on targets without their own profiling hook, use halting only for hotspots, never for latency.

### Gaps
- The achieved PCSR sample rate per probe is not documented. RISC-V: no profiling hook appeared in a text search of `riscv.c`, so it should use the default halting method, but other RISC-V files were not checked.

## 3. Which RTOS task-awareness approaches need no instrumentation?

### Takeaway
Three work from ELF symbols alone: walking kernel lists with the CPU stopped, watching writes to the current-task variable with a DWT data trace over SWO, and doing the same watch in an emulator. FreeRTOS and Zephyr need small build-time additions for the full thread list, not trace hooks.

### Cited Findings
- OpenOCD thread awareness (`-rtos auto`) covers eCos, ThreadX, FreeRTOS, ChibiOS, embKernel, MQX, uC/OS-III, NuttX, RIOT, Zephyr, rtkernel and Linux, reading named symbols — [manual source](https://github.com/openocd-org/openocd/blob/master/doc/openocd.texi)
- Current-task symbols from that list: `pxCurrentTCB` (FreeRTOS), `_tx_thread_current_ptr` (ThreadX), `OSTCBCurPtr` (uC/OS-III), `sched_active_pid` (RIOT), `g_readytorun` (NuttX), `_kernel` (Zephyr), `Cyg_Scheduler_Base::current_thread` (eCos), `Rtos::sCurrentTask` (embKernel) — [manual source](https://github.com/openocd-org/openocd/blob/master/doc/openocd.texi)
- Zephyr must be built with `DEBUG_THREAD_INFO`; FreeRTOS may need a helper file — [manual source](https://github.com/openocd-org/openocd/blob/master/doc/openocd.texi). That file (CC0) only supplies `uxTopUsedPriority`, missing from the kernel since V7.5.3 — [FreeRTOS-openocd.c](https://github.com/openocd-org/openocd/blob/master/contrib/rtos-helpers/FreeRTOS-openocd.c)
- pyOCD (Apache-2.0, v0.47.0 Dec 2026) has Python thread readers for FreeRTOS, RTX5, ThreadX, Zephyr and Argon — [pyocd/rtos](https://github.com/pyocd/pyOCD/tree/main/pyocd/rtos), [tags](https://github.com/pyocd/pyOCD/tags)
- Hardware watch: Lauterbach (commercial) documents the generic method: a DWT write breakpoint with data trace on "the address of the variable that holds the currently executing thread ID" yields every task switch over ITM, with run time per task. The DWT can also emit an event on each interrupt entry and exit; it advises switching off other sources to avoid FIFO overflow — [Lauterbach training PDF, pp. 62-64](https://www2.lauterbach.com/pdf/training_cortexm_etm.pdf)
- In Renode, contexts can be separated by stack-pointer tracking, with no RTOS knowledge — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)

### Inferences
- The same watch fits both sides: in emulation, log writes to the current-task symbol with virtual time; on a Cortex-M3/M4/M7-class chip, use one DWT comparator plus exception trace over SWO. Both reduce to "time, task pointer" and "time, exception in/out" events, a good common format for a comparison view.
- Task names come from reading the task control block once per new pointer. If a task is deleted and its memory reused, the pointer is ambiguous.
- Polling the variable over SWD is a fallback where there is no SWO: it gives CPU share per task but misses short switches.
- The method shows which task runs, not why it blocked. Queue and mutex events need instrumentation, or in emulation, function-entry hooks on kernel functions found by symbol.

### Gaps
- No open-source tool was found that packages the DWT watch on `pxCurrentTCB` into a ready task timeline. Orbuculum's handling of DWT data-trace packets was not verified, and its GDB macro list showed no comparator macro.
- Renode's API for watching memory writes was outside this search and not checked.
