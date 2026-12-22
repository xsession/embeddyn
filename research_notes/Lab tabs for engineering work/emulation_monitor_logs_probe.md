# Emulation, Monitor, Logs and Debug probe tabs: what would make bring-up, reverse engineering and regression testing faster

Research date: 2026-12-22. "Exists" claims come from reading the repository (paths given); nothing was run, no hardware was touched. Effort (S = days, M = 1-3 weeks, L = more than 3 weeks) and priority are the researcher's estimates, not sourced. Many web pages were read through a summarising fetch tool, so check exact figures at the link before quoting them.

## What do the four tabs do today, and what should each gain?

### Takeaway
The parts underneath are strong (Renode fork with reverse execution, coverage and Perfetto profiling; OpenOCD fork with RTT, SWO, PC profiling, vector catch), but the tabs mostly expose raw command buttons and line logs. The best value is wiring: variables by name into Monitor, a fault report, one shared time axis, and Renode's test, trace and rewind functions as buttons.

### Cited Findings

**Emulation tab today**
- Starts Renode (.resc, or .repl + firmware), OpenOCD (config script) or a native program; stores stdout/stderr as logs; has a session table with Stop. Raw binaries always load at 0x0. The process gets no stdin pipe, so the tab cannot send Renode monitor commands. — `embeddyn/local/emulation.py`, `embeddyn/mechatronics/gui/static/studio.js` (`startSession`)
- Separate from this tab, the Lab already has: "+ Emulation" (Renode as a schematic part, with variables, pins, consoles as signals), time cursor and replay of a finished co-simulation, signal and bus-frame fault injection, golden waveforms and scenario matrix (`mechatronics verify`), protocol analyzer with pcap/candump import and replay. Do not re-propose these. — `docs/reference/lab.md`, `docs/reference/faults.md`, `docs/reference/verification.md`, `embeddyn/mechatronics/comms/captures.py`
- The agent kit already has headless Renode runs, PC sampling for hot spots, SFR coverage of a platform, and step-by-step trace comparison, but as agent tools, not in the tab. — `embeddyn/agents/mcu_emu/tools.py`
- Known gap: no checkpoint/restore through External Control. — `docs/reference/renode.md` (Limits), `docs/project/roadmap.md` (R1, item 10)
- Known gap: run comparison in the GUI, `doctor`, HIL with real hardware. — `docs/project/roadmap.md` (items 14, 15)

**Monitor tab today**
- Time, scope, bar, histogram, spectrum and logic views; safe filter expressions; JSON filter pipeline; point injection. Input is HTTP POST or specially formatted output lines (`Embeddyn:name=value`). — `docs/OBSERVABILITY.md`, `embeddyn/local/telemetry.py`
- Redraws by polling once per second; time axis is wall clock; channels are typed by hand; no zoom, cursors, trigger, export or second session overlay in the code read. — `studio.js` (`startPlotLoop`, `refreshPlot`, `drawAxisLabels`)
- Points without their own timestamp get host arrival time, not target or virtual time. — `embeddyn/local/telemetry.py` (`parse_telemetry_line`)
- There is no path from RTT, SWO or live memory reads to this tab. (Repository search for RTT/SWO/ITM finds only the OpenOCD side.)

**Logs tab today**
- Filter by session, level, source, text; manual Refresh; CSV export. No live tail, no jump to a plot time, no address decoding. — `studio.js` (`refreshLogs`, `exportLogs`)

**Debug probe tab (OpenOCD Studio) today**
- Session setup, probe detection and chip identification, run control, breakpoints/watchpoints, memory, registers, flash, SVD register view (one register read at a time), RTT setup and TCP stream start, semihosting, RTOS type configuration, command library, project importers, Open in VS Code. — `externals/openocd/gui/README.md`, `externals/openocd/gui/src/components/*.tsx`
- RTT data is only offered as a TCP port: the page shows command replies, not the stream. — `RttTracePage.tsx`
- No ELF symbols, no fault decoding, no core dump, no periodic refresh (no `setInterval` in `gui/src` or `gui/server`).
- The forked VS Code extension already has Live Watch, live plots, SWO decoding and RTT (text, binary, graph), and `rtos-views` shows RTOS threads. — `externals/openocd/externals/cortex-debug/README.md`, `externals/openocd/externals/rtos-views/README.md`. So the gap is the Lab, not the whole product.

