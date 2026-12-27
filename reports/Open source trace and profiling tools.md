# Flame graphs first, Perfetto needs our timestamps

Build a flame graph into the Performance tab first: Renode already writes the call stacks, and speedscope (MIT) can show them offline. In our own test those stacks added up to 77,394 instructions against 77,396 counted by the Lab ([local check][lc]). Perfetto is the best open-source timeline viewer to integrate, but **not with the file Renode writes for it**. Renode's profilers count time as executed instructions and leave out sleep, so one simulated second of our test firmware shrank to 774 µs. The Lab has to write its own Perfetto file, stamped with the machine's virtual time. For the mental map, no ready-made tool that we found overlays emulated-firmware execution on a code map, so improve the existing treemap with ideas from other tools: callers left and callees right, folder-to-folder call counts, and run-against-run comparison. For performance in cycles, small open cycle tables for Cortex-M can turn the exact counts into a labelled estimate. Only the Renode results and one llvm-mca trial were run here; everything else comes from documentation or source code. The GPL and unlicensed projects below are safe as file-export targets or design references, not as code to copy into embeddyn, which is Apache-2.0.

## Perfetto, speedscope and two cycle tables earn a place

The candidates divide by the question they answer. The heat map says *where* instructions go. A flame graph adds *through which calls*, a timeline adds *when*, and a cycle table approximates *how long on a chip*. "Activity" is the latest release or commit seen on 25 December 2026.

