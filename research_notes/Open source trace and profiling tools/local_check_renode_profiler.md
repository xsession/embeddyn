# Local check: Renode's guest profiler on our own build (25 December 2026)

Run here, not taken from documentation. Renode 1.17.1 (local build), firmware `examples/mechatronics/firmware/rc-servo-l476.elf`
(Cortex-M4F, bare metal, sleeps between timer interrupts), `emulation RunFor "1"`, default (control) tracking.

| Question | Result |
|---|---|
| Do `EnableProfilerPerfetto`, `EnableProfilerCollapsedStack`, `EnableProfilerTraceEvent` exist and write files? | Yes, all three |
| Do the Perfetto and collapsed-stack outputs work together with the Lab's `CodeHeat.cs` block-begin hook? | Yes. (The TraceEvent run was made without the hook) |
| Do the counts agree? | Collapsed stacks sum to 77,394 instructions; CodeHeat counted 77,396; the core reports 0x12E54 = 77,396 |
| Are call stacks right? | Yes on this firmware: `Reset_Handler;main;adc_read`, `TIM2_IRQHandler;uart_put_int` (60 calls), 50 interrupts, the same as CodeHeat |
| **Time axis** | **Executed instructions divided by MIPS. Sleep (WFI) is left out.** 1,000,000 us were simulated; the last event of the Trace Event file is at 773.92 us. The 50 timer interrupts, about 20 ms apart in simulated time, stand directly one after another. The Perfetto file was not decoded; the profilers share the same instruction counter in the source |
| Symbol names | carry a suffix: `main (entry)` |
| Tracks | one, called `Context 0`; interrupts are on the same track as main in the Trace Event file |

Consequences:
- Renode's collapsed-stack output is usable as it is for flame graphs (instructions per call stack).
- Renode's Perfetto / Trace Event output is NOT a usable timeline for firmware that sleeps. A real timeline needs events with the
  machine's virtual time (`machine.ElapsedVirtualTime`), so the Lab would write its own TrackEvent file from its own hook.
- The Lab's `CodeHeat.cs` already records block-to-block edges, so taken and not-taken branches can be told apart (needed by cycle tables).

Not tested: RTOS firmware, `enableFrameTracking`, opening the files in the Perfetto UI, overhead.