**Probable defects found while reading (not run; cheap to fix first)**
- Monitor query sorts oldest first and then applies the limit (`ORDER BY ts LIMIT ?`, 100000 from the UI): a window with more points drops the newest ones. — `embeddyn/local/store.py` line 591
- All stderr lines are stored as ERROR, whatever they say. — `embeddyn/local/emulation.py` (`start`)
- Command library entry `profile 0x00000000 0x00001000` does not match OpenOCD's syntax `profile seconds filename [start end]`. — `externals/openocd/gui/src/data/commandLibrary.ts` line 87; `externals/openocd/src/target/target.c` line 6620
- Default trace command `tpiu config internal uart off 2000000` lacks the output argument (`internal (<filename> | <:port> | -)`), so by the parser it should be rejected; `tpiu config` itself is also marked deprecated in the fork. — `RttTracePage.tsx`; `externals/openocd/src/target/arm_tpiu_swo.c`

### Inferences

**Emulation: proposed improvements**

| # | Improvement | Task it speeds up | Today -> missing | Effort | Depends on / licence |
|---|---|---|---|---|---|
| E1 | Monitor console and controls (pause, reset, load address, GDB port, virtual time) on a session | Bring-up in emulation, RE | Log only -> stdin or monitor socket, a few buttons | S | Renode (MIT) |
| E2 | "Rewind" switch: `reverseExecMode true` + GDB server + ready VS Code attach | Finding what corrupted a value; crashes seen too late | In the Renode fork's source, not in the tab -> switch, snapshot list, single-core warning | S-M | Renode; single core only |
| E3 | Trace and coverage run: tick a box, get LCOV line coverage and a Perfetto profile | "Did the test reach this code?", hot spots, RE of unknown images | Tools exist in the fork -> run option, result page, source view | M | `execution_tracer_reader.py`; ELF with DWARF for lines |
| E4 | "Save as test": turn a session (firmware, console lines, input, expected output) into a `.robot` file; run it; show pass/fail and failure snapshot; write a CI workflow | Regression testing | Scenario/golden checks for co-simulation -> firmware-level tests | M | Robot Framework (Apache-2.0), Renode test tools |
| E5 | Emulator versus hardware: same ELF on both, compare registers/variables/console at checkpoints, first difference shown | Trusting the emulator; model bugs | Trace compare tool and Renode's `gdb_compare` -> UI, checkpoint mode instead of every instruction | M-L | probe + GDB; timing will differ |
| E6 | Peripheral-access log as a table (PC, register name, value), "unmodelled register" list | RE; finishing a chip model | SFR coverage agent tool -> live view | S-M | Renode `LogPeripheralAccess` |
| E7 | Fuzz a console/bus input with AFL++ | Parser robustness, security RE | Nothing -> a guided job | L | AFL++ fork; experimental, do last |

**Monitor: proposed improvements**

| # | Improvement | Task | Today -> missing | Effort | Depends on / licence |
|---|---|---|---|---|---|
| M1 | Variable watch from the ELF: pick globals by name, sample over the running OpenOCD (non-halting memory reads) or Renode, plot, and write back | Tuning, sensor checks, "is this value sane?" | ELF variable list exists in "+ Emulation" -> same picker for a probe | M | OpenOCD Tcl `read_memory`; target with background access |
| M2 | RTT and SWO as Monitor channels (binary or text) | Faster signals without halting | TCP stream only -> reader, channel format | M | Firmware must include RTT; SWO needs the pin and a supporting probe |
| M3 | Real plot tools: zoom/pan, two cursors with delta, trigger with pre-trigger, channel tick list, fix the limit bug, stream instead of poll | All measurement | -> UI work | M | none |
| M4 | Session overlay and difference (run A vs B, emulator vs board) with time alignment | Regression, tuning | Roadmap item 14 open -> overlay | M | `digital_twin/analytics.py` already computes MAE/RMSE |
| M5 | Import .sr/VCD/CSV captures; export MCAP and CSV | Combining with a logic analyser and other tools | pcap/candump only -> importers | M | MCAP (MIT per existing repo notes); call sigrok-cli (GPL) as a separate program |