| Tool | Licence | Activity | What it would give | Verdict |
|---|---|---|---|---|
| [Renode guest profiler](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html) | MIT | 1.17.1, Nov 2026 | Exact instructions per call stack, from unmodified firmware | **Integrate** collapsed stacks; **skip** its Perfetto and Trace Event files as a timeline |
| [speedscope](https://github.com/jlfwong/speedscope) | MIT | 1.25.0, Dec 2025; commit May 2026 | Offline flame graph with a callers/callees view | **Integrate** |
| [Perfetto UI](https://github.com/google/perfetto) | Apache-2.0 | v60.0, Dec 2026 | Timeline of interrupts, tasks and counters; SQL queries | **Integrate**, with our own trace |
| [mcu-bench](https://github.com/sfwa/mcu-bench) | MIT | Dec 2026 | Cycle tables with bounds for Cortex-M4F and M7 | **Integrate** the table, after checking it |
| [cortex-cycle-budget](https://github.com/embedded-pro/cortex-cycle-budget) | Apache-2.0 | Dec 2026, 0 stars | Min/max cycles for M0, M4, M7, M33; interrupt entry and exit | **Integrate** the table, after checking it |
| [KCachegrind](https://github.com/KDE/kcachegrind) | GPL | v26.12.0, Dec 2026 | Desktop call graph, treemap, annotated source | **Export to** (callgrind text) |
| [gprof2dot](https://github.com/jrfonseca/gprof2dot) | LGPL-3.0 | Dec 2026 | Heat-coloured call graph, comparison of two graphs | **Export to** (same file) |
| [gcovr](https://github.com/gcovr/gcovr), [LCOV](https://github.com/linux-test-project/lcov), [Coverview](https://github.com/antmicro/coverview) | BSD-3 / GPL-2.0 / Apache-2.0 | Oct-Dec 2026 | Coverage reports | **Export to** (LCOV text); reading it with gcovr is unconfirmed |
| [CodeCharta](https://github.com/MaibornWolff/codecharta) | BSD-3 | Dec 2026 | 3D treemap, change coupling, two-version delta | **Export to** (CSV); **copy** the delta colours |
| [d3-hierarchy](https://github.com/d3/d3-hierarchy) | ISC-style | 3.1.3, Nov 2026 | Icicle and treemap layouts | **Integrate** if an icicle view is added |
| [elkjs](https://github.com/kieler/elkjs) | EPL-2.0 | 0.12.2, Nov 2026 | Layered layout for a call neighbourhood | **Skip for now**; two columns need no layout engine |
| [code_tograph](https://github.com/Gavin-Dementia/code_tograph) | MIT | v0.3.5, Dec 2026 | Callers/callees columns, folder call counts, cycle marks | **Copy the idea** |
| [puncover](https://github.com/HBehrens/puncover) | MIT | 0.8.0, Apr 2026 | Flash, RAM and stack per folder and function | **Copy the idea** |
| [QEMU plugins](https://www.qemu.org/docs/master/about/emulation.html) | GPL-2.0-or-later | v11.2.0, Dec 2026 | Hot memory pages; register accesses by code address | **Copy the idea** only |
| [FlameScope](https://github.com/Netflix/flamescope) | Apache-2.0 | dormant since 2022 | Pick a time range, see its flame graph | **Copy the idea** |
| [Lighthouse](https://github.com/gaasedelen/lighthouse) | MIT | Feb 2024 | "Ran in A but not in B" | **Copy the idea** |
| [Firefox Profiler](https://github.com/firefox-devtools/profiler) | MPL-2.0 | Dec 2026 | Capable timeline, but no prebuilt bundle found | **Skip**; Perfetto covers it |
| [Trace Compass server](https://github.com/eclipse-tracecompass-incubator/org.eclipse.tracecompass.incubator) | EPL-2.0 (main project) | Dec 2026 | Trace analysis on a server of about 100 MB | **Skip** |
| [Tracy](https://github.com/wolfpld/tracy) | BSD-3 | 0.15.1, Dec 2026 | Fast viewer that needs converted files | **Skip** |
| [llvm-mca](https://llvm.org/docs/CommandGuide/llvm-mca.html) | Apache-2.0 with LLVM exceptions | 23.1.8, Dec 2026 | Pipeline estimates for M3 to M85 | **Skip**; wrong on push/pop, no M0 |
| [Sourcetrail fork](https://github.com/petermost/Sourcetrail), [CodeCompass](https://github.com/Ericsson/CodeCompass) | GPL-3.0 | Dec / Nov 2026 | Source explorers (desktop app; heavy server) | **Skip** |
| [Zephyr tracing scripts](https://github.com/zephyrproject-rtos/zephyr/blob/v4.5.0/scripts/tracing/ctf2perfetto.py) | Apache-2.0 | new in 4.5, Oct 2026 | Zephyr trace to Perfetto-readable JSON | **Skip** for emulation (needs instrumented firmware); reuse later for real boards |
| [Orbuculum](https://github.com/orbcode/orbuculum) | BSD-3 | Dec 2026 | Program-counter samples and interrupt times from a real chip | **Skip** for now; later for chip comparison |

## Renode's stacks work today, its timeline does not

The documentation presents Renode's Perfetto output as the short route to a timeline, and two of our research notes repeated that. **The test on our own build overrules them.** Firmware `rc-servo-l476.elf` ran for 1,000,000 µs of simulated time, yet the last Trace Event stood at 773.92 µs. Its 50 timer interrupts, about 20 ms apart, appeared directly one after another, and on the same track as `main` ([local check][lc]). The cause is in the source: both profilers calculate time as instruction count divided by the configured MIPS (`PerfettoProfiler.cs:94-97`, `TraceEventProfiler.cs:112-115`). The Perfetto file itself was not decoded, so for that format the conclusion rests on this shared calculation.

The same test clears the collapsed stacks. They ran beside the Lab's own counter, `CodeHeat.cs`, and showed the right callers and all 50 interrupts. They differed from the counter by two instructions. Names carry a suffix, `main (entry)`, which the Lab should strip before matching them to the map. Speedscope's "Time Order" view will still show **instructions in order, not elapsed time**, so the axis needs that label.

A usable timeline needs three kinds of event with virtual time: interrupt entry and exit, sleep, and task switches. Perfetto's Python package can write them; it depends only on `protobuf` ([PyPI](https://pypi.org/project/perfetto/)). The project recommends its TrackEvent format and calls JSON legacy ([FAQ](https://github.com/google/perfetto/blob/main/docs/faq.md)). The viewer comes as a prebuilt static zip of 18 MB, 70 MB unpacked ([v60.0](https://github.com/google/perfetto/releases/download/v60.0/perfetto-ui.zip)). It embeds in an iframe, and a page on localhost can hand it a trace without a consent prompt ([embedding guide](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-the-ui.md), [handler source](https://github.com/google/perfetto/blob/main/ui/src/frontend/post_message_handler.ts)).

One trap appeared while checking the Renode source for this report. `machine.ElapsedVirtualTime` returns the time last *reported*, and the default synchronisation step is 100 µs (`TimeSourceBase.cs:273, 825`). Renode's own cycle counter model therefore calls `cpu.SyncTime()` before it reads the clock (`DWT.cs:79`). Our hook must do the same, or short events will share one timestamp. This was read, not run.

## The map gains more from navigation than from 3D

The evidence supports keeping execution data at the centre. In one controlled study, developers with an execution-trace view needed 22% less time and gave 43% more correct answers than with Eclipse alone ([Cornelissen et al.](https://azaidman.github.io/publications/cornelissenTSE2010.pdf)). A 34-person comparison found no support for 3D cities producing more correct answers than 2D ([Steinbeck et al.](https://see.uni-bremen.de/wp-content/uploads/2021/03/Comparing-the-EvoStreets-Visualization-Technique.pdf)). Treemaps have a known weakness: in a 12-person study they were slower and less accurate than icicle plots for understanding hierarchy ([Woodburn et al.](https://arxiv.org/pdf/1908.01277)). The studies are small, and none tested C firmware or a heat-coloured treemap.

That argues for keeping the treemap as the overview and offering the same data as an icicle, where folder depth is easier to read. The selected function should show callers on the left and callees on the right. In a 16-person study this layout made one task and one subtask significantly faster, but its authors call the effect on success inconclusive ([Karrer et al.](https://almeida.informatik.rwth-aachen.de/publications/karrer2011b.pdf)). Folder-to-folder call counts would show the architecture as it actually runs, including calls through function pointers that some static tools miss. `CodeHeat.cs` already records the block-to-block edges behind all of this, so no new measurement is needed.

Cycle estimates are also within reach, because those edges separate taken from untaken branches. mcu-bench reports a **4.99% mean error on a Cortex-M7** across 30 workloads, by its own tests ([README](https://github.com/sfwa/mcu-bench)); we saw no equivalent figure for the M4F. The simple tables assume memory without wait states, and cortex-cycle-budget also leaves out caches and bus contention ([timing model](https://raw.githubusercontent.com/embedded-pro/cortex-cycle-budget/HEAD/docs/timing-model.md)). Flash delays can dominate on a real part. The tab should therefore show a range labelled "zero wait states", never a single cycle count. llvm-mca is a poorer base: in our trial version 18 gave `push {r4,r5,lr}` a latency of 1, where the rule quoted from Arm is one plus the number of registers, and it refused the Cortex-M0.

## Six steps, cheapest proven data first

The order puts tested data ahead of untested, and views inside the tab ahead of exports. Effort was not estimated, because nothing was prototyped.

| Step | Work | Reason | Main risk |
|---|---|---|---|
| 1 | **Flame graph**: turn on collapsed stacks with the measurement, bundle speedscope, strip `(entry)` | The data is tested; it answers "through which calls" | Stacks can be wrong under an RTOS; Renode allows one profiler per CPU |
| 2 | **Map navigation**: callers/callees columns, folder call counts, comparison of two runs, optional icicle | Serves the mental map directly from data already recorded | Clutter; show only the neighbourhood of the selection |
| 3 | **Timeline**: our own TrackEvent file, first interrupts and sleep, then RTOS tasks; Perfetto UI as an optional download | The only step that shows jitter, latency and idle time | Coarse timestamps without `SyncTime()`; no documented click from Perfetto back to our source view |
| 4 | **Cycle range** per function and line, from block counts and edges | Moves from instructions towards time | False precision; compare with the cycle counter of a real board before showing it by default |
| 5 | **Exports**: callgrind, LCOV, CodeCharta CSV | Small text formats that open several mature tools | Callgrind's inclusive cost needs call stacks, so step 1 must exist; LCOV must list lines that never ran |
| 6 | **Static overlay**: GCC `-fcallgraph-info=su` for possible calls and stack bytes | Shows calls that never happened, and stack use per function | Needs a rebuild with extra flags; link-time optimisation moves the files |

Steps 1 and 3 share the RTOS problem. By default Renode follows call and return instructions, and a search of its source found no task-switch notice for Arm. After a switch it can therefore restore the previous task's stack. Its alternative, `enableFrameTracking`, follows the stack pointer, but can miss functions that do not move it ([Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)). Until this has been tested, **limit the flame graph to bare-metal firmware or mark it as unverified when an RTOS is present**.

For task names in step 3, read the kernel's current-task variable, such as `pxCurrentTCB` in FreeRTOS; OpenOCD documents the symbol for each RTOS ([manual source](https://github.com/openocd-org/openocd/blob/master/doc/openocd.texi)). Prefer reading it from the existing block hook when the switch code runs. Renode's memory-access hook has a single slot, which its STM32H7 and L0 flash models already use, and it slows every access (`TranslationCPU.cs:218-259`, `tlib/exports.c:784-789`).

## Licences and untested claims limit what to copy

**GPL and AGPL code should not enter the embeddyn code base.** This covers KCachegrind, LCOV, QEMU and Unicorn, Sourcetrail and its forks, CodeCompass, code-maat, and the converters of [Tonbandgeraet](https://github.com/schilkp/Tonbandgeraet) (GPL-3.0, although its target code is MIT). [OSACA](https://github.com/RRZE-HPC/OSACA) and [uiCA](https://github.com/andreas-abel/uiCA) are AGPL-3.0 and do not cover Cortex-M anyway. Writing a file that a GPL program opens does not raise this problem. gprof2dot (LGPL-3.0) is simplest to run as a separate program. elkjs (EPL-2.0) and Firefox Profiler (MPL-2.0) carry milder source-sharing duties for changes to their files. Brendan Gregg's `flamegraph.pl` is CDDL, which speedscope avoids.

**No stated licence means no permission to copy.** That applies to three FreeRTOS-to-Perfetto projects, [cubeide-rtos-tracer](https://github.com/zceemja/cubeide-rtos-tracer), [rt-perfetto-trace](https://github.com/yu830/rt-perfetto-trace) and [RTOSTwin](https://github.com/mohammedryn/RTOSTwin), and to the cycle models [CMEmu](https://github.com/mimuw-distributed-systems-group/cmemu) and [ACAE](https://github.com/cheater78/acae). [RTIC Scope](https://github.com/rtic-scope/cargo-rtic-scope) limits its grant to non-commercial use. SEGGER SystemView's desktop program is proprietary. One permissive project also needs a look: mcu-bench is MIT, but says its M7 weights come partly from GCC, which is GPL, so check where the numbers came from before bundling them.

| Status | Findings |
|---|---|
| **Tested here** | All three Renode profiler formats write files; collapsed stacks agree with `CodeHeat.cs`; the Perfetto and collapsed-stack profilers run beside it; sleep is missing from the Trace Event file; llvm-mca 18 handles M3, M4, M7, M33 and M55 but not M0 |
| **Read in source, not run** | Sleep missing from the Perfetto file; wrong stacks after an Arm task switch; the 100 µs clock step; the single memory hook |
| **Documentation only** | Everything about Perfetto embedding, speedscope, the cycle tables' accuracy, export formats and code-map tools |
| **Not verified** | RTOS firmware; `enableFrameTracking`; slowdown from the profiler; opening our files in either viewer; whether a self-hosted Perfetto contacts Google Analytics (its [page policy](https://github.com/google/perfetto/blob/main/ui/src/frontend/index.ts) allows it, so check network traffic first); Arm's own cycle tables, which could not be opened |

## Conclusion

The emulator gives embeddyn something the reviewed profilers for real chips mostly lack: exact counts without touching the firmware. The scarce ingredient is trustworthy time, and no viewer supplies it. Perfetto would draw Renode's sleepless trace just as convincingly as a correct one, so the timestamps need a test of their own. A firmware with a known 20 ms timer, such as the one already used, is enough: the interrupts must appear 20 ms apart.

Two short experiments would settle most of what remains open. One runs a FreeRTOS image with both of Renode's tracking methods and compares the stacks with the known tasks. The other writes a small interrupt-and-sleep trace with `SyncTime()` and opens it in Perfetto. If the first fails, the flame graph stays limited to bare metal; if the second fails, the timeline should wait.

[lc]: <../research_notes/Open source trace and profiling tools/local_check_renode_profiler.md>