**Logs: proposed improvements**

| # | Improvement | Task | Today -> missing | Effort | Depends on / licence |
|---|---|---|---|---|---|
| L1 | One timeline: logs, telemetry, analyzer frames and digital edges on one axis; click a log line, all views move there | Cause and effect across firmware and wires | Time cursor exists in Design only -> shared cursor, clock mapping (virtual, target, host) | L (S-M for logs + telemetry only) | M5 for outside captures |
| L2 | Live tail, colour/level parsing, sensible stderr level, bookmarks, "first error", diff of two logs | Daily use | Manual refresh -> UI | S | none |
| L3 | Address decoding: any PC/LR in a line becomes function, file and line; recognise Cortex-M fault dumps and Zephyr/FreeRTOS/ESP panics | Crash triage from a serial log | Nothing -> addr2line with the session's ELF | S-M | GNU addr2line/llvm-symbolizer |
| L4 | Export to Perfetto (Chrome JSON or protobuf) and open it | RTOS timing, long traces | Nothing -> converter | S-M | Perfetto UI; no upload when posted locally |
| L5 | Binary/deferred logs: defmt and Zephyr dictionary decoding | Low-overhead logging | Nothing -> run decoder with ELF | M | defmt MIT/Apache-2.0 |

**Debug probe: proposed improvements**

| # | Improvement | Task | Today -> missing | Effort | Depends on / licence |
|---|---|---|---|---|---|
| P1 | "Why did it crash?": halt, read CFSR/HFSR/MMFAR/BFAR and the stacked frame, explain in words, map PC to source, copy as report; one switch for vector catch | Hard faults | Raw registers -> decoder | S-M | Cortex-M first; other cores need own tables |
| P2 | Post-mortem file: save RAM + registers + ELF hash, reopen later in GDB; read Zephyr dumps | Rare field bugs, sharing with a colleague | `dump_image` only -> bundle + loader | M | CrashDebug or Zephyr's scripts; or load RAM into Renode |
| P3 | Live RTT pane with automatic control-block address from the ELF | Logging without a UART | TCP only -> stream viewer | S-M | M2 shares the reader |
| P4 | Stack and heap page: painted-stack or zero-count high-water mark per task, free heap | Stack sizing, RAM budget | `rtos-views` in VS Code -> Lab view, bare-metal main stack too | M | needs ELF symbols/linker names |
| P5 | Profile button: PC sampling -> function table; DWT/ITM sampling when SWO exists | Hot spots | Wrong library entry -> correct command, gmon/ITM reader | S | default OpenOCD profiling halts the core repeatedly: warn |
| P6 | SVD snapshots: read a whole peripheral, compare to reset values, to an earlier snapshot or to Renode | "Why is this peripheral silent?", RE | One register at a time -> bulk read, diff | S-M | skip registers whose read has side effects (SVD `readAction`) |
| P7 | Bring-up checklist run: power/ID, clock registers, flash verify, RAM test, pins, console; saved as a report | Prototype boards, production sample checks | Pieces exist (identify, verify) -> guided run | M | read-only steps first, writes only after a confirmation |

**Suggested order (researcher's judgement):** fix the four defects; P1 + L3 (same decoder); M1; P3/M2; E1 + E2; L2 + M3; E3; E4; P6; M4; L1; the rest. The first three cost least and answer the two commonest questions: "why did it crash?" and "what is this value doing?".

### Gaps
- None of the "probable defects" was reproduced; they come from code reading.
- Whether the locally built Renode includes and passes the reverse-execution and Perfetto features was not tested (the sources and Robot tests are in `externals/renode`).
- Effort figures have no external basis.

## Live variable watch and trace: which gives the most value over cheap probes?

### Takeaway
Polling variables by ELF name over plain SWD comes first: no firmware change, no extra pin, works on ST-LINK/CMSIS-DAP. RTT comes second (needs firmware support, much faster). SWO is a useful extra for exception timing and PC sampling. ETM needs special hardware and is not worth building now.

### Cited Findings
- STM32CubeMonitor: up to 1000 Hz for one variable, bandwidth shared between variables; snapshot mode is faster but needs instrumented firmware and is intrusive. — [ST wiki, acquisition speed](https://wiki.st.com/stm32mcu/wiki/STM32CubeMonitor:How_to_optimize_acquisition_speed); [ST wiki, snapshot mode](https://wiki.st.com/stm32mcu/wiki/STM32CubeMonitor:How_to_perform_an_acquisition_in_snapshot_mode) (from search extracts)
- MCUViewer reads variables from RAM over SWDIO/SWCLK/GND, with a ceiling around 1 kHz; its trace viewer needs the SWO pin. — [STMViewer repository](https://github.com/klonyyy/STMViewer); [Interrupt article](https://interrupt.memfault.com/blog/stm-viewer-debug) (search extracts; older version of the tool)
- MCUViewer is no longer an open-source base: from v1.2.0 it is "transitioning to closed source", published source stays at 1.1.0, and the free mode is limited to five recorder variables and five trace channels. — [MCUViewer releases](https://www.github.com/klonyyy/MCUViewer/releases)
- RTT: vendor figures of about 500 kB/s on regular J-Links and over 2 MB/s in tuned setups; about 500 bytes ROM and 24 bytes fixed RAM plus buffers; no extra pin, no halt. — [SEGGER RTT](https://www.segger.com/products/debug-probes/j-link/technology/about-real-time-transfer/) (vendor claim, J-Link only)
- OpenOCD polls RTT every 100 ms by default; the cortex-debug wiki finds 10 ms a better compromise. — [cortex-debug wiki, RTT](https://github.com/Marus/cortex-debug/wiki/SEGGER-RTT-support) (search extract)
- With OpenOCD the user must start RTT after the firmware has initialised the control block, which mcu-debug calls "not very IDE friendly"; it polls through GDB memory reads instead, at 10 ms. — [mcu-debug built-in RTT](https://mcu-debug.github.io/mcu-debug/docs/tracing/builtin-rtt)
- SWO on ST-LINK/V2: about 8 kSamples/s of uint8 is the highest stable rate reported. — [cortex-debug wiki, SWO](https://github.com/Marus/cortex-debug/wiki/SWO-Output) (undated)
- SWO trace speed: ST-LINK/V2 up to 2 MHz, V3 nominally 24 MHz. — [STMViewer repository](https://github.com/klonyyy/STMViewer) (search extract)
- Orbuculum (BSD-3-Clause, V2.2.0) takes SWO from OpenOCD over TCP, J-Link, Black Magic Probe or a plain USB serial adapter; `orbtop` shows PC sampling as a live function table, `orbmortem` needs parallel trace. — [Orbuculum](https://github.com/mubes/orbuculum); [licence](https://raw.githubusercontent.com/mubes/orbuculum/main/LICENSE)
- SystemView: free for non-commercial use, commercial use needs a (perpetual) licence. — [SEGGER pricing](https://www.segger.com/purchase/pricing/systemview/); [SEGGER licensing news](https://www.segger.com/news/seggers-systemview-now-available-under-friendly-licensing/)
- Tracealyzer: annual subscription, time-limited evaluation, free academic licence. — [Percepio licensing](https://percepio.com/tracealyzer/licensing/)
- defmt sends string indexes and raw arguments, with formatting done on the host from the ELF; transports for RTT, ITM and semihosting; MIT or Apache-2.0. — [defmt](https://github.com/knurling-rs/defmt)

### Inferences
- M1 before M2: the polled approach covers slow control values, states and counters with an unmodified firmware image, which also suits reverse engineering (raw addresses instead of names).
- The ELF is the key input: it gives variable addresses and the RTT control block address (`_SEGGER_RTT`), which removes the manual address fields in `RttTracePage.tsx`.
- Show the achieved sample rate and dropped samples on the plot; otherwise a 1 kHz limit silently produces aliased curves.
- Several reads in one poll are not taken at the same instant; mark multi-variable plots accordingly.
- Integrate Orbuculum or `contrib/itmdump.c` as separate processes rather than writing an ITM decoder first. Export for SystemView/Tracealyzer has lower value because of their licences; Perfetto export (L4) covers the need.

### Gaps
- No measured OpenOCD throughput found for ST-LINK or CMSIS-DAP; a short benchmark on the user's probes would decide the default rates.
- Ozone and probe-rs were not studied in detail (probe-rs only as defmt's host tool). SystemView overhead per event not found.

## Fault analysis: hard faults, core dumps, stack and heap, RTOS awareness

### Takeaway
Fault decoding is a fixed, well-documented procedure that embeddyn does not automate anywhere, so it is the cheapest high-value feature. Core dumps should reuse the existing formats.

### Cited Findings
- Manual procedure: read CFSR (0xE000ED28), HFSR (0xE000ED2C), then MMFAR/BFAR (0xE000ED34/38) if their valid bits are set; choose MSP or PSP from bit 2 of EXC_RETURN; read the eight stacked words; map the PC to source. — [Interrupt, Cortex-M hard fault](https://interrupt.nordicsemi.com/blog/cortex-m-hardfault-debug) (the Memfault blog now redirects to this Nordic address)
- Traps to handle: imprecise bus faults make the stacked PC misleading (on M3/M4 write buffering can be turned off through ACTLR, not on M7); CFSR bits stay set until cleared or reset; a stacking error makes the frame invalid. — [same article](https://interrupt.nordicsemi.com/blog/cortex-m-hardfault-debug)
- Repository: no occurrence of CFSR/HardFault decoding in `embeddyn/`, `docs/`, `tests/` or the Studio's sources; OpenOCD's `cortex_m vector_catch` is available but not offered in the Studio. — `externals/openocd/src/target/cortex_m.c`
- Zephyr core dumps: logging, UDP, flash-partition backends; MIN, THREADS or LINKER_RAM content; optional CRC; host scripts turn a serial log into a binary and serve it to GDB. — [Zephyr core dump](https://docs.zephyrproject.org/latest/services/debugging/coredump.html)
- CrashDebug serves a dump plus ELF to GDB as a remote stub; accepts CrashCatcher hex/binary dumps and a plain GDB register + memory log, so a dump can be taken from a halted board with no firmware change. — [CrashDebug README](https://raw.githubusercontent.com/adamgreen/CrashDebug/master/README.creole)
- CrashCatcher supports ARMv6-M and ARMv7-M officially; use on ARMv8-M is reported. — [CrashCatcher](https://github.com/MamMark/CrashCatcher) (search extract)
- Percepio's crash feature is built on CrashCatcher. — [Percepio Detect 2025.2](https://percepio.com/from-crashes-to-clarity-whats-new-in-percepio-detect-2025-2/) (vendor, 2025)
- `rtos-views` in the fork already estimates peak stack for one runtime by counting untouched zero bytes. — `externals/openocd/externals/rtos-views/README.md` (Ada section)
- In a survey of IoT developers, firmware exception issues were rated the most severe device-related bugs. — [Makhshari and Mesbah, ICSE 2021](https://people.ece.ubc.ca/amesbah/resources/papers/iot-icse21.pdf)

### Inferences
- One fault decoder (Python or TypeScript, table-driven) can serve three places: a halted board (P1), a pasted serial log (L3) and a Renode session. The report should always state its confidence: "imprecise: the PC is after the faulty store".
- Loading a RAM dump and registers into Renode would allow continuing from a field crash in emulation. This is attractive but peripherals' state is missing, so offer it as an experiment, not as a faithful replay.
- Memfault-style fleet services are out of scope for a local tool; the dump formats are the useful part.
- dsPIC, C2000 and AVR have different trap registers. Start with Cortex-M and leave a per-core table, since the fork supports those cores too.

### Gaps
- CrashDebug's licence was not stated in the page read; check it before bundling.
- FreeRTOS high-water-mark functions and heap walkers were not looked up; heap views need allocator-specific code.
- Memfault's own documentation was not read.

## Logs, telemetry and logic captures on one time axis

### Takeaway
Use one internal event model with an explicit clock per source, MCAP as the archive format (already chosen in the repository's own research) and Perfetto as an export for RTOS and trace viewing. The hard part is aligning clocks, not drawing.

### Cited Findings
- Perfetto's UI opens Chrome JSON (slices, instants, counters), Fuchsia .fxt, strace, ftrace text, pprof, collapsed stacks and archives that merge several traces on one timeline; CTF is not listed. For custom data it recommends its TrackEvent protobuf. — [Perfetto, other formats](https://raw.githubusercontent.com/google/perfetto/main/docs/getting-started/other-formats.md)
- A page can hand a trace to ui.perfetto.dev with `postMessage`; it is documented as client-only, with nothing sent to a server. — [Perfetto deep linking](https://perfetto.dev/docs/visualization/deep-linking-to-perfetto-ui)
- Renode's guest profiler already writes Perfetto and collapsed-stack output, and a Trace Event profiler was added. — `externals/renode/CHANGELOG.rst`; `externals/renode/src/Infrastructure/src/Emulator/Peripherals/Peripherals/CPU/GuestProfiling/`
- Zephyr's CTF traces are normally read with babeltrace or Trace Compass. — [Zephyr tracing](https://docs.zephyrproject.org/latest/services/tracing/index.html); [Espressif article, 2024](https://developer.espressif.com/blog/2024/11/zephyr-tracing-and-profiling/)
- PlotJuggler 3.17.1 (May 2026) added a serial-port streamer; 3.17.2 (May 2026) reworked its Foxglove/WebSocket bridge; it reads MCAP. — [PlotJuggler changelog](https://docs.ros.org/en/humble/p/plotjuggler/__CHANGELOG.html); [PlotJuggler 3.6 post](https://discourse.openrobotics.org/t/plotjuggler-3-6-is-out-get-it-in-a-snap/26907)
- libsigrok's last official release found is 0.5.2 (December 2019); activity in 2026 is packaging and forks. — [Debian tracker](https://tracker.debian.org/pkg/libsigrok); [Wikipedia](https://en.wikipedia.org/wiki/Sigrok); [Glasgow fork](https://codeberg.org/GlasgowEmbedded/libsigrok)
- The repository's earlier research recommends one MCAP file per run in simulation time, and advises against the Foxglove app (closed source). — `docs/project/research/integration-candidates.md`. It is not implemented (no MCAP code found in `embeddyn/`).
- "There is no universal tool that receives log data from all types of devices"; developers fall back on serial prints per device or Wireshark. — [ICSE 2021 study](https://people.ece.ubc.ca/amesbah/resources/papers/iot-icse21.pdf)

### Inferences
- Give each stored point three things: source clock name, source time, host arrival time. Then fit offset and drift per source. A shared GPIO edge or a CAN frame seen by both sides is a practical sync mark (the roadmap already lists clock-drift estimation as missing, item 17).
- Host arrival time alone is too coarse to order fast events: OpenOCD's 100 ms default RTT polling already exceeds most RTOS task periods. The UI should say which clock is shown.
- Logic captures: import files first. Driving analysers directly would mean depending on a slow-moving GPL library.
- OpenTelemetry solves distributed services, not this problem; low priority.

### Gaps
- sigrok `.sr` format details and DSView's status were not found. PlotJuggler's licence was not confirmed in this session (the repository's notes say MPL-2.0 from background knowledge).
- No OpenTelemetry source was read; the low priority is a judgement.

## Emulation in CI, record/replay, reverse debugging, coverage, fault injection, fuzzing, comparison with hardware

### Takeaway
Reverse execution, coverage without instrumentation, profiling and failure snapshots already exist in Renode and in the fork's source. The Lab should surface them. Fuzzing is real but should come last, because results depend on model fidelity.

### Cited Findings
- Reverse execution (announced 4 December 2025): `reverseExecMode true` takes a snapshot every 200 ms by default; GDB `reverse-step`, `reverse-stepi`, `reverse-continue`; single-core machines only, and the platform must be serialisable. — [Antmicro](https://antmicro.com/blog/2025/12/initial-support-for-reverse-execution-in-renode/); [Renode GDB docs](https://renode.readthedocs.io/en/latest/debugging/gdb.html)
- The fork carries it: `ReverseExecModeCommand.cs`, `AutoSaveCommand.cs`, `tests/unit-tests/gdb/gdb_reverse_execution.robot`. — `externals/renode`
- Shared snapshots only rewind when placed at the path where they were made. — [Antmicro](https://antmicro.com/blog/2025/12/initial-support-for-reverse-execution-in-renode/)
- Line coverage from unmodified binaries with `cpu CreateExecutionTracing`, output in LCOV format; needs DWARF; optimised builds give imprecise results. — [Renode coverage docs](https://renode.readthedocs.io/en/latest/execution-tracing/coverage-report.html); [Antmicro 2024](https://antmicro.com/blog/2024/02/introducing-code-coverage-reporting-in-renode/) (search extracts)
- Trace add-ons: memory accesses, register values; peripheral access log with PC, register name and value. — [Renode execution tracing](https://renode.readthedocs.io/en/latest/execution-tracing/execution-tracing.html)
- `renode-test` writes `robot_output.xml`, `log.html`, `report.html`; with `RENODE_CI_MODE=YES` it saves a snapshot of every failed test; `-j` runs files in parallel. — [Renode testing](https://renode.readthedocs.io/en/latest/introduction/testing.html)
- A GitHub Action for Renode tests exists. — [Antmicro, October 2024](https://antmicro.com/blog/2024/10/renode-github-action-for-automated-testing-in-simulation)
- Renode ships `gdb_compare`, which steps Renode and a reference GDB server (hardware or another simulator) and compares registers after each instruction. — `externals/renode/tools/gdb_compare/README.md`
- Fuzzing: Antmicro's AFL++ integration runs an unmodified Zephyr binary with UART input, without changes to Renode; it needs their AFL++ fork, and by default resets only after a failure. — [Zephyr project blog](https://www.zephyrproject.org/fuzzing-zephyr-with-afl-and-renode/) (October 2023: older)
- Fuzzware reported up to 3.25 times the coverage of earlier tools and 15 new bugs, 12 with CVEs. — [USENIX Security 2022](https://www.usenix.org/node/277253) (older)
- Sober counterweight: of 4,571 validated Cortex-M firmware samples, only 34.5 % could be fuzzed by at least one of the 24 tools studied, average code coverage was 10 %, and there were many false crashes and hangs. Low-fidelity peripheral models are named as a frequent cause of false crashes. — [Li et al., arXiv 2609.38872, September 2026](https://arxiv.org/pdf/2609.38872) (black-box firmware, automatic models: harsher than a project with source and hand-made models)

### Inferences
- The failure snapshot plus reverse execution is the strongest combination: a CI failure can be opened in the Lab and run backwards. Because snapshots are path-bound, the Lab must restore them to the original path.
- embeddyn's data-sheet-based chip models put it in a better position than the heuristic tools in the 2026 study, but every crash found in emulation should carry the label "confirm on hardware", with E5 as the tool to do so.
- For E5, compare at named points (function entry, console line, variable change), not per instruction: interrupts and wait states differ, so instruction-level comparison only suits interrupt-free code.
- Existing `faults:` definitions could be reused by E4 so that one test runs normal and with a stuck sensor.
- Reverse execution of a full co-simulation is out of reach for now: Renode would rewind, but ngspice/MuJoCo would not follow, and External Control has no snapshot command (`docs/reference/renode.md`). Offer E2 for firmware-only sessions.

### Gaps
- No overhead figures found for Renode snapshots or tracing. No JUnit output documented for `renode-test`; a converter from `robot_output.xml` may be needed.
- Renode's own event recording/replay was not documented in the pages read.
- No current (2025-2026) Renode-specific fuzzing results found.

## What do studies say about where embedded debugging time goes?

### Takeaway
Reliable recent numbers are scarce. The evidence that exists says that locating the cause, not fixing it, takes the time; that hardware-configuration bugs are the ones people fail to fix; and that dependence on the physical device and poor visibility are the main obstacles.

### Cited Findings
- Controlled study, 14 programmers, seven bugs in RTOS code: locating was rated as hard as or harder than fixing in 30 of 32 forms (93.75 %); 30 of 47 attempts located the bug. — [Arafa et al., arXiv 1704.03397](https://ar5iv.labs.arxiv.org/html/1704.03397) (2017; small sample, intermediate programmers, ColdFire board)
- In that study, a wrong baud rate was located by 36 % and fixed by 21 % of 14 people, with 46 minutes on average; a wrong timer register value was located by 43 % and fixed by 14 % of 7. Memory leaks went better on average. — [same study](https://ar5iv.labs.arxiv.org/html/1704.03397)
- Successful attempts had fewer switches between activities (27 against 43), and in 16 of 18 the unmodified program was compiled and run first. — [same study](https://ar5iv.labs.arxiv.org/html/1704.03397)
- IoT study (5,565 bug reports from 91 projects, interviews, survey): 74 % of respondents rely on access to the real device to test and debug; half call fault localisation a barrier; timing faults are an important root cause of hardware, connectivity and messaging bugs; only 5 % test fully automatically. — [Makhshari and Mesbah, ICSE 2021](https://people.ece.ubc.ca/amesbah/resources/papers/iot-icse21.pdf) (IoT, not only firmware)
- 2015 Embedded Market Study: after detailed design, debugging takes most of developers' time; debugging tools were the most wanted improvement (about 18 %, down from 29 % five years before). — [eeNews Europe, June 2015](https://www.eenewseurope.com/en/embedded-development-survey-reveals-trends-concerns-for-engineers/) (old)
- Figures such as "40 %", "over 50 %" or "50-90 % of the time" circulate, but come from vendors or unsourced articles. — [Design News](https://www.designnews.com/electronics/defining-right-debugging-mindset-faults-errors-and-bugs); [Electronic Design](https://www.electronicdesign.com/technologies/embedded/article/21768440/debugging-survey-says-what-works-what-doesnt); [IAR marketing page](https://www.qt.io/development/iar-embedded-tools/debugging-and-trace). Do not quote these as facts.

### Inferences
- The baud-rate and timer results support P6 (peripheral snapshot with a comparison to reset values, a known-good board or Renode) and a computed "actual baud rate / timer period" from clock registers. This would be a distinctive feature, since embeddyn also holds the pin plan and chip models. Effort M per chip family, because clock trees differ.
- Fewer activity switches in successful attempts is a (weak, correlational) argument for the shared timeline and for keeping values, logs and faults in one place.
- "Run the unmodified program first" suggests a "known-good" button: store the last working image with its log and telemetry, and compare the present run with it (M4 + L2).

### Gaps
- No embedded market study from 2025 or 2026 with a debugging-time percentage was found. JetBrains' 2025 embedded report was found but not read in full.
- No study was found that measures time saved by RTT, live watch, reverse debugging or fault decoders. The value ranking here is engineering judgement.
